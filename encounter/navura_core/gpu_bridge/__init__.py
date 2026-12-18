"""GPU bridge (spec §10, §17): RunPod first, Kaggle fallback, one interface.

    bridge = GpuBridge(log, [RunPodProvider.from_env(env), KaggleProvider.from_env(env)], ledger)
    result = bridge.run_job(job)              # submit -> poll -> fetch -> stop pod -> cost.gpu
    bridge.watchdog_tick()                    # every minute: idle 10 min or cap reached -> stop
    bridge.stop_all()                         # kill switch (`enc gpu stop-all`)

Rules: the next provider is used when one has no GPU free / no credit / no quota
(ProviderUnavailable) or fails twice. One episode = one provider (sticky), unless the
whole job is re-run elsewhere after two failures (§17). A job above the remaining daily
cap is refused (SpendCapReached) so the scheduler can queue it for tomorrow.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from navura_core.contract import Pod
from navura_core.cost_ledger import CostLedger, SpendCapReached
from navura_core.db import register_schema
from navura_core.events import EventLog, now_iso
from navura_core.gpu_bridge.base import (GpuItem, GpuJob, GpuProvider, Handle, PodInfo, PollResult,
                                         ProviderFailed, ProviderUnavailable)
from navura_core.gpu_bridge.kaggle_provider import KaggleProvider
from navura_core.gpu_bridge.runpod_provider import RunPodProvider

__all__ = ["GpuBridge", "GpuJob", "GpuItem", "Handle", "PodInfo", "PollResult", "ProviderFailed",
           "ProviderUnavailable", "RunPodProvider", "KaggleProvider", "SpendCapReached", "IDLE_LIMIT_S",
           "providers_from_env"]

IDLE_LIMIT_S = 600  # §10 watchdog: any pod idle for 10 minutes is stopped
MAX_FAILURES_PER_PROVIDER = 2

register_schema(
    "gpu_bridge",
    """
    CREATE TABLE IF NOT EXISTS gpu_pods (
      id TEXT PRIMARY KEY, provider TEXT NOT NULL, gpu TEXT NOT NULL DEFAULT '',
      episode_id TEXT, job_id TEXT, started_at TEXT NOT NULL, last_activity TEXT NOT NULL,
      usd_per_hour REAL NOT NULL DEFAULT 0, busy INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS gpu_episode_provider (
      episode_id TEXT PRIMARY KEY, provider TEXT NOT NULL, set_at TEXT NOT NULL
    );
    """,
)


def providers_from_env(env: dict[str, str]) -> list[GpuProvider]:
    order = [p.strip() for p in (env.get("GPU_PROVIDER_ORDER") or "runpod,kaggle").split(",") if p.strip()]
    make = {"runpod": RunPodProvider.from_env, "kaggle": KaggleProvider.from_env}
    return [make[p](env) for p in order if p in make]


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


@dataclass
class JobResult:
    provider: str
    files: list[Path]
    gpu_seconds: float
    usd: float
    attempts: dict[str, int] = field(default_factory=dict)


def keep_awake():
    """macOS: hold off idle sleep while a GPU job runs (`caffeinate -i`, ends with this process).

    Returns the Popen to terminate, or None off macOS / when caffeinate is missing.
    """
    import os
    import shutil
    import subprocess
    import sys
    if sys.platform != "darwin" or not shutil.which("caffeinate") or os.environ.get("ENC_NO_CAFFEINATE"):
        return None
    return subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class GpuBridge:
    def __init__(self, log: EventLog, providers: list[GpuProvider], ledger: CostLedger, *,
                 poll_s: float = 15.0, timeout_s: float = 12 * 3600, stall_s: float = 3600.0,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], datetime] | None = None, monotonic: Callable[[], float] = time.monotonic):
        self.log = log
        self.conn: sqlite3.Connection = log.conn
        self.providers = providers
        self.ledger = ledger
        self.poll_s = poll_s
        self.stall_s = stall_s  # no new progress line for this long: the pod is stuck, stop paying for it
        self.timeout_s = timeout_s
        self.sleep = sleep
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.monotonic = monotonic
        self._lock = threading.Lock()

    # ---- provider choice -------------------------------------------------------------

    def provider(self, name: str) -> GpuProvider | None:
        return next((p for p in self.providers if p.name == name), None)

    def sticky_provider(self, episode_id: str | None) -> str | None:
        if not episode_id:
            return None
        r = self.conn.execute("SELECT provider FROM gpu_episode_provider WHERE episode_id=?", (episode_id,)).fetchone()
        return r["provider"] if r else None

    def _set_sticky(self, episode_id: str | None, provider: str) -> None:
        if episode_id:
            self.conn.execute("INSERT INTO gpu_episode_provider VALUES (?,?,?) ON CONFLICT(episode_id)"
                              " DO UPDATE SET provider=excluded.provider, set_at=excluded.set_at",
                              (episode_id, provider, now_iso()))

    def _order_for(self, episode_id: str | None) -> list[GpuProvider]:
        sticky = self.sticky_provider(episode_id)
        ps = list(self.providers)
        if sticky:
            ps.sort(key=lambda p: p.name != sticky)
        return ps

    # ---- pod bookkeeping ---------------------------------------------------------------

    def _track(self, h: Handle, episode_id: str | None) -> None:
        pod_id = h.ref.get("pod_id")
        if not pod_id:
            return
        now = _iso(self.clock())
        self.conn.execute(
            "INSERT INTO gpu_pods VALUES (?,?,?,?,?,?,?,?,1) ON CONFLICT(id) DO UPDATE SET"
            " episode_id=excluded.episode_id, job_id=excluded.job_id, last_activity=excluded.last_activity,"
            " busy=1, usd_per_hour=excluded.usd_per_hour",
            (pod_id, h.provider, h.ref.get("gpu", ""), episode_id, h.job_id, now, now,
             float(h.ref.get("usd_per_hour") or 0)))

    def _touch(self, h: Handle, busy: bool = True) -> None:
        if h.ref.get("pod_id"):
            self.conn.execute("UPDATE gpu_pods SET last_activity=?, busy=? WHERE id=?",
                              (_iso(self.clock()), int(busy), h.ref["pod_id"]))

    def _untrack(self, pod_id: str) -> None:
        self.conn.execute("DELETE FROM gpu_pods WHERE id=?", (pod_id,))

    # ---- the job flow ------------------------------------------------------------------

    def run_job(self, job: GpuJob, dest: Path, *, heartbeat: Callable[[], None] | None = None,
                correlation_id: str | None = None) -> JobResult:
        """Blocking: run in a worker thread (the scheduler does). Always stops the pod."""
        self.ledger.ensure_gpu_allowed(job.estimate_usd)
        awake = keep_awake()  # a sleeping Mac stops polling while the pod keeps billing (2026-12-18: 2.5 h lost)
        try:
            return self._run_job(job, dest, heartbeat=heartbeat, correlation_id=correlation_id)
        finally:
            if awake is not None:
                awake.terminate()

    def _run_job(self, job: GpuJob, dest: Path, *, heartbeat: Callable[[], None] | None,
                 correlation_id: str | None) -> JobResult:
        done = job.done_items()
        if done:  # §17: re-submit only the missing items
            job.items = [i for i in job.items if i.shot_id not in done]
        job.write_manifest()
        failures: dict[str, int] = {}
        last_error: Exception | None = None
        for prov in self._order_for(job.episode_id):
            ok, why = prov.available()
            if not ok:
                failures[prov.name] = 0
                last_error = ProviderUnavailable(f"{prov.name}: {why}")
                continue
            while failures.get(prov.name, 0) < MAX_FAILURES_PER_PROVIDER:
                try:
                    res = self._attempt(prov, job, dest, heartbeat, correlation_id)
                    res.attempts = {**failures, prov.name: failures.get(prov.name, 0) + 1}
                    return res
                except SpendCapReached:
                    raise
                except ProviderUnavailable as e:
                    last_error = e
                    self._emit_failed(job, prov.name, f"{prov.name} unavailable: {e}", correlation_id, "warn")
                    break  # next provider straight away
                except Exception as e:  # noqa: BLE001 - counted; two strikes and we move on
                    failures[prov.name] = failures.get(prov.name, 0) + 1
                    last_error = e
                    self._emit_failed(job, prov.name, f"{type(e).__name__}: {e}", correlation_id, "error")
        raise ProviderFailed(f"every GPU provider failed for job {job.job_id}: {last_error}")

    def _emit_failed(self, job: GpuJob, provider: str, msg: str, cid: str | None, status: str) -> None:
        self.log.emit("gpu.failed", actor="gpu", status=status, episode_id=job.episode_id, stage="shot_gen",
                      summary=f"GPU job {job.job_id} on {provider}: {msg[:200]}",
                      payload={"provider": provider, "job_id": job.job_id}, correlation_id=cid)

    def _attempt(self, prov: GpuProvider, job: GpuJob, dest: Path,
                 heartbeat: Callable[[], None] | None, cid: str | None) -> JobResult:
        h: Handle | None = None
        t0 = self.monotonic()
        try:
            h = prov.submit(job)
            self._set_sticky(job.episode_id, prov.name)
            self._track(h, job.episode_id)
            self.log.emit("gpu.submitted", actor="gpu", episode_id=job.episode_id, stage="shot_gen",
                          summary=f"GPU job {job.job_id} submitted to {prov.name} ({len(job.items)} items)",
                          payload={"provider": prov.name, "job_id": job.job_id, "items": len(job.items),
                                   "pod_id": h.ref.get("pod_id"), "kernel": h.ref.get("kernel")},
                          correlation_id=cid)
            last_progress = None
            last_change = self.monotonic()
            while True:
                if self.monotonic() - t0 > self.timeout_s:
                    raise ProviderFailed(f"timed out after {self.timeout_s:.0f} s")
                running = (self.monotonic() - t0) * float(h.ref.get("usd_per_hour") or 0) / 3600
                if prov.name == "runpod" and self.ledger.cap_reached(running):
                    raise SpendCapReached("daily cap reached while the job was running")
                if self.monotonic() - last_change > self.stall_s:
                    raise ProviderFailed(f"stalled: no progress for {self.stall_s:.0f} s")
                r = prov.poll(h)
                self._touch(h)
                if heartbeat:
                    heartbeat()
                if r.progress and r.progress != last_progress:
                    last_progress = r.progress
                    last_change = self.monotonic()
                    self.log.emit("gpu.progress", actor="gpu", episode_id=job.episode_id, stage="shot_gen",
                                  summary=r.progress[:200], payload={"provider": prov.name, "job_id": job.job_id},
                                  correlation_id=cid)
                if r.state == "done":
                    break
                if r.state == "failed":
                    raise ProviderFailed(f"job script failed: {r.log_tail[-1500:]}")
                self.sleep(self.poll_s)
            files = prov.fetch(h, dest)
            seconds = max(0.0, self.monotonic() - t0)
            usd = 0.0
            rate = float(h.ref.get("usd_per_hour") or 0)
            if prov.name == "runpod":
                usd = self.ledger.record_gpu(job.episode_id, provider=prov.name, gpu_seconds=round(seconds, 1),
                                             usd_per_hour=rate, gpu=h.ref.get("gpu", ""), job_id=job.job_id,
                                             correlation_id=cid).payload["usd"]
            self.log.emit("gpu.completed", actor="gpu", episode_id=job.episode_id, stage="shot_gen",
                          summary=f"GPU job {job.job_id} done on {prov.name}: {len(files)} files, {seconds:.0f} s",
                          payload={"provider": prov.name, "job_id": job.job_id, "gpu_seconds": round(seconds, 1),
                                   "usd": usd, "files": len(files)},
                          artifacts=[str(p) for p in files[:50]], correlation_id=cid)
            return JobResult(provider=prov.name, files=files, gpu_seconds=seconds, usd=usd)
        except BaseException as e:
            h = h or getattr(e, "handle", None)  # submit failed after the pod started: bill + stop it
            if h is not None and prov.name == "runpod":
                # bill what ran, even on failure (money spent is money logged, C1)
                secs = max(0.0, self.monotonic() - t0)
                self.ledger.record_gpu(job.episode_id, provider=prov.name, gpu_seconds=round(secs, 1),
                                       usd_per_hour=float(h.ref.get("usd_per_hour") or 0),
                                       gpu=h.ref.get("gpu", ""), job_id=job.job_id, correlation_id=cid)
            raise
        finally:
            if h is not None:
                self._release(prov, h, job.episode_id, "job ended")

    def _release(self, prov: GpuProvider, h: Handle, episode_id: str | None, why: str) -> None:
        try:
            prov.release(h)
        finally:
            pod_id = h.ref.get("pod_id")
            if pod_id:
                self._untrack(pod_id)
                self.log.emit("gpu.pod_stopped", actor="gpu", episode_id=episode_id, stage="shot_gen",
                              summary=f"{prov.name} pod {pod_id} stopped ({why})",
                              payload={"provider": prov.name, "pod_id": pod_id, "reason": why})

    # ---- watchdog and kill switch ----------------------------------------------------

    def running_pods(self) -> list[tuple[GpuProvider, PodInfo]]:
        out = []
        for p in self.providers:
            try:
                out += [(p, pod) for pod in p.list_pods() if pod.status.upper() == "RUNNING"]
            except Exception:  # noqa: BLE001 - a provider that can't list is skipped
                continue
        return out

    def _stop(self, prov: GpuProvider, pod: PodInfo, why: str) -> None:
        prov.stop_pod(pod.id)
        r = self.conn.execute("SELECT episode_id FROM gpu_pods WHERE id=?", (pod.id,)).fetchone()
        self._untrack(pod.id)
        self.log.emit("gpu.pod_stopped", actor="system", status="warn", episode_id=r["episode_id"] if r else None,
                      summary=f"{prov.name} pod {pod.id} stopped ({why})",
                      payload={"provider": prov.name, "pod_id": pod.id, "reason": why})

    def watchdog_tick(self) -> list[str]:
        """Stop pods idle for 10 minutes, and every pod once the daily cap is reached."""
        stopped = []
        now = self.clock()
        cap = self.ledger.cap_reached()
        for prov, pod in self.running_pods():
            r = self.conn.execute("SELECT last_activity FROM gpu_pods WHERE id=?", (pod.id,)).fetchone()
            if r is None:  # a pod we didn't start or lost track of: start its idle clock now
                self.conn.execute("INSERT OR IGNORE INTO gpu_pods VALUES (?,?,?,?,?,?,?,?,0)",
                                  (pod.id, prov.name, pod.gpu, None, None, _iso(now), _iso(now), pod.usd_per_hour))
                idle = 0.0
            else:
                idle = (now - _parse(r["last_activity"])).total_seconds()
            if cap:
                self._stop(prov, pod, "daily spend cap reached")
                stopped.append(pod.id)
            elif idle >= IDLE_LIMIT_S:
                self._stop(prov, pod, f"idle {idle / 60:.0f} min")
                stopped.append(pod.id)
        return stopped

    def stop_all(self) -> list[str]:
        stopped = []
        for prov, pod in self.running_pods():
            try:
                self._stop(prov, pod, "stop-all")
                stopped.append(pod.id)
            except Exception:  # noqa: BLE001 - keep stopping the rest
                continue
        return stopped

    def pods(self) -> list[Pod]:
        """Running pods for /health and `enc gpu status` (contract Pod)."""
        out = []
        now = self.clock()
        for prov, pod in self.running_pods():
            r = self.conn.execute("SELECT episode_id, started_at FROM gpu_pods WHERE id=?", (pod.id,)).fetchone()
            started = r["started_at"] if r else _iso(now)
            hours = max(0.0, (now - _parse(started)).total_seconds() / 3600)
            out.append(Pod(id=pod.id, provider=prov.name, gpu=pod.gpu, episode_id=r["episode_id"] if r else None,
                           started_at=started, cost_so_far_usd=round(hours * pod.usd_per_hour, 4)))
        return out


def load_job(folder: Path, kaggle_kernel_dir: Path | None = None, estimate_usd: float = 0.0) -> GpuJob:
    m = json.loads((folder / "job.json").read_text())
    return GpuJob(job_id=m["job_id"], episode_id=m.get("episode_id"), folder=folder,
                  items=[GpuItem(**i) for i in m.get("items", [])], kaggle_kernel_dir=kaggle_kernel_dir,
                  estimate_usd=estimate_usd)

