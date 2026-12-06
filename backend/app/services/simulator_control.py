"""Control of the device simulator service (development / validation only).

The backend talks to the simulator's control API over the internal network. Starting a simulated
device issues it fresh MQTT credentials (rotating the previous ones); the secret goes straight to
the simulator and is never returned to the browser. Only devices registered with
``is_simulated = true`` can be driven, so real sensors can never be impersonated through this path.
"""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessRuleError, ServiceUnavailableError
from app.core.timeutil import utcnow
from app.models.device import Device
from app.models.enums import AdminState
from app.services import audit, profiles
from app.services.audit import Actor
from app.services.devices import get_device, issue_credentials

TIMEOUT = httpx.Timeout(10.0, connect=3.0)


def _base() -> tuple[str, dict[str, str]]:
    settings = get_settings()
    if not settings.simulator_enabled:
        raise ServiceUnavailableError("the device simulator is not configured in this deployment")
    return settings.simulator_control_url.rstrip("/"), {"X-Simulator-Token": settings.simulator_control_token or ""}  # type: ignore[union-attr]


def _call(method: str, path: str, json: dict[str, Any] | None = None) -> Any:
    base, headers = _base()
    try:
        response = httpx.request(method, f"{base}{path}", headers=headers, json=json, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise ServiceUnavailableError(f"simulator service unreachable: {exc.__class__.__name__}") from exc
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text[:200]
        if response.status_code in (400, 404, 409, 422):
            raise BusinessRuleError(f"simulator: {detail}")
        raise ServiceUnavailableError(f"simulator error {response.status_code}: {detail}")
    return response.json() if response.content else None


def status() -> dict[str, Any]:
    settings = get_settings()
    if not settings.simulator_enabled:
        return {"available": False, "reason": "not configured (SIMULATOR_CONTROL_URL is not set)", "devices": [],
                "scenarios": []}
    try:
        return {"available": True, "reason": None, "devices": _call("GET", "/devices"),
                "scenarios": _call("GET", "/scenarios")}
    except ServiceUnavailableError as exc:
        return {"available": False, "reason": str(exc), "devices": [], "scenarios": []}


def _simulated(db: Session, device_id: int) -> Device:
    device = get_device(db, device_id)
    if not device.is_simulated:
        raise BusinessRuleError("only devices registered as simulated can be driven by the simulator")
    if device.admin_state == AdminState.DISABLED:
        raise BusinessRuleError("device is disabled")
    return device


def start(db: Session, actor: Actor, device_id: int, scenario: str, interval_seconds: float | None) -> Any:
    device = _simulated(db, device_id)
    version = profiles.version_for_area(db, device.area_id, utcnow()) if device.area_id else None
    nominal_t = round((version.temp_min_c + version.temp_max_c) / 2, 1) if version else 5.0
    nominal_h = 50.0
    if version and version.humidity_min_rh is not None and version.humidity_max_rh is not None:
        nominal_h = round((version.humidity_min_rh + version.humidity_max_rh) / 2, 1)
    _, secret = issue_credentials(db, actor, device.id, "credentials rotated to start the simulator")
    result = _call("POST", f"/devices/{device.device_uid}/start", {
        "username": device.device_uid, "password": secret,
        "interval_seconds": interval_seconds or device.measurement_interval_seconds, "scenario": scenario,
        "nominal_temp_c": nominal_t, "nominal_humidity_rh": nominal_h,
        "measures_humidity": version is None or version.humidity_max_rh is not None,
    })
    audit.record(db, actor, "simulator.started", "device", device.id, entity_label=device.device_uid,
                 new={"scenario": scenario, "interval_seconds": interval_seconds or device.measurement_interval_seconds,
                      "nominal_temp_c": nominal_t})
    db.commit()
    return result


def set_scenario(db: Session, actor: Actor, device_id: int, scenario: str) -> Any:
    device = _simulated(db, device_id)
    result = _call("POST", f"/devices/{device.device_uid}/scenario", {"scenario": scenario})
    audit.record(db, actor, "simulator.scenario_changed", "device", device.id, entity_label=device.device_uid,
                 new={"scenario": scenario})
    db.commit()
    return result


def stop(db: Session, actor: Actor, device_id: int) -> Any:
    device = get_device(db, device_id)
    if not device.is_simulated:
        raise BusinessRuleError("only simulated devices can be stopped here")
    result = _call("POST", f"/devices/{device.device_uid}/stop")
    audit.record(db, actor, "simulator.stopped", "device", device.id, entity_label=device.device_uid)
    db.commit()
    return result
