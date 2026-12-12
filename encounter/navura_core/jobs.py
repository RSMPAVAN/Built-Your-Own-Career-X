"""Job queue in SQLite with leases (spec §23.2). No Redis, no Celery.

A worker takes a job by setting a lease (`lease_until`). If the worker crashes, the
lease runs out and the next `claim()` hands the job out again (attempts + 1), until
`max_attempts`. `idempotency_key` makes enqueue safe to repeat.

Statuses: queued -> leased -> done | failed (queued again on retry; `run_after` delays it).
Order: priority DESC (paid client deadline is encoded as priority by the caller), then
deadline, then release-tracker date, then the oldest episode, then the oldest job.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ulid import ULID

from navura_core.db import register_schema

POOLS = ("claude", "mac_heavy", "mac_light", "gpu")
ONE_PER_EPISODE = frozenset({"gpu", "claude"})  # §23.2: max 1 GPU batch + 1 Claude task per episode

register_schema(
    "jobs",
    """
    CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY, episode_id TEXT, kind TEXT NOT NULL, pool TEXT NOT NULL,
      priority INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'queued',
      attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
      lease_until TEXT, worker TEXT, idempotency_key TEXT UNIQUE,
      payload TEXT NOT NULL DEFAULT '{}', result TEXT, error TEXT,
      deadline TEXT, release_date TEXT, episode_created_at TEXT,
      estimate_usd REAL NOT NULL DEFAULT 0, run_after TEXT,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS jobs_pool_status ON jobs(pool, status);
    CREATE INDEX IF NOT EXISTS jobs_episode ON jobs(episode_id, pool, status);
    """,
)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class Job:
    id: str
    episode_id: str | None
    kind: str
    pool: str
    priority: int
    status: str
    attempts: int
    max_attempts: int
    lease_until: str | None
    worker: str | None
    idempotency_key: str | None
    payload: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str | None = None
    deadline: str | None = None
    release_date: str | None = None
    episode_created_at: str | None = None
    estimate_usd: float = 0.0
    run_after: str | None = None
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, r: sqlite3.Row) -> "Job":
        d = dict(r)
        d["payload"] = json.loads(d["payload"] or "{}")
        d["result"] = json.loads(d["result"]) if d["result"] else None
        return cls(**d)


class LeaseLost(RuntimeError):
    """The job's lease expired or another worker holds it now."""


