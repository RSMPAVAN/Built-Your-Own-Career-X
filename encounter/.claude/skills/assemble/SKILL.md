---
name: assemble
description: The Encounter pipeline stage 14 (assemble): FFmpeg assembly from shots.json: J/L cuts, one LUT, grain, room tone, −14 LUFS, HyperFrames titles; no captions. Use when the episode graph reaches the assemble node.
---

# Stage 14: assemble

**Purpose:** FFmpeg assembly from shots.json: J/L cuts, one LUT, grain, room tone, −14 LUFS, HyperFrames titles; no captions.

**Agent:** `.claude/agents/editor.md` (tool node)

**Inputs:** approved clips, render/ overlays.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** out/episode_16x9.mp4 + 540p timecoded proxy (M3 stub: out/rough_cut.json). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Loudness and duration in range; reviewed by showrunner + qa-standards, then the Council.

**Gate:** G9 Rough cut. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Render fails: re-render the failing segment only. A schema failure returns as review.changes_requested; never skip a gate.
