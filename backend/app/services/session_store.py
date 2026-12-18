"""Thread-safe session conversation store for chat history & LangGraph runner."""

from datetime import datetime, timezone
from threading import Lock
from typing import Any
import uuid


class ConversationSessionStore:
    """Stores per-session message history and execution metadata safely in memory."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, dict[str, Any]] = {}

    def ensure_session(self, session_id: str | None = None) -> str:
        """Return existing session_id or allocate a new one."""
        sid = (session_id or "").strip() or f"sess_{uuid.uuid4().hex[:12]}"
        with self._lock:
            if sid not in self._sessions:
                self._sessions[sid] = {
                    "session_id": sid,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "messages": [],
                }
        return sid

    def append_turn(
        self,
        session_id: str,
        *,
        user_message: str,
        assistant_message: str,
        route: str,
        llm_provider: str,
        execution_trace: list[dict[str, str]],
        tool_calls: list[dict[str, Any]],
        requires_confirmation: bool,
        pending_confirmation: dict[str, Any] | None = None,
        verified_patient_id: str | None = None,
    ) -> None:
        """Append a completed user+assistant turn to session history."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = {
                    "session_id": session_id,
                    "created_at": now_iso,
                    "messages": [],
                }
            msgs = self._sessions[session_id]["messages"]
            msgs.append(
                {
                    "id": uuid.uuid4().hex[:10],
                    "sender": "user",
                    "content": user_message,
                    "timestamp": now_iso,
                }
            )
            msgs.append(
                {
                    "id": uuid.uuid4().hex[:10],
                    "sender": "assistant",
                    "content": assistant_message,
                    "route": route,
                    "llm_provider": llm_provider,
                    "execution_trace": execution_trace,
                    "tool_calls": tool_calls,
                    "requires_confirmation": requires_confirmation,
                    "pending_confirmation": pending_confirmation,
                    "verified_patient_id": verified_patient_id,
                    "timestamp": now_iso,
                }
            )

    def get_history(self, session_id: str) -> list[dict[str, Any]]:
        """Return recorded conversation turns for a session_id."""
        with self._lock:
            sess = self._sessions.get(session_id)
            return list(sess["messages"]) if sess else []

    def clear_session(self, session_id: str) -> None:
        """Delete a session's stored chat messages."""
        with self._lock:
            self._sessions.pop(session_id, None)


session_store = ConversationSessionStore()
