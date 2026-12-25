# InfraPulse — Use Case 2 Final Implementation Baseline & Gap Closure Audit

**Audit Type:** Complete Repository-Grounded Implementation Audit & Gap Closure Assessment (Read-Only Audit — Zero Source Code Changes)  
**Challenge:** Virtusa Jatayu Season 6 — Use Case 2 (*Photo Evidence-Based Quality Checks for Infrastructure and Multi-Vendor Management System*)  
**Active Branch:** `v5.0`  
**Verified Commit:** `9b975b6e3a22a825f69c3fe885ea1e8e41771e00` (`Completely Redesigned Shiftover`)  
**Alembic Head:** `2d9ef637df79` (19 migration revisions, clean check: `No new upgrade operations detected.`)  
**Audit Date:** 2026-12-25  
**Companion Deliverables:**
- Traceability Matrix: [USE-CASE-2-REQUIREMENT-TRACEABILITY.csv](USE-CASE-2-REQUIREMENT-TRACEABILITY.csv)
- Payment Phase 1 Specification (Proposal Only): [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](../payments/PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md)

> [!IMPORTANT]
> **Source of Truth Policy:** Every compliance claim in this document is anchored to live repository code inspected on branch `v5.0` at commit `9b975b6`. Historical reports were treated as secondary context only. Where documentation conflicted with live source (for example, `backend/app/models/__init__.py` docstring claiming "17 core tables" when 25 ORM models exist, or AI-03 report sections listing older Chain B ordering vs `config.py` defaults), the live repository code governs.

---

## 1. Executive Summary

InfraPulse on branch `v5.0` is a **strong, security-hardened modular monolith POC** that reliably implements the core operational spine of Use Case 2:

`Project Configuration → Work-Zone Allocation (Dynamic & Static) → 3D Conflict Validation → Dependency DAG & Readiness → Field Execution → Evidence Upload & Private Storage → Advisory AI Screening → Human Quality Inspection → Rework or Acceptance → Append-Only Audit`

### Headline Verdict

| Dimension | Verdict | Key Finding |
|---|---|---|
| **Core Multi-Vendor & 3D Conflict Engine** | **Strong (`IMPLEMENTED_AND_VERIFIED` in design/static checks)** | Atomic `pg_advisory_xact_lock`, PostGIS `ST_Intersects`, half-open UTC overlap, symmetric `activity_compatibility`, fail-closed `ACTIVITY_RULE_UNCONFIGURED`, dual-mode Dynamic/Static zones. |
| **Scheduling & Dependencies** | **Good Core / Partial Planning** | DAG with cycle prevention and mandatory `ACCEPTED` predecessor gating is complete; **missing** WBS, Gantt, critical-path analysis, in-place rescheduling, and first-class `actual_start_at`/`actual_end_at` columns. |
| **Field Execution & Evidence Management** | **Strong Core with Nuance** | Full state machine, frozen checklist snapshots, resubmission lineage, private SeaweedFS S3, JPEG/PNG magic-byte/decode validation, SHA-256 checksums. **Nuance:** upload normalization strips EXIF and re-encodes pixels before S3 storage, so raw camera files with original EXIF are not preserved. |
| **GPS & Geofence Verification** | **Strong Advisory Foundation** | PostGIS point-in-polygon evaluation (`WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY`, etc.), capture-time vs submission-time provenance, clock-skew checks. **Limitation:** Browser geolocation is self-reported telemetry, not cryptographic attestation or anti-spoofing. |
| **AI & Computer Vision** | **Advisory Dual-Chain Implemented; Specialized CV Absent** | AI-03 dual-chain (`cloudflare_clef` / `gemini_decision` + `gemini_explanation` prompt v3) is implemented and default-disabled. Legacy local ONNX (`VISION_ENABLED`) is a placeholder with no `onnxruntime`/`opencv-python` and no model weights in `models/`. Specialized CV (segmentation, depth estimation, trench depth, compaction, thickness, material grade) is **not implemented**. |
| **Human Inspection & Audit** | **Strong & Strictly Enforced** | `QUALITY_INSPECTOR`-only `human_decisions` persisted separately from `ai_findings`. Unconditional `ENABLE ALWAYS` PostgreSQL triggers and `infrapulse_runtime` `SELECT`/`INSERT`-only grants protect `audit_events`. |
| **Payment & Milestones** | **Absent (`OUT_OF_POC_SCOPE` / Proposed)** | **Zero** payment, tender, contract, milestone, escrow, invoice, payout, currency, or settlement models/APIs/UI exist. Only advisory disclaimer strings appear in AI schemas/code. |
| **AI-03 Shared Quota Scope** | **Verified for Chain B / Partial Gap for Chain A** | `LocalUsageBudgetTracker` uses `(provider_quota_scope_id, provider_id, model_id)` (not InfraPulse `project_id`). **Gap found:** Chain A classifier models (`gemini-decision-2`, `@cf/cloudflare/clef-flash`) lack default entries in `AI_MODEL_QUOTA_BUDGETS`, so `cls_budget_tracker` silently becomes `None` unless manually configured, and single-provider Chain A execution bypasses `execute_with_model_chain`. |
| **Production & Physical Pilot Readiness** | **Not Ready for Production Pilot** | `frontend.prod.Dockerfile` and `infrastructure/nginx/default.conf` exist on disk, but `docker-compose.yml` still runs Vite dev server, exposes DB/SeaweedFS ports, lacks TLS, omits several env vars in Compose forwarding, has no deep `/health/ready` probe, and lacks verified backup/restore drills and physical Android/iOS field testing. |

---

## 2. Verified Repository Baseline and Branch Details

| Field | Observed Value |
|---|---|
| **Active Branch** | `v5.0` (`git branch --show-current`) |
| **HEAD Commit** | `9b975b6e3a22a825f69c3fe885ea1e8e41771e00` |
| **Working Tree (`git status --short`)** | Clean (no modified, staged, or untracked files at audit start) |
| **Recent Commits** | `9b975b6` Completely Redesigned Shiftover; `ed6e89b` Documented code; `68798f4` implemented ai SCREENING; `c5adb4d` ALMOST COMPLETED; `693e278` added ai 14-12; `580397e` Integrated AI adapter; `092a389` completed geomap; `7ca9034` added map layers; `80c978f` ResignedUI; `b70361c` impleemenyed proj mng |
| **Alembic Head** | `2d9ef637df79` (parent `4434a4cb32d8`) |
| **Migration Revisions Count** | `19` Python files in `backend/migrations/versions/` |
| **ORM Models Count** | `25` model files in `backend/app/models/` (`backend/app/models/__init__.py` docstring is stale, reading "all 17 core tables") |
| **API v1 Router Modules** | `16` router files in `backend/app/api/v1/routers/` |
| **Test Files Count** | `35` backend test files (`backend/tests/test_*.py`); `44` frontend test files (`frontend/src/**/*.test.*`) |
| **Models Directory (`models/`)** | Only `models/index.html` (`853` bytes); no `.onnx` weights installed |
| **Dependency Drift** | `backend/requirements-dev.txt` lacks `google-genai` (present as `google-genai==3.11.0` in `backend/requirements.txt`); neither `onnxruntime` nor `opencv-python` is in `backend/requirements.txt` |

