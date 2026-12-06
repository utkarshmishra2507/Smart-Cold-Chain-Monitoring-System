import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { NotificationList } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { useApi } from "../hooks/useApi";
import { formatDateTime, localZone } from "../lib/format";
import { severityTone, toneClasses } from "../lib/status";

interface NavItem {
  to: string;
  label: string;
  permission?: string;
}

export const NAV: NavItem[] = [
  { to: "/", label: "Dashboard", permission: "monitoring.view" },
  { to: "/monitoring", label: "Live monitoring", permission: "monitoring.view" },
  { to: "/alerts", label: "Alerts", permission: "alert.view" },
  { to: "/excursions", label: "Excursions", permission: "excursion.view" },
  { to: "/devices", label: "Devices", permission: "monitoring.view" },
  { to: "/sites", label: "Sites & areas", permission: "monitoring.view" },
  { to: "/profiles", label: "Monitoring profiles", permission: "monitoring.view" },
  { to: "/calibration", label: "Calibration", permission: "calibration.view" },
  { to: "/reports", label: "Reports", permission: "report.view" },
  { to: "/audit", label: "Audit trail", permission: "audit.view" },
  { to: "/users", label: "Users", permission: "user.manage" },
  { to: "/settings", label: "Settings & system" },
  { to: "/simulator", label: "Simulator", permission: "simulator.control" },
];

function NotificationBell() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const { data, reload } = useApi((signal) => api<NotificationList>("/notifications", { query: { limit: 15 }, signal }), [], {
    refreshMs: 20000,
  });
  const unread = data?.unread ?? 0;
  return (
    <div className="relative">
      <button
        aria-label={`Notifications (${unread} unread)`}
        className="relative rounded-md p-1.5 text-slate-200 hover:bg-white/10"
        onClick={() => setOpen((v) => !v)}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <path d="M18 8a6 6 0 10-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 01-3.4 0" />
        </svg>
        {unread > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-4 rounded-full bg-red-600 px-1 text-[10px] font-bold text-white">{unread}</span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-96 rounded-lg border border-slate-200 bg-white text-slate-800 shadow-lg">
          <div className="flex items-center justify-between border-b border-slate-100 px-3 py-2">
            <span className="text-sm font-semibold">Notifications</span>
            <button
              className="text-xs text-sky-700 hover:underline"
              onClick={async () => {
                await api("/notifications/read-all", { method: "POST" });
                void reload();
              }}
            >
              Mark all read
            </button>
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {(data?.items ?? []).length === 0 && <li className="px-3 py-6 text-center text-sm text-slate-500">No notifications</li>}
            {data?.items.map((n) => (
              <li key={n.id}>
                <button
                  className={`block w-full border-b border-slate-100 px-3 py-2 text-left hover:bg-slate-50 ${n.read_at ? "opacity-60" : ""}`}
                  onClick={async () => {
                    if (!n.read_at) await api(`/notifications/${n.id}/read`, { method: "POST" });
                    setOpen(false);
                    void reload();
                    if (n.link) navigate(n.link);
                  }}
                >
                  <div className="flex items-center gap-2 text-sm font-medium">
                    <span className={`h-2 w-2 rounded-full ${toneClasses[severityTone(n.severity)].dot}`} />
                    {n.title}
                  </div>
                  <div className="mt-0.5 line-clamp-2 text-xs text-slate-500">{n.message}</div>
                  <div className="mt-0.5 text-[11px] text-slate-400">{formatDateTime(n.created_at)}</div>
                </button>
              </li>
            ))}
          </ul>
          <div className="px-3 py-2 text-[11px] text-slate-500">
            E-mail notifications: {data?.email_enabled ? "enabled" : "not configured / disabled"}
          </div>
        </div>
      )}
    </div>
  );
}

export function Layout() {
  const { user, logout, can } = useAuth();
  const navigate = useNavigate();
  const items = NAV.filter((n) => !n.permission || can(n.permission));
  return (
    <div className="flex min-h-screen">
      <aside className="hidden w-56 shrink-0 flex-col bg-brand-700 text-slate-200 md:flex">
        <Link to="/" className="flex items-center gap-2 px-4 py-4 text-white">
          <img src="/favicon.svg" alt="" className="h-7 w-7" />
          <span className="leading-tight font-semibold">
            ColdChain
            <br />
            Guardian
          </span>
        </Link>
        <nav className="flex-1 space-y-0.5 px-2 pb-4">
          {items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                `block rounded-md px-3 py-1.5 text-sm ${isActive ? "bg-white/15 font-semibold text-white" : "hover:bg-white/10"}`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="px-4 pb-4 text-[11px] leading-snug text-slate-400">
          MVP — not validated for GxP use. Times shown in {localZone()}.
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 bg-brand-600 px-4 py-2 text-white">
          <select
            aria-label="Navigate"
            className="rounded bg-white/10 px-2 py-1 text-sm md:hidden"
            onChange={(e) => navigate(e.target.value)}
            value=""
          >
            <option value="" disabled>
              Menu
            </option>
            {items.map((i) => (
              <option key={i.to} value={i.to} className="text-slate-900">
                {i.label}
              </option>
            ))}
          </select>
          <div className="hidden text-sm text-slate-300 md:block">Smart cold chain monitoring</div>
          <div className="flex items-center gap-3">
            <NotificationBell />
            <div className="text-right text-sm leading-tight">
              <div className="font-medium">{user?.full_name}</div>
              <div className="text-xs text-slate-300">{user?.role.display_name}</div>
            </div>
            <Link to="/account" className="rounded-md px-2 py-1 text-xs text-slate-200 hover:bg-white/10">
              Account
            </Link>
            <button
              className="rounded-md bg-white/10 px-2 py-1 text-xs hover:bg-white/20"
              onClick={async () => {
                await logout();
                navigate("/login");
              }}
            >
              Sign out
            </button>
          </div>
        </header>
        <main className="flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
