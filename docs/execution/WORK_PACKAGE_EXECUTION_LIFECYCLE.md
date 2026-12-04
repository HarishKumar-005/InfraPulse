# InfraPulse — Work-Package Execution Lifecycle

**Phase / Week / Day:** Phase 3 / Week 3 / Day 13  
**Scope:** Backend-enforced `FIELD_ENGINEER` work execution state transitions (`READY_TO_START → IN_PROGRESS` and `IN_PROGRESS → EVIDENCE_PENDING`), in-transaction readiness and reservation revalidation, atomic audit logging, and integration into the React Coordination Workspace.

---

## 1. Domain & Migration Status

No new Alembic migration is required for Day 13; the PostgreSQL schema stays at `d1513d272205 (head)`. Existing `work_packages` status constraints (`READY_TO_START`, `IN_PROGRESS`, `EVIDENCE_PENDING`), `reservations`, `work_zones`, `task_dependencies`, and `audit_events` tables already satisfy all Day 13 persistence requirements.

---

## 2. Permitted Execution State Machine

Implemented in [`backend/app/services/work_execution_service.py`](../../backend/app/services/work_execution_service.py):

| Current State | Endpoint / Command | Resulting State | Audit Action |
|---|---|---|---|
| `READY_TO_START` | `POST /start` | `IN_PROGRESS` | `WORK_PACKAGE_STARTED` |
| `IN_PROGRESS` | `POST /submit-for-evidence` | `EVIDENCE_PENDING` | `WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE` |
| `EVIDENCE_PENDING` | `POST /submit-for-inspection` | `UNDER_INSPECTION` | `WORK_PACKAGE_SUBMITTED_FOR_INSPECTION` |
| `UNDER_INSPECTION` | `POST /inspection-decision` (`ACCEPTED`) | `ACCEPTED` | `HUMAN_INSPECTION_ACCEPTED` |
| `UNDER_INSPECTION` | `POST /inspection-decision` (`REWORK_REQUIRED`) | `REWORK_REQUIRED` | `HUMAN_INSPECTION_REWORK_REQUIRED` |
| `REWORK_REQUIRED` | `POST /reopen-for-rework` | `EVIDENCE_PENDING` | `WORK_PACKAGE_REOPENED_FOR_REWORK` |

### Key Lifecycle Boundaries
- Arbitrary client-supplied work-package status updates are never accepted; only explicit command endpoints exist.
- Day 14 implements `EVIDENCE_PENDING → UNDER_INSPECTION` exclusively after verifying `>= 1` configured mandatory requirement (`CHECKLIST_NOT_CONFIGURED` fails closed with `409`), 100% mandatory checklist satisfaction from persisted `STORED` evidence rows, and live SeaweedFS S3 object presence + SHA-256 verification (see [docs/evidence/EVIDENCE_UPLOAD_AND_STORAGE.md](../evidence/EVIDENCE_UPLOAD_AND_STORAGE.md)).
- Day 16 implements `UNDER_INSPECTION → ACCEPTED` and `UNDER_INSPECTION → REWORK_REQUIRED` exclusively by an active `QUALITY_INSPECTOR` (`Permission.INSPECTION_DECIDE`), atomically recording `human_decisions` (with `submission_id` and `evidence_ids_json`), updating `WorkPackage.status`, writing `AuditEvent`, and recalculating downstream predecessor readiness on `ACCEPTED` independently of AI screening status (see [docs/inspection/HUMAN_INSPECTION_DECISIONS.md](../inspection/HUMAN_INSPECTION_DECISIONS.md)).
- Day 17 implements `REWORK_REQUIRED → EVIDENCE_PENDING` exclusively via `POST /reopen-for-rework` by the assigned active `FIELD_ENGINEER`, marking the rejected `SUBMITTED` submission `SUPERSEDED` while preserving old `Evidence` objects and creating a new linked `DRAFT` submission (`supersedes_submission_id`) so repeated rework cycles require fresh evidence uploads before returning to `UNDER_INSPECTION` (see [docs/inspection/REWORK_AND_RESUBMISSION_LIFECYCLE.md](../inspection/REWORK_AND_RESUBMISSION_LIFECYCLE.md)).

---

## 3. Authorization, Locking & Transition Validation

### 3.1 API Endpoints & RBAC (`backend/app/api/v1/routers/work_packages.py`)
- `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/start`
- `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/submit-for-evidence`

