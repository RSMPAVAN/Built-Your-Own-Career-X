"""Stage 11, frames (spec §8 stage 11, §21.1-21.2, §22): one first frame per shot.

- Anchor frames come straight from the outfit's locked, approved angle plates.
- Guest frames: the guest (the G4 pick) is composited into the empty chair of each guest-angle
  plate by the GPU `composite` job (Qwen-Image-Edit) through the scheduler.
- Fallback (§22) when that job fails: rembg cut-out + colour match to the plate + edge feather
  on the Mac. Every composite is face-checked against the guest reference set (< 0.6).
- shots.json gets each shot's real `source_frame`; frames/manifest.json records plate, method
  and face distance per frame (shown at G8).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from navura_core.media.color import match_to_plate
from verticals.encounter import schemas as s
from verticals.encounter.stages import faces as F
from verticals.encounter.stages import gpu
from verticals.encounter.stages import wardrobe as W
from verticals.encounter.stages.common import copy_into, deps, edir, prereq, read_json

# Where a seated guest goes in each guest plate, as fractions (x0, y0, x1, y1). First guesses for
# the M4 plates; `angles/approved.json` may override them with "guest_boxes".
GUEST_BOX = {
    "A1_wide": (0.62, 0.32, 0.86, 0.86),
    "A2_guest_medium": (0.24, 0.10, 0.76, 1.00),
    "A2_guest_close": (0.18, 0.02, 0.82, 1.00),
    "A4_ots_anchor": (0.45, 0.18, 0.78, 0.98),
    "A5_ots_guest": (0.60, 0.20, 0.95, 1.00),
}
FACE_CHECK_PLATES = ("A1_wide", "A2_guest_medium", "A2_guest_close", "A4_ots_anchor")


def plate_for(shot: s.Shot, segment: str | None, available: dict[str, str]) -> str | None:
    hint = Path(shot.source_frame).stem
    if hint in available:
        return hint
    a = shot.angle
    if a == "broll" or shot.type == "broll":
        return None
    if a == "A3":
        pid = "A3_anchor_to_camera" if segment in ("intro", "outro") else "A3_anchor_medium"
    else:
        pid = {"A1": "A1_wide", "A2": "A2_guest_medium", "A4": "A4_ots_anchor", "A5": "A5_ots_guest"}.get(a)
    if a == "A6":
        pid = next((p for p in ("A6_insert_mic", "A6_insert_mug", "window_cutaway") if p in available), "A1_wide")
    if pid and available and pid not in available:
        # optional angle not made for this outfit (owner decision 2026-12-13): anchor shots fall
        # back to the wide, guest shots to the guest medium, then the wide
        chain = {"A3_anchor_to_camera": ("A3_anchor_medium", "A1_wide"), "A3_anchor_medium": ("A1_wide",),
                 "A4_ots_anchor": ("A2_guest_medium", "A1_wide"), "A5_ots_guest": ("A1_wide",),
                 "A2_guest_close": ("A2_guest_medium", "A1_wide")}.get(pid, ("A1_wide",))
        pid = next((p for p in chain if p in available), pid)
    return pid


def rembg_segmenter(rgb: np.ndarray) -> np.ndarray:
    """Alpha mask 0..1 of the person (rembg u2net; the first call downloads its model once)."""
    from rembg import remove
    m = remove(rgb, only_mask=True)
    return np.asarray(m, dtype=np.float32) / 255.0


def composite_local(plate: Path, guest: Path, out: Path, plate_id: str,
                    segmenter: Callable[[np.ndarray], np.ndarray], box: tuple[float, ...] | None = None,
                    feather_px: int = 3) -> Path:
    """§22 fallback: cut the guest out, scale into the chair box, match colour to the plate, feather."""
    P = cv2.imread(str(plate))
    G = cv2.imread(str(guest))
    if P is None or G is None:
        raise FileNotFoundError(f"cannot read {plate if P is None else guest}")
    mask = segmenter(cv2.cvtColor(G, cv2.COLOR_BGR2RGB)).astype(np.float32)
    if mask.max() > 1.0:
        mask = mask / 255.0
    ys, xs = np.where(mask > 0.5)
    if len(xs) == 0:
        raise ValueError("the cut-out found no person in the guest reference")
    G, mask = G[ys.min():ys.max() + 1, xs.min():xs.max() + 1], mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    H, Wd = P.shape[:2]
    x0, y0, x1, y1 = box or GUEST_BOX.get(plate_id, (0.3, 0.1, 0.7, 1.0))
    bw, bh = int((x1 - x0) * Wd), int((y1 - y0) * H)
    k = min(bw / G.shape[1], bh / G.shape[0])
    nw, nh = max(1, int(G.shape[1] * k)), max(1, int(G.shape[0] * k))
    G = cv2.resize(G, (nw, nh), interpolation=cv2.INTER_AREA)
    mask = cv2.resize(mask, (nw, nh), interpolation=cv2.INTER_LINEAR)
    px, py = int(x0 * Wd + (bw - nw) / 2), int(y1 * H - nh)  # centred, sitting on the box floor
    region = P[py:py + nh, px:px + nw]
    G = match_to_plate(G, region, strength=0.6, src_mask=(mask > 0.5).astype(np.uint8))
    if feather_px:
        mask = cv2.GaussianBlur(mask, (0, 0), feather_px)
    a = mask[..., None]
    P[py:py + nh, px:px + nw] = (G * a + region * (1 - a)).astype(np.uint8)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), P)
    return out


def guest_front(n, state: s.EpisodeState) -> Path | None:
    """The G4 pick (first artifact of the chosen option), else the stage's front pick."""
    root = n.rt.root
    pick = state.gate_decisions.get("g4_guest_image")
    opts = read_json(root / state.artifacts["options_g4_guest_image"]) if "options_g4_guest_image" in state.artifacts else None
    for o in opts or []:
        if o["option_id"] == pick and o["artifact_paths"] and Path(o["artifact_paths"][0]).suffix.lower() != ".json":
            return root / o["artifact_paths"][0]
    man = read_json(root / state.artifacts["reference_set"]) if "reference_set" in state.artifacts else None
    if man and man.get("picks", {}).get("front"):
        return root / man["picks"]["front"]
    return None


