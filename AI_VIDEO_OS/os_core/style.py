"""Style decoder: measures reference videos and writes viral_dna.json + style_sheet.md.

It measures what can be measured on this Mac: cut rhythm, opening pace, loudness, sound lifts and colour. What a
hook says and how titles look need a person or an agent to watch; those fields are left as null, not guessed."""
from __future__ import annotations

from pathlib import Path
from statistics import median

import cv2
import numpy as np

from os_core import ffmpeg as ff
from os_core.config import write_json


def lifts(x: np.ndarray, sr: int, jump_db: float = 9.0) -> list[float]:
    """Moments the sound steps up and stays up (music drops). Compares the 3 s before with the 3 s after, so a
    pause in speech does not count."""
    k, w = sr // 4, 12
    if len(x) < k * 2 * w:
        return []
    e = (x[:len(x) // k * k].reshape(-1, k) ** 2).mean(1) + 1e-10
    j = np.array([10 * np.log10(e[i:i + w].mean() / e[i - w:i].mean()) for i in range(w, len(e) - w + 1)])
    return [(i + w) / 4 for i in range(len(j)) if j[i] > jump_db and j[i] == j[max(0, i - w):i + w + 1].max()]


def decode(path: Path) -> dict:
    from scenedetect import ContentDetector, detect  # noqa: PLC0415
    v = ff.video_info(path)
    scenes = detect(str(path), ContentDetector())
    cuts = [round(s[0].get_seconds(), 2) for s in scenes[1:]]
    edges = [0.0, *cuts, v["duration"]]
    lens = [b - a for a, b in zip(edges, edges[1:])]
    cap, cols = cv2.VideoCapture(str(path)), []
    for t in np.linspace(.05, .95, 24) * v["duration"]:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = cap.read()
        if ok:
            lab = cv2.cvtColor(cv2.resize(f, (160, 90)).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
            cols.append([lab[..., 0].mean(), lab[..., 0].std(), lab[..., 1].mean(), lab[..., 2].mean()])
    cap.release()
    c = np.mean(cols, 0)
    return {"file": Path(path).name, "seconds": round(v["duration"], 2), "size": [v["width"], v["height"]],
            "fps": round(v["fps"], 3), "cuts": cuts, "cuts_per_min": round(len(cuts) * 60 / v["duration"], 1),
            "shot_median_s": round(median(lens), 2), "shot_longest_s": round(max(lens), 2),
            "cuts_first_3s": sum(t < 3 for t in cuts),
            "sound_lifts_s": lifts(ff.decode(path, 16000), 16000) if v["audio"] else [],
            "lufs": ff.loudness(path)["lufs"] if v["audio"] else None,
            "colour": dict(zip(("brightness", "contrast", "green_red", "blue_yellow"), (round(float(q), 1) for q in c))),
            "hook_type": None, "typography": None}


def write(refs: list[Path], bible: Path) -> dict:
    d = [decode(p) for p in refs]
    med = {k: round(median(x[k] for x in d), 2) for k in ("cuts_per_min", "shot_median_s", "shot_longest_s", "cuts_first_3s")}
    dna = {"references": d, "median": med, "complete": len(refs) >= 3}
    write_json(bible / "viral_dna.json", dna)
    col = {k: round(median(x["colour"][k] for x in d), 1) for k in d[0]["colour"]}
    warm = "warm" if col["blue_yellow"] > 4 else "cool" if col["blue_yellow"] < -4 else "neutral"
    (bible / "style_sheet.md").write_text(
        f"# Style sheet\n\nMeasured from {len(d)} reference video(s): {', '.join(x['file'] for x in d)}.\n"
        + ("" if dna["complete"] else "\n**Provisional: three reference videos are needed.**\n")
        + f"\n- Cut rhythm: {med['cuts_per_min']} cuts a minute; a typical shot lasts {med['shot_median_s']} s, "
          f"the longest {med['shot_longest_s']} s.\n- Opening: {med['cuts_first_3s']:g} cut(s) in the first 3 seconds.\n"
          f"- Colour: {warm}; brightness {col['brightness']}, contrast {col['contrast']} (Lab).\n"
          "- Hook wording and title style: to be filled in after watching the references.\n")
    return dna
