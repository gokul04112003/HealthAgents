"""Patient verification and authorized patient profile/history tools."""

from datetime import datetime
import re
from typing import Any

from sqlalchemy import func, or_, select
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


def serialize_patient(patient: Patient, *, appointment_count: int | None = None) -> dict[str, Any]:
    """Serialize a Patient ORM row including booking status and audit metadata."""
    data: dict[str, Any] = {
        "patient_id": patient.patient_id,
        "patient_name": patient.patient_name,
        "age": patient.age,
        "gender": patient.gender,
        "phone": patient.phone,
        "email": patient.email,
        "whatsapp_number": patient.whatsapp_number,
        "status": patient.status or "Active",
        "block_reason": patient.block_reason,
        "blocked_at": patient.blocked_at,
        "blocked_by": patient.blocked_by,
        "deleted_at": patient.deleted_at,
        "created_at": patient.created_at,
    }
    if appointment_count is not None:
        data["appointment_count"] = int(appointment_count)
    return data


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
    if (patient.status or "Active") == "Deleted":
        return error_response(
            "verify_patient",
            "PATIENT_DELETED",
            f"Patient profile {pid} has been deleted/deactivated.",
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
        status="Active",
        created_at=hospital_now().strftime("%Y-%m-%d %H:%M:%S"),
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

    appt_count = session.execute(
        select(func.count(Appointment.appointment_id)).where(Appointment.patient_id == patient.patient_id)
    ).scalar_one()

    return success_response(
        "get_patient_details",
        serialize_patient(patient, appointment_count=appt_count),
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


def create_patient_by_staff(
    session: Session,
    *,
    patient_name: str,
    age: int | None = None,
    gender: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    whatsapp_number: str | None = None,
    actor_id: str = "staff",
) -> dict[str, Any]:
    """Create a new patient record from the Staff/Admin dashboard."""
    clean_name = (patient_name or "").strip()
    clean_phone = (phone or "").strip() or None
    clean_email = (email or "").strip().lower() or None
    clean_gender = (gender or "").strip() or None
    clean_wa = (whatsapp_number or "").strip() or None

    if len(clean_name) < 2:
        return error_response("create_patient", "INVALID_NAME", "Patient full name must be at least 2 characters.")
    if not clean_phone and not clean_email:
        return error_response("create_patient", "MISSING_CONTACT", "Provide at least a phone number or email address.")
    if age is not None and (age < 0 or age > 130):
        return error_response("create_patient", "INVALID_AGE", "Age must be between 0 and 130.")

    filters = []
    if clean_phone:
        filters.append(Patient.phone == clean_phone)
    if clean_email:
        filters.append(Patient.email.ilike(clean_email))
    existing = session.execute(select(Patient).where(or_(*filters))).scalar_one_or_none()
    if existing:
        return error_response(
            "create_patient",
            "PATIENT_ALREADY_EXISTS",
            f"A patient with that phone or email already exists ({existing.patient_id}).",
        )

    begin_immediate(session)
    new_pid = _generate_next_patient_id(session)
    now_str = hospital_now().strftime("%Y-%m-%d %H:%M:%S")
    patient = Patient(
        patient_id=new_pid,
        patient_name=clean_name,
        age=age,
        gender=clean_gender,
        phone=clean_phone,
        email=clean_email,
        whatsapp_number=clean_wa,
        status="Active",
        created_at=now_str,
    )
    session.add(patient)
    session.flush()
    record_audit_log(
        session,
        event_type="PATIENT_CREATED",
        entity_type="patient",
        entity_id=new_pid,
        actor_type="staff",
        actor_id=actor_id,
        after_state=serialize_patient(patient),
        details="Patient created by hospital staff",
    )
    session.commit()
    return success_response(
        "create_patient",
        serialize_patient(patient, appointment_count=0),
        message=f"Patient {clean_name} ({new_pid}) created.",
    )


def update_patient_by_staff(
    session: Session,
    *,
    patient_id: str,
    patient_name: str | None = None,
    age: int | None = None,
    gender: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    whatsapp_number: str | None = None,
    actor_id: str = "staff",
) -> dict[str, Any]:
    """Update an existing patient's demographic/contact fields."""
    pid = (patient_id or "").strip().upper()
    patient = session.get(Patient, pid)
    if not patient:
        return error_response("update_patient", "PATIENT_NOT_FOUND", f"Patient '{pid}' not found.")
    if (patient.status or "Active") == "Deleted":
        return error_response("update_patient", "PATIENT_DELETED", f"Cannot edit deleted patient '{pid}'.")

    before = serialize_patient(patient)
    if patient_name is not None:
        clean_name = patient_name.strip()
        if len(clean_name) < 2:
            return error_response("update_patient", "INVALID_NAME", "Patient name must be at least 2 characters.")
        patient.patient_name = clean_name
    if age is not None:
        if age < 0 or age > 130:
            return error_response("update_patient", "INVALID_AGE", "Age must be between 0 and 130.")
        patient.age = age
    if gender is not None:
        patient.gender = gender.strip() or None
    if phone is not None:
        patient.phone = phone.strip() or None
    if email is not None:
        patient.email = email.strip().lower() or None
    if whatsapp_number is not None:
        patient.whatsapp_number = whatsapp_number.strip() or None

    if not patient.phone and not patient.email:
        return error_response("update_patient", "MISSING_CONTACT", "Patient must have at least a phone or email.")

    record_audit_log(
        session,
        event_type="PATIENT_UPDATED",
        entity_type="patient",
        entity_id=pid,
        actor_type="staff",
        actor_id=actor_id,
        before_state=before,
        after_state=serialize_patient(patient),
    )
    session.commit()
    appt_count = session.execute(
        select(func.count(Appointment.appointment_id)).where(Appointment.patient_id == pid)
    ).scalar_one()
    return success_response(
        "update_patient",
        serialize_patient(patient, appointment_count=appt_count),
        message=f"Patient {pid} updated.",
    )


def block_patient_booking(
    session: Session,
    *,
    patient_id: str,
    reason: str,
    actor_id: str = "staff",
) -> dict[str, Any]:
    """Block a patient from booking new appointments without cancelling existing ones."""
    pid = (patient_id or "").strip().upper()
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 3:
        return error_response("block_patient", "MISSING_REASON", "A block reason (at least 3 characters) is required.")

    patient = session.get(Patient, pid)
    if not patient:
        return error_response("block_patient", "PATIENT_NOT_FOUND", f"Patient '{pid}' not found.")
    if (patient.status or "Active") == "Deleted":
        return error_response("block_patient", "PATIENT_DELETED", f"Cannot block deleted patient '{pid}'.")

    before = {"status": patient.status, "block_reason": patient.block_reason}
    now_str = hospital_now().strftime("%Y-%m-%d %H:%M:%S")
    patient.status = "Blocked"
    patient.block_reason = clean_reason
    patient.blocked_at = now_str
    patient.blocked_by = actor_id

    record_audit_log(
        session,
        event_type="PATIENT_BLOCKED",
        entity_type="patient",
        entity_id=pid,
        actor_type="staff",
        actor_id=actor_id,
        before_state=before,
        after_state={"status": "Blocked", "block_reason": clean_reason, "blocked_at": now_str},
        details=clean_reason,
    )
    session.commit()
    appt_count = session.execute(
        select(func.count(Appointment.appointment_id)).where(Appointment.patient_id == pid)
    ).scalar_one()
    return success_response(
        "block_patient",
        serialize_patient(patient, appointment_count=appt_count),
        message=f"Booking blocked for patient {pid}. Existing appointments were preserved.",
    )


def unblock_patient_booking(
    session: Session,
    *,
    patient_id: str,
    actor_id: str = "staff",
) -> dict[str, Any]:
    """Unblock a previously blocked patient so they can book appointments again."""
    pid = (patient_id or "").strip().upper()
    patient = session.get(Patient, pid)
    if not patient:
        return error_response("unblock_patient", "PATIENT_NOT_FOUND", f"Patient '{pid}' not found.")
    if (patient.status or "Active") == "Deleted":
        return error_response("unblock_patient", "PATIENT_DELETED", f"Cannot unblock deleted patient '{pid}'.")

    before = {"status": patient.status, "block_reason": patient.block_reason}
    patient.status = "Active"
    patient.block_reason = None
    patient.blocked_at = None
    patient.blocked_by = None

    record_audit_log(
        session,
        event_type="PATIENT_UNBLOCKED",
        entity_type="patient",
        entity_id=pid,
        actor_type="staff",
        actor_id=actor_id,
        before_state=before,
        after_state={"status": "Active"},
        details="Patient booking unblocked by staff",
    )
    session.commit()
    appt_count = session.execute(
        select(func.count(Appointment.appointment_id)).where(Appointment.patient_id == pid)
    ).scalar_one()
    return success_response(
        "unblock_patient",
        serialize_patient(patient, appointment_count=appt_count),
        message=f"Patient {pid} unblocked and set to Active.",
    )


def delete_patient_by_staff(
    session: Session,
    *,
    patient_id: str,
    actor_id: str = "staff",
) -> dict[str, Any]:
    """Delete a patient permanently if unreferenced, or soft-delete to preserve appointment history."""
    pid = (patient_id or "").strip().upper()
    patient = session.get(Patient, pid)
    if not patient:
        return error_response("delete_patient", "PATIENT_NOT_FOUND", f"Patient '{pid}' not found.")

    appt_count = int(
        session.execute(
            select(func.count(Appointment.appointment_id)).where(Appointment.patient_id == pid)
        ).scalar_one()
        or 0
    )
    before = serialize_patient(patient, appointment_count=appt_count)

    if appt_count > 0:
        if (patient.status or "Active") == "Deleted":
            return error_response("delete_patient", "ALREADY_DELETED", f"Patient '{pid}' is already deleted.")
        now_str = hospital_now().strftime("%Y-%m-%d %H:%M:%S")
        patient.status = "Deleted"
        patient.deleted_at = now_str
        record_audit_log(
            session,
            event_type="PATIENT_SOFT_DELETED",
            entity_type="patient",
            entity_id=pid,
            actor_type="staff",
            actor_id=actor_id,
            before_state=before,
            after_state={**before, "status": "Deleted", "deleted_at": now_str},
            details=f"Soft-deleted to preserve {appt_count} appointment record(s)",
        )
        session.commit()
        return success_response(
            "delete_patient",
            {"deleted_mode": "soft", "patient": serialize_patient(patient, appointment_count=appt_count)},
            message=(
                f"Patient {pid} deactivated (soft-deleted) to preserve {appt_count} "
                "appointment history record(s)."
            ),
        )

    session.delete(patient)
    record_audit_log(
        session,
        event_type="PATIENT_DELETED",
        entity_type="patient",
        entity_id=pid,
        actor_type="staff",
        actor_id=actor_id,
        before_state=before,
        details="Permanently deleted from hospital.db (no appointment references)",
    )
    session.commit()
    return success_response(
        "delete_patient",
        {"deleted_mode": "hard", "patient_id": pid},
        message=f"Patient {pid} permanently deleted from database.",
    )
