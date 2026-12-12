# ARCHITECTURE.md — The Encounter

Owner: Tech Lead agent. Source of truth: spec §14, §16, §23.

- **navura_core/** — shared by every vertical: events, gates, Claude task queue, graph runtime (LangGraph), GPU bridge, cost ledger, Sheets log, media/, voice/, `enc` CLI.
- **verticals/encounter/** — this show: schemas, stages, graph, agent config, templates. Registers with `register_vertical(...)`.
- **web/api** (FastAPI on 127.0.0.1:8787, SSE; no login: localhost only + same-origin check, §14.5) + **web/app** (React + TS + Vite + shadcn/ui).
- **State:** SQLite `data/encounter.db` (events, episodes, gates, claude_tasks, jobs, LangGraph checkpoints). Google Sheets is a read-only mirror.
- **GPU:** RunPod → Kaggle (no Colab, owner decision 2026-12-12) via one `submit/poll/fetch` interface (`GPU_PROVIDER_ORDER`).

Diagram: added with Archify (§19.3) once the graph exists (M3).
