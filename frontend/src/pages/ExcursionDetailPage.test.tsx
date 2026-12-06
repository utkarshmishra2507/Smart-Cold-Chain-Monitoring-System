import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { setToken } from "../api/client";
import type { ExcursionDetail } from "../api/types";
import { AuthProvider } from "../auth/AuthContext";
import { makeUser, mockApi } from "../test/mockApi";
import { ExcursionDetailPage } from "./ExcursionDetailPage";

function excursion(overrides: Partial<ExcursionDetail>): ExcursionDetail {
  return {
    id: 3, code: "EXC-000003", device_id: 1, device_uid: "TEMP-001",
    location: { site_id: 1, site_code: "S1", area_id: 1, area_code: "CR1", area_name: "Cold room 1" },
    metric: "temperature", direction: "high", unit: "°C", limit_value: 8, peak_value: 11.4, detection_mode: "real_time", is_simulated: true,
    started_at: "2026-01-01T10:00:00Z", detected_at: "2026-01-01T10:05:00Z", ended_at: "2026-01-01T10:40:00Z", duration_seconds: 2400,
    condition_status: "recovered", status: "resolved", reading_count: 40, temperature_min_c: 8.2, temperature_max_c: 11.4,
    humidity_min_rh: null, humidity_max_rh: null, profile_version_id: 1, quality_decision: null,
    acknowledged_at: "2026-01-01T10:06:00Z", acknowledged_by: "Op (operator1)", acknowledgement_note: null,
    root_cause: "Door left open", investigation_notes: null, investigated_at: null, investigated_by: null,
    resolution_summary: "Door closed, staff briefed", resolved_at: "2026-01-01T11:00:00Z", resolved_by: "Op (operator1)",
    quality_justification: null, quality_reviewed_at: null, quality_reviewed_by: null, closure_notes: null, closed_at: null, closed_by: null,
    profile: { name: "2-8", version: 1, temp_min_c: 2, temp_max_c: 8, excursion_delay_seconds: 300 },
    corrective_actions: [], alerts: [], timeline: [], allowed_actions: [],
    disclaimer: "The system records environmental conditions only. It does not determine whether any product is safe or unsafe.",
    ...overrides,
  };
}

function renderPage(role: "operator" | "quality_manager", detail: ExcursionDetail) {
  setToken("t");
  let current = detail;
  const api = mockApi([
    { path: "/auth/me", body: makeUser(role) },
    { path: "/excursions/3", handler: () => current },
    { path: "/users/assignable", body: [] },
    { path: "/readings/series", body: { device_id: 1, device_uid: "TEMP-001", is_simulated: true, start: "2026-01-01T09:00:00Z", end: "2026-01-01T11:40:00Z", bucket_seconds: null, gap_threshold_seconds: 180, reading_count: 0, points: [], gaps: [], limits: [], excursions: [], notes: [] } },
    {
      method: "POST",
      path: "/excursions/3/quality-decision",
      handler: () => (current = { ...detail, quality_decision: "release_no_impact", allowed_actions: ["record_quality_decision", "return_to_investigation", "close"] }),
    },
  ]);
  render(
    <MemoryRouter initialEntries={["/excursions/3"]}>
      <AuthProvider>
        <Routes>
          <Route path="/excursions/:excursionId" element={<ExcursionDetailPage />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
  return api;
}

describe("excursion workflow controls", () => {
  it("does not offer the quality decision to an operator", async () => {
    renderPage("operator", excursion({ allowed_actions: [] }));
    expect(await screen.findByText(/Only a Quality Manager can record the product-disposition decision/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /quality decision/i })).not.toBeInTheDocument();
    expect(screen.getByText(/does not determine whether any product is safe or unsafe/)).toBeInTheDocument();
    expect(screen.getByText("SIMULATED")).toBeInTheDocument();
  });

  it("lets a quality manager record a justified decision", async () => {
    const { calls } = renderPage("quality_manager", excursion({ allowed_actions: ["record_quality_decision", "return_to_investigation"] }));
    await userEvent.click(await screen.findByRole("button", { name: "Record quality decision" }));
    const submit = screen.getByRole("button", { name: "Record decision" });
    expect(submit).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Decision"), "release_no_impact");
    await userEvent.type(screen.getByLabelText("Justification"), "short");
    expect(submit).toBeDisabled(); // justification needs at least 10 characters
    await userEvent.type(screen.getByLabelText("Justification"), " — stability data SD-12 covers 4 h up to 12 °C");
    await userEvent.click(submit);
    const post = calls.find((c) => c.method === "POST");
    expect(post?.path).toBe("/excursions/3/quality-decision");
    expect(post?.body).toMatchObject({ decision: "release_no_impact" });
    expect(await screen.findByRole("button", { name: "Close excursion" })).toBeInTheDocument();
  });

  it("only shows actions the API allows", async () => {
    renderPage("operator", excursion({ status: "under_investigation", condition_status: "active", ended_at: null, allowed_actions: ["record_investigation", "add_corrective_action"] }));
    expect(await screen.findByRole("button", { name: "Update investigation" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add corrective action" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Resolve/ })).not.toBeInTheDocument();
    expect(screen.getByText("Resolving becomes available once the condition has recovered.")).toBeInTheDocument();
  });
});
