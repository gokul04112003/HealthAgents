"""Protected patient directory, profile, and appointment history endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import Patient
from backend.app.services.auth import AuthContext, require_auth, require_staff
from backend.app.tools.common import success_response
from backend.app.tools.patient_tools import get_patient_appointments, get_patient_details

router = APIRouter(prefix="/api/patients", tags=["Patients"])


@router.get("")
def list_patients(
    query: str | None = Query(default=None),
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Search or list all patients (requires staff authorization)."""
    stmt = select(Patient).order_by(Patient.patient_id.asc())
    if query and query.strip():
        pat = f"%{query.strip()}%"
        stmt = stmt.where(
            or_(
                Patient.patient_id.ilike(pat),
                Patient.patient_name.ilike(pat),
                Patient.phone.ilike(pat),
                Patient.email.ilike(pat),
            )
        )
    rows = session.execute(stmt).scalars().all()
    items = [
        {
            "patient_id": p.patient_id,
            "patient_name": p.patient_name,
            "age": p.age,
            "gender": p.gender,
            "phone": p.phone,
            "email": p.email,
        }
        for p in rows
    ]
    return success_response("list_patients", items, count=len(items))


@router.get("/{patient_id}")
def patient_profile(
    patient_id: str,
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict:
    """Retrieve a single patient profile (staff or matching verified patient only)."""
    res = get_patient_details(
        session,
        patient_id=patient_id,
        requester_patient_id=auth.patient_id,
        is_admin=(auth.role == "staff"),
    )
    if not res["ok"]:
        code = res["error"]["code"]
        http_status = (
            status.HTTP_403_FORBIDDEN
            if code == "UNAUTHORIZED"
            else status.HTTP_404_NOT_FOUND
            if code == "PATIENT_NOT_FOUND"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=http_status, detail=res["error"])
    return res


@router.get("/{patient_id}/appointments")
def patient_appointments(
    patient_id: str,
    status_filter: str | None = Query(default=None, alias="status"),
    upcoming_only: bool = Query(default=False),
    past_only: bool = Query(default=False),
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict:
    """Retrieve authorized appointment history for a patient."""
    res = get_patient_appointments(
        session,
        patient_id=patient_id,
        status=status_filter,
        upcoming_only=upcoming_only,
        past_only=past_only,
        requester_patient_id=auth.patient_id,
        is_admin=(auth.role == "staff"),
    )
    if not res["ok"]:
        code = res["error"]["code"]
        http_status = (
            status.HTTP_403_FORBIDDEN
            if code == "UNAUTHORIZED"
            else status.HTTP_404_NOT_FOUND
            if code == "PATIENT_NOT_FOUND"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=http_status, detail=res["error"])
    return res
