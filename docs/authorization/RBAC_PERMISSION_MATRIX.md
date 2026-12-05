# InfraPulse — Four-Role RBAC & Project Membership Authorization

**Status:** Phase 1 / Week 1 / Day 5 Baseline  
**Authoritative implementation:**
- Permissions registry: `backend/app/core/permissions.py`
- Advisory lock helper: `backend/app/db/locks.py`
- Authorization dependencies: `backend/app/api/v1/dependencies.py`
- Authorization & membership services: `backend/app/services/authorization_service.py`, `backend/app/services/membership_service.py`
- Bootstrap CLI: `backend/app/cli.py`

---

## 1. Four Official Project Roles

InfraPulse enforces strictly four project-scoped role codes backed by the PostgreSQL `roles` catalogue (`ck_roles_valid_role_code`) and `RoleCode` enum:

| Role Code | Scope | Primary Responsibility | Key Restrictions |
|---|---|---|---|
| `PROJECT_ADMINISTRATOR` | Single project | Administer project settings, memberships, contractors, work zones, and activity rules | Cannot record `ACCEPTED`/`REWORK_REQUIRED` decisions unless independently assigned `QUALITY_INSPECTOR`; not global |
| `CONTRACTOR_SUPERVISOR` | Contractor within one project | Manage contractor work packages, request/monitor reservations, oversee field engineers and evidence | Strictly scoped to bound `contractor_id`; cannot administer memberships or record QA decisions |
| `FIELD_ENGINEER` | Contractor within one project | View authorised packages/zones, execute assigned work, submit required evidence | Strictly scoped to bound `contractor_id` (and package assignment in execution modules); cannot manage memberships or QA decisions |
| `QUALITY_INSPECTOR` | Single project | Review submitted evidence and advisory AI findings; record official human QA decisions | Sole role with `inspection:decide`; cannot alter contractor packages, assign roles, or act across projects |

No global administrator or fifth custom role exists.

---

## 2. Centralized Role-to-Permission Matrix

Defined in `backend/app/core/permissions.py` (`ROLE_PERMISSIONS`):

| Permission | `PROJECT_ADMINISTRATOR` | `CONTRACTOR_SUPERVISOR` | `FIELD_ENGINEER` | `QUALITY_INSPECTOR` |
|---|---|---|---|---|
| `project:read` | Yes | Yes | Yes | Yes |
| `project:manage` | Yes | No | No | No |
| `membership:read` | Yes | No | No | No |
| `membership:manage` | Yes | No | No | No |
| `contractor:read` | Yes | Yes | Yes | Yes |
| `work_zone:read` | Yes | Yes | Yes | Yes |
| `work_zone:manage` | Yes | No | No | No |
| `work_package:read` | Yes | Yes *(own contractor)* | Yes *(own contractor / assigned)* | Yes |
| `work_package:manage` | Yes | Yes *(own contractor)* | No | No |
| `reservation:read` | Yes | Yes *(own contractor)* | Yes *(own contractor / assigned)* | Yes |
| `reservation:manage` | Yes | Yes *(own contractor)* | No | No |
| `evidence:read` | Yes | Yes *(own contractor)* | Yes *(assigned / own contractor)* | Yes |
| `evidence:submit` | Yes *(audited)* | Yes *(own contractor)* | Yes *(assigned / own contractor)* | No |
| `inspection:read` | Yes | No | No | Yes |
| `inspection:decide` | No | No | No | **Yes (Exclusive)** |
| `audit:read` | Yes | No | No | Yes |

**Domain boundary notes:**
- Granting a capability in `ROLE_PERMISSIONS` does **not** bypass object-level ownership checks (`contractor_id`, `assigned_engineer_id`, or workflow state machines).
- AI findings (`ai_findings`) remain advisory and can never emit `human_decisions` (`ACCEPTED` / `REWORK_REQUIRED`).

---

## 3. Project Membership Rules

Memberships are stored in `user_project_roles` (`uq_user_project_role` on `(user_id, project_id, role_id)`):

