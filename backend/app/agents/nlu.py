"""Intelligent Natural Language Understanding (NLU) & entity extraction engine."""

from datetime import date, datetime, timedelta
import re
from typing import Any

from backend.app.tools.common import hospital_now

_DOCTOR_ID_RE = re.compile(r"\b(D\d{3,})\b", re.IGNORECASE)
_PATIENT_ID_RE = re.compile(r"\b(P\d{3,})\b", re.IGNORECASE)
_APPT_ID_RE = re.compile(r"\b(A\d{3,})\b", re.IGNORECASE)
_SCHEDULE_ID_RE = re.compile(r"\b(D\d{3,}_\d{4}-\d{2}-\d{2}_\d{4})\b", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_MONTH_RE = re.compile(r"\b(\d{4}-\d{2})\b")
_MONTH_NAMES = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_MONTH_DAY_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?![:\d])(?:,?\s*(\d{4}))?\b",
    re.IGNORECASE,
)
_DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:,?\s*(\d{4}))?\b",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"\b(\d{10})\b")
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_DOCTOR_NAME_RE = re.compile(r"\b(?:dr\.?\s*|doctor\s+)([a-zA-Z]+(?:\s+[a-zA-Z]+)?)", re.IGNORECASE)
_AFTER_TIME_RE = re.compile(r"\b(?:after|from)\s+(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", re.IGNORECASE)
_BEFORE_TIME_RE = re.compile(r"\b(?:before|until|by)\s+(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", re.IGNORECASE)
_AT_TIME_RE = re.compile(r"\b(?:at|@)\s+(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", re.IGNORECASE)
_TIME_12H_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?=\W|$)", re.IGNORECASE)
_24H_TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")

_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

# Maps natural language terms & medical symptoms to real hospital departments/specializations
_SPECIALTY_SYNONYMS: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("cardiologist", "cardiologists", "cardiology", "cardiac", "heart", "chest", "cardio"),
        "Cardiology",
        "Cardiologist",
    ),
    (
        ("neurologist", "neurologists", "neurology", "neuro", "brain", "nerve", "nervous", "migraine", "headache", "seizure"),
        "Neurology",
        "Neurologist",
    ),
    (
        ("orthopedic", "orthopedics", "orthopaedic", "orthopaedics", "ortho", "bone", "bones", "joint", "joints", "fracture", "knee", "spine"),
        "Orthopedics",
        "Orthopedic Surgeon",
    ),
    (
        ("dermatologist", "dermatologists", "dermatology", "derma", "skin", "hair", "rash", "acne", "eczema"),
        "Dermatology",
        "Dermatologist",
    ),
    (
        ("pediatrician", "pediatricians", "pediatrics", "paediatrics", "pediatric", "child", "children", "kid", "kids", "baby", "infant"),
        "Pediatrics",
        "Pediatrician",
    ),
    (
        ("psychologist", "psychologists", "psychology", "mental health", "counseling", "counselling", "therapy"),
        "Psychologist",
        "Psychologist",
    ),
]

_KNOWN_DOCTOR_NAMES = {
    "rajesh": ("D101", "Dr. Rajesh"),
    "priya": ("D102", "Dr. Priya"),
    "kumar": ("D103", "Dr. Kumar"),
    "meena": ("D104", "Dr. Meena"),
    "arun": ("D105", "Dr. Arun"),
    "divya": ("D106", "Dr. Divya"),
}

_NON_NAME_DOCTOR_WORDS = {
    "specialize", "specializes", "specialized", "treat", "treats", "treating",
    "available", "availability", "schedule", "schedules", "details", "detail",
    "profile", "in", "for", "with", "who", "is", "are", "was", "has", "have",
    "can", "will", "on", "at", "from", "to", "of", "and", "or", "that", "this",
}


