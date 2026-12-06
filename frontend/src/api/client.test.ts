import { describe, expect, it, vi } from "vitest";
import { mockApi } from "../test/mockApi";
import { api, ApiError, buildUrl, errorDetail, getToken, onUnauthorized, setToken } from "./client";

describe("buildUrl", () => {
  it("prefixes the API base and skips empty values", () => {
    expect(buildUrl("/alerts", { status: "open", severity: "", device_id: undefined, x: null })).toBe("/api/v1/alerts?status=open");
  });
  it("repeats array parameters", () => {
    expect(buildUrl("/x", { id: [1, 2] })).toBe("/api/v1/x?id=1&id=2");
  });
  it("encodes values", () => {
    expect(buildUrl("/x", { from: "2026-01-01T00:00:00+05:30" })).toBe("/api/v1/x?from=2026-01-01T00%3A00%3A00%2B05%3A30");
  });
});

describe("errorDetail", () => {
  it("returns string details", () => {
    expect(errorDetail({ detail: "alert is already resolved" }, "fallback")).toBe("alert is already resolved");
  });
  it("joins pydantic validation errors with their field", () => {
    const payload = { detail: [{ loc: ["body", "justification"], msg: "String should have at least 10 characters" }, { loc: ["body"], msg: "bad" }] };
    expect(errorDetail(payload, "x")).toBe("justification: String should have at least 10 characters; bad");
  });
  it("falls back when the payload is not an API error", () => {
    expect(errorDetail("oops", "500 Internal Server Error")).toBe("500 Internal Server Error");
  });
});

describe("api", () => {
  it("sends the bearer token and JSON body", async () => {
    const { calls } = mockApi([{ method: "POST", path: "/alerts/5/acknowledge", body: { id: 5 } }]);
    setToken("tok123");
    const result = await api<{ id: number }>("/alerts/5/acknowledge", { method: "POST", body: { note: "seen" } });
    expect(result.id).toBe(5);
    expect(calls[0].headers.Authorization).toBe("Bearer tok123");
    expect(calls[0].body).toEqual({ note: "seen" });
  });

  it("throws ApiError with the server's detail", async () => {
    mockApi([{ path: "/excursions/1", status: 409, body: { detail: "the environmental condition has not recovered yet" } }]);
    await expect(api("/excursions/1")).rejects.toMatchObject({ status: 409, detail: "the environmental condition has not recovered yet" });
  });

  it("notifies the auth layer on 401 except for the login call", async () => {
    const handler = vi.fn();
    onUnauthorized(handler);
    mockApi([
      { path: "/auth/me", status: 401, body: { detail: "session expired" } },
      { method: "POST", path: "/auth/login", status: 401, body: { detail: "invalid username or password" } },
    ]);
    await expect(api("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
    await expect(api("/auth/login", { method: "POST", body: {} })).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
    onUnauthorized(null);
  });

  it("reports network failures as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(api("/x")).rejects.toMatchObject({ status: 0 });
  });

  it("stores the token in sessionStorage only", () => {
    setToken("abc");
    expect(getToken()).toBe("abc");
    expect(localStorage.getItem("cg.token")).toBeNull();
    setToken(null);
    expect(getToken()).toBeNull();
  });
});
