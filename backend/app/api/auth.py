"""Authentication endpoints for Patient, Doctor, and Staff access."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.schemas.api import (
    AuthTokenResponse,
    DoctorLoginRequest,
    PatientRegisterRequest,
    PatientVerifyRequest,
    StaffLoginRequest,
    StaffRegisterRequest,
    StaffResetPasswordRequest,
)
from backend.app.services.auth import (
    AuthContext,
    issue_doctor_token,
    issue_patient_token,
    issue_staff_token,
    register_and_issue_patient_token,
    register_and_issue_staff_token,
    require_auth,
    reset_staff_password_and_issue_token,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_auth_response(token: str, ctx: AuthContext) -> AuthTokenResponse:
    return AuthTokenResponse(
        access_token=token,
        role=ctx.role,
        patient_id=ctx.patient_id,
        patient_name=ctx.patient_name,
        doctor_id=ctx.doctor_id,
        doctor_name=ctx.doctor_name,
        staff_id=ctx.staff_id,
        staff_name=ctx.staff_name,
        expires_at=ctx.expires_at,
    )


@router.post("/patient/verify", response_model=AuthTokenResponse)
def verify_patient_session(
    payload: PatientVerifyRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify patient identity using patient_id + phone/email and issue a scoped bearer token."""
    token, ctx = issue_patient_token(
        session,
        patient_id=payload.patient_id,
        phone=payload.phone,
        email=payload.email,
    )
    return _to_auth_response(token, ctx)


@router.post("/patient/register", response_model=AuthTokenResponse)
def register_patient_session(
    payload: PatientRegisterRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Register a new patient record in SQLite and return a scoped bearer token."""
    token, ctx = register_and_issue_patient_token(
        session,
        patient_name=payload.patient_name,
        age=payload.age,
        gender=payload.gender,
        phone=payload.phone,
        email=payload.email,
    )
    return _to_auth_response(token, ctx)


@router.post("/doctor", response_model=AuthTokenResponse)
def doctor_login(
    payload: DoctorLoginRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify doctor identity using doctor_id + registered phone and issue a doctor bearer token."""
    token, ctx = issue_doctor_token(
        session,
        doctor_id=payload.doctor_id,
        phone=payload.phone,
    )
    return _to_auth_response(token, ctx)


@router.post("/staff/register", response_model=AuthTokenResponse)
def register_staff_session(
    payload: StaffRegisterRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Register a new hospital staff member in SQLite and issue a staff bearer token."""
    token, ctx = register_and_issue_staff_token(
        session,
        staff_name=payload.staff_name,
        email=payload.email,
        phone=payload.phone,
        department=payload.department,
        password=payload.password,
        invite_pin=payload.invite_pin,
    )
    return _to_auth_response(token, ctx)


@router.post("/staff", response_model=AuthTokenResponse)
def staff_login(
    payload: StaffLoginRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Authenticate hospital staff using registered staff credentials or the configured staff access PIN."""
    token, ctx = issue_staff_token(
        payload.access_pin,
        session=session,
        identifier=payload.identifier,
        password=payload.password,
    )
    return _to_auth_response(token, ctx)


@router.post("/staff/reset-password", response_model=AuthTokenResponse)
def reset_staff_password(
    payload: StaffResetPasswordRequest,
    session: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Reset a staff member's password using the hospital authorization PIN and issue a new token."""
    token, ctx = reset_staff_password_and_issue_token(
        session,
        identifier=payload.identifier,
        invite_pin=payload.invite_pin,
        new_password=payload.new_password,
    )
    return _to_auth_response(token, ctx)


@router.get("/me")
def get_current_session(auth: AuthContext = Depends(require_auth)) -> dict:
    """Return active authenticated role and scoped identity."""
    return {
        "role": auth.role,
        "patient_id": auth.patient_id,
        "patient_name": auth.patient_name,
        "doctor_id": auth.doctor_id,
        "doctor_name": auth.doctor_name,
        "staff_id": auth.staff_id,
        "staff_name": auth.staff_name,
        "expires_at": auth.expires_at,
    }
