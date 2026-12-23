"""The blind engine test (M3): the same 30 s of the approved scene, made by each engine, shown as A, B, C.

All engines get the same shots, frames, seeds, words and enlargement; only the crop shape differs (LiveAct is square).
The test picture is the approved still with the generated crop laid in with a soft edge. The window does not move
here: the crop overlaps it, and separating the two needs the M4 matte."""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

import cv2
import numpy as np

from os_core import assets, gates
from os_core import ffmpeg as ff
from os_core.audio.stems import engine_audio
from os_core.config import ROOT, Project, read_json, write_json
from os_core.qa.checks import FACE_LIMIT, row, video
from os_core.video.animatic import card, still

HEAD, TAIL = 5, 12            # extra programme frames each side; LiveAct can stop up to 11 frames early
FEATHER = 48
ENGINES = {"liveact": {"size": [512, 512], "fps": 24, "pin": "LIVEACT"},
           "flashtalk": {"size": [832, 480], "fps": 25, "pin": "FLASHTALK"},
           "longcat": {"size": [832, 480], "fps": 25, "pin": "LONGCAT"}}


def pins(prefix: str) -> str:
    lines = (ROOT / "colab" / "pins.env").read_text().splitlines()
    return "|".join(sorted(x for x in lines if x.startswith((prefix, "WAV2VEC", "LIGHTX2V"))))


def window(shots: list[dict], first: str, last: str) -> list[dict]:
    ids = [s["id"] for s in shots]
    return shots[ids.index(first):ids.index(last) + 1]


