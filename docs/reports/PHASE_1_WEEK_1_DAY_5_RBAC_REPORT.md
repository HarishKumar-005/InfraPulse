# INFRAPULSE — PHASE 1 / WEEK 1 / DAY 5 RBAC REPORT

**Phase / Week / Day:** Phase 1 / Week 1 / Day 5 — Four-Role RBAC & Project Membership  
**Date:** 2026-12-03  
**Final Status:** **PASS**

---

## 1. Git Branch & Working-Tree Status

- **Current branch (`git branch --show-current`):** `main` (no branches created, switched, renamed, or deleted).
- **Pre-existing uncommitted Day 1–Day 4 files preserved:** untouched (`.env.example`, `scripts/agent_hooks/guard_policy.py`, `.dockerignore`, `scripts/verify_infra.py`, Day 3 `d0cbec7f6c49`, Day 4 `8e26a8724235`, `auth.py`, `auth_service.py`, `test_models_and_schema.py`, `test_auth.py`, `docs/reports/PHASE_1_WEEK_1_DAY_4_AUTHENTICATION_REPORT.md`, and auth frontend components).
- **Day 5 modified files:**
  - `backend/app/models/user.py`
  - `backend/app/models/user_project_role.py`
  - `backend/app/repositories/user_repository.py`
  - `backend/app/api/v1/dependencies.py`
  - `backend/app/api/v1/routers/__init__.py`
  - `backend/app/cli.py`
  - `frontend/src/app/App.tsx`
  - `frontend/src/index.css`
- **Day 5 created files:**
  - `backend/migrations/versions/ab699431e63d_add_user_project_role_lifecycle_columns.py`
  - `backend/app/core/permissions.py`
  - `backend/app/db/locks.py`
  - `backend/app/repositories/membership_repository.py`
  - `backend/app/repositories/project_repository.py`
  - `backend/app/repositories/contractor_repository.py`
  - `backend/app/schemas/membership.py`
  - `backend/app/services/authorization_service.py`
  - `backend/app/services/membership_service.py`
  - `backend/app/api/v1/routers/memberships.py`
  - `backend/tests/test_rbac_memberships.py`
  - `frontend/src/types/membership.ts`
  - `frontend/src/services/membershipApi.ts`
  - `frontend/src/features/memberships/MembershipsPage.tsx`
  - `frontend/src/features/memberships/MembershipsPage.test.tsx`
  - `docs/authorization/RBAC_PERMISSION_MATRIX.md`
  - `docs/reports/PHASE_1_WEEK_1_DAY_5_RBAC_REPORT.md`

---

## 2. Existing Files Inspected

