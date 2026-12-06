import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import App from "./App";
import { setToken } from "./api/client";
import { AuthProvider } from "./auth/AuthContext";
import { makeUser, mockApi, type Route } from "./test/mockApi";

const EMPTY_SUMMARY = {
  generated_at: "2026-01-01T00:00:00Z",
  devices: { total: 0, online: 0, offline: 0 },
  alerts: { active_critical: 0, active_warning: 0, unacknowledged: 0 },
  excursions: { active: 0, open_investigations: 0, awaiting_quality_review: 0 },
  calibration: { valid: 0, due_soon: 0, overdue: 0, not_calibrated: 0 },
  areas: { total: 0, green: 0, amber: 0, red: 0, grey: 0 },
};
const common: Route[] = [
  { path: "/notifications", body: { items: [], unread: 0, email_enabled: false } },
  { path: "/monitoring/summary", body: EMPTY_SUMMARY },
  { path: "/monitoring/overview", body: { generated_at: "2026-01-01T00:00:00Z", areas: [], unassigned_devices: [] } },
];

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("authentication", () => {
  it("shows the sign-in page without a session and signs in", async () => {
    const { calls } = mockApi([
      ...common,
      { method: "POST", path: "/auth/login", body: { access_token: "t1", token_type: "bearer", expires_at: "2026-01-01T08:00:00Z", user: makeUser("operator") } },
      { path: "/auth/me", body: makeUser("operator") },
    ]);
    renderAt("/");
    await userEvent.type(await screen.findByLabelText("Username"), "operator1");
    await userEvent.type(screen.getByLabelText("Password"), "Secret-Password-1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/auth/login")?.body).toEqual({ username: "operator1", password: "Secret-Password-1" });
    expect(sessionStorage.getItem("cg.token")).toBe("t1");
  });

  it("shows the server's error on failed sign-in", async () => {
    mockApi([{ method: "POST", path: "/auth/login", status: 401, body: { detail: "invalid username or password" } }]);
    renderAt("/login");
    await userEvent.type(await screen.findByLabelText("Username"), "x");
    await userEvent.type(screen.getByLabelText("Password"), "y");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("invalid username or password");
  });

  it("forces a password change before anything else", async () => {
    setToken("t");
    mockApi([...common, { path: "/auth/me", body: makeUser("admin", { must_change_password: true }) }]);
    renderAt("/users");
    expect(await screen.findByText("You must change your password before continuing.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "My account" })).toBeInTheDocument();
  });
});

describe("forced password change", () => {
  it("changes the password (204 response) and continues to the dashboard", async () => {
    setToken("t");
    let forced = true;
    const { calls } = mockApi([
      ...common,
      { path: "/auth/me", handler: () => makeUser("operator", { must_change_password: forced }) },
      { method: "POST", path: "/auth/change-password", handler: () => { forced = false; return undefined; } },
    ]);
    renderAt("/");
    expect(await screen.findByText("You must change your password before continuing.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Current password"), "Old-Password-123");
    await userEvent.type(screen.getByLabelText("New password"), "New-Password-456");
    await userEvent.type(screen.getByLabelText("Confirm new password"), "New-Password-456");
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/auth/change-password")?.body).toEqual({ current_password: "Old-Password-123", new_password: "New-Password-456" });
  });

  it("refuses mismatched confirmation without calling the API", async () => {
    setToken("t");
    const { calls } = mockApi([...common, { path: "/auth/me", body: makeUser("operator", { must_change_password: true }) }]);
    renderAt("/account");
    await userEvent.type(await screen.findByLabelText("Current password"), "Old-Password-123");
    await userEvent.type(screen.getByLabelText("New password"), "New-Password-456");
    await userEvent.type(screen.getByLabelText("Confirm new password"), "Different-789");
    await userEvent.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The new passwords do not match.");
    expect(calls.some((c) => c.path === "/auth/change-password")).toBe(false);
  });
});

describe("permission-aware navigation (UI hint only; the API enforces RBAC)", () => {
  it("hides admin sections from a viewer and refuses the page", async () => {
    setToken("t");
    mockApi([...common, { path: "/auth/me", body: makeUser("viewer") }]);
    renderAt("/users");
    expect(await screen.findByText(/You do not have permission to view this page/)).toBeInTheDocument();
    const nav = screen.getAllByRole("navigation")[0];
    expect(within(nav).queryByText("Users")).not.toBeInTheDocument();
    expect(within(nav).queryByText("Audit trail")).not.toBeInTheDocument();
    expect(within(nav).queryByText("Simulator")).not.toBeInTheDocument();
    expect(within(nav).getByText("Alerts")).toBeInTheDocument();
  });

  it("shows admin sections to an administrator", async () => {
    setToken("t");
    mockApi([...common, { path: "/auth/me", body: makeUser("admin") }, { path: "/users", body: [] }, { path: "/roles", body: [] }]);
    renderAt("/users");
    expect(await screen.findByRole("heading", { name: "Users" })).toBeInTheDocument();
    const nav = screen.getAllByRole("navigation")[0];
    expect(within(nav).getByText("Audit trail")).toBeInTheDocument();
    expect(within(nav).getByText("Simulator")).toBeInTheDocument();
  });

  it("returns to the sign-in page when the session expires", async () => {
    setToken("t");
    let meCalls = 0;
    mockApi([
      { path: "/auth/me", handler: () => (meCalls++ === 0 ? makeUser("viewer") : undefined) },
      { path: "/notifications", status: 401, body: { detail: "session expired" } },
      { path: "/monitoring/summary", status: 401, body: { detail: "session expired" } },
      { path: "/monitoring/overview", status: 401, body: { detail: "session expired" } },
    ]);
    renderAt("/");
    expect(await screen.findByText("Your session ended. Please sign in again.")).toBeInTheDocument();
    await waitFor(() => expect(sessionStorage.getItem("cg.token")).toBeNull());
  });
});
