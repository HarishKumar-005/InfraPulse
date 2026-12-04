# InfraPulse — Phase 3 / Week 3 / Day 17 Closeout Report

**Feature / Milestone:** Rework & Resubmission Lifecycle (`UNDER_INSPECTION → REWORK_REQUIRED → EVIDENCE_PENDING → UNDER_INSPECTION → ACCEPTED`, Repeated Cycles, Submission Lineage)  
**Phase / Week / Day:** Phase 3 / Week 3 / Day 17  
**Branch:** `main` (uncommitted working tree spanning Days 10–17; Alembic head `25bf27307a0e`)  
**Final Status:** **PASS**

---

## 1. Delivered Capabilities & API Contract

1. **Additive Submission Lineage & Single Active Draft Constraints (`25bf27307a0e_add_submission_lineage_and_single_draft_.py`):**
   - Extended [`EvidenceSubmission`](../../backend/app/models/evidence_submission.py) with nullable self-FK `supersedes_submission_id` (`ON DELETE RESTRICT`), indexed via `ix_evidence_submissions_supersedes_submission_id`.
   - Added `uq_evidence_submissions_supersedes_id` (`UNIQUE (supersedes_submission_id)`) enforcing a strict 1-to-1 linear chain (`Submission #1 ← Submission #2 ← Submission #3`), `ck_evidence_submissions_evidence_submission_no_self_supersede`, and PostgreSQL partial unique index `uq_evidence_submissions_single_active_draft` (`work_package_id WHERE status = 'DRAFT'`).
   - Preserves all prior migrations untouched and makes no changes to PostGIS `spatial_ref_sys`.

2. **Rework Reopen & Submission History Endpoints ([`evidence.py`](../../backend/app/api/v1/routers/evidence.py), [`evidence_service.py`](../../backend/app/services/evidence_service.py), [`evidence_repository.py`](../../backend/app/repositories/evidence_repository.py), [`evidence.py` schemas](../../backend/app/schemas/evidence.py)):**
   - **`POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/reopen-for-rework`:**
     - Restricted strictly to an active assigned `FIELD_ENGINEER` (`RoleCode.FIELD_ENGINEER`, `wp.assigned_engineer_id == auth.user_id`) under an active `Project` and active contractor (`401` unauth/inactive user, `403` `PA`/`CS`/`QI`/unassigned/cross-contractor/inactive membership, `404` across projects, `409` `PROJECT_ARCHIVED` or non-`REWORK_REQUIRED` status, `422` `reviewed_rework_reasons=False`).
     - Acquires canonical project-scoped advisory locks (`2001 → 2002`), calls `session.expire_all()`, verifies `wp.status == "REWORK_REQUIRED"` and a persisted `REWORK_REQUIRED` `HumanDecision` on the latest `SUBMITTED` cycle, transitions prior submission to `SUPERSEDED` while leaving child `Evidence` rows at `STORED` and S3 objects intact in `infrapulse-evidence`, creates a fresh `DRAFT` submission (`supersedes_submission_id = prev.id`), updates `WorkPackage.status` (`REWORK_REQUIRED → EVIDENCE_PENDING`), and writes append-only UTC `AuditEvent` (`WORK_PACKAGE_REOPENED_FOR_REWORK`) atomically.
     - Idempotent retry on a rework-created `DRAFT` returns `200` with `mutation_status = "UNCHANGED"` and zero duplicate drafts or audits. Initial `EVIDENCE_PENDING` packages fail closed (`409`).
   - **`GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/history`:**
     - Enforces `Permission.EVIDENCE_READ` and contractor/assigned-engineer scope (`404` across projects), returning chronological cycles (`submission_number ASC`) with cycle-scoped evidence metadata (`requirement_code`, `requirement_label`) and linked `HumanDecision`.