- Backend authentication & dependencies: `backend/app/core/security.py`, `backend/app/core/config.py`, `backend/app/api/v1/dependencies.py`, `backend/app/api/v1/error_handlers.py`, `backend/app/api/v1/routers/auth.py`, `backend/app/api/v1/routers/__init__.py`, `backend/app/services/auth_service.py`, `backend/app/repositories/user_repository.py`, `backend/app/repositories/audit_repository.py`, `backend/app/schemas/auth.py`, `backend/app/cli.py`.
- Models & schema: `backend/app/db/base.py`, `backend/app/models/{role,user,user_project_role,project,contractor,work_package,audit_event}.py`, `backend/migrations/versions/d0cbec7f6c49_initial_schema_and_reference_data.py`, `backend/tests/{conftest,test_models_and_schema,test_auth}.py`.
- Verified schema nuance: `contractors` has `id`, `name` (unique), `status` (`ACTIVE`/`INACTIVE`), contact metadata, and timestamps—with **no** `project_id` column. Contractor organisations participate across projects via `user_project_roles` and `work_packages`; contractor-project isolation is enforced on both `user_project_roles` assignments (active contractor status + role pairing) and domain resource checks (`enforce_contractor_scope`).
- Frontend UI & styles: `DESIGN.md`, `frontend/src/index.css`, `frontend/src/app/{App,App.test}.tsx`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/hooks/useAuth.ts`, `frontend/src/services/apiClient.ts`, `frontend/src/features/auth/{AuthContext,LoginPage,ProfilePage,AuthFlow.test}.tsx`.

---

## 3. Centralized Role-to-Permission Matrix

Implemented in `backend/app/core/permissions.py` (`RoleCode`, `Permission`, `ROLE_PERMISSIONS`) and documented in `docs/authorization/RBAC_PERMISSION_MATRIX.md`:

- **`PROJECT_ADMINISTRATOR`**: `project:read`, `project:manage`, `membership:read`, `membership:manage`, `contractor:read`, `work_zone:read`, `work_zone:manage`, `work_package:read`, `work_package:manage`, `reservation:read`, `reservation:manage`, `evidence:read`, `evidence:submit`, `inspection:read`, `audit:read`. (No `inspection:decide`.)
- **`CONTRACTOR_SUPERVISOR`** *(contractor-scoped)*: `project:read`, `contractor:read`, `work_zone:read`, `work_package:read`, `work_package:manage`, `reservation:read`, `reservation:manage`, `evidence:read`, `evidence:submit`.
- **`FIELD_ENGINEER`** *(contractor-scoped)*: `project:read`, `contractor:read`, `work_zone:read`, `work_package:read`, `reservation:read`, `evidence:read`, `evidence:submit`.
- **`QUALITY_INSPECTOR`**: `project:read`, `contractor:read`, `work_zone:read`, `work_package:read`, `reservation:read`, `evidence:read`, `inspection:read`, **`inspection:decide` (exclusive)**, `audit:read`.

---

## 4. Membership Data Model & Database Migration

- **Model updates (`backend/app/models/user_project_role.py`, `user.py`):** Extended `user_project_roles` with the minimum required lifecycle columns without adding any extra table or altering the 4 seeded role rows:
  - `is_active` (`Boolean`, `NOT NULL`, server default `true`)
  - `assigned_by_user_id` (`Uuid`, FK `users.id` `ON DELETE SET NULL`, nullable)
  - `deactivated_at` (`DateTime(timezone=True)`, nullable)
  - `deactivated_by_user_id` (`Uuid`, FK `users.id` `ON DELETE SET NULL`, nullable)
  - `updated_at` (`DateTime(timezone=True)`, `NOT NULL`, server default `now()`)
  - Added composite index `ix_user_project_roles_project_active` on `(project_id, is_active)` while preserving `uq_user_project_role` (`user_id, project_id, role_id`).
- **Day 5 Alembic revision:** `ab699431e63d` (`ab699431e63d_add_user_project_role_lifecycle_columns.py`), chained onto `8e26a8724235` (both `d0cbec7f6c49` and `8e26a8724235` remain untouched).
- **Migration checks:**
  - `alembic -c backend/alembic.ini current` / `heads`: `ab699431e63d (head)`
  - `alembic -c backend/alembic.ini check`: `No new upgrade operations detected.`
  - `infrapulse_migration_test` disposable DB round-trip (`8e26a8724235 -> ab699431e63d -> 8e26a8724235 -> ab699431e63d (head)`): **PASS**
  - PostgreSQL schema verification: 17 domain tables intact + 4 official roles intact + 0 leftover test rows.

---

## 5. Authorization Dependency Architecture

- **`get_current_user` (`backend/app/api/v1/dependencies.py`):** Remains strictly authentication-only (`HTTPBearer`, PyJWT verification, `users.is_active`, `users.token_version`).
- **`get_project_membership`:** Resolves active `UserProjectRole` rows from PostgreSQL for `(current_user.id, project_id)` and constructs `ProjectAuthContext` (rejecting missing or inactive memberships consistently with HTTP `403 PROJECT_ACCESS_DENIED`).
- **`require_project_roles(*roles)` & `require_project_permission(permission)`:** Evaluate resolved PostgreSQL memberships against the allowed role set and `ROLE_PERMISSIONS` matrix (`403` on failure).
- **`require_contractor_scope(permission)` & `AuthorizationService.enforce_contractor_scope(...)`:** Enforce `resource_project_id == auth.project_id` (`404` on cross-project resource lookup) and `resource_contractor_id == auth.contractor_id` (`403` for contractor-scoped roles), ignoring client-supplied roles or contractor IDs.
- **Advisory locking (`backend/app/db/locks.py`):** `acquire_project_advisory_lock` runs `SELECT pg_advisory_xact_lock(:ns, :key)` (`LOCK_NAMESPACE_MEMBERSHIP = 1001`) before re-checking active admin count and actor status inside membership mutations, with row locking via `with_for_update(of=UserProjectRole)`.

---

## 6. Membership Management API (`/api/v1/projects/{project_id}/memberships`)

Implemented in `backend/app/api/v1/routers/memberships.py` and `backend/app/services/membership_service.py` (all protected strictly by `require_project_permission(Permission.MEMBERSHIP_READ | Permission.MEMBERSHIP_MANAGE)`):

| Method & Path | Purpose | Key Invariants & Status Codes |
|---|---|---|
| `GET /api/v1/projects/{project_id}/memberships` | Paginated membership list (`include_inactive`, `role_code`, `limit`, `offset`) | `PROJECT_ADMINISTRATOR` only; `200`, `401`, `403` |
| `GET .../memberships/assignable-users` | Active user directory lookup for admin assignment UI | `PROJECT_ADMINISTRATOR` only; `200` |
| `GET .../memberships/assignable-contractors` | Active contractor lookup for admin assignment UI | `PROJECT_ADMINISTRATOR` only; `200` |
| `POST /api/v1/projects/{project_id}/memberships` | Assign existing active user or safely reactivate prior inactive row | `201` (created) / `200` (reactivated); `409` duplicate active; `422` role/contractor mismatch or inactive target/contractor |
| `PATCH /api/v1/projects/{project_id}/memberships/{membership_id}` | Update `role_code`, `contractor_id`, or `is_active` under advisory lock | `200`; `404` cross-project/missing; `409` last-admin protection / role conflict |
| `DELETE /api/v1/projects/{project_id}/memberships/{membership_id}` | Soft-deactivate (`is_active=false`, UTC `deactivated_at`, `deactivated_by_user_id`) | `200`; `409` last-admin protection; never deletes audit history |

---

## 7. Bootstrap CLI Usage

Added `assign-project-role` subcommand to `backend/app/cli.py`:

```bash
backend/.venv/Scripts/python.exe -m app.cli assign-project-role \
  --project-id <PROJECT_UUID> \
  --email <EXISTING_USER_EMAIL> \
  --role PROJECT_ADMINISTRATOR
