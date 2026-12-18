"""Patient verification and authorized patient profile/history tools."""

from datetime import datetime
import re
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from backend.app.database.models import Appointment, Doctor, DoctorSchedule, Patient
from backend.app.tools.common import (
    begin_immediate,
    error_response,
    hospital_now,
    parse_slot_datetime,
    record_audit_log,
    success_response,
)

_PATIENT_ID_RE = re.compile(r"^P(\d+)$", re.IGNORECASE)


def _authorize_patient_access(
    patient: Patient,
    *,
    requester_patient_id: str | None = None,
    is_admin: bool = False,
    verification_phone: str | None = None,
    verification_email: str | None = None,
) -> bool:
    """Return True only when caller is admin, matches patient_id, or proves phone/email."""
    if is_admin:
        return True
    if requester_patient_id and requester_patient_id.strip().upper() == patient.patient_id.upper():
        return True
    if verification_phone and patient.phone and verification_phone.strip() == patient.phone.strip():
        return True
    if (
        verification_email
        and patient.email
        and verification_email.strip().lower() == patient.email.strip().lower()
    ):
        return True
    return False


def verify_patient(
    session: Session,
    *,
    patient_id: str,
    phone: str | None = None,
    email: str | None = None,
) -> dict[str, Any]:
    """Verify patient identity using patient_id plus phone or email."""
    pid = (patient_id or "").strip().upper()
    if not pid:
        return error_response("verify_patient", "MISSING_PARAMETER", "patient_id is required.")

    if not (phone and phone.strip()) and not (email and email.strip()):
        return error_response(
            "verify_patient",
            "MISSING_VERIFICATION_FACTOR",
            "Provide phone or email to verify patient identity.",
        )

    patient = session.execute(select(Patient).where(Patient.patient_id == pid)).scalar_one_or_none()
    if not patient:
        return error_response(
            "verify_patient",
            "VERIFICATION_FAILED",
            "Patient verification failed.",
        )

    phone_ok = bool(phone and patient.phone and phone.strip() == patient.phone.strip())
    email_ok = bool(email and patient.email and email.strip().lower() == patient.email.strip().lower())

    if phone and not phone_ok:
        return error_response(
            "verify_patient",
            "VERIFICATION_FAILED",
            f"Registered phone does not match patient {pid}. Check your Patient ID or register as a new patient.",
        )
    if email and not email_ok:
        return error_response(
            "verify_patient",
            "VERIFICATION_FAILED",
            f"Registered email does not match patient {pid}. Check your Patient ID or register as a new patient.",
        )
    if not (phone_ok or email_ok):
        return error_response(
            "verify_patient",
            "VERIFICATION_FAILED",
            "Patient verification failed. Check your Patient ID and registered phone or email.",
        )

    return success_response(
        "verify_patient",
        {
            "verified": True,
            "patient_id": patient.patient_id,
            "patient_name": patient.patient_name,
        },
        message=f"Verified identity for {patient.patient_name} ({patient.patient_id}).",
    )


def _generate_next_patient_id(session: Session) -> str:
    """Generate sequential P### ID matching existing hospital.db convention."""
    existing_ids = session.execute(select(Patient.patient_id)).scalars().all()
    max_num = 100
    for pid in existing_ids:
        match = _PATIENT_ID_RE.match(pid or "")
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"P{max_num + 1}"


def register_patient(
    session: Session,
    *,
    patient_name: str,
    age: int | None = None,
    gender: str | None = None,
    phone: str | None = None,
    email: str | None = None,
) -> dict[str, Any]:
    """Register a new patient record in SQLite and return the generated Patient ID."""
    clean_name = (patient_name or "").strip()
    clean_phone = (phone or "").strip() or None
    clean_email = (email or "").strip().lower() or None
    clean_gender = (gender or "").strip() or None

    if len(clean_name) < 2:
        return error_response("register_patient", "INVALID_NAME", "Patient full name must be at least 2 characters.")
    if not clean_phone and not clean_email:
        return error_response(
            "register_patient",
            "MISSING_CONTACT",
            "Provide at least a phone number or email address to register.",
        )
    if age is not None and (age < 0 or age > 130):
        return error_response("register_patient", "INVALID_AGE", "Age must be between 0 and 130.")

    filters = []
    if clean_phone:
        filters.append(Patient.phone == clean_phone)
    if clean_email:
        filters.append(Patient.email.ilike(clean_email))

    existing = session.execute(select(Patient).where(or_(*filters))).scalar_one_or_none()
    if existing:
        return error_response(
            "register_patient",
            "PATIENT_ALREADY_EXISTS",
            (
                f"A patient with that phone or email is already registered "
                f"(Patient ID: {existing.patient_id}). Use Patient Verify to sign in."
            ),
            details={"patient_id": existing.patient_id},
        )

    begin_immediate(session)
    new_pid = _generate_next_patient_id(session)
    new_patient = Patient(
        patient_id=new_pid,
        patient_name=clean_name,
        age=age,
        gender=clean_gender,
        phone=clean_phone,
        email=clean_email,
    )
    session.add(new_patient)
    session.flush()

    record_audit_log(
        session,
        event_type="PATIENT_REGISTERED",
        entity_type="patient",
        entity_id=new_pid,
        actor_type="patient",
        actor_id=new_pid,
        before_state=None,
        after_state={"patient_id": new_pid, "patient_name": clean_name},
        details="New patient registered via portal",
    )
    session.commit()

    return success_response(
        "register_patient",
        {
            "patient_id": new_pid,
            "patient_name": clean_name,
            "age": age,
            "gender": clean_gender,
            "phone": clean_phone,
            "email": clean_email,
        },
        message=f"Registered {clean_name} with Patient ID {new_pid}.",
    )


