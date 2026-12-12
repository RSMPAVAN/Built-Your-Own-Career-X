"""One heavy local job at a time on the 16 GB Mac (spec §21.6).

A cross-process lock file (fcntl.flock) so Demucs, Whisper, a long FFmpeg encode or a
HyperFrames render never run side by side, even from different `enc` processes.

    with heavy_job("demucs"):
        ...
"""

from __future__ import annotations

import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from navura_core.envfile import PROJECT_ROOT

DEFAULT_LOCK = PROJECT_ROOT / "data" / "heavy_job.lock"


class HeavyJobBusy(RuntimeError):
    pass


def lock_path() -> Path:
    return Path(os.environ.get("ENC_HEAVY_LOCK", DEFAULT_LOCK))


@contextmanager
def heavy_job(name: str, *, timeout: float | None = None, poll: float = 0.5,
              path: Path | None = None) -> Iterator[None]:
    """Hold the heavy-job lock. timeout=None waits forever; 0 fails at once if busy."""
    p = Path(path) if path else lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_RDWR | os.O_CREAT, 0o644)
    start = time.monotonic()
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if timeout is not None and time.monotonic() - start >= timeout:
                    holder = ""
                    try:
                        holder = p.read_text().strip()
                    except OSError:
                        pass
                    raise HeavyJobBusy(f"heavy job busy ({holder or 'unknown'}); wanted {name}")
                time.sleep(poll)
        os.ftruncate(fd, 0)
        os.write(fd, f"{name} pid={os.getpid()}".encode())
        try:
            yield
        finally:
            os.ftruncate(fd, 0)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
