"""M6: talking-shot test on RunPod (spec §12 M6).

Nithya's locked voice speaks one 8 s line; InfiniteTalk animates a 1280x720 crop around her
from the approved A1_wide plate (owner skipped the close plate, DECISIONS 2026-12-13), then
Real-ESRGAN x1.5 to 1080p (light, no face enhance). First run installs InfiniteTalk + Wan2.1
I2V 14B (~94 GB of weights) onto the 200 GB network volume via setup_pod.sh.
Outputs: data/review/m6/gpu_out/. GPU time + $ log as cost.gpu; the pod always stops.

Run: python scripts/m6_talking_test.py
"""
from __future__ import annotations

from pathlib import Path

from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.events import EventLog
from navura_core.gpu_bridge import GpuBridge, load_job
from navura_core.gpu_bridge.runpod_provider import RunPodProvider
from navura_core.security import load_env
from verticals.encounter.stages.gpu import Item, build_job, estimate_usd

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "data/review/m6"
JOB_ID = "m6-talking-test"
# 48 GB cards run the 14B DiT resident (fast); 24 GB cards offload it ("auto" low_vram).
GPUS = ["NVIDIA L40S", "NVIDIA RTX A6000", "NVIDIA A40", "NVIDIA RTX 6000 Ada Generation",
        "NVIDIA GeForce RTX 4090", "NVIDIA RTX A5000", "NVIDIA GeForce RTX 3090"]
PROMPT = ("A woman in a teal silk saree talking warmly on a podcast, looking toward the guest on her "
          "left, subtle natural head movement, natural blinking, gentle hand gestures, photoreal, "
          "studio lighting")


def main() -> None:
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    items = [Item("n01", "talking", [M / "A1_nithya_crop_1280x720.png", M / "line.wav"], "n01.mp4",
                  resolution="1080p", seed=42,
                  params={"prompt": PROMPT, "sample_steps": 40, "upscale": True, "outscale": 1.5,
                          "low_vram": "auto"})]
    rel = build_job(ROOT, "m6-talking-test", JOB_ID, items)
    job = load_job(ROOT / rel, estimate_usd=estimate_usd(items, seconds_of_video=8.0))
    prov = RunPodProvider.from_env(env)
    prov.gpu_types = GPUS
    bridge = GpuBridge(log, [prov], ledger, timeout_s=3 * 3600, poll_s=30)
    res = bridge.run_job(job, M / "gpu_out", correlation_id="m6-talking")
    print("gpu result:", res)


if __name__ == "__main__":
    main()
