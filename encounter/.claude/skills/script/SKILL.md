---
name: script
description: The Encounter pipeline stage 5 (script): Write the episode script to the blueprint in the episode's format (~150 wpm × duration). Use when the episode graph reaches the script node or a Claude task of that kind is pending.
---

# Stage 5: script

**Purpose:** Write the episode script to the blueprint in the episode's format (~150 wpm × duration).

**Agent:** `.claude/agents/head-writer.md` (Claude task)

**Inputs:** slices.json, factsheet.json, format, duration_min.

**Exact commands:**
```
enc claude next --claim   # or: enc claude worker --slot 1
# do the work, write result.json matching the output schema
enc claude done <task_id> result.json   # resumes the graph
```

**Outputs:** episodes/<id>/script.json (`Script`, lines per §7.3). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Every factual line has existing fact_ids; hook in first 15 s; variety fingerprint filled.

**Gate:** G3 Script (after the Council). Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Over length: cut rapid fire first, never the hard question. A schema failure returns as review.changes_requested; never skip a gate.
