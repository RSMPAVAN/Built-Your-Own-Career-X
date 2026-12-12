#!/usr/bin/env bash
# RunPod network-volume setup for talking shots: InfiniteTalk + Wan2.1 I2V weights + Real-ESRGAN.
# Usage on the pod:  ENC_VOLUME=/workspace bash gpu_jobs/talking_shot/setup_pod.sh
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned INFINITETALK_COMMIT HF_WAN_I2V_REV HF_INFINITETALK_REV HF_WAV2VEC_REV REALESRGAN_COMMIT
ensure_hf_cli

clone_at "$INFINITETALK_REPO" InfiniteTalk "$INFINITETALK_COMMIT"
if ! done_or_mark venv_infinitetalk; then
  make_venv infinitetalk
  # TODO(M6): exact pins from the repo's requirements at the pinned commit (torch from the image)
  "$ENC_VOLUME/venvs/infinitetalk/bin/pip" install -r "$ENC_VOLUME/repos/InfiniteTalk/requirements.txt"
  mark venv_infinitetalk
fi
hf_get "$HF_WAN_I2V" "$HF_WAN_I2V_REV" Wan2.1-I2V-14B-480P
hf_get "$HF_WAV2VEC" "$HF_WAV2VEC_REV" chinese-wav2vec2-base
hf_get "$HF_INFINITETALK" "$HF_INFINITETALK_REV" InfiniteTalk "single/*"

clone_at "$REALESRGAN_REPO" Real-ESRGAN "$REALESRGAN_COMMIT"
if ! done_or_mark venv_realesrgan; then
  make_venv realesrgan
  "$ENC_VOLUME/venvs/realesrgan/bin/pip" install -r "$ENC_VOLUME/repos/Real-ESRGAN/requirements.txt"
  (cd "$ENC_VOLUME/repos/Real-ESRGAN" && "$ENC_VOLUME/venvs/realesrgan/bin/python" setup.py develop)
  # TODO(M6): fetch $REALESRGAN_MODEL weights into repos/Real-ESRGAN/weights (release asset, sha256 check)
  mark venv_realesrgan
fi
echo "talking_shot volume ready under $ENC_VOLUME"
