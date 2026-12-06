/** Friendly aliases over the types generated from the backend OpenAPI schema (npm run gen:api). */
import type { components } from "./schema";

type S = components["schemas"];

export type Me = S["MeOut"];
export type LoginResponse = S["LoginOut"];
export type User = S["UserOut"];
export type Role = S["RoleOut"];
export type RoleName = S["RoleName"];
export type Assignee = S["AssigneeOut"];

export type Site = S["SiteOut"];
export type Facility = S["FacilityOut"];
export type Area = S["AreaOut"];
export type SiteNode = S["SiteNode"];
export type FacilityType = S["FacilityType"];
export type AreaType = S["AreaType"];
export type Assignment = S["AssignmentOut"];

export type Profile = S["ProfileOut"];
export type ProfileVersion = S["ProfileVersionOut"];
export type ProfileLimits = S["ProfileLimits"];

export type Device = S["DeviceOut"];
export type DeviceType = S["DeviceType"];
export type DeviceEvent = S["DeviceEventOut"];
export type DeviceDisplayStatus = S["DeviceDisplayStatus"];
export type AdminState = S["AdminState"];
export type Credential = S["CredentialOut"];

export type Alert = S["AlertOut"];
export type AlertCounts = S["AlertCounts"];
export type AlertSeverity = S["AlertSeverity"];
export type AlertStatus = S["AlertStatus"];
export type AlertCategory = S["AlertCategory"];
export type NotificationList = S["NotificationList"];

export type Excursion = S["ExcursionOut"];
export type ExcursionDetail = S["ExcursionDetailOut"];
export type ExcursionStatus = S["ExcursionStatus"];
export type QualityDecision = S["QualityDecision"];
export type CorrectiveActionType = S["CorrectiveActionType"];

export type Calibration = S["CalibrationOut"];
export type CalibrationOverview = S["CalibrationOverviewOut"];
export type CalibrationStatus = S["CalibrationStatus"];

export type Overview = S["OverviewOut"];
export type AreaTile = S["AreaTileOut"];
export type DeviceTile = S["DeviceTileOut"];
export type Series = S["SeriesOut"];
export type Reading = S["ReadingOut"];
export type AuditEvent = S["AuditEventOut"];
export type AuditVerify = S["AuditVerifyOut"];

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

/** Shapes of endpoints that return free-form dictionaries. */
export interface Summary {
  generated_at: string;
  devices: Record<string, number>;
  alerts: { active_critical: number; active_warning: number; unacknowledged: number };
  excursions: { active: number; open_investigations: number; awaiting_quality_review: number };
  calibration: Record<string, number>;
  areas: { total: number; green: number; amber: number; red: number; grey: number };
}

export interface SettingItem {
  key: string;
  value: string | number | boolean;
  default: string | number | boolean;
  description: string;
  type: "int" | "str" | "bool";
  minimum: number | null;
  maximum: number | null;
}

export interface SystemInfo {
  application: string;
  version: string;
  environment: string;
  server_time: string;
  worker: { status: "running" | "stale" | "unknown"; last_seen_at: string | null; details: Record<string, unknown> | null };
  mqtt: { host: string; port: number; tls: boolean; device_authentication: string; topic_pattern: string };
  database: { timescaledb: string | null; sensor_readings_hypertable: boolean };
  email: { configured: boolean; enabled: boolean };
  sms: { configured: boolean; note: string };
  simulator: { configured: boolean };
  compliance_notice: string;
}

export interface SimulatorDevice {
  device_id: string;
  scenario: string;
  running: boolean;
  connected: boolean;
  buffered_readings: number;
  readings_generated: number;
  interval_seconds: number;
  battery_percentage: number;
  last_reading: Record<string, unknown> | null;
  last_error: string | null;
  started_at: string | null;
}

export interface SimulatorStatus {
  available: boolean;
  reason: string | null;
  devices: SimulatorDevice[];
  scenarios: Array<{ name: string; description?: string }>;
}

export interface ReportPreview {
  report_type: string;
  title: string;
  generated_at: string;
  generated_by: string;
  timezone: string;
  filters: Record<string, unknown>;
  summary: Array<{ label: string; value: string }>;
  notes: string[];
  contains_simulated: boolean;
  columns: Array<{ key: string; header: string; kind: string }>;
  rows: Array<Record<string, unknown>>;
  total_rows: number;
  truncated: boolean;
}
