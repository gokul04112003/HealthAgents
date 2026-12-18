"""LLM provider configuration: Google Gemini primary with OpenRouter fallback."""

from dataclasses import dataclass
from typing import Any

from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from backend.app.config import get_settings


def _extract_text_content(raw_content: Any) -> str:
    """Normalize string or multimodal/thinking block lists into clean text."""
    if isinstance(raw_content, str):
        return raw_content.strip()
    if isinstance(raw_content, list):
        parts: list[str] = []
        for item in raw_content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text" and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(p.strip() for p in parts if p and p.strip()).strip()
    return str(raw_content).strip()


@dataclass
class LLMInvocationResult:
    """Result from invoking primary/fallback LLM."""

    content: str
    provider: str
    fallback_used: bool
    fallback_reason: str | None = None


class ResilientHospitalLLM:
    """Wrapper invoking Gemini first and falling back to OpenRouter on failure."""

    def __init__(
        self,
        *,
        primary_llm: Any | None = None,
        fallback_llm: Any | None = None,
        use_env_keys: bool = True,
    ) -> None:
        settings = get_settings()

        if primary_llm is not None:
            self.primary_llm = primary_llm
        elif use_env_keys and settings.gemini_api_key.strip():
            self.primary_llm = ChatGoogleGenerativeAI(
                model=settings.gemini_model,
                google_api_key=settings.gemini_api_key,
            )
        else:
            self.primary_llm = None

        if fallback_llm is not None:
            self.fallback_llm = fallback_llm
        elif use_env_keys and settings.openrouter_api_key.strip():
            self.fallback_llm = ChatOpenAI(
                model=settings.openrouter_model,
                api_key=settings.openrouter_api_key,
                base_url=settings.openrouter_base_url,
                temperature=0.1,
                max_tokens=1024,
            )
        else:
            self.fallback_llm = None

    @property
    def has_live_llm(self) -> bool:
        """Return True if at least one LLM client (primary or fallback) is available."""
        return self.primary_llm is not None or self.fallback_llm is not None

    def invoke_with_fallback(self, messages: list[BaseMessage]) -> LLMInvocationResult | None:
        """Invoke primary Gemini model, falling back to OpenRouter if primary fails/unconfigured."""
        primary_error: str | None = None

        if self.primary_llm is not None:
            try:
                response = self.primary_llm.invoke(messages)
                content = _extract_text_content(getattr(response, "content", response))
                return LLMInvocationResult(
                    content=content,
                    provider="gemini",
                    fallback_used=False,
                )
            except Exception as exc:
                primary_error = str(exc)

        if self.fallback_llm is not None:
            try:
                response = self.fallback_llm.invoke(messages)
                content = _extract_text_content(getattr(response, "content", response))
                return LLMInvocationResult(
                    content=content,
                    provider="openrouter",
                    fallback_used=True,
                    fallback_reason=primary_error or "Gemini primary client unavailable",
                )
            except Exception:
                return None

        return None
