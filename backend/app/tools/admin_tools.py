"""Staff/Admin CRUD tools for departments, specializations, doctors, and schedules."""

from datetime import date, timedelta
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.app.database.models import (
    Appointment,
    Department,
    Doctor,
    DoctorSchedule,
    Specialization,
)
from backend.app.tools.common import (
    begin_immediate,
    error_response,
    record_audit_log,
    success_response,
    times_overlap,
    validate_date_str,
    validate_slot_window,
    validate_time_str,
)

_DEP_ID_RE = re.compile(r"^DEP(\d+)$", re.IGNORECASE)
_DOC_ID_RE = re.compile(r"^D(\d+)$", re.IGNORECASE)
_SPEC_ID_RE = re.compile(r"^SPEC(\d+)$", re.IGNORECASE)


def _next_id(existing: list[str], pattern: re.Pattern[str], prefix: str, start: int, pad: int = 0) -> str:
    max_num = start
    for item in existing:
        if m := pattern.match(item or ""):
            max_num = max(max_num, int(m.group(1)))
    num = max_num + 1
    return f"{prefix}{num:0{pad}d}" if pad else f"{prefix}{num}"


# ---------------------------------------------------------------------------
# Departments CRUD
# ---------------------------------------------------------------------------

def create_department(
    session: Session,
    *,
    department_name: str,
    description: str | None = None,
    department_id: str | None = None,
) -> dict[str, Any]:
    name = (department_name or "").strip()
    if len(name) < 2:
        return error_response("create_department", "INVALID_NAME", "Department name must be at least 2 characters.")

    dup = session.execute(
        select(Department).where(func.lower(Department.department_name) == name.lower())
    ).scalar_one_or_none()
    if dup:
        return error_response(
            "create_department",
            "DUPLICATE_DEPARTMENT",
            f"Department '{dup.department_name}' already exists ({dup.department_id}).",
        )

    begin_immediate(session)
    dep_id = (department_id or "").strip().upper() or _next_id(
        list(session.execute(select(Department.department_id)).scalars().all()),
        _DEP_ID_RE,
        "DEP",
        0,
        pad=2,
    )
    if session.get(Department, dep_id):
        session.rollback()
        return error_response("create_department", "DUPLICATE_ID", f"Department ID '{dep_id}' already exists.")

    dept = Department(department_id=dep_id, department_name=name, description=(description or "").strip() or None)
    session.add(dept)
    session.flush()
    record_audit_log(
        session,
        event_type="DEPARTMENT_CREATED",
        entity_type="department",
        entity_id=dep_id,
        actor_type="staff",
        actor_id="staff",
        after_state={"department_id": dep_id, "department_name": name},
    )
    session.commit()
    return success_response(
        "create_department",
        {"department_id": dep_id, "department_name": name, "description": dept.description, "doctor_count": 0},
        message=f"Department {name} ({dep_id}) created.",
    )


