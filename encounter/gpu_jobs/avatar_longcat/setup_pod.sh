#!/usr/bin/env bash
# RunPod network-volume setup for LongCat-Video-Avatar 1.6 (experiment C, 2026-12-18).
# Weights: only what the single-person script loads (~95 GB): LongCat-Video tokenizer/text encoder/VAE/
# scheduler, Avatar-1.6 base model (bf16) + INT8 copy (for 48 GB cards), both LoRAs, whisper-large-v3
# (safetensors only), vocal separator.
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned LONGCAT_COMMIT HF_LONGCAT_VIDEO_REV HF_LONGCAT_AVATAR_REV LC_TORCH LC_FLASH_WHL QWEN_ACCELERATE
ensure_hf_cli
command -v ffmpeg >/dev/null || { apt-get update -qq && apt-get install -y -qq ffmpeg libsndfile1 >/dev/null; }
clone_at "$LONGCAT_REPO" LongCat-Video "$LONGCAT_COMMIT"
R="$ENC_VOLUME/repos/LongCat-Video"
if ! done_or_mark venv_longcat_v1; then
  rm -rf "$ENC_VOLUME/venvs/longcat"
  make_venv_isolated longcat
  P="$ENC_VOLUME/venvs/longcat/bin/pip"
  "$P" install "torch==$LC_TORCH" "torchvision==$LC_TORCHVISION" "torchaudio==$LC_TORCHAUDIO" --index-url "$TORCH_INDEX_CU124"
  "$P" install ninja psutil packaging "$LC_FLASH_WHL"
  grep -v -i '^flash' "$R/requirements.txt" > /tmp/lc_req.txt
  "$P" install -r /tmp/lc_req.txt
  grep -v -i '^libsndfile1\|^tritonserverclient\|^openai' "$R/requirements_avatar.txt" > /tmp/lc_req_av.txt
  "$P" install -r /tmp/lc_req_av.txt
  "$ENC_VOLUME/venvs/longcat/bin/python" -c "import torch, flash_attn; assert torch.__version__.startswith('2.6'); print('longcat venv ok', torch.__version__, flash_attn.__version__)"
  mark venv_longcat_v1
fi
hf_get "$HF_LONGCAT_VIDEO" "$HF_LONGCAT_VIDEO_REV" LongCat-Video "tokenizer/* text_encoder/* vae/* scheduler/* config.json model_index.json"
hf_get "$HF_LONGCAT_AVATAR" "$HF_LONGCAT_AVATAR_REV" LongCat-Video-Avatar-1.6 "base_model/* base_model_int8/* loraA/* loraB/* scheduler/* vocal_separator/* config.json model_index.json whisper-large-v3/*.json whisper-large-v3/*.txt whisper-large-v3/model.safetensors"
df -h "$ENC_VOLUME" | tail -1
if ! done_or_mark longcat_accelerate_v1; then  # without it each rank loads the full model in RAM: OOM-kill on 2x A40
  "$ENC_VOLUME/venvs/longcat/bin/pip" install "accelerate==$QWEN_ACCELERATE"
  "$ENC_VOLUME/venvs/longcat/bin/python" -c "import accelerate; print('accelerate', accelerate.__version__)"
  mark longcat_accelerate_v1
fi
echo "avatar_longcat volume ready under $ENC_VOLUME"
