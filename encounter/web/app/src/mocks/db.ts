// In-memory, stateful mock backend. Mirrors what the FastAPI server + graph will do (§9, §14, §23)
// closely enough to exercise every page: blind gate picks, Claude replies, uploads, Run, SSE events.
import type {
  Brief, BriefField, ClaudeTask, Episode, EpisodeCreate, Event, Gate, GateDecide, GateId, GatePick, Health,
  ManualTask, StageState,
} from "@/api/types";
import { GATES, PIPELINE, isGateId } from "@/api/types";
import {
  GIT_SHA, amulG8, seedClaudeTasks, seedEpisodes, seedEvents, seedGates, seedHealth, seedManualTasks,
} from "./fixtures";
import { ulid } from "./ulid";

export class MockHttpError extends Error {
  constructor(public status: number, public code: string, message: string, public hint: string | null = null) {
    super(message);
  }
}

type Listener = (e: Event) => void;

export interface MockDb {
  episodes: Episode[];
  gates: Gate[];
  events: Event[];
  claudeTasks: ClaudeTask[];
  manualTasks: ManualTask[];
  health: Health;
  listeners: Set<Listener>;
  /** Delay before Claude's debate reply (ms). */
  replyDelayMs: number;
  timers: ReturnType<typeof setTimeout>[];
}

export function createDb(): MockDb {
  const events = seedEvents();
  return {
    episodes: seedEpisodes(events),
    gates: seedGates(),
    events,
    claudeTasks: seedClaudeTasks(),
    manualTasks: seedManualTasks(),
    health: seedHealth(events),
    listeners: new Set(),
    replyDelayMs: 2500,
    timers: [],
  };
}

export function disposeDb(db: MockDb) {
  db.timers.forEach(clearTimeout);
  db.timers = [];
  db.listeners.clear();
}

const later = (db: MockDb, ms: number, fn: () => void) => {
  db.timers.push(setTimeout(fn, ms));
};

const clone = <T,>(v: T): T => structuredClone(v);

// ---- events -----------------------------------------------------------------------

export function emit(db: MockDb, partial: Partial<Event> & Pick<Event, "type" | "summary">): Event {
  const now = Date.now();
  const ev: Event = {
    id: ulid(now),
    ts: new Date(now).toISOString(),
    episode_id: null,
    run_id: null,
    stage: null,
    actor: "system",
    status: "ok",
    payload: {},
    artifacts: [],
    duration_ms: null,
    parent_id: null,
    correlation_id: null,
    versions: { git_sha: GIT_SHA },
    ...partial,
  };
  db.events.unshift(ev);
  if (ev.episode_id) {
    const ep = db.episodes.find((e) => e.id === ev.episode_id);
    if (ep) {
      ep.last_event = ev;
      ep.updated_at = ev.ts;
    }
  }
  if (ev.status === "error") db.health.last_errors = [ev, ...db.health.last_errors].slice(0, 5);
  db.health.sheets_behind = Math.min(db.health.sheets_behind + 1, 12);
  db.listeners.forEach((l) => l(ev));
  return ev;
}

export function subscribe(db: MockDb, l: Listener): () => void {
  db.listeners.add(l);
  return () => db.listeners.delete(l);
}

export function listEvents(db: MockDb, q: { episode_id?: string | null; since?: string | null; type?: string | null; limit?: number }): Event[] {
  const limit = Math.min(q.limit ?? 200, 1000);
  // `since` is an event id (ULID) like the backend; anything newer in log order is returned.
  const cut = q.since ? db.events.findIndex((e) => e.id === q.since) : -1;
  const pool = cut >= 0 ? db.events.slice(0, cut) : q.since ? db.events.filter((e) => e.ts > q.since!) : db.events;
  return pool
    .filter((e) => (!q.episode_id || e.episode_id === q.episode_id) && (!q.type || e.type === q.type))
    .slice(0, limit)
    .map(clone);
}

