"""Phase 4 verification suite covering 55+ natural-language queries across all categories."""

from datetime import datetime
import hashlib
from pathlib import Path
import shutil

import pytest
from sqlalchemy.orm import sessionmaker

from backend.app.agents import ResilientHospitalLLM, build_hospital_graph
from backend.app.config import get_settings
from backend.app.database import apply_additive_migrations, build_engine

TEST_NOW = datetime(2026, 12, 16, 9, 30)


@pytest.fixture(scope="module")
def graph_runner(tmp_path_factory: pytest.TempPathFactory):
    tmp_dir = tmp_path_factory.mktemp("phase4_db")
    live_db = get_settings().resolved_db_path
    before_hash = hashlib.sha256(live_db.read_bytes()).hexdigest()
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_dir / "phase4_hospital.db"
    shutil.copy2(src_db, test_db)

    engine = build_engine(test_db, read_only=False)
    apply_additive_migrations(engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    graph = build_hospital_graph(
        session_factory=SessionMaker,
        llm=ResilientHospitalLLM(use_env_keys=False),
        now_provider=lambda: TEST_NOW,
        with_checkpointer=False,
    )
    try:
        yield graph, before_hash
    finally:
        engine.dispose()


# 56 distinct test queries covering Doctor, Availability, Patient, Appointment, Hospital Info, Analytics, Ambiguous
TEST_QUERIES: list[tuple[str, str, dict, str]] = [
    # --- 1. DOCTOR QUERIES (11) ---
    ("Find all cardiologists.", "doctor", {}, "Dr. Rajesh"),
    ("Which doctors treat heart-related problems?", "doctor", {}, "Dr. Divya"),
    ("Show doctors in Orthopedics.", "doctor", {}, "Dr. Kumar"),
    ("Who is the senior neurologist?", "doctor", {}, "Dr. Priya"),
    ("Show doctor details for D101.", "doctor", {}, "MD Cardiology"),
    ("Tell me about Dr. Meena.", "doctor", {}, "Dermatologist"),
    ("List all doctors in the hospital.", "doctor", {}, "D105"),
    ("Find a neurologist.", "doctor", {}, "Dr. Priya"),
    ("Which doctor specializes in skin and hair?", "doctor", {}, "Dr. Meena"),
    ("Are there any pediatricians for my child?", "doctor", {}, "Dr. Arun"),
    ("Show doctors in Dermatology.", "doctor", {}, "Dr. Meena"),

    # --- 2. AVAILABILITY QUERIES (12) ---
    ("Which doctors are available tomorrow?", "availability", {}, "2026-12-17"),
    ("Find available doctors this week.", "availability", {}, "available slot"),
    ("Is Dr. Kumar available on Friday?", "availability", {}, "2026-12-18"),
    ("Show free slots for today.", "availability", {}, "2026-12-16"),
    ("Which doctors are available in the morning?", "availability", {}, "Dr. Rajesh"),
    ("Show all available doctors.", "availability", {}, "available slot"),
    ("List all available doctors for tomorrow.", "availability", {}, "2026-12-17"),
    ("Find doctors available after 5 PM.", "availability", {}, "09:00 and 12:30"),
    ("Find available doctors in Cardiology tomorrow.", "availability", {}, "Dr. Rajesh"),
    ("Which doctor has the earliest available slot?", "availability", {}, "Earliest available slot"),
    ("Show Dr. Rajesh schedule for 2026-12-11.", "availability", {}, "D101_2026-12-11_1000"),
    ("What free slots does Dr. Priya have today?", "availability", {}, "2026-12-16"),

    # --- 3. PATIENT QUERIES (8) ---
    ("Show my appointments.", "patient", {"verified_patient_id": "P101"}, "A101"),
    ("When is my next appointment?", "patient", {"verified_patient_id": "P101"}, "no upcoming"),
    ("Show my previous appointments.", "patient", {"verified_patient_id": "P101"}, "A101"),
    ("What is my appointment status?", "patient", {"verified_patient_id": "P102"}, "Booked"),
    ("Show my upcoming appointments.", "patient", {"verified_patient_id": "P103"}, "no upcoming"),
    ("Show my patient profile.", "patient", {"verified_patient_id": "P101"}, "Arun Kumar"),
    ("Verify my patient ID P104 with phone 9876500104.", "patient", {}, "Identity verified"),
    ("Show patient P102 details.", "patient", {"verified_patient_id": "P101"}, "not authorized"),

    # --- 4. APPOINTMENT QUERIES (10) ---
    ("Book an appointment with a cardiologist.", "appointment", {"verified_patient_id": "P106"}, "D101_2026-12-16_1000"),
    ("Change my appointment to Friday.", "appointment", {"verified_patient_id": "P101"}, "2026-12-18"),
    ("Reschedule my appointment.", "appointment", {"verified_patient_id": "P101"}, "A101"),
    ("Cancel appointment A101.", "appointment", {"verified_patient_id": "P101"}, "confirm cancelling"),
    ("Show all booked appointments.", "appointment", {"role": "staff"}, "A105"),
    ("Book slot D105_2026-12-17_0900 for child checkup.", "appointment", {"verified_patient_id": "P106"}, "confirm booking"),
    ("Reschedule appointment A102 to D102_2026-12-17_1000.", "appointment", {"verified_patient_id": "P102"}, "confirm rescheduling"),
    ("Book an appointment with an orthopedic doctor.", "appointment", {"verified_patient_id": "P106"}, "Dr. Kumar"),
    ("Cancel appointment A102.", "appointment", {"verified_patient_id": "P101"}, "not authorized"),
    ("Show all booked appointments.", "appointment", {"role": "patient"}, "authorization"),

    # --- 5. HOSPITAL INFORMATION & RAG QUERIES (8) ---
    ("Which departments are available?", "hospital_info", {}, "Cardiology"),
    ("What departments are available?", "hospital_info", {}, "Pediatrics"),
    ("What services does the hospital offer?", "hospital_info", {}, "DEP01"),
    ("What are the hospital visiting hours?", "hospital_info", {}, "11:00 AM"),
    ("How can I book an appointment?", "hospital_info", {}, "Verify your patient identity"),
    ("Explain the hospital appointment process.", "hospital_info", {}, "confirm"),
    ("What documents are required?", "hospital_info", {}, "Photo ID"),
    ("What is the appointment cancellation policy?", "hospital_info", {}, "Cancelled"),

    # --- 6. ANALYTICS QUERIES (4) ---
    ("How many appointments are booked?", "analytics", {"role": "staff"}, "Total Appointments:"),
    ("Show daily and monthly appointment statistics.", "analytics", {"role": "staff"}, "2026-12"),
    ("Show doctor availability statistics.", "analytics", {"role": "staff"}, "Dr. Rajesh"),
    ("Generate a department-wise report.", "analytics", {"role": "staff"}, "Cardiology"),

    # --- 7. AMBIGUOUS / UNSUPPORTED QUERIES (3) ---
    ("Can you help me?", "clarify", {}, "clarify"),
    ("What is the weather outside?", "clarify", {}, "clarify"),
    ("asdfghjkl", "clarify", {}, "clarify"),
]


@pytest.mark.parametrize("query,expected_route,extra_state,expected_substr", TEST_QUERIES)
def test_56_natural_language_queries(
    graph_runner,
    query: str,
    expected_route: str,
    extra_state: dict,
    expected_substr: str,
) -> None:
    graph, _ = graph_runner
    assert len(TEST_QUERIES) >= 50
    payload = {"user_query": query, "role": extra_state.get("role", "patient"), **extra_state}
    result = graph.invoke(payload)

    assert result["route"] == expected_route, f"Query '{query}' routed to {result['route']}"
    assert expected_substr.lower() in result["final_response"].lower(), (
        f"Expected '{expected_substr}' in response for '{query}', got: {result['final_response']}"
    )
    assert len(result.get("execution_trace", [])) >= 2


def test_original_hospital_db_never_altered_after_56_queries(graph_runner) -> None:
    _, before_hash = graph_runner
    orig_hash = hashlib.sha256(get_settings().resolved_db_path.read_bytes()).hexdigest()
    assert orig_hash == before_hash
