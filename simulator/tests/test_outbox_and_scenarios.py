"""Unit tests for store-and-forward and scenario generation (no broker needed)."""

from __future__ import annotations

import random

from device_simulator import DeviceConfig, SimulatedDevice
from outbox import Outbox
from scenarios import SCENARIOS, EnvironmentModel


def test_outbox_keeps_messages_until_acknowledged(tmp_path):
    box = Outbox(str(tmp_path / "o.db"))
    for i in range(3):
        box.enqueue("D1", {"sequence": i})
    pending = box.pending("D1", 10)
    assert [p.payload["sequence"] for p in pending] == [0, 1, 2]
    box.mark_inflight([pending[0].id, pending[1].id], mid=7)
    assert [p.payload["sequence"] for p in box.pending("D1", 10)] == [2]  # in-flight not re-sent
    box.release_inflight("D1")  # connection lost before PUBACK
    assert box.count("D1") == 3 and len(box.pending("D1", 10)) == 3
    box.mark_inflight([p.id for p in box.pending("D1", 10)], mid=9)
    assert box.acknowledge("D1", 9) == 3 and box.count("D1") == 0


def test_outbox_survives_restart_and_sequences_persist(tmp_path):
    path = str(tmp_path / "o.db")
    box = Outbox(path)
    assert [box.next_sequence("D1") for _ in range(3)] == [1, 2, 3]
    box.enqueue("D1", {"sequence": 3})
    box.close()
    reopened = Outbox(path)
    assert reopened.count("D1") == 1
    assert reopened.next_sequence("D1") == 4


def test_outbox_is_bounded(tmp_path):
    box = Outbox(str(tmp_path / "o.db"), max_rows=5)
    for i in range(8):
        box.enqueue("D1", {"sequence": i})
    assert [p.payload["sequence"] for p in box.pending("D1", 10)] == [3, 4, 5, 6, 7]


def _run(scenario: str, n: int, nominal: float = 5.0) -> list[tuple]:
    model = EnvironmentModel(nominal, rng=random.Random(42))
    sc = SCENARIOS[scenario]
    model.on_scenario_change(sc)
    return [model.step(sc) for _ in range(n)]


def test_normal_scenario_stays_near_nominal():
    temps = [r[0] for r in _run("normal", 200)]
    assert 4.0 < min(temps) and max(temps) < 6.0


def test_high_and_low_temperature_scenarios_cross_limits():
    assert _run("high_temperature", 15)[-1][0] > 10.0
    assert _run("low_temperature", 15)[-1][0] < 0.0


def test_spike_is_a_single_reading():
    temps = [r[0] for r in _run("temperature_spike", 5)]
    assert temps[0] > 9.0 and all(t < 6.5 for t in temps[1:])


def test_humidity_door_and_battery_scenarios():
    assert _run("high_humidity", 20)[-1][1] > 80
    assert _run("low_humidity", 20)[-1][1] < 20
    assert all(r[4] for r in _run("door_open", 3))
    assert _run("battery_drain", 30)[-1][2] < 20


def _device(tmp_path, scenario: str) -> SimulatedDevice:
    config = DeviceConfig(device_id="SIM-1", username="SIM-1", password="unused-password", host="127.0.0.1",
                          port=1)  # unreachable: nothing is ever sent in these tests
    return SimulatedDevice(config, Outbox(str(tmp_path / "o.db")), scenario, rng=random.Random(1))


def test_network_outage_buffers_locally_with_original_timestamps(tmp_path):
    device = _device(tmp_path, "network_outage")
    for i in range(5):
        device.tick(now=1_800_000_000 + i * 10)
    pending = device.outbox.pending("SIM-1", 10)
    assert [p.payload["sequence"] for p in pending] == [1, 2, 3, 4, 5]
    assert pending[0].payload["recorded_at"] == "2027-01-15T08:00:00.000Z"
    assert all(p.payload["simulated"] is True for p in pending)


def test_offline_scenario_produces_no_data(tmp_path):
    device = _device(tmp_path, "offline")
    for i in range(3):
        device.tick(now=1_800_000_000 + i)
    assert device.outbox.count("SIM-1") == 0 and device.readings_generated == 0


def test_intermittent_scenario_creates_sequence_gaps(tmp_path):
    device = _device(tmp_path, "network_outage")
    device.set_scenario("intermittent")
    device.scenario = SCENARIOS["intermittent"]
    device._ensure_connected = lambda: None  # type: ignore[method-assign]  # stay offline-free
    for i in range(40):
        device.tick(now=1_800_000_000 + i)
    stored = [p.payload["sequence"] for p in device.outbox.pending("SIM-1", 100)]
    assert device.readings_dropped > 0 and len(stored) == 40 - device.readings_dropped
    assert stored != list(range(1, len(stored) + 1))  # gaps present
