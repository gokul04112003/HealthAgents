"""Non-destructive Phase 1 tests verifying hospital.db connection and schema mapping."""

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import (
    Appointment,
    Department,
    Doctor,
    DoctorSchedule,
    Patient,
    build_engine,
    get_db,
    inspect_database_summary,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_hospital_db_exists_and_is_not_modified_by_connection() -> None:
    """Verify connecting and querying hospital.db leaves the file byte-identical."""
    db_path = get_settings().resolved_db_path
    assert db_path.is_file(), f"Missing hospital.db at {db_path}"

    before_hash = _sha256(db_path)

    summary = inspect_database_summary(db_path)
    assert summary["foreign_keys_enabled"] is True
    assert {
        "appointments",
        "departments",
        "doctor_schedule",
        "doctors",
        "patients",
    }.issubset(set(summary["tables"].keys()))
    assert summary["tables"]["departments"]["row_count"] == 5
    assert summary["tables"]["doctors"]["row_count"] == 6
    assert summary["tables"]["patients"]["row_count"] >= 6
    assert summary["tables"]["doctor_schedule"]["row_count"] == 168
    assert summary["tables"]["appointments"]["row_count"] >= 5

    # Also verify get_db() session reads cleanly without altering the DB file
    db_gen = get_db()
    session: Session = next(db_gen)
    try:
        assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert session.query(Department).count() == 5
        assert session.query(Doctor).count() == 6
        assert session.query(Patient).count() >= 6
        assert session.query(DoctorSchedule).count() == 168
        assert session.query(Appointment).count() >= 5

        appt = session.query(Appointment).filter_by(appointment_id="A101").one()
        assert appt.patient.patient_name == "Arun Kumar"
        assert appt.doctor.doctor_name == "Dr. Rajesh"
        assert appt.doctor.department is not None
        assert appt.doctor.department.department_name == "Cardiology"
        assert appt.schedule.schedule_date == "2026-12-11"
        assert appt.schedule.start_time == "10:00"
    finally:
        db_gen.close()

    after_hash = _sha256(db_path)
    assert after_hash == before_hash, "hospital.db must remain untouched!"


def test_readonly_engine_blocks_writes() -> None:
    """Ensure the read-only engine enforces SQLite mode=ro at the driver level."""
    db_path = get_settings().resolved_db_path
    ro_engine = build_engine(db_path, read_only=True)
    try:
        with pytest.raises(OperationalError):
            with ro_engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE departments SET description = 'Modified' WHERE department_id = 'DEP01'"
                    )
                )
    finally:
        ro_engine.dispose()


def test_missing_database_raises_instead_of_creating_empty_db(tmp_path: Path) -> None:
    """Ensure build_engine refuses to create an empty database if path is missing."""
    missing_path = tmp_path / "nonexistent_hospital.db"
    with pytest.raises(FileNotFoundError):
        build_engine(missing_path)
    assert not missing_path.exists()
