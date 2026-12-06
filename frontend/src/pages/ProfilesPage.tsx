import { useState } from "react";
import { api } from "../api/client";
import type { Profile, ProfileVersion } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { FormModal, nullable, numberOrNull, type FieldSpec, type FormValues } from "../components/FormModal";
import { Badge, Card, Empty, ErrorBanner, Loading, Modal, Notice, PageHeader } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { formatDateTime, fromLocalInput } from "../lib/format";

const LIMIT_FIELDS: FieldSpec[] = [
  { name: "temp_min_c", label: "Minimum temperature (°C)", type: "number", step: "0.1", required: true },
  { name: "temp_max_c", label: "Maximum temperature (°C)", type: "number", step: "0.1", required: true },
  { name: "humidity_min_rh", label: "Minimum humidity (%RH)", type: "number", step: "0.1", hint: "Leave both humidity limits blank to not monitor humidity." },
  { name: "humidity_max_rh", label: "Maximum humidity (%RH)", type: "number", step: "0.1" },
  { name: "excursion_delay_seconds", label: "Excursion delay (s)", type: "number", required: true, hint: "How long a value must stay out of range before an excursion starts." },
  { name: "recovery_delay_seconds", label: "Recovery delay (s)", type: "number", required: true, hint: "How long values must stay back in range before recovery." },
  { name: "temp_hysteresis_c", label: "Temperature hysteresis (°C)", type: "number", step: "0.1", required: true, hint: "Recovery requires the value to be this far inside the limit." },
  { name: "humidity_hysteresis_rh", label: "Humidity hysteresis (%RH)", type: "number", step: "0.1", required: true },
  { name: "measurement_interval_seconds", label: "Max. logging interval (s)", type: "number", required: true, hint: "Readings further apart are reported as missing data." },
  { name: "door_open_alert_seconds", label: "Door-open alert after (s)", type: "number", hint: "Blank = no door alert." },
];

function limitsFrom(v: FormValues) {
  return {
    temp_min_c: Number(v.temp_min_c),
    temp_max_c: Number(v.temp_max_c),
    humidity_min_rh: numberOrNull(v.humidity_min_rh),
    humidity_max_rh: numberOrNull(v.humidity_max_rh),
    excursion_delay_seconds: Number(v.excursion_delay_seconds),
    recovery_delay_seconds: Number(v.recovery_delay_seconds),
    temp_hysteresis_c: Number(v.temp_hysteresis_c),
    humidity_hysteresis_rh: Number(v.humidity_hysteresis_rh),
    measurement_interval_seconds: Number(v.measurement_interval_seconds),
    door_open_alert_seconds: numberOrNull(v.door_open_alert_seconds),
  };
}

function initialFrom(version: ProfileVersion | null | undefined): FormValues {
  if (!version) {
    return { temp_min_c: "2", temp_max_c: "8", humidity_min_rh: "", humidity_max_rh: "", excursion_delay_seconds: "300", recovery_delay_seconds: "300", temp_hysteresis_c: "0.3", humidity_hysteresis_rh: "2", measurement_interval_seconds: "300", door_open_alert_seconds: "" };
  }
  return Object.fromEntries(LIMIT_FIELDS.map((f) => [f.name, version[f.name as keyof ProfileVersion] === null ? "" : String(version[f.name as keyof ProfileVersion])]));
}

export function limitsSummary(v: ProfileVersion): string {
  const hum = v.humidity_min_rh !== null || v.humidity_max_rh !== null ? ` · ${v.humidity_min_rh ?? "—"}–${v.humidity_max_rh ?? "—"} %RH` : "";
  return `${v.temp_min_c} to ${v.temp_max_c} °C${hum}`;
}

