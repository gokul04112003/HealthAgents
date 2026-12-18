"""Analytics, recent activity audit feed, and hospital knowledge search endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import AuditLog, Patient
from backend.app.tools.analytics_tools import get_hospital_statistics
from backend.app.tools.common import hospital_now, success_response
from backend.app.tools.knowledge_tools import hospital_document_search

router = APIRouter(prefix="/api", tags=["Analytics & Knowledge"])


@router.get("/analytics")
def analytics_dashboard(
    schedule_date: str | None = Query(default=None),
    month: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> dict:
    """Return aggregate hospital statistics, patient/doctor counts, and today's summary."""
    res = get_hospital_statistics(session, schedule_date=schedule_date, month=month)
    if not res["ok"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res["error"])

    total_patients = session.execute(select(func.count(Patient.patient_id))).scalar_one()
    today_str = hospital_now().date().isoformat()
    today_stats = get_hospital_statistics(session, schedule_date=today_str)

    res["data"]["summary"]["total_patients"] = int(total_patients or 0)
    res["data"]["summary"]["today_date"] = today_str
    res["data"]["summary"]["today_appointments"] = (
        today_stats["data"]["summary"]["total_appointments"] if today_stats["ok"] else 0
    )
    return res


@router.get("/analytics/activity")
def recent_activity(
    limit: int = Query(default=12, ge=1, le=50),
    session: Session = Depends(get_db),
) -> dict:
    """Return recent non-PII operational audit events for dashboard activity feed."""
    try:
        rows = session.execute(
            select(AuditLog).order_by(AuditLog.audit_id.desc()).limit(limit)
        ).scalars().all()
    except Exception:
        rows = []

    items = [
        {
            "audit_id": r.audit_id,
            "event_type": r.event_type,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "actor_type": r.actor_type,
            "details": r.details,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return success_response("recent_activity", items, count=len(items))


@router.get("/knowledge/search")
def search_knowledge(
    query: str = Query(..., min_length=1),
    top_k: int = Query(default=4, ge=1, le=10),
) -> dict:
    """Search approved hospital policy, FAQ, and service documents."""
    res = hospital_document_search(query, top_k=top_k)
    if not res["ok"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res["error"])
    return res
