"""Disk guard (spec §16.2): warn at 80 GB free; `enc clean <episode>` deletes raw clips
after final approval (raw clips are disposable; approved `out/` is backed up)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from navura_core.artifacts import episode_dir

WARN_FREE_GB = 80.0
RED_FREE_GB = 20.0
RAW_DIRS = ("clips/raw",)
APPROVAL_FILES = ("gates/release.decision.json",)  # final approval = the Release gate decided


def free_gb(path: Path) -> float:
    return round(shutil.disk_usage(path).free / 1e9, 1)


def disk_status(path: Path) -> tuple[str, str, float]:
    """(green|amber|red, detail, free GB)."""
    gb = free_gb(path)
    if gb < RED_FREE_GB:
        return "red", f"{gb:.0f} GB free: clean raw clips now (enc clean <episode>)", gb
    if gb < WARN_FREE_GB:
        return "amber", f"{gb:.0f} GB free (warning below {WARN_FREE_GB:.0f} GB)", gb
    return "green", f"{gb:.0f} GB free", gb


def is_approved(root: Path, episode_id: str) -> bool:
    d = episode_dir(root, episode_id)
    return any((d / f).exists() for f in APPROVAL_FILES)


@dataclass
class CleanResult:
    episode_id: str
    removed: list[str]
    freed_bytes: int


def _size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0


def clean_episode(root: Path, episode_id: str, *, force: bool = False, dry_run: bool = False) -> CleanResult:
    """Delete raw clips of an approved episode. `force` skips the approval check."""
    d = episode_dir(root, episode_id)
    if not d.is_dir():
        raise FileNotFoundError(f"no episode folder for {episode_id}")
    if not force and not is_approved(root, episode_id):
        raise PermissionError(f"{episode_id} has no final approval yet (Release gate); use --force to override")
    removed, freed = [], 0
    for rel in RAW_DIRS:
        p = d / rel
        if p.is_dir() and not p.is_symlink():
            freed += _size(p)
            removed.append(str(p.relative_to(root)))
            if not dry_run:
                shutil.rmtree(p)
    return CleanResult(episode_id, removed, freed)
