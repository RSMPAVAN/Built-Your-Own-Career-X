---
name: slices
description: The Encounter pipeline stage 4 (slices): Score 10 candidate slices 1-5 on surprise, emotion, conflict, occasion fit and visual potential; choose the top 5. Use when the episode graph reaches the slices node or a Claude task of that kind is pending.
---

# Stage 4: slices

**Purpose:** Score 10 candidate slices 1-5 on surprise, emotion, conflict, occasion fit and visual potential; choose the top 5.

**Agent:** `.claude/agents/head-writer.md` (Claude task)

**Inputs:** factsheet.json, brief.json.

**Exact commands:**
```
enc claude next --claim   # or: enc claude worker --slot 1
# do the work, write result.json matching the output schema
enc claude done <task_id> result.json   # resumes the graph
```

**Outputs:** episodes/<id>/slices.json (`Slices`). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** 10 candidates, 5 chosen ids that exist; reviewed by showrunner + trend-scout.

**Gate:** G2 Slices. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Too few strong slices: say so in a slice summary; research can be redone from G2. A schema failure returns as review.changes_requested; never skip a gate.
