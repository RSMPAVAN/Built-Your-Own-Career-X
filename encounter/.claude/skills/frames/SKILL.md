---
name: frames
description: The Encounter pipeline stage 11 (frames): Composite the guest into each guest-angle plate; anchor frames from the locked plates. Use when the episode graph reaches the frames node.
---

# Stage 11: frames

**Purpose:** Composite the guest into each guest-angle plate; anchor frames from the locked plates.

**Agent:** `.claude/agents/art-director.md` (tool node)

**Inputs:** angle plates, guest references, shots.json.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** frames/*.png (M3 stub: frames/manifest.json). Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** One first frame per shot; light and colour match the plate.

**Gate:** part of G8 Shot picks. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** RunPod composite fails: rembg + colour match on the Mac, or a Nano Banana Manual task. A schema failure returns as review.changes_requested; never skip a gate.
