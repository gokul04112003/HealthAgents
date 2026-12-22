"""Read-safe SQLAlchemy database connection layer for the existing hospital.db.

Guarantees:
- Never silently creates a new empty SQLite file when connecting to hospital.db.
- Never calls create_all() or alters existing schema/records on connect.
- Enforces SQLite foreign key constraints (PRAGMA foreign_keys = ON) on every connection.
- Provides an explicit driver-level read-only engine for inspection & read-only queries.
"""

from collections.abc import Generator
from pathlib import Path
import sqlite3
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import get_settings


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enable SQLite foreign-key enforcement and busy timeout on every connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA busy_timeout = 5000")
    finally:
        cursor.close()


def _validate_sqlite_file_exists(db_path: Path) -> Path:
    """Ensure the existing hospital.db file is present instead of creating an empty DB."""
    resolved = db_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(
            f"Expected existing SQLite database at '{resolved}', but the file was not found. "
            "Refusing to create a new empty database."
        )
    return resolved


def build_engine(
    db_path: Path | None = None,
    *,
    read_only: bool = False,
    echo: bool = False,
    database_url: str | None = None,
) -> Engine:
    """Create a SQLAlchemy Engine for an existing SQLite file or configured PostgreSQL URL."""
    url = (database_url or "").strip()
    if url.startswith("postgres://") or url.startswith("postgresql://") or url.startswith("postgresql+"):
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgres://")
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
        return create_engine(url, echo=echo, pool_pre_ping=True, future=True)

    target_path = _validate_sqlite_file_exists(db_path or get_settings().resolved_db_path)

    if read_only:
        uri = f"file:{target_path.as_posix()}?mode=ro&uri=true"
        engine = create_engine(
            "sqlite://",
            creator=lambda: sqlite3.connect(uri, uri=True, check_same_thread=False),
            echo=echo,
            future=True,
        )
    else:
        engine = create_engine(
            f"sqlite:///{target_path.as_posix()}",
            connect_args={"check_same_thread": False},
            echo=echo,
            future=True,
        )

    event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


_default_engine: Engine | None = None
_default_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Return the lazily initialized default SQLAlchemy Engine for hospital.db or DATABASE_URL."""
    global _default_engine
    if _default_engine is None:
        settings = get_settings()
        eff_url = settings.effective_database_url
        if eff_url.startswith("postgres"):
            _default_engine = build_engine(echo=settings.db_echo, database_url=eff_url)
        else:
            _default_engine = build_engine(settings.resolved_db_path, read_only=False, echo=settings.db_echo)
    return _default_engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the lazily initialized SQLAlchemy Session factory."""
    global _default_session_factory
    if _default_session_factory is None:
        _default_session_factory = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _default_session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLAlchemy session without auto-mutating data."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def inspect_database_summary(db_path: Path | None = None) -> dict[str, Any]:
    """Read-only inspection helper returning tables, columns, and row counts."""
    ro_engine = build_engine(db_path, read_only=True)
    try:
        inspector = inspect(ro_engine)
        table_names = sorted(inspector.get_table_names())
        summary: dict[str, Any] = {"tables": {}}
        with ro_engine.connect() as conn:
            fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar()
            summary["foreign_keys_enabled"] = bool(fk_enabled)
            for table in table_names:
                cols = [col["name"] for col in inspector.get_columns(table)]
                row_count = conn.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one()
                summary["tables"][table] = {
                    "columns": cols,
                    "row_count": row_count,
                }
        return summary
    finally:
        ro_engine.dispose()
