"""Consent for living guests (owner rule 2026-12-15): the approval email's hard checks."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime

from navura_core.consent import analyze_eml

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
GOOD = ("Hello,\n\nI, Ravi Kumar, approve the use of my voice and likeness in AI-generated form for "
        "The Encounter podcast episode.\n\nRavi Kumar\n")


def eml(tmp_path, body=GOOD, *, sender="Ravi Kumar <ravi@ravikumar.in>", auth="dkim=pass header.i=@ravikumar.in",
        date=NOW - timedelta(days=3), name="ok.eml", subject="Approval for The Encounter"):
    m = EmailMessage()
    if auth is not None:
        m["Authentication-Results"] = f"mx.google.com; {auth}; spf=pass smtp.mailfrom=ravikumar.in; dmarc=pass header.from=ravikumar.in"
    m["From"], m["To"], m["Subject"] = sender, "owner@example.com", subject
    m["Date"] = format_datetime(date)
    m.set_content(body)
    p = tmp_path / name
    p.write_bytes(bytes(m))
    return p


def checks(rep):
    return {c.name: c.ok for c in rep.checks}


def test_good_email_passes(tmp_path):
    rep = analyze_eml(eml(tmp_path), "Ravi Kumar", now=NOW)
    assert rep.passed, rep.reasons
    assert rep.scope == ["voice", "likeness"] and rep.sender_domain == "ravikumar.in"
    assert rep.to_dict()["passed"] is True


def test_sender_must_be_verified(tmp_path):
    no_auth = analyze_eml(eml(tmp_path, auth=None, name="a.eml"), "Ravi Kumar", now=NOW)
    forged = analyze_eml(eml(tmp_path, auth="dkim=pass header.i=@spammer.net", name="b.eml"), "Ravi Kumar", now=NOW)
    failed = analyze_eml(eml(tmp_path, auth="dkim=fail header.i=@ravikumar.in", name="c.eml"), "Ravi Kumar", now=NOW)
    for rep in (no_auth, forged, failed):
        assert not rep.passed and checks(rep)["sender_verified"] is False
    assert "forged" in " ".join(forged.reasons)


def test_refusal_missing_scope_wrong_guest_and_old_date_fail(tmp_path):
    refuse = analyze_eml(eml(tmp_path, "I, Ravi Kumar, do not approve any AI use of my voice or face.", name="r.eml"),
                         "Ravi Kumar", now=NOW)
    assert checks(refuse)["grants_approval"] is False
    voice_only = analyze_eml(eml(tmp_path, "I approve AI-generated use of my voice. Ravi Kumar", name="v.eml"),
                             "Ravi Kumar", now=NOW)
    assert voice_only.scope == ["voice"] and checks(voice_only)["covers_likeness"] is False
    other = analyze_eml(eml(tmp_path, name="o.eml"), "Someone Else", now=NOW)
    assert checks(other)["names_guest"] is False
    old = analyze_eml(eml(tmp_path, date=NOW - timedelta(days=400), name="d.eml"), "Ravi Kumar", now=NOW)
    assert checks(old)["date"] is False
    future = analyze_eml(eml(tmp_path, date=NOW + timedelta(days=5), name="f.eml"), "Ravi Kumar", now=NOW)
    assert checks(future)["date"] is False


def test_conditions_go_to_review_and_quotes_do_not_count(tmp_path):
    cond = analyze_eml(eml(tmp_path, GOOD + "\nWe do not allow use in advertisements.", name="c.eml"),
                       "Ravi Kumar", now=NOW)
    assert cond.passed and any(c.name == "restriction" and not c.hard for c in cond.checks)
    # the owner's own request, quoted below a non-answer, must not count as approval
    quoted = ("Let me check with my team.\n\nOn Mon, 14 Dec 2026, Owner <owner@example.com> wrote:\n"
              "> I approve? Please confirm: Ravi Kumar, AI voice and likeness for The Encounter.")
    rep = analyze_eml(eml(tmp_path, quoted, name="q.eml"), "Ravi Kumar", now=NOW)
    assert checks(rep)["grants_approval"] is False and not rep.passed


def test_not_an_email(tmp_path):
    p = tmp_path / "shot.png"
    p.write_bytes(b"\x89PNG")
    rep = analyze_eml(p, "Ravi Kumar", now=NOW)
    assert not rep.passed and "not an .eml" in rep.reasons[0]
