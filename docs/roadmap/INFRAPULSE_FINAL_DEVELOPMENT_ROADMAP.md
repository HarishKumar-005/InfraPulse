# InfraPulse — Final Development Roadmap & Phased Implementation Governance

**Document Role:** Authoritative Multi-Phase Roadmap, Architectural Governance Standard & Phase 1 Implementation Proposal  
**Verified Baseline:** Phase 3 / Week 3 / Day 18 Core + Map UX + IST/Chennai Localization + Same-Origin Vite Proxy (`90` backend pytest tests passing, `78` frontend Vitest tests passing; see [INFRAPULSE_BASELINE_AND_ACCEPTANCE_AUDIT.md](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docs/reports/INFRAPULSE_BASELINE_AND_ACCEPTANCE_AUDIT.md))  
**Status:** **PENDING OWNER APPROVAL** — No Phase 1 application code or migrations have been started.

---

## 1. Architectural Governance & Non-Negotiable Rules

Every phase in this roadmap preserves InfraPulse's verified core architecture:

- **Modular Monolith:** React 19 + TypeScript + Vite + Leaflet/Geoman frontend; Python 3.13 + FastAPI + SQLAlchemy 2 + GeoAlchemy2 backend; PostgreSQL 17 + PostGIS 3.5; private SeaweedFS S3 (`infrapulse-evidence`); Docker Compose.
- **Database & Audit Security:** Three-principal role separation (`infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`), `ENABLE ALWAYS` triggers on `audit_events`, and canonical advisory-lock ordering (`pg_advisory_xact_lock`, namespaces `1001–2002`).
- **Spatial & Temporal Truth:** PostGIS `MultiPolygon` / validated coordinates in SRID `4326` with `GiST` indexes (casting to `::geography` whenever computing meter distances/areas); UTC storage in PostgreSQL and explicit UTC API serialization with `Asia/Kolkata` (IST) UI formatting; Chennai (`13.0827`, `80.2707`) default viewport.
- **RBAC, Media & AI Separation:** PostgreSQL `user_project_roles` checked on every request (`401`/`403`/`404`), private SeaweedFS streaming with EXIF metadata stripped and SHA-256 verified, and strict table/UI/permission separation between advisory AI outputs (`ai_findings`) and human `QUALITY_INSPECTOR` approvals (`human_decisions`).
- **Explicit Exclusions (Never Introduce Without Owner Re-Charter):** Microservices, Kubernetes, Redis/Celery/RabbitMQ (without proven throughput need), ESRI proprietary stacks, full server-side raster GIS engines, continuous worker/vehicle GPS tracking, autonomous AI approvals, or mandatory paid external SaaS APIs.

---

## 2. Mandatory 10-Step Feature Acceptance Process

No task across Phases 1–6 may skip the inspection or approval gates below:

1. **Inspect Actual Source:** Read live routers, services, repositories, models, migrations, and React components (never rely on docs/memory alone).
2. **Gap Analysis:** Document what already exists, what is missing, and what is genuinely new.
3. **Operational Purpose:** State the real-world construction/QA value.
4. **Surface Impact Map:** List affected DB tables, Alembic migrations, API routes, frontend components, and env variables.
5. **Invariant & Security Check:** Verify RBAC, cross-project isolation (`403`/`404`), privacy (EXIF/GPS/S3 keys), lock order, and audit logging.
6. **Test & Acceptance Plan:** Define success criteria, negative permission tests, concurrency/lock cases, and failure-path checks.
7. **Approval Gate:** Present the scope and resolve open product decisions **before writing implementation code**.
8. **Incremental Implementation:** Build one vertical slice at a time on `main` without unrelated refactors.
9. **Full Gate Verification:** Run backend (`pytest`, `ruff`, `mypy`, `alembic check`), frontend (`typecheck`, `lint`, `vitest`, `build`), Docker Compose, and live browser checks.
10. **Truthful Closeout:** Report exact files changed, observed pass/fail outputs, limitations, and residual risks.

---

## 3. Authoritative Phased Development Roadmap (Phases 0–6)

