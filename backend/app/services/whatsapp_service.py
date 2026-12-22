"""Official Meta WhatsApp Business Cloud API service for patient & doctor notifications."""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import Appointment, Doctor, Patient, WhatsAppNotification
from backend.app.tools.common import hospital_now

logger = logging.getLogger(__name__)

_NON_DIGITS_RE = re.compile(r"\D+")
_E164_DIGITS_RE = re.compile(r"^\d{8,15}$")
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_STATUS_ORDER = {"pending": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 1}


def _now_str() -> str:
    return hospital_now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_whatsapp_number(
    raw: str | None,
    *,
    default_country_code: str = "91",
) -> str | None:
    """Normalize a phone/WhatsApp number to E.164 digits without '+' (e.g. '919876500101')."""
    if not raw or not str(raw).strip():
        return None
    digits = _NON_DIGITS_RE.sub("", str(raw).strip())
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and default_country_code:
        digits = f"{default_country_code}{digits}"
    elif len(digits) == 11 and digits.startswith("0") and default_country_code:
        digits = f"{default_country_code}{digits[1:]}"
    if not _E164_DIGITS_RE.match(digits):
        return None
    return digits


def mask_whatsapp_number(number: str | None) -> str:
    """Return a privacy-safe masked phone representation for logs/non-privileged views."""
    if not number:
        return ""
    if len(number) <= 4:
        return "*" * len(number)
    return f"{number[:2]}{'*' * (len(number) - 6)}{number[-4:]}"


