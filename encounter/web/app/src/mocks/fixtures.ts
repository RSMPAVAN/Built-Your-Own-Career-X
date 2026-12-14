// Realistic fixtures for the mock API. Times are relative to page load so "2 min ago" stays true.
// Four episodes: one at G1 (intake just done), one waiting at G3 Script, one rendering on RunPod,
// one released. Costs follow the Starter ElevenLabs plan and RunPod A6000 pricing ($0.49/h).
import type {
  Brief, BriefField, ClaudeTask, Episode, Event, Gate, Health, ManualTask, StageState, StageStatus,
} from "@/api/types";
import { GATES, PIPELINE, isGateId } from "@/api/types";
import { ulid } from "./ulid";

export const NOW = Date.now();
export const minutesAgo = (m: number) => new Date(NOW - m * 60_000).toISOString();
export const minutesFromNow = (m: number) => new Date(NOW + m * 60_000).toISOString();

export const GIT_SHA = "34102b7";

export const EP = {
  kalam: "20261212-apj-abdul-kalam",
  vivek: "20261208-swami-vivekananda",
  amul: "20261205-amul",
  bhagat: "20261121-bhagat-singh",
} as const;

// ---- briefs -----------------------------------------------------------------------

const u = <T,>(value: T, note = ""): BriefField<T> => ({ value, source: "user", note });
const a = <T,>(value: T, note = ""): BriefField<T> => ({ value, source: "auto", note });

function brief(fields: Partial<Brief> & { guest_name: BriefField }): Brief {
  return {
    guest_type: a("human"),
    occasion: a(null),
    air_date: a(null),
    audio_language: a("en"),
    extra_audio_tracks: a([]),
    duration_min: a(10),
    target_audience: a(null),
    platforms: a(["youtube", "instagram"]),
    context: a(null),
    key_message: a(null),
    must_include: a([]),
    must_avoid: a([]),
    facts_to_use: a([]),
    tone: a(null),
    cold_open_line: a(null),
    client_name: a(null),
    business_goal: a(null),
    cta_line: a(null),
    cta_link: a(null),
    product_mentions_max: a(3),
    guest_appearance_notes: a(null),
    guest_voice_notes: a(null),
    lighting_mood: a(null),
    props: a(null),
    music_mood: a(null),
    uploads: a([]),
    num_shorts: a(8),
    thumbnail_text: a(null),
    deadline: a(null),
    ...fields,
  };
}

const briefs: Record<string, Brief> = {
  [EP.kalam]: brief({
    guest_name: u("Dr. A. P. J. Abdul Kalam"),
    occasion: u("National Science Day"),
    air_date: u("2027-02-28"),
    target_audience: a("Students 16–24 in India and the diaspora", "Guessed from occasion"),
    context: u("From newspaper boy in Rameswaram to SLV-3 and the President's house. Keep it warm, not a lecture."),
    key_message: u("Failure is part of the launch sequence."),
    must_include: u(["SLV-3 failure in 1979 and the 1980 success", "Wings of Fire"]),
    must_avoid: u(["Political controversy from 2002"]),
    tone: a("Warm, curious, light humour"),
    guest_voice_notes: a("Soft, measured Tamil-accented English, slow pace", "From archive interviews"),
    lighting_mood: a("Morning, cool daylight"),
  }),
  [EP.vivek]: brief({
    guest_name: u("Swami Vivekananda"),
    occasion: u("National Youth Day"),
    air_date: u("2027-01-12"),
    duration_min: u(10),
    audio_language: u("en"),
    extra_audio_tracks: u(["hi"]),
    target_audience: u("College students and young professionals"),
    context: u("Focus on the Chicago address of 1893 and what it cost him to get there."),
    key_message: u("Strength is life, weakness is death."),
    must_include: u(["Chicago, 11 September 1893", "Kanyakumari rock, December 1892"]),
    must_avoid: u(["Miracle claims", "Any modern political framing"]),
    tone: u("Reverent but direct; one hard question"),
    cold_open_line: a("You were given three minutes. What did you say first?"),
    guest_appearance_notes: u("Ochre robe and turban, as in the 1893 Chicago portraits"),
    lighting_mood: a("Warm evening, low amber practicals"),
    props: a("Brass lamp on the table, closed book"),
    music_mood: a("Sparse tanpura drone at cold open and outro"),
  }),
  [EP.amul]: brief({
    guest_name: u("Amul"),
    guest_type: u("object_brand"),
    occasion: u("National Milk Day (26 Nov), late release"),
    air_date: u("2026-12-15"),
    duration_min: u(10),
    target_audience: u("Founders and marketing students"),
    context: u("Brand founding story: Anand, 1946 farmers' strike, Dr. Verghese Kurien, Operation Flood."),
    key_message: u("Owned by the farmers who milk the cows."),
    client_name: u("Spec episode (not sponsored)"),
    business_goal: u("Portfolio piece for brand outreach"),
    cta_line: a("Which brand's founding story should we tell next?"),
    product_mentions_max: u(2),
    tone: u("Playful myth-vs-fact, ends proud"),
    props: u("Amul butter pack and a steel milk can on the table"),
    num_shorts: u(8),
    thumbnail_text: u("Owned by farmers?"),
    deadline: u("2026-12-14"),
  }),
  [EP.bhagat]: brief({
    guest_name: u("Bhagat Singh"),
    occasion: u("Birth anniversary (28 Sep), evergreen"),
    air_date: u("2026-12-01"),
    must_include: u(["Why I am an Atheist", "Lahore Conspiracy trial"]),
    tone: u("Sharp, young, defiant"),
  }),
};

