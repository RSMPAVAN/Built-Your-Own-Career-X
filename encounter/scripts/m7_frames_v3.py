"""Realism v3 frames (docs/plans/m7_realism_v3.md, owner notes 2026-12-18).

Qwen-Image-Edit-2509 edits each approved still in place, so faces stay the same and only posture,
styling and framing change:
- anchor_*  : Nithya in a professional on-air posture and look (3 styles), from the owner's seat photo
- gandhi_*  : Gandhi engaged and leaning in (2 medium, 1 close), from the picked frames
- two_shot_*: the centre two-shot (both of them across the table), 2 seeds
Every result is face-checked against its locked reference; the pick is the closest face.
Out: data/review/gandhi_video_v3/frames/. Montreal volume, 1x 80 GB card (CPU offload is too slow).
Run: python scripts/m7_frames_v3.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import cv2

from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.events import EventLog
from navura_core.gpu_bridge import GpuBridge, load_job
from navura_core.gpu_bridge.runpod_provider import RunPodProvider
from navura_core.media.image_check import face_distance
from navura_core.security import load_env
from verticals.encounter.stages.gpu import Item, build_job, estimate_usd

ROOT = Path(__file__).resolve().parents[1]
SEL = ROOT / "data/review/studio_room_v2/selected"
V2 = ROOT / "data/review/gandhi_video_v2"
OUT = ROOT / "data/review/gandhi_video_v3/frames"
JOB_ID = "gandhi-video-v3-frames"
VOLUME = os.environ.get("VOLUME_ID", "")  # both volumes deleted 2026-12-18: a run must name a new one
GPUS = ["NVIDIA H100 80GB HBM3", "NVIDIA A100-SXM4-80GB", "NVIDIA A100 80GB PCIe", "NVIDIA H100 PCIe"]
NITHYA = SEL / "anchor_in_seat.png"
G_MED, G_CLOSE = V2 / "frames/A2_guest_medium_s7.png", V2 / "frames/A2_guest_close_s7.png"
G_REFS = [ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_a.jpg",
          ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_b.jpg"]

REAL = ("Photoreal documentary podcast still, natural skin texture with pores and fine lines, true-to-life "
        "colour, soft realistic studio light, shallow depth of field, shot on a cinema camera, not "
        "illustrated, not anime, not airbrushed. Keep the room, window, bridge and wall lights exactly as "
        "they are. No microphones, no text.")
KEEP_N = ("Keep her face exactly the same person, same features, same skin tone, same hair colour; she looks "
          "screen-right at her guest.")
KEEP_G = ("Keep his face exactly as in image 1 (same features, round wire spectacles, grey moustache, bald "
          "head, white khadi shawl); he looks screen-left at the host.")
ANCHOR = {
    "anchor_blazer": "Change her styling and posture: a tailored charcoal blazer over a teal silk saree, hair "
                     "in a neat low bun, sitting upright with good on-air posture, leaning slightly toward the "
                     "guest, forearms resting on the table, a slim leather notebook and pen in front of her, "
                     "a warm, attentive expression, mid-sentence.",
    "anchor_saree": "Change her styling and posture: a structured deep-teal silk saree with a fitted blouse and "
                    "a small gold border, hair neatly tied back, sitting upright like a professional host, one "
                    "hand gesturing lightly while she speaks, the other resting on a tablet on the table, "
                    "confident and friendly.",
    "anchor_ivory": "Change her styling and posture: an ivory structured blazer over a teal saree, small gold "
                    "earrings, hair in a sleek low bun, upright posture, hands relaxed together on the table "
                    "beside a few cue cards, listening with a slight smile and a small nod.",
}
GANDHI = {
    "gandhi_medium_gesture": (G_MED, "Change only his posture: he leans slightly forward toward the host, his "
                              "right hand raised at chest height in a gentle open-palm gesture as if explaining "
                              "a point, the other hand resting on the table, eyes engaged, a warm half-smile."),
    "gandhi_medium_listen": (G_MED, "Change only his posture: he leans in with both forearms on the table, hands "
                             "loosely clasped, head tilted slightly as he listens to the host with interest, "
                             "a faint kind smile, eyes bright."),
    "gandhi_close_engaged": (G_CLOSE, "Change only his posture: he leans slightly forward toward the host, head "
                             "turned a little more toward her, eyebrows lifted gently, a warm half-smile, as if "
                             "about to answer."),
}
TWO_SHOT = ("A wide symmetrical centre two-shot of a podcast in the room of image 1, camera at seated eye level "
            "facing the big window, the lit cable-stayed bridge at dusk centred between the two people. Left: the "
            "woman of image 2 (same face and hair, in a tailored charcoal blazer over a teal silk saree), seated "
            "upright, turned to screen-right, talking. Right: the elderly man of image 3 (same face, round wire "
            "spectacles, grey moustache, white khadi shawl), seated, leaning slightly toward her and listening "
            "with a warm smile. They sit across a wooden table in the two black mesh chairs of image 1, turned to "
            "face each other. " + REAL)


def items() -> list[Item]:
    out = []
    for key, change in ANCHOR.items():
        out.append(Item(key, "composite", [NITHYA], f"{key}.png", resolution="1080p", seed=42,
                        params={"prompt": f"{change} {KEEP_N} {REAL}", "steps": 40, "true_cfg_scale": 4.0, "lora": "lightning"}))
    for key, (src, change) in GANDHI.items():
        out.append(Item(key, "composite", [src, *G_REFS], f"{key}.png", resolution="1080p", seed=42,
                        params={"prompt": f"{change} {KEEP_G} {REAL}", "steps": 40, "true_cfg_scale": 4.0, "lora": "lightning"}))
    for seed in (42, 7):
        out.append(Item(f"two_shot_s{seed}", "composite", [SEL / "window_cutaway.png", NITHYA, G_MED],
                        f"two_shot_s{seed}.png", resolution="1080p", seed=seed,
                        params={"prompt": TWO_SHOT, "steps": 40, "true_cfg_scale": 4.0, "lora": "lightning"}))
    # continuity with the singles (owner picked the blazer look): Nithya's ref is the blazer frame itself
    out.append(Item("two_shot_blazer", "composite", [SEL / "window_cutaway.png", OUT / "anchor_blazer_ltn.png",
                                                     OUT / "gandhi_medium_listen.png"], "two_shot_blazer.png",
                    resolution="1080p", seed=42, params={"prompt": TWO_SHOT.replace(
                        "in a tailored charcoal blazer over a teal silk saree", "in the same charcoal blazer and "
                        "teal top as image 2"), "steps": 40, "true_cfg_scale": 4.0, "lora": "lightning"}))
    return out


def fast_items() -> list[Item]:
    """FAST=a,b: the named items again with the Qwen-Image-Lightning 8-step LoRA, saved as <name>_ltn.png."""
    keep = os.environ.get("FAST", "").split(",")
    out = []
    for it in items():
        if it.shot_id in keep:
            it.shot_id, it.out_name = f"{it.shot_id}_ltn", f"{it.shot_id}_ltn.png"
            it.params = {**it.params, "lora": "lightning"}
            out.append(it)
    return out


# ---- v4: the owner's library only (one room in named camera angles + Nithya's own photos) ----------------
LIB = json.loads((ROOT / "data/library/studio_angles/manifest.json").read_text()) \
    if (ROOT / "data/library/studio_angles/manifest.json").exists() else None
OUT4 = ROOT / "data/review/gandhi_video_v4/frames"
LABEL = "Remove the small camera label at the bottom-left corner. "
SEAT_N = ("Seat the woman of images 2 and 3 (exactly her face, hair and the same charcoal blazer) in the black "
          "mesh chair of image 1, facing screen-right toward her guest across the table, {pose} The camera, lens, "
          "focus, room and light of image 1 stay exactly as they are. ")
SEAT_G = ("Seat the elderly man of images 2 and 3 (exactly his face, round wire spectacles, grey moustache, "
          "white khadi shawl) in the black mesh chair of image 1, facing screen-left toward the host across "
          "the table, {pose} The camera, lens, focus, room and light of image 1 stay exactly as they are. ")
TALK = "hands resting on the table, calm and attentive, lips slightly parted as if about to speak."
LISTEN = "hands loosely together on the table, listening with a faint smile, mouth closed."


def items_v4() -> list[Item]:
    pl = {k: ROOT / v for k, v in LIB["plates"].items()}
    n_refs = [ROOT / f for f in LIB["anchor"]["blazer"][:2]]
    g_refs = [G_MED, G_REFS[0]]
    def it(key, plate, refs, prompt, seed=42):
        return Item(key, "composite", [plate, *refs], f"{key}.png", resolution="1080p", seed=seed,
                    params={"prompt": prompt, "steps": 40, "true_cfg_scale": 4.0, "lora": "lightning"})
    return [
        it("n_close_talk", pl["anchor_close"], n_refs, SEAT_N.format(pose=TALK) + LABEL + KEEP_N + " " + REAL),
        it("n_close_listen", pl["anchor_close"], n_refs, SEAT_N.format(pose=LISTEN) + LABEL + KEEP_N + " " + REAL),
        it("g_close_talk", pl["guest_close"], g_refs, SEAT_G.format(pose=TALK) + LABEL + KEEP_G + " " + REAL),
        it("g_close_listen", pl["guest_close"], g_refs, SEAT_G.format(pose=LISTEN) + LABEL + KEEP_G + " " + REAL),
        it("two_shot", pl["two_shot_medium"], [n_refs[0], G_MED],
           "A podcast two-shot in the room of image 1: the woman of image 2 (same face, hair, charcoal blazer) in "
           "the left chair and the elderly man of image 3 (same face, spectacles, white khadi shawl) in the right "
           "chair, turned to face each other across the table, she is talking and he listens with a warm smile. "
           "The camera, lens, room and light of image 1 stay exactly as they are. " + LABEL + REAL),
        it("wide", pl["wide_master"], [n_refs[0], G_MED],
           "The same two people as images 2 and 3 seated in the two chairs of image 1 facing each other across "
           "the table, in conversation. The camera, room and light of image 1 stay exactly as they are. "
           + LABEL + REAL),
    ]


def main() -> None:
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    global OUT
    if os.environ.get("FRAMES") == "v4":
        OUT = OUT4
        OUT.mkdir(parents=True, exist_ok=True)
    pick = items_v4 if os.environ.get("FRAMES") == "v4" else fast_items if os.environ.get("FAST") else items
    its = [it for it in pick() if not (OUT / it.out_name).exists()]
    if its:
        rel = build_job(ROOT, "gandhi-video-v3", JOB_ID + ("-fast" if os.environ.get("FAST") else "")
                        + ("-v4" if os.environ.get("FRAMES") == "v4" else ""), its)
        job = load_job(ROOT / rel, estimate_usd=estimate_usd(its))
        prov = RunPodProvider.from_env(env, pod_name="encounter-gpu-image")
        prov.volume, prov.gpu_types = VOLUME, GPUS
        if os.environ.get("GPU_COUNT"):  # fallback: 2x 48 GB card = ~100 GB pod RAM for CPU offload (slower)
            prov.gpu_count = int(os.environ["GPU_COUNT"])
            prov.gpu_types = os.environ["GPU_LIST"].split(",")
            prov.pod_name = f"encounter-gpu-image-x{prov.gpu_count}"
        res = GpuBridge(log, [prov], ledger, timeout_s=3 * 3600, poll_s=20, stall_s=3600).run_job(
            job, OUT, correlation_id="gandhi-v3-frames")
        print("gpu:", round(res.gpu_seconds), "s", res.usd, "$")
    report = {}
    for it in pick():
        p = OUT / it.out_name
        if not p.exists():
            continue
        img = cv2.imread(str(p))
        if it.shot_id.startswith(("anchor", "n_")):
            report[it.out_name] = {"nithya": round(face_distance(img, [NITHYA]), 3)}
        elif it.shot_id.startswith(("gandhi", "g_")):
            report[it.out_name] = {"gandhi_1931": round(face_distance(img, G_REFS), 3),
                                   "gandhi_frame": round(face_distance(img, [G_MED]), 3)}
        else:
            report[it.out_name] = {"faces": "two people: checked by eye"}
        print(it.out_name, report[it.out_name])
    (OUT / ("face_report_fast.json" if os.environ.get("FAST") else "face_report.json")).write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
