"""Tiny synthetic fixtures made at test time (never commit media)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from navura_core.media import ff


@pytest.fixture(autouse=True)
def _heavy_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("ENC_HEAVY_LOCK", str(tmp_path / "heavy.lock"))


def make_clip(path: Path, seconds: float, *, color: str | None = None, fps: int = 25,
              size: str = "160x90", tone_hz: float | None = None, bars: bool = False) -> Path:
    src = f"smptebars=s={size}:r={fps}:d={seconds}" if bars else \
        f"color=c={color or 'gray'}:s={size}:r={fps}:d={seconds}"
    args = ["-f", "lavfi", "-i", src]
    if tone_hz:
        args += ["-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=48000:duration={seconds}"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-r", fps]
    args += (["-c:a", "aac", "-b:a", "96k"] if tone_hz else ["-an"])
    ff.run([*args, "-t", seconds, path])
    return path


@pytest.fixture
def clip_factory(tmp_path):
    def f(name: str, seconds: float, **kw) -> Path:
        return make_clip(tmp_path / name, seconds, **kw)
    return f


@pytest.fixture
def watermarked(tmp_path) -> tuple[Path, np.ndarray]:
    """A 2816×1536 gradient 'photo' with a bright four-point star in the fixed corner."""
    h, w = 1536, 2816
    y, x = np.mgrid[0:h, 0:w]
    base = np.dstack([(90 + 40 * x / w), (110 + 30 * y / h), (120 + 0 * x)]).astype(np.uint8)
    clean = base.copy()
    cx, cy, r = 2575, 1295, 46
    pts = np.array([[cx, cy - r], [cx + 10, cy - 10], [cx + r, cy], [cx + 10, cy + 10],
                    [cx, cy + r], [cx - 10, cy + 10], [cx - r, cy], [cx - 10, cy - 10]], np.int32)
    marked = base.copy()
    cv2.fillPoly(marked, [pts], (205, 205, 205))
    p = tmp_path / "raw" / "w3.png"
    p.parent.mkdir()
    cv2.imwrite(str(p), marked)
    return p, clean
