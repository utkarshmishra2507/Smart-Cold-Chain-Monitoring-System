import { useState } from "react";
import { api } from "../api/client";
import type { Calibration } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, humanize } from "../lib/format";
import { Badge, Empty, ErrorBanner, Field, Loading, Modal, Notice } from "./ui";

export const CALIBRATION_NOTICE =
  "Calibration is performed on the physical sensor by a qualified provider. This system only records the certificate details, results and due dates — it does not calibrate sensors.";

interface PointRow {
  reference: string;
  measured: string;
  unit: string;
}

interface FormState {
  calibrated_on: string;
  due_on: string;
  provider: string;
  certificate_reference: string;
  result: string;
  accuracy: string;
  notes: string;
  reason: string;
  points: PointRow[];
}

const today = () => new Date().toISOString().slice(0, 10);
function plusYear(date: string): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCFullYear(d.getUTCFullYear() + 1);
  return d.toISOString().slice(0, 10);
}

function emptyForm(): FormState {
  const on = today();
  return { calibrated_on: on, due_on: plusYear(on), provider: "", certificate_reference: "", result: "pass", accuracy: "", notes: "", reason: "", points: [] };
}

function fromRecord(r: Calibration): FormState {
  return {
    calibrated_on: r.calibrated_on,
    due_on: r.due_on,
    provider: r.provider,
    certificate_reference: r.certificate_reference,
    result: r.result,
    accuracy: r.accuracy ?? "",
    notes: r.notes ?? "",
    reason: "",
    points: (r.measurement_results ?? []).map((p) => ({ reference: String(p.reference ?? ""), measured: String(p.measured ?? ""), unit: String(p.unit ?? "°C") })),
  };
}

