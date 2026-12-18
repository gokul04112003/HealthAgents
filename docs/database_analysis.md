# Phase 1: Hospital Database Analysis Report

This report documents the read-only inspection of the existing `hospital.db` SQLite database (`PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`). Zero records or schema definitions were modified.

---

## 1. Record Counts Summary

| Table | Record Count | Primary Key | Notes |
| --- | ---: | --- | --- |
| `departments` | 5 | `department_id` (`TEXT`) | `DEP01`–`DEP05` |
| `doctors` | 6 | `doctor_id` (`TEXT`) | `D101`–`D106` |
| `patients` | 6 | `patient_id` (`TEXT`) | `P101`–`P106` |
| `doctor_schedule` | 168 | `schedule_id` (`TEXT`) | 6 doctors × 7 days × 4 slots/day |
| `appointments` | 5 | `appointment_id` (`TEXT`) | `A101`–`A105`, all on `2026-12-11` |

---

## 2. Complete Schema Report

### 2.1 `departments` (5 rows)
| Column | SQLite Type | Nullable | Default | Key / Constraint |
| --- | --- | --- | --- | --- |
| `department_id` | `TEXT` | Yes (SQLite `TEXT PK` quirk) | `None` | `PRIMARY KEY` |
| `department_name` | `TEXT` | No (`NOT NULL`) | `None` | — |
| `description` | `TEXT` | Yes | `None` | — |

**Observed Rows:**
- `DEP01` — `Cardiology`: Heart and cardiovascular care
- `DEP02` — `Neurology`: Brain and nervous system care
- `DEP03` — `Orthopedics`: Bone and joint treatment
- `DEP04` — `Dermatology`: Skin and hair treatment
- `DEP05` — `Pediatrics`: Child healthcare

---

### 2.2 `doctors` (6 rows)
| Column | SQLite Type | Nullable | Default | Key / Constraint |
| --- | --- | --- | --- | --- |
| `doctor_id` | `TEXT` | Yes (SQLite `TEXT PK` quirk) | `None` | `PRIMARY KEY` |
| `doctor_name` | `TEXT` | No (`NOT NULL`) | `None` | — |
| `specialization` | `TEXT` | No (`NOT NULL`) | `None` | — |
| `department_id` | `TEXT` | Yes | `None` | `FK -> departments(department_id)` |
| `qualification` | `TEXT` | Yes | `None` | — |
| `consultation_fee` | `REAL` | Yes | `None` | — |
| `phone` | `TEXT` | Yes | `None` | — |

**Observed Rows:**
- `D101`: Dr. Rajesh | Cardiologist | `DEP01` | MD Cardiology | 700.0 | `9000000101`
- `D102`: Dr. Priya | Neurologist | `DEP02` | MD Neurology | 800.0 | `9000000102`
- `D103`: Dr. Kumar | Orthopedic Surgeon | `DEP03` | MS Orthopedics | 600.0 | `9000000103`
- `D104`: Dr. Meena | Dermatologist | `DEP04` | MD Dermatology | 500.0 | `9000000104`
- `D105`: Dr. Arun | Pediatrician | `DEP05` | MD Pediatrics | 550.0 | `9000000105`
- `D106`: Dr. Divya | Cardiologist | `DEP01` | DM Cardiology | 750.0 | `9000000106`

---

### 2.3 `patients` (6 rows)
| Column | SQLite Type | Nullable | Default | Key / Constraint |
| --- | --- | --- | --- | --- |
| `patient_id` | `TEXT` | Yes (SQLite `TEXT PK` quirk) | `None` | `PRIMARY KEY` |
| `patient_name` | `TEXT` | No (`NOT NULL`) | `None` | — |
| `age` | `INTEGER` | Yes | `None` | — |
| `gender` | `TEXT` | Yes | `None` | — |
| `phone` | `TEXT` | Yes | `None` | — |
| `email` | `TEXT` | Yes | `None` | — |

**Observed Rows:**
- `P101`: Arun Kumar | 35 | Male | `9876500101` | `arun@example.com`
- `P102`: Priya Sharma | 29 | Female | `9876500102` | `priya@example.com`
- `P103`: Rahul Das | 42 | Male | `9876500103` | `rahul@example.com`
- `P104`: Divya R | 31 | Female | `9876500104` | `divya@example.com`
- `P105`: Karthik S | 50 | Male | `9876500105` | `karthik@example.com`
- `P106`: Meena Devi | 26 | Female | `9876500106` | `meena@example.com`

