# Hardware Integration Guide

How to connect a real temperature/humidity sensor or gateway to ColdChain Guardian. The device
simulator (`simulator/`) implements everything described here and is the reference client.

> **Calibration is physical.** The platform *records* calibration certificates and warns when
> calibration is due or overdue. It does not and cannot calibrate a sensor; calibration is done
> by a qualified laboratory or with a traceable reference instrument.

## 1. Requirements for a device

| Requirement | Why |
|---|---|
| MQTT 3.1.1 or 5 client with username/password authentication | the broker refuses anonymous clients |
| QoS 1 publishing, and a local buffer for readings that are not yet acknowledged (store-and-forward) | readings survive network outages; the broker acknowledgement (PUBACK) is the only signal that a reading arrived |
| Real-time clock synchronised to UTC (NTP, GNSS or gateway time) | readings are evaluated on the device timestamp `recorded_at` |
| A monotonically increasing `sequence` counter, kept across reboots if possible | duplicate detection and gap detection |
| A unique device ID (letters, digits, `_`, `-`; 2–64 characters) | it is the MQTT username and the identity in the topic |
| TLS (MQTT over TLS, port 8883) for any deployment outside a closed test network | the default broker listener is plain MQTT; see §7 |

## 2. Registering a device and issuing credentials

1. An **Administrator** registers the device: *Devices → Register device* (device ID, type,
   measurement interval, area, and **Simulated** unticked for real hardware).
2. *Device detail → Credentials → Issue credentials*. The platform generates a random MQTT
   password, creates a broker account for the device with an access-control list, and shows
   the password **once**:

   | Field | Example | Meaning |
   |---|---|---|
   | `mqtt_username` | `TEMP-001` | the device ID |
   | `mqtt_password` | *(random, shown once)* | store it in the device's secure configuration |
   | `telemetry_topic` | `coldchain/TEMP-001/telemetry` | where readings are published |
   | `status_topic` | `coldchain/TEMP-001/status` | heartbeats and Last-Will |

   Only an Argon2 hash and the last four characters are stored. Issuing new credentials
   revokes the previous password at the broker immediately (credential rotation). If the
   password is lost, issue new credentials.
3. Assign a **monitoring profile** to the device's area (*Sites & areas*). Readings from a
   device in an area without a profile are stored but marked *not evaluated*, and the
   dashboard shows the area as grey ("not monitored").

The broker ACL allows a device to publish only below `coldchain/{its own ID}/` and to
subscribe to nothing. The ingestion worker additionally rejects a reading whose `device_id`
does not match the topic owner or a sensor assigned to that gateway.

## 3. Topics

| Topic | Direction | Content |
|---|---|---|
| `coldchain/{device_id}/telemetry` | device → platform | one reading, or a batch of readings |
| `coldchain/{device_id}/status` | device → platform | heartbeat, and Last-Will "offline" message |

Publish telemetry with **QoS 1**, `retain = false`.

## 4. Telemetry payload (version 1)

UTF-8 JSON. One reading:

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

| Field | Type | Required | Rules |
|---|---|---|---|
| `device_id` | string | yes | must equal the MQTT username, or (gateway) a sensor assigned to the gateway |
| `sequence` | integer | yes | ≥ 0; incremented by 1 for every reading |
| `recorded_at` | string | yes | ISO-8601 **with timezone** (`Z` or `+hh:mm`); not more than 300 s in the future; not older than 30 days |
| `temperature_c` | number | one of temperature/humidity | −100 … 150 °C |
| `humidity_rh` | number | one of temperature/humidity | 0 … 100 %RH |
| `battery_percentage` | number | no | 0 … 100 |
| `signal_strength` | number | no | −150 … 0 dBm |
| `door_open` | boolean | no | door contact state |
| `simulated` | boolean | no | `true` marks the reading as simulated; never send `true` from real hardware |

Unknown fields are ignored. `NaN`/`Infinity` and strings in numeric fields are rejected.

**Batch** (for example after an outage, or from a gateway), up to 500 readings per message:

```json
{ "readings": [ { "device_id": "TEMP-001", "sequence": 10246, "...": "..." },
                { "device_id": "TEMP-001", "sequence": 10247, "...": "..." } ] }
```

Each reading in a batch is validated on its own; one invalid reading does not discard the
others.

### What happens to a message

| Situation | Result |
|---|---|
| valid, new | stored, evaluated against the profile in effect at `recorded_at` |
| exact duplicate (same `device_id`, `sequence`, `recorded_at`) — e.g. a QoS 1 redelivery | counted, not stored twice |
| invalid JSON, missing field, out-of-range value, wrong device | rejected, logged as a device event (*Device detail → Communication events*); nothing stored |
| `recorded_at` older than the newest stored reading (out of order) | stored and flagged; not evaluated in real time |
| received more than `late_reading_threshold_seconds` (default 120 s) after `recorded_at` | stored and flagged *late*; not evaluated in real time |
| `sequence` jumps by more than 1 | device event `sequence_gap`; a *missing readings* alert when the gap reaches the configured threshold |
| `sequence` lower than before with a newer `recorded_at` | device event `sequence_reset` (device reboot) |

