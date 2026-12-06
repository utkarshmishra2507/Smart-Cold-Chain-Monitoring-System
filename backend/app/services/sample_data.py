"""Illustrative sample infrastructure for demonstrations (``SEED_SAMPLE_DATA=true``).

Creates sites/areas/profiles and *simulated* devices only. It never inserts readings,
alerts or excursions: those are produced by the simulator through the real MQTT pipeline.
The profile limits are illustrative examples, not recommendations for any product.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import AreaType, DeviceType, FacilityType
from app.models.organization import Site
from app.services import devices, profiles, sites
from app.services.audit import Actor

log = logging.getLogger("app.sample_data")

DISCLAIMER = (
    "ILLUSTRATIVE EXAMPLE ONLY. Limits must be configured according to approved product "
    "labelling, stability data and site procedures."
)

PROFILES = [
    ("EXAMPLE 2-8 °C cold room (illustrative)", dict(
        temp_min_c=2.0, temp_max_c=8.0, humidity_min_rh=35.0, humidity_max_rh=65.0, excursion_delay_seconds=300,
        recovery_delay_seconds=120, temp_hysteresis_c=0.3, humidity_hysteresis_rh=2.0,
        measurement_interval_seconds=60, door_open_alert_seconds=300)),
    ("EXAMPLE 2-8 °C refrigerator (illustrative)", dict(
        temp_min_c=2.0, temp_max_c=8.0, humidity_min_rh=None, humidity_max_rh=None, excursion_delay_seconds=300,
        recovery_delay_seconds=120, temp_hysteresis_c=0.3, humidity_hysteresis_rh=2.0,
        measurement_interval_seconds=60, door_open_alert_seconds=120)),
    ("EXAMPLE -25 to -15 °C freezer (illustrative)", dict(
        temp_min_c=-25.0, temp_max_c=-15.0, humidity_min_rh=None, humidity_max_rh=None, excursion_delay_seconds=600,
        recovery_delay_seconds=300, temp_hysteresis_c=0.5, humidity_hysteresis_rh=2.0,
        measurement_interval_seconds=60, door_open_alert_seconds=120)),
]

AREAS = [
    ("AREA-CR-001", "Cold Room 1", AreaType.COLD_ROOM, 0, "SIM-CR-001", DeviceType.TEMPERATURE_HUMIDITY_SENSOR),
    ("AREA-VR-001", "Vaccine Refrigerator 1", AreaType.VACCINE_REFRIGERATOR, 1, "SIM-VR-001",
     DeviceType.TEMPERATURE_SENSOR),
    ("AREA-FZ-001", "Freezer 1", AreaType.FREEZER, 2, "SIM-FZ-001", DeviceType.TEMPERATURE_SENSOR),
]


def seed(db: Session) -> None:
    if db.execute(select(Site.id).where(Site.code == "SITE-DEL-001")).first():
        log.info("sample data already present")
        return
    actor = Actor.system("sample-data")
    site = sites.create_site(db, actor, {
        "code": "SITE-DEL-001", "name": "Delhi Distribution Centre (sample)", "city": "New Delhi",
        "country": "India", "timezone": "Asia/Kolkata",
    })
    facility = sites.create_facility(db, actor, {
        "site_id": site.id, "code": "FAC-DEL-WH1", "name": "Main Pharmaceutical Warehouse (sample)",
        "facility_type": FacilityType.WAREHOUSE,
    })
    created_profiles = [
        profiles.create_profile(db, actor, name=name, description=DISCLAIMER, limits=limits,
                                reason="sample data seeding")
        for name, limits in PROFILES
    ]
    for code, name, area_type, profile_index, device_uid, device_type in AREAS:
        area = sites.create_area(db, actor, {"facility_id": facility.id, "code": code, "name": name,
                                             "area_type": area_type})
        profiles.assign_profile(db, actor, area.id, created_profiles[profile_index].id, "sample data seeding")
        devices.register_device(db, actor, {
            "device_uid": device_uid, "name": f"{name} probe (simulated)", "device_type": device_type,
            "area_id": area.id, "manufacturer": "ColdChain Guardian", "model": "Simulator",
            "serial_number": f"SIM-{device_uid}", "measurement_interval_seconds": 15, "is_simulated": True,
        })
    log.info("sample data created")