// ---- stage bars -------------------------------------------------------------------

function stagesUpTo(current: string, state: StageState, failed: string[] = []): StageStatus[] {
  const idx = PIPELINE.indexOf(current);
  return PIPELINE.map((stage, i) => ({
    stage,
    state: failed.includes(stage) ? "failed" : i < idx ? "done" : i === idx ? state : "todo",
  }));
}

// ---- events -----------------------------------------------------------------------

type EvSeed = Omit<Partial<Event>, "ts"> & { type: string; summary: string; at: number };

function makeEvent(seed: EvSeed, episodeId: string | null, runId: string | null): Event {
  const { at, ...rest } = seed;
  const time = NOW - at * 60_000;
  return {
    id: ulid(time),
    ts: new Date(time).toISOString(),
    episode_id: episodeId,
    run_id: runId,
    stage: null,
    actor: "system",
    status: "ok",
    payload: {},
    artifacts: [],
    duration_ms: null,
    parent_id: null,
    correlation_id: null,
    versions: { git_sha: GIT_SHA },
    ...rest,
  };
}

const vivekPath = (p: string) => `episodes/${EP.vivek}/${p}`;
const amulPath = (p: string) => `episodes/${EP.amul}/${p}`;
const kalamPath = (p: string) => `episodes/${EP.kalam}/${p}`;

const vivekSeeds: EvSeed[] = [
  { at: 5760, type: "episode.created", stage: "intake", actor: "user", summary: "Brief saved for Swami Vivekananda (14 fields from you, 16 auto).", artifacts: [vivekPath("brief.json")] },
  { at: 5759, type: "stage.started", stage: "intake", summary: "Intake started." },
  { at: 5757, type: "stage.completed", stage: "intake", summary: "Intake finished; 16 empty fields filled and tagged auto.", duration_ms: 94_000 },
  { at: 5756, type: "stage.completed", stage: "resolve_guest", actor: "claude", summary: "Guest resolved as human, public figure with archive photos, no archive audio.", payload: { guest_type: "human", archive_audio: false, archive_images: 31 } },
  { at: 5755, type: "gate.opened", stage: "g1_brief", summary: "G1 Brief is waiting for you." },
  { at: 5701, type: "gate.decided", stage: "g1_brief", actor: "user", summary: "G1 Brief accepted with Claude's pick (quick accept).", payload: { final: "A", quick_accept: true } },
  { at: 5700, type: "claude.task_created", stage: "research", summary: "Research task queued for Claude.", payload: { task_id: "ct_01", kind: "research" } },
  { at: 5688, type: "claude.task_claimed", stage: "research", actor: "claude", summary: "Claude worker 1 claimed the research task." },
  { at: 5590, type: "claude.task_completed", stage: "research", actor: "claude", summary: "Factsheet written: 42 facts, 19 sources, every fact has a URL.", artifacts: [vivekPath("factsheet.json")], duration_ms: 5_880_000, payload: { facts: 42, sources: 19 } },
  { at: 5589, type: "data.handoff", stage: "research", summary: "factsheet.json handed to Slices.", payload: { from: "research", to: "slices", path: vivekPath("factsheet.json"), bytes: 48_212, sha256: "9f2c1e7a…41b0", schema: "factsheet/v1" } },
  { at: 5520, type: "review.passed", stage: "research", actor: "claude", summary: "Fact-checker passed the factsheet (2 sources replaced with primary ones)." },
  { at: 5480, type: "claude.task_completed", stage: "slices", actor: "claude", summary: "10 slices scored; top 5 picked (Chicago 1893 scores 24/25).", artifacts: [vivekPath("slices.json")], duration_ms: 2_100_000 },
  { at: 5470, type: "gate.opened", stage: "g2_slices", summary: "G2 Slices is waiting for you." },
  { at: 4320, type: "gate.user_picked", stage: "g2_slices", actor: "user", summary: "You picked option A at G2 Slices." },
  { at: 4320, type: "gate.claude_revealed", stage: "g2_slices", actor: "claude", summary: "Claude also picked A. Agreed." },
  { at: 4319, type: "gate.decided", stage: "g2_slices", actor: "user", summary: "G2 Slices decided: A." },
  { at: 4300, type: "claude.task_completed", stage: "script", actor: "claude", summary: "Three script options written (9:48 to 10:12 at 150 wpm).", artifacts: [vivekPath("gates/g3_script/option_A/script.json"), vivekPath("gates/g3_script/option_B/script.json"), vivekPath("gates/g3_script/option_C/script.json")], duration_ms: 3_400_000 },
  { at: 4200, type: "claude.task_completed", stage: "script_qa", actor: "claude", summary: "Script QA: 61 claims traced to fact ids; must-include present; 1 line rewritten in option B.", payload: { claims: 61, untraced: 0, fixed_lines: ["B-14"] }, artifacts: [vivekPath("gates/g3_script/qa_report.json")] },
  { at: 4150, type: "review.changes_requested", stage: "script_qa", actor: "claude", status: "warn", summary: "Story editor flagged option C: format repeats an episode from 2 weeks ago." },
  { at: 4110, type: "review.passed", stage: "script_qa", actor: "claude", summary: "Council of 5 reviewed all three options; 4 of 5 lean A." },
  { at: 4100, type: "claude.task_completed", stage: "g3_script", actor: "claude", summary: "Claude's pick for G3 Script written before asking you (hidden until you pick).", payload: { file: vivekPath("gates/g3_script.claude.json") } },
  { at: 4099, type: "gate.opened", stage: "g3_script", summary: "G3 Script is waiting for you: 3 options.", payload: { options: 3, quick_accept_allowed: false } },
  { at: 4098, type: "graph.interrupted", stage: "g3_script", summary: "Graph paused at G3 Script." },
];