def update_department(
    session: Session,
    *,
    department_id: str,
    department_name: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    dep_id = department_id.strip().upper()
    dept = session.get(Department, dep_id)
    if not dept:
        return error_response("update_department", "DEPARTMENT_NOT_FOUND", f"Department '{dep_id}' not found.")

    before = {"department_name": dept.department_name, "description": dept.description}
    if department_name is not None:
        clean_name = department_name.strip()
        if len(clean_name) < 2:
            return error_response("update_department", "INVALID_NAME", "Department name must be at least 2 characters.")
        conflict = session.execute(
            select(Department).where(
                func.lower(Department.department_name) == clean_name.lower(),
                Department.department_id != dep_id,
            )
        ).scalar_one_or_none()
        if conflict:
            return error_response("update_department", "DUPLICATE_DEPARTMENT", f"Department '{clean_name}' already exists.")
        dept.department_name = clean_name
    if description is not None:
        dept.description = description.strip() or None

    record_audit_log(
        session,
        event_type="DEPARTMENT_UPDATED",
        entity_type="department",
        entity_id=dep_id,
        actor_type="staff",
        actor_id="staff",
        before_state=before,
        after_state={"department_name": dept.department_name, "description": dept.description},
    )
    session.commit()
    doc_count = session.execute(
        select(func.count(Doctor.doctor_id)).where(Doctor.department_id == dep_id)
    ).scalar_one()
    return success_response(
        "update_department",
        {
            "department_id": dept.department_id,
            "department_name": dept.department_name,
            "description": dept.description,
            "doctor_count": int(doc_count or 0),
        },
        message=f"Department {dep_id} updated.",
    )


def delete_department(session: Session, *, department_id: str) -> dict[str, Any]:
    dep_id = department_id.strip().upper()
    dept = session.get(Department, dep_id)
    if not dept:
        return error_response("delete_department", "DEPARTMENT_NOT_FOUND", f"Department '{dep_id}' not found.")

    doc_count = session.execute(
        select(func.count(Doctor.doctor_id)).where(Doctor.department_id == dep_id)
    ).scalar_one()
    if doc_count and doc_count > 0:
        return error_response(
            "delete_department",
            "DEPARTMENT_IN_USE",
            f"Cannot delete {dept.department_name} ({dep_id}) while {doc_count} doctor(s) are assigned to it.",
        )

    # Clear optional specialization references before delete
    specs = session.execute(select(Specialization).where(Specialization.department_id == dep_id)).scalars().all()
    for sp in specs:
        sp.department_id = None

    before = {"department_id": dep_id, "department_name": dept.department_name}
    session.delete(dept)
    record_audit_log(
        session,
        event_type="DEPARTMENT_DELETED",
        entity_type="department",
        entity_id=dep_id,
        actor_type="staff",
        actor_id="staff",
        before_state=before,
    )
    session.commit()
    return success_response("delete_department", before, message=f"Department {dep_id} deleted.")


# ---------------------------------------------------------------------------
# Specializations CRUD
# ---------------------------------------------------------------------------

def list_specializations(session: Session) -> dict[str, Any]:
    specs = session.execute(
        select(Specialization).order_by(Specialization.specialization_id.asc())
    ).scalars().all()
    items = []
    for sp in specs:
        doc_count = session.execute(
            select(func.count(Doctor.doctor_id)).where(
                func.lower(Doctor.specialization) == sp.specialization_name.lower()
            )
        ).scalar_one()
        dept = session.get(Department, sp.department_id) if sp.department_id else None
        items.append(
            {
                "specialization_id": sp.specialization_id,
                "specialization_name": sp.specialization_name,
                "department_id": sp.department_id,
                "department_name": dept.department_name if dept else None,
                "description": sp.description,
                "doctor_count": int(doc_count or 0),
            }
        )
    return success_response("list_specializations", items, count=len(items))


def create_specialization(
    session: Session,
    *,
    specialization_name: str,
    department_id: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    name = (specialization_name or "").strip()
    if len(name) < 2:
        return error_response("create_specialization", "INVALID_NAME", "Specialization name must be at least 2 characters.")

    dup = session.execute(
        select(Specialization).where(func.lower(Specialization.specialization_name) == name.lower())
    ).scalar_one_or_none()
    if dup:
        return error_response(
            "create_specialization",
            "DUPLICATE_SPECIALIZATION",
            f"Specialization '{dup.specialization_name}' already exists.",
        )

    dep_id = (department_id or "").strip().upper() or None
    if dep_id and not session.get(Department, dep_id):
        return error_response("create_specialization", "DEPARTMENT_NOT_FOUND", f"Department '{dep_id}' not found.")

    begin_immediate(session)
    spec_id = _next_id(
        list(session.execute(select(Specialization.specialization_id)).scalars().all()),
        _SPEC_ID_RE,
        "SPEC",
        0,
        pad=2,
    )
    sp = Specialization(
        specialization_id=spec_id,
        specialization_name=name,
        department_id=dep_id,
        description=(description or "").strip() or None,
    )
    session.add(sp)
    record_audit_log(
        session,
        event_type="SPECIALIZATION_CREATED",
        entity_type="specialization",
        entity_id=spec_id,
        actor_type="staff",
        actor_id="staff",
        after_state={"specialization_id": spec_id, "specialization_name": name, "department_id": dep_id},
    )
    session.commit()
    dept = session.get(Department, dep_id) if dep_id else None
    return success_response(
        "create_specialization",
        {
            "specialization_id": spec_id,
            "specialization_name": name,
            "department_id": dep_id,
            "department_name": dept.department_name if dept else None,
            "description": sp.description,
            "doctor_count": 0,
        },
        message=f"Specialization '{name}' created.",
    )


def update_specialization(
    session: Session,
    *,
    specialization_id: str,
    specialization_name: str | None = None,
    department_id: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    spec_id = specialization_id.strip().upper()
    sp = session.get(Specialization, spec_id)
    if not sp:
        return error_response("update_specialization", "SPECIALIZATION_NOT_FOUND", f"Specialization '{spec_id}' not found.")

    old_name = sp.specialization_name
    before = {"specialization_name": old_name, "department_id": sp.department_id, "description": sp.description}

    if specialization_name is not None:
        clean = specialization_name.strip()
        if len(clean) < 2:
            return error_response("update_specialization", "INVALID_NAME", "Specialization name must be at least 2 characters.")
        conflict = session.execute(
            select(Specialization).where(
                func.lower(Specialization.specialization_name) == clean.lower(),
                Specialization.specialization_id != spec_id,
            )
        ).scalar_one_or_none()
        if conflict:
            return error_response("update_specialization", "DUPLICATE_SPECIALIZATION", f"Specialization '{clean}' already exists.")
        sp.specialization_name = clean
        # Keep doctors referencing old specialization synchronized
        docs = session.execute(
            select(Doctor).where(func.lower(Doctor.specialization) == old_name.lower())
        ).scalars().all()
        for doc in docs:
            doc.specialization = clean

    if department_id is not None:
        dep_id = department_id.strip().upper() or None
        if dep_id and not session.get(Department, dep_id):
            return error_response("update_specialization", "DEPARTMENT_NOT_FOUND", f"Department '{dep_id}' not found.")
        sp.department_id = dep_id

    if description is not None:
        sp.description = description.strip() or None

    record_audit_log(
        session,
        event_type="SPECIALIZATION_UPDATED",
        entity_type="specialization",
        entity_id=spec_id,
        actor_type="staff",
        actor_id="staff",
        before_state=before,
        after_state={"specialization_name": sp.specialization_name, "department_id": sp.department_id},
    )
    session.commit()
    return success_response("update_specialization", {"specialization_id": spec_id, "specialization_name": sp.specialization_name})


def delete_specialization(session: Session, *, specialization_id: str) -> dict[str, Any]:
    spec_id = specialization_id.strip().upper()
    sp = session.get(Specialization, spec_id)
    if not sp:
        return error_response("delete_specialization", "SPECIALIZATION_NOT_FOUND", f"Specialization '{spec_id}' not found.")

    doc_count = session.execute(
        select(func.count(Doctor.doctor_id)).where(
            func.lower(Doctor.specialization) == sp.specialization_name.lower()
        )
    ).scalar_one()
    if doc_count and doc_count > 0:
        return error_response(
            "delete_specialization",
            "SPECIALIZATION_IN_USE",
            f"Cannot delete '{sp.specialization_name}' while {doc_count} doctor(s) hold this specialization.",
        )

    before = {"specialization_id": spec_id, "specialization_name": sp.specialization_name}
    session.delete(sp)
    record_audit_log(
        session,
        event_type="SPECIALIZATION_DELETED",
        entity_type="specialization",
        entity_id=spec_id,
        actor_type="staff",
        actor_id="staff",
        before_state=before,
    )
    session.commit()
    return success_response("delete_specialization", before, message=f"Specialization '{sp.specialization_name}' deleted.")


# ---------------------------------------------------------------------------
# Doctors CRUD
# ---------------------------------------------------------------------------

def create_doctor(
    session: Session,
    *,
    doctor_name: str,
    specialization: str,
    department_id: str | None = None,
    qualification: str | None = None,
    consultation_fee: float | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    name = (doctor_name or "").strip()
    spec = (specialization or "").strip()
    if len(name) < 2 or len(spec) < 2:
        return error_response("create_doctor", "INVALID_INPUT", "Doctor name and specialization are required.")
    if consultation_fee is not None and consultation_fee < 0:
        return error_response("create_doctor", "INVALID_FEE", "Consultation fee must be non-negative.")

    dep_id = (department_id or "").strip().upper() or None
    if dep_id and not session.get(Department, dep_id):
        return error_response("create_doctor", "DEPARTMENT_NOT_FOUND", f"Department '{dep_id}' not found.")

    begin_immediate(session)
    doc_id = _next_id(
        list(session.execute(select(Doctor.doctor_id)).scalars().all()),
        _DOC_ID_RE,
        "D",
        100,
    )
    doc = Doctor(
        doctor_id=doc_id,
        doctor_name=name,
        specialization=spec,
        department_id=dep_id,
        qualification=(qualification or "").strip() or None,
        consultation_fee=consultation_fee,
        phone=(phone or "").strip() or None,
    )
    session.add(doc)

    # Ensure specialization exists in catalog
    existing_sp = session.execute(
        select(Specialization).where(func.lower(Specialization.specialization_name) == spec.lower())
    ).scalar_one_or_none()
    if not existing_sp:
        spec_id = _next_id(
            list(session.execute(select(Specialization.specialization_id)).scalars().all()),
            _SPEC_ID_RE,
            "SPEC",
            0,
            pad=2,
        )
        session.add(
            Specialization(
                specialization_id=spec_id,
                specialization_name=spec,
                department_id=dep_id,
                description=f"{spec} clinical specialty",
            )
        )

    record_audit_log(
        session,
        event_type="DOCTOR_CREATED",
        entity_type="doctor",
        entity_id=doc_id,
        actor_type="staff",
        actor_id="staff",
        after_state={"doctor_id": doc_id, "doctor_name": name, "specialization": spec, "department_id": dep_id},
    )
    session.commit()

    saved = session.execute(
        select(Doctor).options(joinedload(Doctor.department)).where(Doctor.doctor_id == doc_id)
    ).scalar_one()
    return success_response(
        "create_doctor",
        {
            "doctor_id": saved.doctor_id,
            "doctor_name": saved.doctor_name,
            "specialization": saved.specialization,
            "department_id": saved.department_id,
            "department_name": saved.department.department_name if saved.department else None,
            "qualification": saved.qualification,
            "consultation_fee": saved.consultation_fee,
            "phone": saved.phone,
        },
        message=f"Doctor {saved.doctor_name} ({doc_id}) created.",
    )


def update_doctor(
    session: Session,
    *,
    doctor_id: str,
    doctor_name: str | None = None,
    specialization: str | None = None,
    department_id: str | None = None,
    qualification: str | None = None,
    consultation_fee: float | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    doc_id = doctor_id.strip().upper()
    doc = session.get(Doctor, doc_id)
    if not doc:
        return error_response("update_doctor", "DOCTOR_NOT_FOUND", f"Doctor '{doc_id}' not found.")

    if consultation_fee is not None and consultation_fee < 0:
        return error_response("update_doctor", "INVALID_FEE", "Consultation fee must be non-negative.")

    before = {
        "doctor_name": doc.doctor_name,
        "specialization": doc.specialization,
        "department_id": doc.department_id,
        "consultation_fee": doc.consultation_fee,
    }

    if doctor_name is not None and doctor_name.strip():
        doc.doctor_name = doctor_name.strip()
    if specialization is not None and specialization.strip():
        doc.specialization = specialization.strip()
    if department_id is not None:
        dep_id = department_id.strip().upper() or None
        if dep_id and not session.get(Department, dep_id):
            return error_response("update_doctor", "DEPARTMENT_NOT_FOUND", f"Department '{dep_id}' not found.")
        doc.department_id = dep_id
    if qualification is not None:
        doc.qualification = qualification.strip() or None
    if consultation_fee is not None:
        doc.consultation_fee = consultation_fee
    if phone is not None:
        doc.phone = phone.strip() or None

    record_audit_log(
        session,
        event_type="DOCTOR_UPDATED",
        entity_type="doctor",
        entity_id=doc_id,
        actor_type="staff",
        actor_id="staff",
        before_state=before,
        after_state={
            "doctor_name": doc.doctor_name,
            "specialization": doc.specialization,
            "department_id": doc.department_id,
            "consultation_fee": doc.consultation_fee,
        },
    )
    session.commit()
    saved = session.execute(
        select(Doctor).options(joinedload(Doctor.department)).where(Doctor.doctor_id == doc_id)
    ).scalar_one()
    return success_response(
        "update_doctor",
        {
            "doctor_id": saved.doctor_id,
            "doctor_name": saved.doctor_name,
            "specialization": saved.specialization,
            "department_id": saved.department_id,
            "department_name": saved.department.department_name if saved.department else None,
            "qualification": saved.qualification,
            "consultation_fee": saved.consultation_fee,
            "phone": saved.phone,
        },
        message=f"Doctor {doc_id} updated.",
    )


def delete_doctor(session: Session, *, doctor_id: str) -> dict[str, Any]:
    doc_id = doctor_id.strip().upper()
    doc = session.get(Doctor, doc_id)
    if not doc:
        return error_response("delete_doctor", "DOCTOR_NOT_FOUND", f"Doctor '{doc_id}' not found.")

    appt_count = session.execute(
        select(func.count(Appointment.appointment_id)).where(Appointment.doctor_id == doc_id)
    ).scalar_one()
    if appt_count and appt_count > 0:
        return error_response(
            "delete_doctor",
            "DOCTOR_HAS_APPOINTMENTS",
            f"Cannot delete {doc.doctor_name} ({doc_id}) because {appt_count} appointment record(s) reference this doctor.",
        )

    # Remove unreferenced schedule slots for this doctor
    slots = session.execute(select(DoctorSchedule).where(DoctorSchedule.doctor_id == doc_id)).scalars().all()
    for slot in slots:
        session.delete(slot)

    before = {"doctor_id": doc_id, "doctor_name": doc.doctor_name}
    session.delete(doc)
    record_audit_log(
        session,
        event_type="DOCTOR_DELETED",
        entity_type="doctor",
        entity_id=doc_id,
        actor_type="staff",
        actor_id="staff",
        before_state=before,
    )
    session.commit()
    return success_response("delete_doctor", before, message=f"Doctor {doc_id} deleted.")


# ---------------------------------------------------------------------------
# Doctor Schedule CRUD
# ---------------------------------------------------------------------------

def create_schedule_slot(
    session: Session,
    *,
    doctor_id: str,
    schedule_date: str,
    start_time: str,
    end_time: str,
    availability_status: str = "Available",
    actor_type: str = "staff",
    actor_id: str = "staff",
) -> dict[str, Any]:
    doc_id = doctor_id.strip().upper()
    doc = session.get(Doctor, doc_id)
    if not doc:
        return error_response("create_schedule_slot", "DOCTOR_NOT_FOUND", f"Doctor '{doc_id}' not found.")

    try:
        d_str = validate_date_str(schedule_date).isoformat()
        t_start = validate_time_str(start_time).strftime("%H:%M")
        t_end = validate_time_str(end_time).strftime("%H:%M")
        validate_slot_window(t_start, t_end)
    except ValueError as exc:
        return error_response("create_schedule_slot", "INVALID_DATETIME", str(exc))

    status_val = availability_status.strip() or "Available"
    if status_val not in ("Available", "Blocked"):
        return error_response(
            "create_schedule_slot",
            "INVALID_STATUS",
            "New schedule slots must have availability_status 'Available' or 'Blocked'.",
        )

    existing_same_day = session.execute(
        select(DoctorSchedule).where(
            DoctorSchedule.doctor_id == doc_id,
            DoctorSchedule.schedule_date == d_str,
        )
    ).scalars().all()
    for ex in existing_same_day:
        if times_overlap(t_start, t_end, ex.start_time, ex.end_time):
            return error_response(
                "create_schedule_slot",
                "OVERLAPPING_SLOT",
                f"{doc.doctor_name} already has a slot ({ex.start_time}-{ex.end_time}) overlapping {t_start}-{t_end} on {d_str}.",
            )

    sid = f"{doc_id}_{d_str}_{t_start.replace(':', '')}"
    slot = DoctorSchedule(
        schedule_id=sid,
        doctor_id=doc_id,
        schedule_date=d_str,
        start_time=t_start,
        end_time=t_end,
        availability_status=status_val,
    )
    session.add(slot)
    record_audit_log(
        session,
        event_type="SCHEDULE_SLOT_CREATED",
        entity_type="doctor_schedule",
        entity_id=sid,
        actor_type=actor_type,
        actor_id=actor_id,
        after_state={"schedule_id": sid, "doctor_id": doc_id, "schedule_date": d_str, "start_time": t_start, "end_time": t_end},
    )
    session.commit()
    return success_response(
        "create_schedule_slot",
        {
            "schedule_id": sid,
            "doctor_id": doc_id,
            "doctor_name": doc.doctor_name,
            "schedule_date": d_str,
            "start_time": t_start,
            "end_time": t_end,
            "availability_status": status_val,
        },
        message=f"Schedule slot {sid} created.",
    )


def create_bulk_schedule_slots(
    session: Session,
    *,
    doctor_id: str,
    start_date: str,
    end_date: str,
    time_windows: list[tuple[str, str]],
    actor_type: str = "staff",
    actor_id: str = "staff",
) -> dict[str, Any]:
    doc_id = doctor_id.strip().upper()
    doc = session.get(Doctor, doc_id)
    if not doc:
        return error_response("create_bulk_schedule_slots", "DOCTOR_NOT_FOUND", f"Doctor '{doc_id}' not found.")

    try:
        d_start = validate_date_str(start_date)
        d_end = validate_date_str(end_date)
    except ValueError as exc:
        return error_response("create_bulk_schedule_slots", "INVALID_DATE", str(exc))

    if d_end < d_start or (d_end - d_start).days > 30:
        return error_response(
            "create_bulk_schedule_slots",
            "INVALID_DATE_RANGE",
            "Date range must be 0 to 30 days.",
        )

    created: list[dict[str, Any]] = []
    skipped: list[str] = []
    cur_date: date = d_start
    while cur_date <= d_end:
        for t_start, t_end in time_windows:
            res = create_schedule_slot(
                session,
                doctor_id=doc_id,
                schedule_date=cur_date.isoformat(),
                start_time=t_start,
                end_time=t_end,
                actor_type=actor_type,
                actor_id=actor_id,
            )
            if res["ok"]:
                created.append(res["data"])
            else:
                skipped.append(f"{cur_date.isoformat()} {t_start}: {res['error']['message']}")
        cur_date += timedelta(days=1)

    return success_response(
        "create_bulk_schedule_slots",
        {"created": created, "skipped": skipped},
        count=len(created),
        message=f"Created {len(created)} slot(s), skipped {len(skipped)} overlapping/existing slot(s).",
    )


def update_schedule_slot(
    session: Session,
    *,
    schedule_id: str,
    start_time: str | None = None,
    end_time: str | None = None,
    availability_status: str | None = None,
    actor_type: str = "staff",
    actor_id: str = "staff",
) -> dict[str, Any]:
    sid = schedule_id.strip()
    slot = session.get(DoctorSchedule, sid)
    if not slot:
        return error_response("update_schedule_slot", "SCHEDULE_NOT_FOUND", f"Schedule slot '{sid}' not found.")

    active_appt = session.execute(
        select(Appointment).where(
            Appointment.schedule_id == sid,
            Appointment.appointment_status == "Booked",
        )
    ).scalar_one_or_none()
    if active_appt:
        return error_response(
            "update_schedule_slot",
            "SLOT_HAS_BOOKED_APPOINTMENT",
            f"Cannot modify slot '{sid}' while active appointment {active_appt.appointment_id} is booked on it.",
        )

    before = {
        "start_time": slot.start_time,
        "end_time": slot.end_time,
        "availability_status": slot.availability_status,
    }
    new_start = validate_time_str(start_time).strftime("%H:%M") if start_time else slot.start_time
    new_end = validate_time_str(end_time).strftime("%H:%M") if end_time else slot.end_time
    try:
        validate_slot_window(new_start, new_end)
    except ValueError as exc:
        return error_response("update_schedule_slot", "INVALID_TIME", str(exc))

    if start_time or end_time:
        others = session.execute(
            select(DoctorSchedule).where(
                DoctorSchedule.doctor_id == slot.doctor_id,
                DoctorSchedule.schedule_date == slot.schedule_date,
                DoctorSchedule.schedule_id != sid,
            )
        ).scalars().all()
        for oth in others:
            if times_overlap(new_start, new_end, oth.start_time, oth.end_time):
                return error_response(
                    "update_schedule_slot",
                    "OVERLAPPING_SLOT",
                    f"Updated time overlaps existing slot {oth.start_time}-{oth.end_time}.",
                )
        slot.start_time = new_start
        slot.end_time = new_end

    if availability_status is not None:
        st = availability_status.strip()
        if st not in ("Available", "Blocked"):
            return error_response("update_schedule_slot", "INVALID_STATUS", "Status must be 'Available' or 'Blocked'.")
        slot.availability_status = st

    record_audit_log(
        session,
        event_type="SCHEDULE_SLOT_UPDATED",
        entity_type="doctor_schedule",
        entity_id=sid,
        actor_type=actor_type,
        actor_id=actor_id,
        before_state=before,
        after_state={
            "start_time": slot.start_time,
            "end_time": slot.end_time,
            "availability_status": slot.availability_status,
        },
    )
    session.commit()
    return success_response(
        "update_schedule_slot",
        {
            "schedule_id": slot.schedule_id,
            "doctor_id": slot.doctor_id,
            "schedule_date": slot.schedule_date,
            "start_time": slot.start_time,
            "end_time": slot.end_time,
            "availability_status": slot.availability_status,
        },
        message=f"Schedule slot {sid} updated.",
    )


def delete_schedule_slot(
    session: Session,
    *,
    schedule_id: str,
    actor_type: str = "staff",
    actor_id: str = "staff",
) -> dict[str, Any]:
    sid = schedule_id.strip()
    slot = session.get(DoctorSchedule, sid)
    if not slot:
        return error_response("delete_schedule_slot", "SCHEDULE_NOT_FOUND", f"Schedule slot '{sid}' not found.")

    booked_appt = session.execute(
        select(Appointment).where(
            Appointment.schedule_id == sid,
            Appointment.appointment_status == "Booked",
        )
    ).scalars().first()
    if booked_appt:
        return error_response(
            "delete_schedule_slot",
            "SLOT_REFERENCED_BY_APPOINTMENT",
            f"Cannot delete slot '{sid}' because active appointment {booked_appt.appointment_id} references it.",
        )

    historical_appt = session.execute(
        select(Appointment).where(Appointment.schedule_id == sid)
    ).scalars().first()
    if historical_appt:
        before = {
            "schedule_id": sid,
            "doctor_id": slot.doctor_id,
            "schedule_date": slot.schedule_date,
            "availability_status": slot.availability_status,
        }
        slot.availability_status = "Blocked"
        record_audit_log(
            session,
            event_type="SCHEDULE_SLOT_BLOCKED",
            entity_type="doctor_schedule",
            entity_id=sid,
            actor_type=actor_type,
            actor_id=actor_id,
            before_state=before,
            after_state={**before, "availability_status": "Blocked"},
            details=f"Soft-blocked on delete to preserve historical appointment {historical_appt.appointment_id}",
        )
        session.commit()
        return success_response(
            "delete_schedule_slot",
            {**before, "availability_status": "Blocked", "soft_blocked": True},
            message=(
                f"Schedule slot {sid} was blocked (preserved for {historical_appt.appointment_status.lower()} "
                f"appointment {historical_appt.appointment_id} history)."
            ),
        )

    before = {"schedule_id": sid, "doctor_id": slot.doctor_id, "schedule_date": slot.schedule_date}
    session.delete(slot)
    record_audit_log(
        session,
        event_type="SCHEDULE_SLOT_DELETED",
        entity_type="doctor_schedule",
        entity_id=sid,
        actor_type=actor_type,
        actor_id=actor_id,
        before_state=before,
    )
    session.commit()
    return success_response("delete_schedule_slot", before, message=f"Schedule slot {sid} deleted.")
