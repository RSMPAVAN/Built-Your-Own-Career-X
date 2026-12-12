---
name: qa
description: The Encounter pipeline stage 13 (qa): Check face similarity, lip-sync, duration, black frames and colour drift per shot. Use when the episode graph reaches the qa node.
---

# Stage 13: qa

**Purpose:** Check face similarity, lip-sync, duration, black frames and colour drift per shot.

**Agent:** `.claude/agents/qa-standards.md` (tool node)

**Inputs:** clips/, shots.json, reference set.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** shots.json statuses qa_pass / qa_fail; qa.passed / qa.failed events. Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Failed shots go back to shot-gen alone, ≤ 3 retries; then flagged for G8.

**Gate:** none (feeds G8). Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Repeated face drift: tighter single-person angle (§22). A schema failure returns as review.changes_requested; never skip a gate.
