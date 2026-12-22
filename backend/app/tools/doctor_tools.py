"""Doctor and department search tools backed by SQLAlchemy and hospital.db."""

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from backend.app.database.models import Department, Doctor, DoctorSchedule
from backend.app.tools.common import error_response, success_response


def _compact_name(raw: str) -> str:
    """Normalize doctor name spacing/periods so 'Dr. Gokulraj' matches 'Dr.Gokulraj'."""
    return raw.strip().lower().replace(".", "").replace(" ", "")


def _doctor_name_matches_expr(raw_query: str):
    """Build SQLAlchemy filter matching Doctor.doctor_name with or without spaces/dots."""
    pattern = f"%{raw_query.strip()}%"
    compact = _compact_name(raw_query)
    compact_expr = func.lower(func.replace(func.replace(Doctor.doctor_name, ".", ""), " ", ""))
    return or_(
        Doctor.doctor_name.ilike(pattern),
        compact_expr.like(f"%{compact}%"),
    )


def _serialize_doctor(doctor: Doctor, available_slots_count: int | None = None) -> dict[str, Any]:
    data = {
        "doctor_id": doctor.doctor_id,
        "doctor_name": doctor.doctor_name,
        "specialization": doctor.specialization,
        "department_id": doctor.department_id,
        "department_name": doctor.department.department_name if doctor.department else None,
        "department_description": doctor.department.description if doctor.department else None,
        "qualification": doctor.qualification,
        "consultation_fee": doctor.consultation_fee,
        "phone": doctor.phone,
    }
    if available_slots_count is not None:
        data["available_slots_count"] = available_slots_count
    return data


def get_all_doctors(session: Session) -> dict[str, Any]:
    """Return every doctor in the hospital along with their department details."""
    stmt = (
        select(Doctor)
        .options(joinedload(Doctor.department))
        .order_by(Doctor.doctor_id.asc())
    )
    doctors = session.execute(stmt).scalars().all()
    items = [_serialize_doctor(doc) for doc in doctors]
    return success_response(
        "get_all_doctors",
        items,
        count=len(items),
        message=f"Found {len(items)} doctors.",
    )


def search_doctors(
    session: Session,
    *,
    query: str | None = None,
    specialization: str | None = None,
    department: str | None = None,
    max_fee: float | None = None,
) -> dict[str, Any]:
    """Search doctors by name, specialization, department, description keywords, or fee."""
    if max_fee is not None and max_fee < 0:
        return error_response(
            "search_doctors",
            "INVALID_INPUT",
            "max_fee must be non-negative.",
        )

    stmt = (
        select(Doctor)
        .outerjoin(Department, Doctor.department_id == Department.department_id)
        .options(joinedload(Doctor.department))
    )

    if query and query.strip():
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(
            or_(
                _doctor_name_matches_expr(query),
                Doctor.specialization.ilike(pattern),
                Doctor.qualification.ilike(pattern),
                Department.department_name.ilike(pattern),
                Department.description.ilike(pattern),
            )
        )

    if specialization and specialization.strip():
        spec_raw = specialization.strip()
        # Match either direct substring ("Cardiolog" matches Cardiologist/Cardiology)
        # or stem ("cardiologist" <-> "cardiology", "neurologist" <-> "neurology")
        stem = spec_raw.lower()
        for suffix in ("ologist", "ology", "ist", "ician", "surgeon"):
            if stem.endswith(suffix) and len(stem) > len(suffix) + 2:
                stem = stem[: -len(suffix)]
                break
        spec_pattern = f"%{spec_raw}%"
        stem_pattern = f"%{stem}%"
        stmt = stmt.where(
            or_(
                Doctor.specialization.ilike(spec_pattern),
                Doctor.specialization.ilike(stem_pattern),
                Department.department_name.ilike(spec_pattern),
                Department.department_name.ilike(stem_pattern),
                Department.description.ilike(spec_pattern),
            )
        )

    if department and department.strip():
        dept_pattern = f"%{department.strip()}%"
        stmt = stmt.where(
            or_(
                Doctor.department_id.ilike(dept_pattern),
                Department.department_name.ilike(dept_pattern),
                Department.description.ilike(dept_pattern),
            )
        )

    if max_fee is not None:
        stmt = stmt.where(Doctor.consultation_fee <= max_fee)

    stmt = stmt.order_by(Doctor.doctor_id.asc())
    doctors = session.execute(stmt).scalars().unique().all()
    items = [_serialize_doctor(doc) for doc in doctors]
    return success_response(
        "search_doctors",
        items,
        count=len(items),
        message=f"Found {len(items)} matching doctor(s).",
    )


