"""Atomic, transaction-safe appointment booking, cancellation, and rescheduling tools."""

from datetime import datetime
import re
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from backend.app.database.models import Appointment, Doctor, DoctorSchedule, Patient
from backend.app.services.whatsapp_service import (
    notify_appointment_booked,
    notify_appointment_cancelled,
    notify_appointment_rescheduled,
)
from backend.app.tools.common import (
    begin_immediate,
    confirmation_required_response,
    error_response,
    hospital_now,
    parse_slot_datetime,
    record_audit_log,
    success_response,
    times_overlap,
    validate_date_str,
    validate_slot_window,
)

_APPT_ID_RE = re.compile(r"^A(\d+)$", re.IGNORECASE)


def _generate_next_appointment_id(session: Session) -> str:
    """Generate sequential A### ID matching existing hospital.db convention."""
    existing_ids = session.execute(select(Appointment.appointment_id)).scalars().all()
    max_num = 100
    for aid in existing_ids:
        match = _APPT_ID_RE.match(aid or "")
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"A{max_num + 1}"


def _serialize_appointment(appt: Appointment) -> dict[str, Any]:
    return {
        "appointment_id": appt.appointment_id,
        "patient_id": appt.patient_id,
        "patient_name": appt.patient.patient_name if appt.patient else None,
        "doctor_id": appt.doctor_id,
        "doctor_name": appt.doctor.doctor_name if appt.doctor else None,
        "specialization": appt.doctor.specialization if appt.doctor else None,
        "department_name": (
            appt.doctor.department.department_name
            if (appt.doctor and appt.doctor.department)
            else None
        ),
        "schedule_id": appt.schedule_id,
        "schedule_date": appt.schedule.schedule_date if appt.schedule else None,
        "start_time": appt.schedule.start_time if appt.schedule else None,
        "end_time": appt.schedule.end_time if appt.schedule else None,
        "reason": appt.reason,
        "appointment_status": appt.appointment_status,
        "created_at": appt.created_at,
    }


def _find_patient_time_conflict(
    session: Session,
    *,
    patient_id: str,
    schedule_date: str,
    start_time: str,
    end_time: str,
    exclude_appointment_id: str | None = None,
) -> Appointment | None:
    """Check whether patient already has an active Booked appointment overlapping the target window."""
    stmt = (
        select(Appointment)
        .join(DoctorSchedule, Appointment.schedule_id == DoctorSchedule.schedule_id)
        .options(joinedload(Appointment.schedule))
        .where(
            Appointment.patient_id == patient_id,
            Appointment.appointment_status == "Booked",
            DoctorSchedule.schedule_date == schedule_date,
        )
    )
    if exclude_appointment_id:
        stmt = stmt.where(Appointment.appointment_id != exclude_appointment_id)

    for existing in session.execute(stmt).scalars().all():
        if times_overlap(start_time, end_time, existing.schedule.start_time, existing.schedule.end_time):
            return existing
    return None


