# InfraPulse — Project & Contractor Lifecycle Architecture

**Status:** Phase 1 / Week 1 / Day 6 Baseline  
**Authoritative implementation:**
- Models: `backend/app/models/{project,contractor,project_contractor,user_project_role}.py`
- Migration: `backend/migrations/versions/d1513d272205_add_project_contractors_and_single_.py`
- Services: `backend/app/services/{project_service,contractor_service,membership_service,authorization_service}.py`
- Routers: `backend/app/api/v1/routers/{projects,contractors,memberships}.py`
- CLI: `backend/app/cli.py`

---

## 1. Project Lifecycle

Projects (`projects`) are bounded infrastructure programmes and the primary isolation boundary across InfraPulse.

- **Statuses (`ck_projects_valid_project_status`):** `'ACTIVE'`, `'ARCHIVED'`.
- **Name uniqueness (`uq_projects_name_lower`):** Case-insensitive unique index on `lower(name)` enforced in PostgreSQL and validated in `ProjectService` (`409 PROJECT_NAME_EXISTS`).
- **`ACTIVE` -> `ARCHIVED` transition (`POST /api/v1/projects/{project_id}/archive`):**
  - Permitted exclusively for the project's active `PROJECT_ADMINISTRATOR` (`Permission.PROJECT_MANAGE`).
  - Rejected with `409 PROJECT_HAS_ACTIVE_WORK` if any non-terminal work package (`status NOT IN ('ACCEPTED', 'CANCELLED')`) or confirmed reservation (`status = 'CONFIRMED'`) exists.
  - Preserves all memberships, contractor associations, work zones, work packages, reservations, evidence, human decisions, and audit history (never hard-deletes).
  - Once `'ARCHIVED'`, project metadata (`PATCH /projects/{project_id}`), contractor roster changes, and membership modifications fail closed with `409 PROJECT_ARCHIVED`, while authorised members retain historical read access.

---

## 2. Controlled Project Bootstrap (`create-project`)

InfraPulse has no global system administrator role and exposes no unauthenticated or self-service HTTP project-creation endpoint. New projects are provisioned by an operator via CLI:

```bash
backend/.venv/Scripts/python.exe -m app.cli create-project \
  --name "North Quay Utility Renewal — Package NQ-04" \
  --admin-email admin@infrapulse.example.com \
  --description "Utility corridor renewal"
```

Transactional guarantees in `ProjectService.create_project_cli`:
1. Validates non-blank name (1–200 chars) and case-insensitive uniqueness (`uq_projects_name_lower`).
2. Verifies the target initial administrator user exists in `users` and has `is_active = true`.
3. Atomically inserts `projects` (`status = 'ACTIVE'`), `user_project_roles` (`PROJECT_ADMINISTRATOR`, `is_active = true`), and two audit events (`PROJECT_CREATED` and `PROJECT_ADMIN_BOOTSTRAPPED`).
4. Rolls back the entire transaction if any step fails, leaving zero orphan projects.

---

## 3. Initial & Ongoing Administrator Assignment

- Initial `PROJECT_ADMINISTRATOR` is established atomically during `create-project` (or via `assign-project-role` on an existing project).
- Subsequent roles are administered via `/api/v1/projects/{project_id}/memberships` by an active `PROJECT_ADMINISTRATOR`.
- Day 6 database invariant (`uq_user_project_active_membership` partial unique index on `(user_id, project_id) WHERE is_active IS true`) enforces **at most one active role per user per project** while retaining deactivated historical role rows (`uq_user_project_role` on `(user_id, project_id, role_id)`).

---

## 4. Global Contractor Identity vs. Project Participation

InfraPulse separates four distinct concepts:
1. **Global Contractor Identity (`contractors`):** Canonical contractor master record (`id`, `name` unique via `uq_contractors_name` & `uq_contractors_name_lower`, `status` IN `('ACTIVE', 'INACTIVE')`, optional contact metadata). No single `project_id` column exists on `contractors`, allowing a contractor organisation to participate in multiple projects.
2. **Project–Contractor Participation (`project_contractors`):** Explicit join model (`id`, `project_id`, `contractor_id`, `is_active`, `added_by_user_id`, `deactivated_at`, `deactivated_by_user_id`, `created_at`, `updated_at`, unique `(project_id, contractor_id)`). Tracks active/inactive participation on a specific project without altering other projects or duplicating contractor profile fields.
3. **User Project Membership (`user_project_roles`):** Links a `User` to a `Project`, a `Role`, and (for contractor-scoped roles) an actively associated `Contractor`.
4. **Work Package Assignment (`work_packages`):** Binds planned/executed work to `(project_id, contractor_id)`.

