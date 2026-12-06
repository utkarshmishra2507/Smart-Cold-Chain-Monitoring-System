# Known Limitations

ColdChain Guardian is an MVP. This page lists what it does not do, behaviours that are
deliberately conservative, and what has not been verified. Read it before relying on the
system for anything beyond evaluation.

## 1. Regulatory status

* **Not validated, not certified.** The system has not been validated for GxP use and is not
  certified or claimed compliant under 21 CFR Part 11, EU GMP Annex 11 or any GDP guideline.
  Computerised-system validation (URS, risk assessment, IQ/OQ/PQ) would be the user's
  responsibility before regulated use.
* **No electronic signatures.** The Quality decision is recorded with the signed-in user,
  time, decision and justification, but without re-authentication or a signature
  manifestation as Part 11 §11.50/§11.200 would require.
* **Tamper-evident, not tamper-proof.** The audit trail is append-only in the application,
  UPDATE/DELETE are rejected by database triggers, and a SHA-256 hash chain makes changes
  detectable. A database superuser can still disable triggers and rewrite data; the chain
  would reveal it on verification unless the whole chain were recomputed. There is no external
  anchoring of the chain (e.g. to a write-once store or a timestamping authority).
* **No product decisions.** The system never classifies product as safe or unsafe;
  disposition is always a documented human decision.
* **Calibration is recorded, not performed.** The application stores certificates and due
  dates; it does not calibrate or correct sensor values.

## 2. Monitoring behaviour

* **First-boot message loss.** Telemetry published *before the ingestion worker has subscribed
  for the very first time* (the broker has no persistent session for it yet) is not queued.
  Compose starts the worker before the simulator; real devices should be connected after the
  stack is up. After the first subscription the broker queues messages during worker or
  database outages (verified: an 18 s worker stop and a 15 s database outage lost nothing).
* **Single worker process.** Ingestion, rules engine and schedulers run in exactly one
  `worker` container. There is no leader election or partitioning; running two workers would
  duplicate processing. A worker outage delays detection (messages are queued, not lost).
* **Offline detection grace.** After the worker (re)connects to the broker, offline detection
  waits 60 s (`CONNECTIVITY_GRACE_SECONDS`) so devices can deliver buffered data.
* **Delayed detection from late data.** Excursions found in back-filled data are detected
  after the settle period (default 30 s) plus up to one analysis interval (20 s).
* **Excursions are never retracted automatically**, even if later-arriving data would have
  shown a shorter violation; they are closed through the workflow.
* **Device clocks are trusted** within the accepted window (up to 300 s in the future, up to
  30 days in the past). Liveness uses the server receive time.
* **Escalation** goes to all Quality Managers and Administrators; there are no on-call
  schedules, escalation chains or acknowledgement by phone.
* **SMS / WhatsApp / voice notifications are not implemented** (shown as "Not available").
  Only in-app and e-mail notifications exist.
* E-mail addresses at special-use domains such as `.local`, `.test` or `localhost` are refused
  by validation.

## 3. Security and deployment

* **No TLS out of the box.** The bundled web server listens on HTTP and the broker on plain
  MQTT, both bound to `127.0.0.1` by default. TLS termination for the UI/API and an MQTT TLS
  listener must be added before exposing either to a network ([hardware guide §7](hardware-integration.md#7-tls-required-outside-a-closed-test-network)).
* **Device authentication** is per-device username/password over MQTT; client-certificate
  (mutual TLS) authentication is not implemented.
* **Login rate limiting is per API process** (in memory). Account lockout is stored in the
  database and applies across processes, but per-address throttling would not be shared if
  several API replicas were run.
* The access token is held in the browser's `sessionStorage`; the Content-Security-Policy
  (no inline or third-party scripts) is the main defence against token theft by XSS.
* The broker entrypoint passes the dynamic-security admin password to `mosquitto_ctrl` as a
  command-line argument inside the broker container (visible to processes in that container).
* `timescale/timescaledb:latest-pg16` and `axllent/mailpit:latest` are not pinned to a digest;
  pin them for reproducible production deployments.
* **Single organisation.** The data model has an `organizations` table, but there is no
  multi-tenant isolation.
* The interactive Swagger UI is blocked by the Content-Security-Policy when accessed through the
  web server; `openapi.json` is provided instead.

## 4. Data and reports

* **No retention, compression or archiving policies.** Readings and audit events grow without
  bound; TimescaleDB compression is not configured.
* The PDF report prints at most 1,500 data rows (CSV has the complete data, up to 200,000 rows
  per report); larger ranges must be split.
* The UI shows times in UTC; reports can use any IANA time zone.
* Backups are logical dumps run on demand (`scripts/backup-db.sh`); there is no scheduled
  backup, point-in-time recovery or replication.

## 5. Simulator

* The simulator control service keeps running devices in memory: after a restart of the
  `simulator` container, simulated devices must be started again from the *Simulator* page.
* Simulated data is labelled everywhere (UI badge, `is_simulated` on every reading, report
  notices) and must never be used as evidence of storage conditions.
* The simulator models conditions with a simple first-order thermal model; it is meant for
  demonstrations, training and testing alarm logic, not for predicting real equipment.

## 6. Not verified

* **No real sensor hardware** has been connected; integration was tested with the simulator,
  which uses the same MQTT path, authentication and payloads as a real device.
* No load or soak testing (number of devices, long-running stability, database size over
  months).
* End-to-end tests ran in Chromium only; other browsers and an accessibility audit have not
  been tested.
* The end-to-end acceptance test covers temperature; humidity excursions are covered by the
  backend tests only.
* In the development environment used to build this MVP, outbound TLS is intercepted by a
  proxy, so the container images were built with derived Dockerfiles that add that proxy's CA
  certificate. The shipped Dockerfiles themselves were not built unchanged there; they contain
  no environment-specific settings.
* The frontend is delivered as one JavaScript bundle of about 825 KB (≈ 237 KB gzip); there is
  no code splitting.