### Complete Alembic Revision Chain (`d0cbec7f6c49` → `2d9ef637df79`)

`d0cbec7f6c49` (initial schema) → `8e26a8724235` (token_version, lower email) → `ab699431e63d` (membership lifecycle) → `d1513d272205` (project_contractors) → `1f1051d46786` (human_decision submission) → `25bf27307a0e` (submission lineage & single draft) → `76d50998f444` (audit immutability trigger) → `d062b40339ab` (audit truncate trigger) → `04cdab598373` (harden audit immutability) → `f9273ecd87a9` (project checklist admin) → `8aeb8bf02078` (platform roles & project provisioning) → `acb0602c15f1` (evidence_locations) → `1d3d5454f0cd` (evidence_geofence_checks) → `af4297707628` (ai_findings provider-independent) → `d707e4385b03` (nullable model_version) → `c52b2853da27` (dual-mode zone management) → `51a6456075ac` (auth_refresh_sessions) → `4434a4cb32d8` (grant runtime refresh sessions) → **`2d9ef637df79`** (`ai_findings.routing_metadata_json`, head).

### Five Official Roles Confirmed in Code

1. **`PLATFORM_ADMINISTRATOR`** (`PlatformRoleCode` in `backend/app/core/permissions.py`) — installation-wide governance (`user_platform_roles`), strictly separate from project roles.
2. **`PROJECT_ADMINISTRATOR`** (`RoleCode`) — project config, memberships, zones, compatibility, checklists, dependencies, archival. Cannot record inspection decisions.
3. **`CONTRACTOR_SUPERVISOR`** (`RoleCode`) — contractor-scoped work requests, reservations, cancellations, engineer assignment.
4. **`FIELD_ENGINEER`** (`RoleCode`) — assigned work execution, evidence uploads, resubmission cycles.
5. **`QUALITY_INSPECTOR`** (`RoleCode`) — exclusive holder of `Permission.INSPECTION_DECIDE` (`ACCEPTED` / `REWORK_REQUIRED`).

---

## 3. Original Use Case 2 Interpretation

Virtusa Jatayu Season 6 — Use Case 2 calls for a centralized, multi-vendor infrastructure coordination and photo evidence-based quality assurance platform that addresses:
1. Overlapping/uncoordinated contractor work in shared geographic areas (often described with pincode/locality context in the challenge).
2. Sequential dependencies across multi-stage road/utility work (`ROAD_CUTTING` → `UNDERGROUND_CABLE_INSTALLATION` → `ROAD_RESTORATION`).
3. Structured field execution and photo evidence verification tied to activity-specific checklists and site location/GPS.
4. AI/CV-assisted quality screening (the challenge mentions segmentation, depth estimation, object detection, defects, barriers, trench depth, compaction, thickness, material grade, contract-spec comparison).
5. Human accountability, auditability, and rework loops.
6. Downstream tender milestone verification (`VERIFIED`), AI score ≥ 85%, escrow release, and conditional vendor payout.

**Critical POC Scope Boundary:** Per `AGENTS.md` and `docs/PRD.md`, InfraPulse's 4-week POC explicitly excludes actual payment processing, escrow custody, fund transfers, smart contracts, blockchain, autonomous AI approvals, native mobile apps, live GPS tracking, Redis/Celery/Kafka, and paid mandatory AI SaaS. Those boundaries must be respected without misrepresenting excluded items as implemented features.

---

## 4. Current Architecture

Three-layer modular monolith (`frontend/` → `backend/app/` → PostgreSQL 17 + PostGIS 3.5 + SeaweedFS S3):

- **Presentation (`frontend/src/`):** React 19.3.1, TypeScript ~6.0.3, Vite 8.4.0, Tailwind CSS v4.3.5, React Router 7.18.7, TanStack Query 5.108.4, Leaflet 1.9.4, React Leaflet 5.0.0, Leaflet-Geoman Free 2.20.8. Lazy-loaded routes in `frontend/src/app/App.tsx`: `/`, `/work-zone-map`, `/platform-admin`, `/profile`, `/projects`, `/projects/:projectId`, `/contractors`, `/members`, `/work-zones`, `/spatial-analysis`, `/coordination`, `/work-packages/:workPackageId`, `/activities`, `/checklists`, `/audit`.
- **Business Services (`backend/app/`):** Python 3.13, FastAPI 0.165.1, Pydantic v2, SQLAlchemy 2.1.9, GeoAlchemy2 0.21.0, Alembic 1.20.1, Boto3 1.44.18, Pillow 12.3.0, `google-genai` 3.11.0.
- **Data & Infrastructure:** PostgreSQL 17 + PostGIS 3.5 (`postgis/postgis:17-3.5`) with 3-principal role separation (`infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`), single-container SeaweedFS (`chrislusf/seaweedfs:4.56`) private S3 bucket (`infrapulse-evidence`), and Docker Compose.
- **AI Inspection Layer (`backend/app/ai/`):** Dual-chain advisory orchestration:
  - Chain A (Classification): `CloudflareClefProvider` (`@cf/cloudflare/clef-flash`) / `GeminiDecisionProvider` (`gemini-decision-2`), zero output tokens.
  - Chain B (Explanation): `GeminiExplanationProvider` (`gemini-explanation-prompt-v3`), strict JSON schema via `Part.from_bytes`.
  - Default flags verified via `Settings(_env_file=None)`: `AI_INSPECTION_ENABLED=False`, `AI_EXPLANATIONS_ENABLED=False`, `AI_CLASSIFIER_FALLBACK_ENABLED=True`, `GEMINI_HELIUM_ENABLED=False`, `AI_EXPLAIN_SATISFIED_CRITERIA=False`, `VISION_ENABLED=False`.
- **Security Controls:** HS256 JWT in React memory + rotating `HttpOnly` refresh cookie + Origin CSRF check; Argon2 password hashing; `SlidingWindowRateLimiter` (process-local); `ENABLE ALWAYS` triggers on `audit_events` with `infrapulse_runtime` limited to `SELECT`/`INSERT`; project-scoped `pg_advisory_xact_lock` namespaces (`1001–2002`).

---

## 5. Requirement-by-Requirement Compliance Matrix

Status legend: `IMPLEMENTED_AND_VERIFIED` · `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` · `PARTIALLY_IMPLEMENTED` · `NOT_IMPLEMENTED` · `OUT_OF_POC_SCOPE` · `REQUIRES_BUSINESS_DECISION`.

