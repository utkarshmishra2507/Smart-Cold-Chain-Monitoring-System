import { useState } from "react";
import { api } from "../api/client";
import type { Role, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { FormModal, nullable } from "../components/FormModal";
import { Badge, Card, ErrorBanner, Loading, PageHeader } from "../components/ui";
import { useApi } from "../hooks/useApi";
import { formatDateTime } from "../lib/format";

const PASSWORD_HINT = "At least 12 characters, mixing upper/lower case, digits and symbols. The user must change it at first sign-in.";

type Dialog = { kind: "create" } | { kind: "edit"; user: User } | { kind: "toggle"; user: User } | { kind: "reset"; user: User } | null;

export function UsersPage() {
  const { user: me } = useAuth();
  const { data, error, loading, reload } = useApi((signal) => api<User[]>("/users", { signal }), []);
  const roles = useApi((signal) => api<Role[]>("/roles", { signal }), []);
  const [dialog, setDialog] = useState<Dialog>(null);
  const roleOptions: Array<[string, string]> = (roles.data ?? []).map((r) => [r.name, r.display_name]);
  const close = () => setDialog(null);
  return (
    <div className="space-y-4">
      <PageHeader title="Users" subtitle="Accounts and roles. Users are deactivated, never deleted, so the audit trail keeps its references." actions={<button className="btn-primary" onClick={() => setDialog({ kind: "create" })}>Add user</button>} />
      {roles.data && (
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-4">
          {roles.data.map((r) => (
            <div key={r.id} className="card px-3 py-2">
              <div className="text-sm font-semibold">{r.display_name}</div>
              <div className="text-xs text-slate-500">{r.description}</div>
            </div>
          ))}
        </div>
      )}
      <Card>
        <ErrorBanner message={error} onRetry={reload} />
        {loading && !data && <Loading />}
        {data && (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>User</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Last sign-in</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <span className="font-medium">{u.full_name}</span> <span className="text-slate-500">({u.username})</span>
                      <div className="text-xs text-slate-500">{u.email ?? "no e-mail"}</div>
                    </td>
                    <td>{u.role.display_name}</td>
                    <td className="space-x-1">
                      {u.is_active ? <Badge tone="green">Active</Badge> : <Badge>Deactivated</Badge>}
                      {u.must_change_password && <Badge tone="amber">Must change password</Badge>}
                      {u.locked_until && new Date(u.locked_until) > new Date() && <Badge tone="red">Locked</Badge>}
                    </td>
                    <td>{formatDateTime(u.last_login_at)}</td>
                    <td className="space-x-3 text-right whitespace-nowrap">
                      <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "edit", user: u })}>Edit</button>
                      <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "reset", user: u })}>Reset password</button>
                      {u.id !== me?.id && (
                        <button className="text-sm text-sky-700 hover:underline" onClick={() => setDialog({ kind: "toggle", user: u })}>
                          {u.is_active ? "Deactivate" : "Activate"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {dialog?.kind === "create" && (
        <FormModal
          title="Add user"
          fields={[
            { name: "username", label: "Username", required: true },
            { name: "full_name", label: "Full name", required: true },
            { name: "email", label: "E-mail", type: "email" },
            { name: "role", label: "Role", type: "select", options: roleOptions, required: true },
            { name: "password", label: "Initial password", type: "password", required: true, hint: PASSWORD_HINT, wide: true },
          ]}
          initial={{ role: "operator" }}
          onClose={close}
          onSubmit={async (v) => {
            await api("/users", { method: "POST", body: { username: String(v.username).trim(), full_name: String(v.full_name).trim(), email: nullable(v.email), role: v.role, password: v.password, must_change_password: true } });
            await reload();
          }}
        />
      )}
      {dialog?.kind === "edit" && (
        <FormModal
          title={`Edit ${dialog.user.username}`}
          fields={[
            { name: "full_name", label: "Full name", required: true },
            { name: "email", label: "E-mail", type: "email" },
            { name: "role", label: "Role", type: "select", options: roleOptions, required: true },
          ]}
          initial={{ full_name: dialog.user.full_name, email: dialog.user.email ?? "", role: dialog.user.role.name }}
          reason
          onClose={close}
          onSubmit={async (v) => {
            await api(`/users/${dialog.user.id}`, { method: "PATCH", body: { full_name: String(v.full_name).trim(), email: nullable(v.email), role: v.role, reason: String(v.reason).trim() } });
            await reload();
          }}
        />
      )}
      {dialog?.kind === "toggle" && (
        <FormModal
          title={`${dialog.user.is_active ? "Deactivate" : "Activate"} ${dialog.user.username}`}
          fields={[]}
          intro={<p className="text-sm text-slate-600">{dialog.user.is_active ? "The user's sessions are revoked immediately and they can no longer sign in." : "The user can sign in again."}</p>}
          reason
          submitLabel={dialog.user.is_active ? "Deactivate" : "Activate"}
          onClose={close}
          onSubmit={async (v) => {
            await api(`/users/${dialog.user.id}/${dialog.user.is_active ? "deactivate" : "activate"}`, { method: "POST", body: { reason: String(v.reason).trim() } });
            await reload();
          }}
        />
      )}
      {dialog?.kind === "reset" && (
        <FormModal
          title={`Reset password — ${dialog.user.username}`}
          fields={[{ name: "new_password", label: "Temporary password", type: "password", required: true, hint: PASSWORD_HINT, wide: true }]}
          reason
          submitLabel="Reset password"
          onClose={close}
          onSubmit={async (v) => {
            await api(`/users/${dialog.user.id}/reset-password`, { method: "POST", body: { new_password: v.new_password, reason: String(v.reason).trim() } });
            await reload();
          }}
        />
      )}
    </div>
  );
}
