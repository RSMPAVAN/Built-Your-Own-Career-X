"""Consent gate for living guests (owner rule 2026-12-15).

A living person's voice or likeness is generated only with their written approval. The flow:
1. `guest_status` Claude task (Researcher): is the guest living? Unsure counts as living.
2. Living -> a `consent` Manual task asks the owner to upload the approval email (.eml).
3. `navura_core.consent.analyze_eml` runs the hard checks (DKIM sender, names the guest, grants
   approval, covers AI + voice + likeness, dated within a year).
4. Hard checks passed -> `consent_review` Claude task reads the email for meaning (who granted it,
   conditions). Approved only when both pass.
5. Rejected -> the card shows why and goes back to "upload"; the episode waits. It never goes on.

`ensure_consent` is idempotent (cached in guest/consent.json, Claude tasks keyed on the email hash),
so resolve_guest calls it first and voices / guest_look call it again as a guard.
"""

from __future__ import annotations

from pathlib import Path

from navura_core.consent import analyze_eml
from navura_core.graph_runtime import ask_claude, wait_manual
from verticals.encounter import schemas as s
from verticals.encounter.stages.common import edir, prereq, read_json, write_json

STATUS = "guest/guest_status.json"
CONSENT = "guest/consent.json"
WHY = ("{name} is a living person. Generating a living person's voice or likeness without their approval "
       "is a deepfake: it can be taken as real, spread without context and harm them. The episode waits "
       "for an approval email that passes every check.")
PROMPT = (
    "{name} is a living person, so this episode needs their written approval before any voice or likeness "
    "is generated.\n\n"
    "Upload the approval email as an .eml file: open the email in the inbox that received it, then "
    "⋮ → \"Download message\" (Gmail) or File → Save As (Outlook / Apple Mail). Screenshots and PDFs "
    "can't be verified.\n\n"
    "The email must come from {name} or their official representative, name {name}, say plainly that "
    "they approve, and cover AI-generated use of their voice and likeness for this podcast. It must be "
    "dated within the last year.")


def guest_status(n, state: s.EpisodeState) -> s.GuestStatus:
    p = edir(n.rt, state.episode_id) / STATUS
    if p.exists():
        return s.GuestStatus(**read_json(p))
    name = n.brief(state).guest_name.value
    st = n.ask(state, "resolve_guest", "guest_status", "researcher", s.GuestStatus,
               "Is this guest a living person today? Check a reliable source (Wikipedia or an obituary) and give "
               "born / died dates and the URL. If you are not sure, answer living = true.",
               {"guest_name": name})
    write_json(p, st.model_dump())
    return st


def _latest_email(n, uploads: list[str]) -> Path | None:
    files = [n.rt.root / u for u in uploads if (n.rt.root / u).exists()]
    emails = [f for f in files if f.suffix.lower() == ".eml"] or files
    return max(emails, key=lambda f: f.stat().st_mtime) if emails else None


def _review(n, state, name: str, rep) -> s.ConsentVerdict:
    return ask_claude(
        n.rt, episode_id=state.episode_id, stage="resolve_guest", kind="consent_review", agent="qa-standards",
        instructions=("Act as .claude/agents/qa-standards.md. Read this approval email for a living guest. The hard "
                      "checks passed. Decide if it is a real, unambiguous approval from the guest or their official "
                      "representative for AI-generated use of their voice and/or likeness in The Encounter podcast. "
                      "Reject when the sender can't be tied to the guest, the wording is a question or a draft, or a "
                      "condition forbids this use. List the conditions. Return JSON matching ConsentVerdict in "
                      "verticals/encounter/schemas.py."),
        input={"guest_name": name, "email": rep.to_dict()}, schema=s.ConsentVerdict,
        key=f"{state.episode_id}/consent_review/{rep.sha256[:16]}")


def ensure_consent(n, state: s.EpisodeState, use: str | None = None) -> dict:
    """Return the consent record; waits (interrupt) until a living guest's approval passes.
    `use` ('voice' | 'likeness') also checks the approval covers that use."""
    ed = edir(n.rt, state.episode_id)
    brief = n.brief(state)
    name = brief.guest_name.value
    rec = read_json(ed / CONSENT)
    if rec is None:
        plan = read_json(ed / "guest_plan.json") or {}
        if (plan.get("guest_type") or brief.guest_type.value or "human") != "human":
            rec = {"required": False, "reason": f"guest type {plan.get('guest_type')}: a persona, not a real person"}
        else:
            st = guest_status(n, state)
            rec = ({"required": True, "living": True, "status": "waiting"} if st.living else
                   {"required": False, "living": False, "died": st.died,
                    "reason": f"historical guest (died {st.died or 'unknown date'})"})
        if not rec["required"]:
            write_json(ed / CONSENT, rec)
    if rec["required"] and rec.get("status") != "approved":
        rec = _wait_for_approval(n, state, name)
    if use and rec["required"] and use not in rec.get("scope", []):
        with n.step(state, "resolve_guest") as ev:
            raise prereq(ev, f"{name}'s approval does not cover the {use}",
                         f"get an approval email that covers the {use} and upload it on the consent card")
    return rec


def _wait_for_approval(n, state, name: str) -> dict:
    ed = edir(n.rt, state.episode_id)
    key = f"consent:{state.episode_id}"
    while True:
        mt = wait_manual(n.rt, episode_id=state.episode_id, stage="resolve_guest", kind="consent",
                         title=f"Approval from {name} (living guest)", prompt=PROMPT.format(name=name), key=key)
        if mt.status == "approved" and (mt.consent or None) and mt.consent.status == "approved":
            break
        f = _latest_email(n, mt.uploads)
        rep = analyze_eml(f, name) if f else None
        card = {"status": "rejected", "file": f.name if f else "", "sender": rep.sender if rep else "",
                "date": rep.date if rep else "", "scope": rep.scope if rep else [],
                "checks": [c.__dict__ for c in rep.checks] if rep else [], "reasons": list(rep.reasons) if rep else
                ["no file uploaded"], "review": ""}
        if rep and rep.passed:
            n.rt.manual.set_consent(mt.id, {**card, "status": "reviewing"})
            v = _review(n, state, name, rep)  # may interrupt (Claude task)
            card["review"] = f"granted by {v.granted_by}" + (f"; conditions: {'; '.join(v.conditions)}"
                                                              if v.conditions else "")
            card["scope"] = [x for x in rep.scope if x in v.scope] if v.scope else rep.scope
            if v.approved and card["scope"]:
                card["status"] = "approved"
            else:
                card["reasons"] = v.reasons or ["the review did not approve this email"]
        if card["status"] == "approved":
            n.rt.manual.set_consent(mt.id, card)
            if n.rt.manual.get(mt.id).status == "uploaded":
                n.rt.manual.approve(mt.id)
            break
        n.rt.manual.set_consent(mt.id, card, reopen=True)
        with n.step(state, "resolve_guest") as ev:
            ev.emit("stage.progress", f"Stopped: {WHY.format(name=name)} Email {card['file'] or '(none)'} failed: "
                    + "; ".join(card["reasons"]), status="error",
                    payload={"blocked": "consent", "reasons": card["reasons"], "manual_task_id": mt.id})
            ev.summary = f"Waiting for a valid approval from {name}"
    mt = n.rt.manual.get(mt.id)
    c = mt.consent
    rec = {"required": True, "living": True, "status": "approved", "manual_task_id": mt.id, "file": c.file,
           "sender": c.sender, "date": c.date, "scope": c.scope, "review": c.review,
           "checks": [x.model_dump() for x in c.checks]}
    write_json(ed / CONSENT, rec)
    return rec
