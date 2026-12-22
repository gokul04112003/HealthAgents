"""Comprehensive tests for automatic WhatsApp notifications to both patient and doctor."""

from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from backend.app.api import whatsapp as whatsapp_api
from backend.app.config import Settings, get_settings
from backend.app.database import Appointment, Doctor, DoctorSchedule, Patient, WhatsAppNotification
from backend.app.database.connection import build_engine, get_db
from backend.app.database.migrations import apply_additive_migrations
from backend.app.main import create_app
from backend.app.services import whatsapp_service
from backend.app.tools import appointment_tools, schedule_tools
from backend.app.tools.common import get_hospital_tz

TEST_NOW = datetime(2026, 12, 16, 9, 30)


def _wa_settings(**overrides) -> Settings:
    defaults = {
        "whatsapp_enabled": True,
        "whatsapp_api_version": "v21.0",
        "whatsapp_phone_number_id": "123456789012345",
        "whatsapp_access_token": "secret-meta-token-xyz",
        "whatsapp_verify_token": "verify-token-abc",
        "whatsapp_app_secret": "app-secret-123",
        "whatsapp_default_country_code": "91",
        "whatsapp_max_retries": 3,
        "hospital_name": "MedFlow Hospital",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture()
def wa_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated copy of seed_hospital.db with additive WhatsApp migrations applied."""
    src_db = Path(__file__).resolve().parent / "fixtures" / "seed_hospital.db"
    test_db = tmp_path / "wa_test_hospital.db"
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
    monkeypatch.setattr(whatsapp_service, "hospital_now", _fixed_now)

    sent_requests: list[dict] = []

    def _mock_http_post(url: str, *, headers: dict, json: dict, timeout: float) -> httpx.Response:
        sent_requests.append({"url": url, "headers": headers, "json": json})
        msg_num = len(sent_requests)
        return httpx.Response(
            200,
            json={"messaging_product": "whatsapp", "messages": [{"id": f"wamid.MOCK_{msg_num}"}]},
        )

    cfg = _wa_settings()
    monkeypatch.setattr(whatsapp_service, "get_settings", lambda: cfg)
    monkeypatch.setattr(whatsapp_api, "get_settings", lambda: cfg)

    def _patched_send_meta(**kwargs):
        kwargs["settings"] = cfg
        kwargs["http_post"] = _mock_http_post
        kwargs["sleep_fn"] = lambda _s: None
        return _REAL_SEND_META(**kwargs)

    monkeypatch.setattr(whatsapp_service, "send_meta_template_message", _patched_send_meta)

    yield {
        "engine": engine,
        "SessionMaker": SessionMaker,
        "sent_requests": sent_requests,
        "settings": cfg,
    }
    engine.dispose()


_REAL_SEND_META = whatsapp_service.send_meta_template_message


def _orig_send_with_mock(*, cfg: Settings, http_post, **kwargs):
    kwargs["settings"] = cfg
    kwargs["http_post"] = http_post
    kwargs["sleep_fn"] = lambda _s: None
    return _REAL_SEND_META(**kwargs)


def _find_available_slot(session, doctor_id: str | None = None, exclude_slot_id: str | None = None) -> DoctorSchedule:
    stmt = (
        select(DoctorSchedule)
        .where(
            DoctorSchedule.availability_status == "Available",
            DoctorSchedule.schedule_date >= "2026-12-17",
        )
        .order_by(DoctorSchedule.schedule_date.asc(), DoctorSchedule.start_time.asc())
    )
    if doctor_id:
        stmt = stmt.where(DoctorSchedule.doctor_id == doctor_id)
    if exclude_slot_id:
        stmt = stmt.where(DoctorSchedule.schedule_id != exclude_slot_id)
    slot = session.execute(stmt).scalars().first()
    assert slot is not None
    return slot


def test_migration_adds_whatsapp_columns_and_tracking_table(wa_env):
    """Safe migration adds whatsapp_number/opt_in columns without deleting existing records."""
    with wa_env["engine"].connect() as conn:
        doc_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(doctors)")).all()}
        pat_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(patients)")).all()}
        notif_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(whatsapp_notifications)")).all()}
        doc_count = conn.execute(text("SELECT COUNT(*) FROM doctors")).scalar_one()
        pat_count = conn.execute(text("SELECT COUNT(*) FROM patients")).scalar_one()

    assert {"whatsapp_number", "whatsapp_opt_in"}.issubset(doc_cols)
    assert {"whatsapp_number", "whatsapp_opt_in"}.issubset(pat_cols)
    assert {
        "notification_id",
        "appointment_id",
        "recipient_type",
        "recipient_id",
        "whatsapp_number",
        "notification_type",
        "message_status",
        "meta_message_id",
        "error_message",
        "created_at",
        "updated_at",
    }.issubset(notif_cols)
    assert doc_count > 0
    assert pat_count > 0


def test_booking_sends_two_notifications_with_correct_details(wa_env):
    """Scenarios 1, 2, 3: Booking sends notifications to both patient and correct doctor."""
    SessionMaker = wa_env["SessionMaker"]
    sent = wa_env["sent_requests"]

    with SessionMaker() as session:
        slot = _find_available_slot(session)
        patient = session.execute(select(Patient).where(Patient.patient_id == "P101")).scalar_one()
        doctor = session.execute(select(Doctor).where(Doctor.doctor_id == slot.doctor_id)).scalar_one()

        res = appointment_tools.book_appointment(
            session,
            patient_id=patient.patient_id,
            schedule_id=slot.schedule_id,
            reason="Confidential chest pain symptoms",
            confirmed=True,
            is_admin=True,
        )
        assert res["ok"] is True, res
        appt_id = res["data"]["appointment_id"]

        rows = session.execute(
            select(WhatsAppNotification).where(WhatsAppNotification.appointment_id == appt_id)
        ).scalars().all()
        assert len(rows) == 2
        assert {r.recipient_type for r in rows} == {"patient", "doctor"}
        assert all(r.message_status == "sent" for r in rows)
        assert all(r.appointment_id == appt_id for r in rows)

        by_type = {r.recipient_type: r for r in rows}
        assert by_type["patient"].recipient_id == patient.patient_id
        assert by_type["doctor"].recipient_id == doctor.doctor_id

    assert len(sent) == 2
    patient_payload = sent[0]["json"]
    doctor_payload = sent[1]["json"]

    # Verify patient template contains required appointment details & no medical reason
    p_params = [p["text"] for p in patient_payload["template"]["components"][0]["parameters"]]
    assert p_params[0] == patient.patient_name
    assert p_params[1] == appt_id
    assert p_params[2] == doctor.doctor_name
    assert p_params[4] == slot.schedule_date
    assert slot.start_time in p_params[5]
    assert p_params[6] == "MedFlow Hospital"
    assert p_params[7] == "Confirmed"
    assert "chest pain" not in json.dumps(patient_payload).lower()

    # Verify doctor template matches exact 6-parameter doctor booking format
    d_params = [p["text"] for p in doctor_payload["template"]["components"][0]["parameters"]]
    assert d_params[0] == doctor.doctor_name
    assert d_params[1] == appt_id
    assert d_params[2] == patient.patient_name
    assert d_params[3] == slot.schedule_date
    assert slot.start_time in d_params[4]
    assert "chest pain" not in json.dumps(doctor_payload).lower()


def test_patient_notification_failure_still_notifies_doctor(wa_env, monkeypatch: pytest.MonkeyPatch):
    """Scenario 4: Patient notification failure does not prevent doctor notification."""
    SessionMaker = wa_env["SessionMaker"]

    with SessionMaker() as session:
        slot = _find_available_slot(session)
        patient = session.execute(select(Patient).where(Patient.patient_id == "P102")).scalar_one()
        # Simulate invalid/missing patient WhatsApp contact
        patient.phone = ""
        patient.whatsapp_number = ""
        session.commit()

        res = appointment_tools.book_appointment(
            session,
            patient_id=patient.patient_id,
            schedule_id=slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        assert res["ok"] is True, res
        appt_id = res["data"]["appointment_id"]

        rows = session.execute(
            select(WhatsAppNotification).where(WhatsAppNotification.appointment_id == appt_id)
        ).scalars().all()
        by_type = {r.recipient_type: r for r in rows}
        assert by_type["patient"].message_status == "failed"
        assert by_type["doctor"].message_status == "sent"


def test_doctor_notification_failure_does_not_cancel_appointment(wa_env, monkeypatch: pytest.MonkeyPatch):
    """Scenario 5: Doctor notification failure does not roll back or cancel appointment."""
    SessionMaker = wa_env["SessionMaker"]

    def _fail_doctor_send(*, to_number: str, template_name: str, body_params: list[str], **_kwargs):
        if "doctor" in template_name:
            return False, None, "HTTP 500: Meta temporary failure"
        return True, "wamid.PATIENT_OK", None

    monkeypatch.setattr(whatsapp_service, "send_meta_template_message", _fail_doctor_send)

    with SessionMaker() as session:
        slot = _find_available_slot(session)
        res = appointment_tools.book_appointment(
            session,
            patient_id="P103",
            schedule_id=slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        assert res["ok"] is True, res
        appt_id = res["data"]["appointment_id"]

        appt = session.execute(select(Appointment).where(Appointment.appointment_id == appt_id)).scalar_one()
        assert appt.appointment_status == "Booked"

        rows = session.execute(
            select(WhatsAppNotification).where(WhatsAppNotification.appointment_id == appt_id)
        ).scalars().all()
        by_type = {r.recipient_type: r for r in rows}
        assert by_type["patient"].message_status == "sent"
        assert by_type["doctor"].message_status == "failed"
        assert "500" in (by_type["doctor"].error_message or "")


def test_duplicate_notifications_prevented_by_idempotency(wa_env):
    """Scenario 6: Calling booking notification dispatch again does not send duplicates."""
    SessionMaker = wa_env["SessionMaker"]
    sent = wa_env["sent_requests"]

    with SessionMaker() as session:
        slot = _find_available_slot(session)
        res = appointment_tools.book_appointment(
            session,
            patient_id="P101",
            schedule_id=slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        appt_id = res["data"]["appointment_id"]
        assert len(sent) == 2

        appt = session.execute(select(Appointment).where(Appointment.appointment_id == appt_id)).scalar_one()
        whatsapp_service.notify_appointment_booked(session, appt)
        assert len(sent) == 2  # No duplicate API calls

        count = session.execute(
            select(WhatsAppNotification).where(WhatsAppNotification.appointment_id == appt_id)
        ).scalars().all()
        assert len(count) == 2


def test_cancellation_notifies_both_patient_and_doctor(wa_env):
    """Scenario 7: Cancellation sends notifications to both patient and doctor."""
    SessionMaker = wa_env["SessionMaker"]
    sent = wa_env["sent_requests"]

    with SessionMaker() as session:
        slot = _find_available_slot(session)
        book_res = appointment_tools.book_appointment(
            session,
            patient_id="P101",
            schedule_id=slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        appt_id = book_res["data"]["appointment_id"]
        sent.clear()

        cancel_res = appointment_tools.cancel_appointment(
            session,
            appointment_id=appt_id,
            reason="Patient unavailable",
            confirmed=True,
            is_admin=True,
        )
        assert cancel_res["ok"] is True
        assert len(sent) == 2

        cancel_rows = session.execute(
            select(WhatsAppNotification).where(
                WhatsAppNotification.appointment_id == appt_id,
                WhatsAppNotification.notification_type == "booking_cancellation",
            )
        ).scalars().all()
        assert len(cancel_rows) == 2
        assert {r.recipient_type for r in cancel_rows} == {"patient", "doctor"}


def test_reschedule_same_doctor_notifies_both_with_old_and_new_times(wa_env):
    """Scenario 8: Rescheduling with same doctor notifies both with previous & updated date/time."""
    SessionMaker = wa_env["SessionMaker"]
    sent = wa_env["sent_requests"]

    with SessionMaker() as session:
        slot1 = _find_available_slot(session)
        slot2 = _find_available_slot(session, doctor_id=slot1.doctor_id, exclude_slot_id=slot1.schedule_id)

        book_res = appointment_tools.book_appointment(
            session,
            patient_id="P101",
            schedule_id=slot1.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        appt_id = book_res["data"]["appointment_id"]
        sent.clear()

        resched_res = appointment_tools.reschedule_appointment(
            session,
            appointment_id=appt_id,
            new_schedule_id=slot2.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        assert resched_res["ok"] is True
        assert len(sent) == 2

        p_params = [p["text"] for p in sent[0]["json"]["template"]["components"][0]["parameters"]]
        d_params = [p["text"] for p in sent[1]["json"]["template"]["components"][0]["parameters"]]
        assert slot1.start_time in p_params[4]
        assert slot2.start_time in p_params[5]
        assert slot1.start_time in d_params[3]
        assert slot2.start_time in d_params[4]


def test_reschedule_doctor_change_notifies_old_doctor_new_doctor_and_patient(wa_env):
    """Scenario 9: Doctor change during rescheduling notifies original doctor, new doctor, and patient."""
    SessionMaker = wa_env["SessionMaker"]
    sent = wa_env["sent_requests"]

    with SessionMaker() as session:
        slot1 = _find_available_slot(session)
        other_slot = session.execute(
            select(DoctorSchedule).where(
                DoctorSchedule.availability_status == "Available",
                DoctorSchedule.schedule_date >= "2026-12-17",
                DoctorSchedule.doctor_id != slot1.doctor_id,
            )
        ).scalars().first()
        assert other_slot is not None

        book_res = appointment_tools.book_appointment(
            session,
            patient_id="P101",
            schedule_id=slot1.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        appt_id = book_res["data"]["appointment_id"]
        sent.clear()

        resched_res = appointment_tools.reschedule_appointment(
            session,
            appointment_id=appt_id,
            new_schedule_id=other_slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        assert resched_res["ok"] is True
        assert len(sent) == 3

        rows = session.execute(
            select(WhatsAppNotification).where(
                WhatsAppNotification.appointment_id == appt_id,
                WhatsAppNotification.notification_type.in_(
                    ["booking_reschedule", "doctor_reassignment_cancelled", "doctor_reassignment_assigned"]
                ),
            )
        ).scalars().all()
        by_notif_type = {r.notification_type: r for r in rows}
        assert set(by_notif_type.keys()) == {
            "booking_reschedule",
            "doctor_reassignment_cancelled",
            "doctor_reassignment_assigned",
        }
        assert by_notif_type["booking_reschedule"].recipient_id == "P101"
        assert by_notif_type["doctor_reassignment_cancelled"].recipient_id == slot1.doctor_id
        assert by_notif_type["doctor_reassignment_assigned"].recipient_id == other_slot.doctor_id


def test_transient_retry_and_token_redaction():
    """Temporary 503 failure retries safely and never exposes access token in error_message."""
    cfg = _wa_settings(whatsapp_max_retries=3)
    attempts = {"count": 0}

    def _flaky_post(url: str, *, headers: dict, json: dict, timeout: float) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(503, json={"error": {"message": "Temporary overload"}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.RETRY_OK"}]})

    ok, meta_id, err = _REAL_SEND_META(
        to_number="919876500101",
        template_name="patient_appointment_confirmation",
        body_params=["Arun"],
        settings=cfg,
        http_post=_flaky_post,
        sleep_fn=lambda _s: None,
    )
    assert ok is True
    assert meta_id == "wamid.RETRY_OK"
    assert err is None
    assert attempts["count"] == 3

    def _leaking_error_post(url: str, *, headers: dict, json: dict, timeout: float) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"Invalid token {cfg.whatsapp_access_token}"}})

    ok2, _, err2 = _REAL_SEND_META(
        to_number="919876500101",
        template_name="patient_appointment_confirmation",
        body_params=["Arun"],
        settings=cfg,
        http_post=_leaking_error_post,
        sleep_fn=lambda _s: None,
    )
    assert ok2 is False
    assert err2 is not None
    assert cfg.whatsapp_access_token not in err2
    assert "[REDACTED]" in err2


def test_webhook_and_staff_retry_endpoints(wa_env, monkeypatch: pytest.MonkeyPatch):
    """Meta webhook updates delivery statuses (sent -> delivered -> read) and staff can retry failed."""
    SessionMaker = wa_env["SessionMaker"]
    cfg = wa_env["settings"]

    app = create_app()

    def _override_get_db():
        s = SessionMaker()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    # 1. GET webhook verification
    verify_res = client.get(
        "/api/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": cfg.whatsapp_verify_token,
            "hub.challenge": "123456789",
        },
    )
    assert verify_res.status_code == 200
    assert verify_res.text == "123456789"

    # 2. Book appointment -> generates wamid.MOCK_1 and wamid.MOCK_2
    with SessionMaker() as session:
        slot = _find_available_slot(session)
        res = appointment_tools.book_appointment(
            session,
            patient_id="P101",
            schedule_id=slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        appt_id = res["data"]["appointment_id"]

    # 3. POST webhook delivered + read for wamid.MOCK_1
    webhook_body = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [
                                    {"id": "wamid.MOCK_1", "status": "delivered"},
                                    {"id": "wamid.MOCK_1", "status": "read"},
                                    {
                                        "id": "wamid.MOCK_2",
                                        "status": "failed",
                                        "errors": [{"title": "Recipient phone not on WhatsApp"}],
                                    },
                                ]
                            }
                        }
                    ]
                }
            ]
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(cfg.whatsapp_app_secret.encode("utf-8"), webhook_body, hashlib.sha256).hexdigest()

    wh_res = client.post(
        "/api/whatsapp/webhook",
        content=webhook_body,
        headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"},
    )
    assert wh_res.status_code == 200
    assert wh_res.json()["updated"] == 3

    # 4. Summary endpoint reflects read=1 for patient, failed=1 for doctor
    sum_res = client.get("/api/whatsapp/notifications/summary")
    assert sum_res.status_code == 200
    summary = sum_res.json()["summary"]
    assert summary["patient"]["read"] >= 1
    assert summary["doctor"]["failed"] >= 1

    # 5. Non-staff cannot access detailed notifications or retry
    assert client.get("/api/whatsapp/notifications").status_code == 401

    # 6. Staff login & retry failed doctor notification
    staff_login = client.post("/api/auth/staff", json={"access_pin": get_settings().staff_access_pin})
    assert staff_login.status_code == 200
    staff_token = staff_login.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {staff_token}"}

    list_res = client.get(f"/api/whatsapp/notifications?appointment_id={appt_id}", headers=auth_headers)
    assert list_res.status_code == 200
    items = list_res.json()["data"]["notifications"]
    failed_item = next(i for i in items if i["message_status"] == "failed")

    retry_res = client.post(f"/api/whatsapp/notifications/{failed_item['notification_id']}/retry", headers=auth_headers)
    assert retry_res.status_code == 200
    assert retry_res.json()["data"]["message_status"] == "sent"
    assert retry_res.json()["data"]["retry_count"] == 1


def test_staff_and_patient_login_workflows_and_privacy_scope(wa_env):
    """Scenarios 1-7 & 12: Both Patient & Staff login trigger dual notifications; my-notifications is scoped."""
    SessionMaker = wa_env["SessionMaker"]
    sent = wa_env["sent_requests"]

    app = create_app()

    def _override_get_db():
        s = SessionMaker()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    # Patient P101 logs in and books, reschedules, cancels
    p_login = client.post("/api/auth/patient/verify", json={"patient_id": "P101", "phone": "9876500101"})
    assert p_login.status_code == 200
    p_hdrs = {"Authorization": f"Bearer {p_login.json()['access_token']}"}

    with SessionMaker() as session:
        s1 = _find_available_slot(session)
        s2 = _find_available_slot(session, doctor_id=s1.doctor_id, exclude_slot_id=s1.schedule_id)

    b1 = client.post(
        "/api/appointments/book",
        headers=p_hdrs,
        json={"patient_id": "P101", "schedule_id": s1.schedule_id, "confirmed": True},
    )
    assert b1.status_code == 200
    aid1 = b1.json()["data"]["appointment_id"]
    assert len(sent) == 2

    r1 = client.post(
        f"/api/appointments/{aid1}/reschedule",
        headers=p_hdrs,
        json={"new_schedule_id": s2.schedule_id, "confirmed": True},
    )
    assert r1.status_code == 200
    assert len(sent) == 4

    c1 = client.post(
        f"/api/appointments/{aid1}/cancel",
        headers=p_hdrs,
        json={"reason": "Plan changed", "confirmed": True},
    )
    assert c1.status_code == 200
    assert len(sent) == 6

    # Patient sees ONLY their own patient notifications, never doctor notifications
    my_res = client.get("/api/whatsapp/my-notifications", headers=p_hdrs)
    assert my_res.status_code == 200
    my_items = my_res.json()["data"]
    assert len(my_items) == 3
    assert all(i["recipient_type"] == "patient" and i["appointment_id"] == aid1 for i in my_items)

    # Staff logs in and books, reschedules, cancels for P102
    sent.clear()
    st_login = client.post("/api/auth/staff", json={"access_pin": get_settings().staff_access_pin})
    assert st_login.status_code == 200
    st_hdrs = {"Authorization": f"Bearer {st_login.json()['access_token']}"}

    with SessionMaker() as session:
        s3 = _find_available_slot(session)
        s4 = _find_available_slot(session, doctor_id=s3.doctor_id, exclude_slot_id=s3.schedule_id)

    b2 = client.post(
        "/api/appointments/book",
        headers=st_hdrs,
        json={"patient_id": "P102", "schedule_id": s3.schedule_id, "confirmed": True},
    )
    assert b2.status_code == 200
    aid2 = b2.json()["data"]["appointment_id"]
    assert len(sent) == 2

    r2 = client.post(
        f"/api/appointments/{aid2}/reschedule",
        headers=st_hdrs,
        json={"new_schedule_id": s4.schedule_id, "confirmed": True},
    )
    assert r2.status_code == 200
    assert len(sent) == 4

    c2 = client.post(
        f"/api/appointments/{aid2}/cancel",
        headers=st_hdrs,
        json={"reason": "Staff cancelled", "confirmed": True},
    )
    assert c2.status_code == 200
    assert len(sent) == 6


def test_missing_credentials_records_failed_without_rolling_back_booking(wa_env, monkeypatch: pytest.MonkeyPatch):
    """Scenario 9: Missing WhatsApp credentials records failed status without failing appointment booking."""
    SessionMaker = wa_env["SessionMaker"]
    empty_cfg = _wa_settings(whatsapp_enabled=True, whatsapp_access_token="", whatsapp_phone_number_id="")
    monkeypatch.setattr(whatsapp_service, "get_settings", lambda: empty_cfg)
    monkeypatch.setattr(whatsapp_service, "send_meta_template_message", _REAL_SEND_META)

    with SessionMaker() as session:
        slot = _find_available_slot(session)
        res = appointment_tools.book_appointment(
            session,
            patient_id="P103",
            schedule_id=slot.schedule_id,
            confirmed=True,
            is_admin=True,
        )
        assert res["ok"] is True
        appt_id = res["data"]["appointment_id"]
        rows = session.execute(
            select(WhatsAppNotification).where(WhatsAppNotification.appointment_id == appt_id)
        ).scalars().all()
        assert len(rows) == 2
        assert all(r.message_status == "failed" for r in rows)
        assert all("credentials are not configured" in (r.error_message or "") for r in rows)
