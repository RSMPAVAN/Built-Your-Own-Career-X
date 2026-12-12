"""Scheduler: one asyncio semaphore per pool over the SQLite job queue (spec §23.1–23.2).

Runs inside the FastAPI process. Slots come from `.env` (`SLOTS_CLAUDE=2`, `SLOTS_MAC_HEAVY=1`,
`SLOTS_MAC_LIGHT=2`, `SLOTS_GPU=1`). Priority order is the queue's (paid client deadline ->
release-tracker date -> oldest episode). The queue itself enforces max 1 GPU batch and
1 Claude task per episode at a time. A GPU job that would push today's spend over the cap
is deferred to the next IST day instead of started.

Handlers are plain callables `handler(job, ctx) -> dict | None` (sync handlers run in a
thread so they never block the event loop) or async functions. A handler that raises is
retried with backoff until `max_attempts`; a worker that dies loses its lease and the job
is retried by the next claim.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import socket
from dataclasses import dataclass, field
from typing import Any, Callable

from navura_core.contract import Slot
from navura_core.cost_ledger import CostLedger, next_ist_midnight_utc
from navura_core.jobs import POOLS, Job, JobQueue, LeaseLost, _iso
from navura_core.security import env_int, load_env

log = logging.getLogger("navura.scheduler")

DEFAULT_SLOTS = {"claude": 2, "mac_heavy": 1, "mac_light": 2, "gpu": 1}

Handler = Callable[[Job, "JobContext"], Any]


def slots_from_env(env: dict[str, str] | None = None) -> dict[str, int]:
    env = load_env() if env is None else env
    return {p: max(0, env_int(env, f"SLOTS_{p.upper()}", d)) for p, d in DEFAULT_SLOTS.items()}


@dataclass
class JobContext:
    job: Job
    worker: str
    queue: JobQueue
    lease_s: float
    extra: dict[str, Any] = field(default_factory=dict)

    def heartbeat(self) -> None:
        self.queue.heartbeat(self.job.id, self.worker, self.lease_s)


class Scheduler:
    def __init__(self, queue: JobQueue, handlers: dict[str, Handler], *,
                 slots: dict[str, int] | None = None, ledger: CostLedger | None = None,
                 lease_s: float = 60.0, poll_s: float = 0.5, retry_backoff_s: float = 5.0,
                 worker_prefix: str | None = None,
                 on_event: Callable[[str, Job, dict[str, Any]], None] | None = None):
        self.queue = queue
        self.handlers = dict(handlers)
        self.slots = {**DEFAULT_SLOTS, **(slots if slots is not None else slots_from_env())}
        self.ledger = ledger
        self.lease_s = lease_s
        self.poll_s = poll_s
        self.retry_backoff_s = retry_backoff_s
        self.worker_prefix = worker_prefix or f"{socket.gethostname()}:{os.getpid()}"
        self.on_event = on_event
        self._sems = {p: asyncio.Semaphore(n) for p, n in self.slots.items() if n > 0}
        self._running: dict[str, asyncio.Task] = {}
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._n = 0

    # ---- public --------------------------------------------------------------------

    def register(self, kind: str, handler: Handler) -> None:
        self.handlers[kind] = handler

    def wake(self) -> None:
        self._wake.set()

    def slot_status(self) -> dict[str, Slot]:
        counts = self.queue.counts()
        return {p: Slot(used=counts.get(p, {}).get("leased", 0), total=self.slots.get(p, 0),
                        queue=counts.get(p, {}).get("queued", 0))
                for p in POOLS}

    async def run(self) -> None:
        """Main loop until `stop()`; restart-safe (orphaned leases are handed back first)."""
        n = self.queue.requeue_orphans(live_workers=set())
        if n:
            log.info("requeued %d orphaned jobs", n)
        while not self._stop.is_set():
            started = await self.tick()
            if not started:
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=self.poll_s)
                except asyncio.TimeoutError:
                    pass
        if self._running:
            await asyncio.gather(*self._running.values(), return_exceptions=True)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    async def drain(self, timeout: float = 30.0) -> None:
        """Test helper: run until nothing is queued or running, then stop."""
        loop = asyncio.create_task(self.run())
        try:
            deadline = asyncio.get_running_loop().time() + timeout
            while True:
                await asyncio.sleep(self.poll_s / 2)
                counts = self.queue.counts()
                pending = sum(c["queued"] + c["leased"] for c in counts.values())
                if not pending and not self._running:
                    break
                if asyncio.get_running_loop().time() > deadline:
                    raise TimeoutError(f"scheduler did not drain: {counts}")
        finally:
            self.stop()
            await loop

    async def tick(self) -> int:
        """Start as many jobs as free slots allow. Returns how many started."""
        started = 0
        for pool, sem in self._sems.items():
            while not sem.locked():
                job = self._claim(pool)
                if job is None:
                    break
                await sem.acquire()
                task = asyncio.create_task(self._run_job(job, sem))
                self._running[job.id] = task
                started += 1
        return started

    # ---- internals -----------------------------------------------------------------

    def _worker_id(self) -> str:
        self._n += 1
        return f"{self.worker_prefix}:{self._n}"

    def _claim(self, pool: str) -> Job | None:
        deferred: list[Job] = []

        def accept(job: Job) -> bool:
            if job.kind not in self.handlers:
                return False
            if pool == "gpu" and self.ledger is not None and not self.ledger.gpu_allowed(job.estimate_usd):
                deferred.append(job)
                return False
            return True

        job = self.queue.claim(pool, self._worker_id(), lease_s=self.lease_s, accept=accept)
        for d in deferred:  # §23.2: over the cap -> queued for the next day
            self.queue.defer(d.id, _iso(next_ist_midnight_utc()), "spend cap: queued for tomorrow")
            self._emit("deferred", d, {"reason": "spend_cap"})
        return job

    def _emit(self, what: str, job: Job, extra: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(what, job, extra)
            except Exception:  # never break the scheduler for a log line
                log.exception("on_event failed")

    async def _run_job(self, job: Job, sem: asyncio.Semaphore) -> None:
        ctx = JobContext(job=job, worker=job.worker or "", queue=self.queue, lease_s=self.lease_s)
        beat = asyncio.create_task(self._heartbeat(ctx))
        try:
            self._emit("started", job, {})
            handler = self.handlers[job.kind]
            if inspect.iscoroutinefunction(handler):
                result = await handler(job, ctx)
            else:
                result = await asyncio.to_thread(handler, job, ctx)
                if inspect.isawaitable(result):
                    result = await result  # type: ignore[misc]
            self.queue.complete(job.id, ctx.worker, result if isinstance(result, dict) else None)
            self._emit("completed", job, {})
        except LeaseLost:
            log.warning("lease lost for job %s", job.id)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - every failure is recorded and retried
            backoff = self.retry_backoff_s * (2 ** max(0, job.attempts - 1))
            try:
                j = self.queue.fail(job.id, ctx.worker, f"{type(e).__name__}: {e}", backoff_s=backoff)
                self._emit("failed" if j.status == "failed" else "retry", j, {"error": str(e)[:300]})
            except LeaseLost:
                pass
        finally:
            beat.cancel()
            sem.release()
            self._running.pop(job.id, None)
            self._wake.set()

    async def _heartbeat(self, ctx: JobContext) -> None:
        try:
            while True:
                await asyncio.sleep(max(0.05, self.lease_s / 3))
                ctx.heartbeat()
        except (LeaseLost, asyncio.CancelledError):
            pass

