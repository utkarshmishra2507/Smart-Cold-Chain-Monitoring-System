# Testing Guide

Four automated suites. All of them run against real components: the backend tests use a real
PostgreSQL database and (for the MQTT tests) a real Mosquitto broker; the end-to-end test drives
the real browser UI against the complete Docker Compose stack, with the simulator publishing over
MQTT.

| Suite | Tool | Tests | Needs |
|---|---|---|---|
| Backend unit + integration | pytest | 117 | Docker (temporary PostgreSQL and Mosquitto) |
| Simulator | pytest | 10 | Python only |
| Frontend unit + component | Vitest + Testing Library | 41 | Node.js only |
| End-to-end acceptance | Playwright | 12 tests covering the 18 acceptance steps | the running Compose stack |

The latest results are in the [final report](final-report.md).

## 1. Prerequisites (once)

```bash
python3 -m venv backend/.venv
```

```bash
backend/.venv/bin/pip install -r backend/requirements-dev.txt
```

```bash
(cd frontend && npm ci)
```

```bash
(cd e2e && npm ci)
```

The simulator's dependencies are a subset of the backend's, so its tests run in the backend
virtualenv. Playwright needs a Chromium build: `npx playwright install chromium` in `e2e/` if
none is installed.

## 2. Backend, simulator and frontend

```bash
./scripts/run-integration-tests.sh
```

The script starts a throw-away PostgreSQL 16 (`127.0.0.1:55432`, data in tmpfs) and a Mosquitto
broker built from `infrastructure/mosquitto` (`127.0.0.1:51883`) with random credentials, runs
pytest, removes both containers, then runs the simulator tests and the frontend typecheck,
tests and production build. Run one part with `backend`, `simulator` or `frontend` as the
argument.

Without Docker, the backend tests can use any PostgreSQL ≥ 14 you provide:

```bash
cd backend && TEST_DATABASE_URL=postgresql+psycopg://user:pw@host:5432/coldchain_test .venv/bin/python -m pytest -q
```

**The test database is dropped and recreated** (`DROP SCHEMA public CASCADE`) — never point
`TEST_DATABASE_URL` at a database you want to keep. Without the `MQTT_TEST_*` variables the
three real-broker tests are skipped and pytest reports them as skipped (not passed).

### What the backend tests cover

| File | Area |
|---|---|
| `test_thresholds.py` | pure excursion state machine: persistence delay, hysteresis, recovery delay, relapse, gaps, maintenance |
| `test_ingestion.py` | payload validation, duplicate suppression, spoofed/unknown/disabled devices, future/old timestamps, late and out-of-order data, sequence gaps/resets, gateway batches, heartbeat/Last-Will |
| `test_rules_alerts.py` | end-to-end rules through the real processor: excursions and recovery, spikes, low/high temperature and humidity, maintenance, alert de-duplication, battery, door, offline, escalation, retrospective (back-filled) excursions |
| `test_mqtt_integration.py` | real broker: end-to-end delivery; database outage → no ACK → redelivery without loss; wrong device password refused by the broker |
| `test_workflow_api.py` | excursion workflow over HTTP with segregation of duties (operator gets 403 on the quality decision), resolve preconditions, alert actions, per-user notifications |
| `test_rbac_sweep.py` | every route from the OpenAPI schema: requires authentication; viewer cannot mutate anything; operator cannot administer |
| `test_auth.py`, `test_users.py` | login, generic failures, lockout, rate limits, session revocation, password policy, forced change after reset, last-admin protection; no secrets in audit/log records |
| `test_config_bootstrap.py` | placeholder secrets refused at start-up, configuration errors never echo secret values, initial admin forced to change password in production |
| `test_devices.py`, `test_sites_profiles.py` | hierarchy, codes, audited edits, credentials (shown once, hashed, provisioned, rotated, revoked behind a gateway), delete-only-without-history, profile versioning and effective-time lookup |
| `test_monitoring_calibration.py` | dashboard colours from real state (grey ≠ green), chart series with gaps/limits/excursions, calibration records and due alerts |
| `test_reports_system.py`, `test_report_format.py` | every report type in JSON/CSV/PDF, simulated-data labelling, CSV formula-injection protection, permissions, settings audit, real system availability, simulator control unavailable/refusing real devices, PDF time axis |
| `test_audit.py` | hash chain valid after activity, UPDATE/DELETE rejected by the database, tampering detected |
| `test_notifications.py` | e-mail queue and dispatch with retries (in-memory SMTP double), runtime switch |

## 3. End-to-end acceptance test

The acceptance test creates its own users, site, profile and device with a random suffix, so it
can run repeatedly against the same stack. **It leaves its records in the database (they cannot
be deleted — the audit trail is append-only). Run it only against a development or validation
stack, never against production data.**

1. Start the stack with the simulator profile (default in `.env.example`):

   ```bash
   docker compose up -d --build
   ```

2. Run the test with the initial administrator's credentials from `.env`:

   ```bash
   cd e2e && set -a && . ../.env && set +a && E2E_BASE_URL=http://localhost:8080 E2E_ADMIN_USERNAME="$INITIAL_ADMIN_USERNAME" E2E_ADMIN_PASSWORD="$INITIAL_ADMIN_PASSWORD" npx playwright test
   ```

It takes about 1.5 minutes, most of it waiting for real excursion and recovery delays (20 s each
in the test profile). Screenshots and the downloaded reports are written to
`e2e/test-results/`; the HTML report to `e2e/playwright-report/`.

| Acceptance step | Test |
|---|---|
| 1–2 Admin signs in; creates an operator and a Quality Manager | `1-2` |
| 3 Site → facility → cold room | `3` |
| 4–5 Versioned monitoring profile, assigned to the room | `4-5` |
| 6 Simulated sensor registered | `6` |
| 7–8 Simulator streams normal readings; dashboard green "Normal" | `7-8` |
| 9 High temperature → critical alert, red "Excursion" tile, excursion record | `9` |
| 10 Operator signs in (forced password change; initial password rejected afterwards), acknowledges the alert | `10` |
| 11–12 Operator acknowledges the excursion, records investigation and a corrective action | `11-12` |
| 13–14 Cooling restored → "Recovered"; operator resolves; operator has no QA button **and the API returns 403** for the quality decision with the operator's token | `13-14` |
| 15–16 Quality Manager records "release with justification" and closes | `15-16` |
| 17 PDF and CSV reports downloaded; simulated-data labelling, excursion code and decision present | `17` |
| 18 Audit trail shows the workflow actions and report generation by the right users; hash chain intact; dashboard back to Normal; simulator stopped | `18` |

## 4. Manual checks worth doing on a new installation

* *Settings & system* shows the worker as connected and the real TimescaleDB / e-mail /
  simulator availability.
* Stop the worker (`docker compose stop worker`) for a minute while a simulated device runs,
  start it again, and confirm no readings are missing (persistent session, redelivery).
* Generate a PDF report and check the time zone and the simulated-data notice.
* Take a backup and restore it into a scratch database ([troubleshooting](troubleshooting.md#9-backups-and-restore)).
