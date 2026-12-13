// Plain fetch client for /api (spec §14.4). No login, no cookies, no tokens (§14.5):
// writes rely on the browser's own same-origin Origin header.
import type {
  ApiErrorBody, ClaudeTask, ClaudeTaskComplete, Episode, EpisodeCreate, Event, Gate, GateDecide,
  GateId, GatePick, GateWhy, Health, ManualPick, ManualTask, TaskState, Transcript,
} from "./types";

export const API_BASE = "/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly hint: string | null;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.hint = body.hint ?? null;
  }
}

type Query = Record<string, string | number | null | undefined>;

export function buildUrl(path: string, query?: Query): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${API_BASE}${path}${s ? `?${s}` : ""}`;
}

async function parseError(res: Response): Promise<ApiError> {
  let body: ApiErrorBody = { code: `http_${res.status}`, message: res.statusText || "Request failed", hint: null };
  try {
    const data = (await res.json()) as Partial<ApiErrorBody>;
    if (data && typeof data.message === "string") {
      body = { code: data.code ?? body.code, message: data.message, hint: data.hint ?? null };
    }
  } catch {
    // non-JSON error body: keep the status text
  }
  return new ApiError(res.status, body);
}

export async function request<T>(
  method: "GET" | "POST",
  path: string,
  opts: { query?: Query; json?: unknown; form?: FormData; signal?: AbortSignal } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (method === "POST") headers["Idempotency-Key"] = newKey();
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form;
  }
  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method,
      headers,
      body,
      signal: opts.signal,
      credentials: "omit",
    });
  } catch (err) {
    if ((err as Error)?.name === "AbortError") throw err;
    throw new ApiError(0, {
      code: "network",
      message: "Can't reach the local server.",
      hint: "Check that `enc web` is running on 127.0.0.1:8787.",
    });
  }
  if (!res.ok) throw await parseError(res);
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>("GET", "/health", { signal }),

  episodes: (signal?: AbortSignal) => request<Episode[]>("GET", "/episodes", { signal }),
  episode: (id: string, signal?: AbortSignal) => request<Episode>("GET", `/episodes/${enc(id)}`, { signal }),
  createEpisode: (body: EpisodeCreate) => request<Episode>("POST", "/episodes", { json: body }),
  runEpisode: (id: string) => request<Episode>("POST", `/episodes/${enc(id)}/run`),

  gates: (status: "open" | undefined = "open", signal?: AbortSignal) =>
    request<Gate[]>("GET", "/gates", { query: { status }, signal }),
  gate: (episodeId: string, gateId: GateId, signal?: AbortSignal) =>
    request<Gate>("GET", `/episodes/${enc(episodeId)}/gates/${gateId}`, { signal }),
  pickGate: (episodeId: string, gateId: GateId, body: GatePick) =>
    request<Gate>("POST", `/episodes/${enc(episodeId)}/gates/${gateId}/pick`, { json: body }),
  whyGate: (episodeId: string, gateId: GateId, body: GateWhy) =>
    request<Gate>("POST", `/episodes/${enc(episodeId)}/gates/${gateId}/why`, { json: body }),
  decideGate: (episodeId: string, gateId: GateId, body: GateDecide) =>
    request<Gate>("POST", `/episodes/${enc(episodeId)}/gates/${gateId}/decide`, { json: body }),

  transcribe: (audio: Blob, filename = "speech.webm") => {
    const form = new FormData();
    form.append("audio", audio, filename);
    return request<Transcript>("POST", "/transcribe", { form });
  },

  manualTasks: (signal?: AbortSignal) => request<ManualTask[]>("GET", "/manual-tasks", { signal }),
  uploadManualTask: (id: string, files: File[]) => {
    const form = new FormData();
    for (const f of files) form.append("files", f, f.name);
    return request<ManualTask>("POST", `/manual-tasks/${enc(id)}/upload`, { form });
  },
  doneManualTask: (id: string) => request<ManualTask>("POST", `/manual-tasks/${enc(id)}/done`),
  pickManualTask: (id: string, path: string) =>
    request<ManualTask>("POST", `/manual-tasks/${enc(id)}/pick`, { json: { path } satisfies ManualPick }),

  event: (id: string, signal?: AbortSignal) => request<Event>("GET", `/events/${enc(id)}`, { signal }),
  events: (q: { episode_id?: string; since?: string; type?: string; limit?: number } = {}, signal?: AbortSignal) =>
    request<Event[]>("GET", "/events", { query: q, signal }),

  claudeTasks: (status?: TaskState, signal?: AbortSignal) =>
    request<ClaudeTask[]>("GET", "/claude-tasks", { query: { status }, signal }),
  completeClaudeTask: (id: string, body: ClaudeTaskComplete) =>
    request<ClaudeTask>("POST", `/claude-tasks/${enc(id)}/complete`, { json: body }),
};

/** URL for an artifact path relative to the project root (e.g. `episodes/<id>/frames/a.png`). */
/** Folders the API serves read-only at /api/files (Manual task references and uploads). */
const PROJECT_FILES = /^(library|assets\/locked|manual|data\/review)\//;

export function referencesZipUrl(taskId: string): string {
  return `${API_BASE}/manual-tasks/${enc(taskId)}/references.zip`;
}

export function artifactUrl(path: string, episodeId?: string | null): string {
  if (PROJECT_FILES.test(path)) return `${API_BASE}/files/${path.split("/").map(enc).join("/")}`;
  const m = path.match(/^episodes\/([^/]+)\/(.+)$/);
  const ep = m ? m[1] : (episodeId ?? "_library");
  const rest = m ? m[2] : path;
  return `${API_BASE}/artifacts/${enc(ep)}/${rest.split("/").map(enc).join("/")}`;
}

/** SSE url; `lastEventId` resumes after a reconnect (same as the Last-Event-ID header). */
export function streamUrl(episodeId?: string | null, lastEventId?: string | null): string {
  return buildUrl("/events/stream", { episode_id: episodeId ?? undefined, last_event_id: lastEventId ?? undefined });
}
