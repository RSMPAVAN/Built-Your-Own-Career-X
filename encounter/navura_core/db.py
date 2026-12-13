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


def apply_schemas(conn) -> None:
    """Create every registered table (IF NOT EXISTS). For a connection opened before a module
    registered its schema (e.g. the API's shared connection, opened before the graph imports)."""
    with _lock:
        for sql in list(_schemas.values()):
            conn.executescript(sql)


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


class _Result:
    """A finished statement: rows already fetched, so no cursor is shared between threads."""

    def __init__(self, cur: sqlite3.Cursor, rows: list):
        self._rows = rows
        self._i = 0
        self.rowcount = cur.rowcount
        self.lastrowid = cur.lastrowid
        self.description = cur.description

    def fetchone(self):
        if self._i >= len(self._rows):
            return None
        r = self._rows[self._i]
        self._i += 1
        return r

    def fetchall(self) -> list:
        rest, self._i = self._rows[self._i:], len(self._rows)
        return rest

    def __iter__(self):
        return iter(self.fetchall())


class SharedConnection:
    """One SQLite connection for a whole process (API handlers, scheduler workers, the graph,
    the SSE stream). Every statement runs under one re-entrant lock and its rows are fetched
    at once. A thread that runs BEGIN keeps the lock until its COMMIT/ROLLBACK, so another
    thread's insert can never land inside (or be rolled back with) someone else's transaction."""

    def __init__(self, conn: sqlite3.Connection):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_lock", threading.RLock())
        object.__setattr__(self, "_tx", threading.local())

    def execute(self, sql: str, params=()) -> _Result:
        head = sql.lstrip()[:8].upper()
        if head.startswith("BEGIN"):
            self._lock.acquire()
            try:
                cur = self._conn.execute(sql, params)
            except BaseException:
                self._lock.release()
                raise
            self._tx.depth = getattr(self._tx, "depth", 0) + 1
            return _Result(cur, [])
        try:
            with self._lock:
                cur = self._conn.execute(sql, params)
                return _Result(cur, cur.fetchall() if cur.description else [])
        finally:
            if head.startswith(("COMMIT", "ROLLBACK", "END")) and getattr(self._tx, "depth", 0) > 0:
                self._tx.depth -= 1
                self._lock.release()

    def executescript(self, sql: str):
        with self._lock:
            return self._conn.executescript(sql)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @property
    def raw(self) -> sqlite3.Connection:
        return self._conn

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

    def __setattr__(self, name: str, value) -> None:
        setattr(self._conn, name, value)


def connect_shared(path: Path | str | None = None) -> SharedConnection:
    """`connect()` wrapped for use by every thread of one process (see SharedConnection)."""
    return SharedConnection(connect(path))