1. Global user accounts (`users`) confer **no** automatic project permissions.
2. Each membership is bound to one explicit `project_id`.
3. A user may hold distinct roles across different projects (e.g., `PROJECT_ADMINISTRATOR` on Project A and `FIELD_ENGINEER` on Project B).
4. Inactive memberships (`is_active = false`) never grant access.
5. `CONTRACTOR_SUPERVISOR` and `FIELD_ENGINEER` memberships **must** reference an existing `ACTIVE` contractor organisation (`contractor_id IS NOT NULL`).
6. `PROJECT_ADMINISTRATOR` and `QUALITY_INSPECTOR` memberships **must not** be bound to a contractor (`contractor_id IS NULL`).
7. Duplicate active memberships for `(user_id, project_id, role_id)` are rejected (`409 DUPLICATE_ACTIVE_MEMBERSHIP`).
8. Assigning a previously deactivated `(user_id, project_id, role_id)` row reactivates that record instead of inserting a duplicate row.
9. Once established on a project, at least one active `PROJECT_ADMINISTRATOR` membership must always remain active (`409 LAST_PROJECT_ADMIN_REQUIRED`), enforced under a transaction-scoped PostgreSQL advisory lock (`pg_advisory_xact_lock` namespace `1001`).

---

## 4. Contractor Scoping Rules

- **Schema model (`contractors`):** In the InfraPulse 17-table baseline, `contractors` is a shared organisation directory (`id`, `name`, `status`) participating across projects via `user_project_roles` and `work_packages`.
- **Assignment check:** Contractor-scoped roles validate that `contractor_id` exists (`404`) and `contractor.status == 'ACTIVE'` (`422`).
- **Runtime scope check (`AuthorizationService.enforce_contractor_scope`):**
  1. Verify `resource_project_id == auth.project_id` first; cross-project resource access raises `404 RESOURCE_NOT_FOUND` (preventing cross-project resource enumeration even when `contractor_id` matches).
  2. For contractor-scoped roles (`CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`), verify `auth.contractor_id` is populated and matches `resource_contractor_id` (`403 CONTRACTOR_SCOPE_DENIED` otherwise).
  3. Never trust client-supplied `contractor_id` or `role_code` claims from request payloads or JWT claims.

---

## 5. Authentication vs. Authorization Distinction

| Concern | Responsibility | Authority Source | Dependency |
|---|---|---|---|
| **Authentication** | Who is the caller and is their token valid? | Signed PyJWT + `users.is_active` + `users.token_version` | `get_current_user` |
| **Authorization** | Does caller belong to `project_id` with an active role/permission/contractor scope? | PostgreSQL `user_project_roles` + `roles` + `projects` + `ROLE_PERMISSIONS` | `get_project_membership`, `require_project_roles`, `require_project_permission`, `require_contractor_scope` |

Access tokens **do not** store authoritative project roles or contractor IDs. Deactivating a user membership or changing their role in PostgreSQL revokes or updates authorization immediately on the next request without waiting for JWT expiration.

---

## 6. Membership Lifecycle & Audit Events

- **Assign (`POST /api/v1/projects/{project_id}/memberships`):** Creates active row (`201`) -> `PROJECT_MEMBERSHIP_ASSIGNED`, or reactivates prior inactive row (`200`) -> `PROJECT_MEMBERSHIP_REACTIVATED`.
- **Update (`PATCH /api/v1/projects/{project_id}/memberships/{membership_id}`):** Changes role, contractor link, or active status under project advisory lock -> emits `PROJECT_MEMBERSHIP_ROLE_CHANGED`, `PROJECT_MEMBERSHIP_CONTRACTOR_CHANGED`, `PROJECT_MEMBERSHIP_DEACTIVATED`, and/or `PROJECT_MEMBERSHIP_REACTIVATED`.
- **Soft-Deactivate (`DELETE /api/v1/projects/{project_id}/memberships/{membership_id}`):** Marks `is_active = false`, sets `deactivated_at` (UTC) and `deactivated_by_user_id`; never physically deletes membership or audit history.

All audit rows write append-only to `audit_events` in the same database transaction with `actor_user_id`, `actor_role_code`, `project_id`, `entity_id`, `request_id`, UTC timestamp (`occurred_at`), and validated/sanitized `details_json` (never passwords, hashes, tokens, signed URLs, raw bytes, or internal `object_key` paths; enforced by `backend/app/core/audit_sanitizer.py`, unconditional SQLAlchemy ORM/session guards, separated least-privilege DB role `infrapulse_runtime` holding `SELECT`/`INSERT` only on `audit_events`, and unconditional `ENABLE ALWAYS` PostgreSQL triggers `trg_audit_events_immutable` + `trg_audit_events_no_truncate`). See [AUDIT_IMMUTABILITY_HARDENING.md](../security/AUDIT_IMMUTABILITY_HARDENING.md).

