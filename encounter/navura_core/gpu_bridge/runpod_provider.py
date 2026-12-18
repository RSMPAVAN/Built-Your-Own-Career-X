"""RunPod provider (spec §10): `runpod` Python SDK + SSH/rsync.

Real code paths, but nothing here runs in tests: tests pass a fake `sdk` and a fake `run`.
Nothing creates a pod unless `submit()` is called by the scheduler for a real GPU job.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from navura_core.gpu_bridge.base import (GpuJob, Handle, PodInfo, PollResult, ProviderFailed,
                                         ProviderUnavailable)

Runner = Callable[[list[str], float], tuple[int, str]]

DEFAULT_IMAGE = "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04"  # pin by digest in M6 (§21.6)
DEFAULT_GPU_TYPES = ["NVIDIA GeForce RTX 4090", "NVIDIA RTX A6000", "NVIDIA L40S"]
POD_NAME = "encounter-gpu"
REMOTE_ROOT = "/workspace/gpu_jobs"
REMOTE_CODE = "/workspace/code"  # ENC_CODE_DIR on the pod: the run_job.py shim imports gpu_jobs.<kind>.run here
CODE_DIR = Path(__file__).resolve().parents[2] / "gpu_jobs"
# pinned job code shipped with every job (job folders gpu_jobs/<job_id>/ and caches stay local)
CODE_INCLUDE = ["__init__.py", "pins.env", "lib/***", "talking_shot/***", "composite/***", "voice_convert/***", "avatar_longcat/***"]


# The network volume refuses chown/chmod: copy files, times and links only (no -a owner/group/perms).
PUSH_FLAGS = ["-rltz", "--no-owner", "--no-group", "--no-perms", "--timeout=120"]  # 2026-12-18: an upload hung 27 min
SSH_READY_TRIES = 30  # first ssh after start/resume: sshd may refuse for minutes on big pods (10 s apart)


def subprocess_runner(args: list[str], timeout: float) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout + p.stderr)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 127, f"{type(e).__name__}: {e}"


class RunPodProvider:
    name = "runpod"

    def __init__(self, *, api_key: str | None, network_volume_id: str | None,
                 gpu_types: list[str] | None = None, ssh_key_path: str | None = None,
                 image: str | None = None, sdk: Any = None, run: Runner | None = None,
                 sleep: Callable[[float], None] = time.sleep, pod_name: str = POD_NAME,
                 ssh_wait_s: float = 600.0, cloud_type: str = "SECURE", gpu_count: int = 1,
                 min_memory_gb: int = 1):
        self.api_key = api_key
        self.volume = network_volume_id
        self.gpu_types = gpu_types or DEFAULT_GPU_TYPES
        self.ssh_key = os.path.expanduser(ssh_key_path or "~/.ssh/id_ed25519")
        self.image = image or DEFAULT_IMAGE
        self._sdk = sdk
        self.run = run or subprocess_runner
        self.sleep = sleep
        self.pod_name = pod_name
        self.ssh_wait_s = ssh_wait_s
        self.cloud_type = cloud_type
        # Pod RAM scales with GPU count: 1x A40 pods are capped at 50 GB and the InfiniteTalk 14B load is
        # OOM-killed there (2026-12-18); 2 GPUs give ~100 GB. The job still uses one GPU.
        self.gpu_count = gpu_count
        self.min_memory_gb = min_memory_gb

    @classmethod
    def from_env(cls, env: dict[str, str], **kw: Any) -> "RunPodProvider":
        types = [t.strip() for t in (env.get("RUNPOD_GPU_TYPES") or "").split(",") if t.strip()]
        return cls(api_key=env.get("RUNPOD_API_KEY"), network_volume_id=env.get("RUNPOD_NETWORK_VOLUME_ID"),
                   gpu_types=types or None, ssh_key_path=env.get("SSH_KEY_PATH"),
                   image=env.get("RUNPOD_IMAGE") or _pinned_image(), **kw)

    # ---- SDK ---------------------------------------------------------------------

    @property
    def sdk(self) -> Any:
        if self._sdk is None:
            import runpod  # noqa: PLC0415 - only imported when real work happens

            runpod.api_key = self.api_key
            self._sdk = runpod
        return self._sdk

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "RUNPOD_API_KEY missing"
        if not self.volume:
            return False, "RUNPOD_NETWORK_VOLUME_ID missing"
        if not Path(self.ssh_key).exists():
            return False, "SSH key missing"
        return True, "keys present"

    # ---- pods --------------------------------------------------------------------

    # The runpod SDK 2.x talks to REST API v2 (status, cost, gpu.id, ssh.direct); older SDKs
    # returned GraphQL shapes (desiredStatus, costPerHr, machine.gpuDisplayName, runtime.ports).
    # Read both (checked against https://api.runpod.io/v2/openapi.json, 2026-12-13).
    @staticmethod
    def _status(p: dict[str, Any]) -> str:
        return str(p.get("status") or p.get("desiredStatus") or "")

    @staticmethod
    def _cost(p: dict[str, Any]) -> float:
        return float(p.get("cost") or p.get("costPerHr") or 0.0)

    @staticmethod
    def _gpu_name(p: dict[str, Any]) -> str:
        return ((p.get("gpu") or {}).get("id") or (p.get("machine") or {}).get("gpuDisplayName")
                or p.get("gpuTypeId") or "GPU")

    @classmethod
    def _pod_info(cls, p: dict[str, Any]) -> PodInfo:
        return PodInfo(id=p["id"], provider="runpod", gpu=cls._gpu_name(p), status=cls._status(p),
                       usd_per_hour=cls._cost(p), name=p.get("name") or "")

    def list_pods(self) -> list[PodInfo]:
        if not self.api_key:
            return []
        return [self._pod_info(p) for p in (self.sdk.get_pods() or [])]

    def stop_pod(self, pod_id: str) -> None:
        self.sdk.stop_pod(pod_id)

    def _ensure_pod(self) -> dict[str, Any]:
        for p in self.sdk.get_pods() or []:
            if p.get("name") != self.pod_name:
                continue
            if self._gpu_name(p) not in self.gpu_types:
                continue  # wrong GPU for this job (e.g. a voice L4 when talking wants 48 GB): new pod
            if self._status(p) == "RUNNING":
                return p
            try:
                try:
                    self.sdk.resume_pod(p["id"])  # SDK 2.x (REST v2) refuses gpu_count
                except TypeError:
                    self.sdk.resume_pod(p["id"], gpu_count=1)
                return self.sdk.get_pod(p["id"]) or p
            except Exception:  # noqa: BLE001 - no GPU on that machine any more: make a new pod
                break
        errors = []
        for gpu in self.gpu_types:
            try:
                return self.sdk.create_pod(
                    name=self.pod_name, image_name=self.image, gpu_type_id=gpu,
                    cloud_type=self.cloud_type, gpu_count=self.gpu_count, network_volume_id=self.volume,
                    min_memory_in_gb=self.min_memory_gb,
                    volume_mount_path="/workspace", ports="22/tcp", start_ssh=True,
                    container_disk_in_gb=20)  # REST v2 has no support_public_ip; 22/tcp gives ssh.direct
            except Exception as e:  # noqa: BLE001 - next GPU type in the fallback list
                errors.append(f"{gpu}: {type(e).__name__}: {str(e)[:160]}")
        raise ProviderUnavailable("no RunPod GPU free (" + "; ".join(errors) + ")")

    def _ssh_endpoint(self, pod_id: str) -> tuple[str, int]:
        waited = 0.0
        while waited <= self.ssh_wait_s:
            pod = self.sdk.get_pod(pod_id) or {}
            direct = (pod.get("ssh") or {}).get("direct")
            if direct and self._status(pod) == "RUNNING":
                return direct["host"], int(direct["port"])
            for port in ((pod.get("runtime") or {}).get("ports") or []):
                if port.get("privatePort") == 22 and port.get("isIpPublic"):
                    return port["ip"], int(port["publicPort"])
            self.sleep(10)
            waited += 10
        raise ProviderFailed(f"pod {pod_id} SSH not ready after {self.ssh_wait_s:.0f} s")

    def _ssh_base(self, port: int) -> list[str]:
        return ["ssh", "-i", self.ssh_key, "-p", str(port), "-o", "StrictHostKeyChecking=accept-new",
                "-o", "BatchMode=yes", "-o", "ConnectTimeout=20",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]  # a dead link fails in 1 min

    def _ssh(self, h: Handle, cmd: str, timeout: float = 120) -> tuple[int, str]:
        return self.run(self._ssh_base(h.ref["port"]) + [f"root@{h.ref['host']}", cmd], timeout)

    # ---- job flow ----------------------------------------------------------------

    def submit(self, job: GpuJob) -> Handle:
        ok, why = self.available()
        if not ok:
            raise ProviderUnavailable(why)
        job.write_manifest()
        pod = self._ensure_pod()
        # From here a pod exists: any failure carries its handle so the bridge bills and stops it.
        h = Handle(provider=self.name, job_id=job.job_id, ref={
            "pod_id": pod["id"], "usd_per_hour": self._cost(pod), "gpu": self._gpu_name(pod),
            "started_at": datetime.now(timezone.utc).isoformat(), "started_mono": time.monotonic()})
        try:
            self._start_job(job, pod, h)
        except BaseException as e:
            e.handle = h  # type: ignore[attr-defined]
            raise
        return h

    def _start_job(self, job: GpuJob, pod: dict[str, Any], h: Handle) -> None:
        remote = f"{REMOTE_ROOT}/{job.job_id}"
        prep = (f"mkdir -p {shlex.quote(remote)} && (command -v rsync >/dev/null || "
                "(apt-get update -qq && apt-get install -y -qq rsync) >/dev/null 2>&1)")
        for _ in range(SSH_READY_TRIES):
            host, port = self._ssh_endpoint(pod["id"])  # re-read: a resumed pod gets a new mapping
            h.ref.update({"host": host, "port": port})
            code, out = self._ssh(h, prep, timeout=600)
            if code != 255 or "Connection refused" not in out and "timed out" not in out:
                break  # 255 + refused/timeout = sshd not up yet
            self.sleep(10)
        rsh = " ".join(shlex.quote(a) for a in self._ssh_base(port))
        if code:
            raise ProviderFailed(f"mkdir/rsync install failed: {out[-300:]}")
        code, out = self.run(["rsync", *PUSH_FLAGS, "--delete", "-e", rsh, f"{job.folder}/",
                              f"root@{host}:{remote}/"], 1800)
        if code:
            raise ProviderFailed(f"upload failed: {out[-300:]}")
        code, out = self.sync_code(h, rsh)
        if code:
            raise ProviderFailed(f"code upload failed: {out[-300:]}")
        start = (f"cd {shlex.quote(remote)} && rm -f DONE FAILED && "
                 f"(nohup sh -c 'python {shlex.quote(job.script)} job.json > job.log 2>&1 "
                 f"&& touch DONE || touch FAILED' > /dev/null 2>&1 &)")
        code, out = self._ssh(h, start)
        if code:
            raise ProviderFailed(f"start failed: {out[-300:]}")

    def sync_code(self, h: Handle, rsh: str) -> tuple[int, str]:
        """Ship the pinned gpu_jobs code to REMOTE_CODE (rsync sends only what changed)."""
        code, out = self._ssh(h, f"mkdir -p {REMOTE_CODE}/gpu_jobs")
        if code:
            return code, out
        filt = [f"--include={p}" for p in CODE_INCLUDE] + ["--exclude=__pycache__/", "--exclude=*"]
        return self.run(["rsync", *PUSH_FLAGS, "--delete", *filt, "-e", rsh, f"{CODE_DIR}/",
                         f"root@{h.ref['host']}:{REMOTE_CODE}/gpu_jobs/"], 600)

    def poll(self, h: Handle) -> PollResult:
        remote = f"{REMOTE_ROOT}/{h.job_id}"
        code, out = self._ssh(h, f"cd {shlex.quote(remote)} && "
                                 "(test -f DONE && echo STATE=done || (test -f FAILED && echo STATE=failed"
                                 " || echo STATE=running)); tail -n 20 job.log 2>/dev/null; "
                                 "(test -f FAILED && tail -c 1500 out/results.json 2>/dev/null) || true")
        if code:
            return PollResult(state="running", progress="ssh poll failed, retrying", log_tail=out[-500:])
        lines = out.splitlines()
        state = next((ln.split("=", 1)[1] for ln in lines if ln.startswith("STATE=")), "running")
        tail = "\n".join(ln for ln in lines if not ln.startswith("STATE="))
        progress = tail.strip().splitlines()[-1] if tail.strip() else ""
        return PollResult(state=state if state in ("done", "failed") else "running",  # type: ignore[arg-type]
                          progress=progress[:200], log_tail=tail[-2000:])

    def fetch(self, h: Handle, dest: Path) -> list[Path]:
        dest.mkdir(parents=True, exist_ok=True)
        remote = f"{REMOTE_ROOT}/{h.job_id}"
        rsh = " ".join(shlex.quote(a) for a in self._ssh_base(h.ref["port"]))
        code, out = self.run(["rsync", "-az", "-e", rsh, f"root@{h.ref['host']}:{remote}/out/",
                              f"{dest}/"], 1800)
        if code:
            raise ProviderFailed(f"download failed: {out[-300:]}")
        self.run(["rsync", "-az", "-e", rsh, f"root@{h.ref['host']}:{remote}/results.json",
                  f"{dest}/results.json"], 120)
        return sorted(p for p in dest.rglob("*") if p.is_file())

    def release(self, h: Handle) -> None:
        pod_id = h.ref.get("pod_id")
        if pod_id:
            self.stop_pod(pod_id)


def _pinned_image() -> str | None:
    """The digest-pinned job image from gpu_jobs/pins.env (spec §21.6), used when .env sets none."""
    try:
        from gpu_jobs.lib import pins
        return pins.load().get("RUNPOD_IMAGE") or None
    except Exception:
        return None
