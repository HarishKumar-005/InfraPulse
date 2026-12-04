# INFRAPULSE — PHASE 1 / WEEK 1 / DAY 6 PROJECT & CONTRACTOR REPORT

**Phase / Week / Day:** Phase 1 / Week 1 / Day 6 — Project & Contractor Management  
**Date:** 2026-12-03  
**Final Status:** **PASS**

---

## 1. Git Branch & Working-Tree Status

- **Current branch (`git branch --show-current`):** `main` (no branches created, switched, renamed, or deleted).
- **Pre-existing Day 1–Day 5 files preserved:** Day 3 (`d0cbec7f6c49`), Day 4 (`8e26a8724235`), and Day 5 (`ab699431e63d`) revisions and artifacts remain untouched/preserved.
- **Day 6 modified files:**
  - `backend/app/models/project.py`
  - `backend/app/models/contractor.py`
  - `backend/app/models/user_project_role.py`
  - `backend/app/models/__init__.py`
  - `backend/app/db/locks.py`
  - `backend/app/repositories/project_repository.py`
  - `backend/app/repositories/contractor_repository.py`
  - `backend/app/repositories/membership_repository.py`
  - `backend/app/services/authorization_service.py`
  - `backend/app/services/membership_service.py`
  - `backend/app/api/v1/dependencies.py`
  - `backend/app/api/v1/routers/memberships.py`
  - `backend/app/api/v1/routers/__init__.py`
  - `backend/app/cli.py`
  - `backend/tests/test_models_and_schema.py`
  - `backend/tests/test_rbac_memberships.py`
  - `frontend/src/components/layout/AppShell.tsx`
  - `frontend/src/app/App.tsx`
- **Day 6 created files:**
  - `backend/app/models/project_contractor.py`
  - `backend/migrations/versions/d1513d272205_add_project_contractors_and_single_.py`
  - `backend/app/repositories/project_contractor_repository.py`
  - `backend/app/schemas/project.py`
  - `backend/app/schemas/contractor.py`
  - `backend/app/services/project_service.py`
  - `backend/app/services/contractor_service.py`
  - `backend/app/api/v1/routers/projects.py`
  - `backend/app/api/v1/routers/contractors.py`
  - `backend/tests/test_projects_contractors.py`
  - `frontend/src/types/project.ts`
  - `frontend/src/types/contractor.ts`
  - `frontend/src/services/projectApi.ts`
  - `frontend/src/services/contractorApi.ts`
  - `frontend/src/features/projects/ProjectsListPage.tsx`
  - `frontend/src/features/projects/ProjectDetailPage.tsx`
  - `frontend/src/features/contractors/ProjectContractorsPage.tsx`
  - `frontend/src/features/projects/ProjectsPages.test.tsx`
  - `docs/architecture/PROJECT_CONTRACTOR_LIFECYCLE.md`
  - `docs/reports/PHASE_1_WEEK_1_DAY_6_PROJECT_CONTRACTOR_REPORT.md`

---

## 2. Existing Schema & Model Findings

- Inspected `projects`, `contractors`, `user_project_roles`, `work_packages`, and `audit_events` in PostgreSQL before editing:
  - `contractors` is a global master table (`id`, `name` unique, `status` IN `('ACTIVE', 'INACTIVE')`, contact metadata) with no single `project_id` column.
  - `projects` had `ix_projects_status` (`status` IN `('ACTIVE', 'ARCHIVED')`) and no unique index on project name.
  - `user_project_roles` had `uq_user_project_role` on `(user_id, project_id, role_id)` with zero conflicting rows in the database (`0` rows).

---

## 3. Day 5 Authorization Pre-Flight Outcome

### Multiple active roles per user/project resolved
- Adopted and enforced the **single active role per user per project** policy across DB, service, and authorization layers:
  - Added partial unique PostgreSQL index `uq_user_project_active_membership` on `user_project_roles (user_id, project_id) WHERE is_active IS true`, while retaining `uq_user_project_role` for inactive historical roles.
  - Updated `MembershipService` to reject assigning or reactivating a second concurrent role for the same `(user_id, project_id)` (`409 ACTIVE_MEMBERSHIP_EXISTS`).
  - Updated `AuthorizationService.resolve_project_context` to fail closed if more than one active row were ever present and return an unambiguous single `ProjectAuthContext`.

