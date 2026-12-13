"""Stage 9, studio adapter + wardrobe (spec §8 stage 9, §21.2): pick Nithya's outfit from
`library/wardrobe/`, make sure its angle plates are approved, write continuity.json + studio.json.

The Art Director's rule is deterministic here: keyword hits of the episode (brief, guest plan,
fact sheet) against each outfit's tags; ties go to outfits with approved plates, then the default.
A G6 redo note "outfit <slug>" forces an outfit. If the outfit is missing a required plate, one
Nano Banana Manual task per plate gives the owner the reference images and the prompt (owner rule
2026-12-13); the owner uploads any number of versions with any file names, the system cleans them,
face-checks Nithya and picks one, and the pick hook copies it into
`library/wardrobe/<outfit>/angles/` under the shared-library lock with its hash. An owner overrule
on the card re-installs. Room geometry is never touched (C2).
"""

from __future__ import annotations

import re
from pathlib import Path

from navura_core.artifacts import file_lock
from navura_core.contract import GateOption, ManualTask
from navura_core.manual_tasks import register_pick_hook
from navura_core.events import now_iso
from verticals.encounter import schemas as s
from verticals.encounter.stages import wardrobe as W
from verticals.encounter.stages.common import (copy_into, edir, options_key, prereq, read_json, request_images,
                                               sha256_file, write_gate_options, write_json)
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


STUDIO_REF = "assets/locked/studio/plate_master.png"
PLATE_KEY = "plate:"  # plate:<outfit>:<plate_id>, shared by every episode (plates live in the library)


def install_plate(root: Path, slug: str, pid: str, src: Path, by: str) -> dict[str, str]:
    """Copy one picked image into the library as <plate_id>.png and record its hash; other keys of
    approved.json (guest_boxes, sources, ...) are kept."""
    adir = W.wardrobe_dir(root) / slug / "angles"
    with file_lock(adir / "approved.json"):
        meta = read_json(adir / "approved.json", {}) or {}
        plates = dict(meta.get("plates") or {})
        for old in adir.glob(f"{pid}.*"):
            if old.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and old.suffix.lower() != src.suffix.lower():
                old.unlink()
        dst = copy_into(src, adir / f"{pid}{src.suffix.lower()}")
        plates[pid] = sha256_file(dst)
        meta.update({"approved": True, "plates": plates, "approved_at": now_iso()})
        meta.setdefault("picked_by", {})[pid] = by
        write_json(adir / "approved.json", meta)
    return W.approved_plates(root, slug)


def install_plates(root: Path, slug: str, uploads: list[str], task_id: str) -> dict[str, str]:
    """Uploads named <plate_id>.* (older multi-plate tasks and tests)."""
    for u in uploads:
        p = root / u
        if p.stem in W.PLATES and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            install_plate(root, slug, p.stem, p, f"owner (manual task {task_id})")
    return W.approved_plates(root, slug)


def _on_plate_pick(store, task: ManualTask) -> None:
    """Pick hook: the picked version becomes the library plate (system pick or owner overrule)."""
    key = store._key(task.id) or ""
    _, slug, pid = key.split(":", 2)
    if task.picked:
        install_plate(store.root, slug, pid, store.root / task.picked, f"{task.picked_by} (manual task {task.id})")


register_pick_hook(PLATE_KEY, _on_plate_pick)


def plate_items(root: Path, slug: str, outfit, missing: list[str]) -> list[dict]:
    nithya_refs = [r for r in outfit.anchor_refs if (root / r).exists()]
    items = []
    for pid in missing:
        with_nithya = W.PLATES[pid][2]
        refs = [STUDIO_REF] + (nithya_refs if with_nithya else [])
        items.append({
            "slot": pid, "key": f"{PLATE_KEY}{slug}:{pid}", "refs": refs,
            "face_refs": nithya_refs if with_nithya else [],
            "title": f"Nithya in the {outfit.name} · {W.PLATES[pid][0]}",
            "prompt": (f"In the Gemini app (Nano Banana), start a new chat, attach the reference images in the order "
                       f"shown (Download all gives them numbered), paste this prompt and upload every version you "
                       f"like here, with any file names. The system removes the Gemini mark, checks Nithya's face "
                       f"and picks the best; you can switch to another version on this card.\n\n"
                       f"{plate_prompt(pid, outfit.name)}")})
    return items


def run(n, state: s.EpisodeState) -> dict:
    root = n.rt.root
    known = W.outfits(root)
    ranked = W.pick(root, episode_text(n, state))
    chosen = forced(state.notes_from_user.get("studio_adapter"), known) or ranked[0][0]
    outfit = known[chosen]
    missing = W.missing_plates(root, chosen)
    if missing:
        picked = request_images(n.rt, episode_id=state.episode_id, stage="studio_adapter",
                                items=plate_items(root, chosen, outfit, missing))
        for pid, path in picked.items():  # the pick hook installs too; this covers uploads without checks
            if pid not in W.approved_plates(root, chosen):
                install_plate(root, chosen, pid, root / path, "system")
        missing = W.missing_plates(root, chosen)
    with n.step(state, "studio_adapter") as ev:
        if missing:
            raise prereq(ev, f"the {outfit.name} still has no approved plates for {', '.join(missing)}",
                         "upload the missing plates on their Manual task cards, or redo G6 "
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
