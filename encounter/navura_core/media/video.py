"""FFmpeg video helpers (spec §8 stages 12–15, §21.2, §21.5).

- conform_fps: one frame rate end to end, 25 fps, with frame interpolation (§21.2)
- review_proxy: 540p proxy with burned-in timecode for G8/G9 reviews (§21.5)
- apply_lut / finish: one show LUT per episode, light grain + vignette (§8 stage 14)
- black_frames: blackdetect intervals (§8 stage 13)
- render_short: 9:16 short from the per-speaker clips, not cropped from the wide (§21.5)

This FFmpeg build has no `drawtext` (no libfreetype), so the timecode is drawn with Pillow
and overlaid from a raw RGBA pipe; the stream also carries a `timecode` tag.
"""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from navura_core.events import EventLog
from navura_core.media import ff
from navura_core.media._log import emit
from navura_core.media.ff import FPS

# ---- frame rate ---------------------------------------------------------------------


def conform_fps(src: Path | str, dst: Path | str, *, fps: int = FPS, method: str = "mci",
                crf: int = 16, log: EventLog | None = None, episode_id: str | None = None) -> Path:
    """Re-time a clip to `fps`. method: "mci" motion-compensated interpolation (default,
    for generated shots at 16/24/30 fps), "blend" frame blending, "fps" drop/duplicate."""
    src, dst = Path(src), Path(dst)
    vf = {
        "mci": f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1",
        "blend": f"framerate=fps={fps}",
        "fps": f"fps={fps}",
    }[method]
    mi = ff.info(src)
    if mi.fps and abs(mi.fps - fps) < 1e-3:
        vf = f"fps={fps}"  # already right; still normalise timestamps
    dst.parent.mkdir(parents=True, exist_ok=True)
    args = ["-i", src, "-vf", vf, "-r", fps, *ff.x264(crf)]
    args += (["-c:a", "copy"] if mi.has_audio else ["-an"])
    ff.run([*args, dst])
    emit(log, f"Conformed {src.name} to {fps} fps ({method})", episode_id=episode_id,
         stage="shot_gen", artifacts=[dst], src_fps=mi.fps)
    return dst


# ---- timecode + proxy ---------------------------------------------------------------


def frames_to_tc(n: int, fps: int = FPS) -> str:
    f = n % fps
    s = n // fps
    return f"{s // 3600:02d}:{(s // 60) % 60:02d}:{s % 60:02d}:{f:02d}"


def tc_to_frames(tc: str, fps: int = FPS) -> int:
    h, m, s, f = (int(x) for x in tc.split(":"))
    return ((h * 60 + m) * 60 + s) * fps + f


_FONT_CANDIDATES = ["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Monaco.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]


def _font(size: int) -> ImageFont.ImageFont:
    for f in _FONT_CANDIDATES:
        if Path(f).exists():
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


class TimecodeOverlay:
    """Renders 'HH:MM:SS:FF' boxes; caches the ten digit glyphs for speed."""

    def __init__(self, height: int = 540, label: str = ""):
        self.size = max(14, height // 22)
        self.font = _font(self.size)
        self.label = label
        sample = (label + "  " if label else "") + "00:00:00:00"
        bbox = self.font.getbbox(sample)
        self.pad = self.size // 3
        self.w = bbox[2] + 2 * self.pad
        self.h = bbox[3] + 2 * self.pad
        self.w += self.w % 2
        self.h += self.h % 2

    def frame(self, n: int, fps: int = FPS) -> bytes:
        img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 170))
        d = ImageDraw.Draw(img)
        text = (self.label + "  " if self.label else "") + frames_to_tc(n, fps)
        d.text((self.pad, self.pad), text, font=self.font, fill=(255, 255, 255, 255))
        return img.tobytes()


