# Troubleshooting and Operations

Commands assume the repository root and a `.env` created by `scripts/init-env.sh`.

## 1. First checks

```bash
docker compose ps
```

| Service | Healthy means |
|---|---|
| `db` | PostgreSQL accepts connections |
| `mqtt` | broker listening; dynamic security initialised |
| `migrate` | **exited with code 0** (one-shot: migrations, roles, initial admin) — `api` and `worker` wait for it |
| `api` | `GET /health` answers |
| `worker` | a heartbeat less than 45 s old **with MQTT connected** (`python -m app.cli worker-health`) |
| `web` | nginx answers `/healthz` |
| `simulator`, `mailpit` | only with the `simulator` / `mail` profiles |

```bash
docker compose logs --tail=100 api worker migrate mqtt
```

Backend logs are JSON lines; each HTTP request carries a `request_id`, which is also returned in
the `X-Request-ID` header and in the body of 500 errors. Passwords, tokens and device secrets are
never logged.

*Settings & system → System status* (Administrator) shows the worker heartbeat, MQTT connection,
TimescaleDB, e-mail and simulator availability as they really are.

## 2. Start-up problems

| Symptom | Cause and fix |
|---|---|
| `JWT_SECRET … run scripts/init-env.sh to create .env` from `docker compose` | no `.env`. Run `./scripts/init-env.sh`. |
| `migrate` exits with `invalid configuration: placeholder secret(s) from .env.example still in use: …` | `.env` was copied from `.env.example` without replacing the `change-me` values. Run `scripts/init-env.sh` (on a new installation), or set real random values for the settings named. The message names settings, never values. |
| `invalid configuration: JWT_SECRET: String should have at least 32 characters` | use a longer random secret. |
| `scripts/init-env.sh`: `.env already exists` | deliberate: it never overwrites secrets. See §8 before changing secrets of an installation that has already started. |
| `migrate` fails with `Cannot create initial administrator: …` | `INITIAL_ADMIN_PASSWORD` violates the password policy (≥ 12 characters, three character classes, not containing the user name, not a common password). |
| Log line `no active administrator exists and INITIAL_ADMIN_USERNAME/PASSWORD are not set` | set both in `.env` and run `docker compose up -d migrate` (or use §4 to reset an existing administrator). |
| `worker` unhealthy, log shows MQTT `not authorised` | ingestor credentials do not match the broker: restart `mqtt` (it re-applies the ingestor password from `.env` on every start), then `worker`. |
| UI shows **502 Bad Gateway** | `api` not running or not healthy — check `docker compose logs api`. (nginx re-resolves the API container address, so a recreated `api` container is found again within about 10 s.) |

## 3. The UI

* **Blank page / stale UI after an upgrade**: hard-reload; `index.html` is served with
  `Cache-Control: no-store`, assets are content-hashed.
* **"Your session has expired"**: tokens last `ACCESS_TOKEN_TTL_MINUTES` (default 8 h); logout,
  deactivation, role change or a password change by the user revoke sessions immediately.
