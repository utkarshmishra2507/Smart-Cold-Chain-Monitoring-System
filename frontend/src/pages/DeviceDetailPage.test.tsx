import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { setToken } from "../api/client";
import type { Device } from "../api/types";
import { mockApi } from "../test/mockApi";
import { AdminCard } from "./DeviceDetailPage";

const sensor = {
  id: 5, device_uid: "TEMP-005", name: "Cold room probe", device_type: "temperature_sensor", area_id: null,
  gateway_id: null, gateway_uid: null, communication_protocol: "mqtt", measurement_interval_seconds: 60,
  heartbeat_timeout_seconds: null, firmware_version: null, notes: null, admin_state: "active",
} as unknown as Device;

describe("device administration", () => {
  it("connects a sensor through a gateway (gateway id and protocol are sent together)", async () => {
    setToken("t");
    const onChanged = vi.fn();
    const api = mockApi([
      { path: "/areas", body: [] },
      { path: "/devices", body: [{ id: 9, device_uid: "GW-001", name: "Dock gateway", device_type: "gateway" }] },
      { method: "PATCH", path: "/devices/5", body: { ...sensor, gateway_id: 9 } },
    ]);
    render(<MemoryRouter><AdminCard device={sensor} onChanged={onChanged} /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "Edit details" }));
    await screen.findByRole("option", { name: /Via gateway GW-001/ });
    await userEvent.selectOptions(screen.getByLabelText(/Connection/), "9");
    await userEvent.type(screen.getByLabelText(/Reason/), "Sensor moved behind the dock gateway");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    const patch = api.calls.find((c) => c.method === "PATCH");
    expect(patch?.body).toMatchObject({ gateway_id: 9, communication_protocol: "mqtt_via_gateway", reason: "Sensor moved behind the dock gateway" });
    expect(api.calls.some((c) => c.method === "GET" && c.path.startsWith("/devices?") && c.path.includes("device_type=gateway"))).toBe(true);
    expect(onChanged).toHaveBeenCalled();
  });

  it("does not offer a gateway connection for a gateway device", async () => {
    setToken("t");
    const api = mockApi([{ path: "/areas", body: [] }]);
    render(<MemoryRouter><AdminCard device={{ ...sensor, device_type: "gateway" } as Device} onChanged={() => undefined} /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "Edit details" }));
    expect(screen.queryByLabelText(/Connection/)).not.toBeInTheDocument();
    expect(api.calls.some((c) => c.path.startsWith("/devices"))).toBe(false);
  });
});
