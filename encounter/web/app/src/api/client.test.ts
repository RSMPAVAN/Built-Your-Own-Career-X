import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, artifactUrl, buildUrl, streamUrl } from "./client";

const okJson = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => vi.restoreAllMocks());

describe("buildUrl", () => {
  it("drops empty query values", () => {
    expect(buildUrl("/events", { episode_id: "a", type: "", since: undefined, limit: 50 })).toBe(
      "/api/events?episode_id=a&limit=50",
    );
  });
  it("leaves paths alone without a query", () => {
    expect(buildUrl("/health")).toBe("/api/health");
  });
});

describe("request", () => {
  it("GETs JSON with no credentials", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(okJson([{ id: "x" }]));
    const res = await api.episodes();
    expect(res).toEqual([{ id: "x" }]);
    const [url, init] = spy.mock.calls[0];
    expect(url).toBe("/api/episodes");
    expect(init?.method).toBe("GET");
    expect(init?.credentials).toBe("omit");
  });

  it("POSTs JSON bodies for gate picks", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(okJson({ status: "picked" }));
    await api.pickGate("20261208-vivekananda", "g3_script", { option_id: "B", quick_accept: false });
    const [url, init] = spy.mock.calls[0];
    expect(url).toBe("/api/episodes/20261208-vivekananda/gates/g3_script/pick");
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>)["Idempotency-Key"]).toBeTruthy();
    expect(JSON.parse(String(init?.body))).toEqual({ option_id: "B", quick_accept: false });
    expect((init?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("sends uploads as multipart without a JSON content type", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(okJson({ id: "m1" }));
    await api.uploadManualTask("m1", [new File(["a"], "a.png"), new File(["b"], "b.png")]);
    const init = spy.mock.calls[0][1]!;
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).getAll("files")).toHaveLength(2);
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });

  it("turns ApiError JSON into an ApiError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      okJson({ code: "gate_open", message: "Waiting for your decision at G3 Script.", hint: "Open the gate." }, 409),
    );
    const err = await api.runEpisode("e1").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.code).toBe("gate_open");
    expect(err.hint).toBe("Open the gate.");
  });

  it("falls back to status text for non-JSON errors", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("boom", { status: 502, statusText: "Bad Gateway" }));
    const err = await api.health().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("http_502");
    expect(err.message).toBe("Bad Gateway");
  });

  it("reports a network failure with a hint", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    const err = await api.health().catch((e) => e);
    expect(err.code).toBe("network");
    expect(err.hint).toMatch(/enc web/);
  });
});

describe("artifactUrl / streamUrl", () => {
  it("maps episode artifact paths to /api/artifacts", () => {
    expect(artifactUrl("episodes/20261205-amul/frames/A4 012.png")).toBe(
      "/api/artifacts/20261205-amul/frames/A4%20012.png",
    );
  });
  it("serves library, locked assets and manual uploads from /api/files", () => {
    expect(artifactUrl("library/wardrobe/teal/a.jpg", "e1")).toBe("/api/files/library/wardrobe/teal/a.jpg");
    expect(artifactUrl("assets/locked/anchor/w01.png")).toBe("/api/files/assets/locked/anchor/w01.png");
    expect(artifactUrl("manual/01ABC/Gemini 1.png")).toBe("/api/files/manual/01ABC/Gemini%201.png");
  });
  it("keeps episode-relative paths on /api/artifacts", () => {
    expect(artifactUrl("frames/x.png", "e1")).toBe("/api/artifacts/e1/frames/x.png");
  });
  it("filters the stream by episode", () => {
    expect(streamUrl("e1")).toBe("/api/events/stream?episode_id=e1");
    expect(streamUrl()).toBe("/api/events/stream");
    expect(streamUrl(null, "01ABC")).toBe("/api/events/stream?last_event_id=01ABC");
  });
});
