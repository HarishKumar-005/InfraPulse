# InfraPulse — Reservation Lifecycle, Readiness Inspection & Impact Graph

**Phase / Week / Day:** Phase 2 / Week 2 / Day 12  
**Scope:** Non-persistent advisory reservation conflict preview, explicit cancellation of eligible confirmed reservations, dedicated read-only readiness inspection, project-scoped transitive dependency impact graph, and integration into the Day 11 React Coordination Workspace.

---

## 1. Domain & Migration Status

No new Alembic migration was needed for Day 12; the schema stays at `d1513d272205 (head)` with existing `reservations`, `work_packages`, `task_dependencies`, `activity_compatibility`, `work_zones`, and `audit_events` tables.

---

## 2. Backend API Endpoints & Authorization

Implemented across [`backend/app/api/v1/routers/work_packages.py`](../../backend/app/api/v1/routers/work_packages.py) and [`backend/app/api/v1/routers/dependencies.py`](../../backend/app/api/v1/routers/dependencies.py):

| Method & Path | Authorization & Scope | Persistence / Audit |
|---|---|---|
| `POST /api/v1/projects/{project_id}/reservations/check` | `CONTRACTOR_SUPERVISOR` with active membership and active contractor association *(intentionally supervisor-scoped as the request pre-flight check, diverging from the earlier `PRD.md` matrix draft)* | Read-only advisory check (`session.rollback()`); writes zero `WorkPackage`, `Reservation`, or `AuditEvent` rows; `is_advisory: true` |
| `POST /api/v1/projects/{project_id}/reservations/{reservation_id}/cancel` | `PROJECT_ADMINISTRATOR` (project-wide) or `CONTRACTOR_SUPERVISOR` (own active contractor only) | Atomic cancellation (`Reservation.status = 'CANCELLED'`, `WorkPackage.status = 'CANCELLED'`, `AuditEvent` `RESERVATION_CANCELLED`); idempotent on repeat (`ALREADY_CANCELLED`) |
| `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/readiness` | `Permission.WORK_PACKAGE_READ` + contractor / assigned-engineer scope (`require_engineer_assignment=True`) | Read-only (`is_ready`, `blocking_predecessors`, `calculated_status`, `is_status_consistent`, `inconsistency_reason`); zero writes |
| `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/impact-graph` | `Permission.WORK_PACKAGE_READ` + complete-graph scope check (`PROJECT_WIDE_ROLES` see full graph; contractor/engineer users receive `403 CONTRACTOR_SCOPE_DENIED` or `ENGINEER_ASSIGNMENT_REQUIRED` if any reachable node is outside scope) | Read-only project-scoped recursive `WITH RECURSIVE ... UNION` traversal returning deduplicated `ROOT`, `ANCESTOR`, and `DESCENDANT` vertices and directed edges; zero writes |

---

## 3. Core Service Invariants

### 3.1 Advisory Reservation Conflict Preview (`WorkRequestService.check_reservation_availability`)
- Reuses shared `_evaluate_reservation_conflicts(...)` against active project work zones, active activities, half-open UTC overlap (`existing_start < requested_end AND requested_start < existing_end`), PostGIS `ST_Intersects`, and symmetric `activity_compatibility` rules (`INCOMPATIBLE` blocks; unconfigured pairs fail closed with `ACTIVITY_RULE_UNCONFIGURED`).
- Only `CONFIRMED` reservations participate in overlap checks; `CANCELLED` reservations are ignored.
- Calls `session.rollback()` before returning `ReservationCheckResponse` so preview requests never persist `WorkPackage`, `Reservation`, or `AuditEvent` records, and never weaken or bypass authoritative lock-serialized checks on `POST /work-packages`.

