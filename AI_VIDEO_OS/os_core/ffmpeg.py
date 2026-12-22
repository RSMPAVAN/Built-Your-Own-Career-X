"""Thin ffmpeg helpers (adapted from encounter/navura_core/media/ff.py)."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

REC709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def run(args: list, *, input: bytes | None = None) -> subprocess.CompletedProcess:
    cmd = ["ffmpeg", "-hide_banner", "-y", *([] if input is not None else ["-nostdin"]), *map(str, args)]
    p = subprocess.run(cmd, input=input, capture_output=True)
    if p.returncode:
        raise RuntimeError("ffmpeg failed: " + "\n".join(p.stderr.decode(errors="replace").splitlines()[-12:]))
    return p


def probe(path: Path) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", str(path)],
                       capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def video_info(path: Path) -> dict:
    d = probe(path)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    n, k = v["r_frame_rate"].split("/")
    return {"width": v["width"], "height": v["height"], "fps": int(n) / int(k), "frames": int(v.get("nb_frames", 0)),
            "duration": float(d["format"]["duration"]), "audio": any(s["codec_type"] == "audio" for s in d["streams"])}


def decode(path: Path, sr: int, af: str | None = None) -> np.ndarray:
    p = run(["-i", path, "-vn", "-ac", 1, "-ar", sr, *(["-af", af] if af else []), "-f", "f32le", "-"])
    return np.frombuffer(p.stdout, np.float32).copy()


def encode(x: np.ndarray, path: Path, sr: int) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    run(["-f", "f32le", "-ar", sr, "-ac", 1, "-i", "-", "-c:a", "pcm_s24le", path], input=x.astype(np.float32).tobytes())
    return path


def loudness(path: Path) -> dict:
    p = run(["-i", path, "-vn", "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"])
    d = json.loads(re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr.decode(errors="replace"), re.S)[-1])
    return {"lufs": float(d["input_i"]), "dbtp": float(d["input_tp"])}


class VideoWriter:
    """Raw BGR frames in, H.264 out; the sound is muxed in the same pass."""

    def __init__(self, path: Path, w: int, h: int, fps: int, audio: Path | None = None, crf: int = 17):
        self.path, self.n = Path(path), 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.logpath = self.path.with_suffix(".ffmpeg.log")
        self.log = open(self.logpath, "wb")  # a file, so a chatty encoder can't block us
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps),
               "-i", "-", *(["-i", str(audio)] if audio else []), "-map", "0:v", *(["-map", "1:a"] if audio else []),
               "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-crf", str(crf), "-preset", "fast",
               "-pix_fmt", "yuv420p", *REC709, "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(self.path)]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=self.log)

    def write(self, frame: np.ndarray) -> None:
        self.p.stdin.write(frame.tobytes())
        self.n += 1

    def close(self) -> Path:
        self.p.stdin.close()
        rc = self.p.wait()
        self.log.close()
        if rc:
            raise RuntimeError("video encode failed: " + self.logpath.read_text(errors="replace")[-800:])
        self.logpath.unlink()
        return self.path
