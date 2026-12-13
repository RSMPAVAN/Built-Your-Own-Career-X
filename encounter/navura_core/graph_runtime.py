"""LangGraph runtime shared by every vertical (spec §14.1-14.2, §23).

One StateGraph per episode: `thread_id = episode_id`, a SqliteSaver checkpointer in the same
SQLite file as the events, so a crash or restart resumes at the exact node.

    rt = GraphRuntime("encounter", db_path=..., root=PROJECT_ROOT, decisions_path=PROJECT_ROOT / "DECISIONS.md")
    rt.create_episode("20261212-vivekananda", brief)
    rt.run("20261212-vivekananda")                     # until the next interrupt
    rt.complete_claude_task(task_id, output)          # Claude finished -> graph resumes
    rt.pick_gate(...); rt.why_gate(...); rt.decide_gate(...)   # §9, decide resumes
    rt.upload_manual(task_id, files)                  # Manual task -> graph resumes

Node helpers (`ask_claude`, `wait_manual`, `run_gate`) call `interrupt()` OUTSIDE
`EventLog.step`, so a pause is never logged as stage.failed. Nodes re-run from the top on
resume, so every side effect before an interrupt is idempotent (keyed tasks, files).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Callable

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command, interrupt
from pydantic import BaseModel

from navura_core.claude_queue import ClaudeQueue
from navura_core.contract import GATES, Brief, ClaudeTask, Gate, GateDecide, GateOption, GatePick, ManualTask
from navura_core.db import DEFAULT_DB, apply_schemas, connect
from navura_core.envfile import PROJECT_ROOT
from navura_core.events import EventLog
from navura_core.gates import GateStore
from navura_core.manual_tasks import ManualTasks
from navura_core.reviews import SCHEMA_REVIEWER, Reviews, schema_errors
from navura_core.vertical import get_vertical

MAX_ASK = 3  # schema-invalid Claude outputs before the node gives up
RECURSION_LIMIT = 500


class GraphRuntime:
    def __init__(self, vertical: str = "encounter", *, db_path: Path | str | None = None,
                 root: Path | str = PROJECT_ROOT, decisions_path: Path | str | None = None,
                 options: dict[str, Any] | None = None, log: EventLog | None = None, jobs: Any = None):
        """`log`: share the process's EventLog (and its connection) so SSE and the Sheets mirror see
        graph events; `jobs`: the scheduler's JobQueue, needed by `wait_job`."""
        self.db_path = Path(db_path) if db_path else DEFAULT_DB
        self.root = Path(root)
        self._own_conn = log is None
        self.conn = log.conn if log is not None else connect(self.db_path)
        self.log = log if log is not None else EventLog(self.conn)
        apply_schemas(self.conn)  # tables registered after a shared connection was opened
        self.jobs = jobs
        self.queue = ClaudeQueue(self.conn, self.log)
        self.gates = GateStore(self.conn, self.log, self.root, decisions_path=decisions_path, queue=self.queue)
        self.manual = ManualTasks(self.conn, self.log, self.root)
        self.reviews = Reviews(self.log)
        self.options = options or {}
        self.vertical = get_vertical(vertical)
        self._ckpt_conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.checkpointer = SqliteSaver(self._ckpt_conn)
        self.graph = self.vertical.graph_builder(self).compile(checkpointer=self.checkpointer)

    def close(self) -> None:
        self._ckpt_conn.close()
        if self._own_conn:
            self.conn.close()

    # ---- paths ------------------------------------------------------------------
    def episode_dir(self, episode_id: str) -> Path:
        d = self.root / "episodes" / episode_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def rel(self, p: Path) -> str:
        return str(Path(p).relative_to(self.root))

    def abs(self, rel: str) -> Path:
        return self.root / rel

    @staticmethod
    def config(episode_id: str) -> dict:
        return {"configurable": {"thread_id": episode_id}, "recursion_limit": RECURSION_LIMIT}

    # ---- episodes -------------------------------------------------------------
    def create_episode(self, episode_id: str, brief: BaseModel | dict) -> str:
        """Write episodes/<id>/brief.json and emit episode.created (once)."""
        model = self.vertical.intake_schema
        brief = brief if isinstance(brief, BaseModel) else model.model_validate(brief)
        p = self.episode_dir(episode_id) / "brief.json"
        new = not p.exists()
        p.write_text(brief.model_dump_json(indent=2))
        if new:
            name = getattr(getattr(brief, "guest_name", None), "value", None) or episode_id
            self.log.emit("episode.created", actor="user", episode_id=episode_id, stage="intake",
                          summary=f"Episode {episode_id} created for {name}", artifacts=[self.rel(p)])
        return self.rel(p)

    # ---- graph control --------------------------------------------------------
    def snapshot(self, episode_id: str):
        return self.graph.get_state(self.config(episode_id))

    def pending(self, episode_id: str) -> dict | None:
        """The interrupt the episode is waiting on ({waiting_on, task_id | gate_id | manual_task_id}) or None."""
        snap = self.snapshot(episode_id)
        ints = getattr(snap, "interrupts", ()) or ()
        return ints[0].value if ints else None

    def status(self, episode_id: str) -> dict[str, Any]:
        snap = self.snapshot(episode_id)
        values = snap.values or {}
        p = self.pending(episode_id)
        started = bool(values)
        done = started and not snap.next
        return {"episode_id": episode_id, "started": started, "done": done,
                "stage": values.get("stage"), "next": list(snap.next or ()),
                "waiting_on": p.get("waiting_on") if p else None, "interrupt": p,
                "errors": values.get("errors", [])}

    def _invoke(self, episode_id: str, inp: Any) -> dict[str, Any]:
        self.graph.invoke(inp, self.config(episode_id), durability="sync")
        st = self.status(episode_id)
        p = st["interrupt"]
        if p:
            what = p.get("task_id") or p.get("gate_id") or p.get("manual_task_id")
            self.log.emit("graph.interrupted", actor="system", episode_id=episode_id, stage=st["stage"],
                          summary=f"Paused at {st['stage']}: waiting for {p.get('waiting_on')} ({what})", payload=p)
        return st

    def run(self, episode_id: str) -> dict[str, Any]:
        """Advance until the next interrupt (the Run button). Starts the thread if new;
        continues after a crash from the last checkpoint; no-op while waiting."""
        snap = self.snapshot(episode_id)
        if not snap.values:
            init = self.vertical.initial_state(self, episode_id) if self.vertical.initial_state \
                else {"episode_id": episode_id}
            return self._invoke(episode_id, init)
        if self.pending(episode_id) or not snap.next:
            return self.status(episode_id)
        self.log.emit("graph.resumed", actor="system", episode_id=episode_id, stage=(snap.values or {}).get("stage"),
                      summary=f"Graph continues at {snap.next[0]} after a restart", payload={"next": list(snap.next)})
        return self._invoke(episode_id, None)

    def resume(self, episode_id: str, value: dict[str, Any]) -> dict[str, Any]:
        st = self.status(episode_id)
        self.log.emit("graph.resumed", actor="system", episode_id=episode_id, stage=st["stage"],
                      summary=f"Graph resumed at {st['stage']}", payload=value)
        return self._invoke(episode_id, Command(resume=value))

    def _resume_if_waiting(self, episode_id: str, key: str, value: str) -> None:
        p = self.pending(episode_id)
        if p and p.get(key) == value:
            self.resume(episode_id, {key: value})

    # ---- owner / Claude actions (used by API and CLI) ------------------------
    def complete_claude_task(self, task_id: str, output: dict[str, Any]) -> ClaudeTask:
        task = self.queue.complete(task_id, output)
        if task.kind == "gate_reply":  # the graph stays paused at the gate; the reply joins the debate
            text = output.get("text") if isinstance(output.get("text"), str) else json.dumps(output)
            self.gates.add_reply(task.episode_id, task.stage, text)
        else:
            self._resume_if_waiting(task.episode_id, "task_id", task_id)
        return self.queue.get(task_id)

    def upload_manual(self, task_id: str, files: list[Path | str]) -> ManualTask:
        mt = self.manual.upload(task_id, files)
        if mt.episode_id:
            self._resume_if_waiting(mt.episode_id, "manual_task_id", task_id)
        return self.manual.get(task_id)

    def pick_gate(self, episode_id: str, gate_id: str, body: GatePick) -> Gate:
        return self.gates.pick(episode_id, gate_id, body)

    def why_gate(self, episode_id: str, gate_id: str, text: str) -> Gate:
        return self.gates.why(episode_id, gate_id, text)

    def decide_gate(self, episode_id: str, gate_id: str, body: GateDecide) -> Gate:
        g = self.gates.decide(episode_id, gate_id, body)
        self._resume_if_waiting(episode_id, "gate_id", gate_id)
        return g


