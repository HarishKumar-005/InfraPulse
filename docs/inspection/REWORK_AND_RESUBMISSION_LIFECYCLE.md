# InfraPulse — Rework & Resubmission Lifecycle

**Phase / Week / Day:** Phase 3 / Week 3 / Day 17  
**Scope:** Repeated rework cycles (`UNDER_INSPECTION → REWORK_REQUIRED → EVIDENCE_PENDING → UNDER_INSPECTION → ACCEPTED`), immutable submission lineage (`supersedes_submission_id`), non-destructive SeaweedFS S3 & PostgreSQL history preservation, Cycle-isolated uploads/checklists/decisions, and Coordination Workspace UI integration.

---

## 1. Domain & Migration Design (`25bf27307a0e`)

Added by migration [`backend/migrations/versions/25bf27307a0e_add_submission_lineage_and_single_draft_.py`](../../backend/migrations/versions/25bf27307a0e_add_submission_lineage_and_single_draft_.py) on [`EvidenceSubmission`](../../backend/app/models/evidence_submission.py):

1. **Nullable Self-Referential Lineage (`supersedes_submission_id`):**
   - `Uuid(as_uuid=True)`, nullable, `ForeignKey("evidence_submissions.id", ondelete="RESTRICT")`, indexed via `ix_evidence_submissions_supersedes_submission_id`.
   - `UniqueConstraint("supersedes_submission_id", name="uq_evidence_submissions_supersedes_id")` guarantees a strictly linear 1-to-1 chain (`Submission #1 ← Submission #2 ← Submission #3`).
   - `CheckConstraint("supersedes_submission_id IS NULL OR supersedes_submission_id <> id", name="evidence_submission_no_self_supersede")` prevents self-referencing cycles.
2. **Database-Enforced Single Active Draft:**
   - Partial unique index `uq_evidence_submissions_single_active_draft` on `evidence_submissions (work_package_id) WHERE status = 'DRAFT'` guarantees at most one editable draft submission per work package even under concurrent retries.
3. **Preserved History:**
   - Reopening marks only the rejected `SUBMITTED` `EvidenceSubmission.status = "SUPERSEDED"`.
   - All child `Evidence` rows remain at `status = "STORED"` bound to `submission_1.id`, all S3 objects remain intact in `infrapulse-evidence`, and prior `HumanDecision` rows remain untouched.

---

## 2. Backend API Contract & Authorization (`evidence.py` & `evidence_service.py`)

### 2.1 `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/reopen-for-rework`
- **Authorization:** Active `RoleCode.FIELD_ENGINEER` assigned to the work package (`wp.assigned_engineer_id == auth.user_id`), active contractor/project membership, and `Project.status == "ACTIVE"` (`401` unauthenticated/inactive user, `403` wrong role/contractor/unassigned engineer, `404` across projects, `409` `PROJECT_ARCHIVED` or invalid status).
- **Preconditions:** `wp.status == "REWORK_REQUIRED"` AND latest `SUBMITTED` submission holds a persisted `HumanDecision` with `decision == "REWORK_REQUIRED"`.
- **Advisory Locks & Atomicity:** Acquires `LOCK_NAMESPACE_RESERVATION (2001)` → `LOCK_NAMESPACE_DEPENDENCY (2002)`, calls `session.expire_all()`, locks `Project` (`FOR SHARE`) and `WorkPackage` + latest `SUBMITTED` submission (`FOR UPDATE`):
  1. Sets `latest_sub.status = "SUPERSEDED"`.
  2. Creates fresh `DRAFT` submission (`submission_number = prev + 1`, `supersedes_submission_id = prev.id`).
  3. Transitions `WorkPackage.status` `REWORK_REQUIRED → EVIDENCE_PENDING`.
  4. Records append-only UTC `AuditEvent` (`action = "WORK_PACKAGE_REOPENED_FOR_REWORK"`) with prior/new submission IDs, rework decision ID, rework reasons, optional `engineer_note`, and `request_id`.
