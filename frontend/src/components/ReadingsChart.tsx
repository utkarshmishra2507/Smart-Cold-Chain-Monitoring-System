import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";
import type { Series } from "../api/types";
import { formatDateTime, formatShortDateTime, formatTime } from "../lib/format";

/* Chart roles (see dataviz method): one series per chart (no dual axis), status red reserved
   for limits/excursions, neutral grey only for "no data" (always labelled). */
const SERIES = "#257de0";
const CRITICAL = "#dc3c3d";
const NO_DATA = "#64748b";
const GRID = "#e2e8f0";
const TEXT_SECONDARY = "#64748b";

export type Metric = "temperature" | "humidity";

/** Whether a band (ISO start/end, open end = range end) lies mostly in the right half of the range. */
export function isRightHalf(bandStart: string, bandEnd: string | null, start: number, end: number): boolean {
  const s = Math.max(start, new Date(bandStart).getTime());
  const e = Math.min(end, bandEnd ? new Date(bandEnd).getTime() : end);
  return (s + e) / 2 > (start + end) / 2;
}

/* Labels for shaded bands. Excursion codes sit at the top of their band and "No data" at the
   bottom (a gap never contains the line), so the two never collide when the bands overlap.
   A label wider than a narrow band is anchored to the band edge that keeps it inside the plot. */
function BandLabel({ viewBox, text, color, at, rightHalf }: {
  viewBox?: { x?: number; y?: number; width?: number; height?: number };
  text: string; color: string; at: "top" | "bottom"; rightHalf: boolean;
}) {
  const { x = 0, y = 0, width = 0, height = 0 } = viewBox ?? {};
  const fits = width >= text.length * 5.6 + 8; // ~5.6 px per character at 10 px
  const anchor = fits || !rightHalf ? "start" : "end";
  return (
    <text x={anchor === "start" ? x + 4 : x + width - 4} y={at === "top" ? y + 12 : y + height - 6} textAnchor={anchor} fontSize={10} fill={color}>
      {text}
    </text>
  );
}

interface ChartPoint {
  t: number;
  value: number | null;
  min?: number | null;
  max?: number | null;
  status?: string;
  count?: number;
  late?: boolean;
  /** true when both neighbours are gaps: a line cannot show it, so a marker is drawn */
  isolated?: boolean;
}

const KEYS: Record<Metric, { value: string; min: string; max: string; status: string; unit: string; label: string }> = {
  temperature: { value: "temperature_c", min: "temperature_min_c", max: "temperature_max_c", status: "temperature_status", unit: "°C", label: "Temperature" },
  humidity: { value: "humidity_rh", min: "humidity_min_rh", max: "humidity_max_rh", status: "humidity_status", unit: "%RH", label: "Humidity" },
};

const TICK_STEPS_MS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 360, 720, 1440, 2880, 10080].map((m) => m * 60_000);

/** Evenly spaced time ticks aligned to round local-clock boundaries (e.g. every 10 min, every 6 h). */
export function timeTicks(start: number, end: number, target = 7): number[] {
  const span = end - start;
  if (!(span > 0)) return [];
  const step = TICK_STEPS_MS.find((s) => span / s <= target) ?? TICK_STEPS_MS[TICK_STEPS_MS.length - 1];
  const offset = new Date(start).getTimezoneOffset() * 60_000; // local = utc - offset
  const ticks: number[] = [];
  for (let t = Math.ceil((start - offset) / step) * step + offset; t <= end; t += step) ticks.push(t);
  return ticks;
}

/** Convert API points; gap markers become explicit nulls so the line breaks (connectNulls=false). */
export function toChartPoints(series: Series, metric: Metric): ChartPoint[] {
  const k = KEYS[metric];
  const points: ChartPoint[] = series.points.map((p) => {
    const raw = p as Record<string, unknown>;
    const t = new Date(String(raw.t)).getTime();
    if (raw.gap) return { t, value: null };
    const value = raw[k.value];
    return {
      t,
      value: typeof value === "number" ? value : null,
      min: (raw[k.min] as number | undefined) ?? null,
      max: (raw[k.max] as number | undefined) ?? null,
      status: raw[k.status] as string | undefined,
      count: raw.count as number | undefined,
      late: raw.is_late as boolean | undefined,
    };
  });
  points.forEach((p, i) => {
    p.isolated = p.value !== null && (points[i - 1]?.value ?? null) === null && (points[i + 1]?.value ?? null) === null;
  });
  return points;
}

function IsolatedDot(props: { cx?: number; cy?: number; index?: number; payload?: ChartPoint }) {
  const { cx, cy, payload, index } = props;
  if (!payload?.isolated || cx === undefined || cy === undefined) return <g key={`d-${index}`} />;
  return <circle key={`d-${index}`} cx={cx} cy={cy} r={3} fill={SERIES} stroke="#ffffff" strokeWidth={1.5} />;
}

function ChartTooltip({ active, payload, unit, bucketed }: TooltipContentProps<number, string> & { unit: string; bucketed: boolean }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload as ChartPoint;
  if (p.value === null) return null;
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      <div className="text-base font-semibold text-slate-900">
        {p.value.toFixed(2)} {unit}
      </div>
      {bucketed && p.min !== null && p.max !== null && p.min !== undefined && p.max !== undefined && (
        <div className="text-slate-600">
          range {p.min.toFixed(2)} – {p.max.toFixed(2)} {unit} · {p.count} readings (avg)
        </div>
      )}
      {p.status && p.status !== "normal" && p.status !== "not_evaluated" && <div className="font-medium text-red-700">Out of limits ({p.status})</div>}
      {p.late && <div className="text-amber-700">Received late</div>}
      <div className="mt-0.5 flex items-center gap-1.5 text-slate-500">
        <span className="inline-block h-0.5 w-3" style={{ background: SERIES }} />
        {formatDateTime(new Date(p.t).toISOString())}
      </div>
    </div>
  );
}

