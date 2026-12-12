"""Episodes store (spec §7.1, §14.6, §23.3): the `episodes` table plus `episodes/<id>/brief.json`.

The graph (M3) updates stage/state through `set_stage()`; the API reads with `get()`/`list()`.
`cost_usd` comes from the cost ledger and `last_event` from the event log at read time.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from navura_core.artifacts import atomic_write_json, episode_dir
from navura_core.contract import GATES, STAGES, Brief, Episode, StageStatus
from navura_core.cost_ledger import IST
from navura_core.db import register_schema
from navura_core.events import _row_to_event, now_iso

register_schema(
    "episodes",
    """
    CREATE TABLE IF NOT EXISTS episodes (
      id TEXT PRIMARY KEY, guest_name TEXT NOT NULL, format TEXT NOT NULL DEFAULT 'classic_interview',
      stage TEXT NOT NULL, state TEXT NOT NULL, waiting_on TEXT, eta TEXT,
      priority INTEGER NOT NULL DEFAULT 0, deadline TEXT, release_date TEXT,
      stages TEXT NOT NULL, brief TEXT, transcript TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    """,
)

# Stage bar order (§14.2): nodes with their gates in between.
STAGE_BAR: list[str] = [
    "intake", "resolve_guest", "g1_brief", "research", "slices", "g2_slices", "script", "script_qa",
    "g3_script", "guest_look", "g4_guest_image", "voices", "g5_guest_voice", "studio_adapter",
    "g6_mood_props_outfit", "shot_plan", "g7_shot_list", "frames", "shot_gen", "qa", "g8_shot_picks",
    "assemble", "g9_rough_cut", "package", "g10_shorts_thumbs", "release",
]
assert set(STAGE_BAR) == set(STAGES) | set(GATES), "stage bar out of sync with the contract"

STATE_WAITING = {"waiting_owner": "owner", "waiting_claude": "claude", "waiting_gpu": "gpu"}


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return (s or "guest")[:60].strip("-")


class EpisodeNotFound(KeyError):
    pass


class EpisodeStore:
    def __init__(self, conn: sqlite3.Connection, root: Path):
        self.conn = conn
        self.root = Path(root)
        self._lock = threading.Lock()

    def _new_id(self, guest: str, now: datetime) -> str:
        base = f"{now.astimezone(IST).strftime('%Y%m%d')}-{slugify(guest)}"
        eid, n = base, 2
        while self.conn.execute("SELECT 1 FROM episodes WHERE id=?", (eid,)).fetchone() or \
                (self.root / "episodes" / eid).exists():
            eid, n = f"{base}-{n}", n + 1
        return eid

    def create(self, brief: Brief, *, transcript: str | None = None, priority: int = 0,
               fmt: str = "classic_interview") -> Episode:
        guest = str(brief.guest_name.value or "").strip()
        if not guest:
            raise ValueError("guest_name is required")
        deadline = brief.deadline.value if brief.deadline.value else None
        release = brief.air_date.value if brief.air_date.value else None
        now = now_iso()
        stages = [StageStatus(stage=s, state="todo").model_dump() for s in STAGE_BAR]
        with self._lock:
            eid = self._new_id(guest, datetime.now(timezone.utc))
            d = episode_dir(self.root, eid)
            d.mkdir(parents=True, exist_ok=False)
            atomic_write_json(d / "brief.json", brief.model_dump())
            if transcript:
                atomic_write_json(d / "brief_transcript.json", {"text": transcript})
            self.conn.execute(
                "INSERT INTO episodes (id, guest_name, format, stage, state, priority, deadline, release_date,"
                " stages, brief, transcript, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (eid, guest, fmt, "intake", "todo", priority, str(deadline) if deadline else None,
                 str(release) if release else None, json.dumps(stages), brief.model_dump_json(),
                 transcript, now, now))
        return self.get(eid)

    def _from_row(self, r: sqlite3.Row) -> Episode:
        cost = 0.0
        for (p,) in self.conn.execute(
                "SELECT payload FROM events WHERE episode_id=? AND type LIKE 'cost.%'", (r["id"],)):
            try:
                cost += float(json.loads(p).get("usd") or 0)
            except (ValueError, TypeError):
                pass
        le = self.conn.execute("SELECT * FROM events WHERE episode_id=? ORDER BY rowid DESC LIMIT 1",
                               (r["id"],)).fetchone()
        return Episode(
            id=r["id"], guest_name=r["guest_name"], format=r["format"], stage=r["stage"], state=r["state"],
            waiting_on=r["waiting_on"], eta=r["eta"], priority=r["priority"], created_at=r["created_at"],
            updated_at=r["updated_at"], stages=[StageStatus(**s) for s in json.loads(r["stages"])],
            last_event=_row_to_event(le) if le else None, cost_usd=round(cost, 4),
            brief=Brief.model_validate_json(r["brief"]) if r["brief"] else None)

    def get(self, episode_id: str) -> Episode:
        r = self.conn.execute("SELECT * FROM episodes WHERE id=?", (episode_id,)).fetchone()
        if not r:
            raise EpisodeNotFound(episode_id)
        return self._from_row(r)

    def exists(self, episode_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM episodes WHERE id=?", (episode_id,)).fetchone() is not None

    def list(self) -> list[Episode]:
        rows = self.conn.execute(
            "SELECT * FROM episodes ORDER BY priority DESC, COALESCE(deadline,'9999'),"
            " COALESCE(release_date,'9999'), created_at").fetchall()
        return [self._from_row(r) for r in rows]

    def set_stage(self, episode_id: str, stage: str, state: str, *, eta: str | None = None) -> Episode:
        """Move the episode to `stage` with `state`; earlier bar entries become done."""
        if stage not in STAGE_BAR:
            raise ValueError(f"unknown stage {stage!r}")
        with self._lock:
            r = self.conn.execute("SELECT stages FROM episodes WHERE id=?", (episode_id,)).fetchone()
            if not r:
                raise EpisodeNotFound(episode_id)
            idx = STAGE_BAR.index(stage)
            bar = json.loads(r["stages"])
            for i, s in enumerate(bar):
                if i < idx and s["state"] != "failed":
                    s["state"] = "done"
                elif i == idx:
                    s["state"] = state
            self.conn.execute(
                "UPDATE episodes SET stage=?, state=?, waiting_on=?, eta=?, stages=?, updated_at=? WHERE id=?",
                (stage, state, STATE_WAITING.get(state), eta, json.dumps(bar), now_iso(), episode_id))
        return self.get(episode_id)

    def set_priority(self, episode_id: str, priority: int) -> None:
        self.conn.execute("UPDATE episodes SET priority=?, updated_at=? WHERE id=?",
                          (priority, now_iso(), episode_id))

    def created_at(self, episode_id: str) -> str | None:
        r = self.conn.execute("SELECT created_at FROM episodes WHERE id=?", (episode_id,)).fetchone()
        return r["created_at"] if r else None