---

### 2.4 `doctor_schedule` (168 rows)
| Column | SQLite Type | Nullable | Default | Key / Constraint |
| --- | --- | --- | --- | --- |
| `schedule_id` | `TEXT` | Yes (SQLite `TEXT PK` quirk) | `None` | `PRIMARY KEY` |
| `doctor_id` | `TEXT` | No (`NOT NULL`) | `None` | `FK -> doctors(doctor_id)` |
| `schedule_date` | `TEXT` | No (`NOT NULL`) | `None` | Format `YYYY-MM-DD` |
| `start_time` | `TEXT` | No (`NOT NULL`) | `None` | Format `HH:MM` (24h) |
| `end_time` | `TEXT` | No (`NOT NULL`) | `None` | Format `HH:MM` (24h) |
| `availability_status` | `TEXT` | Yes | `'Available'` | Observed: `'Available'` (163), `'Booked'` (5) |

**Unique Constraint:** `UNIQUE (doctor_id, schedule_date, start_time)`  
**ID Pattern:** `{doctor_id}_{schedule_date}_{HHMM}` (e.g., `D101_2026-12-11_1000`).  
**Date Range:** `2026-12-11` through `2026-12-17` (24 slots/day across 6 doctors).  
**Daily Time Windows:** `09:00-09:30`, `10:00-10:30`, `11:00-11:30`, `12:00-12:30` (42 rows each).

---

### 2.5 `appointments` (5 rows)
| Column | SQLite Type | Nullable | Default | Key / Constraint |
| --- | --- | --- | --- | --- |
| `appointment_id` | `TEXT` | Yes (SQLite `TEXT PK` quirk) | `None` | `PRIMARY KEY` |
| `patient_id` | `TEXT` | No (`NOT NULL`) | `None` | `FK -> patients(patient_id)` |
| `doctor_id` | `TEXT` | No (`NOT NULL`) | `None` | `FK -> doctors(doctor_id)` |
| `schedule_id` | `TEXT` | No (`NOT NULL`) | `None` | `FK -> doctor_schedule(schedule_id)` |
| `reason` | `TEXT` | Yes | `None` | — |
| `appointment_status` | `TEXT` | Yes | `'Booked'` | Observed: `'Booked'` (5) |
| `created_at` | `TEXT` | Yes | `CURRENT_TIMESTAMP` | Format `YYYY-MM-DD HH:MM:SS` |

**Observed Rows:**
- `A101`: `P101` -> `D101` (`D101_2026-12-11_1000`) | "Chest consultation" | `Booked`
- `A102`: `P102` -> `D102` (`D102_2026-12-11_1100`) | "Neurology consultation" | `Booked`
- `A103`: `P103` -> `D103` (`D103_2026-12-11_1200`) | "Joint pain consultation" | `Booked`
- `A104`: `P104` -> `D104` (`D104_2026-12-11_0900`) | "Skin consultation" | `Booked`
- `A105`: `P105` -> `D106` (`D106_2026-12-11_0900`) | "Heart checkup" | `Booked`

---