| Phase | Priority | Depends On | Core Focus |
|---|---|---|---|
| **Phase 0** | Immediate Baseline | Existing Repo | Reconfirm all tests, Docker runtime, production Vite build, and 4-role sanity |
| **Phase 1** | **P0 (Next Up)** | Phase 0 | Close operational workflow gaps (Engineer assignment, Checklist admin, Compatibility UI, Project UI decision) |
| **Phase 2** | **P0 (Pre-Pilot)** | Phase 1 | Production Nginx/Caddy frontend, readiness probes, login rate limiting, DB/S3 backup & reconciliation, CI |
| **Phase 3** | **P1** | Phase 1 | Gantt schedule timeline, planned-vs-actual tracking, dependency/delay visualization, map sync |
| **Phase 4** | **P1–P2** | Phase 1 | Interactive layer manager, symbology polish, PostGIS area/overlap/buffer intelligence, GeoJSON import/export (QGIS prep) |
| **Phase 5** | **P2** | Phase 1, Phase 4 | Optional geofenced photo capture (privacy-safe), accuracy/source metadata, inspector map pins |
| **Phase 6** | **P3 (Advisory)** | Phase 1, Phase 2 | Empirical ONNX model qualification, bounded CPU pothole screening, bbox overlay, strict human separation |

---

### Phase 0 — Baseline Verification
- **Dependencies:** Current repository state (no feature code changes).
- **Deliverables:**
  1. Clean execution record of backend gates (`pytest`, `ruff`, `mypy`, `alembic check`) and frontend gates (`typecheck`, `lint`, `vitest`, `npm run build`).
  2. Verified Docker Compose health (`db`, `seaweedfs`, `backend`, `frontend`) + live `init-storage` & `seed-demo` walkthrough across all 4 roles.
  3. Baseline documentation alignment (already anchored by `INFRAPULSE_BASELINE_AND_ACCEPTANCE_AUDIT.md` and `INFRAPULSE_HANDS_ON_DEMONSTRATION_GUIDE.md`).
- **Acceptance Criteria:** 100% of existing automated suites green; production Vite bundle compiles cleanly; `/api/v1/health` and `/login` verified live with zero console errors.
- **Out of Scope:** Any schema changes, new features, or dependency upgrades.

---

### Phase 1 — Operational Workflow Completion
- **Priority:** **P0 — Required for complete manual end-to-end usability without CLI workarounds.**
- **Dependencies:** Phase 0.
- **Deliverables:**
  1. **Field Engineer Assignment** on work packages (optional at creation + explicit assign/reassign endpoint & UI control).
  2. **Evidence Checklist Administration & Activity Coverage** (default checklists for `ROAD_CUTTING` and `UNDERGROUND_CABLE_INSTALLATION` plus safe project-scoped requirement management without cross-project mutation).
  3. **Activity Compatibility Matrix UI** wired directly to the already-implemented `activities.py` endpoints (`GET/PUT/DELETE .../activity-compatibility`).
  4. **Project Creation UI Decision Resolution** (execute only if approved in §4 Task 1.4; otherwise document CLI bootstrap explicitly).
  5. **Full 4-Role End-to-End Browser Verification** of a newly created work package flowing through assignment → execution → evidence → inspection → rework → acceptance.
- **Acceptance Criteria:** A supervisor can create a non-demo work package, assign a contractor engineer, execute it through `READY_TO_START -> IN_PROGRESS -> EVIDENCE_PENDING -> UNDER_INSPECTION -> REWORK_REQUIRED -> ACCEPTED` on any standard activity, and configure compatibility pairs in the UI—all verified by new backend/frontend tests and live browser QA.
- **Out of Scope:** Gantt UI, production Nginx refactor, geofencing, AI ONNX screening.

---

