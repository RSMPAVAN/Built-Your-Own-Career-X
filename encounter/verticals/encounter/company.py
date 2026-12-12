"""Navura Media as an agent company (spec §19): roles, who reviews whom, the Council.

Each role is a Claude Code subagent in `.claude/agents/<role>.md`. LangGraph decides when an
agent runs; the agent file decides how it works.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel

from verticals.encounter import schemas as s

ROLES: list[str] = [
    "ceo", "showrunner", "trend-scout", "researcher", "fact-checker", "head-writer", "script-editor",
    "humanizer", "voice-director", "art-director", "continuity-supervisor", "producer", "editor",
    "motion-designer", "qa-standards", "social-media-manager", "sales", "release-manager",
    "tech-lead", "backend-engineer", "frontend-engineer", "qa-engineer", "devops", "code-reviewer",
    "design-critic",
]


@dataclass(frozen=True)
class ReviewRule:
    work: str  # what is reviewed
    stage: str  # author node in the graph (changes go back here)
    authors: tuple[str, ...]
    reviewers: tuple[str, ...]
    artifact: str  # EpisodeState.artifacts key
    schema: type[BaseModel] | None
    gate: str | None


# §19.2. "studio" is not in the spec table; the Continuity Supervisor owns continuity.json (§21.2).
REVIEW_TABLE: dict[str, ReviewRule] = {r.work: r for r in [
    ReviewRule("factsheet", "research", ("researcher",), ("fact-checker",), "factsheet", s.Factsheet, None),
    ReviewRule("slices", "slices", ("head-writer",), ("showrunner", "trend-scout"), "slices", s.Slices, "g2_slices"),
    ReviewRule("script", "script", ("head-writer",), ("script-editor", "fact-checker", "qa-standards"), "script",
               s.Script, "g3_script"),
    ReviewRule("guest_look", "guest_look", ("art-director",), ("continuity-supervisor",), "reference_set", None,
               "g4_guest_image"),
    ReviewRule("voices", "voices", ("voice-director",), ("script-editor",), "voice", None, "g5_guest_voice"),
    ReviewRule("studio", "studio_adapter", ("art-director",), ("continuity-supervisor",), "continuity",
               s.ContinuityBible, "g6_mood_props_outfit"),
    ReviewRule("shot_list", "shot_plan", ("producer",), ("editor", "showrunner"), "shots", s.ShotList, "g7_shot_list"),
    ReviewRule("shots", "shot_gen", ("producer",), ("continuity-supervisor",), "clips", None, "g8_shot_picks"),
    ReviewRule("rough_cut", "assemble", ("editor", "motion-designer"), ("showrunner", "qa-standards"), "rough_cut",
               None, "g9_rough_cut"),
    ReviewRule("package", "package", ("social-media-manager",), ("showrunner", "humanizer"), "package", None,
               "g10_shorts_thumbs"),
    ReviewRule("release", "release", ("release-manager",), ("qa-standards",), "release", None, "release"),
]}

COUNCIL_ADVISORS = ("showrunner", "qa-standards", "social-media-manager")
COUNCIL_CHAIRMAN = "ceo"
COUNCIL_GATES = ("g3_script", "g9_rough_cut", "release")  # §19.2: only here, to save Claude Pro usage

# Which agent authors each stage node (deterministic stages still have an owner).
STAGE_AGENT: dict[str, str] = {
    "intake": "showrunner", "resolve_guest": "researcher", "research": "researcher", "slices": "head-writer",
    "script": "head-writer", "script_qa": "head-writer", "guest_look": "art-director", "voices": "voice-director",
    "studio_adapter": "art-director", "shot_plan": "producer", "frames": "art-director", "shot_gen": "producer",
    "qa": "qa-standards", "assemble": "editor", "package": "social-media-manager", "release": "release-manager",
}

# Who writes Claude's pick at gates without a Council.
GATE_PICKER: dict[str, str] = {
    "g1_brief": "showrunner", "g2_slices": "showrunner", "g4_guest_image": "art-director",
    "g5_guest_voice": "voice-director", "g6_mood_props_outfit": "art-director", "g7_shot_list": "producer",
    "g8_shot_picks": "producer", "g10_shorts_thumbs": "social-media-manager",
}

# gate -> stage node a "redo" goes back to, and the artifact the gate shows.
GATE_REDO: dict[str, str] = {
    "g1_brief": "resolve_guest", "g2_slices": "slices", "g3_script": "script", "g4_guest_image": "guest_look",
    "g5_guest_voice": "voices", "g6_mood_props_outfit": "studio_adapter", "g7_shot_list": "shot_plan",
    "g8_shot_picks": "shot_gen", "g9_rough_cut": "assemble", "g10_shorts_thumbs": "package", "release": "release",
}
GATE_ARTIFACT: dict[str, str] = {
    "g1_brief": "brief", "g2_slices": "slices", "g3_script": "script", "g4_guest_image": "reference_set",
    "g5_guest_voice": "voice", "g6_mood_props_outfit": "studio", "g7_shot_list": "shots", "g8_shot_picks": "clips",
    "g9_rough_cut": "rough_cut", "g10_shorts_thumbs": "package", "release": "release",
}

for _r in REVIEW_TABLE.values():  # no agent approves its own work (§19.2)
    assert not set(_r.authors) & set(_r.reviewers), _r.work
