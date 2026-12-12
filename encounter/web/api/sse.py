"""Live event feed (spec §14.4): `/api/events/stream`.

Resumes after `Last-Event-ID`. The cursor is the SQLite rowid (insertion order), not the
ULID text, because ULIDs made in the same millisecond do not sort in emit order. Other
processes (the CLI, Claude workers) write to the same database, so the stream polls it.
"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator

from fastapi import Request

from navura_core.events import _row_to_event


def _cursor_for(conn: Any, last_event_id: str | None, episode_id: str | None) -> int:
    if last_event_id:
        r = conn.execute("SELECT rowid FROM events WHERE id=?", (last_event_id,)).fetchone()
        if r:
            return int(r[0])
        # unknown id (e.g. from another database): resume by id order as a best effort
        r = conn.execute("SELECT MAX(rowid) FROM events WHERE id <= ?", (last_event_id,)).fetchone()
        return int(r[0] or 0)
    r = conn.execute("SELECT MAX(rowid) FROM events").fetchone()  # new events only
    return int(r[0] or 0)


def fetch_after(conn: Any, cursor: int, episode_id: str | None, limit: int = 500) -> list[tuple[int, Any]]:
    q, a = "SELECT rowid AS _rowid, * FROM events WHERE rowid > ?", [cursor]
    if episode_id:
        q += " AND episode_id = ?"
        a.append(episode_id)
    rows = conn.execute(q + " ORDER BY rowid LIMIT ?", a + [limit]).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        rid = d.pop("_rowid")
        out.append((rid, d))
    return out


async def event_stream(core: Any, request: Request, *, episode_id: str | None,
                       last_event_id: str | None) -> AsyncIterator[dict]:
    s = core.settings
    cursor = _cursor_for(core.conn, last_event_id, episode_id)
    idle = 0.0
    while True:
        if await request.is_disconnected():
            return
        batch = fetch_after(core.conn, cursor, episode_id)
        for rid, d in batch:
            cursor = rid
            ev = _row_to_event(d)
            yield {"event": "event", "id": ev.id, "data": ev.model_dump_json()}
        if batch:
            idle = 0.0
            continue
        if s.sse_close_after_idle_s is not None and idle >= s.sse_close_after_idle_s:
            return
        await asyncio.sleep(s.sse_poll_s)
        idle += s.sse_poll_s

