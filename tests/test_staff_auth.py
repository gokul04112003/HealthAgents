"""Tests for hospital staff registration and dual-mode staff sign-in."""

from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from backend.app.config import get_settings
from backend.app.database import apply_additive_migrations, build_engine
from backend.app.database.connection import get_db
from backend.app.main import create_app


@pytest.fixture()
def staff_auth_client(tmp_path: Path):
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "staff_auth_hospital.db"
    shutil.copy2(src_db, test_db)

    engine = build_engine(test_db, read_only=False)
    apply_additive_migrations(engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    app = create_app()

    def _override_get_db():
        s = SessionMaker()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)
    try:
        yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_staff_register_and_signin_by_email_and_id(staff_auth_client: TestClient) -> None:
    """Registered staff can sign in with email or staff_id and access staff endpoints."""
    pin = get_settings().staff_access_pin

    # Reject registration with wrong authorization PIN
    bad_pin = staff_auth_client.post(
        "/api/auth/staff/register",
        json={
            "staff_name": "Unauthorized User",
            "email": "unauth@medflow.ai",
            "password": "password123",
            "invite_pin": "wrong-pin",
        },
    )
    assert bad_pin.status_code == 401

    # Register valid staff member
    reg = staff_auth_client.post(
        "/api/auth/staff/register",
        json={
            "staff_name": "Priya Menon",
            "email": "priya.staff@medflow.ai",
            "phone": "9876543210",
            "department": "Administration",
            "password": "securepass123",
            "invite_pin": pin,
        },
    )
    assert reg.status_code == 200
    reg_data = reg.json()
    assert reg_data["role"] == "staff"
    assert reg_data["staff_id"] == "STF101"
    assert reg_data["staff_name"] == "Priya Menon"

    # Duplicate email returns 409
    dup = staff_auth_client.post(
        "/api/auth/staff/register",
        json={
            "staff_name": "Priya Duplicate",
            "email": "PRIYA.STAFF@medflow.ai",
            "password": "securepass123",
            "invite_pin": pin,
        },
    )
    assert dup.status_code == 409

    # Sign in with work email + password
    login_email = staff_auth_client.post(
        "/api/auth/staff",
        json={"identifier": "priya.staff@medflow.ai", "password": "securepass123"},
    )
    assert login_email.status_code == 200
    assert login_email.json()["staff_id"] == "STF101"

    # Sign in with staff_id + password
    login_id = staff_auth_client.post(
        "/api/auth/staff",
        json={"identifier": "STF101", "password": "securepass123"},
    )
    assert login_id.status_code == 200
    token = login_id.json()["access_token"]

    # Wrong password rejected
    bad_pw = staff_auth_client.post(
        "/api/auth/staff",
        json={"identifier": "STF101", "password": "wrongpassword"},
    )
    assert bad_pw.status_code == 401

    # Verify /api/auth/me & staff endpoint access
    headers = {"Authorization": f"Bearer {token}"}
    me = staff_auth_client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["staff_id"] == "STF101"
    assert me.json()["staff_name"] == "Priya Menon"

    patients = staff_auth_client.get("/api/patients", headers=headers)
    assert patients.status_code == 200
    assert patients.json()["count"] >= 6


def test_staff_legacy_pin_signin_still_works(staff_auth_client: TestClient) -> None:
    """Quick PIN login remains supported for backward compatibility."""
    pin = get_settings().staff_access_pin
    res = staff_auth_client.post("/api/auth/staff", json={"access_pin": pin})
    assert res.status_code == 200
    assert res.json()["role"] == "staff"


def test_staff_forgot_password_reset_flow(staff_auth_client: TestClient) -> None:
    """Registered staff can reset a forgotten password using STAFF_ACCESS_PIN."""
    pin = get_settings().staff_access_pin

    reg = staff_auth_client.post(
        "/api/auth/staff/register",
        json={
            "staff_name": "Gokul Raj",
            "email": "gokul.staff@medflow.ai",
            "password": "oldpassword123",
            "invite_pin": pin,
        },
    )
    assert reg.status_code == 200

    # Wrong authorization PIN rejected
    bad_pin = staff_auth_client.post(
        "/api/auth/staff/reset-password",
        json={
            "identifier": "gokul.staff@medflow.ai",
            "invite_pin": "wrong-pin",
            "new_password": "newpassword456",
        },
    )
    assert bad_pin.status_code == 401

    # Unknown staff identifier returns 404
    missing = staff_auth_client.post(
        "/api/auth/staff/reset-password",
        json={
            "identifier": "nobody@medflow.ai",
            "invite_pin": pin,
            "new_password": "newpassword456",
        },
    )
    assert missing.status_code == 404

    # Valid reset succeeds and issues fresh token
    reset = staff_auth_client.post(
        "/api/auth/staff/reset-password",
        json={
            "identifier": "gokul.staff@medflow.ai",
            "invite_pin": pin,
            "new_password": "newpassword456",
        },
    )
    assert reset.status_code == 200
    assert reset.json()["role"] == "staff"
    assert reset.json()["staff_name"] == "Gokul Raj"

    # Old password no longer works, new password works
    old_login = staff_auth_client.post(
        "/api/auth/staff",
        json={"identifier": "gokul.staff@medflow.ai", "password": "oldpassword123"},
    )
    assert old_login.status_code == 401

    new_login = staff_auth_client.post(
        "/api/auth/staff",
        json={"identifier": "gokul.staff@medflow.ai", "password": "newpassword456"},
    )
    assert new_login.status_code == 200
