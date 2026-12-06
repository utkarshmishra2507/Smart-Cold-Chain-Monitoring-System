import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Excursion, Page } from "../api/types";
import { Badge, Card, Empty, ErrorBanner, LastUpdated, Loading, PageHeader, Pagination, SimulatedBadge, StatusBadge } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { formatDateTime, formatDuration, formatNumber, humanize } from "../lib/format";
import { excursionStatusTone } from "../lib/status";
import { locationText } from "./AlertsPage";

const LIMIT = 50;
export const EXCURSION_STATUSES = ["open", "acknowledged", "under_investigation", "resolved", "closed"];

export function ConditionBadge({ status }: { status: string }) {
  return status === "active" ? <Badge tone="red">Ongoing</Badge> : <Badge tone="green">Recovered</Badge>;
}

export function ExcursionsPage() {
  const [params, setParams] = useSearchParams();
  const [offset, setOffset] = useState(0);
  const status = params.get("status") ?? "";
  const condition = params.get("condition") ?? "";
  const metric = params.get("metric") ?? "";
  const list = useApi(
    (signal) => api<Page<Excursion>>("/excursions", { query: { status, condition, metric, limit: LIMIT, offset }, signal }),
    [status, condition, metric, offset],
    { refreshMs: 15000 },
  );
  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setOffset(0);
    setParams(next);
  }
  return (
    <div className="space-y-4">
      <PageHeader
        title="Excursions"
        subtitle="Periods where a reading stayed outside its limits for longer than the profile's persistence delay."
        actions={<LastUpdated at={list.lastUpdated} error={list.error} />}
      />
      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          <select aria-label="Workflow status" className="input w-auto" value={status} onChange={(e) => setFilter("status", e.target.value)}>
            <option value="">Any workflow status</option>
            {EXCURSION_STATUSES.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </select>
          <select aria-label="Condition" className="input w-auto" value={condition} onChange={(e) => setFilter("condition", e.target.value)}>
            <option value="">Ongoing or recovered</option>
            <option value="active">Ongoing</option>
            <option value="recovered">Recovered</option>
          </select>
          <select aria-label="Metric" className="input w-auto" value={metric} onChange={(e) => setFilter("metric", e.target.value)}>
            <option value="">Any metric</option>
            <option value="temperature">Temperature</option>
            <option value="humidity">Humidity</option>
          </select>
        </div>
        <ErrorBanner message={!list.data ? list.error : null} onRetry={list.reload} />
        {!list.data && list.loading && <Loading />}
        {list.data && list.data.items.length === 0 && <Empty>No excursions match these filters.</Empty>}
        {list.data && list.data.items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Excursion</th>
                  <th>Location / device</th>
                  <th>Started</th>
                  <th>Duration</th>
                  <th>Peak / limit</th>
                  <th>Condition</th>
                  <th>Workflow</th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((e) => (
                  <tr key={e.id}>
                    <td>
                      <Link to={`/excursions/${e.id}`} className="font-medium text-sky-700 hover:underline">
                        {e.code}
                      </Link>{" "}
                      {e.is_simulated && <SimulatedBadge />}
                      <div className="text-xs text-slate-500">
                        {humanize(e.metric)} {e.direction}
                        {e.detection_mode === "retrospective" && " · detected retrospectively"}
                      </div>
                    </td>
                    <td>
                      <div>{locationText(e.location)}</div>
                      <div className="text-xs text-slate-500">{e.device_uid}</div>
                    </td>
                    <td>{formatDateTime(e.started_at)}</td>
                    <td>{formatDuration(e.duration_seconds)}</td>
                    <td className="tabular-nums">
                      {formatNumber(e.peak_value, 2)} / {formatNumber(e.limit_value, 1)} {e.unit}
                    </td>
                    <td>
                      <ConditionBadge status={e.condition_status} />
                    </td>
                    <td>
                      <StatusBadge tone={excursionStatusTone(e.status)} value={e.status} />
                      {e.quality_decision && <div className="mt-0.5 text-xs text-slate-500">{humanize(e.quality_decision)}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pagination total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      </Card>
    </div>
  );
}
