# InfraPulse — Task Dependencies & Readiness Engine

**Phase / Week / Day:** Phase 2 / Week 2 / Day 10  
**Scope:** Project-scoped prerequisite DAG configuration, PostgreSQL cycle validation, readiness state machine, Day 9 reservation integration, and downstream acceptance recomputation hook (completing FR-09).

---

## 1. Domain Model & Database Schema

No Alembic migration was required for Day 10; the existing normalized tables (at head `d1513d272205`) already provide all required persistence and constraints:

- **`task_dependencies`** (`backend/app/models/task_dependency.py`)
  - Directed edge: `predecessor_work_package_id` → `successor_work_package_id`
  - `is_mandatory` (`Boolean`, default `True`)
  - `created_by` → `users.id`, `created_at` (timezone-aware UTC)
  - Constraints:
    - `ck_task_dependencies_no_self_dependency`: `predecessor_work_package_id != successor_work_package_id`
    - `uq_task_dependency_edge`: unique `(predecessor_work_package_id, successor_work_package_id)`
- **`work_packages`** (`backend/app/models/work_package.py`)
  - `status` CHECK values (`ck_work_packages_valid_work_package_status`):
    `DRAFT`, `REQUESTED`, `RESERVED`, `BLOCKED`, `READY_TO_START`, `IN_PROGRESS`, `EVIDENCE_PENDING`, `UNDER_INSPECTION`, `REWORK_REQUIRED`, `ACCEPTED`, `CANCELLED`
- **`reservations`** (`backend/app/models/reservation.py`)
  - `CONFIRMED` reservations establish spatial + temporal commitment required before readiness evaluation can promote a package to `READY_TO_START` or `BLOCKED`.
- **`human_decisions`** (`backend/app/models/human_decision.py`) vs **`ai_findings`** (`backend/app/models/ai_finding.py`)
  - Only `WorkPackage.status == "ACCEPTED"` satisfies a mandatory predecessor gate; `ai_findings` (`COMPLETED` / non-defect advisory results) never unlock dependent packages.

---

## 2. API Endpoints & Authorization

Implemented in `backend/app/api/v1/routers/dependencies.py` and wired into `backend/app/api/v1/routers/__init__.py`:

| Method & Path | Permission & Scope | Purpose |
|---|---|---|
| `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/dependencies` | `Permission.WORK_PACKAGE_READ` + PostgreSQL contractor/engineer scope (`require_engineer_assignment=True`) | Return persisted readiness summary, incoming `predecessors`, and outgoing `successors` |
| `POST /api/v1/projects/{project_id}/work-packages/{successor_id}/dependencies` | `Permission.PROJECT_MANAGE` (`PROJECT_ADMINISTRATOR` only) | Create a prerequisite edge `predecessor_work_package_id -> successor_id`, enforce DAG acyclicity, recompute successor readiness, and write audit logs |
| `DELETE /api/v1/projects/{project_id}/work-packages/{successor_id}/dependencies/{predecessor_id}` | `Permission.PROJECT_MANAGE` (`PROJECT_ADMINISTRATOR` only) | Delete the directed edge, recompute successor readiness, and write audit logs |

Cross-project work packages and missing packages are concealed consistently with `404 WORK_PACKAGE_NOT_FOUND`. Archived projects reject mutations with `409 PROJECT_ARCHIVED`. Note: standalone `/work-packages/{id}/readiness` and `/work-packages/{id}/impact-graph` endpoints outlined in early `docs/ARCHITECTURE.md` sketches are deferred to the Days 11–12 execution/UI integration slices; Day 10 delivers readiness inside the `/dependencies` and work-request APIs.

---

## 3. DAG Cycle Detection & Concurrency Serialization

Implemented across `backend/app/repositories/dependency_repository.py`, `backend/app/services/dependency_service.py`, `backend/app/services/work_request_service.py`, and `backend/app/db/locks.py`:

1. **Cycle Detection (PostgreSQL `WITH RECURSIVE`)**:
   - Before inserting `predecessor -> successor`, `DependencyRepository.path_exists` executes a project-scoped `WITH RECURSIVE ... UNION` traversal starting at `successor` to verify whether `predecessor` is already reachable (`successor ->* predecessor`). Because `UNION` deduplicates `node_id` globally across recursive steps, multi-path diamonds stay O(V + E) and arbitrary-depth chains (`> 200` hops) fail closed without artificial depth cutoffs.
   - Direct 2-cycles (`A -> B` with existing `B -> A`) and multi-hop cycles (`C -> A` with existing `A -> B -> C`) are rejected with `409 DEPENDENCY_CYCLE_DETECTED`.
   - Self-dependencies (`predecessor_work_package_id == successor_id`, after confirming `successor_id` exists in the project) are rejected with `422 SELF_DEPENDENCY_NOT_ALLOWED`.
   - Duplicate edges are rejected with `409 DUPLICATE_DEPENDENCY`.
