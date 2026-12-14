// Mirror of navura_core/contract.py v1.1 (spec §14.3–14.6, §23). Field names and unions match exactly;
// contract.test.ts checks every model's fields against the backend's OpenAPI snapshot (openapi.snapshot.json).
// In M2 this file is generated from the FastAPI OpenAPI schema; until then keep it in lockstep
// with contract.py by hand. Do not add fields here that the contract does not have.

// ---- vocabularies ----------------------------------------------------------------

export type Actor = "user" | "claude" | "system" | "gpu";
export type Status = "ok" | "warn" | "error";

export const STAGES = [
  "intake", "resolve_guest", "research", "slices", "script", "script_qa", "guest_look",
  "voices", "studio_adapter", "shot_plan", "frames", "shot_gen", "qa", "assemble", "package",
] as const;

export type Stage =
  | "intake" | "resolve_guest" | "research" | "slices" | "script" | "script_qa" | "guest_look"
  | "voices" | "studio_adapter" | "shot_plan" | "frames" | "shot_gen" | "qa" | "assemble" | "package"
  | "release";

export type GateId =
  | "g1_brief" | "g2_slices" | "g3_script" | "g4_guest_image" | "g5_guest_voice"
  | "g6_mood_props_outfit" | "g7_shot_list" | "g8_shot_picks" | "g9_rough_cut"
  | "g10_shorts_thumbs" | "release";

/** gate_id -> [display name, quick accept allowed] (§9). */
export const GATES: Record<GateId, readonly [string, boolean]> = {
  g1_brief: ["G1 Brief", true],
  g2_slices: ["G2 Slices", true],
  g3_script: ["G3 Script", false],
  g4_guest_image: ["G4 Guest image", false],
  g5_guest_voice: ["G5 Guest voice", false],
  g6_mood_props_outfit: ["G6 Mood, props & outfit", true],
  g7_shot_list: ["G7 Shot list", true],
  g8_shot_picks: ["G8 Shot picks", false],
  g9_rough_cut: ["G9 Rough cut", false],
  g10_shorts_thumbs: ["G10 Shorts & thumbs", false],
  release: ["Release", false],
};

export const EVENT_TYPES = [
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
] as const;

export type EventType = (typeof EVENT_TYPES)[number];

// ---- events (§14.3) ----------------------------------------------------------------

export interface Event {
  id: string; // ULID
  ts: string; // UTC ISO 8601
  episode_id: string | null;
  run_id: string | null;
  stage: string | null;
  type: string;
  actor: Actor;
  status: Status;
  summary: string;
  payload: Record<string, unknown>;
  artifacts: string[];
  duration_ms: number | null;
  parent_id: string | null;
  correlation_id: string | null;
  versions: Record<string, string>;
}

// ---- episodes (§7.2, §14.6, §23.3) -------------------------------------------------

export interface BriefField<T = unknown> {
  value: T;
  source: "user" | "auto";
  note: string;
}

export interface Brief {
  guest_name: BriefField;
  guest_type: BriefField; // human | object_brand | topic
  occasion: BriefField;
  air_date: BriefField;
  audio_language: BriefField;
  extra_audio_tracks: BriefField;
  duration_min: BriefField; // 3 | 5 | 10 | 15
  target_audience: BriefField;
  platforms: BriefField;
  context: BriefField;
  key_message: BriefField;
  must_include: BriefField;
  must_avoid: BriefField;
  facts_to_use: BriefField;
  tone: BriefField;
  cold_open_line: BriefField;
  client_name: BriefField;
  business_goal: BriefField;
  cta_line: BriefField;
  cta_link: BriefField;
  product_mentions_max: BriefField;
  guest_appearance_notes: BriefField;
  guest_voice_notes: BriefField;
  lighting_mood: BriefField;
  props: BriefField;
  music_mood: BriefField;
  uploads: BriefField;
  num_shorts: BriefField;
  thumbnail_text: BriefField;
  deadline: BriefField;
}

export type BriefKey = keyof Brief;

export type StageState =
  | "todo" | "running" | "waiting_owner" | "waiting_claude" | "waiting_gpu" | "done" | "failed";

export interface StageStatus {
  stage: string; // a STAGES entry or a GATES id
  state: StageState;
}

export type EpisodeFormat = "classic_interview" | "hot_seat" | "myth_vs_fact" | "viewer_questions" | "one_day";

export interface Episode {
  id: string; // YYYYMMDD-<guest_slug>
  guest_name: string;
  format: EpisodeFormat;
  stage: string;
  state: StageState;
  waiting_on: "owner" | "claude" | "gpu" | null;
  eta: string | null;
  priority: number;
  created_at: string;
  updated_at: string;
  stages: StageStatus[];
  last_event: Event | null;
  cost_usd: number;
  brief: Brief | null;
}

export interface EpisodeCreate {
  brief: Partial<Brief> & { guest_name: BriefField };
  transcript?: string | null;
}

// ---- gates (§7.5, §9) --------------------------------------------------------------

export interface GateOption {
  option_id: string;
  summary: string;
  artifact_paths: string[];
}

