#!/usr/bin/env bash
# RunPod network-volume setup for compositing: diffusers + Qwen-Image-Edit weights.
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned HF_QWEN_EDIT_REV DIFFUSERS_VERSION
ensure_hf_cli
if ! done_or_mark venv_qwen; then
  make_venv qwen
  "$ENC_VOLUME/venvs/qwen/bin/pip" install "diffusers==${DIFFUSERS_VERSION}" transformers accelerate pillow  # TODO(M6): pin all
  mark venv_qwen
fi
hf_get "$HF_QWEN_EDIT" "$HF_QWEN_EDIT_REV" Qwen-Image-Edit
echo "composite volume ready under $ENC_VOLUME"
