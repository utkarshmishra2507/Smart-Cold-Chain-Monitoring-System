import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorBanner, Notice } from "../components/ui";

export function LoginPage() {
  const { user, login, sessionExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  if (user) return <Navigate to={user.must_change_password ? "/account" : from} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await login(username.trim(), password);
      navigate(me.must_change_password ? "/account" : from, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Sign-in failed");
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-brand-700 p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6" aria-label="Sign in">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="h-10 w-10" />
          <div>
            <h1 className="text-lg font-semibold">ColdChain Guardian</h1>
            <p className="text-xs text-slate-500">Temperature &amp; humidity monitoring</p>
          </div>
        </div>
        {sessionExpired && <Notice tone="blue">Your session ended. Please sign in again.</Notice>}
        <ErrorBanner message={error} />
        <div>
          <label htmlFor="username" className="label">Username</label>
          <input id="username" className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
        </div>
        <div>
          <label htmlFor="password" className="label">Password</label>
          <input id="password" type="password" className="input" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <button type="submit" className="btn-primary w-full justify-center" disabled={busy || !username || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        <p className="text-[11px] leading-snug text-slate-500">
          MVP software. Not validated or certified for 21 CFR Part 11 / EU GMP Annex 11 use.
        </p>
      </form>
    </div>
  );
}
