import { useState } from "react";
import { api } from "../api/client";
import type { Area, Assignment, Facility, Profile, Site, SiteNode } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { FormModal, nullable, type FieldSpec } from "../components/FormModal";
import { Badge, Card, Empty, ErrorBanner, Loading, Modal, Notice, PageHeader } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { formatDateTime, fromLocalInput, humanize } from "../lib/format";

const FACILITY_TYPES = ["warehouse", "distribution_center", "pharmacy", "hospital", "clinic", "laboratory", "other"];
const AREA_TYPES = ["refrigerator", "vaccine_refrigerator", "freezer", "ultra_low_freezer", "cold_room", "warehouse_zone", "laboratory", "other"];
const opts = (xs: string[]): Array<[string, string]> => xs.map((x) => [x, humanize(x)]);

const SITE_FIELDS: FieldSpec[] = [
  { name: "code", label: "Code", required: true, placeholder: "SITE-DEL-001", hint: "At least 3 characters." },
  { name: "name", label: "Name", required: true },
  { name: "address", label: "Address", wide: true },
  { name: "city", label: "City" },
  { name: "country", label: "Country" },
  { name: "timezone", label: "Time zone (IANA)", placeholder: "Asia/Kolkata", hint: "Used for reports." },
  { name: "contact_name", label: "Contact name" },
  { name: "contact_phone", label: "Contact phone" },
  { name: "contact_email", label: "Contact e-mail", type: "email" },
];
const FACILITY_FIELDS: FieldSpec[] = [
  { name: "code", label: "Code", required: true },
  { name: "name", label: "Name", required: true },
  { name: "facility_type", label: "Type", type: "select", options: opts(FACILITY_TYPES), required: true },
  { name: "description", label: "Description", type: "textarea" },
];
const AREA_FIELDS: FieldSpec[] = [
  { name: "code", label: "Code", required: true },
  { name: "name", label: "Name", required: true },
  { name: "area_type", label: "Type", type: "select", options: opts(AREA_TYPES), required: true },
  { name: "description", label: "Description", type: "textarea" },
];

type Dialog =
  | { kind: "site"; site?: Site }
  | { kind: "facility"; siteId: number; facility?: Facility }
  | { kind: "area"; facilityId: number; area?: Area }
  | { kind: "assign"; area: Area }
  | { kind: "history"; area: Area }
  | null;