const amulSeeds: EvSeed[] = [
  { at: 10080, type: "episode.created", stage: "intake", actor: "user", summary: "Brief saved for Amul (brand episode, 17 fields from you).", artifacts: [amulPath("brief.json")] },
  { at: 10070, type: "stage.completed", stage: "resolve_guest", actor: "claude", summary: "Resolved as object_brand: product as hero prop, Dr. Verghese Kurien persona as guest." },
  { at: 7200, type: "gate.decided", stage: "g3_script", actor: "user", summary: "G3 Script decided: B (you and Claude disagreed; 1 round).", payload: { user_pick: "B", claude_pick: "A", final: "B", agreed: false } },
  { at: 6900, type: "gate.decided", stage: "g4_guest_image", actor: "user", summary: "G4 Guest image decided: option 2 (three-quarter, 1970s)." },
  { at: 5800, type: "cost.voice", stage: "voices", actor: "system", summary: "ElevenLabs Voice Design: 3 candidates for Kurien ($0.41).", payload: { provider: "elevenlabs", units: 2_900, unit: "characters", usd: 0.41 } },
  { at: 5700, type: "cost.voice", stage: "voices", summary: "ElevenLabs dialogue lines: 74 lines ($0.81).", payload: { provider: "elevenlabs", units: 5_700, unit: "characters", usd: 0.81 } },
  { at: 5600, type: "gate.decided", stage: "g5_guest_voice", actor: "user", summary: "G5 Guest voice decided: candidate 3 (warmer, slower)." },
  { at: 4300, type: "gate.decided", stage: "g6_mood_props_outfit", actor: "user", summary: "G6 decided: teal silk saree, warm daylight, butter pack + milk can (quick accept).", payload: { quick_accept: true } },
  { at: 4200, type: "claude.task_completed", stage: "shot_plan", actor: "claude", summary: "Shot list: 96 shots, median 5.8 s, B-roll 17%, no talking shot over 10 s.", artifacts: [amulPath("shots.json")] },
  { at: 4100, type: "gate.decided", stage: "g7_shot_list", actor: "user", summary: "G7 Shot list accepted (quick accept)." },
  { at: 2900, type: "stage.completed", stage: "frames", summary: "48 first frames composited (RunPod composite job).", duration_ms: 1_860_000, artifacts: [amulPath("frames/A4-012.png"), amulPath("frames/A3-007.png")] },
  { at: 2899, type: "manual.requested", stage: "frames", summary: "Manual task: Nano Banana composite for shot A4-031 (hand over milk can).", payload: { task_id: "mt_01" } },
  { at: 1440, type: "gpu.submitted", stage: "shot_gen", actor: "gpu", summary: "Batch 1 (24 talking shots) submitted to RunPod RTX A6000.", payload: { provider: "runpod", gpu: "RTX A6000", job: "talking_shot", shots: 24 } },
  { at: 1310, type: "gpu.completed", stage: "shot_gen", actor: "gpu", summary: "Batch 1 done: 24 clips at 720p, 7,620 GPU seconds.", payload: { provider: "runpod", gpu_seconds: 7_620 } },
  { at: 1309, type: "cost.gpu", stage: "shot_gen", summary: "RunPod batch 1: 2.12 GPU hours ($1.04).", payload: { provider: "runpod", units: 7_620, unit: "gpu_seconds", usd: 1.04 } },
  { at: 1308, type: "gpu.pod_stopped", stage: "shot_gen", actor: "gpu", summary: "Pod rp-7f2k stopped after batch 1." },
  { at: 1200, type: "qa.failed", stage: "qa", status: "warn", summary: "QA: 3 of 24 clips failed lip-sync (energy vs mouth-open below 0.62); queued for retry.", payload: { failed: ["A4-019", "A4-023", "A2-041"], threshold: 0.62 } },
  { at: 1100, type: "gpu.failed", stage: "shot_gen", actor: "gpu", status: "error", summary: "Retry of A4-019 hit CUDA out of memory on 720p; retrying at 640p.", payload: { provider: "runpod", error: "CUDA out of memory", shot: "A4-019" } },
  { at: 47, type: "gpu.submitted", stage: "shot_gen", actor: "gpu", summary: "Batch 2 (24 talking shots + 3 retries) submitted to RunPod RTX A6000.", payload: { provider: "runpod", gpu: "RTX A6000", job: "talking_shot", shots: 27, pod_id: "rp-9c4m" } },
  { at: 30, type: "gpu.progress", stage: "shot_gen", actor: "gpu", summary: "Batch 2: 9 of 27 shots rendered.", payload: { shots_done: 9, shots_total: 27, pct: 33, gpu_seconds: 1_520 } },
  { at: 12, type: "gpu.progress", stage: "shot_gen", actor: "gpu", summary: "Batch 2: 14 of 27 shots rendered.", payload: { shots_done: 14, shots_total: 27, pct: 52, gpu_seconds: 2_390 }, artifacts: [amulPath("clips/A3-007_v1.mp4")] },
  { at: 2, type: "gpu.progress", stage: "shot_gen", actor: "gpu", summary: "Batch 2: 15 of 27 shots rendered.", payload: { shots_done: 15, shots_total: 27, pct: 56, gpu_seconds: 2_760 } },
];

