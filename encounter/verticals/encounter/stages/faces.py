"""Face checks for guest_look, frames and QA (spec §8 stages 7/11/13; owner choice in DECISIONS.md:
MediaPipe for landmarks, face_recognition/dlib for identity; InsightFace rejected for its licence).

- Identity: face_recognition 128-d encodings; distance < 0.6 = same person (the library's
  standard threshold; Nithya w1 vs w2 measured 0.275).
- Mouth open (lip-sync sanity): MediaPipe FaceLandmarker `jawOpen` blendshape when its model file
  exists (`MEDIAPIPE_FACE_LANDMARKER` or `data/models/face_landmarker.task`, a one-time download the
  owner approves), else the dlib lip landmarks from face_recognition (no download).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

import numpy as np

SAME_PERSON = 0.6
MAX_SIDE = 900  # downscale before detection: dlib HOG is slow on 2816-px refs

with warnings.catch_warnings():  # face_recognition_models imports pkg_resources (pinned setuptools)
    warnings.simplefilter("ignore")
    import face_recognition as fr


def load_rgb(src: Path | str | np.ndarray, max_side: int = MAX_SIDE) -> np.ndarray:
    if isinstance(src, np.ndarray):
        img = src
    else:
        from PIL import Image
        img = np.array(Image.open(src).convert("RGB"))
    h, w = img.shape[:2]
    k = max(h, w) / max_side
    if k > 1:
        import cv2
        img = cv2.resize(img, (int(w / k), int(h / k)), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(img[:, :, :3])


@dataclass
class FaceInfo:
    box: tuple[int, int, int, int]  # top, right, bottom, left (in the downscaled image)
    encoding: np.ndarray
    area_frac: float


def faces(img: np.ndarray, upsample: int = 1) -> list[FaceInfo]:
    locs = fr.face_locations(img, number_of_times_to_upsample=upsample)
    if not locs:
        return []
    encs = fr.face_encodings(img, known_face_locations=locs)
    hw = img.shape[0] * img.shape[1]
    out = [FaceInfo(l, e, (l[2] - l[0]) * (l[1] - l[3]) / hw) for l, e in zip(locs, encs)]
    return sorted(out, key=lambda f: -f.area_frac)


def encode_refs(paths: Iterable[Path | str]) -> list[np.ndarray]:
    """One encoding (the largest face) per reference image that has a face."""
    out = []
    for p in paths:
        fs = faces(load_rgb(p))
        if fs:
            out.append(fs[0].encoding)
    return out


def min_distance(enc: np.ndarray, refs: Sequence[np.ndarray]) -> float:
    if not len(refs):
        return 1.0
    return float(np.min(fr.face_distance(np.array(refs), enc)))


def best_distance(img: np.ndarray, refs: Sequence[np.ndarray]) -> tuple[float, int]:
    """(smallest distance of any face in `img` to `refs`, number of faces found)."""
    fs = faces(img)
    if not fs:
        return 1.0, 0
    return min(min_distance(f.encoding, refs) for f in fs), len(fs)


@dataclass
class IdentityResult:
    passed: bool
    distances: dict[str, float] = field(default_factory=dict)  # person -> median distance
    note: str = ""


def check_identity(frames: Sequence[np.ndarray], refs_by_person: dict[str, Sequence[np.ndarray]],
                   expected: Sequence[str], *, limit: float = SAME_PERSON) -> IdentityResult:
    """Every expected person must be found (median over the sampled frames < limit)."""
    dist: dict[str, list[float]] = {p: [] for p in expected}
    for fr_img in frames:
        fs = faces(load_rgb(fr_img))
        for p in expected:
            refs = refs_by_person.get(p) or []
            dist[p].append(min((min_distance(f.encoding, refs) for f in fs), default=1.0))
    med = {p: round(float(np.median(v)), 3) if v else 1.0 for p, v in dist.items()}
    missing = [p for p in expected if not refs_by_person.get(p)]
    bad = [p for p, d in med.items() if d >= limit]
    note = "; ".join([f"no reference faces for {p}" for p in missing] +
                     [f"{p} distance {med[p]} >= {limit}" for p in bad if p not in missing])
    return IdentityResult(not bad, med, note)


# ---- mouth open ---------------------------------------------------------------------------

def _dist(a, b) -> float:
    return float(np.hypot(a[0] - b[0], a[1] - b[1]))


def mouth_open_dlib(frame: np.ndarray) -> float:
    """Inner-lip gap / mouth width from the dlib 68-point landmarks; 0 when no face."""
    img = load_rgb(frame, 640)
    lms = fr.face_landmarks(img)
    if not lms:
        return 0.0
    lm = lms[0]
    top, bot = lm["top_lip"], lm["bottom_lip"]
    width = _dist(top[0], top[6]) or 1.0
    # face_recognition: points 7-11 of each lip are the inner contour
    gap = np.mean([abs(b[1] - t[1]) for t, b in zip(top[8:11], reversed(bot[8:11]))])
    return float(min(1.0, gap / width))


def mediapipe_model_path(env: dict[str, str], root: Path) -> Path | None:
    p = Path(env.get("MEDIAPIPE_FACE_LANDMARKER") or root / "data" / "models" / "face_landmarker.task")
    return p if p.is_file() else None


def mediapipe_mouth_open(model: Path) -> Callable[[np.ndarray], float]:
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model)), output_face_blendshapes=True, num_faces=2))

    def fn(frame: np.ndarray) -> float:
        res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame)))
        if not res.face_blendshapes:
            return 0.0
        return float(next((b.score for b in res.face_blendshapes[0] if b.category_name == "jawOpen"), 0.0))

    return fn


def default_mouth_open(env: dict[str, str], root: Path) -> Callable[[np.ndarray], float]:
    model = mediapipe_model_path(env, root)
    return mediapipe_mouth_open(model) if model else mouth_open_dlib
