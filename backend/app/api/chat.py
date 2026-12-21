"""LangGraph AI Hospital Assistant REST & SSE streaming endpoints."""

import asyncio
from functools import lru_cache
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.agents.graph import build_hospital_graph
from backend.app.database.connection import get_db, get_session_factory
from backend.app.schemas.api import ChatRequest, ChatResponse, ConversationHistoryResponse
from backend.app.services.auth import AuthContext, get_optional_auth
from backend.app.services.session_store import session_store
from backend.app.tools.appointment_tools import get_all_appointments
from backend.app.tools.doctor_tools import get_doctor_details, search_departments, search_doctors
from backend.app.tools.schedule_tools import get_available_slots

router = APIRouter(prefix="/api/chat", tags=["AI Assistant"])


@lru_cache(maxsize=1)
def get_compiled_graph():
    """Lazily compile the shared LangGraph workflow with MemorySaver checkpointer."""
    return build_hospital_graph(session_factory=get_session_factory(), with_checkpointer=True)


def _extract_structured_cards(
    session: Session,
    result: dict[str, Any],
    *,
    auth: AuthContext | None,
) -> dict[str, Any]:
    """Attach structured doctor/slot/appointment cards matching the turn's tool calls."""
    cards: dict[str, Any] = {}
    entities = result.get("parsed_intent", {}).get("entities", {})
    route = result.get("route")

    if route == "doctor":
        res = search_doctors(
            session,
            specialization=entities.get("specialization"),
            department=entities.get("department"),
            query=entities.get("doctor_name"),
        )
        if res["ok"] and res["data"]:
            cards["doctors"] = res["data"]
    elif route == "availability":
        doc_id = entities.get("doctor_id")
        if not doc_id and entities.get("doctor_name"):
            doc_res = get_doctor_details(session, doctor_name=entities.get("doctor_name"))
            if doc_res["ok"]:
                doc_id = doc_res["data"]["doctor_id"]
        res = get_available_slots(
            session,
            doctor_id=doc_id,
            department=entities.get("department"),
            specialization=entities.get("specialization"),
            schedule_date=entities.get("schedule_date"),
            start_date=entities.get("start_date"),
            end_date=entities.get("end_date"),
            start_time_after=entities.get("start_time_after"),
            start_time_before=entities.get("start_time_before"),
        )
        if res["ok"] and res["data"]:
            cards["slots"] = res["data"]
    elif route == "hospital_info":
        depts = search_departments(session)
        if depts["ok"]:
            cards["departments"] = depts["data"]
    elif route == "appointment" and auth is not None:
        if result.get("parsed_intent", {}).get("sub_intent") == "list_all":
            appts = get_all_appointments(
                session,
                status="Booked",
                doctor_id=auth.doctor_id if auth.role == "doctor" else None,
                is_admin=(auth.role == "staff"),
                requester_patient_id=auth.patient_id,
                requester_doctor_id=auth.doctor_id,
            )
            if appts["ok"]:
                cards["appointments"] = appts["data"][:8]
    return cards


def _build_graph_input(payload: ChatRequest, session_id: str, auth: AuthContext | None) -> dict[str, Any]:
    graph_input: dict[str, Any] = {
        "user_query": payload.message.strip(),
        "session_id": session_id,
        "role": auth.role if auth else "patient",
    }
    if auth and auth.patient_id:
        graph_input["verified_patient_id"] = auth.patient_id
        graph_input["verified_patient_name"] = auth.patient_name
    if auth and auth.doctor_id:
        graph_input["verified_doctor_id"] = auth.doctor_id
        graph_input["verified_doctor_name"] = auth.doctor_name
        graph_input["active_doctor_id"] = auth.doctor_id
        graph_input["active_doctor_name"] = auth.doctor_name
    return graph_input


