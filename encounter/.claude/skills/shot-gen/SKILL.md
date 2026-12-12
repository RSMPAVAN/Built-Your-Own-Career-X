---
name: shot-gen
description: The Encounter pipeline stage 12 (shot-gen): Generate talking shots on RunPod (InfiniteTalk 720p, Kaggle 480p fallback), upscale to 1080p; B-roll and inserts. Use when the episode graph reaches the shot_gen node.
---

# Stage 12: shot-gen

**Purpose:** Generate talking shots on RunPod (InfiniteTalk 720p, Kaggle 480p fallback), upscale to 1080p; B-roll and inserts.

**Agent:** `.claude/agents/producer.md` (tool node)

**Inputs:** frames/, per-line audio, shots.json.

**Exact commands:**
```
enc graph run <episode_id>
enc gpu status
enc gpu stop-all
```

**Outputs:** clips/ + clips/manifest.json; shot status generated. Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Every pending shot generated; pods stopped; cost.gpu logged.

**Gate:** G8 Shot picks. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Spend cap reached: queue for tomorrow or switch to Kaggle (§22). A schema failure returns as review.changes_requested; never skip a gate.
