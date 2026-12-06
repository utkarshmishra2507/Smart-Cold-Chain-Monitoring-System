"""Broker-side device credential provisioning.

``dynsec`` mode drives Mosquitto's dynamic-security plugin over its MQTT control topic:
each device gets its own MQTT client (username = device ID) and a role that allows
publishing only below ``{prefix}/{device_id}/``. ``none`` mode performs no broker changes
(development setups whose broker allows the simulator account to publish).
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from typing import Any, Protocol

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError

log = logging.getLogger("app.iot.provisioning")

CONTROL_TOPIC = "$CONTROL/dynamic-security/v1"
RESPONSE_TOPIC = "$CONTROL/dynamic-security/v1/response"


class BrokerProvisioner(Protocol):
    enabled: bool

    def upsert_device(self, username: str, password: str) -> None: ...

    def set_enabled(self, username: str, enabled: bool) -> None: ...


class NoopProvisioner:
    enabled = False

    def upsert_device(self, username: str, password: str) -> None:
        log.info("broker provisioning disabled (MQTT_DEVICE_AUTH_MODE=none)", extra={"device": username})

    def set_enabled(self, username: str, enabled: bool) -> None:
        return None


class DynsecProvisioner:
    """Synchronous request/response client for the dynamic-security control API."""

    enabled = True

    def __init__(self, settings: Settings) -> None:
        if not settings.mqtt_dynsec_admin_username or not settings.mqtt_dynsec_admin_password:
            raise RuntimeError("MQTT_DYNSEC_ADMIN_USERNAME/PASSWORD are required in dynsec mode")
        self.settings = settings

    # -- public API -----------------------------------------------------------------------
    def upsert_device(self, username: str, password: str) -> None:
        role = f"device-{username}"
        topic = f"{self.settings.mqtt_topic_prefix}/{username}/#"
        self._execute([
            {"command": "createRole", "rolename": role,
             "acls": [{"acltype": "publishClientSend", "topic": topic, "priority": 0, "allow": True}]},
        ], tolerate=("already exists",))
        created = self._execute([
            {"command": "createClient", "username": username, "password": password,
             "roles": [{"rolename": role}], "textname": f"ColdChain device {username}"},
        ], tolerate=("already exists",))
        if created[0].get("error"):  # client already existed: rotate password, ensure role, enable
            info = self._execute([{"command": "getClient", "username": username}])[0]
            roles = {r.get("rolename") for r in info.get("data", {}).get("client", {}).get("roles", [])}
            commands: list[dict[str, Any]] = [
                {"command": "setClientPassword", "username": username, "password": password},
                {"command": "enableClient", "username": username},
            ]
            if role not in roles:
                commands.append({"command": "addClientRole", "username": username, "rolename": role})
            self._execute(commands)

    def set_enabled(self, username: str, enabled: bool) -> None:
        command = "enableClient" if enabled else "disableClient"
        self._execute([{"command": command, "username": username}], tolerate=("not found",))

    # -- transport --------------------------------------------------------------------------
    def _execute(self, commands: list[dict[str, Any]], tolerate: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        """Run commands and return their responses. Errors not matching ``tolerate`` raise."""
        correlation = uuid.uuid4().hex
        for cmd in commands:
            cmd["correlationData"] = correlation
        done = threading.Event()
        result: dict[str, Any] = {}

        client = mqtt.Client(
            callback_api_version=CallbackAPIVersion.VERSION2,
            client_id=f"coldchain-provisioner-{correlation[:8]}",
        )
        client.username_pw_set(self.settings.mqtt_dynsec_admin_username, self.settings.mqtt_dynsec_admin_password)
        if self.settings.mqtt_tls:
            client.tls_set(ca_certs=self.settings.mqtt_ca_file)

        def on_connect(c, userdata, flags, reason_code, properties):  # type: ignore[no-untyped-def]
            if reason_code.is_failure:
                result["error"] = f"broker refused admin connection: {reason_code}"
                done.set()
                return
            c.subscribe(RESPONSE_TOPIC, qos=1)

        def on_subscribe(c, userdata, mid, reason_codes, properties):  # type: ignore[no-untyped-def]
            c.publish(CONTROL_TOPIC, json.dumps({"commands": commands}), qos=1)

        def on_message(c, userdata, msg):  # type: ignore[no-untyped-def]
            try:
                payload = json.loads(msg.payload)
            except ValueError:
                return
            responses = [r for r in payload.get("responses", []) if r.get("correlationData") == correlation]
            if responses:
                result.setdefault("responses", []).extend(responses)
                if len(result["responses"]) >= len(commands):
                    done.set()

        client.on_connect = on_connect
        client.on_subscribe = on_subscribe
        client.on_message = on_message
        try:
            client.connect(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=10)
        except OSError as exc:
            raise ServiceUnavailableError(f"MQTT broker unreachable for credential provisioning: {exc}") from exc
        client.loop_start()
        try:
            if not done.wait(self.settings.mqtt_provisioning_timeout_seconds):
                raise ServiceUnavailableError("MQTT broker did not answer the provisioning request in time")
        finally:
            client.disconnect()
            client.loop_stop()
        if "error" in result:
            raise ServiceUnavailableError(result["error"])
        responses: list[dict[str, Any]] = result.get("responses", [])
        for response in responses:
            error = response.get("error")
            if error and not any(t in error.lower() for t in tolerate):
                raise ServiceUnavailableError(f"broker rejected {response.get('command')}: {error}")
        return responses


_override: BrokerProvisioner | None = None


def get_provisioner() -> BrokerProvisioner:
    if _override is not None:
        return _override
    settings = get_settings()
    if settings.mqtt_device_auth_mode == "dynsec":
        return DynsecProvisioner(settings)
    return NoopProvisioner()


def set_provisioner_override(provisioner: BrokerProvisioner | None) -> None:
    """Test hook."""
    global _override
    _override = provisioner