/** Events after `lastId` in emit order (oldest first) for SSE resume. */
export function eventsAfter(db: MockDb, lastId: string): Event[] {
  const cut = db.events.findIndex((e) => e.id === lastId);
  return cut > 0 ? db.events.slice(0, cut).reverse().map(clone) : [];
}

// ---- episodes ---------------------------------------------------------------------

export function getEpisode(db: MockDb, id: string): Episode {
  const ep = db.episodes.find((e) => e.id === id);
  if (!ep) throw new MockHttpError(404, "episode_not_found", `No episode with id ${id}.`, "Check the id on the Episodes page.");
  return ep;
}

export function listEpisodes(db: MockDb): Episode[] {
  return clone([...db.episodes].sort((a, b) => b.priority - a.priority || (a.updated_at < b.updated_at ? 1 : -1)));
}

export function setStage(db: MockDb, id: string, stage: string, state: StageState, waitingOn: Episode["waiting_on"] = null) {
  const ep = getEpisode(db, id);
  const idx = PIPELINE.indexOf(stage);
  ep.stage = stage;
  ep.state = state;
  ep.waiting_on = waitingOn;
  ep.stages = PIPELINE.map((s, i) => ({
    stage: s,
    state: i < idx ? "done" : i === idx ? state : "todo",
  }));
}

const slug = (s: string) =>
  s.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "guest";

function istDateStamp(d = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  return parts.replaceAll("-", "");
}

const BRIEF_DEFAULTS: Record<string, unknown> = {
  guest_type: "human", audio_language: "en", extra_audio_tracks: [], duration_min: 10, must_include: [],
  must_avoid: [], facts_to_use: [], product_mentions_max: 3, uploads: [], num_shorts: 8,
};

export function createEpisode(db: MockDb, body: EpisodeCreate): Episode {
  const name = String(body?.brief?.guest_name?.value ?? "").trim();
  if (!name) throw new MockHttpError(422, "guest_name_required", "Guest name is required.", "Type or speak the guest's name.");
  const id = `${istDateStamp()}-${slug(name)}`;
  if (db.episodes.some((e) => e.id === id)) {
    throw new MockHttpError(409, "episode_exists", `An episode for ${name} already exists today.`, "Open it from the Episodes page.");
  }
  const brief = {} as Record<string, BriefField>;
  const keys = Object.keys(seedEpisodes(db.events)[0].brief!) as (keyof Brief)[];
  for (const k of keys) {
    const given = body.brief[k];
    brief[k] = given && given.value !== null && given.value !== "" && !(Array.isArray(given.value) && !given.value.length)
      ? { value: given.value, source: "user", note: given.note ?? "" }
      : { value: BRIEF_DEFAULTS[k] ?? null, source: "auto", note: "" };
  }
  const now = new Date().toISOString();
  const ep: Episode = {
    id, guest_name: name, format: "classic_interview", stage: "intake", state: "running", waiting_on: null,
    eta: null, priority: 1, created_at: now, updated_at: now,
    stages: PIPELINE.map((s, i) => ({ stage: s, state: i === 0 ? "running" : "todo" })),
    last_event: null, cost_usd: 0, brief: brief as unknown as Brief,
  };
  db.episodes.push(ep);
  const userFields = Object.values(brief).filter((f) => f.source === "user").length;
  emit(db, { episode_id: id, stage: "intake", actor: "user", type: "episode.created", summary: `Brief saved for ${name} (${userFields} fields from you, ${keys.length - userFields} auto).`, artifacts: [`episodes/${id}/brief.json`], payload: { transcript: body.transcript ? true : false } });
  emit(db, { episode_id: id, stage: "intake", type: "stage.started", summary: "Intake started." });
  later(db, 4000, () => {
    emit(db, { episode_id: id, stage: "intake", type: "stage.completed", summary: "Intake finished; empty fields filled and tagged auto.", duration_ms: 4000 });
    setStage(db, id, "resolve_guest", "waiting_claude", "claude");
    emit(db, { episode_id: id, stage: "resolve_guest", type: "claude.task_created", summary: "Guest resolver task queued for Claude." });
  });
  return clone(ep);
}

