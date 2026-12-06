import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Area, Credential, Device, DeviceEvent, Page, Reading } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { CalibrationRecords } from "../components/CalibrationRecords";
import { DeviceChartPanel } from "../components/DeviceChartPanel";
import { Badge, Card, Empty, ErrorBanner, Field, KeyValue, LastUpdated, Loading, Modal, Notice, PageHeader, Pagination, ReasonDialog, SimulatedBadge, StatusBadge } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, formatNumber, humanize, timeAgo } from "../lib/format";
import { calibrationTone, deviceStatusTone, readingTone, severityTone } from "../lib/status";
import { areaLabel } from "./DevicesPage";

const PAGE = 25;

function ReadingsTable({ deviceId }: { deviceId: number }) {
  const [offset, setOffset] = useState(0);
  // The API requires an explicit window: show the last 30 days, newest first.
  const { data, error } = useApi(
    (signal) => {
      const to = new Date();
      const from = new Date(to.getTime() - 30 * 86_400_000);
      return api<Page<Reading>>("/readings", { query: { device_id: deviceId, from: from.toISOString(), to: to.toISOString(), limit: PAGE, offset }, signal });
    },
    [deviceId, offset],
    { refreshMs: 30000 },
  );
  if (error && !data) return <ErrorBanner message={error} />;
  if (!data) return <Loading />;
  if (data.items.length === 0) return <Empty>No readings in the last 30 days.</Empty>;
  return (
    <>
      <div className="overflow-x-auto">
        <table className="table-base">
          <thead>
            <tr>
              <th>Seq.</th>
              <th>Recorded (device)</th>
              <th>Received</th>
              <th className="text-right">Temp.</th>
              <th className="text-right">Humidity</th>
              <th className="text-right">Battery</th>
              <th>Door</th>
              <th>Flags</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((r) => (
              <tr key={r.id}>
                <td className="tabular-nums">{r.sequence}</td>
                <td>{formatDateTime(r.recorded_at)}</td>
                <td className="text-slate-500">{formatDateTime(r.received_at)}</td>
                <td className="text-right tabular-nums">
                  <span className={readingTone(r.temperature_status) === "red" ? "font-semibold text-red-700" : ""}>{formatNumber(r.temperature_c, 2, "°C")}</span>
                  {readingTone(r.temperature_status) === "red" && <span className="ml-1 text-xs text-red-700">({r.temperature_status})</span>}
                </td>
                <td className="text-right tabular-nums">
                  <span className={readingTone(r.humidity_status) === "red" ? "font-semibold text-red-700" : ""}>{formatNumber(r.humidity_rh, 1, "%RH")}</span>
                </td>
                <td className="text-right tabular-nums">{r.battery_percentage ?? "—"}</td>
                <td>{r.door_open === null ? "—" : r.door_open ? "Open" : "Closed"}</td>
                <td className="space-x-1">
                  {r.is_late && <Badge tone="amber">late</Badge>}
                  {r.is_out_of_order && <Badge tone="amber">out of order</Badge>}
                  {r.temperature_status === "not_evaluated" && <Badge>not evaluated</Badge>}
                  {r.via_gateway_id && <Badge tone="blue">via gateway</Badge>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination total={data.total} limit={PAGE} offset={offset} onChange={setOffset} />
    </>
  );
}

function EventsList({ deviceId }: { deviceId: number }) {
  const [offset, setOffset] = useState(0);
  const { data, error } = useApi((signal) => api<Page<DeviceEvent>>(`/devices/${deviceId}/events`, { query: { limit: PAGE, offset }, signal }), [deviceId, offset], { refreshMs: 30000 });
  if (error && !data) return <ErrorBanner message={error} />;
  if (!data) return <Loading />;
  if (data.items.length === 0) return <Empty>No device events.</Empty>;
  return (
    <>
      <ul className="divide-y divide-slate-100">
        {data.items.map((ev) => (
          <li key={ev.id} className="flex items-start justify-between gap-3 py-1.5 text-sm">
            <div>
              <div className="font-medium text-slate-800">{ev.message}</div>
              <div className="text-xs text-slate-500">{humanize(ev.event_type)}</div>
            </div>
            <div className="shrink-0 text-right">
              <StatusBadge tone={severityTone(ev.severity)} value={ev.severity} />
              <div className="text-xs text-slate-500">{formatDateTime(ev.occurred_at)}</div>
            </div>
          </li>
        ))}
      </ul>
      <Pagination total={data.total} limit={PAGE} offset={offset} onChange={setOffset} />
    </>
  );
}

function CredentialsCard({ device, onIssued }: { device: Device; onIssued: () => void }) {
  const [confirm, setConfirm] = useState(false);
  const [credential, setCredential] = useState<Credential | null>(null);
  const action = useAction();
  return (
    <Card title="MQTT credentials">
      <p className="text-sm text-slate-600">
        {device.has_active_credentials ? "This device has active credentials." : "No active credentials — the device cannot connect to the broker."} Issuing new
        credentials revokes the previous password immediately.
      </p>
      <button className="btn-secondary mt-2" onClick={() => setConfirm(true)}>
        {device.has_active_credentials ? "Rotate credentials" : "Issue credentials"}
      </button>
      <ReasonDialog
        open={confirm}
        title={device.has_active_credentials ? "Rotate credentials" : "Issue credentials"}
        description="The new password is displayed once. Copy it into the device configuration; it cannot be retrieved later."
        required={false}
        confirmLabel="Issue"
        busy={action.busy}
        error={action.error}
        onCancel={() => setConfirm(false)}
        onConfirm={async (reason) => {
          const c = await action.run(() => api<Credential>(`/devices/${device.id}/credentials`, { method: "POST", body: { reason: reason || "credentials issued" } }));
          if (c) {
            setConfirm(false);
            setCredential(c);
            onIssued();
          }
        }}
      />
      {credential && (
        <Modal open title="Device credentials — shown once" onClose={() => setCredential(null)} wide footer={<button className="btn-primary" onClick={() => setCredential(null)}>I have stored the password</button>}>
          <Notice tone="amber">Store this password securely now. It is not saved in readable form and will not be shown again.</Notice>
          {!credential.broker_provisioned && (
            <Notice tone="red">The broker could not be updated automatically. The device will not be able to connect until the broker account is provisioned.</Notice>
          )}
          <KeyValue
            items={[
              ["Broker", credential.mqtt_host_hint],
              ["Username / client ID", <code key="u">{credential.mqtt_username}</code>],
              ["Password", <code key="p" className="rounded bg-slate-100 px-1 select-all">{credential.mqtt_password}</code>],
              ["Telemetry topic", <code key="t">{credential.telemetry_topic}</code>],
              ["Status/heartbeat topic", <code key="s">{credential.status_topic}</code>],
              ["Issued", formatDateTime(credential.issued_at)],
            ]}
          />
        </Modal>
      )}
    </Card>
  );
}

export function AdminCard({ device, onChanged }: { device: Device; onChanged: () => void }) {
  const navigate = useNavigate();
  const areas = useApi((signal) => api<Area[]>("/areas", { signal }), []);
  const isSensor = device.device_type !== "gateway";
  const gateways = useApi((signal) => api<Device[]>("/devices", { query: { device_type: "gateway" }, signal }), [], { enabled: isSensor });
  const action = useAction();
  const [dialog, setDialog] = useState<null | "assign" | "state" | "delete" | "edit">(null);
  const [areaId, setAreaId] = useState("");
  const [state, setState] = useState<string>(device.admin_state === "active" ? "maintenance" : "active");
  const [edit, setEdit] = useState({ name: device.name, measurement_interval_seconds: String(device.measurement_interval_seconds), heartbeat_timeout_seconds: device.heartbeat_timeout_seconds ? String(device.heartbeat_timeout_seconds) : "", firmware_version: device.firmware_version ?? "", notes: device.notes ?? "", gateway_id: device.gateway_id ? String(device.gateway_id) : "", reason: "" });

  async function post(path: string, body: unknown, method: "POST" | "PATCH" | "DELETE" = "POST") {
    const ok = await action.run(() => api(path, { method, body }).then(() => true));
    if (ok) {
      setDialog(null);
      onChanged();
    }
    return ok;
  }
  return (
    <Card title="Administration">
      <div className="flex flex-wrap gap-2">
        <button className="btn-secondary" onClick={() => { action.setError(null); setDialog("edit"); }}>Edit details</button>
        <button className="btn-secondary" onClick={() => { action.setError(null); setDialog("assign"); }}>{device.area_id ? "Move to another area" : "Assign to area"}</button>
        <button className="btn-secondary" onClick={() => { action.setError(null); setDialog("state"); }}>Change state ({humanize(device.admin_state)})</button>
        <button className="btn-danger" onClick={() => { action.setError(null); setDialog("delete"); }}>Delete</button>
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Maintenance suppresses alerts for this device; readings are still stored. Disabled devices are not monitored. Devices with history can only be disabled, not deleted.
      </p>
      <Modal open={dialog === "assign"} title="Assign to storage area" onClose={() => setDialog(null)}>
        <ErrorBanner message={action.error} />
        <Field label="Area">
          {(id) => (
            <select id={id} className="input" value={areaId} onChange={(e) => setAreaId(e.target.value)}>
              <option value="">— select —</option>
              {areas.data?.filter((a) => a.id !== device.area_id).map((a) => <option key={a.id} value={a.id}>{areaLabel(a)}</option>)}
            </select>
          )}
        </Field>
        <ReasonInline busy={action.busy} disabled={!areaId} label="Assign" onSubmit={(reason) => post(`/devices/${device.id}/assign`, { area_id: Number(areaId), reason })} />
      </Modal>
      <Modal open={dialog === "state"} title="Change administrative state" onClose={() => setDialog(null)}>
        <ErrorBanner message={action.error} />
        <Field label="New state">
          {(id) => (
            <select id={id} className="input" value={state} onChange={(e) => setState(e.target.value)}>
              {["active", "maintenance", "disabled"].filter((s) => s !== device.admin_state).map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
            </select>
          )}
        </Field>
        <ReasonInline busy={action.busy} label="Change state" onSubmit={(reason) => post(`/devices/${device.id}/admin-state`, { state, reason })} />
      </Modal>
      <Modal open={dialog === "delete"} title="Delete device" onClose={() => setDialog(null)}>
        <Notice tone="red">Deletion is only possible for a device registered by mistake (no readings, alerts, excursions or calibration records). Otherwise disable it.</Notice>
        <ErrorBanner message={action.error} />
        <ReasonInline busy={action.busy} danger label="Delete permanently" onSubmit={async (reason) => { if (await post(`/devices/${device.id}`, { reason }, "DELETE")) navigate("/devices"); }} />
      </Modal>
      <Modal open={dialog === "edit"} title="Edit device" onClose={() => setDialog(null)}>
        <ErrorBanner message={action.error} />
        <Field label="Name">{(id) => <input id={id} className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Interval (s)">{(id) => <input id={id} type="number" className="input" value={edit.measurement_interval_seconds} onChange={(e) => setEdit({ ...edit, measurement_interval_seconds: e.target.value })} />}</Field>
          <Field label="Offline after (s)">{(id) => <input id={id} type="number" className="input" value={edit.heartbeat_timeout_seconds} onChange={(e) => setEdit({ ...edit, heartbeat_timeout_seconds: e.target.value })} />}</Field>
        </div>
        {isSensor && (
          <Field label="Connection" hint="A sensor behind a gateway is published by the gateway on the gateway's MQTT account. Moving a sensor behind a gateway revokes the sensor's own MQTT credentials.">
            {(id) => (
              <select id={id} className="input" value={edit.gateway_id} onChange={(e) => setEdit({ ...edit, gateway_id: e.target.value })}>
                <option value="">Direct (own MQTT account)</option>
                {gateways.data?.map((g) => <option key={g.id} value={g.id}>Via gateway {g.device_uid} — {g.name}</option>)}
              </select>
            )}
          </Field>
        )}
        <Field label="Firmware version">{(id) => <input id={id} className="input" value={edit.firmware_version} onChange={(e) => setEdit({ ...edit, firmware_version: e.target.value })} />}</Field>
        <Field label="Notes">{(id) => <textarea id={id} className="input" value={edit.notes} onChange={(e) => setEdit({ ...edit, notes: e.target.value })} />}</Field>
        <ReasonInline
          busy={action.busy}
          label="Save"
          onSubmit={(reason) =>
            post(`/devices/${device.id}`, {
              name: edit.name.trim(), measurement_interval_seconds: Number(edit.measurement_interval_seconds),
              heartbeat_timeout_seconds: edit.heartbeat_timeout_seconds ? Number(edit.heartbeat_timeout_seconds) : null,
              firmware_version: edit.firmware_version.trim() || null, notes: edit.notes.trim() || null, reason,
              ...(isSensor
                ? { gateway_id: edit.gateway_id ? Number(edit.gateway_id) : null, communication_protocol: edit.gateway_id ? "mqtt_via_gateway" : "mqtt" }
                : {}),
            }, "PATCH")
          }
        />
      </Modal>
    </Card>
  );
}

function ReasonInline({ label, onSubmit, busy, disabled, danger }: { label: string; onSubmit: (reason: string) => void; busy: boolean; disabled?: boolean; danger?: boolean }) {
  const [reason, setReason] = useState("");
  return (
    <div className="space-y-2">
      <Field label="Reason" hint="Required. Recorded in the audit trail.">
        {(id) => <textarea id={id} className="input min-h-16" value={reason} onChange={(e) => setReason(e.target.value)} />}
      </Field>
      <div className="flex justify-end">
        <button className={danger ? "btn-danger" : "btn-primary"} disabled={busy || disabled || reason.trim().length < 3} onClick={() => onSubmit(reason.trim())}>
          {busy ? "Working…" : label}
        </button>
      </div>
    </div>
  );
}

export function DeviceDetailPage() {
  const { deviceId } = useParams();
  const id = Number(deviceId);
  const { can } = useAuth();
  const { data: d, error, loading, lastUpdated, reload } = useApi((signal) => api<Device>(`/devices/${id}`, { signal }), [id], { refreshMs: 15000 });
  if (!d) {
    return (
      <div>
        <ErrorBanner message={error} onRetry={reload} />
        {loading && <Loading />}
      </div>
    );
  }
  const s = d.status;
  const isSensor = d.device_type !== "gateway";
  return (
    <div className="space-y-4">
      <PageHeader
        title={`${d.name}`}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <code>{d.device_uid}</code>
            <StatusBadge tone={deviceStatusTone(d.display_status)} value={d.display_status} />
            {d.is_simulated && <SimulatedBadge />}
            {isSensor && <StatusBadge tone={calibrationTone(d.calibration_status)} value={`calibration ${d.calibration_status.replace("_", " ")}`} />}
          </span>
        }
        actions={
          <>
            <LastUpdated at={lastUpdated} error={error} />
            {can("alert.view") && <Link className="btn-secondary" to={`/alerts?device_id=${d.id}`}>Alerts</Link>}
          </>
        }
      />
      {d.warnings.length > 0 && <Notice tone="amber">{d.warnings.join(" · ")}</Notice>}
      {d.admin_state !== "active" && (
        <Notice tone="grey">
          Device is in <strong>{d.admin_state}</strong>
          {d.admin_state_reason ? `: ${d.admin_state_reason}` : ""}.
        </Notice>
      )}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Current state">
          <KeyValue
            items={[
              ["Connectivity (heartbeat)", humanize(s?.connectivity ?? "unknown")],
              ["Last heartbeat / message", s?.last_seen_at ? `${formatDateTime(s.last_seen_at)} (${timeAgo(s.last_seen_at)})` : "Never"],
              ["Last reading (device time)", formatDateTime(s?.last_reading_recorded_at)],
              ["Last sequence", s?.last_sequence ?? "—"],
              ["Temperature", formatNumber(s?.last_temperature_c, 2, "°C")],
              ["Humidity", formatNumber(s?.last_humidity_rh, 1, "%RH")],
              ["Battery", s?.battery_percentage !== null && s?.battery_percentage !== undefined ? `${s.battery_percentage} %` : "—"],
              ["Signal", s?.signal_strength_dbm !== null && s?.signal_strength_dbm !== undefined ? `${s.signal_strength_dbm} dBm` : "—"],
              ["Door", s?.door_open === null || s?.door_open === undefined ? "—" : s.door_open ? `Open since ${formatDateTime(s.door_open_since)}` : "Closed"],
            ]}
          />
        </Card>
        <Card title="Configuration">
          <KeyValue
            items={[
              ["Type", humanize(d.device_type)],
              ["Location", d.location ? `${d.location.site_name} / ${d.location.facility_name} / ${d.location.area_name}` : "Not assigned"],
              ["Manufacturer / model", [d.manufacturer, d.model].filter(Boolean).join(" ") || "—"],
              ["Serial number", d.serial_number ?? "—"],
              ["Firmware", d.firmware_version ?? "—"],
              ["Measurement interval", `${d.measurement_interval_seconds} s`],
              ["Offline after", d.heartbeat_timeout_seconds ? `${d.heartbeat_timeout_seconds} s` : "system default"],
              ["Protocol", d.communication_protocol === "mqtt_via_gateway" ? `MQTT via gateway ${d.gateway_uid ?? ""}` : "MQTT (direct)"],
              ["Installed", d.installation_date ?? "—"],
              ["Registered", formatDateTime(d.created_at)],
            ]}
          />
          {d.notes && <p className="mt-2 text-sm whitespace-pre-wrap text-slate-600">{d.notes}</p>}
        </Card>
      </div>
      {isSensor && (
        <Card title="Readings">
          <DeviceChartPanel deviceId={d.id} />
        </Card>
      )}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {can("device.manage") && <AdminCard device={d} onChanged={reload} />}
        {can("device.credentials") && <CredentialsCard device={d} onIssued={reload} />}
      </div>
      {isSensor && (
        <Card title="Readings — last 30 days (newest first)">
          <ReadingsTable deviceId={d.id} />
        </Card>
      )}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Device events">
          <EventsList deviceId={d.id} />
        </Card>
        {isSensor && can("calibration.view") && (
          <Card title="Calibration records">
            <CalibrationRecords deviceId={d.id} onChanged={reload} />
          </Card>
        )}
      </div>
    </div>
  );
}
