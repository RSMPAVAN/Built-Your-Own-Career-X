# CHECKLIST.md — The Encounter

Tick only after the check is run and passes. Never skip a check.

## M0 — Scaffold + setup check
- [ ] Layout §3 with `navura_core/` + `verticals/encounter/` split (§16)
- [ ] 15 governance files present (`tests/test_scaffold.py`)
- [ ] `CLAUDE.md` matches §4
- [ ] `.gitignore` covers `.env`, `.venv`, `episodes/*/clips`, `*.wav`, `node_modules`
- [ ] Part A4 plugins/skills/MCPs installed at project scope and pinned in DEPENDENCIES.md
- [ ] `enc --help` runs
- [ ] `enc doctor` runs
- [ ] `pytest` green