export function ReadingsChart({ series, metric, height = 280 }: { series: Series; metric: Metric; height?: number }) {
  const k = KEYS[metric];
  const points = toChartPoints(series, metric);
  const values = points.map((p) => p.value).filter((v): v is number => v !== null);
  const limit = series.limits.at(-1) as Record<string, number | null> | undefined;
  const lo = metric === "temperature" ? limit?.temp_min_c : limit?.humidity_min_rh;
  const hi = metric === "temperature" ? limit?.temp_max_c : limit?.humidity_max_rh;
  const start = new Date(series.start).getTime();
  const end = new Date(series.end).getTime();
  const spanHours = (end - start) / 3_600_000;
  const tickFormat = spanHours > 30 ? formatShortDateTime : formatTime;
  const excursions = series.excursions.filter((e) => e.metric === metric);

  if (values.length === 0) {
    return (
      <div className="flex items-center justify-center rounded-md border border-dashed border-slate-300 text-sm text-slate-500" style={{ height }}>
        No {k.label.toLowerCase()} readings in this period.
      </div>
    );
  }
  const bounds = [...values, ...(lo !== null && lo !== undefined ? [lo] : []), ...(hi !== null && hi !== undefined ? [hi] : [])];
  const pad = Math.max(0.5, (Math.max(...bounds) - Math.min(...bounds)) * 0.12);
  const domain: [number, number] = [Math.floor((Math.min(...bounds) - pad) * 2) / 2, Math.ceil((Math.max(...bounds) + pad) * 2) / 2];

  return (
    <figure aria-label={`${k.label} chart for ${series.device_uid}`}>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={points} margin={{ top: 16, right: 56, bottom: 4, left: 0 }}>
          <CartesianGrid stroke={GRID} strokeWidth={1} vertical={false} />
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={[start, end]}
            ticks={timeTicks(start, end)}
            tickFormatter={tickFormat}
            tick={{ fontSize: 11, fill: TEXT_SECONDARY }}
            stroke={GRID}
            minTickGap={40}
          />
          <YAxis domain={domain} tick={{ fontSize: 11, fill: TEXT_SECONDARY }} stroke={GRID} width={44} unit="" allowDecimals />
          {series.gaps.map((g, i) => (
            <ReferenceArea
              key={`gap-${i}`}
              x1={Math.max(start, new Date(g.start).getTime())}
              x2={Math.min(end, new Date(g.end).getTime())}
              fill={NO_DATA}
              fillOpacity={0.1}
              ifOverflow="hidden"
              label={<BandLabel text="No data" color={TEXT_SECONDARY} at="bottom" rightHalf={isRightHalf(g.start, g.end, start, end)} />}
            />
          ))}
          {excursions.map((e) => (
            <ReferenceArea
              key={e.id}
              x1={Math.max(start, new Date(e.started_at).getTime())}
              x2={Math.min(end, e.ended_at ? new Date(e.ended_at).getTime() : end)}
              fill={CRITICAL}
              fillOpacity={0.1}
              ifOverflow="hidden"
              label={<BandLabel text={e.code} color="#991b1b" at="top" rightHalf={isRightHalf(e.started_at, e.ended_at, start, end)} />}
            />
          ))}
          {hi !== null && hi !== undefined && (
            <ReferenceLine y={hi} stroke={CRITICAL} strokeWidth={1} label={{ value: `max ${hi}`, position: "right", fontSize: 10, fill: "#991b1b" }} />
          )}
          {lo !== null && lo !== undefined && (
            <ReferenceLine y={lo} stroke={CRITICAL} strokeWidth={1} label={{ value: `min ${lo}`, position: "right", fontSize: 10, fill: "#991b1b" }} />
          )}
          <Tooltip
            cursor={{ stroke: TEXT_SECONDARY, strokeWidth: 1 }}
            content={(props) => <ChartTooltip {...(props as TooltipContentProps<number, string>)} unit={k.unit} bucketed={series.bucket_seconds !== null} />}
            isAnimationActive={false}
          />
          <Line
            type="linear"
            dataKey="value"
            stroke={SERIES}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
            dot={(p: { cx?: number; cy?: number; index?: number; payload?: ChartPoint }) => <IsolatedDot {...p} />}
            activeDot={{ r: 4, fill: SERIES, stroke: "#ffffff", strokeWidth: 2 }}
            connectNulls={false}
            isAnimationActive={false}
            name={k.label}
          />
        </LineChart>
      </ResponsiveContainer>
      <figcaption className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-500">
        <span>
          {k.label} ({k.unit}) · {series.bucket_seconds ? `${series.bucket_seconds / 60 >= 1 ? `${series.bucket_seconds / 60} min` : `${series.bucket_seconds} s`} averages` : "raw readings"} ·{" "}
          {series.reading_count} readings
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block h-px w-4" style={{ background: CRITICAL }} /> limits (profile in effect)
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-4" style={{ background: CRITICAL, opacity: 0.15 }} /> excursion
        </span>
        <span className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-4" style={{ background: NO_DATA, opacity: 0.2 }} /> no data (line not interpolated)
        </span>
      </figcaption>
    </figure>
  );
}
