---
name: package
description: The Encounter pipeline stage 15 (package): Make 6-10 shorts, 3 thumbnails and post copy with the per-platform AI-label checklist. Use when the episode graph reaches the package node.
---

# Stage 15: package

**Purpose:** Make 6-10 shorts, 3 thumbnails and post copy with the per-platform AI-label checklist.

**Agent:** `.claude/agents/social-media-manager.md` (tool node)

**Inputs:** final cut, per-speaker clips, script.json.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** out/shorts/, out/thumbs/, out/post_copy.md, out/package.json. Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Shorts from per-speaker clips (9:16 sharp); checklist present; humanizer review passes.

**Gate:** G10 Shorts & thumbs. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Weak short: replace from the next-best slice moment. A schema failure returns as review.changes_requested; never skip a gate.
