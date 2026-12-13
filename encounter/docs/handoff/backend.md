# Backend (M2) handoff

> **Status 2026-12-13 (lead):** merged into ENCOUNTER_PODCAST. The branch note and the "Lead wiring
> needed" list below are historical: the CLI is wired (`enc web`, `events`, `gpu`, `clean`, `backup`,
> `manual`), the API drives GraphRuntime (integration handoff), `GpuItem` has `params`, the RunPod
> provider ships the gpu_jobs code with each job, and Manual tasks can be cancelled.

Branch `worktree-agent-a03f870ebc9a7c225`. **Note for the lead:** this worktree was branched from `main`
(d5324d2), not ENCOUNTER_PODCAST, and moving the branch was blocked. So every commit here adds only
backend-owned files (plus `navura_core/episodes.py`, see below). None of them contains a baseline file.
Cherry-pick the commits onto ENCOUNTER_PODCAST, or merge them (d5324d2 is an ancestor of 34102b7, so the
merge is clean). Tests were run against an overlay of 34102b7 plus these files.

## Done

| Area | Files |
|---|---|
| FastAPI app: every contract endpoint under `/api`, contract models as request/response models, ApiError on every 4xx/5xx, correlation IDs (`X-Correlation-ID` header, stored on events), `Idempotency-Key` replay on writes, built site served from `web/app/dist` with SPA fallback, docs at `/api/docs` | `web/api/app.py`, `errors.py`, `context.py` |
| Access (§14.5): pure-ASGI guard. Host must be 127.0.0.1/localhost on :8787 or :5173. Writes need Origin from that same set. | `navura_core/security.py` |
| SSE `/api/events/stream`: `event: event`, `id`, `data`; resumes from the `Last-Event-ID` header (or the `?last_event_id=` query); `: ping` every 15 s; polls SQLite, so events from other processes show up too | `web/api/sse.py` |
| Health: doctor checks (cached 5 min) plus DB, spend vs cap, disk, pods, ElevenLabs, Sheets backlog, slots, last errors | `web/api/health.py` |
| OpenAPI: `web/api/openapi.json` (committed; a test fails if it goes stale) | `web/api/export_openapi.py` |
| Gates, Claude tasks, Manual tasks, graph runner, transcriber: local SQLite implementations (`api_*` tables) of the §9 protocol behind plain interfaces, so M3 can swap them in | `web/api/services.py` |
| Episodes store (`episodes` table, `episodes/<id>/brief.json`, 26-entry stage bar, cost from the ledger) | `navura_core/episodes.py` |
| Jobs queue (§23.2): leases, attempts, idempotency_key, priority → deadline → release date → oldest episode, 1 GPU + 1 Claude job per episode | `navura_core/jobs.py` |
| Scheduler: one asyncio semaphore per pool from SLOTS_*, retry with backoff, restart-resume, GPU jobs over the cap deferred to the next IST day; `gpu_batch` handler wired to the bridge | `navura_core/scheduler.py` |
| Cost ledger: cost.gpu / cost.voice events, today/week/per-episode spend, IST days, cap from SPEND_CAP_USD_PER_DAY | `navura_core/cost_ledger.py` |
| GPU bridge: submit/poll/fetch with RunPod (runpod SDK + ssh/rsync) and Kaggle (CLI), GPU_PROVIDER_ORDER, one episode sticks to one provider, two failures → next provider, re-sends only missing items, always stops the pod, bills partial runs, stops at the cap mid-job, 10-min idle watchdog, stop-all | `navura_core/gpu_bridge/` |
| ElevenLabs wrapper (httpx): credits check, per-tier concurrency queue, 429/5xx backoff, cost.voice | `navura_core/elevenlabs_client.py` |
| Sheets mirror: outbox `data/sheets_outbox.jsonl` with a monotonic seq, 30 s batches only when rows wait, exponential backoff, rows dropped only after the script confirms them; plus `Code.gs` (secret check, LockService, seq dedupe, day tabs newest first, Daily summary, status colours, frozen header) | `navura_core/sheets_log/` |
| Disk guard (warn at 80 GB, red under 20 GB), `clean_episode` (needs a Release decision or `--force`), nightly backup (SQLite online backup, library/, approved out/, 14 days) | `navura_core/disk.py`, `backup.py` |
| launchd: `enc web` with KeepAlive (§17); nightly `enc backup` template | `web/api/launchd/media.navura.encounter.plist`, `navura_core/backup_launchd.plist` |
| CLI typer `app`: `web`, `events tail`, `gpu status`, `gpu stop-all`, `clean`, `backup`; JSON logs | `navura_core/cli_web.py` |

