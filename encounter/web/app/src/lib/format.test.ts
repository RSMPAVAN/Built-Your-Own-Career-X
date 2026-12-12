import { describe, expect, it } from "vitest";
import { formatDuration, formatIst, formatRelative, formatUsd, stageLabel } from "./format";

describe("format", () => {
  it("shows IST (UTC+5:30)", () => {
    expect(formatIst("2026-12-12T04:30:00Z")).toBe("12 Dec, 10:00 IST");
  });
  it("relative time", () => {
    const now = Date.parse("2026-12-12T10:00:00Z");
    expect(formatRelative("2026-12-12T09:59:50Z", now)).toBe("just now");
    expect(formatRelative("2026-12-12T09:55:00Z", now)).toBe("5m ago");
    expect(formatRelative("2026-12-12T07:00:00Z", now)).toBe("3h ago");
    expect(formatRelative("2026-12-12T12:00:00Z", now)).toBe("in 2h");
  });
  it("usd and durations", () => {
    expect(formatUsd(1.8)).toBe("$1.80");
    expect(formatDuration(850)).toBe("850 ms");
    expect(formatDuration(4200)).toBe("4.2 s");
    expect(formatDuration(125000)).toBe("2 min 5 s");
  });
  it("labels stages and gates", () => {
    expect(stageLabel("g3_script")).toBe("G3 Script");
    expect(stageLabel("shot_gen")).toBe("Shot generation");
  });
});
