# CHECKLIST.md — The Encounter

Tick only after the check is run and passes. Never skip a check.

## M0 — Scaffold + setup check
- [x] Layout §3 with `navura_core/` + `verticals/encounter/` split (§16)
- [x] 15 governance files present (`tests/test_scaffold.py`)
- [x] `CLAUDE.md` matches §4
- [x] `.gitignore` covers `.env`, `.venv`, `episodes/*/clips`, `*.wav`, `node_modules`
- [x] Part A4 plugins/skills/MCPs installed at project scope and pinned in DEPENDENCIES.md
- [x] `enc --help` runs
- [x] `enc doctor` runs
- [x] `pytest` green

M0 verified 2026-12-12: pytest 36 passed; `enc doctor` green for M0–M1 except `gh auth` (owner: `gh auth login`).

## Phase 1 — Setup (§13)
- [x] Repo cloned, work branch `ENCOUNTER_PODCAST` (renamed 2026-12-12)
- [x] A3 installs · [x] A4 plugins/skills/MCPs (pinned, one commit each)
- [x] `.env` keys present (owner) · [x] `ENC_SESSION_SECRET` from `enc auth new-secret` · [ ] `ENC_PASSWORD_HASH` from `enc auth set-password` (owner, needed by M2)
- [x] `.claude/settings.json` allow/ask/deny · [x] `scripts/build_loop.sh` · [x] M0 scaffold
- [x] `enc doctor` green for everything up to M1 (9 green, 0 red; 2026-12-12)
- [x] 6 `colab` rules removed from `.claude/settings.json`
- [ ] Owner: remove `COLAB_ENABLED`, `COLAB_GPU` and set `GPU_PROVIDER_ORDER=runpod,kaggle` in `.env` and `.env.example`
- [x] A6 assets copied (Git LFS), hashes in CONSTRAINTS.md · [ ] Owner: Nithya voice files (before M5)
- [x] ElevenLabs key valid (2026-12-12)

## Deferred installs (adopted in §6.1/§19.3; install at the milestone)
- [ ] M3: Archify (`tt-ali/archify`)
- [ ] M7: FFmpeg skill (repo to confirm)
- [ ] M10: Claude Shorts, OpenMotion (repos to confirm)
- [ ] After M10: Cold Outreach (`rediumvex/hormozi-sales-cold-outreach`)
