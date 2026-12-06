# ColdChain Guardian — Architecture

This document describes the architecture of the ColdChain Guardian MVP: a fixed-location
cold-chain monitoring platform for pharmaceutical refrigerators, freezers, cold rooms and
warehouses.

## 1. Goals and non-goals

**Goals (MVP)**

* Receive temperature/humidity telemetry from IoT sensors (simulated or real) over MQTT.
* Store every valid measurement immutably, with device-recorded and server-received timestamps.
* Evaluate readings against versioned, auditable monitoring profiles.
* Detect excursions using persistence (delay) and hysteresis, generate alerts, and drive a
  controlled investigation → corrective action → quality decision → closure workflow.
* Track device connectivity, battery, door state and calibration.
* Produce CSV/PDF reports from real database records and keep an audit trail.

**Non-goals (deliberately excluded from v1)** — vehicle/GPS tracking, shipments, QR
traceability, predictive analytics, mobile app, ERP integration, multi-tenant SaaS. The
design leaves room for these (see §9) without implementing them.

## 2. Runtime topology

```
 ┌───────────────────────┐        ┌────────────────────────────┐
 │ Sensor / Gateway      │ MQTT   │ Mosquitto broker            │
 │ (simulator or real HW)├───────►│ - per-device credentials    │
 │ - local SQLite outbox │ QoS 1  │ - per-device ACL (dynsec)   │
 └───────────────────────┘        │ - persistence (QoS1 queue)  │
                                  └──────────────┬─────────────┘
                                                 │ subscribe coldchain/+/telemetry, /status
                                                 ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ worker  (python -m app.worker)                                    │
 │  ├─ MQTT consumer (Paho, persistent session, manual ACK)           │
 │  ├─ TelemetryProcessor: validate → authorise publisher → dedupe     │
 │  │                       → store reading → update device_status     │
 │  ├─ RulesEngine: per-device/per-metric state machine → excursions   │
 │  │                → alerts → notifications                         │
 │  └─ Scheduler: connectivity monitor, retrospective analysis,        │
 │                calibration checks, alert escalation, email sender   │
 └──────────────────────────────┬───────────────────────────────────┘
                                │ SQLAlchemy (psycopg 3)
                                ▼
                     ┌──────────────────────┐
                     │ PostgreSQL 16         │
                     │ (+ TimescaleDB opt.)  │
                     └──────────┬───────────┘
                                │
 ┌──────────────────────────────┴───────────┐        ┌─────────────────────────┐
 │ api  (FastAPI, uvicorn)                   │◄──────►│ simulator control API    │
 │  routers → services → models              │ HTTP   │ (internal network only)  │
 │  auth (JWT + server-side sessions), RBAC  │        └─────────────────────────┘
 │  reports (CSV/PDF), audit, provisioning ──┼──► Mosquitto $CONTROL/dynamic-security
 └──────────────────────────────┬───────────┘
                                │ /api (same origin through nginx)
                                ▼
                     ┌──────────────────────┐
                     │ web (nginx + React)   │
                     └──────────────────────┘
```

Docker Compose services: `db`, `mqtt`, `migrate` (one-shot: Alembic migrations, then
`python -m app.cli bootstrap` for roles, permissions and the initial administrator), `api`,
`worker`, `web`, and the optional profiles `simulator` (device simulator control service) and
`mail` (Mailpit, a local SMTP sink for e-mail notifications).

### Why a separate worker process?

Telemetry ingestion and time-based monitors must keep running independently of HTTP traffic
and must not be duplicated when the API is scaled. The worker is a single process per
deployment (see known limitations for HA). The API never consumes MQTT telemetry; it only
talks to the broker's dynamic-security control topic to provision device credentials.

## 3. Layering and responsibilities

