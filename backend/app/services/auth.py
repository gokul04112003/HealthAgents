"""HMAC-signed bearer authentication & authorization for patient and staff roles."""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import time
from typing import Literal

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database.connection import get_db
from backend.app.tools.doctor_tools import verify_doctor
from backend.app.tools.patient_tools import register_patient, verify_patient

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    """Verified caller identity extracted from a signed bearer token."""

    role: Literal["patient", "doctor", "staff"]
    patient_id: str | None = None
    patient_name: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None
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


def issue_staff_token(access_pin: str) -> tuple[str, AuthContext]:
    """Verify configured staff access PIN and issue a staff session token."""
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
    )
    return token, AuthContext(
        role="staff",
        patient_id=None,
        patient_name="Hospital Staff",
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
