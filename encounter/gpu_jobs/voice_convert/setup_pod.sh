#!/usr/bin/env bash
# RunPod network-volume setup for archive voices: Seed-VC + AudioSR.
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned SEEDVC_COMMIT AUDIOSR_VERSION
clone_at "$SEEDVC_REPO" seed-vc "$SEEDVC_COMMIT"
if ! done_or_mark venv_seedvc; then
  make_venv seedvc
  "$ENC_VOLUME/venvs/seedvc/bin/pip" install -r "$ENC_VOLUME/repos/seed-vc/requirements.txt"
  mark venv_seedvc   # Seed-VC fetches its checkpoints from HF on first run into $HF_HOME (on the volume)
fi
if ! done_or_mark venv_audiosr; then
  make_venv audiosr
  "$ENC_VOLUME/venvs/audiosr/bin/pip" install "audiosr==${AUDIOSR_VERSION}"
  mark venv_audiosr
fi
echo "voice_convert volume ready under $ENC_VOLUME"
