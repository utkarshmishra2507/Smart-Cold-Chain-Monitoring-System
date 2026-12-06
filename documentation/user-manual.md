# User Manual

ColdChain Guardian monitors temperature and humidity in fixed storage locations (refrigerators,
freezers, cold rooms, warehouse zones), raises alerts, and documents the handling of every
excursion up to a Quality decision.

> **What the system does not do.** It records environmental conditions. It does **not** decide
> whether any product is safe or unsafe — product disposition is a documented decision by an
> authorised Quality Manager, based on stability data and your procedures. It does not
> calibrate sensors; it records calibration certificates. This MVP has not been validated for
> GxP use and is not certified under 21 CFR Part 11 or EU GMP Annex 11.

All times in the interface are shown in UTC (the footer of the side bar says so); reports can be
generated in another time zone.

## 1. Roles

| Capability | Viewer | Operator | Quality Manager | Administrator |
|---|:-:|:-:|:-:|:-:|
| Dashboard, live monitoring, alerts, excursions, calibration status, reports | ✔ | ✔ | ✔ | ✔ |
| Acknowledge, assign and resolve alerts | | ✔ | ✔ (acknowledge/assign/resolve) | ✔ |
| Acknowledge excursions, record investigation, add corrective actions | | ✔ | ✔ | ✔ |
| Resolve excursions (send to QA review) | | ✔ | | ✔ |
| **Record the quality decision, return to investigation, close excursions** | | | **✔ only** | |
| Record calibration certificates | | | ✔ | ✔ |
| Audit trail | | | ✔ | ✔ |
| Users, sites/areas, devices, credentials, profiles, settings, simulator | | | | ✔ |

Segregation of duties: only a Quality Manager can record a product-disposition decision or close
an excursion — not an Administrator, not an Operator. The server enforces every permission; menu
entries and buttons that a role cannot use are hidden only for convenience.

## 2. Signing in

* Sign in with the user name and password issued by your administrator. A new account, or one
  whose password was reset, must choose a new password at the first sign-in.
* Passwords: at least 12 characters, with at least three of lowercase, uppercase, digit and
  symbol, and not containing the user name.
* After 5 consecutive failed attempts the account is locked for 15 minutes. Too many attempts
  from one address are also throttled.
* *Account* (top right) lets you change your password; your other sessions are then signed out.
* Sessions expire after 8 hours by default; *Sign out* ends the session on the server.

## 3. Dashboard

One tile per storage area, refreshed every 10 seconds, with the summary counters above.

| Colour | Label | Meaning |
|---|---|---|
| green | **Normal** | monitored, all sensors within limits |
| amber | **Attention** | out of range but not yet an excursion (persistence delay running), recovering, or a device warning (low battery, weak signal, door open, one of several sensors offline) |
| red | **Excursion** | an excursion is active in this area |
| grey | **Not monitored** | no sensor, no monitoring profile assigned, all sensors offline/disabled, or in maintenance |

Grey is never shown as green: an area whose sensor is offline is not "fine", it is unknown. The
reasons are listed in each tile. Readings from the simulator carry a **SIMULATED** badge
everywhere they appear.

## 4. Live monitoring

Choose a sensor to see its current values and a chart for the last hour, 24 hours, 7 days or a
custom range:

* the blue line is the measured value (averaged per time bucket for long ranges);
* red lines are the limits **of the profile version in effect at that time**; a note appears
  when the limits changed inside the range;
* red shading marks excursion periods;
* grey bands labelled *no data* are periods without readings — the line is never drawn across
  a gap.

*Devices → (device)* additionally shows the reading table (with *late* and *out of order*
flags), communication events, credentials and calibration records.

## 5. Alerts

Alerts are raised for: temperature/humidity excursions, sensor or gateway offline, low battery,
door open too long, missing readings, calibration due/overdue. A recurring condition increments
the occurrence count of the open alert instead of creating a new one.

Open an alert to:

* **Acknowledge** — with an optional note; unacknowledged critical alerts are escalated after
  15 minutes (configurable) to Quality Managers and Administrators;
* **Save assignment** — assign it to a user;
* **Resolve** — with a note, once the condition has cleared (the button is disabled while the
  condition is still active).

Excursion alerts are handled through the excursion workflow instead (link in the alert).
Notifications appear under the bell icon; e-mail is sent as well when SMTP is configured.

## 6. Excursion workflow

An **excursion** starts when a value stays outside the profile limits for longer than the
profile's excursion delay. Short spikes therefore do not create excursions. It is *recovered*
when the value has been back inside the limits (by the hysteresis margin) for the recovery
delay. The environmental condition (*active* / *recovered*) is tracked separately from the
workflow status:

```
Detected → Acknowledged → Investigation → Awaiting QA review → Closed
```

