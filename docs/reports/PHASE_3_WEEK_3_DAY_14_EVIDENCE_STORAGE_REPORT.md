# InfraPulse — Phase 3 / Week 3 / Day 14 Closeout Report

**Feature / Milestone:** Evidence Requirements, Upload Validation & Private SeaweedFS S3 Storage (`EVIDENCE_PENDING → UNDER_INSPECTION`)  
**Phase / Week / Day:** Phase 3 / Week 3 / Day 14  
**Branch:** `main` (uncommitted working tree spanning Days 10–14; zero branches created, switched, or reset)  
**Final Status:** **PASS**

---

## 1. Delivered Capabilities

1. **Private SeaweedFS S3 Storage & CLI Provisioning (`backend/app/storage/seaweedfs_s3.py`, `backend/app/cli.py`)**
   - Implemented `EvidenceObjectStorage` protocol and `SeaweedFSStorageClient` targeting private bucket `infrapulse-evidence` with zero public ACLs, zero local-disk fallback, and zero credential/URL exposure.
   - Added `python -m app.cli init-storage` to verify/create `infrapulse-evidence` cleanly (`resolve_s3_connection_params()` resolves Docker hostname `seaweedfs` to `localhost` for host runs).

2. **Image Validation, EXIF Normalization & SHA-256 (`backend/app/storage/image_processor.py`)**
   - Streams multipart payloads with `read_upload_bounded()` (`MAX_UPLOAD_BYTES = 10_485_760`), rejecting empty uploads (`422 EMPTY_UPLOAD_FILE`) and oversized uploads (`413 UPLOAD_TOO_LARGE`).
   - Enforces magic-byte signatures (`JPEG`/`PNG`), strict non-empty declared MIME matching (`422 MIME_SIGNATURE_MISMATCH`), allowlisted filename extensions (`.jpg`, `.jpeg`, `.png`, `422 INVALID_IMAGE_EXTENSION`), thread-safe Pillow pixel/dimension guards (`_PILLOW_GLOBAL_CONFIG_LOCK`, `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`), `ImageOps.exif_transpose` rotation normalization, clean pixel reconstruction stripping all EXIF/GPS/embedded metadata while preserving PNG `RGBA` alpha, and SHA-256 hashing over the **normalized stored bytes**.
   - Generates canonical server keys `projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{ext}`.

3. **Backend Checklist, Upload, Authenticated Retrieval & Fail-Closed Inspection Gate (`backend/app/services/evidence_service.py`, `backend/app/api/v1/routers/evidence.py`)**
   - `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/checklist`: computes applicable active `EvidenceRequirement` rows and server-side satisfaction strictly from `STORED` `Evidence` records in PostgreSQL.
   - `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence`: restricted to active assigned `FIELD_ENGINEER` (`EVIDENCE_PENDING` status), offloads blocking DB locks/Pillow/S3 calls via `run_in_threadpool`, enforces canonical advisory locks (`2001 -> 2002`), writes to private S3, commits `Evidence` metadata, and executes compensating S3 `delete_object` if DB persistence fails.
   - `GET /api/v1/projects/{project_id}/evidence/{evidence_id}/content`: enforces RBAC + contractor/assignment scope + cross-project `404`, verifies live S3 bytes against persisted SHA-256 and byte length (`409` / `502` / `503` on tamper/outage), and serves private bytes (`Cache-Control: private, no-store`, `ETag`).
   - `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/submit-for-inspection`: locks `2001 -> 2002`, fails closed on unconfigured mandatory requirements (`409 CHECKLIST_NOT_CONFIGURED`) or incomplete mandatory evidence (`409 EVIDENCE_CHECKLIST_INCOMPLETE`), re-verifies S3 presence & SHA-256 across all `STORED` submission objects, transitions `EVIDENCE_PENDING → UNDER_INSPECTION`, commits atomic `WORK_PACKAGE_SUBMITTED_FOR_INSPECTION` audit (`UNCHANGED` on idempotent repeat), and creates zero `ai_findings` or `human_decisions` records.

