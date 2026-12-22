"""Shared helpers for structured responses, date/time validation, transactions, and auditing."""

from datetime import date, datetime, time, timedelta, timezone
import json
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database.models import AuditLog

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")


def get_hospital_tz() -> timezone | ZoneInfo:
    """Return configured hospital timezone, with safe fallback for Asia/Kolkata."""
    tz_name = get_settings().hospital_timezone
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name == "Asia/Kolkata":
            return timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")
        return timezone.utc


def hospital_now(now_override: datetime | None = None) -> datetime:
    """Return current timezone-aware datetime in the configured hospital timezone."""
    tz = get_hospital_tz()
    if now_override is not None:
        if now_override.tzinfo is None:
            return now_override.replace(tzinfo=tz)
        return now_override.astimezone(tz)
    return datetime.now(tz)


def validate_date_str(date_str: str) -> date:
    """Validate YYYY-MM-DD date string and return parsed date."""
    if not date_str or not _DATE_RE.match(date_str.strip()):
        raise ValueError(f"Invalid date '{date_str}'. Expected YYYY-MM-DD format.")
    try:
        return date.fromisoformat(date_str.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date '{date_str}'.") from exc


def validate_time_str(time_str: str) -> time:
    """Validate 24-hour HH:MM time string and return parsed time."""
    if not time_str or not _TIME_RE.match(time_str.strip()):
        raise ValueError(f"Invalid time '{time_str}'. Expected 24-hour HH:MM format.")
    try:
        return time.fromisoformat(time_str.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid time '{time_str}'.") from exc


def parse_slot_datetime(schedule_date: str, start_time: str) -> datetime:
    """Combine schedule_date and start_time into a timezone-aware hospital datetime."""
    d = validate_date_str(schedule_date)
    t = validate_time_str(start_time)
    return datetime.combine(d, t, tzinfo=get_hospital_tz())


def validate_slot_window(start_time: str, end_time: str) -> int:
    """Validate slot start/end times and return positive duration in minutes."""
    start = validate_time_str(start_time)
    end = validate_time_str(end_time)
    start_mins = start.hour * 60 + start.minute
    end_mins = end.hour * 60 + end.minute
    if end_mins <= start_mins:
        raise ValueError(f"Invalid slot duration: start_time ({start_time}) must be before end_time ({end_time}).")
    return end_mins - start_mins


def times_overlap(start_a: str, end_a: str, start_b: str, end_b: str) -> bool:
    """Return True if two HH:MM intervals [start_a, end_a) and [start_b, end_b) overlap."""
    return start_a < end_b and start_b < end_a


def success_response(
    action: str,
    data: Any,
    *,
    message: str | None = None,
    count: int | None = None,
    executed: bool = True,
) -> dict[str, Any]:
    """Build a standard structured JSON-serializable tool success payload."""
    payload: dict[str, Any] = {
        "ok": True,
        "action": action,
        "executed": executed,
        "requires_confirmation": False,
        "data": data,
        "error": None,
        "timestamp": hospital_now().isoformat(),
    }
    if message is not None:
        payload["message"] = message
    if count is not None:
        payload["count"] = count
    return payload


def confirmation_required_response(
    action: str,
    confirmation_details: dict[str, Any],
    message: str,
) -> dict[str, Any]:
    """Build a structured response requesting explicit user confirmation before mutation."""
    return {
        "ok": True,
        "action": action,
        "executed": False,
        "requires_confirmation": True,
        "confirmation_details": confirmation_details,
        "message": message,
        "data": None,
        "error": None,
        "timestamp": hospital_now().isoformat(),
    }


def error_response(
    action: str,
    code: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a standard structured JSON-serializable tool error payload."""
    return {
        "ok": False,
        "action": action,
        "executed": False,
        "requires_confirmation": False,
        "data": None,
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        },
        "timestamp": hospital_now().isoformat(),
    }


def begin_immediate(session: Session) -> None:
    """Ensure an atomic write transaction (BEGIN IMMEDIATE on SQLite, standard BEGIN on PostgreSQL)."""
    bind = session.get_bind()
    dialect_name = bind.dialect.name if bind is not None else "sqlite"
    if not session.in_transaction():
        if dialect_name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        else:
            session.begin()
    else:
        conn = session.connection()
        if conn.dialect.name == "sqlite" and not conn.in_nested_transaction():
            try:
                conn.execute(text("SAVEPOINT sp_write_lock"))
                conn.execute(text("RELEASE SAVEPOINT sp_write_lock"))
            except Exception:
                pass


def record_audit_log(
    session: Session,
    *,
    event_type: str,
    entity_type: str,
    entity_id: str,
    actor_type: str,
    actor_id: str | None,
    before_state: dict[str, Any] | None = None,
    after_state: dict[str, Any] | None = None,
    details: str | None = None,
) -> None:
    """Insert an audit log record into `audit_logs` within the active transaction."""
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        # Ensure audit_logs exists even on fresh SQLite test DB copies if migrations weren't run yet
        session.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    actor_type TEXT NOT NULL,
                    actor_id TEXT,
                    before_state TEXT,
                    after_state TEXT,
                    details TEXT,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
                )
                """
            )
        )
    entry = AuditLog(
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_type=actor_type,
        actor_id=actor_id,
        before_state=json.dumps(before_state) if before_state is not None else None,
        after_state=json.dumps(after_state) if after_state is not None else None,
        details=details,
    )
    session.add(entry)
