import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { Assignee, ExcursionDetail } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { DeviceChartPanel } from "../components/DeviceChartPanel";
import { Badge, Card, Empty, ErrorBanner, Field, KeyValue, LastUpdated, Loading, Modal, Notice, PageHeader, ReasonDialog, SimulatedBadge, StatusBadge } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, formatDuration, formatNumber, humanize } from "../lib/format";
import { excursionStatusTone, severityTone } from "../lib/status";
import { locationText } from "./AlertsPage";
import { ConditionBadge } from "./ExcursionsPage";

const STEPS = ["open", "acknowledged", "under_investigation", "resolved", "closed"] as const;
const STEP_LABEL: Record<string, string> = {
  open: "Detected",
  acknowledged: "Acknowledged",
  under_investigation: "Investigation",
  resolved: "Awaiting QA review",
  closed: "Closed",
};
export const DECISIONS: Array<[string, string]> = [
  ["release_no_impact", "Release — no impact on product"],
  ["release_with_justification", "Release — with documented justification"],
  ["quarantine_pending_assessment", "Quarantine pending assessment"],
  ["reject_and_destroy", "Reject and destroy"],
  ["no_product_affected", "No product affected (area empty)"],
  ["other", "Other (explain in justification)"],
];

type Dialog = null | "acknowledge" | "investigation" | "action" | "resolve" | "decision" | "return" | "close" | { completeAction: number; status: "completed" | "cancelled" };

function Stepper({ status }: { status: string }) {
  const current = STEPS.indexOf(status as (typeof STEPS)[number]);
  return (
    <ol className="flex flex-wrap items-center gap-1 text-xs" aria-label="Workflow progress">
      {STEPS.map((s, i) => (
        <li key={s} className="flex items-center gap-1">
          <span
            aria-current={i === current ? "step" : undefined}
            className={`rounded-full px-2.5 py-1 font-medium ${i < current ? "bg-green-100 text-green-800" : i === current ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-500"}`}
          >
            {i < current ? "✓ " : ""}
            {STEP_LABEL[s]}
          </span>
          {i < STEPS.length - 1 && <span className="text-slate-300">→</span>}
        </li>
      ))}
    </ol>
  );
}

