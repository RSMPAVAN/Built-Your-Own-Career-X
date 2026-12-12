"""SQLite connection and migrations (spec §14.1, §23.2). Shared by every module.

Each module that owns tables registers its DDL with `register_schema(name, sql)`;
`connect()` applies every registered schema once (idempotent CREATE ... IF NOT EXISTS).
Owners: events -> navura_core.events; episodes, jobs -> backend; claude_tasks, gates,
manual_tasks -> agents/graph. LangGraph checkpoints use their own SqliteSaver tables.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from navura_core.envfile import PROJECT_ROOT

DEFAULT_DB = PROJECT_ROOT / "data" / "encounter.db"

_schemas: dict[str, str] = {}
_lock = threading.Lock()


def register_schema(name: str, sql: str) -> None:
    _schemas[name] = sql


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open the database with WAL, foreign keys and Row results; apply schemas."""
    db = Path(path) if path else DEFAULT_DB
    if str(db) != ":memory:":
        db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=30, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    with _lock:
        for sql in _schemas.values():
            conn.executescript(sql)
    return conn