def run(n, state: s.EpisodeState) -> dict:
    root, eid = n.rt.root, state.episode_id
    shots = s.ShotList.model_validate(n.load(state, "shots"))
    script = s.Script.model_validate(n.load(state, "script"))
    seg = {ln.id: ln.segment for ln in script.lines}
    studio = read_json(n.rt.abs(state.artifacts["studio"]))
    outfit = studio["outfit"]
    plates = W.approved_plates(root, outfit)
    meta = read_json(W.wardrobe_dir(root) / outfit / "angles" / "approved.json", {}) or {}
    boxes = meta.get("guest_boxes", {})
    need = {sh.id: plate_for(sh, seg.get(sh.line_id or ""), plates) for sh in shots.shots}
    missing = sorted({p for p in need.values() if p and p not in plates})
    if missing:
        with n.step(state, "frames") as ev:
            raise prereq(ev, f"no approved plates for {', '.join(missing)} ({outfit})",
                         "approve the plates for this outfit (studio_adapter Manual task), then redo G6")
    guest_plates = sorted({p for p in need.values() if p in W.GUEST_PLATES})
    front = guest_front(n, state)
    if guest_plates and front is None:
        with n.step(state, "frames") as ev:
            raise prereq(ev, "no guest reference image", "approve a guest reference at G4 (redo guest_look)")
    fdir = edir(n.rt, eid) / "frames"
    methods: dict[str, str] = {}
    gpu_out: dict[str, Path] = {}
    job_note = ""
    todo = [p for p in guest_plates if not (fdir / f"{p}.png").exists()]
    if todo:
        gpu.check_gpu(n, state, "frames")
        man = read_json(n.rt.abs(state.artifacts["reference_set"]), {}) or {}
        extra = [root / man["picks"]["three_quarter"]] if man.get("picks", {}).get("three_quarter") else []
        items = [gpu.Item(pid, "composite", [root / plates[pid], front, *extra], f"{pid}.png") for pid in todo]
        rev = n.rev(state, "frames")
        dest = f"episodes/{eid}/frames/raw/r{rev}"
        job = gpu.run(n, state, stage="frames", job_id=f"{eid}-composite-r{rev}", items=items, dest=dest,
                      key=f"{eid}/frames/composite/r{rev}", est=gpu.estimate_usd(items))
        gpu_out = gpu.outputs(root, job, dest) if job.status == "done" else {}
        if job.status == "failed":
            job_note = f"GPU composite failed ({(job.error or '')[:100]}); rembg fallback used (§22)"
    with n.step(state, "frames") as ev:
        if job_note:
            ev.emit("stage.progress", job_note, status="warn", payload={"fallback": "rembg"})
        refs = []
        if guest_plates:
            man = read_json(n.rt.abs(state.artifacts["reference_set"]), {}) or {}
            refs = F.encode_refs([root / r for r in man.get("refs", [])] or [front])
        frames: dict[str, dict] = {}
        for pid in sorted({p for p in need.values() if p}):
            out = fdir / f"{pid}.png"
            if pid in W.GUEST_PLATES:
                if not out.exists():
                    if f"{pid}.png" in gpu_out:
                        copy_into(gpu_out[f"{pid}.png"], out)
                        methods[pid] = "gpu_composite"
                    else:
                        composite_local(root / plates[pid], front, out, pid, deps(n.rt).segmenter, boxes.get(pid))
                        methods[pid] = "rembg_fallback"
                info = {"plate": plates[pid], "frame": n.rt.rel(out), "method": methods.get(pid, "cached")}
                if pid in FACE_CHECK_PLATES and refs:
                    d, nf = F.best_distance(F.load_rgb(out), refs)
                    info.update(face_distance=round(d, 3), faces=nf, face_ok=d < F.SAME_PERSON)
                    if d >= F.SAME_PERSON:
                        ev.emit("stage.progress", f"Frame {pid}: guest face distance {d:.2f} >= 0.6 (check at G8)",
                                status="warn", payload={"plate": pid, "distance": round(d, 3)})
                if pid == "A5_ots_guest" and info["method"] == "rembg_fallback":
                    info["note"] = "over-the-guest-shoulder needs the GPU composite (a front photo is pasted)"
            else:
                copy_into(root / plates[pid], out)
                info = {"plate": plates[pid], "frame": n.rt.rel(out), "method": "plate"}
            frames[pid] = info
        for sh in shots.shots:
            pid = need[sh.id]
            if pid:
                sh.source_frame = frames[pid]["frame"]
        sr = n.write(ev, state.artifacts["shots"], shots, "shot_gen", "ShotList")
        rel = n.write(ev, n.epath(state, "frames/manifest.json"),
                      {"outfit": outfit, "frames": frames, "shots": need, "stub": False}, "shot_gen")
        ev.summary = (f"{len(frames)} frames ({sum(1 for f in frames.values() if f['method'] == 'gpu_composite')} GPU "
                      f"composites, {sum(1 for f in frames.values() if f['method'] == 'rembg_fallback')} fallbacks)")
    return {"stage": "frames", "artifacts": {**state.artifacts, "frames": rel, "shots": sr}}
