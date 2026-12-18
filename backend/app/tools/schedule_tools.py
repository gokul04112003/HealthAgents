"""Doctor schedule and availability calculation tools."""

from datetime import datetime
from typing import Any

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.app.database.models import Appointment, Department, Doctor, DoctorSchedule
from backend.app.tools.common import (
    error_response,
    hospital_now,
    parse_slot_datetime,
    success_response,
    validate_date_str,
    validate_time_str,
)


def _serialize_slot(slot: DoctorSchedule, doctor: Doctor | None = None) -> dict[str, Any]:
    doc = doctor or slot.doctor
    return {
        "schedule_id": slot.schedule_id,
        "doctor_id": slot.doctor_id,
        "doctor_name": doc.doctor_name if doc else None,
        "specialization": doc.specialization if doc else None,
        "department_id": doc.department_id if doc else None,
        "department_name": doc.department.department_name if (doc and doc.department) else None,
        "schedule_date": slot.schedule_date,
        "start_time": slot.start_time,
        "end_time": slot.end_time,
        "availability_status": slot.availability_status,
    }


def _active_booking_exists_subquery():
    return exists().where(
        and_(
            Appointment.schedule_id == DoctorSchedule.schedule_id,
            Appointment.appointment_status == "Booked",
        )
    )


def get_doctor_schedule(
    session: Session,
    *,
    doctor_id: str,
    schedule_date: str | None = None,
    include_booked: bool = True,
) -> dict[str, Any]:
    """Retrieve schedule slots for a specific doctor, optionally filtered by date."""
    doc_id = (doctor_id or "").strip().upper()
    if not doc_id:
        return error_response("get_doctor_schedule", "MISSING_PARAMETER", "doctor_id is required.")

    doctor = session.execute(
        select(Doctor).options(joinedload(Doctor.department)).where(Doctor.doctor_id == doc_id)
    ).scalar_one_or_none()
    if not doctor:
        return error_response(
            "get_doctor_schedule",
            "DOCTOR_NOT_FOUND",
            f"Doctor '{doc_id}' was not found.",
        )

    stmt = (
        select(DoctorSchedule)
        .where(DoctorSchedule.doctor_id == doc_id)
        .order_by(DoctorSchedule.schedule_date.asc(), DoctorSchedule.start_time.asc())
    )

    if schedule_date:
        try:
            validated = validate_date_str(schedule_date)
        except ValueError as exc:
            return error_response("get_doctor_schedule", "INVALID_DATE", str(exc))
        stmt = stmt.where(DoctorSchedule.schedule_date == validated.isoformat())

    if not include_booked:
        stmt = stmt.where(
            DoctorSchedule.availability_status == "Available",
            ~_active_booking_exists_subquery(),
        )

    slots = session.execute(stmt).scalars().all()
    items = [_serialize_slot(slot, doctor=doctor) for slot in slots]
    return success_response(
        "get_doctor_schedule",
        items,
        count=len(items),
        message=f"Retrieved {len(items)} schedule slot(s) for {doctor.doctor_name}.",
    )