const kalamSeeds: EvSeed[] = [
  { at: 26, type: "episode.created", stage: "intake", actor: "user", summary: "Brief saved for Dr. A. P. J. Abdul Kalam (spoken brief, 7 fields from you).", artifacts: [kalamPath("brief.json")] },
  { at: 25, type: "stage.started", stage: "intake", summary: "Intake started." },
  { at: 24, type: "claude.task_completed", stage: "intake", actor: "claude", summary: "Transcript mapped to 7 fields; 23 filled as auto.", duration_ms: 61_000 },
  { at: 22, type: "stage.completed", stage: "resolve_guest", actor: "claude", summary: "Guest resolved as human with archive audio (5 interviews, 41 min).", payload: { guest_type: "human", archive_audio_minutes: 41 } },
  { at: 21, type: "claude.task_completed", stage: "g1_brief", actor: "claude", summary: "Claude's pick for G1 Brief written (hidden until you pick)." },
  { at: 21, type: "gate.opened", stage: "g1_brief", summary: "G1 Brief is waiting for you: 2 options, quick accept allowed.", payload: { options: 2, quick_accept_allowed: true } },
  { at: 21, type: "graph.interrupted", stage: "g1_brief", summary: "Graph paused at G1 Brief." },
];

const bhagatSeeds: EvSeed[] = [
  { at: 30240, type: "episode.created", stage: "intake", actor: "user", summary: "Brief saved for Bhagat Singh." },
  { at: 15840, type: "gate.decided", stage: "g9_rough_cut", actor: "user", summary: "G9 Rough cut approved after 1 round of notes." },
  { at: 15000, type: "stage.completed", stage: "package", summary: "8 Shorts, 3 thumbnails and post copy ready." },
  { at: 14700, type: "gate.decided", stage: "release", actor: "user", summary: "Released: long-form on YouTube, 8 Shorts scheduled." },
];

const systemSeeds: EvSeed[] = [
  { at: 180, type: "gpu.failed", actor: "gpu", status: "error", summary: "Kaggle fallback check failed: API token expires in 2 days.", payload: { provider: "kaggle", error: "token_expiring" } },
];

export function seedEvents(): Event[] {
  const all = [
    ...vivekSeeds.map((s) => makeEvent(s, EP.vivek, "run_v1")),
    ...amulSeeds.map((s) => makeEvent(s, EP.amul, "run_a3")),
    ...kalamSeeds.map((s) => makeEvent(s, EP.kalam, "run_k1")),
    ...bhagatSeeds.map((s) => makeEvent(s, EP.bhagat, "run_b2")),
    ...systemSeeds.map((s) => makeEvent(s, null, null)),
  ];
  return all.sort((x, y) => (x.ts < y.ts ? 1 : -1));
}

