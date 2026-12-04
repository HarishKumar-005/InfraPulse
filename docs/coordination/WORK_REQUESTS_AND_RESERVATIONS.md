# InfraPulse — Work Requests & 3D Reservation Conflict Engine

**Phase / Week / Day:** Phase 2 / Week 2 / Day 9  
**Authoritative references:** `AGENTS.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/geospatial/WORK_ZONE_GEOMETRY_AND_MAP.md`, `docs/coordination/ACTIVITY_COMPATIBILITY.md`

---

## 1. Schema Reuse & Lifecycle Mapping

Day 9 reuses the existing PostgreSQL + PostGIS schema (`d1513d272205` head; no migration required):
- **`work_packages`:** stores contractor-owned work requests (`project_id`, `contractor_id`, `work_zone_id`, `activity_type_id`, `assigned_engineer_id`, `title`, `description`, `status`, UTC `planned_start_at < planned_end_at`, `created_by`).
- **`reservations`:** stores spatial-temporal slot allocations (`reserved_geometry geometry(MultiPolygon, 4326)`, `ix_reservations_geometry_gist`, `ix_reservations_active_window` on `(project_id, status, start_at, end_at)`, UTC `start_at < end_at`, `status IN ('CONFIRMED', 'CANCELLED')`).

### Existing Lifecycle States Applied
Per `ck_work_packages_valid_work_package_status` and `backend/app/models/reservation.py`:
- **Clear submission (`CLEAR`):** persists `WorkPackage` with `status = "RESERVED"` and creates an atomic `Reservation` with `status = "CONFIRMED"` and `reserved_geometry` snapshotted from the active `WorkZone.geometry` (`MultiPolygon`, SRID 4326).
- **Blocked submission (`BLOCKED`):** persists `WorkPackage` with `status = "REQUESTED"` (submitted for reservation, awaiting reschedule or administrator compatibility configuration) and creates **no** `Reservation` (`reservation = null`), returning structured `conflict_check` diagnostics.

---

## 2. Work-Request Submission Endpoint

`POST /api/v1/projects/{project_id}/work-packages` (`HTTP 201`)

### Request Body (`WorkPackageCreateRequest`, `extra="forbid"`)
- `title` (also accepts `package_title` alias): non-blank string, max 200 characters.
- `description` *(optional)*: max 2000 characters.
- `work_zone_id`: UUID of an `ACTIVE` `WorkZone` in `{project_id}`.
- `activity_type_id`: UUID of an active `ActivityType` that is global (`project_id IS NULL`) or scoped to `{project_id}`.
- `planned_start_at`, `planned_end_at`: timezone-aware datetimes normalized to UTC with `planned_start_at < planned_end_at`.

### Server-Authoritative Checks
1. **Role & Contractor Binding:** Only an active `CONTRACTOR_SUPERVISOR` in `{project_id}` may submit. `contractor_id` is resolved exclusively from the database membership (`UserProjectRole` + active `Contractor` + active `ProjectContractor`). Client-supplied `contractor_id` or `status` fields are rejected (`422 VALIDATION_ERROR`).
2. **Project State:** Archived projects fail closed (`409 PROJECT_ARCHIVED`).
3. **Zone State:** Missing or cross-project zones return `404 WORK_ZONE_NOT_FOUND`; non-`ACTIVE` (`DRAFT`, `SUSPENDED`, `ARCHIVED`) zones return `409 WORK_ZONE_NOT_ACTIVE`.
4. **Activity Scope:** Missing or cross-project activities return `404 ACTIVITY_NOT_FOUND`; inactive activities return `422 ACTIVITY_INACTIVE`.

---

## 3. Three-Dimensional Conflict Predicate & Day 8 Compatibility Integration

Under project-scoped advisory lock `LOCK_NAMESPACE_RESERVATION = 2001` (`pg_advisory_xact_lock`), `ReservationRepository.list_overlapping_confirmed_for_geometry` queries `reservations` in `project_id` matching **all** pre-compatibility overlap criteria:

1. `Reservation.status == "CONFIRMED"` (`CANCELLED` reservations and external projects are excluded).
2. **Half-open UTC time overlap:** `existing.start_at < requested_end_at AND existing.end_at > requested_start_at`. Adjacent windows (e.g. `[09:00, 11:00)` and `[11:00, 13:00)`) do **not** overlap.
3. **PostGIS spatial intersection:** `ST_Intersects(Reservation.reserved_geometry, requested_geometry)` using `ix_reservations_geometry_gist` without SRID reprojection wrapping. Boundary contact counts as intersection; disjoint concave shapes sharing a bounding box do **not** produce false positives.

For **every** spatially and temporally overlapping `CONFIRMED` reservation (ordered by `start_at`, `id`), `WorkRequestService` calls `ActivityCompatibilityService.resolve_compatibility(...)`:

| Resolver Result | Engine Action |
|---|---|
| `COMPATIBLE` | Permitted; does not block. |
| `INCOMPATIBLE` | Appends conflict with `reason_code = "ACTIVITY_INCOMPATIBILITY"`. |
| `ACTIVITY_RULE_UNCONFIGURED` | Fails closed; appends conflict with `reason_code = "ACTIVITY_RULE_UNCONFIGURED"`. |

All relevant overlapping conflicts are returned in `conflict_check.conflicts[]` so supervisors see every blocking reservation in a single response.

---

## 4. Concurrency Safety & Atomicity

`WorkRequestService.submit_work_request` executes the entire validate -> overlap-query -> insert-work-package -> optional insert-reservation -> insert-audit sequence inside a single database transaction guarded by `acquire_project_advisory_lock(session, namespace=LOCK_NAMESPACE_RESERVATION, project_id=auth.project_id)` and `session.expire_all()`. Two independent concurrent requests for overlapping incompatible slots serialize cleanly: only the first confirms (`RESERVED` + `CONFIRMED`), while the second observes the committed reservation and returns `BLOCKED` (`REQUESTED`, `reservation: null`).

---

## 5. Additional Read Endpoints (`GET`)

- `GET /api/v1/projects/{project_id}/work-packages`: Lists authorised work packages (`Permission.WORK_PACKAGE_READ`), automatically scoped to own contractor for `CONTRACTOR_SUPERVISOR` and assigned packages for `FIELD_ENGINEER`.
- `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}`: Returns an authorised work package detail (`404` across projects, `403` across contractors or unassigned engineers).
- `GET /api/v1/projects/{project_id}/reservations`: Lists project reservations (`Permission.RESERVATION_READ`) with optional `status` and `work_package_id` filters.

---

## 6. Audit Events

Every submission writes append-only `audit_events` rows atomically in the same transaction:
- `WORK_PACKAGE_REQUESTED` (includes resulting status, outcome, and `request_id`).
- `RESERVATION_CONFIRMED` (on `CLEAR`, without large raw GeoJSON/geometry blobs).
- `RESERVATION_BLOCKED` (on `BLOCKED`, with `reason_code` and conflicting reservation references).

---

## 7. Known Pending Scope (Dependency Gate — FR-09)

Task dependencies (`task_dependencies`) and predecessor readiness evaluation (`BLOCKED` vs `READY_TO_START`) are intentionally deferred to **Day 10**. Accordingly, Day 9 transitions cleared work packages to `RESERVED` without evaluating predecessor `ACCEPTED` status yet; full FR-09 dependency enforcement remains pending Day 10 implementation.