def get_all_appointments(
    session: Session,
    *,
    status: str | None = None,
    doctor_id: str | None = None,
    schedule_date: str | None = None,
    is_admin: bool = False,
    requester_patient_id: str | None = None,
    requester_doctor_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve appointments. Requires admin/staff, verified doctor, or patient scope."""
    has_patient = bool(requester_patient_id and requester_patient_id.strip())
    has_doctor = bool(requester_doctor_id and requester_doctor_id.strip())
    if not is_admin and not has_patient and not has_doctor:
        return error_response(
            "get_all_appointments",
            "UNAUTHORIZED",
            "Staff authorization, doctor sign-in, or patient verification is required to view appointments.",
        )

    stmt = (
        select(Appointment)
        .join(DoctorSchedule, Appointment.schedule_id == DoctorSchedule.schedule_id)
        .options(
            joinedload(Appointment.patient),
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .order_by(DoctorSchedule.schedule_date.asc(), DoctorSchedule.start_time.asc(), Appointment.appointment_id.asc())
    )

    if not is_admin:
        if has_doctor:
            stmt = stmt.where(Appointment.doctor_id == requester_doctor_id.strip().upper())
        elif has_patient:
            stmt = stmt.where(Appointment.patient_id == requester_patient_id.strip().upper())

    if status and status.strip():
        stmt = stmt.where(Appointment.appointment_status.ilike(status.strip()))

    if doctor_id and doctor_id.strip():
        stmt = stmt.where(Appointment.doctor_id == doctor_id.strip().upper())

    if schedule_date and schedule_date.strip():
        try:
            validated_date = validate_date_str(schedule_date).isoformat()
        except ValueError as exc:
            return error_response("get_all_appointments", "INVALID_DATE", str(exc))
        stmt = stmt.where(DoctorSchedule.schedule_date == validated_date)

    rows = session.execute(stmt).scalars().all()
    items = [_serialize_appointment(a) for a in rows]
    return success_response(
        "get_all_appointments",
        items,
        count=len(items),
        message=f"Retrieved {len(items)} appointment(s).",
    )


def book_appointment(
    session: Session,
    *,
    patient_id: str,
    schedule_id: str,
    doctor_id: str | None = None,
    reason: str | None = None,
    confirmed: bool = False,
    requester_patient_id: str | None = None,
    is_admin: bool = False,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """Validate and atomically book an appointment after explicit confirmation."""
    pid = (patient_id or "").strip().upper()
    sid = (schedule_id or "").strip()
    if not pid or not sid:
        return error_response(
            "book_appointment",
            "MISSING_PARAMETER",
            "Both patient_id and schedule_id are required.",
        )

    if not is_admin and (not requester_patient_id or requester_patient_id.strip().upper() != pid):
        return error_response(
            "book_appointment",
            "UNAUTHORIZED",
            "You can only book appointments for your own verified patient account.",
        )

    patient = session.execute(select(Patient).where(Patient.patient_id == pid)).scalar_one_or_none()
    if not patient:
        return error_response("book_appointment", "PATIENT_NOT_FOUND", f"Patient '{pid}' was not found.")
    if (patient.status or "Active") == "Deleted":
        return error_response(
            "book_appointment",
            "PATIENT_DELETED",
            f"Patient '{pid}' has been deleted/deactivated and cannot book appointments.",
        )
    if (patient.status or "Active") == "Blocked":
        reason_text = patient.block_reason or "Blocked by hospital staff."
        return error_response(
            "book_appointment",
            "PATIENT_BLOCKED",
            f"Booking is blocked for patient {pid}: {reason_text}",
            details={"block_reason": reason_text, "blocked_at": patient.blocked_at},
        )

    slot = session.execute(
        select(DoctorSchedule)
        .options(joinedload(DoctorSchedule.doctor).joinedload(Doctor.department))
        .where(DoctorSchedule.schedule_id == sid)
    ).scalar_one_or_none()
    if not slot:
        return error_response("book_appointment", "SCHEDULE_NOT_FOUND", f"Schedule slot '{sid}' was not found.")

    if doctor_id and doctor_id.strip().upper() != slot.doctor_id:
        return error_response(
            "book_appointment",
            "DOCTOR_SCHEDULE_MISMATCH",
            f"Schedule '{sid}' belongs to doctor '{slot.doctor_id}', not '{doctor_id.strip().upper()}'.",
        )

    try:
        duration_mins = validate_slot_window(slot.start_time, slot.end_time)
        slot_dt = parse_slot_datetime(slot.schedule_date, slot.start_time)
    except ValueError as exc:
        return error_response("book_appointment", "INVALID_SLOT_TIME", str(exc))

    if slot_dt < hospital_now(now_override):
        return error_response(
            "book_appointment",
            "PAST_SLOT",
            f"Cannot book an appointment in the past ({slot.schedule_date} {slot.start_time}).",
        )

    if slot.availability_status != "Available":
        return error_response(
            "book_appointment",
            "SLOT_UNAVAILABLE",
            f"Schedule slot '{sid}' is currently '{slot.availability_status}'.",
        )

    active_for_slot = session.execute(
        select(Appointment).where(
            and_(
                Appointment.schedule_id == sid,
                Appointment.appointment_status == "Booked",
            )
        )
    ).scalar_one_or_none()
    if active_for_slot:
        return error_response(
            "book_appointment",
            "DUPLICATE_SLOT_BOOKING",
            f"Schedule slot '{sid}' already has an active appointment ({active_for_slot.appointment_id}).",
        )

    overlap = _find_patient_time_conflict(
        session,
        patient_id=pid,
        schedule_date=slot.schedule_date,
        start_time=slot.start_time,
        end_time=slot.end_time,
    )
    if overlap:
        return error_response(
            "book_appointment",
            "PATIENT_TIME_CONFLICT",
            (
                f"Patient {pid} already has a booked appointment ({overlap.appointment_id}) "
                f"overlapping {slot.schedule_date} {slot.start_time}-{slot.end_time}."
            ),
            details={"conflicting_appointment_id": overlap.appointment_id},
        )

    confirmation_details = {
        "operation": "book_appointment",
        "patient_id": pid,
        "patient_name": patient.patient_name,
        "doctor_id": slot.doctor_id,
        "doctor_name": slot.doctor.doctor_name if slot.doctor else None,
        "specialization": slot.doctor.specialization if slot.doctor else None,
        "department_name": (
            slot.doctor.department.department_name
            if (slot.doctor and slot.doctor.department)
            else None
        ),
        "consultation_fee": slot.doctor.consultation_fee if slot.doctor else None,
        "schedule_id": slot.schedule_id,
        "schedule_date": slot.schedule_date,
        "start_time": slot.start_time,
        "end_time": slot.end_time,
        "duration_minutes": duration_mins,
        "reason": reason.strip() if reason else "General consultation",
    }

    if not confirmed:
        return confirmation_required_response(
            "book_appointment",
            confirmation_details,
            (
                f"Please confirm booking with {confirmation_details['doctor_name']} "
                f"on {slot.schedule_date} from {slot.start_time} to {slot.end_time} "
                f"for {patient.patient_name} ({pid})."
            ),
        )

    try:
        begin_immediate(session)
        # Re-read inside write lock to prevent race conditions
        locked_slot = session.execute(
            select(DoctorSchedule).where(DoctorSchedule.schedule_id == sid)
        ).scalar_one()
        if locked_slot.availability_status != "Available":
            session.rollback()
            return error_response(
                "book_appointment",
                "SLOT_UNAVAILABLE",
                f"Schedule slot '{sid}' is no longer available.",
            )

        if _find_patient_time_conflict(
            session,
            patient_id=pid,
            schedule_date=locked_slot.schedule_date,
            start_time=locked_slot.start_time,
            end_time=locked_slot.end_time,
        ):
            session.rollback()
            return error_response(
                "book_appointment",
                "PATIENT_TIME_CONFLICT",
                "Conflicting appointment detected during transaction.",
            )

        new_id = _generate_next_appointment_id(session)
        new_appt = Appointment(
            appointment_id=new_id,
            patient_id=pid,
            doctor_id=locked_slot.doctor_id,
            schedule_id=sid,
            reason=confirmation_details["reason"],
            appointment_status="Booked",
            created_at=hospital_now(now_override).strftime("%Y-%m-%d %H:%M:%S"),
        )
        locked_slot.availability_status = "Booked"
        session.add(new_appt)
        session.flush()

        record_audit_log(
            session,
            event_type="APPOINTMENT_BOOKED",
            entity_type="appointment",
            entity_id=new_id,
            actor_type="admin" if is_admin else "patient",
            actor_id=requester_patient_id or pid,
            before_state={"schedule_id": sid, "availability_status": "Available"},
            after_state={
                "appointment_id": new_id,
                "patient_id": pid,
                "doctor_id": locked_slot.doctor_id,
                "schedule_id": sid,
                "appointment_status": "Booked",
            },
            details=confirmation_details["reason"],
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        return error_response(
            "book_appointment",
            "CONFLICT_INTEGRITY_ERROR",
            "Booking rejected due to a duplicate or conflicting schedule constraint.",
            details={"reason": str(exc)},
        )

    saved = session.execute(
        select(Appointment)
        .options(
            joinedload(Appointment.patient),
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .where(Appointment.appointment_id == new_id)
    ).scalar_one()

    try:
        notifications = notify_appointment_booked(session, saved)
    except Exception:
        notifications = {}

    payload = _serialize_appointment(saved)
    payload["notifications"] = notifications

    return success_response(
        "book_appointment",
        payload,
        message=f"Appointment {new_id} booked successfully.",
    )


def cancel_appointment(
    session: Session,
    *,
    appointment_id: str,
    reason: str | None = None,
    confirmed: bool = False,
    requester_patient_id: str | None = None,
    is_admin: bool = False,
) -> dict[str, Any]:
    """Cancel a booked appointment while preserving appointment history and freeing the slot."""
    aid = (appointment_id or "").strip().upper()
    if not aid:
        return error_response("cancel_appointment", "MISSING_PARAMETER", "appointment_id is required.")

    appt = session.execute(
        select(Appointment)
        .options(
            joinedload(Appointment.patient),
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .where(Appointment.appointment_id == aid)
    ).scalar_one_or_none()
    if not appt:
        return error_response(
            "cancel_appointment",
            "APPOINTMENT_NOT_FOUND",
            f"Appointment '{aid}' was not found.",
        )

    if not is_admin and (not requester_patient_id or requester_patient_id.strip().upper() != appt.patient_id):
        return error_response(
            "cancel_appointment",
            "UNAUTHORIZED",
            "You are not authorized to cancel another patient's appointment.",
        )

    if appt.appointment_status != "Booked":
        return error_response(
            "cancel_appointment",
            "INVALID_STATUS",
            f"Appointment '{aid}' cannot be cancelled because its status is '{appt.appointment_status}'.",
        )

    confirmation_details = {
        "operation": "cancel_appointment",
        "appointment_id": appt.appointment_id,
        "patient_id": appt.patient_id,
        "patient_name": appt.patient.patient_name if appt.patient else None,
        "doctor_id": appt.doctor_id,
        "doctor_name": appt.doctor.doctor_name if appt.doctor else None,
        "schedule_id": appt.schedule_id,
        "schedule_date": appt.schedule.schedule_date if appt.schedule else None,
        "start_time": appt.schedule.start_time if appt.schedule else None,
        "end_time": appt.schedule.end_time if appt.schedule else None,
        "cancellation_reason": reason.strip() if reason else "Cancelled by request",
    }

    if not confirmed:
        return confirmation_required_response(
            "cancel_appointment",
            confirmation_details,
            (
                f"Please confirm cancelling appointment {aid} with "
                f"{confirmation_details['doctor_name']} on "
                f"{confirmation_details['schedule_date']} at {confirmation_details['start_time']}."
            ),
        )

    begin_immediate(session)
    locked_appt = session.execute(
        select(Appointment).where(Appointment.appointment_id == aid)
    ).scalar_one()
    if locked_appt.appointment_status != "Booked":
        session.rollback()
        return error_response(
            "cancel_appointment",
            "INVALID_STATUS",
            f"Appointment '{aid}' is already '{locked_appt.appointment_status}'.",
        )

    before_state = {
        "appointment_id": locked_appt.appointment_id,
        "appointment_status": locked_appt.appointment_status,
        "schedule_id": locked_appt.schedule_id,
    }
    locked_appt.appointment_status = "Cancelled"

    locked_slot = session.execute(
        select(DoctorSchedule).where(DoctorSchedule.schedule_id == locked_appt.schedule_id)
    ).scalar_one_or_none()
    if locked_slot:
        locked_slot.availability_status = "Available"

    record_audit_log(
        session,
        event_type="APPOINTMENT_CANCELLED",
        entity_type="appointment",
        entity_id=aid,
        actor_type="admin" if is_admin else "patient",
        actor_id=requester_patient_id or locked_appt.patient_id,
        before_state=before_state,
        after_state={
            "appointment_id": aid,
            "appointment_status": "Cancelled",
            "schedule_id": locked_appt.schedule_id,
        },
        details=confirmation_details["cancellation_reason"],
    )
    session.commit()
    session.expire_all()
    refreshed = session.execute(
        select(Appointment)
        .options(
            joinedload(Appointment.patient),
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .where(Appointment.appointment_id == aid)
    ).scalar_one()

    try:
        notifications = notify_appointment_cancelled(session, refreshed)
    except Exception:
        notifications = {}

    payload = _serialize_appointment(refreshed)
    payload["notifications"] = notifications

    return success_response(
        "cancel_appointment",
        payload,
        message=f"Appointment {aid} has been cancelled and history preserved.",
    )


def reschedule_appointment(
    session: Session,
    *,
    appointment_id: str,
    new_schedule_id: str,
    reason: str | None = None,
    confirmed: bool = False,
    requester_patient_id: str | None = None,
    is_admin: bool = False,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """Atomically reschedule an existing Booked appointment to a valid future available slot."""
    aid = (appointment_id or "").strip().upper()
    new_sid = (new_schedule_id or "").strip()
    if not aid or not new_sid:
        return error_response(
            "reschedule_appointment",
            "MISSING_PARAMETER",
            "Both appointment_id and new_schedule_id are required.",
        )

    appt = session.execute(
        select(Appointment)
        .options(
            joinedload(Appointment.patient),
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .where(Appointment.appointment_id == aid)
    ).scalar_one_or_none()
    if not appt:
        return error_response(
            "reschedule_appointment",
            "APPOINTMENT_NOT_FOUND",
            f"Appointment '{aid}' was not found.",
        )

    if not is_admin and (not requester_patient_id or requester_patient_id.strip().upper() != appt.patient_id):
        return error_response(
            "reschedule_appointment",
            "UNAUTHORIZED",
            "You are not authorized to reschedule another patient's appointment.",
        )

    if appt.appointment_status != "Booked":
        return error_response(
            "reschedule_appointment",
            "INVALID_STATUS",
            f"Only 'Booked' appointments can be rescheduled (current status: '{appt.appointment_status}').",
        )

    if appt.schedule_id == new_sid:
        return error_response(
            "reschedule_appointment",
            "SAME_SLOT",
            "The target schedule slot is identical to the current appointment slot.",
        )

    new_slot = session.execute(
        select(DoctorSchedule)
        .options(joinedload(DoctorSchedule.doctor).joinedload(Doctor.department))
        .where(DoctorSchedule.schedule_id == new_sid)
    ).scalar_one_or_none()
    if not new_slot:
        return error_response(
            "reschedule_appointment",
            "SCHEDULE_NOT_FOUND",
            f"Target schedule slot '{new_sid}' was not found.",
        )

    try:
        validate_slot_window(new_slot.start_time, new_slot.end_time)
        new_slot_dt = parse_slot_datetime(new_slot.schedule_date, new_slot.start_time)
    except ValueError as exc:
        return error_response("reschedule_appointment", "INVALID_SLOT_TIME", str(exc))

    if new_slot_dt < hospital_now(now_override):
        return error_response(
            "reschedule_appointment",
            "PAST_SLOT",
            f"Cannot reschedule to a slot in the past ({new_slot.schedule_date} {new_slot.start_time}).",
        )

    if new_slot.availability_status != "Available":
        return error_response(
            "reschedule_appointment",
            "SLOT_UNAVAILABLE",
            f"Target slot '{new_sid}' is currently '{new_slot.availability_status}'.",
        )

    active_target = session.execute(
        select(Appointment).where(
            and_(
                Appointment.schedule_id == new_sid,
                Appointment.appointment_status == "Booked",
            )
        )
    ).scalar_one_or_none()
    if active_target:
        return error_response(
            "reschedule_appointment",
            "DUPLICATE_SLOT_BOOKING",
            f"Target slot '{new_sid}' is already booked ({active_target.appointment_id}).",
        )

    overlap = _find_patient_time_conflict(
        session,
        patient_id=appt.patient_id,
        schedule_date=new_slot.schedule_date,
        start_time=new_slot.start_time,
        end_time=new_slot.end_time,
        exclude_appointment_id=appt.appointment_id,
    )
    if overlap:
        return error_response(
            "reschedule_appointment",
            "PATIENT_TIME_CONFLICT",
            (
                f"Patient {appt.patient_id} already has another appointment ({overlap.appointment_id}) "
                f"overlapping {new_slot.schedule_date} {new_slot.start_time}-{new_slot.end_time}."
            ),
            details={"conflicting_appointment_id": overlap.appointment_id},
        )

    confirmation_details = {
        "operation": "reschedule_appointment",
        "appointment_id": appt.appointment_id,
        "patient_id": appt.patient_id,
        "patient_name": appt.patient.patient_name if appt.patient else None,
        "from_slot": {
            "schedule_id": appt.schedule_id,
            "doctor_id": appt.doctor_id,
            "doctor_name": appt.doctor.doctor_name if appt.doctor else None,
            "schedule_date": appt.schedule.schedule_date if appt.schedule else None,
            "start_time": appt.schedule.start_time if appt.schedule else None,
            "end_time": appt.schedule.end_time if appt.schedule else None,
        },
        "to_slot": {
            "schedule_id": new_slot.schedule_id,
            "doctor_id": new_slot.doctor_id,
            "doctor_name": new_slot.doctor.doctor_name if new_slot.doctor else None,
            "schedule_date": new_slot.schedule_date,
            "start_time": new_slot.start_time,
            "end_time": new_slot.end_time,
        },
        "reason": reason.strip() if reason else appt.reason,
    }

    if not confirmed:
        return confirmation_required_response(
            "reschedule_appointment",
            confirmation_details,
            (
                f"Please confirm rescheduling appointment {aid} from "
                f"{confirmation_details['from_slot']['schedule_date']} {confirmation_details['from_slot']['start_time']} "
                f"to {new_slot.schedule_date} {new_slot.start_time} ({confirmation_details['to_slot']['doctor_name']})."
            ),
        )

    prev_doctor = appt.doctor
    prev_schedule_id = appt.schedule_id
    prev_date = appt.schedule.schedule_date if appt.schedule else ""
    prev_start_time = appt.schedule.start_time if appt.schedule else ""
    prev_end_time = appt.schedule.end_time if appt.schedule else ""

    try:
        begin_immediate(session)
        locked_appt = session.execute(
            select(Appointment).where(Appointment.appointment_id == aid)
        ).scalar_one()
        locked_new_slot = session.execute(
            select(DoctorSchedule).where(DoctorSchedule.schedule_id == new_sid)
        ).scalar_one()

        if locked_appt.appointment_status != "Booked":
            session.rollback()
            return error_response(
                "reschedule_appointment",
                "INVALID_STATUS",
                f"Appointment '{aid}' is no longer 'Booked'.",
            )
        if locked_new_slot.availability_status != "Available":
            session.rollback()
            return error_response(
                "reschedule_appointment",
                "SLOT_UNAVAILABLE",
                f"Target slot '{new_sid}' is no longer available.",
            )

        old_slot = session.execute(
            select(DoctorSchedule).where(DoctorSchedule.schedule_id == locked_appt.schedule_id)
        ).scalar_one_or_none()

        before_state = {
            "appointment_id": locked_appt.appointment_id,
            "doctor_id": locked_appt.doctor_id,
            "schedule_id": locked_appt.schedule_id,
            "reason": locked_appt.reason,
        }

        if old_slot:
            old_slot.availability_status = "Available"
        locked_new_slot.availability_status = "Booked"
        locked_appt.schedule_id = locked_new_slot.schedule_id
        locked_appt.doctor_id = locked_new_slot.doctor_id
        if reason and reason.strip():
            locked_appt.reason = reason.strip()

        record_audit_log(
            session,
            event_type="APPOINTMENT_RESCHEDULED",
            entity_type="appointment",
            entity_id=aid,
            actor_type="admin" if is_admin else "patient",
            actor_id=requester_patient_id or locked_appt.patient_id,
            before_state=before_state,
            after_state={
                "appointment_id": locked_appt.appointment_id,
                "doctor_id": locked_appt.doctor_id,
                "schedule_id": locked_appt.schedule_id,
                "reason": locked_appt.reason,
            },
            details=f"Rescheduled from {before_state['schedule_id']} to {locked_new_slot.schedule_id}",
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        return error_response(
            "reschedule_appointment",
            "CONFLICT_INTEGRITY_ERROR",
            "Rescheduling failed due to a schedule conflict.",
            details={"reason": str(exc)},
        )

    session.expire_all()
    updated = session.execute(
        select(Appointment)
        .options(
            joinedload(Appointment.patient),
            joinedload(Appointment.doctor).joinedload(Doctor.department),
            joinedload(Appointment.schedule),
        )
        .where(Appointment.appointment_id == aid)
    ).scalar_one()

    try:
        notifications = notify_appointment_rescheduled(
            session,
            updated,
            previous_doctor=prev_doctor,
            previous_date=prev_date,
            previous_start_time=prev_start_time,
            previous_end_time=prev_end_time,
            previous_schedule_id=prev_schedule_id,
        )
    except Exception:
        notifications = {}

    payload = _serialize_appointment(updated)
    payload["notifications"] = notifications

    return success_response(
        "reschedule_appointment",
        payload,
        message=f"Appointment {aid} rescheduled to {updated.schedule.schedule_date} {updated.schedule.start_time}.",
    )
