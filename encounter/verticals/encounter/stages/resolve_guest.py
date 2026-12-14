"""Stage 2, guest resolver (spec §8 stage 2): brief -> guest_type + embodiment plan.

Deterministic default first: the owner's `guest_type` is followed strictly (C8) and no Claude
task is made. When the type is only an `auto` guess, Claude (Researcher) classifies the guest
with the default as a hint (one `resolve_guest` Claude task). Writes guest_plan.json and the
real G1 options (the brief as filled + the plan).
"""

from __future__ import annotations

from navura_core.contract import GateOption
from verticals.encounter import schemas as s
from verticals.encounter.stages.common import options_key, write_gate_options
from verticals.encounter.stages.consent import ensure_consent

EMBODIMENT = {
    "human": "the person, seated as guest",
    "object_brand": "product as hero prop + persona",
    "topic": "expert persona + heavy B-roll",
}


def run(n, state: s.EpisodeState) -> dict:
    brief = n.brief(state)
    note = state.notes_from_user.get("resolve_guest") or ""
    gt = brief.guest_type.value or "human"
    if brief.guest_type.source == "user" and gt in EMBODIMENT:
        plan = s.GuestPlan(guest_type=gt, embodiment=EMBODIMENT[gt], note=note or "guest type set by the owner")
    else:
        default = s.GuestPlan(guest_type=gt if gt in EMBODIMENT else "human",
                              embodiment=EMBODIMENT.get(gt, EMBODIMENT["human"]))
        plan = n.ask(state, "resolve_guest", "resolve_guest", "researcher", s.GuestPlan,
                     "Classify the guest as human, object_brand (product as hero prop + persona) or topic "
                     "(expert persona + heavy B-roll) and describe the embodiment in one line. "
                     "The default below is a guess; change it only with a reason in `note`.",
                     {"default": default.model_dump(), "guest_name": brief.guest_name.value})
    with n.step(state, "resolve_guest") as ev:
        rel = n.write(ev, n.epath(state, "guest_plan.json"), plan, "g1_brief", "GuestPlan")
        alt = "topic" if plan.guest_type != "topic" else "human"
        opts = [GateOption(option_id="A", summary=f"Go with the brief as filled: {plan.guest_type}, "
                                                  f"{plan.embodiment}", artifact_paths=[state.brief_path, rel]),
                GateOption(option_id="B", summary=f"Treat the guest as {alt} ({EMBODIMENT[alt]}) instead",
                           artifact_paths=[state.brief_path, rel])]
        o = write_gate_options(n, ev, state, "g1_brief", opts)
        ev.summary = f"Guest resolved as {plan.guest_type}: {plan.embodiment}"
    ensure_consent(n, state)  # living guest: stop here until their approval email passes (2026-12-15)
    return {"stage": "resolve_guest",
            "artifacts": {**state.artifacts, "guest_plan": rel, options_key("g1_brief"): o}}
