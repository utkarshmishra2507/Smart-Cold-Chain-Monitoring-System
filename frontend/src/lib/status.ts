/** Colour language used everywhere: green ok, amber attention, red alarm, grey not monitored. */

export type Tone = "green" | "amber" | "red" | "grey" | "blue";

export const toneClasses: Record<Tone, { badge: string; dot: string; border: string; text: string }> = {
  green: { badge: "bg-green-100 text-green-800 ring-green-600/20", dot: "bg-green-600", border: "border-l-green-600", text: "text-green-700" },
  amber: { badge: "bg-amber-100 text-amber-900 ring-amber-600/30", dot: "bg-amber-500", border: "border-l-amber-500", text: "text-amber-700" },
  red: { badge: "bg-red-100 text-red-800 ring-red-600/30", dot: "bg-red-600", border: "border-l-red-600", text: "text-red-700" },
  grey: { badge: "bg-slate-100 text-slate-700 ring-slate-500/20", dot: "bg-slate-400", border: "border-l-slate-400", text: "text-slate-600" },
  blue: { badge: "bg-sky-100 text-sky-800 ring-sky-600/20", dot: "bg-sky-600", border: "border-l-sky-600", text: "text-sky-700" },
};

export function deviceStatusTone(status: string): Tone {
  switch (status) {
    case "online":
      return "green";
    case "warning":
      return "amber";
    default:
      return "grey"; // offline, maintenance, disabled
  }
}

export function severityTone(severity: string): Tone {
  return severity === "critical" ? "red" : severity === "warning" ? "amber" : "blue";
}

export function excursionStatusTone(status: string): Tone {
  switch (status) {
    case "open":
      return "red";
    case "acknowledged":
    case "under_investigation":
      return "amber";
    case "resolved":
      return "blue";
    default:
      return "grey";
  }
}

export function calibrationTone(status: string): Tone {
  return status === "valid" ? "green" : status === "due_soon" ? "amber" : status === "overdue" ? "red" : "grey";
}

export function readingTone(status: string | null | undefined): Tone {
  return status === "high" || status === "low" ? "red" : status === "normal" ? "green" : "grey";
}

export function asTone(color: string): Tone {
  return (["green", "amber", "red", "grey", "blue"] as const).includes(color as Tone) ? (color as Tone) : "grey";
}
