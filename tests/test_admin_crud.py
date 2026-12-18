"""Admin CRUD unit & integration tests for departments, specializations, doctors, and schedules."""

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
def admin_client(tmp_path: Path):
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "admin_test_hospital.db"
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


def _get_staff_headers(client: TestClient) -> dict[str, str]:
    tok = client.post(
        "/api/auth/staff",
        json={"access_pin": get_settings().staff_access_pin},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_admin_endpoints_require_staff_role(admin_client: TestClient) -> None:
    assert admin_client.post("/api/admin/departments", json={"department_name": "Oncology"}).status_code == 401

    p101_tok = admin_client.post(
        "/api/auth/patient/verify",
        json={"patient_id": "P101", "phone": "9876500101"},
    ).json()["access_token"]
    assert (
        admin_client.post(
            "/api/admin/departments",
            headers={"Authorization": f"Bearer {p101_tok}"},
            json={"department_name": "Oncology"},
        ).status_code
        == 403
    )


def test_admin_departments_and_specializations_crud(admin_client: TestClient) -> None:
    headers = _get_staff_headers(admin_client)

    # Create department
    dep = admin_client.post(
        "/api/admin/departments",
        headers=headers,
        json={"department_name": "Oncology", "description": "Cancer care"},
    )
    assert dep.status_code == 200
    dep_id = dep.json()["data"]["department_id"]

    # Update department
    upd = admin_client.put(
        f"/api/admin/departments/{dep_id}",
        headers=headers,
        json={"description": "Comprehensive cancer & oncology care"},
    )
    assert upd.status_code == 200
    assert "Comprehensive" in upd.json()["data"]["description"]

    # Cannot delete Cardiology (DEP01) while doctors are assigned
    assert admin_client.delete("/api/admin/departments/DEP01", headers=headers).status_code == 409

    # Create & update & delete specialization
    sp = admin_client.post(
        "/api/admin/specializations",
        headers=headers,
        json={"specialization_name": "Medical Oncologist", "department_id": dep_id},
    )
    assert sp.status_code == 200
    sp_id = sp.json()["data"]["specialization_id"]

    sp_upd = admin_client.put(
        f"/api/admin/specializations/{sp_id}",
        headers=headers,
        json={"specialization_name": "Clinical Oncologist"},
    )
    assert sp_upd.status_code == 200

    assert admin_client.delete(f"/api/admin/specializations/{sp_id}", headers=headers).status_code == 200
    assert admin_client.delete(f"/api/admin/departments/{dep_id}", headers=headers).status_code == 200


def test_admin_doctors_and_schedules_crud(admin_client: TestClient) -> None:
    headers = _get_staff_headers(admin_client)

    # Create doctor
    doc_res = admin_client.post(
        "/api/admin/doctors",
        headers=headers,
        json={
            "doctor_name": "Dr. Sanjay",
            "specialization": "Cardiologist",
            "department_id": "DEP01",
            "qualification": "DM Cardiology",
            "consultation_fee": 900,
            "phone": "9000000199",
        },
    )
    assert doc_res.status_code == 200
    doc_id = doc_res.json()["data"]["doctor_id"]

    # Update doctor
    upd_doc = admin_client.put(
        f"/api/admin/doctors/{doc_id}",
        headers=headers,
        json={"consultation_fee": 950},
    )
    assert upd_doc.status_code == 200
    assert upd_doc.json()["data"]["consultation_fee"] == 950

    # Create single schedule slot
    slot = admin_client.post(
        "/api/admin/schedules",
        headers=headers,
        json={
            "doctor_id": doc_id,
            "schedule_date": "2026-12-20",
            "start_time": "09:00",
            "end_time": "09:30",
        },
    )
    assert slot.status_code == 200
    sid = slot.json()["data"]["schedule_id"]

    # Overlapping slot rejected with 409
    overlap = admin_client.post(
        "/api/admin/schedules",
        headers=headers,
        json={
            "doctor_id": doc_id,
            "schedule_date": "2026-12-20",
            "start_time": "09:15",
            "end_time": "09:45",
        },
    )
    assert overlap.status_code == 409

    # Bulk generate 2 days
    bulk = admin_client.post(
        "/api/admin/schedules/bulk",
        headers=headers,
        json={"doctor_id": doc_id, "start_date": "2026-12-20", "end_date": "2026-12-21"},
    )
    assert bulk.status_code == 200
    assert bulk.json()["count"] == 7  # 8 windows minus the 1 existing 09:00 slot

    # Toggle slot status to Blocked and delete it
    tog = admin_client.put(
        f"/api/admin/schedules/{sid}",
        headers=headers,
        json={"availability_status": "Blocked"},
    )
    assert tog.status_code == 200
    assert tog.json()["data"]["availability_status"] == "Blocked"

    assert admin_client.delete(f"/api/admin/schedules/{sid}", headers=headers).status_code == 200

    # Cannot delete existing booked slot or doctor with appointments (D101)
    assert admin_client.delete("/api/admin/schedules/D101_2026-12-11_1000", headers=headers).status_code == 409
    assert admin_client.delete("/api/admin/doctors/D101", headers=headers).status_code == 409

    # Can delete newly added doctor with no appointments
    assert admin_client.delete(f"/api/admin/doctors/{doc_id}", headers=headers).status_code == 200
