---
name: release
description: The Encounter pipeline stage 16 (release): Final checklist and scheduling from the release tracker. Use when the episode graph reaches the release node.
---

# Stage 16: release

**Purpose:** Final checklist and scheduling from the release tracker.

**Agent:** `.claude/agents/release-manager.md` (tool node)

**Inputs:** out/, post_copy.md, gate decisions.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** episodes/<id>/release.json. Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Labels, Content ID-safe audio, sources in description all true; Council and owner agree.

**Gate:** Release. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Any item false: block and redo the stage that owns it. A schema failure returns as review.changes_requested; never skip a gate.
