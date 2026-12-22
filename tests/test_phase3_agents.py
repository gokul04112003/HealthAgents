"""Unit & integration tests for Phase 3 LangGraph multi-agent system & LLM fallback."""

from datetime import datetime
from pathlib import Path
import shutil

from langchain_core.messages import AIMessage
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.agents import ResilientHospitalLLM, build_hospital_graph
from backend.app.config import get_settings
from backend.app.database import Appointment, apply_additive_migrations, build_engine

TEST_NOW = datetime(2026, 12, 16, 9, 30)


class _FailingLLM:
    def invoke(self, _messages):
        raise RuntimeError("Simulated Gemini rate limit / outage")


class _MockOpenRouterLLM:
    def invoke(self, _messages):
        return AIMessage(content="OpenRouter fallback response: Dr. Rajesh and Dr. Divya are cardiologists.")


class _MockGeminiLLM:
    def invoke(self, _messages):
        return AIMessage(content="Gemini primary response: Cardiology has Dr. Rajesh and Dr. Divya.")


@pytest.fixture()
def test_session_factory(tmp_path: Path):
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "agent_test_hospital.db"
    shutil.copy2(src_db, test_db)

    engine = build_engine(test_db, read_only=False)
    apply_additive_migrations(engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    try:
        yield SessionMaker
    finally:
        engine.dispose()


def test_gemini_primary_and_openrouter_fallback() -> None:
    # Primary Gemini succeeds
    llm_ok = ResilientHospitalLLM(primary_llm=_MockGeminiLLM(), fallback_llm=_MockOpenRouterLLM())
    res_ok = llm_ok.invoke_with_fallback([])
    assert res_ok is not None
    assert res_ok.provider == "gemini"
    assert res_ok.fallback_used is False

    # Primary Gemini fails -> OpenRouter fallback succeeds
    llm_fb = ResilientHospitalLLM(primary_llm=_FailingLLM(), fallback_llm=_MockOpenRouterLLM())
    res_fb = llm_fb.invoke_with_fallback([])
    assert res_fb is not None
    assert res_fb.provider == "openrouter"
    assert res_fb.fallback_used is True
    assert "OpenRouter fallback" in res_fb.content


def test_graph_uses_openrouter_fallback_on_primary_failure(test_session_factory) -> None:
    llm_fb = ResilientHospitalLLM(primary_llm=_FailingLLM(), fallback_llm=_MockOpenRouterLLM())
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=llm_fb,
        now_provider=lambda: TEST_NOW,
    )
    out = graph.invoke(
        {"user_query": "Find all cardiologists", "session_id": "fb-1", "role": "patient"},
        config={"configurable": {"thread_id": "fb-1"}},
    )
    assert out["route"] == "doctor"
    assert out["llm_provider"] == "openrouter"
    assert "OpenRouter fallback" in out["final_response"]


def test_multiturn_doctor_context_and_anaphora_resolution(test_session_factory) -> None:
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
    )
    cfg = {"configurable": {"thread_id": "multi-doc-1"}}

    r1 = graph.invoke({"user_query": "Show details for Dr. Rajesh", "session_id": "multi-doc-1", "role": "patient"}, config=cfg)
    assert r1["route"] == "doctor"
    assert r1["active_doctor_id"] == "D101"
    assert "Dr. Rajesh" in r1["final_response"]

    # Follow-up references "that doctor" and "tomorrow"
    r2 = graph.invoke({"user_query": "Is that doctor available tomorrow?", "session_id": "multi-doc-1", "role": "patient"}, config=cfg)
    assert r2["route"] == "availability"
    assert "2026-12-17" in r2["final_response"]
    assert "Dr. Rajesh" in r2["final_response"]


def test_multiturn_patient_verification_and_privacy_isolation(test_session_factory) -> None:
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
    )
    cfg = {"configurable": {"thread_id": "patient-sec-1"}}

    # Unverified request must NOT expose records
    r1 = graph.invoke({"user_query": "Show my appointments", "session_id": "patient-sec-1", "role": "patient"}, config=cfg)
    assert r1["route"] == "patient"
    assert "verify" in r1["final_response"].lower()

    # Verify as P101
    r2 = graph.invoke({"user_query": "Verify my patient ID P101 with phone 9876500101", "session_id": "patient-sec-1", "role": "patient"}, config=cfg)
    assert r2["verified_patient_id"] == "P101"

    # Now "Show my appointments" works without re-asking!
    r3 = graph.invoke({"user_query": "Show my appointments", "session_id": "patient-sec-1", "role": "patient"}, config=cfg)
    assert "A101" in r3["final_response"]

    # Trying to access another patient P102 must be denied
    r4 = graph.invoke({"user_query": "Show patient P102 details", "session_id": "patient-sec-1", "role": "patient"}, config=cfg)
    assert "not authorized" in r4["final_response"].lower() or "verification" in r4["final_response"].lower()


