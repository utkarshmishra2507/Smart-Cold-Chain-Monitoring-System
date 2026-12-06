# Final Report — ColdChain Guardian MVP

Date: 2026-12-05 · Version 0.1.0

## 1. Summary

The MVP implements a full fixed-location cold-chain monitoring loop: simulated or real sensors
publish over authenticated MQTT, every reading is stored immutably, readings are evaluated
against versioned profiles with persistence and hysteresis, and alerts and excursions are
raised and worked through an investigation workflow. Only a Quality Manager can record the
product-disposition decision and close an excursion; the server enforces this. Reports, the
audit trail and calibration records are built from real database records. All four automated
suites pass, including a browser-driven end-to-end test of the 18 acceptance steps against
the complete Docker Compose stack.

The system is **not validated for GxP use and not certified under 21 CFR Part 11**; its audit
trail is tamper-evident, not tamper-proof. See [known limitations](known-limitations.md).

## 2. Test results (final run, 2026-12-05, on the delivered code)

| Suite | Command | Result |
|---|---|---|
| Backend (pytest, real PostgreSQL 16 and real Mosquitto 2 with dynamic security) | `./scripts/run-integration-tests.sh backend` | **117 passed**, 0 failed, 0 skipped (62.9 s) |
| Simulator (pytest) | `./scripts/run-integration-tests.sh simulator` | **10 passed** |
| Frontend typecheck | `npm run typecheck` | passed |
| Frontend unit and component tests (Vitest) | `npm test` | **41 passed** in 7 files |
| Frontend production build | `npm run build` | passed (JS 825 KB, 237 KB gzip) |
| End-to-end acceptance (Playwright, Chromium) against the Compose stack (TimescaleDB, Mosquitto, API, worker, simulator, nginx) | `npx playwright test` | **12 passed** (1.4 min), covering acceptance steps 1–18 |

The only warnings are two deprecation notices from third-party libraries (FastAPI telemetry
import, Starlette test client). The E2E suite ran on four successive builds during the final
phase, against the same stack, and passed each time.

Also verified by hand in the final phase:

* **Backup and restore**: `scripts/backup-db.sh` against the running stack, then a restore
  into a fresh TimescaleDB container using the documented procedure. Row counts matched, the
  readings table was again a hypertable, UPDATE and DELETE were rejected by the append-only
  triggers, and `verify-audit` reported the hash chain valid (178 of 178 events).
* **Start-up refusal**: the backend refuses `.env.example` placeholder secrets and names the
  settings without printing their values.
* **Visual checks**: E2E screenshots (dashboard Normal/Excursion, excursion detail through
  closure, audit verification), the generated PDF report, and the device edit dialog.

## 3. Defects found by testing and fixed

| Found by | Defect | Fix |
|---|---|---|
| E2E | After the API container was recreated, nginx kept the old container IP → **502** | nginx re-resolves through Docker DNS (`resolver` plus a variable `proxy_pass`) |
| E2E | Changing the password: the 204 response was treated as a failure, so a forced change never completed | the 204 is handled as success; session refreshed; 2 regression tests |
| Component test | Modal focus jumped to the close button on every render; typing a space closed it | focus effect runs only when the modal opens |
| Visual check | The device readings table called `/readings` without its required range → 422 | explicit 30-day window |
| Visual check | Chart x-axis had a single tick; isolated readings (between gaps) were invisible | aligned time ticks; dots for isolated points |
| Visual check | PDF chart axis showed fractions of an hour ("0.002"); "Generated" printed twice for UTC | clock-time axis aligned to the report time zone; UTC shown once; 4 unit tests |
| Visual check | PDF chart drew the time before the device was registered as "no data", inconsistent with the completeness figure | chart starts at the later of the period start and device registration |
| Visual check | Chart labels "No data" and the excursion code overlapped, or were clipped at the plot edge | excursion codes at the top and "No data" at the bottom, anchored inside the plot; 2 unit tests |
| Compose run | The worker inherited the API's HTTP healthcheck and was always unhealthy | dedicated `worker-health` command (heartbeat with MQTT connected) |
| Script run | `run-integration-tests.sh` exited immediately: `tr \| head` → SIGPIPE under `pipefail` | the random helper runs without pipefail |
| Script run | `backup-db.sh` reported a complete backup as incomplete (same SIGPIPE pattern with `grep -q`) | listing captured before grep; `ENV_FILE` option added |
| Security review | `.env.example` placeholder secrets (known JWT key and passwords) were accepted at start-up | start-up refuses any `change-me` value; 3 tests |
| Security review | Configuration errors printed secret values (pydantic echoes input values) | errors name settings only, original exception suppressed; tested |
| Security review | The initial administrator was never required to change the bootstrap password | required in production; test |
| Documentation review | Gateway assignment existed only in the API; a sensor moved behind a gateway kept its own MQTT account | *Connection* selector in the device edit dialog; moving a sensor behind a gateway revokes its own credentials (audited); backend and component tests |
| Documentation review | No recovery path when no administrator can sign in | `python -m app.cli reset-password` (password via stdin, forced change, sessions revoked, audited); test |
| Shell use | `ORGANIZATION_NAME` with spaces broke `set -a; . .env` | value quoted in `.env.example` |

