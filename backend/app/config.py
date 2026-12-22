"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for the Hospital Appointment Management system."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Hospital Appointment Management Agent"
    app_env: str = "development"
    debug: bool = False
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
    hospital_timezone: str = "Asia/Kolkata"

    hospital_db_path: str = "./hospital.db"
    database_url: str | None = None
    db_echo: bool = False

    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"

    openrouter_api_key: str = Field(default="", repr=False)
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "google/gemini-4-neon"

    langchain_tracing_v2: bool = False
    langchain_api_key: str = Field(default="", repr=False)
    langchain_project: str = "hospital-appointment-agent"

    chroma_persist_directory: str = "./.chroma_db"
    hospital_knowledge_dir: str = "./knowledge"

    app_secret_key: str = Field(default="change-me-to-a-secure-random-secret", repr=False)
    staff_access_pin: str = Field(default="hospital-staff-2026", repr=False)
    patient_session_ttl_minutes: int = 30

    hospital_name: str = "MedFlow Hospital"
    whatsapp_enabled: bool = False
    whatsapp_api_version: str = "v21.0"
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_access_token: str = Field(default="", repr=False)
    whatsapp_verify_token: str = Field(default="", repr=False)
    whatsapp_app_secret: str = Field(default="", repr=False)
    whatsapp_default_country_code: str = "91"
    whatsapp_template_language: str = "en_US"
    whatsapp_template_patient_booking: str = "patient_appointment_confirmation"
    whatsapp_template_doctor_booking: str = "doctor_new_appointment_notification"
    whatsapp_template_patient_cancellation: str = "patient_appointment_cancellation"
    whatsapp_template_doctor_cancellation: str = "doctor_appointment_cancellation"
    whatsapp_template_patient_reschedule: str = "patient_appointment_reschedule"
    whatsapp_template_doctor_reschedule: str = "doctor_appointment_reschedule"
    whatsapp_request_timeout_seconds: float = 10.0
    whatsapp_max_retries: int = 3

    @property
    def resolved_db_path(self) -> Path:
        """Resolve hospital.db path relative to the project root if not absolute."""
        raw = Path(self.hospital_db_path)
        return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()

    @property
    def effective_database_url(self) -> str:
        """Return the configured SQLAlchemy database URL or build it from resolved_db_path."""
        if self.database_url:
            if self.database_url.startswith("sqlite:///./"):
                rel = self.database_url.removeprefix("sqlite:///./")
                return f"sqlite:///{(PROJECT_ROOT / rel).resolve().as_posix()}"
            return self.database_url
        return f"sqlite:///{self.resolved_db_path.as_posix()}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
