"""Remove the small ✦ watermark from Nithya's reference photos (spec §2.3, M4).

Fixed bottom-right corner mask + OpenCV `cv2.inpaint`. Originals stay in `assets/raw/`;
results go to the target dir the caller gives (M4 run: `assets/locked/anchor/`; tests:
a tmp dir). Never overwrites the source.

Measured on the 2816×1536 refs (w1–w10): the mark sits at x 2528–2623, y 1248–1343 on
every image, so the box below is that region plus a margin, stored as fractions so it
scales with the image size.

CLI:  python -m navura_core.media.watermark assets/raw/w1.png ... --out-dir <dir>
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

from navura_core.events import EventLog
from navura_core.media._log import emit

# (left, top, right, bottom) as fractions of width/height; ≈ px 2512–2640 × 1232–1360 @ 2816×1536
DEFAULT_BOX = (2512 / 2816, 1232 / 1536, 2640 / 2816, 1360 / 1536)


@dataclass
class WatermarkResult:
    src: Path
    dst: Path
    mask_pixels: int
    refined: bool


def corner_mask(h: int, w: int, box: tuple[float, float, float, float] = DEFAULT_BOX) -> np.ndarray:
    l, t, r, b = box
    m = np.zeros((h, w), np.uint8)
    m[int(t * h):int(np.ceil(b * h)), int(l * w):int(np.ceil(r * w))] = 255
    return m


def refine_mask(img_bgr: np.ndarray, box_mask: np.ndarray, *, threshold: int = 10,
                dilate_px: int = 6) -> np.ndarray | None:
    """Inside the fixed box, keep only pixels brighter than the local backdrop (the mark),
    dilated to cover its soft edge. None when nothing stands out (then the whole box is used)."""
    ys, xs = np.nonzero(box_mask)
    if len(xs) == 0:
        return None
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    pad = max(8, (x1 - x0) // 2)
    Y0, Y1 = max(0, y0 - pad), min(img_bgr.shape[0], y1 + pad)
    X0, X1 = max(0, x0 - pad), min(img_bgr.shape[1], x1 + pad)
    g = cv2.cvtColor(img_bgr[Y0:Y1, X0:X1], cv2.COLOR_BGR2GRAY)
    k = max(3, ((min(g.shape) // 2) | 1))
    bg = cv2.medianBlur(g, min(k, 255) if k <= 255 else 255)
    diff = cv2.absdiff(g, bg)
    local = np.zeros_like(box_mask)
    local[Y0:Y1, X0:X1] = (diff > threshold).astype(np.uint8) * 255
    local &= box_mask
    if int(np.count_nonzero(local)) < 4:
        return None
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate_px + 1, 2 * dilate_px + 1))
    return cv2.dilate(local, kernel) & box_mask


def remove_watermark(src: Path | str, dst: Path | str, *,
                     box: tuple[float, float, float, float] = DEFAULT_BOX,
                     refine: bool = True, radius: int = 7,
                     log: EventLog | None = None, episode_id: str | None = None) -> WatermarkResult:
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise ValueError("refusing to overwrite the original; write to another directory")
    raw = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise FileNotFoundError(src)
    alpha = None
    if raw.ndim == 3 and raw.shape[2] == 4:
        bgr, alpha = raw[:, :, :3].copy(), raw[:, :, 3]
    elif raw.ndim == 2:
        bgr = cv2.cvtColor(raw, cv2.COLOR_GRAY2BGR)
    else:
        bgr = raw
    h, w = bgr.shape[:2]
    mask = corner_mask(h, w, box)
    refined = False
    if refine:
        r = refine_mask(bgr, mask)
        if r is not None:
            mask, refined = r, True
    out = cv2.inpaint(bgr, mask, radius, cv2.INPAINT_TELEA)
    if alpha is not None:
        out = np.dstack([out, alpha])
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(dst), out):
        raise OSError(f"could not write {dst}")
    res = WatermarkResult(src, dst, int(np.count_nonzero(mask)), refined)
    emit(log, f"Watermark removed from {src.name}", episode_id=episode_id, stage="assets",
         artifacts=[dst], mask_pixels=res.mask_pixels, refined=refined)
    return res


def anchor_name(src: Path) -> str:
    """w1.png → w01.png (spec §2.3 target names)."""
    m = re.fullmatch(r"w(\d+)", src.stem)
    return f"w{int(m.group(1)):02d}{src.suffix}" if m else src.name


def remove_batch(srcs: Iterable[Path | str], out_dir: Path | str, **kw) -> list[WatermarkResult]:
    out_dir = Path(out_dir)
    return [remove_watermark(Path(s), out_dir / anchor_name(Path(s)), **kw) for s in srcs]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inpaint the bottom-right watermark (spec §2.3)")
    ap.add_argument("src", nargs="+", type=Path)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--no-refine", action="store_true", help="inpaint the whole fixed box")
    a = ap.parse_args(argv)
    for r in remove_batch(a.src, a.out_dir, refine=not a.no_refine):
        print(f"{r.src} -> {r.dst} mask={r.mask_pixels}px refined={r.refined}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