Defects found and fixed by the backend test suite in earlier phases (rules engine, ingestion and
workflow edge cases) are not listed individually; the tests that found them remain in the suite.

## 4. Deliverables

| Requirement | Where |
|---|---|
| Backend (FastAPI, SQLAlchemy, Pydantic, Alembic, Paho MQTT) | `backend/app` |
| Database migrations (PostgreSQL, TimescaleDB optional) | `backend/migrations/versions` (3 revisions) |
| Frontend (React, Vite, TypeScript, Tailwind, Recharts) | `frontend/` |
| MQTT broker with per-device authentication | `infrastructure/mosquitto` |
| Device simulator with store-and-forward and scenarios | `simulator/` |
| Docker Compose, environment-based configuration | `docker-compose.yml`, `.env.example`, `scripts/init-env.sh` |
| Tests: backend, simulator, frontend, integration, E2E | `backend/tests`, `simulator/tests`, `frontend/src/**/*.test.ts(x)`, `scripts/run-integration-tests.sh`, `e2e/` |
| Documentation | `README.md`, `documentation/`: architecture, database design with ER diagram, API (+ `openapi.json`, 82 operations), hardware integration, user manual, testing, troubleshooting (with backup/restore), known limitations, this report |

## 5. How the safety requirements are met

| Requirement | Implementation |
|---|---|
| No hard-coded production credentials; safe development admin from the environment | `init-env.sh` generates random secrets; bootstrap admin from `INITIAL_ADMIN_*`, only while no admin exists; placeholders refused; production forces a password change |
| No passwords or device secrets in source code or logs | secrets only in `.env`; Argon2id hashes; device secret shown once; config errors redacted; audit records contain no secrets (tested) |
| Backend role-based authorisation | permission dependency on every route; RBAC sweep test over all 82 operations; QA-only decision double-checked in the service layer |
| No unauthorised quality-release decision | operator receives 403 from the API (backend test and E2E); administrators cannot decide either (backend test) |
| No automatic safe/unsafe determination | the system records conditions only; decisions are human, with justification; disclaimer on every excursion page and on the temperature, humidity and excursion reports |
| No fake functionality | SMS/WhatsApp shown as "Not available"; the simulator page shows "unavailable" when not deployed (tested); system status reports real availability |
| Simulated data never presented as real | `is_simulated` on every reading; badges in the UI; report notices "CONTAINS SIMULATED DATA — not evidence" |
| No claim of calibrating sensors | calibration records only; stated in the UI and documentation |
| No claim of Part 11 certification or tamper-proofing | stated as not validated, not certified, and tamper-evident only |
| Test results not faked | every number in §2 comes from the final runs listed |

## 6. Judgement calls

* **Administrators cannot record quality decisions.** Segregation of duties is strict: only the
  Quality Manager role can decide and close, not merely "anyone with enough rights".
* **Initial administrator in development** keeps the `.env` password (no forced change), so that
  local work and the automated E2E test can sign in; in production a change is forced.
* **Excursions are never retracted automatically**; a false alarm is closed through the workflow
  with a documented decision such as "no product affected".
* **Grey is never green**: an area with an offline sensor or without a profile is "Not
  monitored", not "Normal".
* **CSP over convenience**: the API's Swagger UI (CDN scripts) is blocked by the web server's
  Content-Security-Policy; `openapi.json` is shipped instead.

## 7. Recommended next steps

1. TLS for the web UI and MQTT (and optionally device client certificates) before any networked
   deployment.
2. Validation activities for regulated use: requirements traceability, risk assessment,
   IQ/OQ/PQ, and electronic signatures with re-authentication for Quality decisions.
3. Connect and qualify a real sensor model; run a multi-week soak test with realistic device
   counts.
4. Retention and compression policies (TimescaleDB), scheduled backups with off-site copies.
5. Worker high availability (leader election or partitioned consumers).
6. Additional notification channels (SMS/voice) and on-call escalation chains.
