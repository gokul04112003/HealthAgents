"""Phase 7 comprehensive verification covering all 18 required test scenarios."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.agents import ResilientHospitalLLM, build_hospital_graph
from backend.app.api import chat as chat_router
from backend.app.config import get_settings
from backend.app.database import Appointment, AuditLog, apply_additive_migrations, build_engine
from backend.app.database.connection import get_db
from backend.app.main import create_app
from backend.app.tools import appointment_tools, patient_tools, schedule_tools
from backend.app.tools.common import get_hospital_tz

TEST_NOW = datetime(2026, 12, 16, 9, 30)


@pytest.fixture()
def full_stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    live_db = get_settings().resolved_db_path
    before_hash = hashlib.sha256(live_db.read_bytes()).hexdigest()
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "phase7_hospital.db"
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
    graph = build_hospital_graph(
        session_factory=SessionMaker,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
        with_checkpointer=True,
    )
    monkeypatch.setattr(chat_router, "get_compiled_graph", lambda: graph)

    client = TestClient(app)
    try:
        yield client, SessionMaker, before_hash
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _verify_patient_headers(client: TestClient, patient_id: str, phone: str) -> dict[str, str]:
    tok = client.post(
        "/api/auth/patient/verify",
        json={"patient_id": patient_id, "phone": phone},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def _staff_headers(client: TestClient) -> dict[str, str]:
    tok = client.post(
        "/api/auth/staff",
        json={"access_pin": get_settings().staff_access_pin},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_phase7_all_18_scenarios(full_stack) -> None:
    client, SessionMaker, before_hash = full_stack
    p106_headers = _verify_patient_headers(client, "P106", "9876500106")
    p101_headers = _verify_patient_headers(client, "P101", "9876500101")
    staff_headers = _staff_headers(client)

    # 1. Find all cardiologists
    r1 = client.post("/api/chat", json={"message": "Find all cardiologists."}).json()
    assert "Dr. Rajesh" in r1["response"] and "Dr. Divya" in r1["response"]

    # 2. Show all available doctors
    r2 = client.post("/api/chat", json={"message": "Show all available doctors."}).json()
    assert r2["route"] == "availability" and "Dr. Rajesh" in r2["response"]

    # 3. Find a neurologist
    r3 = client.post("/api/chat", json={"message": "Find a neurologist."}).json()
    assert "Dr. Priya" in r3["response"]

    # 4. List doctors in Orthopedics
    r4 = client.post("/api/chat", json={"message": "List doctors in Orthopedics."}).json()
    assert "Dr. Kumar" in r4["response"]

    # 5. List doctors available tomorrow
    r5 = client.post("/api/chat", json={"message": "List doctors available tomorrow."}).json()
    assert "2026-12-17" in r5["response"]

    # 6. Check availability for a specific doctor
    r6 = client.post("/api/chat", json={"message": "Show Dr. Rajesh schedule for 2026-12-16."}).json()
    assert "D101_2026-12-16" in r6["response"]

    # 7. Book an appointment (chat -> confirmation -> DB)
    r7a = client.post(
        "/api/chat",
        headers=p106_headers,
        json={"message": "Book D101_2026-12-17_1000 for cardiac checkup", "session_id": "p7-book"},
    ).json()
    assert r7a["requires_confirmation"] is True
    r7b = client.post(
        "/api/chat",
        headers=p106_headers,
        json={"message": "yes", "session_id": "p7-book"},
    ).json()
    assert "booked successfully" in r7b["response"].lower()
    booked_list = client.get("/api/patients/P106/appointments", headers=p106_headers).json()["data"]
    new_aid = next(a["appointment_id"] for a in booked_list if a["schedule_id"] == "D101_2026-12-17_1000")

    # 8. Try booking an already occupied slot
    r8 = client.post(
        "/api/appointments/book",
        headers=p101_headers,
        json={"patient_id": "P101", "schedule_id": "D101_2026-12-17_1000", "confirmed": True},
    )
    assert r8.status_code == 409

    # 9. Reschedule the newly booked appointment -> D101_2026-12-17_1100
    r9a = client.post(
        "/api/chat",
        headers=p106_headers,
        json={"message": f"Reschedule {new_aid} to D101_2026-12-17_1100", "session_id": "p7-resched"},
    ).json()
    assert r9a["requires_confirmation"] is True
    r9b = client.post(
        "/api/chat",
        headers=p106_headers,
        json={"message": "yes", "session_id": "p7-resched"},
    ).json()
    assert "2026-12-17 11:00" in r9b["response"]

    # 10. Cancel appointment A101 (authorized as P101)
    r10a = client.post(
        "/api/chat",
        headers=p101_headers,
        json={"message": "Cancel appointment A101.", "session_id": "p7-cancel"},
    ).json()
    assert r10a["requires_confirmation"] is True
    r10b = client.post(
        "/api/chat",
        headers=p101_headers,
        json={"message": "yes", "session_id": "p7-cancel"},
    ).json()
    assert "cancelled" in r10b["response"].lower()

    # 11. Show all booked appointments (staff-authorized)
    r11 = client.post(
        "/api/chat",
        headers=staff_headers,
        json={"message": "Show all booked appointments."},
    ).json()
    assert new_aid in r11["response"] and "A101" not in r11["response"]

    # 12. Retrieve patient appointment history (includes cancelled A101 preserved!)
    r12 = client.post(
        "/api/chat",
        headers=p101_headers,
        json={"message": "Show my appointments."},
    ).json()
    assert "A101" in r12["response"] and "Cancelled" in r12["response"]

    # 13. Ask general hospital questions
    r13 = client.post("/api/chat", json={"message": "What documents are required?"}).json()
    assert r13["route"] == "hospital_info" and "Photo ID" in r13["response"]

    # 14. Ask questions using different natural language variations
    r14 = client.post("/api/chat", json={"message": "Which doctors treat heart-related problems?"}).json()
    assert "Dr. Rajesh" in r14["response"]

    # 15. Ask multiple related questions in one conversation
    c1 = client.post(
        "/api/chat",
        json={"message": "Show details for Dr. Kumar", "session_id": "p7-multi"},
    ).json()
    assert "D103" in c1["response"]
    c2 = client.post(
        "/api/chat",
        json={"message": "Is that doctor available tomorrow?", "session_id": "p7-multi"},
    ).json()
    assert "Dr. Kumar" in c2["response"] and "2026-12-17" in c2["response"]

    # 16. Test missing and invalid inputs
    assert client.get("/api/doctors/D999").status_code == 404
    assert client.get("/api/availability/doctors", params={"schedule_date": "bad-date"}).status_code == 400
    r16 = client.post("/api/chat", json={"message": "Help"}).json()
    assert r16["route"] == "clarify"

    # 17. Test unauthorized patient access
    assert client.get("/api/patients/P102", headers=p101_headers).status_code == 403
    assert client.post(
        "/api/appointments/A102/cancel",
        headers=p101_headers,
        json={"confirmed": True},
    ).status_code == 403

    # 18. Test concurrent appointment booking
    from backend.app.tools.appointment_tools import book_appointment

    def _book_race(pid: str):
        with SessionMaker() as s:
            return book_appointment(
                s,
                patient_id=pid,
                schedule_id="D103_2026-12-17_0900",
                confirmed=True,
                requester_patient_id=pid,
                now_override=TEST_NOW,
            )

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(_book_race, ["P101", "P102", "P103", "P104", "P105"]))
    assert sum(1 for o in outcomes if o["ok"]) == 1
    assert sum(1 for o in outcomes if not o["ok"]) == 4

    # Verify audit logs recorded all mutations cleanly
    with SessionMaker() as s:
        logs = s.execute(select(AuditLog)).scalars().all()
        assert len(logs) >= 4
        # Original DB integrity check
        booked_slot = s.execute(
            select(Appointment).where(
                Appointment.schedule_id == "D103_2026-12-17_0900",
                Appointment.appointment_status == "Booked",
            )
        ).scalars().all()
        assert len(booked_slot) == 1

    orig_hash = hashlib.sha256(get_settings().resolved_db_path.read_bytes()).hexdigest()
    assert orig_hash == before_hash


def test_phase7_llm_fallback_behavior() -> None:
    class _BrokenGemini:
        def invoke(self, _msgs):
            raise TimeoutError("Gemini upstream timeout")

    class _WorkingOpenRouter:
        def invoke(self, _msgs):
            return AIMessage(content="OpenRouter fallback active")

    llm = ResilientHospitalLLM(primary_llm=_BrokenGemini(), fallback_llm=_WorkingOpenRouter())
    res = llm.invoke_with_fallback([])
    assert res is not None and res.provider == "openrouter" and res.fallback_used is True
