# Handoff: agents (M3)

Branch `worktree-agent-acf56cdbc3104afbe`. The worktree started on `main`, so it was fast-forwarded to `ENCOUNTER_PODCAST` (34102b7) before any work. Everything below sits on top of that.

## Done

| Piece | Where |
|---|---|
| §7 schemas (factsheet, slices, script lines with fact_ids, shots with the ≤ 10 s talking validator, gate files, continuity bible, agent outputs, `EpisodeState` holding paths only) | `verticals/encounter/schemas.py` (gate file models live in `navura_core/gates.py` and are re-exported) |
| Graph runtime: one thread per episode (`thread_id = episode_id`), SqliteSaver in the same SQLite file, `run / resume / status / pending`, plus the node helpers `ask_claude`, `wait_manual`, `run_gate` | `navura_core/graph_runtime.py` |
| Encounter graph: 16 stub stage nodes (15 §8 stages + release) inside `EventLog.step`, writing placeholder artifacts to `episodes/<id>/` with `data.handoff` events; a reviewer node after each author node (§19.2); the Council before G3, G9 and Release; 11 gate nodes using `interrupt()`; QA sends failed shots back to shot_gen (≤ 3 retries per shot); a gate "redo" goes back to its stage with the note | `verticals/encounter/graph.py`, `company.py` (roles, review table, Council) |
| §18.2 / §21.3 Script QA checks: fact trace, must_include/avoid, hook in the first 15 s, sensitive-topic words, variety check against the last 5 episodes | `verticals/encounter/checks.py` |
| `register_vertical(name, graph_builder, intake_schema, gates)` | `navura_core/vertical.py` |
| Claude task queue: `claude_tasks` table, create (idempotent key) / claim / complete / reject, events `claude.task_*`, max 1 claimed task per episode | `navura_core/claude_queue.py` |
| §9 gates: options file, claude.json required before the owner is asked, blind pick, reveal, why (creates a `gate_reply` task, ≤ 2 rounds, user wins ties), quick accept only for G1/G2/G6/G7, decision.json + one line in `episodes/<id>/gates/gate_log.md` + the DECISIONS path passed in; `gates` table; returns `contract.Gate` | `navura_core/gates.py` |
| Manual tasks: request / upload / approve, events `manual.*`; an upload resumes the graph | `navura_core/manual_tasks.py` |
| Reviews: `review.requested/passed/changes_requested`; a schema failure becomes changes_requested (reviewer "schema") and the task is asked again; self-review raises | `navura_core/reviews.py` |
| CLI (`typer` app `app`): `claude next [--claim]`, `claude done <id> <result.json>`, `claude worker --slot N [--once]`, `gate <episode_id> <gate_id>`, `graph run <episode_id>` | `navura_core/cli_graph.py` |
| 25 agent files (§19.1, §20.3 sections, ≤ 60 lines each, tools limited per role). The Council is described in `ceo.md` and `showrunner.md` (3 advisors + CEO chairman, adapted from `llm-council` without editing it) | `.claude/agents/*.md` |
| Stage skills for the 15 §8 stages + release (purpose, inputs, exact commands, outputs, acceptance check, gate, fallbacks) | `.claude/skills/<stage>/SKILL.md` (hyphenated: `script-qa`, `shot-plan`, …) |
| Stub driver: simulated Claude and simulated owner, for the dry run and demos | `verticals/encounter/stub_claude.py`, `simulate.py` |

**Tests:** `PYTHONPATH=. .venv/bin/pytest tests/graph` gives 93 passed; the full suite gives 133 passed (3.3 s). They cover:
- the gate protocol (refuses without claude.json, blind reveal, at most 2 why rounds, quick-accept rules, redo, new attempt);
- the queue lifecycle, manual tasks and reviews;
- the M3 dry run: every stage, reviewer and gate fires once, in order; Claude's pick is completed before `gate.opened`; one DECISIONS line per gate;
- two episodes side by side, with both G1 gates in the open inbox together and the timeline filtered per episode;
- QA retries and give-up, gate redo, the review changes loop, an invalid Claude output asked again, a why round while the graph waits;
- a crash in a subprocess (`os._exit` inside `frames`), then a new process on the same checkpoint DB resumes at `frames` and nothing earlier runs again; a restart while waiting on Claude;
- the CLI, and the agent and skill files.

## For the lead (wiring)
- **cli.py:** replace the `claude`, `graph` and `gate` stubs with `navura_core.cli_graph.app` (its sub-apps `claude_app` and `graph_app`, and its `gate` command). The CLI reads `ENC_DB_PATH`, `ENC_ROOT` and `ENC_DECISIONS_PATH`. By default it appends to the real `DECISIONS.md`.
- **Backend (M2):** use one `GraphRuntime` per process and route through it, never through the stores directly, so the graph resumes:
  - `POST /claude-tasks/{id}/complete` → `rt.complete_claude_task`
  - `/gates/.../pick|why|decide` → `rt.pick_gate` / `why_gate` / `decide_gate`
  - `POST /manual-tasks/{id}/upload` → `rt.upload_manual`
  - `POST /episodes` → `rt.create_episode` (it emits `episode.created`, so the backend must not emit it again) and then `rt.run`
  - `POST /episodes/{id}/run` → `rt.run`
  - `GET /gates?status=open` → `rt.gates.list("open")`
- **Pass `decisions_path=PROJECT_ROOT/"DECISIONS.md"` when the backend builds `GraphRuntime`.** The default is `None`, so no line is written; this keeps tests from touching the real file.
- Stage bar and `waiting_on`: use `rt.status(eid)`, which gives `stage`, `next`, `waiting_on` and the `interrupt` payload.
- Sheets: the dry-run events reach the Sheets mirror through `EventLog.subscribe`, which is the backend's part.

## Needs from owner
- Nothing blocking. The real Council, gate picks and reviews start when real episodes run (M9).

## Contract requests
1. `ClaudeTask`: add `agent: str | None = None`. It is stored in `claude_tasks.agent` now and read with `ClaudeQueue.agent(id)`.
2. `Gate`: add `attempt: int = 1`. A gate reopens after a redo; it is read with `GateStore.attempt()` now.
3. `GateDecide.final`: document that `"redo"` is allowed and needs a `note`.
4. `ClaudeTask.kind` comment: also lists `gate_pick`, `review` and `council`. These are already used and already match the comment.

## New dependencies
- None. Uses the installed `langgraph` 1.3.3 and `langgraph-checkpoint-sqlite` 3.2.0 (§14.8).

## Open issues
- `.claude/skills/<stage>/` is not in my ownership row, but the M3 task asked for it. None of these names collide with installed skills, and `skills-lock.json` was not touched (these skills are project-authored, not installed).
- Gate options are stubs (A/B, plus C at G3) until stage modules write real `gates/<gate>.options.json` files (M4+).
- Gate file names use the gate id (`g3_script.claude.json`), not the stage name. The §9 example line uses the short names (`G3`), which the DECISIONS line follows.
- `studio` review (Continuity Supervisor on `continuity.json`) is not in the §19.2 table. It was added because every author node needs a reviewer. Suggest adding a §19.2 row.
- `guest_look` writes into `episodes/<id>/guest/` rather than `library/guests/` (shared library writes need the file lock from §23.2, M4+).
- Two processes resuming the same thread at once (for example the CLI and the backend) are not locked. Run one graph-driving process, or route the CLI through the API once M2 lands.
- `script_qa` and the gate nodes run Claude tasks that the real Claude must answer to the schemas in `schemas.py`; the stub answers in `stub_claude.py` are the reference examples.
