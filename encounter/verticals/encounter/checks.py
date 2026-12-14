"""Deterministic Script QA checks (spec §8 stage 6, §18.2, §21.3). Each returns findings
(empty = pass). The script_qa node runs them and hands the findings to Claude to fix."""

from __future__ import annotations

import json
import re
from pathlib import Path

from navura_core.contract import Brief
from verticals.encounter.schemas import Factsheet, Script

BRIEF_CONTEXT_FACT = "brief:context"  # a fact_id that points at brief.context (§7.3)
HOOK_SECONDS = 15.0
VARIETY_WINDOW = 5
NEAR_COPY_FIELDS = 3  # of 4 fingerprint fields equal (same format) = near-copy

# §18.2 hard rule: Nithya and AI guests never give health, finance, investment or legal advice.
SENSITIVE_TERMS = [
    r"invest\w*", r"stocks?", r"shares? market", r"mutual funds?", r"crypto\w*", r"loans?", r"tax(es)?",
    r"returns? on", r"diagnos\w*", r"cure[sd]?", r"medicines?", r"dosage", r"treatments?", r"prescri\w*",
    r"lawsuits?", r"legal advice", r"sue", r"lawyer",
]
_SENSITIVE = re.compile(r"\b(" + "|".join(SENSITIVE_TERMS) + r")\b", re.I)


def fact_trace(script: Script, factsheet: Factsheet, brief: Brief) -> list[str]:
    known = {f.id for f in factsheet.facts}
    if brief.context.value:
        known.add(BRIEF_CONTEXT_FACT)
    out = []
    for ln in script.lines:
        if ln.factual and not ln.fact_ids:
            out.append(f"{ln.id}: factual line without fact_ids")
        missing = [f for f in ln.fact_ids if f not in known]
        if missing:
            out.append(f"{ln.id}: fact_ids not in factsheet or brief.context: {missing}")
    return out


def must_rules(script: Script, brief: Brief) -> list[str]:
    text = " ".join(ln.text.lower() for ln in script.lines)
    out = [f"must_include missing: {m!r}" for m in brief.must_include.value or [] if str(m).lower() not in text]
    out += [f"must_avoid present: {m!r}" for m in brief.must_avoid.value or [] if str(m).lower() in text]
    return out


def hook_first_15s(script: Script) -> list[str]:
    first = script.lines[0]
    if first.segment != "cold_open" or first.est_seconds > HOOK_SECONDS:
        return [f"no hook in the first {HOOK_SECONDS:.0f} s: episode must open with a cold_open line"]
    return []


def sensitive_topics(script: Script) -> list[str]:
    return [f"{ln.id}: sensitive topic ({m.group(0)!r}); no health/finance/legal advice (§18.2)"
            for ln in script.lines if (m := _SENSITIVE.search(ln.text))]


def variety(script: Script, episodes_dir: Path, episode_id: str) -> list[str]:
    """Compare with the last 5 other episodes that have a script (newest id first)."""
    others = sorted((p for p in episodes_dir.glob("*/script.json") if p.parent.name != episode_id),
                    key=lambda p: p.parent.name, reverse=True)[:VARIETY_WINDOW]
    mine = script.variety.model_dump()
    out = []
    for p in others:
        try:
            other = Script.model_validate(json.loads(p.read_text()))
        except Exception:
            continue
        same = sum(mine[k] == v for k, v in other.variety.model_dump().items())
        if other.format == script.format and same >= NEAR_COPY_FIELDS:
            out.append(f"near-copy of {p.parent.name}: {same}/4 of cold open, slice structure, music, B-roll "
                       f"match in the same format (§18.2)")
    return out


def guest_speech(script: Script, profile) -> list[str]:
    """Archive guest: each guest line against their measured speech profile (register, contractions,
    modern words, sentence length). `profile` None (no recordings) -> nothing to check."""
    if profile is None:
        return []
    from navura_core.voice.speech_profile import lint_line  # noqa: PLC0415
    return [f"{ln.id} guest style: {issue}" for ln in script.lines if ln.speaker == "guest"
            for issue in lint_line(ln.text, profile)]


def script_qa(script: Script, factsheet: Factsheet, brief: Brief, episodes_dir: Path, episode_id: str,
              profile=None) -> list[str]:
    return (fact_trace(script, factsheet, brief) + must_rules(script, brief) + hook_first_15s(script)
            + sensitive_topics(script) + variety(script, episodes_dir, episode_id)
            + guest_speech(script, profile))