```
backend/app/
  core/       configuration (env), structured logging, error types, time helpers
  database/   SQLAlchemy engine/session, declarative base, naming conventions
  models/     ORM models (tables) — no business logic
  schemas/    Pydantic request/response models (API contract)
  security/   password hashing, JWT/session tokens, permission catalogue, FastAPI deps,
              login rate limiting
  services/   business logic (sites, devices, profiles, alerts, excursions, calibration,
              audit, notifications, users, monitoring read models, settings, reports
              and their CSV/PDF renderers, simulator control client)
  iot/        telemetry payload schema, TelemetryProcessor, MQTT consumer, broker
              provisioning (dynsec), topic helpers
  rules/      pure threshold evaluation, rule state machine, connectivity monitor,
              device-condition checks, calibration checks, retrospective analysis,
              escalation
  api/        thin FastAPI routers: parse → authorise → call service → serialise
  worker.py   worker process entry point (MQTT + scheduler)
  cli.py      management commands (bootstrap, seed-sample, verify-audit, worker-health,
              reset-password)
  main.py     FastAPI application factory
```

Rules:

* Route handlers contain no business logic — they call services.
* Services own transactions boundaries via the session passed in; every state-changing
  service writes an audit event in the **same transaction** as the change.
* Pure rule evaluation (`rules/thresholds.py`) has no DB access and is unit tested directly.
* The frontend never decides security; it hides controls for UX only. The backend enforces
  every permission.

## 4. Device communication

### 4.1 Topics

| Topic | Direction | Purpose |
|---|---|---|
| `coldchain/{client_id}/telemetry` | device → platform | one reading object, or a batch `{"readings": [...]}` |
| `coldchain/{client_id}/status` | device → platform | heartbeat / Last-Will (`"status": "offline"`) |

`client_id` is the MQTT username the publisher authenticated with (device ID or gateway ID).
The broker ACL lets a device publish **only** below `coldchain/{its_own_id}/`. The ingestor
additionally checks that every reading's `device_id` equals the topic owner or is a sensor
assigned to that gateway.

### 4.2 Telemetry payload (v1)

```json
{
  "device_id": "TEMP-001",
  "sequence": 10245,
  "recorded_at": "2026-12-05T05:30:00Z",
  "temperature_c": 4.6,
  "humidity_rh": 51.8,
  "battery_percentage": 87,
  "signal_strength": -72,
  "door_open": false
}
```

Validation: `device_id` pattern, non-negative integer `sequence`, timezone-aware ISO-8601
`recorded_at` (not more than `MAX_FUTURE_SKEW_SECONDS` in the future and not older than
`MAX_READING_AGE_DAYS`), physical ranges (temperature −100…150 °C, humidity 0…100 %RH,
battery 0…100, signal −150…0 dBm). Invalid messages are rejected, logged and recorded as
device communication events — never stored as measurements.

### 4.3 Delivery semantics

* Publishers use QoS 1 and keep readings in a local outbox until the broker acknowledges
  them (store-and-forward, reference implementation in `simulator/outbox.py`).
* The ingestor uses a persistent session (`clean_session=False`, fixed client id) and
  **manual acknowledgement**: a message is ACKed only after its database transaction commits.
  If the database is unavailable the ingestor stops acknowledging and reconnects, so the broker
  redelivers the message.
* Idempotency: `UNIQUE (device_id, sequence, recorded_at)` + `ON CONFLICT DO NOTHING`.
  Redelivered duplicates are counted, not stored twice.

### 4.4 Timeliness classification

| Flag | Condition | Effect |
|---|---|---|
| `is_out_of_order` | `recorded_at` ≤ latest stored `recorded_at` for the device | stored; not evaluated in real time |
| `is_late` | `received_at − recorded_at` > late threshold | stored; not evaluated in real time |
| sequence gap | `sequence > last_sequence + 1` | device event `sequence_gap`; missing-data alert when large |
| sequence reset | `sequence < last_sequence` with newer `recorded_at` | device event `sequence_reset` (reboot) |

Late/out-of-order readings mark a *retrospective analysis window* on the device. When the
backfill has settled, the worker re-scans that window and, if a persistent violation is found
that is not already covered by an excursion, creates an excursion with
`detection_mode = retrospective` and a warning alert. Old packets therefore never raise a
"live" alarm, but excursions hidden by a connectivity outage are not lost.

## 5. Rules engine

For each device and metric (temperature, humidity) the engine keeps a persisted state:

```
          violation                 duration ≥ delay
 NORMAL ───────────► PENDING ─────────────────────────► EXCURSION ──┐
   ▲   back in range   │                                   ▲        │ back inside limits
   └───────────────────┘                                   │        ▼ (with hysteresis)
   ▲                                       violates again  │   RECOVERING
   └───────────────────────────────────────────────────────┴────────┘
                         recovered for ≥ recovery delay → excursion.condition = recovered
```

