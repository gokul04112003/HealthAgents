"""HMAC-signed bearer authentication & authorization for patient and staff roles."""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import time
from typing import Literal

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database.connection import get_db
from backend.app.database.models import StaffMember
from backend.app.tools.common import begin_immediate, record_audit_log
from backend.app.tools.doctor_tools import verify_doctor
from backend.app.tools.patient_tools import register_patient, verify_patient

_bearer_scheme = HTTPBearer(auto_error=False)
_STAFF_ID_RE = re.compile(r"^STF(\d+)$", re.IGNORECASE)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class AuthContext:
    """Verified caller identity extracted from a signed bearer token."""

    role: Literal["patient", "doctor", "staff"]
    patient_id: str | None = None
    patient_name: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None
    staff_id: str | None = None
    staff_name: str | None = None
    expires_at: int = 0


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_session_token(
    *,
    role: Literal["patient", "doctor", "staff"],
    patient_id: str | None = None,
    patient_name: str | None = None,
    doctor_id: str | None = None,
    doctor_name: str | None = None,
    staff_id: str | None = None,
    staff_name: str | None = None,
    ttl_minutes: int | None = None,
) -> tuple[str, int]:
    """Create a signed HMAC-SHA256 bearer token and return (token, expires_at_epoch)."""
    settings = get_settings()
    ttl = ttl_minutes if ttl_minutes is not None else settings.patient_session_ttl_minutes
    exp = int(time.time()) + max(1, ttl) * 60
    payload = {
        "role": role,
        "patient_id": patient_id,
        "patient_name": patient_name,
        "doctor_id": doctor_id,
        "doctor_name": doctor_name,
        "staff_id": staff_id,
        "staff_name": staff_name,
        "exp": exp,
    }
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(
        settings.app_secret_key.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64encode(sig)}", exp


def decode_session_token(token: str) -> AuthContext:
    """Validate signature and expiration of a session token."""
    settings = get_settings()
    try:
        payload_b64, sig_b64 = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
        ) from exc

    expected_sig = hmac.new(
        settings.app_secret_key.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()

    try:
        provided_sig = _b64decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token signature.",
            )
        payload = json.loads(_b64decode(payload_b64).decode("utf-8"))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token payload.",
        ) from exc

    exp = int(payload.get("exp", 0))
    if exp < int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication session has expired.",
        )

    role = payload.get("role")
    if role not in ("patient", "doctor", "staff"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session role.",
        )

    return AuthContext(
        role=role,
        patient_id=payload.get("patient_id"),
        patient_name=payload.get("patient_name"),
        doctor_id=payload.get("doctor_id"),
        doctor_name=payload.get("doctor_name"),
        staff_id=payload.get("staff_id"),
        staff_name=payload.get("staff_name"),
        expires_at=exp,
    )


def issue_patient_token(
    session: Session,
    *,
    patient_id: str,
    phone: str | None = None,
    email: str | None = None,
) -> tuple[str, AuthContext]:
    """Verify patient identity against SQLite and issue a scoped patient token."""
    res = verify_patient(session, patient_id=patient_id, phone=phone, email=email)
    if not res["ok"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=res["error"]["message"],
        )
    data = res["data"]
    token, exp = create_session_token(
        role="patient",
        patient_id=data["patient_id"],
        patient_name=data["patient_name"],
    )
    return token, AuthContext(
        role="patient",
        patient_id=data["patient_id"],
        patient_name=data["patient_name"],
        expires_at=exp,
    )