Late and out-of-order readings are analysed **retrospectively** once the back-fill has settled
(default 30 s quiet period). A persistent violation found that way creates an excursion with
detection mode *retrospective* and a warning alert, so an excursion that happened during a
network outage is not lost, and old data never raises a "live" alarm.

## 5. Status messages, heartbeat and Last-Will

```json
{ "device_id": "TEMP-001", "status": "online", "recorded_at": "2026-12-05T05:30:00Z",
  "battery_percentage": 87, "signal_strength": -72, "firmware_version": "1.4.2",
  "buffered_readings": 0 }
```

* Publish `"status": "online"` after connecting and periodically (for example every
  measurement interval) as a heartbeat.
* Configure an MQTT **Last-Will** on the status topic:
  `{"device_id": "TEMP-001", "status": "offline", "reason": "connection lost"}` (QoS 1).
* A device is considered **offline** when nothing has been received for
  `offline_missed_intervals` × measurement interval (default 3 intervals, minimum 30 s), or
  for the per-device heartbeat timeout if one is set. A Last-Will marks it offline at once;
  the offline alert follows the same timeout so that a quick reconnect does not alarm.

## 6. Delivery guarantees — what the device must do

1. Write each new reading to a local persistent buffer **before** publishing it.
2. Publish with QoS 1 and delete the reading from the buffer only when the broker's PUBACK
   arrives.
3. After a reconnect, publish the buffered readings in order (single readings or batches of
   up to 500).
4. Never re-use a `sequence` number for a different measurement. A redelivered reading must be
   byte-for-byte the same measurement (same `sequence` and `recorded_at`).

The platform's ingestion worker uses a persistent MQTT session and acknowledges a message only
after it has been committed to the database, so a broker or database outage leads to
redelivery, not loss. (One gap remains: see [known limitations](known-limitations.md).)

Reference implementation: `simulator/outbox.py` (SQLite outbox) and `simulator/device_simulator.py`.

## 7. TLS (required outside a closed test network)

The shipped broker configuration (`infrastructure/mosquitto/mosquitto.conf`) has one plain
MQTT listener on port 1883, published on `127.0.0.1` by default (`MQTT_BIND`). Before devices
connect over any real network:

1. Obtain a server certificate for the broker host name (from your PKI or a public CA).
2. Add a TLS listener to `mosquitto.conf` and remove the plain listener from external use:

   ```
   listener 8883 0.0.0.0
   certfile /mosquitto/certs/server.crt
   keyfile  /mosquitto/certs/server.key
   cafile   /mosquitto/certs/ca.crt
   tls_version tlsv1.2
   ```

   Keep `listener 1883 127.0.0.1` only if internal services use it, mount the certificates
   read-only into the `mqtt` service, and publish port 8883 instead of 1883 in
   `docker-compose.yml`.
3. For the ingestion worker set `MQTT_TLS=true`, `MQTT_PORT=8883` and `MQTT_CA_FILE`.
4. Configure devices with the CA certificate and verify the server host name.

Client-certificate (mutual TLS) authentication is not part of the MVP; devices authenticate
with their per-device password over TLS.

## 8. Gateways

A gateway (device type *gateway*) publishes on its own topics for the sensors assigned to it.
Register the gateway, issue credentials to the gateway, then for each sensor choose
*Device detail → Edit details → Connection → Via gateway …*. Sensors behind a gateway have no
MQTT account of their own: moving a sensor behind a gateway revokes its own credentials (audited),
and credentials cannot be issued to it while it is behind a gateway.

* `coldchain/{gateway_id}/telemetry` with readings whose `device_id` is the **sensor's** ID;
* readings for sensors that are not assigned to the gateway are rejected;
* the gateway's own heartbeat/Last-Will go to `coldchain/{gateway_id}/status`. When a gateway
  goes offline, the offline alerts of its sensors say so.

Each sensor keeps its own `sequence` counter.

## 9. Testing a device without the UI

With credentials issued for `TEMP-001` (password in the variable `DEVICE_PW`):

```bash
mosquitto_pub -h localhost -p 1883 -u TEMP-001 -P "$DEVICE_PW" -q 1 -t coldchain/TEMP-001/telemetry \
  -m '{"device_id":"TEMP-001","sequence":1,"recorded_at":"2026-12-05T10:00:00Z","temperature_c":4.8}'
```

(Use the current UTC time for `recorded_at`.) The reading should appear under *Live
monitoring* within a few seconds. If it does not, check *Device detail → Communication
events* for a rejection reason, and see [troubleshooting](troubleshooting.md).

The simulator can drive the same flow interactively:

```bash
cd simulator
SIM_DEVICE_PASSWORD="$DEVICE_PW" python device_simulator.py run --device-id TEMP-001 \
  --host localhost --port 1883 --interval 10 --nominal-temp 5
```

Type a scenario name (`high_temperature`, `door_open`, `network_outage`, …) and press Enter to
change conditions; `python device_simulator.py scenarios` lists them.

## 10. Other protocols

BLE, LoRaWAN or Modbus sensors need a protocol gateway that converts their data into the
payload above and publishes it over MQTT. No such adapter is included in the MVP.
