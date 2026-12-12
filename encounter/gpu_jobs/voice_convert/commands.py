"""Archive-guest voice: AudioSR then Seed-VC (spec §8 stage 8 steps 1 and 3).

Item: kind "voice_convert", inputs = [clean_take.wav, timbre_reference.wav];
params: super_resolve_reference (true: AudioSR the reference to 48 kHz first),
diffusion_steps (30), inference_cfg_rate (0.7), f0_condition (false for speech).

Seed-VC (Plachtaa/seed-vc README, `inference.py`): zero-shot conversion of `--source` into
the timbre of `--target`. AudioSR (`audiosr` CLI): rebuild high frequencies, speech model.
TODO(M6): confirm flags and output file naming at the pinned commit.
"""

from __future__ import annotations

from pathlib import Path

from gpu_jobs.lib.backends import Plan
from gpu_jobs.lib.manifest import JobItem
from gpu_jobs.lib.pins import versions

VERSIONS = versions("SEEDVC_COMMIT", "AUDIOSR_VERSION")


def build(item: JobItem, job_dir: Path, work: Path, vol: Path) -> Plan:
    src, ref = job_dir / item.inputs[0], job_dir / item.inputs[1]
    steps: list[list[str]] = []
    if item.params.get("super_resolve_reference", True):
        steps.append([str(vol / "venvs" / "audiosr" / "bin" / "audiosr"), "-i", str(ref),
                      "-s", str(work / "sr"), "--model_name", "speech", "--ddim_steps", "50",
                      "--seed", str(item.seed)])
        # audiosr writes <save_dir>/<timestamp>/<stem>_AudioSR_Processed_48K.wav; flatten it
        steps.append(["bash", "-c", f"cp \"$(ls -1 {work}/sr/*/*.wav | head -n1)\" {work}/ref48k.wav"])
        ref = work / "ref48k.wav"
    steps.append([str(vol / "venvs" / "seedvc" / "bin" / "python"),
                  str(vol / "repos" / "seed-vc" / "inference.py"),
                  "--source", str(src), "--target", str(ref), "--output", str(work / "vc"),
                  "--diffusion-steps", str(item.params.get("diffusion_steps", 30)),
                  "--length-adjust", "1.0",
                  "--inference-cfg-rate", str(item.params.get("inference_cfg_rate", 0.7)),
                  "--f0-condition", str(bool(item.params.get("f0_condition", False))),
                  "--fp16", "True"])
    steps.append(["bash", "-c", f"cp \"$(ls -1 {work}/vc/*.wav | head -n1)\" {work}/converted.wav"])
    return Plan(steps, work / "converted.wav")