@router.post("", response_model=ChatResponse)
def chat_turn(
    payload: ChatRequest,
    auth: AuthContext | None = Depends(get_optional_auth),
    session: Session = Depends(get_db),
) -> ChatResponse:
    """Execute one turn of the LangGraph multi-agent system and return structured output."""
    sid = session_store.ensure_session(payload.session_id)
    graph = get_compiled_graph()
    graph_input = _build_graph_input(payload, sid, auth)

    result = graph.invoke(graph_input, config={"configurable": {"thread_id": sid}})
    structured = _extract_structured_cards(session, result, auth=auth)

    session_store.append_turn(
        sid,
        user_message=payload.message.strip(),
        assistant_message=result["final_response"],
        route=result["route"],
        llm_provider=result.get("llm_provider", "deterministic_nlu"),
        execution_trace=result.get("execution_trace", []),
        tool_calls=result.get("tool_calls", []),
        requires_confirmation=bool(result.get("requires_confirmation", False)),
        pending_confirmation=result.get("pending_confirmation"),
        verified_patient_id=result.get("verified_patient_id"),
    )

    return ChatResponse(
        session_id=sid,
        route=result["route"],
        response=result["final_response"],
        llm_provider=result.get("llm_provider", "deterministic_nlu"),
        verified_patient_id=result.get("verified_patient_id"),
        requires_confirmation=bool(result.get("requires_confirmation", False)),
        pending_confirmation=result.get("pending_confirmation"),
        execution_trace=result.get("execution_trace", []),
        tool_calls=result.get("tool_calls", []),
        structured_data=structured,
    )


@router.post("/stream")
async def chat_stream(
    payload: ChatRequest,
    auth: AuthContext | None = Depends(get_optional_auth),
    session: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream real-time LangGraph execution steps, tool calls, and assistant response tokens via SSE."""
    sid = session_store.ensure_session(payload.session_id)
    graph = get_compiled_graph()
    graph_input = _build_graph_input(payload, sid, auth)

    async def event_generator():
        def _sse(event: str, data: dict[str, Any]) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"

        yield _sse("session", {"session_id": sid})
        yield _sse(
            "agent_step",
            {"agent": "supervisor_agent", "action": "Analyzing intent and extracting entities", "status": "running"},
        )

        result = await asyncio.to_thread(
            graph.invoke,
            graph_input,
            {"configurable": {"thread_id": sid}},
        )

        for step in result.get("execution_trace", []):
            yield _sse("agent_step", step)

        for tc in result.get("tool_calls", []):
            yield _sse("tool_call", tc)

        structured = _extract_structured_cards(session, result, auth=auth)

        # Stream response cleanly in word chunks for responsive UI rendering
        full_text = result["final_response"]
        words = full_text.split(" ")
        chunk_size = 4
        for idx in range(0, len(words), chunk_size):
            chunk = " ".join(words[idx : idx + chunk_size])
            if idx + chunk_size < len(words):
                chunk += " "
            yield _sse("token", {"text": chunk})
            await asyncio.sleep(0.015)

        session_store.append_turn(
            sid,
            user_message=payload.message.strip(),
            assistant_message=full_text,
            route=result["route"],
            llm_provider=result.get("llm_provider", "deterministic_nlu"),
            execution_trace=result.get("execution_trace", []),
            tool_calls=result.get("tool_calls", []),
            requires_confirmation=bool(result.get("requires_confirmation", False)),
            pending_confirmation=result.get("pending_confirmation"),
            verified_patient_id=result.get("verified_patient_id"),
        )

        yield _sse(
            "done",
            {
                "session_id": sid,
                "route": result["route"],
                "response": full_text,
                "llm_provider": result.get("llm_provider", "deterministic_nlu"),
                "verified_patient_id": result.get("verified_patient_id"),
                "requires_confirmation": bool(result.get("requires_confirmation", False)),
                "pending_confirmation": result.get("pending_confirmation"),
                "execution_trace": result.get("execution_trace", []),
                "tool_calls": result.get("tool_calls", []),
                "structured_data": structured,
            },
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/history/{session_id}", response_model=ConversationHistoryResponse)
def get_chat_history(session_id: str) -> ConversationHistoryResponse:
    """Retrieve stored conversation turns for a chat session."""
    if not session_id.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="session_id is required.")
    return ConversationHistoryResponse(
        session_id=session_id,
        messages=session_store.get_history(session_id),
    )


@router.delete("/history/{session_id}")
def clear_chat_history(session_id: str) -> dict[str, Any]:
    """Clear stored conversation turns for a chat session."""
    session_store.clear_session(session_id)
    return {"ok": True, "session_id": session_id, "cleared": True}
