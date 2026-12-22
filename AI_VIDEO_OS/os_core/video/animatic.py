"""The $0 animatic: the real sound, the real cut and the real frames as moving stills, at full delivery size.
Lips do not move. It proves timing, framing and who is on screen before a GPU is rented."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from os_core import assets
from os_core import ffmpeg as ff
from os_core.config import Profile, Project
from os_core.video.living_window import LivingWindow

FONTS = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def _font(size: int):
    for f in FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def card(p: Profile, title: str, sub: str) -> np.ndarray:
    """A plain slot card where b-roll will go; never mistaken for finished footage."""
    im = Image.new("RGB", (p.width, p.height), (18, 20, 26))
    d = ImageDraw.Draw(im)
    f1, f2 = _font(p.height // 15), _font(p.height // 34)
    d.rectangle([p.width * .06, p.height * .44, p.width * .064, p.height * .62], fill=(255, 150, 40))
    d.text((p.width * .085, p.height * .44), title, font=f1, fill=(240, 240, 240))
    d.text((p.width * .085, p.height * .56), sub, font=f2, fill=(150, 160, 175))
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


def still(project: Project, asset_id: str, p: Profile) -> tuple[np.ndarray, dict]:
    path, meta = assets.get(project, asset_id)
    img = cv2.imread(str(path))
    h, w = img.shape[:2]
    nw = min(w, round(h * 16 / 9))                       # trim a stray pixel column, never stretch
    x0 = (w - nw) // 2
    return cv2.resize(img[:, x0:x0 + nw], (p.width, p.height), interpolation=cv2.INTER_LANCZOS4), meta


def timecode(i: int, fps: int) -> str:
    s, f = divmod(i, fps)
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}:{f:02d}"


def _push(img: np.ndarray, z: float, p: Profile) -> np.ndarray:
    m = np.float32([[z, 0, (1 - z) * p.width / 2], [0, z, (1 - z) * p.height * .45]])
    return cv2.warpAffine(img, m, (p.width, p.height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def render(project: Project, shots: list[dict], broll: dict, audio: Path, out: Path, *, labels: bool = True) -> Path:
    p = project.profile
    w = ff.VideoWriter(out, p.width, p.height, p.fps, audio)
    windows: dict[str, tuple] = {}
    for s in shots:
        n = s["f1"] - s["f0"]
        if s["kind"] == "broll":
            base, live = card(p, broll.get(s["line"], "B-roll"), f"B-ROLL SLOT  -  over line {s['line']}"), None
        else:
            if s["asset"] not in windows:
                img, meta = still(project, s["asset"], p)
                box = meta.get("window")
                windows[s["asset"]] = (img, LivingWindow(img, tuple(box), fps=p.fps, seed=11) if box else None)
            base, live = windows[s["asset"]]
        tag = f"{s['id']} {s['kind'].upper()}" + (f" {s['speaker']} {s['line']}" if s["speaker"] else "")
        for i in range(n):
            g = s["f0"] + i                               # programme frame: traffic stays continuous across cuts
            f = live.frame(g) if live else base.copy()
            if s["kind"] != "broll":
                f = _push(f, 1 + .03 * i / max(1, n - 1), p)
            if labels:
                text = f"ANIMATIC  {timecode(g, p.fps)}  {tag}"
                k = p.height / 1080
                cv2.rectangle(f, (0, p.height - int(44 * k)), (int(900 * k), p.height), (0, 0, 0), -1)
                cv2.putText(f, text, (int(16 * k), p.height - int(14 * k)), cv2.FONT_HERSHEY_SIMPLEX, .8 * k,
                            (255, 255, 255), max(1, round(2 * k)), cv2.LINE_AA)
            w.write(f)
    return w.close()
