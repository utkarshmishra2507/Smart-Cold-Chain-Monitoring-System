"""Worker process: MQTT telemetry ingestion + scheduled monitoring jobs.

    python -m app.worker

Run exactly one worker per deployment (see known-limitations.md).
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.timeutil import utcnow
from app.database.session import get_session_factory
from app.iot.mqtt_consumer import MqttConsumer
from app.iot.processor import TelemetryProcessor
from app.models.settings import ServiceHeartbeat
from app.rules.device_conditions import run_calibration_checks
from app.rules.retrospective import run_retrospective_analysis
from app.rules.status_monitor import run_connectivity_check
from app.services.alerts import escalate_overdue
from app.services.notifications import dispatch_pending_emails

log = logging.getLogger("app.worker")


@dataclass
class Job:
    name: str
    interval_seconds: float
    func: Callable[[Session], object]
    next_run: float = 0.0
    last_error: str | None = None


def write_heartbeat(db: Session, consumer: MqttConsumer, jobs: list[Job]) -> None:
    details = {
        "mqtt_connected": consumer.connected.is_set(),
        "paused_for_database": consumer.paused_for_db.is_set(),
        "ingestion_healthy_for_seconds": round(consumer.healthy_for_seconds()),
        "stats": {k: (datetime.fromtimestamp(v, tz=timezone.utc).isoformat() if k == "last_message_at" and v else v)
                  for k, v in consumer.stats.items()},
        "jobs": {j.name: {"last_error": j.last_error} for j in jobs},
    }
    stmt = insert(ServiceHeartbeat).values(name="worker", last_seen_at=utcnow(), details=details)
    db.execute(stmt.on_conflict_do_update(index_elements=["name"],
                                          set_={"last_seen_at": stmt.excluded.last_seen_at,
                                                "details": stmt.excluded.details}))
    db.commit()


def connectivity_job(consumer: MqttConsumer, grace_seconds: float) -> Callable[[Session], object]:
    """Offline detection is only trustworthy once ingestion has been healthy for a while.

    After an ingestor/broker/database outage the backlog is still being processed; judging device
    liveness then would raise false "offline" alarms for every device.
    """
    def run(db: Session) -> object:
        healthy = consumer.healthy_for_seconds()
        if healthy < grace_seconds:
            log.info("connectivity check deferred: ingestion not yet stable",
                     extra={"healthy_for_seconds": round(healthy, 1), "grace_seconds": grace_seconds})
            return None
        return run_connectivity_check(db)
    return run


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    factory = get_session_factory()
    processor = TelemetryProcessor(factory, settings)
    consumer = MqttConsumer(processor, settings)
    stop = threading.Event()

    def _signal(signum, frame):  # type: ignore[no-untyped-def]
        log.info("shutdown requested", extra={"signal": signum})
        stop.set()

    signal.signal(signal.SIGTERM, _signal)
    signal.signal(signal.SIGINT, _signal)

    jobs = [
        Job("connectivity_monitor", settings.status_monitor_interval_seconds,
            connectivity_job(consumer, settings.connectivity_grace_seconds)),
        Job("retrospective_analysis", settings.retrospective_interval_seconds, run_retrospective_analysis),
        Job("calibration_checks", settings.calibration_check_interval_seconds, run_calibration_checks),
        Job("alert_escalation", settings.escalation_check_interval_seconds, escalate_overdue),
        Job("email_dispatch", settings.email_dispatch_interval_seconds, dispatch_pending_emails),
    ]
    jobs.append(Job("heartbeat", 10, lambda db: write_heartbeat(db, consumer, jobs)))

    consumer.start()
    log.info("worker started", extra={"jobs": [j.name for j in jobs]})
    while not stop.is_set():
        now = time.monotonic()
        for job in jobs:
            if now < job.next_run:
                continue
            job.next_run = now + job.interval_seconds
            try:
                with factory() as db:
                    job.func(db)
                job.last_error = None
            except Exception as exc:  # noqa: BLE001 - a failing job must not stop ingestion
                job.last_error = str(exc)[:300]
                log.exception("scheduled job failed", extra={"job": job.name})
        consumer.maintain()
        stop.wait(1.0)
    consumer.stop()
    log.info("worker stopped")


if __name__ == "__main__":
    main()
