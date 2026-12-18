"""Tests for Doctor Sign-In, Doctor Self-Service Scheduling, and Natural Date Creation."""

from datetime import datetime
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.agents import ResilientHospitalLLM, build_hospital_graph
from backend.app.api import chat as chat_router
from backend.app.config import get_settings
from backend.app.database import DoctorSchedule, apply_additive_migrations, build_engine
from backend.app.database.connection import get_db
from backend.app.main import create_app
from backend.app.tools import appointment_tools

TEST_NOW = datetime(2026, 12, 16, 9, 30)


@pytest.fixture()
def doctor_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "doctor_test_hospital.db"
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
    test_graph = build_hospital_graph(
        session_factory=SessionMaker,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
        with_checkpointer=True,
    )
    monkeypatch.setattr(chat_router, "get_compiled_graph", lambda: test_graph)
    monkeypatch.setattr(appointment_tools, "hospital_now", lambda now_override=None: TEST_NOW)

    client = TestClient(app)
    try:
        yield client, SessionMaker
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_doctor_login_and_authorization_boundaries(doctor_env) -> None:
    client, _ = doctor_env

    # Invalid phone fails with 401
    bad = client.post("/api/auth/doctor", json={"doctor_id": "D102", "phone": "0000000000"})
    assert bad.status_code == 401

    # Valid doctor login succeeds
    ok = client.post("/api/auth/doctor", json={"doctor_id": "D102", "phone": "9000000102"})
    assert ok.status_code == 200
    tok = ok.json()
    assert tok["role"] == "doctor"
    assert tok["doctor_id"] == "D102"
    assert tok["doctor_name"] == "Dr. Priya"
    headers = {"Authorization": f"Bearer {tok['access_token']}"}

    # Doctor D102 can inspect /api/auth/me
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["doctor_id"] == "D102"

    # Doctor D102 can create own schedule slot
    own = client.post(
        "/api/admin/schedules",
        headers=headers,
        json={
            "doctor_id": "D102",
            "schedule_date": "2026-12-21",
            "start_time": "14:00",
            "end_time": "14:30",
        },
    )
    assert own.status_code == 200
    assert own.json()["data"]["doctor_id"] == "D102"

    # Doctor D102 is forbidden from altering D101's schedule or deleting departments
    other_doc = client.post(
        "/api/admin/schedules",
        headers=headers,
        json={
            "doctor_id": "D101",
            "schedule_date": "2026-12-21",
            "start_time": "14:00",
            "end_time": "14:30",
        },
    )
    assert other_doc.status_code == 403

    dept_denied = client.post(
        "/api/admin/departments",
        headers=headers,
        json={"department_name": "Oncology"},
    )
    assert dept_denied.status_code == 403

    # Doctor D102 sees only D102's appointments on /api/appointments
    appts = client.get("/api/appointments", headers=headers)
    assert appts.status_code == 200
    assert all(a["doctor_id"] == "D102" for a in appts.json()["data"])


def test_doctor_chat_creates_appointments_schedule_for_tomorrow_and_named_date(doctor_env) -> None:
    client, SessionMaker = doctor_env

    ok = client.post("/api/auth/doctor", json={"doctor_id": "D102", "phone": "9000000102"})
    assert ok.status_code == 200
    headers = {"Authorization": f"Bearer {ok.json()['access_token']}"}

    # 1. Doctor asks to schedule appointments on December 25
    r1 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "Schedule my appointments on December 25.", "session_id": "doc-sched-1"},
    ).json()
    assert r1["route"] == "appointment"
    assert r1["requires_confirmation"] is True
    assert "2026-12-25" in r1["response"]

    r2 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "yes", "session_id": "doc-sched-1"},
    ).json()
    assert "created" in r2["response"].lower()
    assert "2026-12-25" in r2["response"]

    with SessionMaker() as db:
        rows = db.execute(
            select(DoctorSchedule).where(
                DoctorSchedule.doctor_id == "D102",
                DoctorSchedule.schedule_date == "2026-12-25",
            )
        ).scalars().all()
        assert len(rows) == 4
        assert all(r.availability_status == "Available" for r in rows)

    # 2. Doctor asks to create a specific slot tomorrow (2026-12-17 relative to TEST_NOW)
    r3 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "Schedule my appointments tomorrow at 3:00 PM.", "session_id": "doc-sched-2"},
    ).json()
    assert r3["requires_confirmation"] is True
    assert "2026-12-17" in r3["response"]
    assert "15:00" in r3["response"]

    r4 = client.post(
        "/api/chat",
        headers=headers,
        json={"message": "yes", "session_id": "doc-sched-2"},
    ).json()
    assert "15:00-15:30" in r4["response"]

    with SessionMaker() as db:
        slot = db.get(DoctorSchedule, "D102_2026-12-17_1500")
        assert slot is not None
        assert slot.availability_status == "Available"