# ---- node helpers ---------------------------------------------------------------

def ask_claude(rt: GraphRuntime, *, episode_id: str, stage: str, kind: str, agent: str, instructions: str,
               input: dict[str, Any], schema: type[BaseModel], key: str,
               on_create: Callable[[ClaudeTask], None] | None = None,
               validate: Callable[[BaseModel], list[str]] | None = None) -> BaseModel:
    """Create (once) a Claude task and pause until it is done; return the validated output.
    An output that fails `schema` (or `validate`) is logged as review.changes_requested and asked again."""
    last_errors: list[str] = []
    for a in range(MAX_ASK):
        body = dict(input)
        if last_errors:
            body["previous_errors"] = last_errors
        task, created = rt.queue.create(episode_id=episode_id, stage=stage, kind=kind, agent=agent,
                                        instructions=instructions, input=body, key=f"{key}/a{a}")
        if created and on_create:
            on_create(task)
        while task.status in ("pending", "claimed"):
            interrupt({"waiting_on": "claude", "episode_id": episode_id, "task_id": task.id,
                       "kind": kind, "stage": stage, "agent": agent})
            task = rt.queue.get(task.id)
        if task.status == "failed":
            last_errors = json.loads(rt.queue.error(task.id) or "[]")
            continue
        errs = schema_errors(schema, task.output)
        if not errs and validate:
            errs = validate(schema.model_validate(task.output))
        if not errs:
            return schema.model_validate(task.output)
        rt.queue.reject(task.id, json.dumps(errs))
        rt.reviews.record(episode_id=episode_id, stage=stage, work=f"{kind} output", author=agent,
                          reviewer=SCHEMA_REVIEWER, passed=False, findings=errs)
        last_errors = errs
    raise RuntimeError(f"{stage}: Claude output for {kind} failed validation {MAX_ASK} times: {last_errors[:3]}")


