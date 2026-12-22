"""Meta WhatsApp Business Cloud API webhook, monitoring, and staff retry endpoints."""

import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database.connection import get_db
from backend.app.services.auth import AuthContext, require_auth, require_staff
from backend.app.services.whatsapp_service import (
    get_notification_summary_and_list,
    get_scoped_notifications,
    process_webhook_payload,
    retry_failed_notification,
    verify_webhook_signature,
)

router = APIRouter(prefix="/api/whatsapp", tags=["WhatsApp Notifications"])


@router.get("/webhook")
def verify_meta_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    """Handle Meta WhatsApp Cloud API webhook subscription verification."""
    settings = get_settings()
    expected_token = settings.whatsapp_verify_token.strip()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hub_verify_token is not None
        and hmac.compare_digest(hub_verify_token, expected_token)
        and hub_challenge is not None
    ):
        return PlainTextResponse(content=hub_challenge, status_code=status.HTTP_200_OK)

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="WhatsApp webhook verification failed.",
    )


@router.post("/webhook")
async def receive_meta_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    """Receive Meta WhatsApp Cloud API delivery status webhooks (sent, delivered, read, failed)."""
    settings = get_settings()
    raw_body = await request.body()

    if settings.whatsapp_app_secret.strip():
        if not verify_webhook_signature(raw_body, x_hub_signature_256, settings.whatsapp_app_secret.strip()):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid Meta webhook signature.",
            )

    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON webhook payload.",
        ) from exc

    result = process_webhook_payload(session, payload)
    return {"ok": True, **result}


@router.get("/notifications/summary")
def get_whatsapp_summary(
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return aggregate Patient and Doctor WhatsApp notification status counts (no PII)."""
    data = get_notification_summary_and_list(session, limit=1)
    return {"ok": True, "summary": data["summary"]}


@router.get("/my-notifications")
def list_my_whatsapp_notifications(
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(require_auth),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return notification statuses scoped strictly to the authenticated patient, doctor, or staff."""
    if auth.role == "patient" and auth.patient_id:
        items = get_scoped_notifications(
            session,
            recipient_type="patient",
            recipient_id=auth.patient_id,
            limit=limit,
        )
        return {"ok": True, "data": items}
    if auth.role == "doctor" and auth.doctor_id:
        items = get_scoped_notifications(
            session,
            recipient_type="doctor",
            recipient_id=auth.doctor_id,
            limit=limit,
        )
        return {"ok": True, "data": items}
    data = get_notification_summary_and_list(session, limit=limit)
    return {"ok": True, "data": data["notifications"]}


@router.get("/notifications")
def list_whatsapp_notifications(
    recipient_type: str | None = Query(default=None),
    message_status: str | None = Query(default=None),
    appointment_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    """List WhatsApp notification logs and status counts (staff-only)."""
    data = get_notification_summary_and_list(
        session,
        recipient_type=recipient_type,
        message_status=message_status,
        appointment_id=appointment_id,
        limit=limit,
    )
    return {"ok": True, "data": data}


@router.post("/notifications/{notification_id}/retry")
def retry_whatsapp_notification(
    notification_id: str,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retry a failed WhatsApp notification (authorized hospital staff only)."""
    ok, data, error_code = retry_failed_notification(session, notification_id)
    if not ok:
        if error_code == "NOTIFICATION_NOT_FOUND":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": error_code, "message": f"Notification '{notification_id}' not found."},
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": error_code or "RETRY_NOT_ALLOWED",
                "message": "Only failed notifications can be retried.",
            },
        )
    return {
        "ok": True,
        "data": data,
        "message": (
            f"Notification {notification_id} retried ({data['message_status']})."
            if data
            else "Retry completed."
        ),
    }
