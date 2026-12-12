---
name: intake
description: The Encounter pipeline stage 1 (intake): Turn the web form or a spoken brief into a validated brief.json; empty fields get defaults tagged source=auto (C8). Use when the episode graph reaches the intake node.
---

# Stage 1: intake

**Purpose:** Turn the web form or a spoken brief into a validated brief.json; empty fields get defaults tagged source=auto (C8).

**Agent:** `.claude/agents/showrunner.md` (tool node)

**Inputs:** Web form fields or a transcript (faster-whisper).

**Exact commands:**
```
POST /api/episodes (website) or `GraphRuntime.create_episode(id, brief)`
enc graph run <episode_id>
```

**Outputs:** episodes/<id>/brief.json (`Brief`, navura_core/contract.py). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** brief.json validates; guest_name set; every auto field shows on the review screen.

**Gate:** G1 Brief. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Transcript unclear: leave the field empty (auto) and flag it in the note. A schema failure returns as review.changes_requested; never skip a gate.
