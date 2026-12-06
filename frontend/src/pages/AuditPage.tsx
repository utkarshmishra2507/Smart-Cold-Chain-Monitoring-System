import { Fragment, useState } from "react";
import { api } from "../api/client";
import type { AuditEvent, AuditVerify, Page } from "../api/types";
import { Badge, Card, Empty, ErrorBanner, Loading, Notice, PageHeader, Pagination } from "../components/ui";
import { useAction, useApi } from "../hooks/useApi";
import { formatDateTime, fromLocalInput } from "../lib/format";

const LIMIT = 50;

function Json({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <span className="text-slate-400">—</span>;
  return <pre className="max-h-60 overflow-auto rounded bg-slate-50 p-2 text-[11px] leading-snug whitespace-pre-wrap">{JSON.stringify(value, null, 2)}</pre>;
}

export function AuditPage() {
  const [filters, setFilters] = useState({ date_from: "", date_to: "", entity_type: "", action: "", actor: "", q: "" });
  const [applied, setApplied] = useState(filters);
  const [offset, setOffset] = useState(0);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [verify, setVerify] = useState<AuditVerify | null>(null);
  const verifying = useAction();
  const { data, error, loading, reload } = useApi(
    (signal) =>
      api<Page<AuditEvent>>("/audit-events", {
        query: {
          ...applied,
          date_from: applied.date_from ? fromLocalInput(applied.date_from) : undefined,
          date_to: applied.date_to ? fromLocalInput(applied.date_to) : undefined,
          limit: LIMIT,
          offset,
        },
        signal,
      }),
    [JSON.stringify(applied), offset],
  );
  const set = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLInputElement>) => setFilters({ ...filters, [k]: e.target.value });

  return (
    <div className="space-y-4">
      <PageHeader
        title="Audit trail"
        subtitle="Append-only record of every change, decision and report. Entries cannot be edited or deleted through the application."
        actions={
          <button
            className="btn-secondary"
            disabled={verifying.busy}
            onClick={async () => {
              const r = await verifying.run(() => api<AuditVerify>("/audit-events/verify"));
              if (r) setVerify(r);
            }}
          >
            {verifying.busy ? "Verifying…" : "Verify hash chain"}
          </button>
        }
      />
      <ErrorBanner message={verifying.error} />
      {verify && (
        <Notice tone={verify.valid ? "green" : "red"}>
          {verify.valid
            ? `Hash chain intact: ${verify.checked} events checked.`
            : `Hash chain broken at event #${verify.first_invalid_id}: ${verify.problem}. ${verify.checked} events checked.`}{" "}
          Tamper evidence only — this MVP is not validated or certified for 21 CFR Part 11 / EU GMP Annex 11.
        </Notice>
      )}
      <Card>
        <form
          className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-7"
          onSubmit={(e) => {
            e.preventDefault();
            setOffset(0);
            setApplied(filters);
          }}
        >
          <input aria-label="From" type="datetime-local" className="input" value={filters.date_from} onChange={set("date_from")} />
          <input aria-label="To" type="datetime-local" className="input" value={filters.date_to} onChange={set("date_to")} />
          <input aria-label="Entity type" className="input" placeholder="Entity type" value={filters.entity_type} onChange={set("entity_type")} />
          <input aria-label="Action" className="input" placeholder="Action (prefix)" value={filters.action} onChange={set("action")} />
          <input aria-label="Actor" className="input" placeholder="Actor" value={filters.actor} onChange={set("actor")} />
          <input aria-label="Search" className="input" placeholder="Search text" value={filters.q} onChange={set("q")} />
          <button className="btn-primary justify-center">Apply</button>
        </form>
        <ErrorBanner message={error} onRetry={reload} />
        {loading && !data && <Loading />}
        {data && data.items.length === 0 && <Empty>No audit events match.</Empty>}
        {data && data.items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Time</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Entity</th>
                  <th>Reason</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.map((ev) => (
                  <Fragment key={ev.id}>
                    <tr>
                      <td className="text-slate-500 tabular-nums">{ev.id}</td>
                      <td className="whitespace-nowrap">{formatDateTime(ev.occurred_at)}</td>
                      <td>
                        {ev.actor_name}
                        {ev.actor_type !== "user" && <Badge tone="blue">{ev.actor_type}</Badge>}
                      </td>
                      <td>
                        <code className="text-xs">{ev.action}</code>
                      </td>
                      <td>
                        {ev.entity_type}
                        {ev.entity_label ? `: ${ev.entity_label}` : ev.entity_id ? ` #${ev.entity_id}` : ""}
                      </td>
                      <td className="max-w-xs truncate" title={ev.reason ?? undefined}>{ev.reason ?? "—"}</td>
                      <td className="text-right">
                        <button className="text-sm text-sky-700 hover:underline" aria-expanded={expanded === ev.id} onClick={() => setExpanded(expanded === ev.id ? null : ev.id)}>
                          {expanded === ev.id ? "Hide" : "Details"}
                        </button>
                      </td>
                    </tr>
                    {expanded === ev.id && (
                      <tr>
                        <td colSpan={7} className="bg-slate-50/50">
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            <div>
                              <div className="label">Previous value</div>
                              <Json value={ev.previous_value} />
                            </div>
                            <div>
                              <div className="label">New value</div>
                              <Json value={ev.new_value} />
                            </div>
                          </div>
                          {ev.reason && <p className="mt-2 text-sm whitespace-pre-wrap"><strong>Reason:</strong> {ev.reason}</p>}
                          <p className="mt-1 text-[11px] break-all text-slate-500">
                            IP {ev.ip_address ?? "—"} · hash {ev.hash}
                          </p>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination total={data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      </Card>
    </div>
  );
}
