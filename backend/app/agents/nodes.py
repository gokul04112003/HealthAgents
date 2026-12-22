"""LangGraph agent nodes implementing Supervisor and 6 specialist agents."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy.orm import Session

from backend.app.agents.llm import ResilientHospitalLLM
from backend.app.agents.nlu import classify_intent, extract_entities
from backend.app.agents.state import HospitalAgentState
from backend.app.tools.admin_tools import create_bulk_schedule_slots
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
from backend.app.tools.knowledge_tools import answer_hospital_query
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


@dataclass
class GraphDependencies:
    """Runtime dependencies injected into LangGraph nodes."""

    session_factory: Callable[[], Session]
    llm: ResilientHospitalLLM
    now_provider: Callable[[], datetime]


def _synthesize_with_llm(
    llm: ResilientHospitalLLM,
    *,
    agent_name: str,
    user_query: str,
    tool_outputs: list[dict[str, Any]],
    fallback_text: str,
    requires_confirmation: bool = False,
) -> tuple[str, str]:
    """Use Gemini/OpenRouter to phrase a grounded reply when configured, else deterministic text."""
    if not llm.has_live_llm:
        return fallback_text, "deterministic_nlu"

    confirm_instruction = (
        "Confirmation IS required: clearly state the details from the verified summary and ask the user to reply 'yes' to confirm or 'no' to abort."
        if requires_confirmation
        else "Do NOT ask the user to reply 'yes' or 'no' to confirm—follow the verified summary exactly."
    )
    system_msg = SystemMessage(
        content=(
            f"You are the {agent_name} in a Hospital Appointment Management system. "
            "Answer the user's question concisely, accurately, and completely using ONLY the verified "
            "records and summary provided below. Always include the relevant names, IDs, dates, "
            "times, fees, and statuses from the verified data—do not ask the user if they want you "
            "to list records that were already retrieved. Never invent doctors, patients, slots, "
            "dates, IDs, or policies. " + confirm_instruction
        )
    )
    user_msg = HumanMessage(
        content=(
            f"User query: {user_query}\n\n"
            f"Verified summary:\n{fallback_text}\n\n"
            f"Verified tool data:\n{json.dumps(tool_outputs, indent=2, default=str)}"
        )
    )
    res = llm.invoke_with_fallback([system_msg, user_msg])
    if res is None or not res.content.strip():
        return fallback_text, "deterministic_nlu"
    return res.content.strip(), res.provider


def _resolve_booked_appointment_for_mutation(
    session: Session,
    *,
    entities: dict[str, Any],
    state: dict[str, Any],
    is_admin: bool,
    verified_pid: str | None,
    verified_did: str | None,
    caller_role: str,
    tool_calls: list[dict[str, Any]],
) -> tuple[str | None, str | None]:
    """Resolve a target Booked appointment_id from explicit ID or doctor/date/time filters."""
    explicit_aid = entities.get("appointment_id")
    if explicit_aid:
        return explicit_aid, None

    doc_id = entities.get("doctor_id")
    doc_name = entities.get("doctor_name")
    if not doc_id and doc_name:
        doc_res = get_doctor_details(session, doctor_name=doc_name)
        _record_tool(tool_calls, "get_doctor_details", {"doctor_name": doc_name}, doc_res)
        if doc_res["ok"]:
            doc_id = doc_res["data"]["doctor_id"]

    target_date = entities.get("schedule_date")
    pref_time = entities.get("preferred_time")
    target_pid = entities.get("patient_id") or verified_pid

    has_filters = bool(doc_id or doc_name or target_date or pref_time or entities.get("patient_id"))
    if not has_filters and state.get("active_appointment_id"):
        return state["active_appointment_id"], None

    if not is_admin and not verified_pid and not verified_did:
        return None, "Please verify your Patient ID and registered phone number or email first."

    lookup = get_all_appointments(
        session,
        status="Booked",
        doctor_id=verified_did if caller_role == "doctor" else doc_id,
        schedule_date=target_date,
        is_admin=is_admin,
        requester_patient_id=verified_pid,
        requester_doctor_id=verified_did if caller_role == "doctor" else None,
    )
    _record_tool(
        tool_calls,
        "get_all_appointments",
        {"status": "Booked", "doctor_id": doc_id, "schedule_date": target_date},
        lookup,
    )
    if not lookup["ok"]:
        return None, lookup["error"]["message"]

    matches = list(lookup["data"])
    if target_pid and entities.get("patient_id"):
        matches = [m for m in matches if m["patient_id"] == target_pid]
    if pref_time:
        matches = [m for m in matches if m["start_time"] == pref_time]

    if len(matches) == 1:
        return matches[0]["appointment_id"], None
    if len(matches) > 1:
        opts = "; ".join(
            f"{m['appointment_id']} ({m['patient_name']} with {m['doctor_name']} on {m['schedule_date']} {m['start_time']})"
            for m in matches[:5]
        )
        return None, f"Multiple booked appointments matched: {opts}. Please specify the exact Appointment ID."
    return None, "No active 'Booked' appointment matched those details."


def _record_tool(
    tool_calls: list[dict[str, Any]],
    name: str,
    args: dict[str, Any],
    result: dict[str, Any],
) -> None:
    tool_calls.append(
        {
            "tool": name,
            "args": args,
            "ok": result.get("ok"),
            "count": result.get("count"),
            "requires_confirmation": result.get("requires_confirmation", False),
            "error_code": result["error"]["code"] if result.get("error") else None,
        }
    )


def make_nodes(deps: GraphDependencies) -> dict[str, Callable[[HospitalAgentState], dict[str, Any]]]:
    """Create all LangGraph node callables bound to runtime dependencies."""

    def supervisor_node(state: HospitalAgentState) -> dict[str, Any]:
        query = state.get("user_query", "").strip()
        if not query and state.get("messages"):
            last_msg = state["messages"][-1]
            query = getattr(last_msg, "content", str(last_msg)).strip()

        now = deps.now_provider()
        entities = extract_entities(query, state=dict(state), now_override=now)
        intent = classify_intent(query, entities, state=dict(state))
        route = intent["route"]

        updates: dict[str, Any] = {
            "user_query": query,
            "parsed_intent": intent,
            "route": route,
            "tool_calls": [],
            "requires_confirmation": False,
            "execution_trace": [
                {
                    "agent": "supervisor_agent",
                    "action": f"Intent '{intent['sub_intent']}' -> route '{route}'",
                    "status": "routed",
                }
            ],
        }

        # Persist newly mentioned context entities into state
        if entities.get("doctor_id"):
            updates["active_doctor_id"] = entities["doctor_id"]
        if entities.get("doctor_name"):
            updates["active_doctor_name"] = entities["doctor_name"]
        if entities.get("department"):
            updates["active_department"] = entities["department"]
        if entities.get("specialization"):
            updates["active_specialization"] = entities["specialization"]
        if entities.get("schedule_date"):
            updates["active_date"] = entities["schedule_date"]
        if entities.get("appointment_id"):
            updates["active_appointment_id"] = entities["appointment_id"]

        return updates

    def doctor_node(state: HospitalAgentState) -> dict[str, Any]:
        intent = state.get("parsed_intent", {})
        entities = intent.get("entities", {})
        query = state.get("user_query", "")
        trace = list(state.get("execution_trace", []))
        tool_calls = list(state.get("tool_calls", []))
        updates: dict[str, Any] = {}

        with deps.session_factory() as session:
            doc_id = entities.get("doctor_id")
            doc_name = entities.get("doctor_name")
            dept = entities.get("department")
            spec = entities.get("specialization")

            if doc_id or doc_name:
                args = {"doctor_id": doc_id, "doctor_name": doc_name}
                res = get_doctor_details(session, **args)
                _record_tool(tool_calls, "get_doctor_details", args, res)
                if res["ok"]:
                    d = res["data"]
                    updates["active_doctor_id"] = d["doctor_id"]
                    updates["active_doctor_name"] = d["doctor_name"]
                    updates["active_department"] = d["department_name"]
                    fallback = (
                        f"{d['doctor_name']} ({d['doctor_id']}) — {d['specialization']} in "
                        f"{d['department_name']} ({d['qualification']}). "
                        f"Consultation fee: Rs. {d['consultation_fee']:.0f}. "
                        f"Available slots: {d['available_slots_count']}."
                    )
                else:
                    fallback = res["error"]["message"]
            elif spec or dept:
                args = {"specialization": spec, "department": dept}
                res = search_doctors(session, **args)
                _record_tool(tool_calls, "search_doctors", args, res)
                docs = res["data"] if res["ok"] else []
                if docs:
                    if len(docs) == 1:
                        updates["active_doctor_id"] = docs[0]["doctor_id"]
                        updates["active_doctor_name"] = docs[0]["doctor_name"]
                    updates["active_department"] = docs[0]["department_name"]
                    lines = [
                        f"- {d['doctor_name']} ({d['doctor_id']}): {d['specialization']} | "
                        f"{d['department_name']} | {d['qualification']} | Fee: Rs. {d['consultation_fee']:.0f}"
                        for d in docs
                    ]
                    header = f"Found {len(docs)} matching doctor(s):"
                    if entities.get("senior_hint"):
                        header += " (Note: seniority/years of experience are not stored in the database; showing qualifications from records.)"
                    fallback = header + "\n" + "\n".join(lines)
                else:
                    fallback = "No doctors matched that specialty or department in the hospital database."
            else:
                res = get_all_doctors(session)
                _record_tool(tool_calls, "get_all_doctors", {}, res)
                docs = res["data"] if res["ok"] else []
                lines = [
                    f"- {d['doctor_name']} ({d['doctor_id']}): {d['specialization']} ({d['department_name']}, "
                    f"{d['qualification']}, Fee: Rs. {d['consultation_fee']:.0f})"
                    for d in docs
                ]
                fallback = f"Hospital doctors ({len(docs)}):\n" + "\n".join(lines)

        text_out, provider = _synthesize_with_llm(
            deps.llm,
            agent_name="Doctor Agent",
            user_query=query,
            tool_outputs=tool_calls,
            fallback_text=fallback,
        )
        trace.append({"agent": "doctor_agent", "action": "Queried doctor directory", "status": "completed"})
        updates.update(
            {
                "tool_calls": tool_calls,
                "execution_trace": trace,
                "llm_provider": provider,
                "final_response": text_out,
                "messages": [AIMessage(content=text_out)],
            }
        )
        return updates

    def availability_node(state: HospitalAgentState) -> dict[str, Any]:
        intent = state.get("parsed_intent", {})
        entities = intent.get("entities", {})
        query = state.get("user_query", "")
        now = deps.now_provider()
        trace = list(state.get("execution_trace", []))
        tool_calls = list(state.get("tool_calls", []))
        updates: dict[str, Any] = {}

        with deps.session_factory() as session:
            doc_id = entities.get("doctor_id")
            doc_name = entities.get("doctor_name")
            if not doc_id and doc_name:
                doc_res = get_doctor_details(session, doctor_name=doc_name)
                _record_tool(tool_calls, "get_doctor_details", {"doctor_name": doc_name}, doc_res)
                if doc_res["ok"]:
                    doc_id = doc_res["data"]["doctor_id"]
                    updates["active_doctor_id"] = doc_id
                    updates["active_doctor_name"] = doc_res["data"]["doctor_name"]

            sched_date = entities.get("schedule_date")
            start_date = entities.get("start_date")
            end_date = entities.get("end_date")
            dept = entities.get("department")
            spec = entities.get("specialization")
            t_after = entities.get("start_time_after")
            t_before = entities.get("start_time_before")

            if sched_date and not doc_id and not entities.get("earliest"):
                args = {
                    "schedule_date": sched_date,
                    "department": dept,
                    "specialization": spec,
                    "start_time_after": t_after,
                    "start_time_before": t_before,
                }
                res = get_available_doctors_by_date(session, **args, now_override=now)
                _record_tool(tool_calls, "get_available_doctors_by_date", args, res)
                if not res["ok"]:
                    fallback = res["error"]["message"]
                elif res["count"] == 0:
                    fallback = (
                        f"No doctors have available slots on {sched_date}"
                        + (f" ({entities['time_label']})" if entities.get("time_label") else "")
                        + (f" in {dept}" if dept else "")
                        + ". Standard OPD consultation slots run between 09:00 and 12:30."
                    )
                else:
                    lines = [
                        f"- {d['doctor_name']} ({d['doctor_id']}, {d['department_name']}): "
                        + ", ".join(s["start_time"] for s in d["available_slots"])
                        for d in res["data"]
                    ]
                    fallback = f"Available doctors on {sched_date} ({res['count']}):\n" + "\n".join(lines)
            elif doc_id and "schedule" in query.lower() and not t_after and not t_before:
                args = {"doctor_id": doc_id, "schedule_date": sched_date, "include_booked": True}
                res = get_doctor_schedule(session, **args)
                _record_tool(tool_calls, "get_doctor_schedule", args, res)
                if not res["ok"]:
                    fallback = res["error"]["message"]
                elif res["count"] == 0:
                    fallback = f"No schedule slots found for {doc_id}" + (f" on {sched_date}." if sched_date else ".")
                else:
                    lines = [
                        f"- {s['schedule_date']} {s['start_time']}-{s['end_time']} [{s['availability_status']}] ({s['schedule_id']})"
                        for s in res["data"][:12]
                    ]
                    fallback = f"Schedule for {res['data'][0]['doctor_name']} ({res['count']} slot(s)):\n" + "\n".join(lines)
            else:
                args = {
                    "doctor_id": doc_id,
                    "department": dept,
                    "specialization": spec,
                    "schedule_date": sched_date,
                    "start_date": start_date,
                    "end_date": end_date,
                    "start_time_after": t_after,
                    "start_time_before": t_before,
                }
                res = get_available_slots(session, **args, now_override=now)
                _record_tool(tool_calls, "get_available_slots", args, res)
                if not res["ok"]:
                    fallback = res["error"]["message"]
                elif res["count"] == 0:
                    target_desc = []
                    if doc_name or doc_id:
                        target_desc.append(f"for {doc_name or doc_id}")
                    if dept:
                        target_desc.append(f"in {dept}")
                    if sched_date:
                        target_desc.append(f"on {sched_date}")
                    elif start_date and end_date:
                        target_desc.append(f"between {start_date} and {end_date}")
                    if entities.get("time_label"):
                        target_desc.append(f"({entities['time_label']})")
                    ctx = (" " + " ".join(target_desc)) if target_desc else ""
                    fallback = (
                        f"No available slots matched your criteria{ctx}. "
                        "Available hospital OPD slots are scheduled between 09:00 and 12:30."
                    )
                elif entities.get("earliest"):
                    earliest = res["data"][0]
                    updates["active_doctor_id"] = earliest["doctor_id"]
                    updates["active_doctor_name"] = earliest["doctor_name"]
                    fallback = (
                        f"Earliest available slot: {earliest['doctor_name']} ({earliest['specialization']}, "
                        f"{earliest['department_name']}) on {earliest['schedule_date']} from "
                        f"{earliest['start_time']} to {earliest['end_time']} (slot ID: {earliest['schedule_id']})."
                    )
                else:
                    by_doc: dict[str, list[dict[str, Any]]] = {}
                    for slot in res["data"]:
                        by_doc.setdefault(slot["doctor_id"], []).append(slot)
                    lines = []
                    for d_id, d_slots in by_doc.items():
                        sample = ", ".join(f"{s['schedule_date']} {s['start_time']}" for s in d_slots[:4])
                        extra = f" (+{len(d_slots) - 4} more)" if len(d_slots) > 4 else ""
                        lines.append(
                            f"- {d_slots[0]['doctor_name']} ({d_id}, {d_slots[0]['department_name']}): {sample}{extra}"
                        )
                    fallback = f"Found {res['count']} available slot(s) across {len(by_doc)} doctor(s):\n" + "\n".join(lines)

        text_out, provider = _synthesize_with_llm(
            deps.llm,
            agent_name="Availability Agent",
            user_query=query,
            tool_outputs=tool_calls,
            fallback_text=fallback,
        )
        trace.append({"agent": "availability_agent", "action": "Checked schedules and availability", "status": "completed"})
        updates.update(
            {
                "tool_calls": tool_calls,
                "execution_trace": trace,
                "llm_provider": provider,
                "final_response": text_out,
                "messages": [AIMessage(content=text_out)],
            }
        )
        return updates

    def patient_node(state: HospitalAgentState) -> dict[str, Any]:
        intent = state.get("parsed_intent", {})
        entities = intent.get("entities", {})
        sub_intent = intent.get("sub_intent", "appointments")
        query = state.get("user_query", "")
        now = deps.now_provider()
        trace = list(state.get("execution_trace", []))
        tool_calls = list(state.get("tool_calls", []))
        updates: dict[str, Any] = {}

        verified_pid = state.get("verified_patient_id")
        is_admin = state.get("role") == "staff"
        target_pid = entities.get("patient_id") or verified_pid
        phone = entities.get("phone")
        email = entities.get("email")

        with deps.session_factory() as session:
            # Handle inline or explicit patient identity verification
            if target_pid and (phone or email) and (not verified_pid or verified_pid != target_pid):
                v_args = {"patient_id": target_pid, "phone": phone, "email": email}
                v_res = verify_patient(session, **v_args)
                _record_tool(tool_calls, "verify_patient", v_args, v_res)
                if v_res["ok"]:
                    verified_pid = v_res["data"]["patient_id"]
                    updates["verified_patient_id"] = verified_pid
                    updates["verified_patient_name"] = v_res["data"]["patient_name"]
                else:
                    fallback = "Patient verification failed. Please check your Patient ID and registered phone or email."
                    text_out, provider = _synthesize_with_llm(
                        deps.llm,
                        agent_name="Patient Agent",
                        user_query=query,
                        tool_outputs=tool_calls,
                        fallback_text=fallback,
                    )
                    trace.append({"agent": "patient_agent", "action": "Verification failed", "status": "denied"})
                    return {
                        **updates,
                        "tool_calls": tool_calls,
                        "execution_trace": trace,
                        "llm_provider": provider,
                        "final_response": text_out,
                        "messages": [AIMessage(content=text_out)],
                    }

            if sub_intent == "verify":
                if verified_pid:
                    fallback = f"Identity verified for {updates.get('verified_patient_name') or state.get('verified_patient_name')} ({verified_pid}). How can I assist you today?"
                else:
                    fallback = "To verify your identity, please share your Patient ID (e.g., P101) along with your registered phone number or email."
            elif not target_pid or (not is_admin and verified_pid != target_pid):
                # Enforce privacy: if caller asks about another patient_id or isn't verified yet
                if target_pid and verified_pid and verified_pid != target_pid:
                    res = get_patient_details(
                        session,
                        patient_id=target_pid,
                        requester_patient_id=verified_pid,
                        is_admin=is_admin,
                    )
                    _record_tool(tool_calls, "get_patient_details", {"patient_id": target_pid}, res)
                    fallback = res["error"]["message"]
                else:
                    fallback = "For your privacy, please verify your Patient ID (e.g., P101) along with your registered phone number or email before viewing personal records or appointments."
            elif sub_intent == "profile":
                res = get_patient_details(
                    session,
                    patient_id=target_pid,
                    requester_patient_id=verified_pid,
                    is_admin=is_admin,
                )
                _record_tool(tool_calls, "get_patient_details", {"patient_id": target_pid}, res)
                if res["ok"]:
                    p = res["data"]
                    fallback = (
                        f"Patient Profile — {p['patient_name']} ({p['patient_id']}): "
                        f"Age {p['age']}, {p['gender']}, Phone: {p['phone']}, Email: {p['email']}."
                    )
                else:
                    fallback = res["error"]["message"]
            else:
                q_lower = query.lower()
                upcoming_only = any(w in q_lower for w in ("next", "upcoming", "future"))
                past_only = any(w in q_lower for w in ("previous", "past", "history", "earlier"))
                res = get_patient_appointments(
                    session,
                    patient_id=target_pid,
                    upcoming_only=upcoming_only and not past_only,
                    past_only=past_only and not upcoming_only,
                    requester_patient_id=verified_pid,
                    is_admin=is_admin,
                    now_override=now,
                )
                _record_tool(
                    tool_calls,
                    "get_patient_appointments",
                    {"patient_id": target_pid, "upcoming_only": upcoming_only, "past_only": past_only},
                    res,
                )
                if not res["ok"]:
                    fallback = res["error"]["message"]
                elif res["count"] == 0:
                    label = "upcoming " if upcoming_only else ("previous " if past_only else "")
                    fallback = f"You have no {label}appointments on record for patient {target_pid}."
                else:
                    appts = res["data"]
                    updates["active_appointment_id"] = appts[0]["appointment_id"]
                    if "next" in q_lower and upcoming_only:
                        a = appts[0]
                        fallback = (
                            f"Your next appointment is {a['appointment_id']} with {a['doctor_name']} "
                            f"({a['department_name']}) on {a['schedule_date']} at {a['start_time']}-{a['end_time']} "
                            f"[Status: {a['appointment_status']}]."
                        )
                    else:
                        lines = [
                            f"- {a['appointment_id']}: {a['doctor_name']} ({a['department_name']}) on "
                            f"{a['schedule_date']} {a['start_time']}-{a['end_time']} [{a['appointment_status']}]"
                            for a in appts
                        ]
                        fallback = f"Appointments for {target_pid} ({len(appts)}):\n" + "\n".join(lines)

        text_out, provider = _synthesize_with_llm(
            deps.llm,
            agent_name="Patient Agent",
            user_query=query,
            tool_outputs=tool_calls,
            fallback_text=fallback,
        )
        trace.append({"agent": "patient_agent", "action": f"Handled patient '{sub_intent}'", "status": "completed"})
        updates.update(
            {
                "tool_calls": tool_calls,
                "execution_trace": trace,
                "llm_provider": provider,
                "final_response": text_out,
                "messages": [AIMessage(content=text_out)],
            }
        )
        return updates

    def appointment_node(state: HospitalAgentState) -> dict[str, Any]:
        intent = state.get("parsed_intent", {})
        entities = intent.get("entities", {})
        sub_intent = intent.get("sub_intent", "book")
        query = state.get("user_query", "")
        now = deps.now_provider()
        trace = list(state.get("execution_trace", []))
        tool_calls = list(state.get("tool_calls", []))
        updates: dict[str, Any] = {}

        verified_pid = state.get("verified_patient_id")
        verified_did = state.get("verified_doctor_id")
        caller_role = state.get("role", "patient")
        is_admin = caller_role == "staff"
        pending = state.get("pending_confirmation")

        with deps.session_factory() as session:
            # Allow inline verification inside booking/cancel/reschedule requests
            if entities.get("patient_id") and (entities.get("phone") or entities.get("email")):
                v_res = verify_patient(
                    session,
                    patient_id=entities["patient_id"],
                    phone=entities.get("phone"),
                    email=entities.get("email"),
                )
                _record_tool(tool_calls, "verify_patient", {"patient_id": entities["patient_id"]}, v_res)
                if v_res["ok"]:
                    verified_pid = v_res["data"]["patient_id"]
                    updates["verified_patient_id"] = verified_pid
                    updates["verified_patient_name"] = v_res["data"]["patient_name"]

            if sub_intent == "reject_pending":
                updates["pending_confirmation"] = None
                updates["requires_confirmation"] = False
                fallback = "Okay, I cancelled that pending request. No changes were made to the database."
            elif sub_intent == "confirm_pending" and pending:
                op = pending.get("operation")
                if op == "book_appointment":
                    res = book_appointment(
                        session,
                        patient_id=pending["patient_id"],
                        schedule_id=pending["schedule_id"],
                        doctor_id=pending.get("doctor_id"),
                        reason=pending.get("reason"),
                        confirmed=True,
                        requester_patient_id=verified_pid,
                        is_admin=is_admin,
                        now_override=now,
                    )
                    _record_tool(tool_calls, "book_appointment", {"schedule_id": pending["schedule_id"], "confirmed": True}, res)
                    fallback = res["message"] if res["ok"] else res["error"]["message"]
                    if res["ok"]:
                        updates["active_appointment_id"] = res["data"]["appointment_id"]
                elif op == "cancel_appointment":
                    res = cancel_appointment(
                        session,
                        appointment_id=pending["appointment_id"],
                        reason=pending.get("cancellation_reason"),
                        confirmed=True,
                        requester_patient_id=verified_pid,
                        is_admin=is_admin,
                    )
                    _record_tool(tool_calls, "cancel_appointment", {"appointment_id": pending["appointment_id"], "confirmed": True}, res)
                    fallback = res["message"] if res["ok"] else res["error"]["message"]
                    if res["ok"]:
                        updates["active_appointment_id"] = None
                elif op == "reschedule_appointment":
                    res = reschedule_appointment(
                        session,
                        appointment_id=pending["appointment_id"],
                        new_schedule_id=pending["to_slot"]["schedule_id"],
                        reason=pending.get("reason"),
                        confirmed=True,
                        requester_patient_id=verified_pid,
                        is_admin=is_admin,
                        now_override=now,
                    )
                    _record_tool(tool_calls, "reschedule_appointment", {"appointment_id": pending["appointment_id"], "confirmed": True}, res)
                    fallback = res["message"] if res["ok"] else res["error"]["message"]
                elif op == "create_doctor_schedule":
                    windows = [(w[0], w[1]) for w in pending.get("time_windows", []) if len(w) == 2]
                    res = create_bulk_schedule_slots(
                        session,
                        doctor_id=pending["doctor_id"],
                        start_date=pending["start_date"],
                        end_date=pending["end_date"],
                        time_windows=windows,
                        actor_type="doctor" if caller_role == "doctor" else "staff",
                        actor_id=verified_did or "staff",
                    )
                    _record_tool(
                        tool_calls,
                        "create_bulk_schedule_slots",
                        {
                            "doctor_id": pending["doctor_id"],
                            "start_date": pending["start_date"],
                            "end_date": pending["end_date"],
                            "confirmed": True,
                        },
                        res,
                    )
                    if res["ok"]:
                        created = res["data"].get("created", [])
                        skipped = res["data"].get("skipped", [])
                        if created:
                            slot_preview = ", ".join(
                                f"{c['schedule_date']} {c['start_time']}-{c['end_time']}"
                                for c in created[:8]
                            )
                            more = f" (+{len(created) - 8} more)" if len(created) > 8 else ""
                            fallback = (
                                f"Created {len(created)} available schedule slot(s) for "
                                f"{pending.get('doctor_name', pending['doctor_id'])}: {slot_preview}{more}."
                            )
                        else:
                            fallback = (
                                f"No new slots created for {pending.get('doctor_name', pending['doctor_id'])} "
                                f"because all requested slots already exist ({len(skipped)} skipped)."
                            )
                    else:
                        fallback = res["error"]["message"]
                else:
                    fallback = "Unable to execute unknown pending operation."
                updates["pending_confirmation"] = None
                updates["requires_confirmation"] = False

            elif sub_intent == "create_doctor_schedule":
                if not is_admin and not (caller_role == "doctor" and verified_did):
                    fallback = "Only verified Doctors (for their own schedule) or Hospital Staff may create schedule slots. Please sign in as Doctor or Staff."
                else:
                    target_doc_id: str | None = None
                    target_doc_name: str | None = None
                    requested_doc_id = entities.get("doctor_id")
                    requested_doc_name = entities.get("doctor_name")

                    if caller_role == "doctor" and verified_did:
                        if requested_doc_id and requested_doc_id.upper() != verified_did.upper():
                            fallback = (
                                f"Authorization error: Doctor {verified_did} may only create schedule slots "
                                f"for their own Doctor ID ({verified_did}), not {requested_doc_id}."
                            )
                            target_doc_id = None
                        else:
                            target_doc_id = verified_did
                            target_doc_name = state.get("verified_doctor_name")
                    else:
                        target_doc_id = requested_doc_id or state.get("active_doctor_id")
                        if not target_doc_id and requested_doc_name:
                            doc_res = get_doctor_details(session, doctor_name=requested_doc_name)
                            _record_tool(tool_calls, "get_doctor_details", {"doctor_name": requested_doc_name}, doc_res)
                            if doc_res["ok"]:
                                target_doc_id = doc_res["data"]["doctor_id"]
                                target_doc_name = doc_res["data"]["doctor_name"]

                    if target_doc_id and not target_doc_name:
                        doc_res = get_doctor_details(session, doctor_id=target_doc_id)
                        _record_tool(tool_calls, "get_doctor_details", {"doctor_id": target_doc_id}, doc_res)
                        if doc_res["ok"]:
                            target_doc_name = doc_res["data"]["doctor_name"]

                    if not target_doc_id:
                        if caller_role != "doctor" or not requested_doc_id:
                            fallback = "Please specify which doctor should receive the new schedule slots."
                    else:
                        s_date = entities.get("start_date") or entities.get("schedule_date")
                        e_date = entities.get("end_date") or s_date
                        if not s_date:
                            fallback = (
                                f"Which date(s) would you like to open schedule slots for "
                                f"{target_doc_name or target_doc_id} (for example, tomorrow or 2026-12-20)?"
                            )
                        elif s_date < now.date().isoformat():
                            fallback = f"Cannot create schedule slots in the past ({s_date}). Today is {now.date().isoformat()}."
                        else:
                            pref_time = entities.get("preferred_time")
                            t_label = entities.get("time_label")
                            if pref_time:
                                hh, mm = map(int, pref_time.split(":"))
                                end_dt = datetime(2000, 1, 1, hh, mm) + timedelta(minutes=30)
                                windows = [[pref_time, end_dt.strftime("%H:%M")]]
                            elif t_label == "afternoon":
                                windows = [["14:00", "14:30"], ["15:00", "15:30"], ["16:00", "16:30"]]
                            elif t_label == "evening":
                                windows = [["17:00", "17:30"], ["18:00", "18:30"], ["19:00", "19:30"]]
                            else:
                                windows = [
                                    ["09:00", "09:30"],
                                    ["10:00", "10:30"],
                                    ["11:00", "11:30"],
                                    ["12:00", "12:30"],
                                ]

                            date_desc = s_date if s_date == e_date else f"{s_date} to {e_date}"
                            slot_desc = ", ".join(f"{w[0]}-{w[1]}" for w in windows)
                            updates["pending_confirmation"] = {
                                "operation": "create_doctor_schedule",
                                "doctor_id": target_doc_id,
                                "doctor_name": target_doc_name or target_doc_id,
                                "start_date": s_date,
                                "end_date": e_date,
                                "time_windows": windows,
                            }
                            updates["requires_confirmation"] = True
                            fallback = (
                                f"Please confirm creating schedule slots for {target_doc_name or target_doc_id} "
                                f"on {date_desc}: {slot_desc}. Reply 'yes' to confirm or 'no' to abort."
                            )

            elif sub_intent == "list_all":
                res = get_all_appointments(
                    session,
                    status="Booked" if "booked" in query.lower() else None,
                    doctor_id=verified_did if caller_role == "doctor" else entities.get("doctor_id"),
                    schedule_date=entities.get("schedule_date"),
                    is_admin=is_admin,
                    requester_patient_id=verified_pid,
                    requester_doctor_id=verified_did if caller_role == "doctor" else None,
                )
                _record_tool(
                    tool_calls,
                    "get_all_appointments",
                    {"is_admin": is_admin, "doctor_id": verified_did},
                    res,
                )
                if not res["ok"]:
                    fallback = res["error"]["message"]
                elif res["count"] == 0:
                    fallback = "No matching booked appointments found."
                else:
                    lines = [
                        f"- {a['appointment_id']}: {a['patient_name']} ({a['patient_id']}) with "
                        f"{a['doctor_name']} on {a['schedule_date']} {a['start_time']} [{a['appointment_status']}]"
                        for a in res["data"]
                    ]
                    fallback = f"Booked appointments ({res['count']}):\n" + "\n".join(lines)

            elif sub_intent == "cancel":
                aid, resolve_err = _resolve_booked_appointment_for_mutation(
                    session,
                    entities=entities,
                    state=dict(state),
                    is_admin=is_admin,
                    verified_pid=verified_pid,
                    verified_did=verified_did,
                    caller_role=caller_role,
                    tool_calls=tool_calls,
                )
                if resolve_err:
                    fallback = resolve_err
                elif not aid:
                    fallback = "Which appointment ID would you like to cancel (for example, A101)?"
                elif not is_admin and not verified_pid:
                    fallback = f"To cancel appointment {aid}, please verify your Patient ID and registered phone number or email first."
                else:
                    updates["active_appointment_id"] = aid
                    res = cancel_appointment(
                        session,
                        appointment_id=aid,
                        confirmed=False,
                        requester_patient_id=verified_pid,
                        is_admin=is_admin,
                    )
                    _record_tool(tool_calls, "cancel_appointment", {"appointment_id": aid, "confirmed": False}, res)
                    if res["ok"] and res.get("requires_confirmation"):
                        updates["pending_confirmation"] = res["confirmation_details"]
                        updates["requires_confirmation"] = True
                        fallback = f"{res['message']} Reply 'yes' to confirm or 'no' to abort."
                    else:
                        if not res["ok"] and res["error"]["code"] == "INVALID_STATUS":
                            updates["active_appointment_id"] = None
                        fallback = res["error"]["message"] if not res["ok"] else res["message"]

            elif sub_intent == "reschedule":
                aid, resolve_err = _resolve_booked_appointment_for_mutation(
                    session,
                    entities=entities,
                    state=dict(state),
                    is_admin=is_admin,
                    verified_pid=verified_pid,
                    verified_did=verified_did,
                    caller_role=caller_role,
                    tool_calls=tool_calls,
                )
                if resolve_err:
                    fallback = resolve_err
                elif not is_admin and not verified_pid:
                    fallback = "To reschedule your appointment, please verify your Patient ID and registered phone number or email first."
                else:
                    if aid:
                        updates["active_appointment_id"] = aid
                    if not aid:
                        fallback = "Please specify the Appointment ID you want to reschedule."
                    else:
                        new_sid = entities.get("schedule_id")
                        target_date = entities.get("schedule_date")
                        if new_sid:
                            res = reschedule_appointment(
                                session,
                                appointment_id=aid,
                                new_schedule_id=new_sid,
                                confirmed=False,
                                requester_patient_id=verified_pid,
                                is_admin=is_admin,
                                now_override=now,
                            )
                            _record_tool(tool_calls, "reschedule_appointment", {"appointment_id": aid, "new_schedule_id": new_sid}, res)
                            if res["ok"] and res.get("requires_confirmation"):
                                updates["pending_confirmation"] = res["confirmation_details"]
                                updates["requires_confirmation"] = True
                                fallback = f"{res['message']} Reply 'yes' to confirm or 'no' to abort."
                            else:
                                fallback = res["error"]["message"] if not res["ok"] else res["message"]
                        else:
                            slots_res = get_available_slots(
                                session,
                                doctor_id=entities.get("doctor_id"),
                                department=entities.get("department"),
                                schedule_date=target_date,
                                start_time_after=entities.get("start_time_after"),
                                start_time_before=entities.get("start_time_before"),
                                now_override=now,
                            )
                            _record_tool(tool_calls, "get_available_slots", {"schedule_date": target_date}, slots_res)
                            if slots_res["ok"] and slots_res["count"] > 0:
                                choices = "\n".join(
                                    f"- {s['schedule_id']}: {s['doctor_name']} on {s['schedule_date']} {s['start_time']}-{s['end_time']}"
                                    for s in slots_res["data"][:5]
                                )
                                fallback = (
                                    f"Available slots to reschedule {aid}"
                                    + (f" on {target_date}" if target_date else "")
                                    + f":\n{choices}\nPlease specify which slot ID you want."
                                )
                            else:
                                alt_res = get_available_slots(session, now_override=now)
                                _record_tool(tool_calls, "get_available_slots", {"fallback_all_upcoming": True}, alt_res)
                                alt_dates = sorted({s["schedule_date"] for s in alt_res["data"]}) if alt_res["ok"] else []
                                fallback = (
                                    f"No available slots were found"
                                    + (f" on {target_date}" if target_date else "")
                                    + f" for rescheduling {aid}. "
                                    + (f"Upcoming dates with available slots: {', '.join(alt_dates)}." if alt_dates else "")
                                )

            else:  # sub_intent == "book"
                sid = entities.get("schedule_id")
                target_pid = entities.get("patient_id") or verified_pid

                # Resolve doctor_id: prefer schedule_id prefix (e.g. D107_...) over stale active_doctor_id
                sid_doc_id = sid.split("_", 1)[0].strip().upper() if (sid and "_" in sid) else None
                doc_id = entities.get("doctor_id") or sid_doc_id or state.get("active_doctor_id")
                if not doc_id and entities.get("doctor_name"):
                    doc_res = get_doctor_details(session, doctor_name=entities["doctor_name"])
                    _record_tool(tool_calls, "get_doctor_details", {"doctor_name": entities["doctor_name"]}, doc_res)
                    if doc_res["ok"]:
                        doc_id = doc_res["data"]["doctor_id"]

                # Auto-resolve matching schedule_id when user specifies doctor/date/time without raw schedule_id
                pref_time = entities.get("preferred_time")
                pref_date = entities.get("schedule_date") or state.get("active_date")
                if not sid and (doc_id or pref_time or pref_date or entities.get("department") or entities.get("specialization")):
                    lookup_res = get_available_slots(
                        session,
                        doctor_id=doc_id,
                        department=entities.get("department") or state.get("active_department"),
                        specialization=entities.get("specialization") or state.get("active_specialization"),
                        schedule_date=pref_date,
                        now_override=now,
                    )
                    _record_tool(
                        tool_calls,
                        "get_available_slots",
                        {"doctor_id": doc_id, "schedule_date": pref_date, "preferred_time": pref_time},
                        lookup_res,
                    )
                    candidates = lookup_res["data"] if lookup_res["ok"] else []
                    if pref_time:
                        time_matched = [c for c in candidates if c["start_time"] == pref_time]
                        if len(time_matched) == 1:
                            sid = time_matched[0]["schedule_id"]
                        elif len(time_matched) > 1:
                            candidates = time_matched
                    elif len(candidates) == 1:
                        sid = candidates[0]["schedule_id"]

                    if not sid and candidates:
                        updates["last_suggested_slots"] = candidates[:6]

                if sid and is_admin and not target_pid:
                    slot_check = get_available_slots(
                        session,
                        doctor_id=doc_id,
                        now_override=now,
                    )
                    matched = [s for s in (slot_check["data"] if slot_check["ok"] else []) if s["schedule_id"] == sid]
                    if matched:
                        s_info = matched[0]
                        updates["last_suggested_slots"] = [s_info]
                        updates["active_doctor_id"] = s_info["doctor_id"]
                        _record_tool(tool_calls, "get_available_slots", {"schedule_id": sid}, {"ok": True, "count": 1, "data": [s_info]})
                        fallback = (
                            f"Slot {sid} with {s_info['doctor_name']} ({s_info['specialization']}) on "
                            f"{s_info['schedule_date']} ({s_info['start_time']}-{s_info['end_time']}) is available. "
                            "Which Patient ID (for example, P101) should I book this appointment for?"
                        )
                    else:
                        fallback = f"Slot {sid} is not available. Please choose another available slot."
                elif sid and target_pid and (is_admin or verified_pid == target_pid):
                    res = book_appointment(
                        session,
                        patient_id=target_pid,
                        schedule_id=sid,
                        doctor_id=doc_id,
                        reason=query,
                        confirmed=False,
                        requester_patient_id=verified_pid,
                        is_admin=is_admin,
                        now_override=now,
                    )
                    _record_tool(tool_calls, "book_appointment", {"patient_id": target_pid, "schedule_id": sid, "confirmed": False}, res)
                    if res["ok"] and res.get("requires_confirmation"):
                        updates["pending_confirmation"] = res["confirmation_details"]
                        updates["requires_confirmation"] = True
                        updates["last_suggested_slots"] = []
                        fallback = f"{res['message']} Reply 'yes' to confirm or 'no' to abort."
                    else:
                        fallback = res["error"]["message"] if not res["ok"] else res["message"]
                else:
                    # Guide user with real matching available slots + verification if needed
                    slots_res = get_available_slots(
                        session,
                        doctor_id=doc_id,
                        department=entities.get("department"),
                        specialization=entities.get("specialization"),
                        schedule_date=pref_date,
                        now_override=now,
                    )
                    _record_tool(
                        tool_calls,
                        "get_available_slots",
                        {"department": entities.get("department"), "specialization": entities.get("specialization")},
                        slots_res,
                    )
                    slot_lines = []
                    if slots_res["ok"] and slots_res["count"] > 0:
                        updates["last_suggested_slots"] = slots_res["data"][:6]
                        slot_lines = [
                            f"- {s['schedule_id']}: {s['doctor_name']} ({s['specialization']}) on {s['schedule_date']} {s['start_time']}-{s['end_time']}"
                            for s in slots_res["data"][:4]
                        ]
                    auth_prompt = (
                        ""
                        if (is_admin or verified_pid)
                        else "Please verify your Patient ID and registered phone/email, and "
                    )
                    if sid and is_admin and not target_pid:
                        fallback = (
                            f"Slot {sid} is available. Which Patient ID (for example, P101) "
                            "should I book this appointment for?"
                        )
                    elif slot_lines:
                        fallback = (
                            f"{auth_prompt}choose one of these available slots to book:\n"
                            + "\n".join(slot_lines)
                        )
                    else:
                        fallback = f"{auth_prompt}no available slots matched those filters. Please choose another date or specialist."

        text_out, provider = _synthesize_with_llm(
            deps.llm,
            agent_name="Appointment Agent",
            user_query=query,
            tool_outputs=tool_calls,
            fallback_text=fallback,
            requires_confirmation=bool(updates.get("requires_confirmation")),
        )
        trace.append({"agent": "appointment_agent", "action": f"Handled '{sub_intent}'", "status": "completed"})
        updates.update(
            {
                "tool_calls": tool_calls,
                "execution_trace": trace,
                "llm_provider": provider,
                "final_response": text_out,
                "messages": [AIMessage(content=text_out)],
            }
        )
        return updates

    def hospital_info_node(state: HospitalAgentState) -> dict[str, Any]:
        query = state.get("user_query", "")
        trace = list(state.get("execution_trace", []))
        tool_calls = list(state.get("tool_calls", []))

        with deps.session_factory() as session:
            res = answer_hospital_query(session, query=query)
            _record_tool(tool_calls, "answer_hospital_query", {"query": query}, res)

        parts: list[str] = []
        if res["ok"]:
            depts = res["data"].get("departments") or []
            matches = res["data"].get("knowledge_matches") or []
            if depts:
                parts.append(
                    "Available Hospital Departments:\n"
                    + "\n".join(f"- {d['department_name']} ({d['department_id']}): {d['description']} ({d['doctor_count']} doctor(s))" for d in depts)
                )
            if matches:
                for m in matches[:2]:
                    parts.append(f"[{m['section']} — {m['source']}]\n{m['content']}")
        fallback = "\n\n".join(parts) if parts else (
            "I could not find a policy document matching that exact topic. "
            "I can help with hospital departments, services, visiting hours, required documents, booking steps, and cancellation policies."
        )

        text_out, provider = _synthesize_with_llm(
            deps.llm,
            agent_name="Hospital Information Agent",
            user_query=query,
            tool_outputs=[res],
            fallback_text=fallback,
        )
        trace.append({"agent": "hospital_info_agent", "action": "Searched approved knowledge & departments", "status": "completed"})
        return {
            "tool_calls": tool_calls,
            "execution_trace": trace,
            "llm_provider": provider,
            "final_response": text_out,
            "messages": [AIMessage(content=text_out)],
        }

    def analytics_node(state: HospitalAgentState) -> dict[str, Any]:
        intent = state.get("parsed_intent", {})
        entities = intent.get("entities", {})
        query = state.get("user_query", "")
        trace = list(state.get("execution_trace", []))
        tool_calls = list(state.get("tool_calls", []))

        args = {
            "schedule_date": entities.get("schedule_date"),
            "month": entities.get("month"),
        }
        with deps.session_factory() as session:
            res = get_hospital_statistics(session, **args)
            _record_tool(tool_calls, "get_hospital_statistics", args, res)

        if not res["ok"]:
            fallback = res["error"]["message"]
        else:
            d = res["data"]
            s = d["summary"]
            dept_lines = ", ".join(
                f"{r['department_name']}: {r['doctor_count']} dr(s), {r['appointment_count']} appt(s)"
                for r in d["department_report"]
            )
            doc_lines = ", ".join(
                f"{r['doctor_name']}: {r['available_slots']}/{r['total_slots']} open"
                for r in d["doctor_availability"]
            )
            fallback = (
                f"Hospital Statistics — Total Appointments: {s['total_appointments']} "
                f"(By status: {s['appointments_by_status']}). "
                f"Schedule Slots: {s['available_schedule_slots']} available / {s['booked_schedule_slots']} booked "
                f"out of {s['total_schedule_slots']} total.\n"
                f"Daily breakdown: {d['daily_breakdown']}\n"
                f"Monthly breakdown: {d['monthly_breakdown']}\n"
                f"Departments: {dept_lines}\n"
                f"Doctor availability: {doc_lines}"
            )

        text_out, provider = _synthesize_with_llm(
            deps.llm,
            agent_name="Analytics Agent",
            user_query=query,
            tool_outputs=[res],
            fallback_text=fallback,
        )
        trace.append({"agent": "analytics_agent", "action": "Computed hospital statistics", "status": "completed"})
        return {
            "tool_calls": tool_calls,
            "execution_trace": trace,
            "llm_provider": provider,
            "final_response": text_out,
            "messages": [AIMessage(content=text_out)],
        }

    def clarify_node(state: HospitalAgentState) -> dict[str, Any]:
        trace = list(state.get("execution_trace", []))
        fallback = (
            "Could you clarify what you need help with? I can help you search doctors or departments, "
            "check doctor schedules and available slots, view your patient appointments (with verification), "
            "book/reschedule/cancel appointments, check hospital policies, or view appointment statistics."
        )
        trace.append({"agent": "supervisor_agent", "action": "Requested clarification", "status": "needs_input"})
        return {
            "execution_trace": trace,
            "llm_provider": "deterministic_nlu",
            "final_response": fallback,
            "messages": [AIMessage(content=fallback)],
        }

    return {
        "supervisor": supervisor_node,
        "doctor": doctor_node,
        "availability": availability_node,
        "patient": patient_node,
        "appointment": appointment_node,
        "hospital_info": hospital_info_node,
        "analytics": analytics_node,
        "clarify": clarify_node,
    }
