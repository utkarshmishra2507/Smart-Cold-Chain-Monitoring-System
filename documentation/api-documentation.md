# API Documentation

REST API of ColdChain Guardian, version 0.1.0. The machine-readable contract is
[`openapi.json`](openapi.json) (OpenAPI 3.1, generated from the running code); the endpoint table
below is generated from the same route definitions, including the permission each route requires.

## 1. Conventions

| Topic | Rule |
|---|---|
| Base URL | `/api/v1` — through the bundled web server the API is same-origin with the UI: `http://localhost:8080/api/v1` |
| Format | JSON (UTF-8). Reports can also be CSV or PDF. |
| Time | all timestamps are ISO-8601 in UTC (`2026-12-05T10:00:00Z`); query parameters must include an offset or `Z` |
| Authentication | `Authorization: Bearer <access_token>` from `POST /auth/login` |
| Authorisation | every route checks a permission on the server (table below); hiding UI controls is not relied on |
| Reasons | configuration changes, credential issuance, device state changes, calibration corrections and user administration require a `reason` (stored in the audit trail) |
| Pagination | `GET /readings`, `/alerts`, `/excursions`, `/audit-events`, `/devices/{id}/events` return `{"items": [...], "total": n, "limit": n, "offset": n}` and accept `limit` / `offset` |
| Request ID | send `X-Request-ID` to correlate with server logs; it is echoed in every response |

### Errors

Every error has the same body:

```json
{ "detail": "only a Quality Manager may record quality decisions or close excursions",
  "code": "business_rule_violation" }
```

