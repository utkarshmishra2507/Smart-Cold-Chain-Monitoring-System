import { useState } from "react";
import { api } from "../api/client";
import type { Series } from "../api/types";
import { useApi } from "../hooks/useApi";
import { fromLocalInput, toLocalInput } from "../lib/format";
import { ReadingsChart } from "./ReadingsChart";
import { ErrorBanner, LastUpdated, Loading, Notice } from "./ui";

export type RangeKey = "1h" | "24h" | "7d" | "custom";
const PRESETS: Record<Exclude<RangeKey, "custom">, number> = { "1h": 3600_000, "24h": 86_400_000, "7d": 7 * 86_400_000 };

export function resolveRange(key: RangeKey, custom: { from: string; to: string }, now = Date.now()): { from: string; to: string } | null {
  if (key !== "custom") return { from: new Date(now - PRESETS[key]).toISOString(), to: new Date(now).toISOString() };
  if (!custom.from || !custom.to) return null;
  const from = fromLocalInput(custom.from);
  const to = fromLocalInput(custom.to);
  return new Date(from) < new Date(to) ? { from, to } : null;
}

export function DeviceChartPanel({ deviceId, initialRange = "24h", window }: { deviceId: number; initialRange?: RangeKey; window?: { from: string; to: string } }) {
  const [range, setRange] = useState<RangeKey>(window ? "custom" : initialRange);
  const [custom, setCustom] = useState(() => ({
    from: toLocalInput(window ? new Date(window.from) : new Date(Date.now() - 86_400_000)),
    to: toLocalInput(window ? new Date(window.to) : new Date()),
  }));
  // Preset windows are recomputed on every refresh so the chart follows "now"; a custom window is fixed.
  const { data, error, loading, lastUpdated } = useApi(
    async (signal) => {
      const resolved = resolveRange(range, custom);
      if (!resolved) throw new Error("Choose a valid time range (start before end).");
      return api<Series>("/readings/series", { query: { device_id: deviceId, from: resolved.from, to: resolved.to, bucket: "auto" }, signal });
    },
    [deviceId, range, custom.from, custom.to],
    { refreshMs: range === "custom" ? undefined : 30000 },
  );

  const hasHumidity = data?.points.some((p) => typeof (p as Record<string, unknown>).humidity_rh === "number") ?? false;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Time range" className="inline-flex overflow-hidden rounded-md border border-slate-300">
          {(["1h", "24h", "7d", "custom"] as const).map((k) => (
            <button
              key={k}
              type="button"
              aria-pressed={range === k}
              onClick={() => setRange(k)}
              className={`px-3 py-1 text-sm ${range === k ? "bg-brand-600 text-white" : "bg-white text-slate-700 hover:bg-slate-50"} border-l border-slate-300 first:border-l-0`}
            >
              {k === "custom" ? "Custom" : k}
            </button>
          ))}
        </div>
        {range === "custom" && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex items-center gap-1">
              From
              <input type="datetime-local" className="input w-auto py-1" value={custom.from} onChange={(e) => setCustom((c) => ({ ...c, from: e.target.value }))} />
            </label>
            <label className="flex items-center gap-1">
              To
              <input type="datetime-local" className="input w-auto py-1" value={custom.to} onChange={(e) => setCustom((c) => ({ ...c, to: e.target.value }))} />
            </label>
          </div>
        )}
        <div className="ml-auto">
          <LastUpdated at={lastUpdated} error={error} />
        </div>
      </div>
      <ErrorBanner message={!data ? error : null} />
      {loading && !data && <Loading label="Loading readings…" />}
      {data && (
        <>
          {data.notes.map((n) => (
            <Notice key={n} tone="blue">
              {n}
            </Notice>
          ))}
          {data.limits.length > 1 && (
            <Notice tone="grey">
              The monitoring profile changed during this period ({data.limits.map((l) => `${(l as Record<string, unknown>).profile_name} v${(l as Record<string, unknown>).version}`).join(" → ")}). Limit lines show the latest version; each reading was evaluated against the version in effect when it was recorded.
            </Notice>
          )}
          <ReadingsChart series={data} metric="temperature" />
          {hasHumidity && <ReadingsChart series={data} metric="humidity" height={200} />}
        </>
      )}
    </div>
  );
}
