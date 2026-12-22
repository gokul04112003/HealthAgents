"""Additive, non-destructive SQLite schema enhancements for auditability & safety.

Preserves all existing tables and rows in hospital.db. Only creates:
- `audit_logs` table (if not exists) to log appointment bookings, cancellations, and reschedules.
- Partial unique index `uq_appointments_active_schedule` preventing concurrent double-booking
  of the same `schedule_id` with `appointment_status = 'Booked'`.
- Non-unique lookup indexes for schedule dates and appointment foreign keys.
"""

from sqlalchemy import Engine, text

from backend.app.config import get_settings

MIGRATION_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        actor_type TEXT NOT NULL,
        actor_id TEXT,
        before_state TEXT,
        after_state TEXT,
        details TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS uq_appointments_active_schedule
    ON appointments(schedule_id)
    WHERE appointment_status = 'Booked'
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_doctor_schedule_date_status
    ON doctor_schedule(schedule_date, availability_status)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_appointments_patient_status
    ON appointments(patient_id, appointment_status)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_appointments_doctor_id
    ON appointments(doctor_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_doctors_department_id
    ON doctors(department_id)
    """,
    """
    CREATE TABLE IF NOT EXISTS specializations (
        specialization_id TEXT PRIMARY KEY,
        specialization_name TEXT NOT NULL UNIQUE,
        department_id TEXT,
        description TEXT,
        FOREIGN KEY (department_id) REFERENCES departments(department_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS staff_members (
        staff_id TEXT PRIMARY KEY,
        staff_name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        phone TEXT,
        department TEXT,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_members_email_lower
    ON staff_members(LOWER(email))
    """,
    """
    CREATE TABLE IF NOT EXISTS whatsapp_notifications (
        notification_id TEXT PRIMARY KEY,
        appointment_id TEXT NOT NULL,
        recipient_type TEXT NOT NULL,
        recipient_id TEXT NOT NULL,
        whatsapp_number TEXT NOT NULL,
        notification_type TEXT NOT NULL,
        message_status TEXT NOT NULL DEFAULT 'pending',
        meta_message_id TEXT,
        error_message TEXT,
        idempotency_key TEXT NOT NULL UNIQUE,
        template_name TEXT,
        template_params_json TEXT,
        retry_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
        updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
        FOREIGN KEY (appointment_id) REFERENCES appointments(appointment_id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_wa_notifications_appointment_id
    ON whatsapp_notifications(appointment_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_wa_notifications_recipient_status
    ON whatsapp_notifications(recipient_type, message_status)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_wa_notifications_meta_message_id
    ON whatsapp_notifications(meta_message_id)
    """,
]


def _ensure_column(conn, table_name: str, column_name: str, column_ddl: str) -> None:
    """Safely add a column to an existing SQLite or PostgreSQL table only if missing."""
    if conn.dialect.name == "sqlite":
        existing_cols = {
            row[1]
            for row in conn.execute(text(f"PRAGMA table_info({table_name})")).all()
        }
        if column_name not in existing_cols:
            conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_ddl}"))
    else:
        conn.execute(
            text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {column_name} {column_ddl}")
        )


def apply_additive_migrations(engine: Engine) -> None:
    """Apply idempotent, additive schema safety constraints without altering existing rows."""
    if engine.dialect.name != "sqlite":
        # Non-SQLite (e.g. PostgreSQL): ensure ORM tables and additive columns exist without seeding
        from backend.app.database.models import Base

        Base.metadata.create_all(bind=engine, checkfirst=True)
        with engine.begin() as conn:
            _ensure_column(conn, "doctors", "whatsapp_number", "TEXT")
            _ensure_column(conn, "doctors", "whatsapp_opt_in", "INTEGER NOT NULL DEFAULT 1")
            _ensure_column(conn, "patients", "whatsapp_number", "TEXT")
            _ensure_column(conn, "patients", "whatsapp_opt_in", "INTEGER NOT NULL DEFAULT 1")
            _ensure_column(conn, "patients", "status", "TEXT NOT NULL DEFAULT 'Active'")
            _ensure_column(conn, "patients", "block_reason", "TEXT")
            _ensure_column(conn, "patients", "blocked_at", "TEXT")
            _ensure_column(conn, "patients", "blocked_by", "TEXT")
            _ensure_column(conn, "patients", "deleted_at", "TEXT")
            _ensure_column(conn, "patients", "created_at", "TEXT")
        return

    with engine.begin() as conn:
        for stmt in MIGRATION_STATEMENTS:
            conn.execute(text(stmt))
        # Safely add WhatsApp contact & consent columns to doctors and patients if missing
        _ensure_column(conn, "doctors", "whatsapp_number", "TEXT")
        _ensure_column(conn, "doctors", "whatsapp_opt_in", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "patients", "whatsapp_number", "TEXT")
        _ensure_column(conn, "patients", "whatsapp_opt_in", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "patients", "status", "TEXT NOT NULL DEFAULT 'Active'")
        _ensure_column(conn, "patients", "block_reason", "TEXT")
        _ensure_column(conn, "patients", "blocked_at", "TEXT")
        _ensure_column(conn, "patients", "blocked_by", "TEXT")
        _ensure_column(conn, "patients", "deleted_at", "TEXT")
        _ensure_column(conn, "patients", "created_at", "TEXT")

        # Never auto-seed in production
        if get_settings().app_env.lower() == "production":
            return

        # Seed specializations catalog from existing doctors without altering existing rows (dev/test only)
        existing_specs = conn.execute(
            text(
                """
                SELECT DISTINCT specialization, department_id
                FROM doctors
                WHERE specialization IS NOT NULL AND TRIM(specialization) != ''
                ORDER BY doctor_id ASC
                """
            )
        ).all()
        for idx, (spec_name, dept_id) in enumerate(existing_specs, start=1):
            already = conn.execute(
                text("SELECT 1 FROM specializations WHERE LOWER(specialization_name) = LOWER(:name)"),
                {"name": spec_name.strip()},
            ).first()
            if not already:
                conn.execute(
                    text(
                        """
                        INSERT INTO specializations (specialization_id, specialization_name, department_id, description)
                        VALUES (:sid, :sname, :did, :desc)
                        """
                    ),
                    {
                        "sid": f"SPEC{idx:02d}",
                        "sname": spec_name.strip(),
                        "did": dept_id,
                        "desc": f"{spec_name.strip()} clinical specialty",
                    },
                )
