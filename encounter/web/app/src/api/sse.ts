// Live event stream (spec §14.4 `GET /events/stream`, §20.1 live/reconnecting indicator).
// The browser's EventSource retries on its own and sends Last-Event-ID; when it gives up
// (readyState CLOSED) we reconnect with exponential backoff and backfill the gap from
// `GET /events?since=` so no event is lost. Duplicate ids are dropped.
import type { Event } from "./types";

export type StreamStatus = "connecting" | "live" | "reconnecting";

export interface EventSourceLike {
  readyState: number;
  onopen: ((ev: unknown) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  addEventListener(type: string, listener: (ev: { data: string; lastEventId?: string }) => void): void;
  close(): void;
}

export interface StreamOptions {
  url: string;
  onEvent: (event: Event) => void;
  onStatus?: (status: StreamStatus) => void;
  /** Fetch events after `sinceTs` (ascending or descending; we sort). */
  backfill?: (sinceTs: string) => Promise<Event[]>;
  factory?: (url: string) => EventSourceLike;
  baseDelayMs?: number;
  maxDelayMs?: number;
}

const CLOSED = 2;
const SEEN_LIMIT = 2000;

export function backoffDelay(attempt: number, base = 1000, max = 15000): number {
  return Math.min(max, base * 2 ** Math.max(0, attempt));
}

export function connectEventStream(opts: StreamOptions): () => void {
  const factory = opts.factory ?? ((url: string) => new EventSource(url) as unknown as EventSourceLike);
  const base = opts.baseDelayMs ?? 1000;
  const max = opts.maxDelayMs ?? 15000;
  const seen = new Set<string>();
  const seenOrder: string[] = [];
  let lastTs: string | null = null;
  let attempt = 0;
  let disconnected = false;
  let disposed = false;
  let es: EventSourceLike | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let status: StreamStatus | null = null;

  const setStatus = (s: StreamStatus) => {
    if (s !== status) {
      status = s;
      opts.onStatus?.(s);
    }
  };

  const deliver = (ev: Event) => {
    if (!ev || typeof ev.id !== "string" || seen.has(ev.id)) return;
    seen.add(ev.id);
    seenOrder.push(ev.id);
    if (seenOrder.length > SEEN_LIMIT) seen.delete(seenOrder.shift()!);
    if (!lastTs || ev.ts > lastTs) lastTs = ev.ts;
    opts.onEvent(ev);
  };

  const runBackfill = async () => {
    if (!opts.backfill || !lastTs) return;
    try {
      const missed = await opts.backfill(lastTs);
      [...missed].sort((a, b) => (a.ts < b.ts ? -1 : a.ts > b.ts ? 1 : 0)).forEach(deliver);
    } catch {
      // the next reconnect tries again
    }
  };

  const open = () => {
    if (disposed) return;
    setStatus(attempt === 0 && !disconnected ? "connecting" : "reconnecting");
    const source = factory(opts.url);
    es = source;
    source.onopen = () => {
      if (disposed || es !== source) return;
      attempt = 0;
      setStatus("live");
      if (disconnected) {
        disconnected = false;
        void runBackfill();
      }
    };
    source.addEventListener("event", (msg) => {
      if (disposed || es !== source) return;
      try {
        deliver(JSON.parse(msg.data) as Event);
      } catch {
        // malformed frame: ignore
      }
    });
    source.onerror = () => {
      if (disposed || es !== source) return;
      disconnected = true;
      setStatus("reconnecting");
      if (source.readyState === CLOSED) {
        source.close();
        es = null;
        const delay = backoffDelay(attempt, base, max);
        attempt += 1;
        timer = setTimeout(open, delay);
      }
    };
  };

  open();

  return () => {
    disposed = true;
    if (timer) clearTimeout(timer);
    es?.close();
    es = null;
  };
}
