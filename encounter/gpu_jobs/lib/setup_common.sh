#!/usr/bin/env bash
# Shared helpers for setup_pod.sh (RunPod network volume) — spec §10, §21.6.
# Installs ONLY into the network volume ($ENC_VOLUME, default /workspace) so a stopped or
# replaced pod keeps everything. Idempotent: each step leaves a marker and is skipped next time.
# Never run on the Mac. Needs HF_TOKEN only for gated repos (from the pod env, never the repo).
set -euo pipefail

ENC_VOLUME="${ENC_VOLUME:-/workspace}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck disable=SC1091
set -a; . "$HERE/pins.env"; set +a
mkdir -p "$ENC_VOLUME"/{repos,weights,venvs,markers,hf_cache}
export HF_HOME="$ENC_VOLUME/hf_cache"

require_pinned() {  # refuse to install from a floating ref
  for v in "$@"; do
    if [[ "${!v:-}" == *TODO_CONFIRM_M6* || -z "${!v:-}" ]]; then
      echo "pin $v is not confirmed (edit gpu_jobs/pins.env in M6)" >&2
      [[ "${ALLOW_UNPINNED:-0}" == "1" ]] || exit 3
    fi
  done
}

done_or_mark() {  # usage: done_or_mark <name> && return 0
  [[ -f "$ENC_VOLUME/markers/$1" ]]
}
mark() { date -u +%FT%TZ > "$ENC_VOLUME/markers/$1"; }

clone_at() {  # clone_at <url> <dir name> <commit>
  local url=$1 name=$2 commit=$3 dst="$ENC_VOLUME/repos/$2"
  done_or_mark "repo_${name}_${commit}" && return 0
  [[ -d "$dst/.git" ]] || git clone --filter=blob:none "$url" "$dst"
  git -C "$dst" fetch --depth 1 origin "$commit" && git -C "$dst" checkout --detach "$commit"
  mark "repo_${name}_${commit}"
}

make_venv() {  # make_venv <name>; python from the pinned image
  local v="$ENC_VOLUME/venvs/$1"
  local py="python${PYTHON_VERSION}"
  command -v "$py" >/dev/null || py=python3   # the image's python when the pinned minor is absent
  [[ -x "$v/bin/python" ]] || "$py" -m venv --system-site-packages "$v"
  "$v/bin/python" -m pip install --upgrade pip wheel >/dev/null
}

make_venv_isolated() {  # make_venv_isolated <name>: no system site-packages (own torch, nothing leaks in)
  local v="$ENC_VOLUME/venvs/$1"
  local py="python${PYTHON_VERSION}"
  command -v "$py" >/dev/null || py=python3
  [[ -x "$v/bin/python" ]] || "$py" -m venv "$v"
  "$v/bin/python" -m pip install --upgrade pip wheel >/dev/null
}

hf_get() {  # hf_get <repo id> <revision> <dir name> [include pattern]
  local repo=$1 rev=$2 name=$3 inc=${4:-}
  done_or_mark "hf_${name}_${rev}" && return 0
  local args=(download "$repo" --revision "$rev" --local-dir "$ENC_VOLUME/weights/$name")
  # shellcheck disable=SC2206
  [[ -n "$inc" ]] && args+=(--include $inc)  # space-separated patterns
  "$ENC_VOLUME/venvs/hf/bin/huggingface-cli" "${args[@]}"
  mark "hf_${name}_${rev}"
}

ensure_hf_cli() {
  [[ -x "$ENC_VOLUME/venvs/hf/bin/huggingface-cli" ]] && return 0
  make_venv hf
  "$ENC_VOLUME/venvs/hf/bin/pip" install "huggingface_hub[cli]==0.36.2"
}