export function ExcursionDetailPage() {
  const { excursionId } = useParams();
  const id = Number(excursionId);
  const { user, can } = useAuth();
  const { data: e, error, loading, lastUpdated, reload } = useApi((signal) => api<ExcursionDetail>(`/excursions/${id}`, { signal }), [id], { refreshMs: 20000 });
  const canInvestigate = can("excursion.investigate");
  const assignable = useApi((signal) => api<Assignee[]>("/users/assignable", { signal }), [], { enabled: canInvestigate });
  const [dialog, setDialog] = useState<Dialog>(null);
  const action = useAction();
  const [form, setForm] = useState<Record<string, string>>({});

  function open(d: Dialog, initial: Record<string, string> = {}) {
    action.setError(null);
    setForm(initial);
    setDialog(d);
  }

  async function post(path: string, body: unknown) {
    const result = await action.run(() => api<ExcursionDetail>(path, { method: "POST", body }));
    if (result) {
      setDialog(null);
      await reload();
    }
  }

  if (!e) {
    return (
      <div>
        <ErrorBanner message={error} onRetry={reload} />
        {loading && <Loading />}
      </div>
    );
  }
  const allowed = new Set(e.allowed_actions);
  const profile = e.profile as Record<string, unknown> | null;
  const windowStart = new Date(new Date(e.started_at).getTime() - 3600_000).toISOString();
  const windowEnd = new Date(Math.min(Date.now(), (e.ended_at ? new Date(e.ended_at).getTime() : Date.now()) + 3600_000)).toISOString();
  const openActions = e.corrective_actions.filter((a) => a.status === "open");
  const isQm = user?.role.name === "quality_manager";

  return (
    <div className="space-y-4">
      <PageHeader
        title={`Excursion ${e.code}`}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={excursionStatusTone(e.status)} value={e.status} />
            <ConditionBadge status={e.condition_status} />
            {e.detection_mode === "retrospective" && <Badge tone="amber">Detected retrospectively (late data)</Badge>}
            {e.is_simulated && <SimulatedBadge />}
          </span>
        }
        actions={
          <>
            <LastUpdated at={lastUpdated} error={error} />
            <Link className="btn-secondary" to="/excursions">
              Back to list
            </Link>
          </>
        }
      />
      <Stepper status={e.status} />
      <Notice tone="blue">{e.disclaimer}</Notice>

      <Card title="Actions">
        <div className="flex flex-wrap gap-2">
          {allowed.has("acknowledge") && (
            <button className="btn-primary" onClick={() => open("acknowledge")}>
              Acknowledge
            </button>
          )}
          {allowed.has("record_investigation") && (
            <button className="btn-primary" onClick={() => open("investigation", { root_cause: e.root_cause ?? "", investigation_notes: e.investigation_notes ?? "" })}>
              {e.root_cause ? "Update investigation" : "Record investigation"}
            </button>
          )}
          {allowed.has("add_corrective_action") && (
            <button className="btn-secondary" onClick={() => open("action", { action_type: "immediate" })}>
              Add corrective action
            </button>
          )}
          {allowed.has("resolve") && (
            <button className="btn-primary" onClick={() => open("resolve")}>
              Resolve &amp; send to QA review
            </button>
          )}
          {allowed.has("record_quality_decision") && (
            <button className="btn-primary" onClick={() => open("decision", { decision: e.quality_decision ?? "" , justification: e.quality_justification ?? "" })}>
              {e.quality_decision ? "Change quality decision" : "Record quality decision"}
            </button>
          )}
          {allowed.has("return_to_investigation") && (
            <button className="btn-secondary" onClick={() => open("return")}>
              Return to investigation
            </button>
          )}
          {allowed.has("close") && (
            <button className="btn-danger" onClick={() => open("close")}>
              Close excursion
            </button>
          )}
          {allowed.size === 0 && (
            <p className="text-sm text-slate-600">
              {e.status === "closed"
                ? "This excursion is closed. No further actions are possible."
                : e.status === "resolved" && !isQm
                  ? "Awaiting review by a Quality Manager. Only a Quality Manager can record the product-disposition decision."
                  : e.status === "under_investigation" && e.condition_status === "active"
                    ? "The condition is still ongoing; the excursion can be resolved after the readings return within limits."
                    : "No actions are available to you at this stage."}
            </p>
          )}
        </div>
        {allowed.has("resolve") === false && e.status === "under_investigation" && e.condition_status === "active" && allowed.size > 0 && (
          <p className="mt-2 text-xs text-slate-500">Resolving becomes available once the condition has recovered.</p>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Event">
          <KeyValue
            items={[
              ["Measurement", `${humanize(e.metric)} ${e.direction === "high" ? "above maximum" : "below minimum"}`],
              ["Limit", formatNumber(e.limit_value, 1, e.unit)],
              ["Peak value", formatNumber(e.peak_value, 2, e.unit)],
              ["Location", locationText(e.location)],
              ["Device", <Link key="d" className="text-sky-700 hover:underline" to={`/devices/${e.device_id}`}>{e.device_uid}</Link>],
              ["Started (first out-of-range reading)", formatDateTime(e.started_at)],
              ["Detected", formatDateTime(e.detected_at)],
              ["Ended", e.ended_at ? formatDateTime(e.ended_at) : "Ongoing"],
              ["Duration", formatDuration(e.duration_seconds)],
              ["Readings during excursion", e.reading_count],
              ["Temperature range", e.temperature_min_c !== null ? `${formatNumber(e.temperature_min_c, 2)} – ${formatNumber(e.temperature_max_c, 2)} °C` : "—"],
              ["Humidity range", e.humidity_min_rh !== null ? `${formatNumber(e.humidity_min_rh, 1)} – ${formatNumber(e.humidity_max_rh, 1)} %RH` : "—"],
              ["Profile in effect", profile ? `${profile.name} v${profile.version} (${profile.temp_min_c} to ${profile.temp_max_c} °C, delay ${profile.excursion_delay_seconds}s)` : "—"],
            ]}
          />
        </Card>
        <Card title="Investigation & review">
          <KeyValue
            items={[
              ["Acknowledged", e.acknowledged_at ? `${formatDateTime(e.acknowledged_at)} — ${e.acknowledged_by}` : "—"],
              ["Investigated", e.investigated_at ? `${formatDateTime(e.investigated_at)} — ${e.investigated_by}` : "—"],
              ["Resolved", e.resolved_at ? `${formatDateTime(e.resolved_at)} — ${e.resolved_by}` : "—"],
              ["Quality decision", e.quality_decision ? humanize(e.quality_decision) : "—"],
              ["QA reviewed", e.quality_reviewed_at ? `${formatDateTime(e.quality_reviewed_at)} — ${e.quality_reviewed_by}` : "—"],
              ["Closed", e.closed_at ? `${formatDateTime(e.closed_at)} — ${e.closed_by}` : "—"],
            ]}
          />
          <dl className="mt-3 space-y-2 text-sm">
            {(
              [
                ["Acknowledgement note", e.acknowledgement_note],
                ["Root cause", e.root_cause],
                ["Investigation notes", e.investigation_notes],
                ["Resolution summary", e.resolution_summary],
                ["Quality justification", e.quality_justification],
                ["Closure notes", e.closure_notes],
              ] as Array<[string, string | null]>
            )
              .filter(([, v]) => v)
              .map(([k, v]) => (
                <div key={k}>
                  <dt className="text-xs font-semibold text-slate-500 uppercase">{k}</dt>
                  <dd className="whitespace-pre-wrap text-slate-800">{v}</dd>
                </div>
              ))}
          </dl>
        </Card>
      </div>

      <Card title="Readings around the excursion">
        <DeviceChartPanel deviceId={e.device_id} window={{ from: windowStart, to: windowEnd }} />
      </Card>

      <Card title={`Corrective and preventive actions (${e.corrective_actions.length})`}>
        {e.corrective_actions.length === 0 ? (
          <Empty>No actions recorded.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Description</th>
                  <th>Assigned / due</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {e.corrective_actions.map((a) => (
                  <tr key={a.id}>
                    <td>{humanize(a.action_type)}</td>
                    <td className="whitespace-pre-wrap">
                      {a.description}
                      <div className="text-xs text-slate-500">
                        Added {formatDateTime(a.created_at)} by {a.created_by ?? "—"}
                        {a.completion_notes && ` · ${humanize(a.status)} by ${a.completed_by ?? "—"}: ${a.completion_notes}`}
                      </div>
                    </td>
                    <td>
                      {a.assigned_to ?? "—"}
                      <div className="text-xs text-slate-500">{a.due_date ?? ""}</div>
                    </td>
                    <td>
                      <Badge tone={a.status === "completed" ? "green" : a.status === "cancelled" ? "grey" : "amber"}>{humanize(a.status)}</Badge>
                    </td>
                    <td className="text-right whitespace-nowrap">
                      {a.status === "open" && allowed.has("add_corrective_action") && (
                        <>
                          <button className="text-sm text-sky-700 hover:underline" onClick={() => open({ completeAction: a.id, status: "completed" })}>
                            Complete
                          </button>{" "}
                          <button className="ml-2 text-sm text-slate-600 hover:underline" onClick={() => open({ completeAction: a.id, status: "cancelled" })}>
                            Cancel
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {(allowed.has("resolve") || allowed.has("record_investigation")) && (
          <p className="mt-2 text-xs text-slate-500">
            Resolving requires a recorded root cause and at least one corrective action that is not cancelled
            {openActions.length > 0 ? ` (${openActions.length} still open — they can be completed later)` : ""}.
          </p>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title={`Related alerts (${e.alerts.length})`}>
          {e.alerts.length === 0 && <Empty>None.</Empty>}
          <ul className="divide-y divide-slate-100">
            {e.alerts.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 py-1.5 text-sm">
                <Link to={`/alerts/${a.id}`} className="text-sky-700 hover:underline">
                  {a.code} — {a.title}
                </Link>
                <span className="flex gap-1">
                  <StatusBadge tone={severityTone(a.severity)} value={a.severity} />
                  <Badge>{humanize(a.status)}</Badge>
                </span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Timeline (audit trail)">
          {e.timeline.length === 0 && <Empty>No events.</Empty>}
          <ol className="space-y-2">
            {e.timeline.map((t) => (
              <li key={t.id} className="border-l-2 border-slate-200 pl-3 text-sm">
                <div className="font-medium text-slate-800">{humanize(t.action.replace(/^excursion\./, ""))}</div>
                <div className="text-xs text-slate-500">
                  {formatDateTime(t.occurred_at)} · {t.actor_name}
                </div>
                {t.reason && <div className="text-xs whitespace-pre-wrap text-slate-600">{t.reason}</div>}
              </li>
            ))}
          </ol>
        </Card>
      </div>

      {/* --- dialogs ------------------------------------------------------------------------------- */}
      <ReasonDialog
        open={dialog === "acknowledge"}
        title="Acknowledge excursion"
        label="Note"
        required={false}
        confirmLabel="Acknowledge"
        busy={action.busy}
        error={action.error}
        onCancel={() => setDialog(null)}
        onConfirm={(note) => post(`/excursions/${id}/acknowledge`, { note: note || null })}
      />
      <ReasonDialog
        open={dialog === "resolve"}
        title="Resolve excursion"
        label="Resolution summary"
        description="Summarise the investigation outcome. The excursion then goes to a Quality Manager for the product-disposition decision."
        confirmLabel="Resolve"
        busy={action.busy}
        error={action.error}
        onCancel={() => setDialog(null)}
        onConfirm={(summary) => post(`/excursions/${id}/resolve`, { summary })}
      />
      <ReasonDialog
        open={dialog === "return"}
        title="Return to investigation"
        description="The excursion goes back to the investigation stage. Explain what is missing."
        confirmLabel="Return"
        busy={action.busy}
        error={action.error}
        onCancel={() => setDialog(null)}
        onConfirm={(reason) => post(`/excursions/${id}/return-to-investigation`, { reason })}
      />
      <ReasonDialog
        open={dialog === "close"}
        title="Close excursion"
        label="Closure notes"
        required={false}
        danger
        description="Closing is final. The quality decision recorded is kept in the audit trail."
        confirmLabel="Close excursion"
        busy={action.busy}
        error={action.error}
        onCancel={() => setDialog(null)}
        onConfirm={(notes) => post(`/excursions/${id}/close`, { closure_notes: notes || null })}
      />
      {typeof dialog === "object" && dialog !== null && (
        <ReasonDialog
          open
          title={dialog.status === "completed" ? "Complete corrective action" : "Cancel corrective action"}
          label={dialog.status === "completed" ? "Completion notes" : "Reason for cancelling"}
          confirmLabel={dialog.status === "completed" ? "Mark completed" : "Cancel action"}
          busy={action.busy}
          error={action.error}
          onCancel={() => setDialog(null)}
          onConfirm={(notes) => post(`/excursions/corrective-actions/${dialog.completeAction}`, { status: dialog.status, notes })}
        />
      )}
      <Modal
        open={dialog === "investigation"}
        title="Investigation"
        onClose={() => setDialog(null)}
        wide
        footer={
          <>
            <button className="btn-secondary" onClick={() => setDialog(null)}>
              Cancel
            </button>
            <button
              className="btn-primary"
              disabled={action.busy || (form.root_cause ?? "").trim().length < 3}
              onClick={() => post(`/excursions/${id}/investigation`, { root_cause: form.root_cause.trim(), investigation_notes: form.investigation_notes?.trim() || null })}
            >
              Save investigation
            </button>
          </>
        }
      >
        <ErrorBanner message={action.error} />
        <Field label="Root cause" hint="Required. E.g. door left open during restocking; compressor failure; power outage.">
          {(fid) => <textarea id={fid} className="input min-h-20" value={form.root_cause ?? ""} onChange={(ev) => setForm({ ...form, root_cause: ev.target.value })} />}
        </Field>
        <Field label="Investigation notes">
          {(fid) => <textarea id={fid} className="input min-h-28" value={form.investigation_notes ?? ""} onChange={(ev) => setForm({ ...form, investigation_notes: ev.target.value })} />}
        </Field>
      </Modal>
      <Modal
        open={dialog === "action"}
        title="Add corrective / preventive action"
        onClose={() => setDialog(null)}
        footer={
          <>
            <button className="btn-secondary" onClick={() => setDialog(null)}>
              Cancel
            </button>
            <button
              className="btn-primary"
              disabled={action.busy || (form.description ?? "").trim().length < 3}
              onClick={() =>
                post(`/excursions/${id}/corrective-actions`, {
                  action_type: form.action_type,
                  description: form.description.trim(),
                  assigned_to_id: form.assigned_to_id ? Number(form.assigned_to_id) : null,
                  due_date: form.due_date || null,
                })
              }
            >
              Add action
            </button>
          </>
        }
      >
        <ErrorBanner message={action.error} />
        <Field label="Type">
          {(fid) => (
            <select id={fid} className="input" value={form.action_type ?? "immediate"} onChange={(ev) => setForm({ ...form, action_type: ev.target.value })}>
              <option value="immediate">Immediate</option>
              <option value="corrective">Corrective</option>
              <option value="preventive">Preventive</option>
            </select>
          )}
        </Field>
        <Field label="Description">
          {(fid) => <textarea id={fid} className="input min-h-20" value={form.description ?? ""} onChange={(ev) => setForm({ ...form, description: ev.target.value })} />}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Assign to">
            {(fid) => (
              <select id={fid} className="input" value={form.assigned_to_id ?? ""} onChange={(ev) => setForm({ ...form, assigned_to_id: ev.target.value })}>
                <option value="">— nobody —</option>
                {assignable.data?.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.full_name} ({humanize(u.role)})
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Due date">
            {(fid) => <input id={fid} type="date" className="input" value={form.due_date ?? ""} onChange={(ev) => setForm({ ...form, due_date: ev.target.value })} />}
          </Field>
        </div>
      </Modal>
      <Modal
        open={dialog === "decision"}
        title="Quality decision (product disposition)"
        onClose={() => setDialog(null)}
        wide
        footer={
          <>
            <button className="btn-secondary" onClick={() => setDialog(null)}>
              Cancel
            </button>
            <button
              className="btn-primary"
              disabled={action.busy || !form.decision || (form.justification ?? "").trim().length < 10}
              onClick={() => post(`/excursions/${id}/quality-decision`, { decision: form.decision, justification: form.justification.trim() })}
            >
              Record decision
            </button>
          </>
        }
      >
        <Notice tone="amber">
          This decision is yours as Quality Manager. The system does not assess product stability — base the decision on the product's stability data
          and your procedures. It is recorded with your name in the audit trail.
        </Notice>
        <ErrorBanner message={action.error} />
        <Field label="Decision">
          {(fid) => (
            <select id={fid} className="input" value={form.decision ?? ""} onChange={(ev) => setForm({ ...form, decision: ev.target.value })}>
              <option value="">— select —</option>
              {DECISIONS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Justification" hint="Required, at least 10 characters. Reference stability data, product lists and SOPs.">
          {(fid) => <textarea id={fid} className="input min-h-28" value={form.justification ?? ""} onChange={(ev) => setForm({ ...form, justification: ev.target.value })} />}
        </Field>
      </Modal>
    </div>
  );
}