```

Verified `--help` output and full database execution: verifies existing project + active user, enforces role/contractor pairing, acquires project advisory lock, never accepts CLI passwords, never fabricates users or projects, and writes `PROJECT_ADMIN_BOOTSTRAPPED` (`via_cli: true`) to `audit_events`.

---

## 8. Audit Integration

All membership lifecycle changes append atomically to `audit_events` inside the mutation transaction:
- `PROJECT_ADMIN_BOOTSTRAPPED`
- `PROJECT_MEMBERSHIP_ASSIGNED`
- `PROJECT_MEMBERSHIP_ROLE_CHANGED`
- `PROJECT_MEMBERSHIP_CONTRACTOR_CHANGED`
- `PROJECT_MEMBERSHIP_DEACTIVATED`
- `PROJECT_MEMBERSHIP_REACTIVATED`

Each record persists `project_id`, `actor_user_id`, `actor_role_code`, `action`, `entity_type="user_project_role"`, `entity_id`, UTC `occurred_at`, `request_id`, and safe `details_json` (no JWTs, passwords, or hashes). Failed authorization requests write no mutations or unauthorized audit rows.

---

## 9. Frontend Implementation

Implemented `/projects/:projectId/members` in `frontend/src/features/memberships/MembershipsPage.tsx`, `frontend/src/types/membership.ts`, `frontend/src/services/membershipApi.ts`, and `frontend/src/app/App.tsx`:

- Preserves existing `AuthContext` in-memory token storage, `apiClient`, `/login`, `/profile`, and `ProtectedRoute`.
- Applies `DESIGN.md` warm survey paper (`#F2F0E8`), drafting white (`#FFFFFF`), 1px hairlines (`#C9CBC7`), Survey Blue (`#315A73`), and Hazard Crimson (`#A8323A`); never uses Approval Pine (`#276247`).
- Implements semantic responsive membership table (`@container (width < 640px)` card stacking), filter controls (`include_inactive`, `role_code`), controlled Assign Membership form (existing active users only, strictly 4 official roles, conditional contractor selector), Edit Membership panel, and native `<dialog>` confirmation modal for deactivation/reactivation (`autofocus` on `Cancel`).
- Handles `401` (automatic session clearance & redirect to `/login`), `403` (safe forbidden notice hiding admin forms), and `404` gracefully without Day 6 project/contractor CRUD.

