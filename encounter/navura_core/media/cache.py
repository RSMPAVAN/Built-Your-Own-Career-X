"""Content-addressed cache (spec §21.6): key = hash(input bytes + settings) → output path.

    cache = ContentCache(root)
    out = cache.get_or_make([src], {"op": "proxy", "w": 960}, ".mp4", lambda dst: make(src, dst))

Nothing is generated twice; a re-run after a crash costs nothing. Outputs are written to a
temporary name and renamed into place, so a half-written file never counts as a hit.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable, Iterable

CACHE_VERSION = "1"


def file_sha256(path: Path | str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


def cache_key(inputs: Iterable[Path | str], settings: dict[str, Any]) -> str:
    """sha256 over each input's content hash (order kept) and the canonical JSON settings."""
    h = hashlib.sha256(f"v{CACHE_VERSION}\n".encode())
    for p in inputs:
        h.update(file_sha256(p).encode())
        h.update(b"\n")
    h.update(json.dumps(settings, sort_keys=True, default=str).encode())
    return h.hexdigest()


class ContentCache:
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.hits = 0
        self.misses = 0

    def path_for(self, key: str, suffix: str) -> Path:
        return self.root / key[:2] / f"{key}{suffix}"

    def lookup(self, inputs: Iterable[Path | str], settings: dict[str, Any], suffix: str) -> Path | None:
        p = self.path_for(cache_key(inputs, settings), suffix)
        return p if p.exists() and p.stat().st_size > 0 else None

    def get_or_make(self, inputs: Iterable[Path | str], settings: dict[str, Any], suffix: str,
                    make: Callable[[Path], Any]) -> Path:
        inputs = list(inputs)
        key = cache_key(inputs, settings)
        out = self.path_for(key, suffix)
        if out.exists() and out.stat().st_size > 0:
            self.hits += 1
            return out
        self.misses += 1
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.stem}.tmp{os.getpid()}{suffix}")
        try:
            make(tmp)
            if not tmp.exists() or tmp.stat().st_size == 0:
                raise RuntimeError(f"cache make() wrote nothing for key {key[:12]}")
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
        meta = out.with_suffix(out.suffix + ".json")
        meta.write_text(json.dumps({"key": key, "inputs": [str(p) for p in inputs],
                                    "settings": settings}, default=str, indent=1))
        return out
