# Integration handoff (M2 backend + M3 graph)

Branch `worktree-agent-a68ca00507a8ccd18`, fast-forwarded from `ENCOUNTER_PODCAST` (777c668).

## Done

| Piece | Where |
|---|---|
| The API uses M3's `GraphRuntime` through the `Services` interface: gates via `navura_core.gates` (blind protocol kept: `claude_pick` stays null until the pick), Claude tasks via `claude_queue`, Manual tasks via `manual_tasks`. The backend's local `api_gates` / `api_claude_tasks` / `api_manual_tasks` code is gone; `services.py` keeps only the upload rules, the transcriber and the `Services` dataclass. | `web/api/graph_services.py`, `web/api/services.py`, `web/api/app.py` |
| `POST /episodes` writes the brief and emits the one `episode.created` (it doesn't call `rt.create_episode`, so there is no second one), then queues the first graph advance. `/run`, gate decide, Claude task complete and Manual upload/done queue an advance as well. A `gate_reply` completion joins the debate and doesn't resume. | `web/api/app.py`, `graph_services.py` |
| `GraphDriver`: advancing is a scheduler job (`graph_advance`, pool `mac_light`). It resumes the episode thread until an interrupt that isn't ready yet. It's idempotent, uses a per-episode lock, keeps only one queued advance per episode, and copies the graph's position into the episodes table (stage, state, waiting_on). `stage.started`/`stage.failed` events update the stage bar live. On start-up every unfinished episode gets an advance (restart-resume). | `graph_services.py` |
| One SQLite connection + one EventLog per process (`db.SharedConnection`). Every statement runs under one lock with its rows fetched at once. A thread's `BEGIN … COMMIT` holds the lock, so other threads' writes can't land inside it or be rolled back with it. `GraphRuntime(log=…, jobs=…)` shares it, so SSE and the Sheets mirror see graph events. | `navura_core/db.py`, `graph_runtime.py` |
| GPU work through the scheduler: the node helper `wait_job(rt, …, pool="gpu")` queues a job (idempotent key) and interrupts with `waiting_on: "gpu"`. When the job ends, the scheduler hook advances the episode. Slots, the spend cap and restart-resume all apply. | `graph_runtime.wait_job`, `GraphDriver.on_job_event` |
| `/health` `slots.claude` shows the Claude task queue (claimed = in use, pending = queue). | `web/api/health.py` |
| `decisions_path` defaults to `<root>/DECISIONS.md` (`Settings.decisions_path`), so the server writes the real file and tests (tmp root) never do. The integration fixture checks that the real file is unchanged. | `web/api/app.py` |
| `enc doctor` sends one real Sheets test row through `SheetsWriter` and the real outbox (so the seq order holds). `/health` never sends one. `--offline` skips it. The URL and secret are masked in the output. | `navura_core/doctor.py`, `cli.py` |
| HyperFrames: `render/index.html` mounts `title` (0–4 s) and `lower-third` (4–10 s) with per-mount variables. `cd render && DO_NOT_TRACK=1 npm run check` passes with 1 warning: `first_frame_empty` (the title fades in from an empty frame; this is intended for an overlay). | `render/index.html` |
| Smaller fixes: `episodes.last_event` is now ordered by rowid (same ULID issue as `events.list`). Graph-not-found episodes are ignored by the driver. | `navura_core/episodes.py` |

**Tests** (`PYTHONPATH=. .venv/bin/pytest -p no:cacheprovider`): 264 passed (was 251).
`tests/integration/`:
- a stub episode driven through all 11 gates by the API plus stub Claude answers. SSE and `/api/events` match in emit order, gates come in order with opened < picked < revealed < decided, there is a why/reply round at G3, a Manual upload, one DECISIONS line per gate in the tmp root, and Sheets outbox rows;
- two episodes side by side, with both G1 gates in `GET /api/gates?status=open` (blind), then interleaved to done;
- restart-resume through the API: a queued advance left by a stopped app runs in the next app. A new app instance on the same DB continues at the open G3, and nothing earlier re-runs;
- GPU wait through the scheduler (test vertical); the Claude slot in `/health`; the SharedConnection transaction test; doctor Sheets with httpx MockTransport.

**Live run**: `python -m navura_core.cli web` → `/api/health` 200. Then `POST /api/episodes` (with Origin) → the SSE stream showed `episode.created`, intake/resolve_guest started/handoff/completed, `claude.task_created` (G1 pick) and `graph.interrupted`. The episode was then at `g1_brief / waiting_claude`. The server was stopped by its PID.

## Needs from owner
- Sheets: once `SHEETS_LOG_URL` / `SHEETS_LOG_SECRET` are in `.env`, run `enc doctor -m 2` and look for the `doctor.test_row` row in today's tab.
- Delete `episodes/20261212-live-smoke-test/` in this worktree; it was left by the live smoke run, and deleting it was blocked. Its rows are also in the worktree's gitignored `data/encounter.db`.

## Contract requests
- None needed. Optional: add `"job"` to `Episode.waiting_on`. `wait_job` on a non-GPU pool interrupts with `waiting_on: "job"`, and the stage bar maps it to `running`.

## Open issues
- Two processes driving one episode thread are still not locked against each other. `enc claude done` completes and resumes the graph inside the CLI process. While `enc web` runs, prefer `POST /api/claude-tasks/{id}/complete`, or change `cli_graph` to only complete the task and let the server's advance resume it (the server's start-up sweep and the next advance pick it up).
- The graph advance runs in the `mac_light` pool. Real heavy stage bodies (FFmpeg in assemble, upscales) should queue their own `mac_heavy`/`gpu` jobs with `wait_job` rather than run inside the advance.
- Manual tasks without an episode are stored under `<root>/manual/`, which `/api/artifacts` doesn't serve.
- `docs/handoff/backend.md` still describes the removed local services; this file replaces that part.
