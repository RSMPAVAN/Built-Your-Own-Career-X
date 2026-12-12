---
name: studio-adapter
description: The Encounter pipeline stage 9 (studio-adapter): Pick Nithya's outfit, lighting mood, props and lower-third colour; write the continuity bible. Use when the episode graph reaches the studio_adapter node.
---

# Stage 9: studio-adapter

**Purpose:** Pick Nithya's outfit, lighting mood, props and lower-third colour; write the continuity bible.

**Agent:** `.claude/agents/art-director.md` (tool node)

**Inputs:** brief.json, guest_plan.json, library/wardrobe/.

**Exact commands:**
```
enc graph run <episode_id>
Manual task upload on the website resumes the graph
```

**Outputs:** continuity.json (`ContinuityBible`), studio.json. Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Outfit fits era and occasion; continuity bible complete.

**Gate:** G6 Mood, props & outfit. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** No outfit fits: Nano Banana Manual task with prompt + reference images. A schema failure returns as review.changes_requested; never skip a gate.