def get_patient_details(
    session: Session,
    *,
    patient_id: str,
    requester_patient_id: str | None = None,
    is_admin: bool = False,
    verification_phone: str | None = None,
    verification_email: str | None = None,
) -> dict[str, Any]:
    """Retrieve patient details only after enforcing patient privacy authorization."""
    pid = (patient_id or "").strip().upper()
    if not pid:
        return error_response("get_patient_details", "MISSING_PARAMETER", "patient_id is required.")

    patient = session.execute(select(Patient).where(Patient.patient_id == pid)).scalar_one_or_none()
    if not patient:
        # Check unauthorized before revealing whether another patient exists if requester is locked to another ID
        if (
            not is_admin
            and requester_patient_id
            and requester_patient_id.strip().upper() != pid
        ):
            return error_response(
                "get_patient_details",
                "UNAUTHORIZED",
                "You are not authorized to access another patient's profile.",
            )
        return error_response(
            "get_patient_details",
            "PATIENT_NOT_FOUND",
            f"Patient '{pid}' was not found.",
        )

    if not _authorize_patient_access(
        patient,
        requester_patient_id=requester_patient_id,
        is_admin=is_admin,
        verification_phone=verification_phone,
        verification_email=verification_email,
    ):
        msg = (
            "You are not authorized to access another patient's profile."
            if requester_patient_id
            else "Patient identity verification is required to view this profile."
        )
        return error_response("get_patient_details", "UNAUTHORIZED", msg)

    return success_response(
        "get_patient_details",
        {
            "patient_id": patient.patient_id,
            "patient_name": patient.patient_name,
            "age": patient.age,
            "gender": patient.gender,
            "phone": patient.phone,
            "email": patient.email,
        },
        message=f"Retrieved patient profile for {patient.patient_name}.",
    )


def get_patient_appointments(
    session: Session,
    *,
    patient_id: str,
    status: str | None = None,
    upcoming_only: bool = False,
    past_only: bool = False,
    requester_patient_id: str | None = None,
    is_admin: bool = False,
    verification_phone: str | None = None,
    verification_email: str | None = None,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """Retrieve authorized appointment history and upcoming appointments for a patient."""
    pid = (patient_id or "").strip().upper()
    if not pid:
        return error_response("get_patient_appointments", "MISSING_PARAMETER", "patient_id is required.")

    if upcoming_only and past_only:
        return error_response(
            "get_patient_appointments",
            "INVALID_FILTER",
            "upcoming_only and past_only cannot both be True.",
        )

    patient = session.execute(select(Patient).where(Patient.patient_id == pid)).scalar_one_or_none()
    if not patient:
        if (
            not is_admin
            and requester_patient_id
            and requester_patient_id.strip().upper() != pid
        ):
            return error_response(
                "get_patient_appointments",
                "UNAUTHORIZED",
                "You are not authorized to access another patient's appointments.",
            )
        return error_response(
            "get_patient_appointments",
            "PATIENT_NOT_FOUND",
            f"Patient '{pid}' was not found.",
        )

    if not _authorize_patient_access(
        patient,
        requester_patient_id=requester_patient_id,
        is_admin=is_admin,
        verification_phone=verification_phone,
        verification_email=verification_email,
    ):
        return error_response(
            "get_patient_appointments",
            "UNAUTHORIZED",
            "Patient identity verification is required to view appointments.",
        )

    stmt = (
        select(Appointment)
        .join(DoctorSchedule, Appointment.schedule_id == DoctorSchedule.schedule_id)
        .options(
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .where(Appointment.patient_id == pid)
        .order_by(DoctorSchedule.schedule_date.asc(), DoctorSchedule.start_time.asc())
    )

    if status and status.strip():
        stmt = stmt.where(Appointment.appointment_status.ilike(status.strip()))

    rows = session.execute(stmt).scalars().all()
    current_dt = hospital_now(now_override)
    items: list[dict[str, Any]] = []
    for appt in rows:
        slot = appt.schedule
        slot_dt = parse_slot_datetime(slot.schedule_date, slot.start_time)
        if upcoming_only and slot_dt < current_dt:
            continue
        if past_only and slot_dt >= current_dt:
            continue
        items.append(
            {
                "appointment_id": appt.appointment_id,
                "patient_id": appt.patient_id,
                "doctor_id": appt.doctor_id,
                "doctor_name": appt.doctor.doctor_name if appt.doctor else None,
                "specialization": appt.doctor.specialization if appt.doctor else None,
                "department_name": (
                    appt.doctor.department.department_name
                    if (appt.doctor and appt.doctor.department)
                    else None
                ),
                "schedule_id": appt.schedule_id,
                "schedule_date": slot.schedule_date,
                "start_time": slot.start_time,
                "end_time": slot.end_time,
                "reason": appt.reason,
                "appointment_status": appt.appointment_status,
                "created_at": appt.created_at,
            }
        )

    return success_response(
        "get_patient_appointments",
        items,
        count=len(items),
        message=f"Found {len(items)} appointment(s) for patient {pid}.",
    )
