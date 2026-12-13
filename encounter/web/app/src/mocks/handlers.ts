// MSW handlers for every endpoint in navura_core/contract.py (§14.4). Stateful via MockDb.
import { HttpResponse, bypass, delay, http, sse } from "msw";
import type { ClaudeTaskComplete, EpisodeCreate, Event, GateDecide, GatePick, GateWhy, Transcript } from "@/api/types";
import {
  MockHttpError, completeClaudeTask, createEpisode, decideGate, doneManual, pickManual, getEpisode, getGate, listEpisodes,
  listEvents, listGates, getEvent, eventsAfter, pickGate, runEpisode, simulateTick, subscribe, uploadManual, whyGate, type MockDb,
} from "./db";
import { artifactJson } from "./artifacts";

export interface HandlerOptions {
  /** Live simulation on the stream (off for deterministic screenshots). */
  simulate: () => boolean;
  tickMs: number;
  /** Artificial latency so skeletons and optimistic UI are visible. */
  latencyMs: number;
  /** Absolute origin for Node tests; empty in the browser. */
  base?: string;
}

const TRANSCRIPTS = [
  "Focus on the years he spent at ISRO and the SLV-3 failure.",
  "Make it warm and curious, with one hard question near the end.",
  "Students between sixteen and twenty four, mostly in India.",
  "Swami Vivekananda for National Youth Day, ten minutes, in English with a Hindi track. Focus on Chicago 1893 and what it cost him to get there. No miracle claims.",
];
let transcriptN = 0;