2. **Deadlock-Free Serialization**:
   - `LOCK_NAMESPACE_DEPENDENCY = 2002` in `backend/app/db/locks.py` serializes dependency graph mutations, readiness evaluations, and downstream recomputation per project via `pg_advisory_xact_lock`.
   - When adding an edge, `WorkPackage` rows for `sorted((predecessor_id, successor_id))` are additionally locked with `FOR UPDATE` in deterministic UUID order, alongside `Project ... FOR SHARE`.
   - `DependencyService.reevaluate_downstream_readiness` acquires `LOCK_NAMESPACE_DEPENDENCY (2002)` before flushing/locking affected successors in sorted UUID order (callers mutating predecessors earlier in the same transaction must likewise hold `2002` before taking `WorkPackage` row locks).
   - `WorkRequestService.submit_work_request` acquires `LOCK_NAMESPACE_RESERVATION (2001)` before `LOCK_NAMESPACE_DEPENDENCY (2002)` to maintain a strict global lock ordering (`2001 -> 2002`) across concurrent reservations and dependency edits.

---

## 4. Readiness State Machine & Integration

Implemented in `DependencyService.compute_readiness_summary`, `evaluate_work_package_readiness`, and `reevaluate_downstream_readiness`:

- **Managed States (`READINESS_MANAGED_STATUSES`):** `RESERVED`, `BLOCKED`, `READY_TO_START`.
- **Gate Rule:** A work package in a readiness-managed state with a `CONFIRMED` reservation transitions to:
  - `READY_TO_START` (`is_ready = True`) iff zero mandatory direct predecessors have `status != "ACCEPTED"`.
  - `BLOCKED` (`is_ready = False`) whenever any mandatory direct predecessor has `status != "ACCEPTED"` (including `DRAFT`, `RESERVED`, `READY_TO_START`, `IN_PROGRESS`, `UNDER_INSPECTION`, `REWORK_REQUIRED`, `CANCELLED`).
- **Pre-Reservation & Execution Isolation:** Packages in `DRAFT`, `REQUESTED`, `IN_PROGRESS`, `EVIDENCE_PENDING`, `UNDER_INSPECTION`, `REWORK_REQUIRED`, `ACCEPTED`, or `CANCELLED` are never transitioned backwards or promoted to `READY_TO_START` by dependency edits or predecessor recomputation.
- **Day 9 Work Request Submission Integration:** When `WorkRequestService.submit_work_request` clears spatial/temporal/compatibility checks and persists a `CONFIRMED` reservation, it invokes `evaluate_work_package_readiness` inside the same transaction—settling new dependency-free clear requests at `READY_TO_START` (or `BLOCKED` if prerequisites exist).
- **Phase 3 Downstream Acceptance Hook:** `DependencyService.reevaluate_downstream_readiness(session, project_id=..., predecessor_work_package_id=..., ...)` is exposed for the Phase 3 `InspectionService` to run inside the `ACCEPTED` decision transaction, unlocking only eligible direct successors whose mandatory predecessors are all `ACCEPTED` while leaving transitive successors `BLOCKED`.
- **Audit Atomicity (`audit_events`):** Every edge create (`TASK_DEPENDENCY_CREATED`), edge delete (`TASK_DEPENDENCY_DELETED`), and actual readiness status transition (`WORK_PACKAGE_READY_TO_START`, `WORK_PACKAGE_READINESS_BLOCKED`) writes synchronously in the same transaction; unchanged re-evaluations do not emit duplicate readiness events.

---

## 5. Verification Coverage

- **Backend Integration & Concurrency (`backend/tests/test_task_dependencies.py`):**
  - Diamond DAG acceptance, self-dependency (`422`), duplicate (`409`), 2-cycle/multi-hop cycles (`409`), and cross-project `404` concealment.
  - Day 9 clear-submission readiness (`READY_TO_START`), non-accepted predecessor blocking (`UNDER_INSPECTION` + `COMPLETED` AI finding, `REWORK_REQUIRED`, `CANCELLED`), no-duplicate audit events, `DRAFT`/`IN_PROGRESS` non-regression, direct vs. transitive downstream recomputation on `ACCEPTED`, and final dependency removal unlocking `BLOCKED -> READY_TO_START`.
  - Four-role RBAC enforcement (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`), contractor/assignment scoping, archived-project `409` rejection, and atomic audit-failure rollback.
  - True two-session concurrent reverse-edge submission race verifying strictly one edge commits and the conflicting transaction rejects with `409 DEPENDENCY_CYCLE_DETECTED`.
- **Frontend API Types & Client (`frontend/src/types/dependency.ts`, `frontend/src/services/dependencyApi.ts`, `frontend/src/services/dependencyApi.test.ts`):** Typed DTOs and Vitest unit coverage for the three dependency endpoints.