// ---- episodes ---------------------------------------------------------------------

export function seedEpisodes(events: Event[]): Episode[] {
  const lastFor = (id: string) => events.find((e) => e.episode_id === id) ?? null;
  const list: Episode[] = [
    {
      id: EP.kalam, guest_name: "Dr. A. P. J. Abdul Kalam", format: "classic_interview",
      stage: "g1_brief", state: "waiting_owner", waiting_on: "owner", eta: null, priority: 1,
      created_at: minutesAgo(26), updated_at: minutesAgo(21), stages: stagesUpTo("g1_brief", "waiting_owner"),
      last_event: lastFor(EP.kalam), cost_usd: 0, brief: briefs[EP.kalam],
    },
    {
      id: EP.vivek, guest_name: "Swami Vivekananda", format: "classic_interview",
      stage: "g3_script", state: "waiting_owner", waiting_on: "owner", eta: null, priority: 2,
      created_at: minutesAgo(5760), updated_at: minutesAgo(4098), stages: stagesUpTo("g3_script", "waiting_owner"),
      last_event: lastFor(EP.vivek), cost_usd: 0, brief: briefs[EP.vivek],
    },
    {
      id: EP.amul, guest_name: "Amul", format: "myth_vs_fact",
      stage: "shot_gen", state: "waiting_gpu", waiting_on: "gpu", eta: minutesFromNow(38), priority: 3,
      created_at: minutesAgo(10080), updated_at: minutesAgo(2), stages: stagesUpTo("shot_gen", "waiting_gpu"),
      last_event: lastFor(EP.amul), cost_usd: 4.86, brief: briefs[EP.amul],
    },
    {
      id: EP.bhagat, guest_name: "Bhagat Singh", format: "hot_seat",
      stage: "release", state: "done", waiting_on: null, eta: null, priority: 0,
      created_at: minutesAgo(30240), updated_at: minutesAgo(14700),
      stages: PIPELINE.map((stage) => ({ stage, state: "done" as const })),
      last_event: lastFor(EP.bhagat), cost_usd: 11.42, brief: briefs[EP.bhagat],
    },
  ];
  return list;
}

// ---- gates ------------------------------------------------------------------------

function gate(partial: Partial<Gate> & Pick<Gate, "episode_id" | "gate_id" | "options" | "opened_at">): Gate {
  const [name, quick] = GATES[partial.gate_id];
  return {
    name, status: "open", quick_accept_allowed: quick, user_pick: null, claude_pick: null,
    claude_reason: null, agreed: null, rounds: [], final: null, quick_accept: false, attempt: 1, decided_at: null,
    ...partial,
  };
}

export function seedGates(): Gate[] {
  return [
    gate({
      episode_id: EP.vivek, gate_id: "g3_script", opened_at: minutesAgo(4099),
      options: [
        { option_id: "A", summary: "Cold open on the ovation in Chicago, 11 Sep 1893. Slices lead with the Parliament speech; hard question: why leave the monastery to wander India on foot? Runs 10:12; hook at 0:06.", artifact_paths: [vivekPath("gates/g3_script/option_A/script.json"), vivekPath("gates/g3_script/option_A/read_through.webm")] },
        { option_id: "B", summary: "Cold open on three nights meditating on the Kanyakumari rock, Dec 1892. Slices run in story order; hard question: his illness and death at 39. Runs 9:48; hook at 0:19.", artifact_paths: [vivekPath("gates/g3_script/option_B/script.json")] },
        { option_id: "C", summary: "Cold open on a 19-year-old viewer's question. Viewer-questions format; hard question: who paid for the voyage to America? Runs 10:05; hook at 0:09.", artifact_paths: [vivekPath("gates/g3_script/option_C/script.json")] },
      ],
      claude_pick: "A",
      claude_reason: "A puts the most recognised 20 seconds of his life in the cold open and pays it off in slice 1; the hook lands at 0:06. B's cold open needs context first (hook at 0:19, over the 15 s rule). C repeats the viewer-questions format we used two episodes ago and fails the variety check.",
    }),
    gate({
      episode_id: EP.kalam, gate_id: "g1_brief", opened_at: minutesAgo(21),
      options: [
        { option_id: "A", summary: "Your brief as given plus auto fields: 10 min, English, students 16–24, arc from Rameswaram to Rashtrapati Bhavan, SLV-3 failure as the hard question.", artifact_paths: [kalamPath("gates/g1_brief/option_A/brief.json")] },
        { option_id: "B", summary: "Same brief cut to 5 min for a Shorts-first audience; drops the Pokhran slice and the President years.", artifact_paths: [kalamPath("gates/g1_brief/option_B/brief.json")] },
      ],
      claude_pick: "A",
      claude_reason: "National Science Day rewards the long arc and A keeps the SLV-3 failure you asked for. B drops two must-include moments to hit 5 minutes.",
    }),
    gate({
      episode_id: EP.vivek, gate_id: "g2_slices", opened_at: minutesAgo(5470), status: "decided",
      options: [
        { option_id: "A", summary: "Chicago 1893, Kanyakumari rock, Belur Math, letters to Alasinga, last days.", artifact_paths: [vivekPath("slices.json")] },
        { option_id: "B", summary: "Childhood as Narendranath, Ramakrishna, Chicago 1893, Belur Math, last days.", artifact_paths: [vivekPath("slices.json")] },
      ],
      user_pick: "A", claude_pick: "A", claude_reason: "A front-loads the two strongest scenes.", agreed: true, final: "A",
      decided_at: minutesAgo(4319),
    }),
    gate({
      episode_id: EP.amul, gate_id: "g3_script", opened_at: minutesAgo(7300), status: "decided",
      options: [
        { option_id: "A", summary: "Myth: Amul is a company. Fact: 3.6 million farmers own it.", artifact_paths: [amulPath("script.json")] },
        { option_id: "B", summary: "Myth: Kurien loved milk. Fact: he never drank it.", artifact_paths: [amulPath("script.json")] },
      ],
      user_pick: "B", claude_pick: "A", agreed: false, final: "B", decided_at: minutesAgo(7200),
      claude_reason: "A's opening myth is the brand's core message.",
      rounds: [
        { who: "user", text: "B is the better hook. Nobody expects the milk man to hate milk.", at: minutesAgo(7230) },
        { who: "claude", text: "Fair: B's hook tested stronger in the first 5 seconds. A's message can move to the outro. I'd go with B.", at: minutesAgo(7215) },
      ],
    }),
  ];
}