def get_doctor_details(
    session: Session,
    *,
    doctor_id: str | None = None,
    doctor_name: str | None = None,
) -> dict[str, Any]:
    """Retrieve full details for a specific doctor by ID or name."""
    if not (doctor_id and doctor_id.strip()) and not (doctor_name and doctor_name.strip()):
        return error_response(
            "get_doctor_details",
            "MISSING_PARAMETER",
            "Provide either doctor_id or doctor_name.",
        )

    stmt = select(Doctor).options(joinedload(Doctor.department))
    if doctor_id and doctor_id.strip():
        stmt = stmt.where(Doctor.doctor_id == doctor_id.strip().upper())
        matches = session.execute(stmt).scalars().all()
    else:
        stmt = stmt.where(_doctor_name_matches_expr(doctor_name))
        matches = session.execute(stmt).scalars().all()

    if not matches:
        return error_response(
            "get_doctor_details",
            "DOCTOR_NOT_FOUND",
            "No matching doctor found.",
            details={"doctor_id": doctor_id, "doctor_name": doctor_name},
        )

    if len(matches) > 1:
        return error_response(
            "get_doctor_details",
            "AMBIGUOUS_DOCTOR",
            "Multiple doctors matched that name. Please specify the doctor_id.",
            details={"candidates": [_serialize_doctor(d) for d in matches]},
        )

    doctor = matches[0]
    avail_count = session.execute(
        select(func.count(DoctorSchedule.schedule_id)).where(
            DoctorSchedule.doctor_id == doctor.doctor_id,
            DoctorSchedule.availability_status == "Available",
        )
    ).scalar_one()

    return success_response(
        "get_doctor_details",
        _serialize_doctor(doctor, available_slots_count=avail_count),
        message=f"Retrieved profile for {doctor.doctor_name}.",
    )


def search_departments(
    session: Session,
    *,
    query: str | None = None,
) -> dict[str, Any]:
    """List or search hospital departments with doctor counts."""
    stmt = (
        select(
            Department,
            func.count(Doctor.doctor_id).label("doctor_count"),
        )
        .outerjoin(Doctor, Department.department_id == Doctor.department_id)
        .group_by(Department.department_id)
        .order_by(Department.department_id.asc())
    )

    if query and query.strip():
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(
            or_(
                Department.department_id.ilike(pattern),
                Department.department_name.ilike(pattern),
                Department.description.ilike(pattern),
            )
        )

    rows = session.execute(stmt).all()
    items = [
        {
            "department_id": dept.department_id,
            "department_name": dept.department_name,
            "description": dept.description,
            "doctor_count": doc_count,
        }
        for dept, doc_count in rows
    ]
    return success_response(
        "search_departments",
        items,
        count=len(items),
        message=f"Found {len(items)} department(s).",
    )


def _normalize_phone(phone: str | None) -> str:
    if not phone:
        return ""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits[-10:] if len(digits) > 10 else digits


def verify_doctor(
    session: Session,
    *,
    doctor_id: str,
    phone: str | None = None,
) -> dict[str, Any]:
    """Verify doctor identity using Doctor ID and registered phone number."""
    doc_id = (doctor_id or "").strip().upper()
    if not doc_id:
        return error_response("verify_doctor", "MISSING_PARAMETER", "doctor_id is required.")

    norm_phone = _normalize_phone(phone)
    if not norm_phone:
        return error_response(
            "verify_doctor",
            "MISSING_CREDENTIAL",
            "Registered phone number is required to sign in as a doctor.",
        )

    doctor = session.execute(
        select(Doctor).options(joinedload(Doctor.department)).where(Doctor.doctor_id == doc_id)
    ).scalar_one_or_none()
    if not doctor:
        return error_response("verify_doctor", "DOCTOR_NOT_FOUND", f"Doctor '{doc_id}' not found.")

    stored_phone = _normalize_phone(doctor.phone)
    if not stored_phone or stored_phone != norm_phone:
        return error_response(
            "verify_doctor",
            "VERIFICATION_FAILED",
            "Doctor verification failed. Phone number does not match hospital records.",
        )

    return success_response(
        "verify_doctor",
        _serialize_doctor(doctor),
        message=f"Doctor verified as {doctor.doctor_name} ({doctor.doctor_id}).",
    )