### Phase 2 — Production Readiness and Reliability
- **Priority:** **P0 — Required before external pilot / multi-user hosting.**
- **Dependencies:** Phase 1.
- **Deliverables:**
  1. **Production Frontend Serving:** Multi-stage `frontend.Dockerfile` building `npm run build` static assets served via Nginx or Caddy (proxying `/api/v1` same-origin cleanly without exposing Vite dev server/HMR).
  2. **Deep Readiness Probes & DB Resilience:** Separate `/health/live` (process liveness) and `/health/ready` (PostgreSQL `SELECT 1` + SeaweedFS bucket probe), plus explicit SQLAlchemy pool limits & `statement_timeout`.
  3. **Security Controls:** Login/API rate limiting (per-IP/email backoff in FastAPI/reverse proxy without requiring Redis unless justified), strict `CORS_ORIGINS` validation in staging/production, host port lockdown (`db` & `seaweedfs` unexposed externally).
  4. **Backup, Restore & Reconciliation:** Scripted & tested `pg_dump`/restore (`infrapulse`), SeaweedFS bucket backup/restore, and an admin CLI job (`reconcile-storage`) detecting orphaned S3 objects from failed uploads without mutating `audit_events`.
  5. **CI & Observability:** GitHub Actions pipeline running all backend + frontend gates and production Docker build check; structured JSON logging with latency & resource monitoring metrics.
- **Acceptance Criteria:** Clean container stack builds without dev servers; backup-to-clean-volume restore succeeds; burst `/auth/login` abuse returns `429`; storage reconciliation passes dry-run/apply tests.
- **Out of Scope:** Kubernetes manifests, multi-region replication, distributed message brokers.

---

### Phase 3 — Project Scheduling and Monitoring
- **Priority:** **P1.**
- **Dependencies:** Phase 1 (particularly Field Engineer assignment & workflow completeness).
- **Deliverables:**
  1. **Read-Only Gantt / Corridor Timeline View:** Horizontal IST (`Asia/Kolkata`) schedule grouped by Work Zone or Contractor, rendering planned windows alongside actual execution timestamps (`started_at`, inspection timestamps).
  2. **Dependency & Delay Indicators:** Visual DAG connector lines/badges highlighting `BLOCKED` prerequisites, overdue planned windows (`now > planned_end_at` and status != `ACCEPTED`), and critical chain bottlenecks.
  3. **Map ↔ Timeline Synchronization:** Clicking a Gantt bar focuses the corresponding Work Zone polygon on the map and selects the package in the workbench (and vice versa).
  4. **Safe Rescheduling Endpoint (If Approved):** Explicit `POST .../work-packages/{id}/reschedule` guarded by `LOCK_NAMESPACE_RESERVATION` that runs full 3D conflict revalidation before shifting any `CONFIRMED` reservation window (atomically audited; never silent updates).
- **Mentor Alignment:** Implements mentor's Gantt timeline and dependency visualization recommendation inside the existing coordination surface without dashboard KPI clutter.
- **Acceptance Criteria:** Zero client-side schedule mutation bypassing 3D conflict locks; IST midnight crossings render accurately; 1440px & tablet viewports remain overflow-free.
- **Out of Scope:** Unconstrained drag-and-drop scheduling that skips conflict checks, predictive ML schedule optimization.

---

### Phase 4 — Advanced GIS and Spatial Intelligence
- **Priority:** **P1–P2.**
- **Dependencies:** Phase 1.
- **Deliverables:**
  1. **Interactive GIS Layer Manager & Enhanced Symbology:** Toggle visibility/opacity for base map, Work Zones by status (`DRAFT`/`ACTIVE`/`SUSPENDED`/`ARCHIVED`), Conflict/Blocked overlays, and Infrastructure Overlays.
  2. **Reference Infrastructure Overlays:** Optional read-only GeoJSON overlay layers (e.g., water mains, high-voltage feeders, arterial road centerlines prepared externally in **QGIS** and uploaded/managed per project by PA).
  3. **PostGIS Spatial Analytics:** Real-time area calculation (`ST_Area(geometry::geography)` in m²/km²), **work-zone overlap preview** during zone drafting (`ST_Intersection` geometry & overlap m²), and configurable **proximity / safety-buffer checks** (`ST_DWithin(geom::geography, utility_overlay::geography, buffer_m)`).
  4. **GeoJSON Import / Export (QGIS Interoperability):** Export project zones as valid WGS84 SRID `4326` GeoJSON (`FeatureCollection`) for editing in desktop **QGIS**, and import QGIS-prepared corridor polygons through the existing `WorkZoneRepository.validate_and_normalize_geometry` PostGIS validation gate.
