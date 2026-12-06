"""Paho MQTT consumer for telemetry ingestion.

* Persistent session (``clean_session=False`` + fixed client id): while the ingestor is down
  the broker queues QoS 1 messages (and persists them across broker restarts).
* Manual acknowledgement: a message is ACKed only after its database transaction committed.
  On a database error the consumer disconnects without ACKing; once the database is healthy it
  reconnects and the broker redelivers every unacknowledged message.
* Automatic reconnection with exponential back-off for broker/network outages.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError

from app.core.config import Settings
from app.iot.processor import TelemetryProcessor

log = logging.getLogger("app.iot.consumer")


class MqttConsumer:
    def __init__(self, processor: TelemetryProcessor, settings: Settings) -> None:
        self.processor = processor
        self.settings = settings
        self.connected = threading.Event()
        self.paused_for_db = threading.Event()
        self.stats: dict[str, Any] = {"messages": 0, "accepted": 0, "duplicates": 0, "rejected": 0, "late": 0,
                                      "db_failures": 0, "connects": 0, "last_message_at": None}
        self._lock = threading.Lock()
        self._connected_since: float | None = None  # monotonic time of the current healthy connection
        self.client = mqtt.Client(
            callback_api_version=CallbackAPIVersion.VERSION2,
            client_id=settings.mqtt_ingestor_client_id,
            clean_session=False,
            protocol=mqtt.MQTTv311,
            manual_ack=True,
        )
        if settings.mqtt_ingestor_username:
            self.client.username_pw_set(settings.mqtt_ingestor_username, settings.mqtt_ingestor_password)
        if settings.mqtt_tls:
            self.client.tls_set(ca_certs=settings.mqtt_ca_file)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.max_inflight_messages_set(50)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    @property
    def subscriptions(self) -> list[tuple[str, int]]:
        prefix = self.settings.mqtt_topic_prefix
        return [(f"{prefix}/+/telemetry", 1), (f"{prefix}/+/status", 1)]

    # --- lifecycle --------------------------------------------------------------------------------
    def start(self) -> None:
        log.info("connecting to MQTT broker", extra={"host": self.settings.mqtt_host, "port": self.settings.mqtt_port})
        self.client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port,
                                  keepalive=self.settings.mqtt_keepalive_seconds)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.disconnect()
        self.client.loop_stop()

    def maintain(self) -> None:
        """Called periodically: resume consumption once the database is reachable again."""
        if not self.paused_for_db.is_set():
            return
        if self._database_ok():
            log.info("database reachable again; reconnecting to receive unacknowledged messages")
            # Our deliberate disconnect() ended paho's network thread (loop_forever returns after a
            # user-requested disconnect), so a bare reconnect() would never be serviced: restart it.
            self.client.loop_stop()
            self.paused_for_db.clear()
            self.client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port,
                                      keepalive=self.settings.mqtt_keepalive_seconds)
            self.client.loop_start()

    def healthy_for_seconds(self) -> float:
        """How long ingestion has been connected and consuming (0 while disconnected or paused)."""
        since = self._connected_since
        if since is None or not self.connected.is_set() or self.paused_for_db.is_set():
            return 0.0
        return time.monotonic() - since

    def _database_ok(self) -> bool:
        try:
            with self.processor.session_factory() as db:
                db.execute(text("SELECT 1"))
            return True
        except (OperationalError, DBAPIError):
            return False

    # --- callbacks ---------------------------------------------------------------------------------
    def _on_connect(self, client, userdata, flags, reason_code, properties):  # type: ignore[no-untyped-def]
        if reason_code.is_failure:
            log.error("MQTT connection refused", extra={"reason": str(reason_code)})
            return
        self.connected.set()
        self._connected_since = time.monotonic()
        self.stats["connects"] += 1
        log.info("MQTT connected", extra={"session_present": getattr(flags, "session_present", None)})
        client.subscribe(self.subscriptions)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):  # type: ignore[no-untyped-def]
        self.connected.clear()
        self._connected_since = None
        log.warning("MQTT disconnected", extra={"reason": str(reason_code)})

    def _on_message(self, client, userdata, message):  # type: ignore[no-untyped-def]
        if self.paused_for_db.is_set():
            return  # not acknowledged → redelivered after reconnect
        try:
            result = self.processor.handle(message.topic, message.payload)
        except (OperationalError, DBAPIError) as exc:
            self.stats["db_failures"] += 1
            log.error("database error while processing telemetry; pausing consumption without ACK",
                      extra={"topic": message.topic, "error": str(exc)[:300]})
            self.paused_for_db.set()
            threading.Thread(target=client.disconnect, daemon=True).start()
            return
        except Exception:  # noqa: BLE001 - poison message: log and acknowledge so it is not redelivered forever
            log.exception("unexpected error while processing message; acknowledging to avoid a poison loop",
                          extra={"topic": message.topic})
            client.ack(message.mid, message.qos)
            return
        client.ack(message.mid, message.qos)
        with self._lock:
            self.stats["messages"] += 1
            self.stats["accepted"] += result.accepted
            self.stats["duplicates"] += result.duplicates
            self.stats["rejected"] += result.rejected
            self.stats["late"] += result.late
            self.stats["last_message_at"] = time.time()