def _to_24h(hour: int, minute: int, meridiem: str | None) -> str | None:
    if meridiem:
        m = meridiem.lower().replace(".", "")
        if hour < 1 or hour > 12:
            return None
        if m == "am":
            hour = 0 if hour == 12 else hour
        elif m == "pm":
            hour = 12 if hour == 12 else hour + 12
    elif hour > 23:
        return None
    if minute < 0 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def _resolve_relative_dates(text: str, now: datetime) -> dict[str, Any]:
    """Convert today, tomorrow, weekday names, and 'this week' into YYYY-MM-DD dates."""
    q = text.lower()
    today = now.date()

    iso_match = _ISO_DATE_RE.search(text)
    if iso_match:
        return {"schedule_date": iso_match.group(1), "date_label": iso_match.group(1)}

    if "day after tomorrow" in q:
        d = today + timedelta(days=2)
        return {"schedule_date": d.isoformat(), "date_label": "day after tomorrow"}
    if "tomorrow" in q:
        d = today + timedelta(days=1)
        return {"schedule_date": d.isoformat(), "date_label": "tomorrow"}
    if "today" in q:
        return {"schedule_date": today.isoformat(), "date_label": "today"}
    if "yesterday" in q:
        d = today - timedelta(days=1)
        return {"schedule_date": d.isoformat(), "date_label": "yesterday"}

    if "this week" in q:
        end_of_week = today + timedelta(days=(6 - today.weekday()))
        return {
            "start_date": today.isoformat(),
            "end_date": end_of_week.isoformat(),
            "date_label": "this week",
        }
    if "next week" in q:
        days_until_next_monday = 7 - today.weekday()
        next_mon = today + timedelta(days=days_until_next_monday)
        next_sun = next_mon + timedelta(days=6)
        return {
            "start_date": next_mon.isoformat(),
            "end_date": next_sun.isoformat(),
            "date_label": "next week",
        }

    for day_name, target_wd in _WEEKDAYS.items():
        if re.search(rf"\b{day_name}\b", q):
            delta = (target_wd - today.weekday()) % 7
            if f"next {day_name}" in q and delta == 0:
                delta = 7
            target = today + timedelta(days=delta)
            return {"schedule_date": target.isoformat(), "date_label": day_name.title()}

    if m_dm := _DAY_MONTH_RE.search(text):
        day_num = int(m_dm.group(1))
        month_num = _MONTH_NAMES[m_dm.group(2).lower()]
        year_num = int(m_dm.group(3)) if m_dm.group(3) else today.year
        try:
            parsed = date(year_num, month_num, day_num)
            if not m_dm.group(3) and parsed < today - timedelta(days=30):
                parsed = date(year_num + 1, month_num, day_num)
            return {"schedule_date": parsed.isoformat(), "date_label": parsed.isoformat()}
        except ValueError:
            pass

    if m_md := _MONTH_DAY_RE.search(text):
        month_num = _MONTH_NAMES[m_md.group(1).lower()]
        day_num = int(m_md.group(2))
        year_num = int(m_md.group(3)) if m_md.group(3) else today.year
        try:
            parsed = date(year_num, month_num, day_num)
            if not m_md.group(3) and parsed < today - timedelta(days=30):
                parsed = date(year_num + 1, month_num, day_num)
            return {"schedule_date": parsed.isoformat(), "date_label": parsed.isoformat()}
        except ValueError:
            pass

    return {}


def _extract_time_constraints(text: str) -> dict[str, Any]:
    q = text.lower()
    res: dict[str, Any] = {}

    if "morning" in q:
        res["start_time_after"] = "06:00"
        res["start_time_before"] = "13:00"
        res["time_label"] = "morning"
    elif "afternoon" in q:
        res["start_time_after"] = "12:00"
        res["start_time_before"] = "17:00"
        res["time_label"] = "afternoon"
    elif "evening" in q or "night" in q:
        res["start_time_after"] = "17:00"
        res["time_label"] = "evening"

    after_m = _AFTER_TIME_RE.search(q)
    if after_m:
        t24 = _to_24h(int(after_m.group(1)), int(after_m.group(2) or 0), after_m.group(3))
        if t24:
            res["start_time_after"] = t24
            res["time_label"] = f"after {t24}"

    before_m = _BEFORE_TIME_RE.search(q)
    if before_m:
        t24 = _to_24h(int(before_m.group(1)), int(before_m.group(2) or 0), before_m.group(3))
        if t24:
            res["start_time_before"] = t24

    at_m = _AT_TIME_RE.search(q)
    if at_m:
        t24 = _to_24h(int(at_m.group(1)), int(at_m.group(2) or 0), at_m.group(3))
        if t24:
            res["preferred_time"] = t24
    elif m12 := _TIME_12H_RE.search(q):
        t24 = _to_24h(int(m12.group(1)), int(m12.group(2) or 0), m12.group(3))
        if t24:
            res["preferred_time"] = t24
    else:
        hhmm = _24H_TIME_RE.search(q)
        if hhmm and "schedule_id" not in res:
            res["preferred_time"] = f"{int(hhmm.group(1)):02d}:{hhmm.group(2)}"

    return res


