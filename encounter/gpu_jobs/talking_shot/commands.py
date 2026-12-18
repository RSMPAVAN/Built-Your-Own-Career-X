"""Talking shot (photo + line audio → lip-synced clip) and upscale command lines (spec §8 stage 12).

Item conventions:
- kind "talking": inputs = [frame.png, line.wav]; params: prompt, sample_steps (40),
  upscale (true → Real-ESRGAN to 1080p after generation), low_vram (true/false/"auto" = by GPU memory).
- kind "upscale": inputs = [clip.mp4]; params: outscale (1.5 = 720p → 1080p).

InfiniteTalk (MeiGen-AI/InfiniteTalk README, `generate_infinitetalk.py`): image-to-video
with audio conditioning, `--size infinitetalk-720` on the RTX 4090 (RunPod),
`infinitetalk-480` + `--num_persistent_param_in_dit 0` on Kaggle's T4/P100.
Flags checked against generate_infinitetalk.py at INFINITETALK_COMMIT (2026-12-13).

Real-ESRGAN (`inference_realesrgan_video.py`): light settings, NO --face_enhance
(no "plastic skin", §21.2); identity is re-checked after upscaling (QA).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from gpu_jobs.lib.backends import Plan
from gpu_jobs.lib.manifest import JobItem
from gpu_jobs.lib.pins import versions

VERSIONS = versions("INFINITETALK_COMMIT", "HF_WAN_I2V_REV", "HF_INFINITETALK_REV",
                    "HF_WAV2VEC_REV", "REALESRGAN_COMMIT", "REALESRGAN_MODEL", "HF_LIGHTX2V_REV")

DEFAULT_PROMPT = ("A woman talking naturally in a podcast studio, looking at the other person, "
                  "subtle head movement, natural blinking, photoreal")


def gpu_mem_mib() -> int:
    """Total memory of GPU 0 (nvidia-smi); 0 when unknown. Runs on the pod at plan time."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20).stdout
        return int(out.split()[0])
    except Exception:  # noqa: BLE001 - no nvidia-smi (tests, Mac)
        return 0


def _low_vram(flag, resolution: str = "480p") -> bool:
    """True/False as given; "auto": offload when the GPU is too small for the 14B DiT (~28 GB resident)
    plus activations: < 40 GB at 480p, < 60 GB at 720p (a 48 GB A40 ran out of memory at 960x960,
    2026-12-18)."""
    if flag == "auto":
        return gpu_mem_mib() < (40_000 if resolution == "480p" else 60_000)
    return bool(flag)


def _py(vol: Path, env: str) -> str:
    return str(vol / "venvs" / env / "bin" / "python")


def infinitetalk_cmd(item: JobItem, frame: Path, wav: Path, work: Path, vol: Path) -> tuple[list[str], dict[str, str], Path]:
    repo = vol / "repos" / "InfiniteTalk"
    w = vol / "weights"
    size = "infinitetalk-720" if item.resolution in ("720p", "1080p") else "infinitetalk-480"
    spec = {"prompt": item.params.get("prompt", DEFAULT_PROMPT), "cond_video": str(frame),
            "cond_audio": {"person1": str(wav)}}
    cmd = [_py(vol, "infinitetalk"), str(repo / "generate_infinitetalk.py"),
           "--ckpt_dir", str(w / "Wan2.1-I2V-14B-480P"),
           "--wav2vec_dir", str(w / "chinese-wav2vec2-base"),
           "--infinitetalk_dir", str(w / "InfiniteTalk" / "single" / "infinitetalk.safetensors"),
           "--input_json", str(work / "input.json"),
           "--size", size,
           "--sample_steps", str(item.params.get("sample_steps", 40)),
           "--mode", "streaming", "--motion_frame", "9",
           "--base_seed", str(item.seed),
           "--save_file", str(work / "raw")]
    if item.params.get("lora") == "lightx2v":
        # README (2026-12-17): step-distill LoRA, 4 steps, text guide 1 (no text CFG pass), audio guide 2.
        # Without it: 40 steps x 3 passes, 142 s/step at 720p on an A100 (a 5 s clip took ~95 min).
        lora = w / "lightx2v" / (versions("LIGHTX2V_FILE")["LIGHTX2V_FILE"] or "")
        i = cmd.index("--sample_steps")
        cmd[i + 1] = str(item.params.get("lora_steps", 4))
        cmd += ["--lora_dir", str(lora), "--lora_scale", str(item.params.get("lora_scale", 1.0)),
                "--sample_text_guide_scale", "1.0",
                "--sample_audio_guide_scale", str(item.params.get("audio_guide", 2.0)), "--sample_shift", "2"]
    if _low_vram(item.params.get("low_vram", "auto"), item.resolution):
        cmd += ["--num_persistent_param_in_dit", "0"]  # README "very low VRAM": offload the DiT
    return cmd, {"input.json": json.dumps(spec, indent=1)}, work / "raw.mp4"


def realesrgan_cmd(src: Path, work: Path, vol: Path, outscale: float) -> tuple[list[str], Path]:
    repo = vol / "repos" / "Real-ESRGAN"
    cmd = [_py(vol, "realesrgan"), str(repo / "inference_realesrgan_video.py"),
           "-i", str(src), "-n", versions("REALESRGAN_MODEL")["REALESRGAN_MODEL"] or "RealESRGAN_x2plus",
           "-o", str(work), "--outscale", str(outscale), "--suffix", "up"]
    return cmd, work / f"{src.stem}_up.mp4"


def build(item: JobItem, job_dir: Path, work: Path, vol: Path) -> Plan:
    if item.kind == "upscale":
        cmd, product = realesrgan_cmd(job_dir / item.inputs[0], work, vol,
                                      float(item.params.get("outscale", 1.5)))
        return Plan([cmd], product)
    frame, wav = job_dir / item.inputs[0], job_dir / item.inputs[1]
    cmd, files, product = infinitetalk_cmd(item, frame, wav, work, vol)
    steps = [cmd]
    if item.params.get("upscale", item.resolution == "1080p"):
        up, product = realesrgan_cmd(product, work, vol, float(item.params.get("outscale", 1.5)))
        steps.append(up)
    return Plan(steps, product, files)
