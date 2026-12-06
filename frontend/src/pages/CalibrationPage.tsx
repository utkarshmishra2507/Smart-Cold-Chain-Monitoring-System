import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { CalibrationOverview } from "../api/types";
import { CALIBRATION_NOTICE, CalibrationRecords } from "../components/CalibrationRecords";
import { Card, Empty, ErrorBanner, Loading, Modal, Notice, PageHeader, SimulatedBadge, StatusBadge } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { humanize } from "../lib/format";
import { calibrationTone } from "../lib/status";

export function CalibrationPage() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const { data, error, loading, reload } = useApi((signal) => api<CalibrationOverview[]>("/calibration", { query: { status: status || undefined }, signal }), [status]);
  const [selected, setSelected] = useState<CalibrationOverview | null>(null);
  return (
    <div className="space-y-4">
      <PageHeader
        title="Calibration"
        subtitle="Calibration certificates and due dates for every sensor."
        actions={
          <select aria-label="Calibration status" className="input w-auto" value={status} onChange={(e) => setParams(e.target.value ? { status: e.target.value } : {})}>
            <option value="">All statuses</option>
            {["overdue", "due_soon", "not_calibrated", "valid"].map((s) => (
              <option key={s} value={s}>{humanize(s)}</option>
            ))}
          </select>
        }
      />
      <Notice tone="blue">{CALIBRATION_NOTICE}</Notice>
      <Card>
        <ErrorBanner message={error} onRetry={reload} />
        {loading && !data && <Loading />}
        {data && data.length === 0 && <Empty>No sensors match.</Empty>}
        {data && data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Sensor</th>
                  <th>Area</th>
                  <th>Status</th>
                  <th>Due</th>
                  <th>Last calibration</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.map((c) => (
                  <tr key={c.device_id}>
                    <td>
                      <span className="font-medium">{c.device_uid}</span> {c.is_simulated && <SimulatedBadge />}
                      <div className="text-xs text-slate-500">{c.device_name}</div>
                    </td>
                    <td>{c.area_code ?? "—"}</td>
                    <td>
                      <StatusBadge tone={calibrationTone(c.status)} value={c.status} />
                    </td>
                    <td>
                      {c.latest?.due_on ?? "—"}
                      {c.days_until_due !== null && (
                        <div className={`text-xs ${c.days_until_due < 0 ? "text-red-700" : "text-slate-500"}`}>
                          {c.days_until_due < 0 ? `${-c.days_until_due} days overdue` : `in ${c.days_until_due} days`}
                        </div>
                      )}
                    </td>
                    <td>
                      {c.latest ? (
                        <>
                          {c.latest.calibrated_on} · {humanize(c.latest.result)}
                          <div className="text-xs text-slate-500">{c.latest.provider} · {c.latest.certificate_reference}</div>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="text-right">
                      <button className="text-sm text-sky-700 hover:underline" onClick={() => setSelected(c)}>
                        Records
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {selected && (
        <Modal open wide title={`Calibration records — ${selected.device_uid}`} onClose={() => setSelected(null)}>
          <CalibrationRecords deviceId={selected.device_id} onChanged={reload} />
        </Modal>
      )}
    </div>
  );
}