def get_available_slots(
    session: Session,
    *,
    doctor_id: str | None = None,
    department: str | None = None,
    specialization: str | None = None,
    schedule_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    start_time_after: str | None = None,
    start_time_before: str | None = None,
    include_past: bool = False,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """Find available, unbooked schedule slots matching doctor/department/date/time filters."""
    if doctor_id and doctor_id.strip():
        doc_id = doctor_id.strip().upper()
        exists_doc = session.execute(select(Doctor.doctor_id).where(Doctor.doctor_id == doc_id)).scalar_one_or_none()
        if not exists_doc:
            return error_response(
                "get_available_slots",
                "DOCTOR_NOT_FOUND",
                f"Doctor '{doc_id}' was not found.",
            )
    else:
        doc_id = None

    try:
        date_eq = validate_date_str(schedule_date).isoformat() if schedule_date else None
        date_from = validate_date_str(start_date).isoformat() if start_date else None
        date_to = validate_date_str(end_date).isoformat() if end_date else None
        time_after = validate_time_str(start_time_after).strftime("%H:%M") if start_time_after else None
        time_before = validate_time_str(start_time_before).strftime("%H:%M") if start_time_before else None
    except ValueError as exc:
        return error_response("get_available_slots", "INVALID_DATETIME_FILTER", str(exc))

    stmt = (
        select(DoctorSchedule)
        .join(Doctor, DoctorSchedule.doctor_id == Doctor.doctor_id)
        .outerjoin(Department, Doctor.department_id == Department.department_id)
        .options(joinedload(DoctorSchedule.doctor).joinedload(Doctor.department))
        .where(
            DoctorSchedule.availability_status == "Available",
            ~_active_booking_exists_subquery(),
        )
    )

    if doc_id:
        stmt = stmt.where(DoctorSchedule.doctor_id == doc_id)

    if department and department.strip():
        dept_pattern = f"%{department.strip()}%"
        stmt = stmt.where(
            or_(
                Doctor.department_id.ilike(dept_pattern),
                Department.department_name.ilike(dept_pattern),
            )
        )

    if specialization and specialization.strip():
        spec_raw = specialization.strip()
        stem = spec_raw.lower()
        for suffix in ("ologist", "ology", "ist", "ician", "surgeon"):
            if stem.endswith(suffix) and len(stem) > len(suffix) + 2:
                stem = stem[: -len(suffix)]
                break
        stmt = stmt.where(
            or_(
                Doctor.specialization.ilike(f"%{spec_raw}%"),
                Doctor.specialization.ilike(f"%{stem}%"),
                Department.department_name.ilike(f"%{spec_raw}%"),
                Department.department_name.ilike(f"%{stem}%"),
            )
        )

    if date_eq:
        stmt = stmt.where(DoctorSchedule.schedule_date == date_eq)
    if date_from:
        stmt = stmt.where(DoctorSchedule.schedule_date >= date_from)
    if date_to:
        stmt = stmt.where(DoctorSchedule.schedule_date <= date_to)
    if time_after:
        stmt = stmt.where(DoctorSchedule.start_time >= time_after)
    if time_before:
        stmt = stmt.where(DoctorSchedule.start_time < time_before)

    stmt = stmt.order_by(
        DoctorSchedule.schedule_date.asc(),
        DoctorSchedule.start_time.asc(),
        DoctorSchedule.doctor_id.asc(),
    )

    slots = session.execute(stmt).scalars().unique().all()
    current_dt = hospital_now(now_override)
    items: list[dict[str, Any]] = []
    for slot in slots:
        if not include_past:
            slot_dt = parse_slot_datetime(slot.schedule_date, slot.start_time)
            if slot_dt < current_dt:
                continue
        items.append(_serialize_slot(slot))

    return success_response(
        "get_available_slots",
        items,
        count=len(items),
        message=f"Found {len(items)} available slot(s).",
    )


def get_available_doctors_by_date(
    session: Session,
    *,
    schedule_date: str,
    department: str | None = None,
    specialization: str | None = None,
    start_time_after: str | None = None,
    start_time_before: str | None = None,
    include_past: bool = False,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """List doctors who have at least one available slot on the specified date."""
    try:
        validated_date = validate_date_str(schedule_date).isoformat()
    except ValueError as exc:
        return error_response("get_available_doctors_by_date", "INVALID_DATE", str(exc))

    slots_result = get_available_slots(
        session,
        department=department,
        specialization=specialization,
        schedule_date=validated_date,
        start_time_after=start_time_after,
        start_time_before=start_time_before,
        include_past=include_past,
        now_override=now_override,
    )
    if not slots_result["ok"]:
        return error_response(
            "get_available_doctors_by_date",
            slots_result["error"]["code"],
            slots_result["error"]["message"],
            details=slots_result["error"].get("details"),
        )

    grouped: dict[str, dict[str, Any]] = {}
    for slot in slots_result["data"]:
        doc_id = slot["doctor_id"]
        if doc_id not in grouped:
            grouped[doc_id] = {
                "doctor_id": doc_id,
                "doctor_name": slot["doctor_name"],
                "specialization": slot["specialization"],
                "department_id": slot["department_id"],
                "department_name": slot["department_name"],
                "earliest_slot": {
                    "schedule_id": slot["schedule_id"],
                    "start_time": slot["start_time"],
                    "end_time": slot["end_time"],
                },
                "available_slots": [],
            }
        grouped[doc_id]["available_slots"].append(
            {
                "schedule_id": slot["schedule_id"],
                "start_time": slot["start_time"],
                "end_time": slot["end_time"],
            }
        )

    doctors_list = list(grouped.values())
    return success_response(
        "get_available_doctors_by_date",
        doctors_list,
        count=len(doctors_list),
        message=f"Found {len(doctors_list)} available doctor(s) on {validated_date}.",
    )
