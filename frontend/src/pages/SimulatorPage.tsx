import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Device, SimulatorStatus } from "../api/types";
import { Badge, Card, Empty, ErrorBanner, LastUpdated, Loading, Notice, PageHeader } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, humanize } from "../lib/format";

export function SimulatorPage() {
  const status = useApi((signal) => api<SimulatorStatus>("/simulator", { signal }), [], { refreshMs: 5000 });
  const devices = useApi((signal) => api<Device[]>("/devices", { signal }), []);
  const action = useAction();
  const [scenario, setScenario] = useState<Record<number, string>>({});
  const sim = status.data;
  const simulated = (devices.data ?? []).filter((d) => d.is_simulated && d.device_type !== "gateway");

  async function call(path: string, body?: unknown) {
    const ok = await action.run(() => api(path, { method: "POST", body: body ?? {} }).then(() => true));
    if (ok) await status.reload();
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Device simulator"
        subtitle="Drives devices registered as simulated through the real MQTT broker. For development, training and validation only."
        actions={<LastUpdated at={status.lastUpdated} error={status.error} />}
      />
      <Notice tone="amber">
        Everything produced here is stored and labelled as SIMULATED data (dashboards, alerts, excursions and reports). Starting a device rotates its MQTT password; the new
        password goes straight to the simulator and is never shown in the browser.
      </Notice>
      <ErrorBanner message={!sim ? status.error : null} onRetry={status.reload} />
      {!sim && status.loading && <Loading />}
      {sim && !sim.available && (
        <Notice tone="grey">
          <strong>Simulator unavailable</strong> — {sim.reason}. Simulated devices can still be driven from the command line (see the hardware integration guide).
        </Notice>
      )}
      {sim?.available && (
        <Card title="Simulated devices">
          <ErrorBanner message={action.error} />
          {simulated.length === 0 && <Empty>No devices are registered as simulated. Register one under Devices with “Simulated device” ticked.</Empty>}
          {simulated.length > 0 && (
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>Simulator state</th>
                    <th>Last generated reading</th>
                    <th>Scenario</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {simulated.map((d) => {
                    const s = sim.devices.find((x) => x.device_id === d.device_uid);
                    const chosen = scenario[d.id] ?? s?.scenario ?? "normal";
                    const last = s?.last_reading as Record<string, unknown> | null | undefined;
                    return (
                      <tr key={d.id}>
                        <td>
                          <Link to={`/devices/${d.id}`} className="font-medium text-sky-700 hover:underline">{d.device_uid}</Link>
                          <div className="text-xs text-slate-500">{d.location ? `${d.location.site_code} / ${d.location.area_code}` : "not assigned"}</div>
                        </td>
                        <td>
                          {s?.running ? (
                            <>
                              <Badge tone={s.connected ? "green" : "amber"}>{s.connected ? "Running — connected" : "Running — not connected"}</Badge>
                              <div className="text-xs text-slate-500">
                                {s.readings_generated} readings · every {s.interval_seconds}s · battery {s.battery_percentage}%{s.buffered_readings ? ` · ${s.buffered_readings} buffered` : ""}
                              </div>
                              {s.last_error && <div className="text-xs text-red-700">{s.last_error}</div>}
                            </>
                          ) : (
                            <Badge>Stopped</Badge>
                          )}
                        </td>
                        <td className="text-xs">
                          {last ? (
                            <>
                              {String(last.temperature_c ?? "—")} °C{last.humidity_rh !== undefined && last.humidity_rh !== null ? ` · ${String(last.humidity_rh)} %RH` : ""}
                              <div className="text-slate-500">{formatDateTime(String(last.recorded_at ?? ""))}</div>
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td>
                          <select aria-label={`Scenario for ${d.device_uid}`} className="input w-56" value={chosen} onChange={(e) => setScenario({ ...scenario, [d.id]: e.target.value })}>
                            {sim.scenarios.map((sc) => (
                              <option key={sc.name} value={sc.name} title={sc.description}>{humanize(sc.name)}</option>
                            ))}
                          </select>
                        </td>
                        <td className="space-x-2 text-right whitespace-nowrap">
                          {s?.running ? (
                            <>
                              <button className="btn-secondary" disabled={action.busy || chosen === s.scenario} onClick={() => call(`/simulator/devices/${d.id}/scenario`, { scenario: chosen })}>Apply scenario</button>
                              <button className="btn-secondary" disabled={action.busy} onClick={() => call(`/simulator/devices/${d.id}/stop`)}>Stop</button>
                            </>
                          ) : (
                            <button className="btn-primary" disabled={action.busy || d.admin_state === "disabled"} onClick={() => call(`/simulator/devices/${d.id}/start`, { scenario: chosen })}>Start</button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {sim.scenarios.length > 0 && (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer text-slate-600">Scenario descriptions</summary>
              <dl className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                {sim.scenarios.map((sc) => (
                  <div key={sc.name}>
                    <dt className="font-medium">{humanize(sc.name)}</dt>
                    <dd className="text-xs text-slate-500">{sc.description}</dd>
                  </div>
                ))}
              </dl>
            </details>
          )}
        </Card>
      )}
    </div>
  );
}
