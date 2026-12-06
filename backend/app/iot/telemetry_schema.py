"""Telemetry message contract (v1). See documentation/hardware-integration.md."""

from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

DEVICE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$"


class TelemetryReading(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    sequence: int = Field(ge=0, le=2**62)
    recorded_at: AwareDatetime
    temperature_c: float | None = Field(default=None, ge=-100, le=150)
    humidity_rh: float | None = Field(default=None, ge=0, le=100)
    battery_percentage: float | None = Field(default=None, ge=0, le=100)
    signal_strength: float | None = Field(default=None, ge=-150, le=0)
    door_open: StrictBool | None = None
    simulated: StrictBool = False

    @field_validator("sequence", mode="before")
    @classmethod
    def _integral_sequence(cls, value: object) -> object:
        if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
            raise ValueError("sequence must be an integer")
        return value

    @model_validator(mode="after")
    def _has_measurement(self) -> TelemetryReading:
        if self.temperature_c is None and self.humidity_rh is None:
            raise ValueError("at least one of temperature_c or humidity_rh is required")
        return self


class StatusMessage(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)

    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    status: Literal["online", "offline"]
    recorded_at: AwareDatetime | None = None
    battery_percentage: float | None = Field(default=None, ge=0, le=100)
    signal_strength: float | None = Field(default=None, ge=-150, le=0)
    firmware_version: str | None = Field(default=None, max_length=60)
    buffered_readings: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=120)
