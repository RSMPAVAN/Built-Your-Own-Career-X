"""GPU job manifest (spec §10): `gpu_jobs/<job_id>/job.json`.

Either a bare list of items or `{"job_id", "provider", "resolution", "items": [...]}`.
Each item: `{shot_id, kind, inputs[], out_name, resolution, seed}` plus optional `params{}`.
Stdlib only: this file runs on the RunPod pod and in the Kaggle kernel, where navura_core
is not installed. Input paths are relative to the job folder.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

KINDS = ("talking", "composite", "voice_convert", "upscale", "avatar")
RESOLUTIONS = ("480p", "720p", "1080p", "audio")
_SAFE = re.compile(r"^[A-Za-z0-9._-]+$")


class ManifestError(ValueError):
    pass


@dataclass
class JobItem:
    shot_id: str
    kind: str
    inputs: list[str]
    out_name: str
    resolution: str = "720p"
    seed: int = 42
    params: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise ManifestError(f"{self.shot_id}: kind {self.kind!r} not in {KINDS}")
        if self.resolution not in RESOLUTIONS:
            raise ManifestError(f"{self.shot_id}: resolution {self.resolution!r} not in {RESOLUTIONS}")
        if not self.inputs:
            raise ManifestError(f"{self.shot_id}: no inputs")
        if not _SAFE.match(self.out_name) or not _SAFE.match(self.shot_id):
            raise ManifestError(f"{self.shot_id}: shot_id/out_name must be a plain file name")
        for p in self.inputs:
            if Path(p).is_absolute() or ".." in Path(p).parts:
                raise ManifestError(f"{self.shot_id}: input {p!r} must be relative to the job folder")
        if not isinstance(self.seed, int):
            raise ManifestError(f"{self.shot_id}: seed must be an int")


@dataclass
class Job:
    job_id: str
    items: list[JobItem]
    provider: str = "runpod"
    resolution: str | None = None

    def validate(self) -> None:
        if not self.items:
            raise ManifestError("job has no items")
        seen = set()
        for it in self.items:
            it.validate()
            if it.out_name in seen:
                raise ManifestError(f"duplicate out_name {it.out_name}")
            seen.add(it.out_name)
        # one episode = one resolution (§21.2) for video items
        res = {it.resolution for it in self.items if it.kind in ("talking", "composite", "avatar")}
        if len(res) > 1:
            raise ManifestError(f"mixed resolutions in one job: {sorted(res)}")

    def to_dict(self) -> dict[str, Any]:
        return {"job_id": self.job_id, "provider": self.provider, "resolution": self.resolution,
                "items": [asdict(i) for i in self.items]}


def parse(data: Any, *, job_id: str = "job") -> Job:
    if isinstance(data, list):
        raw_items, meta = data, {}
    elif isinstance(data, dict):
        raw_items, meta = data.get("items", []), data
    else:
        raise ManifestError("job.json must be a list or an object with items")
    items = []
    for d in raw_items:
        unknown = set(d) - {"shot_id", "kind", "inputs", "out_name", "resolution", "seed", "params"}
        if unknown:
            raise ManifestError(f"unknown item fields {sorted(unknown)}")
        try:
            items.append(JobItem(**d))
        except TypeError as e:
            raise ManifestError(str(e)) from e
    job = Job(meta.get("job_id", job_id), items, meta.get("provider", "runpod"),
              meta.get("resolution"))
    job.validate()
    return job


def load(path: Path | str) -> Job:
    path = Path(path)
    return parse(json.loads(path.read_text()), job_id=path.parent.name)


def write(job: Job, path: Path | str) -> Path:
    job.validate()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(job.to_dict(), indent=1))
    return path
