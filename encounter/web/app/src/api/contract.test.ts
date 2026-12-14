// types.ts vs the backend's OpenAPI (web/api/openapi.json, snapshot in openapi.snapshot.json).
// Each key list is checked against the TS type at compile time (missing or extra keys fail tsc)
// and against the OpenAPI schema at run time, so the two can't drift silently.
import { describe, expect, it } from "vitest";
import spec from "./openapi.snapshot.json";
import type {
  ApiErrorBody, BriefField, ClaudeTask, ConsentCheck, ConsentStatus, Episode, Event, Gate, GateDecide, GateOption, GatePick, GateRound, GateWhy,
  Health, HealthCheck, ImageCheck, ManualPick, ManualTask, Pod, Slot, StageStatus, Transcript,
} from "./types";

type Keys<T> = Record<keyof T, true>;
const k = <T,>(o: Keys<T>) => Object.keys(o).sort();

const MODELS: Record<string, string[]> = {
  Event: k<Event>({ id: true, ts: true, episode_id: true, run_id: true, stage: true, type: true, actor: true, status: true, summary: true, payload: true, artifacts: true, duration_ms: true, parent_id: true, correlation_id: true, versions: true }),
  BriefField: k<BriefField>({ value: true, source: true, note: true }),
  StageStatus: k<StageStatus>({ stage: true, state: true }),
  Episode: k<Episode>({ id: true, guest_name: true, format: true, stage: true, state: true, waiting_on: true, eta: true, priority: true, created_at: true, updated_at: true, stages: true, last_event: true, cost_usd: true, brief: true }),
  GateOption: k<GateOption>({ option_id: true, summary: true, artifact_paths: true }),
  GateRound: k<GateRound>({ who: true, text: true, at: true }),
  Gate: k<Gate>({ episode_id: true, gate_id: true, name: true, status: true, quick_accept_allowed: true, options: true, user_pick: true, claude_pick: true, claude_reason: true, agreed: true, rounds: true, final: true, quick_accept: true, attempt: true, opened_at: true, decided_at: true }),
  GatePick: k<GatePick>({ option_id: true, quick_accept: true }),
  GateWhy: k<GateWhy>({ text: true }),
  GateDecide: k<GateDecide>({ final: true, note: true }),
  ClaudeTask: k<ClaudeTask>({ id: true, episode_id: true, stage: true, kind: true, agent: true, status: true, instructions: true, input: true, output: true, created_at: true, claimed_at: true, completed_at: true }),
  ManualTask: k<ManualTask>({ id: true, episode_id: true, stage: true, kind: true, title: true, prompt: true, reference_paths: true, status: true, uploads: true, created_at: true, slot: true, checks: true, picked: true, pick_reason: true, picked_by: true, consent: true }),
  ConsentCheck: k<ConsentCheck>({ name: true, ok: true, detail: true, hard: true }),
  ConsentStatus: k<ConsentStatus>({ status: true, file: true, sender: true, date: true, scope: true, checks: true, reasons: true, review: true }),
  ImageCheck: k<ImageCheck>({ width: true, height: true, out_width: true, out_height: true, marks: true, mark_removed: true, face_distance: true, face_ok: true, notes: true }),
  ManualPick: k<ManualPick>({ path: true }),
  HealthCheck: k<HealthCheck>({ name: true, status: true, detail: true }),
  Pod: k<Pod>({ id: true, provider: true, gpu: true, episode_id: true, started_at: true, cost_so_far_usd: true }),
  Slot: k<Slot>({ used: true, total: true, queue: true }),
  Health: k<Health>({ ok: true, checks: true, spend_today_usd: true, spend_week_usd: true, spend_cap_usd: true, gpu_seconds_today: true, running_pods: true, elevenlabs_credits_left: true, disk_free_gb: true, slots: true, sheets_behind: true, last_errors: true, metrics: true }),
  ApiError: k<ApiErrorBody>({ code: true, message: true, hint: true }),
  Transcript: k<Transcript>({ text: true, language: true }),
};

type Schema = { properties?: Record<string, { enum?: string[]; anyOf?: { enum?: string[] }[] }> };
const schemas = (spec as unknown as { components: { schemas: Record<string, Schema> } }).components.schemas;
const paths = (spec as unknown as { paths: Record<string, Record<string, unknown>> }).paths;

describe("types.ts matches the backend OpenAPI", () => {
  for (const [name, keys] of Object.entries(MODELS)) {
    it(`${name} fields`, () => {
      expect(schemas[name], `${name} missing from OpenAPI`).toBeDefined();
      expect(Object.keys(schemas[name].properties ?? {}).sort()).toEqual(keys);
    });
  }

  it("covers every OpenAPI model except multipart bodies", () => {
    const ours = new Set([...Object.keys(MODELS), "Brief", "EpisodeCreate", "ClaudeTaskComplete"]);
    const missing = Object.keys(schemas).filter((s) => !s.startsWith("Body_") && !ours.has(s));
    expect(missing).toEqual([]);
  });

  it("the client calls exactly the OpenAPI endpoints", () => {
    const used = [
      "GET /api/health", "GET /api/episodes", "POST /api/episodes", "GET /api/episodes/{episode_id}", "POST /api/episodes/{episode_id}/run",
      "GET /api/gates", "GET /api/episodes/{episode_id}/gates/{gate_id}", "POST /api/episodes/{episode_id}/gates/{gate_id}/pick",
      "POST /api/episodes/{episode_id}/gates/{gate_id}/why", "POST /api/episodes/{episode_id}/gates/{gate_id}/decide",
      "POST /api/transcribe", "GET /api/manual-tasks", "POST /api/manual-tasks/{task_id}/upload", "POST /api/manual-tasks/{task_id}/done", "POST /api/manual-tasks/{task_id}/pick", "GET /api/manual-tasks/{task_id}/references.zip",
      "GET /api/events", "GET /api/events/{event_id}", "GET /api/events/stream", "GET /api/claude-tasks",
      "POST /api/claude-tasks/{task_id}/complete", "GET /api/artifacts/{episode_id}/{path}", "GET /api/files/{path}",
    ].sort();
    const served = Object.entries(paths).flatMap(([p, ops]) => Object.keys(ops).map((m) => `${m.toUpperCase()} ${p}`)).sort();
    expect(served).toEqual(used);
  });
});