* A button is missing: the role does not have the permission (see the role table in the
  [user manual](user-manual.md#1-roles)). The server would refuse the action anyway (403).
* `/api/v1/docs` is blank through the web server: expected, see
  [API documentation §4](api-documentation.md#4-interactive-documentation).

## 4. Sign-in problems and administrator recovery

* "Invalid username or password" is deliberately the same for unknown users and wrong passwords.
* After 5 consecutive failures the account is locked for 15 minutes; an administrator's
  *Reset password* also unlocks it.
* **No administrator can sign in** (password forgotten or all locked): set a temporary password
  from the server. The command reads it from standard input, so it is not stored in the shell
  history or visible in the process list; the user must change it at the next sign-in, sessions
  are revoked and the reset is audited (actor `cli`):

  ```bash
  read -rs -p "Temporary password: " PW && echo && printf '%s\n' "$PW" | docker compose exec -T api python -m app.cli reset-password --username admin --reason "administrator locked out" ; unset PW
  ```

## 5. A device does not deliver data

Work through these in order:

1. **Broker accepted the connection?** `docker compose logs mqtt | grep TEMP-001` — `not authorised`
   means wrong password or no credentials issued (issue new ones; the old password stops
   working the moment new credentials are issued). A *disabled* device is blocked at the broker.
2. **Right topic?** `coldchain/{device_id}/telemetry`, where `{device_id}` is exactly the MQTT
   user name. The broker ACL silently drops publications to other topics.
3. **Rejected by validation?** *Devices → (device) → Device events* lists every rejected message
   with the reason (invalid JSON, missing `sequence`, timestamp without time zone, value out of
   physical range, `device_id` not matching the topic owner, …).
4. **Timestamp in the future** (device clock ahead by more than 300 s) or **older than 30 days**
   → rejected. Fix the device clock (NTP).
5. **Readings stored but flagged *late* or *out of order*** → shown in the reading table, not
   evaluated in real time; evaluated retrospectively once back-fill settles (§6).
6. **Readings stored but status *not evaluated*, area grey** → no monitoring profile assigned to
   the area (*Sites & areas → Assign profile*).
7. Gateway sensors: the reading's `device_id` must be a sensor assigned to that gateway.

## 6. Monitoring behaviour that looks wrong but is intended

| Observation | Explanation |
|---|---|
| Value above the limit, but no excursion yet | the profile's **excursion delay** has not elapsed; the area shows amber ("Attention"). Short spikes never create excursions. |
| Value back in range, excursion still "Active" | recovery needs the value to be inside the limit **by the hysteresis margin** for the **recovery delay**. |
| Excursion marked *retrospective*, warning instead of critical alert | found in back-filled (late) data after an outage; detected after the settle period (default 30 s) plus up to 20 s for the next analysis run. |
| Device offline only after a while | offline = no message for `offline_missed_intervals` × interval (default 3, minimum 30 s) or the device's own timeout. After the worker (re)connects to the broker, offline detection waits 60 s (`CONNECTIVITY_GRACE_SECONDS`) so devices can deliver buffered data first. |
| No alerts for a device | it is in **maintenance** (readings stored, alerts suppressed) or **disabled**. |
| Excursion never disappears although it was a false alarm | excursions are never retracted automatically; close them through the workflow with an appropriate Quality decision ("no product affected"). |
| Chart line has holes | intentional: periods without data are never interpolated and are labelled "no data". |

## 7. Notifications and simulator

* **No e-mails**: check *System status → E-mail notifications*. "not configured" → set
  `SMTP_HOST` etc. in `.env` and recreate `api` and `worker`; "configured but disabled" → enable
  the runtime setting. With the `mail` profile, messages are visible in Mailpit at
  `http://localhost:8025` (development only). Failed deliveries are retried 5 times and then
  marked *failed*; check `docker compose logs worker`.
* **"Simulator unavailable"**: the `simulator` profile is not running, or `SIMULATOR_CONTROL_URL`
  / `SIMULATOR_CONTROL_TOKEN` are not set for `api`. Production `.env` files created with
  `init-env.sh --production` disable it on purpose.
* Simulated devices show no data after a restart of the `simulator` container: start them again
  on the *Simulator* page (new credentials are issued each time).

## 8. Changing secrets after the first start

| Secret | How |
|---|---|
| `JWT_SECRET` | change in `.env`, `docker compose up -d api worker` — all users are signed out. |
| `POSTGRES_PASSWORD` | only used when the database volume is first created. Change it in the database first: `docker compose exec db psql -U coldchain -d coldchain -c "\password coldchain"`, then in `.env`, then `docker compose up -d`. |
| `MQTT_INGESTOR_PASSWORD` | change in `.env`, `docker compose up -d mqtt worker` (re-applied on every broker start). |
| `MQTT_DYNSEC_ADMIN_PASSWORD` | only set when the broker's data volume is initialised. Change it with `mosquitto_ctrl … dynsec setClientPassword` using the old password, then in `.env`; or, on a development system only, delete the `mqtt-data` volume (all device credentials must then be issued again). |
| Device passwords | *Device detail → Issue credentials* (rotation). |
| `INITIAL_ADMIN_PASSWORD` | only used while no active administrator exists; remove it from `.env` after the first start. |

## 9. Backups and restore

Backups are logical PostgreSQL dumps of the whole database (readings, audit trail, users with
password hashes, configuration). Store them encrypted and off the host.

```bash
./scripts/backup-db.sh /path/to/backups
```

The script writes `coldchain-<db>-<UTC time>.dump` (`pg_dump -Fc`) with a `.sha256` checksum and
checks that the archive contains the audit table. `pg_dump` warnings about circular foreign keys
in TimescaleDB's own catalog are expected. Schedule it (cron/systemd timer) and test restores
regularly.

**Restore** (into an empty database of the same TimescaleDB and PostgreSQL major version — this
procedure was tested with `timescale/timescaledb:latest-pg16`):

1. Stop the writers: `docker compose stop api worker`.
2. Create an empty database (for a full replacement: stop everything, remove the `db-data`
   volume, `docker compose up -d db`).
3. Prepare TimescaleDB, restore, finish:

   ```bash
   docker compose exec -T db psql -U coldchain -d coldchain -c "CREATE EXTENSION IF NOT EXISTS timescaledb;" -c "SELECT timescaledb_pre_restore();"
   ```

   ```bash
   docker compose exec -T db pg_restore -U coldchain -d coldchain --no-owner < /path/to/backups/coldchain-coldchain-<time>.dump
   ```

   ```bash
   docker compose exec -T db psql -U coldchain -d coldchain -c "SELECT timescaledb_post_restore();"
   ```

   (Without TimescaleDB, skip the first and last command.)
4. Verify the audit trail of the restored data, then start the services:

   ```bash
   docker compose run --rm --no-deps api python -m app.cli verify-audit
   ```

   ```bash
   docker compose up -d
   ```

In the test restore, row counts matched the source, the readings table was again a hypertable,
the append-only triggers rejected UPDATE/DELETE, and the hash chain verified.

## 10. Audit trail reports "Hash chain broken"

The chain is recomputed from the stored events. A break means an event was changed or removed
outside the application (only possible with direct database superuser access, because the
application has no update path and triggers reject UPDATE/DELETE). Do not try to "repair" the
chain: preserve the database (take a backup), note the first invalid event ID shown, review who
had database access, and compare with the latest backup that verifies. Treat it as a data
integrity incident under your procedures.

## 11. Data growth

Readings and audit events are never deleted by the application. At a 60 s interval one sensor
produces about 525,000 readings per year. With TimescaleDB, readings are stored in time
chunks; compression and retention policies are not configured by the MVP. Monitor disk usage
of the `db-data` volume.

## 12. Resetting a development installation

```bash
docker compose down -v
```

This **deletes all data** (database, broker credentials, simulator buffers). Never run it on a
system whose records you need.