3. **Cycle Isolation, Multi-Cycle Inspection & Downstream Readiness:**
   - Day 14 upload/checklist/submit gates isolate `Evidence` strictly by active `DRAFT` `submission.id`; Cycle 1 evidence remains downloadable via `GET /evidence/{id}/content` with intact SHA-256 verification and never leaks into Cycle 2/3 readiness counts.
   - Day 16 `HumanInspectionService` binds each inspection decision to the active cycle's `SUBMITTED` submission (`uq_human_decisions_submission_id`), supporting Cycle 1 → Cycle 2 → Cycle 3+ rework loops and transitioning downstream successors `BLOCKED → READY_TO_START` only after persisted `ACCEPTED`.
   - Deferred Day 15 AI screening remains non-blocking (`PENDING`, `FAILED`, or absent `ai_findings` never prevent reopen or human inspection).

4. **Coordination Workspace UI ([`EvidenceChecklistPanel.tsx`](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx), [`HumanInspectionPanel.tsx`](../../frontend/src/features/coordination/HumanInspectionPanel.tsx)):**
   - `FIELD_ENGINEER` sees persisted `REWORK_REQUIRED` reasons/comments, opens the explicit `Confirm Reopen for Rework` `<dialog>` (acknowledgement checkbox + optional notes), and lands on a clean Survey Blue rework cycle banner with `0%` reset checklist.
   - `QUALITY_INSPECTOR` views a chronological `Submission History` cycle selector (`Submission #1 · SUPERSEDED` vs active `Submission #2 · SUBMITTED`), with `Historical Submission Snapshot` and locked decision controls on superseded cycles, chronological decision history cards, and error alerts if history loading fails.

---

## 2. Files Created & Modified in Day 17

- **Database & Models:**
  - [`backend/app/models/evidence_submission.py`](../../backend/app/models/evidence_submission.py)
  - [`backend/migrations/versions/25bf27307a0e_add_submission_lineage_and_single_draft_.py`](../../backend/migrations/versions/25bf27307a0e_add_submission_lineage_and_single_draft_.py) *(new)*
- **Backend Schemas, Repository, Service, Router & Tests:**
  - [`backend/app/schemas/evidence.py`](../../backend/app/schemas/evidence.py)
  - [`backend/app/repositories/evidence_repository.py`](../../backend/app/repositories/evidence_repository.py)
  - [`backend/app/services/evidence_service.py`](../../backend/app/services/evidence_service.py)
  - [`backend/app/api/v1/routers/evidence.py`](../../backend/app/api/v1/routers/evidence.py)
  - [`backend/tests/test_rework_resubmission_lifecycle.py`](../../backend/tests/test_rework_resubmission_lifecycle.py) *(new)*
- **Frontend & Tests:**
  - [`frontend/src/types/workPackage.ts`](../../frontend/src/types/workPackage.ts)
  - [`frontend/src/services/workPackageApi.ts`](../../frontend/src/services/workPackageApi.ts)
  - [`frontend/src/features/coordination/EvidenceChecklistPanel.tsx`](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx)
  - [`frontend/src/features/coordination/HumanInspectionPanel.tsx`](../../frontend/src/features/coordination/HumanInspectionPanel.tsx)
  - [`frontend/src/services/workPackageApi.test.ts`](../../frontend/src/services/workPackageApi.test.ts)
  - [`frontend/src/features/coordination/CoordinationPage.test.tsx`](../../frontend/src/features/coordination/CoordinationPage.test.tsx)
- **Documentation:**
  - [`docs/inspection/REWORK_AND_RESUBMISSION_LIFECYCLE.md`](../inspection/REWORK_AND_RESUBMISSION_LIFECYCLE.md) *(new)*
  - [`docs/evidence/EVIDENCE_UPLOAD_AND_STORAGE.md`](../evidence/EVIDENCE_UPLOAD_AND_STORAGE.md)
  - [`docs/execution/WORK_PACKAGE_EXECUTION_LIFECYCLE.md`](../execution/WORK_PACKAGE_EXECUTION_LIFECYCLE.md)
  - [`docs/reports/PHASE_3_WEEK_3_DAY_17_REWORK_RESUBMISSION_REPORT.md`](PHASE_3_WEEK_3_DAY_17_REWORK_RESUBMISSION_REPORT.md) *(new)*

---

## 3. Quality Gates & Verification Results

