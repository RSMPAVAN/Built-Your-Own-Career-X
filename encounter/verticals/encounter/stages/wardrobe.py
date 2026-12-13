"""Nithya's wardrobe library (spec §8 stage 9, C3): `library/wardrobe/<outfit>/`.

Layout (defined here, M9):
    library/wardrobe/<outfit>/outfit.json      {name, tags[], anchor_refs[], jewellery, hair}  (optional)
    library/wardrobe/<outfit>/angles/<plate_id>.png   the outfit's angle plates (M4 ids)
    library/wardrobe/<outfit>/angles/approved.json    {approved: true, plates: {plate_id: sha256}, ...}

Plates count as approved only when `approved.json` says so and every listed hash still matches.
The built-in catalogue holds the outfits locked in CONSTRAINTS.md; an `outfit.json` overrides it
and new Nano Banana outfits join by adding a folder.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from verticals.encounter.stages.common import sha256_file
from verticals.encounter.templates.angle_plates import PLATES

# Plates an episode needs (owner decision 2026-12-13: wide + guest chair only). The closer and
# over-the-shoulder angles are optional; frames.plate_for falls back to the wide when one is missing.
REQUIRED_PLATES = ("A1_wide", "A2_guest_medium")
OPTIONAL_PLATES = ("A2_guest_close", "A3_anchor_medium", "A3_anchor_close", "A3_anchor_to_camera",
                   "A4_ots_anchor", "A5_ots_guest", "A6_insert_mic", "A6_insert_mug", "window_cutaway")
GUEST_PLATES = ("A1_wide", "A2_guest_medium", "A2_guest_close", "A4_ots_anchor", "A5_ots_guest")


@dataclass
class Outfit:
    slug: str
    name: str
    tags: list[str]
    anchor_refs: list[str]
    jewellery: str = "as in the outfit's anchor refs"
    hair: str = "as in the outfit's anchor refs"
    extra: dict = field(default_factory=dict)


CATALOGUE: dict[str, Outfit] = {o.slug: o for o in [
    Outfit("teal_silk_saree", "teal silk saree", ["festival", "celebration", "classical", "arts", "music", "dance",
                                                  "wedding", "diwali", "pongal", "sankranti", "tradition"],
           ["assets/locked/anchor/w01.png", "assets/locked/anchor/w02.png"]),
    Outfit("rust_kurta", "rust kurta", ["literature", "poet", "writer", "film", "cinema", "craft", "rural", "farmer",
                                        "village", "folk"],
           ["assets/locked/anchor/w03.png", "assets/locked/anchor/w04.png"]),
    Outfit("maroon_saree", "maroon saree", ["freedom", "independence", "history", "historical", "reformer",
                                            "spiritual", "philosopher", "saint", "khadi", "handloom", "republic"],
           ["assets/locked/anchor/w05.png"]),
    Outfit("maroon_embroidered_kurta", "maroon embroidered kurta", ["sport", "cricket", "athlete", "youth", "music"],
           ["assets/locked/anchor/w07.png"]),
    Outfit("grey_blazer", "grey blazer", ["tech", "technology", "science", "scientist", "business", "brand",
                                          "startup", "economy", "space", "engineer", "founder", "product"],
           ["assets/locked/anchor/w08.png", "assets/locked/anchor/w09.png", "assets/locked/anchor/w10.png"]),
]}
DEFAULT_OUTFIT = "teal_silk_saree"  # the first angle-plate set (G0, 2026-12-13)


def wardrobe_dir(root: Path) -> Path:
    return root / "library" / "wardrobe"


def outfits(root: Path) -> dict[str, Outfit]:
    out = dict(CATALOGUE)
    d = wardrobe_dir(root)
    if d.is_dir():
        for sub in sorted(p for p in d.iterdir() if p.is_dir()):
            meta = sub / "outfit.json"
            if meta.exists():
                m = json.loads(meta.read_text())
                base = out.get(sub.name)
                out[sub.name] = Outfit(sub.name, m.get("name", base.name if base else sub.name.replace("_", " ")),
                                       m.get("tags", base.tags if base else []),
                                       m.get("anchor_refs", base.anchor_refs if base else []),
                                       m.get("jewellery", base.jewellery if base else "as in the outfit's anchor refs"),
                                       m.get("hair", base.hair if base else "as in the outfit's anchor refs"), m)
            elif sub.name not in out:
                out[sub.name] = Outfit(sub.name, sub.name.replace("_", " "), [], [])
    return out


def approved_plates(root: Path, slug: str) -> dict[str, str]:
    """plate_id -> path (relative to root) of approved plates whose hash still matches."""
    adir = wardrobe_dir(root) / slug / "angles"
    meta = adir / "approved.json"
    if not meta.exists():
        return {}
    m = json.loads(meta.read_text())
    if not m.get("approved"):
        return {}
    out = {}
    for pid, digest in (m.get("plates") or {}).items():
        p = next((adir / f"{pid}{ext}" for ext in (".png", ".jpg", ".jpeg", ".webp") if (adir / f"{pid}{ext}").exists()),
                 None)
        if p is not None and sha256_file(p) == digest:
            out[pid] = str(p.relative_to(root))
    return out


def missing_plates(root: Path, slug: str) -> list[str]:
    have = approved_plates(root, slug)
    return [p for p in REQUIRED_PLATES if p not in have]


def pick(root: Path, text: str, *, exclude: tuple[str, ...] = ()) -> list[tuple[str, int]]:
    """Outfits ranked by keyword hits in the episode text (Art Director's rule, §8 stage 9).
    Ties go to outfits whose plates are all approved, then the default (teal silk saree)."""
    words = set(w.strip(".,;:!?()\"'").lower() for w in text.split())
    ranked = []
    for slug, o in outfits(root).items():
        if slug in exclude:
            continue
        hits = sum(1 for t in o.tags if t in words or any(w.startswith(t) for w in words))
        ranked.append((slug, hits))
    ranked.sort(key=lambda x: (-x[1], bool(missing_plates(root, x[0])), x[0] != DEFAULT_OUTFIT, x[0]))
    return ranked


def plate_list() -> str:
    return ", ".join(f"{pid} ({PLATES[pid][0]})" for pid in REQUIRED_PLATES)
