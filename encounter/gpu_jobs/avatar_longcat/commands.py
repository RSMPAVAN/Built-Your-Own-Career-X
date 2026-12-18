"""LongCat-Video-Avatar 1.6 talking shot (experiment C, 2026-12-18): image + line audio -> clip.

Item: kind "avatar", inputs = [frame.png, line.wav]; params: prompt, resolution via item.resolution
("480p" -> 832x480, "720p" -> 1280x768), optional int8 ("auto" = when a GPU has < 60 GB).
Flags from the README @ LONGCAT_COMMIT: 8-step distilled inference with the OPSD LoRA (loraB),
--mix_steps 4 --mix_alpha 1.0 (the 1.6 defaults), context parallel over every GPU of the pod.
Segments: 93 frames at 25 fps for the first, +80 per continuation segment.
"""

from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path

from gpu_jobs.lib.backends import Plan
from gpu_jobs.lib.manifest import JobItem
from gpu_jobs.lib.pins import versions

VERSIONS = versions("LONGCAT_COMMIT", "HF_LONGCAT_VIDEO_REV", "HF_LONGCAT_AVATAR_REV")


def gpus() -> tuple[int, int]:
    """(count, smallest memory MiB); (1, 0) when unknown."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20).stdout.split()
        mem = [int(x) for x in out]
        return len(mem), min(mem)
    except Exception:  # noqa: BLE001 - no nvidia-smi (tests, Mac)
        return 1, 0


def segments_for(wav: Path) -> int:
    with wave.open(str(wav)) as w:
        dur = w.getnframes() / w.getframerate()
    frames = math.ceil(dur * 25)
    return 1 + max(0, math.ceil((frames - 93) / 80))


def build(item: JobItem, job_dir: Path, work: Path, vol: Path) -> Plan:
    frame, wav = job_dir / item.inputs[0], job_dir / item.inputs[1]
    repo = vol / "repos" / "LongCat-Video"
    n, mem = gpus()
    int8 = item.params.get("int8", "auto")
    use_int8 = (mem and mem < 60_000) if int8 == "auto" else bool(int8)
    spec = {"prompt": item.params.get("prompt", "A person talking naturally in a podcast studio."),
            "cond_image": str(frame), "cond_audio": {"person1": str(wav)}}
    res = "720p" if item.resolution in ("720p", "1080p") else "480p"
    port = 29500 + (sum(map(ord, item.shot_id)) % 400)  # own rendezvous port: a leftover run can't block it
    args = ["--nproc_per_node", str(n), "--master_port", str(port), "run_demo_avatar_single_audio_to_video.py",
            "--context_parallel_size", str(n),
            "--checkpoint_dir", str(vol / "weights" / "LongCat-Video-Avatar-1.6"),
            "--stage_1", "ai2v", "--input_json", str(work / "input.json"), "--output_dir", str(work / "out"),
            "--resolution", res, "--num_segments", str(segments_for(wav)),
            "--use_distill", "--lora_path", "loraB/lora.safetensors", "--model_type", "avatar-v1.6",
            "--mix_steps", str(item.params.get("mix_steps", 4)), "--mix_alpha", str(item.params.get("mix_alpha", 1.0))]
    if use_int8:
        args.append("--use_int8")
    torchrun = vol / "venvs" / "longcat" / "bin" / "torchrun"
    run = ["bash", "-lc", f"cd {repo} && {torchrun} " + " ".join(args)]
    pick = ["bash", "-lc", f"cp \"$(ls -t {work}/out/*.mp4 | head -1)\" {work}/product.mp4"]
    return Plan([run, pick], work / "product.mp4", {"input.json": json.dumps(spec, indent=1)})
