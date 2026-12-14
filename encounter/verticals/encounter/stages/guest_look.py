"""Stage 7, guest look (spec §8 stage 7): real images of the guest -> scored reference set.

Gather: the owner's uploads only (brief `uploads`, `episodes/<id>/guest/sources/`,
`library/guests/<slug>/sources/`, or a Manual task asking for 20-40 photos from Wikimedia
Commons, official or press pages). There is no scraping code: the owner collects the photos
within each site's terms and notes the licence.

Score: sharpness (variance of the Laplacian), resolution, face size, frontal-ness (yaw from the
dlib landmarks), black-and-white flag (needs restore/colourise). Identity: face_recognition
encodings; the medoid face is the guest, and any photo >= 0.6 from it is dropped as a different
person (the face-similarity check vs the source set). Output: `guest/reference_set/` with
`front.*`, `three_quarter.*`, the top refs and `manifest.json`; G4 options = the top 2-3 fronts.
Seated-in-studio refs are made by the frames stage (composite job).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from navura_core.contract import GateOption
from verticals.encounter import schemas as s
from verticals.encounter.stages import faces as F
from verticals.encounter.stages.consent import ensure_consent
from verticals.encounter.stages.common import (IMAGE_EXT, copy_into, edir, options_key, prereq,
                                               wait_manual_approved, write_gate_options)

MIN_SOURCES = 3   # below this the owner is asked for photos (20-40 is the target)
MAX_REFS = 8

GATHER_PROMPT = (
    "Upload 20-40 real photos of {name} (at least 3). Good sources: Wikimedia Commons, the official "
    "site or press kit, reputable archives, or your own photos. Respect each site's terms and note the "
    "licence in a .txt next to the images. Prefer sharp, front-facing and three-quarter portraits from "
    "the life period the episode is about; one person per photo; no watermarks. Black-and-white is fine "
    "(it is flagged for restoration).")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "guest"


@dataclass
class Candidate:
    path: str
    width: int
    height: int
    sharpness: float
    faces: int
    face_area: float = 0.0
    yaw: float | None = None
    bw: bool = False
    distance: float | None = None  # to the guest identity (medoid)
    consistent: bool = True
    score: float = 0.0
    notes: list[str] = field(default_factory=list)


def _yaw(img: np.ndarray) -> float | None:
    lms = F.fr.face_landmarks(img)
    if not lms:
        return None
    lm = lms[0]
    le, re_ = np.mean(lm["left_eye"], 0), np.mean(lm["right_eye"], 0)
    nose = np.mean(lm["nose_tip"], 0)
    eye_d = float(np.hypot(*(re_ - le))) or 1.0
    return float((nose[0] - (le[0] + re_[0]) / 2) / eye_d)


def analyse(path: Path, rel: str) -> tuple[Candidate, np.ndarray | None]:
    rgb = F.load_rgb(path)
    full = cv2.imread(str(path))
    h, w = full.shape[:2] if full is not None else rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sat = float(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[:, :, 1].mean())
    fs = F.faces(rgb)
    c = Candidate(rel, w, h, round(sharp, 1), len(fs), bw=sat < 12)
    if c.bw:
        c.notes.append("black-and-white: restore/colourise before compositing")
    enc = None
    if fs:
        c.face_area = round(fs[0].area_frac, 4)
        enc = fs[0].encoding
        y = _yaw(rgb)
        c.yaw = round(y, 3) if y is not None else None
        if len(fs) > 1:
            c.notes.append(f"{len(fs)} faces: the largest is used")
    return c, enc


def score(c: Candidate) -> float:
    sharp = min(1.0, c.sharpness / 300.0)
    res = min(1.0, min(c.width, c.height) / 1024.0)
    frontal = 1.0 - min(1.0, abs(c.yaw) * 2.5) if c.yaw is not None else 0.0
    size = min(1.0, c.face_area / 0.08) if c.faces else 0.0
    return round(0.35 * sharp + 0.25 * res + 0.25 * frontal + 0.15 * size, 4)


def identity(encs: list[np.ndarray | None]) -> int | None:
    """Index of the medoid face: the one most other photos agree with."""
    idx = [i for i, e in enumerate(encs) if e is not None]
    if not idx:
        return None
    best, best_n = idx[0], -1.0
    for i in idx:
        d = [F.min_distance(encs[j], [encs[i]]) for j in idx if j != i]
        n_close = sum(x < F.SAME_PERSON for x in d) - (np.mean(d) if d else 0) / 10
        if n_close > best_n:
            best, best_n = i, n_close
    return best


def gather(n, state: s.EpisodeState, name: str, uploads: list[str]) -> list[str]:
    root, eid = n.rt.root, state.episode_id
    rels: list[str] = []
    for u in uploads or []:
        if isinstance(u, str) and Path(u).suffix.lower() in IMAGE_EXT and (root / u).is_file():
            rels.append(u)
    for d in (edir(n.rt, eid) / "guest" / "sources", root / "library" / "guests" / slug(name) / "sources"):
        if d.is_dir():
            rels += [str(p.relative_to(root)) for p in sorted(d.iterdir()) if p.suffix.lower() in IMAGE_EXT]
    return list(dict.fromkeys(rels))


def run(n, state: s.EpisodeState) -> dict:
    ensure_consent(n, state, "likeness")  # a living guest's likeness needs their approval (2026-12-15)
    brief = n.brief(state)
    name = brief.guest_name.value
    gt = brief.guest_type.value or "human"
    rels = gather(n, state, name, brief.uploads.value)
    if len(rels) < MIN_SOURCES:
        mt = wait_manual_approved(n.rt, episode_id=state.episode_id, stage="guest_look",
                                  title=f"Photos of {name} for the guest look",
                                  prompt=GATHER_PROMPT.format(name=name), kind="other",
                                  key=n.key(state, "guest_look", "photos"))
        rels = list(dict.fromkeys(rels + [u for u in mt.uploads if Path(u).suffix.lower() in IMAGE_EXT]))
    with n.step(state, "guest_look") as ev:
        if not rels:
            raise prereq(ev, f"no photos of {name}", "upload photos on the Manual tasks page")
        cands, encs = [], []
        for r in rels:
            c, e = analyse(n.rt.abs(r), r)
            cands.append(c)
            encs.append(e)
        ref_i = identity(encs) if gt == "human" else None
        for c, e in zip(cands, encs):
            c.score = score(c)
            if gt != "human":
                continue
            if e is None:
                c.consistent = False
                c.notes.append("no face found")
            elif ref_i is not None:
                c.distance = round(F.min_distance(e, [encs[ref_i]]), 3)
                c.consistent = c.distance < F.SAME_PERSON
                if not c.consistent:
                    c.notes.append(f"face distance {c.distance} >= {F.SAME_PERSON}: a different person?")
        usable = sorted([c for c in cands if c.consistent], key=lambda c: -c.score)
        if not usable:
            raise prereq(ev, f"none of the {len(cands)} photos shows one clear face of {name}",
                         "upload sharper, front-facing portraits of the guest")
        out = n.rt.abs(n.epath(state, "guest/reference_set"))
        front = max(usable, key=lambda c: (c.yaw is not None, -abs(c.yaw or 9), c.score))
        tq = [c for c in usable if c.yaw is not None and 0.15 <= abs(c.yaw) <= 0.7 and c is not front]
        picks: dict[str, str] = {}
        picks["front"] = n.rt.rel(copy_into(n.rt.abs(front.path), out / f"front{Path(front.path).suffix.lower()}"))
        if tq:
            t = max(tq, key=lambda c: c.score)
            picks["three_quarter"] = n.rt.rel(copy_into(n.rt.abs(t.path), out / f"three_quarter{Path(t.path).suffix.lower()}"))
        refs = [n.rt.rel(copy_into(n.rt.abs(c.path), out / f"ref_{i + 1:02d}{Path(c.path).suffix.lower()}"))
                for i, c in enumerate(usable[:MAX_REFS])]
        missing_views = [v for v in ("front", "three_quarter") if v not in picks]
        manifest = {"guest": name, "slug": slug(name), "guest_type": gt, "stub": False,
                    "sources": len(cands), "usable": len(usable), "picks": picks, "refs": refs,
                    "seated": "made by the frames stage (composite job over the guest-angle plates)",
                    "missing_views": missing_views, "needs_restore": [c.path for c in usable if c.bw],
                    "candidates": [asdict(c) for c in sorted(cands, key=lambda c: -c.score)]}
        rel = n.write(ev, n.epath(state, "guest/reference_set/manifest.json"), manifest, "continuity-supervisor")
        ordered = [front] + [c for c in usable if c is not front]
        opts = []
        for i, c in enumerate(ordered[:3]):
            dist = f", distance {c.distance}" if c.distance is not None else ""
            opts.append(GateOption(option_id=chr(65 + i), artifact_paths=[c.path, rel],
                                   summary=f"Front reference {Path(c.path).name} (score {c.score}{dist})"))
        if len(opts) == 1:  # a gate needs 2-3 options (§9)
            opts.append(GateOption(option_id="B", artifact_paths=[rel],
                                   summary="Not good enough yet: redo with more photos (note what to look for)"))
        o = write_gate_options(n, ev, state, "g4_guest_image", opts)
        ev.summary = (f"Guest look: {len(usable)}/{len(cands)} photos usable, front {Path(front.path).name}"
                      + (f", missing {missing_views}" if missing_views else ""))
    return {"stage": "guest_look", "artifacts": {**state.artifacts, "reference_set": rel,
                                                 options_key("g4_guest_image"): o}}
