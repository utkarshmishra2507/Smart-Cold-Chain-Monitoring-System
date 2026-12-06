import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { SettingItem, SystemInfo } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { Badge, Card, ErrorBanner, Field, KeyValue, Loading, Notice, PageHeader } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, humanize, timeAgo } from "../lib/format";

function SystemCard() {
  const { data, error, reload } = useApi((signal) => api<SystemInfo>("/system/info", { signal }), [], { refreshMs: 30000 });
  if (!data) return error ? <ErrorBanner message={error} onRetry={reload} /> : <Loading />;
  const w = data.worker;
  const details = (w.details ?? {}) as Record<string, unknown>;
  return (
    <Card title="System status">
      <KeyValue
        columns={1}
        items={[
          ["Application", `${data.application} ${data.version} (${data.environment})`],
          ["Server time", formatDateTime(data.server_time)],
          [
            "Ingestion worker",
            <span key="w" className="flex items-center justify-end gap-2">
              <Badge tone={w.status === "running" ? "green" : w.status === "stale" ? "red" : "grey"}>{humanize(w.status)}</Badge>
              {w.last_seen_at && <span className="text-xs text-slate-500">heartbeat {timeAgo(w.last_seen_at)}</span>}
            </span>,
          ],
          ["MQTT connected", details.mqtt_connected === undefined ? "—" : details.mqtt_connected ? "yes" : "no"],
          ["MQTT broker", `${data.mqtt.host}:${data.mqtt.port}${data.mqtt.tls ? " (TLS)" : " (no TLS)"}`],
          ["Device authentication", humanize(data.mqtt.device_authentication)],
          ["Telemetry topic", <code key="t">{data.mqtt.topic_pattern}</code>],
          ["TimescaleDB", data.database.timescaledb ? `${data.database.timescaledb}${data.database.sensor_readings_hypertable ? " (readings hypertable)" : ""}` : "not installed (plain PostgreSQL)"],
          ["E-mail notifications", data.email.enabled ? "enabled" : data.email.configured ? "configured but disabled in settings" : "not configured"],
          ["SMS / WhatsApp", <Badge key="s">Not available</Badge>],
          ["Simulator control", data.simulator.configured ? "configured" : "not configured"],
        ]}
      />
      <p className="mt-2 text-xs text-slate-500">{data.sms.note}.</p>
      <div className="mt-3">
        <Notice tone="amber">{data.compliance_notice}</Notice>
      </div>
    </Card>
  );
}

export function SettingsPage() {
  const { can } = useAuth();
  const manage = can("settings.manage");
  const { data, error, loading, reload } = useApi((signal) => api<{ items: SettingItem[] }>("/settings", { signal }), []);
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const [reason, setReason] = useState("");
  const [saved, setSaved] = useState(false);
  const action = useAction();
  useEffect(() => {
    if (data) setValues(Object.fromEntries(data.items.map((i) => [i.key, typeof i.value === "boolean" ? i.value : String(i.value)])));
  }, [data]);

  const changes = Object.fromEntries(
    (data?.items ?? [])
      .filter((i) => values[i.key] !== undefined && String(values[i.key]) !== String(i.value))
      .map((i) => [i.key, i.type === "int" ? Number(values[i.key]) : values[i.key]]),
  );
  const changed = Object.keys(changes).length;

  return (
    <div className="space-y-4">
      <PageHeader title="Settings & system" />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card title="Monitoring settings">
          <ErrorBanner message={error} onRetry={reload} />
          {loading && !data && <Loading />}
          {data && (
            <div className="space-y-3">
              {data.items.map((i) => (
                <div key={i.key}>
                  {i.type === "bool" ? (
                    <label className="flex items-start gap-2 text-sm">
                      <input type="checkbox" className="mt-1" disabled={!manage} checked={Boolean(values[i.key])} onChange={(e) => setValues({ ...values, [i.key]: e.target.checked })} />
                      <span>
                        <span className="font-medium">{humanize(i.key)}</span>
                        <span className="block text-xs text-slate-500">{i.description}</span>
                      </span>
                    </label>
                  ) : (
                    <Field label={humanize(i.key)} hint={`${i.description}${i.minimum !== null ? ` (${i.minimum}–${i.maximum ?? "∞"})` : ""} · default ${String(i.default)}`}>
                      {(id) => (
                        <input
                          id={id}
                          className="input"
                          type={i.type === "int" ? "number" : "text"}
                          min={i.minimum ?? undefined}
                          max={i.maximum ?? undefined}
                          disabled={!manage}
                          value={String(values[i.key] ?? "")}
                          onChange={(e) => setValues({ ...values, [i.key]: e.target.value })}
                        />
                      )}
                    </Field>
                  )}
                </div>
              ))}
              {manage ? (
                <div className="space-y-2 border-t border-slate-100 pt-3">
                  <ErrorBanner message={action.error} />
                  {saved && <Notice tone="green">Settings saved.</Notice>}
                  <Field label="Reason for change" hint="Required. Recorded in the audit trail with the old and new values.">
                    {(id) => <textarea id={id} className="input min-h-16" value={reason} onChange={(e) => setReason(e.target.value)} />}
                  </Field>
                  <button
                    className="btn-primary"
                    disabled={action.busy || changed === 0 || reason.trim().length < 3}
                    onClick={async () => {
                      setSaved(false);
                      const ok = await action.run(() => api("/settings", { method: "PUT", body: { changes, reason: reason.trim() } }));
                      if (ok) {
                        setReason("");
                        setSaved(true);
                        await reload();
                      }
                    }}
                  >
                    Save {changed > 0 ? `${changed} change${changed === 1 ? "" : "s"}` : ""}
                  </button>
                </div>
              ) : (
                <p className="text-xs text-slate-500">Read-only: changing settings requires an administrator.</p>
              )}
            </div>
          )}
        </Card>
        <SystemCard />
      </div>
    </div>
  );
}
