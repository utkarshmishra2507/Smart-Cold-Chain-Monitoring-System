import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { DeviceTile, Overview, Site } from "../api/types";
import { AreaTileCard, ColorLegend } from "../components/AreaTiles";
import { DeviceChartPanel } from "../components/DeviceChartPanel";
import { Card, Empty, ErrorBanner, LastUpdated, Loading, PageHeader, SimulatedBadge } from "../components/ui";
import { useApi } from "../hooks/useApi";

export function MonitoringPage() {
  const [params, setParams] = useSearchParams();
  const siteId = params.get("site_id") ?? "";
  const deviceParam = params.get("device");
  const sites = useApi((signal) => api<Site[]>("/sites", { signal }), []);
  const overview = useApi((signal) => api<Overview>("/monitoring/overview", { query: { site_id: siteId || undefined }, signal }), [siteId], { refreshMs: 10000 });
  const allDevices = (overview.data?.areas ?? []).flatMap((a) => a.devices);
  // The selected sensor lives in the URL (?device=) so the view can be bookmarked and shared.
  const selectedId = deviceParam ? Number(deviceParam) : allDevices[0]?.id;
  const selected = allDevices.find((d) => d.id === selectedId) ?? null;

  function select(d: DeviceTile) {
    const next = new URLSearchParams(params);
    next.set("device", String(d.id));
    setParams(next, { replace: true });
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Live monitoring"
        subtitle="Select a sensor to see its readings. Gaps in data are shown as gaps — they are never interpolated."
        actions={
          <>
            <select
              aria-label="Site"
              className="input w-auto py-1"
              value={siteId}
              onChange={(e) => {
                const next = new URLSearchParams();
                if (e.target.value) next.set("site_id", e.target.value);
                setParams(next);
              }}
            >
              <option value="">All sites</option>
              {sites.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </select>
            <LastUpdated at={overview.lastUpdated} error={overview.error} />
          </>
        }
      />
      <ErrorBanner message={!overview.data ? overview.error : null} onRetry={overview.reload} />
      {!overview.data && overview.loading && <Loading />}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(320px,420px)_1fr]">
        <div className="space-y-3">
          <ColorLegend />
          {overview.data && overview.data.areas.length === 0 && (
            <Card>
              <Empty>No areas for this selection.</Empty>
            </Card>
          )}
          {overview.data?.areas.map((a) => (
            <AreaTileCard key={a.id} area={a} onSelectDevice={select} selectedDeviceId={selected?.id} />
          ))}
        </div>
        <div className="min-w-0">
          {selected ? (
            <Card
              title={
                <span className="flex items-center gap-2">
                  {selected.name} <span className="font-normal text-slate-500">({selected.device_uid})</span>
                  {selected.is_simulated && <SimulatedBadge />}
                </span>
              }
              actions={
                <Link to={`/devices/${selected.id}`} className="text-xs text-sky-700 hover:underline">
                  Device details →
                </Link>
              }
            >
              {selected.active_excursion && (
                <div className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
                  Active excursion{" "}
                  <Link className="font-semibold underline" to={`/excursions/${selected.active_excursion.id}`}>
                    {selected.active_excursion.code}
                  </Link>{" "}
                  — {selected.active_excursion.metric} {selected.active_excursion.direction}
                </div>
              )}
              <DeviceChartPanel key={selected.id} deviceId={selected.id} initialRange="1h" />
            </Card>
          ) : (
            overview.data && (
              <Card>
                <Empty>Select a sensor to display its chart.</Empty>
              </Card>
            )
          )}
        </div>
      </div>
    </div>
  );
}
