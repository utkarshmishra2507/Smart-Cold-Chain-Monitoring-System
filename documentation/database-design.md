# Database Design

PostgreSQL 16 (TimescaleDB optional). All timestamps are `timestamptz` and stored in UTC.
Schema changes are managed exclusively with Alembic (`backend/migrations`).

## 1. ER diagram

```mermaid
erDiagram
    organizations ||--o{ sites : has
    sites ||--o{ facilities : has
    facilities ||--o{ monitored_areas : has
    monitored_areas ||--o{ devices : "hosts"
    devices ||--o{ devices : "gateway of"
    monitored_areas ||--o{ profile_assignments : "assigned"
    monitoring_profiles ||--o{ monitoring_profile_versions : "versions"
    monitoring_profiles ||--o{ profile_assignments : "used by"

    roles ||--o{ users : "role"
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : "granted by"
    users ||--o{ user_sessions : has

    devices ||--|| device_status : "current state"
    devices ||--o{ device_rule_states : "rule state per metric"
    devices ||--o{ device_credentials : "MQTT credentials"
    devices ||--o{ device_events : "communication history"
    devices ||--o{ sensor_readings : produces
    monitoring_profile_versions ||--o{ sensor_readings : "evaluated with"

    devices ||--o{ excursions : "has"
    monitored_areas ||--o{ excursions : "location snapshot"
    excursions ||--o{ alerts : "raises"
    devices ||--o{ alerts : "has"
    excursions ||--o{ corrective_actions : has
    devices ||--o{ calibration_records : has

    alerts ||--o{ notifications : "notifies"
    users ||--o{ notifications : receives
    users ||--o{ audit_events : "performs"
```

## 2. Tables

| Table | Purpose | Key constraints / indexes |
|---|---|---|
| `organizations` | top of hierarchy (single org in v1, multi-tenant ready) | `code` unique |
| `sites` | physical site | `code` unique, FK organization |
| `facilities` | warehouse / building within a site | `code` unique, FK site |
| `monitored_areas` | refrigerator, freezer, cold room, zone… | `code` unique, FK facility |
| `roles`, `permissions`, `role_permissions` | RBAC catalogue | `name`/`code` unique, composite PK |
| `users` | accounts (Argon2id hashes) | `username` unique, `email` unique, FK role |
| `user_sessions` | server-side token sessions (`jti`) for logout/revocation | PK uuid, idx user_id |
| `monitoring_profiles` | named environmental profile | `name` unique |
| `monitoring_profile_versions` | immutable versioned limits, effective date, reason | unique (`profile_id`,`version`), idx (`profile_id`,`effective_from`) |
| `profile_assignments` | which profile applies to which area and when | partial unique (`area_id`) where `effective_to IS NULL` |
| `devices` | registered sensors and gateways | `device_uid` unique, FK area, FK gateway (self) |
| `device_credentials` | MQTT credentials (Argon2 hash only) | partial unique (`device_id`) where `revoked_at IS NULL` |
| `device_status` | current connectivity/last values (1:1) | PK `device_id` |
| `device_rule_states` | rules-engine state per (device, metric) | PK (`device_id`,`metric`) |
| `device_events` | communication history: online/offline, LWT, gaps, rejections | idx (`device_id`,`occurred_at`) |
| `sensor_readings` | immutable measurements | PK (`id`,`recorded_at`), **unique (`device_id`,`sequence`,`recorded_at`)**, idx (`device_id`,`recorded_at`), (`area_id`,`recorded_at`); UPDATE/DELETE blocked by trigger; hypertable when TimescaleDB available |
| `excursions` | excursion events + investigation + QA decision | `code` unique, idx (`device_id`,`started_at`), (`status`) |
| `corrective_actions` | actions per excursion | FK excursion |
| `alerts` | alerts with acknowledgement/assignment/resolution | `code` unique, partial unique (`dedup_key`) where `status <> 'resolved'` |
| `notifications` | in-app and email notifications | idx (`user_id`,`read_at`), (`channel`,`delivery_status`) |
| `calibration_records` | calibration certificates/results | idx (`device_id`,`calibrated_on`) |
| `audit_events` | append-only audit trail with SHA-256 hash chain | idx (`entity_type`,`entity_id`), (`occurred_at`); UPDATE/DELETE blocked by trigger |
| `system_settings` | runtime-tunable settings (audited) | PK `key` |

## 3. Integrity rules

* **No silent overwrite of measurements**: `sensor_readings` has no update path in the
  application and a database trigger rejects `UPDATE`/`DELETE`.
* **Duplicate suppression**: `INSERT … ON CONFLICT (device_id, sequence, recorded_at) DO NOTHING`.
* **Location history**: readings, excursions and alerts store `area_id` (and excursions/alerts
  `site_id`) at the time of the event, so reassigning a device does not rewrite history.
* **Threshold history**: profile versions are never updated; a change creates a new version
  with `effective_from`, `reason`, and creator. Readings reference the version used.
* **Devices with history are never hard-deleted**: they are disabled (`admin_state = disabled`).
  Only a device registered by mistake — no readings, alerts, excursions, calibration records or
  child sensors — can be deleted, and the deletion is audited.
* **Audit trail**: every state-changing service call writes an `audit_events` row in the same
  transaction. Each row stores `prev_hash` and `hash = SHA256(prev_hash ‖ canonical_json(row))`;
  `GET /api/v1/audit-events/verify` recomputes the chain. Inserts are serialised with a
  transaction-level advisory lock.

## 4. TimescaleDB

The initial migration checks `pg_available_extensions`. If `timescaledb` is available and
`TIMESCALEDB_ENABLED=true`, it creates the extension and converts `sensor_readings` into a
hypertable on `recorded_at`. All unique indexes on the table include `recorded_at`, so the
same schema works on plain PostgreSQL. No query depends on TimescaleDB functions
(`date_bin` from core PostgreSQL is used for bucketing).

## 5. Backup

See [Backups and restore](troubleshooting.md#9-backups-and-restore) — `pg_dump` logical
backups via `scripts/backup-db.sh`, plus restore instructions.
