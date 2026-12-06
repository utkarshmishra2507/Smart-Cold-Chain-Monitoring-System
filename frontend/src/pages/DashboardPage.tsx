import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { Overview, Summary } from "../api/types";
import { AreaTileCard, ColorLegend, DeviceTileRow } from "../components/AreaTiles";
import { Card, Empty, ErrorBanner, LastUpdated, Loading, PageHeader, StatCard } from "../components/ui";
import { useApi } from "../hooks/useApi";

const SEVERITY_ORDER = { red: 0, amber: 1, grey: 2, green: 3 } as Record<string, number>;

export function DashboardPage() {
  const navigate = useNavigate();
  const summary = useApi((signal) => api<Summary>("/monitoring/summary", { signal }), [], { refreshMs: 10000 });
  const overview = useApi((signal) => api<Overview>("/monitoring/overview", { signal }), [], { refreshMs: 10000 });
  const s = summary.data;
  const areas = [...(overview.data?.areas ?? [])].sort((a, b) => (SEVERITY_ORDER[a.color] ?? 9) - (SEVERITY_ORDER[b.color] ?? 9) || a.name.localeCompare(b.name));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Dashboard"
        subtitle="Current condition of every monitored storage area. Refreshes every 10 seconds."
        actions={<LastUpdated at={overview.lastUpdated} error={overview.error ?? summary.error} />}
      />
      <ErrorBanner message={!s ? summary.error : null} onRetry={summary.reload} />
      {!s && summary.loading && <Loading />}
      {s && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 xl:grid-cols-6">
          <StatCard label="Areas in excursion" value={s.areas.red} tone={s.areas.red ? "red" : "green"} hint={`of ${s.areas.total} areas`} onClick={() => navigate("/monitoring")} />
          <StatCard label="Areas needing attention" value={s.areas.amber} tone={s.areas.amber ? "amber" : "green"} hint={`${s.areas.grey} not monitored`} onClick={() => navigate("/monitoring")} />
          <StatCard label="Critical alerts" value={s.alerts.active_critical} tone={s.alerts.active_critical ? "red" : "green"} hint={`${s.alerts.unacknowledged} unacknowledged`} onClick={() => navigate("/alerts?status=open")} />
          <StatCard label="Warning alerts" value={s.alerts.active_warning} tone={s.alerts.active_warning ? "amber" : "green"} hint="active" onClick={() => navigate("/alerts")} />
          <StatCard
            label="Open excursions"
            value={s.excursions.open_investigations}
            tone={s.excursions.active ? "red" : s.excursions.open_investigations ? "amber" : "green"}
            hint={`${s.excursions.active} ongoing · ${s.excursions.awaiting_quality_review} awaiting QA`}
            onClick={() => navigate("/excursions")}
          />
          <StatCard
            label="Sensors offline"
            value={s.devices.offline ?? 0}
            tone={(s.devices.offline ?? 0) > 0 ? "amber" : "green"}
            hint={`${s.devices.online ?? 0} online · ${s.devices.total ?? 0} total`}
            onClick={() => navigate("/devices")}
          />
        </div>
      )}
      {s && (s.calibration.overdue > 0 || s.calibration.not_calibrated > 0) && (
        <div className="text-sm text-slate-600">
          Calibration: <strong className={s.calibration.overdue > 0 ? "text-red-700" : ""}>{s.calibration.overdue} overdue</strong>, {s.calibration.due_soon} due soon,{" "}
          {s.calibration.not_calibrated} without a record.{" "}
          <button className="text-sky-700 hover:underline" onClick={() => navigate("/calibration")}>
            Review calibration
          </button>
        </div>
      )}
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-800">Storage areas</h2>
        <ColorLegend />
      </div>
      <ErrorBanner message={!overview.data ? overview.error : null} onRetry={overview.reload} />
      {!overview.data && overview.loading && <Loading />}
      {overview.data && areas.length === 0 && (
        <Card>
          <Empty>No storage areas configured yet. An administrator can create sites, facilities and areas under “Sites &amp; areas”.</Empty>
        </Card>
      )}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        {areas.map((a) => (
          <AreaTileCard key={a.id} area={a} />
        ))}
      </div>
      {(overview.data?.unassigned_devices.length ?? 0) > 0 && (
        <Card title="Sensors not assigned to an area (not monitored)">
          {overview.data!.unassigned_devices.map((d) => (
            <DeviceTileRow key={d.id} device={d} />
          ))}
        </Card>
      )}
    </div>
  );
}