/** Options for G8 Shot picks, opened by the simulator when Amul's batch 2 finishes. */
export function amulG8(): Gate {
  return gate({
    episode_id: EP.amul, gate_id: "g8_shot_picks", opened_at: new Date().toISOString(),
    options: [
      { option_id: "v1", summary: "A3-007 variant 1: Kurien close-up, slight head turn on 'farmers'; face similarity 0.91, lip-sync 0.78.", artifact_paths: [amulPath("clips/A3-007_v1.mp4"), amulPath("frames/A3-007_v1.png")] },
      { option_id: "v2", summary: "A3-007 variant 2: steadier, eyes to anchor on the last word; face similarity 0.93, lip-sync 0.74.", artifact_paths: [amulPath("clips/A3-007_v2.mp4"), amulPath("frames/A3-007_v2.png")] },
    ],
    claude_pick: "v2",
    claude_reason: "v2 holds the eyeline to the anchor, which matches the next reverse shot; v1's head turn breaks the 180-degree read.",
  });
}

// ---- Claude tasks -----------------------------------------------------------------

/** .claude/agents/<name> per task kind (§19). */
export const AGENT_FOR: Record<string, string> = {
  research: "researcher", slices: "head-writer", script: "head-writer", script_qa: "script-editor",
  shot_plan: "editor", gate_pick: "showrunner", gate_reply: "showrunner", council: "showrunner", review: "qa-standards",
};

