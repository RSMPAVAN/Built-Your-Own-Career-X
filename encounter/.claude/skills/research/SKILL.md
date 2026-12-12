---
name: research
description: The Encounter pipeline stage 3 (research): Build the fact sheet: every fact has a source URL; context fence applied. Use when the episode graph reaches the research node or a Claude task of that kind is pending.
---

# Stage 3: research

**Purpose:** Build the fact sheet: every fact has a source URL; context fence applied.

**Agent:** `.claude/agents/researcher.md` (Claude task)

**Inputs:** brief.json, note_from_user.

**Exact commands:**
```
enc claude next --claim   # or: enc claude worker --slot 1
# do the work, write result.json matching the output schema
enc claude done <task_id> result.json   # resumes the graph
```

**Outputs:** episodes/<id>/factsheet.json (`Factsheet`). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** ≥ 15 facts, unique ids, all URLs open (Fact-Checker review passes).

**Gate:** none (review by fact-checker). Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Source blocked: use another (Wikidata, archive.org); never invent a URL. A schema failure returns as review.changes_requested; never skip a gate.