def wait_manual(rt: GraphRuntime, *, episode_id: str, stage: str, title: str, prompt: str, key: str,
                reference_paths: list[str] | None = None, kind: str = "nano_banana") -> ManualTask:
    task, _ = rt.manual.request(episode_id=episode_id, stage=stage, kind=kind, title=title, prompt=prompt,
                                reference_paths=reference_paths, key=key)
    while task.status == "requested":
        interrupt({"waiting_on": "owner", "episode_id": episode_id, "manual_task_id": task.id, "stage": stage})
        task = rt.manual.get(task.id)
    return task


def run_gate(rt: GraphRuntime, *, episode_id: str, gate_id: str, attempt: int, options: list[GateOption],
             claude_pick: Callable[[], tuple[str, str]]) -> tuple[str, str | None]:
    """§9 inside a graph node: options -> Claude's pick on disk -> ask the owner -> wait for the decision.
    Returns (final, note); final may be 'redo'."""
    assert gate_id in GATES
    if rt.gates.claude_pick(episode_id, gate_id, attempt=attempt) is None:
        rt.gates.write_options(episode_id, gate_id, options)
        option_id, reason = claude_pick()  # may interrupt (gate_pick Claude task)
        rt.gates.write_claude_pick(episode_id, gate_id, option_id, reason, attempt=attempt)
    gate = rt.gates.open(episode_id, gate_id, attempt=attempt)
    while gate.status != "decided":
        interrupt({"waiting_on": "owner", "episode_id": episode_id, "gate_id": gate_id, "attempt": attempt})
        gate = rt.gates.get(episode_id, gate_id)
    d = rt.gates.decision(episode_id, gate_id)
    return gate.final, d.note if d else None


def wait_job(rt: GraphRuntime, *, episode_id: str, stage: str, kind: str, pool: str, key: str,
             payload: dict[str, Any] | None = None, estimate_usd: float = 0.0):
    """Queue (once, on `key`) a scheduler job in `pool` and pause until it is done or failed for good.
    GPU work goes through here so the scheduler's slots, the spend cap and restart-resume apply;
    the API resumes the graph when the job ends. Returns the finished `jobs.Job`."""
    if rt.jobs is None:
        raise RuntimeError("wait_job needs GraphRuntime(jobs=JobQueue(...)) (the API process provides it)")
    job = rt.jobs.enqueue(kind, pool, episode_id=episode_id, payload=payload or {}, idempotency_key=key,
                          estimate_usd=estimate_usd)
    while job.status not in ("done", "failed"):
        interrupt({"waiting_on": "gpu" if pool == "gpu" else "job", "episode_id": episode_id,
                   "job_id": job.id, "kind": kind, "stage": stage})
        job = rt.jobs.get(job.id)
    return job


def brief_of(rt: GraphRuntime, path: str) -> Brief:
    return Brief.model_validate_json(rt.abs(path).read_text())