### Project-contractor authorization checks
- Updated `AuthorizationService.resolve_project_context` so `CONTRACTOR_SUPERVISOR` and `FIELD_ENGINEER` requests verify:
  1. Active user and active project membership in the requested project.
  2. Global `contractor.status == 'ACTIVE'`.
  3. Active `project_contractors` row (`is_active == True`) for `(project_id, contractor_id)`.
- Updated `MembershipService` so assigning or updating a contractor-scoped membership requires an active `project_contractors` association on that project (`422 CONTRACTOR_NOT_ASSOCIATED_WITH_PROJECT`), and `/memberships/assignable-contractors` returns only active contractors associated with that project.

---

## 4. Project–Contractor Association & Migration Design

- **Justification:** Adding a single `project_id` on `contractors` would falsely limit shared contractor organisations to one project; using `project_contractors` allows a project to establish and manage an independent contractor roster before work packages or contractor-user memberships exist while keeping global contractor profiles shared and historical references intact (`ondelete="RESTRICT"`).
- **New table `project_contractors` (`backend/app/models/project_contractor.py`):**
  - `id` (UUID PK), `project_id` (FK -> `projects.id` RESTRICT), `contractor_id` (FK -> `contractors.id` RESTRICT), `is_active` (Boolean server default `true`), `added_by_user_id` (nullable FK -> `users.id`), `deactivated_at` (TIMESTAMPTZ nullable), `deactivated_by_user_id` (nullable FK -> `users.id`), `created_at` / `updated_at` (TIMESTAMPTZ).
  - Constraints & indexes: `uq_project_contractor` (`project_id`, `contractor_id`), `ix_project_contractors_project_id`, `ix_project_contractors_contractor_id`, `ix_project_contractors_project_active`.
- **Day 6 Alembic revision:** `d1513d272205` (`d1513d272205_add_project_contractors_and_single_.py`) chained cleanly onto `ab699431e63d`, adding `project_contractors`, `uq_projects_name_lower`, `uq_contractors_name_lower`, and `uq_user_project_active_membership`.
- **Round-trip verified on `infrapulse_migration_test`:** `ab699431e63d -> d1513d272205 -> ab699431e63d -> d1513d272205 (head)`.

---

## 5. Project & Contractor API Endpoints & Bootstrap CLI

### Project endpoints (`/api/v1/projects`)
- `GET /api/v1/projects`: Paginated active-membership project list (`status` filter, `limit`, `offset`).
- `GET /api/v1/projects/{project_id}`: Active-member project detail (`403` concealed boundary for non-members and unknown project UUIDs).
- `PATCH /api/v1/projects/{project_id}`: `PROJECT_ADMINISTRATOR` only; updates `name` / `description`, rejects on `'ARCHIVED'` (`409`) or duplicate name (`409 PROJECT_NAME_EXISTS`).
- `POST /api/v1/projects/{project_id}/archive`: `PROJECT_ADMINISTRATOR` only; rejects if open work packages or confirmed reservations exist (`409 PROJECT_HAS_ACTIVE_WORK`), sets `ARCHIVED` preserving history.

### Contractor endpoints (`/api/v1/projects/{project_id}/contractors`)
- `GET /api/v1/projects/{project_id}/contractors`: Authorised roster view — `PROJECT_ADMINISTRATOR` sees active/inactive project links, `QUALITY_INSPECTOR` sees active project links, `CONTRACTOR_SUPERVISOR` & `FIELD_ENGINEER` receive strictly their own bound contractor record.
- `GET .../contractors/available`: `PROJECT_ADMINISTRATOR` only; globally active contractors not yet actively attached to the project.
- `POST .../contractors`: `PROJECT_ADMINISTRATOR` only; attaches existing active contractor (`201`) or reactivates prior inactive link (`200`), rejecting inactive global contractors (`422`) and duplicate active links (`409`).
- `POST .../contractors/create-and-associate`: `PROJECT_ADMINISTRATOR` only; atomically creates canonical global contractor + active project link (`409 CONTRACTOR_NAME_CONFLICT` if global name exists).
- `PATCH` / `DELETE .../contractors/{contractor_id}`: `PROJECT_ADMINISTRATOR` only; deactivates/reactivates `project_contractors` participation under project advisory lock (`LOCK_NAMESPACE_CONTRACTOR = 1002`), blocking deactivation if open work packages exist (`409`).
- `PATCH .../contractors/{contractor_id}/profile`: `PROJECT_ADMINISTRATOR` only; explicitly blocked (`409 SHARED_CONTRACTOR_PROFILE_LOCKED`) if contractor has any active or historical links outside the current project.

