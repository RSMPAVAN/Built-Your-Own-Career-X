// @vitest-environment node
// The client against the real MSW handlers: proves fixtures and the stateful gate protocol match the contract.
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "@/api/client";
import { GATES, PIPELINE } from "@/api/types";
import { createDb, disposeDb, emit, eventsAfter, simulateTick, subscribe, type MockDb } from "./db";
import { EP } from "./fixtures";
import { createHandlers } from "./handlers";

let db: MockDb;
const server = setupServer();

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
  const realFetch = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    realFetch(typeof input === "string" ? new URL(input, "http://127.0.0.1:5173") : input, init),
  );
});
beforeEach(() => {
  db = createDb();
  db.replyDelayMs = 20;
  server.resetHandlers(...createHandlers(db, { simulate: () => false, tickMs: 1000, latencyMs: 0, base: "http://127.0.0.1:5173" }));
});
afterEach(() => disposeDb(db));
afterAll(() => {
  server.close();
  vi.unstubAllGlobals();
});

describe("fixtures", () => {
  it("has episodes at G1, G3, rendering on GPU and released", async () => {
    const eps = await api.episodes();
    const byId = Object.fromEntries(eps.map((e) => [e.id, e]));
    expect(byId[EP.kalam]).toMatchObject({ stage: "g1_brief", waiting_on: "owner" });
    expect(byId[EP.vivek]).toMatchObject({ stage: "g3_script", waiting_on: "owner" });
    expect(byId[EP.amul]).toMatchObject({ stage: "shot_gen", waiting_on: "gpu" });
    expect(byId[EP.bhagat]).toMatchObject({ state: "done" });
    for (const e of eps) {
      expect(e.id).toMatch(/^\d{8}-[a-z0-9-]+$/);
      expect(e.stages.map((s) => s.stage)).toEqual([...PIPELINE]);
    }
  });

  it("serves health with slots, pods and metrics", async () => {
    const h = await api.health();
    expect(Object.keys(h.slots).sort()).toEqual(["claude", "gpu", "mac_heavy", "mac_light"]);
    expect(h.running_pods[0].provider).toBe("runpod");
    expect(h.spend_today_usd).toBeLessThan(h.spend_cap_usd);
  });

  it("filters events newest first", async () => {
    const evs = await api.events({ episode_id: EP.vivek, limit: 5 });
    expect(evs).toHaveLength(5);
    expect(evs.every((e) => e.episode_id === EP.vivek)).toBe(true);
    expect(evs[0].ts >= evs[1].ts).toBe(true);
    const since = await api.events({ since: evs[1].ts, episode_id: EP.vivek });
    expect(since.every((e) => e.ts > evs[1].ts)).toBe(true);
  });
});

