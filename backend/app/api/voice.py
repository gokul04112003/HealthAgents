"""Real-time bidirectional Voice-to-Voice Agent API backed by Gemini 4 Live + LangGraph."""

import asyncio
import base64
import contextlib
from datetime import datetime, timedelta
import json
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types

from backend.app.api.chat import get_compiled_graph
from backend.app.config import get_settings
from backend.app.database.connection import get_session_factory
from backend.app.services.auth import AuthContext, decode_session_token
from backend.app.services.session_store import session_store
from backend.app.tools.admin_tools import create_bulk_schedule_slots
from backend.app.tools.appointment_tools import book_appointment
from backend.app.tools.common import hospital_now
from backend.app.tools.doctor_tools import get_doctor_details, verify_doctor
from backend.app.tools.patient_tools import verify_patient
from backend.app.tools.schedule_tools import get_available_slots

router = APIRouter(prefix="/api/voice", tags=["Voice Agents"])

PRESET_VOICES = ["Aoede", "Kore", "Puck", "Charon", "Fenrir"]
VOICE_MODEL = "gemini-4-live"

_VOICE_SYSTEM_INSTRUCTION = """You are MedFlow Voice AI, the real-time voice coordinator for a Hospital Appointment Management system.
Speak clearly, warmly, and concisely in natural conversational sentences suitable for spoken audio (avoid markdown formatting, bullet symbols, or raw JSON).
CRITICAL GROUNDING RULES:
1. NEVER invent doctors, slots, dates, patient records, or booking confirmations. Always call a tool first.
2. To book an appointment:
   - First use `book_appointment_voice(..., confirmed=False)` (or `ask_hospital_agent`) to preview the exact slot and get `requires_confirmation: true`.
   - Read the doctor, date, and time aloud and ask the user to say yes to confirm.
   - ONLY AFTER the user confirms, call `book_appointment_voice(..., confirmed=True)` (or `ask_hospital_agent(query="yes")`) to actually save it to the database.
   - NEVER say an appointment is booked unless a tool returned `mutation_executed: true` and an `appointment_id`!
   - To cancel or reschedule an appointment: call `ask_hospital_agent` with the doctor, date, time, or Appointment ID first so it sets `pending_confirmation` (`requires_confirmation: true`), read the confirmation details aloud, and ONLY after the user says yes, call `ask_hospital_agent(query="yes")` to execute the cancellation or reschedule!
3. If the caller is a verified Doctor or Staff and asks to create/open/schedule appointment availability slots for tomorrow or another date (e.g. "schedule my appointments tomorrow" or "open my slots on 2026-12-20"):
   - Call `create_doctor_schedule_voice(..., confirmed=False)` (or `ask_hospital_agent`) first to preview the date and time slots and get confirmation.
   - Read the proposed slots aloud and ask them to say yes to confirm.
   - ONLY AFTER they confirm, call `create_doctor_schedule_voice(..., confirmed=True)` (or `ask_hospital_agent(query="yes")`) to create the rows in SQLite.
4. If the user asks "Did you book that?" or asks about their appointments, ALWAYS call `ask_hospital_agent(query="Show my appointments")` to verify in the real database.
5. Protect patient privacy strictly: never expose another patient's details."""

_TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="book_appointment_voice",
        description=(
            "Validate, preview (confirmed=false), or commit (confirmed=true) an appointment booking "
            "in the hospital SQLite database. Always call with confirmed=false first to ask the user, "
            "then call with confirmed=true after they say yes."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "doctor_name_or_id": {
                    "type": "string",
                    "description": "Doctor ID (e.g. D101) or name (e.g. Dr. Rajesh)",
                },
                "schedule_date": {
                    "type": "string",
                    "description": "Date in YYYY-MM-DD format (defaults to today if omitted)",
                },
                "start_time": {
                    "type": "string",
                    "description": "Slot start time in 24-hour HH:MM format (e.g. 11:00)",
                },
                "patient_id": {
                    "type": "string",
                    "description": "Optional Patient ID (e.g. P101) when Staff is booking for a patient",
                },
                "reason": {
                    "type": "string",
                    "description": "Consultation reason",
                },
                "confirmed": {
                    "type": "boolean",
                    "description": "False to validate and request confirmation; True only after user confirms.",
                },
            },
            "required": ["doctor_name_or_id", "start_time", "confirmed"],
        },
    ),
    types.FunctionDeclaration(
        name="ask_hospital_agent",
        description=(
            "Route any hospital question or action (doctor search, availability slots, "
            "patient appointments, rescheduling, cancelling, hospital policies, or statistics) "
            "to the multi-agent LangGraph hospital backend. Pass 'yes' or 'no' when confirming "
            "or declining a pending action."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language request or 'yes'/'no' confirmation.",
                }
            },
            "required": ["query"],
        },
    ),
    types.FunctionDeclaration(
        name="verify_patient_voice",
        description="Verify patient identity using Patient ID (e.g. P101) and registered phone number or email.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "patient_id": {"type": "string", "description": "Patient ID such as P101"},
                "phone": {"type": "string", "description": "10-digit registered phone number"},
                "email": {"type": "string", "description": "Registered email address"},
            },
            "required": ["patient_id"],
        },
    ),
    types.FunctionDeclaration(
        name="verify_doctor_voice",
        description="Verify doctor identity using Doctor ID (e.g. D102) and registered phone number.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "doctor_id": {"type": "string", "description": "Doctor ID such as D102"},
                "phone": {"type": "string", "description": "10-digit registered phone number"},
            },
            "required": ["doctor_id", "phone"],
        },
    ),
    types.FunctionDeclaration(
        name="create_doctor_schedule_voice",
        description=(
            "Create available consultation schedule slots in doctor_schedule for an authenticated Doctor "
            "(for their own ID) or Staff (for any doctor) on tomorrow or a specific YYYY-MM-DD date/range. "
            "Always call confirmed=false first to ask the speaker to confirm, then confirmed=true after they say yes."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "schedule_date": {
                    "type": "string",
                    "description": "Start date in YYYY-MM-DD format (or 'today'/'tomorrow')",
                },
                "end_date": {
                    "type": "string",
                    "description": "Optional end date in YYYY-MM-DD format for multi-day ranges",
                },
                "start_time": {
                    "type": "string",
                    "description": "Optional single start time in HH:MM 24h format (creates 30-min slot); omit for full OPD day (09:00-12:30)",
                },
                "doctor_name_or_id": {
                    "type": "string",
                    "description": "Doctor ID or name (optional when already signed in as Doctor)",
                },
                "confirmed": {
                    "type": "boolean",
                    "description": "False to preview and ask confirmation; True only after user confirms.",
                },
            },
            "required": ["schedule_date", "confirmed"],
        },
    ),
]


def _resolve_ws_auth(token: str | None) -> AuthContext | None:
    if not token or not token.strip():
        return None
    try:
        return decode_session_token(token.strip())
    except Exception:
        return None


@router.get("/status")
def voice_status() -> dict[str, Any]:
    """Return non-secret Voice-to-Voice capability status and preset voice options."""
    settings = get_settings()
    return {
        "gemini_live_configured": bool(settings.gemini_api_key.strip()),
        "model": VOICE_MODEL,
        "input_audio_format": "audio/pcm;rate=16000",
        "output_audio_format": "audio/pcm;rate=24000",
        "preset_voices": PRESET_VOICES,
        "browser_speech_fallback": True,
    }


