# HANDOVER.md — The Encounter

Read at the start of every session; update at the end.

## Last session (2026-12-12): Phase 1 setup + M0
- A3 installs done (Homebrew, `.venv` Python 3.11 with every A3 package, pnpm, Lighthouse, Playwright Chromium).
- M0 scaffold: layout §3, 15 governance files, `enc` CLI (`doctor`, `auth set-password/new-secret`; later commands stubbed with their milestone), 36 tests green.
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
- Phase 1 items still open: `.claude/settings.json` allow/deny lists, `scripts/build_loop.sh`, Colab CLI.

## Waiting on the owner
- `gh auth login` (only red line in `enc doctor`; needed to push).
- `ELEVENLABS_API_KEY` in `.env` is the key's ID, not the key: paste the `sk_…` key (M5).
- Approve the 3 project MCP servers when Claude Code asks at the next session start.
- A6 asset files; Sheets web app (M2).
