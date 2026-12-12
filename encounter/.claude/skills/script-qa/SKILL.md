---
name: script-qa
description: The Encounter pipeline stage 6 (script-qa): Run the automated checks (fact trace, must_include/avoid, hook, sensitive topics, variety vs last 5) and fix the script. Use when the episode graph reaches the script_qa node or a Claude task of that kind is pending.
---

# Stage 6: script-qa

**Purpose:** Run the automated checks (fact trace, must_include/avoid, hook, sensitive topics, variety vs last 5) and fix the script.

**Agent:** `.claude/agents/head-writer.md` (Claude task)

**Inputs:** script.json, findings from verticals/encounter/checks.py.

**Exact commands:**
```
enc claude next --claim   # or: enc claude worker --slot 1
# do the work, write result.json matching the output schema
enc claude done <task_id> result.json   # resumes the graph
```

**Outputs:** Fixed script.json + script_qa.json (`ScriptQAReport`). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** No findings left, or each remaining one explained for the gate.

**Gate:** feeds G3 Script. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Unfixable finding (e.g. sensitive brand sector): keep it in the report; QA & Standards and the Council see it. A schema failure returns as review.changes_requested; never skip a gate.
