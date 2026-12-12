"""Claude task queue (spec §14.1, §23.2).

Graph nodes that need an LLM never call an API: they `create()` a task (idempotent on
`key`) and `interrupt()`. Claude Code takes it with `enc claude next` / `enc claude worker`,
does the work and calls `complete()`; `GraphRuntime.complete_claude_task` then resumes the
episode's graph thread. One episode holds at most one claimed task at a time (§23.2).
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ulid import ULID

from navura_core.contract import ClaudeTask
from navura_core.db import register_schema
from navura_core.events import EventLog, now_iso

register_schema(
    "claude_tasks",
    """
    CREATE TABLE IF NOT EXISTS claude_tasks (
      id TEXT PRIMARY KEY, key TEXT UNIQUE, episode_id TEXT NOT NULL, stage TEXT NOT NULL,
      kind TEXT NOT NULL, agent TEXT, status TEXT NOT NULL, instructions TEXT NOT NULL,
      input TEXT NOT NULL, output TEXT, error TEXT, slot INTEGER,
      created_at TEXT NOT NULL, claimed_at TEXT, completed_at TEXT
    );
    CREATE INDEX IF NOT EXISTS claude_tasks_status ON claude_tasks(status);
    """,
)


class TaskError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _row(r: sqlite3.Row) -> ClaudeTask:
    d = dict(r)
    return ClaudeTask(
        id=d["id"], episode_id=d["episode_id"], stage=d["stage"], kind=d["kind"], status=d["status"],
        instructions=d["instructions"], input=json.loads(d["input"]),
        output=json.loads(d["output"]) if d["output"] else None, created_at=d["created_at"],
        claimed_at=d["claimed_at"], completed_at=d["completed_at"],
    )


class ClaudeQueue:
    def __init__(self, conn: sqlite3.Connection, log: EventLog):
        self.conn, self.log = conn, log

    # ---- create / read ----------------------------------------------------------
    def create(self, *, episode_id: str, stage: str, kind: str, instructions: str,
               input: dict[str, Any] | None = None, key: str | None = None,
               agent: str | None = None) -> tuple[ClaudeTask, bool]:
        """Create a task, or return the existing one with the same key. Returns (task, created)."""
        if key:
            existing = self.by_key(key)
            if existing:
                return existing, False
        tid = str(ULID())
        self.conn.execute(
            "INSERT INTO claude_tasks (id, key, episode_id, stage, kind, agent, status, instructions, input, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, key, episode_id, stage, kind, agent, "pending", instructions, json.dumps(input or {}), now_iso()),
        )
        self.log.emit("claude.task_created", actor="system", episode_id=episode_id, stage=stage,
                      summary=f"Claude task {kind} for {stage}" + (f" ({agent})" if agent else ""),
                      payload={"task_id": tid, "kind": kind, "agent": agent})
        return self.get(tid), True

    def get(self, task_id: str) -> ClaudeTask:
        r = self.conn.execute("SELECT * FROM claude_tasks WHERE id = ?", (task_id,)).fetchone()
        if not r:
            raise TaskError("not_found", f"no Claude task {task_id}")
        return _row(r)

    def agent(self, task_id: str) -> str | None:
        r = self.conn.execute("SELECT agent FROM claude_tasks WHERE id = ?", (task_id,)).fetchone()
        return r["agent"] if r else None

    def by_key(self, key: str) -> ClaudeTask | None:
        r = self.conn.execute("SELECT * FROM claude_tasks WHERE key = ?", (key,)).fetchone()
        return _row(r) if r else None

    def list(self, status: str | None = None, episode_id: str | None = None) -> list[ClaudeTask]:
        q, args = "SELECT * FROM claude_tasks WHERE 1=1", []
        if status:
            q += " AND status = ?"; args.append(status)
        if episode_id:
            q += " AND episode_id = ?"; args.append(episode_id)
        return [_row(r) for r in self.conn.execute(q + " ORDER BY rowid", args)]

    def next_pending(self) -> ClaudeTask | None:
        """Oldest pending task whose episode has no task claimed right now (§23.2)."""
        r = self.conn.execute(
            "SELECT * FROM claude_tasks t WHERE status = 'pending' AND NOT EXISTS ("
            " SELECT 1 FROM claude_tasks c WHERE c.episode_id = t.episode_id AND c.status = 'claimed')"
            " ORDER BY rowid LIMIT 1").fetchone()
        return _row(r) if r else None

    def claimed_by_slot(self, slot: int) -> ClaudeTask | None:
        r = self.conn.execute("SELECT * FROM claude_tasks WHERE status = 'claimed' AND slot = ? ORDER BY rowid LIMIT 1",
                              (slot,)).fetchone()
        return _row(r) if r else None

    # ---- lifecycle ----------------------------------------------------------------
    def claim(self, task_id: str | None = None, *, slot: int | None = None) -> ClaudeTask | None:
        task = self.get(task_id) if task_id else self.next_pending()
        if task is None:
            return None
        if task.status != "pending":
            raise TaskError("bad_state", f"task {task.id} is {task.status}, not pending")
        cur = self.conn.execute("UPDATE claude_tasks SET status='claimed', claimed_at=?, slot=? WHERE id=? AND status='pending'",
                                (now_iso(), slot, task.id))
        if cur.rowcount != 1:  # another worker won the race
            raise TaskError("bad_state", f"task {task.id} was claimed by another worker")
        self.log.emit("claude.task_claimed", actor="claude", episode_id=task.episode_id, stage=task.stage,
                      summary=f"Claude took task {task.kind} for {task.stage}" + (f" (slot {slot})" if slot else ""),
                      payload={"task_id": task.id, "kind": task.kind, "slot": slot})
        return self.get(task.id)

    def complete(self, task_id: str, output: dict[str, Any]) -> ClaudeTask:
        task = self.get(task_id)
        if task.status in ("done", "failed"):
            raise TaskError("bad_state", f"task {task_id} is already {task.status}")
        if not isinstance(output, dict):
            raise TaskError("bad_output", "task output must be a JSON object")
        self.conn.execute("UPDATE claude_tasks SET status='done', output=?, completed_at=? WHERE id=?",
                          (json.dumps(output), now_iso(), task_id))
        self.log.emit("claude.task_completed", actor="claude", episode_id=task.episode_id, stage=task.stage,
                      summary=f"Claude finished task {task.kind} for {task.stage}",
                      payload={"task_id": task_id, "kind": task.kind})
        return self.get(task_id)

    def reject(self, task_id: str, error: str) -> ClaudeTask:
        """Mark a done task's output as invalid (schema check failed); the node asks again."""
        self.conn.execute("UPDATE claude_tasks SET status='failed', error=? WHERE id=?", (error[:4000], task_id))
        return self.get(task_id)

    def error(self, task_id: str) -> str | None:
        r = self.conn.execute("SELECT error FROM claude_tasks WHERE id = ?", (task_id,)).fetchone()
        return r["error"] if r else None
