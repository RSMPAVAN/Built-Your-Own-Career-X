---
name: shot-plan
description: The Encounter pipeline stage 10 (shot-plan): Plan shots from the script and audio timings. Use when the episode graph reaches the shot_plan node or a Claude task of that kind is pending.
---

# Stage 10: shot-plan

**Purpose:** Plan shots from the script and audio timings.

**Agent:** `.claude/agents/producer.md` (Claude task)

**Inputs:** script.json, audio/timings.json.

**Exact commands:**
```
enc claude next --claim   # or: enc claude worker --slot 1
# do the work, write result.json matching the output schema
enc claude done <task_id> result.json   # resumes the graph
```

**Outputs:** episodes/<id>/shots.json (`ShotList`, §7.4). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Talking ≤ 10 s (validator), cuts every 4-8 s, ~18% B-roll, J/L cuts.

**Gate:** G7 Shot list. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Line too long for one shot: split it and cover with a reaction. A schema failure returns as review.changes_requested; never skip a gate.
