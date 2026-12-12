"""Append-only event log (spec §14.3). Every module emits through here.

    from navura_core.events import EventLog
    log = EventLog(conn)
    log.emit("stage.progress", actor="system", summary="Research 3/10 sources", episode_id=eid, stage="research")
    with log.step(eid, "research") as ev:     # emits stage.started, then stage.completed or stage.failed
        ev.progress("fetched wikipedia")     # stage.progress
        ev.artifacts.append("episodes/<id>/factsheet.json")

Subscribers (SSE, Sheets mirror) register with `log.subscribe(callback)`; callbacks get
each Event after it is stored. Never put secrets in a payload.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

from ulid import ULID

from navura_core.contract import Event
from navura_core.db import register_schema
from navura_core.envfile import PROJECT_ROOT

MAX_PAYLOAD_BYTES = 32 * 1024

register_schema(
    "events",
    """
    CREATE TABLE IF NOT EXISTS events (
      id TEXT PRIMARY KEY, ts TEXT NOT NULL, episode_id TEXT, run_id TEXT, stage TEXT,
      type TEXT NOT NULL, actor TEXT NOT NULL, status TEXT NOT NULL, summary TEXT NOT NULL,
      payload TEXT NOT NULL, artifacts TEXT NOT NULL, duration_ms INTEGER, parent_id TEXT,
      correlation_id TEXT, versions TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS events_episode ON events(episode_id, id);
    CREATE INDEX IF NOT EXISTS events_type ON events(type, id);
    """,
)


def _git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=PROJECT_ROOT,
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


_GIT_SHA = _git_sha()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _row_to_event(r: sqlite3.Row) -> Event:
    d = dict(r)
    for k in ("payload", "versions"):
        d[k] = json.loads(d[k])
    d["artifacts"] = json.loads(d["artifacts"])
    return Event(**d)


class EventLog:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._subs: list[Callable[[Event], None]] = []

    def subscribe(self, cb: Callable[[Event], None]) -> Callable[[], None]:
        self._subs.append(cb)
        return lambda: self._subs.remove(cb)

    def emit(self, type: str, *, actor: str, summary: str, status: str = "ok",
             episode_id: str | None = None, stage: str | None = None, run_id: str | None = None,
             payload: dict[str, Any] | None = None, artifacts: list[str] | None = None,
             duration_ms: int | None = None, parent_id: str | None = None,
             correlation_id: str | None = None, versions: dict[str, str] | None = None) -> Event:
        payload = payload or {}
        raw = json.dumps(payload, default=str)
        if len(raw.encode()) > MAX_PAYLOAD_BYTES:
            payload = {"truncated": True, "bytes": len(raw.encode())}
            raw = json.dumps(payload)
        ev = Event(
            id=str(ULID()), ts=now_iso(), episode_id=episode_id, run_id=run_id, stage=stage,
            type=type, actor=actor, status=status, summary=summary, payload=payload,
            artifacts=artifacts or [], duration_ms=duration_ms, parent_id=parent_id,
            correlation_id=correlation_id, versions={"git_sha": _GIT_SHA, **(versions or {})},
        )
        self.conn.execute(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev.id, ev.ts, ev.episode_id, ev.run_id, ev.stage, ev.type, ev.actor, ev.status,
             ev.summary, raw, json.dumps(ev.artifacts), ev.duration_ms, ev.parent_id,
             ev.correlation_id, json.dumps(ev.versions)),
        )
        for cb in list(self._subs):
            try:
                cb(ev)
            except Exception:  # a broken subscriber never breaks the pipeline
                pass
        return ev

    def list(self, *, episode_id: str | None = None, since: str | None = None,
             type: str | None = None, limit: int = 200) -> list[Event]:
        q, args = "SELECT * FROM events WHERE 1=1", []
        if episode_id:
            q += " AND episode_id = ?"; args.append(episode_id)
        if since:  # by insert order: ULIDs made in the same millisecond don't sort in emit order
            q += " AND rowid > COALESCE((SELECT rowid FROM events WHERE id = ?), 0)"; args.append(since)
        if type:
            q += " AND type LIKE ?"; args.append(type.replace("*", "%"))
        q += " ORDER BY rowid DESC LIMIT ?"; args.append(limit)
        return [_row_to_event(r) for r in self.conn.execute(q, args)]

    def get(self, event_id: str) -> Event | None:
        r = self.conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return _row_to_event(r) if r else None

    @contextmanager
    def step(self, episode_id: str, stage: str, *, run_id: str | None = None) -> Iterator["_Step"]:
        start = time.monotonic()
        started = self.emit("stage.started", actor="system", summary=f"{stage} started",
                            episode_id=episode_id, stage=stage, run_id=run_id)
        s = _Step(self, episode_id, stage, run_id, started.id)
        try:
            yield s
        except Exception as e:
            self.emit("stage.failed", actor="system", status="error",
                      summary=f"{stage} failed: {type(e).__name__}: {str(e)[:200]}",
                      episode_id=episode_id, stage=stage, run_id=run_id, parent_id=started.id,
                      duration_ms=int((time.monotonic() - start) * 1000), artifacts=s.artifacts)
            raise
        self.emit("stage.completed", actor="system", summary=s.summary or f"{stage} completed",
                  episode_id=episode_id, stage=stage, run_id=run_id, parent_id=started.id,
                  duration_ms=int((time.monotonic() - start) * 1000), artifacts=s.artifacts)


class _Step:
    def __init__(self, log: EventLog, episode_id: str, stage: str, run_id: str | None, parent_id: str):
        self.log, self.episode_id, self.stage, self.run_id, self.parent_id = log, episode_id, stage, run_id, parent_id
        self.artifacts: list[str] = []
        self.summary: str | None = None

    def progress(self, summary: str, **payload: Any) -> Event:
        return self.log.emit("stage.progress", actor="system", summary=summary, episode_id=self.episode_id,
                             stage=self.stage, run_id=self.run_id, parent_id=self.parent_id, payload=payload)

    def emit(self, type: str, summary: str, *, actor: str = "system", **kw: Any) -> Event:
        return self.log.emit(type, actor=actor, summary=summary, episode_id=self.episode_id,
                             stage=self.stage, run_id=self.run_id, parent_id=self.parent_id, **kw)
