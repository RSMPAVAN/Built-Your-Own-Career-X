import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { backoffDelay, connectEventStream, type EventSourceLike, type StreamStatus } from "./sse";
import type { Event } from "./types";

class FakeES implements EventSourceLike {
  static all: FakeES[] = [];
  readyState = 0;
  onopen: ((ev: unknown) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  listeners: Record<string, ((ev: { data: string }) => void)[]> = {};
  closed = false;
  constructor(public url: string) {
    FakeES.all.push(this);
  }
  addEventListener(type: string, l: (ev: { data: string }) => void) {
    (this.listeners[type] ??= []).push(l);
  }
  close() {
    this.closed = true;
    this.readyState = 2;
  }
  open() {
    this.readyState = 1;
    this.onopen?.({});
  }
  emit(ev: Partial<Event>) {
    this.listeners.event?.forEach((l) => l({ data: JSON.stringify(ev) }));
  }
  fail(closed: boolean) {
    this.readyState = closed ? 2 : 0;
    this.onerror?.({});
  }
}

const ev = (id: string, ts: string): Partial<Event> => ({ id, ts, type: "stage.progress", summary: id });

beforeEach(() => {
  FakeES.all = [];
  vi.useFakeTimers();
});
afterEach(() => vi.useRealTimers());

describe("backoffDelay", () => {
  it("doubles and caps", () => {
    expect([0, 1, 2, 3, 4, 5].map((a) => backoffDelay(a))).toEqual([1000, 2000, 4000, 8000, 15000, 15000]);
  });
});

describe("connectEventStream", () => {
  it("goes connecting -> live and delivers events once", () => {
    const statuses: StreamStatus[] = [];
    const got: string[] = [];
    connectEventStream({
      url: () => "/api/events/stream",
      factory: (u) => new FakeES(u),
      onStatus: (s) => statuses.push(s),
      onEvent: (e) => got.push(e.id),
    });
    const es = FakeES.all[0];
    es.open();
    es.emit(ev("A", "2026-12-12T10:00:00Z"));
    es.emit(ev("A", "2026-12-12T10:00:00Z"));
    es.emit(ev("B", "2026-12-12T10:00:01Z"));
    expect(statuses).toEqual(["connecting", "live"]);
    expect(got).toEqual(["A", "B"]);
  });

  it("shows reconnecting while the browser retries on its own", () => {
    const statuses: StreamStatus[] = [];
    connectEventStream({ url: () => "u", factory: (u) => new FakeES(u), onStatus: (s) => statuses.push(s), onEvent: () => {} });
    const es = FakeES.all[0];
    es.open();
    es.fail(false);
    expect(statuses.at(-1)).toBe("reconnecting");
    expect(FakeES.all).toHaveLength(1);
    es.open();
    expect(statuses.at(-1)).toBe("live");
  });

  it("reconnects with backoff after a hard close and resumes from the last event id", () => {
    const got: string[] = [];
    connectEventStream({ url: (last) => (last ? `u?last_event_id=${last}` : "u"), factory: (u) => new FakeES(u), onEvent: (e) => got.push(e.id) });
    expect(FakeES.all[0].url).toBe("u");
    FakeES.all[0].open();
    FakeES.all[0].emit(ev("A", "2026-12-12T10:00:00Z"));
    FakeES.all[0].emit(ev("B", "2026-12-12T10:00:01Z"));
    FakeES.all[0].fail(true);
    expect(FakeES.all[0].closed).toBe(true);

    vi.advanceTimersByTime(999);
    expect(FakeES.all).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeES.all).toHaveLength(2);
    expect(FakeES.all[1].url).toBe("u?last_event_id=B");

    // second attempt fails too: next delay is 2 s
    FakeES.all[1].fail(true);
    vi.advanceTimersByTime(1999);
    expect(FakeES.all).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeES.all).toHaveLength(3);

    // the server replays from B; B is dropped as a duplicate
    FakeES.all[2].open();
    FakeES.all[2].emit(ev("B", "2026-12-12T10:00:01Z"));
    FakeES.all[2].emit(ev("C", "2026-12-12T10:00:02Z"));
    expect(got).toEqual(["A", "B", "C"]);
  });

  it("ignores events from a stale source and stops after dispose", () => {
    const got: string[] = [];
    const stop = connectEventStream({ url: () => "u", factory: (u) => new FakeES(u), onEvent: (e) => got.push(e.id) });
    const es = FakeES.all[0];
    es.open();
    stop();
    es.emit(ev("X", "2026-12-12T10:00:00Z"));
    expect(got).toEqual([]);
    expect(es.closed).toBe(true);
    vi.advanceTimersByTime(60000);
    expect(FakeES.all).toHaveLength(1);
  });

  it("skips malformed frames", () => {
    const got: string[] = [];
    connectEventStream({ url: () => "u", factory: (u) => new FakeES(u), onEvent: (e) => got.push(e.id) });
    const es = FakeES.all[0];
    es.open();
    es.listeners.event[0]({ data: "{not json" });
    es.emit(ev("ok", "2026-12-12T10:00:00Z"));
    expect(got).toEqual(["ok"]);
  });
});
