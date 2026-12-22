"""Protected patient directory, profile, and appointment history endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import Appointment, Patient
from backend.app.schemas.api import (
    PatientBlockRequest,
    PatientCreateRequest,
    PatientUpdateRequest,
)
from backend.app.services.auth import AuthContext, require_auth, require_staff
from backend.app.tools.common import success_response
from backend.app.tools.patient_tools import (
    block_patient_booking,
    create_patient_by_staff,
    delete_patient_by_staff,
    get_patient_appointments,
    get_patient_details,
    serialize_patient,
    unblock_patient_booking,
    update_patient_by_staff,
)

router = APIRouter(prefix="/api/patients", tags=["Patients"])


@router.get("")
def list_patients(
    query: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Search or list all patients with status and appointment counts (requires staff authorization)."""
    stmt = select(Patient).order_by(Patient.patient_id.asc())
    if status_filter and status_filter.strip():
        stmt = stmt.where(Patient.status.ilike(status_filter.strip()))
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
    counts_rows = session.execute(
        select(Appointment.patient_id, func.count(Appointment.appointment_id)).group_by(Appointment.patient_id)
    ).all()
    appt_counts = {str(pid): int(cnt) for pid, cnt in counts_rows}
    items = [serialize_patient(p, appointment_count=appt_counts.get(p.patient_id, 0)) for p in rows]
    return success_response("list_patients", items, count=len(items))


def _raise_patient_err(res: dict) -> None:
    code = res["error"]["code"]
    if code == "PATIENT_NOT_FOUND":
        http_status = status.HTTP_404_NOT_FOUND
    elif code in ("PATIENT_ALREADY_EXISTS", "ALREADY_DELETED"):
        http_status = status.HTTP_409_CONFLICT
    elif code in ("UNAUTHORIZED", "PATIENT_DELETED"):
        http_status = status.HTTP_403_FORBIDDEN
    else:
        http_status = status.HTTP_400_BAD_REQUEST
    raise HTTPException(status_code=http_status, detail=res["error"])


@router.post("")
def staff_create_patient(
    payload: PatientCreateRequest,
    staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Create a new patient record (staff-only)."""
    res = create_patient_by_staff(
        session,
        patient_name=payload.patient_name,
        age=payload.age,
        gender=payload.gender,
        phone=payload.phone,
        email=payload.email,
        whatsapp_number=payload.whatsapp_number,
        actor_id=staff.staff_id or "staff",
    )
    if not res["ok"]:
        _raise_patient_err(res)
    return res


@router.put("/{patient_id}")
def staff_update_patient(
    patient_id: str,
    payload: PatientUpdateRequest,
    staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Update a patient record (staff-only)."""
    res = update_patient_by_staff(
        session,
        patient_id=patient_id,
        patient_name=payload.patient_name,
        age=payload.age,
        gender=payload.gender,
        phone=payload.phone,
        email=payload.email,
        whatsapp_number=payload.whatsapp_number,
        actor_id=staff.staff_id or "staff",
    )
    if not res["ok"]:
        _raise_patient_err(res)
    return res


@router.post("/{patient_id}/block")
def staff_block_patient(
    patient_id: str,
    payload: PatientBlockRequest,
    staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Block a patient from booking new appointments (staff-only)."""
    res = block_patient_booking(
        session,
        patient_id=patient_id,
        reason=payload.reason,
        actor_id=staff.staff_id or "staff",
    )
    if not res["ok"]:
        _raise_patient_err(res)
    return res


@router.post("/{patient_id}/unblock")
def staff_unblock_patient(
    patient_id: str,
    staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Unblock a patient so they can book appointments again (staff-only)."""
    res = unblock_patient_booking(
        session,
        patient_id=patient_id,
        actor_id=staff.staff_id or "staff",
    )
    if not res["ok"]:
        _raise_patient_err(res)
    return res


@router.delete("/{patient_id}")
def staff_delete_patient(
    patient_id: str,
    staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Delete or soft-delete a patient record safely (staff-only)."""
    res = delete_patient_by_staff(
        session,
        patient_id=patient_id,
        actor_id=staff.staff_id or "staff",
    )
    if not res["ok"]:
        _raise_patient_err(res)
    return res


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
