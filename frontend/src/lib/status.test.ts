import { describe, expect, it } from "vitest";
import { asTone, calibrationTone, deviceStatusTone, excursionStatusTone, readingTone, severityTone } from "./status";

describe("status colours", () => {
  it("maps device states: only heartbeat-online is green, offline/maintenance/disabled are grey", () => {
    expect(deviceStatusTone("online")).toBe("green");
    expect(deviceStatusTone("warning")).toBe("amber");
    expect(deviceStatusTone("offline")).toBe("grey");
    expect(deviceStatusTone("maintenance")).toBe("grey");
    expect(deviceStatusTone("disabled")).toBe("grey");
  });
  it("maps severities and workflow states", () => {
    expect(severityTone("critical")).toBe("red");
    expect(severityTone("warning")).toBe("amber");
    expect(severityTone("info")).toBe("blue");
    expect(excursionStatusTone("open")).toBe("red");
    expect(excursionStatusTone("under_investigation")).toBe("amber");
    expect(excursionStatusTone("closed")).toBe("grey");
  });
  it("maps calibration and reading status", () => {
    expect(calibrationTone("overdue")).toBe("red");
    expect(calibrationTone("due_soon")).toBe("amber");
    expect(calibrationTone("not_calibrated")).toBe("grey");
    expect(readingTone("high")).toBe("red");
    expect(readingTone("not_evaluated")).toBe("grey");
  });
  it("treats unknown colours from the API as grey", () => {
    expect(asTone("purple")).toBe("grey");
    expect(asTone("red")).toBe("red");
  });
});
