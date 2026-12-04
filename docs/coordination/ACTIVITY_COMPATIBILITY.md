# InfraPulse — Activity Catalogue & Symmetric Compatibility Policy

**Phase / Week / Day:** Phase 2 / Week 2 / Day 8  
**Authoritative references:** `docs/PRD.md`, `docs/ARCHITECTURE.md`, `AGENTS.md`

---

## 1. Global Activity Catalogue

InfraPulse stores infrastructure activity types in PostgreSQL table `activity_types` (`backend/app/models/activity_type.py`).  
Records with `project_id IS NULL` form the shared **global activity catalogue** available to every project without duplicating rows across projects. Unique partial index `uq_activity_types_global_code` enforces case-exact uniqueness of global `code` values (`WHERE project_id IS NULL`).

Initial seeded global activities (revision `d0cbec7f6c49`):

| Code | Name | Default Active |
|---|---|---|
| `ROAD_CUTTING` | Road Cutting | `true` |
| `UNDERGROUND_CABLE_INSTALLATION` | Underground Cable Installation | `true` |
| `ROAD_RESTORATION` | Road Restoration | `true` |

Global activity records are read-only reference items in project-scoped APIs and cannot be altered or deleted through project compatibility endpoints.

---

## 2. Project-Specific Activity Semantics

Records in `activity_types` with `project_id = <project_uuid>` represent **project-specific activities** scoped strictly to a single project. Partial unique index `uq_activity_types_project_code` enforces uniqueness per `(project_id, code)` (`WHERE project_id IS NOT NULL`).

Security and isolation rules:
- A project-specific activity is visible only inside its owning project's effective catalogue.
- Unrelated projects can never read, reference, or configure rules against another project's private activities.
- Cross-project activity references fail with HTTP `404 ACTIVITY_NOT_FOUND` (identical to non-existent IDs) to prevent cross-project enumeration.

*Schema note:* While the `activity_types` table supports `project_id`, `code`, `name`, `description`, and `is_active`, project-level activity creation/deactivation CRUD endpoints are intentionally deferred per Day 8 scope; the Day 8 API exposes a read-only effective catalogue (`GET /api/v1/projects/{project_id}/activities`).

---

## 3. Effective Project Catalogue

For any authorised project member, the effective project catalogue merges:
1. Global activities (`project_id IS NULL`).
2. Project-specific activities (`project_id == requested_project_id`).

Inactive activities (`is_active = false`) are excluded by default (`include_inactive=false`) and are always rejected by compatibility creation/update and compatibility resolution (`422 ACTIVITY_INACTIVE`). Global rows are returned once with `scope = "GLOBAL"` and `project_id = null`; project-scoped rows return `scope = "PROJECT"` and their `project_id`.

---

## 4. Project-Scoped Compatibility Storage

Compatibility rules live in `activity_compatibility` (`backend/app/models/activity_compatibility.py`). Every row belongs strictly to one `project_id` (`ON DELETE CASCADE`) and references:
- Canonical `activity_a_id`, `activity_b_id` (`FK -> activity_types.id`, `ON DELETE RESTRICT`)
- `rule` (`CHECK rule IN ('COMPATIBLE', 'INCOMPATIBLE')`)
- Optional `reason` (`Text`)
- `updated_by` (`FK -> users.id`, `ON DELETE RESTRICT`)
- Timezone-aware UTC `created_at` and `updated_at`

Even when both activities are global (such as `ROAD_CUTTING` and `UNDERGROUND_CABLE_INSTALLATION`), rules remain completely isolated per project: Project A's configuration has zero effect on Project B.

---

## 5. `COMPATIBLE` Semantics

`rule = "COMPATIBLE"` states that the two activity types **may coexist** even if two reservations intersect spatially (`ST_Intersects`) and overlap in UTC time (`existing_start < requested_end AND requested_start < existing_end`).

---

## 6. `INCOMPATIBLE` Semantics

`rule = "INCOMPATIBLE"` states that the two activity types **must not overlap simultaneously in space and time**.  
An `INCOMPATIBLE` rule does **not** forbid using both activities in the same project or even in the same work zone across non-overlapping `[start, end)` UTC intervals or disjoint polygons. Conflict blocking occurs only when all three dimensions hold (spatial intersection + UTC overlap + incompatible rule).

---

## 7. Unconfigured Fail-Closed Behaviour

No `UNCONFIGURED` rule row is stored in PostgreSQL (`activity_compatibility` permits only `COMPATIBLE` and `INCOMPATIBLE`).  
When no compatibility row exists for `(project_id, canonical_a, canonical_b)`, `ActivityCompatibilityService.resolve_compatibility(...)` **fails closed**:
- `status`: `"ACTIVITY_RULE_UNCONFIGURED"`
- `is_compatible`: `False`
- `is_configured`: `False`
- `rule`: `None`
- `reason_code`: `"ACTIVITY_RULE_UNCONFIGURED"`

No global default, activity-name heuristic, or category fallback is ever substituted for a missing rule. Deleting an existing rule restores unconfigured fail-closed behaviour.

---

