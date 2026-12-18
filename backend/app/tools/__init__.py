"""Reusable database and analytics tools package."""

from backend.app.tools.analytics_tools import get_hospital_statistics
from backend.app.tools.appointment_tools import (
    book_appointment,
    cancel_appointment,
    get_all_appointments,
    reschedule_appointment,
)
from backend.app.tools.doctor_tools import (
    get_all_doctors,
    get_doctor_details,
    search_departments,
    search_doctors,
)
from backend.app.tools.knowledge_tools import (
    answer_hospital_query,
    hospital_document_search,
    hospital_faq_search,
)
from backend.app.tools.patient_tools import (
    get_patient_appointments,
    get_patient_details,
    verify_patient,
)
from backend.app.tools.schedule_tools import (
    get_available_doctors_by_date,
    get_available_slots,
    get_doctor_schedule,
)

__all__ = [
    "answer_hospital_query",
    "book_appointment",
    "cancel_appointment",
    "get_all_appointments",
    "get_all_doctors",
    "get_available_doctors_by_date",
    "get_available_slots",
    "get_doctor_details",
    "get_doctor_schedule",
    "get_hospital_statistics",
    "get_patient_appointments",
    "get_patient_details",
    "hospital_document_search",
    "hospital_faq_search",
    "reschedule_appointment",
    "search_departments",
    "search_doctors",
    "verify_patient",
]
