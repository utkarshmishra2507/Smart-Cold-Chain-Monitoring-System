import { Link } from "react-router-dom";
import type { AreaTile, DeviceTile } from "../api/types";
import { formatNumber, humanize, timeAgo } from "../lib/format";
import { asTone, toneClasses, type Tone } from "../lib/status";
import { Badge, SimulatedBadge, StatusDot } from "./ui";

const COLOR_LABEL: Record<Tone, string> = {
  green: "Normal",
  amber: "Attention",
  red: "Excursion",
  grey: "Not monitored",
  blue: "Info",
};

export function colorLabel(color: string): string {
  return COLOR_LABEL[asTone(color)];
}

function profileText(profile: AreaTile["profile"]): string {
  const p = profile as Record<string, unknown> | null;
  if (!p) return "No monitoring profile";
  const hum = p.humidity_min_rh !== null && p.humidity_min_rh !== undefined ? ` · ${p.humidity_min_rh}–${p.humidity_max_rh} %RH` : "";
  return `${p.name} v${p.version}: ${p.temp_min_c} to ${p.temp_max_c} °C${hum}`;
}

export function DeviceTileRow({ device, onSelect, selected }: { device: DeviceTile; onSelect?: (d: DeviceTile) => void; selected?: boolean }) {
  const tone = asTone(device.color);
  const s = device.status;
  const content = (
    <>
      <div className="flex min-w-0 items-center gap-2">
        <StatusDot tone={tone} />
        <div className="min-w-0">
          <div className="truncate text-sm font-medium text-slate-800">
            {device.name} <span className="font-normal text-slate-500">({device.device_uid})</span>
          </div>
          <div className="truncate text-xs text-slate-500">
            {device.reasons.length > 0 ? device.reasons.join("; ") : humanize(device.display_status)} · last data {timeAgo(s?.last_reading_received_at)}
          </div>
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-3 text-right">
        {device.is_simulated && <SimulatedBadge />}
        <div>
          <div className={`text-lg font-semibold tabular-nums ${device.temperature_status === "high" || device.temperature_status === "low" ? "text-red-700" : "text-slate-900"}`}>
            {formatNumber(s?.last_temperature_c, 1, "°C")}
          </div>
          {s?.last_humidity_rh !== null && s?.last_humidity_rh !== undefined && (
            <div className="text-xs text-slate-500 tabular-nums">{formatNumber(s.last_humidity_rh, 0, "%RH")}</div>
          )}
        </div>
      </div>
    </>
  );
  const cls = `flex w-full items-center justify-between gap-3 rounded-md px-2 py-1.5 text-left ${selected ? "bg-sky-50 ring-1 ring-sky-300" : "hover:bg-slate-50"}`;
  return onSelect ? (
    <button type="button" className={cls} onClick={() => onSelect(device)} aria-pressed={selected}>
      {content}
    </button>
  ) : (
    <Link to={`/devices/${device.id}`} className={cls}>
      {content}
    </Link>
  );
}

export function AreaTileCard({ area, onSelectDevice, selectedDeviceId }: { area: AreaTile; onSelectDevice?: (d: DeviceTile) => void; selectedDeviceId?: number | null }) {
  const tone = asTone(area.color);
  return (
    <section className={`card border-l-4 ${toneClasses[tone].border}`} aria-label={`${area.name} — ${colorLabel(area.color)}`}>
      <div className="flex items-start justify-between gap-2 border-b border-slate-100 px-3 py-2">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-semibold text-slate-900">{area.name}</h3>
          <p className="truncate text-xs text-slate-500">
            {area.site_code} / {area.facility_code} / {area.code} · {humanize(area.area_type)}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <Badge tone={tone}>
            <StatusDot tone={tone} />
            {colorLabel(area.color)}
          </Badge>
          {area.active_alerts > 0 && (
            <Link to={`/alerts?area_id=${area.id}`} className="text-xs font-medium text-red-700 hover:underline">
              {area.active_alerts} active alert{area.active_alerts === 1 ? "" : "s"}
            </Link>
          )}
        </div>
      </div>
      <div className="px-3 pt-1.5 text-xs text-slate-500">{profileText(area.profile)}</div>
      {area.reasons.length > 0 && <div className={`px-3 pt-1 text-xs ${toneClasses[tone].text}`}>{area.reasons.join(" · ")}</div>}
      <div className="space-y-0.5 p-1.5">
        {area.devices.length === 0 && <div className="px-2 py-2 text-xs text-slate-500">No sensors assigned.</div>}
        {area.devices.map((d) => (
          <DeviceTileRow key={d.id} device={d} onSelect={onSelectDevice} selected={selectedDeviceId === d.id} />
        ))}
      </div>
    </section>
  );
}

export function ColorLegend() {
  return (
    <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600" aria-label="Status colour legend">
      {(["green", "amber", "red", "grey"] as const).map((t) => (
        <span key={t} className="flex items-center gap-1">
          <StatusDot tone={t} /> {COLOR_LABEL[t]}
        </span>
      ))}
    </div>
  );
}