export function runEpisode(db: MockDb, id: string): Episode {
  const ep = getEpisode(db, id);
  if (ep.state === "waiting_owner" && isGateId(ep.stage)) {
    throw new MockHttpError(409, "gate_open", `Waiting for your decision at ${GATES[ep.stage][0]}.`, "Open the gate and pick an option.");
  }
  if (ep.state === "done") throw new MockHttpError(409, "episode_done", "This episode is already released.");
  emit(db, { episode_id: id, stage: ep.stage, type: "graph.resumed", actor: "user", summary: `Graph resumed at ${ep.stage}.` });
  return clone(ep);
}

// ---- gates ------------------------------------------------------------------------

function findGate(db: MockDb, episodeId: string, gateId: string): Gate {
  getEpisode(db, episodeId);
  const g = db.gates.find((x) => x.episode_id === episodeId && x.gate_id === gateId);
  if (!g) throw new MockHttpError(404, "gate_not_found", `${isGateId(gateId) ? GATES[gateId][0] : gateId} is not open for this episode.`);
  return g;
}

/** What the API returns: Claude's pick stays hidden while the gate is open (blind pick, §9). */
export function view(g: Gate): Gate {
  const c = clone(g);
  if (c.status === "open") {
    c.claude_pick = null;
    c.claude_reason = null;
  }
  return c;
}

export function getGate(db: MockDb, episodeId: string, gateId: string): Gate {
  return view(findGate(db, episodeId, gateId));
}

export function listGates(db: MockDb, status?: string | null): Gate[] {
  const prio = (g: Gate) => db.episodes.find((e) => e.id === g.episode_id)?.priority ?? 0;
  return db.gates
    .filter((g) => !status || (status === "open" ? g.status !== "decided" : g.status === status))
    .sort((a, b) => prio(b) - prio(a) || (a.opened_at < b.opened_at ? -1 : 1))
    .map(view);
}

export function pickGate(db: MockDb, episodeId: string, gateId: string, body: GatePick): Gate {
  const g = findGate(db, episodeId, gateId);
  if (g.status !== "open") throw new MockHttpError(409, "already_picked", "You already picked at this gate.");
  const base = { episode_id: episodeId, stage: gateId };
  if (body.quick_accept) {
    if (!g.quick_accept_allowed) {
      throw new MockHttpError(400, "quick_accept_not_allowed", `${g.name} needs a blind pick.`, "Pick an option first; Claude's pick is shown after.");
    }
    g.user_pick = g.claude_pick;
    g.quick_accept = true;
    g.agreed = true;
    g.status = "picked";
    emit(db, { ...base, type: "gate.user_picked", actor: "user", summary: `You accepted Claude's pick at ${g.name}.`, payload: { quick_accept: true } });
    return view(g);
  }
  if (!body.option_id || !g.options.some((o) => o.option_id === body.option_id)) {
    throw new MockHttpError(400, "unknown_option", "That option is not on this gate.");
  }
  g.user_pick = body.option_id;
  g.agreed = g.user_pick === g.claude_pick;
  g.status = "picked";
  emit(db, { ...base, type: "gate.user_picked", actor: "user", summary: `You picked ${g.user_pick} at ${g.name}.` });
  emit(db, { ...base, type: "gate.claude_revealed", actor: "claude", summary: g.agreed ? `Claude also picked ${g.claude_pick}. Agreed.` : `Claude picked ${g.claude_pick}. You disagree; tell Claude why.`, payload: { claude_pick: g.claude_pick, agreed: g.agreed } });
  return view(g);
}

const REPLIES: string[] = [
  "Fair point. Your pick's opening is stronger on its own; mine pays off later. If we take yours, I'd move my cold-open image into slice 1 so we keep both. I'm fine going with yours.",
  "I still lean to my pick: the hook timing is the difference (0:06 vs 0:19), and retention data for our last three episodes drops 18% when the hook lands after 15 s. Your call wins if we're still split.",
];

