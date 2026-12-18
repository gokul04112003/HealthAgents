"""Phase 6 & 7 FastAPI REST, Auth, SSE Streaming, and Concurrent Booking tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.agents import ResilientHospitalLLM, build_hospital_graph
from backend.app.api import chat as chat_router
from backend.app.config import get_settings
from backend.app.database import Appointment, apply_additive_migrations, build_engine
from backend.app.database.connection import get_db
from backend.app.main import create_app
from backend.app.tools import appointment_tools, patient_tools, schedule_tools
from backend.app.tools.common import get_hospital_tz

TEST_NOW = datetime(2026, 12, 16, 9, 30)


@pytest.fixture()
def api_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Set up FastAPI TestClient wired to an isolated copy of seed_hospital.db."""
    live_db = get_settings().resolved_db_path
    before_hash = hashlib.sha256(live_db.read_bytes()).hexdigest()
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "api_test_hospital.db"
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

    def _fixed_now(now_override=None):
        tz = get_hospital_tz()
        if now_override is not None:
            return now_override.replace(tzinfo=tz) if now_override.tzinfo is None else now_override.astimezone(tz)
        return TEST_NOW.replace(tzinfo=tz)

    monkeypatch.setattr(appointment_tools, "hospital_now", _fixed_now)
    monkeypatch.setattr(schedule_tools, "hospital_now", _fixed_now)
    monkeypatch.setattr(patient_tools, "hospital_now", _fixed_now)

    app.dependency_overrides[get_db] = _override_get_db
    test_graph = build_hospital_graph(
        session_factory=SessionMaker,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
        with_checkpointer=True,
    )
    monkeypatch.setattr(chat_router, "get_compiled_graph", lambda: test_graph)

    client = TestClient(app)
    try:
        yield client, SessionMaker, before_hash
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_health_and_public_directory_endpoints(api_env) -> None:
    client, _, _ = api_env

    health = client.get("/api/health")
    assert health.status_code == 200
    h_data = health.json()
    assert h_data["status"] == "healthy"
    assert h_data["database_connected"] is True
    assert "gemini_api_key" not in str(h_data).lower()

    docs = client.get("/api/doctors", params={"specialization": "Cardiologist"})
    assert docs.status_code == 200
    assert docs.json()["count"] == 2

    depts = client.get("/api/departments")
    assert depts.status_code == 200
    assert depts.json()["count"] == 5

    avail = client.get("/api/availability/doctors", params={"schedule_date": "2026-12-17"})
    assert avail.status_code == 200
    assert avail.json()["count"] == 6

    analytics = client.get("/api/analytics")
    assert analytics.status_code == 200
    assert analytics.json()["data"]["summary"]["total_patients"] >= 6
    assert analytics.json()["data"]["summary"]["total_doctors"] == 6


def test_patient_and_staff_authorization_boundaries(api_env) -> None:
    client, _, _ = api_env

    # Unauthenticated access to private patient/appointment endpoints must fail (401)
    assert client.get("/api/patients").status_code == 401
    assert client.get("/api/patients/P101").status_code == 401
    assert client.get("/api/appointments").status_code == 401

    # Verify patient P101
    auth_res = client.post(
        "/api/auth/patient/verify",
        json={"patient_id": "P101", "phone": "9876500101"},
    )
    assert auth_res.status_code == 200
    p101_token = auth_res.json()["access_token"]
    p101_headers = {"Authorization": f"Bearer {p101_token}"}

    # P101 can view own profile & appointments, NOT P102 or staff patient list
    assert client.get("/api/patients/P101", headers=p101_headers).status_code == 200
    assert client.get("/api/patients/P101/appointments", headers=p101_headers).status_code == 200
    assert client.get("/api/patients/P102", headers=p101_headers).status_code == 403
    assert client.get("/api/patients", headers=p101_headers).status_code == 403

    # Staff login succeeds with configured PIN and accesses patient directory + all appointments
    staff_res = client.post(
        "/api/auth/staff",
        json={"access_pin": get_settings().staff_access_pin},
    )
    assert staff_res.status_code == 200
    staff_headers = {"Authorization": f"Bearer {staff_res.json()['access_token']}"}
    assert client.get("/api/patients", headers=staff_headers).json()["count"] >= 6
    assert client.get("/api/appointments", headers=staff_headers).json()["count"] >= 5


