"""Pydantic request and response schemas for FastAPI REST endpoints."""

from typing import Any, Literal
from pydantic import BaseModel, Field


class PatientVerifyRequest(BaseModel):
    patient_id: str = Field(..., min_length=2, max_length=32, examples=["P101"])
    phone: str | None = Field(default=None, max_length=32, examples=["9876500101"])
    email: str | None = Field(default=None, max_length=120, examples=["arun@example.com"])


class PatientRegisterRequest(BaseModel):
    patient_name: str = Field(..., min_length=2, max_length=120)
    age: int | None = Field(default=None, ge=0, le=130)
    gender: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=120)


class DoctorLoginRequest(BaseModel):
    doctor_id: str = Field(..., min_length=2, max_length=32, examples=["D102"])
    phone: str = Field(..., min_length=6, max_length=32, examples=["9000000102"])


class StaffRegisterRequest(BaseModel):
    staff_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    department: str | None = Field(default="Administration", max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    invite_pin: str = Field(..., min_length=4, max_length=128)


class StaffLoginRequest(BaseModel):
    access_pin: str | None = Field(default=None, min_length=4, max_length=128)
    identifier: str | None = Field(default=None, min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=6, max_length=128)


class StaffResetPasswordRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=120)
    invite_pin: str = Field(..., min_length=4, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    role: Literal["patient", "doctor", "staff"]
    patient_id: str | None = None
    patient_name: str | None = None
    doctor_id: str | None = None
    doctor_name: str | None = None
    staff_id: str | None = None
    staff_name: str | None = None
    expires_at: int


class BookAppointmentRequest(BaseModel):
    patient_id: str = Field(..., min_length=2, max_length=32)
    schedule_id: str = Field(..., min_length=5, max_length=80)
    doctor_id: str | None = Field(default=None, max_length=32)
    reason: str | None = Field(default="General consultation", max_length=300)
    confirmed: bool = False


class CancelAppointmentRequest(BaseModel):
    reason: str | None = Field(default="Cancelled by request", max_length=300)
    confirmed: bool = False


class RescheduleAppointmentRequest(BaseModel):
    new_schedule_id: str = Field(..., min_length=5, max_length=80)
    reason: str | None = Field(default=None, max_length=300)
    confirmed: bool = False


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)


class ChatResponse(BaseModel):
    session_id: str
    route: str
    response: str
    llm_provider: str
    verified_patient_id: str | None = None
    requires_confirmation: bool = False
    pending_confirmation: dict[str, Any] | None = None
    execution_trace: list[dict[str, str]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    structured_data: dict[str, Any] = Field(default_factory=dict)


class ConversationHistoryResponse(BaseModel):
    session_id: str
    messages: list[dict[str, Any]]


class DepartmentCreateRequest(BaseModel):
    department_name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    department_id: str | None = Field(default=None, max_length=32)


class DepartmentUpdateRequest(BaseModel):
    department_name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class SpecializationCreateRequest(BaseModel):
    specialization_name: str = Field(..., min_length=2, max_length=120)
    department_id: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=500)


class SpecializationUpdateRequest(BaseModel):
    specialization_name: str | None = Field(default=None, min_length=2, max_length=120)
    department_id: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=500)


class DoctorCreateRequest(BaseModel):
    doctor_name: str = Field(..., min_length=2, max_length=120)
    specialization: str = Field(..., min_length=2, max_length=120)
    department_id: str | None = Field(default=None, max_length=32)
    qualification: str | None = Field(default=None, max_length=120)
    consultation_fee: float | None = Field(default=None, ge=0)
    phone: str | None = Field(default=None, max_length=32)


class DoctorUpdateRequest(BaseModel):
    doctor_name: str | None = Field(default=None, min_length=2, max_length=120)
    specialization: str | None = Field(default=None, min_length=2, max_length=120)
    department_id: str | None = Field(default=None, max_length=32)
    qualification: str | None = Field(default=None, max_length=120)
    consultation_fee: float | None = Field(default=None, ge=0)
    phone: str | None = Field(default=None, max_length=32)


class ScheduleSlotCreateRequest(BaseModel):
    doctor_id: str = Field(..., min_length=2, max_length=32)
    schedule_date: str = Field(..., min_length=10, max_length=10)
    start_time: str = Field(..., min_length=5, max_length=5)
    end_time: str = Field(..., min_length=5, max_length=5)
    availability_status: Literal["Available", "Blocked"] = "Available"


class ScheduleBulkCreateRequest(BaseModel):
    doctor_id: str = Field(..., min_length=2, max_length=32)
    start_date: str = Field(..., min_length=10, max_length=10)
    end_date: str = Field(..., min_length=10, max_length=10)
    time_windows: list[list[str]] = Field(
        default_factory=lambda: [["09:00", "09:30"], ["10:00", "10:30"], ["11:00", "11:30"], ["12:00", "12:30"]]
    )


class ScheduleSlotUpdateRequest(BaseModel):
    start_time: str | None = Field(default=None, min_length=5, max_length=5)
    end_time: str | None = Field(default=None, min_length=5, max_length=5)
    availability_status: Literal["Available", "Blocked"] | None = None


class PatientCreateRequest(BaseModel):
    patient_name: str = Field(..., min_length=2, max_length=120)
    age: int | None = Field(default=None, ge=0, le=130)
    gender: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=120)
    whatsapp_number: str | None = Field(default=None, max_length=32)


class PatientUpdateRequest(BaseModel):
    patient_name: str | None = Field(default=None, min_length=2, max_length=120)
    age: int | None = Field(default=None, ge=0, le=130)
    gender: str | None = Field(default=None, max_length=32)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=120)
    whatsapp_number: str | None = Field(default=None, max_length=32)


class PatientBlockRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)