def extract_entities(
    query: str,
    *,
    state: dict[str, Any] | None = None,
    now_override: datetime | None = None,
) -> dict[str, Any]:
    """Extract structured hospital entities and normalize relative dates/times."""
    state = state or {}
    now = hospital_now(now_override)
    q_lower = query.lower().strip()

    entities: dict[str, Any] = {}

    if m := _SCHEDULE_ID_RE.search(query):
        entities["schedule_id"] = m.group(1)
    if m := _DOCTOR_ID_RE.search(query):
        entities["doctor_id"] = m.group(1).upper()
    if m := _PATIENT_ID_RE.search(query):
        entities["patient_id"] = m.group(1).upper()
    if m := _APPT_ID_RE.search(query):
        entities["appointment_id"] = m.group(1).upper()
    if m := _PHONE_RE.search(query):
        entities["phone"] = m.group(1)
    if m := _EMAIL_RE.search(query):
        entities["email"] = m.group(1)

    # Doctor name extraction (explicit "Dr. <Name>" first to avoid patient name collisions)
    if doc_m := _DOCTOR_NAME_RE.search(query):
        raw_name = doc_m.group(1).strip()
        first_word = raw_name.split()[0].lower()
        if first_word in _KNOWN_DOCTOR_NAMES:
            doc_id, canonical = _KNOWN_DOCTOR_NAMES[first_word]
            entities.setdefault("doctor_id", doc_id)
            entities["doctor_name"] = canonical
        elif first_word not in _NON_NAME_DOCTOR_WORDS:
            entities["doctor_name"] = f"Dr. {raw_name}"

    # Specialty / department synonym resolution
    for keywords, dept_name, spec_name in _SPECIALTY_SYNONYMS:
        if any(re.search(rf"\b{re.escape(kw)}\b", q_lower) for kw in keywords):
            entities["department"] = dept_name
            entities["specialization"] = spec_name
            break

    # Relative & explicit dates
    date_info = _resolve_relative_dates(query, now)
    entities.update(date_info)

    # Time windows
    time_info = _extract_time_constraints(query)
    entities.update(time_info)

    # Flags & hints
    if any(w in q_lower for w in ("earliest", "soonest", "first available", "next available")):
        entities["earliest"] = True
    if any(w in q_lower for w in ("senior", "experienced", "lead", "head")):
        entities["senior_hint"] = True
    if m_month := _MONTH_RE.search(query):
        if "schedule_date" not in entities:
            entities["month"] = m_month.group(1)

    # Multi-turn anaphora resolution ("that doctor", "that department", "my appointment")
    if "doctor_id" not in entities and "doctor_name" not in entities:
        if any(p in q_lower for p in ("that doctor", "same doctor", "this doctor", "their schedule", "his schedule", "her schedule", "his availability", "her availability")):
            if state.get("active_doctor_id"):
                entities["doctor_id"] = state["active_doctor_id"]
            if state.get("active_doctor_name"):
                entities["doctor_name"] = state["active_doctor_name"]

    if "department" not in entities and "that department" in q_lower and state.get("active_department"):
        entities["department"] = state["active_department"]

    if "schedule_date" not in entities and "that date" in q_lower and state.get("active_date"):
        entities["schedule_date"] = state["active_date"]

    if "appointment_id" not in entities and any(p in q_lower for p in ("that appointment", "this appointment")) and state.get("active_appointment_id"):
        entities["appointment_id"] = state["active_appointment_id"]

    return entities


