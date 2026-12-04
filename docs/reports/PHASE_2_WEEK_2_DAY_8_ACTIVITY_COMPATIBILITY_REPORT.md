# InfraPulse — Phase 2 / Week 2 / Day 8 Report
## Activity Catalogue & Symmetric Compatibility Rules

**Phase / Week / Day:** Phase 2 / Week 2 / Day 8  
**Date:** 2026-12-04  
**Status:** **PASS**

---

## 1. Git Branch & Working-Tree Status

- **Branch:** `main` (no branches created, switched, renamed, or deleted; no commits or pushes executed).
- **Day 8 new files:**
  - `backend/app/repositories/activity_repository.py`
  - `backend/app/schemas/activity_compatibility.py`
  - `backend/app/services/activity_compatibility_service.py`
  - `backend/app/api/v1/routers/activities.py`
  - `backend/tests/test_activity_compatibility.py`
  - `frontend/src/types/activity.ts`
  - `frontend/src/services/activityApi.ts`
  - `frontend/src/services/activityApi.test.ts`
  - `docs/coordination/ACTIVITY_COMPATIBILITY.md`
  - `docs/reports/PHASE_2_WEEK_2_DAY_8_ACTIVITY_COMPATIBILITY_REPORT.md`
- **Day 8 modified files:**
  - `backend/app/db/locks.py` (added `LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY = 1004`)
  - `backend/app/api/v1/dependencies.py` (added `get_activity_compatibility_service`)
  - `backend/app/api/v1/routers/__init__.py` (registered `activities.router`)

---

## 2. Existing Model & Database Reconnaissance Findings

Verified against PostgreSQL `infrapulse` and SQLAlchemy models before writing code:
- **Alembic revision:** `d1513d272205 (head)` (`current == heads`), `alembic check` reported `No new upgrade operations detected.`
- **`activity_types` table:** `id (UUID PK)`, `project_id (UUID NULLABLE FK -> projects.id ON DELETE CASCADE)`, `code (VARCHAR(64))`, `name (VARCHAR(150))`, `description (TEXT NULLABLE)`, `is_active (BOOLEAN NOT NULL DEFAULT true)`, `created_at` / `updated_at` (timezone-aware UTC). Partial unique indexes `uq_activity_types_global_code` (`WHERE project_id IS NULL`) and `uq_activity_types_project_code` (`WHERE project_id IS NOT NULL`).
- **Seeded global catalogue (`project_id IS NULL`):** `ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION` (all active).
- **`activity_compatibility` table:** `id (UUID PK)`, `project_id (UUID NOT NULL FK -> projects.id ON DELETE CASCADE)`, `activity_a_id`, `activity_b_id (FK -> activity_types.id ON DELETE RESTRICT)`, `rule (VARCHAR(32))`, `reason (TEXT NULLABLE)`, `updated_by (FK -> users.id ON DELETE RESTRICT)`, `created_at` / `updated_at` (timezone-aware UTC).
- **Constraints preserved:**
  - `ck_activity_compatibility_valid_compatibility_rule`: `rule IN ('COMPATIBLE', 'INCOMPATIBLE')`
  - `ck_activity_compatibility_canonical_activity_pair_order`: `activity_a_id <= activity_b_id` (self-pairs explicitly allowed by `<=`)
  - `uq_activity_compatibility_pair`: `UNIQUE (project_id, activity_a_id, activity_b_id)`
  - `ix_activity_compatibility_project_id`

---

## 3. Activity Catalogue Implementation

- `ActivityRepository.list_effective_for_project` returns global activities (`project_id IS NULL`) plus activities scoped strictly to `project_id` (`project_id == project_id`), sorted deterministically (`GLOBAL` first, then `PROJECT`, ordered by `code`, `id`).
- Global records are never duplicated; activities belonging to other projects are excluded.
- Inactive activities (`is_active = false`) are excluded by default (`include_inactive=false`) and always rejected during compatibility rule creation/update and compatibility resolution (`422 ACTIVITY_INACTIVE`).

---

## 4. Compatibility Rule Semantics & Canonicalization

- Supported stored rule values: `COMPATIBLE` and `INCOMPATIBLE` (`ActivityCompatibilityUpsertRequest` uses `extra="forbid"` and rejects all other values with HTTP `422 VALIDATION_ERROR`).
- `canonicalize_activity_pair(a, b)` sorts UUIDs by big-endian byte representation (`a.bytes <= b.bytes`), matching PostgreSQL's `uuid <= uuid` comparison and satisfying `ck_activity_compatibility_canonical_activity_pair_order`.
- Self-pairs `(A, A)` satisfy `activity_a_id <= activity_b_id` and are supported per both schema constraint and PRD Section 8.2.
- Repeated identical `PUT` payloads (`rule` and normalized `reason` unchanged) return HTTP `200` with `mutation_status="UNCHANGED"` without modifying rows or creating duplicate audit records.
- Concurrent upserts serialize cleanly via `pg_advisory_xact_lock` (`LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY = 1004`) plus savepoint-guarded `IntegrityError` handling against `uq_activity_compatibility_pair`.

---

## 5. Compatibility Resolver (`ActivityCompatibilityService.resolve_compatibility`)

