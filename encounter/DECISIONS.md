# DECISIONS.md — The Encounter

Append-only gate and decision log. Gate lines follow spec §9:
`<date> <episode_id> <stage> user=<x> claude=<y> final=<z> agreed=<bool> reason="…"`

Non-gate decisions (dependencies, architecture) use `<date> DECISION <topic> reason="…"`.

2026-12-12 DECISION scaffold reason="M0 scaffold built before Part A4 plugins (owner choice) so every plugin gets a pin in DEPENDENCIES.md and its own commit"
2026-12-12 DECISION skills-scope reason="Owner chose the full §A4 list; the 7 packs not in §6.1 Adopt are adopted in §19.3 (Trend Scout, Humanizer, Council, Sales, Social)"
