import { describe, expect, it } from "vitest";
import { formatDuration, formatNumber, fromLocalInput, humanize, timeAgo, toLocalInput } from "./format";

describe("format helpers", () => {
  it("formats durations", () => {
    expect(formatDuration(42)).toBe("42s");
    expect(formatDuration(125)).toBe("2m 5s");
    expect(formatDuration(3 * 3600 + 60)).toBe("3h 1m");
    expect(formatDuration(90000)).toBe("1d 1h 0m");
    expect(formatDuration(null)).toBe("—");
  });
  it("formats numbers with a unit and never shows NaN", () => {
    expect(formatNumber(5.04, 1, "°C")).toBe("5.0 °C");
    expect(formatNumber(null, 1, "°C")).toBe("—");
    expect(formatNumber(Number.NaN)).toBe("—");
  });
  it("humanizes enum values", () => {
    expect(humanize("temperature_high")).toBe("Temperature high");
    expect(humanize("device-status")).toBe("Device status");
    expect(humanize(null)).toBe("—");
  });
  it("describes elapsed time", () => {
    const now = Date.parse("2026-01-01T12:00:00Z");
    expect(timeAgo("2026-01-01T11:59:30Z", now)).toBe("30s ago");
    expect(timeAgo("2026-01-01T10:00:00Z", now)).toBe("2h 0m ago");
    expect(timeAgo(null, now)).toBe("never");
  });
  it("round-trips datetime-local values", () => {
    const d = new Date(2026, 4, 17, 9, 30);
    expect(toLocalInput(d)).toBe("2026-05-17T09:30");
    expect(new Date(fromLocalInput("2026-05-17T09:30")).getTime()).toBe(d.getTime());
  });
});
