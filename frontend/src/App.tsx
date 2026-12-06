import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Loading, Notice } from "./components/ui";
import { AccountPage } from "./pages/AccountPage";
import { AlertsPage } from "./pages/AlertsPage";
import { AuditPage } from "./pages/AuditPage";
import { CalibrationPage } from "./pages/CalibrationPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DeviceDetailPage } from "./pages/DeviceDetailPage";
import { DevicesPage } from "./pages/DevicesPage";
import { ExcursionDetailPage } from "./pages/ExcursionDetailPage";
import { ExcursionsPage } from "./pages/ExcursionsPage";
import { LoginPage } from "./pages/LoginPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import { ProfilesPage } from "./pages/ProfilesPage";
import { ReportsPage } from "./pages/ReportsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SimulatorPage } from "./pages/SimulatorPage";
import { SitesPage } from "./pages/SitesPage";
import { UsersPage } from "./pages/UsersPage";

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const location = useLocation();
  if (!ready) return <Loading label="Starting…" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (user.must_change_password && location.pathname !== "/account") return <Navigate to="/account" replace />;
  return <>{children}</>;
}

/** UI convenience only: the API enforces every permission independently. */
function Gate({ permission, children }: { permission: string; children: ReactNode }) {
  const { can } = useAuth();
  if (!can(permission)) return <Notice tone="red">You do not have permission to view this page ({permission}).</Notice>;
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<Gate permission="monitoring.view"><DashboardPage /></Gate>} />
        <Route path="monitoring" element={<Gate permission="monitoring.view"><MonitoringPage /></Gate>} />
        <Route path="alerts" element={<Gate permission="alert.view"><AlertsPage /></Gate>} />
        <Route path="alerts/:alertId" element={<Gate permission="alert.view"><AlertsPage /></Gate>} />
        <Route path="excursions" element={<Gate permission="excursion.view"><ExcursionsPage /></Gate>} />
        <Route path="excursions/:excursionId" element={<Gate permission="excursion.view"><ExcursionDetailPage /></Gate>} />
        <Route path="devices" element={<Gate permission="monitoring.view"><DevicesPage /></Gate>} />
        <Route path="devices/:deviceId" element={<Gate permission="monitoring.view"><DeviceDetailPage /></Gate>} />
        <Route path="sites" element={<Gate permission="monitoring.view"><SitesPage /></Gate>} />
        <Route path="profiles" element={<Gate permission="monitoring.view"><ProfilesPage /></Gate>} />
        <Route path="calibration" element={<Gate permission="calibration.view"><CalibrationPage /></Gate>} />
        <Route path="reports" element={<Gate permission="report.view"><ReportsPage /></Gate>} />
        <Route path="audit" element={<Gate permission="audit.view"><AuditPage /></Gate>} />
        <Route path="users" element={<Gate permission="user.manage"><UsersPage /></Gate>} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="simulator" element={<Gate permission="simulator.control"><SimulatorPage /></Gate>} />
        <Route path="account" element={<AccountPage />} />
        <Route path="*" element={<Notice tone="grey">Page not found.</Notice>} />
      </Route>
    </Routes>
  );
}
