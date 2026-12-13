"""GPU bridge interface (spec §10): `submit(job) -> poll(handle) -> fetch(handle, dest)`."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

JobState = Literal["queued", "running", "done", "failed"]


class ProviderUnavailable(RuntimeError):
    """No GPU free, no credit/quota left, or missing keys: try the next provider."""


class ProviderFailed(RuntimeError):
    """The job failed on this provider."""


@dataclass
class GpuItem:
    shot_id: str
    kind: str  # talking | composite | voice_convert | upscale
    inputs: list[str]
    out_name: str
    resolution: str = "720p"
    seed: int = 0
    params: dict[str, Any] = field(default_factory=dict)  # per-kind options (prompt, outscale, low_vram)


@dataclass
class GpuJob:
    """`gpu_jobs/<job_id>/job.json` manifest (§10)."""

    job_id: str
    episode_id: str | None
    items: list[GpuItem]
    folder: Path  # gpu_jobs/<job_id>
    script: str = "run_job.py"  # job script inside the folder (written by the media agent)
    kaggle_kernel_dir: Path | None = None  # e.g. gpu_jobs/talking_shot/kaggle
    estimate_usd: float = 0.0

    def manifest(self) -> dict[str, Any]:
        return {"job_id": self.job_id, "episode_id": self.episode_id,
                "items": [asdict(i) for i in self.items]}

    def write_manifest(self) -> Path:
        from navura_core.artifacts import atomic_write_json

        return atomic_write_json(self.folder / "job.json", self.manifest())

    def done_items(self) -> set[str]:
        """Items already finished (`results.json`), so a re-submit sends only the missing ones (§17)."""
        res = self.folder / "results.json"
        if not res.exists():
            return set()
        try:
            return {r["shot_id"] for r in json.loads(res.read_text()).get("items", []) if r.get("ok", True)}
        except (ValueError, KeyError, TypeError):
            return set()


@dataclass
class Handle:
    provider: str
    job_id: str
    ref: dict[str, Any] = field(default_factory=dict)  # pod_id / kernel slug, host, port, started_at


@dataclass
class PollResult:
    state: JobState
    progress: str = ""
    log_tail: str = ""


@dataclass
class PodInfo:
    id: str
    provider: str
    gpu: str
    status: str  # RUNNING | EXITED | ...
    usd_per_hour: float = 0.0
    name: str = ""


@runtime_checkable
class GpuProvider(Protocol):
    name: str

    def available(self) -> tuple[bool, str]: ...
    def submit(self, job: GpuJob) -> Handle: ...
    def poll(self, handle: Handle) -> PollResult: ...
    def fetch(self, handle: Handle, dest: Path) -> list[Path]: ...
    def release(self, handle: Handle) -> None: ...  # stop the pod (RunPod) / nothing (Kaggle)
    def list_pods(self) -> list[PodInfo]: ...
    def stop_pod(self, pod_id: str) -> None: ...
