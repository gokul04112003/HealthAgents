"""Unit tests for all Phase 2 hospital database tools using an isolated DB copy."""

from datetime import datetime
import hashlib
from pathlib import Path
import shutil

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import get_settings
from backend.app.database import (
    Appointment,
    AuditLog,
    DoctorSchedule,
    apply_additive_migrations,
    build_engine,
)
from backend.app.tools import (
    book_appointment,
    cancel_appointment,
    get_all_appointments,
    get_all_doctors,
    get_available_doctors_by_date,
    get_available_slots,
    get_doctor_details,
    get_doctor_schedule,
    get_hospital_statistics,
    get_patient_appointments,
    get_patient_details,
    reschedule_appointment,
    search_departments,
    search_doctors,
    verify_patient,
)

# Fixed reference clock matching hospital.db schedule window (2026-12-11..2026-12-17)
TEST_NOW = datetime(2026, 12, 16, 9, 30)


@pytest.fixture()
def isolated_session(tmp_path: Path):
    """Copy seed_hospital.db into tmp_path, apply additive migrations, and yield a Session."""
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "test_hospital.db"
    shutil.copy2(src_db, test_db)

    engine = build_engine(test_db, read_only=False)
    apply_additive_migrations(engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session: Session = SessionMaker()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_doctor_and_department_tools(isolated_session: Session) -> None:
    all_docs = get_all_doctors(isolated_session)
    assert all_docs["ok"] is True
    assert all_docs["count"] == 6

    cardio = search_doctors(isolated_session, specialization="Cardiologist")
    assert cardio["ok"] is True
    assert {d["doctor_id"] for d in cardio["data"]} == {"D101", "D106"}

    heart = search_doctors(isolated_session, query="heart")
    assert heart["ok"] is True
    assert {d["doctor_id"] for d in heart["data"]} == {"D101", "D106"}

    ortho = search_doctors(isolated_session, department="Orthopedics")
    assert ortho["ok"] is True
    assert [d["doctor_id"] for d in ortho["data"]] == ["D103"]

    bad_fee = search_doctors(isolated_session, max_fee=-10)
    assert bad_fee["ok"] is False
    assert bad_fee["error"]["code"] == "INVALID_INPUT"

    details = get_doctor_details(isolated_session, doctor_id="D102")
    assert details["ok"] is True
    assert details["data"]["doctor_name"] == "Dr. Priya"
    assert details["data"]["department_name"] == "Neurology"
    assert details["data"]["available_slots_count"] == 27

    by_name = get_doctor_details(isolated_session, doctor_name="Kumar")
    assert by_name["ok"] is True
    assert by_name["data"]["doctor_id"] == "D103"

    missing_doc = get_doctor_details(isolated_session, doctor_id="D999")
    assert missing_doc["ok"] is False
    assert missing_doc["error"]["code"] == "DOCTOR_NOT_FOUND"

    depts = search_departments(isolated_session)
    assert depts["ok"] is True
    assert depts["count"] == 5


def test_schedule_and_availability_tools(isolated_session: Session) -> None:
    sched = get_doctor_schedule(isolated_session, doctor_id="D101", schedule_date="2026-12-11")
    assert sched["ok"] is True
    assert sched["count"] == 4
    booked = [s for s in sched["data"] if s["availability_status"] == "Booked"]
    assert len(booked) == 1
    assert booked[0]["schedule_id"] == "D101_2026-12-11_1000"

    bad_date = get_doctor_schedule(isolated_session, doctor_id="D101", schedule_date="17-12-2026")
    assert bad_date["ok"] is False
    assert bad_date["error"]["code"] == "INVALID_DATE"

    tomorrow_cardio = get_available_doctors_by_date(
        isolated_session,
        schedule_date="2026-12-17",
        department="Cardiology",
        now_override=TEST_NOW,
    )
    assert tomorrow_cardio["ok"] is True
    assert tomorrow_cardio["count"] == 2
    assert {d["doctor_id"] for d in tomorrow_cardio["data"]} == {"D101", "D106"}

    # No slots exist after 5 PM in hospital.db
    after_5pm = get_available_slots(
        isolated_session,
        schedule_date="2026-12-17",
        start_time_after="17:00",
        now_override=TEST_NOW,
    )
    assert after_5pm["ok"] is True
    assert after_5pm["count"] == 0

    # Today at 09:30 -> 09:00 is in the past, only 10:00, 11:00, 12:00 remain
    today_slots = get_available_slots(
        isolated_session,
        doctor_id="D101",
        schedule_date="2026-12-16",
        now_override=TEST_NOW,
    )
    assert today_slots["ok"] is True
    assert [s["start_time"] for s in today_slots["data"]] == ["10:00", "11:00", "12:00"]


def test_patient_verification_and_privacy_enforcement(isolated_session: Session) -> None:
    verified = verify_patient(isolated_session, patient_id="P101", phone="9876500101")
    assert verified["ok"] is True
    assert verified["data"]["verified"] is True

    wrong_phone = verify_patient(isolated_session, patient_id="P101", phone="0000000000")
    assert wrong_phone["ok"] is False
    assert wrong_phone["error"]["code"] == "VERIFICATION_FAILED"

    # Unauthenticated request for patient profile must fail
    unauth = get_patient_details(isolated_session, patient_id="P101")
    assert unauth["ok"] is False
    assert unauth["error"]["code"] == "UNAUTHORIZED"

    # Cross-patient access must fail
    cross = get_patient_details(isolated_session, patient_id="P102", requester_patient_id="P101")
    assert cross["ok"] is False
    assert cross["error"]["code"] == "UNAUTHORIZED"

    # Authorized patient access succeeds
    own = get_patient_details(isolated_session, patient_id="P101", requester_patient_id="P101")
    assert own["ok"] is True
    assert own["data"]["patient_name"] == "Arun Kumar"

    appts = get_patient_appointments(isolated_session, patient_id="P101", requester_patient_id="P101")
    assert appts["ok"] is True
    assert appts["count"] == 1
    assert appts["data"][0]["appointment_id"] == "A101"

    cross_appts = get_patient_appointments(
        isolated_session, patient_id="P102", requester_patient_id="P101"
    )
    assert cross_appts["ok"] is False
    assert cross_appts["error"]["code"] == "UNAUTHORIZED"


def test_booking_confirmation_safety_and_conflict_prevention(isolated_session: Session) -> None:
    # 1. Requires confirmation when confirmed=False
    preview = book_appointment(
        isolated_session,
        patient_id="P106",
        schedule_id="D101_2026-12-17_1000",
        reason="Chest checkup",
        confirmed=False,
        requester_patient_id="P106",
        now_override=TEST_NOW,
    )
    assert preview["ok"] is True
    assert preview["requires_confirmation"] is True
    assert preview["executed"] is False

    # 2. Past slot booking must be rejected
    past = book_appointment(
        isolated_session,
        patient_id="P106",
        schedule_id="D101_2026-12-11_0900",
        confirmed=True,
        requester_patient_id="P106",
        now_override=TEST_NOW,
    )
    assert past["ok"] is False
    assert past["error"]["code"] == "PAST_SLOT"

    # 3. Confirmed booking succeeds atomically and updates schedule + audit_logs
    booked = book_appointment(
        isolated_session,
        patient_id="P106",
        schedule_id="D101_2026-12-17_1000",
        reason="Chest checkup",
        confirmed=True,
        requester_patient_id="P106",
        now_override=TEST_NOW,
    )
    assert booked["ok"] is True
    assert booked["executed"] is True
    new_aid = booked["data"]["appointment_id"]
    assert new_aid.startswith("A")
    assert booked["data"]["appointment_status"] == "Booked"

    slot = isolated_session.execute(
        select(DoctorSchedule).where(DoctorSchedule.schedule_id == "D101_2026-12-17_1000")
    ).scalar_one()
    assert slot.availability_status == "Booked"

    # 4. Duplicate booking on the same slot by another patient must fail
    dup_slot = book_appointment(
        isolated_session,
        patient_id="P102",
        schedule_id="D101_2026-12-17_1000",
        confirmed=True,
        requester_patient_id="P102",
        now_override=TEST_NOW,
    )
    assert dup_slot["ok"] is False
    assert dup_slot["error"]["code"] == "SLOT_UNAVAILABLE"

    # 5. Same patient booking a different doctor at the exact same date & time must fail
    patient_overlap = book_appointment(
        isolated_session,
        patient_id="P106",
        schedule_id="D102_2026-12-17_1000",
        confirmed=True,
        requester_patient_id="P106",
        now_override=TEST_NOW,
    )
    assert patient_overlap["ok"] is False
    assert patient_overlap["error"]["code"] == "PATIENT_TIME_CONFLICT"

    audit = isolated_session.execute(
        select(AuditLog).where(AuditLog.entity_id == new_aid)
    ).scalar_one()
    assert audit.event_type == "APPOINTMENT_BOOKED"


def test_reschedule_and_cancel_preserve_history(isolated_session: Session) -> None:
    # Unauthenticated get_all_appointments denied
    unauth_all = get_all_appointments(isolated_session)
    assert unauth_all["ok"] is False
    assert unauth_all["error"]["code"] == "UNAUTHORIZED"

    admin_all = get_all_appointments(isolated_session, is_admin=True)
    assert admin_all["ok"] is True
    assert admin_all["count"] >= 5

    # Reschedule A101 (P101) to 2026-12-17 11:00 -> requires confirmation first
    resched_preview = reschedule_appointment(
        isolated_session,
        appointment_id="A101",
        new_schedule_id="D101_2026-12-17_1100",
        confirmed=False,
        requester_patient_id="P101",
        now_override=TEST_NOW,
    )
    assert resched_preview["ok"] is True
    assert resched_preview["requires_confirmation"] is True

    resched_done = reschedule_appointment(
        isolated_session,
        appointment_id="A101",
        new_schedule_id="D101_2026-12-17_1100",
        confirmed=True,
        requester_patient_id="P101",
        now_override=TEST_NOW,
    )
    assert resched_done["ok"] is True
    assert resched_done["data"]["schedule_id"] == "D101_2026-12-17_1100"

    old_slot = isolated_session.execute(
        select(DoctorSchedule).where(DoctorSchedule.schedule_id == "D101_2026-12-11_1000")
    ).scalar_one()
    new_slot = isolated_session.execute(
        select(DoctorSchedule).where(DoctorSchedule.schedule_id == "D101_2026-12-17_1100")
    ).scalar_one()
    assert old_slot.availability_status == "Available"
    assert new_slot.availability_status == "Booked"

    # Unauthorized cancel attempt by P102 on P101's A101 fails
    unauth_cancel = cancel_appointment(
        isolated_session,
        appointment_id="A101",
        confirmed=True,
        requester_patient_id="P102",
    )
    assert unauth_cancel["ok"] is False
    assert unauth_cancel["error"]["code"] == "UNAUTHORIZED"

    # Authorized cancel preserves row and frees slot
    cancel_done = cancel_appointment(
        isolated_session,
        appointment_id="A101",
        reason="Patient requested cancellation",
        confirmed=True,
        requester_patient_id="P101",
    )
    assert cancel_done["ok"] is True
    assert cancel_done["data"]["appointment_status"] == "Cancelled"
    isolated_session.refresh(new_slot)
    assert new_slot.availability_status == "Available"

    # History row still exists in DB
    appt_row = isolated_session.execute(
        select(Appointment).where(Appointment.appointment_id == "A101")
    ).scalar_one()
    assert appt_row.appointment_status == "Cancelled"


def test_analytics_and_original_db_untouched(isolated_session: Session) -> None:
    orig_db_path = get_settings().resolved_db_path
    before_hash = hashlib.sha256(orig_db_path.read_bytes()).hexdigest()

    stats = get_hospital_statistics(isolated_session)
    assert stats["ok"] is True
    assert stats["data"]["summary"]["total_departments"] == 5
    assert stats["data"]["summary"]["total_doctors"] == 6
    assert stats["data"]["summary"]["total_appointments"] >= 5
    assert stats["data"]["summary"]["available_schedule_slots"] == 163
    assert stats["data"]["summary"]["booked_schedule_slots"] == 5
    assert len(stats["data"]["monthly_breakdown"]) == 1
    assert stats["data"]["monthly_breakdown"][0]["month"] == "2026-12"

    # Verify original hospital.db SHA-256 hash was never modified by tool tests
    after_hash = hashlib.sha256(orig_db_path.read_bytes()).hexdigest()
    assert after_hash == before_hash
