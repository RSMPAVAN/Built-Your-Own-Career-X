"""Thin FFmpeg/ffprobe runner shared by every media helper (spec §6: FFmpeg for assembly).

All helpers call `run()` so failures carry the command and the stderr tail, and so
every heavy call can be wrapped by the one-heavy-job semaphore (§21.6).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

FPS = 25  # one frame rate end to end (§21.2)


class FFmpegError(RuntimeError):
    def __init__(self, cmd: Sequence[str], returncode: int, stderr: str):
        self.cmd, self.returncode, self.stderr = list(cmd), returncode, stderr
        tail = "\n".join(stderr.strip().splitlines()[-15:])
        super().__init__(f"ffmpeg failed ({returncode}): {' '.join(map(str, cmd))[:400]}\n{tail}")


def ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return shutil.which("ffprobe") or "ffprobe"


def run(args: Sequence[Any], *, input: bytes | None = None, check: bool = True,
        timeout: float | None = None) -> subprocess.CompletedProcess:
    """Run ffmpeg with `-hide_banner -nostdin -y` and the given args."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-y"] + ([] if input is not None else ["-nostdin"]) \
        + [str(a) for a in args]
    p = subprocess.run(cmd, input=input, capture_output=True, timeout=timeout)
    stderr = p.stderr.decode(errors="replace")
    if check and p.returncode != 0:
        raise FFmpegError(cmd, p.returncode, stderr)
    return subprocess.CompletedProcess(cmd, p.returncode, p.stdout, stderr)


def probe(path: Path | str) -> dict[str, Any]:
    cmd = [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
           str(path)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise FFmpegError(cmd, p.returncode, p.stderr)
    return json.loads(p.stdout)


@dataclass
class MediaInfo:
    duration: float
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool = False
    has_video: bool = False
    sample_rate: int | None = None
    channels: int | None = None
    timecode: str | None = None


def _rate(s: str | None) -> float | None:
    if not s or s in ("0/0",):
        return None
    if "/" in s:
        n, d = s.split("/")
        return float(n) / float(d) if float(d) else None
    return float(s)


def info(path: Path | str) -> MediaInfo:
    d = probe(path)
    fmt = d.get("format", {})
    mi = MediaInfo(duration=float(fmt.get("duration") or 0.0))
    tags = fmt.get("tags", {}) or {}
    mi.timecode = tags.get("timecode")
    for s in d.get("streams", []):
        if s.get("codec_type") == "video" and not mi.has_video:
            mi.has_video = True
            mi.width, mi.height = s.get("width"), s.get("height")
            mi.fps = _rate(s.get("avg_frame_rate")) or _rate(s.get("r_frame_rate"))
            mi.timecode = mi.timecode or (s.get("tags", {}) or {}).get("timecode")
        elif s.get("codec_type") == "audio" and not mi.has_audio:
            mi.has_audio = True
            mi.sample_rate = int(s["sample_rate"]) if s.get("sample_rate") else None
            mi.channels = s.get("channels")
        elif s.get("codec_type") == "data":
            mi.timecode = mi.timecode or (s.get("tags", {}) or {}).get("timecode")
    return mi


def duration(path: Path | str) -> float:
    return info(path).duration


def frame_count(path: Path | str) -> int:
    cmd = [ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-count_packets",
           "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise FFmpegError(cmd, p.returncode, p.stderr)
    return int(p.stdout.strip().split(",")[0])


def read_frame(path: Path | str, t: float, *, width: int | None = None,
               height: int | None = None):
    """Decode one RGB frame at time t as a numpy array (H, W, 3) uint8."""
    import numpy as np

    mi = info(path)
    w, h = width or mi.width, height or mi.height
    args = ["-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1"]
    if width or height:
        args += ["-vf", f"scale={w}:{h}"]
    args += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = run(args)
    return np.frombuffer(p.stdout, dtype=np.uint8).reshape(h, w, 3)


# Encoding defaults: Rec.709 everywhere (§21.2).
REC709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def x264(crf: int = 18, preset: str = "medium") -> list[str]:
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
            *REC709]


def aac(bitrate: str = "192k", sr: int = 48000) -> list[str]:
    return ["-c:a", "aac", "-b:a", bitrate, "-ar", str(sr)]
