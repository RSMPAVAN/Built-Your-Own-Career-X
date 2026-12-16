"""1-minute Gandhi video, step 1: Gandhi (1931) seated in the room-v2 dusk guest plates.

Qwen-Image-Edit-2509 on RunPod (GPU `composite` job): image 1 = the empty-chair plate, images 2-3 =
the 1931 studio portraits (public domain). Two seeds per plate; every result is face-checked against
the portraits. Pod name encounter-gpu-image; it always stops.
Out: data/review/gandhi_video_v2/frames/
Run: python scripts/m7_gandhi_frames.py
"""
from __future__ import annotations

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
REFS = [ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_a.jpg",
        ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_b.jpg"]
OUT = ROOT / "data/review/gandhi_video_v2/frames"
JOB_ID = "gandhi-video-v2-frames"
# 80 GB cards hold the whole pipeline on the GPU; 48 GB cards fall back to CPU offload (slower).
GPUS = ["NVIDIA A100 80GB PCIe", "NVIDIA A100-SXM4-80GB", "NVIDIA H100 80GB HBM3", "NVIDIA H100 PCIe",
        "NVIDIA L40S", "NVIDIA RTX A6000", "NVIDIA A40"]
WHO = ("Mahatma Gandhi as in images 2 and 3, aged 62 in 1931: same face, bald head, round wire spectacles, "
       "grey moustache, thin build, white hand-spun khadi shawl over his shoulders, in natural colour "
       "(warm brown skin, off-white cloth), not black and white")
KEEP = ("Keep the room, chair, table, lights, window and bridge of image 1 exactly as they are. Pink-violet dusk "
        "light from the window gives him a warm rim light; soft contact shadow on the chair. Photoreal, "
        "cinematic, 16:9, no text, no microphones.")
PLATES = {
    "A2_guest_medium": (SEL / "A2_guest_medium.png",
                        f"Seat {WHO} in the empty chair of image 1, framed from the waist up, turned toward "
                        f"screen-left, looking screen-left at the host (not at the camera), hands resting calmly "
                        f"on the table, gentle smile. {KEEP}"),
    "A2_guest_close": (SEL / "A2_guest_close.png",
                       f"Seat {WHO} in the chair of image 1, a close-up framed from mid-chest up, hands out of "
                       f"frame, turned toward screen-left, looking screen-left at the host (not at the camera), "
                       f"calm, thoughtful. {KEEP}"),
}
SEEDS = (42, 7)


def main() -> None:
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    items = [Item(f"{slot}_s{seed}", "composite", [plate, *REFS], f"{slot}_s{seed}.png", resolution="1080p",
                  seed=seed, params={"prompt": prompt, "steps": 40, "true_cfg_scale": 4.0})
             for slot, (plate, prompt) in PLATES.items() for seed in SEEDS]
    if not all((OUT / it.out_name).exists() for it in items):
        rel = build_job(ROOT, "gandhi-video-v2", JOB_ID, items)
        job = load_job(ROOT / rel, estimate_usd=estimate_usd(items))
        prov = RunPodProvider.from_env(env, pod_name="encounter-gpu-image")
        prov.gpu_types = GPUS
        res = GpuBridge(log, [prov], ledger, timeout_s=2 * 3600, poll_s=20).run_job(job, OUT,
                                                                                    correlation_id="gandhi-frames")
        print("gpu:", res.gpu_seconds, "s", res.usd, "$")
    for it in items:
        p = OUT / it.out_name
        d = face_distance(cv2.imread(str(p)), REFS) if p.exists() else None
        print(it.out_name, "face", None if d is None else round(d, 3))


if __name__ == "__main__":
    main()