function Versions({ profile, onClose }: { profile: Profile; onClose: () => void }) {
  const { data, error } = useApi((signal) => api<ProfileVersion[]>(`/profiles/${profile.id}/versions`, { signal }), [profile.id]);
  return (
    <Modal open wide title={`Version history — ${profile.name}`} onClose={onClose}>
      <p className="text-sm text-slate-600">Versions are never edited or deleted. Each reading stores the version it was evaluated against.</p>
      <ErrorBanner message={error} />
      {!data && !error && <Loading />}
      {data && (
        <div className="overflow-x-auto">
          <table className="table-base">
            <thead>
              <tr>
                <th>Version</th>
                <th>Limits</th>
                <th>Delays (excursion / recovery)</th>
                <th>Effective from</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {data.map((v) => (
                <tr key={v.id}>
                  <td>v{v.version}</td>
                  <td>
                    {limitsSummary(v)}
                    <div className="text-xs text-slate-500">hysteresis {v.temp_hysteresis_c} °C · interval {v.measurement_interval_seconds}s{v.door_open_alert_seconds ? ` · door ${v.door_open_alert_seconds}s` : ""}</div>
                  </td>
                  <td>{v.excursion_delay_seconds}s / {v.recovery_delay_seconds}s</td>
                  <td>{formatDateTime(v.effective_from)}</td>
                  <td className="whitespace-pre-wrap">{v.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

type Dialog = { kind: "create" } | { kind: "version"; profile: Profile } | { kind: "history"; profile: Profile } | { kind: "edit"; profile: Profile } | null;

export function ProfilesPage() {
  const { can } = useAuth();
  const manage = can("profile.manage");
  const { data, error, loading, reload } = useApi((signal) => api<Profile[]>("/profiles", { signal }), []);
  const [dialog, setDialog] = useState<Dialog>(null);
  const close = () => setDialog(null);
  return (
    <div className="space-y-4">
      <PageHeader
        title="Monitoring profiles"
        subtitle="Limits, delays and hysteresis applied to the sensors of the areas a profile is assigned to. Changing limits creates a new version."
        actions={manage && <button className="btn-primary" onClick={() => setDialog({ kind: "create" })}>New profile</button>}
      />
      <ErrorBanner message={error} onRetry={reload} />
      {loading && !data && <Loading />}
      {data && data.length === 0 && (
        <Card>
          <Empty>No monitoring profiles yet.</Empty>
        </Card>
      )}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {data?.map((p) => {
          const v = p.current_version;
          const pending = p.latest_version && v && p.latest_version.id !== v.id ? p.latest_version : null;
          return (
            <Card
              key={p.id}
              title={
                <span className="flex items-center gap-2">
                  {p.name} {!p.is_active && <Badge>inactive</Badge>}
                </span>
              }
              actions={
                <div className="flex gap-3">
                  <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "history", profile: p })}>History</button>
                  {manage && <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "version", profile: p })}>Change limits</button>}
                  {manage && <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "edit", profile: p })}>Edit</button>}
                </div>
              }
            >
              {p.description && <p className="mb-2 text-sm text-slate-600">{p.description}</p>}
              {v ? (
                <div className="text-sm">
                  <div className="text-lg font-semibold text-slate-900">{limitsSummary(v)}</div>
                  <div className="mt-1 text-xs text-slate-500">
                    v{v.version} since {formatDateTime(v.effective_from)} · excursion after {v.excursion_delay_seconds}s · recovery after {v.recovery_delay_seconds}s · hysteresis{" "}
                    {v.temp_hysteresis_c} °C · max interval {v.measurement_interval_seconds}s{v.door_open_alert_seconds ? ` · door alert ${v.door_open_alert_seconds}s` : ""}
                  </div>
                </div>
              ) : (
                <Notice tone="grey">No version in effect yet.</Notice>
              )}
              {pending && <p className="mt-2 text-xs text-amber-700">v{pending.version} ({limitsSummary(pending)}) takes effect {formatDateTime(pending.effective_from)}.</p>}
              <p className="mt-2 text-xs text-slate-500">Assigned to {p.assigned_area_count ?? 0} area(s).</p>
            </Card>
          );
        })}
      </div>

      {dialog?.kind === "create" && (
        <FormModal
          title="New monitoring profile"
          wide
          fields={[{ name: "name", label: "Name", required: true, placeholder: "Vaccine refrigerator 2–8 °C" }, { name: "description", label: "Description", type: "textarea" }, ...LIMIT_FIELDS]}
          initial={initialFrom(null)}
          reason
          reasonHint="Required, e.g. 'per SOP-CC-004 rev 3'."
          onClose={close}
          onSubmit={async (v) => {
            await api("/profiles", { method: "POST", body: { name: String(v.name).trim(), description: nullable(v.description), limits: limitsFrom(v), reason: String(v.reason).trim() } });
            await reload();
          }}
        />
      )}
      {dialog?.kind === "version" && (
        <FormModal
          title={`Change limits — ${dialog.profile.name}`}
          wide
          intro={<Notice tone="blue">A new version is created; the previous version and every reading evaluated against it remain unchanged.</Notice>}
          fields={[...LIMIT_FIELDS, { name: "effective_from", label: "Effective from", type: "datetime-local", hint: "Blank = now." }]}
          initial={initialFrom(dialog.profile.latest_version ?? dialog.profile.current_version)}
          reason
          submitLabel="Create version"
          onClose={close}
          onSubmit={async (v) => {
            await api(`/profiles/${dialog.profile.id}/versions`, {
              method: "POST",
              body: { limits: limitsFrom(v), reason: String(v.reason).trim(), effective_from: v.effective_from ? fromLocalInput(String(v.effective_from)) : null },
            });
            await reload();
          }}
        />
      )}
      {dialog?.kind === "edit" && (
        <FormModal
          title={`Edit ${dialog.profile.name}`}
          fields={[{ name: "description", label: "Description", type: "textarea" }, { name: "is_active", label: "Active (inactive profiles cannot be assigned to new areas)", type: "checkbox" }]}
          initial={{ description: dialog.profile.description ?? "", is_active: dialog.profile.is_active }}
          reason
          onClose={close}
          onSubmit={async (v) => {
            await api(`/profiles/${dialog.profile.id}`, { method: "PATCH", body: { description: nullable(v.description), is_active: v.is_active, reason: String(v.reason).trim() } });
            await reload();
          }}
        />
      )}
      {dialog?.kind === "history" && <Versions profile={dialog.profile} onClose={close} />}
    </div>
  );
}