| HTTP | `code` | Meaning |
|---|---|---|
| 400 | `bad_request` | malformed request |
| 401 | `unauthorized` | no token, invalid/expired token, revoked session, inactive account (`WWW-Authenticate: Bearer`) |
| 403 | `forbidden` | authenticated but the role lacks the permission |
| 404 | `not_found` | entity does not exist |
| 409 | `conflict` | duplicate or referenced data (e.g. an existing device ID) |
| 422 | `business_rule_violation` or validation error | workflow rule violated (e.g. resolving an excursion that has not recovered), or request validation failed (FastAPI's standard `detail` list) |
| 429 | `rate_limited` | too many login attempts |
| 503 | `database_unavailable` / `service_unavailable` | database or a dependent service (broker provisioning, simulator) unavailable |
| 500 | `internal_error` | unexpected error; the body carries `request_id`, details are only in the server log |

## 2. Authentication

```bash
curl -s -X POST http://localhost:8080/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username": "operator1", "password": "…"}'
```

```json
{ "access_token": "eyJ…", "token_type": "bearer", "expires_at": "2026-12-05T18:00:00Z",
  "user": { "username": "operator1", "role": {"name": "operator", "...": "..."},
            "permissions": ["alert.acknowledge", "..."], "must_change_password": false } }
```

* The token is a signed JWT bound to a server-side session: `POST /auth/logout`, deactivating
  the user, or a password change by the user (other sessions) revoke it immediately.
* When `must_change_password` is `true` the client must call `POST /auth/change-password`
  (`current_password`, `new_password`) before anything else is useful.
* Failed logins return the same generic message for unknown users and wrong passwords; 5
  consecutive failures lock the account for 15 minutes; logins per client address are
  rate-limited.

## 3. Typical flows

**Read the dashboard model**

```bash
TOKEN=…   # from /auth/login
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8080/api/v1/monitoring/overview
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8080/api/v1/readings/series?device_id=1&from=2026-12-05T00:00:00Z&to=2026-12-05T12:00:00Z"
```

`/readings/series` returns time buckets (min/avg/max) for long ranges, explicit `gaps` where no
data exists, the `limits` of every profile version in effect during the range, and the
`excursions` overlapping it.

**Excursion workflow** (each step is a POST on `/excursions/{id}/…`):

| Step | Endpoint | Body | Permission |
|---|---|---|---|
| acknowledge | `/acknowledge` | `{"note": "…"}` | `excursion.acknowledge` |
| investigation | `/investigation` | `{"root_cause": "…", "investigation_notes": "…"}` | `excursion.investigate` |
| corrective action | `/corrective-actions` | `{"action_type": "corrective", "description": "…", "assigned_to_id": null, "due_date": null}` | `excursion.investigate` |
| resolve | `/resolve` | `{"summary": "…"}` | `excursion.resolve` |
| quality decision | `/quality-decision` | `{"decision": "release_with_justification", "justification": "…"}` | `excursion.quality_decision` **and** role Quality Manager |
| return | `/return-to-investigation` | `{"reason": "…"}` | as above |
| close | `/close` | `{"closure_notes": "…"}` | `excursion.close` **and** role Quality Manager |

`GET /excursions/{id}` includes `allowed_actions` — the steps the caller may perform now. It is a
UI hint; the server re-checks everything on each call.

**Reports**

`GET /reports/{type}` with `type` = `temperature`, `humidity`, `excursions`, `device-status` or
`audit`, and query parameters `format` (`json` | `csv` | `pdf`), `from`, `to`, `tz` (IANA name,
e.g. `Europe/Berlin`), `device_id`, `area_id`, `site_id`, and for the audit report `entity_type`,
`action`, `actor`. CSV/PDF are returned as attachments. Every generation is audited
(`report.generated`). The audit report additionally requires `audit.view`.

```bash
curl -s -H "Authorization: Bearer $TOKEN" -o temperature.pdf \
  "http://localhost:8080/api/v1/reports/temperature?device_id=1&from=2026-12-04T00:00:00Z&to=2026-12-05T00:00:00Z&format=pdf&tz=UTC"
```

CSV files start with `#`-prefixed header lines (title, generation time, user, filters, notes
such as "Contains SIMULATED data") followed by the data table. Cells that a spreadsheet would
interpret as formulas are prefixed with `'`.

**Audit trail integrity**: `GET /audit-events/verify` recomputes the SHA-256 hash chain and
returns `{"valid": true, "checked": n, "first_invalid_id": null, "problem": null}`.

## 4. Interactive documentation

The API serves `GET /api/v1/openapi.json`. The Swagger UI page at `/api/v1/docs` loads its
scripts from a public CDN, which the web server's Content-Security-Policy deliberately blocks;
through the bundled web server that page therefore stays blank. Open
[`openapi.json`](openapi.json) in any OpenAPI viewer instead, or run the API directly
(`uvicorn app.main:app`) during development.

## 5. Endpoints

`public` = no token; `authenticated` = any signed-in user; otherwise the permission(s) listed.
Permissions per role are listed in the [user manual](user-manual.md#1-roles) and defined in
`backend/app/security/permissions.py`.

### health

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/health` | liveness (process up) | public |
| GET | `/health/ready` | readiness (database reachable) | public |

### auth

| Method | Path | Purpose | Requires |
|---|---|---|---|
| POST | `/api/v1/auth/login` | login | public |
| POST | `/api/v1/auth/logout` | logout | authenticated |
| GET | `/api/v1/auth/me` | me | authenticated |
| POST | `/api/v1/auth/change-password` | change password | authenticated |

### users

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/roles` | list roles | authenticated |
| GET | `/api/v1/users/assignable` | assignable users | authenticated |
| GET | `/api/v1/users` | list users | `user.manage` |
| POST | `/api/v1/users` | create user | `user.manage` |
| GET | `/api/v1/users/{user_id}` | get user | `user.manage` |
| PATCH | `/api/v1/users/{user_id}` | update user | `user.manage` |
| POST | `/api/v1/users/{user_id}/deactivate` | deactivate user | `user.manage` |
| POST | `/api/v1/users/{user_id}/activate` | activate user | `user.manage` |
| POST | `/api/v1/users/{user_id}/reset-password` | reset password | `user.manage` |

### sites & facilities

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/hierarchy` | hierarchy | `monitoring.view` |
| GET | `/api/v1/sites` | list sites | `monitoring.view` |
| POST | `/api/v1/sites` | create site | `site.manage` |
| GET | `/api/v1/sites/{site_id}` | get site | `monitoring.view` |
| PATCH | `/api/v1/sites/{site_id}` | update site | `site.manage` |
| GET | `/api/v1/facilities` | list facilities | `monitoring.view` |
| POST | `/api/v1/facilities` | create facility | `site.manage` |
| PATCH | `/api/v1/facilities/{facility_id}` | update facility | `site.manage` |
| GET | `/api/v1/areas` | list areas | `monitoring.view` |
| POST | `/api/v1/areas` | create area | `site.manage` |
| GET | `/api/v1/areas/{area_id}` | get area | `monitoring.view` |
| PATCH | `/api/v1/areas/{area_id}` | update area | `site.manage` |
| GET | `/api/v1/areas/{area_id}/profile-assignments` | area assignments | `monitoring.view` |
| POST | `/api/v1/areas/{area_id}/profile-assignments` | assign profile | `profile.manage` |

### monitoring profiles

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/profiles` | list profiles | `monitoring.view` |
| POST | `/api/v1/profiles` | create profile | `profile.manage` |
| GET | `/api/v1/profiles/{profile_id}` | get profile | `monitoring.view` |
| PATCH | `/api/v1/profiles/{profile_id}` | update profile | `profile.manage` |
| GET | `/api/v1/profiles/{profile_id}/versions` | list versions | `monitoring.view` |
| POST | `/api/v1/profiles/{profile_id}/versions` | add version | `profile.manage` |

### devices

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/devices` | list devices | `monitoring.view` |
| POST | `/api/v1/devices` | register device | `device.manage` |
| GET | `/api/v1/devices/{device_id}` | get device | `monitoring.view` |
| PATCH | `/api/v1/devices/{device_id}` | update device | `device.manage` |
| POST | `/api/v1/devices/{device_id}/assign` | assign device | `device.manage` |
| POST | `/api/v1/devices/{device_id}/admin-state` | set admin state | `device.manage` |
| DELETE | `/api/v1/devices/{device_id}` | delete device | `device.manage` |
| POST | `/api/v1/devices/{device_id}/credentials` | issue credentials | `device.credentials` |
| GET | `/api/v1/devices/{device_id}/events` | device events | `monitoring.view` |

### monitoring

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/monitoring/summary` | summary | `monitoring.view` |
| GET | `/api/v1/monitoring/overview` | overview | `monitoring.view` |
| GET | `/api/v1/readings/series` | series | `monitoring.view` |
| GET | `/api/v1/readings` | list readings | `monitoring.view` |

### alerts

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/alerts` | list alerts | `alert.view` |
| GET | `/api/v1/alerts/counts` | alert counts | `alert.view` |
| GET | `/api/v1/alerts/{alert_id}` | get alert | `alert.view` |
| POST | `/api/v1/alerts/{alert_id}/acknowledge` | acknowledge | `alert.acknowledge` |
| POST | `/api/v1/alerts/{alert_id}/assign` | assign | `alert.acknowledge` |
| POST | `/api/v1/alerts/{alert_id}/resolve` | resolve | `alert.resolve` |
| GET | `/api/v1/notifications` | my notifications | authenticated |
| POST | `/api/v1/notifications/{notification_id}/read` | mark read | authenticated |
| POST | `/api/v1/notifications/read-all` | mark all read | authenticated |

### excursions

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/excursions` | list excursions | `excursion.view` |
| GET | `/api/v1/excursions/{excursion_id}` | get excursion | `excursion.view` |
| POST | `/api/v1/excursions/{excursion_id}/acknowledge` | acknowledge | `excursion.acknowledge` |
| POST | `/api/v1/excursions/{excursion_id}/investigation` | record investigation | `excursion.investigate` |
| POST | `/api/v1/excursions/{excursion_id}/corrective-actions` | add corrective action | `excursion.investigate` |
| POST | `/api/v1/excursions/corrective-actions/{action_id}` | update corrective action | `excursion.investigate` |
| POST | `/api/v1/excursions/{excursion_id}/resolve` | resolve | `excursion.resolve` |
| POST | `/api/v1/excursions/{excursion_id}/quality-decision` | quality decision | `excursion.quality_decision` |
| POST | `/api/v1/excursions/{excursion_id}/return-to-investigation` | return to investigation | `excursion.quality_decision` |
| POST | `/api/v1/excursions/{excursion_id}/close` | close | `excursion.close` |

### calibration

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/calibration` | calibration overview | `calibration.view` |
| GET | `/api/v1/devices/{device_id}/calibration-records` | device records | `calibration.view` |
| POST | `/api/v1/devices/{device_id}/calibration-records` | create record | `calibration.manage` |
| PATCH | `/api/v1/calibration-records/{record_id}` | correct record | `calibration.manage` |

### reports

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/reports` | report catalogue | `report.view` |
| GET | `/api/v1/reports/{report_type}` | generate report | `report.view` |

### audit

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/audit-events` | list audit events | `audit.view` |
| GET | `/api/v1/audit-events/verify` | verify | `audit.view` |

### system

| Method | Path | Purpose | Requires |
|---|---|---|---|
| GET | `/api/v1/settings` | get settings values | authenticated |
| PUT | `/api/v1/settings` | update settings | `settings.manage` |
| GET | `/api/v1/system/info` | system info | authenticated |
| GET | `/api/v1/simulator` | simulator status | `simulator.control` |
| POST | `/api/v1/simulator/devices/{device_id}/start` | simulator start | `simulator.control` |
| POST | `/api/v1/simulator/devices/{device_id}/scenario` | simulator scenario | `simulator.control` |
| POST | `/api/v1/simulator/devices/{device_id}/stop` | simulator stop | `simulator.control` |
