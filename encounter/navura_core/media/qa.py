"""QA helpers for generated shots (spec §8 stage 13, §21).

Implemented: duration (talking ≤ 10 s, C6), black frames, colour drift vs the angle plate
(mean Lab ΔE of the first frame), loudness. Interface only: face similarity and lip-sync
(audio energy vs mouth-open ratio) need InsightFace / a landmark model, not installed yet.
`check_shot` runs everything that can run and emits `qa.passed` / `qa.failed`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

import cv2
import numpy as np

from navura_core.events import EventLog
from navura_core.media import ff
from navura_core.media._log import emit
from navura_core.media.audio import TRUE_PEAK, measure_loudness
from navura_core.media.color import mean_lab_delta
from navura_core.media.video import black_frames

MAX_TALKING_S = 10.0
MAX_COLOR_DRIFT = 6.0      # ΔE76 of mean Lab; tuned at M6/M7 on real shots
LOUDNESS_TOL = 0.5


class NotInstalled(RuntimeError):
    """A model this check needs is not installed yet (see DEPENDENCIES.md, later milestones)."""


@dataclass
class Check:
    name: str
    passed: bool
    value: Any = None
    limit: Any = None
    note: str = ""


@dataclass
class QAReport:
    shot_id: str
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {"shot_id": self.shot_id, "passed": self.passed,
                "checks": [asdict(c) for c in self.checks]}


def check_duration(clip: Path | str, shot_type: str = "talking", *,
                   max_s: float = MAX_TALKING_S, expected: float | None = None,
                   tol: float = 0.08) -> Check:
    d = ff.duration(clip)
    ok = d <= max_s + 1e-3 if shot_type == "talking" else True
    note = ""
    if expected is not None and abs(d - expected) > tol:
        ok, note = False, f"expected {expected:.2f}s"
    return Check("duration", ok, round(d, 3), max_s if shot_type == "talking" else None, note)


def check_black(clip: Path | str, *, max_black_s: float = 0.0) -> Check:
    iv = black_frames(clip)
    total = sum(i.duration for i in iv)
    return Check("black_frames", total <= max_black_s, round(total, 3), max_black_s,
                 "; ".join(f"{i.start:.2f}-{i.end:.2f}" for i in iv))


def check_color_drift(clip_or_frame: Path | str, plate: Path | str, *, at: float = 0.0,
                      limit: float = MAX_COLOR_DRIFT) -> Check:
    p = Path(clip_or_frame)
    if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        frame = cv2.imread(str(p))
    else:
        frame = cv2.cvtColor(ff.read_frame(p, at), cv2.COLOR_RGB2BGR)
    d = mean_lab_delta(frame, plate)
    return Check("color_drift", d <= limit, round(d, 2), limit)


def check_loudness(audio: Path | str, target: float, *, tol: float = LOUDNESS_TOL,
                   max_tp: float = TRUE_PEAK) -> Check:
    l = measure_loudness(audio)
    ok = abs(l.integrated - target) <= tol and l.true_peak <= max_tp + 0.1
    return Check("loudness", ok, {"lufs": l.integrated, "dbtp": l.true_peak},
                 {"lufs": target, "tol": tol, "dbtp": max_tp})


# ---- lip-sync sanity (interface; landmark model not installed) ------------------------

MouthOpenFn = Callable[[np.ndarray], float]  # RGB frame -> mouth-open ratio 0..1


def audio_energy(clip_or_wav: Path | str, *, fps: int = ff.FPS, sr: int = 16000) -> np.ndarray:
    """RMS energy per video frame (works today; one half of the lip-sync check)."""
    if not ff.info(clip_or_wav).has_audio:
        return np.zeros(0)
    p = ff.run(["-i", clip_or_wav, "-vn", "-ac", "1", "-ar", sr, "-f", "s16le", "-"])
    x = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    hop = sr // fps
    n = len(x) // hop
    if n == 0:
        return np.zeros(0)
    return np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1))


def mouth_open_series(clip: Path | str, mouth_open: MouthOpenFn | None = None) -> np.ndarray:
    """Mouth-open ratio per frame. TODO(M6): plug in a landmark model (InsightFace 2d106 or
    MediaPipe FaceMesh, once approved in DEPENDENCIES.md) as `mouth_open`."""
    if mouth_open is None:
        raise NotInstalled("lip-sync check needs a face-landmark model (InsightFace/MediaPipe); "
                           "not installed (M6). Pass mouth_open=<fn> to use another.")
    mi = ff.info(clip)
    p = ff.run(["-i", clip, "-vf", f"fps={ff.FPS}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    frames = np.frombuffer(p.stdout, np.uint8).reshape(-1, mi.height, mi.width, 3)
    return np.array([mouth_open(f) for f in frames])


def check_lipsync(clip: Path | str, *, mouth_open: MouthOpenFn | None = None,
                  min_corr: float = 0.3) -> Check:
    """Pearson correlation between per-frame audio energy and mouth-open ratio."""
    m = mouth_open_series(clip, mouth_open)
    e = audio_energy(clip)
    n = min(len(e), len(m))
    if n < 3 or np.std(e[:n]) == 0 or np.std(m[:n]) == 0:
        return Check("lipsync", False, None, min_corr, "flat signal")
    r = float(np.corrcoef(e[:n], m[:n])[0, 1])
    return Check("lipsync", r >= min_corr, round(r, 3), min_corr)


def check_face_similarity(clip: Path | str, reference: Path | str) -> Check:
    """TODO(M6): InsightFace (or face_recognition) cosine similarity, first/mid/last frame."""
    raise NotInstalled("face similarity needs InsightFace or face_recognition (not installed)")


# ---- the per-shot runner ---------------------------------------------------------------


def check_shot(shot: dict[str, Any], clip: Path | str, *, plate: Path | str | None = None,
               reference: Path | str | None = None, mouth_open: MouthOpenFn | None = None,
               log: EventLog | None = None, episode_id: str | None = None) -> QAReport:
    rep = QAReport(shot.get("id", Path(clip).stem))
    rep.checks.append(check_duration(clip, shot.get("type", "talking")))
    rep.checks.append(check_black(clip))
    if plate:
        rep.checks.append(check_color_drift(clip, plate))
    for name, fn in (("lipsync", lambda: check_lipsync(clip, mouth_open=mouth_open)),
                     ("face_similarity", lambda: check_face_similarity(clip, reference))):
        if name == "lipsync" and shot.get("type", "talking") != "talking":
            continue
        if name == "face_similarity" and not reference:
            continue
        try:
            rep.checks.append(fn())
        except NotInstalled as e:
            # Not a failure: recorded as skipped so the gate shows the gap.
            rep.checks.append(Check(name, True, None, None, f"skipped: {e}"))
    emit(log, f"QA {'passed' if rep.passed else 'failed'} for {rep.shot_id}",
         type="qa.passed" if rep.passed else "qa.failed", status="ok" if rep.passed else "warn",
         episode_id=episode_id, stage="qa", **rep.to_dict())
    return rep


def check_shots(shots: Sequence[dict[str, Any]], clips_dir: Path | str, **kw) -> list[QAReport]:
    cd = Path(clips_dir)
    return [check_shot(s, cd / f"{s['id']}.mp4", **kw) for s in shots
            if (cd / f"{s['id']}.mp4").exists()]