export function whyGate(db: MockDb, episodeId: string, gateId: string, text: string): Gate {
  const g = findGate(db, episodeId, gateId);
  if (!text.trim()) throw new MockHttpError(422, "why_required", "Write a reason first.");
  if (g.status === "decided" || g.status === "open" || g.agreed) {
    throw new MockHttpError(409, "not_debating", "There is nothing to argue at this gate.");
  }
  const userRounds = g.rounds.filter((r) => r.who === "user").length;
  if (userRounds >= 2) throw new MockHttpError(409, "max_rounds", "Two rounds are the limit; decide now.", "Your pick wins ties.");
  if (g.rounds.at(-1)?.who === "user") throw new MockHttpError(409, "awaiting_reply", "Claude is still replying.");
  g.rounds.push({ who: "user", text: text.trim(), at: new Date().toISOString() });
  g.status = "debating";
  emit(db, { episode_id: episodeId, stage: gateId, type: "gate.why", actor: "user", summary: `You said why at ${g.name}.`, payload: { text: text.trim() } });
  const taskId = `ct_${ulid().slice(-6).toLowerCase()}`;
  db.claudeTasks.unshift({
    id: taskId, episode_id: episodeId, stage: gateId, kind: "gate_reply", agent: "showrunner", status: "claimed",
    instructions: `Reply to the owner's reason at ${g.name} with evidence; one argument, no repeats.`,
    input: { user_pick: g.user_pick, claude_pick: g.claude_pick, why: text.trim() }, output: null,
    created_at: new Date().toISOString(), claimed_at: new Date().toISOString(), completed_at: null,
  });
  emit(db, { episode_id: episodeId, stage: gateId, type: "claude.task_created", summary: `Claude is writing a reply at ${g.name}.`, payload: { task_id: taskId, kind: "gate_reply" } });
  later(db, db.replyDelayMs, () => {
    const reply = REPLIES[Math.min(userRounds, REPLIES.length - 1)];
    g.rounds.push({ who: "claude", text: reply, at: new Date().toISOString() });
    const t = db.claudeTasks.find((x) => x.id === taskId);
    if (t) Object.assign(t, { status: "done", completed_at: new Date().toISOString(), output: { reply } });
    emit(db, { episode_id: episodeId, stage: gateId, type: "gate.reply", actor: "claude", summary: `Claude replied at ${g.name}.`, payload: { text: reply } });
  });
  return view(g);
}

const NEXT_AFTER_GATE: Partial<Record<GateId, [string, StageState, Episode["waiting_on"]]>> = {
  g1_brief: ["research", "waiting_claude", "claude"],
  g2_slices: ["script", "waiting_claude", "claude"],
  g3_script: ["guest_look", "running", null],
  g4_guest_image: ["voices", "running", null],
  g5_guest_voice: ["studio_adapter", "running", null],
  g6_mood_props_outfit: ["shot_plan", "waiting_claude", "claude"],
  g7_shot_list: ["frames", "waiting_gpu", "gpu"],
  g8_shot_picks: ["assemble", "running", null],
  g9_rough_cut: ["package", "running", null],
  g10_shorts_thumbs: ["release", "waiting_owner", "owner"],
};

export function decideGate(db: MockDb, episodeId: string, gateId: string, body: GateDecide): Gate {
  const g = findGate(db, episodeId, gateId);
  if (g.status === "decided") throw new MockHttpError(409, "already_decided", `${g.name} is already decided.`);
  if (g.status === "open") throw new MockHttpError(409, "pick_first", "Pick blind before deciding.", "Claude's pick is revealed after yours.");
  if (body.final === "redo") return redoGate(db, g, body.note ?? "");
  if (!g.options.some((o) => o.option_id === body.final)) throw new MockHttpError(400, "unknown_option", "That option is not on this gate.");
  g.final = body.final;
  g.status = "decided";
  g.decided_at = new Date().toISOString();
  emit(db, {
    episode_id: episodeId, stage: gateId, type: "gate.decided", actor: "user",
    summary: `${g.name} decided: ${body.final}${body.note ? " (with a note)" : ""}.`,
    payload: { user_pick: g.user_pick, claude_pick: g.claude_pick, final: g.final, agreed: g.agreed, quick_accept: g.quick_accept, rounds: g.rounds.length, note: body.note ?? null },
  });
  const next = isGateId(gateId) ? NEXT_AFTER_GATE[gateId] : undefined;
  if (next) {
    setStage(db, episodeId, ...next);
    emit(db, { episode_id: episodeId, stage: next[0], type: "graph.resumed", summary: `Graph resumed; ${next[0]} started.` });
    emit(db, { episode_id: episodeId, stage: next[0], type: "stage.started", summary: `${next[0].replace("_", " ")} started.` });
  }
  return view(g);
}