def review_proxy(src: Path | str, dst: Path | str, *, height: int = 540, fps: int = FPS,
                 start_tc: str = "00:00:00:00", label: str = "", crf: int = 28,
                 log: EventLog | None = None, episode_id: str | None = None,
                 stage: str | None = "assemble") -> Path:
    """540p H.264 proxy with timecode burned in top-left and a timecode tag (§21.5)."""
    src, dst = Path(src), Path(dst)
    mi = ff.info(src)
    n_frames = int(math.ceil(mi.duration * fps)) + 2
    ov = TimecodeOverlay(height, label)
    start = tc_to_frames(start_tc, fps)
    dst.parent.mkdir(parents=True, exist_ok=True)
    margin = max(8, height // 40)
    graph = (f"[0:v]fps={fps},scale=-2:{height}:flags=bicubic,setsar=1[v];"
             f"[v][1:v]overlay={margin}:{margin}:shortest=0:eof_action=pass[out]")
    cmd = [ff.ffmpeg_bin(), "-hide_banner", "-y", "-i", str(src),
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{ov.w}x{ov.h}", "-r", str(fps), "-i", "-",
           "-filter_complex", graph, "-map", "[out]"]
    if mi.has_audio:
        cmd += ["-map", "0:a:0", *ff.aac("128k")]
    cmd += [*ff.x264(crf, "veryfast"), "-r", str(fps), "-t", f"{mi.duration:.3f}",
            "-timecode", start_tc, "-movflags", "+faststart", str(dst)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE)
    try:
        for i in range(n_frames):
            p.stdin.write(ov.frame(start + i, fps))
    except BrokenPipeError:
        pass
    finally:
        try:
            p.stdin.close()
        except BrokenPipeError:
            pass
    err = p.stderr.read().decode(errors="replace")
    p.wait()
    if p.returncode != 0:
        raise ff.FFmpegError(cmd, p.returncode, err)
    emit(log, f"Review proxy {dst.name} ({height}p, timecode)", episode_id=episode_id,
         stage=stage, artifacts=[dst])
    return dst


# ---- look: LUT, grain, vignette --------------------------------------------------------


def finish_filter(lut: Path | str | None = None, *, grain: int = 4, vignette: bool = True) -> str:
    """Filter chain: one show LUT, then light temporal grain and a soft vignette (§8 stage 14)."""
    parts = []
    if lut:
        parts.append(f"lut3d=file='{Path(lut).as_posix()}':interp=tetrahedral")
    if vignette:
        parts.append("vignette=angle=PI/6:mode=forward")
    if grain:
        parts.append(f"noise=alls={int(grain)}:allf=t")
    return ",".join(parts) or "null"


def apply_lut(src: Path | str, dst: Path | str, lut: Path | str, *, crf: int = 16) -> Path:
    return finish(src, dst, lut=lut, grain=0, vignette=False, crf=crf)


def finish(src: Path | str, dst: Path | str, *, lut: Path | str | None = None, grain: int = 4,
           vignette: bool = True, crf: int = 16) -> Path:
    src, dst = Path(src), Path(dst)
    mi = ff.info(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    args = ["-i", src, "-vf", finish_filter(lut, grain=grain, vignette=vignette), *ff.x264(crf)]
    args += (["-c:a", "copy"] if mi.has_audio else ["-an"])
    ff.run([*args, dst])
    return dst


def write_identity_cube(path: Path | str, size: int = 17, *, warm: float = 0.0) -> Path:
    """Write a .cube LUT (identity, or a slight warm shift for tests/placeholders)."""
    path = Path(path)
    lines = ['TITLE "encounter placeholder"', f"LUT_3D_SIZE {size}"]
    for b in range(size):
        for g in range(size):
            for r in range(size):
                R, G, B = r / (size - 1), g / (size - 1), b / (size - 1)
                R = min(1.0, R * (1 + warm)); B = max(0.0, B * (1 - warm))
                lines.append(f"{R:.6f} {G:.6f} {B:.6f}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


# ---- checks ---------------------------------------------------------------------------


@dataclass
class BlackInterval:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def black_frames(src: Path | str, *, min_duration: float = 0.04, pix_th: float = 0.10,
                 pic_th: float = 0.98) -> list[BlackInterval]:
    """Intervals where the picture is (almost) black, via FFmpeg blackdetect."""
    p = ff.run(["-i", src, "-vf", f"blackdetect=d={min_duration}:pix_th={pix_th}:pic_th={pic_th}",
                "-an", "-f", "null", "-"])
    out = []
    for line in p.stderr.splitlines():
        if "black_start:" in line:
            kv = dict(tok.split(":", 1) for tok in line.split() if tok.startswith("black_"))
            out.append(BlackInterval(float(kv["black_start"]), float(kv["black_end"])))
    return out


# ---- 9:16 shorts ----------------------------------------------------------------------


@dataclass
class ShortPiece:
    """One per-speaker clip segment. crop_x = face centre as a fraction of width (0..1);
    a face tracker (M10 bake-off: openshorts / AI Shorts Gen) fills it in later."""
    clip: Path
    start: float = 0.0
    end: float | None = None
    crop_x: float = 0.5


def render_short(pieces: Sequence[ShortPiece], dst: Path | str, *, width: int = 1080,
                 height: int = 1920, fps: int = FPS, audio: Path | str | None = None,
                 crf: int = 18, log: EventLog | None = None, episode_id: str | None = None) -> Path:
    """Cut each per-speaker clip to 9:16 at full source height, scale to 1080×1920, join.
    Audio comes from `audio` (the mastered dialogue slice) or else from the clips. No captions."""
    dst = Path(dst)
    inputs: list[str] = []
    chains, labels = [], []
    has_audio = []
    for i, pc in enumerate(pieces):
        mi = ff.info(pc.clip)
        end = pc.end if pc.end is not None else mi.duration
        cw = int(round(mi.height * 9 / 16)) & ~1
        cw = min(cw, mi.width - (mi.width % 2))
        x = int(round(pc.crop_x * mi.width - cw / 2))
        x = max(0, min(mi.width - cw, x))
        inputs += ["-ss", f"{pc.start:.3f}", "-t", f"{end - pc.start:.3f}", "-i", str(pc.clip)]
        chains.append(f"[{i}:v]fps={fps},crop={cw}:{mi.height}:{x}:0,"
                      f"scale={width}:{height}:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[v{i}]")
        labels.append(f"[v{i}]")
        has_audio.append(mi.has_audio)
    n = len(pieces)
    use_clip_audio = audio is None and all(has_audio)
    if use_clip_audio:
        for i in range(n):
            chains.append(f"[{i}:a]aresample=48000,asetpts=PTS-STARTPTS[a{i}]")
        graph = ";".join(chains) + ";" + "".join(f"[v{i}][a{i}]" for i in range(n)) \
            + f"concat=n={n}:v=1:a=1[vout][aout]"
        maps = ["-map", "[vout]", "-map", "[aout]"]
    else:
        graph = ";".join(chains) + ";" + "".join(labels) + f"concat=n={n}:v=1:a=0[vout]"
        maps = ["-map", "[vout]"]
        if audio is not None:
            inputs += ["-i", str(audio)]
            maps += ["-map", f"{n}:a:0", "-shortest"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    acodec = ff.aac() if (use_clip_audio or audio is not None) else ["-an"]
    ff.run([*inputs, "-filter_complex", graph, *maps, *ff.x264(crf), *acodec, "-r", fps,
            "-movflags", "+faststart", dst])
    emit(log, f"Short rendered {dst.name} (9:16 from {n} per-speaker clips)",
         episode_id=episode_id, stage="package", artifacts=[dst])
    return dst


def still_to_clip(image: Path | str, dst: Path | str, seconds: float, *, fps: int = FPS,
                  width: int = 1920, height: int = 1080, push_in: float = 0.0, crf: int = 18) -> Path:
    """Insert/cutaway from a locked plate: hold, or slow push-in (zoom by `push_in`, e.g. 0.05)."""
    dst = Path(dst)
    n = max(1, int(round(seconds * fps)))
    if push_in > 0:
        vf = (f"scale={width * 2}:{height * 2},zoompan=z='1+{push_in}*on/{n}':"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={width}x{height}:fps={fps}")
    else:
        vf = f"scale={width}:{height},fps={fps}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    ff.run(["-loop", "1", "-i", image, "-vf", vf, "-frames:v", n, *ff.x264(crf), "-an", dst])
    return dst


def solid_clip(dst: Path | str, seconds: float, *, color: str = "black", width: int = 320,
               height: int = 180, fps: int = FPS, tone_hz: float | None = None) -> Path:
    """Tiny synthetic clip (tests, slugs). Optional sine tone track."""
    args = ["-f", "lavfi", "-i", f"color=c={color}:s={width}x{height}:r={fps}:d={seconds}"]
    if tone_hz:
        args += ["-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=48000:duration={seconds}"]
    args += [*ff.x264(23, "ultrafast")]
    args += (ff.aac("96k") if tone_hz else ["-an"])
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    ff.run([*args, "-t", seconds, dst])
    return Path(dst)


def mean_rgb(src: Path | str, t: float) -> np.ndarray:
    return ff.read_frame(src, t).reshape(-1, 3).mean(0)
