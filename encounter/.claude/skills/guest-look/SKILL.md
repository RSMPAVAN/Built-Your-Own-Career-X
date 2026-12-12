---
name: guest-look
description: The Encounter pipeline stage 7 (guest-look): Gather 20-40 real guest images, score them, and make front / three-quarter / seated references. Use when the episode graph reaches the guest_look node.
---

# Stage 7: guest-look

**Purpose:** Gather 20-40 real guest images, score them, and make front / three-quarter / seated references.

**Agent:** `.claude/agents/art-director.md` (tool node)

**Inputs:** guest name, uploads, Wikimedia Commons, press pages.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** library/guests/<slug>/reference_set/ (M3 stub: episodes/<id>/guest/reference_set/manifest.json). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Face similarity vs source passes (Continuity Supervisor).

**Gate:** G4 Guest image. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Compositing job fails: Nano Banana Manual task (website Manual tasks page). A schema failure returns as review.changes_requested; never skip a gate.
