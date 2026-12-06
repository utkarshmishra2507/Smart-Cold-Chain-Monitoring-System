import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Area, Device, Site } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Card, Empty, ErrorBanner, Field, LastUpdated, Loading, Modal, PageHeader, SimulatedBadge, StatusBadge } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatNumber, humanize, timeAgo } from "../lib/format";
import { calibrationTone, deviceStatusTone } from "../lib/status";

export function areaLabel(a: Area): string {
  return `${a.site_code ?? ""} / ${a.facility_code ?? ""} / ${a.code} — ${a.name}`;
}

function RegisterDevice({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const areas = useApi((signal) => api<Area[]>("/areas", { signal }), []);
  const { busy, error, run } = useAction();
  const [f, setF] = useState({
    device_uid: "", name: "", device_type: "temperature_humidity_sensor", manufacturer: "", model: "", serial_number: "", area_id: "",
    measurement_interval_seconds: "60", heartbeat_timeout_seconds: "", is_simulated: false, firmware_version: "", installation_date: "", notes: "",
  });
  const set = (patch: Partial<typeof f>) => setF((s) => ({ ...s, ...patch }));
  const opt = (v: string) => v.trim() || null;

  async function save() {
    const device = await run(() =>
      api<Device>("/devices", {
        method: "POST",
        body: {
          device_uid: f.device_uid.trim(), name: f.name.trim(), device_type: f.device_type, manufacturer: opt(f.manufacturer), model: opt(f.model),
          serial_number: opt(f.serial_number), area_id: f.area_id ? Number(f.area_id) : null,
          measurement_interval_seconds: Number(f.measurement_interval_seconds),
          heartbeat_timeout_seconds: f.heartbeat_timeout_seconds ? Number(f.heartbeat_timeout_seconds) : null,
          communication_protocol: "mqtt", is_simulated: f.is_simulated, firmware_version: opt(f.firmware_version),
          installation_date: f.installation_date || null, notes: opt(f.notes),
        },
      }),
    );
    if (device) navigate(`/devices/${device.id}`);
  }

  return (
    <Modal
      open
      wide
      title="Register device"
      onClose={onClose}
      footer={
        <>
          <button className="btn-secondary" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || f.device_uid.trim().length < 2 || !f.name.trim()} onClick={save}>
            {busy ? "Saving…" : "Register"}
          </button>
        </>
      }
    >
      <ErrorBanner message={error} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Device ID" hint="Unique; used as the MQTT client/user name and in the topic (letters, digits, - and _).">
          {(id) => <input id={id} className="input" value={f.device_uid} onChange={(e) => set({ device_uid: e.target.value })} placeholder="TEMP-001" />}
        </Field>
        <Field label="Name">{(id) => <input id={id} className="input" value={f.name} onChange={(e) => set({ name: e.target.value })} placeholder="Cold room 1 — probe A" />}</Field>
        <Field label="Type">
          {(id) => (
            <select id={id} className="input" value={f.device_type} onChange={(e) => set({ device_type: e.target.value })}>
              <option value="temperature_humidity_sensor">Temperature + humidity sensor</option>
              <option value="temperature_sensor">Temperature sensor</option>
              <option value="gateway">Gateway</option>
            </select>
          )}
        </Field>
        <Field label="Storage area">
          {(id) => (
            <select id={id} className="input" value={f.area_id} onChange={(e) => set({ area_id: e.target.value })}>
              <option value="">— not assigned yet —</option>
              {areas.data?.map((a) => (
                <option key={a.id} value={a.id}>{areaLabel(a)}</option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Measurement interval (s)">{(id) => <input id={id} type="number" min={5} className="input" value={f.measurement_interval_seconds} onChange={(e) => set({ measurement_interval_seconds: e.target.value })} />}</Field>
        <Field label="Offline after (s)" hint="Blank = system default (a multiple of the interval).">
          {(id) => <input id={id} type="number" min={10} className="input" value={f.heartbeat_timeout_seconds} onChange={(e) => set({ heartbeat_timeout_seconds: e.target.value })} />}
        </Field>
        <Field label="Manufacturer">{(id) => <input id={id} className="input" value={f.manufacturer} onChange={(e) => set({ manufacturer: e.target.value })} />}</Field>
        <Field label="Model">{(id) => <input id={id} className="input" value={f.model} onChange={(e) => set({ model: e.target.value })} />}</Field>
        <Field label="Serial number">{(id) => <input id={id} className="input" value={f.serial_number} onChange={(e) => set({ serial_number: e.target.value })} />}</Field>
        <Field label="Firmware version">{(id) => <input id={id} className="input" value={f.firmware_version} onChange={(e) => set({ firmware_version: e.target.value })} />}</Field>
        <Field label="Installation date">{(id) => <input id={id} type="date" className="input" value={f.installation_date} onChange={(e) => set({ installation_date: e.target.value })} />}</Field>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={f.is_simulated} onChange={(e) => set({ is_simulated: e.target.checked })} />
        Simulated device (data will be labelled SIMULATED everywhere, including reports)
      </label>
      <Field label="Notes">{(id) => <textarea id={id} className="input" value={f.notes} onChange={(e) => set({ notes: e.target.value })} />}</Field>
    </Modal>
  );
}

export function DevicesPage() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [registering, setRegistering] = useState(false);
  const siteId = params.get("site_id") ?? "";
  const q = params.get("q") ?? "";
  const includeDisabled = params.get("include_disabled") === "true";
  const sites = useApi((signal) => api<Site[]>("/sites", { signal }), []);
  const list = useApi(
    (signal) => api<Device[]>("/devices", { query: { site_id: siteId || undefined, q: q || undefined, include_disabled: includeDisabled || undefined }, signal }),
    [siteId, q, includeDisabled],
    { refreshMs: 15000 },
  );
  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next, { replace: true });
  }
  return (
    <div className="space-y-4">
      <PageHeader
        title="Devices"
        subtitle="Online/offline is decided only by heartbeat messages, not by readings."
        actions={
          <>
            <LastUpdated at={list.lastUpdated} error={list.error} />
            {can("device.manage") && (
              <button className="btn-primary" onClick={() => setRegistering(true)}>
                Register device
              </button>
            )}
          </>
        }
      />
      <Card>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <input aria-label="Search devices" className="input w-56" placeholder="Search ID, name, serial…" defaultValue={q} onChange={(e) => setFilter("q", e.target.value)} />
          <select aria-label="Site" className="input w-auto" value={siteId} onChange={(e) => setFilter("site_id", e.target.value)}>
            <option value="">All sites</option>
            {sites.data?.map((s) => (
              <option key={s.id} value={s.id}>{s.code} — {s.name}</option>
            ))}
          </select>
          <label className="flex items-center gap-1.5 text-sm text-slate-700">
            <input type="checkbox" checked={includeDisabled} onChange={(e) => setFilter("include_disabled", e.target.checked ? "true" : "")} />
            Include disabled
          </label>
        </div>
        <ErrorBanner message={!list.data ? list.error : null} onRetry={list.reload} />
        {!list.data && list.loading && <Loading />}
        {list.data && list.data.length === 0 && <Empty>No devices found.</Empty>}
        {list.data && list.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Device</th>
                  <th>Location</th>
                  <th>Status</th>
                  <th>Last heartbeat</th>
                  <th className="text-right">Temperature</th>
                  <th className="text-right">Humidity</th>
                  <th className="text-right">Battery</th>
                  <th>Calibration</th>
                </tr>
              </thead>
              <tbody>
                {list.data.map((d) => (
                  <tr key={d.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/devices/${d.id}`)}>
                    <td>
                      <Link to={`/devices/${d.id}`} className="font-medium text-sky-700 hover:underline" onClick={(e) => e.stopPropagation()}>
                        {d.device_uid}
                      </Link>{" "}
                      {d.is_simulated && <SimulatedBadge />}
                      <div className="text-xs text-slate-500">{d.name} · {humanize(d.device_type)}</div>
                    </td>
                    <td>{d.location ? `${d.location.site_code} / ${d.location.area_code}` : <span className="text-slate-400">Unassigned</span>}</td>
                    <td>
                      <StatusBadge tone={deviceStatusTone(d.display_status)} value={d.display_status} />
                      {d.warnings.length > 0 && <div className="mt-0.5 max-w-56 truncate text-xs text-amber-700" title={d.warnings.join("; ")}>{d.warnings.join("; ")}</div>}
                    </td>
                    <td>{timeAgo(d.status?.last_seen_at)}</td>
                    <td className="text-right tabular-nums">{formatNumber(d.status?.last_temperature_c, 1, "°C")}</td>
                    <td className="text-right tabular-nums">{formatNumber(d.status?.last_humidity_rh, 0, "%RH")}</td>
                    <td className="text-right tabular-nums">{d.status?.battery_percentage !== null && d.status?.battery_percentage !== undefined ? `${d.status.battery_percentage} %` : "—"}</td>
                    <td>
                      {d.device_type !== "gateway" && <StatusBadge tone={calibrationTone(d.calibration_status)} value={d.calibration_status} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {registering && <RegisterDevice onClose={() => setRegistering(false)} />}
    </div>
  );
}
