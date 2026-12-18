"""API router exports."""

from backend.app.api import admin, analytics, appointments, auth, chat, doctors, patients, voice

__all__ = ["admin", "analytics", "appointments", "auth", "chat", "doctors", "patients", "voice"]