Both endpoints:
- Enforce `RoleCode.FIELD_ENGINEER` at router level (`require_project_roles`) and re-verify active contractor + `ProjectContractor` association inside `WorkExecutionService`.
- Reject `CONTRACTOR_SUPERVISOR`, `QUALITY_INSPECTOR`, `PROJECT_ADMINISTRATOR`, and non-members with `403`.
- Conceal cross-project work-package IDs with `404 WORK_PACKAGE_NOT_FOUND`.
- Enforce `AuthorizationService.enforce_contractor_scope(..., require_engineer_assignment=True)` (`403 CONTRACTOR_SCOPE_DENIED` across contractors; `403 ENGINEER_ASSIGNMENT_REQUIRED` when unassigned or assigned to another engineer) before evaluating status guards.

### 3.2 Transaction Serialization (`backend/app/db/locks.py`)
- Both transitions acquire project-scoped advisory locks in canonical Day 9–12 order: `LOCK_NAMESPACE_RESERVATION (2001)` followed by `LOCK_NAMESPACE_DEPENDENCY (2002)`, call `session.expire_all()`, lock `Project` (`FOR SHARE`) and `WorkPackage` (`FOR UPDATE`), and (on `start`) lock the active `CONFIRMED` `Reservation` (`FOR UPDATE`).
- No new advisory-lock namespace is introduced.

### 3.3 Seven-Point In-Transaction Start Validation & Reconciliation
Before moving `READY_TO_START → IN_PROGRESS`:
1. Work package belongs to `auth.project_id` (`404 WORK_PACKAGE_NOT_FOUND`).
2. `Project.status == "ACTIVE"` (`409 PROJECT_ARCHIVED` if archived).
3. Requesting actor is an active `FIELD_ENGINEER` assigned to the package (`wp.assigned_engineer_id == auth.user_id`) under an active contractor/project association.
4. Target idempotency check: if already `IN_PROGRESS`, returns `mutation_status: "UNCHANGED"` with `transitioned_at = wp.updated_at` and zero duplicate audits.
5. `WorkZone.status == "ACTIVE"` (`409 WORK_ZONE_NOT_ACTIVE` for `SUSPENDED`/`ARCHIVED`).
6. Active `CONFIRMED` `Reservation` exists (`409 RESERVATION_REQUIRED` when absent; `409 RESERVATION_CANCELLED` when cancelled).
7. Persisted status is `READY_TO_START` (`409 INVALID_WORK_PACKAGE_TRANSITION` for `DRAFT`, `REQUESTED`, `RESERVED`, `CANCELLED`, or later execution states; `BLOCKED` returns blockers via `409 WORK_PACKAGE_NOT_READY`) AND live `DependencyService.evaluate_work_package_readiness(..., trigger="START_WORK_VALIDATION")` confirms zero non-`ACCEPTED` mandatory predecessors. If readiness has drifted, the service commits the Day 10 reconciliation to `BLOCKED` (with `WORK_PACKAGE_READINESS_BLOCKED` audit) before returning `409 WORK_PACKAGE_NOT_READY` with `error.details` listing each blocking predecessor (`work_package_id`, `title`, `status`).

### 3.4 Idempotency & Audit Rollback
- Repeating `POST /start` on `IN_PROGRESS` or `POST /submit-for-evidence` on `EVIDENCE_PENDING` returns `mutation_status: "UNCHANGED"` without creating duplicate `AuditEvent` records.
- Invalid or backward transitions return `409 INVALID_WORK_PACKAGE_TRANSITION`.
- Both state changes and their `WORK_PACKAGE_STARTED` / `WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE` audit rows flush and commit atomically; any audit write failure rolls back the `WorkPackage.status` update.

---

## 4. Coordination Workspace Frontend Integration

Extended [`WorkPackagesAndReservationsPanel.tsx`](../../frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx) and [`CoordinationPage.tsx`](../../frontend/src/features/coordination/CoordinationPage.tsx) using `workPackageApi.startWorkPackage` and `workPackageApi.submitWorkPackageForEvidence`:
- Exposes `Start Work` (for `READY_TO_START`) and `Mark Work Completed` (for `IN_PROGRESS`) exclusively when `project.status === 'ACTIVE'`, `my_role_code === 'FIELD_ENGINEER'`, `contractor_id === my_contractor_id`, and `assigned_engineer_id === user.id`.
- Disables execution buttons while pending to prevent duplicate submissions, renders server-returned status and UTC `transitioned_at` notices, displays structured rejection banners with blocking prerequisites (`error.details`), and refreshes work-package, reservation, dependency, readiness, and impact-graph queries automatically.
- Retains read-only execution rendering for `CONTRACTOR_SUPERVISOR`, `PROJECT_ADMINISTRATOR`, `QUALITY_INSPECTOR`, unassigned packages, and `ARCHIVED` projects.
