"""Check and clean an image the owner generated in the Gemini app (Manual tasks, owner rule 2026-12-13).

1. Find Gemini's ✦ mark (a semi-transparent white four-point star near the bottom-right corner;
   some images carry two) by matching a star template on a high-pass of the corner.
2. Remove it by cropping, keeping the aspect ratio: the frame is cut just left of the mark (or just
   above it, whichever keeps more). Inpainting smudged straight edges and subtracting the mark left
   a ghost (DECISIONS 2026-12-13), so cropping is the method.
3. Optional face check against reference photos (face_recognition, distance < 0.6 = same person).

The original is never changed: `clean()` writes the cleaned copy to `dst`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

FACE_MATCH = 0.6     # face_recognition distance below this = same person
MATCH_SCORE = 0.70   # template correlation that counts as a mark (busy textures reach ~0.65)
# Where the Gemini app puts the mark for its standard output sizes (measured 2026-12-12/13):
# (width, height) -> (x0, y0, x1, y1). Unknown sizes fall back to template matching.
KNOWN_MARKS = {
    (2816, 1536): (2524, 1244, 2627, 1347),
    (2720, 1530): (2422, 1222, 2553, 1357),
    (2752, 1536): (2450, 1244, 2583, 1362),
}
MIN_WIDTH_16x9 = 1920


@dataclass
class ImageCheck:
    width: int
    height: int
    out_width: int
    out_height: int
    marks: list[list[int]] = field(default_factory=list)  # [x0, y0, x1, y1] in the original
    mark_removed: bool = False
    face_distance: float | None = None
    face_ok: bool | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _star(d: int) -> np.ndarray:
    """Four-point star (astroid) of diameter d, as float 0..1 with a soft edge."""
    r = (d - 1) / 2.0
    y, x = np.mgrid[0:d, 0:d].astype(np.float32)
    u, v = np.abs((x - r) / r), np.abs((y - r) / r)
    m = (np.power(u, 2 / 3) + np.power(v, 2 / 3) <= 1.0).astype(np.float32)
    return cv2.GaussianBlur(m, (0, 0), max(0.6, d / 60))


def find_marks(img: np.ndarray) -> list[tuple[int, int, int, int, float]]:
    """Stars in the bottom-right corner: [(x0, y0, x1, y1, score)], best first. A known Gemini
    size always reports its mark position (score 1.0), plus any extra star found."""
    h, w = img.shape[:2]
    known = KNOWN_MARKS.get((w, h))
    X0, Y0 = int(w * 0.78), int(h * 0.66)
    g = cv2.cvtColor(img[Y0:, X0:], cv2.COLOR_BGR2GRAY).astype(np.float32)
    hp = g - cv2.GaussianBlur(g, (0, 0), max(4.0, w / 150))
    found: list[tuple[int, int, int, int, float]] = []
    for frac in (0.030, 0.035, 0.040, 0.045, 0.050):
        d = max(9, int(w * frac) | 1)
        if d >= min(hp.shape):
            continue
        t = _star(d)
        res = cv2.matchTemplate(hp, t, cv2.TM_CCOEFF_NORMED)
        for _ in range(3):  # up to 3 marks per scale
            _, score, _, (mx, my) = cv2.minMaxLoc(res)
            if score < MATCH_SCORE:
                break
            box = (X0 + mx, Y0 + my, X0 + mx + d, Y0 + my + d, float(score))
            found.append(box)
            cv2.rectangle(res, (max(0, mx - d), max(0, my - d)), (mx + d, my + d), -1.0, -1)
    # merge overlapping hits across scales, keep the best score per mark
    marks: list[tuple[int, int, int, int, float]] = [(*known, 1.0)] if known else []
    for b in sorted(found, key=lambda b: -b[4]):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not any(m[0] <= cx <= m[2] and m[1] <= cy <= m[3] for m in marks):
            marks.append(b)
    return marks


def crop_box(w: int, h: int, marks: list[tuple[int, int, int, int, float]], pad: int | None = None) -> tuple[int, int, int, int]:
    """Largest same-aspect crop that excludes every mark: cut left of the marks or above them.
    The pad covers the mark's soft glow and a few pixels of detection error."""
    if pad is None:
        pad = max(8, int(max(m[2] - m[0] for m in marks) * 0.15))
    left_of = min(m[0] for m in marks) - pad
    above = min(m[1] for m in marks) - pad
    # option A: keep x in [0, left_of), height scaled, centred vertically
    wa = max(1, left_of)
    ha = int(round(wa * h / w))
    # option B: keep y in [0, above), width scaled, centred horizontally
    hb = max(1, above)
    wb = int(round(hb * w / h))
    if wa >= wb:
        y0 = (h - ha) // 2
        return 0, y0, wa, y0 + ha
    x0 = (w - wb) // 2
    return x0, 0, x0 + wb, hb