### 3.2 Explicit Reservation Cancellation (`WorkRequestService.cancel_reservation`)
- Rejects blank/whitespace-only `reason` (`ReservationCancelRequest` schema validation) and `ARCHIVED` projects (`409 PROJECT_ARCHIVED`).
- Acquires project-scoped advisory locks in canonical global lock order `LOCK_NAMESPACE_RESERVATION (2001)` -> `LOCK_NAMESPACE_DEPENDENCY (2002)`, locks `Project` (`FOR SHARE`) and `Reservation` + joined `WorkPackage` (`FOR UPDATE`).
- Conceals cross-project reservation IDs with `404 RESERVATION_NOT_FOUND`.
- Evaluates contractor ownership (`CONTRACTOR_SUPERVISOR` limited to own active contractor; cross-contractor `403 CONTRACTOR_SCOPE_DENIED`) **before** inspecting reservation status so cross-contractor callers cannot probe status.
- Idempotently returns `mutation_status: "ALREADY_CANCELLED"` when `Reservation.status == "CANCELLED"` without appending duplicate audit records.
- Allows cancelling `CONFIRMED` reservations only when `WorkPackage.status` is in `{"RESERVED", "BLOCKED", "READY_TO_START"}` (`409 RESERVATION_CANCELLATION_NOT_ALLOWED` for `IN_PROGRESS`, `EVIDENCE_PENDING`, `UNDER_INSPECTION`, `REWORK_REQUIRED`, `ACCEPTED`, or other disallowed states).
- Atomically sets `Reservation.status = "CANCELLED"`, stores `cancellation_reason`, sets `WorkPackage.status = "CANCELLED"`, emits `RESERVATION_CANCELLED` audit event with safe payload metadata, and commits.

### 3.3 Dedicated Read-Only Readiness Inspection (`DependencyService.get_work_package_readiness`)
- Enforces `Permission.WORK_PACKAGE_READ` + project/contractor/engineer scope (`404 WORK_PACKAGE_NOT_FOUND` on cross-project IDs) without taking write locks or mutating rows.
- Returns `WorkPackageReadinessDetailResponse` (`work_package_status`, `reservation_status`, `is_ready`, `has_confirmed_reservation`, `predecessor_count`, `accepted_predecessor_count`, `blocking_predecessors`, `calculated_status`, `is_status_consistent`, `inconsistency_reason`).
- Surfaces any mismatch between persisted `work_package_status` and computed readiness (`is_status_consistent: false` with explanatory `inconsistency_reason`) instead of silently overwriting database state during a `GET`.

### 3.4 Project-Scoped Dependency Impact Graph (`DependencyService.get_work_package_impact_graph`)
- Executes PostgreSQL `WITH RECURSIVE ... UNION` upstream (ancestors) and downstream (descendants) traversals (`DependencyRepository.get_impact_graph`), deduplicating visited nodes globally per direction without artificial depth cutoffs, and orders `nodes` and `edges` deterministically.
- Verifies project membership and contractor/assignment scope across **every reachable node** in the project graph before returning (`403 CONTRACTOR_SCOPE_DENIED` or `ENGINEER_ASSIGNMENT_REQUIRED` if any reachable ancestor or descendant falls outside a restricted user's scope, rather than returning a silently truncated subgraph).

---

## 4. Coordination Workspace Frontend Integration

Integrated into the Day 11 React Coordination Workspace without adding external graph or modal libraries:

- **`WorkRequestFormPanel.tsx` & `ConflictResultCard.tsx`:** Added `Check availability` action (`POST /reservations/check`) with explicit advisory `PREVIEW` banners (`Preview Persistence: NONE (ADVISORY)`), `Focus Work Zone on Map` boundary focus, and unchanged authoritative `Create work package` persistence.
- **`WorkPackagesAndReservationsPanel.tsx`:** Added `Cancel reservation` on eligible `CONFIRMED` reservations, native `<dialog>` confirmation enforcing a required non-empty cancellation reason, `ALREADY_CANCELLED` and `409` feedback banners, and automatic invalidation of work packages, reservations, readiness, and impact-graph queries.
- **`DependencyReadinessPanel.tsx`:** Connected `GET /readiness` (including `Readiness state mismatch detected` warning banner when `is_status_consistent === false`) and `GET /impact-graph` (tiered `Upstream Ancestors`, `Selected Work Package`, `Downstream Descendants`, directed links, and clean `403` scope fallback).
