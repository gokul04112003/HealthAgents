"""Database package exports."""

from backend.app.database.connection import (
    build_engine,
    get_db,
    get_engine,
    get_session_factory,
    inspect_database_summary,
)
from backend.app.database.migrations import apply_additive_migrations
from backend.app.database.models import (
    Appointment,
    AuditLog,
    Base,
    Department,
    Doctor,
    DoctorSchedule,
    Patient,
    Specialization,
    StaffMember,
    WhatsAppNotification,
)

__all__ = [
    "Appointment",
    "AuditLog",
    "Base",
    "Department",
    "Doctor",
    "DoctorSchedule",
    "Patient",
    "Specialization",
    "StaffMember",
    "WhatsAppNotification",
    "apply_additive_migrations",
    "build_engine",
    "get_db",
    "get_engine",
    "get_session_factory",
    "inspect_database_summary",
]