* **Persistence:** an excursion starts only after the limit is violated continuously for the
  profile's `excursion_delay_seconds` (measured on device timestamps).
* **Hysteresis:** to count as recovered, the value must be inside the limits by at least the
  hysteresis band (e.g. ≤ 8.0 − 0.3 °C for a high excursion).
* **Recovery delay:** the value must stay recovered for `recovery_delay_seconds`.
* Profiles are versioned; the version effective at the reading's `recorded_at` is used and
  recorded on the reading and on the excursion.
* Devices in `maintenance` keep storing readings but excursions/alerts are suppressed.

Other conditions are evaluated by the worker scheduler: connectivity (heartbeat timeout),
gateway offline, low battery (with hysteresis), door open longer than profile limit,
calibration due/overdue, and missing readings (sequence gaps).

## 6. Alerts, notifications and escalation

* One *open* alert per condition (`dedup_key`, enforced by a partial unique index). A
  recurring condition increments `occurrence_count` instead of creating a new alert →
  no notification flooding.
* Alert status: `open → acknowledged → resolved`; `is_active` tracks whether the underlying
  condition is still present. Info-level alerts auto-resolve when cleared.
* Notifications: in-app (always) and email (when SMTP is configured). Critical alerts not
  acknowledged within `alert_escalation_minutes` are escalated (escalation level + new
  notifications to quality managers and administrators). SMS/WhatsApp can be added as new
  notification channels without changing alert logic.

## 7. Excursion workflow

```
open ─ack→ acknowledged ─investigation→ under_investigation ─resolve→ resolved ─QA decision+close→ closed
                       condition: active ──(rules engine)──► recovered
```

* "Recovered" is the environmental condition, tracked independently from the workflow.
* `resolve` (operator) requires a root cause, at least one corrective action and a recovered
  condition. Recording the quality decision and closing require the `quality_manager` role
  (segregation of duties; administrators cannot release).
* The system never decides product disposition; the quality manager records a decision and
  justification.

## 8. Security

* Argon2id password hashing, password policy, login rate limiting and account lockout.
* JWT access tokens bound to a server-side session row (`jti`) — logout and deactivation
  revoke immediately.
* Role-based permissions enforced by FastAPI dependencies on every route.
* Device authentication at the broker (dynsec per-device clients + ACL) and publisher
  authorisation in the ingestor. Device secrets are generated server-side, shown once and
  stored only as Argon2 hashes.
* Secrets only from environment variables; `scripts/init-env.sh` generates random values.
* CORS restricted to configured origins; generic error responses; structured JSON logs that
  never contain passwords or device secrets.
* Production transport must use MQTT over TLS (port 8883) — see hardware-integration.md.

## 9. Extension points (future, not implemented)

| Future feature | Extension point |
|---|---|
| Vehicles / shipments / GPS | new `assets`/`shipments` modules; readings already carry `area_id` snapshot and can gain `shipment_id`; telemetry schema is versioned |
| BLE / LoRaWAN / Modbus | add protocol adapters that publish the same normalised telemetry into `TelemetryProcessor` |
| Product/batch traceability, exposure passport | link excursions to `batches`; excursion stats already computed per event |
| SMS/WhatsApp | new notification channel dispatcher |
| Multi-tenant SaaS | `organizations` table already exists; add tenant scoping to queries |
| Predictive analytics | read-only consumers of `sensor_readings` (TimescaleDB continuous aggregates) |

## 10. Technical risks and mitigations

| Risk | Mitigation |
|---|---|
| Broker credential provisioning fails | provisioning is synchronous; credential issuance is rolled back with a clear error; `MQTT_DEVICE_AUTH_MODE=none` for constrained dev setups |
| Device clock skew | future-timestamp rejection; liveness uses server receive time |
| DB outage while telemetry arrives | manual ACK + persistent session → broker redelivery |
| Alarm flooding from noisy sensors | persistence delay, hysteresis, recovery delay, alert dedup |
| Large time ranges in charts | server-side bucketing with `date_bin` (min/avg/max per bucket) |
| Single worker process | documented; leader election / partitioned consumers in a later version |
