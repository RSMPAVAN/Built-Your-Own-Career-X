#!/usr/bin/env bash
# RunPod network-volume setup for archive voices: Seed-VC + AudioSR.
. "$(dirname "$0")/../lib/setup_common.sh"
require_pinned SEEDVC_COMMIT AUDIOSR_VERSION
clone_at "$SEEDVC_REPO" seed-vc "$SEEDVC_COMMIT"
if ! done_or_mark venv_seedvc; then
  make_venv seedvc
  # Upstream requirements.txt mixes nightly-index torch lines with torch==2.4.0 and GUI-only
  # packages; keep the image's torch 2.4 (system site packages) and drop what a headless pod
  # never uses (checked at SEEDVC_COMMIT, 2026-12-13).
  grep -v -E '^(torch|torchvision|torchaudio)([ =]|$)|FreeSimpleGUI|sounddevice|gradio' \
    "$ENC_VOLUME/repos/seed-vc/requirements.txt" > "$ENC_VOLUME/repos/seed-vc/requirements.pod.txt"
  "$ENC_VOLUME/venvs/seedvc/bin/pip" install -r "$ENC_VOLUME/repos/seed-vc/requirements.pod.txt"
  mark venv_seedvc   # Seed-VC fetches its checkpoints from HF on first run into $HF_HOME (on the volume)
fi
if ! done_or_mark venv_audiosr; then
  make_venv audiosr
  "$ENC_VOLUME/venvs/audiosr/bin/pip" install "audiosr==${AUDIOSR_VERSION}"
  mark venv_audiosr
fi
echo "voice_convert volume ready under $ENC_VOLUME"