- **Idempotency:** Retrying `POST /reopen-for-rework` when `wp.status == "EVIDENCE_PENDING"` and the active `DRAFT` already has `supersedes_submission_id != None` returns `200` with `mutation_status = "UNCHANGED"` without creating extra drafts or duplicate audit events. Initial `EVIDENCE_PENDING` packages (where no rework `supersedes_submission_id` exists) return `409 INVALID_WORK_PACKAGE_TRANSITION`.

### 2.2 `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/history`
- **Authorization:** `Permission.EVIDENCE_READ` with contractor/engineer scope (`404` across projects, `403` cross-contractor/unassigned engineer).
- **Response (`WorkPackageSubmissionHistoryResponse`):** Chronological list (`submission_number ASC`) of `EvidenceSubmissionCycleRead` objects containing submission metadata, `supersedes_submission_id`, cycle-scoped `STORED` evidence items (`requirement_code`, `requirement_label`), and linked `HumanDecisionRead` (if any).

---

## 3. Cycle Isolation & Multi-Cycle QA Guarantees

- **Zero Cycle Cross-Contamination:** `get_checklist`, `upload_evidence`, and `submit_for_inspection` filter `Evidence` strictly by the active `DRAFT` submission ID (`draft_sub.id`). Cycle 1 photos can never satisfy Cycle 2 or Cycle 3 mandatory checklist gates, and Cycle 2/3 photos upload to new `submissions/{new_submission_id}/...` S3 prefixes.
- **Repeated Cycles Supported:** `Cycle 1 (REWORK_REQUIRED) → Reopen → Cycle 2 (REWORK_REQUIRED) → Reopen → Cycle 3 (ACCEPTED)` works arbitrarily without violating `uq_human_decisions_submission_id` because each cycle obtains a distinct `submission_id`.
- **Downstream Unblocking:** Successors remain `BLOCKED` through `REWORK_REQUIRED` and `EVIDENCE_PENDING` cycles and transition `BLOCKED → READY_TO_START` only when all mandatory predecessors reach persisted `ACCEPTED`.
- **AI Screening Decoupled:** Deferred Day 15 AI checks (`PENDING`, `FAILED`, or absent `ai_findings`) remain non-blocking across all rework cycles.

---

## 4. Coordination Workspace Frontend Integration

- **[`EvidenceChecklistPanel.tsx`](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx):** Displays `REWORK_REQUIRED` inspector reasons/comments cleanly, requires explicit `Confirm Reopen for Rework` `<dialog>` acknowledgement + optional notes, highlights the newly opened rework cycle banner (submission number & ID), and shows a clean `0%` checklist reset requiring fresh photo uploads.
- **[`HumanInspectionPanel.tsx`](../../frontend/src/features/coordination/HumanInspectionPanel.tsx):** Renders a chronological `Submission History` cycle selector (`Submission #1 · SUPERSEDED · REWORK_REQUIRED` vs `Submission #2 · SUBMITTED`), defaults to the active cycle, marks historical cycles read-only (`Historical Submission Snapshot` with decision actions hidden), preserves full multi-cycle chronological decision history, and keeps `ACCEPTED` Approval Pine semantics strictly on persisted human acceptance.

---

## 5. Day 18 Chronological Inspection Timeline Extension

- **`GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-timeline`:** Enforces `Permission.EVIDENCE_READ` and `_authorize_work_package` (contractor & assigned-engineer isolation, `404` across projects) and returns persisted chronological timeline entries sorted deterministically (`occurred_at ASC`, record-kind tie-breaker, ID).
- **Clear Record Distinction:** Separates persisted records into `WORK_PACKAGE_OPERATION` (start, complete, submit-for-inspection, reopen-for-rework), `EVIDENCE_SUBMISSION` (initial creation, superseding cycle creation), `AUDIT_EVENT` (upload & inspection log entries), and `HUMAN_DECISION` (`REWORK_REQUIRED`, reinspection, `ACCEPTED`), without fabricating missing actors (`actor_display_name = None`, non-inferred `actor_role_code = None` when unstored) or exposing unrelated project audit records or `object_key`.
- **UI Timeline:** `HumanInspectionPanel.tsx` renders the read-only `Inspection Timeline (Read-Only)` below `Chronological Decision History` while preserving Day 17 cycle isolation and locked historical controls.