4. **Frontend Coordination Workspace Integration (`frontend/src/features/coordination/EvidenceChecklistPanel.tsx`)**
   - Added `EvidenceChecklistPanel` into [`CoordinationPage.tsx`](../../frontend/src/features/coordination/CoordinationPage.tsx), updated [`apiClient.ts`](../../frontend/src/services/apiClient.ts) (`FormData` header handling + `apiRequestBlob`) and [`workPackageApi.ts`](../../frontend/src/services/workPackageApi.ts), and updated [`WorkPackagesAndReservationsPanel.tsx`](../../frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx) cache invalidation.
   - Supports assigned `FIELD_ENGINEER` uploads, server validation/storage alerts, native `<progress>` checklist completeness, disabled `Submit for Inspection` until 100% complete, native `<dialog>` authenticated photo viewer (with `URL.createObjectURL` cleanup and Safari `closedBy` fallback), `QUALITY_INSPECTOR` read-only view, and zero Approval Pine `#276247` usage.

---

## 2. Files Created & Modified in Day 14

- **Backend & Dependencies:**
  - [`backend/requirements.in`](../../backend/requirements.in) & [`backend/requirements.txt`](../../backend/requirements.txt) *(added `pillow==12.3.0`)*
  - [`backend/app/cli.py`](../../backend/app/cli.py)
  - [`backend/app/storage/__init__.py`](../../backend/app/storage/__init__.py)
  - [`backend/app/storage/seaweedfs_s3.py`](../../backend/app/storage/seaweedfs_s3.py) *(new)*
  - [`backend/app/storage/image_processor.py`](../../backend/app/storage/image_processor.py) *(new)*
  - [`backend/app/schemas/evidence.py`](../../backend/app/schemas/evidence.py) *(new)*
  - [`backend/app/repositories/evidence_repository.py`](../../backend/app/repositories/evidence_repository.py) *(new)*
  - [`backend/app/services/evidence_service.py`](../../backend/app/services/evidence_service.py) *(new)*
  - [`backend/app/api/v1/dependencies.py`](../../backend/app/api/v1/dependencies.py)
  - [`backend/app/api/v1/routers/evidence.py`](../../backend/app/api/v1/routers/evidence.py) *(new)*
  - [`backend/app/api/v1/routers/__init__.py`](../../backend/app/api/v1/routers/__init__.py)
  - [`backend/tests/test_evidence_storage_and_checklist.py`](../../backend/tests/test_evidence_storage_and_checklist.py) *(new)*
- **Frontend & Tests:**
  - [`frontend/src/services/apiClient.ts`](../../frontend/src/services/apiClient.ts)
  - [`frontend/src/types/workPackage.ts`](../../frontend/src/types/workPackage.ts)
  - [`frontend/src/services/workPackageApi.ts`](../../frontend/src/services/workPackageApi.ts)
  - [`frontend/src/services/workPackageApi.test.ts`](../../frontend/src/services/workPackageApi.test.ts)
  - [`frontend/src/features/coordination/EvidenceChecklistPanel.tsx`](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx) *(new)*
  - [`frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx`](../../frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx)
  - [`frontend/src/features/coordination/CoordinationPage.tsx`](../../frontend/src/features/coordination/CoordinationPage.tsx)
  - [`frontend/src/features/coordination/CoordinationPage.test.tsx`](../../frontend/src/features/coordination/CoordinationPage.test.tsx)
- **Documentation:**
  - [`docs/evidence/EVIDENCE_UPLOAD_AND_STORAGE.md`](../evidence/EVIDENCE_UPLOAD_AND_STORAGE.md) *(new)*
  - [`docs/execution/WORK_PACKAGE_EXECUTION_LIFECYCLE.md`](../execution/WORK_PACKAGE_EXECUTION_LIFECYCLE.md)
  - [`docs/reports/PHASE_3_WEEK_3_DAY_14_EVIDENCE_STORAGE_REPORT.md`](PHASE_3_WEEK_3_DAY_14_EVIDENCE_STORAGE_REPORT.md) *(new)*

---

## 3. Quality Gates & Verification Results (Post-Final-Edit Unless Noted)