def register_and_issue_patient_token(
    session: Session,
    *,
    patient_name: str,
    age: int | None = None,
    gender: str | None = None,
    phone: str | None = None,
    email: str | None = None,
) -> tuple[str, AuthContext]:
    """Register a new patient in SQLite and issue a scoped patient bearer token."""
    res = register_patient(
        session,
        patient_name=patient_name,
        age=age,
        gender=gender,
        phone=phone,
        email=email,
    )
    if not res["ok"]:
        code = res["error"]["code"]
        http_status = (
            status.HTTP_409_CONFLICT
            if code == "PATIENT_ALREADY_EXISTS"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=http_status, detail=res["error"]["message"])
    data = res["data"]
    token, exp = create_session_token(
        role="patient",
        patient_id=data["patient_id"],
        patient_name=data["patient_name"],
    )
    return token, AuthContext(
        role="patient",
        patient_id=data["patient_id"],
        patient_name=data["patient_name"],
        expires_at=exp,
    )


def issue_doctor_token(
    session: Session,
    *,
    doctor_id: str,
    phone: str,
) -> tuple[str, AuthContext]:
    """Verify doctor credentials against SQLite and issue a doctor session token."""
    res = verify_doctor(session, doctor_id=doctor_id, phone=phone)
    if not res["ok"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=res["error"]["message"],
        )
    data = res["data"]
    token, exp = create_session_token(
        role="doctor",
        doctor_id=data["doctor_id"],
        doctor_name=data["doctor_name"],
    )
    return token, AuthContext(
        role="doctor",
        doctor_id=data["doctor_id"],
        doctor_name=data["doctor_name"],
        expires_at=exp,
    )


