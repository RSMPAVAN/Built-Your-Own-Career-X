---
name: voices
description: The Encounter pipeline stage 8 (voices): Nithya's locked voice; guest via Voice Design or the archive chain (generate clean, then Seed-VC convert). Use when the episode graph reaches the voices node.
---

# Stage 8: voices

**Purpose:** Nithya's locked voice; guest via Voice Design or the archive chain (generate clean, then Seed-VC convert).

**Agent:** `.claude/agents/voice-director.md` (tool node)

**Inputs:** script.json, guest_voice_notes, archive audio.

**Exact commands:**
```
enc graph run <episode_id>
```

**Outputs:** guest/voice/, audio/dialogue.wav, audio/timings.json. Schemas in `verticals/encounter/schemas.py`.

**Acceptance check:** Every line voiced; timings cover the script; cost.voice events logged.

**Gate:** G5 Guest voice. Gate protocol §9: Claude's pick goes to gates/<gate>.claude.json before the owner is asked; owner runs `enc gate <episode_id> <gate_id>` or the website.

**Failure fallbacks:** Archive voice still sounds old: Voice Design voice, tagged in DECISIONS.md (§22). A schema failure returns as review.changes_requested; never skip a gate.