def classify_intent(
    query: str,
    entities: dict[str, Any],
    *,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify the natural-language query into one of the 7 specialist routes."""
    state = state or {}
    q = query.lower().strip()

    # 1. Pending confirmation follow-up
    if state.get("pending_confirmation"):
        if re.match(r"^(yes|y|yeah|yep|confirm|confirmed|proceed|go ahead|ok|okay|sure|do it)\b", q) or (
            any(w in q for w in ("confirm", "proceed", "book it", "go ahead")) and "no" not in q and "cancel" not in q
        ):
            return {"route": "appointment", "sub_intent": "confirm_pending", "entities": entities}
        if re.match(r"^(no|n|nope|stop|abort|don't|do not|cancel that|nevermind|never mind)\b", q):
            return {"route": "appointment", "sub_intent": "reject_pending", "entities": entities}

    # 1b. Follow-up slot selection after appointment options were shown
    if state.get("last_suggested_slots") and (
        "preferred_time" in entities
        or "schedule_id" in entities
        or "doctor_id" in entities
        or re.match(r"^(yes|y|yeah|yep|confirm|confirmed|proceed|ok|okay|sure|book)\b", q)
    ) and not any(w in q for w in ("available", "availability", "schedule", "cancel", "reschedule")):
        return {"route": "appointment", "sub_intent": "book", "entities": entities}

    # 2. Explicit verification utterance
    if ("verify" in q or "authenticate" in q or "my patient id is" in q or "i am p" in q) and (
        "patient_id" in entities or "phone" in entities or "email" in entities
    ):
        return {"route": "patient", "sub_intent": "verify", "entities": entities}

    # 2b. Doctor self-service & Staff schedule creation ("schedule my appointments tomorrow", "create slots for 2026-12-20")
    caller_role = state.get("role")
    is_read_mine = bool(re.search(r"\b(show|list|view|get|check|what\s+are)\b", q)) and not bool(
        re.search(r"\b(create|add|open|generate|make|set)\b", q)
    )
    wants_doctor_schedule_create = False
    if caller_role == "doctor" and not is_read_mine:
        if any(
            re.search(pat, q)
            for pat in (
                r"\b(schedule|create|add|open|generate|set)\b.*\b(appointment|appointments|slot|slots|schedule|availability)\b",
                r"\b(schedule|create|add|open|generate|set)\b.*\b(tomorrow|today|day after tomorrow|next week|this week|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
                r"\b(appointment|appointments|slot|slots|schedule)\b.*\b(tomorrow|day after tomorrow|next week)\b",
            )
        ) or (
            ("schedule" in q or "create" in q or "open" in q or "add" in q)
            and any(k in entities for k in ("schedule_date", "start_date", "preferred_time", "time_label"))
        ):
            wants_doctor_schedule_create = True
    elif caller_role == "staff" and not is_read_mine:
        if any(
            re.search(pat, q)
            for pat in (
                r"\b(create|add|open|generate)\b.*\b(slot|slots|schedule|availability)\b",
                r"\bschedule\s+dr\.?\s+\w+",
            )
        ):
            wants_doctor_schedule_create = True

    if wants_doctor_schedule_create and not re.search(r"\b(cancel|delete|reschedule)\b", q):
        return {"route": "appointment", "sub_intent": "create_doctor_schedule", "entities": entities}

    # 3. Analytics / Statistics queries
    if any(
        kw in q
        for kw in (
            "statistic", "statistics", "stats", "analytics", "report", "reports",
            "count appointments", "how many appointments", "daily appointment",
            "monthly appointment", "department-wise", "utilization",
        )
    ):
        return {"route": "analytics", "sub_intent": "hospital_stats", "entities": entities}

    # 4. Hospital Info / FAQ / Policy queries (check BEFORE appointment booking/cancellation when asking "how" or "policy" or "process" or "documents" or "visiting hours")
    if any(
        kw in q
        for kw in (
            "visiting hour", "visiting hours", "documents required", "what documents",
            "cancellation policy", "rescheduling policy", "appointment policy",
            "appointment process", "how can i book", "how to book", "how do i book",
            "services does", "what services", "facilities", "pharmacy", "emergency",
            "departments are available", "which departments", "what departments", "list departments",
            "hospital hours", "opd hours", "consultation hours", "payment policy", "privacy policy",
        )
    ):
        return {"route": "hospital_info", "sub_intent": "faq_or_services", "entities": entities}

    # 5. Appointment mutations & booked list
    is_booking = bool(
        re.search(r"\b(book|make an appointment|get an appointment|reserve)\b", q)
        or re.search(r"\bschedule\s+(?:an?\s+)?(?:appointment|slot|visit|consultation)\b", q)
    )
    is_cancel = bool(re.search(r"\b(cancel|delete|drop)\b", q)) and "policy" not in q
    is_reschedule = bool(re.search(r"\b(reschedule|change|move|postpone|shift)\b", q)) and (
        "appointment" in q or "booking" in q or "slot" in q or "appointment_id" in entities
    )
    is_all_booked = any(
        p in q
        for p in ("all booked appointments", "all appointments", "list booked appointments", "show booked appointments")
    )

    if is_cancel:
        return {"route": "appointment", "sub_intent": "cancel", "entities": entities}
    if is_reschedule:
        return {"route": "appointment", "sub_intent": "reschedule", "entities": entities}
    if is_booking:
        return {"route": "appointment", "sub_intent": "book", "entities": entities}
    if is_all_booked:
        return {"route": "appointment", "sub_intent": "list_all", "entities": entities}

    # 6. Patient / Doctor personal queries (appointments, profile, history, status)
    has_personal_pronoun = bool(re.search(r"\b(my|mine|me)\b", q))
    asks_patient = "patient" in q or "patient_id" in entities
    if caller_role == "doctor" and has_personal_pronoun and any(w in q for w in ("appointment", "appointments", "booked")):
        return {"route": "appointment", "sub_intent": "list_all", "entities": entities}
    if caller_role == "doctor" and has_personal_pronoun and "schedule" in q and is_read_mine:
        entities.setdefault("doctor_id", state.get("verified_doctor_id"))
        return {"route": "availability", "sub_intent": "check_availability", "entities": entities}
    if (
        (has_personal_pronoun and any(w in q for w in ("appointment", "appointments", "profile", "details", "history", "status", "next", "upcoming", "previous", "past")))
        or (asks_patient and any(w in q for w in ("appointment", "appointments", "profile", "details", "history", "info")))
    ):
        sub = "profile" if ("profile" in q or "details" in q or "info" in q) and "appointment" not in q else "appointments"
        return {"route": "patient", "sub_intent": sub, "entities": entities}

    # 7. Availability / Schedule / Slot queries
    has_avail_kw = any(
        kw in q
        for kw in (
            "available", "availability", "free slot", "free slots", "open slot",
            "open slots", "slots", "slot", "schedule", "earliest", "soonest",
            "tomorrow", "today", "this week", "next week", "morning", "afternoon",
            "evening", "after ", "before ",
        )
    ) or any(wd in q for wd in _WEEKDAYS)
    if has_avail_kw and ("doctor" in q or "doctors" in q or "slot" in q or "slots" in q or "schedule" in q or "doctor_id" in entities or "doctor_name" in entities or "department" in entities or "earliest" in q):
        return {"route": "availability", "sub_intent": "check_availability", "entities": entities}
    if has_avail_kw:
        return {"route": "availability", "sub_intent": "check_availability", "entities": entities}

    # 8. Doctor search / details queries
    if any(
        kw in q
        for kw in (
            "doctor", "doctors", "cardiologist", "cardiologists", "neurologist",
            "neurologists", "orthopedic", "dermatologist", "pediatrician",
            "specialist", "specialists", "physician", "treat ", "heart-related",
            "qualification", "consultation fee",
        )
    ) or "doctor_id" in entities or "doctor_name" in entities or "department" in entities or "specialization" in entities:
        if "detail" in q or "profile" in q or "about" in q or "who is" in q or "doctor_id" in entities or "doctor_name" in entities:
            return {"route": "doctor", "sub_intent": "details_or_search", "entities": entities}
        return {"route": "doctor", "sub_intent": "search", "entities": entities}

    # 9. General hospital info catch-all for hospital/services/departments/policy terms
    if any(kw in q for kw in ("hospital", "department", "service", "policy", "faq", "hours", "timing", "visit")):
        return {"route": "hospital_info", "sub_intent": "faq_or_services", "entities": entities}

    # 10. Ambiguous / unsupported -> Clarify
    return {"route": "clarify", "sub_intent": "ambiguous_or_unsupported", "entities": entities}
