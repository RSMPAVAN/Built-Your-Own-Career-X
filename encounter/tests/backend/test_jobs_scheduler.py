"""Job queue leases, crash retry, restart-resume, pools, and the §23.5 M2 three-episode test."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from navura_core.artifacts import atomic_write_json, episode_dir, file_lock
from navura_core.cost_ledger import CostLedger
from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.jobs import JobQueue, LeaseLost
from navura_core.scheduler import Scheduler, slots_from_env


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, s: float):
        self.t += timedelta(seconds=s)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "t.db"


def test_enqueue_idempotent_and_priority_order(db):
    q = JobQueue(connect(db))
    a = q.enqueue("render", "mac_heavy", episode_id="e1", idempotency_key="k1")
    assert q.enqueue("render", "mac_heavy", episode_id="e1", idempotency_key="k1").id == a.id
    q.enqueue("render", "mac_heavy", episode_id="e2", episode_created_at="2026-12-01T00:00:00Z")
    c = q.enqueue("render", "mac_heavy", episode_id="e3", priority=5)
    d = q.enqueue("render", "mac_heavy", episode_id="e4", deadline="2026-12-13")
    order = []
    while (j := q.claim("mac_heavy", "w")):
        order.append(j.episode_id)
        q.complete(j.id, "w")
    assert order[0] == c.episode_id and order[1] == d.episode_id and order[2] == "e2"
    with pytest.raises(ValueError):
        q.enqueue("x", "nope")


def test_lease_expiry_crash_retry_and_max_attempts(db):
    clock = Clock()
    q = JobQueue(connect(db), now=clock)
    j = q.enqueue("shot", "mac_light", max_attempts=2)
    a = q.claim("mac_light", "w1", lease_s=60)
    assert a.attempts == 1 and q.claim("mac_light", "w2") is None  # leased
    clock.advance(61)  # w1 crashed: lease ran out
    b = q.claim("mac_light", "w2", lease_s=60)
    assert b.id == j.id and b.attempts == 2 and b.worker == "w2"
    with pytest.raises(LeaseLost):
        q.complete(j.id, "w1", {})  # the dead worker can't finish it any more
    clock.advance(61)  # w2 also crashed on the last attempt
    assert q.claim("mac_light", "w3") is None
    assert q.get(j.id).status == "failed"


def test_heartbeat_keeps_lease_and_fail_requeues(db):
    clock = Clock()
    q = JobQueue(connect(db), now=clock)
    j = q.enqueue("shot", "mac_light", max_attempts=3)
    q.claim("mac_light", "w1", lease_s=60)
    clock.advance(50)
    q.heartbeat(j.id, "w1", 60)
    clock.advance(50)
    assert q.claim("mac_light", "w2") is None  # still held
    assert q.fail(j.id, "w1", "boom", backoff_s=30).status == "queued"
    assert q.claim("mac_light", "w2") is None  # backoff
    clock.advance(31)
    assert q.claim("mac_light", "w2").attempts == 2


def test_one_gpu_job_per_episode(db):
    q = JobQueue(connect(db))
    q.enqueue("gpu_batch", "gpu", episode_id="e1")
    q.enqueue("gpu_batch", "gpu", episode_id="e1")
    q.enqueue("gpu_batch", "gpu", episode_id="e2")
    a = q.claim("gpu", "w1")
    b = q.claim("gpu", "w2")
    assert {a.episode_id, b.episode_id} == {"e1", "e2"}
    assert q.claim("gpu", "w3") is None  # e1's second batch waits for its first


def test_restart_resume(db):
    """Server dies with jobs queued and one leased; a new process finishes all of them."""
    conn = connect(db)
    q = JobQueue(conn)
    ids = [q.enqueue("work", "mac_light", episode_id=f"e{i}").id for i in range(3)]
    q.claim("mac_light", "old-process:1", lease_s=3600)  # leased by a process that is gone
    conn.close()

    q2 = JobQueue(connect(db))
    done: list[str] = []
    sched = Scheduler(q2, {"work": lambda job, ctx: done.append(job.id) or {"ok": True}},
                      slots={"mac_light": 2}, poll_s=0.02)
    asyncio.run(sched.drain(timeout=10))
    assert sorted(done) == sorted(ids)
    assert all(q2.get(i).status == "done" for i in ids)


def test_slots_from_env():
    s = slots_from_env({"SLOTS_GPU": "2", "SLOTS_CLAUDE": "x"})
    assert s == {"claude": 2, "mac_heavy": 1, "mac_light": 2, "gpu": 2}


def test_pool_limits_respected(db):
    q = JobQueue(connect(db))
    active = {"mac_heavy": 0, "mac_light": 0}
    peak = {"mac_heavy": 0, "mac_light": 0}
    lock = threading.Lock()

    def work(job, ctx):
        with lock:
            active[job.pool] += 1
            peak[job.pool] = max(peak[job.pool], active[job.pool])
        time.sleep(0.05)
        with lock:
            active[job.pool] -= 1

    for i in range(6):
        q.enqueue("w", "mac_heavy", episode_id=f"e{i}")
        q.enqueue("w", "mac_light", episode_id=f"e{i}")
    sched = Scheduler(q, {"w": work}, slots={"mac_heavy": 1, "mac_light": 2}, poll_s=0.01)
    asyncio.run(sched.drain(timeout=10))
    assert peak == {"mac_heavy": 1, "mac_light": 2}


def test_spend_cap_defers_gpu_job(db):
    conn = connect(db)
    log = EventLog(conn)
    ledger = CostLedger(log, cap_usd=1.0)
    ledger.record_gpu("e1", provider="runpod", gpu_seconds=3600, usd_per_hour=0.9)  # $0.90 spent
    q = JobQueue(conn)
    j = q.enqueue("gpu_batch", "gpu", episode_id="e2", estimate_usd=0.5)
    ran: list[str] = []
    events: list[str] = []
    sched = Scheduler(q, {"gpu_batch": lambda job, ctx: ran.append(job.id)}, slots={"gpu": 1}, ledger=ledger,
                      poll_s=0.01, on_event=lambda what, job, extra: events.append(what))
    asyncio.run(sched.tick())
    assert ran == [] and "deferred" in events
    job = q.get(j.id)
    assert job.status == "queued" and job.run_after and job.attempts == 0  # tomorrow, no attempt used


# ---- §23.5 (M2): 3 stub episodes at once with SLOTS_GPU=1 --------------------------------


def test_three_episodes_gpu_take_turns_no_clashes_crash_retried(tmp_path):
    root = tmp_path
    conn = connect(root / "data" / "encounter.db")
    q = JobQueue(conn)
    eps = ["20261212-alpha", "20261212-bravo", "20261212-charlie"]
    timeline: list[tuple[str, str, float]] = []
    gpu_active = 0
    gpu_peak = 0
    lock = threading.Lock()
    crashed: set[str] = set()

    def gpu_batch(job, ctx):
        nonlocal gpu_active, gpu_peak
        eid = job.episode_id
        with lock:
            gpu_active += 1
            gpu_peak = max(gpu_peak, gpu_active)
            timeline.append(("start", eid, time.monotonic()))
        try:
            time.sleep(0.05)
            if eid == "20261212-bravo" and eid not in crashed:  # crash mid-job, once
                crashed.add(eid)
                partial = episode_dir(root, eid) / "clips" / "raw" / "shot_01.mp4.part"
                partial.parent.mkdir(parents=True, exist_ok=True)
                partial.write_bytes(b"half")
                raise RuntimeError("pod lost mid-job")
            out = episode_dir(root, eid) / "clips" / "raw" / "shot_01.mp4"
            from navura_core.artifacts import atomic_write_bytes

            atomic_write_bytes(out, f"clip of {eid}".encode())
            # shared library written through the file lock (§23.2 isolation)
            lib = root / "library" / "anchor_reactions" / "index.json"
            with file_lock(lib):
                idx = json.loads(lib.read_text()) if lib.exists() else {}
                time.sleep(0.01)
                idx[eid] = "shot_01"
                atomic_write_json(lib, idx)
            return {"out": str(out.relative_to(root))}
        finally:
            with lock:
                gpu_active -= 1
                timeline.append(("end", eid, time.monotonic()))

    def light(job, ctx):  # research/script work running alongside GPU work (pipelining)
        p = episode_dir(root, job.episode_id) / "script.json"
        atomic_write_json(p, {"episode": job.episode_id})

    for e in eps:
        q.enqueue("gpu_batch", "gpu", episode_id=e, idempotency_key=f"{e}:shots", max_attempts=3)
        q.enqueue("script", "mac_light", episode_id=e)
    sched = Scheduler(q, {"gpu_batch": gpu_batch, "script": light}, slots={"gpu": 1, "mac_light": 2},
                      poll_s=0.01, retry_backoff_s=0.01)
    asyncio.run(sched.drain(timeout=20))

    assert gpu_peak == 1  # GPU jobs take turns
    starts = [t for t in timeline if t[0] == "start"]
    assert len(starts) == 4 and {s[1] for s in starts} == set(eps)  # bravo ran twice
    for job in q.list(pool="gpu"):
        assert job.status == "done"
        if job.episode_id == "20261212-bravo":
            assert job.attempts == 2  # crashed once, retried once
    for e in eps:  # each episode wrote only its own files
        assert (episode_dir(root, e) / "clips" / "raw" / "shot_01.mp4").read_text() == f"clip of {e}"
        assert json.loads((episode_dir(root, e) / "script.json").read_text()) == {"episode": e}
    idx = json.loads((root / "library" / "anchor_reactions" / "index.json").read_text())
    assert idx == {e: "shot_01" for e in eps}  # no lost update in the shared library
    leftovers = [p for p in (root / "episodes").rglob("*") if p.name.endswith(".tmp")]
    assert leftovers == []


def test_restart_mid_gpu_job_is_retried(tmp_path):
    """A process dies while holding a GPU lease; the restarted scheduler finishes the job."""
    db = tmp_path / "t.db"
    q = JobQueue(connect(db))
    j = q.enqueue("gpu_batch", "gpu", episode_id="20261212-alpha")
    assert q.claim("gpu", "dead:1", lease_s=3600).attempts == 1
    q2 = JobQueue(connect(db))
    sched = Scheduler(q2, {"gpu_batch": lambda job, ctx: {"ok": 1}}, slots={"gpu": 1}, poll_s=0.01)
    asyncio.run(sched.drain(timeout=10))
    job = q2.get(j.id)
    assert job.status == "done" and job.attempts == 2


def test_async_handler_and_slot_status(db):
    q = JobQueue(connect(db))

    async def h(job, ctx):
        await asyncio.sleep(0.01)
        return {"ok": True}

    q.enqueue("a", "claude", episode_id="e1")
    sched = Scheduler(q, {"a": h}, slots={"claude": 2}, poll_s=0.01)
    assert sched.slot_status()["claude"].queue == 1 and sched.slot_status()["claude"].total == 2
    asyncio.run(sched.drain(timeout=5))
    assert q.list()[0].result == {"ok": True}
