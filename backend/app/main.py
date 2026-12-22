"""FastAPI application entry point for the Hospital Appointment Management Agentic AI System."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from backend.app.api import admin, analytics, appointments, auth, chat, doctors, patients, voice, whatsapp
from backend.app.config import get_settings
from backend.app.database.connection import get_engine
from backend.app.database.migrations import apply_additive_migrations


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Apply idempotent additive migrations on startup without touching existing data."""
    engine = get_engine()
    apply_additive_migrations(engine)
    yield
    engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Production-oriented Multi-Agent Hospital Appointment Management API "
            "powered by FastAPI, SQLAlchemy, SQLite, and LangGraph."
        ),
        lifespan=lifespan,
    )

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_origin_regex=r"https://health-agents.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(doctors.router)
    app.include_router(patients.router)
    app.include_router(appointments.router)
    app.include_router(analytics.router)
    app.include_router(chat.router)
    app.include_router(voice.router)
    app.include_router(admin.router)
    app.include_router(whatsapp.router)

    @app.get("/api/health", tags=["System"])
    def health_check() -> dict:
        """Verify SQLite connectivity and return non-secret AI model configuration status."""
        db_ok = False
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False

        db_backend = get_engine().dialect.name
        ephemeral_warning = (
            settings.app_env.lower() == "production"
            and db_backend == "sqlite"
            and not (settings.database_url or "").strip().startswith("postgres")
            and settings.hospital_db_path.startswith("./")
        )
        return {
            "status": "healthy" if db_ok else "degraded",
            "app_name": settings.app_name,
            "database_connected": db_ok,
            "database_backend": db_backend,
            "database_ephemeral_warning": ephemeral_warning,
            "hospital_timezone": settings.hospital_timezone,
            "ai_models": {
                "primary_provider": "gemini",
                "primary_model": settings.gemini_model,
                "primary_configured": bool(settings.gemini_api_key.strip()),
                "fallback_provider": "openrouter",
                "fallback_model": settings.openrouter_model,
                "fallback_configured": bool(settings.openrouter_api_key.strip()),
            },
            "langsmith_tracing": settings.langchain_tracing_v2,
            "whatsapp": {
                "enabled": settings.whatsapp_enabled,
                "api_version": settings.whatsapp_api_version,
                "phone_number_id_configured": bool(settings.whatsapp_phone_number_id.strip()),
                "business_account_id_configured": bool(settings.whatsapp_business_account_id.strip()),
                "access_token_configured": bool(settings.whatsapp_access_token.strip()),
            },
        }

    return app


app = create_app()