## 3. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    departments ||--o{ doctors : "employs (department_id)"
    doctors ||--o{ doctor_schedule : "has slots (doctor_id)"
    doctors ||--o{ appointments : "assigned to (doctor_id)"
    patients ||--o{ appointments : "books (patient_id)"
    doctor_schedule ||--o{ appointments : "reserved by (schedule_id)"

    departments {
        TEXT department_id PK
        TEXT department_name
        TEXT description
    }

    doctors {
        TEXT doctor_id PK
        TEXT doctor_name
        TEXT specialization
        TEXT department_id FK
        TEXT qualification
        REAL consultation_fee
        TEXT phone
    }

    patients {
        TEXT patient_id PK
        TEXT patient_name
        INTEGER age
        TEXT gender
        TEXT phone
        TEXT email
    }

    doctor_schedule {
        TEXT schedule_id PK
        TEXT doctor_id FK
        TEXT schedule_date
        TEXT start_time
        TEXT end_time
        TEXT availability_status
    }

    appointments {
        TEXT appointment_id PK
        TEXT patient_id FK
        TEXT doctor_id FK
        TEXT schedule_id FK
        TEXT reason
        TEXT appointment_status
        TEXT created_at
    }
```

---

## 4. Table Relationships & Integrity

1. `departments (1) ---> (0..N) doctors` via `doctors.department_id -> departments.department_id` (`NO ACTION`).
2. `doctors (1) ---> (0..N) doctor_schedule` via `doctor_schedule.doctor_id -> doctors.doctor_id` (`NO ACTION`).
3. `doctors (1) ---> (0..N) appointments` via `appointments.doctor_id -> doctors.doctor_id` (`NO ACTION`).
4. `patients (1) ---> (0..N) appointments` via `appointments.patient_id -> patients.patient_id` (`NO ACTION`).
5. `doctor_schedule (1) ---> (0..N) appointments` via `appointments.schedule_id -> doctor_schedule.schedule_id` (`NO ACTION`). Note: Semantically `1:0..1` for active `'Booked'` appointments, though the schema does not enforce uniqueness on `schedule_id` (allowing historical cancelled rows + one active booking if carefully managed via a partial unique index or transaction logic).

---

## 5. Identified Data-Quality Issues, Risks & Missing Capabilities

### Current Data Consistency (Clean in existing 5 appointments)
- Zero foreign-key violations (`PRAGMA foreign_key_check` is empty).
- Zero orphaned doctors (`department_id` populated for all 6 doctors).
- Zero overlapping `doctor_schedule` intervals.
- All 5 `'Booked'` slots in `doctor_schedule` correspond 1:1 with the 5 `'Booked'` rows in `appointments`, with matching `doctor_id`s.

### Schema & Data Risks to Guard Against
1. **No database-level double-booking constraint on `appointments.schedule_id`:** `appointments.schedule_id` is neither `UNIQUE` nor guarded by a partial unique index (`WHERE appointment_status = 'Booked'`). Concurrent bookings could create two `'Booked'` rows for one slot unless prevented inside a transaction (`BEGIN IMMEDIATE` + atomic conditional update / partial unique index in Phase 2).
2. **Redundant `appointments.doctor_id`:** Both `appointments` and `doctor_schedule` store `doctor_id`, creating a potential inconsistency risk if an appointment is inserted or rescheduled with mismatched `doctor_id` vs `schedule_id`.
3. **SQLite `TEXT PRIMARY KEY` allows `NULL`:** None of the 5 `TEXT PRIMARY KEY` columns declare `NOT NULL`, meaning SQLite would technically accept a `NULL` PK unless enforced by ORM/Pydantic/application validation.
4. **No `CHECK` constraints or status enums:** `appointment_status` (e.g. `'Booked'`, `'Cancelled'`, `'Completed'`, `'Rescheduled'`) and `availability_status` (e.g. `'Available'`, `'Booked'`, `'Blocked'`) are free `TEXT` without `CHECK` constraints.
5. **No `UNIQUE` constraint on `patients.phone` or `patients.email`:** Identity verification cannot rely on uniqueness at the DB level without verifying combinations (e.g., `patient_id` + `phone` or `email`).
6. **Limited schedule horizon & morning-only slots:** `doctor_schedule` covers only `2026-12-11` through `2026-12-17` and only `09:00`–`12:30`. Relative to `2026-12-16`, `2026-12-11`..`2026-12-15` are already in the past, only `2026-12-16` (today) and `2026-12-17` (tomorrow) remain upcoming, and there are zero afternoon/evening slots (e.g., "after 5 PM" must truthfully report no available slots rather than fabricating times).
7. **Name overlap between doctors and patients:** E.g., `Dr. Priya` (`D102`) vs `Priya Sharma` (`P102`); `Dr. Arun` (`D105`) vs `Arun Kumar` (`P101`); `Dr. Meena` (`D104`) vs `Meena Devi` (`P106`); `Dr. Divya` (`D106`) vs `Divya R` (`P104`). NLP entity resolution must distinguish doctor vs patient context carefully.
8. **Missing production features (for Phase 2+ additive migrations, never altering existing data):**
   - No `audit_logs` table for tracking bookings, cancellations, and reschedules.
   - No `updated_at` / `cancelled_at` / `cancellation_reason` columns on `appointments`.
   - No foreign-key or date/status indexes (`doctor_schedule(schedule_date, availability_status)`, `appointments(patient_id)`, `appointments(schedule_id)`).
   - No patient verification credentials (e.g., PIN/OTP or verified session state) beyond demographics (`patient_id`, `phone`, `email`).
   - `PRAGMA foreign_keys` defaults to `OFF` per connection in SQLite and must be explicitly enabled (`PRAGMA foreign_keys = ON`) on every SQLAlchemy connection.
