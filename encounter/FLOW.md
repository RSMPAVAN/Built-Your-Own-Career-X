# FLOW.md — The Encounter

Episode flow (spec §14.2):

```
intake → resolve_guest → [G1 brief] → research* → slices* → [G2 slices] → script* → script_qa* → [G3 script]
→ guest_look → [G4 guest image] → voices → [G5 guest voice] → studio_adapter → [G6 mood & props]
→ shot_plan* → [G7 shot list] → frames → shot_gen → qa ⟲ (≤3) → [G8 shot picks]
→ assemble → [G9 rough cut] → package → [G10 shorts & thumbs] → [Release] → done
```

`*` = Claude task (`enc claude next` / `enc claude done`). `[Gx]` = gate (`interrupt()`), protocol in spec §9. Every author node is followed by its reviewer (§19.2); the Council runs before G3, G9 and Release.