def crop_box(size: list[int], cfg: dict, asset: str, width: int, height: int) -> tuple[int, int, int, int]:
    """x, y, w, h in the finished picture. Same enlargement for every engine."""
    w, h = (round(v * cfg["enlarge"]) for v in size)
    cx, y = cfg["crops"][asset]
    x = min(max(cx - w // 2, 0), width - w)
    y = min(max(y, 0), height - h)
    if x < 0 or y < 0:
        raise ValueError(f"a {w}x{h} crop does not fit in {width}x{height}")
    return x, y, w, h


def build(project: Project, prod: Path, engine: str) -> tuple[dict, Path]:
    """The job and its input files."""
    if not gates.approved(prod, "animatic"):
        raise PermissionError("the preview is not approved, or it changed after the approval")
    p, cfg, eng = project.profile, read_json(prod / "bakeoff.json"), ENGINES[engine]
    src = prod / "render" / "bakeoff" / engine / "in"
    src.mkdir(parents=True, exist_ok=True)
    items = []
    for s in window(read_json(prod / "shots.json"), cfg["first"], cfg["last"]):
        if s["kind"] not in ("talk", "reaction"):
            continue
        img, _ = still(project, s["asset"], p)
        x, y, w, h = crop_box(eng["size"], cfg, s["asset"], p.width, p.height)
        pic = src / f"{s['asset']}.png"
        cv2.imwrite(str(pic), cv2.resize(img[y:y + h, x:x + w], tuple(eng["size"]), interpolation=cv2.INTER_AREA))
        if s["f0"] < HEAD:
            raise ValueError(f"{s['id']} starts too early to have a run-in")
        # the person's own stem: a listener's stem is silent there, so the mouth has nothing to follow
        wav = engine_audio(prod / "render" / "audio" / f"{s['on_screen']}.wav", (s["f0"] - HEAD) / p.fps,
                           (s["f1"] + TAIL) / p.fps, src / f"{s['id']}.wav", fps=p.fps, engine_fps=eng["fps"], pad=0)
        it = {"id": s["id"], "image": f"{pic.name}", "audio": wav.name, "seed": cfg["seed"],
              "prompt": cfg["prompts"][s["on_screen"]]["talk" if s["kind"] == "talk" else "listen"],
              "frames": s["f1"] - s["f0"] + HEAD + TAIL}
        key = json.dumps([it, eng, pins(eng["pin"]), assets.sha256(pic), assets.sha256(wav)], sort_keys=True)
        items.append({**it, "hash": hashlib.sha256(key.encode()).hexdigest()})
    return {"engine": engine, "size": eng["size"], "fps": eng["fps"], "items": items}, src


def _mask(w: int, h: int, at: tuple[int, int], frame: tuple[int, int]) -> np.ndarray:
    """1 inside, soft toward each edge that is not also the edge of the picture."""
    def ramp(n: int, start: bool, end: bool) -> np.ndarray:
        r, k = np.ones(n, np.float32), np.linspace(0, 1, FEATHER, dtype=np.float32)
        if start:
            r[:FEATHER] = k
        if end:
            r[-FEATHER:] = k[::-1]
        return r
    x, y = at
    return (ramp(h, y > 0, y + h < frame[1])[:, None] * ramp(w, x > 0, x + w < frame[0])[None])[..., None]


def _frames(path: Path, skip: int, count: int):
    cap = cv2.VideoCapture(str(path))
    try:
        for i in range(skip + count):
            ok, f = cap.read()
            if not ok:
                raise ValueError(f"{path.name} has only {i} frames; {skip + count} are needed")
            if i >= skip:
                yield f
    finally:
        cap.release()


def assemble(project: Project, prod: Path, engine: str, clips: Path, out: Path) -> int:
    """The engine's clips in the approved cut, with the approved sound. Returns the frame count."""
    p, cfg, eng = project.profile, read_json(prod / "bakeoff.json"), ENGINES[engine]
    shots = window(read_json(prod / "shots.json"), cfg["first"], cfg["last"])
    a, b = shots[0]["f0"], shots[-1]["f1"]
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = out.with_suffix(".wav")
    ff.run(["-i", prod / "render" / "audio" / "master.wav", "-af",
            f"atrim={a / p.fps}:{b / p.fps},asetpts=PTS-STARTPTS", "-c:a", "pcm_s24le", wav])
    broll = read_json(prod / "conversation.json").get("broll", {})
    vw = ff.VideoWriter(out, p.width, p.height, p.fps, wav)
    for s in shots:
        n = s["f1"] - s["f0"]
        if s["kind"] == "broll":
            c = card(p, broll.get(s["line"], "B-roll"), "B-ROLL SLOT")
            for _ in range(n):
                vw.write(c)
            continue
        base = still(project, s["asset"], p)[0]
        if s["kind"] == "opening":
            for _ in range(n):
                vw.write(base)
            continue
        x, y, w, h = crop_box(eng["size"], cfg, s["asset"], p.width, p.height)
        m = _mask(w, h, (x, y), (p.width, p.height))
        under = base[y:y + h, x:x + w].astype(np.float32) * (1 - m)
        for f in _frames(clips / f"{s['id']}.mp4", HEAD, n):
            g = base.copy()
            big = cv2.resize(f, (w, h), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
            g[y:y + h, x:x + w] = np.clip(big * m + under + .5, 0, 255).astype(np.uint8)
            vw.write(g)
    vw.close()
    wav.unlink()
    return b - a


def face_rows(project: Project, prod: Path, movie: Path) -> list[dict]:
    """Worst face distance of each person shot to that person's locked photos, two looks a second."""
    import face_recognition as fr  # noqa: PLC0415 - slow import
    cfg, p = read_json(prod / "bakeoff.json"), project.profile
    refs = {}
    for who, ids in read_json(prod / "conversation.json")["face_refs"].items():
        refs[who] = []
        for i in ids:
            img = fr.load_image_file(str(assets.get(project, i)[0]))
            if img.shape[1] > 1600:
                img = cv2.resize(img, (1600, img.shape[0] * 1600 // img.shape[1]), interpolation=cv2.INTER_AREA)
            refs[who] += fr.face_encodings(img)[:1]
    shots = window(read_json(prod / "shots.json"), cfg["first"], cfg["last"])
    cap, out = cv2.VideoCapture(str(movie)), []
    for s in shots:
        if not s["on_screen"]:
            continue
        d, missing = [], 0
        for f in range(s["f0"], s["f1"], p.fps // 2):
            cap.set(cv2.CAP_PROP_POS_FRAMES, f - shots[0]["f0"])
            ok, img = cap.read()
            e = fr.face_encodings(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)) if ok else []
            if len(e) == 1:
                d.append(float(min(fr.face_distance(refs[s["on_screen"]], e[0]))))
            else:
                missing += 1
        worst = round(max(d), 3) if d else None
        out.append(row(f"face in {s['id']}", bool(d) and worst <= FACE_LIMIT and not missing,
                       {"worst": worst, "looks without one clear face": missing}, FACE_LIMIT))
    cap.release()
    return out


def compare(project: Project, prod: Path, rng: random.Random | None = None) -> dict:
    """Blind A/B/C films. Which engine is which goes to key.json, to be opened after the owner has picked."""
    root = prod / "render" / "bakeoff"
    ready = []
    for e in ENGINES:
        if (root / e / "clips").exists():
            job, _ = build(project, prod, e)
            from os_core.colab_bridge import verified
            if all(verified(root / e / "clips", i) for i in job["items"]):
                ready.append(e)
    if len(ready) < 2:
        raise ValueError(f"a comparison needs two complete engines; complete: {ready or 'none'}")
    (rng or random.SystemRandom()).shuffle(ready)
    blind, report = root / "blind", {}
    for letter, e in zip("ABC", ready):
        f = blind / f"{letter}.mp4"
        n = assemble(project, prod, e, root / e / "clips", f)
        report[letter] = [*video(f, n, project.profile), *face_rows(project, prod, f),
                          row("lip-sync score", None, "not measured: SyncNet needs the owner's OK to install")]
    write_json(root / "key.json", dict(zip("ABC", ready)))
    write_json(blind / "checks.json", report)
    return report
