"""Stage 1, intake (spec §7.2, §8 stage 1, C8): validate the brief, fill empty fields with
defaults tagged `source: auto`, write brief.json.

Context fence (C8): a field the owner filled (`source: user`) is never changed. An empty field
gets a deterministic guess, tagged `auto` with a note, so the G1 review screen shows it.
Fields with no safe deterministic guess (occasion, context, key_message, ...) stay empty and
`auto`; research/script fill them from the fact sheet.
"""

from __future__ import annotations

from typing import Any

from navura_core.contract import Brief, BriefField
from verticals.encounter import schemas as s

GUEST_TYPES = ("human", "object_brand", "topic")
DURATIONS = (3, 5, 10, 15)
LANGUAGES = ("en", "te", "hi")

# field -> (value, note). Values follow §7.2 and §18 (platforms) and the locked studio (C2).
DEFAULTS: dict[str, tuple[Any, str]] = {
    "guest_type": ("human", "default: a person"),
    "audio_language": ("en", "V1 is English first (§21.4)"),
    "extra_audio_tracks": ([], "no dubs in V1 (§21.4)"),
    "duration_min": (10, "default 10 min"),
    "platforms": (["youtube", "instagram", "facebook"], "default release platforms (§18)"),
    "target_audience": ("curious English-speaking viewers, 18-45, India and the diaspora", "auto guess"),
    "tone": ("warm, curious, respectful; one hard question", "blueprint tone (§8 stage 5)"),
    "must_include": ([], "nothing required"),
    "must_avoid": ([], "nothing excluded"),
    "facts_to_use": ([], "research finds the facts"),
    "product_mentions_max": (3, "default 3"),
    "lighting_mood": ("sunset (locked studio)", "the studio is locked at sunset (C2)"),
    "props": ([], "locked studio props only"),
    "music_mood": ("soft sitar and ambient pads at cold open, transitions and outro only", "§21.4"),
    "uploads": ([], "no uploads"),
    "num_shorts": (8, "default 8 (6-10)"),
}


class BriefInvalid(ValueError):
    pass


def _empty(v: Any) -> bool:
    return v is None or v == "" or v == [] or v == {}


def validate(brief: Brief) -> list[str]:
    errs = []
    name = brief.guest_name.value
    if not isinstance(name, str) or not name.strip():
        errs.append("guest_name is required")
    gt = brief.guest_type.value
    if not _empty(gt) and gt not in GUEST_TYPES:
        errs.append(f"guest_type must be one of {GUEST_TYPES}")
    d = brief.duration_min.value
    if not _empty(d) and d not in DURATIONS:
        errs.append(f"duration_min must be one of {DURATIONS}")
    n = brief.num_shorts.value
    if not _empty(n) and (not isinstance(n, int) or not 0 <= n <= 10):
        errs.append("num_shorts must be a whole number 0-10")
    m = brief.product_mentions_max.value
    if not _empty(m) and (not isinstance(m, int) or m < 0):
        errs.append("product_mentions_max must be a whole number >= 0")
    for f in ("must_include", "must_avoid", "facts_to_use", "uploads", "extra_audio_tracks"):
        v = getattr(brief, f).value
        if not _empty(v) and not isinstance(v, list):
            errs.append(f"{f} must be a list")
    link = brief.cta_link.value
    if not _empty(link) and not str(link).startswith(("http://", "https://")):
        errs.append("cta_link must be an http(s) URL")
    return errs


def fill_defaults(brief: Brief) -> tuple[Brief, list[str]]:
    """Return (filled brief, names of fields filled). User fields are untouched (C8)."""
    data = brief.model_dump()
    filled = []
    for field, (value, note) in DEFAULTS.items():
        f = data[field]
        if f.get("source") == "user":
            continue  # the owner's value (even an explicit empty one) is followed strictly (C8)
        if _empty(f.get("value")) or f.get("value") == value:
            data[field] = BriefField(value=value, source="auto", note=f.get("note") or note).model_dump()
            filled.append(field)
    if _empty(data["thumbnail_text"]["value"]) and data["thumbnail_text"]["source"] != "user":
        data["thumbnail_text"] = BriefField(value=str(brief.guest_name.value).upper(), source="auto",
                                            note="guest name, refined at G10").model_dump()
        filled.append("thumbnail_text")
    return Brief.model_validate(data), filled


def run(n, state: s.EpisodeState) -> dict:
    with n.step(state, "intake") as ev:
        raw = n.rt.abs(state.brief_path).read_text()
        brief = Brief.model_validate_json(raw)  # unknown fields are rejected (extra=forbid)
        errs = validate(brief)
        if errs:
            ev.emit("stage.progress", "Brief needs fixing: " + "; ".join(errs), status="error",
                    payload={"errors": errs, "owner_action": "edit the brief on the website and press Run"})
            raise BriefInvalid("; ".join(errs))
        filled, names = fill_defaults(brief)
        rel = n.write(ev, state.brief_path, filled, "resolve_guest", "Brief")
        auto = sum(1 for f in filled.model_dump().values() if f.get("source") == "auto")
        ev.summary = (f"Brief for {filled.guest_name.value} checked: {len(names)} defaults filled, "
                      f"{auto} fields auto (shown at G1)")
    return {"stage": "intake", "artifacts": {**state.artifacts, "brief": rel}}