def face_distance(img_bgr: np.ndarray, refs: list[Path]) -> float | None:
    """Smallest distance between the largest face in the image and any reference face."""
    import face_recognition as fr  # noqa: PLC0415 - heavy import, only when a face check is asked

    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    locs = fr.face_locations(rgb)
    if not locs:
        return None
    big = max(locs, key=lambda b: (b[2] - b[0]) * (b[1] - b[3]))
    enc = fr.face_encodings(rgb, [big])
    if not enc:
        return None
    ref_encs = []
    for r in refs:
        e = fr.face_encodings(fr.load_image_file(str(r)))
        if e:
            ref_encs.append(e[0])
    if not ref_encs:
        return None
    return float(min(fr.face_distance(ref_encs, enc[0])))


def clean(src: Path | str, dst: Path | str, *, face_refs: list[Path] | None = None,
          expect_16x9: bool = True) -> ImageCheck:
    src, dst = Path(src), Path(dst)
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"{src.name} is not a readable image")
    h, w = img.shape[:2]
    marks = find_marks(img)
    out = img
    if marks:
        x0, y0, x1, y1 = crop_box(w, h, marks)
        out = img[y0:y1, x0:x1]
    oh, ow = out.shape[:2]
    chk = ImageCheck(width=w, height=h, out_width=ow, out_height=oh,
                     marks=[list(m[:4]) for m in marks], mark_removed=bool(marks))
    if marks:
        chk.notes.append(f"Gemini mark removed by cropping to {ow}x{oh}")
    if expect_16x9:
        if abs(ow / oh - 16 / 9) > 0.03:
            chk.notes.append(f"not 16:9 ({ow}x{oh}); ask Gemini for a 16:9 landscape image")
        if ow < MIN_WIDTH_16x9:
            chk.notes.append(f"below 1080p after cleaning ({ow}px wide); it will be upscaled")
    if face_refs:
        dist = face_distance(out, [Path(p) for p in face_refs])
        chk.face_distance = None if dist is None else round(dist, 3)
        chk.face_ok = None if dist is None else dist < FACE_MATCH
        if dist is None:
            chk.notes.append("no face found to compare")
        elif not chk.face_ok:
            chk.notes.append(f"face does not match the references (distance {dist:.2f}); regenerate")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(dst), out):
        raise OSError(f"could not write {dst}")
    return chk


def pick_best(checks: dict[str, dict]) -> tuple[str | None, str]:
    """System pick among uploaded versions (owner rule 2026-12-13: system picks, owner may overrule)."""
    if not checks:
        return None, "no images uploaded"

    def key(item: tuple[str, dict]):
        _, c = item
        face = c.get("face_ok")
        dist = c.get("face_distance")
        return (face is False,                       # a face mismatch loses
                dist if dist is not None else 1.0,   # then the closest face
                -(c.get("out_width", 0) * c.get("out_height", 0)))  # then the larger image
    path, c = sorted(checks.items(), key=key)[0]
    why = []
    if c.get("face_distance") is not None:
        why.append(f"closest face match ({c['face_distance']:.2f})")
    why.append(f"{c.get('out_width')}x{c.get('out_height')}")
    if len(checks) > 1:
        why.append(f"best of {len(checks)} versions")
    return path, ", ".join(why)