*Note: Checks run in this audit were strictly read-only (`ruff`, `mypy`, `alembic current`/`check`, `docker compose config`/`ps`, live `/health` & HTTP 200). Full DB-backed `pytest`, `vitest`, and authenticated browser E2E suites were **not re-executed** during this read-only audit; hence runtime-dependent modules are marked `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` where no fresh test run was executed in this turn, with historical reports referenced separately.*

| ID | Area | Requirement | Status | Primary Evidence |
|---|---|---|---|---|
| UC2-01 | Multi-Vendor | Project & contractor visibility and association | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `backend/app/models/project_contractor.py`, `backend/app/api/v1/routers/contractors.py`, `frontend/src/features/contractors/ProjectContractorsPage.tsx` |
| UC2-02 | Multi-Vendor | 5-role RBAC & contractor/engineer scoping | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `backend/app/core/permissions.py`, `backend/app/api/v1/routers/platform_admin.py`, `memberships.py` |
| UC2-03 | Spatial | Dynamic & Static Work Zones (SRID 4326 MultiPolygon + GiST) | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `backend/app/models/work_zone.py`, `static_zone.py`, `backend/app/api/v1/routers/work_zones.py`, `static_zones.py` |
| UC2-04 | Spatial | Pincode & locality metadata storage | `PARTIALLY_IMPLEMENTED` | `static_zone.py:54-55` (StaticZone only; absent on WorkZone; placeholder grid warning in `WorkZonesPage.tsx:1124`) |
| UC2-05 | Spatial | Backend pincode search / lookup API | `NOT_IMPLEMENTED` | `static_zones.py:31-45` supports only `active_only`; filtering is client-side in `WorkZonesPage.tsx:342` |
| UC2-06 | Spatial | 3D conflict prevention (`ST_Intersects` + UTC overlap + compatibility) | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `reservation_repository.py:21-51`, `work_request_service.py:290-390` |
| UC2-07 | Spatial | Atomic concurrent reservation locking (`pg_advisory_xact_lock`) | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `backend/app/db/locks.py`, `work_request_service.py:440-448` |
| UC2-08 | Spatial | Compatible concurrent work allowed in shared area | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `work_request_service.py:338-347` |
| UC2-09 | Spatial | Reservation cancellation & re-reservation recovery | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `work_packages.py:67-95`, `work_packages.py:194-219` (`POST .../reservation`) |
| UC2-10 | Spatial | In-place reservation rescheduling endpoint | `NOT_IMPLEMENTED` | Absent in `work_packages.py` (must cancel and re-request) |
| UC2-11 | Spatial | GIS spatial & proximity analysis (overlap/buffer/distance) | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `work_zones.py:163-213`, `SpatialAnalysisPage.tsx` |
| UC2-12 | Scheduling | Dependency DAG, cycle prevention & `ACCEPTED` gating | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `dependency_service.py:140-238`, `routers/dependencies.py` |
| UC2-13 | Scheduling | Blocked package & downstream readiness updates | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `dependency_service.py`, `human_inspection_service.py:389-400` |
| UC2-14 | Scheduling | First-class schedule vs actual columns (`actual_start_at`, `actual_end_at`) | `NOT_IMPLEMENTED` | Absent in `backend/app/models/work_package.py` (only `planned_start_at`/`planned_end_at`; actuals only in `audit_events`) |
| UC2-15 | Scheduling | WBS, Gantt chart, critical-path analysis | `NOT_IMPLEMENTED` | Zero Gantt/WBS/CPM modules in `backend/` or `frontend/` |
| UC2-16 | Field/Evidence | Engineer assignment & reassignment | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `work_packages.py:144-169`, `222-248`, `AssignEngineerDialog.tsx` |
| UC2-17 | Field/Evidence | Activity-specific checklist admin (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`) | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `evidence.py:345-449`, `ChecklistsPage.tsx`, `checklist_admin_service.py` |
| UC2-18 | Field/Evidence | JPEG/PNG validation + private SeaweedFS + SHA-256 | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `image_processor.py`, `evidence.py:92-165` |
| UC2-19 | Field/Evidence | Raw original camera file & EXIF preservation | `NOT_IMPLEMENTED` | `image_processor.py:135-172` strips EXIF/ICC/XMP and re-encodes before storage/hashing |
| UC2-20 | Field/Evidence | Immutable submission snapshots & resubmission lineage | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `evidence_service.py:114-149`, migrations `25bf27307a0e`, `1f1051d46786` |
| UC2-21 | Field/Evidence | Upload progress & abort support | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `frontend/src/services/uploadTransport.ts` (note: no offline queue / persistent retry store) |
| UC2-22 | GPS/Geofence | Device geolocation capture, accuracy, provenance & clock-skew checks | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `deviceMedia.ts`, `evidence_location_validator.py`, `evidence_location.py` |
| UC2-23 | GPS/Geofence | PostGIS geofence evaluation & inspector display | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `geofence_service.py`, `evidence_geofence_check.py`, `EvidenceLocationSummary.tsx`, `EvidenceLocationMap.tsx` |
| UC2-24 | GPS/Geofence | Mandatory high-acc GPS, device-attested timestamps, gyro, anti-spoofing, authentic camera | `NOT_IMPLEMENTED` | Browser geolocation is optional & self-reported; no WebAuthn/Play Integrity/gyro/camera attestation |
| UC2-25 | AI/CV | AI-01/02/03 dual-chain advisory inspection & explanation | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `backend/app/ai/`, `ai_inspection.py`, `AIScreeningPanel.tsx` |
| UC2-26 | AI/CV | Shared quota scope `(provider_quota_scope_id, provider_id, model_id)` | `PARTIALLY_IMPLEMENTED` | Baseline audit found Chain A missing default budgets & single-provider bypass; closed in P0-A (see `P0-V5-BASELINE-CLOSURE-REPORT.md`) |
| UC2-27 | AI/CV | Local ONNX object detector (`VISION_ENABLED`) | `PARTIALLY_IMPLEMENTED` | Placeholder in `config.py:144-153` & `health.py`; no `onnxruntime`/`opencv-python` or `.onnx` weights in `models/` |
| UC2-28 | AI/CV | Semantic segmentation (original CV expectation) | `NOT_IMPLEMENTED` | No pixel-mask segmentation pipeline exists anywhere in `backend/` |
| UC2-29 | AI/CV | Depth estimation & trench depth verification | `NOT_IMPLEMENTED` | Marked `INSTRUMENT_OR_DOCUMENT` (`EXACT_DEPTH_MEASUREMENT`) in `criteria.py` |
| UC2-30 | AI/CV | Safety-barrier detection & visible road defects | `PARTIALLY_IMPLEMENTED` | Screened holistically via cloud VLM/decision only (`BARRIERS_AND_CONES`, `PAVEMENT_INTEGRITY`); no runtime bbox detector |
| UC2-31 | AI/CV | Compaction / material-grade / pavement thickness verification | `NOT_IMPLEMENTED` | Non-visual engineering properties marked `INSTRUMENT_OR_DOCUMENT` in `criteria.py` |
| UC2-32 | AI/CV | Contract-specification automated comparison | `NOT_IMPLEMENTED` | Static catalog guides only; no automated tender BOQ/spec PDF parsing |
| UC2-33 | AI/CV | AI-01.9 benchmark & real-world validation accuracy | `PARTIALLY_IMPLEMENTED` | `n=15` synthetic provisional labels; `n=6` real-world pilot photos (`1` excluded); awaiting civil-engineer sign-off |
| UC2-34 | Inspection | `QUALITY_INSPECTOR`-only acceptance/rework & dependency unlocking | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `human_inspection_service.py:157-405`, `routers/inspection.py` |
| UC2-35 | Audit | Append-only `audit_events` (`ENABLE ALWAYS` triggers + runtime DB grants) | `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` | `docs/security/AUDIT_IMMUTABILITY_HARDENING.md`, migrations `76d50998f444`, `d062b40339ab`, `04cdab598373` |
| UC2-36 | Payment | Tender milestone `VERIFIED`, AI ≥ 85% gate, escrow release, payout | `OUT_OF_POC_SCOPE` | Zero payment/milestone tables, endpoints, or UI in repo (only advisory disclaimers) |
| UC2-37 | Production | Production frontend container (Nginx) & HTTPS/TLS | `PARTIALLY_IMPLEMENTED` | `frontend.prod.Dockerfile` + Nginx exist on disk, unused by Compose (runs Vite dev server on HTTP port 80/5173) |
| UC2-38 | Production | Compose env forwarding & default reconciliation | `PARTIALLY_IMPLEMENTED` | Baseline found drift & unforwarded vars; reconciled in P0-B (see `P0-V5-BASELINE-CLOSURE-REPORT.md`) |
| UC2-39 | Production | Deep readiness probes, observability, backups & restore drill | `NOT_IMPLEMENTED` | `/health` is static liveness-only; no DB/S3 readiness probe, backup scripts, or restore drill verified |
| UC2-40 | Production | Physical Android Chrome & iOS Safari field pilot | `NOT_IMPLEMENTED` | No physical device-pilot report in repo |

### Requirement ID Crosswalk (Legacy Compressed Markdown IDs → Canonical 40-Row CSV IDs)

| Previous Audit Markdown ID | Canonical CSV ID(s) | Reason for Alignment |
|---|---|---|
| `UC2-01` – `UC2-25` | `UC2-01` – `UC2-25` | Identical 1:1 |
| `UC2-26` (Specialized CV, grouped) | `UC2-28`, `UC2-29`, `UC2-30`, `UC2-31`, `UC2-32` | Split to track each CV expectation individually |
| `UC2-27` (Local ONNX placeholder) | `UC2-27` | Identical 1:1 |
| `UC2-28` (AI-03 shared quota scope) | `UC2-26` | Aligned to canonical CSV order |
| `UC2-29` (QI human decisions) | `UC2-34` | Aligned to canonical CSV order |
| `UC2-30` (Append-only audit) | `UC2-35` | Aligned to canonical CSV order |
| `UC2-31` (Payment / milestones) | `UC2-36` | Aligned to canonical CSV order |
| *(Added in CSV)* | `UC2-33`, `UC2-37`, `UC2-38`, `UC2-39`, `UC2-40` | Explicit traceability for AI benchmark & production/pilot readiness |

---

## 6. Multi-Vendor and Reservation Analysis

- **Strengths verified in code:**
  - `ReservationRepository.list_overlapping_confirmed_for_geometry` (`backend/app/repositories/reservation_repository.py:21-51`) enforces: (a) `project_id` scoping, (b) `status == 'CONFIRMED'`, (c) half-open UTC overlap (`start_at < requested_end_at AND end_at > requested_start_at`), and (d) PostGIS `ST_Intersects(reserved_geometry, requested_geometry)` backed by GiST index `ix_reservations_geometry_gist` (boundary contact counts).
  - `WorkRequestService._evaluate_reservation_conflicts` (`backend/app/services/work_request_service.py:290-390`) checks symmetric activity compatibility; `COMPATIBLE` activities are allowed to share overlapping space/time, `INCOMPATIBLE` blocks with `ACTIVITY_INCOMPATIBILITY`, and missing rules **fail closed** as `ACTIVITY_RULE_UNCONFIGURED`.
  - Advisory preview (`POST .../reservations/check`) never writes DB/audit records; authoritative submission revalidates inside a transaction under `acquire_project_advisory_lock(session, LOCK_NAMESPACE_RESERVATION, project_id)`.
  - Dual-mode support: projects operate in `DYNAMIC` (editable `DRAFT` work zones) or `STATIC` (immutable `static_zones` with interior overlap blocked by `ST_Relate(..., '2********')` in `static_zone_repository.py:114`).
  - Recovery: `POST .../reservations/{id}/cancel` cancels eligible pre-execution reservations atomically; `POST .../work-packages/{id}/reservation` reserves a new slot for `REQUESTED` packages.
- **Gaps identified:**
  - No atomic in-place **reschedule** endpoint (`PATCH .../reservations/{id}` or `POST .../reschedule`). Moving a reservation requires cancellation + re-reservation.
  - Project-level single advisory lock (`pg_advisory_xact_lock`) serializes concurrent writes per project (correctness-first, potential contention at high write throughput).

---

## 7. Pincode and Spatial Allocation Analysis

- **What exists:** `StaticZone` (`backend/app/models/static_zone.py:54-55`) stores nullable `pincode` (`String(16)`) and `locality_name` (`String(200)`). `WorkZone` (dynamic mode) has **no** pincode/locality columns.
- **Clear separation verified:** Pincode is strictly **metadata/discovery**; actual conflict enforcement always uses PostGIS `MultiPolygon` geometry (`SRID 4326`), never pincode string matching. That is architecturally correct.
- **Gaps identified:**
  - `GET /api/v1/projects/{project_id}/static-zones` (`static_zones.py:31-45`) accepts only `active_only` — **no** `pincode` or `locality` backend filter/query parameter, and no cross-project pincode lookup.
  - Pincode search is implemented only **client-side** on already-fetched static zones in `frontend/src/features/work-zones/WorkZonesPage.tsx:342`.
  - `WorkZonesPage.tsx:1124` explicitly warns: *"Demonstration Placeholder Grid — Not an official municipal or pincode boundary."* Real municipal/postal GIS boundaries are not loaded.

---

## 8. Dependency and Scheduling Analysis

- **What exists:**
  - Directed acyclic graph (`task_dependencies`) with backend cycle prevention, mandatory predecessor `ACCEPTED` requirement, `BLOCKED`/`READY_TO_START` state transitions, downstream readiness re-evaluation inside `HumanInspectionService.record_decision` (`human_inspection_service.py:389-400`), and impact graph API (`GET .../impact-graph`).
  - `WorkExecutionService.start_work_package` revalidates active zone, confirmed reservation, and all mandatory predecessors under locks (`2001` → `2002`) before transitioning `READY_TO_START → IN_PROGRESS`.
- **What is missing:**
  - **First-class actual timestamps:** `WorkPackage` (`backend/app/models/work_package.py`) has `planned_start_at` and `planned_end_at`, but **no** `actual_start_at`, `actual_end_at`, or `completed_at` columns. Schedule-vs-actual variance requires aggregating `audit_events`.
  - **WBS / Gantt / Critical Path:** Absent in both backend and frontend. Having reservation windows + a DAG does **not** equate to Gantt or CPM functionality.
  - **In-place rescheduling with cascade preview:** Not implemented.

---

## 9. Evidence Integrity and Location Audit

### Evidence Lifecycle & Storage
- **Implemented:** Layered validation in `backend/app/storage/image_processor.py` (streaming size limit, allowlisted extensions `.jpg`/`.jpeg`/`.png`, declared MIME, magic-byte signature, Pillow decode, max dimensions/pixels, DecompressionBomb guard), private SeaweedFS S3 bucket (`infrapulse-evidence`), backend-authenticated streaming (`GET .../evidence/{id}/content`), SHA-256 verification on download (`ETag`), frozen checklist snapshots at submission (`evidence_service.py:114-149`), resubmission lineage (`submission_number`, `DRAFT` → `SUBMITTED` → `SUPERSEDED`), and XHR upload progress/abort (`frontend/src/services/uploadTransport.ts`).
- **Important Integrity Nuance (EXIF Stripping):** `_strip_metadata_from_image` (`image_processor.py:135-172`) re-encodes uploaded JPEGs (quality 92) and PNGs to strip **100% of EXIF, ICC, XMP, and text metadata** before storing in SeaweedFS and computing SHA-256.
  - *Benefit:* Strong privacy and image-sanitization posture.
  - *Gap:* Embedded EXIF GPS/timestamps are discarded on upload, and the stored object is a **normalized derivative**, not the bit-for-bit original camera file.
- **Upload retry / draft recovery:** In-browser progress and abort exist, plus server-side `DRAFT` submission persistence. However, there is **no** IndexedDB/ServiceWorker offline upload queue or automatic retry scheduler for dropped field connections.

### GPS & Geofence Verification
- **Implemented:**
  - `evidence_locations` (`backend/app/models/evidence_location.py`) captures optional browser geolocation separately from image bytes, distinguishing `CAPTURE_TIME_DEVICE_FIX` (`IN_APP_CAMERA`) vs `SUBMISSION_TIME_DEVICE_FIX` (`EXISTING_PHOTO`) vs `NONE`, with accuracy (`accuracy_m`), `location_acquired_at`, `photo_captured_at`, `timestamp_delta_ms`, and `location_status`.
  - Server-side clock-skew validation (`evidence_location_validator.py`): max future skew `5 min`, max past age `24 hr`.
  - PostGIS evaluation (`geofence_service.py`) produces advisory statuses: `WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY` (threshold `GEOFENCE_MAX_ACCURACY_M = 100.0`), `NOT_CHECKED`, `INVALID_LOCATION`, `ZONE_UNAVAILABLE`, `CHECK_FAILED`, plus stale-zone SHA-256 detection and re-evaluation (`POST .../geofence/re-evaluate`).
- **Explicitly NOT Supported (Must Not Be Claimed):**
  - Mandatory high-accuracy GPS capture (currently optional and non-blocking).
  - Device-attested hardware timestamps or cryptographic provenance.
  - Gyroscope / compass / orientation validation.
  - Anti-spoofing controls (mock-location detection, Play Integrity, App Attest).
  - Guaranteed authentic physical camera capture (browser `getUserMedia` + canvas `toBlob` can be fed virtual cameras or manipulated clients).

---

## 10. AI and Computer Vision Capability Audit

### Active Architecture (`backend/app/ai/`)
- **AI-01 (Foundation):** Provider-independent contracts, `EvidenceInspectionPreparer` (EXIF-stripped derivative ≤1536px / 2MB), `CloudflareClefProvider` (`@cf/cloudflare/clef-flash`), `ai_findings` persistence, API endpoints, and `AIScreeningPanel.tsx`.
- **AI-02 (Operational Screening):** Background auto-screening hook on `submit-for-inspection` (`evidence.py:258-281`), idempotency keys, batched work-package summary endpoint, criterion catalog **`2026-12-v2`** splitting visual vs `INSTRUMENT_OR_DOCUMENT` criteria (`backend/app/ai/domain/criteria.py`).
- **AI-03 (Dual-Chain Failover & Explanations):** `GeminiDecisionProvider` (`gemini-decision-2`) + `CloudflareClefProvider` for Chain A; `GeminiExplanationProvider` (**`gemini-explanation-prompt-v3`**) for Chain B with strict JSON schema, `Part.from_bytes`, opaque `evidence_refs`, `CONTRADICTS_CLASSIFICATION` disagreement warnings, and failure isolation (`Chain B` failure never fails `Chain A` or writes `human_decisions`).
- **Legacy Local ONNX (`VISION_ENABLED`):** Exists only in `config.py:144-153` and `health.py:21,33`. Neither `onnxruntime` nor `opencv-python` is installed in `backend/requirements.txt`, and `models/` contains only `index.html`.

### Assessment of All 10 Original Computer Vision Expectations

| # | Original CV Expectation | Status in Running App | Reality Check |
|---|---|---|---|
| 1 | Semantic segmentation | `NOT_IMPLEMENTED` | No pixel-mask segmentation model exists anywhere in `backend/`. |
| 2 | Depth estimation | `NOT_IMPLEMENTED` | No monocular/stereo depth estimation model exists. |
| 3 | Object detection (bounding boxes) | `NOT_IMPLEMENTED` | Only offline scratch experiments ran `rdd2022` ONNX models in AI-01.9/AI-01.10; nothing is installed or wired in `backend/app`. |
| 4 | Trench depth verification | `NOT_IMPLEMENTED` | Marked `INSTRUMENT_OR_DOCUMENT` (`EXACT_DEPTH_MEASUREMENT`) in `criteria.py`. |
| 5 | Safety-barrier detection | `PARTIALLY_IMPLEMENTED` (advisory VLM/decision only) | Screened holistically via `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES` when cloud AI is enabled; no bounding-box detector. |
| 6 | Visible road defects | `PARTIALLY_IMPLEMENTED` (advisory VLM/decision only) | Screened via `ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY` when cloud AI is enabled; no localized defect detector in runtime. |
| 7 | Compaction verification | `NOT_IMPLEMENTED` | Physically impossible from RGB photos; marked `INSTRUMENT_OR_DOCUMENT` (`COMPACTION_DENSITY`, `SUBBASE_COMPACTION`). |
| 8 | Material-grade verification | `NOT_IMPLEMENTED` | Cannot be verified from surface photos; requires lab/document records. |
| 9 | Pavement thickness verification | `NOT_IMPLEMENTED` | Marked `INSTRUMENT_OR_DOCUMENT` (`PAVEMENT_THICKNESS_CORE`). |
| 10 | Contract-specification comparison | `PARTIALLY_IMPLEMENTED` | Checklist rules (`2026-12-v2`) encode qualitative visual guides, not automated parsing/comparison against tender BOQ/spec PDFs. |

### AI-01.9 / AI-01.10 Benchmark Dataset Quality Assessment
- **Synthetic set (`AI-01-9-Synthetic-Evaluation-Dataset/`):** 20 files total in directory (15 evaluated PNG images + CSV + sample files). All reference labels remain **`PROVISIONAL_VISUAL_INSPECTION`** with blank `human_verified_outcome` — **awaiting qualified civil-engineering sign-off**.
- **Real-world set (`AI-01-8-Pilot-Images/`):** Only **6** real-world photos (`1` excluded/unsuitable due to worker faces/out-of-scope vault; `0` files in `evidences/`).
- **Verdict:** The 15-image synthetic benchmark is **exploratory only** and **MUST NOT** be presented as production model accuracy or used to drive automated acceptance or payment thresholds (e.g., the challenge's "≥ 85% AI quality score").
- **Licensing caveat (from AI-01.9/AI-01.10):** `yolov8s_adam.onnx` embeds `AGPL-3.0 (Ultralytics)` metadata and must not enter production builds without legal clearance.

---

## 11. Human Inspection and Accountability Audit

- **Exclusive `QUALITY_INSPECTOR` authority:** Enforced at both router (`require_project_roles(RoleCode.QUALITY_INSPECTOR)` in `inspection.py:61`) and service layer (`human_inspection_service.py:157-164`). `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, and `FIELD_ENGINEER` receive `403`.
- **Mandatory prerequisites:** `UNDER_INSPECTION` state, non-empty `SUBMITTED` evidence submission, complete mandatory checklist against frozen submission snapshot. **AI findings are never a prerequisite, blocker, or auto-approver.**
- **Rework & history:** Multiple submission cycles preserved immutably; `REWORK_REQUIRED` captures comments and `rework_reasons`. Idempotent retry protection avoids duplicate decisions on exact repeats.
- **Dependency unlocking:** Only `ACCEPTED` calls `reevaluate_downstream_readiness` (`human_inspection_service.py:389-400`).
- **Audit immutability:** Unconditional `ENABLE ALWAYS` PostgreSQL triggers reject `UPDATE`, `DELETE`, and `TRUNCATE` (`42501`), and `infrapulse_runtime` holds `SELECT`/`INSERT` only on `audit_events` (`docs/security/AUDIT_IMMUTABILITY_HARDENING.md`). Zero bypass paths were found in `ai_findings` or frontend code.

---

## 12. Payment and Milestone Capability Audit

Repository-wide search across `backend/app/`, `frontend/src/`, and `backend/migrations/` for `payment`, `settlement`, `escrow`, `tender`, `milestone`, `invoice`, `payout`, `currency`, `smart contract`, `blockchain`, `razorpay`, `stripe` returned **zero implemented payment/milestone features**. The only hits were advisory disclaimer comments/strings in `vocabulary.py`, `cloudflare_clef.py`, and `schemas/ai_inspection.py` stating that AI never authorizes payments, plus `prepayment` as a billing-restriction keyword in `error_classifier.py:222`.

- **Status:** `OUT_OF_POC_SCOPE` for the 4-week POC; **proposal ready** in [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](../payments/PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md) covering **Payment Phase 1 — Milestone Eligibility & Payment Authorization Workflow** (strictly without actual bank transfers, gateways, escrow custody, smart contracts, or settlement state).

---

## 13. AI-03 Shared Quota-Scope Verification

Direct code inspection of `config.py`, `circuit_breaker.py`, `error_classifier.py`, `model_chain.py`, `inspection_service.py`, `.env.example`, `docker-compose.yml`, and `test_ai_03_routing_and_explanations.py`:

| Check | Result | Code Evidence & Details |
|---|---|---|
| Stable upstream quota scope key `(provider_quota_scope_id, provider_id, model_id)` | **PASS** | `circuit_breaker.py:39,306-310` uses `BudgetKey = tuple[str, str, str]`; `config.py:412-422` returns `GEMINI_QUOTA_SCOPE_ID` / `CLOUDFLARE_QUOTA_SCOPE_ID` (never InfraPulse project UUID or API keys). |
| Two InfraPulse projects sharing one API project share quota | **PASS (for Chain B / configured models)** | `inspection_service.py:928` passes `quota_scope_id=settings.resolve_provider_quota_scope(ep.provider_id)`; tested by `test_two_infrapulse_projects_share_one_gemini_api_project_quota_scope` (`test_ai_03_routing_and_explanations.py:1215-1280`). |
| Classification & explanation share same model budget | **PARTIAL GAP** | `LocalUsageBudgetTracker` does **not** include `task_type` in `BudgetKey` — **good**. **HOWEVER**, `_default_model_quota_budgets()` (`config.py:55-64`) contains only Chain B models (`3.5-flash-lite`, `3.1-flash-lite`, `3.8-flash`). Neither `gemini-decision-2` nor `@cf/cloudflare/clef-flash` has a default entry, so `inspection_service.py:1143-1151` sets `cls_budget_tracker = None` by default. Moreover, when only 1 classifier provider is configured (`inspection_service.py:1118-1123`), it bypasses `execute_with_model_chain` entirely (skipping both circuit breaker and budget tracker). |
| Circuit-breaker scopes stay task-specific | **PASS** | `BreakerKey = tuple[TaskType, str, str]` (`circuit_breaker.py:38`). |
| Unlisted models fail closed | **PASS** | `config.py:406-410` & `circuit_breaker.py:251-258` raise `ValueError` / `MissingModelQuotaError`; `model_chain.py:187-217` fails with `FailureCategory.UNCONFIGURED` (`is_failover_eligible=False`). |
| Empty Compose env vars do not crash Pydantic | **PASS** | `GEMINI_HELIUM_RPM/TPM/RPD` (`config.py:332-339`) and `AI_MODEL_QUOTA_BUDGETS` (`config.py:341-365`) safely normalize `""` / whitespace. |
| Provider errors classified correctly; only safe retryable errors fail over | **PASS** | `error_classifier.py`: `401`, `403`, `400`/`413`/`415`/`422`, billing/`quotaValue="0"` stop immediately (`NON_FAILOVER_CATEGORIES`). `429` RPM/TPM/RPD, `503`/`5xx`, `408`, `404` (`INVALID_MODEL` checked before `VisionInvalidRequestError`), and malformed JSON fail over safely. |
| Auth & billing failures never bypassed | **PASS** | `AUTH_FAILURE`, `PERMISSION_DENIED`, `BILLING_RESTRICTED`, `INVALID_REQUEST` have `is_failover_eligible=False`. |
| Local budgets never override authoritative provider `429` | **PASS** | Tested in `test_concurrent_requests_respect_per_model_rpm_and_fail_over_safely`; provider `429` opens circuit breaker regardless of local headroom. |
| Process-local / multi-worker caveat | **KNOWN LIMITATION** | `ModelCircuitBreaker` and `LocalUsageBudgetTracker` live in process memory (`app.state`, `main.py:72-76`). Multiple replicas/workers maintain separate counters. |
| Model lifecycle note | **RISK** | `gemini-3.1-flash-lite` has scheduled shutdown **`2027-05-07`** (`config.py:69`). |
| Doc drift note | **MINOR** | `config.py` defaults `GEMINI_EXPLANATION_MODEL_CHAIN` to `gemini-3.8-flash → gemini-3.5-flash-lite → gemini-3.1-flash-lite` (matching AI-03 Section 12), whereas AI-03 report Sections 1/3/4 still depict `3.5 → 3.1 → 3.8`. |

---

## 14. Production and Physical Pilot Readiness

### Software & Packaging Gaps
- **Dev server in Compose:** `docker-compose.yml:170` builds `infrastructure/docker/frontend.Dockerfile` (Vite dev server), **not** `infrastructure/docker/frontend.prod.Dockerfile` + `infrastructure/nginx/default.conf` (both exist on disk, unused by Compose).
- **TLS / HTTPS absent:** `infrastructure/nginx/default.conf` listens on HTTP port `80` only. Browser camera (`getUserMedia`) and high-accuracy geolocation require HTTPS outside `localhost`.
- **Exposed infrastructure ports:** `docker-compose.yml` publishes `5432:5432` (PostgreSQL) and `8333`, `8888`, `9333` (SeaweedFS S3/filer/master) directly to the host network.
- **Env forwarding & default drift:** `docker-compose.yml` does not forward `SMTP_*`, `INVITATION_EXPIRE_HOURS`, `AUTH_RATE_LIMIT_*`, `INVITATION_RATE_LIMIT_*`, `GEOFENCE_MAX_ACCURACY_M`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_REFRESH_COOKIE_*`, or `DEMO_SEED_ENABLED`. Default drift exists between `.env.example` and `docker-compose.yml` (`ACCESS_TOKEN_EXPIRE_MINUTES` 30 vs 60; `MAX_IMAGE_WIDTH/HEIGHT` 12000 vs 4096; `MAX_IMAGE_PIXELS` 40M vs 16.7M; `VISION_MODEL_PATH` hyphen vs underscore).
- **Deep readiness probe missing:** `/health` and `/api/v1/health` return static `{"status":"ok"}` without checking PostgreSQL or SeaweedFS connectivity.
- **Process-local rate limiter:** `SlidingWindowRateLimiter` (`main.py:72`) is in-memory per worker.
- **Dependency drift:** `backend/requirements-dev.txt` lacks `google-genai`. No automated CI security/vulnerability scan pipeline is present in inspected files.

### Operational Deployment & Physical Pilot Prerequisites (`NOT RUN / NOT VERIFIED`)
- Secret management (external KMS/secret files instead of `.env` injection).
- Demo-seed disabled verification in staging/production config.
- Automated PostgreSQL (`pg_dump`) + SeaweedFS bucket backup scripts, retention, and clean-volume restore drill.
- Structured centralized logging, metrics, and alerting.
- Physical **Android Chrome** & **iOS Safari** field testing (real camera capture, rear camera orientation, GPS accuracy indoors/urban canyons, poor network drop/recovery, upload interruption).
- Real multi-contractor pilot dataset (≥ 50–100 photos per activity with civil-engineer labels) and AI failure recovery drill.

---

## 15. Existing Tests and Actual Verification Results

Strictly truthful results executed **during this read-only audit** (zero external AI calls, zero DB mutations):

| Check | Command | Status | Observed Output |
|---|---|---|---|
| Git preflight | `git branch --show-current`, `git rev-parse HEAD`, `git status --short` | **PASS** | Branch `v5.0`, commit `9b975b6e3a22a825f69c3fe885ea1e8e41771e00`, clean tree |
| Artifact counts | PowerShell file counts | **PASS** | `35` backend test files, `44` frontend test files, `19` migrations, `25` ORM models, `16` router modules |
| Default AI flags check | `Settings(_env_file=None)` | **PASS** | All feature flags `False` (`AI_CLASSIFIER_FALLBACK_ENABLED=True`); chain = `['gemini-3.8-flash', 'gemini-3.5-flash-lite', 'gemini-3.1-flash-lite']` |
| Backend lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| Backend typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 150 source files` |
| Alembic current & check | `alembic -c backend/alembic.ini current` & `check` | **PASS** | `2d9ef637df79 (head)`, `No new upgrade operations detected.` |
| Docker Compose config | `docker compose config --quiet` | **PASS** | Exit code `0` |
| Docker Compose status | `docker compose ps` | **PASS** | `db`, `seaweedfs`, `backend` healthy; `frontend` up |
| Live health endpoints | `GET /health`, `GET /api/v1/health`, `GET http://localhost:5173/` | **PASS** | Backend `ok` (`vision_enabled: false`); frontend HTTP `200` |
| Frontend typecheck & lint | `npm run typecheck`, `npm run lint` | **PASS** | `tsc -b --noEmit` exit `0`; `eslint .` exit `0` |
| Full backend `pytest` (35 files) | — | **NOT RUN** | Excluded in read-only audit to avoid mutating/resetting test DB fixtures during audit turn |
| Full frontend `vitest` (44 files) | — | **NOT RUN** | Excluded during read-only audit |
| Disposable migration round-trip | — | **NOT RUN** | Never run against dev DB; deferred to implementation cycle |
| Authenticated live browser E2E | — | **NOT RUN** | No credentials supplied; read-only audit |
| Live external AI calls | — | **NOT RUN** | Explicitly prohibited during audit |

---

## 16. P0 / P1 / P2 Implementation Backlog

### P0 — Core Use Case 2 Closure (High-Value Integrity & Governance Gaps)
1. **AI-03 Chain A Quota Coverage:** Add explicit default/required quota config (or documented opt-in budgets) for Chain A classifier models (`gemini-decision-2`, `@cf/cloudflare/clef-flash`) and route single-provider Chain A calls through `execute_with_model_chain` so circuit breaking and shared quota tracking apply uniformly.
2. **Compose & Config Drift Reconciliation:** Reconcile defaults across `.env.example`, `docker-compose.yml`, and `config.py` (`ACCESS_TOKEN_EXPIRE_MINUTES`, `MAX_IMAGE_*`, `VISION_MODEL_PATH`); sync `backend/requirements-dev.txt` with `google-genai==3.11.0`; fix stale docstrings (`models/__init__.py` 17 → 25 tables; AI-03 report Chain B ordering).
3. **Full Baseline Test Sign-Off on `v5.0`:** Execute complete `pytest` (35 files), `vitest` (44 files), migration round-trip on disposable DB, and authenticated 5-role E2E walkthrough on branch `v5.0` to eliminate `IMPLEMENTED_BUT_NOT_CURRENTLY_VERIFIED` debt.
4. **Milestone Eligibility & Payment Authorization (Phase 1 Spec — conditional on business approval):** Implement only after stakeholder sign-off on [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](../payments/PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md).

### P1 — Pilot and Commercial Readiness
1. **Production Container & TLS Topology:** Switch Compose prod override to `frontend.prod.Dockerfile` + Nginx with HTTPS/TLS, stop exposing `5432`/`8333`/`8888`/`9333` publicly, forward missing env vars in Compose, and add `/health/ready` (DB + SeaweedFS checks).
2. **Backup, Restore & Orphan Reconciliation:** Script and drill PostgreSQL + SeaweedFS backup/restore and S3 orphan cleanup job.
3. **Physical Mobile Device Pilot:** Test real Android Chrome & iOS Safari camera capture, GPS accuracy, urban-canyon behavior, and poor-network interruption/recovery; add resilient client-side upload retry queue.
4. **Real-World Civil-Engineered Evaluation Set:** Collect ≥ 50–100 real site photos per activity with signed civil-engineer `human_verified_outcome` labels; replace `gemini-3.1-flash-lite` before May 7, 2027.
5. **Backend Pincode Search & Actual Timestamps:** Add `pincode`/`locality` query parameters to `GET .../static-zones`, add `actual_start_at`/`completed_at` columns to `work_packages`, and add safe atomic `reschedule` endpoint.
6. **Raw Original Preservation Decision:** Decide whether legal/audit policy requires storing raw EXIF-bearing originals alongside sanitized derivatives (with strict PII access control) rather than discarding EXIF at upload.
7. **Distributed State & CI Hardening:** Add CI security/dependency scanning and evaluate shared Redis/DB-backed rate limiting & AI quota counters if scaling beyond 1 backend worker.

### P2 — Advanced Product Expansion
1. **Scheduling & Planning:** Corridor/Section/Chainage hierarchy, WBS, interactive Gantt chart synchronized with map, critical-path analysis.
2. **Specialized Computer Vision:** Permissively licensed (non-AGPL) road-defect bounding-box detector behind scene-suitability gate, safety-barrier detection, segmentation, optional annotation overlay UI.
3. **Hardware/Location Trust:** Mobile companion app or platform attestation (Play Integrity / App Attest), gyroscope/heading metadata, mock-location flags.
4. **Document & Spec Comparison:** Tender BOQ/contract-spec ingestion for checklist traceability.
5. **Payment Phase 2/3:** Payment gateway/bank integration, escrow custody, settlement ledger (only after legal/compliance review).
6. **Project Assistant:** Read-only RAG/status assistant (outside current POC scope).

---

## 17. Recommended Next Implementation Increment

**Single Highest-Priority Next Task:**  
**`P0 — v5.0 Baseline Test Sign-Off, AI-03 Chain A Quota/Routing Closure & Config Reconciliation`**

*Why this comes first:* Before adding new payment or production features on `v5.0`, the team should close the concrete Chain A quota-bypass finding in `inspection_service.py` / `config.py`, align Compose/dev-requirement/doc drift, and run the complete 35-file backend + 44-file frontend + disposable migration round-trip verification so `v5.0` becomes a rock-solid, fully verified baseline ready for either Payment Phase 1 or P1 pilot deployment hardening.

---

## 18. Risks and Business Decisions Required

| Risk / Decision | Impact | Owner Decision Needed |
|---|---|---|
| **D1: Financial Authorization Role** | `PROJECT_ADMINISTRATOR` managing both contractor setup and payment approvals creates a segregation-of-duties conflict. | Decide whether to introduce a new `FINANCE_APPROVER` role or require dual-control with existing roles (see Payment Phase 1 Spec). |
| **D2: Authoritative Contract Value Source** | InfraPulse has zero tender/contract amount data today. | Define whether Phase 1 records manual contract milestones or integrates an external ERP/tender source. |
| **D3: Original Photo vs EXIF Stripping** | Current upload pipeline strips EXIF and re-encodes pixels before hashing. | Confirm whether legal/compliance requires immutable raw camera bytes stored privately alongside sanitized AI/display derivatives. |
| **D4: Official Pincode/GIS Boundaries** | Current static zones use placeholder grid metadata. | Confirm source for official municipal/postal MultiPolygon GIS boundaries for pilot cities. |
| **D5: `gemini-3.1-flash-lite` Shutdown (`2027-05-07`)** | Temporary Chain B fallback stops working on cutoff date. | Select replacement model ID prior to May 2027. |
| **D6: Real-World AI Qualification** | Synthetic 15-image labels are provisional and cannot support production accuracy claims or "85% score" payment gating. | Charter real-world photo collection and qualified civil-engineering labeling before enabling AI by default. |

---

## 19. Final Use Case 2 Compliance Verdict

**Verdict: `CORE POC SUBSTANTIALLY COMPLETE — NOT YET PRODUCTION/PAYMENT READY`**

InfraPulse genuinely delivers the **operational, geospatial, coordination, evidence-checklist, advisory AI, human-inspection, and immutable-audit core** of Virtusa Jatayu Season 6 — Use Case 2 on branch `v5.0`, with unusually strong database, RBAC, concurrency, and AI-safety engineering. It does **not** yet satisfy: (1) Payment/Milestone/Escrow workflows (intentionally deferred out of POC scope; Phase 1 proposal delivered), (2) specialized civil-engineering CV models (segmentation, depth, compaction, thickness, material grade), (3) cryptographic GPS/device attestation, (4) Gantt/WBS/CPM planning, or (5) production HTTPS/container/backup/mobile-pilot readiness.
