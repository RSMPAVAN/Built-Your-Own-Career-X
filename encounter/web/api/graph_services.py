"""The API's gates, Claude tasks, Manual tasks and graph, backed by M3's `GraphRuntime`.

One runtime per process, sharing the API's EventLog (so SSE and the Sheets mirror see every
graph event). Handlers never run the graph themselves: they change the store (gate decided,
task done, file uploaded) and ask the `GraphDriver` to advance the episode. The driver queues
a `graph_advance` job in the scheduler's `mac_light` pool; the job resumes the episode's
LangGraph thread until the next interrupt that is not ready yet. Advancing is idempotent, so a
duplicate request, a restart or a retried job does no harm.

    rt = GraphRuntime("encounter", db_path=..., root=..., decisions_path=root / "DECISIONS.md",
                      log=core_log, jobs=job_queue)
    services = graph_services(rt, episodes, job_queue)
"""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path
from typing import Any, Callable

from ulid import ULID

from navura_core.claude_queue import TaskError
from navura_core.contract import ClaudeTask, Event, Gate, GateDecide, GatePick, GateWhy, ManualTask
from navura_core.episodes import STAGE_BAR, EpisodeNotFound, EpisodeStore
from navura_core.gates import GateError
from navura_core.graph_runtime import GraphRuntime
from navura_core.jobs import JobQueue
from navura_core.manual_tasks import ManualTaskError
from web.api.errors import ApiException
from web.api.services import Services, Transcriber, check_upload

GRAPH_JOB = "graph_advance"
GRAPH_POOL = "mac_light"
MAX_HOPS = 200  # resumes per advance; a real episode pauses long before this

_STATUS = {
    "unknown_gate": 404, "not_open": 404, "not_found": 404,
    "bad_option": 400, "bad_options": 400, "quick_accept_not_allowed": 400, "note_required": 400,
    "empty": 400, "bad_output": 400, "no_files": 400, "missing_file": 400, "bad_type": 415,
}
_CODES = {"not_open": "gate_not_found", "unknown_gate": "gate_not_found", "bad_option": "unknown_option",
          "empty": "empty_reason", "bad_type": "unsupported_type"}


def api_error(e: GateError | TaskError | ManualTaskError, what: str = "") -> ApiException:
    code = getattr(e, "code", "error")
    if code == "not_found":
        code_out = f"{what}_not_found" if what else "not_found"
    else:
        code_out = _CODES.get(code, code)
    return ApiException(_STATUS.get(code, 409), code_out, str(e))


