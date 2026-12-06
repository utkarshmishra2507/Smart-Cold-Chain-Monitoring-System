"""HTTP control API for simulated devices (internal network only, token protected).

The platform backend calls this API when an administrator starts/stops a *simulated* device
or changes its scenario. It is a development/validation tool and must not be exposed publicly.
"""

from __future__ import annotations

import hmac
import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from device_simulator import DeviceConfig, SimulatedDevice
from outbox import Outbox
from scenarios import SCENARIOS

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("simulator.control")

TOKEN = os.environ.get("SIMULATOR_CONTROL_TOKEN", "")
MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
TOPIC_PREFIX = os.environ.get("MQTT_TOPIC_PREFIX", "coldchain")
OUTBOX = Outbox(os.environ.get("SIM_OUTBOX_PATH", "/data/simulator-outbox.db"))
REGISTRY: dict[str, SimulatedDevice] = {}
LOCK = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    if len(TOKEN) < 16:
        raise RuntimeError("SIMULATOR_CONTROL_TOKEN must be set (at least 16 characters)")
    yield
    for device in list(REGISTRY.values()):
        device.stop()


app = FastAPI(title="ColdChain Guardian — Simulator Control (SIMULATED DEVICES ONLY)", lifespan=lifespan)


def require_token(x_simulator_token: str = Header(default="")) -> None:
    if not TOKEN or not hmac.compare_digest(x_simulator_token, TOKEN):
        raise HTTPException(status_code=401, detail="invalid simulator control token")


class StartIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=200)
    interval_seconds: float = Field(default=10.0, ge=1, le=3600)
    scenario: str = "normal"
    nominal_temp_c: float = Field(default=5.0, ge=-90, le=60)
    nominal_humidity_rh: float = Field(default=50.0, ge=0, le=100)
    measures_humidity: bool = True


class ScenarioIn(BaseModel):
    scenario: str


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/scenarios", dependencies=[Depends(require_token)])
def scenarios() -> list[dict[str, str]]:
    return [{"name": s.name, "description": s.description} for s in SCENARIOS.values()]


@app.get("/devices", dependencies=[Depends(require_token)])
def list_devices() -> list[dict]:
    return [d.snapshot() for d in REGISTRY.values()]


@app.get("/devices/{device_id}", dependencies=[Depends(require_token)])
def get_device(device_id: str) -> dict:
    device = REGISTRY.get(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="simulated device not running")
    return device.snapshot()


@app.post("/devices/{device_id}/start", dependencies=[Depends(require_token)])
def start(device_id: str, body: StartIn) -> dict:
    if body.scenario not in SCENARIOS:
        raise HTTPException(status_code=422, detail=f"unknown scenario '{body.scenario}'")
    with LOCK:
        existing = REGISTRY.pop(device_id, None)
        if existing:
            existing.stop()
        config = DeviceConfig(
            device_id=device_id, username=body.username, password=body.password, host=MQTT_HOST, port=MQTT_PORT,
            interval_seconds=body.interval_seconds, nominal_temp_c=body.nominal_temp_c,
            nominal_humidity_rh=body.nominal_humidity_rh, measures_humidity=body.measures_humidity,
            topic_prefix=TOPIC_PREFIX,
        )
        device = SimulatedDevice(config, OUTBOX, body.scenario)
        REGISTRY[device_id] = device
        device.start()
    log.info("simulated device started", extra={"device": device_id, "scenario": body.scenario})
    return device.snapshot()


@app.post("/devices/{device_id}/scenario", dependencies=[Depends(require_token)])
def change_scenario(device_id: str, body: ScenarioIn) -> dict:
    device = REGISTRY.get(device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="simulated device not running")
    try:
        device.set_scenario(body.scenario)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return device.snapshot()


@app.post("/devices/{device_id}/stop", dependencies=[Depends(require_token)])
def stop(device_id: str) -> dict:
    with LOCK:
        device = REGISTRY.pop(device_id, None)
    if device is None:
        raise HTTPException(status_code=404, detail="simulated device not running")
    device.stop()
    snapshot = device.snapshot()
    snapshot["running"] = False
    return snapshot