/** "redo" (v1.1): the note goes back to the stage node; the gate reopens later with attempt + 1. */
function redoGate(db: MockDb, g: Gate, note: string): Gate {
  if (!note.trim()) throw new MockHttpError(422, "note_required", "Write what to change before sending it back.", "Your note goes to the stage that made these options.");
  const idx = PIPELINE.indexOf(g.gate_id);
  const stageNode = PIPELINE[idx - 1] ?? "intake";
  const decidedAt = new Date().toISOString();
  emit(db, { episode_id: g.episode_id, stage: g.gate_id, type: "gate.decided", actor: "user", summary: `${g.name} sent back for a redo.`, payload: { final: "redo", note, attempt: g.attempt } });
  setStage(db, g.episode_id, stageNode, isGateId(stageNode) ? "waiting_owner" : "waiting_claude", "claude");
  emit(db, { episode_id: g.episode_id, stage: stageNode, type: "graph.resumed", summary: `Back to ${stageNode} with your note.`, payload: { note } });
  const snapshot = view({ ...g, status: "decided", final: "redo", decided_at: decidedAt });
  Object.assign(g, { status: "decided", final: "redo", decided_at: decidedAt });
  later(db, db.replyDelayMs * 2, () => {
    Object.assign(g, {
      status: "open", attempt: g.attempt + 1, user_pick: null, agreed: null, rounds: [], final: null, quick_accept: false,
      decided_at: null, opened_at: new Date().toISOString(),
      options: g.options.map((o) => ({ ...o, summary: `${o.summary} (revised: ${note.slice(0, 60)})` })),
    });
    setStage(db, g.episode_id, g.gate_id, "waiting_owner", "owner");
    emit(db, { episode_id: g.episode_id, stage: g.gate_id, type: "gate.opened", summary: `${g.name} reopened (attempt ${g.attempt}) with revised options.`, payload: { attempt: g.attempt } });
  });
  return snapshot;
}

export function getEvent(db: MockDb, id: string): Event {
  const e = db.events.find((x) => x.id === id);
  if (!e) throw new MockHttpError(404, "event_not_found", `No event ${id}.`);
  return clone(e);
}

// ---- Claude and manual tasks ------------------------------------------------------

export function completeClaudeTask(db: MockDb, id: string, output: Record<string, unknown>): ClaudeTask {
  const t = db.claudeTasks.find((x) => x.id === id);
  if (!t) throw new MockHttpError(404, "task_not_found", `No Claude task ${id}.`);
  if (t.status === "done") throw new MockHttpError(409, "task_done", "Task already completed.");
  Object.assign(t, { status: "done", output, completed_at: new Date().toISOString(), claimed_at: t.claimed_at ?? new Date().toISOString() });
  emit(db, { episode_id: t.episode_id, stage: t.stage, type: "claude.task_completed", actor: "claude", summary: `Claude finished the ${t.kind.replace("_", " ")} task.`, payload: { task_id: id } });
  return clone(t);
}

