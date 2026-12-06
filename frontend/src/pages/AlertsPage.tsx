import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Alert, AlertCounts, Assignee, Page } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Badge, Card, Empty, ErrorBanner, Field, KeyValue, LastUpdated, Loading, Modal, PageHeader, Pagination, SimulatedBadge, StatCard, StatusBadge } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, formatNumber, humanize, timeAgo } from "../lib/format";
import { severityTone, type Tone } from "../lib/status";

const CATEGORIES = [
  "temperature_high", "temperature_low", "humidity_high", "humidity_low", "sensor_offline", "gateway_offline",
  "low_battery", "door_open", "calibration_due", "calibration_overdue", "missing_readings",
];
const LIMIT = 50;

function alertStatusTone(a: Alert): Tone {
  if (a.status === "resolved") return "grey";
  if (a.status === "acknowledged") return "amber";
  return "red";
}

export function locationText(l: Alert["location"]): string {
  if (!l.area_code) return "—";
  return `${l.site_code ?? ""} / ${l.area_code}${l.area_name ? ` (${l.area_name})` : ""}`;
}

function AlertDetail({ alertId, onClose, onChanged }: { alertId: number; onClose: () => void; onChanged: () => void }) {
  const { can } = useAuth();
  const { data: alert, error, reload } = useApi((signal) => api<Alert>(`/alerts/${alertId}`, { signal }), [alertId]);
  const assignable = useApi((signal) => api<Assignee[]>("/users/assignable", { signal }), [], { enabled: can("alert.acknowledge") });
  const [note, setNote] = useState("");
  const [assignee, setAssignee] = useState<string>("");
  const action = useAction();

  async function perform(path: string, body: unknown) {
    const ok = await action.run(() => api<Alert>(`/alerts/${alertId}/${path}`, { method: "POST", body }));
    if (ok) {
      setNote("");
      await reload();
      onChanged();
    }
  }

  const isExcursionAlert = Boolean(alert?.excursion_id);
  return (
    <Modal open title={alert ? `${alert.code} — ${alert.title}` : "Alert"} onClose={onClose} wide>
      <ErrorBanner message={error} />
      {!alert && !error && <Loading />}
      {alert && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={severityTone(alert.severity)} value={alert.severity} />
            <StatusBadge tone={alertStatusTone(alert)} value={alert.status} />
            <Badge tone={alert.is_active ? "red" : "green"}>{alert.is_active ? "Condition active" : "Condition cleared"}</Badge>
            {alert.is_simulated && <SimulatedBadge />}
            {alert.escalation_level > 0 && <Badge tone="red">Escalated (level {alert.escalation_level})</Badge>}
          </div>
          <p className="text-sm text-slate-700">{alert.description}</p>
          <KeyValue
            items={[
              ["Category", humanize(alert.category)],
              ["Location", locationText(alert.location)],
              ["Device", alert.device_id ? <Link className="text-sky-700 hover:underline" to={`/devices/${alert.device_id}`}>{alert.device_uid}</Link> : "—"],
              ["Measured / limit", alert.measured_value !== null ? `${formatNumber(alert.measured_value, 2, alert.unit ?? "")} / ${formatNumber(alert.threshold_value, 2, alert.unit ?? "")}` : "—"],
              ["Detected", formatDateTime(alert.detected_at)],
              ["Last occurred", `${formatDateTime(alert.last_occurred_at)} (${alert.occurrence_count}×)`],
              ["Cleared", formatDateTime(alert.cleared_at)],
              ["Excursion", alert.excursion_id ? <Link className="text-sky-700 hover:underline" to={`/excursions/${alert.excursion_id}`}>{alert.excursion_code}</Link> : "—"],
              ["Acknowledged", alert.acknowledged_at ? `${formatDateTime(alert.acknowledged_at)} by ${alert.acknowledged_by ?? "—"}` : "—"],
              ["Assigned to", alert.assigned_to ?? "—"],
              ["Resolved", alert.resolved_at ? `${formatDateTime(alert.resolved_at)} by ${alert.resolved_by ?? "—"}` : "—"],
            ]}
          />
          {alert.acknowledgement_note && <p className="text-sm text-slate-600"><strong>Acknowledgement note:</strong> {alert.acknowledgement_note}</p>}
          {alert.resolution_notes && <p className="text-sm text-slate-600"><strong>Resolution notes:</strong> {alert.resolution_notes}</p>}

          {alert.status !== "resolved" && (can("alert.acknowledge") || can("alert.resolve")) && (
            <div className="space-y-3 border-t border-slate-100 pt-3">
              <ErrorBanner message={action.error} />
              <Field label={alert.status === "open" ? "Note (optional for acknowledgement, required to resolve)" : "Resolution notes"}>
                {(id) => <textarea id={id} className="input min-h-16" value={note} onChange={(e) => setNote(e.target.value)} />}
              </Field>
              <div className="flex flex-wrap items-center gap-2">
                {alert.status === "open" && can("alert.acknowledge") && (
                  <button className="btn-primary" disabled={action.busy} onClick={() => perform("acknowledge", { note: note.trim() || null })}>
                    Acknowledge
                  </button>
                )}
                {can("alert.resolve") && !isExcursionAlert && (
                  <button
                    className="btn-secondary"
                    disabled={action.busy || note.trim().length < 3 || alert.is_active}
                    title={alert.is_active ? "The condition is still active; it can be resolved once it has cleared" : undefined}
                    onClick={() => perform("resolve", { notes: note.trim() })}
                  >
                    Resolve
                  </button>
                )}
              </div>
              {isExcursionAlert && (
                <p className="text-xs text-slate-500">
                  This alert belongs to excursion {alert.excursion_code}; it is resolved through the excursion investigation workflow.
                </p>
              )}
              {alert.is_active && !isExcursionAlert && <p className="text-xs text-slate-500">The alert can be resolved once its condition has cleared.</p>}
              {can("alert.acknowledge") && (
                <div className="flex flex-wrap items-end gap-2">
                  <Field label="Assign to">
                    {(id) => (
                      <select id={id} className="input w-64" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
                        <option value="">— choose a user —</option>
                        <option value="none">Unassign</option>
                        {assignable.data?.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.full_name} ({u.username}, {humanize(u.role)})
                          </option>
                        ))}
                      </select>
                    )}
                  </Field>
                  <button
                    className="btn-secondary"
                    disabled={action.busy || !assignee}
                    onClick={() => perform("assign", { user_id: assignee === "none" ? null : Number(assignee) })}
                  >
                    Save assignment
                  </button>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

export function AlertsPage() {
  const { alertId } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [offset, setOffset] = useState(0);
  const filters = {
    status: params.get("status") ?? "",
    severity: params.get("severity") ?? "",
    category: params.get("category") ?? "",
    active_only: params.get("active_only") === "true",
    area_id: params.get("area_id") ?? "",
    device_id: params.get("device_id") ?? "",
  };
  const key = params.toString();
  const counts = useApi((signal) => api<AlertCounts>("/alerts/counts", { signal }), [], { refreshMs: 15000 });
  const list = useApi(
    (signal) =>
      api<Page<Alert>>("/alerts", {
        query: { ...filters, active_only: filters.active_only || undefined, limit: LIMIT, offset },
        signal,
      }),
    [key, offset],
    { refreshMs: 15000 },
  );

  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setOffset(0);
    setParams(next);
  }

  const c = counts.data;
  return (
    <div className="space-y-4">
      <PageHeader title="Alerts" subtitle="Alerts raised by the rules engine and the connectivity monitor." actions={<LastUpdated at={list.lastUpdated} error={list.error} />} />
      {c && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <StatCard label="Unacknowledged" value={c.open} tone={c.open ? "red" : "green"} onClick={() => setFilter("status", "open")} />
          <StatCard label="Acknowledged" value={c.acknowledged} tone={c.acknowledged ? "amber" : "green"} onClick={() => setFilter("status", "acknowledged")} />
          <StatCard label="Active critical" value={c.active_critical} tone={c.active_critical ? "red" : "green"} onClick={() => setFilter("severity", "critical")} />
          <StatCard label="Active warning" value={c.active_warning} tone={c.active_warning ? "amber" : "green"} onClick={() => setFilter("severity", "warning")} />
        </div>
      )}
      <Card>
        <div className="mb-3 flex flex-wrap items-end gap-2">
          <select aria-label="Status" className="input w-auto" value={filters.status} onChange={(e) => setFilter("status", e.target.value)}>
            <option value="">Any status</option>
            <option value="open">Open</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="resolved">Resolved</option>
          </select>
          <select aria-label="Severity" className="input w-auto" value={filters.severity} onChange={(e) => setFilter("severity", e.target.value)}>
            <option value="">Any severity</option>
            <option value="critical">Critical</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>
          <select aria-label="Category" className="input w-auto" value={filters.category} onChange={(e) => setFilter("category", e.target.value)}>
            <option value="">Any category</option>
            {CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {humanize(cat)}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-1.5 text-sm text-slate-700">
            <input type="checkbox" checked={filters.active_only} onChange={(e) => setFilter("active_only", e.target.checked ? "true" : "")} />
            Condition still active
          </label>
          {(filters.area_id || filters.device_id) && (
            <button className="text-sm text-sky-700 hover:underline" onClick={() => setParams(new URLSearchParams())}>
              Clear area/device filter
            </button>
          )}
        </div>
        <ErrorBanner message={!list.data ? list.error : null} onRetry={list.reload} />
        {!list.data && list.loading && <Loading />}
        {list.data && list.data.items.length === 0 && <Empty>No alerts match these filters.</Empty>}
        {list.data && list.data.items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Alert</th>
                  <th>Location / device</th>
                  <th>Detected</th>
                  <th>Status</th>
                  <th>Assigned</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((a) => (
                  <tr key={a.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/alerts/${a.id}?${key}`)}>
                    <td>
                      <StatusBadge tone={severityTone(a.severity)} value={a.severity} />
                    </td>
                    <td>
                      <div className="font-medium text-slate-900">
                        {a.title} {a.is_simulated && <SimulatedBadge />}
                      </div>
                      <div className="text-xs text-slate-500">
                        {a.code} · {humanize(a.category)}
                        {a.occurrence_count > 1 && ` · ${a.occurrence_count}×`}
                        {a.is_active ? " · condition active" : ""}
                      </div>
                    </td>
                    <td>
                      <div>{locationText(a.location)}</div>
                      <div className="text-xs text-slate-500">{a.device_uid ?? ""}</div>
                    </td>
                    <td title={formatDateTime(a.detected_at)}>{timeAgo(a.detected_at)}</td>
                    <td>
                      <StatusBadge tone={alertStatusTone(a)} value={a.status} />
                    </td>
                    <td>{a.assigned_to ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pagination total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      </Card>
      {alertId && (
        <AlertDetail
          alertId={Number(alertId)}
          onClose={() => navigate(`/alerts${key ? `?${key}` : ""}`)}
          onChanged={() => {
            void list.reload();
            void counts.reload();
          }}
        />
      )}
    </div>
  );
}
