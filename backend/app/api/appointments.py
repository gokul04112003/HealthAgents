"""Appointment listing, booking, cancellation, and rescheduling REST endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.schemas.api import (
    BookAppointmentRequest,
    CancelAppointmentRequest,
    RescheduleAppointmentRequest,
)
from backend.app.services.auth import AuthContext, require_auth
from backend.app.tools.appointment_tools import (
    book_appointment,
    cancel_appointment,
    get_all_appointments,
    reschedule_appointment,
)

router = APIRouter(prefix="/api/appointments", tags=["Appointments"])


def _map_appointment_error(code: str) -> int:
    if code in ("UNAUTHORIZED", "PATIENT_BLOCKED", "PATIENT_DELETED"):
        return status.HTTP_403_FORBIDDEN
    if code in ("PATIENT_NOT_FOUND", "SCHEDULE_NOT_FOUND", "APPOINTMENT_NOT_FOUND"):
        return status.HTTP_404_NOT_FOUND
    if code in ("SLOT_UNAVAILABLE", "DUPLICATE_SLOT_BOOKING", "PATIENT_TIME_CONFLICT", "CONFLICT_INTEGRITY_ERROR"):
        return status.HTTP_409_CONFLICT
    return status.HTTP_400_BAD_REQUEST


@router.get("")
def list_appointments(
    status_filter: str | None = Query(default=None, alias="status"),
    doctor_id: str | None = Query(default=None),
    schedule_date: str | None = Query(default=None),
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict:
    """List all appointments (staff), doctor appointments (doctor), or scoped patient appointments."""
    res = get_all_appointments(
        session,
        status=status_filter,
        doctor_id=doctor_id,
        schedule_date=schedule_date,
        is_admin=(auth.role == "staff"),
        requester_patient_id=auth.patient_id,
        requester_doctor_id=auth.doctor_id,
    )
    if not res["ok"]:
        raise HTTPException(status_code=_map_appointment_error(res["error"]["code"]), detail=res["error"])
    return res


@router.post("/book")
def book(
    payload: BookAppointmentRequest,
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict:
    """Validate and book an appointment (returns confirmation details when confirmed=False)."""
    res = book_appointment(
        session,
        patient_id=payload.patient_id,
        schedule_id=payload.schedule_id,
        doctor_id=payload.doctor_id,
        reason=payload.reason,
        confirmed=payload.confirmed,
        requester_patient_id=auth.patient_id,
        is_admin=(auth.role == "staff"),
    )
    if not res["ok"]:
        raise HTTPException(status_code=_map_appointment_error(res["error"]["code"]), detail=res["error"])
    return res


@router.post("/{appointment_id}/cancel")
def cancel(
    appointment_id: str,
    payload: CancelAppointmentRequest,
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict:
    """Cancel an appointment while preserving history (requires confirmed=True to commit)."""
    res = cancel_appointment(
        session,
        appointment_id=appointment_id,
        reason=payload.reason,
        confirmed=payload.confirmed,
        requester_patient_id=auth.patient_id,
        is_admin=(auth.role == "staff"),
    )
    if not res["ok"]:
        raise HTTPException(status_code=_map_appointment_error(res["error"]["code"]), detail=res["error"])
    return res


@router.post("/{appointment_id}/reschedule")
def reschedule(
    appointment_id: str,
    payload: RescheduleAppointmentRequest,
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict:
    """Reschedule an appointment atomically (requires confirmed=True to commit)."""
    res = reschedule_appointment(
        session,
        appointment_id=appointment_id,
        new_schedule_id=payload.new_schedule_id,
        reason=payload.reason,
        confirmed=payload.confirmed,
        requester_patient_id=auth.patient_id,
        is_admin=(auth.role == "staff"),
    )
    if not res["ok"]:
        raise HTTPException(status_code=_map_appointment_error(res["error"]["code"]), detail=res["error"])
    return res