def test_booking_reschedule_cancel_api_workflow(api_env) -> None:
    client, _, _ = api_env

    # Authenticate P106
    p106_token = client.post(
        "/api/auth/patient/verify",
        json={"patient_id": "P106", "phone": "9876500106"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {p106_token}"}

    # 1. Preview booking -> requires confirmation
    preview = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"patient_id": "P106", "schedule_id": "D101_2026-12-17_1000", "confirmed": False},
    )
    assert preview.status_code == 200
    assert preview.json()["requires_confirmation"] is True

    # 2. Confirm booking -> new appointment created
    booked = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"patient_id": "P106", "schedule_id": "D101_2026-12-17_1000", "confirmed": True},
    )
    assert booked.status_code == 200
    new_aid = booked.json()["data"]["appointment_id"]
    assert new_aid.startswith("A")

    # 3. Booking occupied slot returns 409 Conflict
    conflict = client.post(
        "/api/appointments/book",
        headers=headers,
        json={"patient_id": "P106", "schedule_id": "D101_2026-12-17_1000", "confirmed": True},
    )
    assert conflict.status_code == 409

    # 4. Reschedule -> D101_2026-12-17_1100
    resched = client.post(
        f"/api/appointments/{new_aid}/reschedule",
        headers=headers,
        json={"new_schedule_id": "D101_2026-12-17_1100", "confirmed": True},
    )
    assert resched.status_code == 200
    assert resched.json()["data"]["schedule_id"] == "D101_2026-12-17_1100"

    # 5. Cancel -> preserved as Cancelled
    cancelled = client.post(
        f"/api/appointments/{new_aid}/cancel",
        headers=headers,
        json={"reason": "No longer needed", "confirmed": True},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["appointment_status"] == "Cancelled"

    # 6. Recent activity feed reflects mutations
    act = client.get("/api/analytics/activity").json()
    assert act["count"] >= 3


def test_concurrent_booking_allows_only_one_winner(api_env) -> None:
    """Simultaneous booking attempts on the same slot must yield exactly 1 success and 5 conflicts."""
    _, SessionMaker, test_db = api_env
    from backend.app.tools.appointment_tools import book_appointment

    patient_ids = ["P101", "P102", "P103", "P104", "P105", "P106"]
    target_slot = "D102_2026-12-17_1000"

    def _attempt(pid: str):
        with SessionMaker() as s:
            return book_appointment(
                s,
                patient_id=pid,
                schedule_id=target_slot,
                confirmed=True,
                requester_patient_id=pid,
                now_override=TEST_NOW,
            )

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_attempt, patient_ids))

    successes = [r for r in results if r["ok"]]
    failures = [r for r in results if not r["ok"]]
    assert len(successes) == 1
    assert len(failures) == 5

    with SessionMaker() as s:
        booked_rows = s.execute(
            select(Appointment).where(
                Appointment.schedule_id == target_slot,
                Appointment.appointment_status == "Booked",
            )
        ).scalars().all()
        assert len(booked_rows) == 1


def test_chat_and_sse_streaming_and_history(api_env) -> None:
    client, _, before_hash = api_env

    chat_res = client.post(
        "/api/chat",
        json={"message": "Find all cardiologists.", "session_id": "api-chat-1"},
    )
    assert chat_res.status_code == 200
    c_data = chat_res.json()
    assert c_data["route"] == "doctor"
    assert len(c_data["structured_data"]["doctors"]) == 2

    # SSE stream endpoint
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "What are the hospital visiting hours?", "session_id": "api-chat-1"},
    ) as stream_res:
        assert stream_res.status_code == 200
        body = "".join(stream_res.iter_text())
        assert "event: agent_step" in body
        assert "event: tool_call" in body
        assert "event: token" in body
        assert "event: done" in body

    hist = client.get("/api/chat/history/api-chat-1")
    assert hist.status_code == 200
    assert len(hist.json()["messages"]) == 4  # 2 user + 2 assistant turns

    # Verify original hospital.db remained completely untouched
    orig_hash = hashlib.sha256(get_settings().resolved_db_path.read_bytes()).hexdigest()
    assert orig_hash == before_hash


def test_new_patient_registration_and_duplicate_guard(api_env) -> None:
    client, _, _ = api_env

    reg = client.post(
        "/api/auth/patient/register",
        json={
            "patient_name": "Test New Patient",
            "age": 28,
            "gender": "Male",
            "phone": "9998887776",
            "email": "testnewpatient@example.com",
        },
    )
    assert reg.status_code == 200
    reg_data = reg.json()
    assert reg_data["role"] == "patient"
    new_pid = reg_data["patient_id"]
    assert new_pid.startswith("P")
    assert reg_data["patient_name"] == "Test New Patient"

    # Duplicate phone/email returns 409 Conflict
    dup = client.post(
        "/api/auth/patient/register",
        json={
            "patient_name": "Test Duplicate",
            "phone": "9998887776",
        },
    )
    assert dup.status_code == 409

    # Newly registered patient can view their own profile immediately
    prof = client.get(
        f"/api/patients/{new_pid}",
        headers={"Authorization": f"Bearer {reg_data['access_token']}"},
    )
    assert prof.status_code == 200
    assert prof.json()["data"]["patient_name"] == "Test New Patient"
