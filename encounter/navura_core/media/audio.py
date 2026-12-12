"""Audio helpers: loudness (§21.4), room tone, the shared mic chain (§8 stage 8).

Targets (§21.4): dialogue mix −16 LUFS integrated, −1 dBTP; platform master −14 LUFS, −1 dBTP.
Normalisation is two-pass `loudnorm` (measure, then apply with the measured values, linear
mode when possible) so the result lands within ±0.5 LU.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from navura_core.events import EventLog
from navura_core.media import ff
from navura_core.media._log import emit

DIALOGUE_LUFS = -16.0
MASTER_LUFS = -14.0
TRUE_PEAK = -1.0
LRA = 11.0
SR = 48000


@dataclass
class Loudness:
    integrated: float  # LUFS
    true_peak: float   # dBTP
    lra: float         # LU
    threshold: float


def _loudnorm_json(stderr: str) -> dict:
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.S)
    if not m:
        raise RuntimeError("loudnorm printed no JSON")
    return json.loads(m[-1])


def measure_loudness(src: Path | str) -> Loudness:
    p = ff.run(["-i", src, "-vn", "-af",
                f"loudnorm=I={DIALOGUE_LUFS}:TP={TRUE_PEAK}:LRA={LRA}:print_format=json",
                "-f", "null", "-"])
    d = _loudnorm_json(p.stderr)
    return Loudness(float(d["input_i"]), float(d["input_tp"]), float(d["input_lra"]),
                    float(d["input_thresh"]))


def loudnorm_filter(target_i: float, target_tp: float, measured: Loudness, *,
                    lra: float = LRA) -> str:
    # Linear mode needs target LRA >= measured LRA; raise our LRA ceiling to keep it linear.
    lra = max(lra, min(20.0, measured.lra + 0.5))
    return (f"loudnorm=I={target_i}:TP={target_tp}:LRA={lra}:"
            f"measured_I={measured.integrated}:measured_TP={measured.true_peak}:"
            f"measured_LRA={measured.lra}:measured_thresh={measured.threshold}:"
            f"offset=0:linear=true:print_format=json")


def normalize(src: Path | str, dst: Path | str, *, target: float = DIALOGUE_LUFS,
              true_peak: float = TRUE_PEAK, sr: int = SR, video_copy: bool = True,
              log: EventLog | None = None, episode_id: str | None = None,
              stage: str | None = "voices") -> Loudness:
    """Two-pass loudnorm. Writes wav for .wav dst, else AAC (+ copied video). Returns the
    loudness measured on the output."""
    src, dst = Path(src), Path(dst)
    first = measure_loudness(src)
    af = loudnorm_filter(target, true_peak, first) + f",aresample={sr}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix.lower() == ".wav":
        args = ["-i", src, "-vn", "-af", af, "-c:a", "pcm_s24le", "-ar", sr]
    else:
        mi = ff.info(src)
        args = ["-i", src, "-af", af, *ff.aac("256k", sr)]
        args += (["-c:v", "copy"] if (mi.has_video and video_copy) else ["-vn"])
    ff.run([*args, dst])
    out = measure_loudness(dst)
    emit(log, f"Loudness {out.integrated:.1f} LUFS / {out.true_peak:.1f} dBTP → {dst.name}",
         episode_id=episode_id, stage=stage, artifacts=[dst], target=target,
         before=first.integrated, after=out.integrated, true_peak=out.true_peak)
    return out


def normalize_dialogue(src, dst, **kw) -> Loudness:
    return normalize(src, dst, target=DIALOGUE_LUFS, **kw)


def normalize_master(src, dst, **kw) -> Loudness:
    return normalize(src, dst, target=MASTER_LUFS, stage=kw.pop("stage", "assemble"), **kw)


def room_tone(dst: Path | str, seconds: float, *, level_db: float = -58.0, sr: int = SR,
              seed: int = 7) -> Path:
    """A quiet, low-passed brown-noise bed (stand-in until a real room tone is recorded)."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = dst.with_name(f".{dst.stem}.raw.wav")
    ff.run(["-f", "lavfi", "-i",
            f"anoisesrc=color=brown:sample_rate={sr}:seed={seed}:duration={seconds}:amplitude=0.5",
            "-af", "highpass=f=40,lowpass=f=6000", "-ac", "1", "-c:a", "pcm_s24le", raw])
    try:
        gain = level_db - measure_loudness(raw).integrated
        ff.run(["-i", raw, "-af", f"volume={gain:.2f}dB", "-c:a", "pcm_s24le", dst])
    finally:
        raw.unlink(missing_ok=True)
    return dst


# The same mic chain for both voices (§8 stage 8 step 5): broadcast-dynamic EQ, gentle
# compression, a short small-room reverb. Values are a starting point for the M5 ear test.
MIC_EQ = ("highpass=f=80,equalizer=f=200:t=q:w=1.0:g=-2,equalizer=f=3500:t=q:w=1.2:g=2,"
          "equalizer=f=10000:t=h:w=0.7:g=1.5")
MIC_COMP = "acompressor=threshold=0.125:ratio=3:attack=10:release=120:makeup=1.5"
MIC_REVERB = "aecho=in_gain=0.9:out_gain=0.9:delays=23|37:decays=0.12|0.08"


def mic_chain(*, reverb: bool = True) -> str:
    return ",".join([MIC_EQ, MIC_COMP] + ([MIC_REVERB] if reverb else []))


def sine_wav(dst: Path | str, seconds: float, *, hz: float = 440.0, amp_db: float = -20.0,
             sr: int = SR) -> Path:
    """Synthetic test tone."""
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    ff.run(["-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate={sr}:duration={seconds}",
            "-af", f"volume={amp_db}dB", "-ac", "1", "-c:a", "pcm_s16le", dst])
    return Path(dst)
