# Parallel build: ownership and coordination (owner decision 2026-12-12)

The owner asked for all code work to run in parallel instead of the serial phases in §13.
Four agents build at once, each in its own git worktree and branch; the lead merges.

## Ownership (only touch your own paths)

| Agent | Milestone | Owns |
|---|---|---|
| **frontend** | M1 | `web/app/**`, `tests/e2e/**` |
| **backend** | M2 | `web/api/**`, `navura_core/{sheets_log,cost_ledger,jobs,scheduler,gpu_bridge,elevenlabs,artifacts,security,backup,disk,episodes}*`, `navura_core/sheets_log/Code.gs`, `navura_core/cli_web.py`, `tests/backend/**` |
| **agents** | M3 | `navura_core/{graph_runtime,claude_queue,gates,manual_tasks,reviews,vertical}*`, `verticals/encounter/**`, `.claude/agents/**`, `navura_core/cli_graph.py`, `tests/graph/**` |
| **media** | M4–M8 code | `gpu_jobs/**`, `navura_core/media/**`, `navura_core/voice/**`, `tests/media/**` |

**Shared, lead only:** `navura_core/contract.py` (the API contract), `navura_core/db.py`,
`navura_core/events.py`, `navura_core/cli.py`, `pyproject.toml`, every governance file
(`*.md` in the project root), `ENCOUNTER_BUILD_SPEC.md`, `.claude/settings.json`, `.mcp.json`.

- New CLI commands: put them in your own `cli_*.py` as a `typer.Typer()` named `app`; the lead wires it into `cli.py`.
- New DB tables: `register_schema("<name>", sql)` in your own module (see `navura_core/db.py`).
- Need a contract change? Don't edit `contract.py`: write the exact change under "Contract requests" in your handoff file and work around it (a local subclass) until the lead merges it.

## Each agent writes `docs/handoff/<agent>.md`

- **Done:** what works, how to run it, test commands and results.
- **Needs from owner:** anything only the owner can give (keys, approvals, uploads, choices). Never ask the owner directly and never wait: write it here and continue with something else.
- **Contract requests**, **new dependencies** (name, exact version, why; only §6/§14.1/§14.8 tools or ask), **open issues**.

## Rules for every agent
- CLAUDE.md and CONSTRAINTS.md apply. No LLM API keys. No paid calls: ElevenLabs/RunPod code is built and tested with fakes; the real call is a later milestone with the owner.
- Tests first where there is logic; `pytest` (Python 3.11 venv) and, for the website, `pnpm test` + Playwright.
- Commit in small steps on your own branch with `feat(mX): …` messages and the Co-Authored-By line. Never push, never force, never touch another agent's paths.
- Python: `/Users/saimurali/navura/encounter/.venv/bin/python`; from your worktree run `PYTHONPATH=. <venv>/bin/pytest`.

## Status (lead)
- media (M4–M8 code): merged 2026-12-12 · backend (M2): merged · agents (M3): merged · contract v1.1 merged · frontend (M1): in progress · integration (API ↔ graph): in progress.
