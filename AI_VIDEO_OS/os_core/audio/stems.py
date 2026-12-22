"""Isolated 48 kHz stems: anchor.wav, guest.wav, bed.wav (room tone) and master.wav, all the same length.

anchor + guest + bed = master, sample for sample: every stem gets the same gain curve. Lip-sync reads a
speaker's own stem and never the master. Layout and mic chain adapted from encounter/navura_core/voice."""
from __future__ import annotations

import random
import re
from pathlib import Path

import numpy as np
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import resample_poly

from os_core import ffmpeg as ff
from os_core.config import SR, Profile, write_json

MIC = ("highpass=f=80,equalizer=f=200:t=q:w=1.0:g=-2,equalizer=f=3500:t=q:w=1.2:g=2,equalizer=f=10000:t=h:w=0.7:g=1.5,"
       "acompressor=threshold=0.125:ratio=3:attack=10:release=120:makeup=1.5,"
       "aecho=in_gain=0.9:out_gain=0.9:delays=23|37:decays=0.12|0.08")
GAP, SAME_GAP, JITTER = 0.35, 0.18, 0.12


def layout(lines: list[dict], durations: list[float], *, head: float, seed: int = 0) -> list[dict]:
    """Start and end of each line. gap_before overrides the natural gap; negative = interruption."""
    rng, t, out = random.Random(seed), head, []
    for i, (ln, d) in enumerate(zip(lines, durations, strict=True)):
        gap = ln.get("gap_before")
        if gap is None:
            gap = 0.0 if i == 0 else max(0.05, (SAME_GAP if ln["speaker"] == lines[i - 1]["speaker"] else GAP)
                                         + rng.uniform(-JITTER, JITTER))
        start = max(0.0, t + gap)
        out.append({"id": ln["id"], "speaker": ln["speaker"], "start": round(start, 4), "end": round(start + d, 4)})
        t = start + d
    return out


def _bed(n: int, db: float, seed: int) -> np.ndarray:
    x = np.random.default_rng(seed).standard_normal(n)
    x = uniform_filter1d(x, 24) - uniform_filter1d(x, 960)
    return (x / x.std() * 10 ** (db / 20)).astype(np.float32)


def limiter(x: np.ndarray, ceiling: float) -> np.ndarray:
    """Gain curve (<= 1) that keeps the true peak of x*g under the ceiling, with a 5 ms look-ahead.
    Peaks are read at 4x the sample rate: the wave can rise above the samples on either side of it."""
    w = SR // 200 | 1
    peak = np.abs(resample_poly(x, 4, 1)[:len(x) * 4]).reshape(-1, 4).max(1)
    need = np.minimum(1.0, ceiling / np.maximum(np.maximum(peak, np.abs(x)), 1e-9))
    return uniform_filter1d(minimum_filter1d(need, 2 * w + 1), w)


def build(lines: list[dict], base: Path, out: Path, profile: Profile, *, head: float = 2.5, tail: float = 1.0,
          bed_db: float = -58.0, seed: int = 0) -> dict:
    speakers = {ln["speaker"] for ln in lines}
    if not speakers <= {"anchor", "guest"}:
        raise ValueError(f"speakers must be anchor or guest, got {sorted(speakers)}")
    clips = [ff.decode(base / ln["wav"], SR, MIC) for ln in lines]
    times = layout(lines, [len(c) / SR for c in clips], head=head, seed=seed)
    frames = int(np.ceil((max(t["end"] for t in times) + tail) * profile.fps))
    if frames > profile.max_seconds * profile.fps:
        raise ValueError(f"{frames / profile.fps:.0f} s is over the {profile.max_seconds} s limit")
    n = frames * SR // profile.fps                      # whole number of video frames
    stem = {s: np.zeros(n, np.float32) for s in ("anchor", "guest")}
    for c, t in zip(clips, times):
        i = round(t["start"] * SR)
        m = min(len(c), n - i)
        stem[t["speaker"]][i:i + m] += c[:m]
    stem["bed"] = _bed(n, bed_db, seed)

    tmp = out / ".measure.wav"
    raw = sum(stem.values())
    gain = 10 ** ((profile.lufs - ff.loudness(ff.encode(raw, tmp, SR))["lufs"]) / 20)
    ceiling = 10 ** ((profile.true_peak - 0.2) / 20)
    for _ in range(5):                                  # limiting lowers loudness a little: correct and re-measure
        g = gain * limiter(raw * gain, ceiling)
        got = ff.loudness(ff.encode(raw * g, tmp, SR))
        if abs(got["lufs"] - profile.lufs) <= 0.2:
            break
        gain *= 10 ** ((profile.lufs - got["lufs"]) / 20)
    tmp.unlink()
    stem = {k: (v * g).astype(np.float32) for k, v in stem.items()}
    for k, v in stem.items():
        ff.encode(v, out / f"{k}.wav", SR)
    ff.encode(sum(stem.values()), out / "master.wav", SR)
    info = {"fps": profile.fps, "frames": frames, "seconds": round(frames / profile.fps, 3), "lines": times,
            "loudness": got, "wpm": wpm(lines, times)}
    write_json(out / "timings.json", info)
    return info


def wpm(lines: list[dict], times: list[dict]) -> dict:
    """Measured words per minute for each speaker."""
    out = {}
    for s in ("anchor", "guest"):
        sec = sum(t["end"] - t["start"] for t in times if t["speaker"] == s)
        words = sum(len(re.findall(r"[\w']+", ln.get("text", ""))) for ln in lines if ln["speaker"] == s)
        out[s] = round(words * 60 / sec, 1) if sec else None
    return out


def pauses(stem: Path, start: float, end: float, *, min_s: float = 0.16) -> list[float]:
    """Middles of the quiet gaps inside [start, end] of one speaker's stem: the places a cut can go."""
    x = ff.decode(stem, 16000)[int(start * 16000):int(end * 16000)]
    hop = 160
    if len(x) < hop:
        return []
    e = np.sqrt((x[:len(x) // hop * hop].reshape(-1, hop) ** 2).mean(1))
    quiet = np.append(e < max(1e-4, np.percentile(e, 90) * 0.12), False)
    out, a = [], None
    for i, q in enumerate(quiet):
        if q and a is None:
            a = i
        elif not q and a is not None:
            if (i - a) * 0.01 >= min_s and a > 0 and i < len(quiet) - 1:
                out.append(round(start + (a + i) / 2 * 0.01, 3))
            a = None
    return out


def engine_audio(stem: Path, start: float, end: float, out: Path, *, fps: int, engine_fps: int, pad: float = 0.2) -> Path:
    """The slice an engine hears: own stem, padded, 16 kHz mono. If the engine only makes engine_fps video, the
    slice is sped up by engine_fps/fps; its frames, played at fps, then line up with the original sound
    (24 fps from a 25 fps model without dropping or inventing a frame)."""
    tempo = engine_fps / fps
    af = f"atrim={max(0, start - pad)}:{end + pad},asetpts=PTS-STARTPTS" + (f",atempo={tempo:.8f}" if tempo != 1 else "")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    ff.run(["-i", stem, "-af", af, "-ac", 1, "-ar", 16000, "-c:a", "pcm_s16le", out])
    return out