def _sanitize_error(message: str, settings: Settings) -> str:
    """Ensure API access tokens or app secrets are never persisted in error messages."""
    cleaned = message or "Unknown WhatsApp API error"
    for secret in (settings.whatsapp_access_token, settings.whatsapp_app_secret, settings.whatsapp_verify_token):
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned[:500]


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC-SHA256 webhook signature."""
    if not app_secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    provided = signature_header.removeprefix("sha256=").strip()
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


def build_template_payload(
    *,
    to_number: str,
    template_name: str,
    language_code: str,
    body_params: list[str],
) -> dict[str, Any]:
    """Build an official Meta WhatsApp Business Cloud API template message payload."""
    template_obj: dict[str, Any] = {
        "name": template_name,
        "language": {"code": language_code},
    }
    if body_params and template_name != "hello_world":
        template_obj["components"] = [
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": str(val) if val is not None else ""}
                    for val in body_params
                ],
            }
        ]
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number,
        "type": "template",
        "template": template_obj,
    }


def render_doctor_booking_message(
    *,
    doctor_name: str,
    appointment_id: str,
    patient_name: str,
    appointment_date: str,
    appointment_time: str,
    department: str,
) -> str:
    """Render the exact doctor new-booking notification text (for preview/audit, no medical info)."""
    return (
        f"Hello Dr. {doctor_name},\n\n"
        "You have received a new appointment booking!\n\n"
        f"Appointment ID: {appointment_id}\n"
        f"Patient Name: {patient_name}\n"
        f"Appointment Date: {appointment_date}\n"
        f"Appointment Time: {appointment_time}\n"
        f"Department: {department}\n\n"
        "Please check your hospital appointment dashboard for further details.\n\n"
        "Thank you!"
    )


def send_meta_template_message(
    *,
    to_number: str,
    template_name: str,
    body_params: list[str],
    settings: Settings | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[bool, str | None, str | None]:
    """Send a template message via Meta WhatsApp Cloud API with safe retries on transient errors.

    Returns (ok, meta_message_id, error_message). Never exposes access tokens.
    """
    cfg = settings or get_settings()
    if not cfg.whatsapp_enabled:
        return False, None, "WhatsApp notifications are disabled (WHATSAPP_ENABLED=false)."
    if not cfg.whatsapp_access_token.strip() or not cfg.whatsapp_phone_number_id.strip():
        return False, None, "WhatsApp Cloud API credentials are not configured."

    url = (
        f"https://graph.facebook.com/{cfg.whatsapp_api_version}/"
        f"{cfg.whatsapp_phone_number_id.strip()}/messages"
    )
    headers = {
        "Authorization": f"Bearer {cfg.whatsapp_access_token.strip()}",
        "Content-Type": "application/json",
    }
    payload = build_template_payload(
        to_number=to_number,
        template_name=template_name,
        language_code=cfg.whatsapp_template_language,
        body_params=body_params,
    )

    max_attempts = max(1, int(cfg.whatsapp_max_retries))
    last_error = "WhatsApp delivery failed."

    for attempt in range(1, max_attempts + 1):
        try:
            if http_post is not None:
                resp = http_post(url, headers=headers, json=payload, timeout=cfg.whatsapp_request_timeout_seconds)
            else:
                resp = httpx.post(url, headers=headers, json=payload, timeout=cfg.whatsapp_request_timeout_seconds)

            if 200 <= resp.status_code < 300:
                data = resp.json() if resp.content else {}
                messages = data.get("messages") or []
                meta_id = messages[0].get("id") if messages and isinstance(messages[0], dict) else None
                return True, meta_id, None

            err_detail = f"HTTP {resp.status_code}"
            try:
                err_json = resp.json()
                meta_err = err_json.get("error", {}) if isinstance(err_json, dict) else {}
                if isinstance(meta_err, dict) and meta_err.get("message"):
                    err_detail = f"HTTP {resp.status_code}: {meta_err['message']}"
            except Exception:
                pass

            last_error = _sanitize_error(err_detail, cfg)
            if resp.status_code not in _RETRYABLE_STATUS_CODES or attempt == max_attempts:
                return False, None, last_error

        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_error = _sanitize_error(f"Network error: {exc.__class__.__name__}: {exc}", cfg)
            if attempt == max_attempts:
                return False, None, last_error
        except Exception as exc:
            last_error = _sanitize_error(f"Unexpected error: {exc.__class__.__name__}: {exc}", cfg)
            return False, None, last_error

        # Bounded exponential backoff: 0.5s, 1.0s, ...
        sleep_fn(0.5 * (2 ** (attempt - 1)))

    return False, None, last_error


def serialize_notification(row: WhatsAppNotification) -> dict[str, Any]:
    """Serialize a WhatsAppNotification ORM row for API responses."""
    return {
        "notification_id": row.notification_id,
        "appointment_id": row.appointment_id,
        "recipient_type": row.recipient_type,
        "recipient_id": row.recipient_id,
        "whatsapp_number": row.whatsapp_number,
        "notification_type": row.notification_type,
        "message_status": row.message_status,
        "meta_message_id": row.meta_message_id,
        "error_message": row.error_message,
        "template_name": row.template_name,
        "retry_count": row.retry_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _resolve_contact(
    raw_whatsapp: str | None,
    raw_phone: str | None,
    opt_in: int | None,
    settings: Settings,
) -> tuple[str | None, str | None]:
    """Validate WhatsApp consent and normalize recipient number."""
    if opt_in is not None and int(opt_in) == 0:
        return None, "Recipient has not granted WhatsApp communication consent."
    candidate = raw_whatsapp if (raw_whatsapp and raw_whatsapp.strip()) else raw_phone
    normalized = normalize_whatsapp_number(candidate, default_country_code=settings.whatsapp_default_country_code)
    if not normalized:
        return None, "Recipient does not have a valid WhatsApp phone number."
    return normalized, None


def _dispatch_notification(
    session: Session,
    *,
    appointment_id: str,
    recipient_type: str,
    recipient_id: str,
    raw_whatsapp: str | None,
    raw_phone: str | None,
    opt_in: int | None,
    notification_type: str,
    idempotency_key: str,
    template_name: str,
    body_params: list[str],
    settings: Settings | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Idempotently dispatch a single WhatsApp notification and persist its tracking row."""
    cfg = settings or get_settings()

    existing = session.execute(
        select(WhatsAppNotification).where(WhatsAppNotification.idempotency_key == idempotency_key)
    ).scalar_one_or_none()
    if existing is not None:
        return serialize_notification(existing)

    now = _now_str()
    notif_id = f"WN-{uuid.uuid4().hex[:12].upper()}"
    resolved_number, contact_error = _resolve_contact(raw_whatsapp, raw_phone, opt_in, cfg)

    if contact_error:
        status_val = "failed"
        meta_id = None
        err_msg = contact_error
        stored_number = (raw_whatsapp or raw_phone or "").strip()
    else:
        assert resolved_number is not None
        stored_number = resolved_number
        ok, meta_id, err_msg = send_meta_template_message(
            to_number=resolved_number,
            template_name=template_name,
            body_params=body_params,
            settings=cfg,
            http_post=http_post,
            sleep_fn=sleep_fn,
        )
        status_val = "sent" if ok else "failed"

    if status_val == "failed":
        logger.warning(
            "WhatsApp notification failed: appointment_id=%s recipient_type=%s recipient_id=%s error=%s",
            appointment_id,
            recipient_type,
            recipient_id,
            err_msg,
        )

    row = WhatsAppNotification(
        notification_id=notif_id,
        appointment_id=appointment_id,
        recipient_type=recipient_type,
        recipient_id=recipient_id,
        whatsapp_number=stored_number,
        notification_type=notification_type,
        message_status=status_val,
        meta_message_id=meta_id,
        error_message=err_msg,
        idempotency_key=idempotency_key,
        template_name=template_name,
        template_params_json=json.dumps(body_params),
        retry_count=0,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return serialize_notification(row)


def _format_time_range(start_time: str | None, end_time: str | None) -> str:
    if start_time and end_time:
        return f"{start_time} - {end_time}"
    return start_time or ""


def notify_appointment_booked(
    session: Session,
    appointment: Appointment,
    *,
    settings: Settings | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Send booking notifications to both patient and doctor independently."""
    cfg = settings or get_settings()
    patient: Patient | None = appointment.patient
    doctor: Doctor | None = appointment.doctor
    schedule = appointment.schedule
    department = doctor.department.department_name if (doctor and doctor.department) else (doctor.specialization if doctor else "General")

    appt_date = schedule.schedule_date if schedule else ""
    appt_time = _format_time_range(schedule.start_time if schedule else None, schedule.end_time if schedule else None)
    patient_name = patient.patient_name if patient else appointment.patient_id
    doctor_name = doctor.doctor_name if doctor else appointment.doctor_id

    patient_result = _dispatch_notification(
        session,
        appointment_id=appointment.appointment_id,
        recipient_type="patient",
        recipient_id=appointment.patient_id,
        raw_whatsapp=patient.whatsapp_number if patient else None,
        raw_phone=patient.phone if patient else None,
        opt_in=patient.whatsapp_opt_in if patient else 0,
        notification_type="booking_confirmation",
        idempotency_key=f"{appointment.appointment_id}:patient:{appointment.patient_id}:booking_confirmation",
        template_name=cfg.whatsapp_template_patient_booking,
        body_params=[
            patient_name,
            appointment.appointment_id,
            doctor_name,
            department or "General",
            appt_date,
            appt_time,
            cfg.hospital_name,
            "Confirmed",
        ],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )

    doctor_result = _dispatch_notification(
        session,
        appointment_id=appointment.appointment_id,
        recipient_type="doctor",
        recipient_id=appointment.doctor_id,
        raw_whatsapp=doctor.whatsapp_number if doctor else None,
        raw_phone=doctor.phone if doctor else None,
        opt_in=doctor.whatsapp_opt_in if doctor else 0,
        notification_type="doctor_new_booking",
        idempotency_key=f"{appointment.appointment_id}:doctor:{appointment.doctor_id}:doctor_new_booking",
        template_name=cfg.whatsapp_template_doctor_booking,
        body_params=[
            doctor_name,
            appointment.appointment_id,
            patient_name,
            appt_date,
            appt_time,
            department or "General",
        ],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )

    return {"patient": patient_result, "doctor": doctor_result}


def notify_appointment_cancelled(
    session: Session,
    appointment: Appointment,
    *,
    settings: Settings | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Send cancellation notifications to both patient and doctor independently."""
    cfg = settings or get_settings()
    patient: Patient | None = appointment.patient
    doctor: Doctor | None = appointment.doctor
    schedule = appointment.schedule

    appt_date = schedule.schedule_date if schedule else ""
    appt_time = _format_time_range(schedule.start_time if schedule else None, schedule.end_time if schedule else None)
    patient_name = patient.patient_name if patient else appointment.patient_id
    doctor_name = doctor.doctor_name if doctor else appointment.doctor_id

    patient_result = _dispatch_notification(
        session,
        appointment_id=appointment.appointment_id,
        recipient_type="patient",
        recipient_id=appointment.patient_id,
        raw_whatsapp=patient.whatsapp_number if patient else None,
        raw_phone=patient.phone if patient else None,
        opt_in=patient.whatsapp_opt_in if patient else 0,
        notification_type="booking_cancellation",
        idempotency_key=f"{appointment.appointment_id}:patient:{appointment.patient_id}:booking_cancellation",
        template_name=cfg.whatsapp_template_patient_cancellation,
        body_params=[
            patient_name,
            appointment.appointment_id,
            doctor_name,
            appt_date,
            appt_time,
            cfg.hospital_name,
        ],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )

    doctor_result = _dispatch_notification(
        session,
        appointment_id=appointment.appointment_id,
        recipient_type="doctor",
        recipient_id=appointment.doctor_id,
        raw_whatsapp=doctor.whatsapp_number if doctor else None,
        raw_phone=doctor.phone if doctor else None,
        opt_in=doctor.whatsapp_opt_in if doctor else 0,
        notification_type="booking_cancellation",
        idempotency_key=f"{appointment.appointment_id}:doctor:{appointment.doctor_id}:booking_cancellation",
        template_name=cfg.whatsapp_template_doctor_cancellation,
        body_params=[
            doctor_name,
            appointment.appointment_id,
            patient_name,
            appt_date,
            appt_time,
        ],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )

    return {"patient": patient_result, "doctor": doctor_result}


def notify_appointment_rescheduled(
    session: Session,
    appointment: Appointment,
    *,
    previous_doctor: Doctor | None,
    previous_date: str,
    previous_start_time: str,
    previous_end_time: str,
    previous_schedule_id: str,
    settings: Settings | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Send rescheduling notifications to patient and affected doctor(s)."""
    cfg = settings or get_settings()
    patient: Patient | None = appointment.patient
    new_doctor: Doctor | None = appointment.doctor
    new_schedule = appointment.schedule

    patient_name = patient.patient_name if patient else appointment.patient_id
    new_doctor_name = new_doctor.doctor_name if new_doctor else appointment.doctor_id
    new_department = (
        new_doctor.department.department_name
        if (new_doctor and new_doctor.department)
        else (new_doctor.specialization if new_doctor else "General")
    )
    prev_time = _format_time_range(previous_start_time, previous_end_time)
    new_date = new_schedule.schedule_date if new_schedule else ""
    new_time = _format_time_range(new_schedule.start_time if new_schedule else None, new_schedule.end_time if new_schedule else None)
    new_sid = new_schedule.schedule_id if new_schedule else appointment.schedule_id

    patient_result = _dispatch_notification(
        session,
        appointment_id=appointment.appointment_id,
        recipient_type="patient",
        recipient_id=appointment.patient_id,
        raw_whatsapp=patient.whatsapp_number if patient else None,
        raw_phone=patient.phone if patient else None,
        opt_in=patient.whatsapp_opt_in if patient else 0,
        notification_type="booking_reschedule",
        idempotency_key=(
            f"{appointment.appointment_id}:patient:{appointment.patient_id}:"
            f"booking_reschedule:{previous_schedule_id}:{new_sid}"
        ),
        template_name=cfg.whatsapp_template_patient_reschedule,
        body_params=[
            patient_name,
            appointment.appointment_id,
            new_doctor_name,
            new_department or "General",
            f"{previous_date} {prev_time}".strip(),
            f"{new_date} {new_time}".strip(),
            cfg.hospital_name,
        ],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )

    doctor_changed = previous_doctor is not None and previous_doctor.doctor_id != appointment.doctor_id
    if doctor_changed and previous_doctor is not None:
        prev_doc_result = _dispatch_notification(
            session,
            appointment_id=appointment.appointment_id,
            recipient_type="doctor",
            recipient_id=previous_doctor.doctor_id,
            raw_whatsapp=previous_doctor.whatsapp_number,
            raw_phone=previous_doctor.phone,
            opt_in=previous_doctor.whatsapp_opt_in,
            notification_type="doctor_reassignment_cancelled",
            idempotency_key=(
                f"{appointment.appointment_id}:doctor:{previous_doctor.doctor_id}:"
                f"reassignment_cancelled:{previous_schedule_id}:{new_sid}"
            ),
            template_name=cfg.whatsapp_template_doctor_cancellation,
            body_params=[
                previous_doctor.doctor_name,
                appointment.appointment_id,
                patient_name,
                previous_date,
                prev_time,
            ],
            settings=cfg,
            http_post=http_post,
            sleep_fn=sleep_fn,
        )

        new_doc_result = _dispatch_notification(
            session,
            appointment_id=appointment.appointment_id,
            recipient_type="doctor",
            recipient_id=appointment.doctor_id,
            raw_whatsapp=new_doctor.whatsapp_number if new_doctor else None,
            raw_phone=new_doctor.phone if new_doctor else None,
            opt_in=new_doctor.whatsapp_opt_in if new_doctor else 0,
            notification_type="doctor_reassignment_assigned",
            idempotency_key=(
                f"{appointment.appointment_id}:doctor:{appointment.doctor_id}:"
                f"reassignment_assigned:{previous_schedule_id}:{new_sid}"
            ),
            template_name=cfg.whatsapp_template_doctor_booking,
            body_params=[
                new_doctor_name,
                appointment.appointment_id,
                patient_name,
                new_date,
                new_time,
                new_department or "General",
            ],
            settings=cfg,
            http_post=http_post,
            sleep_fn=sleep_fn,
        )
        return {
            "patient": patient_result,
            "previous_doctor": prev_doc_result,
            "doctor": new_doc_result,
        }

    doctor_result = _dispatch_notification(
        session,
        appointment_id=appointment.appointment_id,
        recipient_type="doctor",
        recipient_id=appointment.doctor_id,
        raw_whatsapp=new_doctor.whatsapp_number if new_doctor else None,
        raw_phone=new_doctor.phone if new_doctor else None,
        opt_in=new_doctor.whatsapp_opt_in if new_doctor else 0,
        notification_type="booking_reschedule",
        idempotency_key=(
            f"{appointment.appointment_id}:doctor:{appointment.doctor_id}:"
            f"booking_reschedule:{previous_schedule_id}:{new_sid}"
        ),
        template_name=cfg.whatsapp_template_doctor_reschedule,
        body_params=[
            new_doctor_name,
            appointment.appointment_id,
            patient_name,
            f"{previous_date} {prev_time}".strip(),
            f"{new_date} {new_time}".strip(),
        ],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )
    return {"patient": patient_result, "doctor": doctor_result}


def retry_failed_notification(
    session: Session,
    notification_id: str,
    *,
    settings: Settings | None = None,
    http_post: Callable[..., httpx.Response] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[bool, dict[str, Any] | None, str | None]:
    """Retry a failed WhatsApp notification by notification_id. Returns (ok, data, error_code)."""
    cfg = settings or get_settings()
    row = session.execute(
        select(WhatsAppNotification).where(WhatsAppNotification.notification_id == notification_id)
    ).scalar_one_or_none()
    if not row:
        return False, None, "NOTIFICATION_NOT_FOUND"
    if row.message_status != "failed":
        return False, serialize_notification(row), "NOTIFICATION_NOT_FAILED"

    normalized = normalize_whatsapp_number(row.whatsapp_number, default_country_code=cfg.whatsapp_default_country_code)
    if not normalized:
        row.retry_count += 1
        row.error_message = "Recipient does not have a valid WhatsApp phone number."
        row.updated_at = _now_str()
        session.commit()
        session.refresh(row)
        return True, serialize_notification(row), None

    try:
        params = json.loads(row.template_params_json) if row.template_params_json else []
    except Exception:
        params = []

    ok, meta_id, err_msg = send_meta_template_message(
        to_number=normalized,
        template_name=row.template_name or cfg.whatsapp_template_patient_booking,
        body_params=[str(p) for p in params],
        settings=cfg,
        http_post=http_post,
        sleep_fn=sleep_fn,
    )
    row.whatsapp_number = normalized
    row.retry_count += 1
    row.updated_at = _now_str()
    if ok:
        row.message_status = "sent"
        row.meta_message_id = meta_id
        row.error_message = None
    else:
        row.message_status = "failed"
        row.error_message = err_msg

    session.commit()
    session.refresh(row)
    return True, serialize_notification(row), None


def process_webhook_payload(session: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """Process Meta WhatsApp Business Cloud API webhook status callbacks."""
    updated_count = 0
    ignored_count = 0
    now = _now_str()

    entries = payload.get("entry") or []
    for entry in entries:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for status_item in value.get("statuses") or []:
                meta_id = status_item.get("id")
                new_status = (status_item.get("status") or "").strip().lower()
                if not meta_id or new_status not in {"sent", "delivered", "read", "failed"}:
                    ignored_count += 1
                    continue

                row = session.execute(
                    select(WhatsAppNotification).where(WhatsAppNotification.meta_message_id == meta_id)
                ).scalar_one_or_none()
                if not row:
                    ignored_count += 1
                    continue

                current_rank = _STATUS_ORDER.get(row.message_status, 0)
                new_rank = _STATUS_ORDER.get(new_status, 0)
                if new_status == "failed" or new_rank >= current_rank:
                    row.message_status = new_status
                    row.updated_at = now
                    if new_status == "failed":
                        errors = status_item.get("errors") or []
                        if errors and isinstance(errors[0], dict):
                            err_title = errors[0].get("title") or errors[0].get("message") or "Delivery failed"
                            row.error_message = str(err_title)[:500]
                        elif not row.error_message:
                            row.error_message = "Delivery failed via Meta webhook."
                    else:
                        row.error_message = None
                    updated_count += 1

    if updated_count:
        session.commit()
    return {"updated": updated_count, "ignored": ignored_count}


def get_notification_summary_and_list(
    session: Session,
    *,
    recipient_type: str | None = None,
    message_status: str | None = None,
    appointment_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Return aggregated Patient/Doctor status counts and recent notification records."""
    counts = {
        "patient": {"sent": 0, "delivered": 0, "read": 0, "failed": 0, "pending": 0},
        "doctor": {"sent": 0, "delivered": 0, "read": 0, "failed": 0, "pending": 0},
    }
    agg_rows = session.execute(
        select(
            WhatsAppNotification.recipient_type,
            WhatsAppNotification.message_status,
            func.count(WhatsAppNotification.notification_id),
        ).group_by(WhatsAppNotification.recipient_type, WhatsAppNotification.message_status)
    ).all()
    for r_type, m_status, cnt in agg_rows:
        if r_type in counts and m_status in counts[r_type]:
            counts[r_type][m_status] = int(cnt)

    stmt = select(WhatsAppNotification).order_by(
        WhatsAppNotification.created_at.desc(),
        WhatsAppNotification.notification_id.desc(),
    )
    if recipient_type:
        stmt = stmt.where(WhatsAppNotification.recipient_type == recipient_type.strip().lower())
    if message_status:
        stmt = stmt.where(WhatsAppNotification.message_status == message_status.strip().lower())
    if appointment_id:
        stmt = stmt.where(WhatsAppNotification.appointment_id == appointment_id.strip().upper())

    rows = session.execute(stmt.limit(max(1, min(limit, 200)))).scalars().all()
    return {
        "summary": counts,
        "notifications": [serialize_notification(r) for r in rows],
    }


def get_scoped_notifications(
    session: Session,
    *,
    recipient_type: str,
    recipient_id: str,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return privacy-scoped notification statuses for a single verified patient or doctor."""
    rows = session.execute(
        select(WhatsAppNotification)
        .where(
            WhatsAppNotification.recipient_type == recipient_type,
            WhatsAppNotification.recipient_id == recipient_id,
        )
        .order_by(
            WhatsAppNotification.created_at.desc(),
            WhatsAppNotification.notification_id.desc(),
        )
        .limit(max(1, min(limit, 200)))
    ).scalars().all()
    return [
        {
            "notification_id": r.notification_id,
            "appointment_id": r.appointment_id,
            "recipient_type": r.recipient_type,
            "notification_type": r.notification_type,
            "message_status": r.message_status,
            "error_message": r.error_message,
            "created_at": r.created_at,
            "updated_at": r.updated_at,
        }
        for r in rows
    ]