export function uploadManual(db: MockDb, id: string, names: string[]): ManualTask {
  const t = db.manualTasks.find((x) => x.id === id);
  if (!t) throw new MockHttpError(404, "task_not_found", `No manual task ${id}.`);
  if (t.status === "approved") throw new MockHttpError(409, "task_approved", "This task is already approved.");
  if (!names.length) throw new MockHttpError(422, "no_files", "Add at least one file.");
  const dir = t.episode_id ? `episodes/${t.episode_id}/manual/${t.id}` : `library/manual/${t.id}`;
  const added = names.map((n) => `${dir}/${n.replace(/\.[^.]+$/, "")}.png`);
  t.uploads = [...t.uploads, ...added.filter((u) => !t.uploads.includes(u))];
  t.status = "uploaded";
  if (t.kind === "nano_banana") {
    added.forEach((u, i) => {
      t.checks[u] = { width: 2720, height: 1530, out_width: 2400, out_height: 1350, marks: [[2422, 1222, 2553, 1357]], mark_removed: true, face_distance: 0.3 + i * 0.05, face_ok: true, notes: ["Gemini mark removed by cropping to 2400x1350"] };
    });
    if (t.picked_by !== "owner") {
      t.picked = added[0];
      t.pick_reason = `closest face match (0.30), 2400x1350${t.uploads.length > 1 ? `, best of ${t.uploads.length}` : ""}`;
      t.picked_by = "system";
    }
  }
  emit(db, { episode_id: t.episode_id, stage: t.stage, type: "manual.uploaded", actor: "user", summary: `You uploaded ${names.length} file${names.length > 1 ? "s" : ""} for “${t.title}”.`, artifacts: t.uploads.slice(-names.length) });
  return clone(t);
}

export function pickManual(db: MockDb, id: string, path: string): ManualTask {
  const t = db.manualTasks.find((x) => x.id === id);
  if (!t) throw new MockHttpError(404, "task_not_found", `No manual task ${id}.`);
  if (!t.uploads.includes(path)) throw new MockHttpError(409, "not_uploaded", "That file is not one of this task's uploads.");
  t.picked = path;
  t.pick_reason = "owner's choice";
  t.picked_by = "owner";
  emit(db, { episode_id: t.episode_id, stage: t.stage, type: "manual.picked", actor: "user", summary: `You picked ${path.split("/").pop()} for “${t.title}”.`, artifacts: [path] });
  return clone(t);
}

export function doneManual(db: MockDb, id: string): ManualTask {
  const t = db.manualTasks.find((x) => x.id === id);
  if (!t) throw new MockHttpError(404, "task_not_found", `No manual task ${id}.`);
  if (!t.uploads.length) throw new MockHttpError(409, "no_uploads", "Upload the results before marking done.");
  t.status = "approved";
  emit(db, { episode_id: t.episode_id, stage: t.stage, type: "manual.approved", actor: "user", summary: `“${t.title}” approved.` });
  if (t.episode_id) emit(db, { episode_id: t.episode_id, stage: t.stage, type: "graph.resumed", summary: "Graph resumed after your upload." });
  return clone(t);
}

// ---- simulator --------------------------------------------------------------------

/**
 * One step of the live simulation (called every few seconds while a stream is open):
 * Amul's batch 2 renders shot by shot on RunPod, then QA runs and G8 opens; a Claude
 * worker finishes reviews; spend and GPU seconds tick up.
 */
