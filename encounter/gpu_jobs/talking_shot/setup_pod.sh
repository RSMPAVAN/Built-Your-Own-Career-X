#!/usr/bin/env bash
# RunPod network-volume setup for talking shots: InfiniteTalk + Wan2.1 I2V weights + Real-ESRGAN.
# Usage on the pod:  ENC_VOLUME=/workspace bash gpu_jobs/talking_shot/setup_pod.sh
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned INFINITETALK_COMMIT HF_WAN_I2V_REV HF_INFINITETALK_REV HF_WAV2VEC_REV HF_WAV2VEC_SAFETENSORS_REV REALESRGAN_COMMIT REALESRGAN_MODEL_SHA256 HF_LIGHTX2V HF_LIGHTX2V_REV LIGHTX2V_FILE ESRGAN_NUMPY ESRGAN_FFMPEG_PY
ensure_hf_cli
# System tools live on the container disk (reset with each pod): check every run, no marker.
command -v ffmpeg >/dev/null || (apt-get update -qq && apt-get install -y -qq ffmpeg >/dev/null)

clone_at "$INFINITETALK_REPO" InfiniteTalk "$INFINITETALK_COMMIT"
if ! done_or_mark venv_infinitetalk; then
  make_venv infinitetalk
  # InfiniteTalk README @ pinned commit: torch 2.4.1 cu121, xformers 0.0.28, flash_attn 2.7.4.post1, misaki[en], librosa
  P="$ENC_VOLUME/venvs/infinitetalk/bin/pip"
  "$P" install "torch==$IT_TORCH" "torchvision==$IT_TORCHVISION" "torchaudio==$IT_TORCHAUDIO" --index-url "$TORCH_INDEX_CU121"
  "$P" install "xformers==$IT_XFORMERS" --index-url "$TORCH_INDEX_CU121"
  "$P" install "misaki[en]" ninja psutil packaging wheel librosa
  "$P" install "flash_attn==$IT_FLASH_ATTN" --no-build-isolation
  "$P" install -r "$ENC_VOLUME/repos/InfiniteTalk/requirements.txt"
  mark venv_infinitetalk
fi
if ! done_or_mark venv_infinitetalk_pins_v1; then
  # pin what requirements.txt leaves floating (first real run: diffusers needed torch >= 2.6)
  "$ENC_VOLUME/venvs/infinitetalk/bin/pip" install "diffusers==$IT_DIFFUSERS" "transformers==$IT_TRANSFORMERS" \
    "accelerate==$IT_ACCELERATE" "xfuser==$IT_XFUSER"
  "$ENC_VOLUME/venvs/infinitetalk/bin/python" -c "import torch, diffusers, transformers; print('torch', torch.__version__, 'diffusers', diffusers.__version__)"
  mark venv_infinitetalk_pins_v1
fi
hf_get "$HF_WAN_I2V" "$HF_WAN_I2V_REV" Wan2.1-I2V-14B-480P
hf_get "$HF_WAV2VEC" "$HF_WAV2VEC_REV" chinese-wav2vec2-base
hf_get "$HF_WAV2VEC" "$HF_WAV2VEC_SAFETENSORS_REV" chinese-wav2vec2-base "model.safetensors"  # README: refs/pr/1
hf_get "$HF_INFINITETALK" "$HF_INFINITETALK_REV" InfiniteTalk "single/*"
hf_get "$HF_LIGHTX2V" "$HF_LIGHTX2V_REV" lightx2v "$LIGHTX2V_FILE"  # 317 MB speed-up LoRA

clone_at "$REALESRGAN_REPO" Real-ESRGAN "$REALESRGAN_COMMIT"
if ! done_or_mark venv_realesrgan; then
  make_venv realesrgan
  P="$ENC_VOLUME/venvs/realesrgan/bin/pip"
  "$P" install "torch==$ESRGAN_TORCH" "torchvision==$ESRGAN_TORCHVISION" --index-url "$TORCH_INDEX_CU121"
  "$P" install -r "$ENC_VOLUME/repos/Real-ESRGAN/requirements.txt"
  (cd "$ENC_VOLUME/repos/Real-ESRGAN" && "$ENC_VOLUME/venvs/realesrgan/bin/python" setup.py develop)
  W="$ENC_VOLUME/repos/Real-ESRGAN/weights/$REALESRGAN_MODEL.pth"
  mkdir -p "$(dirname "$W")"
  [[ -f "$W" ]] || curl -fsSL -o "$W" "$REALESRGAN_MODEL_URL"
  echo "$REALESRGAN_MODEL_SHA256  $W" | sha256sum -c - || { rm -f "$W"; echo "Real-ESRGAN weights checksum mismatch" >&2; exit 1; }
  mark venv_realesrgan
fi
if ! done_or_mark realesrgan_numpy_v1; then
  # torch 2.1.2 is built against NumPy 1.x; requirements.txt pulls NumPy 2 -> "Numpy is not available" (2026-12-17)
  "$ENC_VOLUME/venvs/realesrgan/bin/pip" install "numpy==$ESRGAN_NUMPY"
  "$ENC_VOLUME/venvs/realesrgan/bin/python" -c "import numpy, torch; torch.from_numpy(numpy.zeros(1)); print('numpy', numpy.__version__, 'ok')"
  mark realesrgan_numpy_v1
fi
if ! done_or_mark realesrgan_ffmpeg_v1; then
  # inference_realesrgan_video.py imports ffmpeg-python; on a fresh volume it pip-installs it mid-run and
  # then fails to import it (2026-12-18, Montreal volume): install it here instead
  "$ENC_VOLUME/venvs/realesrgan/bin/pip" install "ffmpeg-python==$ESRGAN_FFMPEG_PY"
  "$ENC_VOLUME/venvs/realesrgan/bin/python" -c "import ffmpeg; print('ffmpeg-python ok')"
  mark realesrgan_ffmpeg_v1
fi
echo "talking_shot volume ready under $ENC_VOLUME"
