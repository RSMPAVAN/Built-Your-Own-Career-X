"""Automatic checks. Each returns {"check", "ok", "value", "limit"}; ok=None means "not measured"."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from os_core import assets
from os_core import ffmpeg as ff
from os_core.config import SR, Profile, Project

FACE_LIMIT = 0.55       # design 5.4 item 1


def row(check: str, ok: bool | None, value, limit=None) -> dict:
    return {"check": check, "ok": ok, "value": value, "limit": limit}


def stems(folder: Path, timings: dict, p: Profile) -> list[dict]:
    x = {k: ff.decode(folder / f"{k}.wav", SR) for k in ("anchor", "guest", "bed", "master")}
    n = {k: len(v) for k, v in x.items()}
    same = len(set(n.values())) == 1 and n["master"] == timings["frames"] * SR // p.fps
    out = [row("stems equal length, whole frames", same, n)]
    if same:
        err = float(np.abs(x["anchor"] + x["guest"] + x["bed"] - x["master"]).max())
        out.append(row("anchor + guest + bed = master", err < 1e-5, round(err, 7), 1e-5))
    leak = 0.0
    for who, other in (("anchor", "guest"), ("guest", "anchor")):
        mask = np.zeros(n[who], bool)
        for ln in timings["lines"]:
            if ln["speaker"] == who:
                mask[int(ln["start"] * SR) - 1:int(ln["end"] * SR) + 2] = True
        leak = max(leak, float(np.abs(x[who][~mask]).max(initial=0)))
    out.append(row("no other voice in a speaker's stem", leak < 1e-5, round(leak, 7), 1e-5))
    ld = ff.loudness(folder / "master.wav")
    out.append(row("master loudness", abs(ld["lufs"] - p.lufs) <= .5 and ld["dbtp"] <= p.true_peak + .1, ld,
                   {"lufs": p.lufs, "dbtp": p.true_peak}))
    return out


def video(path: Path, frames: int, p: Profile) -> list[dict]:
    v = ff.video_info(path)
    blk = ff.run(["-i", path, "-vf", "blackdetect=d=0.04:pix_th=0.05", "-an", "-f", "null", "-"]).stderr.decode()
    return [row("size and frame rate", (v["width"], v["height"], v["fps"]) == (p.width, p.height, p.fps),
                f"{v['width']}x{v['height']} @ {v['fps']:g}", f"{p.width}x{p.height} @ {p.fps}"),
            row("frame count", v["frames"] == frames, v["frames"], frames),
            row("sound present, same length", v["audio"] and abs(v["duration"] - frames / p.fps) < .06,
                round(v["duration"], 3), round(frames / p.fps, 3)),
            row("black frames", "black_start" not in blk, blk.count("black_start"), 0)]


def faces(project: Project, asset_ids: list[str], refs: dict[str, list[str]]) -> list[dict]:
    """Face distance of each person frame to that person's locked reference photos."""
    import face_recognition as fr  # noqa: PLC0415 - slow import
    enc: dict[str, list] = {}
    for who, ids in refs.items():
        enc[who] = []
        for i in ids:
            img = fr.load_image_file(str(assets.get(project, i)[0]))
            if img.shape[1] > 1600:
                img = cv2.resize(img, (1600, img.shape[0] * 1600 // img.shape[1]), interpolation=cv2.INTER_AREA)
            enc[who] += fr.face_encodings(img)[:1]
    out = []
    for a in asset_ids:
        path, meta = assets.get(project, a)
        img = fr.load_image_file(str(path))
        locs = fr.face_locations(img)
        if len(locs) != 1:
            out.append(row(f"face in {a}", False, f"{len(locs)} faces", "exactly 1"))
            continue
        d = float(min(fr.face_distance(enc[meta["who"]], fr.face_encodings(img, locs)[0])))
        out.append(row(f"face match in {a}", d <= FACE_LIMIT, round(d, 3), FACE_LIMIT))
    return out
