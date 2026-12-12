"""Pod-side Qwen-Image-Edit call (diffusers `QwenImageEditPipeline`). Runs only on the GPU pod
or Kaggle; never imported on the Mac. TODO(M6): confirm the pipeline class/arguments for the
pinned diffusers version and whether multi-reference input needs Qwen-Image-Edit-2509.
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plate", required=True)
    ap.add_argument("--ref", action="append", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--steps", type=int, default=50)
    ap.add_argument("--true-cfg", type=float, default=4.0)
    ap.add_argument("--weights", required=True, help="local snapshot of Qwen/Qwen-Image-Edit")
    a = ap.parse_args(argv)

    import torch  # noqa: pod only
    from diffusers import QwenImageEditPipeline  # noqa: pod only
    from PIL import Image

    pipe = QwenImageEditPipeline.from_pretrained(a.weights, torch_dtype=torch.bfloat16).to("cuda")
    images = [Image.open(a.plate).convert("RGB")] + [Image.open(r).convert("RGB") for r in a.ref]
    gen = torch.Generator("cuda").manual_seed(a.seed)
    out = pipe(image=images if len(images) > 1 else images[0], prompt=a.prompt,
               negative_prompt=" ", true_cfg_scale=a.true_cfg, num_inference_steps=a.steps,
               generator=gen).images[0]
    out.save(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
