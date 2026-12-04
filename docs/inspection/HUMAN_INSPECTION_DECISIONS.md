# InfraPulse — Human Quality Inspector Decisions

**Phase / Week / Day:** Phase 3 / Week 3 / Day 16  
**Scope:** Authoritative Quality Inspector decisions (`ACCEPTED` / `REWORK_REQUIRED`), strict AI independence, `human_decisions` submission/evidence linkage (`1f1051d46786`), atomic audit logging, downstream dependency readiness recalculation, and responsive split-pane inspection UI.

---

## 1. Authoritative Authority & AI Separation

1. **Human Inspection Is the Authority:** Only an active `QUALITY_INSPECTOR` (`Permission.INSPECTION_DECIDE`) on an `ACTIVE` project can transition a work package out of `UNDER_INSPECTION` into `ACCEPTED` or `REWORK_REQUIRED`.
2. **AI Screening Is Optional & Non-Blocking:** `HumanInspectionService` never reads or requires `ai_findings`. Inspection succeeds whether `ai_findings` are absent, `PENDING`, or `FAILED`. Automated AI outputs cannot approve, reject, or mutate `human_decisions`.
3. **Database Extension (`backend/migrations/versions/1f1051d46786_add_human_decision_submission_and_.py`):**
   - Additive nullable columns on `human_decisions`: `submission_id` (`Uuid`, FK `evidence_submissions.id`, `ondelete='RESTRICT'`, unique constraint `uq_human_decisions_submission_id`, index `ix_human_decisions_submission_id`) and `evidence_ids_json` (`JSONB`).
   - Preserves exact per-submission evidence references without mutating prior applied migrations or PostGIS system tables.

---

## 2. Backend Contract & Authorization Matrix

Implemented in [`inspection.py`](../../backend/app/api/v1/routers/inspection.py), [`human_inspection_service.py`](../../backend/app/services/human_inspection_service.py), [`human_decision_repository.py`](../../backend/app/repositories/human_decision_repository.py), and [`inspection.py` schemas](../../backend/app/schemas/inspection.py):

| Endpoint | Role / Permission | Allowed States | Outcome |
|---|---|---|---|
| `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-decisions` | `Permission.WORK_PACKAGE_READ` + contractor/engineer scope (`404` cross-project) | Any persisted package state | Returns latest and historical `HumanDecisionRead` rows (with `submission_id`, `evidence_ids`, `inspector_name`, `decided_at`) |
| `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-decision` | `RoleCode.QUALITY_INSPECTOR` + `Permission.INSPECTION_DECIDE` only (`403` for `PA`, `CS`, `FE`, inactive membership; `401` inactive user) | `UNDER_INSPECTION` (or exact same-inspector/same-payload retry on `ACCEPTED`/`REWORK_REQUIRED`) | Atomically inserts `HumanDecision`, sets `WorkPackage.status`, writes `AuditEvent`, and triggers downstream readiness updates on `ACCEPTED` |

### Decision Validation Rules
- `decision` accepts strictly `"ACCEPTED"` or `"REWORK_REQUIRED"`; arbitrary `WorkPackage` statuses fail validation (`422`).
- `REWORK_REQUIRED` requires at least one meaningful defect reason (`rework_reasons` and/or `comments`, combined non-whitespace length `>= 5` characters).
- `ACCEPTED` permits optional `comments` and rejects non-empty `rework_reasons` (`422`).

---

## 3. Atomic Persistence, Concurrency & Downstream Readiness

1. **Advisory Locks & Serialization:** Acquires `LOCK_NAMESPACE_RESERVATION (2001)` followed by `LOCK_NAMESPACE_DEPENDENCY (2002)`, expires cached ORM state (`session.expire_all()`), locks `Project` (`FOR SHARE`), `WorkPackage` (`FOR UPDATE`), and the latest `SUBMITTED` `EvidenceSubmission` (`FOR UPDATE`).
2. **Idempotency & Conflict Prevention:** Concurrent or conflicting inspection submissions serialize on PostgreSQL locks (`[200, 409]`). Repeating an identical decision payload by the same inspector returns `mutation_status: "UNCHANGED"` with zero duplicate `human_decisions` or `audit_events`. Any conflicting outcome or different inspector against `ACCEPTED`/`REWORK_REQUIRED` fails with `409 INVALID_WORK_PACKAGE_TRANSITION`.
3. **Audit Trail:** Writes `HUMAN_INSPECTION_ACCEPTED` or `HUMAN_INSPECTION_REWORK_REQUIRED` with `actor_user_id`, `actor_role_code="QUALITY_INSPECTOR"`, `human_decision_id`, `submission_id`, `submission_number`, `decision`, `comments`, `rework_reasons`, `evidence_ids`, `previous_status`, `new_status`, `decided_at`, and `request_id`. Audit persistence failures roll back the decision, status change, and downstream updates atomically.
4. **Dependency Readiness (`PREDECESSOR → SUCCESSOR`):** On `ACCEPTED`, invokes `DependencyService.reevaluate_downstream_readiness(..., trigger="HUMAN_INSPECTION_ACCEPTED", commit=False)`. Direct successors whose mandatory predecessors are all `ACCEPTED` transition `BLOCKED → READY_TO_START` inside the same transaction; multi-predecessor packages remain `BLOCKED` until every mandatory predecessor reaches `ACCEPTED`. `REWORK_REQUIRED` keeps downstream successors `BLOCKED`.

---

## 4. Split-Pane Frontend UI (`DESIGN.md §7.1`)

Implemented in [`HumanInspectionPanel.tsx`](../../frontend/src/features/coordination/HumanInspectionPanel.tsx) inside [`CoordinationPage.tsx`](../../frontend/src/features/coordination/CoordinationPage.tsx):
- **Left Pane (`Original Evidence Canvas`):** Fetches submitted photographs through `workPackageApi.downloadEvidenceContent` (`GET .../evidence/{id}/content`), cleans up object URLs on switch/unmount via derived TanStack Query + effect cleanup, supports multi-photo navigation (`Previous photo`, `Next photo`, per-requirement selectors, full-size original modal), and renders requirement metadata, dimensions, UTC upload time, uploader ID, and SHA-256 in monospace.
- **Right Pane (`HUMAN INSPECTION DECISION`):** Solid `#29323A` (`border-graphite-900`) ledger displaying checklist completion, persisted human decisions (`SIGNED · ACCEPTED` using Approval Pine exclusively after persistence; `REJECTED · REWORK_REQUIRED` in Hazard Crimson), explicit two-outcome radio selection + required defect rationale + native confirmation `<dialog>` strictly for active `QUALITY_INSPECTOR` users, and read-only enforcement for all other roles and `ARCHIVED` projects.
- **Extensibility:** Positioned cleanly so Day 15 CPU-only AI advisory outputs can mount above the human ledger later without altering the split-pane contract.