class JobQueue:
    def __init__(self, conn: sqlite3.Connection, now: Callable[[], datetime] | None = None):
        self.conn = conn
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()  # one connection shared by threads: serialise our transactions

    def now(self) -> str:
        return _iso(self._now())

    # ---- writes ------------------------------------------------------------------

    def enqueue(self, kind: str, pool: str, *, episode_id: str | None = None, priority: int = 0,
                payload: dict[str, Any] | None = None, idempotency_key: str | None = None,
                max_attempts: int = 3, deadline: str | None = None, release_date: str | None = None,
                episode_created_at: str | None = None, estimate_usd: float = 0.0,
                run_after: str | None = None) -> Job:
        if pool not in POOLS:
            raise ValueError(f"unknown pool {pool!r}; one of {POOLS}")
        now = self.now()
        with self._lock:
            if idempotency_key:
                r = self.conn.execute("SELECT * FROM jobs WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
                if r:
                    return Job.from_row(r)
            jid = str(ULID())
            self.conn.execute(
                "INSERT INTO jobs (id, episode_id, kind, pool, priority, status, attempts, max_attempts,"
                " idempotency_key, payload, deadline, release_date, episode_created_at, estimate_usd,"
                " run_after, created_at, updated_at) VALUES (?,?,?,?,?,'queued',0,?,?,?,?,?,?,?,?,?,?)",
                (jid, episode_id, kind, pool, priority, max_attempts, idempotency_key,
                 json.dumps(payload or {}), deadline, release_date, episode_created_at or now,
                 estimate_usd, run_after, now, now),
            )
        return self.get(jid)  # type: ignore[return-value]

    def claim(self, pool: str, worker: str, *, lease_s: float = 60.0,
              accept: Callable[[Job], bool] | None = None) -> Job | None:
        """Lease the next runnable job in `pool` (queued, or leased with an expired lease).

        `accept(job)` may veto a candidate (for example the spend cap); vetoed jobs stay queued.
        """
        now = self.now()
        until = _iso(self._now() + timedelta(seconds=lease_s))
        per_episode = pool in ONE_PER_EPISODE
        q = (
            "SELECT * FROM jobs j WHERE j.pool = ? AND j.attempts < j.max_attempts AND ("
            " j.status = 'queued' OR (j.status = 'leased' AND j.lease_until < ?))"
            " AND (j.run_after IS NULL OR j.run_after <= ?)"
        )
        args: list[Any] = [pool, now, now]
        if per_episode:
            q += (" AND (j.episode_id IS NULL OR NOT EXISTS (SELECT 1 FROM jobs o WHERE o.pool = j.pool"
                  " AND o.episode_id = j.episode_id AND o.id != j.id AND o.status = 'leased'"
                  " AND o.lease_until >= ?))")
            args.append(now)
        q += (" ORDER BY j.priority DESC, COALESCE(j.deadline, '9999') ASC,"
              " COALESCE(j.release_date, '9999') ASC, j.episode_created_at ASC, j.id ASC")
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                # A lease that ran out on the last attempt: the job is failed, not stuck.
                self.conn.execute(
                    "UPDATE jobs SET status='failed', worker=NULL, lease_until=NULL, updated_at=?,"
                    " error=COALESCE(error, 'lease expired on the last attempt')"
                    " WHERE pool=? AND status='leased' AND lease_until < ? AND attempts >= max_attempts",
                    (now, pool, now))
                chosen = None
                for r in self.conn.execute(q, args).fetchall():
                    job = Job.from_row(r)
                    if accept is None or accept(job):
                        chosen = job
                        break
                if chosen is None:
                    self.conn.execute("COMMIT")
                    return None
                self.conn.execute(
                    "UPDATE jobs SET status='leased', worker=?, lease_until=?, attempts=attempts+1,"
                    " updated_at=? WHERE id=?", (worker, until, now, chosen.id))
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
        return self.get(chosen.id)

    def _owned(self, job_id: str, worker: str) -> None:
        r = self.conn.execute("SELECT worker, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not r or r["worker"] != worker or r["status"] != "leased":
            raise LeaseLost(job_id)

    def heartbeat(self, job_id: str, worker: str, lease_s: float = 60.0) -> None:
        with self._lock:
            self._owned(job_id, worker)
            self.conn.execute("UPDATE jobs SET lease_until=?, updated_at=? WHERE id=?",
                              (_iso(self._now() + timedelta(seconds=lease_s)), self.now(), job_id))

    def complete(self, job_id: str, worker: str, result: dict[str, Any] | None = None) -> Job:
        with self._lock:
            self._owned(job_id, worker)
            self.conn.execute(
                "UPDATE jobs SET status='done', result=?, lease_until=NULL, error=NULL, updated_at=? WHERE id=?",
                (json.dumps(result or {}), self.now(), job_id))
        return self.get(job_id)  # type: ignore[return-value]

    def fail(self, job_id: str, worker: str, error: str, *, retry: bool = True,
             backoff_s: float = 0.0) -> Job:
        """Record a failure; requeue unless attempts are used up or `retry` is False."""
        with self._lock:
            self._owned(job_id, worker)
            r = self.conn.execute("SELECT attempts, max_attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
            again = retry and r["attempts"] < r["max_attempts"]
            run_after = _iso(self._now() + timedelta(seconds=backoff_s)) if again and backoff_s else None
            self.conn.execute(
                "UPDATE jobs SET status=?, error=?, worker=NULL, lease_until=NULL, run_after=?,"
                " updated_at=? WHERE id=?",
                ("queued" if again else "failed", error[:2000], run_after, self.now(), job_id))
        return self.get(job_id)  # type: ignore[return-value]

    def defer(self, job_id: str, run_after: str, reason: str = "") -> Job:
        """Put a queued or own-leased job back, not before `run_after` (does not use an attempt)."""
        with self._lock:
            self.conn.execute(
                "UPDATE jobs SET status='queued', worker=NULL, lease_until=NULL, run_after=?,"
                " attempts=CASE WHEN status='leased' AND attempts>0 THEN attempts-1 ELSE attempts END,"
                " error=?, updated_at=? WHERE id=?", (run_after, reason or None, self.now(), job_id))
        return self.get(job_id)  # type: ignore[return-value]

    def requeue_orphans(self, live_workers: set[str] | None = None) -> int:
        """On start-up (single scheduler process): hand back jobs leased by workers that are gone."""
        live = live_workers or set()
        with self._lock:
            rows = self.conn.execute("SELECT id, worker FROM jobs WHERE status='leased'").fetchall()
            n = 0
            for r in rows:
                if r["worker"] not in live:
                    self.conn.execute(
                        "UPDATE jobs SET status='queued', worker=NULL, lease_until=NULL, updated_at=? WHERE id=?",
                        (self.now(), r["id"]))
                    n += 1
        return n

    # ---- reads -------------------------------------------------------------------

    def get(self, job_id: str) -> Job | None:
        r = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return Job.from_row(r) if r else None

    def list(self, *, pool: str | None = None, status: str | None = None,
             episode_id: str | None = None) -> list[Job]:
        q, args = "SELECT * FROM jobs WHERE 1=1", []
        for col, val in (("pool", pool), ("status", status), ("episode_id", episode_id)):
            if val:
                q += f" AND {col} = ?"
                args.append(val)
        return [Job.from_row(r) for r in self.conn.execute(q + " ORDER BY id", args)]

    def counts(self) -> dict[str, dict[str, int]]:
        """{pool: {"leased": n, "queued": n}} with expired leases counted as queued."""
        now = self.now()
        out = {p: {"leased": 0, "queued": 0} for p in POOLS}
        for r in self.conn.execute("SELECT pool, status, lease_until FROM jobs WHERE status IN ('queued','leased')"):
            key = "leased" if r["status"] == "leased" and (r["lease_until"] or "") >= now else "queued"
            out.setdefault(r["pool"], {"leased": 0, "queued": 0})[key] += 1
        return out
