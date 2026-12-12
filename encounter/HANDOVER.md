# HANDOVER.md — The Encounter

Read at the start of every session; update at the end.

## Last session (2026-12-12): Phase 1 setup + M0
- A3 installs done (Homebrew, `.venv` Python 3.11 with every A3 package, pnpm, Lighthouse, Playwright Chromium).
- M0 scaffold: layout §3, 15 governance files, `enc` CLI (`doctor`; later commands stubbed with their milestone), 36 tests green.
- A4 installed at project scope, each pinned (DEPENDENCIES.md, `skills-lock.json`, `.mcp.json`) and in its own commit (DIFFS.md):
  superpowers plugin; 43 skills from 14 packs; HyperFrames CLI + `render/`; MCPs context7, playwright, shadcn; 20 agent templates in `verticals/encounter/agents/templates/` (moved to `.claude/agents/` in M3).
- Telemetry off: `DO_NOT_TRACK`, `IMPECCABLE_NO_TELEMETRY`, `HYPERFRAMES_NO_TELEMETRY` in `.claude/settings.json`.

## Notes for M1–M3
- Packs were installed selectively (one job per §6.1/§19.3); left-out skills are listed in DECISIONS.md. Add more with `npx skills add <repo>@<sha> --skill <name> -a claude-code --copy -y`.
- `taste` (design-taste-frontend) targets marketing sites; §20.1 wins (app UI, no hero sections).
- llm-council runs 5 advisors by default; M3 adapts it to §19.2 (3 advisors + CEO chairman).
- Agent Reach: skill only; its CLI (stealth browser, copies Chrome logins) needs owner approval before install.
- last30days: no browser cookies or ScrapeCreators sign-up without the owner (C1).
- Do not use skill-creator's `improve_description.py` (needs ANTHROPIC_API_KEY; CLAUDE.md forbids LLM keys).
- Phase 1 also done: `.claude/settings.json` allow/ask/deny, `scripts/build_loop.sh <phase>`.

## Waiting on the owner
- Approve the 3 project MCP servers when Claude Code asks at the next session start.
- Nithya voice files (`nithya_voice_ref.mp4`, `nithya_voice_ref_trim.wav`) → `assets/locked/voice/` before M5; Sheets web app (M2).
- `.env` / `.env.example`: remove `COLAB_*` and `ENC_*` lines, `GPU_PROVIDER_ORDER=runpod,kaggle`.

## GPU providers (2026-12-12)
- Google Colab removed (owner). GPU order: RunPod first, Kaggle free fallback. Possible third provider: Modal free Starter plan; owner to decide.
- Work branch renamed to `ENCOUNTER_PODCAST` (owner) and pushed; the old remote branch is left as it was.

## Next: Phase 2 / M1
Plan: `docs/plans/m1-frontend.md` (brand tokens sampled from the logo). Start at step 1 (scaffold `web/app`).
- No website login (owner, 2026-12-12): no password, sessions or `enc auth`; localhost only + same-origin check (§14.5).

## Parallel build (2026-12-12)
- Merged on ENCOUNTER_PODCAST: M2 backend, M3 graph + 25 agents + 16 stage skills, M4–M8 media/GPU-job code; one `enc` CLI; 251 tests pass.
- Running: frontend (M1, `web/app`), integration (backend ↔ LangGraph, end-to-end test, live `enc web` check).
- Owner needs collected from `docs/handoff/{media,backend,agents}.md`.

## All code merged (2026-12-12)
- M1 website, M2 backend, M3 graph, integration and M4–M8 media code are on ENCOUNTER_PODCAST. 264 Python + 75 website tests pass; `enc web` serves the built site on 127.0.0.1:8787.
- Run it: `cd web/app && pnpm build` then `enc web`, or `pnpm dev` for the mock site. Screenshots: `tests/e2e/screenshots/`.
- Owner: Sheets off, no launchd, M5 downloads approved. Next owner step: gate G-UI (approve the look).
- Open: `enc claude done` and the server both resume the graph: complete tasks via the API while `enc web` runs. Heavy stage work should use `wait_job` jobs. Face model for QA not chosen yet (owner asked about using the anchor refs).