- **Mentor Alignment:** Directly delivers polygon spatial analysis, infrastructure feature intersection, GIS layer management, symbology, and **QGIS as an optional external GIS prep tool**.
- **Acceptance Criteria:** Distance/area math uses `::geography` (meters/m²), never planar `4326` degrees; QGIS-exported GeoJSON imports cleanly with `ST_IsValid` enforcement; invalid geometries return structured `422`.
- **Out of Scope:** ESRI ArcGIS/Shapefile server pipelines, raster satellite/elevation processing, custom tile servers.

---

### Phase 5 — Geofencing and Location-Aware Evidence
- **Priority:** **P2.**
- **Dependencies:** Phase 1 & Phase 4 (spatial distance functions on `::geography`).
- **Deliverables:**
  1. **Optional Location Capture:** At photo upload time, optionally read browser Geolocation (`lat`, `lng`, accuracy meters) or pre-strip in-memory EXIF GPS tags (`GPSInfo`) before pixel sanitization.
  2. **Privacy-Safe Metadata & EXIF Stripping Preserved:** Continue stripping 100% of EXIF/ICC/XMP bytes from persisted SeaweedFS JPEGs/PNGs ([image_processor.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/storage/image_processor.py)); persist only bounded verification metadata (`capture_lat`, `capture_lng`, `accuracy_m`, `location_source`: `BROWSER_GEO` | `EXIF_PRE_STRIP` | `NONE`, `distance_to_zone_m`, `geofence_status`: `INSIDE_ZONE` | `WITHIN_BUFFER` | `OUTSIDE_ZONE` | `UNVERIFIED`).
  3. **PostGIS Geofence Check:** Server-side `ST_DWithin` / `ST_Distance` against the package's `work_zone.geometry` (`::geography`).
  4. **Advisory Inspector Map Visualization:** Render evidence verification pins/accuracy circles on the Quality Inspector map view alongside `geofence_status`, clearly framed as an **advisory fraud/location signal** (never hard-blocking valid uploads in tunnels/dead zones).
- **Acceptance Criteria:** SeaweedFS stored bytes still contain **zero EXIF metadata**; spoofed/distant GPS coordinates are flagged `OUTSIDE_ZONE` for inspector review; missing GPS cleanly records `UNVERIFIED`.
- **Out of Scope:** Continuous background worker/device GPS tracking, live fleet telemetry, cryptographic hardware camera attestation.

---

### Phase 6 — AI-Assisted Quality Screening
- **Priority:** **P3 — Strictly conditional on verified model qualification.**
- **Dependencies:** Phase 1, Phase 2 (production worker bounds).
- **Deliverables:**
  1. **Model Qualification Gate:** Supply and benchmark a vetted, permissively licensed single-class pothole detector (`models/yolox_s_pothole.onnx`), recording empirically measured precision/recall and calibration thresholds (never citing external RDD2022 metrics as InfraPulse accuracy).
  2. **Bounded CPU Inference Adapter:** Implement `backend/app/vision/` using `opencv-python-headless` + `onnxruntime` (`CPUExecutionProvider` strictly), strict input dimension/timeout/concurrency bounds (`VISION_TIMEOUT_SECONDS`, `VISION_MAX_CONCURRENCY`), and persistence into existing `ai_findings` (`PENDING` → `COMPLETED` | `FAILED`).
  3. **Retry & Honest Failure Semantics:** Authorized retry endpoint; `FAILED`, timed-out, or disabled screening always renders Fault Rust (`SCREENING FAILED — NO VALID AI RESULT`) and **never** shows `"No pothole detected"`.
  4. **UI Overlay & Human Separation:** Replace unavailable placeholder only when `vision_enabled=true` & finding exists, drawing toggleable Slate Indigo (`advisory-indigo-700`) detection bounding boxes over the original evidence photo inside `HumanInspectionPanel.tsx`, physically separated from `HUMAN INSPECTION DECISION`.