class GraphDriver:
    """Advances episode threads. `inline=True` advances inside the request (tests, CLI)."""

    def __init__(self, rt: GraphRuntime, episodes: EpisodeStore, jobs: JobQueue, *, inline: bool = False):
        self.rt, self.episodes, self.jobs, self.inline = rt, episodes, jobs, inline
        self.wake: Callable[[], None] = lambda: None  # set by the app once the scheduler loop runs
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        rt.log.subscribe(self._on_event)

    # ---- GraphRunner protocol (web.api.services) ------------------------------------
    def start(self, episode_id: str) -> None:
        self.request(episode_id, "start")

    def run(self, episode_id: str) -> None:
        self.request(episode_id, "run")

    def resume(self, episode_id: str, kind: str, value: dict[str, Any] | None = None) -> None:
        self.request(episode_id, kind)

    # ---- queueing --------------------------------------------------------------------
    def request(self, episode_id: str, reason: str) -> None:
        if not self.episodes.exists(episode_id):
            return  # e.g. a GPU job queued outside any episode the API knows
        if self.inline:
            self.advance(episode_id)
            return
        for j in self.jobs.list(pool=GRAPH_POOL, status="queued"):
            if j.kind == GRAPH_JOB and j.episode_id == episode_id:
                return  # one queued advance per episode is enough: it looks at the latest state
        self.jobs.enqueue(GRAPH_JOB, GRAPH_POOL, episode_id=episode_id, payload={"reason": reason},
                          idempotency_key=f"graph/{episode_id}/{ULID()}",
                          episode_created_at=self.episodes.created_at(episode_id))
        self.wake()

    def handler(self, job: Any, ctx: Any) -> dict[str, Any]:
        """Scheduler job kind `graph_advance` (runs in a worker thread)."""
        st = self.advance(job.episode_id)
        return {"stage": st.get("stage"), "done": st.get("done"), "waiting_on": st.get("waiting_on")}

    def on_job_event(self, what: str, job: Any, extra: dict[str, Any]) -> None:
        """Scheduler hook: a job a graph node waits on (`wait_job`) ended -> advance its episode."""
        if job.kind != GRAPH_JOB and job.episode_id and what in ("completed", "failed"):
            self.request(job.episode_id, f"job_{what}")

    def resume_all(self) -> int:
        """At start-up: advance every episode that is not done (continues after a crash or restart)."""
        n = 0
        for ep in self.episodes.list():
            if ep.state != "done":
                self.request(ep.id, "restart")
                n += 1
        return n

    # ---- advancing -------------------------------------------------------------------
    def _lock(self, episode_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(episode_id, threading.Lock())

    def ready(self, episode_id: str, p: dict[str, Any]) -> dict[str, Any] | None:
        """The resume value if the interrupt `p` can continue now, else None."""
        try:
            if "task_id" in p:
                return {"task_id": p["task_id"]} if self.rt.queue.get(p["task_id"]).status in ("done", "failed") \
                    else None
            if "gate_id" in p:
                g = self.rt.gates.get(episode_id, p["gate_id"])
                same = self.rt.gates.attempt(episode_id, p["gate_id"]) == p.get("attempt", 1)
                return {"gate_id": p["gate_id"]} if g.status == "decided" and same else None
            if "manual_task_id" in p:
                status = self.rt.manual.get(p["manual_task_id"]).status
                ok = status == "approved" if p.get("need") == "approved" else status != "requested"
                return {"manual_task_id": p["manual_task_id"]} if ok else None
            if "job_id" in p:
                j = self.jobs.get(p["job_id"])
                return {"job_id": p["job_id"]} if j and j.status in ("done", "failed") else None
        except (GateError, TaskError, ManualTaskError):
            return None
        return None

    def advance(self, episode_id: str) -> dict[str, Any]:
        with self._lock(episode_id):
            try:
                for _ in range(MAX_HOPS):
                    st = self.rt.status(episode_id)
                    if st["done"]:
                        break
                    p = st["interrupt"]
                    if not st["started"] or p is None:
                        self.rt.run(episode_id)  # new thread, or continue after a crash mid-node
                        continue
                    value = self.ready(episode_id, p)
                    if value is None:
                        break
                    self.rt.resume(episode_id, value)
            except Exception:
                self._set(episode_id, self._current(episode_id), "failed")
                raise
            return self.sync(episode_id)

    # ---- episode stage bar -------------------------------------------------------------
    def _current(self, episode_id: str) -> str:
        try:
            return self.episodes.get(episode_id).stage
        except EpisodeNotFound:
            return "intake"

    def _set(self, episode_id: str, stage: str | None, state: str) -> None:
        stage = stage if stage in STAGE_BAR else self._current(episode_id)
        try:
            self.episodes.set_stage(episode_id, stage, state)
        except (EpisodeNotFound, ValueError):
            pass

    def sync(self, episode_id: str) -> dict[str, Any]:
        """Copy the graph's position into the episodes table (stage, state, waiting_on)."""
        st = self.rt.status(episode_id)
        p = st["interrupt"]
        if st["done"]:
            self._set(episode_id, "release", "done")
        elif p:
            if "gate_id" in p:
                self._set(episode_id, p["gate_id"], "waiting_owner")
            elif p.get("waiting_on") == "claude":
                self._set(episode_id, p.get("stage"), "waiting_claude")
            elif p.get("waiting_on") == "gpu":
                self._set(episode_id, p.get("stage"), "waiting_gpu")
            elif p.get("waiting_on") == "owner":
                self._set(episode_id, p.get("stage"), "waiting_owner")
            else:
                self._set(episode_id, p.get("stage"), "running")
        return st

    def _on_event(self, ev: Event) -> None:
        """Live stage bar: stage.started -> running, stage.failed -> failed (EventLog subscriber)."""
        if not ev.episode_id or ev.stage not in STAGE_BAR:
            return
        if ev.type == "stage.started":
            self._set(ev.episode_id, ev.stage, "running")
        elif ev.type == "stage.failed":
            self._set(ev.episode_id, ev.stage, "failed")


class GraphGates:
    """§9 through `navura_core.gates.GateStore`; Claude's pick stays hidden until the owner picks."""

    def __init__(self, rt: GraphRuntime, episodes: EpisodeStore, driver: GraphDriver):
        self.rt, self.episodes, self.driver = rt, episodes, driver

    def list(self, status: str | None = None) -> list[Gate]:
        gates = self.rt.gates.list(status)
        rank: dict[str, tuple] = {}
        for i, ep in enumerate(self.episodes.list()):  # priority -> deadline -> release date -> oldest
            rank[ep.id] = (i,)
        return sorted(gates, key=lambda g: (rank.get(g.episode_id, (10 ** 6,)), g.opened_at))

    def get(self, episode_id: str, gate_id: str) -> Gate:
        try:
            return self.rt.gates.get(episode_id, gate_id)
        except GateError as e:
            raise api_error(e) from None

    def pick(self, episode_id: str, gate_id: str, body: GatePick) -> Gate:
        try:
            return self.rt.pick_gate(episode_id, gate_id, body)
        except GateError as e:
            if e.code == "already_picked":  # the same pick again (a retry) is fine
                g = self.get(episode_id, gate_id)
                if (body.quick_accept and g.quick_accept) or (body.option_id and body.option_id == g.user_pick):
                    return g
            if e.code == "bad_option" and body.option_id is None:
                raise ApiException(400, "pick_required", "choose an option or use quick accept") from None
            raise api_error(e) from None

    def why(self, episode_id: str, gate_id: str, body: GateWhy) -> Gate:
        try:
            return self.rt.why_gate(episode_id, gate_id, body.text)
        except GateError as e:
            raise api_error(e) from None

    def decide(self, episode_id: str, gate_id: str, body: GateDecide) -> Gate:
        try:
            g = self.rt.gates.decide(episode_id, gate_id, body)
        except GateError as e:
            if e.code == "already_decided":
                g = self.get(episode_id, gate_id)
                if g.final == body.final:
                    return g
            raise api_error(e) from None
        self.driver.resume(episode_id, "gate", {"gate_id": gate_id})
        return g


class GraphClaudeTasks:
    """Claude task queue (`navura_core.claude_queue`). Completing a task resumes the graph;
    a gate_reply joins the gate debate instead (the graph stays at the gate)."""

    def __init__(self, rt: GraphRuntime, driver: GraphDriver):
        self.rt, self.driver = rt, driver

    def list(self, status: str | None = None) -> list[ClaudeTask]:
        return self.rt.queue.list(status)

    def get(self, task_id: str) -> ClaudeTask:
        try:
            return self.rt.queue.get(task_id)
        except TaskError as e:
            raise api_error(e, "task") from None

    def complete(self, task_id: str, output: dict[str, Any]) -> ClaudeTask:
        t = self.get(task_id)
        if t.status == "done":
            if t.output == output:
                return t  # the same result twice: idempotent
            raise ApiException(409, "task_already_done", f"task {task_id} is already done",
                               hint="a done task can't be changed; the graph asks again if needed")
        if t.status == "failed":
            raise ApiException(409, "task_failed", f"task {task_id} failed and can't be completed")
        try:
            t = self.rt.queue.complete(task_id, output)
        except TaskError as e:
            raise api_error(e, "task") from None
        if t.kind == "gate_reply":
            text = output.get("text") if isinstance(output.get("text"), str) else json.dumps(output)
            try:
                self.rt.gates.add_reply(t.episode_id, t.stage, text)
            except GateError as e:
                raise api_error(e) from None
        else:
            self.driver.resume(t.episode_id, "claude_task", {"task_id": t.id})
        return self.rt.queue.get(task_id)


class GraphManualTasks:
    """Manual tasks (`navura_core.manual_tasks`). An upload resumes the graph."""

    def __init__(self, rt: GraphRuntime, driver: GraphDriver):
        self.rt, self.driver = rt, driver

    def list(self) -> list[ManualTask]:
        return self.rt.manual.list()

    def get(self, task_id: str) -> ManualTask:
        try:
            return self.rt.manual.get(task_id)
        except ManualTaskError as e:
            raise api_error(e, "task") from None

    def upload(self, task_id: str, files: list[tuple[str, bytes]]) -> ManualTask:
        t = self.get(task_id)
        if t.status in ("approved", "cancelled"):
            raise ApiException(409, "task_closed", f"this task is already {t.status}")
        if not files:
            raise ApiException(400, "no_files", "attach at least one file")
        tmp = self.rt.root / "data" / "tmp" / f"upload-{ULID()}"
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            paths: list[Path] = []
            for name, data in files:
                p = tmp / check_upload(name, len(data))
                p.write_bytes(data)
                paths.append(p)
            mt = self.rt.manual.upload(task_id, paths)
        except ManualTaskError as e:
            raise api_error(e, "task") from None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if mt.episode_id:
            self.driver.resume(mt.episode_id, "manual_upload", {"manual_task_id": task_id})
        return mt

    def pick(self, task_id: str, path: str) -> ManualTask:
        try:
            mt = self.rt.manual.pick(task_id, path, by="owner")
        except ManualTaskError as e:
            raise api_error(e, "task") from None
        if mt.episode_id:
            self.driver.resume(mt.episode_id, "manual_pick", {"manual_task_id": task_id})
        return mt

    def done(self, task_id: str) -> ManualTask:
        t = self.get(task_id)
        if t.status == "approved":
            return t
        if not t.uploads:
            raise ApiException(409, "nothing_uploaded", "upload the result first")
        try:
            mt = self.rt.manual.approve(task_id)
        except ManualTaskError as e:
            raise api_error(e, "task") from None
        if mt.episode_id:
            self.driver.resume(mt.episode_id, "manual_done", {"manual_task_id": task_id})
        return mt


def graph_services(rt: GraphRuntime, episodes: EpisodeStore, jobs: JobQueue, *, transcriber: Transcriber,
                   inline: bool = False) -> Services:
    driver = GraphDriver(rt, episodes, jobs, inline=inline)
    return Services(gates=GraphGates(rt, episodes, driver), claude_tasks=GraphClaudeTasks(rt, driver),
                    manual_tasks=GraphManualTasks(rt, driver), graph=driver, transcriber=transcriber)