Implemented in `backend/app/services/activity_compatibility_service.py`:
- Validates project existence (`404 PROJECT_NOT_FOUND`).
- Validates both activities exist in `(NULL, project_id)` scope (`404 ACTIVITY_NOT_FOUND` on nonexistent or cross-project IDs) and are active (`422 ACTIVITY_INACTIVE`).
- Canonicalizes `(activity_a_id, activity_b_id)` and queries `activity_compatibility` strictly for `project_id`.
- Returns structured `CompatibilityResolutionResult`:
  - `COMPATIBLE`: `is_compatible=True`, `is_configured=True`, `reason_code=None`
  - `INCOMPATIBLE`: `is_compatible=False`, `is_configured=True`, `reason_code="ACTIVITY_INCOMPATIBILITY"`
  - Missing rule: `status="ACTIVITY_RULE_UNCONFIGURED"`, `is_compatible=False`, `is_configured=False`, `reason_code="ACTIVITY_RULE_UNCONFIGURED"` (always fails closed; never falls back to defaults or names).
- Project A and Project B rules remain completely isolated even for pairs of global activities.

---

## 6. API Endpoints (`backend/app/api/v1/routers/activities.py`)

- `GET /api/v1/projects/{project_id}/activities` (`Permission.PROJECT_READ`)
- `GET /api/v1/projects/{project_id}/activity-compatibility` (`Permission.PROJECT_READ`)
- `PUT /api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}` (`Permission.PROJECT_MANAGE`; `201` on create, `200` on update/unchanged)
- `DELETE /api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}` (`Permission.PROJECT_MANAGE`; `200` on delete; `404 ACTIVITY_COMPATIBILITY_NOT_FOUND` if missing)

---

## 7. Authorization & Audit Integration

- Uses existing `AuthorizationService` and `require_project_permission` dependencies resolving roles fresh from PostgreSQL `user_project_roles` + `project_contractors`:
  - Unauthenticated -> `401 UNAUTHENTICATED`
  - Non-members -> `403 PROJECT_ACCESS_DENIED`
  - `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR` -> permitted on `GET` endpoints; rejected with `403 PERMISSION_DENIED` on `PUT` and `DELETE`
  - Archived projects -> readable on `GET`; rejected with `409 PROJECT_ARCHIVED` on `PUT` and `DELETE`
  - Cross-project activity IDs -> `404 ACTIVITY_NOT_FOUND` (zero cross-project leakage)
- Audit events inserted atomically via `AuditRepository` (`audit_events` remains strictly append-only):
  - `ACTIVITY_COMPATIBILITY_CREATED`
  - `ACTIVITY_COMPATIBILITY_UPDATED`
  - `ACTIVITY_COMPATIBILITY_DELETED`

---

## 8. Database Migration & Live Environment Verification

- **Migration decision:** No migration required. Existing `activity_types` and `activity_compatibility` tables already provide every column, constraint, FK, and index needed for Day 8.
- **Alembic verification:**
  - `current`: `d1513d272205 (head)`
  - `heads`: `d1513d272205 (head)`
  - `check`: `No new upgrade operations detected.`
- **Development DB integrity & cleanliness:**
  - `users`: `0`, `projects`: `0`, `contractors`: `0`, `work_zones`: `0`, `activity_compatibility`: `0`, `audit_events`: `0`
  - `roles`: `4` (`CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `PROJECT_ADMINISTRATOR`, `QUALITY_INSPECTOR`)
  - `activity_types`: `3` (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`, all `project_id=None`, `is_active=True`)
- **Live Docker Compose stack:** Rebuilt `infrapulse-backend` (`docker compose up -d --build backend`) and verified `/health` (`200`), `/api/v1/health` (`200`), `/api/v1/openapi.json` (`200`, 23 paths including all 4 new Day 8 paths), and unauthenticated `401 UNAUTHENTICATED` responses on existing + Day 8 endpoints.

---

## 9. Test & Quality Verification Results

### Backend (from repository root)
- `backend/.venv/Scripts/python.exe -m pytest backend/tests -q`: **38 passed, 0 failed** (including 6 test functions in `backend/tests/test_activity_compatibility.py` covering catalogue isolation, canonicalization, idempotency, validation, fail-closed resolver, RBAC/IDOR, archived project behavior, audit trail, and two-session concurrent reverse-pair upserts).
- `backend/.venv/Scripts/python.exe -m ruff check backend`: **All checks passed!**
- `backend/.venv/Scripts/python.exe -m mypy backend/app`: **Success: no issues found in 69 source files.**

### Frontend (from `frontend/`)
- `npm run typecheck`: **PASS**
- `npm run lint`: **PASS**
- `npm test -- --run`: **6 test files passed, 20 tests passed** (includes `src/services/activityApi.test.ts`).
- `npm run build`: **PASS** (`tsc -b && vite build`, `133 modules transformed`).

---

## 10. Known Limitations

- Project-specific `activity_types` creation/activation HTTP endpoints and the full compatibility matrix UI are deferred per Day 8 scope (UI matrix belongs in Day 13's coordination workspace).
- Compatibility deletion removes rows physically from `activity_compatibility` because the pinned table schema has no soft-delete flag; historical state before/after deletion is preserved in append-only `audit_events`.
