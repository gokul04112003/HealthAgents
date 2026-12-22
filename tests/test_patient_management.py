"""Comprehensive tests for Staff Patient Management, Block/Unblock Booking, Deletion, and DB Viewer sync."""

from datetime import datetime
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.config import get_settings
from backend.app.database import Appointment, DoctorSchedule, Patient
from backend.app.database.connection import build_engine, get_db
from backend.app.database.migrations import apply_additive_migrations
from backend.app.main import create_app
from backend.app.tools import appointment_tools, patient_tools, schedule_tools
from backend.app.tools.common import get_hospital_tz

TEST_NOW = datetime(2026, 12, 16, 9, 30)


@pytest.fixture()
def pm_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated copy of seed_hospital.db with TestClient."""
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "pm_test_hospital.db"
    shutil.copy2(src_db, test_db)

    engine = build_engine(test_db, read_only=False)
    apply_additive_migrations(engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def _fixed_now(now_override=None):
        tz = get_hospital_tz()
        if now_override is not None:
            return now_override.replace(tzinfo=tz) if now_override.tzinfo is None else now_override.astimezone(tz)
        return TEST_NOW.replace(tzinfo=tz)

    monkeypatch.setattr(appointment_tools, "hospital_now", _fixed_now)
    monkeypatch.setattr(schedule_tools, "hospital_now", _fixed_now)
    monkeypatch.setattr(patient_tools, "hospital_now", _fixed_now)

    app = create_app()

    def _override_get_db():
        s = SessionMaker()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    yield {"client": client, "SessionMaker": SessionMaker, "engine": engine}
    engine.dispose()


def _staff_headers(client: TestClient) -> dict[str, str]:
    pin = get_settings().staff_access_pin
    res = client.post("/api/auth/staff", json={"access_pin": pin})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _find_future_slot_id(SessionMaker) -> str:
    with SessionMaker() as session:
        slot = session.execute(
            select(DoctorSchedule).where(
                DoctorSchedule.availability_status == "Available",
                DoctorSchedule.schedule_date >= "2026-12-17",
            )
        ).scalars().first()
        assert slot is not None
        return slot.schedule_id


def test_staff_patient_crud_block_unblock_booking_and_delete_workflow(pm_env):
    """Tests scenarios 1-11: create, edit, block, reject booking, unblock, book, delete, DB viewer sync."""
    client: TestClient = pm_env["client"]
    SessionMaker = pm_env["SessionMaker"]
    staff_hdrs = _staff_headers(client)

    # 1 & 2. Staff creates a new patient
    create_res = client.post(
        "/api/patients",
        headers=staff_hdrs,
        json={
            "patient_name": "Kavya Nair",
            "age": 28,
            "gender": "Female",
            "phone": "9876599999",
            "email": "kavya.nair@example.com",
        },
    )
    assert create_res.status_code == 200
    created = create_res.json()["data"]
    pid = created["patient_id"]
    assert created["status"] == "Active"
    assert created["created_at"] is not None

    # 3. Appears in both patient directory and Live Database Viewer
    list_res = client.get(f"/api/patients?query={pid}", headers=staff_hdrs)
    assert list_res.status_code == 200
    assert any(p["patient_id"] == pid for p in list_res.json()["data"])

    db_res = client.get("/api/admin/database/tables/patients", headers=staff_hdrs)
    assert db_res.status_code == 200
    assert any(r["patient_id"] == pid and r["status"] == "Active" for r in db_res.json()["data"]["rows"])

    # Edit patient info
    edit_res = client.put(
        f"/api/patients/{pid}",
        headers=staff_hdrs,
        json={"patient_name": "Kavya Nair Updated", "age": 29},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["data"]["patient_name"] == "Kavya Nair Updated"

    # 4. Staff blocks the patient with a reason
    block_res = client.post(
        f"/api/patients/{pid}/block",
        headers=staff_hdrs,
        json={"reason": "Repeated no-shows"},
    )
    assert block_res.status_code == 200
    assert block_res.json()["data"]["status"] == "Blocked"
    assert block_res.json()["data"]["block_reason"] == "Repeated no-shows"

    # Database viewer reflects Blocked status
    db_blocked = client.get("/api/admin/database/tables/patients", headers=staff_hdrs).json()["data"]["rows"]
    row_blocked = next(r for r in db_blocked if r["patient_id"] == pid)
    assert row_blocked["status"] == "Blocked"
    assert row_blocked["block_reason"] == "Repeated no-shows"

    # 5 & 6. Blocked patient logs in and attempts to book -> rejected with 403 PATIENT_BLOCKED
    p_auth = client.post("/api/auth/patient/verify", json={"patient_id": pid, "phone": "9876599999"})
    assert p_auth.status_code == 200
    p_hdrs = {"Authorization": f"Bearer {p_auth.json()['access_token']}"}

    slot_id = _find_future_slot_id(SessionMaker)
    bad_book = client.post(
        "/api/appointments/book",
        headers=p_hdrs,
        json={"patient_id": pid, "schedule_id": slot_id, "confirmed": True},
    )
    assert bad_book.status_code == 403
    assert bad_book.json()["detail"]["code"] == "PATIENT_BLOCKED"
    assert "Repeated no-shows" in bad_book.json()["detail"]["message"]

    # 7. Staff unblocks the patient
    unblock_res = client.post(f"/api/patients/{pid}/unblock", headers=staff_hdrs)
    assert unblock_res.status_code == 200
    assert unblock_res.json()["data"]["status"] == "Active"

    # 8. Unblocked patient can book again
    ok_book = client.post(
        "/api/appointments/book",
        headers=p_hdrs,
        json={"patient_id": pid, "schedule_id": slot_id, "confirmed": True},
    )
    assert ok_book.status_code == 200
    appt_id = ok_book.json()["data"]["appointment_id"]

    # Blocking a patient with existing appointments does NOT cancel existing appointments
    reblock = client.post(
        f"/api/patients/{pid}/block",
        headers=staff_hdrs,
        json={"reason": "Policy review"},
    )
    assert reblock.status_code == 200
    with SessionMaker() as session:
        appt = session.execute(select(Appointment).where(Appointment.appointment_id == appt_id)).scalar_one()
        assert appt.appointment_status == "Booked"

    # 9, 10, 11. Deleting a patient WITH appointments soft-deletes & preserves appointment history
    soft_del = client.delete(f"/api/patients/{pid}", headers=staff_hdrs)
    assert soft_del.status_code == 200
    assert soft_del.json()["data"]["deleted_mode"] == "soft"

    db_after_soft = client.get("/api/admin/database/tables/patients", headers=staff_hdrs).json()["data"]["rows"]
    row_soft = next(r for r in db_after_soft if r["patient_id"] == pid)
    assert row_soft["status"] == "Deleted"

    # Deleted patient cannot verify or book
    del_verify = client.post("/api/auth/patient/verify", json={"patient_id": pid, "phone": "9876599999"})
    assert del_verify.status_code == 401

    # Hard delete: create a fresh patient with NO appointments and delete -> permanently removed from DB
    fresh = client.post(
        "/api/patients",
        headers=staff_hdrs,
        json={"patient_name": "Temp Patient", "phone": "9876588888"},
    ).json()["data"]
    fresh_id = fresh["patient_id"]
    hard_del = client.delete(f"/api/patients/{fresh_id}", headers=staff_hdrs)
    assert hard_del.status_code == 200
    assert hard_del.json()["data"]["deleted_mode"] == "hard"

    db_after_hard = client.get("/api/admin/database/tables/patients", headers=staff_hdrs).json()["data"]["rows"]
    assert all(r["patient_id"] != fresh_id for r in db_after_hard)


def test_patient_management_authorization_and_error_cases(pm_env):
    """Unauthorized access and invalid patient IDs return proper 401/403/404 responses."""
    client: TestClient = pm_env["client"]
    staff_hdrs = _staff_headers(client)

    # Unauthenticated requests rejected
    assert client.post("/api/patients", json={"patient_name": "X", "phone": "9999999999"}).status_code == 401
    assert client.post("/api/patients/P101/block", json={"reason": "Test"}).status_code == 401
    assert client.delete("/api/patients/P101").status_code == 401

    # Patient token cannot block/edit/delete
    p_auth = client.post("/api/auth/patient/verify", json={"patient_id": "P101", "phone": "9876500101"})
    assert p_auth.status_code == 200
    p_hdrs = {"Authorization": f"Bearer {p_auth.json()['access_token']}"}
    assert client.post("/api/patients/P101/block", headers=p_hdrs, json={"reason": "Self"}).status_code == 403
    assert client.delete("/api/patients/P101", headers=p_hdrs).status_code == 403

    # Invalid / non-existent patient IDs return 404
    assert client.post("/api/patients/P9999/block", headers=staff_hdrs, json={"reason": "Missing"}).status_code == 404
    assert client.post("/api/patients/P9999/unblock", headers=staff_hdrs).status_code == 404
    assert client.delete("/api/patients/P9999", headers=staff_hdrs).status_code == 404