def _hash_password(password: str) -> str:
    """Hash a staff password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return hmac.compare_digest(candidate, expected)


def _next_staff_id(session: Session) -> str:
    existing = list(session.execute(select(StaffMember.staff_id)).scalars().all())
    max_num = 100
    for item in existing:
        if m := _STAFF_ID_RE.match(item or ""):
            max_num = max(max_num, int(m.group(1)))
    return f"STF{max_num + 1}"


def _ensure_staff_table(session: Session) -> None:
    StaffMember.__table__.create(bind=session.get_bind(), checkfirst=True)


def register_and_issue_staff_token(
    session: Session,
    *,
    staff_name: str,
    email: str,
    password: str,
    invite_pin: str,
    phone: str | None = None,
    department: str | None = None,
) -> tuple[str, AuthContext]:
    """Register a new hospital staff member after verifying the hospital invite PIN."""
    settings = get_settings()
    if not invite_pin or not hmac.compare_digest(invite_pin.strip(), settings.staff_access_pin):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid staff authorization PIN.",
        )

    clean_name = (staff_name or "").strip()
    clean_email = (email or "").strip().lower()
    clean_phone = (phone or "").strip() or None
    clean_dept = (department or "").strip() or "Administration"

    if len(clean_name) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Staff name must be at least 2 characters.")
    if not _EMAIL_RE.match(clean_email):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please enter a valid work email address.")
    if len(password or "") < 6:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password must be at least 6 characters.")

    _ensure_staff_table(session)
    existing = session.execute(
        select(StaffMember).where(func.lower(StaffMember.email) == clean_email)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A staff account with email '{clean_email}' already exists ({existing.staff_id}).",
        )

    begin_immediate(session)
    staff_id = _next_staff_id(session)
    staff = StaffMember(
        staff_id=staff_id,
        staff_name=clean_name,
        email=clean_email,
        phone=clean_phone,
        department=clean_dept,
        password_hash=_hash_password(password),
    )
    session.add(staff)
    session.flush()
    record_audit_log(
        session,
        event_type="STAFF_REGISTERED",
        entity_type="staff",
        entity_id=staff_id,
        actor_type="staff",
        actor_id=staff_id,
        after_state={"staff_id": staff_id, "staff_name": clean_name, "email": clean_email, "department": clean_dept},
    )
    session.commit()

    token, exp = create_session_token(
        role="staff",
        staff_id=staff_id,
        staff_name=clean_name,
    )
    return token, AuthContext(
        role="staff",
        staff_id=staff_id,
        staff_name=clean_name,
        expires_at=exp,
    )


def issue_staff_token(
    access_pin: str | None = None,
    *,
    session: Session | None = None,
    identifier: str | None = None,
    password: str | None = None,
) -> tuple[str, AuthContext]:
    """Authenticate hospital staff via registered account (ID/email + password) or staff access PIN."""
    if identifier and password:
        if session is None:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database session missing.")
        _ensure_staff_table(session)
        ident = identifier.strip()
        staff = session.execute(
            select(StaffMember).where(
                (func.lower(StaffMember.email) == ident.lower())
                | (func.upper(StaffMember.staff_id) == ident.upper())
            )
        ).scalar_one_or_none()
        if not staff or not _verify_password(password, staff.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid staff ID/email or password.",
            )
        token, exp = create_session_token(
            role="staff",
            staff_id=staff.staff_id,
            staff_name=staff.staff_name,
        )
        return token, AuthContext(
            role="staff",
            staff_id=staff.staff_id,
            staff_name=staff.staff_name,
            expires_at=exp,
        )

    settings = get_settings()
    if not access_pin or not hmac.compare_digest(access_pin.strip(), settings.staff_access_pin):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid staff access PIN.",
        )
    token, exp = create_session_token(
        role="staff",
        patient_id=None,
        patient_name="Hospital Staff",
        staff_name="Hospital Staff",
    )
    return token, AuthContext(
        role="staff",
        patient_id=None,
        patient_name="Hospital Staff",
        staff_name="Hospital Staff",
        expires_at=exp,
    )


def reset_staff_password_and_issue_token(
    session: Session,
    *,
    identifier: str,
    invite_pin: str,
    new_password: str,
) -> tuple[str, AuthContext]:
    """Reset a registered staff member's password after verifying the hospital authorization PIN."""
    settings = get_settings()
    if not invite_pin or not hmac.compare_digest(invite_pin.strip(), settings.staff_access_pin):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid staff authorization PIN.",
        )

    ident = (identifier or "").strip()
    if not ident:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Staff ID or work email is required.",
        )
    if len(new_password or "") < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 6 characters.",
        )

    _ensure_staff_table(session)
    staff = session.execute(
        select(StaffMember).where(
            (func.lower(StaffMember.email) == ident.lower())
            | (func.upper(StaffMember.staff_id) == ident.upper())
        )
    ).scalar_one_or_none()
    if not staff:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No staff account found for '{ident}'.",
        )

    begin_immediate(session)
    staff.password_hash = _hash_password(new_password)
    record_audit_log(
        session,
        event_type="STAFF_PASSWORD_RESET",
        entity_type="staff",
        entity_id=staff.staff_id,
        actor_type="staff",
        actor_id=staff.staff_id,
        details=f"Password reset for {staff.email}",
    )
    session.commit()

    token, exp = create_session_token(
        role="staff",
        staff_id=staff.staff_id,
        staff_name=staff.staff_name,
    )
    return token, AuthContext(
        role="staff",
        staff_id=staff.staff_id,
        staff_name=staff.staff_name,
        expires_at=exp,
    )


def get_optional_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthContext | None:
    """Return AuthContext if a Bearer token is provided, else None."""
    if credentials is None or not credentials.credentials:
        return None
    return decode_session_token(credentials.credentials)


def require_auth(
    auth: AuthContext | None = Depends(get_optional_auth),
) -> AuthContext:
    """Require a valid patient or staff bearer token."""
    if auth is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Verify as a patient or sign in as hospital staff.",
        )
    return auth


def require_staff(
    auth: AuthContext = Depends(require_auth),
) -> AuthContext:
    """Require an authenticated hospital staff token."""
    if auth.role != "staff":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff authorization is required for this resource.",
        )
    return auth


def require_staff_or_doctor(
    auth: AuthContext = Depends(require_auth),
) -> AuthContext:
    """Require an authenticated hospital staff or doctor token."""
    if auth.role not in ("staff", "doctor"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Doctor or hospital staff authorization is required.",
        )
    return auth