function AssignmentHistory({ area, onClose }: { area: Area; onClose: () => void }) {
  const { data, error } = useApi((signal) => api<Assignment[]>(`/areas/${area.id}/profile-assignments`, { signal }), [area.id]);
  return (
    <Modal open wide title={`Profile assignments — ${area.name}`} onClose={onClose}>
      <ErrorBanner message={error} />
      {!data && !error && <Loading />}
      {data && data.length === 0 && <Empty>No profile has been assigned.</Empty>}
      {data && data.length > 0 && (
        <table className="table-base">
          <thead>
            <tr>
              <th>Profile</th>
              <th>From</th>
              <th>To</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.id}>
                <td>{a.profile_name}</td>
                <td>{formatDateTime(a.effective_from)}</td>
                <td>{a.effective_to ? formatDateTime(a.effective_to) : <Badge tone="green">current</Badge>}</td>
                <td className="whitespace-pre-wrap">{a.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Modal>
  );
}

export function SitesPage() {
  const { can } = useAuth();
  const manage = can("site.manage");
  const canAssign = can("profile.manage");
  const { data, error, loading, reload } = useApi((signal) => api<SiteNode[]>("/hierarchy", { signal }), []);
  const profiles = useApi((signal) => api<Profile[]>("/profiles", { signal }), [], { enabled: canAssign });
  const [dialog, setDialog] = useState<Dialog>(null);
  const close = () => setDialog(null);
  const done = async () => {
    await reload();
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Sites & areas"
        subtitle="Site → facility → storage area. A monitoring profile assigned to an area defines the limits its sensors are evaluated against."
        actions={manage && <button className="btn-primary" onClick={() => setDialog({ kind: "site" })}>Add site</button>}
      />
      <ErrorBanner message={error} onRetry={reload} />
      {loading && !data && <Loading />}
      {data && data.length === 0 && (
        <Card>
          <Empty>No sites yet.{manage ? " Start by adding a site." : ""}</Empty>
        </Card>
      )}
      {data?.map(({ site, facilities }) => (
        <Card
          key={site.id}
          title={
            <span className="flex flex-wrap items-center gap-2">
              {site.name} <span className="font-normal text-slate-500">({site.code})</span>
              {!site.is_active && <Badge>inactive</Badge>}
            </span>
          }
          actions={
            manage && (
              <div className="flex gap-2">
                <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "site", site })}>Edit</button>
                <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "facility", siteId: site.id })}>Add facility</button>
              </div>
            )
          }
        >
          <p className="mb-3 text-xs text-slate-500">
            {[site.address, site.city, site.country].filter(Boolean).join(", ") || "No address"} · time zone {site.timezone}
            {site.contact_name ? ` · contact ${site.contact_name}${site.contact_phone ? ` (${site.contact_phone})` : ""}` : ""}
          </p>
          {facilities.length === 0 && <Empty>No facilities.</Empty>}
          <div className="space-y-3">
            {facilities.map(({ facility, areas }) => (
              <div key={facility.id} className="rounded-md border border-slate-200">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-3 py-2">
                  <div className="text-sm font-medium">
                    {facility.name} <span className="font-normal text-slate-500">({facility.code}) · {humanize(facility.facility_type)}</span>
                    {!facility.is_active && <Badge>inactive</Badge>}
                  </div>
                  {manage && (
                    <div className="flex gap-2">
                      <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "facility", siteId: site.id, facility })}>Edit</button>
                      <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "area", facilityId: facility.id })}>Add area</button>
                    </div>
                  )}
                </div>
                {areas.length === 0 ? (
                  <div className="px-3 py-2 text-sm text-slate-500">No storage areas.</div>
                ) : (
                  <table className="table-base">
                    <thead>
                      <tr>
                        <th>Area</th>
                        <th>Type</th>
                        <th>Monitoring profile</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {areas.map(({ area: a, device_count }) => (
                        <tr key={a.id}>
                          <td>
                            <span className="font-medium">{a.name}</span> <span className="text-slate-500">({a.code})</span>
                            {!a.is_active && <Badge>inactive</Badge>}
                          </td>
                          <td>
                            {humanize(a.area_type)}
                            <div className="text-xs text-slate-500">{device_count} device{device_count === 1 ? "" : "s"}</div>
                          </td>
                          <td>
                            {a.current_profile ? (
                              <>
                                {a.current_profile.profile_name}
                                <div className="text-xs text-slate-500">since {formatDateTime(a.current_profile.effective_from)}</div>
                              </>
                            ) : (
                              <Badge tone="grey">None — not monitored</Badge>
                            )}
                          </td>
                          <td className="space-x-3 text-right whitespace-nowrap">
                            <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "history", area: a })}>History</button>
                            {canAssign && <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "assign", area: a })}>Assign profile</button>}
                            {manage && <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "area", facilityId: facility.id, area: a })}>Edit</button>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            ))}
          </div>
        </Card>
      ))}

      {dialog?.kind === "site" && (
        <FormModal
          title={dialog.site ? `Edit site ${dialog.site.code}` : "Add site"}
          wide
          fields={dialog.site ? [...SITE_FIELDS, { name: "is_active", label: "Active", type: "checkbox" }] : SITE_FIELDS}
          initial={dialog.site ? { ...Object.fromEntries(SITE_FIELDS.map((f) => [f.name, String((dialog.site as unknown as Record<string, unknown>)[f.name] ?? "")])), is_active: dialog.site.is_active } : { timezone: "UTC" }}
          reason={Boolean(dialog.site)}
          onClose={close}
          onSubmit={async (v) => {
            const body = Object.fromEntries(SITE_FIELDS.map((f) => [f.name, nullable(v[f.name])]));
            if (!body.timezone) body.timezone = "UTC";
            if (dialog.site) await api(`/sites/${dialog.site.id}`, { method: "PATCH", body: { ...body, is_active: v.is_active, reason: nullable(v.reason) } });
            else await api("/sites", { method: "POST", body });
            await done();
          }}
        />
      )}
      {dialog?.kind === "facility" && (
        <FormModal
          title={dialog.facility ? `Edit facility ${dialog.facility.code}` : "Add facility"}
          fields={dialog.facility ? [...FACILITY_FIELDS, { name: "is_active", label: "Active", type: "checkbox" }] : FACILITY_FIELDS}
          initial={dialog.facility ? { code: dialog.facility.code, name: dialog.facility.name, facility_type: dialog.facility.facility_type, description: dialog.facility.description ?? "", is_active: dialog.facility.is_active } : { facility_type: "warehouse" }}
          reason={Boolean(dialog.facility)}
          onClose={close}
          onSubmit={async (v) => {
            const body = { code: nullable(v.code), name: nullable(v.name), facility_type: v.facility_type, description: nullable(v.description) };
            if (dialog.facility) await api(`/facilities/${dialog.facility.id}`, { method: "PATCH", body: { ...body, is_active: v.is_active, reason: nullable(v.reason) } });
            else await api("/facilities", { method: "POST", body: { ...body, site_id: dialog.siteId } });
            await done();
          }}
        />
      )}
      {dialog?.kind === "area" && (
        <FormModal
          title={dialog.area ? `Edit area ${dialog.area.code}` : "Add storage area"}
          fields={dialog.area ? [...AREA_FIELDS, { name: "is_active", label: "Active", type: "checkbox" }] : AREA_FIELDS}
          initial={dialog.area ? { code: dialog.area.code, name: dialog.area.name, area_type: dialog.area.area_type, description: dialog.area.description ?? "", is_active: dialog.area.is_active } : { area_type: "cold_room" }}
          reason={Boolean(dialog.area)}
          onClose={close}
          onSubmit={async (v) => {
            const body = { code: nullable(v.code), name: nullable(v.name), area_type: v.area_type, description: nullable(v.description) };
            if (dialog.area) await api(`/areas/${dialog.area.id}`, { method: "PATCH", body: { ...body, is_active: v.is_active, reason: nullable(v.reason) } });
            else await api("/areas", { method: "POST", body: { ...body, facility_id: dialog.facilityId } });
            await done();
          }}
        />
      )}
      {dialog?.kind === "assign" && (
        <FormModal
          title={`Assign monitoring profile — ${dialog.area.name}`}
          intro={
            <Notice tone="blue">
              The new profile applies to readings recorded from the effective time onwards. Earlier readings keep the profile that was in effect when they were recorded.
            </Notice>
          }
          fields={[
            {
              name: "profile_id", label: "Profile", type: "select", required: true,
              options: (profiles.data ?? []).filter((p) => p.is_active && p.current_version).map((p) => [String(p.id), `${p.name} (v${p.current_version!.version}: ${p.current_version!.temp_min_c} to ${p.current_version!.temp_max_c} °C)`]),
            },
            { name: "effective_from", label: "Effective from", type: "datetime-local", hint: "Blank = now. Cannot be back-dated by more than a few minutes." },
          ]}
          reason
          reasonHint="Required, e.g. 'commissioning of new cold room'. Recorded in the audit trail."
          submitLabel="Assign"
          onClose={close}
          onSubmit={async (v) => {
            await api(`/areas/${dialog.area.id}/profile-assignments`, {
              method: "POST",
              body: { profile_id: Number(v.profile_id), reason: String(v.reason).trim(), effective_from: v.effective_from ? fromLocalInput(String(v.effective_from)) : null },
            });
            await done();
          }}
        />
      )}
      {dialog?.kind === "history" && <AssignmentHistory area={dialog.area} onClose={close} />}
    </div>
  );
}
