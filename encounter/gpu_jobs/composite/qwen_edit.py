"""Pod-side Qwen-Image-Edit-2509 call (diffusers `QwenImageEditPlusPipeline`, multi-image input:
image 1 = the plate, images 2.. = person references). Runs only on the GPU pod or Kaggle; never
imported on the Mac. Pipeline + list-of-images API checked against the diffusers docs 2026-12-17.

Memory: the 20B transformer + Qwen2.5-VL text encoder in bf16 need ~60 GB; on smaller cards the
pipeline runs with model CPU offload. Output keeps the plate's aspect ratio (sides rounded to 32).
"""

from __future__ import annotations

import argparse
import sys


def out_size(w: int, h: int, max_side: int) -> tuple[int, int]:
    s = min(1.0, max_side / max(w, h))
    return max(32, round(w * s / 32) * 32), max(32, round(h * s / 32) * 32)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plate", required=True)
    ap.add_argument("--ref", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--steps", type=int, default=50)
    ap.add_argument("--true-cfg", type=float, default=4.0)
    ap.add_argument("--max-side", type=int, default=1664)
    ap.add_argument("--weights", required=True, help="local snapshot of Qwen/Qwen-Image-Edit-2509")
    ap.add_argument("--lora", default="", help="Qwen-Image-Lightning 8-step LoRA file: 8 steps, true_cfg 1")
    a = ap.parse_args(argv)

    import torch  # noqa: pod only
    from diffusers import QwenImageEditPlusPipeline  # noqa: pod only
    from PIL import Image

    kw = {}
    if a.lora:  # scheduler from the Lightning repo (diffusers 0.36 Qwen-Image docs): shift 3 as in distillation
        import math  # noqa: PLC0415

        from diffusers import FlowMatchEulerDiscreteScheduler  # noqa: pod only
        kw["scheduler"] = FlowMatchEulerDiscreteScheduler.from_config({
            "base_image_seq_len": 256, "base_shift": math.log(3), "invert_sigmas": False,
            "max_image_seq_len": 8192, "max_shift": math.log(3), "num_train_timesteps": 1000, "shift": 1.0,
            "shift_terminal": None, "stochastic_sampling": False, "time_shift_type": "exponential",
            "use_beta_sigmas": False, "use_dynamic_shifting": True, "use_exponential_sigmas": False,
            "use_karras_sigmas": False})
        a.steps, a.true_cfg = 8, 1.0
    pipe = QwenImageEditPlusPipeline.from_pretrained(a.weights, torch_dtype=torch.bfloat16, **kw)
    if a.lora:
        pipe.load_lora_weights(a.lora)
    vram_gb = torch.cuda.get_device_properties(0).total_memory / 2**30
    if vram_gb >= 70:
        pipe.to("cuda")
    else:
        pipe.enable_model_cpu_offload()
    print(f"vram {vram_gb:.0f} GB, offload={vram_gb < 70}", flush=True)
    plate = Image.open(a.plate).convert("RGB")
    images = [plate] + [Image.open(r).convert("RGB") for r in a.ref]
    w, h = out_size(*plate.size, a.max_side)
    gen = torch.Generator("cpu").manual_seed(a.seed)
    out = pipe(image=images, prompt=a.prompt, negative_prompt=" ", true_cfg_scale=a.true_cfg,
               num_inference_steps=a.steps, width=w, height=h, generator=gen).images[0]
    out.save(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