### Audit Trail & Inspection Timeline Read Access (Day 18)
- **`GET /api/v1/projects/{project_id}/audit-events`:** Strictly restricted to roles holding `audit:read` (`PROJECT_ADMINISTRATOR` and `QUALITY_INSPECTOR`). `CONTRACTOR_SUPERVISOR` and `FIELD_ENGINEER` receive `403 PERMISSION_DENIED`. Enforces project scoping, `UtcDatetime` boundary validation (`422` on naive timestamps or `start_date > end_date`), deterministic `(occurred_at DESC, id DESC)` pagination, and read-time sanitization of `details`.
- **`GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-timeline`:** Uses existing `evidence:read` permission plus `_authorize_work_package` (contractor and assigned-engineer isolation; `404` across projects) and returns only execution/evidence/inspection events belonging strictly to that work package, never leaking project-wide administrative audit records or internal storage keys.

---

## 7. Initial Project Administrator Bootstrap Procedure

Because no global administrator exists and self-registration is forbidden, the first `PROJECT_ADMINISTRATOR` on a newly created project is provisioned through an operator-run backend CLI command:

```bash
backend/.venv/Scripts/python.exe -m app.cli assign-project-role \
  --project-id <PROJECT_UUID> \
  --email <EXISTING_USER_EMAIL> \
  --role PROJECT_ADMINISTRATOR
```

Safeguards:
- Requires an already-existing project in `projects` and an existing active user in `users`.
- Never accepts passwords on the CLI and never fabricates projects or users.
- Records `PROJECT_ADMIN_BOOTSTRAPPED` in `audit_events` (`via_cli: true`).
- Subsequent memberships are managed via `/api/v1/projects/{project_id}/memberships` by an active `PROJECT_ADMINISTRATOR`.

---

## 8. Error Handling & Cross-Project Isolation

- **`401 UNAUTHENTICATED` (`WWW-Authenticate: Bearer`):** Missing, expired, malformed, tampered, or revoked JWT, or inactive `users` account.
- **`403 FORBIDDEN` (`PROJECT_ACCESS_DENIED`, `INSUFFICIENT_PROJECT_ROLE`, `PERMISSION_DENIED`, `CONTRACTOR_SCOPE_DENIED`):** Authenticated user lacks active membership in `project_id`, project exists vs. non-existent `project_id` is indistinguishable for non-members, role lacks required capability, or contractor-scoped caller attempts cross-contractor access.
- **`404 NOT_FOUND` (`MEMBERSHIP_NOT_FOUND`, `RESOURCE_NOT_FOUND`):** Target sub-resource does not exist inside the authorized project (including cross-project resource UUID lookups).
- **`409 CONFLICT` (`DUPLICATE_ACTIVE_MEMBERSHIP`, `MEMBERSHIP_ROLE_CONFLICT`, `LAST_PROJECT_ADMIN_REQUIRED`):** Lifecycle invariant conflict.
- **`422 VALIDATION_ERROR` (`CONTRACTOR_REQUIRED`, `CONTRACTOR_NOT_APPLICABLE`, `CONTRACTOR_INACTIVE`, `USER_INACTIVE`):** Invalid request payload or role/contractor pairing.

---

## 9. Using Authorization Dependencies in Future Routes (Phase 2 / Phase 3)

Example usage in routers:

```python
@router.post("/projects/{project_id}/work-packages/{work_package_id}/inspections")
def record_human_decision(
    project_id: uuid.UUID,
    work_package_id: uuid.UUID,
    payload: InspectionDecisionCreate,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.INSPECTION_DECIDE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
) -> ...:
    ...
```

For contractor-scoped entities (work packages, reservations, evidence):

```python
authz_service.enforce_contractor_scope(
    auth,
    resource_project_id=work_package.project_id,
    resource_contractor_id=work_package.contractor_id,
    resource_assigned_engineer_id=work_package.assigned_engineer_id,
    require_engineer_assignment=True,
)
```
