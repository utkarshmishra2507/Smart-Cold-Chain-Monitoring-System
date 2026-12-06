"""ColdChain Guardian IoT sensor simulator.

Each simulated device is an independent MQTT client authenticated with its own credentials
(exactly like real hardware). Readings go through a local store-and-forward outbox and are
published with QoS 1; heartbeats go to the status topic and a Last-Will message announces
unexpected disconnection.

Usage (single device, interactive):

    export SIM_DEVICE_PASSWORD='<secret shown once when credentials were issued>'
    python device_simulator.py run --device-id TEMP-001 --host localhost --port 1883 \
        --interval 10 --nominal-temp 5 --scenario normal

While running, type a scenario name (e.g. ``high_temperature``) and press Enter to switch,
``status`` to print the device state, or ``quit`` to stop.

    python device_simulator.py scenarios      # list available scenarios
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion, MQTTErrorCode
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode

from outbox import Outbox
from scenarios import SCENARIOS, EnvironmentModel, Scenario

log = logging.getLogger("simulator")
FIRMWARE_VERSION = "sim-1.0.0"


def utc_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class DeviceConfig:
    device_id: str
    username: str
    password: str
    host: str = "localhost"
    port: int = 1883
    interval_seconds: float = 10.0
    nominal_temp_c: float = 5.0
    nominal_humidity_rh: float = 50.0
    measures_humidity: bool = True
    topic_prefix: str = "coldchain"
    tls: bool = False
    ca_file: str | None = None
    keepalive_seconds: int = 15
    status_every_readings: int = 6
    batch_size: int = 50
    max_batches_per_tick: int = 20


class SimulatedDevice:
    def __init__(self, config: DeviceConfig, outbox: Outbox, scenario: str = "normal",
                 rng: random.Random | None = None) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario '{scenario}'")
        self.config = config
        self.outbox = outbox
        self.scenario: Scenario = SCENARIOS[scenario]
        self.model = EnvironmentModel(config.nominal_temp_c, config.nominal_humidity_rh, rng=rng or random.Random())
        self.model.on_scenario_change(self.scenario)
        self._client: mqtt.Client | None = None
        self._connected = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._publish_lock = threading.Lock()
        self._ticks = 0
        self.readings_generated = 0
        self.readings_dropped = 0
        self.last_reading: dict[str, Any] | None = None
        self.last_error: str | None = None
        self.started_at: float | None = None

    # --- topics ---------------------------------------------------------------------------------
    @property
    def telemetry_topic(self) -> str:
        return f"{self.config.topic_prefix}/{self.config.username}/telemetry"

    @property
    def status_topic(self) -> str:
        return f"{self.config.topic_prefix}/{self.config.username}/status"

    # --- lifecycle --------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.started_at = time.time()
        self._thread = threading.Thread(target=self._run, name=f"sim-{self.config.device_id}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        self._disconnect(graceful=True)

    def set_scenario(self, name: str) -> None:
        if name not in SCENARIOS:
            raise ValueError(f"unknown scenario '{name}'")
        self.scenario = SCENARIOS[name]
        self.model.on_scenario_change(self.scenario)
        log.info("scenario changed", extra={"device": self.config.device_id, "scenario": name})

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def snapshot(self) -> dict[str, Any]:
        return {
            "device_id": self.config.device_id,
            "scenario": self.scenario.name,
            "running": self.running,
            "connected": self._connected.is_set(),
            "buffered_readings": self.outbox.count(self.config.device_id),
            "readings_generated": self.readings_generated,
            "readings_dropped": self.readings_dropped,
            "interval_seconds": self.config.interval_seconds,
            "nominal_temp_c": self.config.nominal_temp_c,
            "battery_percentage": int(round(self.model.battery_pct)),
            "last_reading": self.last_reading,
            "last_error": self.last_error,
            "started_at": utc_iso(self.started_at) if self.started_at else None,
            "simulated": True,
        }

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001 - keep simulating, surface the error
                self.last_error = str(exc)
                log.exception("simulator tick failed", extra={"device": self.config.device_id})
            self._stop.wait(self.config.interval_seconds)

    # --- one measurement cycle ------------------------------------------------------------------------
    def make_reading(self, now: float) -> dict[str, Any]:
        temperature, humidity, battery, signal, door = self.model.step(self.scenario)
        sequence = self.outbox.next_sequence(self.config.device_id)
        reading: dict[str, Any] = {
            "device_id": self.config.device_id,
            "sequence": sequence,
            "recorded_at": utc_iso(now),
            "temperature_c": temperature,
            "battery_percentage": battery,
            "signal_strength": signal,
            "door_open": door,
            "simulated": True,
        }
        if self.config.measures_humidity:
            reading["humidity_rh"] = humidity
        return reading

    def tick(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        scenario = self.scenario
        self._ticks += 1
        if not scenario.transmit:
            self._disconnect(graceful=False)  # announce via Last Will, then stay silent
            return
        reading = self.make_reading(now)
        self.readings_generated += 1
        self.last_reading = reading
        if scenario.drop_probability and self.model.rng.random() < scenario.drop_probability:
            self.readings_dropped += 1  # lost over the air: produces a sequence gap
        else:
            self.outbox.enqueue(self.config.device_id, reading)
        if scenario.network_outage:
            self._disconnect(graceful=False)
            return
        self._ensure_connected()
        if self._connected.is_set():
            self.flush()
            if self._ticks % self.config.status_every_readings == 1:
                self.publish_status("online")

    # --- MQTT -----------------------------------------------------------------------------------------
    def _ensure_connected(self) -> None:
        if self._client is not None:
            return
        client = mqtt.Client(
            callback_api_version=CallbackAPIVersion.VERSION2,
            client_id=f"sim-{self.config.device_id}",
            protocol=mqtt.MQTTv5,
        )
        client.username_pw_set(self.config.username, self.config.password)
        client.will_set(self.status_topic, json.dumps({
            "device_id": self.config.device_id, "status": "offline", "reason": "connection_lost", "simulated": True,
        }), qos=1)
        if self.config.tls:
            client.tls_set(ca_certs=self.config.ca_file)
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_publish = self._on_publish
        self._client = client
        client.connect_async(self.config.host, self.config.port, keepalive=self.config.keepalive_seconds)
        client.loop_start()
        self._connected.wait(3)

    def _disconnect(self, graceful: bool) -> None:
        client = self._client
        if client is None:
            return
        self._client = None
        try:
            if graceful and self._connected.is_set():
                client.publish(self.status_topic, json.dumps({
                    "device_id": self.config.device_id, "status": "offline", "reason": "shutdown",
                    "recorded_at": utc_iso(time.time()), "simulated": True}), qos=1).wait_for_publish(2)
                client.disconnect()
            else:
                # MQTT v5 reason 0x04: broker publishes our Last Will, like an abrupt connection loss.
                client.disconnect(reasoncode=ReasonCode(PacketTypes.DISCONNECT, "Disconnect with will message"))
        except (RuntimeError, ValueError, OSError):
            pass
        finally:
            client.loop_stop()
            self._connected.clear()
            self.outbox.release_inflight(self.config.device_id)

    def _on_connect(self, client, userdata, flags, reason_code, properties):  # type: ignore[no-untyped-def]
        if reason_code.is_failure:
            self.last_error = f"connection refused: {reason_code}"
            log.error("broker refused connection", extra={"device": self.config.device_id, "reason": str(reason_code)})
            return
        self.last_error = None
        self.outbox.release_inflight(self.config.device_id)
        self._connected.set()
        log.info("connected", extra={"device": self.config.device_id})

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):  # type: ignore[no-untyped-def]
        self._connected.clear()
        self.outbox.release_inflight(self.config.device_id)

    def _on_publish(self, client, userdata, mid, reason_code, properties):  # type: ignore[no-untyped-def]
        with self._publish_lock:  # ensure mark_inflight() happened before we acknowledge
            if reason_code is not None and getattr(reason_code, "is_failure", False):
                self.last_error = f"publish rejected: {reason_code}"
                self.outbox.release_inflight(self.config.device_id)
                return
            self.outbox.acknowledge(self.config.device_id, mid)

    def flush(self) -> int:
        """Publish buffered readings oldest-first. Returns number of readings handed to MQTT."""
        client = self._client
        sent = 0
        for _ in range(self.config.max_batches_per_tick):
            if client is None or not self._connected.is_set():
                break
            pending = self.outbox.pending(self.config.device_id, self.config.batch_size)
            if not pending:
                break
            payload = pending[0].payload if len(pending) == 1 else {"readings": [p.payload for p in pending]}
            with self._publish_lock:
                info = client.publish(self.telemetry_topic, json.dumps(payload, separators=(",", ":")), qos=1)
                if info.rc != MQTTErrorCode.MQTT_ERR_SUCCESS:
                    break
                self.outbox.mark_inflight([p.id for p in pending], info.mid)
            sent += len(pending)
        return sent

    def publish_status(self, status: str) -> None:
        if self._client is None or not self._connected.is_set():
            return
        self._client.publish(self.status_topic, json.dumps({
            "device_id": self.config.device_id, "status": status, "recorded_at": utc_iso(time.time()),
            "battery_percentage": int(round(self.model.battery_pct)), "signal_strength": int(self.model.signal_dbm),
            "firmware_version": FIRMWARE_VERSION, "buffered_readings": self.outbox.count(self.config.device_id),
            "simulated": True,
        }), qos=1)


# --- command line --------------------------------------------------------------------------------------

def _cli_run(args: argparse.Namespace) -> int:
    password = args.password or os.environ.get("SIM_DEVICE_PASSWORD")
    if not password:
        print("error: provide the device secret via SIM_DEVICE_PASSWORD (preferred) or --password", file=sys.stderr)
        return 2
    config = DeviceConfig(
        device_id=args.device_id, username=args.username or args.device_id, password=password, host=args.host,
        port=args.port, interval_seconds=args.interval, nominal_temp_c=args.nominal_temp,
        nominal_humidity_rh=args.nominal_humidity, measures_humidity=not args.no_humidity,
        topic_prefix=args.topic_prefix, tls=args.tls, ca_file=args.ca_file,
    )
    outbox = Outbox(args.outbox_path)
    device = SimulatedDevice(config, outbox, args.scenario)
    device.start()
    print(f"[SIMULATED] {config.device_id} publishing to {device.telemetry_topic} every {config.interval_seconds}s "
          f"(scenario={args.scenario}). Commands: <scenario name> | status | scenarios | quit")
    try:
        for line in sys.stdin:
            command = line.strip()
            if not command:
                continue
            if command in {"quit", "exit", "stop"}:
                break
            if command == "status":
                print(json.dumps(device.snapshot(), indent=2))
            elif command == "scenarios":
                for s in SCENARIOS.values():
                    print(f"  {s.name:18s} {s.description}")
            elif command in SCENARIOS:
                device.set_scenario(command)
                print(f"scenario -> {command}")
            else:
                print(f"unknown command '{command}'")
        else:
            while device.running:  # stdin closed (e.g. running detached): keep going until killed
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        device.stop()
        outbox.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ColdChain Guardian IoT sensor simulator (SIMULATED DATA)")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="simulate one registered device")
    run.add_argument("--device-id", required=True)
    run.add_argument("--username", help="MQTT username (defaults to the device id)")
    run.add_argument("--password", help="MQTT password (prefer the SIM_DEVICE_PASSWORD env var)")
    run.add_argument("--host", default=os.environ.get("MQTT_HOST", "localhost"))
    run.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
    run.add_argument("--interval", type=float, default=10.0, help="seconds between readings")
    run.add_argument("--scenario", default="normal", choices=sorted(SCENARIOS))
    run.add_argument("--nominal-temp", type=float, default=5.0)
    run.add_argument("--nominal-humidity", type=float, default=50.0)
    run.add_argument("--no-humidity", action="store_true", help="device has no humidity sensor")
    run.add_argument("--topic-prefix", default="coldchain")
    run.add_argument("--tls", action="store_true")
    run.add_argument("--ca-file")
    run.add_argument("--outbox-path", default=os.environ.get("SIM_OUTBOX_PATH", "simulator-outbox.db"))
    sub.add_parser("scenarios", help="list scenarios")
    args = parser.parse_args(argv)
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
    if args.command == "scenarios":
        for s in SCENARIOS.values():
            print(f"{s.name:18s} {s.description}")
        return 0
    return _cli_run(args)


if __name__ == "__main__":
    sys.exit(main())
