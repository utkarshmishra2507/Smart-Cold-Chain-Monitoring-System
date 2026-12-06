"""Retrospective analysis of late / back-filled readings.

Late readings never raise live alarms. Once a device's back-fill has settled, the affected time
window is replayed from the stored readings with the profile version that applied to each reading:

* a confirmed violation (persistence delay met) not covered by any excursion
  - that has already ended → a *retrospective* excursion (recovered) + warning alert, review required;
  - that is still ongoing at the newest stored reading → an *active* excursion (detected from
    buffered data) with the metric's normal severity; the live engine takes over so it tracks the
    recovery like any other excursion;
* a violation that started earlier than an existing excursion → that excursion's start time is
  corrected (audited);
* an unconfirmed violation still in progress → the live engine adopts the earlier start time, so
  the persistence delay is measured from the true start.

Excursions are never retracted automatically (conservative by design).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models.device import Device, DeviceRuleState, DeviceStatus
from app.models.enums import DetectionMode, Direction, Metric, RuleStateName
from app.models.excursion import Excursion
from app.models.profile import MonitoringProfileVersion
from app.models.telemetry import SensorReading
from app.rules.engine import gap_reset_seconds, raise_excursion_alert, state_row
from app.rules.thresholds import RuleState, limit_value, limits_for, step
from app.services import audit, excursions, system_settings
from app.services.audit import Actor

ACTOR = Actor.system("retrospective-analysis")


@dataclass
class Interval:
    metric: Metric
    direction: Direction
    start: datetime
    end: datetime | None
    last_violation_at: datetime
    peak: float
    version: MonitoringProfileVersion


def run_retrospective_analysis(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    settle = system_settings.get(db, "retrospective_settle_seconds", use_cache=False)
    statuses = db.execute(select(DeviceStatus).where(
        DeviceStatus.retro_window_start.is_not(None),
        DeviceStatus.retro_last_received_at < now - timedelta(seconds=settle),
    ).with_for_update(skip_locked=True).execution_options(populate_existing=True)).scalars().all()
    created = 0
    for status in statuses:
        device = db.get(Device, status.device_id)
        if device is not None and status.retro_window_start and status.retro_window_end:
            created += len(analyse_window(db, device, status.retro_window_start, status.retro_window_end, now))
        status.retro_window_start = status.retro_window_end = status.retro_last_received_at = None
    db.commit()
    return created


def _replay(db: Session, device: Device, rows: list[SensorReading]
            ) -> tuple[list[Interval], dict[Metric, RuleState]]:
    """Run the state machine over stored readings; return confirmed intervals and final states."""
    versions: dict[int, MonitoringProfileVersion] = {}
    found: list[Interval] = []
    finals: dict[Metric, RuleState] = {}
    for metric in (Metric.TEMPERATURE, Metric.HUMIDITY):
        state = RuleState()
        current: Interval | None = None
        for r in rows:
            value = r.temperature_c if metric == Metric.TEMPERATURE else r.humidity_rh
            if value is None or r.profile_version_id is None:
                continue
            version = versions.get(r.profile_version_id) or db.get(MonitoringProfileVersion, r.profile_version_id)
            if version is None:
                continue
            versions[version.id] = version
            limits = limits_for(version, metric)
            if limits is None:
                continue
            result = step(state, value, r.recorded_at, limits, excursion_delay_seconds=version.excursion_delay_seconds,
                          recovery_delay_seconds=version.recovery_delay_seconds,
                          gap_reset_seconds=gap_reset_seconds(device, version))
            for event in result.events:
                if event.kind == "excursion_ended" and current is not None:
                    current.end = event.at
                    found.append(current)
                    current = None
                elif event.kind == "excursion_started":
                    current = Interval(metric, event.direction, event.at, None, r.recorded_at, value, version)
            state = result.state
            if current is not None:
                violating = (value > limits.high) if current.direction == Direction.HIGH and limits.high is not None \
                    else (limits.low is not None and value < limits.low)
                if violating:
                    current.last_violation_at = r.recorded_at
                    current.peak = max(current.peak, value) if current.direction == Direction.HIGH \
                        else min(current.peak, value)
        if current is not None:
            found.append(current)
        finals[metric] = state
    return found, finals


def _replay_is_current(row: DeviceRuleState, final: RuleState) -> bool:
    """True when the replay covered every reading the live engine has evaluated."""
    return row.last_evaluated_at is None or (
        final.last_evaluated_at is not None and final.last_evaluated_at >= row.last_evaluated_at)


def _take_over(row: DeviceRuleState, final: RuleState, excursion_id: int | None) -> None:
    row.state, row.direction = final.state, final.direction
    row.violation_started_at, row.recovery_started_at = final.violation_started_at, final.recovery_started_at
    row.last_evaluated_at = final.last_evaluated_at
    row.excursion_id = excursion_id


def analyse_window(db: Session, device: Device, window_start: datetime, window_end: datetime,
                   now: datetime) -> list[Excursion]:
    margin = timedelta(hours=2)
    rows = list(db.execute(
        select(SensorReading).where(
            SensorReading.device_id == device.id,
            SensorReading.recorded_at >= window_start - margin,
            SensorReading.recorded_at <= window_end + margin,
        ).order_by(SensorReading.recorded_at, SensorReading.sequence)
    ).scalars())
    created: list[Excursion] = []
    intervals, finals = _replay(db, device, rows)
    for interval in intervals:
        end_for_overlap = interval.end or interval.last_violation_at
        if end_for_overlap < window_start or interval.start > window_end:
            continue  # this violation does not involve the back-filled data
        existing = db.execute(select(Excursion).where(
            Excursion.device_id == device.id, Excursion.metric == interval.metric,
            Excursion.direction == interval.direction, Excursion.started_at <= end_for_overlap,
            (Excursion.ended_at.is_(None)) | (Excursion.ended_at >= interval.start),
        ).order_by(Excursion.started_at)).scalars().first()
        if existing is not None:
            if interval.start < existing.started_at:
                previous = existing.started_at
                existing.started_at = interval.start
                excursions.refresh_stats(db, existing)
                audit.record(db, ACTOR, "excursion.start_corrected", "excursion", existing.id,
                             entity_label=existing.code, previous={"started_at": previous},
                             new={"started_at": interval.start},
                             reason="Earlier violation found in back-filled (late) readings")
            continue
        row = state_row(db, device.id, interval.metric)
        final = finals[interval.metric]
        ongoing = (interval.end is None and row.state in (RuleStateName.NORMAL, RuleStateName.PENDING)
                   and _replay_is_current(row, final))
        limits = limits_for(interval.version, interval.metric)
        assert limits is not None
        excursion = excursions.open_excursion(
            db, device=device, metric=interval.metric, direction=interval.direction, started_at=interval.start,
            detected_at=now, version=interval.version, limit_value=limit_value(limits, interval.direction),
            current_value=interval.peak, mode=DetectionMode.RETROSPECTIVE,
            ended_at=None if ongoing else (interval.end or interval.last_violation_at), actor=ACTOR,
        )
        if ongoing:
            _take_over(row, final, excursion.id)
        raise_excursion_alert(db, device, excursion, interval.peak, limits, interval.version.excursion_delay_seconds,
                              retrospective=True, ongoing=ongoing)
        created.append(excursion)

    for metric, final in finals.items():
        if final.state != RuleStateName.PENDING or final.violation_started_at is None:
            continue
        row = state_row(db, device.id, metric)
        if row.state == RuleStateName.PENDING and row.direction == final.direction:
            if row.violation_started_at is None or final.violation_started_at < row.violation_started_at:
                row.violation_started_at = final.violation_started_at  # live engine adopts the true start
        elif row.state == RuleStateName.NORMAL and _replay_is_current(row, final):
            _take_over(row, final, None)
    return created