- **Acceptance Criteria:** All failure-mode tests pass (missing model, corrupt image, invalid tensor, timeout, zero-detection `COMPLETED`, `FAILED`); zero paths allow AI to transition work packages or write `human_decisions`.
- **Out of Scope:** Multi-class defect grading, GPU-only runtimes, paid hosted vision/LLM APIs, autonomous AI approval.

---

## 4. Detailed Phase 1 Implementation Proposal (Sequential Tasks)

> **Goal:** Complete the missing operational controls so all four InfraPulse roles can execute a full multi-contractor coordination & QA cycle purely through the UI (plus decide whether Project Creation belongs in UI or CLI).

### Task 1.1 — Field Engineer Assignment to Work Packages

- **Operational Value:** Currently, only `seed-demo` assigns `assigned_engineer_id`; supervisor-created UI work packages have `assigned_engineer_id = NULL`, which causes `WorkExecutionService` to reject all execution with `403` because `require_engineer_assignment=True`. Fixing this unlocks real end-to-end execution for newly created work packages.
- **What Exists vs. Missing:**
  - *Exists:* `WorkPackage.assigned_engineer_id` column + index ([work_package.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/work_package.py)), `WorkPackageRead.assigned_engineer_id` DTO, and `WorkExecutionService` / `EvidenceService` authorization checks.
  - *Missing:* Optional `assigned_engineer_id` in `WorkPackageCreateRequest`, `PATCH .../work-packages/{work_package_id}/assign-engineer` endpoint + service method, assignable contractor-engineer lookup in coordination UI, and form/table UI controls.
