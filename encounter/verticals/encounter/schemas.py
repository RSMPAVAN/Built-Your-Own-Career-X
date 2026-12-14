"""Data model for The Encounter (spec §7, §14.2, §21.2). Pydantic v2.

The brief re-uses `navura_core.contract.Brief`. Every artifact written to
`episodes/<id>/` validates against one of these models before handoff (§20.3).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, RootModel, field_validator, model_validator

from navura_core.contract import Brief, GateOption, GateRound  # noqa: F401  (re-exported)
from navura_core.gates import ClaudePickFile, DecisionFile, DecisionRound  # noqa: F401  (§7.5, re-exported)

MAX_TALKING_SECONDS = 10.0  # C6

Segment = Literal[
    "cold_open", "intro", "reveal", "slice_1", "slice_2", "slice_3", "slice_4", "slice_5",
    "rapid_fire", "outro",
]
Camera = Literal["A1", "A2", "A3", "A4", "A5", "A6", "broll"]
EpisodeFormat = Literal["classic_interview", "hot_seat", "myth_vs_fact", "viewer_questions", "one_day"]


# ---- research (§8 stage 3) ----------------------------------------------------

class Fact(BaseModel):
    id: str
    claim: str
    source_url: str
    source_title: str = ""
    quote: bool = False  # True only when the claim is the guest's real words (§21.3)

    @field_validator("source_url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("every fact needs a source URL")
        return v


class Factsheet(BaseModel):
    guest_name: str
    facts: list[Fact] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> "Factsheet":
        ids = [f.id for f in self.facts]
        if len(ids) != len(set(ids)):
            raise ValueError("fact ids must be unique")
        return self


class GuestPlan(BaseModel):
    guest_type: Literal["human", "object_brand", "topic"]
    embodiment: str
    note: str = ""


class GuestStatus(BaseModel):
    """Is the guest a living person? (consent rule 2026-12-15). Unsure means living."""
    living: bool
    born: str = ""
    died: str = ""  # empty when living
    source_url: str = ""
    note: str = ""


class ConsentVerdict(BaseModel):
    """Claude's reading of a living guest's approval email, after the hard checks passed."""
    approved: bool
    granted_by: str  # "the guest" | "representative: <name>, <role>" | "unknown"
    scope: list[Literal["voice", "likeness"]] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


# ---- slices (§8 stage 4) ------------------------------------------------------

class SliceScores(BaseModel):
    surprise: int = Field(ge=1, le=5)
    emotion: int = Field(ge=1, le=5)
    conflict: int = Field(ge=1, le=5)
    occasion_fit: int = Field(ge=1, le=5)
    visual_potential: int = Field(ge=1, le=5)

    @property
    def total(self) -> int:
        return self.surprise + self.emotion + self.conflict + self.occasion_fit + self.visual_potential


class Slice(BaseModel):
    id: str
    title: str
    summary: str
    fact_ids: list[str] = Field(default_factory=list)
    scores: SliceScores


class Slices(BaseModel):
    candidates: list[Slice] = Field(min_length=10, max_length=10)
    chosen: list[str] = Field(min_length=5, max_length=5)

    @model_validator(mode="after")
    def _chosen_exist(self) -> "Slices":
        ids = {c.id for c in self.candidates}
        missing = [c for c in self.chosen if c not in ids]
        if missing:
            raise ValueError(f"chosen slices not in candidates: {missing}")
        return self


# ---- script (§7.3) ------------------------------------------------------------

class ScriptLine(BaseModel):
    id: str
    segment: Segment
    speaker: Literal["anchor", "guest"]
    text: str = Field(min_length=1)
    emotion: str = "neutral"
    audio_tags: list[str] = Field(default_factory=list)
    camera: Camera
    broll_ref: str | None = None
    est_seconds: float = Field(gt=0)
    fact_ids: list[str] = Field(default_factory=list)
    factual: bool = False  # line makes a factual claim -> needs fact_ids

    @model_validator(mode="after")
    def _claims_cited(self) -> "ScriptLine":
        if self.factual and not self.fact_ids:
            raise ValueError(f"line {self.id}: factual claim without fact_ids")
        if self.camera == "broll" and not self.broll_ref:
            raise ValueError(f"line {self.id}: broll camera needs broll_ref")
        return self


class VarietyFingerprint(BaseModel):
    """What the §18.2 variety check compares with the last 5 episodes."""
    cold_open_type: str
    slice_structure: str
    music: str
    broll_style: str


class Script(BaseModel):
    format: EpisodeFormat = "classic_interview"
    duration_min: int = 10
    lines: list[ScriptLine] = Field(min_length=1)
    variety: VarietyFingerprint

    @model_validator(mode="after")
    def _unique(self) -> "Script":
        ids = [ln.id for ln in self.lines]
        if len(ids) != len(set(ids)):
            raise ValueError("line ids must be unique")
        return self


class ScriptQAOutput(BaseModel):
    script: Script
    fixes: list[str] = Field(default_factory=list)


class ScriptQAReport(BaseModel):
    passed: bool
    findings: list[str]
    fixes: list[str] = Field(default_factory=list)


# ---- shots (§7.4) -------------------------------------------------------------

ShotStatus = Literal["todo", "generated", "qa_pass", "qa_fail", "approved"]


class Shot(BaseModel):
    id: str
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    type: Literal["talking", "reaction", "broll", "insert", "title"]
    angle: Camera
    speaker: Literal["anchor", "guest"] | None = None
    line_id: str | None = None
    source_frame: str
    audio_in: float = 0.0
    duration: float = Field(gt=0)
    transition: Literal["cut", "j_cut", "l_cut"] = "cut"
    status: ShotStatus = "todo"
    jl_offset: float = 0.0  # J/L cut lead/lag in seconds (read by navura_core/media/timeline.py)
    clip: str | None = None  # path to the generated clip, set by shot_gen

    @model_validator(mode="after")
    def _talking_rule(self) -> "Shot":
        if self.type == "talking" and self.duration > MAX_TALKING_SECONDS:
            raise ValueError(f"shot {self.id}: talking shot {self.duration}s > {MAX_TALKING_SECONDS}s (C6)")
        if self.end <= self.start:
            raise ValueError(f"shot {self.id}: end must be after start")
        if abs((self.end - self.start) - self.duration) > 0.05:
            raise ValueError(f"shot {self.id}: duration must equal end - start")
        if self.type == "talking" and not (self.speaker and self.line_id):
            raise ValueError(f"shot {self.id}: talking shot needs speaker and line_id")
        return self


class ShotList(BaseModel):
    shots: list[Shot] = Field(min_length=1)


# ---- gates (§7.5) -------------------------------------------------------------

class GateOptionsFile(RootModel[list[GateOption]]):
    @model_validator(mode="after")
    def _two_or_three(self) -> "GateOptionsFile":
        if not 2 <= len(self.root) <= 3:
            raise ValueError("a gate has 2-3 options (§9)")
        return self


# ---- continuity bible (§21.2) -------------------------------------------------

class ContinuityBible(BaseModel):
    outfit: str
    jewellery: str
    hair: str
    mug_position: str
    mic_position: str
    light_direction: str
    time_of_day: str


# ---- voices (§8 stage 8) and packaging (§8 stage 15), M9 real stages ----------

class VoiceBrief(BaseModel):
    """Voice Director's description of the guest's voice for ElevenLabs Voice Design."""
    description: str = Field(min_length=20, max_length=1000)  # age, era, region, personality, pace
    age: str = ""
    accent: str = ""
    pace: str = ""


class Timings(BaseModel):
    lines: list[dict[str, Any]]  # {line_id, speaker, start, end}
    total: float
    dialogue: str | None = None  # audio/dialogue.wav (real mode)
    stub: bool = False


class ShortCopy(BaseModel):
    short_id: str
    title: str = Field(min_length=1, max_length=100)
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)


class PostCopy(BaseModel):
    """post_copy.md source (§8 stage 15, §18): titles, description with sources, hashtags."""
    titles: list[str] = Field(min_length=3, max_length=3)
    description: str = Field(min_length=1)
    hashtags: list[str] = Field(default_factory=list)
    shorts: list[ShortCopy] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)  # fact source URLs for the description


# ---- agent outputs (§19) ------------------------------------------------------

class ReviewVerdict(BaseModel):
    reviewer: str
    passed: bool
    findings: list[str] = Field(default_factory=list)


class ReviewOutput(BaseModel):
    verdicts: list[ReviewVerdict] = Field(min_length=1)


class GatePickOutput(BaseModel):
    option_id: str
    reason: str = Field(min_length=1)


class AdvisorVerdict(BaseModel):
    advisor: Literal["showrunner", "qa-standards", "social-media-manager"]
    pick: str
    verdict: str = Field(min_length=1)


class CouncilOutput(BaseModel):
    advisors: list[AdvisorVerdict] = Field(min_length=3, max_length=3)
    chairman_pick: str
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def _three_advisors(self) -> "CouncilOutput":
        if {a.advisor for a in self.advisors} != {"showrunner", "qa-standards", "social-media-manager"}:
            raise ValueError("the Council has exactly Showrunner, QA & Standards and Social Media Manager")
        return self


class GateReplyOutput(BaseModel):
    text: str = Field(min_length=1)


# ---- graph state (§14.2): paths only, never big blobs -------------------------

class EpisodeState(BaseModel):
    episode_id: str
    stage: str = "intake"
    format: EpisodeFormat = "classic_interview"
    brief_path: str = ""  # relative to project root
    artifacts: dict[str, str] = Field(default_factory=dict)  # name -> path relative to project root
    gate_decisions: dict[str, str] = Field(default_factory=dict)  # gate_id -> final option or "redo"
    gate_attempts: dict[str, int] = Field(default_factory=dict)
    retry_counts: dict[str, int] = Field(default_factory=dict)  # shot_id -> QA retries
    revisions: dict[str, int] = Field(default_factory=dict)  # stage -> times sent back (redo / review)
    notes_from_user: dict[str, str] = Field(default_factory=dict)  # stage -> note (gate redo / review)
    pending_shots: list[str] = Field(default_factory=list)  # shots shot_gen must (re)generate
    errors: list[str] = Field(default_factory=list)
    route: str | None = None  # last routing decision (review / gate / qa)

    @field_validator("artifacts")
    @classmethod
    def _paths_only(cls, v: dict[str, Any]) -> dict[str, Any]:
        for k, p in v.items():
            if not isinstance(p, str) or len(p) > 512 or "\n" in p:
                raise ValueError(f"state holds paths only (artifact {k})")
        return v
