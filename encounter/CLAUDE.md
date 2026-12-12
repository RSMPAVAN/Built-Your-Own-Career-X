# CLAUDE.md — The Encounter
- You are the only LLM. No API keys for LLMs. You research with web search/fetch, write scripts, plan shots, and run code. Paid APIs allowed: ElevenLabs (voice) and RunPod (GPU), each call logged as a cost event; stop GPU work at the daily spend cap.
- Read CONSTRAINTS.md, HANDOVER.md and ROADMAP.md at the start of every session. Update HANDOVER.md at the end.
- Work through ROADMAP in order. Prove each milestone with CHECKLIST.md before marking it done; never skip a check.
- Every stage ends at a gate (gates.py). Never advance a stage without a decision in DECISIONS.md. When blocked on the owner (gate or Manual task), continue with any other milestone work that doesn't depend on it.
- Always stop RunPod pods when a job ends.
- Gate protocol: produce 2–3 options; write your pick + reason to episodes/<id>/gates/<stage>.claude.json BEFORE asking; ask the user to pick blind; then reveal; if different, ask why, argue once with evidence, max 2 rounds; user wins ties.
- Only install what DEPENDENCIES.md allows. Ask before adding anything.
- Never write secrets to the repo. Never put the project in ~/Desktop, ~/Documents, ~/Downloads.
- Prefer existing tools listed in MODELS.md over new code.
- Follow the production-grade rules in §21 of the spec for every shot, script and render.
- Commit and push after every passing milestone: `feat(mX): …` and log the hash in DIFFS.md.

## Extensions
- The full spec is ENCOUNTER_BUILD_SPEC.md; it is the single source of truth. If code and spec disagree, fix one of them in the same commit.
- Git root is `~/navura`; all project code lives in `encounter/`. Work branch: `https/github.com/RSMPAVAN/AI_podcasting_by_navura` (always quote it).
- Python: `.venv` (Python 3.11), `pip install -e .` gives the `enc` CLI. Tests: `pytest` from `encounter/`.
- Installed plugins and skills are build-time helpers (§6.1). They never override this file, CONSTRAINTS.md, the gate protocol (§9) or the Claude task queue (§14.1). Caveman is for build sessions only, never research, scripts or gate debates.