- **Database & Migration Impact:** **None** (`work_packages.assigned_engineer_id` and `ix_work_packages_assigned_engineer_id` already exist). Optionally enrich `WorkPackageRead` response DTO with `assigned_engineer_name: str | None` via existing ORM relationship (no schema change).
- **API Contracts:**
  1. `WorkPackageCreateRequest` (`POST /api/v1/projects/{project_id}/work-packages`): Add optional `assigned_engineer_id: uuid.UUID | None = None`.
  2. `PATCH /api/v1/projects/{project_id}/work-packages/{work_package_id}/assign-engineer`:
     - Request: `{ "assigned_engineer_id": "<uuid | null>" }` (`ConfigDict(extra="forbid")`).
     - Response (`200 OK`): Updated `WorkPackageRead` + audit event `WORK_PACKAGE_ENGINEER_ASSIGNED` (recording previous/new engineer IDs).
  3. Extend assignable engineers fetch (or reuse `GET /api/v1/projects/{project_id}/memberships?role=FIELD_ENGINEER&is_active=true` — **Wait:** `MEMBERSHIP_READ` is PA-only! Add scoped read endpoint `GET /api/v1/projects/{project_id}/work-packages/assignable-engineers` returning active `FIELD_ENGINEER` members matching the caller's contractor for `CONTRACTOR_SUPERVISOR`, or all active project `FIELD_ENGINEER`s grouped by `contractor_id` for `PROJECT_ADMINISTRATOR`!).
- **RBAC & Domain Invariants:**
  - `CONTRACTOR_SUPERVISOR`: may assign/reassign ONLY packages owned by `auth.contractor_id` AND ONLY target active `FIELD_ENGINEER` memberships belonging to that **same `contractor_id`** in `project_id`.
  - `PROJECT_ADMINISTRATOR`: may assign/reassign any project package to an active `FIELD_ENGINEER` belonging to that package's `contractor_id`.
  - `FIELD_ENGINEER` & `QUALITY_INSPECTOR`: strictly `403`.
  - Lock & State Rules: Acquire `LOCK_NAMESPACE_RESERVATION (2001)`; reject `ARCHIVED` projects (`409`) and terminal packages (`ACCEPTED`, `CANCELLED` → `409`); block unassigning (`null`) once status is `IN_PROGRESS`, `EVIDENCE_PENDING`, `UNDER_INSPECTION`, or `REWORK_REQUIRED` (`409`).
- **UI Workflow (`frontend/`):**
  - Add optional **Assigned Field Engineer** `<Select>` to [WorkRequestFormPanel.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/coordination/WorkRequestFormPanel.tsx) (filtered to active `FIELD_ENGINEER`s for the supervisor's contractor).
  - Show current assigned engineer name and inline **Assign / Change Engineer** action in [WorkPackagesAndReservationsPanel.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx) for authorized `CONTRACTOR_SUPERVISOR` / `PROJECT_ADMINISTRATOR`.
- **Tests:** Backend unit/API tests for valid assignment, unassignment before start, blocking cross-contractor engineer assignment (`422`/`409`), blocking non-engineer roles as assignee (`422`), `403` for FE/QI/other-contractor supervisor, terminal state `409`, and atomic `audit_events` write; frontend Vitest tests in `CoordinationPage.test.tsx`.

---

### Task 1.2 — Activity Evidence Checklist Coverage & Safe Checklist Administration

- **Operational Value:** Today only `ROAD_RESTORATION` has 3 seeded `evidence_requirements`; `ROAD_CUTTING` and `UNDERGROUND_CABLE_INSTALLATION` get stuck at `CHECKLIST_NOT_CONFIGURED` in `EVIDENCE_PENDING`. Furthermore, admins have no API/UI to configure project-specific photo checklists.
- **What Exists vs. Missing:**
  - *Exists:* `evidence_requirements` table ([evidence_requirement.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/evidence_requirement.py)), read/upload gating in [evidence_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/evidence_service.py), UI checklist rendering in [EvidenceChecklistPanel.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/coordination/EvidenceChecklistPanel.tsx).
  - *Missing:* Seeded baseline requirements for `ROAD_CUTTING` & `UNDERGROUND_CABLE_INSTALLATION`, project isolation on `evidence_requirements`, admin CRUD endpoints, and PA UI tab/panel.
- **Database & Migration Impact (CRITICAL ISOLATION DESIGN):**
  - **Architectural Catch:** Currently `evidence_requirements` hangs solely on `activity_type_id`, and standard activities (`ROAD_CUTTING`, etc.) are global (`project_id IS NULL`). Allowing a Project A admin to edit global rows would leak across Project B!
  - **Proposed Alembic Migration:**
    1. Seed standard global baseline `evidence_requirements` (`project_id IS NULL`) for `ROAD_CUTTING` (e.g., `TRENCH_LAYOUT`, `SHORING_SAFETY`, `EXCAVATION_DEPTH`) and `UNDERGROUND_CABLE_INSTALLATION` (e.g., `BEDDING_AND_CONDUIT`, `CABLE_LAY_ALIGNMENT`, `MARKER_TAPE_BACKFILL`) — exact codes/labels confirmed in decision §5.
    2. Add nullable `project_id` (`Uuid`, FK `projects.id`, `ON DELETE CASCADE`, indexed) to `evidence_requirements`, replacing `uq_evidence_requirement_code` with partial unique indexes: global (`project_id IS NULL`) and project-scoped (`project_id IS NOT NULL`).
    3. Resolution precedence in `EvidenceRepository`: if a project has any project-scoped rows for `activity_type_id`, use project-scoped active requirements; otherwise fall back to global baseline requirements (and provide a PA action to customize/clone into project scope cleanly without mutating global rows!).
    4. Lock historical `Evidence` records cleanly via existing `FK requirement_id RESTRICT` (requirements can be deactivated `is_active = false`, never hard-deleted once referenced).
- **API Contracts (`PROJECT_ADMINISTRATOR` `Permission.PROJECT_MANAGE` to mutate; `PROJECT_READ` to view):**
  - `GET /api/v1/projects/{project_id}/activities/{activity_type_id}/evidence-requirements`
  - `POST /api/v1/projects/{project_id}/activities/{activity_type_id}/evidence-requirements` (auto-clones global defaults into project scope on first project override if desired, or creates project-scoped requirement)
  - `PATCH /api/v1/projects/{project_id}/evidence-requirements/{requirement_id}` (reject modifying `project_id IS NULL` global rows with `403`/`409`)
  - `DELETE` or `is_active=false` deactivation (preserve historical FK integrity).
- **RBAC & Concurrency:** `PROJECT_ADMINISTRATOR` only for mutations; cross-project checks enforce `requirement.project_id == auth.project_id` (404/403 concealment); acquire `LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY (1004)` + audit `EVIDENCE_REQUIREMENT_CREATED` / `_UPDATED` / `_DEACTIVATED`; verify existing `UNDER_INSPECTION` submissions are evaluated against their captured submission snapshot/requirements safely without silently validating an empty list.
- **UI Workflow:** Admin-only **Activity Checklists & Rules** view accessible from `ProjectDetailPage` (or Coordination Admin tab) allowing PA to inspect default requirements per activity and customize/add/deactivate project-scoped checklist items.
- **Tests:** Alembic migration check + isolated DB test verifying Project A override never affects Project B, global baseline protection, active `is_complete` recalculation, and UI Vitest tests.

---

### Task 1.3 — Activity Compatibility Management UI (Using Existing Backend APIs)

- **Operational Value:** Backend already enforces symmetric compatibility rules (`COMPATIBLE`, `INCOMPATIBLE`, fail-closed `ACTIVITY_RULE_UNCONFIGURED`) with full audit trails via [activities.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/routers/activities.py), but without a UI page, Project Administrators cannot configure or resolve `ACTIVITY_RULE_UNCONFIGURED` errors in the browser.
- **Database & Backend API Impact:** **None** — reuses existing endpoints:
  - `GET /api/v1/projects/{project_id}/activities`
  - `GET /api/v1/projects/{project_id}/activity-compatibility`
  - `PUT /api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}`
  - `DELETE /api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}`
- **RBAC:** Read-only matrix visible to any project member (`PROJECT_READ`); editing/saving/deleting controls rendered and authorized exclusively for `PROJECT_ADMINISTRATOR` (`Permission.PROJECT_MANAGE`) on `ACTIVE` projects.
- **UI Workflow (`frontend/`):**
  - Add route `/projects/:projectId/activities` (or **Project Rules** link on `ProjectDetailPage` + `ConflictResultCard` shortcut link when `reason_code === 'ACTIVITY_RULE_UNCONFIGURED'`).
  - Render an accessible symmetric matrix/table showing all pairs (`(A, A)` and `(A, B)`), clearly distinguishing `COMPATIBLE`, `INCOMPATIBLE` (Hazard Crimson), and `UNCONFIGURED (Fails Closed)` with reason text and PA upsert/delete + confirmation modal.
- **Tests:** `activityApi.test.ts` (PUT/DELETE contracts) + new UI integration tests covering matrix display, symmetric pair editing, `ARCHIVED` lock, and non-admin read-only gating.

---

### Task 1.4 — UI Project Creation Decision & Conditional Implementation

- **Existing State ([cli.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/cli.py), [project_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/project_service.py), [ProjectsListPage.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/projects/ProjectsListPage.tsx)):**
  - Every InfraPulse role is **project-scoped** (`user_project_roles`); `users` has **no global admin / `can_create_projects` column**.
  - Projects are currently created via `python -m app.cli create-project --name ... --admin-email ...`, which creates the project and atomically grants `PROJECT_ADMINISTRATOR` to the designated user.
- **Architectural Recommendation on Including UI Project Creation in Phase 1:**
  - **Recommended Default: KEEP CLI-ONLY IN PHASE 1** (defer UI project creation unless explicitly required for an external multi-tenant SaaS signup flow).
    - *Why:* Allowing any logged-in user (such as a contractor `FIELD_ENGINEER` or `QUALITY_INSPECTOR`) to create projects via `POST /api/v1/projects` breaks InfraPulse's tenant governance model by letting non-admin field staff spawn projects and escalate themselves into `PROJECT_ADMINISTRATOR`. Conversely, introducing a new global `PLATFORM_ADMIN` / `can_create_projects` user attribute requires a user-governance model (and user creation UI) that goes beyond Phase 1 operational workflow completion.
  - **Conditional Path (If Owner Requires UI Project Creation in Phase 1):**
    - Add `can_create_projects: bool` (default `False`, granted only via CLI `create-user --allow-project-creation` / migration flag) to `users`, expose `POST /api/v1/projects` strictly gated to `current_user.can_create_projects == True`, atomically bootstrap the creator as `PROJECT_ADMINISTRATOR` in `user_project_roles`, and render a **Create Project** modal on [ProjectsListPage.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/projects/ProjectsListPage.tsx) only when `user.can_create_projects` is `true` (updating `UserPublic` DTO).

---

### Task 1.5 — Phase 1 End-to-End Integration & Sign-Off Verification

- Execute complete 4-role manual browser QA walkthrough starting from a **brand-new supervisor-created work package** (not seeded `WP2`), verifying:
  1. PA configures compatibility rule + verifies checklist for chosen activity (`ROAD_CUTTING` or `UNDERGROUND_CABLE_INSTALLATION` or `ROAD_RESTORATION`).
  2. CS creates work package, assigns `FIELD_ENGINEER`, clears/tests 3D conflict.
  3. FE executes `READY_TO_START -> IN_PROGRESS -> EVIDENCE_PENDING`, uploads checklist photos, submits `UNDER_INSPECTION`.
  4. QI records `REWORK_REQUIRED`, FE reopens Cycle #2 & uploads fresh evidence, QI records `ACCEPTED`.
  5. Audit trail records every action accurately (`IST` display, `UTC` persistence), zero console errors.
- Pass all quality gates (`pytest`, `ruff`, `mypy`, `alembic check`, `typecheck`, `lint`, `vitest`, `npm run build`, `docker compose up -d --build`).

---

## 5. Risks & Unresolved Product Decisions Before Phase 1 Coding

Coding **will not begin** until you confirm these 4 explicit product decisions:

| # | Decision Needed | Options | Recommended Default |
|---|---|---|---|
| **D1** | **UI Project Creation (Task 1.4)** | **Option A:** Keep `create-project` CLI-only in Phase 1.<br>**Option B:** Add `users.can_create_projects` flag + `POST /api/v1/projects` + UI modal. | **Option A** (unless external multi-org self-service is mandatory now). |
| **D2** | **Default Checklists for Non-Restoration Activities (Task 1.2)** | Confirm exact initial photo codes/labels for `ROAD_CUTTING` and `UNDERGROUND_CABLE_INSTALLATION`. | Seed 3 mandatory items each (`TRENCH_MARKOUT`, `ACTIVE_EXCAVATION_SAFETY`, `TRENCH_COMPLETION` for cutting; `TRENCH_BEDDING`, `CONDUIT_PLACEMENT`, `WARNING_TAPE_LAYER` for cabling). |
| **D3** | **Evidence Checklist Scope (Task 1.2)** | **Option A:** Add nullable `project_id` on `evidence_requirements` so each project customizes checklists safely without mutating other projects.<br>**Option B:** Keep checklists global/migration-only (read-only in UI). | **Option A** (enables safe per-project admin UI without cross-project leaks). |
| **D4** | **Engineer Reassignment Mid-Execution (Task 1.1)** | Can a Supervisor/PA **reassign** from Engineer A to Engineer B while status is `IN_PROGRESS` or `EVIDENCE_PENDING`, or only before `IN_PROGRESS`? | Allow reassigning to another active `FIELD_ENGINEER` of the **same contractor** up to `REWORK_REQUIRED` (audited), while forbidding `null` unassignment once `IN_PROGRESS`. |

### Phase 1 Technical Risks to Guard Against
- **Cross-Project Leakage on Global Reference Tables:** Must never allow a single-project `PROJECT_ADMINISTRATOR` to mutate global (`project_id IS NULL`) `activity_types` or `evidence_requirements`.
- **Advisory Lock Deadlocks:** All new Phase 1 writers (`assign-engineer`, `evidence_requirements`) must obey canonical lock order (`1004` → `2001` → `2002`) so parallel operations never deadlock PostgreSQL.
- **In-Flight Submission Consistency:** Modifying project `evidence_requirements` while a work package is already `UNDER_INSPECTION` must evaluate the inspection against the checklist/items captured at submission time, not retroactively fail an already-locked submission.