export function simulateTick(db: MockDb, n: number) {
  const amul = db.episodes.find((e) => e.id === "20261205-amul");
  const pod = db.health.running_pods[0];
  if (amul && amul.stage === "shot_gen" && pod) {
    const last = db.events.find((e) => e.episode_id === amul.id && e.type === "gpu.progress");
    const done = Math.min(27, Number(last?.payload.shots_done ?? 15) + 1);
    const gpuSeconds = Number(last?.payload.gpu_seconds ?? 2760) + 180;
    pod.cost_so_far_usd = +(pod.cost_so_far_usd + 0.025).toFixed(3);
    db.health.gpu_seconds_today += 180;
    db.health.spend_today_usd = +(db.health.spend_today_usd + 0.025).toFixed(3);
    db.health.spend_week_usd = +(db.health.spend_week_usd + 0.025).toFixed(3);
    amul.cost_usd = +(amul.cost_usd + 0.025).toFixed(3);
    amul.eta = new Date(Date.now() + (27 - done) * 3 * 60_000).toISOString();
    const shot = `A${(done % 5) + 2}-0${10 + done}`;
    emit(db, {
      episode_id: amul.id, stage: "shot_gen", type: "gpu.progress", actor: "gpu",
      summary: `Batch 2: ${done} of 27 shots rendered.`,
      payload: { provider: "runpod", pod_id: pod.id, gpu: pod.gpu, job: "talking_shot", shot, shots_done: done, shots_total: 27, pct: Math.round((done / 27) * 100), gpu_seconds: gpuSeconds },
      artifacts: done % 3 === 0 ? [`episodes/${amul.id}/clips/${shot}_v1.mp4`] : [],
      duration_ms: 172_000,
    });
    if (done % 4 === 0) {
      emit(db, { episode_id: amul.id, stage: "shot_gen", type: "cost.gpu", summary: `RunPod: 12 GPU minutes billed ($0.10).`, payload: { provider: "runpod", units: 720, unit: "gpu_seconds", usd: 0.1 } });
    }
    if (done >= 27) {
      emit(db, { episode_id: amul.id, stage: "shot_gen", type: "gpu.completed", actor: "gpu", summary: "Batch 2 done: 27 clips at 720p.", payload: { provider: "runpod", gpu_seconds: gpuSeconds } });
      emit(db, { episode_id: amul.id, stage: "shot_gen", type: "gpu.pod_stopped", actor: "gpu", summary: `Pod ${pod.id} stopped; $${pod.cost_so_far_usd.toFixed(2)} for this run.` });
      db.health.running_pods = [];
      db.health.slots.gpu = { used: 0, total: 1, queue: 0 };
      setStage(db, amul.id, "qa", "running");
      emit(db, { episode_id: amul.id, stage: "qa", type: "stage.started", summary: "QA started on 27 clips." });
      later(db, 2500, () => {
        emit(db, { episode_id: amul.id, stage: "qa", type: "qa.passed", summary: "QA passed 27 of 27: face similarity ≥ 0.88, lip-sync ≥ 0.70.", payload: { passed: 27, failed: 0 } });
        if (!db.gates.some((g) => g.episode_id === amul.id && g.gate_id === "g8_shot_picks")) db.gates.push(amulG8());
        setStage(db, amul.id, "g8_shot_picks", "waiting_owner", "owner");
        amul.eta = null;
        emit(db, { episode_id: amul.id, stage: "g8_shot_picks", type: "gate.opened", summary: "G8 Shot picks is waiting for you: 2 variants of A3-007.", payload: { options: 2 } });
      });
    }
    return;
  }

  // Claude workers: claim pending, complete claimed.
  const claimed = db.claudeTasks.find((t) => t.status === "claimed" && t.kind !== "gate_reply");
  const pending = db.claudeTasks.find((t) => t.status === "pending");
  if (n % 3 === 0 && claimed) {
    completeClaudeTask(db, claimed.id, { verdict: "pass", notes: "48 frames consistent with plate_master; 2 flagged for prop drift (milk can on wrong side)." });
    emit(db, { episode_id: claimed.episode_id, stage: claimed.stage, type: "review.passed", actor: "claude", summary: "Continuity Supervisor passed the frames with 2 notes." });
    db.health.slots.claude = { used: 0, total: 2, queue: pending ? 1 : 0 };
    return;
  }
  if (n % 3 === 1 && pending) {
    Object.assign(pending, { status: "claimed", claimed_at: new Date().toISOString() });
    db.health.slots.claude = { used: 1, total: 2, queue: 0 };
    emit(db, { episode_id: pending.episode_id, stage: pending.stage, type: "claude.task_claimed", actor: "claude", summary: `Claude worker 2 claimed the ${pending.kind} task.`, payload: { task_id: pending.id } });
    return;
  }
  if (n % 5 === 0) {
    db.health.sheets_behind = Math.max(0, db.health.sheets_behind - 2);
  }
}
