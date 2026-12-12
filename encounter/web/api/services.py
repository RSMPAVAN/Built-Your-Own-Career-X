"""Pluggable services behind the API.

The gate flow, Claude task queue, Manual tasks and the graph belong to M3 (agents). Until
the lead wires M3's modules in, the API uses these local SQLite implementations, which follow
the contract and the gate protocol (§9) exactly. M3 replaces any of them by passing objects
with the same methods to `create_app(services=Services(...))`.

Tables here use an `api_` prefix so they never clash with M3's own tables.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ulid import ULID

from navura_core.artifacts import atomic_write_bytes, atomic_write_json, episode_dir, safe_join
from navura_core.contract import (GATES, ClaudeTask, Gate, GateDecide, GateOption, GatePick, GateRound,
                                  GateWhy, ManualTask, Transcript)
from navura_core.db import register_schema
from navura_core.episodes import EpisodeStore
from navura_core.events import EventLog, now_iso
from web.api.context import correlation_id
from web.api.errors import ApiException

register_schema(
    "api_services",
    """
    CREATE TABLE IF NOT EXISTS api_gates (
      episode_id TEXT NOT NULL, gate_id TEXT NOT NULL, status TEXT NOT NULL, options TEXT NOT NULL,
      user_pick TEXT, claude_pick TEXT, claude_reason TEXT, agreed INTEGER, rounds TEXT NOT NULL,
      final TEXT, note TEXT, quick_accept INTEGER NOT NULL DEFAULT 0, opened_at TEXT NOT NULL,
      decided_at TEXT, PRIMARY KEY (episode_id, gate_id)
    );
    CREATE TABLE IF NOT EXISTS api_claude_tasks (
      id TEXT PRIMARY KEY, episode_id TEXT NOT NULL, stage TEXT NOT NULL, kind TEXT NOT NULL,
      status TEXT NOT NULL, instructions TEXT NOT NULL, input TEXT NOT NULL, output TEXT,
      created_at TEXT NOT NULL, claimed_at TEXT, completed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS api_manual_tasks (
      id TEXT PRIMARY KEY, episode_id TEXT, stage TEXT, kind TEXT NOT NULL, title TEXT NOT NULL,
      prompt TEXT NOT NULL, reference_paths TEXT NOT NULL, status TEXT NOT NULL, uploads TEXT NOT NULL,
      created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS api_idempotency (
      key TEXT PRIMARY KEY, method TEXT NOT NULL, path TEXT NOT NULL, status INTEGER NOT NULL,
      body TEXT NOT NULL, created_at TEXT NOT NULL
    );
    """,
)

# ---- protocols (what M3 must provide) -----------------------------------------------


class GraphRunner(Protocol):
    def start(self, episode_id: str) -> None: ...
    def run(self, episode_id: str) -> None: ...
    def resume(self, episode_id: str, kind: str, value: dict[str, Any]) -> None: ...


class Transcriber(Protocol):
    def transcribe(self, path: Path, language: str | None = None) -> Transcript: ...


# ---- defaults ------------------------------------------------------------------------


class StubGraph:
    """Until M3: records what the graph would be asked to do."""

    def __init__(self, log: EventLog):
        self.log = log
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def start(self, episode_id: str) -> None:
        self.calls.append(("start", episode_id, {}))

    def run(self, episode_id: str) -> None:
        self.calls.append(("run", episode_id, {}))

    def resume(self, episode_id: str, kind: str, value: dict[str, Any]) -> None:
        self.calls.append(("resume", episode_id, {"kind": kind, **value}))


class FasterWhisperTranscriber:
    """faster-whisper on the Mac (§14.4 /transcribe). The model loads on first use."""

    def __init__(self, model: str = "small"):
        self.model_name = model
        self._model = None
        self._lock = threading.Lock()

    def transcribe(self, path: Path, language: str | None = None) -> Transcript:
        try:
            from faster_whisper import WhisperModel  # noqa: PLC0415 - heavy import, on demand
        except ImportError as e:
            raise ApiException(503, "transcriber_unavailable", "faster-whisper is not installed") from e
        with self._lock:
            if self._model is None:
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            segments, info = self._model.transcribe(str(path), language=language, vad_filter=True)
            text = " ".join(s.text.strip() for s in segments).strip()
        return Transcript(text=text, language=getattr(info, "language", language))


# ---- local gate / task stores ----------------------------------------------------------


def _ep_rel(root: Path, p: Path) -> str:
    return str(p.relative_to(root))


class LocalClaudeTasks:
    def __init__(self, conn: sqlite3.Connection, log: EventLog):
        self.conn, self.log = conn, log
        self.on_complete: list = []  # callbacks(task) - gate replies, graph resume

    def _row(self, r: sqlite3.Row) -> ClaudeTask:
        return ClaudeTask(id=r["id"], episode_id=r["episode_id"], stage=r["stage"], kind=r["kind"],
                          status=r["status"], instructions=r["instructions"], input=json.loads(r["input"]),
                          output=json.loads(r["output"]) if r["output"] else None, created_at=r["created_at"],
                          claimed_at=r["claimed_at"], completed_at=r["completed_at"])

    def create(self, episode_id: str, stage: str, kind: str, instructions: str,
               input: dict[str, Any] | None = None) -> ClaudeTask:
        tid = str(ULID())
        self.conn.execute("INSERT INTO api_claude_tasks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (tid, episode_id, stage, kind, "pending", instructions, json.dumps(input or {}),
                           None, now_iso(), None, None))
        self.log.emit("claude.task_created", actor="system", episode_id=episode_id, stage=stage,
                      summary=f"Claude task: {kind}", payload={"task_id": tid, "kind": kind},
                      correlation_id=correlation_id())
        return self.get(tid)

    def get(self, task_id: str) -> ClaudeTask:
        r = self.conn.execute("SELECT * FROM api_claude_tasks WHERE id=?", (task_id,)).fetchone()
        if not r:
            raise ApiException(404, "task_not_found", f"no Claude task {task_id}")
        return self._row(r)

    def list(self, status: str | None = None) -> list[ClaudeTask]:
        q, a = "SELECT * FROM api_claude_tasks", []
        if status:
            q, a = q + " WHERE status=?", [status]
        return [self._row(r) for r in self.conn.execute(q + " ORDER BY created_at, id", a)]

    def complete(self, task_id: str, output: dict[str, Any]) -> ClaudeTask:
        t = self.get(task_id)
        if t.status == "done":
            if t.output == output:
                return t  # same result twice: idempotent
            raise ApiException(409, "task_already_done", f"task {task_id} is already done",
                               hint="a done task can't be changed; create a new task instead")
        if t.status == "failed":
            raise ApiException(409, "task_failed", f"task {task_id} failed and can't be completed")
        self.conn.execute("UPDATE api_claude_tasks SET status='done', output=?, completed_at=? WHERE id=?",
                          (json.dumps(output), now_iso(), task_id))
        t = self.get(task_id)
        self.log.emit("claude.task_completed", actor="claude", episode_id=t.episode_id, stage=t.stage,
                      summary=f"Claude finished {t.kind}", payload={"task_id": t.id, "kind": t.kind},
                      correlation_id=correlation_id())
        for cb in self.on_complete:
            cb(t)
        return t


class LocalGates:
    """Gate protocol (§9): Claude's pick is stored BEFORE the user is asked and stays hidden
    until the user picks; then it is revealed; a "why" opens a debate (max 2 rounds)."""

    MAX_USER_ROUNDS = 2

    def __init__(self, conn: sqlite3.Connection, log: EventLog, root: Path, episodes: EpisodeStore,
                 tasks: LocalClaudeTasks, graph: GraphRunner):
        self.conn, self.log, self.root, self.episodes, self.tasks, self.graph = conn, log, root, episodes, tasks, graph
        tasks.on_complete.append(self._on_task_done)

    def _row(self, r: sqlite3.Row, reveal: bool) -> Gate:
        name, quick = GATES[r["gate_id"]]
        hidden = r["status"] == "open" and not reveal
        return Gate(episode_id=r["episode_id"], gate_id=r["gate_id"], name=name, status=r["status"],
                    quick_accept_allowed=quick, options=[GateOption(**o) for o in json.loads(r["options"])],
                    user_pick=r["user_pick"], claude_pick=None if hidden else r["claude_pick"],
                    claude_reason=None if hidden else r["claude_reason"],
                    agreed=None if r["agreed"] is None else bool(r["agreed"]),
                    rounds=[GateRound(**x) for x in json.loads(r["rounds"])], final=r["final"],
                    quick_accept=bool(r["quick_accept"]), opened_at=r["opened_at"], decided_at=r["decided_at"])

    def _raw(self, episode_id: str, gate_id: str) -> sqlite3.Row:
        if gate_id not in GATES:
            raise ApiException(404, "gate_not_found", f"unknown gate {gate_id}")
        r = self.conn.execute("SELECT * FROM api_gates WHERE episode_id=? AND gate_id=?",
                              (episode_id, gate_id)).fetchone()
        if not r:
            raise ApiException(404, "gate_not_found", f"gate {gate_id} is not open for {episode_id}")
        return r

    def _gate_dir(self, episode_id: str) -> Path:
        return episode_dir(self.root, episode_id) / "gates"

    def open(self, episode_id: str, gate_id: str, options: list[GateOption], claude_pick: str,
             claude_reason: str) -> Gate:
        if gate_id not in GATES:
            raise ValueError(f"unknown gate {gate_id}")
        if claude_pick not in {o.option_id for o in options}:
            raise ValueError("claude_pick must be one of the options")
        d = self._gate_dir(episode_id)
        atomic_write_json(d / f"{gate_id}.options.json", [o.model_dump() for o in options])
        atomic_write_json(d / f"{gate_id}.claude.json", {"pick": claude_pick, "reason": claude_reason,
                                                         "at": now_iso()})  # before asking (§9)
        self.conn.execute(
            "INSERT OR REPLACE INTO api_gates (episode_id, gate_id, status, options, claude_pick, claude_reason,"
            " rounds, opened_at) VALUES (?,?,?,?,?,?,?,?)",
            (episode_id, gate_id, "open", json.dumps([o.model_dump() for o in options]), claude_pick,
             claude_reason, "[]", now_iso()))
        self.episodes.set_stage(episode_id, gate_id, "waiting_owner")
        self.log.emit("gate.opened", actor="system", episode_id=episode_id, stage=gate_id,
                      summary=f"{GATES[gate_id][0]} is waiting for you ({len(options)} options)",
                      payload={"gate_id": gate_id, "options": [o.option_id for o in options]},
                      artifacts=[_ep_rel(self.root, d / f"{gate_id}.options.json")], correlation_id=correlation_id())
        return self.get(episode_id, gate_id)

    def get(self, episode_id: str, gate_id: str) -> Gate:
        return self._row(self._raw(episode_id, gate_id), reveal=False)

    def list(self, status: str | None = None) -> list[Gate]:
        q, a = ("SELECT g.* FROM api_gates g LEFT JOIN episodes e ON e.id = g.episode_id"), []
        if status:
            q, a = q + " WHERE g.status=?", [status]
        q += " ORDER BY COALESCE(e.priority,0) DESC, COALESCE(e.deadline,'9999'), g.opened_at"
        return [self._row(r, reveal=False) for r in self.conn.execute(q, a)]

    def pick(self, episode_id: str, gate_id: str, body: GatePick) -> Gate:
        r = self._raw(episode_id, gate_id)
        if r["status"] != "open":
            g = self._row(r, reveal=True)
            if body.option_id == g.user_pick or (body.quick_accept and g.quick_accept):
                return g  # same pick again: idempotent
            raise ApiException(409, "already_picked", f"{gate_id} was already picked")
        options = {o["option_id"] for o in json.loads(r["options"])}
        if body.option_id is None:
            if not body.quick_accept:
                raise ApiException(400, "pick_required", "choose an option or use quick accept")
            if not GATES[gate_id][1]:
                raise ApiException(400, "quick_accept_not_allowed", f"{GATES[gate_id][0]} needs a blind pick",
                                   hint="quick accept is only allowed at G1, G2, G6 and G7")
            user_pick = r["claude_pick"]
        else:
            if body.option_id not in options:
                raise ApiException(400, "unknown_option", f"{body.option_id} is not an option of {gate_id}")
            user_pick = body.option_id
        agreed = user_pick == r["claude_pick"]
        self.conn.execute("UPDATE api_gates SET status='picked', user_pick=?, agreed=?, quick_accept=?"
                          " WHERE episode_id=? AND gate_id=?",
                          (user_pick, int(agreed), int(body.quick_accept and body.option_id is None),
                           episode_id, gate_id))
        cid = correlation_id()
        self.log.emit("gate.user_picked", actor="user", episode_id=episode_id, stage=gate_id,
                      summary=f"You picked {user_pick}" + (" (quick accept)" if body.option_id is None else ""),
                      payload={"gate_id": gate_id, "option_id": user_pick, "quick_accept": body.option_id is None},
                      correlation_id=cid)
        self.log.emit("gate.claude_revealed", actor="claude", episode_id=episode_id, stage=gate_id,
                      summary=f"Claude had picked {r['claude_pick']}" + (": you agree" if agreed else ": you differ"),
                      payload={"gate_id": gate_id, "claude_pick": r["claude_pick"], "agreed": agreed},
                      correlation_id=cid)
        return self._row(self._raw(episode_id, gate_id), reveal=True)

    def why(self, episode_id: str, gate_id: str, body: GateWhy) -> Gate:
        r = self._raw(episode_id, gate_id)
        if r["status"] not in ("picked", "debating"):
            raise ApiException(409, "not_picked", "pick first, then say why")
        text = body.text.strip()
        if not text:
            raise ApiException(400, "empty_reason", "write a reason")
        rounds = json.loads(r["rounds"])
        if sum(1 for x in rounds if x["who"] == "user") >= self.MAX_USER_ROUNDS:
            raise ApiException(409, "debate_over", "the debate is over (max 2 rounds); decide now")
        rounds.append({"who": "user", "text": text[:4000], "at": now_iso()})
        self.conn.execute("UPDATE api_gates SET status='debating', rounds=? WHERE episode_id=? AND gate_id=?",
                          (json.dumps(rounds), episode_id, gate_id))
        self.log.emit("gate.why", actor="user", episode_id=episode_id, stage=gate_id,
                      summary=f"You explained your pick at {GATES[gate_id][0]}",
                      payload={"gate_id": gate_id, "round": len(rounds)}, correlation_id=correlation_id())
        self.tasks.create(episode_id, gate_id, "gate_reply",
                          "Reply once to the owner's reason with evidence (gate protocol §9); the owner wins ties.",
                          {"gate_id": gate_id, "user_pick": r["user_pick"], "claude_pick": r["claude_pick"],
                           "user_text": text[:4000]})
        return self._row(self._raw(episode_id, gate_id), reveal=True)

    def _on_task_done(self, t: ClaudeTask) -> None:
        if t.kind != "gate_reply":
            return
        gate_id = t.input.get("gate_id")
        r = self.conn.execute("SELECT rounds FROM api_gates WHERE episode_id=? AND gate_id=?",
                              (t.episode_id, gate_id)).fetchone()
        if not r:
            return
        rounds = json.loads(r["rounds"])
        rounds.append({"who": "claude", "text": str((t.output or {}).get("text", ""))[:4000], "at": now_iso()})
        self.conn.execute("UPDATE api_gates SET rounds=? WHERE episode_id=? AND gate_id=?",
                          (json.dumps(rounds), t.episode_id, gate_id))
        self.log.emit("gate.reply", actor="claude", episode_id=t.episode_id, stage=gate_id,
                      summary="Claude replied to your reason", payload={"gate_id": gate_id, "task_id": t.id},
                      correlation_id=correlation_id())

    def decide(self, episode_id: str, gate_id: str, body: GateDecide) -> Gate:
        r = self._raw(episode_id, gate_id)
        if r["status"] == "decided":
            if r["final"] == body.final:
                return self._row(r, reveal=True)
            raise ApiException(409, "already_decided", f"{gate_id} is already decided")
        if r["status"] == "open":
            raise ApiException(409, "not_picked", "pick blind first (gate protocol §9)")
        options = {o["option_id"] for o in json.loads(r["options"])}
        if body.final not in options and body.final != "redo":
            raise ApiException(400, "unknown_option", f"{body.final} is not an option of {gate_id}",
                               hint="use an option id, or 'redo' with a note")
        at = now_iso()
        self.conn.execute("UPDATE api_gates SET status='decided', final=?, note=?, decided_at=?"
                          " WHERE episode_id=? AND gate_id=?", (body.final, body.note, at, episode_id, gate_id))
        decision = {"gate_id": gate_id, "final": body.final, "note": body.note, "user_pick": r["user_pick"],
                    "claude_pick": r["claude_pick"], "agreed": bool(r["agreed"]), "decided_at": at,
                    "rounds": json.loads(r["rounds"])}
        path = atomic_write_json(self._gate_dir(episode_id) / f"{gate_id}.decision.json", decision)
        self.log.emit("gate.decided", actor="user", episode_id=episode_id, stage=gate_id,
                      summary=f"{GATES[gate_id][0]} decided: {body.final}",
                      payload={"gate_id": gate_id, "final": body.final, "agreed": bool(r["agreed"])},
                      artifacts=[_ep_rel(self.root, path)], correlation_id=correlation_id())
        self.episodes.set_stage(episode_id, gate_id, "done")
        self.graph.resume(episode_id, "gate", {"gate_id": gate_id, "final": body.final, "note": body.note})
        return self._row(self._raw(episode_id, gate_id), reveal=True)


UPLOAD_TYPES = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
                ".pdf": "doc", ".txt": "doc", ".md": "doc", ".docx": "doc",
                ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".webm": "audio", ".ogg": "audio",
                ".mp4": "video", ".mov": "video"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "upload"
    return base[:120]


def check_upload(name: str, size: int, max_bytes: int = MAX_UPLOAD_BYTES) -> str:
    ext = Path(name).suffix.lower()
    if ext not in UPLOAD_TYPES:
        raise ApiException(415, "unsupported_type", f"{ext or 'no extension'} files are not accepted",
                           hint="images, PDFs, docs, audio or video only")
    if size > max_bytes:
        raise ApiException(413, "too_large", f"{name} is over {max_bytes // (1024 * 1024)} MB")
    return safe_filename(name)


class LocalManualTasks:
    def __init__(self, conn: sqlite3.Connection, log: EventLog, root: Path, graph: GraphRunner):
        self.conn, self.log, self.root, self.graph = conn, log, root, graph

    def _row(self, r: sqlite3.Row) -> ManualTask:
        return ManualTask(id=r["id"], episode_id=r["episode_id"], stage=r["stage"], kind=r["kind"], title=r["title"],
                          prompt=r["prompt"], reference_paths=json.loads(r["reference_paths"]), status=r["status"],
                          uploads=json.loads(r["uploads"]), created_at=r["created_at"])

    def create(self, *, title: str, prompt: str, kind: str = "nano_banana", episode_id: str | None = None,
               stage: str | None = None, reference_paths: list[str] | None = None) -> ManualTask:
        tid = str(ULID())
        self.conn.execute("INSERT INTO api_manual_tasks VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (tid, episode_id, stage, kind, title, prompt, json.dumps(reference_paths or []),
                           "requested", "[]", now_iso()))
        self.log.emit("manual.requested", actor="system", episode_id=episode_id, stage=stage,
                      summary=f"Manual task for you: {title}", payload={"task_id": tid, "kind": kind},
                      correlation_id=correlation_id())
        return self.get(tid)

    def get(self, task_id: str) -> ManualTask:
        r = self.conn.execute("SELECT * FROM api_manual_tasks WHERE id=?", (task_id,)).fetchone()
        if not r:
            raise ApiException(404, "task_not_found", f"no Manual task {task_id}")
        return self._row(r)

    def list(self) -> list[ManualTask]:
        return [self._row(r) for r in self.conn.execute("SELECT * FROM api_manual_tasks ORDER BY created_at, id")]

    def folder(self, t: ManualTask) -> Path:
        if t.episode_id:
            return episode_dir(self.root, t.episode_id) / "manual" / t.id
        return safe_join(self.root / "library", f"manual/{t.id}")

    def upload(self, task_id: str, files: list[tuple[str, bytes]]) -> ManualTask:
        t = self.get(task_id)
        if t.status == "approved":
            raise ApiException(409, "task_closed", "this task is already approved")
        if not files:
            raise ApiException(400, "no_files", "attach at least one file")
        d = self.folder(t)
        saved = list(t.uploads)
        for name, data in files:
            fn = check_upload(name, len(data))
            p = atomic_write_bytes(d / fn, data)
            rel = _ep_rel(self.root, p)
            if rel not in saved:
                saved.append(rel)
        self.conn.execute("UPDATE api_manual_tasks SET status='uploaded', uploads=? WHERE id=?",
                          (json.dumps(saved), task_id))
        self.log.emit("manual.uploaded", actor="user", episode_id=t.episode_id, stage=t.stage,
                      summary=f"You uploaded {len(files)} file(s) for {t.title}", payload={"task_id": task_id},
                      artifacts=saved[-len(files):], correlation_id=correlation_id())
        if t.episode_id:
            self.graph.resume(t.episode_id, "manual_upload", {"task_id": task_id, "uploads": saved})
        return self.get(task_id)

    def done(self, task_id: str) -> ManualTask:
        t = self.get(task_id)
        if t.status == "approved":
            return t
        if not t.uploads:
            raise ApiException(409, "nothing_uploaded", "upload the result first")
        self.conn.execute("UPDATE api_manual_tasks SET status='approved' WHERE id=?", (task_id,))
        self.log.emit("manual.approved", actor="user", episode_id=t.episode_id, stage=t.stage,
                      summary=f"You approved {t.title}", payload={"task_id": task_id}, correlation_id=correlation_id())
        if t.episode_id:
            self.graph.resume(t.episode_id, "manual_done", {"task_id": task_id})
        return self.get(task_id)


@dataclass
class Services:
    gates: Any
    claude_tasks: Any
    manual_tasks: Any
    graph: Any
    transcriber: Any = field(default_factory=FasterWhisperTranscriber)


def local_services(conn: sqlite3.Connection, log: EventLog, root: Path, episodes: EpisodeStore,
                   graph: GraphRunner | None = None, transcriber: Transcriber | None = None) -> Services:
    graph = graph or StubGraph(log)
    tasks = LocalClaudeTasks(conn, log)
    return Services(gates=LocalGates(conn, log, root, episodes, tasks, graph), claude_tasks=tasks,
                    manual_tasks=LocalManualTasks(conn, log, root, graph), graph=graph,
                    transcriber=transcriber or FasterWhisperTranscriber())
