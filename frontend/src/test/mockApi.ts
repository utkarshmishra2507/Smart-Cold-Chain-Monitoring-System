import { vi } from "vitest";
import type { Me } from "../api/types";

type Handler = (url: URL, init: RequestInit) => unknown;
export interface Route {
  method?: string;
  path: string | RegExp;
  status?: number;
  body?: unknown;
  handler?: Handler;
}

/** Replace global fetch with a router over `/api/v1` paths. Unmatched requests return 404. */
export function mockApi(routes: Route[]) {
  const calls: Array<{ method: string; path: string; body: unknown; headers: Record<string, string> }> = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = (init.method ?? "GET").toUpperCase();
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: path + url.search, body, headers: (init.headers ?? {}) as Record<string, string> });
    const route = routes.find((r) => (r.method ?? "GET") === method && (typeof r.path === "string" ? r.path === path : r.path.test(path)));
    if (!route) return new Response(JSON.stringify({ detail: `no mock for ${method} ${path}` }), { status: 404 });
    const payload = route.handler ? route.handler(url, init) : route.body;
    return new Response(payload === undefined ? null : JSON.stringify(payload), {
      status: route.status ?? (payload === undefined ? 204 : 200),
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

const ROLE_PERMISSIONS: Record<string, string[]> = {
  viewer: ["monitoring.view", "alert.view", "excursion.view", "calibration.view", "report.view"],
  operator: ["monitoring.view", "alert.view", "excursion.view", "calibration.view", "report.view", "alert.acknowledge", "alert.resolve", "excursion.acknowledge", "excursion.investigate", "excursion.resolve"],
  quality_manager: ["monitoring.view", "alert.view", "excursion.view", "calibration.view", "report.view", "audit.view", "alert.acknowledge", "excursion.acknowledge", "excursion.investigate", "excursion.resolve", "excursion.quality_decision", "excursion.close", "calibration.manage"],
  admin: ["monitoring.view", "alert.view", "excursion.view", "calibration.view", "report.view", "audit.view", "user.manage", "site.manage", "device.manage", "device.credentials", "profile.manage", "settings.manage", "simulator.control", "alert.acknowledge", "alert.resolve", "calibration.manage"],
};

export function makeUser(role: keyof typeof ROLE_PERMISSIONS, overrides: Partial<Me> = {}): Me {
  return {
    id: 7,
    username: `${role}1`,
    email: null,
    full_name: `Test ${role}`,
    role: { id: 1, name: role, display_name: role.replace("_", " "), description: "" },
    is_active: true,
    must_change_password: false,
    last_login_at: null,
    locked_until: null,
    created_at: "2026-01-01T00:00:00Z",
    deactivated_at: null,
    permissions: ROLE_PERMISSIONS[role],
    ...overrides,
  };
}
