"""The shared API contract (spec §7, §9, §14.3–14.6, §23). Owned by the lead; agents do not change it.

Backend (FastAPI) serves exactly these models; the website mirrors them in
`web/app/src/api/types.ts` (generated from OpenAPI in M2); the graph (M3) writes them.
Change only through the lead, with a line in DECISIONS.md.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ---- vocabularies -------------------------------------------------------------

Actor = Literal["user", "claude", "system", "gpu"]
Status = Literal["ok", "warn", "error"]

# Graph nodes in order (§14.2). Gates are separate ids below.
STAGES: list[str] = [
    "intake", "resolve_guest", "research", "slices", "script", "script_qa", "guest_look",
    "voices", "studio_adapter", "shot_plan", "frames", "shot_gen", "qa", "assemble", "package",
]
Stage = Literal[
    "intake", "resolve_guest", "research", "slices", "script", "script_qa", "guest_look",
    "voices", "studio_adapter", "shot_plan", "frames", "shot_gen", "qa", "assemble", "package",
    "release",
]

# gate_id -> (display name, quick accept allowed §9)
GATES: dict[str, tuple[str, bool]] = {
    "g1_brief": ("G1 Brief", True),
    "g2_slices": ("G2 Slices", True),
    "g3_script": ("G3 Script", False),
    "g4_guest_image": ("G4 Guest image", False),
    "g5_guest_voice": ("G5 Guest voice", False),
    "g6_mood_props_outfit": ("G6 Mood, props & outfit", True),
    "g7_shot_list": ("G7 Shot list", True),
    "g8_shot_picks": ("G8 Shot picks", False),
    "g9_rough_cut": ("G9 Rough cut", False),
    "g10_shorts_thumbs": ("G10 Shorts & thumbs", False),
    "release": ("Release", False),
}
GateId = Literal[
    "g1_brief", "g2_slices", "g3_script", "g4_guest_image", "g5_guest_voice",
    "g6_mood_props_outfit", "g7_shot_list", "g8_shot_picks", "g9_rough_cut",
    "g10_shorts_thumbs", "release",
]

EVENT_TYPES: list[str] = [
    "episode.created",
    "stage.started", "stage.progress", "stage.completed", "stage.failed",
    "data.handoff",
    "claude.task_created", "claude.task_claimed", "claude.task_completed",
    "gate.opened", "gate.user_picked", "gate.claude_revealed", "gate.why", "gate.reply", "gate.decided",
    "gpu.submitted", "gpu.progress", "gpu.completed", "gpu.failed", "gpu.pod_stopped",
    "cost.gpu", "cost.voice",
    "manual.requested", "manual.uploaded", "manual.approved", "manual.cancelled", "manual.picked",
    "review.requested", "review.passed", "review.changes_requested",
    "qa.passed", "qa.failed",
    "graph.resumed", "graph.interrupted",
]

# ---- events (§14.3) -------------------------------------------------------------


class Event(BaseModel):
    id: str  # ULID
    ts: str  # UTC ISO 8601
    episode_id: str | None = None
    run_id: str | None = None
    stage: str | None = None
    type: str
    actor: Actor
    status: Status = "ok"
    summary: str  # one human sentence
    payload: dict[str, Any] = Field(default_factory=dict)  # ≤ 32 KB, never secrets
    artifacts: list[str] = Field(default_factory=list)  # paths relative to project root
    duration_ms: int | None = None
    parent_id: str | None = None
    correlation_id: str | None = None
    versions: dict[str, str] = Field(default_factory=dict)  # git_sha, skill_version, model ids (§16.2)


# ---- episodes (§7.2, §14.6, §23.3) ---------------------------------------------


class BriefField(BaseModel):
    value: Any = None
    source: Literal["user", "auto"] = "auto"
    note: str = ""


class Brief(BaseModel):
    """Every §7.2 field; only guest_name is required. Unknown fields are rejected."""

    model_config = {"extra": "forbid"}
    guest_name: BriefField
    guest_type: BriefField = BriefField(value="human")  # human | object_brand | topic
    occasion: BriefField = BriefField()
    air_date: BriefField = BriefField()
    audio_language: BriefField = BriefField(value="en")
    extra_audio_tracks: BriefField = BriefField(value=[])
    duration_min: BriefField = BriefField(value=10)  # 3 | 5 | 10 | 15
    target_audience: BriefField = BriefField()
    platforms: BriefField = BriefField()
    context: BriefField = BriefField()
    key_message: BriefField = BriefField()
    must_include: BriefField = BriefField(value=[])
    must_avoid: BriefField = BriefField(value=[])
    facts_to_use: BriefField = BriefField(value=[])
    tone: BriefField = BriefField()
    cold_open_line: BriefField = BriefField()
    client_name: BriefField = BriefField()
    business_goal: BriefField = BriefField()
    cta_line: BriefField = BriefField()
    cta_link: BriefField = BriefField()
    product_mentions_max: BriefField = BriefField(value=3)
    guest_appearance_notes: BriefField = BriefField()
    guest_voice_notes: BriefField = BriefField()
    lighting_mood: BriefField = BriefField()
    props: BriefField = BriefField()
    music_mood: BriefField = BriefField()
    uploads: BriefField = BriefField(value=[])
    num_shorts: BriefField = BriefField(value=8)
    thumbnail_text: BriefField = BriefField()
    deadline: BriefField = BriefField()


StageState = Literal["todo", "running", "waiting_owner", "waiting_claude", "waiting_gpu", "done", "failed"]


class StageStatus(BaseModel):
    stage: str  # a STAGES entry or a GATES id
    state: StageState


class Episode(BaseModel):
    id: str  # YYYYMMDD-<guest_slug>
    guest_name: str
    format: Literal["classic_interview", "hot_seat", "myth_vs_fact", "viewer_questions", "one_day"] = "classic_interview"
    stage: str  # current node or gate id
    state: StageState
    waiting_on: Literal["owner", "claude", "gpu"] | None = None
    eta: str | None = None  # ISO
    priority: int = 0  # higher first (§23.2)
    created_at: str
    updated_at: str
    stages: list[StageStatus] = Field(default_factory=list)  # the stage bar
    last_event: Event | None = None
    cost_usd: float = 0.0
    brief: Brief | None = None


class EpisodeCreate(BaseModel):
    brief: Brief
    transcript: str | None = None  # "Speak the full brief" transcript, if used


# ---- gates (§7.5, §9) ----------------------------------------------------------


class GateOption(BaseModel):
    option_id: str
    summary: str
    artifact_paths: list[str] = Field(default_factory=list)


class GateRound(BaseModel):
    who: Literal["user", "claude"]
    text: str
    at: str


class Gate(BaseModel):
    episode_id: str
    gate_id: GateId
    name: str
    status: Literal["open", "picked", "debating", "decided"]
    quick_accept_allowed: bool
    options: list[GateOption]
    user_pick: str | None = None
    claude_pick: str | None = None  # null until the user has picked (blind)
    claude_reason: str | None = None  # null until the user has picked
    agreed: bool | None = None
    rounds: list[GateRound] = Field(default_factory=list)
    final: str | None = None
    quick_accept: bool = False
    attempt: int = 1  # increases when a "redo" reopens the gate
    opened_at: str
    decided_at: str | None = None


class GatePick(BaseModel):
    option_id: str | None = None  # None + quick_accept=True = "Accept Claude's pick"
    quick_accept: bool = False


class GateWhy(BaseModel):
    text: str


class GateDecide(BaseModel):
    final: str  # an option_id, or "redo" (then note is required) to send the stage back
    note: str | None = None  # the user's note; goes back to the stage node on "redo"


# ---- Claude and manual tasks (§14.1, §14.6) -------------------------------------

TaskState = Literal["pending", "claimed", "done", "failed"]


class ClaudeTask(BaseModel):
    id: str
    episode_id: str
    stage: str
    kind: str  # research | slices | script | script_qa | shot_plan | gate_pick | gate_reply | review | council
    agent: str | None = None  # .claude/agents/<name> that should do it (§19)
    status: TaskState
    instructions: str
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] | None = None
    created_at: str
    claimed_at: str | None = None
    completed_at: str | None = None


class ClaudeTaskComplete(BaseModel):
    output: dict[str, Any]


class ImageCheck(BaseModel):
    """Automatic checks on an uploaded image (Gemini mark removed, size, face match)."""
    width: int
    height: int
    out_width: int
    out_height: int
    marks: list[list[int]] = Field(default_factory=list)
    mark_removed: bool = False
    face_distance: float | None = None
    face_ok: bool | None = None
    notes: list[str] = Field(default_factory=list)


class ConsentCheck(BaseModel):
    name: str
    ok: bool
    detail: str
    hard: bool = True  # a failed hard check stops the episode; a soft one is a note for the review


class ConsentStatus(BaseModel):
    """Approval of a living guest (owner rule 2026-12-15): the uploaded email, its checks, the verdict."""
    status: Literal["approved", "rejected", "reviewing"]
    file: str
    sender: str = ""
    date: str = ""
    scope: list[str] = Field(default_factory=list)  # voice | likeness
    checks: list[ConsentCheck] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)  # why it was rejected
    review: str = ""  # Claude's reading of the email (who granted it, conditions)


class ManualTask(BaseModel):
    id: str
    episode_id: str | None = None
    stage: str | None = None
    kind: Literal["nano_banana", "consent", "other"]
    title: str
    prompt: str
    reference_paths: list[str] = Field(default_factory=list)
    status: Literal["requested", "uploaded", "approved", "cancelled"]
    uploads: list[str] = Field(default_factory=list)
    created_at: str
    slot: str | None = None  # the one picture this task asks for (e.g. a plate id)
    checks: dict[str, ImageCheck] = Field(default_factory=dict)  # upload path -> automatic checks
    picked: str | None = None  # the upload in use; the system picks, the owner may overrule
    pick_reason: str | None = None
    picked_by: Literal["system", "owner"] | None = None
    consent: ConsentStatus | None = None  # kind consent: the latest email's checks and verdict


class ManualPick(BaseModel):
    path: str


# ---- system (§14.4 /health, §14.6 System, §23.3) --------------------------------


class HealthCheck(BaseModel):
    name: str
    status: Literal["green", "amber", "red"]
    detail: str


class Pod(BaseModel):
    id: str
    provider: Literal["runpod", "kaggle"]
    gpu: str
    episode_id: str | None = None
    started_at: str
    cost_so_far_usd: float


class Slot(BaseModel):
    used: int
    total: int
    queue: int


class Health(BaseModel):
    ok: bool
    checks: list[HealthCheck]
    spend_today_usd: float
    spend_week_usd: float
    spend_cap_usd: float
    gpu_seconds_today: int
    running_pods: list[Pod]
    elevenlabs_credits_left: int | None
    disk_free_gb: float
    slots: dict[str, Slot]  # claude, mac_heavy, mac_light, gpu
    sheets_behind: int  # events not yet mirrored
    last_errors: list[Event]
    metrics: dict[str, float] = Field(default_factory=dict)  # §18.3 channel metrics


class ApiError(BaseModel):
    code: str
    message: str
    hint: str | None = None


class Transcript(BaseModel):
    text: str
    language: str | None = None


# ---- endpoint list (§14.4; all under /api; no login, §14.5) ---------------------
# GET  /health                                   -> Health
# POST /episodes            EpisodeCreate         -> Episode
# GET  /episodes                                  -> list[Episode]
# GET  /episodes/{id}                             -> Episode
# POST /episodes/{id}/run                         -> Episode
# GET  /gates?status=open                         -> list[Gate]   (gate inbox, all episodes, §23.3)
# GET  /episodes/{id}/gates/{gate_id}             -> Gate (claude_pick/claude_reason null until picked)
# POST /episodes/{id}/gates/{gate_id}/pick   GatePick   -> Gate (now revealed)
# POST /episodes/{id}/gates/{gate_id}/why    GateWhy    -> Gate
# POST /episodes/{id}/gates/{gate_id}/decide GateDecide -> Gate
# POST /transcribe          multipart audio       -> Transcript
# GET  /manual-tasks                              -> list[ManualTask]
# POST /manual-tasks/{id}/upload  multipart files -> ManualTask
# POST /manual-tasks/{id}/done                    -> ManualTask
# POST /manual-tasks/{id}/pick   ManualPick       -> ManualTask  (owner overrules the system pick)
# GET  /manual-tasks/{id}/references.zip         -> zip of the references, numbered in attach order
# GET  /files/{path}                             -> read-only file from library/, assets/locked/, manual/, data/review/
# GET  /events?episode_id=&since=&type=&limit=    -> list[Event] (newest first)
# GET  /events/{id}                              -> Event (Sheets "Event ID" links here)
# GET  /events/stream?episode_id=                 -> SSE: `event: event`, `id: <ULID>`, `data: <Event JSON>`;
#                                                    honours Last-Event-ID; `: ping` every 15 s
# GET  /claude-tasks?status=                      -> list[ClaudeTask]
# POST /claude-tasks/{id}/complete ClaudeTaskComplete -> ClaudeTask
# GET  /artifacts/{episode_id}/{path}             -> file (only inside episodes/ and library/)
# Errors: HTTP 4xx/5xx with ApiError JSON. Writes need a same-origin Origin header (§14.5).
