"""Simulation scenarios and the physical model of a simulated refrigerated space.

All generated data is clearly simulated: the platform labels readings from devices registered
as simulated, and payloads carry ``"simulated": true``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    temp_offset_c: float = 0.0  # target offset from the nominal temperature
    humidity_target_rh: float | None = None  # None → nominal humidity
    door_open: bool = False
    battery_drain_per_reading: float = 0.0
    transmit: bool = True  # False → device powered off / disconnected: produces nothing
    network_outage: bool = False  # True → keeps measuring, stores locally, cannot transmit
    drop_probability: float = 0.0  # radio losses → sequence gaps
    spike_c: float | None = None  # one-off spike on the first reading of the scenario


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in [
        Scenario("normal", "Stable conditions around the nominal set point"),
        Scenario("high_temperature", "Cooling failure: temperature rises well above the set point", temp_offset_c=7.0),
        Scenario("low_temperature", "Over-cooling: temperature drops well below the set point", temp_offset_c=-6.5),
        Scenario("high_humidity", "Humidity rises to ~85 %RH", humidity_target_rh=85.0),
        Scenario("low_humidity", "Humidity drops to ~15 %RH", humidity_target_rh=15.0),
        Scenario("door_open", "Door left open: door contact open and temperature drifting up",
                 temp_offset_c=3.5, door_open=True),
        Scenario("temperature_spike", "Single short spike (should NOT create an excursion)", spike_c=6.0),
        Scenario("battery_drain", "Battery discharges quickly", battery_drain_per_reading=3.0),
        Scenario("intermittent", "Unreliable radio: ~35 % of messages lost", drop_probability=0.35),
        Scenario("network_outage", "Network down: device keeps logging locally (store-and-forward)",
                 network_outage=True),
        Scenario("offline", "Device powered off / disconnected: no data at all", transmit=False),
    ]
}


@dataclass
class EnvironmentModel:
    """First-order thermal model with noise and a slow compressor-cycle oscillation."""

    nominal_temp_c: float
    nominal_humidity_rh: float = 50.0
    temperature_c: float = field(default=0.0)
    humidity_rh: float = field(default=0.0)
    battery_pct: float = 100.0
    signal_dbm: float = -68.0
    response: float = 0.3  # fraction of the gap to the target closed per reading
    noise_c: float = 0.08
    rng: random.Random = field(default_factory=random.Random)
    _ticks: int = 0
    _spike_pending: bool = False

    def __post_init__(self) -> None:
        self.temperature_c = self.temperature_c or self.nominal_temp_c
        self.humidity_rh = self.humidity_rh or self.nominal_humidity_rh

    def on_scenario_change(self, scenario: Scenario) -> None:
        self._spike_pending = scenario.spike_c is not None

    def step(self, scenario: Scenario) -> tuple[float, float, int, int, bool]:
        self._ticks += 1
        cycle = 0.35 * math.sin(self._ticks / 12.0)  # compressor cycling
        target = self.nominal_temp_c + scenario.temp_offset_c + cycle
        self.temperature_c += (target - self.temperature_c) * self.response + self.rng.gauss(0, self.noise_c)
        reported_temp = self.temperature_c
        if self._spike_pending and scenario.spike_c is not None:
            reported_temp += scenario.spike_c
            self._spike_pending = False
        h_target = scenario.humidity_target_rh if scenario.humidity_target_rh is not None else self.nominal_humidity_rh
        self.humidity_rh += (h_target - self.humidity_rh) * self.response + self.rng.gauss(0, 0.4)
        self.humidity_rh = min(max(self.humidity_rh, 0.0), 100.0)
        self.battery_pct = max(1.0, self.battery_pct - scenario.battery_drain_per_reading - 0.001)
        self.signal_dbm = min(-40.0, max(-110.0, self.signal_dbm + self.rng.gauss(0, 0.8)))
        return (round(reported_temp, 2), round(self.humidity_rh, 1), int(round(self.battery_pct)),
                int(round(self.signal_dbm)), scenario.door_open)