### Controlled CLI bootstrap (`backend/app/cli.py`)
```bash
backend/.venv/Scripts/python.exe -m app.cli create-project --name "<NAME>" --admin-email <EMAIL> [--description "<DESC>"]
```
Atomically creates `Project`, initial `PROJECT_ADMINISTRATOR` `UserProjectRole`, and `PROJECT_CREATED` + `PROJECT_ADMIN_BOOTSTRAPPED` audit rows; rolls back all writes on failure.

---

## 6. Audit Integration

Recorded transactionally into append-only `audit_events` (`PROJECT_CREATED`, `PROJECT_UPDATED`, `PROJECT_ARCHIVED`, `CONTRACTOR_CREATED`, `PROJECT_CONTRACTOR_ADDED`, `PROJECT_CONTRACTOR_REACTIVATED`, `PROJECT_CONTRACTOR_DEACTIVATED`, `CONTRACTOR_PROFILE_UPDATED`, `PROJECT_ADMIN_BOOTSTRAPPED`). Failed auth checks write zero unauthorized mutations or audit events.

---

## 7. Frontend Implementation

- Added `Projects` (`PRJ`) destination in [AppShell.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/components/layout/AppShell.tsx) and protected routes in [App.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/app/App.tsx):
  - `/projects` (`ProjectsListPage`): active-membership project directory, status filter, empty/loading/error retry states, zero public project-creation form.
  - `/projects/:projectId` (`ProjectDetailPage`): metadata/counts, role-gated links to Contractors & Memberships, Project Admin edit form, native `<dialog>` archive confirmation, read-only archived notice, `403`/`404` panels.
  - `/projects/:projectId/contractors` (`ProjectContractorsPage`): responsive roster table, contractor-scoped info banner, attach-existing & create-and-associate forms (`409` duplicate name feedback), native `<dialog>` participation deactivation/reactivation confirmation.

---

## 8. Test, Lint, Typecheck, DB & Docker Results

| Check | Command / Target | Result |
|---|---|---|
| Backend tests | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** — `29 passed, 1 warning in 52.46s` |
| Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** — `All checks passed!` |
| Mypy types | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** — `Success: no issues found in 61 source files` |
| Alembic state | `alembic -c backend/alembic.ini current / heads / check` | **PASS** — `d1513d272205 (head)`, `No new upgrade operations detected.` |
| Disposable DB round-trip | `upgrade head -> downgrade -1 -> upgrade head` on `infrapulse_migration_test` | **PASS** — returned cleanly to `d1513d272205 (head)` |
| Frontend typecheck | `npm run typecheck` (in `frontend/`) | **PASS** — exited `0` |
| Frontend ESLint | `npm run lint` (in `frontend/`) | **PASS** — exited `0` |
| Frontend Vitest | `npm test -- --run` (in `frontend/`) | **PASS** — `4` files, `14 passed` |
| Frontend Vite build | `npm run build` (in `frontend/`) | **PASS** — `vite v8.4.1`, `84 modules`, `338ms` |
| Live Compose & DB | `docker compose up -d --build backend frontend`, HTTP + DB probes | **PASS** — all 4 containers up (`db`, `seaweedfs`, `backend` healthy), `/health` `200`, `/api/v1/health` `200`, unauth `/auth/me` & `/projects` & `/contractors` `401`, `/` `200`, 18 domain tables + 4 role seeds + 0 test rows |

---

## 9. Known Issues & Limitations

- Live Playwright `/browser` visual inspection of `/projects`, `/projects/:projectId`, and `/projects/:projectId/contractors` was not executed in Day 6 (all UI component and API failure flows passed in Vitest + React Testing Library with mocked HTTP clients).
- Existing `StarletteDeprecationWarning` on `TestClient` / `httpx` forwarding remains under pinned dependency manifests.

---

## 10. Final Status

**PASS** — Project lifecycle management, global contractor master vs. project–contractor association (`project_contractors`), single-active-role DB invariant, `create-project` atomic CLI bootstrap, contractor-scoped isolation, audit trail, and React UI are implemented and verified cleanly on `main`. Ready for **Phase 1 / Week 1 / Day 7 — Geospatial Work Zones (PostGIS + Leaflet + Geoman)**.