| Check | Command / Tool | Status | Observed Result |
|---|---|---|---|
| Backend Lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** *(post-final-edit)* | `All checks passed!` (exit `0`) |
| Backend Typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** *(post-final-edit)* | `Success: no issues found in 89 source files` (exit `0`) |
| Alembic Schema Check | `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check` | **PASS** *(post-final-edit)* | Head `25bf27307a0e (head)`; `No new upgrade operations detected.` |
| Migration Round-Trip | Disposable `infrapulse_migration_test` (`upgrade head -> downgrade -1 -> upgrade head`) | **PASS** *(prior to code cleanups, no later schema edits)* | Clean downgrade/upgrade round-trip back to `25bf27307a0e (head)` |
| Backend Pytest Suite | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** *(post-final-edit)* | `70 passed, 1 warning in 205.32s (0:03:25)` |
| Frontend Typecheck | `npm run typecheck` (`frontend/`) | **PASS** *(post-final-edit)* | `tsc -b --noEmit` (exit `0`) |
| Frontend ESLint | `npm run lint` (`frontend/`) | **PASS** *(post-final-edit)* | `eslint .` (exit `0`) |
| Frontend Vitest Suite | `npm test -- --run` (`frontend/`) | **PASS** *(post-final-edit)* | `9` test files, `45` passed (`0` failures) in `41.07s` |
| Frontend Build | `npm run build` (`frontend/`) | **PASS** *(post-final-edit)* | `144 modules transformed`, built in `700ms` |
| Docker Compose & Live Runtime Check | `docker compose up -d --build backend frontend` + `docker compose ps` + live Cycle 1 → Reopen (`#2`) → Fresh Upload → Cycle 2 `REWORK_REQUIRED` → Cycle 3 → `ACCEPTED` | **PASS** *(post-final-edit)* | All 4 containers running/healthy; `/health` & `/api/v1/health` `200`; unauthenticated `/reopen-for-rework` & `/evidence/history` `401`; Cycles 1–3 verified end-to-end; all `9` S3 objects retained before cleanup and downstream `READY_TO_START` verified |
| Dev DB & S3 Cleanliness | Post-runtime cleanup verification against `infrapulse` & `infrapulse-evidence` | **PASS** *(post-final-edit)* | `users=0`, `projects=0`, `work_packages=0`, `evidence_submissions=0`, `human_decisions=0`, `evidence=0`, `audit_events=0`, `s3_object_count=0` |
| Real Browser E2E (`/browser`) | `1440×900` & `768×1024` live walkthrough (`http://localhost:5173`) | **PASS** *(pre-QA-remediation build)* | Passed all `10` checks (`0` console/network errors out of `50` requests, `0px` horizontal overflow & `44px` InfraPulse controls at `768×1024`, FE `Reopen for Rework` + Cycle 2 fresh uploads -> `UNDER_INSPECTION`, QI Submission `#1 SUPERSEDED` vs Submission `#2 SUBMITTED` switching + `ACCEPTED` + downstream `WP-NQ04-SUCC-008` `READY_TO_START`; ephemeral fixtures cleaned up). Subsequent QA-remediation UI edits (`EvidenceChecklistPanel.tsx` dead `useEffect`/`enabled` cleanup and `HumanInspectionPanel.tsx` history error/snapshot label guards) were re-verified via Vitest, `tsc`, `eslint`, Vite build, and container rebuild. |
| Adversarial `@qa-verifier` Audit | Read-only audit (`1f13f3e8-1d9b-45d4-b9eb-4a077bc4c8da`) | **PASS WITH FINDINGS → REMEDIATED** | Reported `0` BLOCKER, `0` HIGH, `3` MEDIUM, `3` LOW findings; all `6` findings were remediated (`EvidenceChecklistPanel.tsx`, `HumanInspectionPanel.tsx`, `evidence_service.py`, `test_rework_resubmission_lifecycle.py`, `CoordinationPage.test.tsx`), containers rebuilt, and all automated/runtime gates re-run green. |

---

## 4. Recommended Next Task

Proceed to **Phase 3 / Week 3 / Day 18 — Audit Trail & Inspection History Viewer / Hardening** (or **Day 15 — CPU-Only Advisory AI Pothole Screening** if scheduling AI inference next) without starting automatically until explicitly instructed.
