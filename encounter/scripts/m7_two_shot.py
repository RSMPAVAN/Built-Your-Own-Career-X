"""Centre two-shot (owner 2026-12-17): Nithya and Gandhi across the table, window and bridge behind.

Qwen-Image-Edit-2509 on RunPod (`composite` job). Image 1 = the room (window_cutaway plate),
image 2 = Nithya (owner's anchor_in_seat), image 3 = Gandhi (picked medium frame, already face-checked
against the 1931 portraits). Two seeds; Gandhi's face is checked against the 1931 refs.
Out: data/review/gandhi_video_v2/two_shot/. Pod encounter-gpu-image; it always stops.
Run: python scripts/m7_two_shot.py
"""
from __future__ import annotations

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
V = ROOT / "data/review/gandhi_video_v2"
INPUTS = [SEL / "window_cutaway.png", SEL / "anchor_in_seat.png", V / "frames/A2_guest_medium_s7.png"]
REFS = [ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_a.jpg",
        ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_b.jpg"]
OUT = V / "two_shot"
JOB_ID = "gandhi-video-v2-two-shot"
GPUS = ["NVIDIA A100 80GB PCIe", "NVIDIA A100-SXM4-80GB", "NVIDIA H100 80GB HBM3", "NVIDIA H100 PCIe",
        "NVIDIA L40S", "NVIDIA RTX A6000", "NVIDIA A40"]
PROMPT = (
    "A wide, symmetrical centre two-shot of a podcast in the studio of image 1, camera at seated eye level "
    "facing the big window, the lit cable-stayed bridge at dusk centred in the window between the two people. "
    "On the left: the woman of image 2 (same face, hair and teal silk saree), seated in profile, turned to "
    "screen-right, looking at the man. On the right: the elderly man of image 3 (same face, bald head, round "
    "wire spectacles, grey moustache, white khadi shawl), seated in profile, turned to screen-left, looking "
    "at the woman. They sit across a wooden table in the two black mesh chairs of image 1, turned to face "
    "each other. Warm orange and teal wall lights as in image 1, pink-violet dusk rim light on both. "
    "Photoreal, cinematic, 16:9, no text, no microphones.")
SEEDS = (42, 7)


def main() -> None:
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    items = [Item(f"two_shot_s{s}", "composite", INPUTS, f"two_shot_s{s}.png", resolution="1080p", seed=s,
                  params={"prompt": PROMPT, "steps": 40, "true_cfg_scale": 4.0}) for s in SEEDS]
    if not all((OUT / it.out_name).exists() for it in items):
        rel = build_job(ROOT, "gandhi-video-v2", JOB_ID, items)
        job = load_job(ROOT / rel, estimate_usd=estimate_usd(items))
        prov = RunPodProvider.from_env(env, pod_name="encounter-gpu-image")
        prov.gpu_types = GPUS
        if os.environ.get("VOLUME_ID"):  # Montreal volume; 2 GPUs for ~100 GB pod RAM (CPU offload needs it)
            prov.volume = os.environ["VOLUME_ID"]
            prov.gpu_types = os.environ["GPU_LIST"].split(",")
            prov.gpu_count = int(os.environ.get("GPU_COUNT", "1"))
            prov.pod_name = f"encounter-gpu-image-x{prov.gpu_count}"
        res = GpuBridge(log, [prov], ledger, timeout_s=9000, poll_s=20, stall_s=3600).run_job(
            job, OUT, correlation_id="gandhi-two-shot")
        print("gpu:", res.gpu_seconds, "s", res.usd, "$")
    for it in items:
        p = OUT / it.out_name
        d = face_distance(cv2.imread(str(p)), REFS) if p.exists() else None
        print(it.out_name, "gandhi face", None if d is None else round(d, 3))


if __name__ == "__main__":
    main()
