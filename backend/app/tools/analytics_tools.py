"""Hospital analytics and operational reporting tools (non-PII aggregates)."""

import re
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from backend.app.database.models import Appointment, Department, Doctor, DoctorSchedule
from backend.app.tools.common import error_response, success_response, validate_date_str

_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")


def get_hospital_statistics(
    session: Session,
    *,
    schedule_date: str | None = None,
    month: str | None = None,
) -> dict[str, Any]:
    """Calculate appointment counts, daily/monthly stats, doctor availability, and department reports."""
    if schedule_date:
        try:
            date_filter = validate_date_str(schedule_date).isoformat()
        except ValueError as exc:
            return error_response("get_hospital_statistics", "INVALID_DATE", str(exc))
    else:
        date_filter = None

    if month:
        if not _MONTH_RE.match(month.strip()):
            return error_response(
                "get_hospital_statistics",
                "INVALID_MONTH",
                f"Invalid month '{month}'. Expected YYYY-MM format.",
            )
        month_filter = month.strip()
    else:
        month_filter = None

    # 1. Appointment totals by status
    appt_stmt = select(Appointment.appointment_status, func.count(Appointment.appointment_id)).join(
        DoctorSchedule, Appointment.schedule_id == DoctorSchedule.schedule_id
    )
    if date_filter:
        appt_stmt = appt_stmt.where(DoctorSchedule.schedule_date == date_filter)
    if month_filter:
        appt_stmt = appt_stmt.where(DoctorSchedule.schedule_date.like(f"{month_filter}-%"))
    appt_stmt = appt_stmt.group_by(Appointment.appointment_status)

    status_counts = {status or "Unknown": count for status, count in session.execute(appt_stmt).all()}
    total_appointments = sum(status_counts.values())

    # 2. Daily appointment breakdown
    daily_stmt = (
        select(
            DoctorSchedule.schedule_date,
            func.count(Appointment.appointment_id).label("total_appointments"),
            func.sum(case((Appointment.appointment_status == "Booked", 1), else_=0)).label("booked"),
            func.sum(case((Appointment.appointment_status == "Cancelled", 1), else_=0)).label("cancelled"),
        )
        .join(Appointment, Appointment.schedule_id == DoctorSchedule.schedule_id)
    )
    if date_filter:
        daily_stmt = daily_stmt.where(DoctorSchedule.schedule_date == date_filter)
    if month_filter:
        daily_stmt = daily_stmt.where(DoctorSchedule.schedule_date.like(f"{month_filter}-%"))
    daily_stmt = daily_stmt.group_by(DoctorSchedule.schedule_date).order_by(DoctorSchedule.schedule_date.asc())

    daily_breakdown = [
        {
            "date": row.schedule_date,
            "total_appointments": row.total_appointments,
            "booked": int(row.booked or 0),
            "cancelled": int(row.cancelled or 0),
        }
        for row in session.execute(daily_stmt).all()
    ]

    # 3. Monthly appointment breakdown
    month_expr = func.substr(DoctorSchedule.schedule_date, 1, 7)
    monthly_stmt = (
        select(
            month_expr.label("month"),
            func.count(Appointment.appointment_id).label("total_appointments"),
            func.sum(case((Appointment.appointment_status == "Booked", 1), else_=0)).label("booked"),
            func.sum(case((Appointment.appointment_status == "Cancelled", 1), else_=0)).label("cancelled"),
        )
        .join(Appointment, Appointment.schedule_id == DoctorSchedule.schedule_id)
    )
    if date_filter:
        monthly_stmt = monthly_stmt.where(DoctorSchedule.schedule_date == date_filter)
    if month_filter:
        monthly_stmt = monthly_stmt.where(DoctorSchedule.schedule_date.like(f"{month_filter}-%"))
    monthly_stmt = monthly_stmt.group_by(month_expr).order_by(month_expr.asc())

    monthly_breakdown = [
        {
            "month": row.month,
            "total_appointments": row.total_appointments,
            "booked": int(row.booked or 0),
            "cancelled": int(row.cancelled or 0),
        }
        for row in session.execute(monthly_stmt).all()
    ]

    # 4. Doctor availability statistics
    doc_sched_stmt = select(
        Doctor.doctor_id,
        Doctor.doctor_name,
        Doctor.specialization,
        func.count(DoctorSchedule.schedule_id).label("total_slots"),
        func.sum(case((DoctorSchedule.availability_status == "Available", 1), else_=0)).label("available_slots"),
        func.sum(case((DoctorSchedule.availability_status == "Booked", 1), else_=0)).label("booked_slots"),
    ).outerjoin(DoctorSchedule, Doctor.doctor_id == DoctorSchedule.doctor_id)
    if date_filter:
        doc_sched_stmt = doc_sched_stmt.where(DoctorSchedule.schedule_date == date_filter)
    if month_filter:
        doc_sched_stmt = doc_sched_stmt.where(DoctorSchedule.schedule_date.like(f"{month_filter}-%"))
    doc_sched_stmt = doc_sched_stmt.group_by(Doctor.doctor_id).order_by(Doctor.doctor_id.asc())

    doctor_availability = [
        {
            "doctor_id": r.doctor_id,
            "doctor_name": r.doctor_name,
            "specialization": r.specialization,
            "total_slots": int(r.total_slots or 0),
            "available_slots": int(r.available_slots or 0),
            "booked_slots": int(r.booked_slots or 0),
        }
        for r in session.execute(doc_sched_stmt).all()
    ]

    # 5. Department-wise report
    dept_stmt = (
        select(
            Department.department_id,
            Department.department_name,
            func.count(func.distinct(Doctor.doctor_id)).label("doctor_count"),
            func.count(func.distinct(Appointment.appointment_id)).label("appointment_count"),
        )
        .outerjoin(Doctor, Department.department_id == Doctor.department_id)
        .outerjoin(Appointment, Doctor.doctor_id == Appointment.doctor_id)
        .group_by(Department.department_id)
        .order_by(Department.department_id.asc())
    )
    department_report = [
        {
            "department_id": r.department_id,
            "department_name": r.department_name,
            "doctor_count": int(r.doctor_count or 0),
            "appointment_count": int(r.appointment_count or 0),
        }
        for r in session.execute(dept_stmt).all()
    ]

    return success_response(
        "get_hospital_statistics",
        {
            "filters": {"schedule_date": date_filter, "month": month_filter},
            "summary": {
                "total_departments": len(department_report),
                "total_doctors": len(doctor_availability),
                "total_appointments": total_appointments,
                "appointments_by_status": status_counts,
                "total_schedule_slots": sum(d["total_slots"] for d in doctor_availability),
                "available_schedule_slots": sum(d["available_slots"] for d in doctor_availability),
                "booked_schedule_slots": sum(d["booked_slots"] for d in doctor_availability),
            },
            "daily_breakdown": daily_breakdown,
            "monthly_breakdown": monthly_breakdown,
            "doctor_availability": doctor_availability,
            "department_report": department_report,
        },
        message="Computed hospital operational statistics.",
    )
