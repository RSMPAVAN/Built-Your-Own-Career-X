"""Talking shot (photo + line audio → lip-synced clip) and upscale command lines (spec §8 stage 12).

Item conventions:
- kind "talking": inputs = [frame.png, line.wav]; params: prompt, sample_steps (40),
  upscale (true → Real-ESRGAN to 1080p after generation), low_vram (Kaggle).
- kind "upscale": inputs = [clip.mp4]; params: outscale (1.5 = 720p → 1080p).

InfiniteTalk (MeiGen-AI/InfiniteTalk README, `generate_infinitetalk.py`): image-to-video
with audio conditioning, `--size infinitetalk-720` on the RTX 4090 (RunPod),
`infinitetalk-480` + `--num_persistent_param_in_dit 0` on Kaggle's T4/P100.
TODO(M6): verify flags against the pinned commit; Wan2GP is the alternative runtime
(`python wgp.py`, Gradio/queue based) if the plain script is too heavy.

Real-ESRGAN (`inference_realesrgan_video.py`): light settings, NO --face_enhance
(no "plastic skin", §21.2); identity is re-checked after upscaling (QA).
"""

from __future__ import annotations

import json
from pathlib import Path

from gpu_jobs.lib.backends import Plan
from gpu_jobs.lib.manifest import JobItem
from gpu_jobs.lib.pins import versions

VERSIONS = versions("INFINITETALK_COMMIT", "HF_WAN_I2V_REV", "HF_INFINITETALK_REV",
                    "HF_WAV2VEC_REV", "REALESRGAN_COMMIT", "REALESRGAN_MODEL")

DEFAULT_PROMPT = ("A woman talking naturally in a podcast studio, looking at the other person, "
                  "subtle head movement, natural blinking, photoreal")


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
    if item.params.get("low_vram"):
        cmd += ["--num_persistent_param_in_dit", "0"]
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
