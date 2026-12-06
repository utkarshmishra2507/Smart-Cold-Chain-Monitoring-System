"""Sites, facilities, monitored areas and profile assignments."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.serializers import area_out, assignment_out
from app.database.session import get_db
from app.schemas.profiles import AssignmentIn, AssignmentOut
from app.schemas.sites import (
    AreaIn,
    AreaNode,
    AreaOut,
    AreaUpdate,
    FacilityIn,
    FacilityNode,
    FacilityOut,
    FacilityUpdate,
    SiteIn,
    SiteNode,
    SiteOut,
    SiteUpdate,
)
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import profiles as profile_service
from app.services import sites as site_service

router = APIRouter(tags=["sites & facilities"])
VIEW = require(P.MONITORING_VIEW)
MANAGE = require(P.SITE_MANAGE)


@router.get("/hierarchy", response_model=list[SiteNode])
def hierarchy(_: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> list[SiteNode]:
    return [
        SiteNode(
            site=SiteOut.model_validate(node["site"]),
            facilities=[
                FacilityNode(
                    facility=FacilityOut.model_validate(f["facility"]),
                    areas=[AreaNode(area=area_out(db, a["area"]), device_count=a["device_count"]) for a in f["areas"]],
                )
                for f in node["facilities"]
            ],
        )
        for node in site_service.hierarchy(db)
    ]


@router.get("/sites", response_model=list[SiteOut])
def list_sites(_: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> list:
    return site_service.list_sites(db)


@router.post("/sites", response_model=SiteOut, status_code=201)
def create_site(body: SiteIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return site_service.create_site(db, p.actor, body.model_dump(mode="json"))


@router.get("/sites/{site_id}", response_model=SiteOut)
def get_site(site_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return site_service.get_site(db, site_id)


@router.patch("/sites/{site_id}", response_model=SiteOut)
def update_site(site_id: int, body: SiteUpdate, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True, mode="json")
    reason = data.pop("reason", None)
    return site_service.update_site(db, p.actor, site_id, data, reason)


@router.get("/facilities", response_model=list[FacilityOut])
def list_facilities(site_id: int | None = None, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> list:
    return site_service.list_facilities(db, site_id)


@router.post("/facilities", response_model=FacilityOut, status_code=201)
def create_facility(body: FacilityIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    return site_service.create_facility(db, p.actor, body.model_dump())


@router.patch("/facilities/{facility_id}", response_model=FacilityOut)
def update_facility(facility_id: int, body: FacilityUpdate, p: Principal = Depends(MANAGE),
                    db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    reason = data.pop("reason", None)
    return site_service.update_facility(db, p.actor, facility_id, data, reason)


@router.get("/areas", response_model=list[AreaOut])
def list_areas(facility_id: int | None = None, site_id: int | None = None, _: Principal = Depends(VIEW),
               db: Session = Depends(get_db)) -> list[AreaOut]:
    return [area_out(db, a) for a in site_service.list_areas(db, facility_id, site_id)]


@router.post("/areas", response_model=AreaOut, status_code=201)
def create_area(body: AreaIn, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)) -> AreaOut:
    return area_out(db, site_service.create_area(db, p.actor, body.model_dump()))


@router.get("/areas/{area_id}", response_model=AreaOut)
def get_area(area_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> AreaOut:
    return area_out(db, site_service.get_area(db, area_id))


@router.patch("/areas/{area_id}", response_model=AreaOut)
def update_area(area_id: int, body: AreaUpdate, p: Principal = Depends(MANAGE), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    reason = data.pop("reason", None)
    return area_out(db, site_service.update_area(db, p.actor, area_id, data, reason))


@router.get("/areas/{area_id}/profile-assignments", response_model=list[AssignmentOut])
def area_assignments(area_id: int, _: Principal = Depends(VIEW), db: Session = Depends(get_db)) -> list:
    site_service.get_area(db, area_id)
    return [assignment_out(a) for a in profile_service.assignment_history(db, area_id)]


@router.post("/areas/{area_id}/profile-assignments", response_model=AssignmentOut, status_code=201)
def assign_profile(area_id: int, body: AssignmentIn, p: Principal = Depends(require(P.PROFILE_MANAGE)),
                   db: Session = Depends(get_db)) -> AssignmentOut:
    return assignment_out(
        profile_service.assign_profile(db, p.actor, area_id, body.profile_id, body.reason, body.effective_from)
    )