export function seedClaudeTasks(): ClaudeTask[] {
  const t = (p: Partial<ClaudeTask> & Pick<ClaudeTask, "id" | "episode_id" | "stage" | "kind" | "status" | "instructions" | "created_at">): ClaudeTask => ({
    input: {}, output: null, claimed_at: null, completed_at: null, ...p, agent: p.agent ?? AGENT_FOR[p.kind] ?? null,
  });
  return [
    t({ id: "ct_09", episode_id: EP.amul, stage: "qa", kind: "review", status: "pending", created_at: minutesAgo(6),
      instructions: "Review the QA report for batch 2 shots 1–14. Flag any clip where the eyeline breaks the 180-degree line or the mic placement differs from the plate.",
      input: { qa_report: amulPath("qa/batch2_partial.json"), shots: 14 } }),
    t({ id: "ct_08", episode_id: EP.amul, stage: "frames", kind: "review", agent: "continuity-supervisor", status: "claimed", created_at: minutesAgo(19), claimed_at: minutesAgo(4),
      instructions: "Continuity Supervisor: check 48 composited frames against plate_master for light direction, table props and outfit.",
      input: { frames_dir: amulPath("frames/"), reference: "assets/locked/studio/plate_master.png" } }),
    t({ id: "ct_07", episode_id: EP.kalam, stage: "g1_brief", kind: "gate_pick", status: "done", created_at: minutesAgo(22), claimed_at: minutesAgo(22), completed_at: minutesAgo(21),
      instructions: "Pick between the two brief options for G1 and write the reason before the owner is asked.",
      input: { options: [kalamPath("gates/g1_brief/option_A/brief.json"), kalamPath("gates/g1_brief/option_B/brief.json")] },
      output: { option_id: "A", reason: "Keeps the SLV-3 failure and both must-include items." } }),
    t({ id: "ct_06", episode_id: EP.vivek, stage: "g3_script", kind: "gate_pick", status: "done", created_at: minutesAgo(4105), claimed_at: minutesAgo(4104), completed_at: minutesAgo(4100),
      instructions: "Pick the strongest of three script options and write the reason to gates/g3_script.claude.json.",
      input: { options: ["A", "B", "C"] }, output: { option_id: "A", written_to: vivekPath("gates/g3_script.claude.json") } }),
    t({ id: "ct_05", episode_id: EP.vivek, stage: "script_qa", kind: "council", status: "done", created_at: minutesAgo(4180), claimed_at: minutesAgo(4178), completed_at: minutesAgo(4110),
      instructions: "Run the council of 5 advisors on the three G3 script options.",
      input: { options: 3 }, output: { lean: { A: 4, B: 1, C: 0 }, verdict: "A, with B's Kanyakumari image moved into slice 2" } }),
    t({ id: "ct_04", episode_id: EP.vivek, stage: "script_qa", kind: "script_qa", status: "done", created_at: minutesAgo(4290), claimed_at: minutesAgo(4288), completed_at: minutesAgo(4200),
      instructions: "Trace every claim to fact ids; check must_include and must_avoid; check the hook lands in the first 15 s.",
      input: { scripts: 3, factsheet: vivekPath("factsheet.json") }, output: { claims: 61, untraced: 0, fixed_lines: ["B-14"] } }),
    t({ id: "ct_03", episode_id: EP.vivek, stage: "script", kind: "script", status: "done", created_at: minutesAgo(4400), claimed_at: minutesAgo(4398), completed_at: minutesAgo(4300),
      instructions: "Write three script options from the approved slices, about 1,500 words each, blueprint §8 stage 5.",
      input: { slices: vivekPath("slices.json"), duration_min: 10 }, output: { options: 3, words: [1528, 1470, 1511] } }),
    t({ id: "ct_01", episode_id: EP.vivek, stage: "research", kind: "research", status: "done", created_at: minutesAgo(5700), claimed_at: minutesAgo(5688), completed_at: minutesAgo(5590),
      instructions: "Research Swami Vivekananda: Wikipedia, Wikidata, Ramakrishna Mission archives, Chicago Parliament records. Every fact needs a URL.",
      input: { brief: vivekPath("brief.json") }, output: { facts: 42, sources: 19, factsheet: vivekPath("factsheet.json") } }),
  ];
}

// ---- manual tasks -----------------------------------------------------------------

