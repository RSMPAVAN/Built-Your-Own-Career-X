"""Guest-into-studio compositing (spec §8 stage 11): Qwen-Image-Edit puts the guest into the
empty chair of a guest-angle plate.

Item: kind "composite", inputs = [plate.png, guest_ref.png, ...more refs]; params: prompt,
steps (50), true_cfg_scale (4.0). Runs `qwen_edit.py` (next to this file) with the pinned
diffusers + Qwen/Qwen-Image-Edit-2509 revision (multi-image). Fallback on the Mac (§22): rembg cut-out +
`navura_core.media.color.match_to_plate` + edge feather, or a Nano Banana Manual task.
"""

from __future__ import annotations

from pathlib import Path

from gpu_jobs.lib.backends import Plan
from gpu_jobs.lib.manifest import JobItem
from gpu_jobs.lib.pins import versions

VERSIONS = versions("HF_QWEN_EDIT", "HF_QWEN_EDIT_REV", "DIFFUSERS_VERSION", "HF_QWEN_LIGHTNING_REV")

DEFAULT_PROMPT = ("Seat the person from the reference photo in the empty chair on the right, "
                  "facing screen-left toward the host, hands resting on the table, same studio "
                  "lighting with warm window rim light, keep the room, mic and props unchanged, photoreal")

SCRIPT = Path(__file__).with_name("qwen_edit.py")


def build(item: JobItem, job_dir: Path, work: Path, vol: Path) -> Plan:
    plate, refs = job_dir / item.inputs[0], [job_dir / p for p in item.inputs[1:]]
    out = work / "composite.png"
    cmd = [str(vol / "venvs" / "qwen" / "bin" / "python"), str(SCRIPT),
           "--plate", str(plate), "--out", str(out), "--seed", str(item.seed),
           "--prompt", item.params.get("prompt", DEFAULT_PROMPT),
           "--steps", str(item.params.get("steps", 50)),
           "--true-cfg", str(item.params.get("true_cfg_scale", 4.0)),
           "--weights", str(vol / "weights" / "Qwen-Image-Edit-2509")]
    if item.params.get("lora") == "lightning":  # 8 steps, no CFG (model card); ~5x faster
        cmd += ["--lora", str(vol / "weights" / "Qwen-Image-Lightning" / versions("QWEN_LIGHTNING_FILE")["QWEN_LIGHTNING_FILE"])]
    for r in refs:
        cmd += ["--ref", str(r)]
    return Plan([cmd], out)
