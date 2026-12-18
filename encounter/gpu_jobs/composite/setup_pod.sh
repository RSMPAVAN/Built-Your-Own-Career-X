#!/usr/bin/env bash
# RunPod network-volume setup for compositing: Qwen-Image-Edit-2509 (multi-image) + its own torch.
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned HF_QWEN_EDIT HF_QWEN_EDIT_REV DIFFUSERS_VERSION QWEN_TORCH QWEN_TORCHVISION QWEN_TRANSFORMERS QWEN_ACCELERATE \
  HF_QWEN_LIGHTNING HF_QWEN_LIGHTNING_REV QWEN_LIGHTNING_FILE QWEN_PEFT
ensure_hf_cli
if ! done_or_mark venv_qwen_v3; then
  # isolated venv with its own torch: diffusers' Qwen pipelines need torch >= 2.6 (the image has an
  # older one; the old shared venv failed with "torch has no attribute xpu", 2026-12-17)
  rm -rf "$ENC_VOLUME/venvs/qwen"
  make_venv_isolated qwen
  P="$ENC_VOLUME/venvs/qwen/bin/pip"
  "$P" install "torch==$QWEN_TORCH" "torchvision==$QWEN_TORCHVISION" --index-url "$TORCH_INDEX_CU124"
  "$P" install "diffusers==${DIFFUSERS_VERSION}" "transformers==$QWEN_TRANSFORMERS" "accelerate==$QWEN_ACCELERATE" pillow
  "$ENC_VOLUME/venvs/qwen/bin/python" - <<'PY'
import torch, diffusers
from diffusers import QwenImageEditPlusPipeline  # noqa: F401
assert torch.__version__.startswith("2.6"), torch.__file__
print("qwen venv ok: torch", torch.__version__, "diffusers", diffusers.__version__, flush=True)
PY
  mark venv_qwen_v3
fi
# the original single-image Qwen-Image-Edit is no longer used: free its ~58 GB before the 2509 download
rm -rf "$ENC_VOLUME/weights/Qwen-Image-Edit" "$ENC_VOLUME"/markers/hf_Qwen-Image-Edit_*
df -h "$ENC_VOLUME" | tail -1
hf_get "$HF_QWEN_EDIT" "$HF_QWEN_EDIT_REV" Qwen-Image-Edit-2509
if ! done_or_mark qwen_peft_v1; then  # LoRA loading in diffusers needs peft
  "$ENC_VOLUME/venvs/qwen/bin/pip" install "peft==$QWEN_PEFT"
  "$ENC_VOLUME/venvs/qwen/bin/python" -c "import peft; print('peft', peft.__version__)"
  mark qwen_peft_v1
fi
hf_get "$HF_QWEN_LIGHTNING" "$HF_QWEN_LIGHTNING_REV" Qwen-Image-Lightning "$QWEN_LIGHTNING_FILE"
echo "composite volume ready under $ENC_VOLUME"