export function seedManualTasks(): ManualTask[] {
  return [
    {
      id: "mt_01", episode_id: EP.amul, stage: "frames", kind: "nano_banana", status: "requested", created_at: minutesAgo(2899),
      title: "Composite Kurien into the A4 guest-chair plate, handing over the milk can",
      prompt: "Using image 1 (studio angle A4, empty guest chair) and image 2 (Dr. Verghese Kurien, three-quarter, 1970s), place him seated in the right chair, wearing the grey bandhgala from image 2, both hands on a steel milk can on the table. Keep the room, lights, mic arm and window exactly as in image 1. Photoreal, 16:9, no text.",
      reference_paths: [amulPath("frames/A4_plate.png"), "library/guests/verghese-kurien/reference_set/three_quarter.jpg", amulPath("frames/A4-012.png")],
      uploads: [], slot: "A4-012", checks: {}, picked: null, pick_reason: null, picked_by: null, consent: null,
    },
    {
      id: "mt_02", episode_id: null, stage: null, kind: "other", status: "requested", created_at: minutesAgo(180),
      title: "Renew the Kaggle API token (expires in 2 days)",
      prompt: "Open kaggle.com → Settings → API → Create New Token, then upload the new kaggle.json here. It is stored in ~/.kaggle/ and never in git.",
      reference_paths: [], uploads: [], slot: null, checks: {}, picked: null, pick_reason: null, picked_by: null, consent: null,
    },
    {
      id: "mt_03", episode_id: EP.bhagat, stage: "studio_adapter", kind: "nano_banana", status: "approved", created_at: minutesAgo(25000),
      title: "New outfit for Nithya: off-white khadi saree with a thin red border",
      prompt: "Using Nithya's reference images, keep her face, hair and build identical; change only the clothing to an off-white handloom khadi saree with a thin red border, plain blouse. Seated, studio angle A3, same light.",
      reference_paths: ["library/anchor/nithya_front.png", "library/anchor/nithya_three_quarter.png"],
      uploads: ["library/wardrobe/khadi_offwhite/front.png", "library/wardrobe/khadi_offwhite/three_quarter.png", "library/wardrobe/khadi_offwhite/seated_a3.png"],
      slot: "outfit", picked: "library/wardrobe/khadi_offwhite/front.png", pick_reason: "closest face match (0.34), 2400x1350, best of 3", picked_by: "system", consent: null,
      checks: {
        "library/wardrobe/khadi_offwhite/front.png": { width: 2720, height: 1530, out_width: 2400, out_height: 1350, marks: [[2422, 1222, 2553, 1357]], mark_removed: true, face_distance: 0.34, face_ok: true, notes: ["Gemini mark removed by cropping to 2400x1350"] },
        "library/wardrobe/khadi_offwhite/three_quarter.png": { width: 2720, height: 1530, out_width: 2400, out_height: 1350, marks: [[2422, 1222, 2553, 1357]], mark_removed: true, face_distance: 0.41, face_ok: true, notes: ["Gemini mark removed by cropping to 2400x1350"] },
        "library/wardrobe/khadi_offwhite/seated_a3.png": { width: 2720, height: 1530, out_width: 2400, out_height: 1350, marks: [[2422, 1222, 2553, 1357]], mark_removed: true, face_distance: 0.66, face_ok: false, notes: ["Gemini mark removed by cropping to 2400x1350", "face does not match the references (distance 0.66); regenerate"] },
      },
    },
    {
      id: "mt_04", episode_id: null, stage: "resolve_guest", kind: "consent", status: "requested", created_at: minutesAgo(12),
      title: "Approval from Ravi Kumar (living guest)",
      prompt: "Ravi Kumar is a living person, so this episode needs their written approval before any voice or likeness is generated. Upload the approval email as an .eml file (Gmail: open it, ⋮ → Download message).",
      reference_paths: [], uploads: ["manual/mt_04/approval.eml"], slot: null, checks: {}, picked: null, pick_reason: null, picked_by: null,
      consent: {
        status: "rejected", file: "approval.eml", sender: "Ravi Kumar <ravi@gmail.com>", date: "2026-12-14T10:02:00+05:30", scope: ["voice"],
        checks: [
          { name: "email_file", ok: true, detail: "email from Ravi Kumar <ravi@gmail.com>", hard: true },
          { name: "sender_verified", ok: true, detail: "DKIM pass for gmail.com (checked by mx.google.com)", hard: true },
          { name: "sender_domain", ok: false, detail: "gmail.com is a free mail domain: the review must confirm the sender is the guest or their representative", hard: false },
          { name: "names_guest", ok: true, detail: "names Ravi Kumar", hard: true },
          { name: "grants_approval", ok: true, detail: "grants approval: \"I approve\"", hard: true },
          { name: "covers_ai", ok: true, detail: "covers AI-generated use", hard: true },
          { name: "covers_voice", ok: true, detail: "covers the voice", hard: true },
          { name: "covers_likeness", ok: false, detail: "does not cover the face / likeness", hard: true },
          { name: "date", ok: true, detail: "dated 2026-12-14", hard: true },
        ],
        reasons: ["does not cover the face / likeness"], review: "",
      },
    },
  ];
}

// ---- health -----------------------------------------------------------------------

export function seedHealth(events: Event[]): Health {
  return {
    ok: true,
    checks: [
      { name: "Database", status: "green", detail: "SQLite WAL, 18.2 MB, last write 2 s ago" },
      { name: "Claude workers", status: "green", detail: "2 workers, 1 busy" },
      { name: "RunPod", status: "green", detail: "API reachable, 1 pod running" },
      { name: "Kaggle", status: "amber", detail: "Token expires in 2 days" },
      { name: "ElevenLabs", status: "green", detail: "Key valid, Starter plan" },
      { name: "Google Sheets mirror", status: "amber", detail: "3 events behind, retrying" },
      { name: "Disk", status: "green", detail: "142.6 GB free of 460 GB" },
    ],
    spend_today_usd: 1.84,
    spend_week_usd: 9.62,
    spend_cap_usd: 3,
    gpu_seconds_today: 3_120,
    running_pods: [
      { id: "rp-9c4m", provider: "runpod", gpu: "RTX A6000 48 GB", episode_id: EP.amul, started_at: minutesAgo(47), cost_so_far_usd: 0.38 },
    ],
    elevenlabs_credits_left: 18_450,
    disk_free_gb: 142.6,
    slots: {
      claude: { used: 1, total: 2, queue: 1 },
      mac_heavy: { used: 0, total: 1, queue: 0 },
      mac_light: { used: 1, total: 2, queue: 0 },
      gpu: { used: 1, total: 1, queue: 2 },
    },
    sheets_behind: 3,
    last_errors: events.filter((e) => e.status === "error").slice(0, 5),
    metrics: {
      subscribers: 412,
      watch_hours: 38.5,
      shorts_views: 18_230,
      avg_view_duration_s: 214,
      shorts_swipe_away_pct: 41.2,
      ig_nonfollower_reach_pct: 63,
    },
  };
}

export function isOwnerStage(stage: string): boolean {
  return isGateId(stage);
}
