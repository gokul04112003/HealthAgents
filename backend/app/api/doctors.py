"""Doctor, department, schedule, and availability REST endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.tools.doctor_tools import (
    get_all_doctors,
    get_doctor_details,
    search_departments,
    search_doctors,
)
from backend.app.tools.schedule_tools import (
    get_available_doctors_by_date,
    get_available_slots,
    get_doctor_schedule,
)

router = APIRouter(prefix="/api", tags=["Doctors & Availability"])


@router.get("/doctors")
def list_or_search_doctors(
    query: str | None = Query(default=None),
    specialization: str | None = Query(default=None),
    department: str | None = Query(default=None),
    max_fee: float | None = Query(default=None, ge=0),
    session: Session = Depends(get_db),
) -> dict:
    """List all doctors or filter by name, specialization, department, or max fee."""
    if any(v is not None and str(v).strip() != "" for v in (query, specialization, department)) or max_fee is not None:
        res = search_doctors(
            session,
            query=query,
            specialization=specialization,
            department=department,
            max_fee=max_fee,
        )
    else:
        res = get_all_doctors(session)
    if not res["ok"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res["error"])
    return res


@router.get("/doctors/{doctor_id}")
def doctor_detail(doctor_id: str, session: Session = Depends(get_db)) -> dict:
    """Retrieve a single doctor profile with department details and available slot count."""
    res = get_doctor_details(session, doctor_id=doctor_id)
    if not res["ok"]:
        code = res["error"]["code"]
        http_status = status.HTTP_404_NOT_FOUND if code == "DOCTOR_NOT_FOUND" else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=http_status, detail=res["error"])
    return res


@router.get("/departments")
def list_departments(
    query: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> dict:
    """List or search hospital departments with doctor counts."""
    res = search_departments(session, query=query)
    if not res["ok"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res["error"])
    return res


@router.get("/schedules/{doctor_id}")
def doctor_schedule(
    doctor_id: str,
    schedule_date: str | None = Query(default=None),
    include_booked: bool = Query(default=True),
    session: Session = Depends(get_db),
) -> dict:
    """Retrieve schedule slots for a given doctor."""
    res = get_doctor_schedule(
        session,
        doctor_id=doctor_id,
        schedule_date=schedule_date,
        include_booked=include_booked,
    )
    if not res["ok"]:
        code = res["error"]["code"]
        http_status = status.HTTP_404_NOT_FOUND if code == "DOCTOR_NOT_FOUND" else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=http_status, detail=res["error"])
    return res


@router.get("/availability/slots")
def available_slots(
    doctor_id: str | None = Query(default=None),
    department: str | None = Query(default=None),
    specialization: str | None = Query(default=None),
    schedule_date: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    start_time_after: str | None = Query(default=None),
    start_time_before: str | None = Query(default=None),
    include_past: bool = Query(default=False),
    session: Session = Depends(get_db),
) -> dict:
    """Search unbooked available time slots matching filters."""
    res = get_available_slots(
        session,
        doctor_id=doctor_id,
        department=department,
        specialization=specialization,
        schedule_date=schedule_date,
        start_date=start_date,
        end_date=end_date,
        start_time_after=start_time_after,
        start_time_before=start_time_before,
        include_past=include_past,
    )
    if not res["ok"]:
        code = res["error"]["code"]
        http_status = status.HTTP_404_NOT_FOUND if code == "DOCTOR_NOT_FOUND" else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=http_status, detail=res["error"])
    return res


@router.get("/availability/doctors")
def available_doctors(
    schedule_date: str = Query(..., description="YYYY-MM-DD"),
    department: str | None = Query(default=None),
    specialization: str | None = Query(default=None),
    start_time_after: str | None = Query(default=None),
    start_time_before: str | None = Query(default=None),
    include_past: bool = Query(default=False),
    session: Session = Depends(get_db),
) -> dict:
    """List doctors with at least one available slot on the target date."""
    res = get_available_doctors_by_date(
        session,
        schedule_date=schedule_date,
        department=department,
        specialization=specialization,
        start_time_after=start_time_after,
        start_time_before=start_time_before,
        include_past=include_past,
    )
    if not res["ok"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res["error"])
    return res
