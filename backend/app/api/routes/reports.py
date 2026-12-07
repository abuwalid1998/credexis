from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_roles
from app.core.database import get_db, utcnow
from app.core.security import Role
from app.models import LoanApplication, User
from app.services import reports
from app.services.audit import audit
from app.worker import dispatch

router = APIRouter(tags=["reports"])

REPORT_ROLES = (Role.ADMIN, Role.AUDITOR, Role.HEAD_OF_CREDIT, Role.CHIEF_CREDIT_OFFICER, Role.CREDIT_QC,
                Role.OPERATIONS)
can_report = require_roles(*REPORT_ROLES)
REFRESH_ROLES = (Role.ADMIN, Role.HEAD_OF_CREDIT, Role.CHIEF_CREDIT_OFFICER, Role.OPERATIONS)


def _filters(date_from: date | None = None, date_to: date | None = None, product_code: str | None = None,
             branch: str | None = None) -> reports.Filters:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(400, "The start date must be on or before the end date")
    return reports.Filters(date_from, date_to, product_code or None, branch or None)


def _respond(name: str, rows: list[dict], fmt: str | None, f: reports.Filters, db: Session, user: User,
             request: Request, extra: dict | None = None):
    if fmt == "csv":
        audit(db, user, "report.exported", "report", name, {**{k: str(v) for k, v in f.as_dict().items() if v},
                                                              "rows": len(rows)}, client_ip(request))
        db.commit()
        stamp = utcnow().strftime("%Y%m%d")
        return Response(reports.to_csv(name, rows), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="credexis-{name}-{stamp}.csv"'})
    return {"filters": f.as_dict(), "count": len(rows), "items": rows, **(extra or {})}


@router.get("/reports/options")
def options(db: Session = Depends(get_db), _: User = Depends(can_report)):
    rows = db.execute(select(LoanApplication.product_code, LoanApplication.branch)
                      .where(LoanApplication.status != "DRAFT")).all()
    _, labels = reports._bucket_labels(db)
    return {"products": sorted({r[0] for r in rows if r[0]}), "branches": sorted({r[1] for r in rows if r[1]}),
            "dpd_buckets": labels}


@router.get("/reports/summary")
def summary(f: reports.Filters = Depends(_filters), db: Session = Depends(get_db), user: User = Depends(can_report)):
    if reports.sync_is_stale(db):
        reports.mark_sync_started(db)
        db.commit()
        dispatch("loan_performance")
    return reports.summary(db, f)


@router.get("/reports/approved")
def approved(request: Request, format: str | None = None, f: reports.Filters = Depends(_filters),
             db: Session = Depends(get_db), user: User = Depends(can_report)):
    return _respond("approved", reports.approved_report(db, f), format, f, db, user, request)


@router.get("/reports/declined")
def declined(request: Request, format: str | None = None, f: reports.Filters = Depends(_filters),
             db: Session = Depends(get_db), user: User = Depends(can_report)):
    return _respond("declined", reports.declined_report(db, f), format, f, db, user, request)


@router.get("/reports/past-due")
def past_due(request: Request, format: str | None = None, bucket: str | None = None,
             f: reports.Filters = Depends(_filters), db: Session = Depends(get_db), user: User = Depends(can_report)):
    rows = reports.past_due_report(db, f, bucket or None)
    return _respond("past-due", rows, format, f, db, user, request, {"performance_sync": reports.sync_state(db)})


@router.get("/reports/delayed")
def delayed(request: Request, format: str | None = None, f: reports.Filters = Depends(_filters),
            db: Session = Depends(get_db), user: User = Depends(can_report)):
    return _respond("delayed", reports.delayed_report(db, f), format, f, db, user, request)


@router.get("/reports/exceptions")
def exceptions(request: Request, format: str | None = None, status: str | None = None,
               f: reports.Filters = Depends(_filters), db: Session = Depends(get_db), user: User = Depends(can_report)):
    return _respond("exceptions", reports.exceptions_report(db, f, status or None), format, f, db, user, request)


@router.post("/reports/past-due/refresh")
def refresh(request: Request, db: Session = Depends(get_db), user: User = Depends(require_roles(*REFRESH_ROLES))):
    if reports.sync_state(db).get("status") == "RUNNING" and not reports.sync_is_stale(db):
        return reports.sync_state(db)
    reports.mark_sync_started(db)
    audit(db, user, "report.performance_refresh", "report", "past-due", None, client_ip(request))
    db.commit()
    dispatch("loan_performance")
    return reports.sync_state(db)
