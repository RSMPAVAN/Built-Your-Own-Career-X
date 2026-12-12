"""Stage 9, studio adapter + wardrobe (spec §8 stage 9, §21.2): pick Nithya's outfit from
`library/wardrobe/`, make sure its angle plates are approved, write continuity.json + studio.json.

The Art Director's rule is deterministic here: keyword hits of the episode (brief, guest plan,
fact sheet) against each outfit's tags; ties go to the grey blazer (the first plate set). A G6
redo note "outfit <slug>" forces an outfit. If the outfit has no approved angle plates, a Nano
Banana Manual task asks the owner for them (prompts from templates/angle_plates.py, upload files
named `<plate_id>.png`), and the stage waits for upload + Done. Approved uploads are copied into
`library/wardrobe/<outfit>/angles/` under the shared-library lock with their hashes. Room
geometry is never touched (C2).
"""

from __future__ import annotations

import re
from pathlib import Path

from navura_core.artifacts import file_lock
from navura_core.contract import GateOption
from navura_core.events import now_iso
from verticals.encounter import schemas as s
from verticals.encounter.stages import wardrobe as W
from verticals.encounter.stages.common import (copy_into, edir, options_key, prereq, read_json, sha256_file,
                                               wait_manual_approved, write_gate_options, write_json)
from verticals.encounter.templates.angle_plates import prompt as plate_prompt

STUDIO_FACTS = {
    "mug_position": "NM mug on the table to the right of each mic, logo to camera",
    "mic_position": "boom arm, slightly to the side of the mouth, never over the lips (§21.1)",
    "light_direction": "warm window rim light from the glass wall behind; key from the camera side",
    "time_of_day": "sunset",
}


def episode_text(n, state: s.EpisodeState) -> str:
    b = n.brief(state)
    parts = [str(getattr(b, f).value or "") for f in ("guest_name", "occasion", "context", "key_message",
                                                       "target_audience", "client_name", "business_goal")]
    plan = read_json(n.rt.abs(state.artifacts["guest_plan"])) if "guest_plan" in state.artifacts else None
    if plan:
        parts.append({"object_brand": "brand product business", "topic": "topic"}.get(plan["guest_type"], ""))
    fs = read_json(n.rt.abs(state.artifacts["factsheet"])) if "factsheet" in state.artifacts else None
    if fs:
        parts += [f["claim"] for f in fs.get("facts", [])]
    return " ".join(parts)


def forced(note: str | None, known: dict) -> str | None:
    m = re.search(r"outfit\s+([a-z0-9_ -]+)", (note or "").lower())
    if not m:
        return None
    want = m.group(1).strip().replace(" ", "_").replace("-", "_")
    return next((k for k in known if k == want or k.startswith(want)), None)


def install_plates(root: Path, slug: str, uploads: list[str], task_id: str) -> dict[str, str]:
    """Copy approved uploads named <plate_id>.* into the library and record their hashes."""
    adir = W.wardrobe_dir(root) / slug / "angles"
    with file_lock(adir / "approved.json"):
        meta = read_json(adir / "approved.json", {}) or {}
        plates = dict(meta.get("plates") or {})
        for u in uploads:
            p = root / u
            pid = p.stem
            if pid in W.PLATES and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                dst = copy_into(p, adir / f"{pid}{p.suffix.lower()}")
                plates[pid] = sha256_file(dst)
        write_json(adir / "approved.json", {"approved": True, "plates": plates, "approved_at": now_iso(),
                                            "approved_by": f"owner (manual task {task_id})"})
    return W.approved_plates(root, slug)


def run(n, state: s.EpisodeState) -> dict:
    root = n.rt.root
    known = W.outfits(root)
    ranked = W.pick(root, episode_text(n, state))
    chosen = forced(state.notes_from_user.get("studio_adapter"), known) or ranked[0][0]
    outfit = known[chosen]
    missing = W.missing_plates(root, chosen)
    if missing:
        refs = ["assets/locked/studio/plate_master.png"] + [r for r in outfit.anchor_refs if (root / r).exists()]
        body = "\n\n".join(f"--- {pid}.png ---\n{plate_prompt(pid, outfit.name)}" for pid in missing)
        mt = wait_manual_approved(
            n.rt, episode_id=state.episode_id, stage="studio_adapter", kind="nano_banana",
            title=f"Angle plates for Nithya in the {outfit.name} ({len(missing)} plates)",
            prompt=(f"The {outfit.name} has no approved angle plates yet. In the Gemini app (Nano Banana), attach "
                    f"Image 1 = the studio plate and Images 2-3 = Nithya in the {outfit.name}, generate each plate "
                    f"below, and upload the best version of each named exactly <plate_id>.png. Press Done to approve "
                    f"them (this is gate G0 for this outfit).\n\n{body}"),
            reference_paths=refs, key=n.key(state, "studio_adapter", f"plates_{chosen}"), need_approval=True)
        install_plates(root, chosen, mt.uploads, mt.id)
        missing = W.missing_plates(root, chosen)
    with n.step(state, "studio_adapter") as ev:
        if missing:
            raise prereq(ev, f"the {outfit.name} still has no approved plates for {', '.join(missing)}",
                         "upload the missing plates (named <plate_id>.png) on the Manual tasks page, or redo G6 "
                         "with the note 'outfit <another outfit>'")
        plates = W.approved_plates(root, chosen)
        brief = n.brief(state)
        bible = s.ContinuityBible(outfit=outfit.name, jewellery=outfit.jewellery, hair=outfit.hair, **STUDIO_FACTS)
        c = n.write(ev, n.epath(state, "continuity.json"), bible, "continuity-supervisor", "ContinuityBible")
        studio = {"outfit": chosen, "outfit_name": outfit.name, "plates": plates, "anchor_refs": outfit.anchor_refs,
                  "ranking": ranked[:4], "lighting_mood": brief.lighting_mood.value, "props": brief.props.value,
                  "lower_third_colour": "teal", "backdrop_card": None, "stub": False}
        st = n.write(ev, n.epath(state, "studio.json"), studio, "g6_mood_props_outfit")
        opts = [GateOption(option_id="A", summary=f"Nithya in the {outfit.name}, sunset studio, teal lower thirds",
                           artifact_paths=[st, c] + [p for k, p in plates.items() if k.startswith("A3")][:2])]
        for slug, hits in [r for r in ranked if r[0] != chosen][:2]:
            o = known[slug]
            have = "plates approved" if not W.missing_plates(root, slug) else "needs angle plates (Manual task)"
            opts.append(GateOption(option_id=chr(65 + len(opts)),
                                   summary=f"Switch to the {o.name} ({have}): redo with the note 'outfit {slug}'",
                                   artifact_paths=[r for r in o.anchor_refs if (root / r).exists()][:2] or [st]))
        og = write_gate_options(n, ev, state, "g6_mood_props_outfit", opts)
        ev.summary = f"Outfit: {outfit.name} ({len(plates)} approved plates); continuity bible written"
    return {"stage": "studio_adapter", "artifacts": {**state.artifacts, "continuity": c, "studio": st,
                                                     options_key("g6_mood_props_outfit"): og}}