def test_multiturn_booking_and_cancellation_with_confirmation(test_session_factory) -> None:
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
    )
    cfg = {"configurable": {"thread_id": "booking-flow-1"}}

    # Verify P106 first
    r1 = graph.invoke(
        {"user_query": "Verify P106 phone 9876500106", "session_id": "booking-flow-1", "role": "patient"},
        config=cfg,
    )
    assert r1["verified_patient_id"] == "P106"

    # Request booking -> must ask for confirmation first
    r2 = graph.invoke(
        {"user_query": "Book D101_2026-12-17_1000 for chest consultation", "session_id": "booking-flow-1", "role": "patient"},
        config=cfg,
    )
    assert r2["route"] == "appointment"
    assert r2["requires_confirmation"] is True
    assert "confirm" in r2["final_response"].lower()

    # Confirm with "yes" -> executes booking
    r3 = graph.invoke({"user_query": "yes", "session_id": "booking-flow-1", "role": "patient"}, config=cfg)
    assert r3["requires_confirmation"] is False
    new_aid = r3["active_appointment_id"]
    assert new_aid and new_aid in r3["final_response"]

    # Cancel new_aid -> asks confirmation -> "no" aborts!
    r4 = graph.invoke({"user_query": f"Cancel appointment {new_aid}", "session_id": "booking-flow-1", "role": "patient"}, config=cfg)
    assert r4["requires_confirmation"] is True
    r5 = graph.invoke({"user_query": "no", "session_id": "booking-flow-1", "role": "patient"}, config=cfg)
    assert "no changes" in r5["final_response"].lower()

    with test_session_factory() as s:
        appt: Appointment = s.execute(select(Appointment).where(Appointment.appointment_id == new_aid)).scalar_one()
        assert appt.appointment_status == "Booked"


def test_multiturn_natural_time_selection_and_confirmation_booking(test_session_factory) -> None:
    """Reproduces voice/chat flow: 'Book cardiologist' -> 'Dr. Rajesh 11:00 AM' -> 'Yes, confirm...'."""
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
    )
    cfg = {"configurable": {"thread_id": "voice-repro-1"}}

    # Verified patient P106
    r0 = graph.invoke(
        {"user_query": "Verify P106 phone 9876500106", "session_id": "voice-repro-1", "role": "patient"},
        config=cfg,
    )
    assert r0["verified_patient_id"] == "P106"

    # Turn 1: generic book cardiologist
    r1 = graph.invoke(
        {"user_query": "Book an appointment with a cardiologist.", "session_id": "voice-repro-1", "role": "patient"},
        config=cfg,
    )
    assert r1["route"] == "appointment"

    # Turn 2: natural doctor + time selection without raw schedule_id
    r2 = graph.invoke(
        {"user_query": "Dr. Rajesh today at 11:00 AM.", "session_id": "voice-repro-1", "role": "patient"},
        config=cfg,
    )
    assert r2["route"] == "appointment"
    assert r2["requires_confirmation"] is True
    assert r2["pending_confirmation"]["schedule_id"] == "D101_2026-12-16_1100"

    # Turn 3: verbal-style confirmation
    r3 = graph.invoke(
        {"user_query": "Yes, confirm that 11:00 to 11:30 AM.", "session_id": "voice-repro-1", "role": "patient"},
        config=cfg,
    )
    assert r3["requires_confirmation"] is False
    new_aid = r3["active_appointment_id"]
    assert new_aid and new_aid in r3["final_response"]

    with test_session_factory() as s:
        appt = s.execute(select(Appointment).where(Appointment.appointment_id == new_aid)).scalar_one()
        assert appt.patient_id == "P106"
        assert appt.schedule_id == "D101_2026-12-16_1100"
        assert appt.appointment_status == "Booked"


def test_all_seven_agent_routes_covered(test_session_factory) -> None:
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
        with_checkpointer=False,
    )

    assert graph.invoke({"user_query": "Find all cardiologists", "role": "patient"})["route"] == "doctor"
    assert graph.invoke({"user_query": "Which doctors are available tomorrow?", "role": "patient"})["route"] == "availability"
    assert graph.invoke({"user_query": "Show my upcoming appointments", "role": "patient"})["route"] == "patient"
    assert graph.invoke({"user_query": "Show all booked appointments", "role": "staff"})["route"] == "appointment"
    assert graph.invoke({"user_query": "What are the hospital visiting hours?", "role": "patient"})["route"] == "hospital_info"
    assert graph.invoke({"user_query": "Generate a department-wise report", "role": "staff"})["route"] == "analytics"
    assert graph.invoke({"user_query": "Hello there", "role": "patient"})["route"] == "clarify"


def test_cancel_by_doctor_date_and_am_pm_ignoring_stale_cancelled_id(test_session_factory) -> None:
    """Voice/chat cancel with doctor+date+a.m. resolves the Booked appointment even if active_appointment_id is cancelled."""
    graph = build_hospital_graph(
        session_factory=test_session_factory,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
    )
    cfg = {"configurable": {"thread_id": "cancel-by-desc-1"}}

    # Book a slot with Dr. Rajesh on 2026-12-17 10:00 as Staff for P106
    r1 = graph.invoke(
        {"user_query": "Book D101_2026-12-17_1000 for P106", "session_id": "cancel-by-desc-1", "role": "staff"},
        config=cfg,
    )
    assert r1["requires_confirmation"] is True
    r2 = graph.invoke(
        {"user_query": "yes", "session_id": "cancel-by-desc-1", "role": "staff"},
        config=cfg,
    )
    new_aid = r2["active_appointment_id"]
    assert new_aid

    # Cancel using doctor + date + "a.m." while passing a stale cancelled appointment ID A101 in state
    r3 = graph.invoke(
        {
            "user_query": "Can you cancel the Dr. Rajesh appointment on 17th December 10:00 a.m.?",
            "session_id": "cancel-by-desc-1",
            "role": "staff",
            "active_appointment_id": "A101",
        },
        config=cfg,
    )
    assert r3["route"] == "appointment"
    assert r3["requires_confirmation"] is True, (r3.get("final_response"), r3.get("parsed_intent"), r3.get("tool_calls"))
    assert r3["pending_confirmation"]["appointment_id"] == new_aid

    r4 = graph.invoke(
        {"user_query": "yes", "session_id": "cancel-by-desc-1", "role": "staff"},
        config=cfg,
    )
    assert r4["requires_confirmation"] is False
    with test_session_factory() as s:
        appt = s.execute(select(Appointment).where(Appointment.appointment_id == new_aid)).scalar_one()
        assert appt.appointment_status == "Cancelled"