@router.websocket("/ws")
async def voice_agent_ws(
    websocket: WebSocket,
    session_id: str | None = Query(default=None),
    token: str | None = Query(default=None),
    voice: str = Query(default="Aoede"),
) -> None:
    """Bidirectional audio/text WebSocket bridging browser audio to Gemini 4 Live + LangGraph."""
    await websocket.accept()
    settings = get_settings()
    sid = session_store.ensure_session(session_id)
    auth = _resolve_ws_auth(token)
    voice_name = voice if voice in PRESET_VOICES else "Aoede"

    if not settings.gemini_api_key.strip():
        await websocket.send_json(
            {
                "type": "error",
                "code": "GEMINI_API_KEY_MISSING",
                "message": "GEMINI_API_KEY is not configured. Use Browser Voice Fallback mode.",
            }
        )
        await websocket.close(code=1008)
        return

    voice_state: dict[str, Any] = {
        "role": auth.role if auth else "patient",
        "verified_patient_id": auth.patient_id if auth else None,
        "verified_patient_name": auth.patient_name if auth else None,
        "verified_doctor_id": auth.doctor_id if auth else None,
        "verified_doctor_name": auth.doctor_name if auth else None,
    }

    today_str = hospital_now().date().isoformat()
    if voice_state["verified_doctor_id"]:
        auth_hint = (
            f"Current caller is authenticated as Doctor {voice_state['verified_doctor_name']} "
            f"({voice_state['verified_doctor_id']}). Today's date is {today_str}. "
            "When they ask to schedule or open their appointments/slots for tomorrow or any date, "
            "use create_doctor_schedule_voice (confirmed=false first, then confirmed=true on yes)."
        )
    elif voice_state["verified_patient_id"]:
        auth_hint = (
            f"Current caller is already authenticated as Patient {voice_state['verified_patient_id']} "
            f"({voice_state['verified_patient_name']}). Today's date is {today_str}."
        )
    else:
        auth_hint = f"Current caller role is '{voice_state['role']}'. Today's date is {today_str}."

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1beta"},
    )
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
            )
        ),
        system_instruction=types.Content(
            parts=[types.Part(text=f"{_VOICE_SYSTEM_INSTRUCTION}\n\nSESSION CONTEXT: {auth_hint}")]
        ),
        tools=[types.Tool(function_declarations=_TOOL_DECLARATIONS)],
    )

    graph = get_compiled_graph()

    async def _run_tool_call(fc_name: str, fc_args: dict[str, Any]) -> dict[str, Any]:
        if fc_name == "verify_patient_voice":
            pid = str(fc_args.get("patient_id", "")).strip().upper()
            phone = fc_args.get("phone")
            email = fc_args.get("email")

            def _do_verify():
                with get_session_factory()() as db_sess:
                    return verify_patient(db_sess, patient_id=pid, phone=phone, email=email)

            res = await asyncio.to_thread(_do_verify)
            await websocket.send_json(
                {
                    "type": "tool_call",
                    "tool": "verify_patient",
                    "ok": res.get("ok"),
                    "error_code": res["error"]["code"] if res.get("error") else None,
                }
            )
            if res.get("ok"):
                voice_state["verified_patient_id"] = res["data"]["patient_id"]
                voice_state["verified_patient_name"] = res["data"]["patient_name"]
                await websocket.send_json(
                    {
                        "type": "status",
                        "verified_patient_id": voice_state["verified_patient_id"],
                        "verified_patient_name": voice_state["verified_patient_name"],
                    }
                )
            return res

        if fc_name == "book_appointment_voice":
            doc_ref = str(fc_args.get("doctor_name_or_id", "")).strip()
            sched_date = str(fc_args.get("schedule_date") or hospital_now().date().isoformat()).strip()
            start_time = str(fc_args.get("start_time", "")).strip()
            reason = str(fc_args.get("reason") or "Voice consultation").strip()
            confirmed = bool(fc_args.get("confirmed", False))

            def _do_book():
                with get_session_factory()() as db_sess:
                    if not voice_state["verified_patient_id"] and voice_state["role"] != "staff":
                        return {
                            "ok": False,
                            "mutation_executed": False,
                            "error": {
                                "code": "UNAUTHORIZED",
                                "message": "Please verify your Patient ID and registered phone/email before booking.",
                            },
                        }
                    is_id = doc_ref.upper().startswith("D") and doc_ref[1:].isdigit()
                    doc_res = get_doctor_details(
                        db_sess,
                        doctor_id=doc_ref.upper() if is_id else None,
                        doctor_name=None if is_id else doc_ref,
                    )
                    if not doc_res["ok"]:
                        return {**doc_res, "mutation_executed": False}
                    doc = doc_res["data"]

                    slots_res = get_available_slots(
                        db_sess,
                        doctor_id=doc["doctor_id"],
                        schedule_date=sched_date,
                    )
                    if not slots_res["ok"]:
                        return {**slots_res, "mutation_executed": False}

                    matched = [s for s in slots_res["data"] if s["start_time"] == start_time]
                    if not matched:
                        avail_times = [s["start_time"] for s in slots_res["data"]]
                        return {
                            "ok": False,
                            "mutation_executed": False,
                            "error": {
                                "code": "SLOT_NOT_AVAILABLE",
                                "message": (
                                    f"No open slot at {start_time} for {doc['doctor_name']} on {sched_date}. "
                                    f"Available times: {', '.join(avail_times) if avail_times else 'none'}."
                                ),
                            },
                        }

                    explicit_pid = str(fc_args.get("patient_id") or "").strip().upper()
                    target_pid = explicit_pid or voice_state["verified_patient_id"] or "P101"
                    book_res = book_appointment(
                        db_sess,
                        patient_id=target_pid,
                        schedule_id=matched[0]["schedule_id"],
                        doctor_id=doc["doctor_id"],
                        reason=reason,
                        confirmed=confirmed,
                        requester_patient_id=voice_state["verified_patient_id"],
                        is_admin=(voice_state["role"] == "staff"),
                    )
                    book_res["mutation_executed"] = bool(book_res.get("ok") and book_res.get("executed"))
                    if book_res["mutation_executed"] and book_res.get("data"):
                        book_res["appointment_id"] = book_res["data"]["appointment_id"]
                    return book_res

            res = await asyncio.to_thread(_do_book)
            await websocket.send_json(
                {
                    "type": "agent_step",
                    "agent": "appointment_agent",
                    "action": f"book_appointment(confirmed={confirmed})",
                    "status": "completed" if res.get("ok") else "failed",
                }
            )
            await websocket.send_json(
                {
                    "type": "tool_call",
                    "tool": "book_appointment",
                    "ok": res.get("ok"),
                    "requires_confirmation": res.get("requires_confirmation", False),
                    "error_code": res["error"]["code"] if res.get("error") else None,
                }
            )
            if res.get("requires_confirmation"):
                await websocket.send_json(
                    {
                        "type": "confirmation_required",
                        "pending_confirmation": res.get("confirmation_details"),
                        "message": res.get("message"),
                    }
                )
            if res.get("mutation_executed"):
                await websocket.send_json(
                    {
                        "type": "mutation_executed",
                        "operation": "book_appointment",
                        "appointment_id": res.get("appointment_id"),
                        "data": res.get("data"),
                        "message": res.get("message"),
                    }
                )
            return res

        if fc_name == "verify_doctor_voice":
            did = str(fc_args.get("doctor_id", "")).strip().upper()
            phone = str(fc_args.get("phone", "")).strip()

            def _do_verify_doc():
                with get_session_factory()() as db_sess:
                    return verify_doctor(db_sess, doctor_id=did, phone=phone)

            res = await asyncio.to_thread(_do_verify_doc)
            await websocket.send_json(
                {
                    "type": "tool_call",
                    "tool": "verify_doctor",
                    "ok": res.get("ok"),
                    "error_code": res["error"]["code"] if res.get("error") else None,
                }
            )
            if res.get("ok"):
                voice_state["role"] = "doctor"
                voice_state["verified_doctor_id"] = res["data"]["doctor_id"]
                voice_state["verified_doctor_name"] = res["data"]["doctor_name"]
                await websocket.send_json(
                    {
                        "type": "status",
                        "verified_doctor_id": voice_state["verified_doctor_id"],
                        "verified_doctor_name": voice_state["verified_doctor_name"],
                    }
                )
            return res

        if fc_name == "create_doctor_schedule_voice":
            raw_sdate = str(fc_args.get("schedule_date") or "").strip()
            raw_edate = str(fc_args.get("end_date") or "").strip()
            start_time = str(fc_args.get("start_time") or "").strip()
            doc_ref = str(fc_args.get("doctor_name_or_id") or "").strip()
            confirmed = bool(fc_args.get("confirmed", False))

            today_d = hospital_now().date()

            def _norm_voice_date(val: str) -> str:
                low = val.lower()
                if low == "today":
                    return today_d.isoformat()
                if low == "tomorrow":
                    return (today_d + timedelta(days=1)).isoformat()
                return val

            s_date = _norm_voice_date(raw_sdate) or (today_d + timedelta(days=1)).isoformat()
            e_date = _norm_voice_date(raw_edate) or s_date

            def _do_create_schedule():
                with get_session_factory()() as db_sess:
                    role = voice_state["role"]
                    did = voice_state["verified_doctor_id"]
                    dname = voice_state["verified_doctor_name"]
                    if role != "staff" and not did:
                        return {
                            "ok": False,
                            "mutation_executed": False,
                            "error": {
                                "code": "UNAUTHORIZED",
                                "message": "Please sign in as a Doctor or Hospital Staff before creating schedule slots.",
                            },
                        }

                    target_did = did
                    target_dname = dname
                    if doc_ref:
                        is_id = doc_ref.upper().startswith("D") and doc_ref[1:].isdigit()
                        doc_res = get_doctor_details(
                            db_sess,
                            doctor_id=doc_ref.upper() if is_id else None,
                            doctor_name=None if is_id else doc_ref,
                        )
                        if not doc_res["ok"]:
                            return {**doc_res, "mutation_executed": False}
                        if role == "doctor" and did and doc_res["data"]["doctor_id"] != did:
                            return {
                                "ok": False,
                                "mutation_executed": False,
                                "error": {
                                    "code": "UNAUTHORIZED",
                                    "message": f"Doctor {did} may only create schedule slots for their own Doctor ID.",
                                },
                            }
                        target_did = doc_res["data"]["doctor_id"]
                        target_dname = doc_res["data"]["doctor_name"]

                    if not target_did:
                        return {
                            "ok": False,
                            "mutation_executed": False,
                            "error": {"code": "MISSING_DOCTOR", "message": "Please specify which doctor to schedule."},
                        }

                    if start_time:
                        hh, mm = map(int, start_time.split(":"))
                        end_dt = datetime(2000, 1, 1, hh, mm) + timedelta(minutes=30)
                        windows = [(start_time, end_dt.strftime("%H:%M"))]
                    else:
                        windows = [
                            ("09:00", "09:30"),
                            ("10:00", "10:30"),
                            ("11:00", "11:30"),
                            ("12:00", "12:30"),
                        ]

                    if not confirmed:
                        slot_desc = ", ".join(f"{w[0]}-{w[1]}" for w in windows)
                        d_label = s_date if s_date == e_date else f"{s_date} to {e_date}"
                        return {
                            "ok": True,
                            "executed": False,
                            "mutation_executed": False,
                            "requires_confirmation": True,
                            "confirmation_details": {
                                "operation": "create_doctor_schedule",
                                "doctor_id": target_did,
                                "doctor_name": target_dname or target_did,
                                "start_date": s_date,
                                "end_date": e_date,
                                "time_windows": windows,
                            },
                            "message": f"Confirm creating OPD slots for {target_dname or target_did} on {d_label}: {slot_desc}.",
                        }

                    res = create_bulk_schedule_slots(
                        db_sess,
                        doctor_id=target_did,
                        start_date=s_date,
                        end_date=e_date,
                        time_windows=windows,
                        actor_type="doctor" if role == "doctor" else "staff",
                        actor_id=did or "staff",
                    )
                    res["mutation_executed"] = bool(res.get("ok"))
                    return res

            res = await asyncio.to_thread(_do_create_schedule)
            await websocket.send_json(
                {
                    "type": "agent_step",
                    "agent": "appointment_agent",
                    "action": f"create_schedule(confirmed={confirmed})",
                    "status": "completed" if res.get("ok") else "failed",
                }
            )
            await websocket.send_json(
                {
                    "type": "tool_call",
                    "tool": "create_bulk_schedule_slots",
                    "ok": res.get("ok"),
                    "requires_confirmation": res.get("requires_confirmation", False),
                    "error_code": res["error"]["code"] if res.get("error") else None,
                }
            )
            if res.get("requires_confirmation"):
                await websocket.send_json(
                    {
                        "type": "confirmation_required",
                        "pending_confirmation": res.get("confirmation_details"),
                        "message": res.get("message"),
                    }
                )
            if res.get("mutation_executed"):
                await websocket.send_json(
                    {
                        "type": "mutation_executed",
                        "operation": "create_doctor_schedule",
                        "appointment_id": None,
                        "data": res.get("data"),
                        "message": res.get("message"),
                    }
                )
            return res

        # Default: route through LangGraph Multi-Agent Orchestrator
        query_text = str(fc_args.get("query", "")).strip()
        graph_input: dict[str, Any] = {
            "user_query": query_text,
            "session_id": sid,
            "role": voice_state["role"],
        }
        if voice_state["verified_patient_id"]:
            graph_input["verified_patient_id"] = voice_state["verified_patient_id"]
            graph_input["verified_patient_name"] = voice_state["verified_patient_name"]
        if voice_state["verified_doctor_id"]:
            graph_input["verified_doctor_id"] = voice_state["verified_doctor_id"]
            graph_input["verified_doctor_name"] = voice_state["verified_doctor_name"]
            graph_input["active_doctor_id"] = voice_state["verified_doctor_id"]
            graph_input["active_doctor_name"] = voice_state["verified_doctor_name"]

        result = await asyncio.to_thread(
            graph.invoke,
            graph_input,
            {"configurable": {"thread_id": sid}},
        )

        for step in result.get("execution_trace", []):
            await websocket.send_json({"type": "agent_step", **step})
        for tc in result.get("tool_calls", []):
            await websocket.send_json({"type": "tool_call", **tc})

        if result.get("verified_patient_id"):
            voice_state["verified_patient_id"] = result["verified_patient_id"]
            voice_state["verified_patient_name"] = result.get("verified_patient_name")

        if result.get("requires_confirmation"):
            await websocket.send_json(
                {
                    "type": "confirmation_required",
                    "pending_confirmation": result.get("pending_confirmation"),
                    "message": result.get("final_response"),
                }
            )

        executed_mutation = any(
            tc.get("tool")
            in (
                "book_appointment",
                "cancel_appointment",
                "reschedule_appointment",
                "create_bulk_schedule_slots",
                "create_schedule_slot",
            )
            and tc.get("ok") is True
            and tc.get("args", {}).get("confirmed") is True
            for tc in result.get("tool_calls", [])
        )
        if executed_mutation:
            await websocket.send_json(
                {
                    "type": "mutation_executed",
                    "operation": result.get("parsed_intent", {}).get("sub_intent", "appointment"),
                    "appointment_id": result.get("active_appointment_id"),
                    "message": result.get("final_response"),
                }
            )

        session_store.append_turn(
            sid,
            user_message=f"[Voice] {query_text}",
            assistant_message=result["final_response"],
            route=result["route"],
            llm_provider=f"gemini-4-live/{result.get('llm_provider', 'langgraph')}",
            execution_trace=result.get("execution_trace", []),
            tool_calls=result.get("tool_calls", []),
            requires_confirmation=bool(result.get("requires_confirmation", False)),
            pending_confirmation=result.get("pending_confirmation"),
            verified_patient_id=result.get("verified_patient_id"),
        )

        return {
            "route": result["route"],
            "response": result["final_response"],
            "mutation_executed": executed_mutation,
            "appointment_id": result.get("active_appointment_id"),
            "requires_confirmation": bool(result.get("requires_confirmation", False)),
            "pending_confirmation": result.get("pending_confirmation"),
            "verified_patient_id": result.get("verified_patient_id"),
        }

    try:
        async with client.aio.live.connect(model=VOICE_MODEL, config=config) as live_session:
            await websocket.send_json(
                {
                    "type": "ready",
                    "session_id": sid,
                    "model": VOICE_MODEL,
                    "voice": voice_name,
                    "verified_patient_id": voice_state["verified_patient_id"],
                }
            )

            async def receive_from_gemini() -> None:
                try:
                    while True:
                        async for msg in live_session.receive():
                            if msg.go_away:
                                await websocket.send_json(
                                    {"type": "go_away", "time_left": str(msg.go_away.time_left)}
                                )
                                return

                            if msg.tool_call and msg.tool_call.function_calls:
                                fn_responses: list[types.FunctionResponse] = []
                                for fc in msg.tool_call.function_calls:
                                    args = dict(fc.args) if fc.args else {}
                                    out = await _run_tool_call(fc.name or "ask_hospital_agent", args)
                                    fn_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc.name,
                                            response={"result": json.loads(json.dumps(out, default=str))},
                                        )
                                    )
                                await live_session.send_tool_response(function_responses=fn_responses)
                                continue

                            sc = msg.server_content
                            if not sc:
                                continue

                            if sc.interrupted is True:
                                await websocket.send_json({"type": "interrupted"})

                            if sc.input_transcription and sc.input_transcription.text:
                                await websocket.send_json(
                                    {"type": "input_transcript", "text": sc.input_transcription.text}
                                )

                            if sc.output_transcription and sc.output_transcription.text:
                                await websocket.send_json(
                                    {"type": "output_transcript", "text": sc.output_transcription.text}
                                )

                            if sc.model_turn and sc.model_turn.parts:
                                for part in sc.model_turn.parts:
                                    if part.inline_data and part.inline_data.data:
                                        b64 = base64.b64encode(part.inline_data.data).decode("ascii")
                                        await websocket.send_json(
                                            {
                                                "type": "audio",
                                                "mime_type": part.inline_data.mime_type or "audio/pcm;rate=24000",
                                                "data": b64,
                                            }
                                        )

                            if sc.turn_complete:
                                await websocket.send_json({"type": "turn_complete"})
                except WebSocketDisconnect:
                    return
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    with contextlib.suppress(Exception):
                        await websocket.send_json(
                            {"type": "error", "code": "GEMINI_LIVE_ERROR", "message": str(exc)}
                        )

            gemini_task = asyncio.create_task(receive_from_gemini())
            try:
                while True:
                    raw = await websocket.receive_text()
                    frame = json.loads(raw)
                    msg_type = frame.get("type")

                    if msg_type == "audio" and frame.get("data"):
                        pcm_bytes = base64.b64decode(frame["data"])
                        await live_session.send_realtime_input(
                            audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
                        )
                    elif msg_type == "audio_end":
                        await live_session.send_realtime_input(audio_stream_end=True)
                    elif msg_type == "text" and frame.get("text"):
                        await live_session.send_realtime_input(text=str(frame["text"]))
                    elif msg_type == "close":
                        break
            except WebSocketDisconnect:
                pass
            finally:
                gemini_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await gemini_task
    except Exception as exc:
        with contextlib.suppress(Exception):
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "VOICE_SESSION_FAILED",
                    "message": f"Unable to connect to Gemini Live ({exc}). Try Browser Voice Fallback.",
                }
            )
        with contextlib.suppress(Exception):
            await websocket.close(code=1011)
