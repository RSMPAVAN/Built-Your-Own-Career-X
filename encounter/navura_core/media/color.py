"""Colour match a generated frame to its angle plate (spec §21.2) and measure drift (§8 stage 13).

Reinhard-style transfer in CIE Lab: shift each channel's mean and scale its spread to the
plate's. An optional mask limits the statistics to the region that should match (for a
composited guest: the person matte), so the person takes on the plate's colour cast.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def _load_bgr(p: Path | str | np.ndarray) -> np.ndarray:
    if isinstance(p, np.ndarray):
        return p
    img = cv2.imread(str(p), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(p)
    return img


def to_lab(bgr: np.ndarray) -> np.ndarray:
    """float32 Lab with L in 0–100, a/b roughly −128..127 (true CIE scale)."""
    return cv2.cvtColor(bgr.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)


def lab_stats(bgr: np.ndarray, mask: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    lab = to_lab(bgr).reshape(-1, 3)
    if mask is not None:
        lab = lab[mask.reshape(-1) > 0]
    return lab.mean(0), lab.std(0) + 1e-6


def mean_lab_delta(a: Path | str | np.ndarray, b: Path | str | np.ndarray) -> float:
    """Euclidean distance between the mean Lab colours of two images (ΔE76 of the means)."""
    A, B = _load_bgr(a), _load_bgr(b)
    if A.shape[:2] != B.shape[:2]:
        B = cv2.resize(B, (A.shape[1], A.shape[0]), interpolation=cv2.INTER_AREA)
    return float(np.linalg.norm(lab_stats(A)[0] - lab_stats(B)[0]))


def match_to_plate(src: Path | str | np.ndarray, plate: Path | str | np.ndarray,
                   dst: Path | str | None = None, *, strength: float = 1.0,
                   src_mask: np.ndarray | None = None,
                   plate_mask: np.ndarray | None = None) -> np.ndarray:
    """Return (and optionally write) `src` colour-matched to `plate`. strength 0..1 blends."""
    S, P = _load_bgr(src), _load_bgr(plate)
    s_mean, s_std = lab_stats(S, src_mask)
    p_mean, p_std = lab_stats(P, plate_mask)
    lab = to_lab(S)
    out = (lab - s_mean) * (p_std / s_std) + p_mean
    out = lab + (out - lab) * float(np.clip(strength, 0, 1))
    out[..., 0] = np.clip(out[..., 0], 0, 100)
    bgr = cv2.cvtColor(out.astype(np.float32), cv2.COLOR_LAB2BGR)
    bgr = np.clip(bgr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    if dst is not None:
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(dst), bgr)
    return bgr