function CalibrationForm({ deviceId, record, onClose, onSaved }: { deviceId: number; record: Calibration | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState<FormState>(() => (record ? fromRecord(record) : emptyForm()));
  const { busy, error, run } = useAction();
  const set = (patch: Partial<FormState>) => setF((s) => ({ ...s, ...patch }));
  const points = f.points
    .filter((p) => p.reference !== "" && p.measured !== "")
    .map((p) => ({ reference: Number(p.reference), measured: Number(p.measured), unit: p.unit || "°C" }));
  const valid = f.provider.trim() && f.certificate_reference.trim() && f.calibrated_on && f.due_on && (!record || f.reason.trim().length >= 3);

  async function save() {
    const body = {
      calibrated_on: f.calibrated_on,
      due_on: f.due_on,
      provider: f.provider.trim(),
      certificate_reference: f.certificate_reference.trim(),
      result: f.result,
      accuracy: f.accuracy.trim() || null,
      measurement_results: points.length ? points : null,
      notes: f.notes.trim() || null,
    };
    const ok = await run(() =>
      record
        ? api(`/calibration-records/${record.id}`, { method: "PATCH", body: { ...body, reason: f.reason.trim() } })
        : api(`/devices/${deviceId}/calibration-records`, { method: "POST", body }),
    );
    if (ok) onSaved();
  }

  return (
    <Modal
      open
      wide
      title={record ? "Correct calibration record" : "Record calibration certificate"}
      onClose={onClose}
      footer={
        <>
          <button className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn-primary" disabled={busy || !valid} onClick={save}>
            {busy ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      <Notice tone="blue">{CALIBRATION_NOTICE}</Notice>
      <ErrorBanner message={error} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Calibration date">{(id) => <input id={id} type="date" className="input" value={f.calibrated_on} max={today()} onChange={(e) => set({ calibrated_on: e.target.value })} />}</Field>
        <Field label="Next due date">{(id) => <input id={id} type="date" className="input" value={f.due_on} onChange={(e) => set({ due_on: e.target.value })} />}</Field>
        <Field label="Provider / laboratory">{(id) => <input id={id} className="input" value={f.provider} onChange={(e) => set({ provider: e.target.value })} />}</Field>
        <Field label="Certificate reference">{(id) => <input id={id} className="input" value={f.certificate_reference} onChange={(e) => set({ certificate_reference: e.target.value })} />}</Field>
        <Field label="Result">
          {(id) => (
            <select id={id} className="input" value={f.result} onChange={(e) => set({ result: e.target.value })}>
              <option value="pass">Pass</option>
              <option value="adjusted">Adjusted (pass after adjustment)</option>
              <option value="fail">Fail</option>
            </select>
          )}
        </Field>
        <Field label="Stated accuracy">{(id) => <input id={id} className="input" placeholder="e.g. ±0.3 °C" value={f.accuracy} onChange={(e) => set({ accuracy: e.target.value })} />}</Field>
      </div>
      <div>
        <div className="label">Measurement points (from the certificate)</div>
        {f.points.map((p, i) => (
          <div key={i} className="mb-1.5 flex items-center gap-2">
            <input aria-label={`Reference value ${i + 1}`} className="input" placeholder="Reference" inputMode="decimal" value={p.reference} onChange={(e) => set({ points: f.points.map((x, j) => (j === i ? { ...x, reference: e.target.value } : x)) })} />
            <input aria-label={`Measured value ${i + 1}`} className="input" placeholder="Measured" inputMode="decimal" value={p.measured} onChange={(e) => set({ points: f.points.map((x, j) => (j === i ? { ...x, measured: e.target.value } : x)) })} />
            <select aria-label={`Unit ${i + 1}`} className="input w-28" value={p.unit} onChange={(e) => set({ points: f.points.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)) })}>
              <option>°C</option>
              <option>%RH</option>
            </select>
            <button className="text-sm text-slate-500 hover:text-red-700" aria-label={`Remove point ${i + 1}`} onClick={() => set({ points: f.points.filter((_, j) => j !== i) })}>
              ✕
            </button>
          </div>
        ))}
        <button className="text-sm text-sky-700 hover:underline" onClick={() => set({ points: [...f.points, { reference: "", measured: "", unit: "°C" }] })}>
          + Add point
        </button>
      </div>
      <Field label="Notes">{(id) => <textarea id={id} className="input" value={f.notes} onChange={(e) => set({ notes: e.target.value })} />}</Field>
      {record && (
        <Field label="Reason for correction" hint="Required. The previous values are kept in the audit trail.">
          {(id) => <textarea id={id} className="input" value={f.reason} onChange={(e) => set({ reason: e.target.value })} />}
        </Field>
      )}
    </Modal>
  );
}

export function CalibrationRecords({ deviceId, onChanged }: { deviceId: number; onChanged?: () => void }) {
  const { can } = useAuth();
  const { data, error, loading, reload } = useApi((signal) => api<Calibration[]>(`/devices/${deviceId}/calibration-records`, { signal }), [deviceId]);
  const [editing, setEditing] = useState<Calibration | "new" | null>(null);
  const manage = can("calibration.manage");
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-slate-500">{CALIBRATION_NOTICE}</p>
        {manage && (
          <button className="btn-secondary shrink-0" onClick={() => setEditing("new")}>
            Add record
          </button>
        )}
      </div>
      <ErrorBanner message={error} onRetry={reload} />
      {loading && !data && <Loading />}
      {data && data.length === 0 && <Empty>No calibration records.</Empty>}
      {data && data.length > 0 && (
        <div className="overflow-x-auto">
          <table className="table-base">
            <thead>
              <tr>
                <th>Calibrated</th>
                <th>Due</th>
                <th>Provider / certificate</th>
                <th>Result</th>
                <th>Points (reference → measured, error)</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id}>
                  <td>{r.calibrated_on}</td>
                  <td>{r.due_on}</td>
                  <td>
                    {r.provider}
                    <div className="text-xs text-slate-500">
                      {r.certificate_reference}
                      {r.accuracy ? ` · ${r.accuracy}` : ""}
                    </div>
                  </td>
                  <td>
                    <Badge tone={r.result === "fail" ? "red" : "green"}>{humanize(r.result)}</Badge>
                  </td>
                  <td className="text-xs tabular-nums">
                    {(r.measurement_results ?? []).map((p, i) => (
                      <div key={i}>
                        {String(p.reference)} → {String(p.measured)} {String(p.unit)} ({Number(p.error) >= 0 ? "+" : ""}
                        {Number(p.error).toFixed(2)})
                      </div>
                    ))}
                    {r.notes && <div className="text-slate-500">{r.notes}</div>}
                  </td>
                  <td className="text-right">
                    {manage && (
                      <button className="text-sm text-sky-700 hover:underline" onClick={() => setEditing(r)}>
                        Correct
                      </button>
                    )}
                    <div className="text-[11px] text-slate-400" title={`created ${formatDateTime(r.created_at)}`}>
                      {r.updated_at !== r.created_at ? "corrected" : ""}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && (
        <CalibrationForm
          deviceId={deviceId}
          record={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void reload();
            onChanged?.();
          }}
        />
      )}
    </div>
  );
}
