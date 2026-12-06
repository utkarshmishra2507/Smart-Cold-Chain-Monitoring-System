import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Card, ErrorBanner, KeyValue, Notice, PageHeader } from "../components/ui";
import { useAction } from "../hooks/useApi";
import { formatDateTime } from "../lib/format";

export function AccountPage() {
  const { user, refresh } = useAuth();
  const navigate = useNavigate();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, setError, run } = useAction();
  if (!user) return null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setDone(false);
    if (next !== confirm) {
      setError("The new passwords do not match.");
      return;
    }
    const wasForced = user?.must_change_password;
    // The endpoint answers 204 (no body), so success is signalled explicitly.
    const ok = await run(() => api("/auth/change-password", { method: "POST", body: { current_password: current, new_password: next } }).then(() => true));
    if (!ok) return;
    setDone(true);
    setCurrent("");
    setNext("");
    setConfirm("");
    await refresh(); // must_change_password is now false; other sessions were revoked by the server
    if (wasForced) navigate("/", { replace: true });
  }

  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader title="My account" />
      {user.must_change_password && <Notice tone="amber">You must change your password before continuing.</Notice>}
      <Card title="Profile">
        <KeyValue
          items={[
            ["Username", user.username],
            ["Name", user.full_name],
            ["E-mail", user.email ?? "—"],
            ["Role", user.role.display_name],
            ["Last sign-in", formatDateTime(user.last_login_at)],
          ]}
        />
        <div className="mt-3 flex flex-wrap gap-1">
          {user.permissions.map((p) => (
            <code key={p} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">{p}</code>
          ))}
        </div>
      </Card>
      <Card title="Change password">
        <form onSubmit={submit} className="grid max-w-md gap-3">
          <ErrorBanner message={error} />
          {done && <Notice tone="green">Password changed. Your other sessions have been signed out.</Notice>}
          <div>
            <label className="label" htmlFor="cur">Current password</label>
            <input id="cur" type="password" className="input" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="new">New password</label>
            <input id="new" type="password" className="input" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
            <p className="mt-1 text-xs text-slate-500">At least 12 characters with upper- and lower-case letters, a digit and a symbol.</p>
          </div>
          <div>
            <label className="label" htmlFor="conf">Confirm new password</label>
            <input id="conf" type="password" className="input" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
          </div>
          <div>
            <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : "Change password"}</button>
          </div>
        </form>
      </Card>
    </div>
  );
}