---

## 5. Contractor Membership & Authorization Validation

For `CONTRACTOR_SUPERVISOR` and `FIELD_ENGINEER`:
- **On assignment / update (`MembershipService`):** `contractor_id` is mandatory (`422`), global contractor must exist (`404`) and be `'ACTIVE'` (`422`), **and** `project_contractors` must contain an active row (`is_active = true`) linking `(project_id, contractor_id)` (`422 CONTRACTOR_NOT_ASSOCIATED_WITH_PROJECT`).
- **On every protected HTTP request (`AuthorizationService.resolve_project_context`):** Re-validates against PostgreSQL that the user's `users.is_active`, `user_project_roles.is_active`, `contractors.status == 'ACTIVE'`, and `project_contractors.is_active` all hold. Deactivating a project–contractor association revokes access on the very next request without waiting for JWT expiry.

---

## 6. Contractor Isolation

- `GET /api/v1/projects/{project_id}/contractors`:
  - `PROJECT_ADMINISTRATOR`: full project roster (active and optionally inactive associations).
  - `QUALITY_INSPECTOR`: active project contractor roster needed for QA context (`include_inactive` ignored).
  - `CONTRACTOR_SUPERVISOR` & `FIELD_ENGINEER`: repository query filters strictly to `contractor_id = auth.contractor_id` and active association; other contractors' rows are never returned.
- Cross-project URL UUID probing fails closed (`403 PROJECT_ACCESS_DENIED` on project routes; `404 RESOURCE_NOT_FOUND` in `enforce_contractor_scope`), concealing external projects and contractor associations.

---

## 7. Shared Contractor Profile Update Policy

- Canonical `contractors.name`, contact fields, and global `status` are shared across projects.
- Project-scoped activation/deactivation is handled exclusively on `project_contractors` (`PATCH` / `DELETE /api/v1/projects/{project_id}/contractors/{contractor_id}`).
- Canonical profile edits (`PATCH /api/v1/projects/{project_id}/contractors/{contractor_id}/profile`) are permitted for a `PROJECT_ADMINISTRATOR` **only** when the contractor has zero associations, memberships, or work packages (active or historical) in any other project; shared multi-project contractors return `409 SHARED_CONTRACTOR_PROFILE_LOCKED`.
- Global contractor deactivation (`contractors.status = 'INACTIVE'`) remains an operator-level administrative action, never an ordinary project admin HTTP toggle.

---

## 8. Association Deactivation & Reactivation

- Deactivating `project_contractors` sets `is_active = false`, records `deactivated_at` (UTC) and `deactivated_by_user_id`, preserves the global `contractors` row, historical `work_packages`, `user_project_roles`, and `audit_events`, and rejects deactivation if non-terminal work packages remain open (`409 CONTRACTOR_HAS_ACTIVE_WORK`).
- Reactivation (`POST /contractors` or `PATCH /contractors/{id}` with `is_active = true`) verifies the global contractor remains `'ACTIVE'` and reactivates the existing row without creating duplicates.

---

## 9. Audit Event Behaviour

All project and contractor mutations insert append-only rows into `audit_events` inside the same database transaction:
- `PROJECT_CREATED`, `PROJECT_UPDATED`, `PROJECT_ARCHIVED`
- `CONTRACTOR_CREATED`, `CONTRACTOR_PROFILE_UPDATED`
- `PROJECT_CONTRACTOR_ADDED`, `PROJECT_CONTRACTOR_REACTIVATED`, `PROJECT_CONTRACTOR_DEACTIVATED`
- `PROJECT_ADMIN_BOOTSTRAPPED` (during initial CLI bootstrap)

Failed authorization checks return `401`/`403`/`404` and commit zero business or audit mutations.
