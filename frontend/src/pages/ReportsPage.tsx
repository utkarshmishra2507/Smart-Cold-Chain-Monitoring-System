import { useState } from "react";
import { api, download } from "../api/client";
import type { Area, Device, ReportPreview, Site } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Card, Empty, ErrorBanner, Field, Notice, PageHeader } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, fromLocalInput, localZone, toLocalInput } from "../lib/format";
import { areaLabel } from "./DevicesPage";

const TYPES: Array<{ type: string; title: string; needs: "device_or_area" | "optional_scope" | "audit"; permission?: string }> = [
  { type: "temperature", title: "Temperature history", needs: "device_or_area" },
  { type: "humidity", title: "Humidity history", needs: "device_or_area" },
  { type: "excursions", title: "Excursions", needs: "optional_scope" },
  { type: "device-status", title: "Device status", needs: "optional_scope" },
  { type: "audit", title: "Audit trail", needs: "audit", permission: "audit.view" },
];

function cell(value: unknown, kind: string): string {
  if (value === null || value === undefined || value === "") return "—";
  if (kind === "datetime" && typeof value === "string") return value.replace("T", " ").slice(0, 19);
  if (kind === "bool") return value ? "yes" : "no";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function ReportsPage() {
  const { can } = useAuth();
  const types = TYPES.filter((t) => !t.permission || can(t.permission));
  const [type, setType] = useState(types[0].type);
  const spec = TYPES.find((t) => t.type === type)!;
  const [deviceId, setDeviceId] = useState("");
  const [areaId, setAreaId] = useState("");
  const [siteId, setSiteId] = useState("");
  const [from, setFrom] = useState(toLocalInput(new Date(Date.now() - 86_400_000)));
  const [to, setTo] = useState(toLocalInput(new Date()));
  const [tz, setTz] = useState(localZone());
  const [audit, setAudit] = useState({ entity_type: "", action: "", actor: "" });
  const [preview, setPreview] = useState<ReportPreview | null>(null);
  const [downloaded, setDownloaded] = useState<string | null>(null);
  const action = useAction();
  const devices = useApi((signal) => api<Device[]>("/devices", { query: { include_disabled: true }, signal }), []);
  const areas = useApi((signal) => api<Area[]>("/areas", { signal }), []);
  const sites = useApi((signal) => api<Site[]>("/sites", { signal }), []);

  const query = () => ({
    from: fromLocalInput(from),
    to: fromLocalInput(to),
    tz,
    device_id: spec.needs !== "audit" ? deviceId || undefined : undefined,
    area_id: spec.needs !== "audit" ? areaId || undefined : undefined,
    site_id: spec.needs === "optional_scope" ? siteId || undefined : undefined,
    ...(spec.needs === "audit" ? audit : {}),
  });
  const scopeMissing = spec.needs === "device_or_area" && !deviceId && !areaId;

  async function runPreview() {
    setDownloaded(null);
    const result = await action.run(() => api<ReportPreview>(`/reports/${type}`, { query: { ...query(), format: "json" } }));
    if (result) setPreview(result);
  }
  async function runDownload(format: "csv" | "pdf") {
    const name = await action.run(() => download(`/reports/${type}`, { ...query(), format }));
    if (name) setDownloaded(name);
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Reports" subtitle="Generate a report, preview it, and download it as CSV or PDF. Every generated report is recorded in the audit trail." />
      <Card>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <Field label="Report">
            {(id) => (
              <select id={id} className="input" value={type} onChange={(e) => { setType(e.target.value); setPreview(null); }}>
                {types.map((t) => <option key={t.type} value={t.type}>{t.title}</option>)}
              </select>
            )}
          </Field>
          <Field label={`From (${tz})`}>{(id) => <input id={id} type="datetime-local" className="input" value={from} onChange={(e) => setFrom(e.target.value)} />}</Field>
          <Field label={`To (${tz})`}>{(id) => <input id={id} type="datetime-local" className="input" value={to} onChange={(e) => setTo(e.target.value)} />}</Field>
          {spec.needs !== "audit" && (
            <>
              <Field label="Device" hint={spec.needs === "device_or_area" ? "Select a device or an area." : "Optional."}>
                {(id) => (
                  <select id={id} className="input" value={deviceId} onChange={(e) => setDeviceId(e.target.value)}>
                    <option value="">—</option>
                    {devices.data?.filter((d) => d.device_type !== "gateway").map((d) => <option key={d.id} value={d.id}>{d.device_uid} — {d.name}{d.is_simulated ? " (simulated)" : ""}</option>)}
                  </select>
                )}
              </Field>
              <Field label="Area">
                {(id) => (
                  <select id={id} className="input" value={areaId} onChange={(e) => setAreaId(e.target.value)}>
                    <option value="">—</option>
                    {areas.data?.map((a) => <option key={a.id} value={a.id}>{areaLabel(a)}</option>)}
                  </select>
                )}
              </Field>
            </>
          )}
          {spec.needs === "optional_scope" && (
            <Field label="Site">
              {(id) => (
                <select id={id} className="input" value={siteId} onChange={(e) => setSiteId(e.target.value)}>
                  <option value="">—</option>
                  {sites.data?.map((s) => <option key={s.id} value={s.id}>{s.code} — {s.name}</option>)}
                </select>
              )}
            </Field>
          )}
          {spec.needs === "audit" && (
            <>
              <Field label="Entity type">{(id) => <input id={id} className="input" placeholder="e.g. excursion" value={audit.entity_type} onChange={(e) => setAudit({ ...audit, entity_type: e.target.value })} />}</Field>
              <Field label="Action">{(id) => <input id={id} className="input" placeholder="e.g. excursion.closed" value={audit.action} onChange={(e) => setAudit({ ...audit, action: e.target.value })} />}</Field>
              <Field label="Actor">{(id) => <input id={id} className="input" placeholder="user name" value={audit.actor} onChange={(e) => setAudit({ ...audit, actor: e.target.value })} />}</Field>
            </>
          )}
          <Field label="Time zone for timestamps">{(id) => <input id={id} className="input" value={tz} onChange={(e) => setTz(e.target.value)} />}</Field>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button className="btn-primary" disabled={action.busy || scopeMissing} onClick={runPreview}>Preview</button>
          <button className="btn-secondary" disabled={action.busy || scopeMissing} onClick={() => runDownload("csv")}>Download CSV</button>
          <button className="btn-secondary" disabled={action.busy || scopeMissing} onClick={() => runDownload("pdf")}>Download PDF</button>
          {action.busy && <span className="text-sm text-slate-500">Generating…</span>}
          {downloaded && <span className="text-sm text-green-700">Downloaded {downloaded}</span>}
        </div>
        <div className="mt-3">
          <ErrorBanner message={action.error} />
        </div>
      </Card>
      {preview && (
        <Card title={`${preview.title} — preview`}>
          {preview.contains_simulated && <Notice tone="amber">CONTAINS SIMULATED DATA — not evidence of real storage conditions.</Notice>}
          <p className="mt-2 text-xs text-slate-500">
            Generated {formatDateTime(preview.generated_at)} by {preview.generated_by} · timestamps in {preview.timezone}
          </p>
          {preview.summary.length > 0 && (
            <dl className="mt-3 grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
              {preview.summary.map((s) => (
                <div key={s.label} className="rounded-md bg-slate-50 px-3 py-2">
                  <dt className="text-xs text-slate-500">{s.label}</dt>
                  <dd className="font-semibold text-slate-900">{s.value}</dd>
                </div>
              ))}
            </dl>
          )}
          {preview.notes.map((n) => <p key={n} className="mt-2 text-xs text-slate-600">{n}</p>)}
          {preview.rows.length === 0 ? (
            <Empty>No rows for these filters.</Empty>
          ) : (
            <div className="mt-3 max-h-[480px] overflow-auto">
              <table className="table-base">
                <thead className="sticky top-0 bg-white">
                  <tr>{preview.columns.map((c) => <th key={c.key}>{c.header}</th>)}</tr>
                </thead>
                <tbody>
                  {preview.rows.map((r, i) => (
                    <tr key={i}>{preview.columns.map((c) => <td key={c.key} className={c.kind === "number" ? "text-right tabular-nums" : ""}>{cell(r[c.key], c.kind)}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {preview.truncated && <p className="mt-2 text-xs text-slate-500">Showing the first {preview.rows.length} of {preview.total_rows} rows. Download the CSV for all rows.</p>}
        </Card>
      )}
    </div>
  );
}