export interface GateRound {
  who: "user" | "claude";
  text: string;
  at: string;
}

export type GateStatus = "open" | "picked" | "debating" | "decided";

export interface Gate {
  episode_id: string;
  gate_id: GateId;
  name: string;
  status: GateStatus;
  quick_accept_allowed: boolean;
  options: GateOption[];
  user_pick: string | null;
  claude_pick: string | null; // null until the user has picked (blind)
  claude_reason: string | null;
  agreed: boolean | null;
  rounds: GateRound[];
  final: string | null;
  quick_accept: boolean;
  attempt: number; // increases when a "redo" reopens the gate (v1.1)
  opened_at: string;
  decided_at: string | null;
}

export interface GatePick {
  option_id: string | null; // null + quick_accept=true = "Accept Claude's pick"
  quick_accept: boolean;
}

export interface GateWhy {
  text: string;
}

export interface GateDecide {
  final: string; // an option_id, or "redo" (then note is required) to send the stage back (v1.1)
  note?: string | null;
}

export const REDO = "redo";

// ---- Claude and manual tasks (§14.1, §14.6) ----------------------------------------

export type TaskState = "pending" | "claimed" | "done" | "failed";

export interface ClaudeTask {
  id: string;
  episode_id: string;
  stage: string;
  kind: string; // research | slices | script | script_qa | shot_plan | gate_pick | gate_reply | review | council
  agent: string | null; // .claude/agents/<name> that should do it (§19, v1.1)
  status: TaskState;
  instructions: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  created_at: string;
  claimed_at: string | null;
  completed_at: string | null;
}

export interface ClaudeTaskComplete {
  output: Record<string, unknown>;
}

export interface ImageCheck {
  width: number;
  height: number;
  out_width: number;
  out_height: number;
  marks: number[][];
  mark_removed: boolean;
  face_distance: number | null;
  face_ok: boolean | null;
  notes: string[];
}

export interface ManualPick {
  path: string;
}

/** One check on a living guest's approval email (hard: a failure stops the episode). */
export interface ConsentCheck {
  name: string;
  ok: boolean;
  detail: string;
  hard: boolean;
}

/** Approval of a living guest (owner rule 2026-12-15): the uploaded email, its checks, the verdict. */
export interface ConsentStatus {
  status: "approved" | "rejected" | "reviewing";
  file: string;
  sender: string;
  date: string;
  /** voice | likeness */
  scope: string[];
  checks: ConsentCheck[];
  reasons: string[];
  review: string;
}

export interface ManualTask {
  id: string;
  episode_id: string | null;
  stage: string | null;
  kind: "nano_banana" | "consent" | "other";
  title: string;
  prompt: string;
  reference_paths: string[];
  status: "requested" | "uploaded" | "approved" | "cancelled";
  uploads: string[];
  created_at: string;
  /** The one picture this card asks for (e.g. a plate id). */
  slot: string | null;
  /** Upload path -> automatic checks (Gemini mark removed, size, face match). */
  checks: Record<string, ImageCheck>;
  /** The upload in use: the system picks, the owner may overrule. */
  picked: string | null;
  pick_reason: string | null;
  picked_by: "system" | "owner" | null;
  /** kind consent: the latest email's checks and verdict. */
  consent: ConsentStatus | null;
}

// ---- system (§14.4 /health, §14.6 System, §23.3) -----------------------------------

export interface HealthCheck {
  name: string;
  status: "green" | "amber" | "red";
  detail: string;
}

export interface Pod {
  id: string;
  provider: "runpod" | "kaggle";
  gpu: string;
  episode_id: string | null;
  started_at: string;
  cost_so_far_usd: number;
}

export interface Slot {
  used: number;
  total: number;
  queue: number;
}

export interface Health {
  ok: boolean;
  checks: HealthCheck[];
  spend_today_usd: number;
  spend_week_usd: number;
  spend_cap_usd: number;
  gpu_seconds_today: number;
  running_pods: Pod[];
  elevenlabs_credits_left: number | null;
  disk_free_gb: number;
  slots: Record<string, Slot>; // claude, mac_heavy, mac_light, gpu
  sheets_behind: number;
  last_errors: Event[];
  metrics: Record<string, number>; // §18.3 channel metrics
}

export interface ApiErrorBody {
  code: string;
  message: string;
  hint: string | null;
}

export interface Transcript {
  text: string;
  language: string | null;
}

// ---- graph order for the stage bar (§14.2) -----------------------------------------

/** Nodes and gates in the order the episode passes through them. */
export const PIPELINE: readonly string[] = [
  "intake", "resolve_guest", "g1_brief", "research", "slices", "g2_slices", "script", "script_qa",
  "g3_script", "guest_look", "g4_guest_image", "voices", "g5_guest_voice", "studio_adapter",
  "g6_mood_props_outfit", "shot_plan", "g7_shot_list", "frames", "shot_gen", "qa", "g8_shot_picks",
  "assemble", "g9_rough_cut", "package", "g10_shorts_thumbs", "release",
];

export function isGateId(id: string | null | undefined): id is GateId {
  return !!id && id in GATES;
}
