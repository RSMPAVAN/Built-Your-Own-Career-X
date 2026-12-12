#!/usr/bin/env bash
# build_loop.sh — run one build phase (spec §13) and restart it after a Claude Pro usage reset.
#
#   scripts/build_loop.sh <phase-number> [--max-restarts N] [--wait-minutes M]
#
# Runs the §13 phase prompt headless with `claude -p`. If the run ends because the usage
# limit was hit, it waits for the reset (the time Claude reports, else every M minutes)
# and runs the same prompt again; Claude continues from HANDOVER.md. Any other ending
# (phase done, or Claude stopped to ask the owner for a key, gate or Manual task) ends the
# loop, so the owner always gets the last word. Keeps the Mac awake with caffeinate.
# Logs: data/build_loop/phase-<N>.log (gitignored with data/).
set -euo pipefail

usage() { sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
[[ $# -ge 1 && $1 =~ ^[0-9]$ ]] || usage
PHASE=$1; shift
MAX_RESTARTS=12
WAIT_MIN=30
while [[ $# -gt 0 ]]; do
  case $1 in
    --max-restarts) MAX_RESTARTS=$2; shift 2 ;;
    --wait-minutes) WAIT_MIN=$2; shift 2 ;;
    *) usage ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
LOG_DIR="$ROOT/data/build_loop"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/phase-$PHASE.log"

PROMPT="Read ENCOUNTER_BUILD_SPEC.md and HANDOVER.md. Do Phase $PHASE of §13 only, following CLAUDE.md and using Superpowers to plan and test. When its \"Done when\" check passes, commit, push, update HANDOVER.md, and stop to show me the result. If you need me (a key, a gate, a Manual task), ask and wait."
CONTINUE_PROMPT="You were stopped by the Claude Pro usage limit. Read HANDOVER.md and continue Phase $PHASE of §13 exactly where it left off, following the same rules: $PROMPT"

# Patterns Claude Code prints when the plan's usage limit is reached.
LIMIT_RE='usage limit|limit reached|hit your limit|limit will reset|resets (at )?[0-9]'

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }

seconds_until_reset() {
  # 1) "...|<unix epoch>"  2) "resets 3pm" / "resets at 15:00"  3) fallback WAIT_MIN.
  local out=$1 epoch now t
  now=$(date +%s)
  epoch=$(grep -oE '\|[0-9]{10}' <<<"$out" | tail -1 | tr -d '|' || true)
  if [[ -n $epoch && $epoch -gt $now ]]; then echo $((epoch - now + 60)); return; fi
  t=$(grep -oiE 'resets( at)? [0-9]{1,2}(:[0-9]{2})? ?(am|pm)?' <<<"$out" | tail -1 | sed -E 's/^[Rr]esets( at)? //' | tr -d ' ' || true)
  if [[ -n $t ]]; then
    for fmt in '%I%p' '%I:%M%p' '%H:%M' '%H'; do
      if epoch=$(date -j -f "%Y-%m-%d $fmt" "$(date +%Y-%m-%d) $(tr '[:lower:]' '[:upper:]' <<<"$t")" +%s 2>/dev/null); then
        (( epoch <= now )) && epoch=$((epoch + 86400))
        echo $((epoch - now + 60)); return
      fi
    done
  fi
  echo $((WAIT_MIN * 60))
}

# Keep the Mac awake for as long as this loop runs (spec A7).
caffeinate -dims -w $$ &

log "phase $PHASE: start (max restarts $MAX_RESTARTS)"
attempt=0
prompt=$PROMPT
while :; do
  set +e
  out=$(claude -p "$prompt" --permission-mode acceptEdits 2>&1 | tee -a "$LOG")
  code=${PIPESTATUS[0]}
  set -e
  if grep -qiE "$LIMIT_RE" <<<"$(tail -n 20 <<<"$out")"; then
    attempt=$((attempt + 1))
    if (( attempt > MAX_RESTARTS )); then
      log "phase $PHASE: usage limit hit $attempt times; giving up. Re-run this script later."
      exit 3
    fi
    wait_s=$(seconds_until_reset "$out")
    log "phase $PHASE: usage limit reached; restart $attempt/$MAX_RESTARTS in $((wait_s / 60)) min ($(date -r $(( $(date +%s) + wait_s )) '+%H:%M'))"
    sleep "$wait_s"
    prompt=$CONTINUE_PROMPT
    continue
  fi
  log "phase $PHASE: claude exited ($code). Phase finished or waiting for the owner: read the end of $LOG and HANDOVER.md."
  exit "$code"
done
