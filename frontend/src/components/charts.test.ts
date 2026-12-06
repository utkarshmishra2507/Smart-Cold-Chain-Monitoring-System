import { describe, expect, it } from "vitest";
import type { Series } from "../api/types";
import { resolveRange } from "./DeviceChartPanel";
import { isRightHalf, timeTicks, toChartPoints } from "./ReadingsChart";

const series = {
  device_id: 1, device_uid: "T-1", is_simulated: false, start: "2026-01-01T00:00:00Z", end: "2026-01-01T01:00:00Z",
  bucket_seconds: null, gap_threshold_seconds: 180, reading_count: 3,
  points: [
    { t: "2026-01-01T00:00:00Z", temperature_c: 5.1, humidity_rh: 50, temperature_status: "normal" },
    { t: "2026-01-01T00:10:00Z", gap: true },
    { t: "2026-01-01T00:20:00Z", temperature_c: 9.2, humidity_rh: null, temperature_status: "high", is_late: true },
  ],
  gaps: [{ start: "2026-01-01T00:01:00Z", end: "2026-01-01T00:20:00Z" }], limits: [], excursions: [], notes: [],
} as unknown as Series;

describe("toChartPoints", () => {
  it("turns gap markers into null values so the line is not interpolated", () => {
    const pts = toChartPoints(series, "temperature");
    expect(pts.map((p) => p.value)).toEqual([5.1, null, 9.2]);
    expect(pts[2]).toMatchObject({ status: "high", late: true, isolated: true });
    expect(pts[0].isolated).toBe(true);
  });
  it("keeps missing humidity as null, never zero", () => {
    expect(toChartPoints(series, "humidity").map((p) => p.value)).toEqual([50, null, null]);
  });
});

describe("resolveRange", () => {
  const now = Date.parse("2026-01-02T00:00:00Z");
  it("computes preset windows ending now", () => {
    expect(resolveRange("1h", { from: "", to: "" }, now)).toEqual({ from: "2026-01-01T23:00:00.000Z", to: "2026-01-02T00:00:00.000Z" });
    expect(resolveRange("7d", { from: "", to: "" }, now)?.from).toBe("2025-12-26T00:00:00.000Z");
  });
  it("rejects an inverted custom range", () => {
    expect(resolveRange("custom", { from: "2026-01-02T10:00", to: "2026-01-02T09:00" }, now)).toBeNull();
    expect(resolveRange("custom", { from: "2026-01-02T08:00", to: "2026-01-02T09:00" }, now)).not.toBeNull();
  });
});

describe("timeTicks", () => {
  it("spaces ticks on round boundaries within the window", () => {
    const start = Date.parse("2026-01-01T10:03:00Z");
    const end = start + 3600_000;
    const ticks = timeTicks(start, end);
    expect(ticks.length).toBeGreaterThanOrEqual(4);
    expect(ticks.length).toBeLessThanOrEqual(7);
    expect(ticks.every((t) => t >= start && t <= end)).toBe(true);
    const step = ticks[1] - ticks[0];
    expect(step % 60_000).toBe(0);
    expect(ticks.every((t, i) => i === 0 || t - ticks[i - 1] === step)).toBe(true);
  });
  it("returns nothing for an empty window", () => {
    expect(timeTicks(5, 5)).toEqual([]);
  });
});

describe("isRightHalf (band label placement)", () => {
  const start = Date.parse("2026-01-01T00:00:00Z");
  const end = Date.parse("2026-01-02T00:00:00Z");
  it("places bands by their visible midpoint", () => {
    expect(isRightHalf("2026-01-01T23:50:00Z", "2026-01-01T23:55:00Z", start, end)).toBe(true);
    expect(isRightHalf("2026-01-01T01:00:00Z", "2026-01-01T02:00:00Z", start, end)).toBe(false);
  });
  it("treats an open band as reaching the end of the range and clips to the range", () => {
    expect(isRightHalf("2026-01-01T13:00:00Z", null, start, end)).toBe(true);
    expect(isRightHalf("2025-12-30T00:00:00Z", "2026-01-01T03:00:00Z", start, end)).toBe(false);
  });
});
