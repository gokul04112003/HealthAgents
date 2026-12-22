"""SQLAlchemy ORM models mapped 1:1 to the existing hospital.db schema.

NOTE: These models reflect the existing SQLite tables discovered during Phase 1
inspection. Do not call Base.metadata.create_all() against the production
hospital.db without explicit migration approval.
"""

from sqlalchemy import Float, ForeignKey, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for existing hospital.db ORM mappings."""


class Department(Base):
    """Hospital medical departments (`departments` table)."""

    __tablename__ = "departments"

    department_id: Mapped[str] = mapped_column(Text, primary_key=True)
    department_name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    doctors: Mapped[list["Doctor"]] = relationship("Doctor", back_populates="department")


class Doctor(Base):
    """Hospital physicians (`doctors` table)."""

    __tablename__ = "doctors"

    doctor_id: Mapped[str] = mapped_column(Text, primary_key=True)
    doctor_name: Mapped[str] = mapped_column(Text, nullable=False)
    specialization: Mapped[str] = mapped_column(Text, nullable=False)
    department_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("departments.department_id"), nullable=True
    )
    qualification: Mapped[str | None] = mapped_column(Text, nullable=True)
    consultation_fee: Mapped[float | None] = mapped_column(Float, nullable=True)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    whatsapp_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    whatsapp_opt_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))

    department: Mapped[Department | None] = relationship("Department", back_populates="doctors")
    schedules: Mapped[list["DoctorSchedule"]] = relationship(
        "DoctorSchedule", back_populates="doctor"
    )
    appointments: Mapped[list["Appointment"]] = relationship(
        "Appointment", back_populates="doctor"
    )


class Patient(Base):
    """Registered hospital patients (`patients` table)."""

    __tablename__ = "patients"

    patient_id: Mapped[str] = mapped_column(Text, primary_key=True)
    patient_name: Mapped[str] = mapped_column(Text, nullable=False)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    whatsapp_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    whatsapp_opt_in: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'Active'"))
    block_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    blocked_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    blocked_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str | None] = mapped_column(Text, nullable=True)

    appointments: Mapped[list["Appointment"]] = relationship(
        "Appointment", back_populates="patient"
    )


class DoctorSchedule(Base):
    """Doctor availability time slots (`doctor_schedule` table)."""

    __tablename__ = "doctor_schedule"
    __table_args__ = (
        UniqueConstraint("doctor_id", "schedule_date", "start_time"),
    )

    schedule_id: Mapped[str] = mapped_column(Text, primary_key=True)
    doctor_id: Mapped[str] = mapped_column(
        Text, ForeignKey("doctors.doctor_id"), nullable=False
    )
    schedule_date: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[str] = mapped_column(Text, nullable=False)
    end_time: Mapped[str] = mapped_column(Text, nullable=False)
    availability_status: Mapped[str | None] = mapped_column(
        Text, nullable=True, server_default=text("'Available'")
    )

    doctor: Mapped[Doctor] = relationship("Doctor", back_populates="schedules")
    appointments: Mapped[list["Appointment"]] = relationship(
        "Appointment", back_populates="schedule"
    )


class Appointment(Base):
    """Booked patient appointments (`appointments` table)."""

    __tablename__ = "appointments"

    appointment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        Text, ForeignKey("patients.patient_id"), nullable=False
    )
    doctor_id: Mapped[str] = mapped_column(
        Text, ForeignKey("doctors.doctor_id"), nullable=False
    )
    schedule_id: Mapped[str] = mapped_column(
        Text, ForeignKey("doctor_schedule.schedule_id"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    appointment_status: Mapped[str | None] = mapped_column(
        Text, nullable=True, server_default=text("'Booked'")
    )
    created_at: Mapped[str | None] = mapped_column(
        Text, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )

    patient: Mapped[Patient] = relationship("Patient", back_populates="appointments")
    doctor: Mapped[Doctor] = relationship("Doctor", back_populates="appointments")
    schedule: Mapped[DoctorSchedule] = relationship(
        "DoctorSchedule", back_populates="appointments"
    )


class AuditLog(Base):
    """Audit trail for appointment mutations (`audit_logs` additive table)."""

    __tablename__ = "audit_logs"

    audit_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[str] = mapped_column(Text, nullable=False)
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    before_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(strftime('%Y-%m-%d %H:%M:%S', 'now'))")
    )


class Specialization(Base):
    """Clinical specializations catalog (`specializations` additive table)."""

    __tablename__ = "specializations"

    specialization_id: Mapped[str] = mapped_column(Text, primary_key=True)
    specialization_name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    department_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("departments.department_id"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class StaffMember(Base):
    """Registered hospital staff accounts (`staff_members` additive table)."""

    __tablename__ = "staff_members"

    staff_id: Mapped[str] = mapped_column(Text, primary_key=True)
    staff_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    department: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(strftime('%Y-%m-%d %H:%M:%S', 'now'))")
    )


class WhatsAppNotification(Base):
    """WhatsApp Business Cloud API delivery tracking (`whatsapp_notifications` additive table)."""

    __tablename__ = "whatsapp_notifications"

    notification_id: Mapped[str] = mapped_column(Text, primary_key=True)
    appointment_id: Mapped[str] = mapped_column(
        Text, ForeignKey("appointments.appointment_id"), nullable=False
    )
    recipient_type: Mapped[str] = mapped_column(Text, nullable=False)
    recipient_id: Mapped[str] = mapped_column(Text, nullable=False)
    whatsapp_number: Mapped[str] = mapped_column(Text, nullable=False)
    notification_type: Mapped[str] = mapped_column(Text, nullable=False)
    message_status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    meta_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    template_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_params_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(strftime('%Y-%m-%d %H:%M:%S', 'now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(strftime('%Y-%m-%d %H:%M:%S', 'now'))")
    )
