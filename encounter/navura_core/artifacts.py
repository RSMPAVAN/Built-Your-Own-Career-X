"""Safe file paths, atomic writes and shared-library locks (spec §17, §21.6, §23.2).

- `safe_join(base, rel)` refuses traversal (`..`, absolute paths, symlinks leaving `base`).
- `atomic_write_bytes/text/json` write to a temp file in the same folder, then rename,
  so a crash never leaves half files and a re-run is idempotent.
- `file_lock(path)` is an exclusive `fcntl.flock` used for shared libraries
  (`library/wardrobe`, `library/guests`, reaction loops), so two episodes never
  write the same asset at once.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

EPISODE_ID_RE = re.compile(r"^[0-9]{8}-[a-z0-9][a-z0-9-]{0,80}$")
ARTIFACT_ROOTS = ("episodes", "library")


class UnsafePath(ValueError):
    """A path tried to leave its allowed folder."""


def safe_join(base: Path, rel: str) -> Path:
    """Resolve `rel` under `base`; raise UnsafePath if the result leaves `base`."""
    if not rel or "\x00" in rel:
        raise UnsafePath("empty or invalid path")
    if rel.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", rel):
        raise UnsafePath("absolute paths are not allowed")
    parts = re.split(r"[\\/]+", rel)
    if any(p == ".." for p in parts):
        raise UnsafePath("'..' is not allowed")
    base_r = base.resolve()
    target = (base_r / rel).resolve()
    if target != base_r and base_r not in target.parents:
        raise UnsafePath("path leaves its folder")
    return target


def episode_dir(root: Path, episode_id: str) -> Path:
    if not EPISODE_ID_RE.match(episode_id):
        raise UnsafePath(f"not an episode id: {episode_id!r}")
    return root / "episodes" / episode_id


def resolve_artifact(root: Path, scope: str, rel: str) -> Path:
    """`scope` is an episode id (-> episodes/<id>/rel) or 'library' (-> library/rel)."""
    if scope == "library":
        return safe_join(root / "library", rel)
    return safe_join(episode_dir(root, scope), rel)


def _fsync_dir(d: Path) -> None:
    try:
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def atomic_write_bytes(path: Path, data: bytes) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _fsync_dir(path.parent)
    return path


def atomic_write_text(path: Path, text: str) -> Path:
    return atomic_write_bytes(path, text.encode())


def atomic_write_json(path: Path, obj: Any) -> Path:
    return atomic_write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n")


@contextmanager
def file_lock(path: Path) -> Iterator[None]:
    """Exclusive advisory lock on `<path>.lock` (works across processes and threads)."""
    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