function fail(err: unknown) {
  if (err instanceof MockHttpError) {
    return HttpResponse.json({ code: err.code, message: err.message, hint: err.hint }, { status: err.status });
  }
  return HttpResponse.json({ code: "internal", message: String((err as Error)?.message ?? err), hint: null }, { status: 500 });
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function guard<F extends (info: any) => Promise<Response>>(fn: F): F {
  return (async (info: unknown) => {
    try {
      return await fn(info);
    } catch (err) {
      return fail(err);
    }
  }) as F;
}

function contentType(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase();
  return (
    { png: "image/jpeg", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/jpeg", mp4: "video/webm", webm: "video/webm", wav: "audio/webm", mp3: "audio/webm", json: "application/json", md: "text/markdown" } as Record<string, string>
  )[ext ?? ""] ?? "application/octet-stream";
}

function mediaFor(path: string): string | null {
  const p = path.toLowerCase();
  if (/\.(mp4|webm)$/.test(p) && !p.includes("read_through")) return "/mock-artifacts/pushin_preview.webm";
  if (/\.(wav|mp3)$/.test(p) || p.includes("read_through") || p.includes("/voice/")) return "/mock-artifacts/voice_candidate.webm";
  if (/\.(png|jpe?g|webp)$/.test(p)) {
    if (p.includes("plate") || p.includes("wide")) return "/mock-artifacts/plate_wide.jpg";
    if (p.includes("nithya") || p.includes("anchor") || p.includes("a3-") || p.includes("wardrobe")) return "/mock-artifacts/anchor_chair_left.jpg";
    if (p.includes("a4") || p.includes("guest") || p.includes("kurien")) return "/mock-artifacts/guest_chair_right.jpg";
    return "/mock-artifacts/table_mid.jpg";
  }
  return null;
}

export function createHandlers(db: MockDb, opts: HandlerOptions) {
  const P = (path: string) => `${opts.base ?? ""}${path}`;
  const wait = () => (opts.latencyMs ? delay(opts.latencyMs) : Promise.resolve());

  return [
    http.get(P("/api/health"), guard(async () => {
      await wait();
      return HttpResponse.json(structuredClone(db.health));
    })),

    http.get(P("/api/episodes"), guard(async () => {
      await wait();
      return HttpResponse.json(listEpisodes(db));
    })),
    http.post(P("/api/episodes"), guard(async ({ request }) => {
      await wait();
      const body = (await request.json()) as EpisodeCreate;
      return HttpResponse.json(createEpisode(db, body), { status: 201 });
    })),
    http.get<{ id: string }>(P("/api/episodes/:id"), guard(async ({ params }) => {
      await wait();
      return HttpResponse.json(structuredClone(getEpisode(db, params.id)));
    })),
    http.post<{ id: string }>(P("/api/episodes/:id/run"), guard(async ({ params }) => {
      await wait();
      return HttpResponse.json(runEpisode(db, params.id));
    })),

    http.get(P("/api/gates"), guard(async ({ request }) => {
      await wait();
      const status = new URL(request.url).searchParams.get("status");
      return HttpResponse.json(listGates(db, status));
    })),
    http.get<{ id: string; gate: string }>(P("/api/episodes/:id/gates/:gate"), guard(async ({ params }) => {
      await wait();
      return HttpResponse.json(getGate(db, params.id, params.gate));
    })),
    http.post<{ id: string; gate: string }>(P("/api/episodes/:id/gates/:gate/pick"), guard(async ({ params, request }) => {
      await wait();
      return HttpResponse.json(pickGate(db, params.id, params.gate, (await request.json()) as GatePick));
    })),
    http.post<{ id: string; gate: string }>(P("/api/episodes/:id/gates/:gate/why"), guard(async ({ params, request }) => {
      await wait();
      return HttpResponse.json(whyGate(db, params.id, params.gate, ((await request.json()) as GateWhy).text ?? ""));
    })),
    http.post<{ id: string; gate: string }>(P("/api/episodes/:id/gates/:gate/decide"), guard(async ({ params, request }) => {
      await wait();
      return HttpResponse.json(decideGate(db, params.id, params.gate, (await request.json()) as GateDecide));
    })),

    http.post(P("/api/transcribe"), guard(async ({ request }) => {
      const form = await request.formData();
      if (!form.get("audio")) throw new MockHttpError(422, "no_audio", "No audio received.", "Hold the mic button and speak.");
      await delay(900);
      const text = TRANSCRIPTS[transcriptN++ % TRANSCRIPTS.length];
      return HttpResponse.json({ text, language: "en" } satisfies Transcript);
    })),

    http.get(P("/api/manual-tasks"), guard(async () => {
      await wait();
      return HttpResponse.json(structuredClone(db.manualTasks));
    })),
    http.post<{ id: string }>(P("/api/manual-tasks/:id/upload"), guard(async ({ params, request }) => {
      const form = await request.formData();
      const names = form.getAll("files").map((f: FormDataEntryValue) => (f as File).name);
      await delay(Math.max(600, opts.latencyMs));
      if (names.some((n: string) => /fail/i.test(n))) {
        throw new MockHttpError(500, "upload_failed", "The upload was interrupted.", "Try again; nothing was saved.");
      }
      return HttpResponse.json(uploadManual(db, params.id, names));
    })),
    http.post<{ id: string }>(P("/api/manual-tasks/:id/pick"), guard(async ({ params, request }) => {
      await wait();
      const body = (await request.json()) as { path: string };
      return HttpResponse.json(pickManual(db, params.id, body.path));
    })),
    http.post<{ id: string }>(P("/api/manual-tasks/:id/done"), guard(async ({ params }) => {
      await wait();
      return HttpResponse.json(doneManual(db, params.id));
    })),

    // sse() needs EventSource (browser); Node tests drive the store directly.
    ...(typeof EventSource === "undefined" ? [] : [sse(P("/api/events/stream"), ({ client, request }) => {
      const episodeId = new URL(request.url).searchParams.get("episode_id");
      const send = (ev: Event) => {
        if (episodeId && ev.episode_id !== episodeId) return;
        // `event: event`, `id: <ULID>`, `data: <Event JSON>` (contract)
        client.send({ event: "event", id: ev.id, data: ev } as never);
      };
      const lastId = new URL(request.url).searchParams.get("last_event_id") ?? request.headers.get("Last-Event-ID");
      if (lastId) eventsAfter(db, lastId).forEach(send);
      const unsub = subscribe(db, send);
      let n = 0;
      const timer = setInterval(() => {
        if (opts.simulate()) simulateTick(db, n++);
      }, opts.tickMs);
      request.signal.addEventListener("abort", () => {
        unsub();
        clearInterval(timer);
      });
    })]),

    http.get(P("/api/events"), guard(async ({ request }) => {
      await wait();
      const q = new URL(request.url).searchParams;
      return HttpResponse.json(
        listEvents(db, {
          episode_id: q.get("episode_id"),
          since: q.get("since"),
          type: q.get("type"),
          limit: q.get("limit") ? Number(q.get("limit")) : undefined,
        }),
      );
    })),

    http.get<{ id: string }>(P("/api/events/:id"), guard(async ({ params }) => {
      await wait();
      return HttpResponse.json(getEvent(db, params.id));
    })),

    http.get(P("/api/claude-tasks"), guard(async ({ request }) => {
      await wait();
      const status = new URL(request.url).searchParams.get("status");
      return HttpResponse.json(structuredClone(db.claudeTasks.filter((t) => !status || t.status === status)));
    })),
    http.post<{ id: string }>(P("/api/claude-tasks/:id/complete"), guard(async ({ params, request }) => {
      await wait();
      return HttpResponse.json(completeClaudeTask(db, params.id, ((await request.json()) as ClaudeTaskComplete).output ?? {}));
    })),

    http.get(P("/api/artifacts/*"), guard(async ({ request }) => {
      const url = new URL(request.url);
      const rest = decodeURIComponent(url.pathname.replace(/^\/api\/artifacts\//, ""));
      const [episodeId, ...parts] = rest.split("/");
      const path = parts.join("/");
      if (!episodeId || !path || path.includes("..")) {
        throw new MockHttpError(400, "bad_path", "Artifacts are served only from episodes/ and library/.");
      }
      if (path.endsWith(".json") || path.endsWith(".md")) {
        const body = artifactJson(episodeId, path);
        return path.endsWith(".md") ? HttpResponse.text(String(body)) : HttpResponse.json(body as Record<string, unknown>);
      }
      const media = mediaFor(path);
      if (!media) throw new MockHttpError(404, "artifact_not_found", `No artifact at ${path}.`);
      const res = await fetch(bypass(new URL(media, url.origin)));
      return new HttpResponse(await res.arrayBuffer(), { headers: { "Content-Type": contentType(media), "Cache-Control": "max-age=3600" } });
    })),
    http.get(P("/api/files/*"), guard(async ({ request }) => {
      const url = new URL(request.url);
      const path = decodeURIComponent(url.pathname.replace(/^\/api\/files\//, ""));
      if (!/^(library|assets\/locked|manual|data\/review)\//.test(path) || path.includes("..")) {
        throw new MockHttpError(400, "unsafe_path", "Only library/, assets/locked/, manual/ and data/review/.");
      }
      const media = mediaFor(path);
      if (!media) throw new MockHttpError(404, "file_not_found", `No file ${path}.`);
      const res = await fetch(bypass(new URL(media, url.origin)));
      return new HttpResponse(await res.arrayBuffer(), { headers: { "Content-Type": contentType(media), "Cache-Control": "max-age=3600" } });
    })),
  ];
}
