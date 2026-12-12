---
name: resolve-guest
description: The Encounter pipeline stage 2 (resolve-guest): Classify the guest as human, object_brand or topic and write the embodiment plan. Use when the episode graph reaches the resolve_guest node.
---

# Stage 2: resolve-guest

**Purpose:** Classify the guest as human, object_brand or topic and write the embodiment plan.

**Agent:** `.claude/agents/researcher.md` (tool node)

**Inputs:** brief.json.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** episodes/<id>/guest_plan.json (`GuestPlan`). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** guest_type is one of the three; embodiment matches it.

**Gate:** part of G1 Brief. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Unsure: pick human, note the doubt; the owner corrects at G1 (redo). A schema failure returns as review.changes_requested; never skip a gate.