---

## 10. Test & Verification Results

| Check | Command / Target | Observed Result |
|---|---|---|
| Backend test suite | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** — `25 passed, 1 warning in 39.41s` (Day 1–5 tests including 2-session `ThreadPoolExecutor` lock race test) |
| Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** — `All checks passed!` |
| Mypy typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** — `Success: no issues found in 53 source files` |
| Alembic state | `alembic -c backend/alembic.ini current / heads / check` | **PASS** — `ab699431e63d (head)`, `No new upgrade operations detected.` |
| Disposable DB round-trip | `upgrade head -> downgrade -1 -> upgrade head` on `infrapulse_migration_test` | **PASS** — cleanly returned to `ab699431e63d (head)` |
| Frontend TypeScript | `npm run typecheck` (in `frontend/`) | **PASS** — exited `0` |
| Frontend ESLint | `npm run lint` (in `frontend/`) | **PASS** — exited `0` |
| Frontend Vitest | `npm test -- --run` (in `frontend/`) | **PASS** — `3` files, `8 passed` |
| Frontend production build | `npm run build` (in `frontend/`) | **PASS** — `vite v8.4.1`, 79 modules in `390ms` |
| Live Compose & endpoints | `docker compose up -d --build backend frontend` + `httpx` | **PASS** — `/health` `200`, `/api/v1/health` `200`, `/api/v1/auth/me` `401 Bearer`, `/memberships` `401 Bearer`, frontend `/` `200` |

---

## 11. Security Verification & Scope Distinction

- JWT payload role tampering cannot elevate permissions because project roles and contractor scope are always resolved fresh from PostgreSQL `user_project_roles`.
- Membership deactivation or role changes revoke/alter authorization on the very next HTTP request.
- Sole active `PROJECT_ADMINISTRATOR` invariant holds under concurrent multi-session PostgreSQL updates via transaction-scoped `pg_advisory_xact_lock`.
- Scope boundary preserved: Project CRUD, Contractor CRUD, Work-Zone CRUD/Leaflet/Geoman, Work-Package/Reservation/Dependency engines, Evidence upload, and Human Inspection endpoints remain unimplemented future work using these authorization dependencies.

---

## 12. Known Issues & Notes

- **Live `/browser` walkthrough:** Component behavior (`MembershipsPage.test.tsx`, `AuthFlow.test.tsx`, `App.test.tsx`) passed in Vitest + Testing Library; a live Playwright `/browser` visual check was not run during Day 5 and remains scheduled alongside upcoming project/map workflows.
- **Test warning:** Existing `StarletteDeprecationWarning` for `TestClient` with `httpx` persists from pinned dependency versions; all 25 backend tests passed.

---

## 13. Final Status

**PASS** — Four-role RBAC permission matrix, PostgreSQL membership lifecycle & concurrency lock protection, project/contractor-scoped FastAPI dependencies, membership administration API & UI, bootstrap CLI, and audit integration are complete and verified. Ready for **Phase 1 / Week 1 / Day 6 — Project & Contractor Management**.