## 8. Canonical Activity Pair Ordering

Compatibility is symmetric: `(A, B)` and `(B, A)` describe one relationship.  
`canonicalize_activity_pair(activity_a_id, activity_b_id)` orders UUIDs deterministically by raw big-endian unsigned byte value (`a.bytes <= b.bytes`), matching PostgreSQL's `uuid <= uuid` comparison enforced by `ck_activity_compatibility_canonical_activity_pair_order` (`activity_a_id <= activity_b_id`) and `uq_activity_compatibility_pair` (`UNIQUE (project_id, activity_a_id, activity_b_id)`).

- Submitting `(B, A)` resolves, inserts, updates, or deletes the exact same canonical `(A, B)` record as `(A, B)`.
- Self-pairs `(A, A)` satisfy `activity_a_id <= activity_b_id` and are explicitly supported (e.g., configuring `ROAD_CUTTING + ROAD_CUTTING = INCOMPATIBLE` per PRD Section 8.2).
- Concurrent upserts serialize cleanly under project-scoped PostgreSQL advisory lock `LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY = 1004` (`pg_advisory_xact_lock`) plus savepoint-protected `IntegrityError` handling against `uq_activity_compatibility_pair`.

---

## 9. API Endpoints (Base `/api/v1`)

| Method & Path | Permission | Purpose |
|---|---|---|
| `GET /projects/{project_id}/activities` | `project:read` | Return effective project activity catalogue (`GLOBAL` + owning `PROJECT` active records; `include_inactive=true` optional). |
| `GET /projects/{project_id}/activity-compatibility` | `project:read` | List all configured compatibility rules for the project (no implicit/synthetic pairs). |
| `PUT /projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}` | `project:manage` | Idempotently create (`201`, `mutation_status="CREATED"`) or update (`200`, `mutation_status="UPDATED"` or `"UNCHANGED"`) a canonicalized rule (`rule`: `COMPATIBLE` \| `INCOMPATIBLE`, optional `reason`). |
| `DELETE /projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}` | `project:manage` | Delete the canonicalized project compatibility rule (`200`), reverting the pair to `ACTIVITY_RULE_UNCONFIGURED` while preserving activity catalogue rows. |

---

## 10. Authorization

Authorization is resolved fresh per request from PostgreSQL (`AuthorizationService` + `backend/app/core/permissions.py`):
- **Unauthenticated / inactive user:** HTTP `401 UNAUTHENTICATED`.
- **Non-member / non-existent project:** HTTP `403 PROJECT_ACCESS_DENIED`.
- **Reads (`GET`):** All 4 active project roles (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`) hold `project:read`.
- **Mutations (`PUT`, `DELETE`):** Strictly restricted to active `PROJECT_ADMINISTRATOR` (`project:manage`). Contractor supervisors, field engineers, and quality inspectors receive HTTP `403 PERMISSION_DENIED`.
- **Archived projects:** Authorised reads remain available; `PUT` and `DELETE` fail closed with HTTP `409 PROJECT_ARCHIVED`.
- **Cross-project protection:** Both `activity_a_id` and `activity_b_id` are verified to be global or owned by `auth.project_id` on every read resolution and mutation.

---

## 11. Audit Events

Every effective rule change inserts an append-only row into `audit_events` inside the same database transaction:
- `ACTIVITY_COMPATIBILITY_CREATED`
- `ACTIVITY_COMPATIBILITY_UPDATED`
- `ACTIVITY_COMPATIBILITY_DELETED`

Recorded fields include `project_id`, `actor_user_id`, `actor_role_code`, `entity_type="activity_compatibility"`, `entity_id`, UTC `occurred_at`, `request_id`, and `details_json` (`canonical_activity_a_id`, `canonical_activity_b_id`, `activity_a_code`, `activity_b_code`, `previous_rule`, `new_rule`, `previous_reason`, `new_reason`).  
Identical idempotent `PUT` requests (`mutation_status="UNCHANGED"`) and failed validation/authorization requests do **not** write duplicate or spurious audit records.

---

## 12. Integration with Future Day 11/12 Reservation Conflict Engine

The Day 11 conflict preview service and Day 12 transactional reservation service will call:

```python
resolution = activity_compatibility_service.resolve_compatibility(
    session,
    project_id=project_id,
    activity_a_id=requested_activity_type_id,
    activity_b_id=existing_reservation.activity_type_id,
)
```

Whenever a candidate existing reservation overlaps both spatially (`ST_Intersects`) and temporally (half-open UTC interval overlap `[start_at, end_at)`):
1. If `resolution.status == "COMPATIBLE"`, that overlapping pair is permitted.
2. If `resolution.status == "INCOMPATIBLE"`, the reservation conflict engine records a hard conflict (`ACTIVITY_INCOMPATIBILITY`) alongside the spatial and temporal overlap references.
3. If `resolution.status == "ACTIVITY_RULE_UNCONFIGURED"`, the reservation conflict engine fails closed and rejects the reservation with `ACTIVITY_RULE_UNCONFIGURED` until a `PROJECT_ADMINISTRATOR` configures the pair.
