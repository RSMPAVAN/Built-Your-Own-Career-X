"""Kaggle provider (spec §10, free fallback): the `kaggle` CLI.

    kaggle datasets version -p gpu_jobs/<job_id> -m "job <job_id>" --dir-mode zip
    kaggle kernels push -p gpu_jobs/talking_shot/kaggle
    kaggle kernels status <user>/encounter-talking-shot
    kaggle kernels output <user>/encounter-talking-shot -p episodes/<id>/clips/raw

Tests pass a fake `run`; nothing is pushed from tests.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from navura_core.artifacts import atomic_write_json
from navura_core.gpu_bridge.base import (GpuJob, Handle, PodInfo, PollResult, ProviderFailed,
                                         ProviderUnavailable)
from navura_core.gpu_bridge.runpod_provider import Runner, subprocess_runner

JOB_DATASET = "encounter-gpu-job"
WEIGHTS_DATASET = "encounter-weights"


def kaggle_username(env: dict[str, str]) -> str | None:
    """Username only (never the key): KAGGLE_USERNAME, else the `username` field of kaggle.json."""
    if env.get("KAGGLE_USERNAME"):
        return env["KAGGLE_USERNAME"]
    token = Path.home() / ".kaggle" / "kaggle.json"
    try:
        return json.loads(token.read_text()).get("username") or None
    except (OSError, ValueError):
        return None


class KaggleProvider:
    name = "kaggle"

    def __init__(self, *, username: str | None, token_present: bool, run: Runner | None = None,
                 cli: str = "kaggle", job_dataset: str = JOB_DATASET, weights_dataset: str = WEIGHTS_DATASET):
        self.username = username
        self.token_present = token_present
        self.run = run or subprocess_runner
        self.cli = cli
        self.job_dataset = job_dataset
        self.weights_dataset = weights_dataset

    @classmethod
    def from_env(cls, env: dict[str, str], **kw: Any) -> "KaggleProvider":
        token = (Path.home() / ".kaggle" / "kaggle.json").exists() or bool(env.get("KAGGLE_API_TOKEN"))
        return cls(username=kaggle_username(env), token_present=token, **kw)

    def available(self) -> tuple[bool, str]:
        if not self.token_present:
            return False, "no Kaggle token"
        if not self.username:
            return False, "Kaggle username unknown (set KAGGLE_USERNAME)"
        if self.run is subprocess_runner and not shutil.which(self.cli):
            return False, "kaggle CLI not found"
        return True, "token present"

    def _k(self, *args: str, timeout: float = 600) -> tuple[int, str]:
        return self.run([self.cli, *args], timeout)

    def submit(self, job: GpuJob) -> Handle:
        ok, why = self.available()
        if not ok:
            raise ProviderUnavailable(why)
        if not job.kaggle_kernel_dir:
            raise ProviderFailed("job has no kaggle kernel folder")
        job.write_manifest()
        ds = f"{self.username}/{self.job_dataset}"
        atomic_write_json(job.folder / "dataset-metadata.json",
                          {"title": self.job_dataset, "id": ds, "licenses": [{"name": "CC0-1.0"}]})
        code, out = self._k("datasets", "version", "-p", str(job.folder), "-m", f"job {job.job_id}",
                            "--dir-mode", "zip")
        if code and re.search(r"not found|404|does not exist", out, re.I):
            code, out = self._k("datasets", "create", "-p", str(job.folder), "--dir-mode", "zip")
        if code:
            raise self._classify(out, "dataset upload")
        meta_path = job.kaggle_kernel_dir / "kernel-metadata.json"
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError) as e:
            raise ProviderFailed(f"kernel-metadata.json unreadable: {e}") from e
        slug = meta.get("id") or f"{self.username}/encounter-{job.kaggle_kernel_dir.parent.name.replace('_', '-')}"
        meta.update({"id": slug, "is_private": True, "enable_gpu": True, "enable_internet": True,
                     "dataset_sources": [f"{self.username}/{self.weights_dataset}", ds]})
        atomic_write_json(meta_path, meta)
        code, out = self._k("kernels", "push", "-p", str(job.kaggle_kernel_dir))
        if code:
            raise self._classify(out, "kernel push")
        return Handle(provider=self.name, job_id=job.job_id,
                      ref={"kernel": slug, "started_at": datetime.now(timezone.utc).isoformat(),
                           "usd_per_hour": 0.0, "gpu": "Kaggle GPU"})

    @staticmethod
    def _classify(out: str, what: str) -> Exception:
        if re.search(r"quota|limit|429|too many", out, re.I):
            return ProviderUnavailable(f"Kaggle {what}: quota or rate limit")
        return ProviderFailed(f"Kaggle {what} failed: {out.strip()[-300:]}")

    def poll(self, h: Handle) -> PollResult:
        code, out = self._k("kernels", "status", h.ref["kernel"], timeout=60)
        if code:
            return PollResult(state="running", progress="status check failed, retrying")
        m = re.search(r'status\s+"?([A-Za-z_.]+)"?', out)
        s = (m.group(1) if m else out).lower()
        if "complete" in s:
            return PollResult(state="done", progress="kernel complete")
        if "error" in s or "cancel" in s:
            return PollResult(state="failed", progress=s)
        return PollResult(state="queued" if "queued" in s else "running", progress=s)

    def fetch(self, h: Handle, dest: Path) -> list[Path]:
        dest.mkdir(parents=True, exist_ok=True)
        code, out = self._k("kernels", "output", h.ref["kernel"], "-p", str(dest), timeout=1800)
        if code:
            raise ProviderFailed(f"Kaggle output download failed: {out.strip()[-300:]}")
        return sorted(p for p in dest.rglob("*") if p.is_file())

    def release(self, h: Handle) -> None:
        return None  # a Kaggle session ends with the kernel; nothing is billed

    def list_pods(self) -> list[PodInfo]:
        return []

    def stop_pod(self, pod_id: str) -> None:
        return None
