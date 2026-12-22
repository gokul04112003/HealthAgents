"""Staff/Admin CRUD endpoints for departments, specializations, doctors, and schedules."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.app.database.connection import get_db
from backend.app.database.models import DoctorSchedule
from backend.app.schemas.api import (
    DepartmentCreateRequest,
    DepartmentUpdateRequest,
    DoctorCreateRequest,
    DoctorUpdateRequest,
    ScheduleBulkCreateRequest,
    ScheduleSlotCreateRequest,
    ScheduleSlotUpdateRequest,
    SpecializationCreateRequest,
    SpecializationUpdateRequest,
)
from backend.app.services.auth import AuthContext, require_staff, require_staff_or_doctor
from backend.app.tools.admin_tools import (
    create_bulk_schedule_slots,
    create_department,
    create_doctor,
    create_schedule_slot,
    create_specialization,
    delete_department,
    delete_doctor,
    delete_schedule_slot,
    delete_specialization,
    list_specializations,
    update_department,
    update_doctor,
    update_schedule_slot,
    update_specialization,
)

router = APIRouter(prefix="/api", tags=["Admin Management"])


def _raise_admin_err(res: dict) -> None:
    code = res["error"]["code"]
    if code in (
        "DEPARTMENT_NOT_FOUND",
        "SPECIALIZATION_NOT_FOUND",
        "DOCTOR_NOT_FOUND",
        "SCHEDULE_NOT_FOUND",
    ):
        http_status = status.HTTP_404_NOT_FOUND
    elif code in (
        "DUPLICATE_DEPARTMENT",
        "DUPLICATE_ID",
        "DUPLICATE_SPECIALIZATION",
        "DEPARTMENT_IN_USE",
        "SPECIALIZATION_IN_USE",
        "DOCTOR_HAS_APPOINTMENTS",
        "OVERLAPPING_SLOT",
        "SLOT_HAS_BOOKED_APPOINTMENT",
        "SLOT_REFERENCED_BY_APPOINTMENT",
    ):
        http_status = status.HTTP_409_CONFLICT
    else:
        http_status = status.HTTP_400_BAD_REQUEST
    raise HTTPException(status_code=http_status, detail=res["error"])


# --- Public Specialization Listing (matches /api/departments) ---

@router.get("/specializations")
def get_specializations(session: Session = Depends(get_db)) -> dict:
    """List clinical specializations with doctor counts."""
    return list_specializations(session)


# --- Admin Departments ---

@router.post("/admin/departments")
def admin_create_department(
    payload: DepartmentCreateRequest,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = create_department(
        session,
        department_name=payload.department_name,
        description=payload.description,
        department_id=payload.department_id,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.put("/admin/departments/{department_id}")
def admin_update_department(
    department_id: str,
    payload: DepartmentUpdateRequest,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = update_department(
        session,
        department_id=department_id,
        department_name=payload.department_name,
        description=payload.description,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.delete("/admin/departments/{department_id}")
def admin_delete_department(
    department_id: str,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = delete_department(session, department_id=department_id)
    if not res["ok"]:
        _raise_admin_err(res)
    return res


# --- Admin Specializations ---

@router.post("/admin/specializations")
def admin_create_specialization(
    payload: SpecializationCreateRequest,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = create_specialization(
        session,
        specialization_name=payload.specialization_name,
        department_id=payload.department_id,
        description=payload.description,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.put("/admin/specializations/{specialization_id}")
def admin_update_specialization(
    specialization_id: str,
    payload: SpecializationUpdateRequest,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = update_specialization(
        session,
        specialization_id=specialization_id,
        specialization_name=payload.specialization_name,
        department_id=payload.department_id,
        description=payload.description,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.delete("/admin/specializations/{specialization_id}")
def admin_delete_specialization(
    specialization_id: str,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = delete_specialization(session, specialization_id=specialization_id)
    if not res["ok"]:
        _raise_admin_err(res)
    return res


# --- Admin Doctors ---

@router.post("/admin/doctors")
def admin_create_doctor(
    payload: DoctorCreateRequest,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = create_doctor(
        session,
        doctor_name=payload.doctor_name,
        specialization=payload.specialization,
        department_id=payload.department_id,
        qualification=payload.qualification,
        consultation_fee=payload.consultation_fee,
        phone=payload.phone,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.put("/admin/doctors/{doctor_id}")
def admin_update_doctor(
    doctor_id: str,
    payload: DoctorUpdateRequest,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = update_doctor(
        session,
        doctor_id=doctor_id,
        doctor_name=payload.doctor_name,
        specialization=payload.specialization,
        department_id=payload.department_id,
        qualification=payload.qualification,
        consultation_fee=payload.consultation_fee,
        phone=payload.phone,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.delete("/admin/doctors/{doctor_id}")
def admin_delete_doctor(
    doctor_id: str,
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    res = delete_doctor(session, doctor_id=doctor_id)
    if not res["ok"]:
        _raise_admin_err(res)
    return res


# --- Admin & Doctor Self-Service Schedules ---

def _ensure_schedule_owner(auth: AuthContext, target_doctor_id: str) -> tuple[str, str]:
    if auth.role == "staff":
        return "staff", "staff"
    if auth.role == "doctor" and auth.doctor_id:
        if target_doctor_id.strip().upper() != auth.doctor_id.strip().upper():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Doctors may only manage schedule slots belonging to their own Doctor ID.",
            )
        return "doctor", auth.doctor_id
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Staff or owning doctor authorization is required.",
    )


@router.post("/admin/schedules")
def admin_create_schedule(
    payload: ScheduleSlotCreateRequest,
    auth: AuthContext = Depends(require_staff_or_doctor),
    session: Session = Depends(get_db),
) -> dict:
    actor_type, actor_id = _ensure_schedule_owner(auth, payload.doctor_id)
    res = create_schedule_slot(
        session,
        doctor_id=payload.doctor_id,
        schedule_date=payload.schedule_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        availability_status=payload.availability_status,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.post("/admin/schedules/bulk")
def admin_create_bulk_schedules(
    payload: ScheduleBulkCreateRequest,
    auth: AuthContext = Depends(require_staff_or_doctor),
    session: Session = Depends(get_db),
) -> dict:
    actor_type, actor_id = _ensure_schedule_owner(auth, payload.doctor_id)
    windows = [(w[0], w[1]) for w in payload.time_windows if len(w) == 2]
    res = create_bulk_schedule_slots(
        session,
        doctor_id=payload.doctor_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        time_windows=windows,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.put("/admin/schedules/{schedule_id}")
def admin_update_schedule(
    schedule_id: str,
    payload: ScheduleSlotUpdateRequest,
    auth: AuthContext = Depends(require_staff_or_doctor),
    session: Session = Depends(get_db),
) -> dict:
    slot = session.get(DoctorSchedule, schedule_id.strip())
    actor_type, actor_id = (
        _ensure_schedule_owner(auth, slot.doctor_id)
        if slot
        else ("staff" if auth.role == "staff" else ("doctor", auth.doctor_id or ""))
    )
    res = update_schedule_slot(
        session,
        schedule_id=schedule_id,
        start_time=payload.start_time,
        end_time=payload.end_time,
        availability_status=payload.availability_status,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


@router.delete("/admin/schedules/{schedule_id}")
def admin_delete_schedule(
    schedule_id: str,
    auth: AuthContext = Depends(require_staff_or_doctor),
    session: Session = Depends(get_db),
) -> dict:
    slot = session.get(DoctorSchedule, schedule_id.strip())
    actor_type, actor_id = (
        _ensure_schedule_owner(auth, slot.doctor_id)
        if slot
        else ("staff" if auth.role == "staff" else ("doctor", auth.doctor_id or ""))
    )
    res = delete_schedule_slot(
        session,
        schedule_id=schedule_id,
        actor_type=actor_type,
        actor_id=actor_id,
    )
    if not res["ok"]:
        _raise_admin_err(res)
    return res


def _list_db_tables(session: Session) -> list[str]:
    inspector = inspect(session.get_bind())
    return sorted(t for t in inspector.get_table_names() if not t.startswith("sqlite_"))


@router.get("/admin/database/tables")
def admin_list_database_tables(
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """List all database tables (SQLite or PostgreSQL) with column metadata and row counts (staff-only)."""
    inspector = inspect(session.get_bind())
    tables = []
    for table_name in _list_db_tables(session):
        pk_cols = set((inspector.get_pk_constraint(table_name) or {}).get("constrained_columns") or [])
        cols = [
            {"name": str(c["name"]), "type": str(c["type"]), "pk": str(c["name"]) in pk_cols}
            for c in inspector.get_columns(table_name)
        ]
        row_count = int(
            session.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one()
        )
        tables.append(
            {
                "table_name": table_name,
                "row_count": row_count,
                "columns": cols,
            }
        )
    return {"ok": True, "data": tables}


@router.get("/admin/database/tables/{table_name}")
def admin_get_database_table_rows(
    table_name: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _staff: AuthContext = Depends(require_staff),
    session: Session = Depends(get_db),
) -> dict:
    """Inspect rows of a specific database table (staff-only, redacts password_hash)."""
    allowed_tables = set(_list_db_tables(session))
    if table_name not in allowed_tables:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "TABLE_NOT_FOUND", "message": f"Table '{table_name}' not found."},
        )

    inspector = inspect(session.get_bind())
    cols = [str(c["name"]) for c in inspector.get_columns(table_name)]
    total_rows = int(
        session.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one()
    )
    result = session.execute(
        text(f'SELECT * FROM "{table_name}" LIMIT :limit OFFSET :offset'),
        {"limit": limit, "offset": offset},
    ).mappings().all()

    safe_rows = []
    for row in result:
        item = dict(row)
        if "password_hash" in item and item["password_hash"] is not None:
            item["password_hash"] = "[REDACTED]"
        safe_rows.append(item)

    return {
        "ok": True,
        "data": {
            "table_name": table_name,
            "columns": cols,
            "total_rows": total_rows,
            "limit": limit,
            "offset": offset,
            "rows": safe_rows,
        },
    }
