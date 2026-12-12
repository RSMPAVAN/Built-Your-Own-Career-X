"""Optional EventLog plumbing for media/voice helpers.

Every public helper takes `log: EventLog | None` (+ episode_id/stage) and reports through
here, so a run inside the graph lands on the timeline and plain function calls in tests
need no database.
"""

from __future__ import annotations

from typing import Any

from navura_core.events import EventLog


def emit(log: EventLog | None, summary: str, *, type: str = "stage.progress",
         episode_id: str | None = None, stage: str | None = None, status: str = "ok",
         artifacts: list[str] | None = None, duration_ms: int | None = None,
         actor: str = "system", **payload: Any) -> None:
    if log is None:
        return
    log.emit(type, actor=actor, summary=summary, status=status, episode_id=episode_id,
             stage=stage, payload=payload, artifacts=[str(a) for a in (artifacts or [])],
             duration_ms=duration_ms)
