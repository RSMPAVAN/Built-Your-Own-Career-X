import { describe, expect, it } from "vitest";
import type { Gate } from "@/api/types";
import {
  blind, canArgueAgain, defaultFinal, deriveStep, gateUiReducer, initialGateUi, optimisticPick,
} from "./flow";

const base: Gate = {
  episode_id: "e1",
  gate_id: "g3_script",
  name: "G3 Script",
  status: "open",
  quick_accept_allowed: false,
  options: [
    { option_id: "A", summary: "a", artifact_paths: [] },
    { option_id: "B", summary: "b", artifact_paths: [] },
  ],
  user_pick: null,
  claude_pick: null,
  claude_reason: null,
  agreed: null,
  rounds: [],
  final: null,
  quick_accept: false,
  attempt: 1,
  opened_at: "2026-12-12T04:00:00Z",
  decided_at: null,
};
const at = "2026-12-12T05:00:00Z";

describe("deriveStep", () => {
  it("open -> pick", () => expect(deriveStep(base)).toBe("pick"));
  it("picked + agreed -> agreed", () =>
    expect(deriveStep({ ...base, status: "picked", user_pick: "A", claude_pick: "A", agreed: true })).toBe("agreed"));
  it("picked + disagreed -> why", () =>
    expect(deriveStep({ ...base, status: "picked", user_pick: "B", claude_pick: "A", agreed: false })).toBe("why"));
  it("debating, user spoke last -> awaiting_reply", () =>
    expect(deriveStep({ ...base, status: "debating", agreed: false, rounds: [{ who: "user", text: "x", at }] })).toBe(
      "awaiting_reply",
    ));
  it("debating, Claude spoke last -> reply", () =>
    expect(
      deriveStep({
        ...base,
        status: "debating",
        agreed: false,
        rounds: [{ who: "user", text: "x", at }, { who: "claude", text: "y", at }],
      }),
    ).toBe("reply"));
  it("decided -> decided", () => expect(deriveStep({ ...base, status: "decided", final: "B" })).toBe("decided"));
});

describe("rounds", () => {
  const r = (n: number) =>
    Array.from({ length: n }, () => [
      { who: "user" as const, text: "u", at },
      { who: "claude" as const, text: "c", at },
    ]).flat();
  it("allows a second round, not a third (max 2, §9)", () => {
    expect(canArgueAgain({ ...base, status: "debating", agreed: false, rounds: r(1) })).toBe(true);
    expect(canArgueAgain({ ...base, status: "debating", agreed: false, rounds: r(2) })).toBe(false);
  });
});

describe("defaultFinal", () => {
  it("user's pick wins ties", () =>
    expect(defaultFinal({ ...base, status: "debating", user_pick: "B", claude_pick: "A" })).toBe("B"));
  it("quick accept falls back to Claude's pick", () => expect(defaultFinal({ ...base, claude_pick: "A" })).toBe("A"));
});

describe("blind / optimisticPick", () => {
  it("hides Claude's pick while open", () => {
    const g = blind({ ...base, claude_pick: "A", claude_reason: "because" });
    expect(g.claude_pick).toBeNull();
    expect(g.claude_reason).toBeNull();
  });
  it("leaves a revealed gate alone", () => {
    const g = { ...base, status: "picked" as const, claude_pick: "A" };
    expect(blind(g)).toBe(g);
  });
  it("records the user's pick without revealing Claude's", () => {
    const g = optimisticPick({ ...base, claude_pick: "A" }, "B");
    expect(g.user_pick).toBe("B");
    expect(g.claude_pick).toBeNull();
    expect(g.status).toBe("picked");
  });
});

describe("gateUiReducer", () => {
  it("selects, submits, fails and keeps the selection for retry", () => {
    let s = gateUiReducer(initialGateUi, { type: "select", optionId: "B" });
    s = gateUiReducer(s, { type: "submit", what: "pick" });
    expect(gateUiReducer(s, { type: "select", optionId: "A" }).selected).toBe("B"); // locked while pending
    s = gateUiReducer(s, { type: "failure", message: "Network" });
    expect(s).toMatchObject({ selected: "B", pending: null, error: "Network" });
  });
  it("resets everything when a redo reopens the gate", () => {
    let s = gateUiReducer(initialGateUi, { type: "select", optionId: "A" });
    s = gateUiReducer(s, { type: "note", text: "shorter" });
    expect(gateUiReducer(s, { type: "reset" })).toEqual(initialGateUi);
  });
  it("clears the why draft only after it was sent", () => {
    let s = gateUiReducer(initialGateUi, { type: "why", text: "hook is stronger" });
    s = gateUiReducer(s, { type: "submit", what: "why" });
    expect(s.why).toBe("hook is stronger");
    s = gateUiReducer(s, { type: "success" });
    expect(s.why).toBe("");
  });
});
