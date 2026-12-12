// Gate protocol as the website sees it (spec §9, §14.6 Gate page).
// open -> blind pick -> reveal -> (same: decide) | (different: why -> Claude replies, ≤ 2 rounds) -> decide.
import type { Gate, GateRound } from "@/api/types";

export const MAX_ROUNDS = 2;

export type GateStep =
  | "pick" // options shown, Claude's pick hidden
  | "agreed" // revealed, same pick: decide
  | "why" // revealed, different pick: ask the user why
  | "awaiting_reply" // user's why sent, Claude is replying
  | "reply" // Claude replied: argue again (if rounds left) or decide
  | "decided";

export function userRounds(rounds: GateRound[]): number {
  return rounds.filter((r) => r.who === "user").length;
}

export function deriveStep(gate: Gate): GateStep {
  switch (gate.status) {
    case "open":
      return "pick";
    case "decided":
      return "decided";
    case "picked":
      if (gate.agreed) return "agreed";
      return gate.rounds.length === 0 ? "why" : gate.rounds.at(-1)!.who === "user" ? "awaiting_reply" : "reply";
    case "debating": {
      const last = gate.rounds.at(-1);
      if (!last) return "why";
      return last.who === "user" ? "awaiting_reply" : "reply";
    }
  }
}

export function canArgueAgain(gate: Gate): boolean {
  return deriveStep(gate) === "reply" && userRounds(gate.rounds) < MAX_ROUNDS;
}

/** The option the Decide button suggests: the user's pick wins ties (§9). */
export function defaultFinal(gate: Gate): string | null {
  return gate.final ?? gate.user_pick ?? gate.claude_pick;
}

// ---- local UI state for the page (selection before submit, drafts, optimistic pick) ----

export interface GateUiState {
  selected: string | null;
  why: string;
  final: string | null;
  note: string;
  pending: null | "pick" | "why" | "decide" | "quick";
  error: string | null;
}

export type GateUiAction =
  | { type: "select"; optionId: string }
  | { type: "why"; text: string }
  | { type: "final"; optionId: string }
  | { type: "note"; text: string }
  | { type: "submit"; what: NonNullable<GateUiState["pending"]> }
  | { type: "success" }
  | { type: "failure"; message: string }
  | { type: "reset_why" }
  | { type: "reset" };

export const initialGateUi: GateUiState = { selected: null, why: "", final: null, note: "", pending: null, error: null };

export function gateUiReducer(state: GateUiState, action: GateUiAction): GateUiState {
  switch (action.type) {
    case "select":
      return state.pending ? state : { ...state, selected: action.optionId, error: null };
    case "why":
      return { ...state, why: action.text };
    case "final":
      return { ...state, final: action.optionId };
    case "note":
      return { ...state, note: action.text };
    case "submit":
      return { ...state, pending: action.what, error: null };
    case "success":
      return { ...state, pending: null, why: state.pending === "why" ? "" : state.why };
    case "failure":
      return { ...state, pending: null, error: action.message };
    case "reset_why":
      return { ...state, why: "" };
    case "reset":
      return initialGateUi;
  }
}

/** Optimistic view of a gate after a blind pick: user's pick shown, Claude's still hidden. */
export function optimisticPick(gate: Gate, optionId: string): Gate {
  return { ...gate, status: "picked", user_pick: optionId, claude_pick: null, claude_reason: null, agreed: null };
}

/** Redacts Claude's pick while a gate is open, as the server does (blind pick). */
export function blind(gate: Gate): Gate {
  if (gate.status !== "open") return gate;
  return { ...gate, claude_pick: null, claude_reason: null };
}