describe("gate protocol (§9)", () => {
  it("hides Claude's pick until the user picks", async () => {
    const g = await api.gate(EP.vivek, "g3_script");
    expect(g.status).toBe("open");
    expect(g.claude_pick).toBeNull();
    expect(g.claude_reason).toBeNull();
    const inbox = await api.gates("open");
    expect(inbox.every((x) => x.claude_pick === null)).toBe(true);
  });

  it("disagree -> why -> Claude replies -> decide (user wins)", async () => {
    const picked = await api.pickGate(EP.vivek, "g3_script", { option_id: "B", quick_accept: false });
    expect(picked).toMatchObject({ status: "picked", user_pick: "B", claude_pick: "A", agreed: false });
    expect(picked.claude_reason).toBeTruthy();

    const debating = await api.whyGate(EP.vivek, "g3_script", { text: "Kanyakumari is the stronger image." });
    expect(debating.status).toBe("debating");
    expect(debating.rounds.at(-1)?.who).toBe("user");

    await new Promise((r) => setTimeout(r, 40));
    const replied = await api.gate(EP.vivek, "g3_script");
    expect(replied.rounds.at(-1)?.who).toBe("claude");

    const decided = await api.decideGate(EP.vivek, "g3_script", { final: "B" });
    expect(decided).toMatchObject({ status: "decided", final: "B" });
    const ep = await api.episode(EP.vivek);
    expect(ep.stage).toBe("guest_look");
    expect((await api.gates("open")).some((g) => g.gate_id === "g3_script")).toBe(false);
  });

  it("limits the debate to 2 rounds", async () => {
    await api.pickGate(EP.vivek, "g3_script", { option_id: "C", quick_accept: false });
    for (let i = 0; i < 2; i++) {
      await api.whyGate(EP.vivek, "g3_script", { text: `round ${i}` });
      await new Promise((r) => setTimeout(r, 40));
    }
    const err = await api.whyGate(EP.vivek, "g3_script", { text: "again" }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("max_rounds");
  });

  it("rejects quick accept on a full blind-pick gate", async () => {
    expect(GATES.g3_script[1]).toBe(false);
    const err = await api.pickGate(EP.vivek, "g3_script", { option_id: null, quick_accept: true }).catch((e) => e);
    expect(err.code).toBe("quick_accept_not_allowed");
  });

  it("allows quick accept at G1", async () => {
    const g = await api.pickGate(EP.kalam, "g1_brief", { option_id: null, quick_accept: true });
    expect(g).toMatchObject({ quick_accept: true, agreed: true, user_pick: "A" });
    await api.decideGate(EP.kalam, "g1_brief", { final: "A" });
    expect((await api.episode(EP.kalam)).waiting_on).toBe("claude");
  });

  it("refuses Run while a gate waits for the owner", async () => {
    const err = await api.runEpisode(EP.vivek).catch((e) => e);
    expect(err.status).toBe(409);
    expect(err.code).toBe("gate_open");
  });
});

describe("contract v1.1", () => {
  it("redo needs a note, reopens the gate with attempt + 1", async () => {
    await api.pickGate(EP.vivek, "g3_script", { option_id: "A", quick_accept: false });
    const noNote = await api.decideGate(EP.vivek, "g3_script", { final: "redo" }).catch((e) => e);
    expect(noNote.code).toBe("note_required");
    const sent = await api.decideGate(EP.vivek, "g3_script", { final: "redo", note: "Shorter cold open, under 15 s." });
    expect(sent).toMatchObject({ status: "decided", final: "redo", attempt: 1 });
    expect((await api.episode(EP.vivek)).stage).toBe("script_qa");
    await new Promise((r) => setTimeout(r, 60));
    const reopened = await api.gate(EP.vivek, "g3_script");
    expect(reopened).toMatchObject({ status: "open", attempt: 2, user_pick: null, claude_pick: null });
  });

  it("serves one event by id and 404s an unknown id", async () => {
    const [first] = await api.events({ limit: 1 });
    expect((await api.event(first.id)).summary).toBe(first.summary);
    const err = await api.event("01NOPE").catch((e) => e);
    expect(err.status).toBe(404);
  });

  it("resumes the stream after a given event id, oldest first", () => {
    const a = emit(db, { type: "stage.progress", summary: "a" });
    const b = emit(db, { type: "stage.progress", summary: "b" });
    const c = emit(db, { type: "stage.progress", summary: "c" });
    expect(eventsAfter(db, a.id).map((e) => e.id)).toEqual([b.id, c.id]);
  });

  it("tags Claude tasks with the agent that should do them", async () => {
    const tasks = await api.claudeTasks();
    expect(tasks.find((t) => t.id === "ct_01")?.agent).toBe("researcher");
    expect(tasks.find((t) => t.id === "ct_08")?.agent).toBe("continuity-supervisor");
  });
});

describe("tasks and episodes", () => {
  it("uploads to a manual task, then approves it", async () => {
    const files = [new File(["x"], "kurien_a4_1.png", { type: "image/png" }), new File(["y"], "kurien_a4_2.png", { type: "image/png" })];
    const t = await api.uploadManualTask("mt_01", files);
    expect(t.status).toBe("uploaded");
    expect(t.uploads).toHaveLength(2);
    expect((await api.doneManualTask("mt_01")).status).toBe("approved");
  });

  it("fails an upload whose file name contains 'fail' (for rollback UI)", async () => {
    const err = await api.uploadManualTask("mt_01", [new File(["x"], "fail.png")]).catch((e) => e);
    expect(err.code).toBe("upload_failed");
    expect((await api.manualTasks()).find((m) => m.id === "mt_01")?.status).toBe("requested");
  });

  it("completes a Claude task", async () => {
    const t = await api.completeClaudeTask("ct_09", { output: { verdict: "pass" } } as never);
    expect(t.status).toBe("done");
  });

  it("creates an episode with an IST id and auto fields", async () => {
    const ep = await api.createEpisode({ brief: { guest_name: { value: "Sarojini Naidu", source: "user", note: "" } } });
    expect(ep.id).toMatch(/^\d{8}-sarojini-naidu$/);
    expect(ep.brief?.duration_min).toMatchObject({ value: 10, source: "auto" });
    expect(ep.brief?.guest_name.source).toBe("user");
    const err = await api.createEpisode({ brief: { guest_name: { value: "", source: "user", note: "" } } }).catch((e) => e);
    expect(err.code).toBe("guest_name_required");
  });

  it("transcribes audio", async () => {
    const t = await api.transcribe(new Blob(["audio"], { type: "audio/webm" }));
    expect(t.text.length).toBeGreaterThan(10);
  });
});

describe("simulator", () => {
  it("renders Amul's batch shot by shot, stops the pod and opens G8", async () => {
    const seen: string[] = [];
    subscribe(db, (e) => seen.push(e.type));
    for (let i = 0; i < 12; i++) simulateTick(db, i);
    expect(seen).toContain("gpu.progress");
    expect(seen).toContain("gpu.pod_stopped");
    expect(db.health.running_pods).toHaveLength(0);
    await new Promise((r) => setTimeout(r, 2600));
    expect(seen).toContain("gate.opened");
    const g = await api.gate(EP.amul, "g8_shot_picks");
    expect(g.claude_pick).toBeNull();
  });
});
