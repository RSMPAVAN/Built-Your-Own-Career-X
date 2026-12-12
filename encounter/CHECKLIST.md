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
