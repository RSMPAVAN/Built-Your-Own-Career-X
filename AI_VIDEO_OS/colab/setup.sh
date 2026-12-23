#!/usr/bin/env bash
# Installs ONE engine on a fresh Colab VM: setup.sh <liveact|flashtalk|longcat>. Runs only on the VM.
set -euo pipefail
engine=$1; here="$(cd "$(dirname "$0")" && pwd)"; W="${NAVURA_WORK:-/content/engine}"
set -a; . "$here/pins.env"; set +a
mkdir -p "$W"; cd "$W"
command -v uv >/dev/null || python3 -m pip install -q uv
clone() { [[ -d "$2/.git" ]] || git clone --filter=blob:none "$1" "$2"; git -C "$2" checkout --detach "$3"; }
venv() { [[ -x "$W/venv/bin/python" ]] || uv venv --python 3.10 --seed "$W/venv"; }
pipi() { uv pip install --python "$W/venv/bin/python" "$@"; }
hf() { local repo=$1 rev=$2 dir=$3; shift 3; "$W/venv/bin/hf" download "$repo" --revision "$rev" --local-dir "$W/weights/$dir" "$@"; }
wheel() { local f="$W/$(basename "$1")"; curl -fsSL -o "$f" "$1"; pipi "$f"; }
venv; pipi "huggingface_hub[cli]>=0.34,<1"
case "$engine" in
  liveact)
    apt-get update -qq; apt-get install -y -qq sox libsox-dev >/dev/null
    clone "$LIVEACT_REPO" repo "$LIVEACT_COMMIT"; clone "$LIGHTX2V_REPO" LightX2V "$LIGHTX2V_COMMIT"
    pipi -r repo/requirements.txt
    (cd LightX2V && "$W/venv/bin/python" setup_vae.py install)
    hf "$LIVEACT_HF" "$LIVEACT_HF_REV" LiveAct; hf "$WAV2VEC_HF" "$WAV2VEC_HF_REV" wav2vec ;;
  flashtalk)
    clone "$FLASHTALK_REPO" repo "$FLASHTALK_COMMIT"
    pipi torch==2.7.1 torchvision==0.22.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
    pipi -r repo/requirements.txt; wheel "$FLASHTALK_FLASH_WHL"
    hf "$FLASHTALK_HF" "$FLASHTALK_HF_REV" FlashTalk; hf "$WAV2VEC_HF" "$WAV2VEC_HF_REV" wav2vec ;;
  longcat)
    apt-get update -qq; apt-get install -y -qq libsndfile1 >/dev/null
    clone "$LONGCAT_REPO" repo "$LONGCAT_COMMIT"
    pipi torch==2.6.0 torchvision==0.21.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
    pipi ninja psutil packaging; wheel "$LONGCAT_FLASH_WHL"
    grep -vi '^flash' repo/requirements.txt > r1.txt; pipi -r r1.txt
    grep -vi '^libsndfile1\|^tritonserverclient\|^openai' repo/requirements_avatar.txt > r2.txt; pipi -r r2.txt
    pipi accelerate==1.10.1
    hf "$LONGCAT_VIDEO_HF" "$LONGCAT_VIDEO_HF_REV" LongCat-Video --include "tokenizer/*" "text_encoder/*" "vae/*" "scheduler/*" "*.json"
    hf "$LONGCAT_AVATAR_HF" "$LONGCAT_AVATAR_HF_REV" LongCat-Video-Avatar-1.6 --include "base_model_int8/*" "scheduler/*" "loraA/*" "loraB/*" "vocal_separator/*" "whisper-large-v3/*.json" "whisper-large-v3/*.txt" "whisper-large-v3/*.safetensors" "*.json" ;;
  *) echo "unknown engine $engine" >&2; exit 2 ;;
esac
"$W/venv/bin/python" -c "import torch; assert torch.cuda.is_available(); print('engine ready', torch.__version__, torch.cuda.get_device_name(0))"