**Tests:** `tests/backend/`, 82 tests, all green. They cover every endpoint, origin/host rejection, path
traversal (encoded `..`, absolute paths, symlink escape), SSE resume/filter/ping, the cost cap, leases,
crash retry, restart-resume, pool limits, the §23.5 3-episode test (SLOTS_GPU=1: GPU jobs take turns, no
file clashes, a mid-job crash is retried), the Sheets outbox (offline then reconnect fills in order; forced
429/500 retries without loss; lost-reply dedupe), RunPod/Kaggle code paths against a fake SDK/CLI, the
ElevenLabs queue, backup and the CLI. Nothing calls the network.
Run: `PYTHONPATH=. .venv/bin/pytest tests/backend`. Live smoke test done: `python -m navura_core.cli_web web`
returned health 200, 403 for a bad Host, 403 for a write without Origin, and a working SSE stream.

## Lead wiring needed
- `cli.py`: replace the `web`, `events tail`, `gpu status`, `gpu stop-all` stubs with `navura_core.cli_web`, and add `clean` and `backup` (for example `app.registered_commands += cli_web.app.registered_commands` and the same for its `events` and `gpu` sub-apps).
- `pyproject.toml`: add `web*` to `packages.find.include` (cli_web adds PROJECT_ROOT to sys.path as a stopgap).
- `doctor.check_sheets`: it can now call `SheetsWriter.from_env(read_env())` and send a test row (backend can write this if asked).
- Ownership: `navura_core/episodes.py` is not in the README glob, but the task brief gave me the episodes store. Please add it to the table.
- M3 plugs in by building `web.api.services.Services(gates=…, claude_tasks=…, manual_tasks=…, graph=…, transcriber=…)` with the same method names as the Local* classes and calling `create_app(services=…)`. Scheduler job kinds are registered with `core.scheduler.register(kind, handler)`.

## Contract requests
1. Add `GET /api/events/{id} -> Event` to the endpoint list. It is implemented already, and the Sheets `Event ID` cell links to it (§15.1).
2. `EventLog.list(since=…)` compares ULID text, but python-ulid ULIDs made in the same millisecond don't sort in emit order, so `since` can skip events. The SSE stream works around this with the rowid. Suggest ordering `list()` by rowid and resolving `since` to a rowid (or using monotonic ULIDs) in `events.py`.

## Needs from owner
- Sheets: create the workbook, paste `navura_core/sheets_log/Code.gs`, set Script Properties `LOG_SECRET` (and optionally `SITE_URL`), deploy as a web app, then put `SHEETS_LOG_URL` / `SHEETS_LOG_SECRET` in `.env`.
- RunPod (M6): pin a job image by digest in `.env` as `RUNPOD_IMAGE`; until then the code falls back to a tag.
- Kaggle: `KAGGLE_USERNAME` in `.env`, or `username` in `~/.kaggle/kaggle.json`; datasets `<user>/encounter-weights` and `<user>/encounter-gpu-job`.
- launchd: run the install lines at the top of each plist once.
- Optional: set `ELEVENLABS_CONCURRENCY` / `ELEVENLABS_USD_PER_CHAR` if the plan isn't Starter.

## New dependencies
None (only fastapi, uvicorn, sse-starlette, httpx, pydantic, python-ulid, python-multipart, typer, runpod, kaggle, faster-whisper; all already installed).

## Open issues
- The RunPod/Kaggle flows have never touched the real services. The first real run is M6 with the owner (watch SSH readiness and the rsync paths). Kaggle `datasets version` assumes the job dataset exists; it falls back to `create` when the CLI says not found.
- The ElevenLabs wrapper uses REST via httpx rather than the `elevenlabs` SDK, so it can be tested with MockTransport.
- `/health` runs the doctor's network checks (ElevenLabs, RunPod) at most once every 5 min when keys exist; set `Settings.doctor_offline=True` to skip them.
- The SSE stream polls SQLite every 0.25 s per client. That is fine for one owner; switch to an in-process notify if it ever matters.
- `Code.gs` is untested against real Apps Script; `testRow()` in the editor checks it.
- `/api/transcribe` loads the faster-whisper "small" model on first use (it downloads from Hugging Face once).
