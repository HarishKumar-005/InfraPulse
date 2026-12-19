# P0 — Platform Administration & Project Provisioning Implementation Report

**Project:** InfraPulse  
**Branch:** `v4.0`  
**Scope:** P0 Direct Platform Administrator Landing, Optional Self-Assignment During Project Creation, Post-Creation Feedback & Navigation, and P1 UI Role Scope Clarification

---

## 1. Executive Summary & Implementation Decision

Implemented cohesive UX and provisioning improvements across the backend and frontend without modifying InfraPulse's existing RBAC or project-isolation boundaries:

- **Direct Platform Administrator landing:** A `PLATFORM_ADMINISTRATOR` holding zero active project memberships now transitions straight from `/` (`MyWorkspacePage.tsx`) to `/platform-admin` once memberships resolve, instead of landing on an intermediate *"Open Platform Administration"* gateway card.
- **Optional creator self-assignment (`assign_creator_as_project_admin`):** Added an opt-in checkbox (`"Also assign me as the initial Project Administrator"`) to the Create Project modal and backend contract. When enabled, `PlatformAdminService.create_project` atomically creates the project and assigns a real `UserProjectRole` (`PROJECT_ADMINISTRATOR`) to the server-authenticated `auth.user_id` within one PostgreSQL transaction.
- **Strict RBAC & isolation preserved:** Omitting or leaving `assign_creator_as_project_admin=false` preserves delegated direct assignment and onboarding invitations without granting the creator project access. `PROJECT_ADMINISTRATOR` remains strictly project-scoped and cannot create projects or access installation-wide user endpoints.

---

## 2. Initial Architecture Audit

Audit of the live repository confirmed:

1. **Role evaluation (`backend/app/core/permissions.py`, `backend/app/api/v1/dependencies.py`):** `PlatformRoleCode.PLATFORM_ADMINISTRATOR` holds global `PlatformPermission` capabilities evaluated from active `user_platform_roles` rows, while `RoleCode` (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`) is strictly project-scoped via `user_project_roles`.
2. **Project creation (`backend/app/api/v1/routers/platform_admin.py`, `backend/app/services/platform_admin_service.py`):** `POST /api/v1/platform-admin/projects` calls `PlatformAdminService.create_project`, requiring `PlatformPermission.PLATFORM_PROJECT_CREATE` and creating the project plus its initial `PROJECT_ADMINISTRATOR` (direct membership or invitation) atomically under advisory locks (`LOCK_NAMESPACE_PLATFORM_ADMIN`, `LOCK_NAMESPACE_MEMBERSHIP`).
3. **Landing & navigation (`frontend/src/features/dashboard/MyWorkspacePage.tsx`, `frontend/src/components/layout/AppShell.tsx`):** `AppShell` and `MyWorkspacePage` share `['projects', 'my-workspace']` (`projectApi.listAll`). Previously, `MyWorkspacePage` rendered an intermediate gateway card whenever `isPlatformAdmin && workspaceState.kind === 'NO_PROJECTS'`.

---

## 3. Existing Behavior & Identified UX Problems

1. **Unnecessary gateway hop on login:** Zero-project Platform Administrators landed on `/` and saw an interstitial card linking to `/platform-admin`.
2. **Two-account / two-step handoff friction:** Creating a project required selecting or inviting another user (or manually issuing a second API call after creation) before the creator could configure zones, contractors, checklists, or work packages on the project.
3. **Role-scope ambiguity on `/projects`:** Regular `PROJECT_ADMINISTRATOR` users saw *"Projects"* without a clear inline explanation that project administration is scoped per project while creation is governed by Platform Administration.
4. **Uniform post-creation banner:** All direct assignments displayed generic text without a direct `Open Project Workspace` link when the creator self-assigned.

---

## 4. Files Created / Modified

| File | Purpose |
|---|---|
| `backend/app/schemas/platform_admin.py` | Added `assign_creator_as_project_admin: bool = False` + mutual-exclusion `model_validator` on `PlatformProjectCreateRequest`; added `creator_assigned_as_project_admin: bool = False` on `PlatformProjectCreateResponse`. |
| `backend/app/services/platform_admin_service.py` | Resolved initial admin strictly from `auth.user_id` when `assign_creator_as_project_admin=True`, preserving single-transaction atomicity and audit metadata (`self_assigned`). |
| `backend/tests/test_platform_administration.py` | Added `test_platform_admin_optional_self_assignment_rbac_atomicity_and_audit` covering RBAC denials, mutual exclusion, legacy default, self-assignment isolation, global role invariance, audit metadata, and rollback. |
| `frontend/src/types/platformAdmin.ts` | Added `assign_creator_as_project_admin?` and `creator_assigned_as_project_admin?`. |
| `frontend/src/features/dashboard/MyWorkspacePage.tsx` | Replaced zero-project Platform Admin gateway card with `<Navigate to="/platform-admin" replace />`. |
| `frontend/src/features/platform-admin/PlatformAdminPage.tsx` | Added `"Also assign me as the initial Project Administrator"` checkbox, mutual-exclusion field disabling, double-submit guard, scenario-specific post-creation banners (`Open Project Workspace` link when self-assigned), and clarified Platform Admin header copy. |
| `frontend/src/features/projects/ProjectsListPage.tsx` | Updated subtitle and empty-state copy to clarify project-scoped administration vs Platform Administration provisioning. |
| `frontend/src/features/dashboard/RoleAwareWorkspaces.test.tsx` | Updated zero-project Platform Admin root landing test to expect direct `/platform-admin` landing while preserving non-admin empty-project state assertions. |
| `frontend/src/features/layout/P1VisualHierarchy.test.tsx` | Updated account-switch test (`ADMIN_USER` -> `PLATFORM_ADMIN_USER`) to verify direct landing on `Platform Administration`. |
| `frontend/src/features/platform-admin/PlatformAdminPage.test.tsx` | Disambiguated existing label query and added two integration tests covering optional self-assignment, disabled conflicting inputs, payload contract, error form preservation, delegated direct assignment, and `/projects` role-scope clarity. |
| `docs/ux/P0-PLATFORM-ADMIN-PROJECT-PROVISIONING-IMPLEMENTATION-REPORT.md` | This implementation report. |

---

## 5. Platform Administrator Landing Implementation

- **Scenario A (Platform Admin with 0 active project memberships):** While `projectApi.listAll` is pending, `MyWorkspacePage` displays `<CardListSkeleton cards={3} />` (preventing unauthorized/empty-state flashes). Once `workspaceState.kind === 'NO_PROJECTS'` resolves for `isPlatformAdmin`, `MyWorkspacePage` returns `<Navigate to="/platform-admin" replace />`.
- **Scenario B (Platform Admin with ≥ 1 active project membership):** `workspaceState.kind === 'PROJECT_WORKSPACE'` renders the user's assigned project workspace (`FieldEngineerWorkspace`, `QualityInspectorWorkspace`, `ContractorSupervisorWorkspace`, or `ProjectAdministratorWorkspace`) without forced redirects.
- **Scenarios C & D (Normal Project Admin & other project roles):** Unchanged landing and project-scoped workspace resolution.
- **Loop & deep-link safety:** Redirect only evaluates inside `/` (`MyWorkspacePage.tsx`), never on `/platform-admin` or project routes; refresh and direct URLs stay intact.

---

## 6. Optional Self-Assignment Backend & Frontend Implementation

### Backend (`PlatformProjectCreateRequest` & `PlatformAdminService.create_project`)
- `assign_creator_as_project_admin: bool = False` (backward-compatible default `False`).
- `model_validator(mode="after")` rejects requests combining `assign_creator_as_project_admin=True` with `initial_admin_user_id`, `initial_admin_email`, or `send_invitation=True` (`HTTP 422`).
- Server-side principal enforcement: `target_admin` is resolved via `auth.user_id` (`self._resolve_active_user(session, user_id=auth.user_id, email=None)`) — client-supplied identity fields are rejected/ignored for self-assignment.
- Creates a real `UserProjectRole` (`RoleCode.PROJECT_ADMINISTRATOR`, `contractor_id=None`, `assigned_by_user_id=auth.user_id`) and keeps `user_platform_roles` untouched.

### Frontend (`PlatformAdminPage.tsx`)
- Added `"Also assign me as the initial Project Administrator"` checkbox inside the `Initial Project Administrator *` fieldset with the supporting explanation: *"Select this option to give your current account project-scoped administrator access immediately after project creation."*
- Checking self-assignment clears `initialAdminUserId` / `initialAdminEmail`, switches mode to `direct`, displays the authenticated user summary, and disables both radio options and the alternative user/email inputs.
- Unchecked behavior preserves both direct user selection (`Select project administrator...`) and email invitation workflows unchanged.

---

## 7. Transaction & Audit-Event Behavior

- Project creation, `LOCK_NAMESPACE_MEMBERSHIP` lock acquisition, `UserProjectRole` creation, `PROJECT_CREATED` audit event (`details_json["self_assigned"]`), and `PROJECT_ADMIN_BOOTSTRAPPED` audit event (`actor_role_code="PLATFORM_ADMINISTRATOR"`, `details_json["self_assigned"]`) share one SQLAlchemy transaction (`session.commit()` / `session.rollback()`).
- Verified via `monkeypatch` fault injection on `AuditRepository.create_event`: raising mid-transaction rolls back cleanly leaving zero `Project` or `UserProjectRole` rows in PostgreSQL.

---

## 8. Post-Creation Navigation & Feedback

- **Self-assignment enabled (`creator_assigned_as_project_admin === true`):** Shows `"Project created successfully. You are now its Project Administrator."` plus a primary `Open Project Workspace` link to `/projects/${projectId}` (after invalidating `['projects']` and `['platform-admin']` caches so `AppShell` and project guards resolve the new membership cleanly).
- **Delegated direct assignment:** Shows `"Project \"<name>\" created successfully. <email> is now its active Project Administrator."` with a `View in Project Register` button and no workspace jump button when the creator lacks membership.
- **Invitation issued:** Shows `"Project created successfully. The initial Project Administrator invitation has been issued."` with an explicit note that the recipient must complete invitation onboarding before gaining active access, alongside the SMTP/fallback link banner.
- **Error handling & double-submit guard:** `handleCreateSubmit` ignores clicks while `createProjectMutation.isPending` and `onError` preserves entered form fields while rendering `createError`.

---

## 9. RBAC & Security Verification

- **Platform Admin without project membership (delegated creation):** Verified `GET /api/v1/projects/{delegated_id}/work-zones` returns `403`.
- **Platform Admin with self-assigned `PROJECT_ADMINISTRATOR` membership:** Verified `GET /api/v1/projects` returns only the self-assigned project, `PATCH /api/v1/projects/{self_proj_id}` and `GET /work-zones` return `200`, `QUALITY_INSPECTOR`-only `POST /inspection-decision` returns `403`, and unrelated projects without membership return `403`.
- **Project roles (`PROJECT_ADMINISTRATOR`, `FIELD_ENGINEER`, ordinary active user):** Verified `POST /api/v1/platform-admin/projects` (including `assign_creator_as_project_admin=True`) returns `403`, and `/projects` renders no `Create Project` button for regular Project Administrators.

---

## 10. Database & Migration Impact

- **Zero schema or migration changes required.** Existing `projects`, `user_project_roles`, `user_platform_roles`, `project_invitations`, and `audit_events` tables support optional creator self-assignment natively.
- `alembic check` confirmed: `No new upgrade operations detected.`

---

## 11. Responsive Design & Accessibility Verification

- Uses shared `Dialog`, `Input` (`ui-check` checkbox/radio styling), `Select`, `Button`, `Alert`, and `Link` primitives preserving InfraPulse's light survey-paper design system.
- Checkbox has explicit `htmlFor="create-proj-self-assign"`, disabled inputs reflect programmatic `disabled={assignSelfAsProjectAdmin}` state, and automated `axe-core` tests in `P1AccessibilityAxe.test.tsx` (including `PlatformAdminPage` dialogs and tabs, `/`, and `/projects`) passed cleanly with zero critical/serious accessibility violations.

---

## 12. Automated Tests & Exact Observed Results

All checks below ran after the final edit on their respective stack:

| Check | Command | Observed Result |
|---|---|---|
| Backend Lint | `backend\.venv\Scripts\python.exe -m ruff check backend` | **PASS** (`All checks passed!`) |
| Backend Typecheck | `backend\.venv\Scripts\python.exe -m mypy backend/app` | **PASS** (`Success: no issues found in 142 source files`) |
| Migration Drift | `backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check` | **PASS** (`No new upgrade operations detected.`) |
| Full Backend Suite | `backend\.venv\Scripts\python.exe -m pytest backend/tests -q` | **PASS** (`200 passed, 1 warning in 312.16s (0:05:12)`) |
| Frontend Typecheck | `npm --prefix frontend run typecheck` | **PASS** (`tsc -b --noEmit`) |
| Frontend Lint | `npm --prefix frontend run lint` | **PASS** (`eslint .`) |
| Full Frontend Suite | `npm --prefix frontend test -- --run` | **PASS** (`39 passed (39)`, `184 passed (184)` in `100.44s`) |
| Production Build | `npm --prefix frontend run build` | **PASS** (`built in 801ms`) |

*(Note: Backend pytest emitted 1 pre-existing Alembic `path_separator` deprecation warning.)*

---

## 13. Docker & Runtime Verification

| Check | Observed Result |
|---|---|
| `docker compose config -q` | **PASS** |
| `docker compose up -d --build --no-deps backend frontend` | **PASS** (`infrapulse-backend` recreated & healthy; `infrapulse-frontend` recreated & started; `infrapulse-db` & `infrapulse-seaweedfs` healthy) |
| `GET http://localhost:8000/api/v1/health` | **PASS** (`{"status":"ok","service":"InfraPulse API","environment":"development","vision_enabled":false}`) |
| `GET http://localhost:5173` | **PASS** (`200`) |
| Live OpenAPI Schema (`http://localhost:8000/api/v1/openapi.json`) | **PASS** (`req_field: True` for `assign_creator_as_project_admin`, `resp_field: True` for `creator_assigned_as_project_admin`) |

---

## 14. Browser Walkthrough Status

- **Live interactive browser walkthrough:** **NOT EXECUTED** in this run so `.env` credentials remained unread/unexposed and no synthetic test projects were written into the persistent `infrapulse` dev database.
- Interactive UI workflows (login redirect for 0-project Platform Admin, checkbox state toggling, mutual-exclusion disabling, request payload verification, post-creation feedback banners, and unauthorized access checks) were verified through React Router + Vitest DOM integration tests (`PlatformAdminPage.test.tsx`, `RoleAwareWorkspaces.test.tsx`, `P1VisualHierarchy.test.tsx`) and live PostgreSQL FastAPI `TestClient` tests (`test_platform_administration.py`).

---

## 15. Known Limitations & Remaining Risks

1. **No dedicated `POST /projects` endpoint for project-scoped users:** Retained intentionally per architectural invariant; `PROJECT_ADMINISTRATOR` remains project-scoped.
2. **Existing direct-login redirect from deep links:** If an unauthenticated Platform Admin navigates directly to a deep project link before logging in, `LoginPage` honors React Router `state.from` first; if they sign in to `/` cleanly (standard login), `MyWorkspacePage` routes 0-project Platform Admins straight to `/platform-admin`.
3. **Interactive visual verification in a real browser viewport (`390×844` / `1440×900`):** Deferred unless run intentionally with clean-up against an isolated seed.

---

## 16. Acceptance Checklist

| Requirement | Status | Verification Basis |
|---|---|---|
| Platform Admin with 0 project memberships lands directly on `/platform-admin` | **Implemented & Tested** | `MyWorkspacePage.tsx`, `RoleAwareWorkspaces.test.tsx`, `P1VisualHierarchy.test.tsx` |
| Platform Admin with ≥1 project membership keeps normal project workspace access | **Implemented & Tested** | `RoleAwareWorkspaces.test.tsx` |
| `PROJECT_ADMINISTRATOR` and project roles cannot create projects | **Implemented & Tested** | `test_platform_administration.py`, `PlatformAdminPage.test.tsx` |
| Optional `"Also assign me as the initial Project Administrator"` checkbox & mutual exclusion | **Implemented & Tested** | `PlatformAdminPage.tsx`, `platform_admin.py`, `test_platform_administration.py`, `PlatformAdminPage.test.tsx` |
| Genuine project-scoped `UserProjectRole`, transactional atomicity, and audit continuity | **Implemented & Tested** | `platform_admin_service.py`, `test_platform_administration.py` |
| Accurate post-creation feedback & navigation (`Open Project Workspace`, direct, invitation) | **Implemented & Tested** | `PlatformAdminPage.tsx`, `PlatformAdminPage.test.tsx` |
| Clearer role scope wording on `/projects` & `/platform-admin` | **Implemented & Tested** | `ProjectsListPage.tsx`, `PlatformAdminPage.tsx`, `PlatformAdminPage.test.tsx` |
| Backend, frontend, and Docker build/runtime verification | **Implemented & Tested** | `200` pytest passed, `184` vitest passed, `vite build`, `ruff`, `mypy`, `alembic check`, Docker healthy |
| Live interactive browser walkthrough with dev DB credentials | **Not Executed (Deferred)** | Documented in Section 14 |
