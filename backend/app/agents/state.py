"""LangGraph conversation state definition for the multi-agent hospital system."""

from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph.message import add_messages


RouteType = Literal[
    "doctor",
    "availability",
    "appointment",
    "patient",
    "hospital_info",
    "analytics",
    "clarify",
]


class HospitalAgentState(TypedDict, total=False):
    """Shared state passed between Supervisor and specialist nodes."""

    messages: Annotated[list[Any], add_messages]
    session_id: str
    user_query: str
    role: Literal["patient", "doctor", "staff"]
    verified_patient_id: str | None
    verified_patient_name: str | None
    verified_doctor_id: str | None
    verified_doctor_name: str | None

    # Active multi-turn conversational context
    active_doctor_id: str | None
    active_doctor_name: str | None
    active_department: str | None
    active_specialization: str | None
    active_date: str | None
    active_appointment_id: str | None
    last_suggested_slots: list[dict[str, Any]]
    pending_confirmation: dict[str, Any] | None

    # Routing & observability
    parsed_intent: dict[str, Any]
    route: RouteType
    tool_calls: list[dict[str, Any]]
    execution_trace: list[dict[str, str]]
    requires_confirmation: bool
    llm_provider: str
    final_response: str