| Check | Command / Tool | Status | Observed Result |
|---|---|---|---|
| Backend Lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` (exit `0`) |
| Backend Typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 85 source files` (exit `0`) |
| Alembic Schema Check | `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check` | **PASS** | `No new upgrade operations detected.` (`d1513d272205 (head)`, no new migration needed) |
| Backend Pytest Suite | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | `63 passed, 1 warning in 152.91s (0:02:32)` (including live SeaweedFS roundtrip & concurrent upload/submit serialization) |
| Frontend Typecheck | `npm run typecheck` (`frontend/`) | **PASS** | `tsc -b --noEmit` (exit `0`) |
| Frontend ESLint | `npm run lint` (`frontend/`) | **PASS** | `eslint .` (exit `0`) |
| Frontend Vitest | `npm test -- --run` (`frontend/`) | **PASS** | `9` test files, `39 passed` in `30.79s` |
| Frontend Build | `npm run build` (`frontend/`) | **PASS** | `143 modules transformed`, built in `580ms` |
| Compose Rebuild & Health | `docker compose up -d --build backend frontend` & `docker compose ps` | **PASS** | `infrapulse-backend`, `infrapulse-db`, `infrapulse-seaweedfs` healthy; `infrapulse-frontend` up |
| Runtime Privacy & Auth | Health + direct S3 + unauthenticated API checks | **PASS** | `GET /health` & `/api/v1/health` `200`; `GET http://localhost:8333/infrapulse-evidence/` denied with `403`; unauthenticated `GET .../content` & `POST .../submit-for-inspection` return `401 UNAUTHENTICATED` |
| Dev DB & S3 Cleanliness | PostgreSQL & SeaweedFS bucket count query | **PASS** | `0` leftover rows (`users`, `projects`, `work_packages`, `evidence_submissions`, `evidence`, `ai_findings`, `human_decisions`, `audit_events`) and `s3_object_count = 0`; seeds intact (`roles=4`, `activity_types=3`, `evidence_requirements=3`) |
| Real Browser E2E (`/browser`) | `1440×900` & `768×1024` walkthrough (`http://localhost:5173`) | **PASS** *(pre-remediation build)* | Executed before final QA-remediation edits (`14/14` checks passed: FE 3-photo upload, modal photo view, `Submit for Inspection` → `UNDER_INSPECTION`, QI read-only view & photo modal, `0px` overflow & `>= 44px` app touch targets at `768×1024`, `0` console errors; ephemeral fixtures wiped afterward). Post-remediation UI tweaks (`<h2>`, `409` refresh, unmount cleanup) re-verified by Vitest + `tsc` + `vite build` + container rebuild. |

---

## 4. QA Verifier Audit & Remediation Summary

- Read-only adversarial audit by `@qa-verifier` confirmed **0 BLOCKER**, **0 HIGH**, **3 MEDIUM**, and **3 LOW** items with zero weakened test assertions.
- **Remediated before closeout:**
  - Offloaded `service.upload_evidence` to FastAPI's worker threadpool (`run_in_threadpool`) in [`evidence.py`](../../backend/app/api/v1/routers/evidence.py).
  - Guarded Pillow global `MAX_IMAGE_PIXELS`/`warnings.catch_warnings` mutation with `_PILLOW_GLOBAL_CONFIG_LOCK` and tightened non-empty declared MIME & allowlisted extension validation (including dotfile rejection) in [`image_processor.py`](../../backend/app/storage/image_processor.py).
  - Updated `submit_for_inspection` in [`evidence_service.py`](../../backend/app/services/evidence_service.py) to verify S3 presence & SHA-256 across all `STORED` objects (both mandatory and optional) in the submission.
  - Updated [`EvidenceChecklistPanel.tsx`](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx) (`<h2>` modal heading, `isMountedRef` unmount cleanup for `URL.createObjectURL`, `409` query invalidation) and added HTTP multipart `413`/`422` tests in [`test_evidence_storage_and_checklist.py`](../../backend/tests/test_evidence_storage_and_checklist.py).

---

## 5. Known Limitations & Recommended Next Task

- **Known Coverage Notes:** `SeaweedFSStorageClient` `ClientError`/`EndpointConnectionError`/`BotoCoreError` exception branches, `head_object`, and `python -m app.cli init-storage` are validated via live runtime checks rather than mocked boto3 unit tests (`EvidenceService` storage failures are unit-tested via `InMemoryEvidenceStorage`). Additionally, per Day 13–14 boundaries and [`WORK_PACKAGE_EXECUTION_LIFECYCLE.md`](../execution/WORK_PACKAGE_EXECUTION_LIFECYCLE.md), uploads and `submit-for-inspection` remain scoped exclusively to the assigned active `FIELD_ENGINEER`.
- **Recommended Next Task:** **Phase 3 / Week 3 / Day 15 — CPU-Only Advisory AI Pothole Screening (OpenCV + YOLOX-S ONNX)** (`ai_findings` persistence on submitted evidence, `AI ADVISORY — NON-BINDING` Slate Indigo split-pane UI, and explicit `FAILED` / Fault Rust failure states without blocking human inspection).
