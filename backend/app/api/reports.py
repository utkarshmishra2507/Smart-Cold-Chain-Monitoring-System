"""Report endpoints: JSON preview, CSV and PDF download (every generation is audited)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.errors import PermissionDeniedError
from app.database.session import get_db
from app.security.dependencies import Principal, require
from app.security.permissions import P
from app.services import reports

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("")
def report_catalogue(_: Principal = Depends(require(P.REPORT_VIEW))) -> list[dict[str, Any]]:
    return [{"type": k, "title": v, "formats": ["json", "csv", "pdf"],
             "requires": "audit.view" if k == "audit" else "report.view"} for k, v in reports.REPORT_TYPES.items()]


@router.get("/{report_type}")
def generate_report(
    report_type: str,
    format: Literal["json", "csv", "pdf"] = "json",  # noqa: A002 - query parameter name
    device_id: int | None = None,
    area_id: int | None = None,
    site_id: int | None = None,
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    tz: str | None = Query(default=None, max_length=64),
    entity_type: str | None = None,
    action: str | None = None,
    actor: str | None = None,
    p: Principal = Depends(require(P.REPORT_VIEW)),
    db: Session = Depends(get_db),
) -> Response:
    if report_type == "audit" and not p.has(P.AUDIT_VIEW):
        raise PermissionDeniedError("the audit trail report requires the audit.view permission")
    params = {"device_id": device_id, "area_id": area_id, "site_id": site_id, "date_from": date_from,
              "date_to": date_to, "entity_type": entity_type, "action": action, "actor": actor}
    report = reports.generate(db, p.actor, report_type, params, tz, format)
    stamp = report.generated_at.strftime("%Y%m%dT%H%M%SZ")
    filename = f"coldchain-{report_type}-{stamp}.{format}"
    if format == "csv":
        return Response(reports.render_csv(report).encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    if format == "pdf":
        return Response(reports.render_pdf(report), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    return JSONResponse(jsonable_encoder(reports.render_json(report)))