| Step | Who | Button | Requirement |
|---|---|---|---|
| Acknowledge | Operator / QA / Admin | **Acknowledge** | optional note |
| Investigate | Operator / QA / Admin | **Record investigation** | root cause, notes |
| Corrective actions | Operator / QA / Admin | **Add corrective action** | type (immediate, corrective, preventive), description, optional assignee and due date |
| Resolve | Operator / Admin | **Resolve & send to QA review** | condition recovered, a root cause, and at least one corrective action that is not cancelled |
| Quality decision | **Quality Manager only** | **Record quality decision** | decision and justification (≥ 10 characters) |
| Return | Quality Manager | **Return to investigation** | reason |
| Close | **Quality Manager only** | **Close excursion** | a quality decision, condition recovered |

Quality decisions available: *release – no impact*, *release with justification*, *quarantine
pending assessment*, *reject and destroy*, *no product affected*, *other*. The system offers
these as documentation choices only; it never proposes or derives one.

Excursions detected from back-filled data (after a network outage) are marked *retrospective*.
The excursion page shows the readings around the event, the profile version in effect, the
timeline from the audit trail, and the related alerts. Excursions are never deleted or
retracted automatically.

## 7. Sites, areas and monitoring profiles (Administrator)

* *Sites & areas*: **Add site**, **Add facility**, **Add area** (type: refrigerator, vaccine
  refrigerator, freezer, ultra-low freezer, cold room, warehouse zone, laboratory, other).
* *Monitoring profiles*: **New profile** with temperature (and optionally humidity) limits,
  hysteresis, excursion delay, recovery delay and door-open limit. **Change limits** creates a
  new *version* with an effective date and a mandatory reason; earlier versions are kept and
  still apply to earlier readings. **History** lists the versions.
* *Sites & areas → Assign profile* links a profile to an area from a given time; **History**
  shows previous assignments.

Every change asks for a reason and is written to the audit trail.

## 8. Devices (Administrator)

* **Register device**: device ID (e.g. `TEMP-001`), type, measurement interval, area, and
  *Simulated* for simulator devices.
* *Device detail → Credentials → Issue credentials*: the MQTT password is shown **once**. Issue
  again to rotate (the old password stops working immediately).
* *Edit details*: name, interval, offline timeout, firmware, notes, and for sensors the
  *Connection* (direct or via a gateway).
* *Move to another area*: readings keep the area they were recorded in.
* *Change state*: **Maintenance** stores readings but suppresses alerts; **Disabled** stops
  monitoring and blocks the device at the broker. A device with an active excursion can only
  go to maintenance until the excursion has recovered.
* *Delete*: only for a device registered by mistake (no readings, alerts, excursions or
  calibration records); otherwise disable it.

See the [hardware integration guide](hardware-integration.md) to connect a real sensor.

## 9. Calibration (Quality Manager, Administrator)

*Calibration* lists every sensor with its status — *valid*, *due soon* (30 days, configurable),
*overdue*, *not calibrated*. On the device page add a calibration record: date, due date,
provider, certificate reference, result (pass, fail, adjusted), accuracy, notes. Corrections to
a record require a reason and are audited. The application records certificates; the
calibration itself is performed outside the system.

## 10. Reports

*Reports*: choose the report (temperature history, humidity history, excursions, device status,
audit trail), the filters and the time zone, then **Preview**, **Download CSV** or **Download
PDF**. Reports are built from the stored records at the time of generation and state who
generated them, when, with which filters, and whether they contain simulated data ("CONTAINS
SIMULATED DATA — not evidence"). Every report generation is audited. The PDF prints at most
1,500 data rows; use CSV for the complete data set.

## 11. Audit trail (Quality Manager, Administrator)

Every change — logins, user changes, configuration, device credentials, alerts, every
excursion step, calibration records, settings, report generation — is recorded with time,
actor, previous and new values and reason. Filter by date, entity, action, actor or text.
**Verify hash chain** recomputes the SHA-256 chain over all events and reports either
"Hash chain intact" or the first event where it is broken. Audit events cannot be changed or
deleted through the application, and the database rejects updates and deletes. (A database
superuser could still alter data: the chain makes such changes detectable, not impossible.)

## 12. Users (Administrator)

**Add user** (user name, name, e-mail, role, initial password — the user must change it at first
sign-in), **Edit** (role, name, e-mail), **Reset password**, **Deactivate / Activate**.
Deactivation ends the user's sessions immediately. Users are never deleted, so the audit trail
keeps its references.

## 13. Settings & system (Administrator)

*Monitoring settings*: low-battery threshold, calibration "due soon" days, alert escalation
minutes, missed intervals before offline, late-reading threshold, missing-readings alert
threshold, weak-signal threshold, retrospective settle time, report time zone, e-mail
notifications on/off. Each change needs a reason and is audited.

*System status* shows the database, MQTT ingestion worker (last heartbeat), e-mail and simulator
availability as they really are; unavailable features are shown as unavailable.

## 14. Device simulator (Administrator; development and validation only)

*Simulator* lists devices registered as *Simulated*. **Start** issues fresh credentials and
starts publishing; **Apply scenario** switches conditions (normal, high/low temperature,
high/low humidity, door open, temperature spike, battery drain, intermittent radio, network
outage, offline); **Stop** stops the device. Real devices cannot be simulated. Simulated data
is labelled as such in every screen and report and must not be used as evidence of storage
conditions. When the simulator service is not deployed the page says "Simulator unavailable".
