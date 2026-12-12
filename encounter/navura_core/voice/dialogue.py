"""Dialogue assembly from per-line wavs (spec §8 stage 8 step 5, §21.4).

Both voices go through the same mic chain (EQ, compression, short room reverb) so Nithya
and the guest sound like one room. Lines are laid out with natural gaps (seeded jitter),
negative gaps for interruptions/overlaps, a room-tone bed under everything, then a
two-pass loudnorm to −16 LUFS / −1 dBTP. Writes `dialogue.wav` + `timings.json`
(line_id, speaker, start, end): the shot planner cuts on these times.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from navura_core.events import EventLog
from navura_core.media import ff
from navura_core.media._log import emit
from navura_core.media.audio import DIALOGUE_LUFS, SR, mic_chain, normalize

DEFAULT_GAP = 0.35          # s between turns
SAME_SPEAKER_GAP = 0.18     # s between two lines of the same speaker
JITTER = 0.12


@dataclass
class Line:
    id: str
    speaker: str
    wav: Path
    gap_before: float | None = None   # override; negative = overlap / interruption


@dataclass
class Timing:
    line_id: str
    speaker: str
    start: float
    end: float


def _decode(src: Path, af: str | None, sr: int) -> np.ndarray:
    args = ["-i", src, "-vn", "-ac", "1", "-ar", sr]
    if af:
        args += ["-af", af]
    p = ff.run([*args, "-f", "f32le", "-"])
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def _encode(x: np.ndarray, dst: Path, sr: int) -> None:
    ff.run(["-f", "f32le", "-ar", sr, "-ac", "1", "-i", "-", "-c:a", "pcm_s24le", dst],
           input=x.astype(np.float32).tobytes())


def layout(lines: Sequence[Line], durations: Sequence[float], *, seed: int = 0) -> list[Timing]:
    rng = random.Random(seed)
    out: list[Timing] = []
    t = 0.0
    for i, (ln, d) in enumerate(zip(lines, durations)):
        if i == 0:
            start = 0.0 if ln.gap_before is None else max(0.0, ln.gap_before)
        else:
            if ln.gap_before is not None:
                gap = ln.gap_before
            else:
                base = SAME_SPEAKER_GAP if ln.speaker == lines[i - 1].speaker else DEFAULT_GAP
                gap = max(0.05, base + rng.uniform(-JITTER, JITTER))
            start = max(0.0, t + gap)
        out.append(Timing(ln.id, ln.speaker, round(start, 4), round(start + d, 4)))
        t = start + d
    return out


def assemble_dialogue(lines: Sequence[Line | dict[str, Any]], out_dir: Path | str, *,
                      room_tone: Path | str | None = None, room_tone_db: float = -58.0,
                      head: float = 0.5, tail: float = 0.8, seed: int = 0, sr: int = SR,
                      target_lufs: float = DIALOGUE_LUFS, mic: bool = True,
                      log: EventLog | None = None, episode_id: str | None = None) -> tuple[Path, list[Timing]]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [l if isinstance(l, Line) else Line(l["id"], l["speaker"], Path(l["wav"]),
                                                l.get("gap_before")) for l in lines]
    chain = mic_chain() if mic else None
    clips = [_decode(Path(l.wav), chain, sr) for l in lines]
    tims = layout(lines, [len(c) / sr for c in clips], seed=seed)
    tims = [Timing(t.line_id, t.speaker, round(t.start + head, 4), round(t.end + head, 4))
            for t in tims]
    total = int((max(t.end for t in tims) + tail) * sr) + 1
    mix = np.zeros(total, np.float32)
    for c, t in zip(clips, tims):
        i = int(round(t.start * sr))
        mix[i:i + len(c)] += c
    # room tone bed under everything (§21.4)
    if room_tone is not None:
        bed = _decode(Path(room_tone), None, sr)
        reps = int(np.ceil(total / max(1, len(bed))))
        mix += np.tile(bed, reps)[:total]
    else:
        rng = np.random.default_rng(seed)
        noise = np.cumsum(rng.standard_normal(total)).astype(np.float32)
        noise -= np.convolve(noise, np.ones(480) / 480, mode="same")  # crude high-pass
        noise /= (np.abs(noise).max() + 1e-9)
        mix += noise * (10 ** (room_tone_db / 20))
    raw = out_dir / ".dialogue_raw.wav"
    _encode(mix, raw, sr)
    dst = out_dir / "dialogue.wav"
    loud = normalize(raw, dst, target=target_lufs, sr=sr)
    raw.unlink(missing_ok=True)
    (out_dir / "timings.json").write_text(json.dumps([asdict(t) for t in tims], indent=1))
    emit(log, f"Dialogue assembled: {len(lines)} lines, {total / sr:.1f} s, "
              f"{loud.integrated:.1f} LUFS", episode_id=episode_id, stage="voices",
         artifacts=[dst, out_dir / "timings.json"], lufs=loud.integrated)
    return dst, tims
