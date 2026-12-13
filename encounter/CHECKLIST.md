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
- [x] `.env` keys present (owner) · no website login (owner decision 2026-12-12)
- [x] `.claude/settings.json` allow/ask/deny · [x] `scripts/build_loop.sh` · [x] M0 scaffold
- [x] `enc doctor` green for everything up to M1 (9 green, 0 red; 2026-12-12)
- [x] 6 `colab` rules removed from `.claude/settings.json`
- [ ] Owner: remove `COLAB_ENABLED`, `COLAB_GPU` and set `GPU_PROVIDER_ORDER=runpod,kaggle` in `.env` and `.env.example`
- [x] A6 assets copied (Git LFS), hashes in CONSTRAINTS.md · [x] Owner: Nithya voice file `nithya_voice_ref_trim.wav` (2026-12-13)
- [x] ElevenLabs key valid (2026-12-12)

## Deferred installs (adopted in §6.1/§19.3; install at the milestone)
- [ ] M3: Archify (`tt-ali/archify`)
- [ ] M7: FFmpeg skill (repo to confirm)
- [ ] M10: Claude Shorts, OpenMotion (repos to confirm)
- [ ] After M10: Cold Outreach (`rediumvex/hormozi-sales-cold-outreach`)

## Parallel build status (2026-12-12)
- [x] M1 website on mocks: every §14.6 page, light/dark, 390 px gates; Vitest 75, Playwright 55 (44 screenshots), Lighthouse a11y 100 on 10 pages; Design Critic pass done · [x] **G-UI approved by owner (2026-12-12)**
- [x] M2 backend: every contract endpoint, SSE, same-origin/Host guard, cost cap, jobs/scheduler (§23.5 test), GPU bridge (fakes), ElevenLabs client (fakes), Sheets outbox + Code.gs · [ ] Sheets live test (owner switched Sheets off for now)
- [x] M3 graph: all stages as stubs, reviewers, Council, 11 gates, Claude queue, manual tasks, 25 agent files, 16 stage skills; dry run + two episodes + crash resume tested
- [x] Integration: API drives the LangGraph runtime; end-to-end test through all 11 gates; live `enc web` serves the site, health 200, bad Host 403, write without Origin 403
- [x] M4–M8 code: media/voice helpers, GPU job runners, HyperFrames title + lower third (real runs need the owner at M4–M8)
- Python 264 tests pass.

## M5 — Voices (spec §12 M5, §8 stage 8)
- [x] Voice Design endpoint checked against live ElevenLabs docs (`/v1/text-to-voice/design`, 2026-12-13)
- [x] Nithya: 3 candidates from her clip's style; owner picked blind at G5 (round 2, C=d3); Claude pick sealed first; DECISIONS.md entry
- [x] Voice ID locked in CONSTRAINTS.md (`KI38n00DL4kJiNTYx0dh`) and in `.env` (owner)
- [x] 3 English test lines (`data/review/voice_m5/test_lines/`), owner: good
- [x] 60 s two-speaker English dialogue: 64.7 s, −16.6 LUFS, −1.0 dBTP, overlaps; owner: good
- [x] Archive chain, Mac: Demucs → DeepFilterNet → VoiceFixer → 30 s timbre reference (public-domain 1931 recording)
- [x] Archive chain, RunPod: AudioSR → Seed-VC converted line (`archive/gpu_out/a01.wav`, L4, 405 s, $0.078); pod stopped after · [x] owner: close to his voice (2026-12-13)
- [x] Costs logged: every ElevenLabs call (`cost.voice`) and RunPod time (`cost.gpu`)
- [x] pytest green (319, 2026-12-13); spend today $1.27 (GPU $0.81 incl. failed tries, voice $0.46) under the $3 cap

M5 verified 2026-12-13: every item above passed; owner approved voice (G5), test lines, dialogue and archive result.
