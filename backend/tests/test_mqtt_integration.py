"""MQTT integration against a real Mosquitto broker (dynamic-security enabled).

Skipped unless ``MQTT_TEST_HOST`` is set. Needs the broker's dynsec admin and the ingestor account:

    MQTT_TEST_HOST=127.0.0.1 MQTT_TEST_PORT=1884 \
    MQTT_TEST_DYNSEC_ADMIN_USERNAME=... MQTT_TEST_DYNSEC_ADMIN_PASSWORD=... \
    MQTT_TEST_INGESTOR_USERNAME=... MQTT_TEST_INGESTOR_PASSWORD=... pytest tests/test_mqtt_integration.py

(``docker compose`` users: ``scripts/run-integration-tests.sh`` wires these up.)
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import pytest
from paho.mqtt.enums import CallbackAPIVersion
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.database.session import get_session_factory
from app.iot.mqtt_consumer import MqttConsumer
from app.iot.processor import TelemetryProcessor
from app.iot.provisioning import DynsecProvisioner
from app.models.telemetry import SensorReading
from tests.factories import build_monitored_device

HOST = os.environ.get("MQTT_TEST_HOST")
pytestmark = pytest.mark.skipif(not HOST, reason="MQTT_TEST_HOST not set (needs a running Mosquitto broker)")


def _wait(predicate, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def broker_settings(monkeypatch):  # type: ignore[no-untyped-def]
    env = {
        "MQTT_HOST": HOST, "MQTT_PORT": os.environ.get("MQTT_TEST_PORT", "1883"),
        "MQTT_DEVICE_AUTH_MODE": "dynsec",
        "MQTT_DYNSEC_ADMIN_USERNAME": os.environ["MQTT_TEST_DYNSEC_ADMIN_USERNAME"],
        "MQTT_DYNSEC_ADMIN_PASSWORD": os.environ["MQTT_TEST_DYNSEC_ADMIN_PASSWORD"],
        "MQTT_INGESTOR_USERNAME": os.environ["MQTT_TEST_INGESTOR_USERNAME"],
        "MQTT_INGESTOR_PASSWORD": os.environ["MQTT_TEST_INGESTOR_PASSWORD"],
        "MQTT_INGESTOR_CLIENT_ID": f"coldchain-ingestor-test-{secrets.token_hex(3)}",
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    settings = get_settings()
    yield settings
    # drop the persistent session the test ingestor left on the broker
    cleanup = mqtt.Client(callback_api_version=CallbackAPIVersion.VERSION2,
                          client_id=settings.mqtt_ingestor_client_id, clean_session=True)
    cleanup.username_pw_set(settings.mqtt_ingestor_username, settings.mqtt_ingestor_password)
    cleanup.connect(settings.mqtt_host, settings.mqtt_port)
    cleanup.loop_start()
    time.sleep(0.3)
    cleanup.disconnect()
    cleanup.loop_stop()
    get_settings.cache_clear()


class Device:
    """A minimal real device: own dynsec credentials, QoS 1 publishing."""

    def __init__(self, settings, uid: str) -> None:  # type: ignore[no-untyped-def]
        self.uid, self.password = uid, secrets.token_urlsafe(24)
        DynsecProvisioner(settings).upsert_device(uid, self.password)
        self.client = mqtt.Client(callback_api_version=CallbackAPIVersion.VERSION2, client_id=uid)
        self.client.username_pw_set(uid, self.password)
        self.client.connect(settings.mqtt_host, settings.mqtt_port)
        self.client.loop_start()

    def publish(self, seq: int, temp: float = 5.0) -> None:
        body = {"device_id": self.uid, "sequence": seq, "temperature_c": temp, "humidity_rh": 50.0,
                "recorded_at": datetime.now(timezone.utc).isoformat()}
        self.client.publish(f"coldchain/{self.uid}/telemetry", json.dumps(body), qos=1).wait_for_publish(5)

    def close(self) -> None:
        self.client.disconnect()
        self.client.loop_stop()


def _stored() -> list[int]:
    with get_session_factory()() as db:
        return list(db.execute(select(SensorReading.sequence).order_by(SensorReading.sequence)).scalars())


def test_end_to_end_delivery_through_real_broker(client, admin_headers, broker_settings):
    build_monitored_device(client, admin_headers, uid="ITEST-001")
    consumer = MqttConsumer(TelemetryProcessor(get_session_factory(), broker_settings), broker_settings)
    consumer.start()
    assert consumer.connected.wait(10), "ingestor could not connect"
    time.sleep(0.5)  # subscription established
    device = Device(broker_settings, "ITEST-001")
    try:
        for seq in range(1, 6):
            device.publish(seq, 5.0 + seq / 10)
        assert _wait(lambda: len(_stored()) == 5), _stored()
        assert _stored() == [1, 2, 3, 4, 5]
        assert consumer.stats["accepted"] == 5  # (other devices on a shared broker may be rejected)
    finally:
        device.close()
        consumer.stop()


class FlakyProcessor:
    """Real processor that fails with a database error ``failures`` times (simulated DB outage)."""

    def __init__(self, inner: TelemetryProcessor, failures: int) -> None:
        self.inner, self.failures, self.session_factory = inner, failures, inner.session_factory
        self.lock = threading.Lock()

    def handle(self, topic, payload):  # type: ignore[no-untyped-def]
        with self.lock:
            if self.failures > 0:
                self.failures -= 1
                raise OperationalError("INSERT ...", {}, Exception("server closed the connection unexpectedly"))
        return self.inner.handle(topic, payload)


def test_database_outage_pauses_without_ack_and_redelivers(client, admin_headers, broker_settings):
    build_monitored_device(client, admin_headers, uid="ITEST-002")
    processor = FlakyProcessor(TelemetryProcessor(get_session_factory(), broker_settings), failures=1)
    consumer = MqttConsumer(processor, broker_settings)  # type: ignore[arg-type]
    consumer.start()
    assert consumer.connected.wait(10)
    time.sleep(0.5)
    device = Device(broker_settings, "ITEST-002")
    try:
        device.publish(1)
        assert _wait(consumer.paused_for_db.is_set), "consumer did not pause on database error"
        assert _wait(lambda: not consumer.connected.is_set())
        for seq in (2, 3):  # published while the ingestor is paused/disconnected: queued by the broker
            device.publish(seq)
        assert _stored() == []
        consumer.maintain()  # database reachable again → resume
        assert _wait(lambda: _stored() == [1, 2, 3]), _stored()  # the un-ACKed message was redelivered
        assert consumer.healthy_for_seconds() > 0
        assert consumer.stats["db_failures"] == 1
    finally:
        device.close()
        consumer.stop()


def test_wrong_device_password_is_refused_by_broker(broker_settings):
    Device(broker_settings, "ITEST-003").close()
    rogue = mqtt.Client(callback_api_version=CallbackAPIVersion.VERSION2, client_id="ITEST-003-rogue")
    rogue.username_pw_set("ITEST-003", "not-the-password")
    result: dict[str, object] = {}
    rogue.on_connect = lambda c, u, f, rc, p: result.setdefault("rc", rc)
    rogue.connect(broker_settings.mqtt_host, broker_settings.mqtt_port)
    rogue.loop_start()
    assert _wait(lambda: "rc" in result, 5)
    rogue.loop_stop()
    assert result["rc"].is_failure  # type: ignore[union-attr]
