# ColdChain Guardian

Smart cold-chain monitoring for fixed storage locations — pharmaceutical refrigerators,
freezers, cold rooms and warehouse zones. IoT sensors publish temperature and humidity over
MQTT; the platform stores every reading immutably, evaluates it against versioned monitoring
profiles, raises alerts, and documents every excursion from detection through investigation
and corrective action to a Quality Manager's decision.

> **MVP — not validated for GxP use.** The system records environmental conditions; it does
> not decide whether any product is safe or unsafe, and it does not calibrate sensors. It is not
> certified under 21 CFR Part 11 or EU GMP Annex 11, and its audit trail is tamper-evident, not
> tamper-proof. See [known limitations](documentation/known-limitations.md).

## Features

* **Sites → facilities → storage areas**, with sensors and gateways assigned to areas.
* **MQTT ingestion** (Mosquitto, per-device credentials and ACLs): validation, duplicate
  suppression, sequence-gap and reboot detection, late/out-of-order handling with retrospective
  analysis, store-and-forward friendly (QoS 1, persistent session, ACK after commit).
* **Versioned monitoring profiles**: limits, hysteresis, excursion and recovery delays; every
  reading is evaluated with the version in effect when it was recorded.
* **Dashboard** with green / amber / red / grey area status (grey = not monitored, never shown as
  green), and charts that show limits, excursion periods and data gaps without interpolation.
* **Alerts**: excursions, offline sensors/gateways, low battery, door open, missing readings,
  calibration due/overdue — de-duplicated, with acknowledgement, assignment and escalation;
  in-app and e-mail notifications.
* **Excursion workflow**: acknowledge → investigate → corrective actions → resolve → Quality
  decision → close. **Only a Quality Manager** can record the product-disposition decision and
  close (enforced on the server).
* **Calibration records** with due/overdue tracking.
* **Reports** (temperature, humidity, excursions, device status, audit trail) as preview, CSV
  and PDF, built from stored records, with simulated-data labelling.
* **Audit trail**: append-only (database triggers), SHA-256 hash chain with verification.
* **RBAC**: Administrator, Operator, Quality Manager, Viewer.
* **Device simulator** with scenarios (cooling failure, door open, network outage, …) using the
  same MQTT path and authentication as real hardware.

## Architecture

```
sensors / simulator ──MQTT──► Mosquitto ──► worker (ingestion, rules, alerts, schedulers) ──► PostgreSQL
                                                                                    ▲          (+TimescaleDB)
browser ──► web (nginx: React app + /api proxy) ──► api (FastAPI) ─────────────────┘
```

Backend: Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2, Alembic, Paho MQTT, ReportLab.
Frontend: React 19, Vite, TypeScript, Tailwind CSS, Recharts. Database: PostgreSQL 16,
TimescaleDB optional. Deployment: Docker Compose. Details: [architecture](documentation/architecture.md),
[database design and ER diagram](documentation/database-design.md).

## Quick start (local)

Requirements: Docker with Compose v2.

```bash
./scripts/init-env.sh
```

```bash
docker compose up -d --build
```

`init-env.sh` creates `.env` (mode 600) with random secrets for the database, JWT signing, the
broker and the initial administrator. Copying `.env.example` by hand is possible, but the
application refuses to start while any `change-me` placeholder is left.

Open <http://localhost:8080> and sign in as `admin` with the generated password:

```bash
grep INITIAL_ADMIN_PASSWORD .env
```

Then remove `INITIAL_ADMIN_PASSWORD` from `.env` (it is only used while no administrator
exists). To see the system working without hardware: create a site, facility and area, a
monitoring profile, assign it to the area, register a device with *Simulated* ticked, and start
it on the *Simulator* page. `SEED_SAMPLE_DATA=true` creates illustrative sites, areas, profiles
and simulated sensors (no readings) on first start.

| URL | Service |
|---|---|
| http://localhost:8080 | web UI and API (`/api/v1`) |
| localhost:1883 | MQTT for devices (plain MQTT, bound to 127.0.0.1 by default) |
| http://localhost:8025 | Mailpit (development e-mail sink, `mail` profile) |

## Production deployment checklist

1. `./scripts/init-env.sh --production` (no simulator, no Mailpit, `ENVIRONMENT=production`:
   the initial administrator must change the password at first sign-in).
2. Put TLS in front of the web service (reverse proxy or load balancer, add HSTS) before setting
   `WEB_BIND=0.0.0.0`; set `FRONTEND_BASE_URL` to the public URL.
3. Add an MQTT TLS listener and certificates before setting `MQTT_BIND=0.0.0.0`
   ([hardware guide §7](documentation/hardware-integration.md#7-tls-required-outside-a-closed-test-network)).
4. Configure SMTP (`SMTP_*`) for e-mail notifications.
5. Pin the `timescale/timescaledb` image to a digest; schedule `scripts/backup-db.sh` and test a
   restore ([backups and restore](documentation/troubleshooting.md#9-backups-and-restore)).
6. Validate the system against your own requirements before any regulated use.

## Repository layout

```
backend/          FastAPI app (app/), Alembic migrations, pytest suite (tests/)
frontend/         React + Vite + TypeScript app, Vitest tests, nginx config
simulator/        device simulator (CLI + control service), store-and-forward outbox, tests
e2e/              Playwright end-to-end acceptance test
infrastructure/   Mosquitto image (dynamic security) and configuration
scripts/          init-env.sh, backup-db.sh, run-integration-tests.sh
documentation/    architecture, database, API (+ openapi.json), hardware, user manual,
                  testing, troubleshooting, known limitations, final report
docker-compose.yml, .env.example
```

## Tests

```bash
./scripts/run-integration-tests.sh
```

Runs the backend tests against a temporary PostgreSQL and a real Mosquitto broker, the
simulator tests, and the frontend typecheck, tests and build. The Playwright acceptance test
runs against the Compose stack — see the [testing guide](documentation/testing.md). Latest
results: [final report](documentation/final-report.md).

## Documentation

| Document | For |
|---|---|
| [User manual](documentation/user-manual.md) | all users, by role |
| [Hardware integration](documentation/hardware-integration.md) | connecting real sensors and gateways |
| [API documentation](documentation/api-documentation.md) and [openapi.json](documentation/openapi.json) | integrators |
| [Architecture](documentation/architecture.md), [database design](documentation/database-design.md) | developers |
| [Testing](documentation/testing.md) | developers, validation |
| [Troubleshooting and operations](documentation/troubleshooting.md) | administrators |
| [Known limitations](documentation/known-limitations.md) | everyone, before relying on the system |
| [Final report](documentation/final-report.md) | delivery summary and test results |

## Security notes

* No credentials are shipped: all secrets come from `.env`, which is git-ignored; placeholders
  are refused at start-up; configuration errors never print secret values.
* Passwords are hashed with Argon2id; device secrets are shown once and stored hashed.
* Every API route checks permissions on the server; the UI only hides what a role cannot use.
* Report security issues privately to the maintainers rather than in public issues.
