# P0 — InfraPulse: Infrastructure Domain Model Audit & Architecture Finalization

**Document Status:** Architecture Audit & Proposal (Read-Only Assessment — Zero Code/Schema Changes Applied)  
**Audit Date:** 2026-12-26  
**Repository Baseline Inspected:** Active workspace (`backend/`, `frontend/`, `docs/`)  
**Latest Verified Alembic Revision (file inspection):** `a9d4e2f7c105` (`a9d4e2f7c105_harden_phase2_outbox_and_recon.py`, `down_revision = f1b7c3e9a204`)  
**ORM Table Count (verified in `backend/app/models/__init__.py`):** `34` tables (`25` core/platform/zone/evidence/AI + `3` Payment Phase 1 + `6` Payment Phase 2)  
**Out of Scope:** Payment architecture changes, coexisting-work-zone implementation, AI activation/live inference, source code edits, database migrations, and runtime database mutations.

> [!NOTE]
> **Evidence Discipline:** Every table, model, constraint, API route, migration revision, service, and UI component cited in this report was verified directly against live repository files. Items not yet present in the codebase are explicitly labelled as **Proposed**, **Deferred**, or **Not Verifiable**. No live database queries, migrations, or runtime tests were executed during this read-only audit.

---

## 1. Executive Summary

InfraPulse has a **well-structured, integrity-hardened modular monolith** built on FastAPI, SQLAlchemy 2, GeoAlchemy2, PostgreSQL/PostGIS, SeaweedFS S3, and React 19 + Leaflet + TanStack Query. Contrary to stale references in older planning documents (`17`/`18` tables or road-only workflows), the **live codebase already implements**:

1. **Dual-Mode Geospatial Zone Management (`DYNAMIC` + `STATIC`)** in migration `c52b2853da27`, backed by `work_zones`, trigger-locked immutable `static_zones`, and `ZoneResolverService` using composite `(zone_mode, zone_id)` resolution.
2. **Domain-Neutral Coordination & QA Core:** `projects`, `contractors` + `project_contractors`, `activity_types` (global + project-scoped), `activity_compatibility`, `work_packages`, `reservations`, `task_dependencies`, `evidence_requirements` (global + project overrides), `evidence_submissions` (versioned snapshots), `evidence`, `evidence_locations`, `evidence_geofence_checks`, `ai_findings` (advisory only), `human_decisions` (`QUALITY_INSPECTOR` only), and immutable `audit_events`.
3. **Road-Centricity Exists Mainly in Seed Data, Not Schema:** Only the initial reference seed in `d0cbec7f6c49` defines road-specific codes (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`, and three `ROAD_RESTORATION` evidence requirements). The schema itself accepts arbitrary project-scoped activities and evidence requirements.

**Core Architectural Finding:** InfraPulse **does not need a rewrite** and **does not need a third `work_areas` table**. However, to cleanly represent multiple infrastructure domains (roads, railways, water/drainage networks, cables, bridges, buildings, industrial sites) without overloading `projects`, `work_zones`, or `static_zones`, this audit recommends **Option B — Phased, Additive Reusable Infrastructure Domain Model**:

- **Keep** `Project` as the top-level operational, RBAC, locking, and archival root.
- **Keep** `work_zones` (`DYNAMIC`), `static_zones` (`STATIC`), and `ZoneResolverService` unchanged as the canonical polygon reservation and geofence layer. **Do not create a duplicate `work_areas` table.**
- **Keep** `WorkPackage` (`work_packages`) unchanged as the operational execution unit (lifecycles, reservations, dependencies, evidence, AI screening, human inspection, rework, audit, and external payment milestone bindings).
- **Add (when approved, in additive future phases):**
  - `facilities` (optional, lightweight first-class infrastructure facility/system under `Project`).
  - `facility_parts` (optional, shallow self-referencing hierarchy for segments/blocks/floors/piers/nodes — deferred to a later increment, **not** mandatory).
  - `alignments` (optional, linear infrastructure centerlines in `EPSG:4326` for roads/rail/pipelines/cables — never mandatory for non-linear assets).
  - **Embedded `LinearReference` / Chainage attributes** (value fields on location links — **not** a marker-row table).
  - `assets` (optional persistent infrastructure asset registry independent of active Work Packages, linked via `work_package_assets`).
  - Additive linking table (`work_package_locations` / `work_package_assets`) so one Work Package can reference multiple facilities, parts, alignments, or assets **without breaking** existing single-zone FK constraints (`work_zone_id` XOR `static_zone_id`).
- **Defer** `ContractPackage` (procurement/tender bundling) until a contractual workflow is required, and **never** use the bare term "Package" to mean both contractual bundles and operational Work Packages.

---

## 2. Existing Repository Architecture Inventory

### 2.1 Legend — Implementation Status

- **Implemented & Verified:** Code, ORM model, migration, service, and/or API route directly inspected in repository.
- **Partially Implemented:** Foundation exists, with verified gaps relative to multi-infrastructure scope.
- **Present (Out of Scope):** Implemented in repo but intentionally excluded from redesign in this audit.
- **Documented, Not Matched:** Older documentation disagrees with live repository code.
- **Proposed / Absent:** Not present in code; verified absent via codebase search.
- **Not Verifiable (Read-Only):** Requires live DB/runtime access not performed during this audit.

### 2.2 Core Concept & Entity Inventory

| Existing / Candidate Concept | Actual Code Entity / Table | Repository Location(s) | Current Responsibility | Existing Relationships & Key Constraints | Status |
|---|---|---|---|---|---|
| **Project** | `Project` / `projects` | `backend/app/models/project.py`, `backend/app/services/project_service.py`, `backend/app/api/v1/routers/projects.py` | Top-level operational boundary (`ACTIVE`/`ARCHIVED`), `zone_mode` (`DYNAMIC`/`STATIC`), RBAC scope, advisory-lock scope | Has many `user_project_roles`, `project_contractors`, `work_zones`, `static_zones`, `work_packages`; unique `lower(name)`; referenced by `audit_events`, `activity_types`, `activity_compatibility`, `evidence_requirements`, `payment_*` | Implemented & Verified |
| **Dynamic Zone** | `WorkZone` / `work_zones` | `backend/app/models/work_zone.py`, `backend/app/repositories/work_zone_repository.py`, `backend/app/services/work_zone_service.py`, `backend/app/api/v1/routers/work_zones.py` | Editable-in-`DRAFT` polygonal work boundary (`DRAFT`/`ACTIVE`/`SUSPENDED`/`ARCHIVED`) | Belongs to `projects`; `geometry(MultiPolygon, 4326)` with `ST_IsValid`, `ST_SRID=4326`, non-empty, `ix_work_zones_geometry_gist`; referenced by `work_packages`, `reservations`, `evidence_geofence_checks` | Implemented & Verified |
| **Static Zone** | `StaticZone` / `static_zones` | `backend/app/models/static_zone.py`, `backend/app/repositories/static_zone_repository.py`, `backend/app/services/static_zone_service.py`, `backend/app/api/v1/routers/static_zones.py`, migration `c52b2853da27` | Predefined, boundary-immutable sector polygon (`zone_code`, `pincode`, `locality_name`, `boundary_source`, `is_demo_placeholder`, `is_active`, `geometry_sha256`) | Belongs to `projects`; unique `(project_id, lower(zone_code))`; `geometry(MultiPolygon, 4326)` + GiST; `BEFORE UPDATE` trigger `trg_static_zones_immutable_boundary` (`ENABLE ALWAYS`); DE-9IM interior-overlap rejected (`409 STATIC_ZONE_OVERLAP`) | Implemented & Verified |
| **Dual-Mode Zone Resolver** | `ZoneResolverService` (`ResolvedZone`) | `backend/app/services/zone_resolver_service.py` | Unifies `(zone_mode, zone_id)` lookups across `work_zones` and `static_zones`; detects UUID collisions (`409 AMBIGUOUS_ZONE_REFERENCE`) | Used by `WorkZoneService`, `WorkRequestService`, `GeofenceService`, `ProjectService` | Implemented & Verified |
| **Work Package** | `WorkPackage` / `work_packages` | `backend/app/models/work_package.py`, `backend/app/services/work_request_service.py`, `backend/app/services/work_execution_service.py`, `backend/app/api/v1/routers/work_packages.py` | Operational execution unit with 11-state lifecycle (`DRAFT` → `REQUESTED` → `RESERVED`/`BLOCKED`/`READY_TO_START` → `IN_PROGRESS` → `EVIDENCE_PENDING` → `UNDER_INSPECTION` → `REWORK_REQUIRED`/`ACCEPTED`/`CANCELLED`) | Belongs to `projects`, `contractors`, `activity_types`, optional `users` (`assigned_engineer_id`), exclusive `work_zone_id` XOR `static_zone_id` (`assigned_zone_mode`); has many `reservations`, `task_dependencies`, `evidence_submissions`, `evidence`, `human_decisions` | Implemented & Verified |
| **Reservation** | `Reservation` / `reservations` | `backend/app/models/reservation.py`, `backend/app/repositories/reservation_repository.py`, `backend/app/services/work_request_service.py` | Spatial-temporal allocation (`CONFIRMED`/`CANCELLED`) with immutable `reserved_geometry` snapshot | Belongs to `projects`, `work_packages`, `activity_types`, exclusive `work_zone_id` XOR `static_zone_id`; `reserved_geometry(MultiPolygon, 4326)` + GiST `ix_reservations_geometry_gist`; `start_at < end_at` | Implemented & Verified |
| **Task Dependency** | `TaskDependency` / `task_dependencies` | `backend/app/models/task_dependency.py`, `backend/app/services/dependency_service.py`, `backend/app/api/v1/routers/dependencies.py` | Directed DAG prerequisite (`predecessor` → `successor`, `is_mandatory`); blocks `READY_TO_START` until mandatory predecessors are `ACCEPTED` | Self-edge CHECK constraint; unique `(predecessor_work_package_id, successor_work_package_id)`; service enforces DAG acyclicity | Implemented & Verified |
| **Contractor / Vendor** | `Contractor` / `contractors` & `ProjectContractor` / `project_contractors` | `backend/app/models/contractor.py`, `backend/app/models/project_contractor.py`, `backend/app/services/contractor_service.py`, `backend/app/api/v1/routers/contractors.py` | Global contractor registry + explicit project participation link (`is_active`, deactivation metadata) | `contractors` unique `lower(name)`; `project_contractors` unique `(project_id, contractor_id)`; scopes `user_project_roles` and `work_packages` | Implemented & Verified |
| **Work Activity** | `ActivityType` / `activity_types` | `backend/app/models/activity_type.py`, `backend/app/api/v1/routers/activities.py`, migration `d0cbec7f6c49` | Global default (`project_id IS NULL`) or project-scoped activity catalog | Unique partial indexes for global and project codes; referenced by `work_packages`, `reservations`, `activity_compatibility`, `evidence_requirements` | Implemented & Verified |
| **Activity Compatibility** | `ActivityCompatibility` / `activity_compatibility` | `backend/app/models/activity_compatibility.py`, `backend/app/services/activity_compatibility_service.py`, `backend/app/api/v1/routers/activities.py` | Project-scoped symmetric pair rule (`COMPATIBLE` / `INCOMPATIBLE`); missing rule fails closed as `ACTIVITY_RULE_UNCONFIGURED` | Canonical `activity_a_id <= activity_b_id`; unique `(project_id, activity_a_id, activity_b_id)` | Implemented & Verified |
| **Evidence Checklist** | `EvidenceRequirement` / `evidence_requirements` | `backend/app/models/evidence_requirement.py`, `backend/app/services/checklist_admin_service.py`, `backend/app/api/v1/routers/evidence.py` | Global baseline or project-specific override/addition photo requirements per `ActivityType` | Unique partial indexes for global and project `(activity_type_id, code)` | Implemented & Verified |
| **Evidence Submission** | `EvidenceSubmission` / `evidence_submissions` | `backend/app/models/evidence_submission.py`, `backend/app/services/evidence_service.py` | Versioned submission batch (`DRAFT`/`SUBMITTED`/`SUPERSEDED`) with rework lineage (`supersedes_submission_id`) and frozen `checklist_snapshot_json` | Single active `DRAFT` per `work_package_id`; unique `(work_package_id, submission_number)`; 1:1 optional `human_decisions` | Implemented & Verified |
| **Evidence** | `Evidence` / `evidence` | `backend/app/models/evidence.py`, `backend/app/storage/seaweedfs_s3.py`, `backend/app/storage/image_processor.py` | Photo metadata + SHA-256 + private SeaweedFS object key (no BLOBs in PostgreSQL) | Belongs to `evidence_submissions`, `work_packages`, `evidence_requirements`, `users`; 1:1 `evidence_locations`; 1:N `evidence_geofence_checks`, `ai_findings` | Implemented & Verified |
| **Evidence Location** | `EvidenceLocation` / `evidence_locations` | `backend/app/models/evidence_location.py`, `backend/app/services/evidence_location_validator.py` | 1:1 self-reported device GPS fix (`POINT`, SRID 4326) with provenance (`CAPTURE_TIME_DEVICE_FIX`, `SUBMISSION_TIME_DEVICE_FIX`, `NONE`) and clock-skew validation | Unique `evidence_id`; `ix_evidence_locations_point_gist`; strict consistency CHECK constraints | Implemented & Verified |
| **Evidence Geofence Check** | `EvidenceGeofenceCheck` / `evidence_geofence_checks` | `backend/app/models/evidence_geofence_check.py`, `backend/app/repositories/geofence_repository.py`, `backend/app/services/geofence_service.py` | Append-only advisory PostGIS check comparing `evidence_locations` point to assigned `work_zone` / `static_zone` boundary (`WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY`, etc.) | Unique `(evidence_id, evaluation_sequence)`; exclusive `work_zone_id` XOR `static_zone_id` (both null allowed for unavailable/skipped statuses); stores `zone_geometry_sha256` for staleness detection | Implemented & Verified |
| **AI Screening Finding** | `AIFinding` / `ai_findings` | `backend/app/models/ai_finding.py`, `backend/app/ai/` (providers, routing, contracts, service), `backend/app/api/v1/routers/ai_inspection.py` | Strictly advisory AI screening output (`PENDING`/`COMPLETED`/`FAILED`), provider-independent (`provider_id`, `model_name`, `criterion_findings_json`, `routing_metadata_json`) | Belongs to `evidence`; strictly separated from `human_decisions`; legacy `backend/app/vision/` contains only `__init__.py` | Implemented & Verified (Not Activated in Audit) |
| **Human Inspection Decision** | `HumanDecision` / `human_decisions` | `backend/app/models/human_decision.py`, `backend/app/services/human_inspection_service.py`, `backend/app/api/v1/routers/inspection.py` | Authoritative `QUALITY_INSPECTOR`-only QA decision (`ACCEPTED`/`REWORK_REQUIRED`), rework reasons, comments | Belongs to `work_packages`, optional unique `submission_id`, `users` (`inspector_id`) | Implemented & Verified |
| **Audit Trail** | `AuditEvent` / `audit_events` | `backend/app/models/audit_event.py`, `backend/app/repositories/audit_repository.py`, `backend/app/api/v1/routers/audit.py` | Append-only insert-only audit log with UTC `occurred_at`, actor, role, `entity_type`, `entity_id`, `request_id`, sanitized `details_json` | ORM listeners + DB immutability/truncate triggers (migrations `76d50998f444`, `d062b40339ab`, `04cdab598373`) | Implemented & Verified |
| **Auth / RBAC / Platform Admin** | `User`, `Role`, `UserProjectRole`, `PlatformRole`, `UserPlatformRole`, `ProjectInvitation`, `AuthRefreshSession` | `backend/app/models/{user,role,user_project_role,platform_role,user_platform_role,project_invitation,auth_refresh_session}.py`, `backend/app/core/permissions.py` | 5 project roles (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, `FINANCE_APPROVER`) + 1 platform role (`PLATFORM_ADMINISTRATOR`) | Single active project membership per `(user_id, project_id)`; contractor-scoped roles require `contractor_id` | Implemented & Verified |
| **Payment Subsystem** | 9 tables (`payment_milestones`, `payment_milestone_work_packages`, `payment_authorization_events`, `contractor_provider_onboardings`, `payment_instructions`, `payment_execution_events`, `payment_execution_outbox`, `payment_reconciliation_records`, `payment_webhook_receipts`) | `backend/app/models/payment_*.py`, `backend/app/models/contractor_provider_onboarding.py` | Non-custodial milestone authorization & sandbox execution | **All FKs use `ON DELETE RESTRICT`** pointing to `projects.id`, `contractors.id`, `work_packages.id`, `evidence_submissions.id`, `human_decisions.id`, `users.id` | Present (Out of Scope) |
| **Asset** | *(None)* | Verified absent via repo-wide search | — | — | Proposed / Absent |
| **Facility** | *(None)* | Verified absent via repo-wide search | — | — | Proposed / Absent |
| **FacilityPart** | *(None)* | Verified absent via repo-wide search | — | — | Proposed / Absent |
| **WorkArea** | *(None)* | Verified absent (conceptually overlaps `WorkZone` + `StaticZone`) | — | — | Proposed / Absent |
| **Alignment** | *(None)* | Verified absent via repo-wide search | — | — | Proposed / Absent |
| **LinearReference / Chainage** | *(None)* | Verified absent via repo-wide search | — | — | Proposed / Absent |
| **ContractPackage / CivilPackage** | *(None)* | Verified absent via repo-wide search | — | — | Proposed / Absent |

### 2.3 Verified API Surface (Routers under `/api/v1`)

All routers inspected directly in `backend/app/api/v1/routers/`:

- `health.py`: `GET /health`
- `auth.py`: `/auth/*` (login, refresh, me, profile, logout, password change)
- `invitations.py`: `/invitations/*`
- `platform_admin.py`: `/platform-admin/*` (global project provisioning, platform admin management, platform audit)
- `projects.py`: `GET /projects`, `GET/PATCH /projects/{project_id}`, `POST /projects/{project_id}/archive`, `GET /projects/{project_id}/zone-mode/validate`, `PATCH /projects/{project_id}/zone-mode`
- `contractors.py`: `/projects/{project_id}/contractors/*` (list, available, attach, create-and-associate, status patch, soft-deactivate, exclusive profile patch)
- `memberships.py`: `/projects/{project_id}/members/*`
- `work_zones.py`: `GET/POST /projects/{project_id}/work-zones`, `GET/PATCH /.../work-zones/{zone_id}`, `PATCH /.../work-zones/{zone_id}/status`, `POST /.../work-zones/{zone_id}/spatial-analysis`, `POST /.../work-zones/{zone_id}/proximity-analysis`
- `static_zones.py`: `GET/POST /projects/{project_id}/static-zones`, `PATCH /projects/{project_id}/static-zones/{static_zone_id}/activation`
- `activities.py`: `GET /projects/{project_id}/activities`, `GET /.../activity-compatibility`, `GET /.../activity-compatibility/{a}/{b}/impact`, `PUT/DELETE /.../activity-compatibility/{a}/{b}`
- `work_packages.py`: `POST /.../reservations/check`, `POST /.../reservations/{id}/cancel`, `GET /.../reservations`, `POST/GET /.../work-packages`, `GET /.../work-packages/assignable-engineers`, `GET /.../work-packages/{id}`, `POST /.../work-packages/{id}/reservation`, `PATCH /.../work-packages/{id}/assign`, `POST /.../work-packages/{id}/start`, `POST /.../work-packages/{id}/submit-for-evidence`
- `dependencies.py`: `GET /.../work-packages/{id}/readiness`, `GET /.../work-packages/{id}/impact-graph`, `GET /.../work-packages/{id}/dependencies`, `POST /.../{successor_id}/dependencies`, `DELETE /.../{successor_id}/dependencies/{predecessor_id}`
- `evidence.py`: checklist, upload (`location_metadata` multipart JSON), content download, `GET /.../evidence/{id}/geofence`, `POST /.../evidence/{id}/geofence/re-evaluate`, submit-for-inspection, evidence history, inspection timeline, reopen-for-rework, project checklist admin (`activities/{id}/evidence-requirements`, `evidence-requirements/{id}`)
- `inspection.py`: `GET /.../work-packages/{id}/inspection-decisions`, `POST /.../work-packages/{id}/inspection-decision`
- `ai_inspection.py`: AI screening trigger & history endpoints
- `audit.py`: `GET /projects/{project_id}/audit-events`
- `payment_milestones.py`, `payment_sandbox.py`: Out of scope for this audit.

### 2.4 Alembic Migration Chain Summary (23 Revisions Inspected)

```text
d0cbec7f6c49  initial_schema_and_reference_data (enables PostGIS; seeds ROAD_CUTTING, UNDERGROUND_CABLE_INSTALLATION, ROAD_RESTORATION)
  → 8e26a8724235  add_user_token_version_and_lower_email
  → ab699431e63d  add_user_project_role_lifecycle_columns
  → d1513d272205  add_project_contractors_and_single_active_membership
  → 1f1051d46786  add_human_decision_submission_and_...
  → 25bf27307a0e  add_submission_lineage_and_single_draft
  → 76d50998f444  add_audit_events_immutability_trigger
  → d062b40339ab  add_audit_events_truncate_trigger
  → 04cdab598373  harden_audit_immutability_and_enable_...
  → f9273ecd87a9  add_project_checklist_admin_and_...
  → 8aeb8bf02078  add_platform_roles_and_project_...
  → acb0602c15f1  add_evidence_locations_table
  → 1d3d5454f0cd  add_evidence_geofence_checks_table
  → af4297707628  evolve_ai_findings_provider_independent
  → d707e4385b03  make_ai_findings_model_version_nullable
  → c52b2853da27  add_dual_mode_zone_management (static_zones, projects.zone_mode, exclusive zone FKs)
  → 51a6456075ac  add_auth_refresh_sessions
  → 4434a4cb32d8  grant_runtime_auth_refresh_sessions
  → 2d9ef637df79  add_ai_finding_routing_metadata_json
  → 8f3c1e7a2b94  add_finance_approver_role
  → c4a9d2e6f183  add_payment_phase_1_tables
  → f1b7c3e9a204  add_payment_phase_2_sandbox_tables
  → a9d4e2f7c105  harden_phase2_outbox_and_recon  [HEAD in repo]
```

*(Note: Runtime DB `alembic_version` was not queried to avoid DB access; head was verified directly from migration file `down_revision` pointers.)*

### 2.5 Frontend Architecture Inventory

Verified in `frontend/src/`:

- **Routing (`frontend/src/app/App.tsx`):** `/`, `/work-zone-map`, `/platform-admin`, `/profile`, `/projects`, `/projects/:projectId`, `/projects/:projectId/contractors`, `/projects/:projectId/members`, `/projects/:projectId/work-zones`, `/projects/:projectId/spatial-analysis`, `/projects/:projectId/coordination`, `/projects/:projectId/work-packages/:workPackageId`, `/projects/:projectId/activities`, `/projects/:projectId/checklists`, `/projects/:projectId/payments`, `/projects/:projectId/payments/:milestoneId`, `/projects/:projectId/audit`.
- **Zone Mode & Static Zone UI:** `frontend/src/components/zones/ProjectZoneModeControl.tsx` (switches `DYNAMIC` ↔ `STATIC` with preflight validation & cross-mode confirmation dialog) and `StaticZoneFormPanel.tsx` (registers locked polygon/multipolygon boundaries via map draw or GeoJSON textarea).
- **Maps (`frontend/src/components/maps/`):**
  - `WorkZoneMap.tsx`: Leaflet + React-Leaflet + `@geoman-io/leaflet-geoman-free`; invokes `map.pm.enableDraw('Polygon', ...)` **only** (no `LineString` or `Marker` draw modes). Handles `pmIgnore: true` on non-edited layers, analysis overlays (`comparison`, `nearby`, `sharedPolygons`, `sharedBoundaries`, `touchPoints`, `bufferGeometry`, `shortestLines`).
  - `EvidenceLocationMap.tsx`: Displays self-reported photo GPS point against zone polygon.
  - `config/mapConfig.ts`: CARTO raster tiles (`maxNativeZoom: 18`) or custom provider URL; Chennai default center (`13.0827, 80.2707`, zoom `12`).
- **Coordination Hub (`CoordinationPage.tsx`, `WorkRequestFormPanel.tsx`):** Full-width hub with collapsible/expandable map, work register (`Work Packages` / `Reservations`), and `+ Request Work` dialog (strictly for `CONTRACTOR_SUPERVISOR`). Form selects a single active-mode zone (`zone_id` / `work_zone_id`), activity type, optional assigned engineer, and UTC-converted schedule window.
- **Work Package Workspace (`WorkPackageWorkspacePage.tsx`):** URL-persisted `?tab=overview|planning|evidence|inspection|history` tabs with role-aware defaults and lazy, role-gated TanStack Query calls. Verified tabs and lifecycle phases cleanly match backend 11-state execution model.
- **TanStack Query Cache Keys:** Mix of helper builders in `frontend/src/services/queryKeys.ts` (currently audit + payment keys only) and inline array keys across components (`['project', projectId]`, `['work-zones', projectId, ...]`, `['static-zones', projectId]`, `['work-packages', projectId, ...]`, `['reservations', projectId, ...]`, `['work-package', projectId, workPackageId]`, `['work-package-readiness', projectId, workPackageId]`).
- **Frontend Domain Types:** `frontend/src/types/workZone.ts` already defines `GeoJsonGeometry` union including `Point`, `MultiPoint`, `LineString`, `MultiLineString`, `GeometryCollection` for analysis overlays, while persisted zone create/edit types (`GeoJsonZoneGeometry`) remain `Polygon | MultiPolygon` only.

### 2.6 Verified Documentation Drift

| Document | Stale Claim | Live Repository Reality |
|---|---|---|
| `AGENTS.md` §1 | "18-table schema", "4 roles", "ONNX YOLOX-S" | `34` ORM tables; `5` project roles + `1` platform role; `backend/app/ai/` implements provider-independent AI screening (Cloudflare Clef / Gemini) while `backend/app/vision/` is only `__init__.py` |
| `docs/ARCHITECTURE.md` §4.1 | Lists `18` core tables and `4` roles; omits `static_zones` FK notes in some old text, `evidence_locations`, `evidence_geofence_checks`, `project_contractors`, `platform_roles`, `project_invitations`, `auth_refresh_sessions`, and `payment_*` | Live models in `backend/app/models/` contain all `34` tables |
| `docs/audit/P0-V5-BASELINE-CLOSURE-REPORT.md` | States `25` tables and head `2d9ef637df79` (accurate at that snapshot) | Superseded by later migrations adding `FINANCE_APPROVER` and 9 Payment Phase 1/2 tables (`34` tables, head `a9d4e2f7c105`) |
| `docs/ux/P0-STRUCTURAL-UX-REPAIR-IMPLEMENTATION-REPORT.md` | Mentions tab `?tab=prerequisites` | `WorkPackageWorkspacePage.tsx` now uses `planning` and aliases `prerequisites` → `planning` |

---

## 3. Current Domain Model and Relationships (Verified)

Today, **every operational concept hangs directly off `projects`**:

```text
Project (root boundary, zone_mode: DYNAMIC | STATIC)
 ├── UserProjectRole ──── Role (5 roles) / User / optional Contractor
 ├── ProjectContractor ── Contractor (global vendor org)
 ├── WorkZone (DYNAMIC, MultiPolygon 4326, mutable in DRAFT)
 ├── StaticZone (STATIC, MultiPolygon 4326, trigger-locked immutable)
 ├── ActivityType (global OR project-scoped)
 │    ├── ActivityCompatibility (symmetric pair rule, project-scoped)
 │    └── EvidenceRequirement (global baseline OR project override)
 ├── WorkPackage (execution unit, 11-state machine)
 │    ├── contractor_id → Contractor
 │    ├── activity_type_id → ActivityType
 │    ├── assigned_engineer_id → User (optional)
 │    ├── assigned_zone_mode + (work_zone_id XOR static_zone_id)  ← SINGLE polygon zone only
 │    ├── Reservation (CONFIRMED/CANCELLED, MultiPolygon snapshot, UTC window)
 │    ├── TaskDependency (predecessor → successor DAG)
 │    ├── EvidenceSubmission (versioned batch, frozen checklist snapshot)
 │    │    └── Evidence (SeaweedFS metadata + SHA-256)
 │    │         ├── EvidenceLocation (1:1 optional GPS POINT 4326)
 │    │         ├── EvidenceGeofenceCheck (1:N append-only check vs assigned zone)
 │    │         └── AIFinding (1:N advisory screening)
 │    └── HumanDecision (1:N, QUALITY_INSPECTOR only)
 ├── AuditEvent (append-only, trigger-protected)
 └── PaymentMilestone* (out of scope, ON DELETE RESTRICT to projects/contractors/work_packages/submissions/decisions)
```

---

## 4. Problems and Architectural Gaps

1. **No Infrastructure Facility Concept Between `Project` and `Zone`/`WorkPackage`:** A single `Project` cannot distinguish multiple distinct facilities (e.g., an expressway, a flyover, a water trunk main, and a control building within one urban infrastructure programme).
2. **No Optional Facility Hierarchy (`FacilityPart`) or Persistent `Asset` Registry:** Work Packages cannot record *which* bridge pier, building floor/room, pipeline segment, valve, or electrical feeder they target, nor track repeated maintenance/rework/inspection history on the same physical asset over time.
3. **Polygon-Only Work Location Constraint:** `work_zones`, `static_zones`, and `reservations` strictly enforce `GeometryType = 'MULTIPOLYGON'` (2D, SRID `4326`). Linear corridors (pipelines, cables, highways) and point works (manholes, poles, valves, rooms) must currently be manually sketched as arbitrary polygons.
4. **Single-Zone-Per-WorkPackage Assumption:** `work_packages` enforces exactly one `work_zone_id` XOR `static_zone_id`. A single Work Package spanning multiple sectors/assets/parts cannot represent those additional references structurally.
5. **No Optional Linear Referencing / Chainage Model:** Engineers working on roads, railways, canals, pipelines, or cables cannot attach an optional alignment centerline or measured chainage interval (e.g., `CH 12+400` to `CH 13+150`).
6. **Road-Specific Seed Defaults & Copy:** While the schema is generic, initial reference data in `d0cbec7f6c49` (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`) and some frontend/doc phrasing (e.g., "Corridor Map") imply road construction unless projects define custom activities.
7. **Terminology Risk ("Package" / "Zone" / "WorkArea"):** Without explicit canonical glossary rules, future teams risk confusing `WorkPackage` (operational execution unit) with procurement `ContractPackage` / `CivilPackage`, or creating a duplicate `work_areas` table beside `work_zones` and `static_zones`.
8. **Minor Spatial Consistency Note:** `WorkZoneRepository.analyze_proximity` computes metric distance with `::geography`, but `ST_ShortestLine(t.geometry, w.geometry)` runs on planar EPSG:4326 degrees (`work_zone_repository.py:545`). `ST_Intersects`/`ST_Covers` also run in planar 4326 while `ST_Area`/`ST_DWithin`/`ST_Buffer` use `::geography`.

---

## 5. Evaluation of Proposed Domain Concepts

### A. `Project` — **Keep as Root Operational Boundary (Existing)**

- **Evaluation:** `Project` already anchors RBAC (`user_project_roles`), vendor onboarding (`project_contractors`), advisory locking (`pg_advisory_xact_lock` keyed by `project_id`), audit isolation (`audit_events.project_id`), archival read-only enforcement, zone mode (`zone_mode`), and external payment bindings (`ON DELETE RESTRICT`).
- **Recommendation:** **Keep `projects` as the top-level operational boundary.** Never replace it with `Facility`. One `Project` can encompass zero, one, or many `Facility` records.

### B. `Facility` — **Introduce as Optional Lightweight First-Class Entity (Recommended)**

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **New first-class `facilities` table (under `projects`)** | Cleanly separates administrative programme (`Project`) from physical infrastructure (`Facility`); supports multi-facility projects (e.g., Highway + Bridge + Drainage); enables optional `facility_type` metadata and future `facility_parts` / `alignments` | Adds one new table and optional FK/join linkage | **Recommended** |
| Extend `projects` with `facility_type` columns | Zero new tables | Fails whenever one project spans multiple facilities (e.g., metro station + viaduct + depot); mixes programme governance with physical asset type | Rejected |
| Extend `work_zones` / `static_zones` | Avoids new table | Conflates administrative/spatial allocation boundaries with physical infrastructure identity; breaks `static_zones` immutability semantics | Rejected |
| Logical tag/grouping without table | Trivial initially | Cannot hold geometry, lifecycle, unique codes, alignment ownership, or clean FK references | Rejected |

### C. `FacilityPart` — **Optional Shallow Self-Referencing Entity (Later Increment, Not Mandatory)**

- **Examples across domains:** Road (`Corridor` → `Segment` → `Carriageway`), Railway (`Track`, `Station Section`, `Platform`), Water (`Main Segment`, `Junction`, `Valve Chamber`), Drainage (`Drain Segment`, `Manhole`), Building (`Block` → `Floor` → `Room`), Bridge (`Span`, `Pier`, `Deck`).
- **Evaluation:** A deep BIM/IFC-style universal taxonomy would severely overengineer InfraPulse. However, a **single optional, shallow self-referencing table** (`facility_parts`: `id`, `project_id`, `facility_id`, nullable `parent_part_id`, `part_type` extensible code/string, `code`, `name`, optional `geometry`, optional linear bounds) captures *all* of those hierarchies cleanly **without** creating domain-specific tables per infrastructure type.
- **Recommendation:** Include in target Option B model as **strictly optional** and **deferred** to a follow-up increment after `facilities`. Enforce sensible depth/cycle validation in the service layer (similar to `DependencyService` acyclicity checks) if introduced.

### D. `WorkArea` — **Conceptual Umbrella Only; Do NOT Create a Duplicate Table**

- **Evaluation:** InfraPulse *already* persists operational work boundaries in two hardened PostGIS tables: `work_zones` (`DYNAMIC` mode) and `static_zones` (`STATIC` mode, trigger-locked, DE-9IM interior-overlap checked), unified by `ZoneResolverService`. Creating a third `work_areas` table would split spatial truth, duplicate GiST indexes, break `reserved_geometry` conflict checks, and duplicate `evidence_geofence_checks` references.
- **Recommendation:** **Do NOT replace or duplicate `work_zones` / `static_zones` with a `work_areas` table.**
  - Treat **Zone** (`WorkZone` or `StaticZone`, resolved via `(zone_mode, zone_id)`) as the concrete realization of the **WorkArea** concept for polygonal reservation/geofencing.
  - When **Point** or **LineString** source work locations are eventually required, store them in an **additive** `work_package_locations` (or `alignments` / `assets`) geometry column — keeping `work_zones`, `static_zones`, and `reservations.reserved_geometry` backward compatible as `MultiPolygon` (deriving a validated reservation buffer polygon only if reservation conflict checks require polygon envelopes, or adopting a separate ADR before widening `reservations`).

### E. `Alignment` — **Optional First-Class Entity for Linear Domains Only**

- **Evaluation:** Linear infrastructure (roads, highways, railways, metro corridors, water/sewage pipelines, underground cable routes) naturally follows a centerline (`LineString` or `MultiLineString`, SRID `4326`). Non-linear facilities (hospitals, buildings, schools, bridges' piers, solar yards, industrial plants) do **not**.
- **Recommendation:** Add `alignments` as an **optional first-class entity** scoped to `project_id` + `facility_id` (and optional `facility_part_id`), storing `code`, `name`, `centerline_geometry` (`LineString` / `MultiLineString`, SRID `4326`, GiST-indexed), `measure_unit` (`m` or `km`), `start_measure`, `end_measure`, `source_reference`, and `is_active`. Never require an `Alignment` for non-linear facilities or for existing polygon zones.

### F. `LinearReference` / Chainage — **Optional Embedded Value Fields (NOT a Marker Table)**

- **Evaluation:** Chainage is a **measured offset along a specific `Alignment`**, **not** a universal geographic coordinate or global ID. Key domain nuances:
  - Non-zero starting chainage (e.g., `CH 12+000` start on a highway widening package).
  - Configurable units (`m`, `km`, or station format).
  - Chainage intervals (`start_measure` → `end_measure`) and point stations (`start_measure == end_measure`).
  - Alignment-specific reference systems and discontinuous stationing / **station equations** (e.g., realignments creating ahead/back station jumps).
- **Recommendation:** **Do NOT create a `chainage_markers` table.** Represent `LinearReference` as **optional embedded value columns** (e.g., `alignment_id`, `start_measure NUMERIC`, `end_measure NUMERIC`, `measure_unit VARCHAR`, `direction_or_offset_note VARCHAR`, `station_equation_note TEXT`) on `facility_parts`, `assets`, or `work_package_locations`. Preserve original human-entered station strings alongside numeric normalized measures where station equations exist.

### G. `ContractPackage` — **Defer; Enforce Unambiguous Naming**

- **Evaluation:** In large civil/infrastructure programmes, a **Contract Package** (or **Tender Package**) groups procurement scope, vendor contract terms, and payment milestones — distinct from a physical `Facility` and distinct from an operational `WorkPackage` (which executes a specific activity in a zone/window with evidence and QA inspection).
- **Recommendation:** **Defer** implementing a `contract_packages` table until multi-contract/tender administration is explicitly prioritized. Keep the name **`WorkPackage` (`work_packages`)** strictly for the existing operational execution unit. Never use bare "Package" in specs or UI to refer to contractual bundles.

### H. Existing `WorkPackage` — **Preserve Intact; Link Additively (Many-to-Many Capable)**

- **Evaluation:** `WorkPackage` (`work_packages`) is tightly integrated with `reservations`, `task_dependencies`, `evidence_submissions`, `evidence`, `human_decisions`, `audit_events`, and external `payment_milestone_work_packages` (`ON DELETE RESTRICT`). Replacing or renaming it would be high-risk and unnecessary.
- **Cardinality decision:** A single Work Package *may* span multiple locations, facility parts, alignments, or assets (e.g., inspecting 6 consecutive valves on one pipeline or restoring 2 adjacent road segments).
- **Recommendation:**
  - **Preserve** `work_packages.assigned_zone_mode` + `work_zone_id` XOR `static_zone_id` untouched for backward compatibility with reservations, geofencing, and existing APIs.
  - **Add** optional `facility_id` (nullable FK for simple single-facility packages, OR omitted in favor of the join table) **plus** additive linking tables:
    - `work_package_locations` (1:N from `work_packages`) for optional secondary/structured references to `facility_id`, `facility_part_id`, `alignment_id` + embedded `LinearReference` fields, and optional source `Point`/`LineString`/`Polygon` geometry.
    - `work_package_assets` (M:N join between `work_packages` and `assets`).

---

## 6. Multi-Infrastructure Location Model Evaluation

One common core schema (`Project` → optional `Facility` → optional `FacilityPart` / `Alignment` / `Asset` + existing `WorkZone`/`StaticZone` + existing `WorkPackage`) serves every infrastructure type without separate vertical architectures:

| Infrastructure Domain | Optional Hierarchy Path | Existing Models Reused | Optional Proposed Concepts Used | Canonical Geometry Representation | How `WorkPackage` References Location | Linear Referencing Applicable? |
|---|---|---|---|---|---|---|
| **1. Linear** (Roads, Highways, Railways, Metro, Trunk Pipelines, Drainage Channels, Cable Routes) | `Project → Facility → Alignment → (Section/FacilityPart) → LinearReference` | `Project`, `WorkZone`/`StaticZone`, `Reservation`, `WorkPackage`, `ActivityType`, `Evidence*` | `Facility`, `Alignment`, embedded `LinearReference`, optional `FacilityPart` | `Alignment.centerline_geometry` (`LineString`/`MultiLineString`, 4326) + existing `MultiPolygon` zone corridor for reservation/geofence | Existing zone FK (operational polygon) + optional `work_package_locations` row (`alignment_id`, `start_measure`, `end_measure`, `measure_unit`) | **Yes (Optional)** — non-zero start, configurable unit, station equation notes |
| **2. Buildings & Facilities** (Hospital, School, Airport, Railway Station, Public Building) | `Project → Facility → Building/Block (FacilityPart) → Floor/Level (FacilityPart) → Room/Asset` | `Project`, `WorkZone`/`StaticZone` (site footprint), `Reservation`, `WorkPackage`, `ActivityType`, `Evidence*` | `Facility`, self-referencing `FacilityPart`, optional `Asset` | Footprint `MultiPolygon` (4326) in `work_zones`/`static_zones`; vertical levels (`Floor`, `Room`) expressed structurally in `FacilityPart` (optional `elevation_m`/level metadata, not forced 3D PostGIS) | Existing zone FK (building/block footprint) + optional `work_package_locations` (`facility_part_id`) and/or `work_package_assets` | **No** (use floor/level/room identifiers) |
| **3. Bridges & Structures** (Bridge, Flyover, Culvert, Structural Infra) | `Project → Facility → Structural Part (FacilityPart) → Component/Asset` | `Project`, `WorkZone`/`StaticZone`, `Reservation`, `WorkPackage`, `ActivityType`, `Evidence*` | `Facility`, `FacilityPart` (Pier, Span, Deck, Abutment), optional `Alignment` (for deck chainage), optional `Asset` | Span/deck footprint `MultiPolygon` (4326); pier/bearing points optional on `Asset` / `FacilityPart` | Existing zone FK + optional `work_package_locations` (`facility_part_id` + optional deck chainage) and/or `work_package_assets` | **Optional** (useful for deck/superstructure chainage; not for isolated piers/abutments) |
| **4. Utility Networks** (Water, Gas, Sewage, Electricity, Telecom) | `Project → Facility (Network) → Network Segment (FacilityPart / Alignment) → Pipe/Cable/Node/Equipment (Asset)` | `Project`, `WorkZone`/`StaticZone`, `Reservation`, `WorkPackage`, `ActivityType`, `Evidence*` | `Facility`, `FacilityPart`, `Alignment` (trunk/feeder runs), `Asset` (valve, manhole, junction, pole, transformer) | Pipes/cables: `LineString`/`MultiLineString`; manholes/valves/poles: `Point`; trench/work area: existing `MultiPolygon` zone | Existing zone FK + optional `work_package_assets` (1..N nodes/pipes) + optional `work_package_locations` | **Partial / Optional** (applicable along trunk segments; not for discrete nodes/equipment) |
| **5. Large Sites** (Industrial Parks, Campuses, Solar Plants, Yards, Public Sites) | `Project → Facility (Site) → Area/Zone (existing WorkZone/StaticZone) → Asset` | `Project`, `WorkZone`/`StaticZone` (sector/block polygons), `Reservation`, `WorkPackage`, `ActivityType`, `Evidence*` | `Facility`, optional `FacilityPart` (block/array/bay), optional `Asset` (inverter, panel string, pump) | `MultiPolygon` sectors in `work_zones`/`static_zones`; equipment `Point`/`Polygon` in `Asset` | Existing zone FK + optional `work_package_locations` / `work_package_assets` | **No** (except internal access roads/utility spines if desired) |

---

## 7. Recommended Conceptual Architecture & ER Diagram

### 7.1 Conceptual ER Diagram (Mermaid)

Entities are tagged `[EXISTING]` (verified in codebase) or `[PROPOSED]` (recommended additive addition, **not** implemented). Payment tables (`9` tables) and auth session/invitation tables are omitted for clarity; existing `ON DELETE RESTRICT` links to `projects`, `contractors`, `work_packages`, `evidence_submissions`, and `human_decisions` remain untouched.

```mermaid
erDiagram
    %% === EXISTING CORE BOUNDARY & RBAC ===
    PROJECT["projects [EXISTING]"] ||--o{ USER_PROJECT_ROLE["user_project_roles [EXISTING]"] : "scopes"
    PROJECT ||--o{ PROJECT_CONTRACTOR["project_contractors [EXISTING]"] : "onboards"
    CONTRACTOR["contractors [EXISTING]"] ||--o{ PROJECT_CONTRACTOR : "participates"
    PROJECT ||--o{ AUDIT_EVENT["audit_events [EXISTING, IMMUTABLE]"] : "logs"

    %% === EXISTING DUAL-MODE ZONES (CONCEPTUAL WorkArea) ===
    PROJECT ||--o{ WORK_ZONE["work_zones [EXISTING: DYNAMIC MultiPolygon 4326]"] : "defines"
    PROJECT ||--o{ STATIC_ZONE["static_zones [EXISTING: STATIC Locked MultiPolygon 4326]"] : "registers"

    %% === EXISTING ACTIVITIES & CHECKLISTS ===
    PROJECT ||--o{ ACTIVITY_TYPE["activity_types [EXISTING: global or project]"] : "extends"
    PROJECT ||--o{ ACTIVITY_COMPAT["activity_compatibility [EXISTING: symmetric]"] : "configures"
    ACTIVITY_TYPE ||--o{ EVIDENCE_REQ["evidence_requirements [EXISTING]"] : "requires"

    %% === PROPOSED OPTIONAL INFRASTRUCTURE LAYER (ADDITIVE) ===
    PROJECT ||--o{ FACILITY["facilities [PROPOSED: OPTIONAL]"] : "contains"
    FACILITY ||--o{ FACILITY_PART["facility_parts [PROPOSED: OPTIONAL, shallow tree]"] : "decomposes"
    FACILITY_PART o|--o{ FACILITY_PART : "parent_part"
    FACILITY ||--o{ ALIGNMENT["alignments [PROPOSED: OPTIONAL, linear only]"] : "has centerline"
    FACILITY_PART o|--o{ ALIGNMENT : "optional owner"
    FACILITY ||--o{ ASSET["assets [PROPOSED: OPTIONAL, persistent]"] : "houses"
    FACILITY_PART o|--o{ ASSET : "locates"
    ALIGNMENT o|--o{ ASSET : "linear ref (embedded)"

    %% === EXISTING OPERATIONAL EXECUTION UNIT (PRESERVED) ===
    PROJECT ||--o{ WORK_PACKAGE["work_packages [EXISTING]"] : "tracks"
    CONTRACTOR ||--o{ WORK_PACKAGE : "executes"
    ACTIVITY_TYPE ||--o{ WORK_PACKAGE : "classifies"
    WORK_ZONE o|--o{ WORK_PACKAGE : "DYNAMIC ref (XOR)"
    STATIC_ZONE o|--o{ WORK_PACKAGE : "STATIC ref (XOR)"

    %% === PROPOSED ADDITIVE MULTI-LOCATION / MULTI-ASSET LINKS ===
    WORK_PACKAGE ||--o{ WP_LOCATION["work_package_locations [PROPOSED: OPTIONAL + embedded LinearRef]"] : "references"
    FACILITY o|--o{ WP_LOCATION : "targets"
    FACILITY_PART o|--o{ WP_LOCATION : "targets"
    ALIGNMENT o|--o{ WP_LOCATION : "measured along"
    WORK_PACKAGE ||--o{ WP_ASSET["work_package_assets [PROPOSED: OPTIONAL M:N]"] : "works on"
    ASSET ||--o{ WP_ASSET : "serviced by"

    %% === EXISTING COORDINATION, EVIDENCE, AI & QA ===
    WORK_PACKAGE ||--o{ RESERVATION["reservations [EXISTING: MultiPolygon snapshot]"] : "allocates"
    WORK_ZONE o|--o{ RESERVATION : "DYNAMIC ref (XOR)"
    STATIC_ZONE o|--o{ RESERVATION : "STATIC ref (XOR)"
    WORK_PACKAGE ||--o{ TASK_DEP["task_dependencies [EXISTING: DAG]"] : "predecessor/successor"
    WORK_PACKAGE ||--o{ EVIDENCE_SUB["evidence_submissions [EXISTING: versioned]"] : "batches"
    EVIDENCE_SUB ||--o{ EVIDENCE["evidence [EXISTING: SeaweedFS ref]"] : "contains"
    EVIDENCE ||--o| EVIDENCE_LOC["evidence_locations [EXISTING: POINT 4326]"] : "telemetry"
    EVIDENCE ||--o{ EVIDENCE_GF["evidence_geofence_checks [EXISTING: append-only]"] : "checked vs zone"
    WORK_ZONE o|--o{ EVIDENCE_GF : "DYNAMIC ref"
    STATIC_ZONE o|--o{ EVIDENCE_GF : "STATIC ref"
    EVIDENCE ||--o{ AI_FINDING["ai_findings [EXISTING: advisory only]"] : "screened"
    WORK_PACKAGE ||--o{ HUMAN_DECISION["human_decisions [EXISTING: QI only]"] : "decided"
    EVIDENCE_SUB o|--o| HUMAN_DECISION : "disposes"
```

### 7.2 Entity Responsibility Table

| Entity | Existing / Proposed | Responsibility | Required / Optional | Parent Relationship |
|---|---|---|---|---|
| `projects` (`Project`) | **Existing** | Top-level operational, RBAC, locking, archival, and `zone_mode` boundary | Required (root) | None (root) |
| `work_zones` (`WorkZone`) | **Existing** | Editable-in-`DRAFT` `DYNAMIC` operational polygon zone (`MultiPolygon`, 4326) | Existing (used in `DYNAMIC` mode) | `projects.id` |
| `static_zones` (`StaticZone`) | **Existing** | Predefined, trigger-locked immutable `STATIC` operational sector polygon (`MultiPolygon`, 4326) | Existing (used in `STATIC` mode) | `projects.id` |
| `work_packages` (`WorkPackage`) | **Existing** | Operational execution unit (lifecycle, reservation, dependencies, evidence, AI, inspection, rework, audit) | Required for execution | `projects.id`, `contractors.id`, `activity_types.id`, `work_zone_id` XOR `static_zone_id` |
| `reservations` (`Reservation`) | **Existing** | Confirmed/cancelled 3D spatial-temporal allocation with `reserved_geometry` snapshot | Existing | `projects.id`, `work_packages.id`, `work_zone_id` XOR `static_zone_id` |
| `task_dependencies` (`TaskDependency`) | **Existing** | Directed DAG prerequisite blocking `READY_TO_START` until predecessor `ACCEPTED` | Existing | `work_packages.id` (×2) |
| `activity_types` (`ActivityType`) | **Existing** | Global or project-scoped work activity catalog | Existing | Optional `projects.id` |
| `activity_compatibility` (`ActivityCompatibility`) | **Existing** | Symmetric project-scoped activity compatibility rules (fail-closed) | Existing | `projects.id`, `activity_types.id` (×2) |
| `evidence_requirements` (`EvidenceRequirement`) | **Existing** | Global baseline or project override/addition evidence checklist item | Existing | Optional `projects.id`, `activity_types.id` |
| `evidence_submissions` (`EvidenceSubmission`) | **Existing** | Versioned submission batch with rework lineage & frozen checklist snapshot | Existing | `work_packages.id` |
| `evidence` (`Evidence`) | **Existing** | Photo metadata, SHA-256, SeaweedFS object key | Existing | `evidence_submissions.id`, `work_packages.id`, `evidence_requirements.id` |
| `evidence_locations` (`EvidenceLocation`) | **Existing** | 1:1 self-reported device GPS `POINT` (4326) + provenance | Existing (optional per photo) | `evidence.id` |
| `evidence_geofence_checks` (`EvidenceGeofenceCheck`) | **Existing** | Append-only advisory PostGIS containment/distance check vs assigned zone | Existing | `evidence.id`, optional `work_zone_id`/`static_zone_id` |
| `ai_findings` (`AIFinding`) | **Existing** | Strictly advisory AI screening record | Existing | `evidence.id` |
| `human_decisions` (`HumanDecision`) | **Existing** | Authoritative `QUALITY_INSPECTOR` `ACCEPTED`/`REWORK_REQUIRED` ledger | Existing | `work_packages.id`, optional `evidence_submissions.id` |
| `audit_events` (`AuditEvent`) | **Existing** | Append-only trigger-immutable audit trail | Existing | Optional `projects.id` |
| `facilities` (`Facility`) | **Proposed** | Physical infrastructure system/site/corridor/building/network inside a Project | **Optional** (additive) | `projects.id` |
| `facility_parts` (`FacilityPart`) | **Proposed** | Shallow domain-agnostic decomposition (block/floor/room, span/pier/deck, segment/node) | **Optional** (deferred increment) | `projects.id`, `facilities.id`, optional `parent_part_id` |
| `alignments` (`Alignment`) | **Proposed** | Optional linear centerline (`LineString`/`MultiLineString`, 4326) with measure unit/bounds | **Optional** (linear domains only) | `projects.id`, `facilities.id`, optional `facility_part_id` |
| `assets` (`Asset`) | **Proposed** | Persistent physical infrastructure asset independent of active Work Packages | **Optional** (deferred increment) | `projects.id`, optional `facilities.id`, `facility_parts.id`, `alignments.id` |
| `work_package_locations` | **Proposed** | Additive 1:N structured location links for a Work Package + embedded `LinearReference` fields + optional Point/Line/Polygon source geometry | **Optional** (additive) | `work_packages.id`, optional `facilities.id`/`facility_parts.id`/`alignments.id` |
| `work_package_assets` | **Proposed** | Additive M:N link between `WorkPackage` and persistent `Asset` records | **Optional** (deferred increment) | `work_packages.id`, `assets.id` |
| `contract_packages` (`ContractPackage`) | **Deferred** | Procurement/tender bundle distinct from `WorkPackage` and `Facility` | **Deferred** (do not add yet) | `projects.id` (when added) |

### 7.3 Explicit Relationship Decisions

All answers below represent **architectural recommendations** because `Facility`, `FacilityPart`, `Alignment`, `Asset`, and `ContractPackage` do **not** exist in the current repository:

1. **Can one `Project` have multiple `Facilities`?** **Yes.** (e.g., an urban corridor project containing a road, a bridge, a stormwater drain, and a substation).
2. **Can one `Facility` contain multiple `FacilityParts`?** **Yes.** (optional shallow hierarchy via `parent_part_id` — e.g., Building → Block → Floor → Room, or Bridge → Pier / Span / Deck).
3. **Can one `FacilityPart` have multiple `WorkAreas` (Zones)?** **Yes, conceptually.** Multiple `work_zones` or `static_zones` can operationally intersect or cover parts of a `FacilityPart` (e.g., staged trenching sectors across one carriageway segment). Do not impose a strict 1:1 constraint between `FacilityPart` and Zone.
4. **Can one `Facility` have multiple `Alignments`?** **Yes.** (e.g., dual carriageway eastbound/westbound centerlines, multi-line rail corridors, branch pipelines/feeders, or realigned bypasses).
5. **Can a `WorkArea` (Zone) exist without an `Alignment`?** **Yes — mandatory requirement.** Existing dynamic and static zones, buildings, plants, solar yards, and isolated structural works must never require an `Alignment`.
6. **Can a `WorkPackage` reference more than one `WorkArea` (Zone) or location?** **Current fact:** No (`work_packages` has a single exclusive `work_zone_id` XOR `static_zone_id`). **Recommendation:** Preserve the primary single zone FK on `work_packages` for reservation/geofencing backward compatibility, and allow **multiple secondary/structured location references** via the additive `work_package_locations` table (future phase).
7. **Can a `WorkPackage` reference multiple `Assets`?** **Yes (recommended via `work_package_assets` M:N join)** once `assets` is introduced (e.g., replacing 4 valves or inspecting 3 bridge bearings in one Work Package).
8. **Can an `Asset` exist independently of an active `WorkPackage`?** **Yes — essential.** Physical assets persist across the full infrastructure lifecycle (commissioned, inspected, repaired across multiple sequential Work Packages over years).
9. **Should `ContractPackage` be independent of Civil Package or `Facility`?** **Yes (when eventually added).** A contractual/tender package is a commercial/procurement grouping that may cover one facility, part of one facility, or multiple facilities. It is **deferred** from the current roadmap.
10. **How should existing Zones (`work_zones` and `static_zones`) fit into this architecture?** **Preserve both tables, both modes, `trg_static_zones_immutable_boundary`, and `ZoneResolverService` verbatim.** Treat them as the concrete operational polygon layer realizing `WorkArea`. Optional `facility_id` links should **not** be forced onto existing zones automatically (no spatial guessing).

### 7.4 Canonical Naming Conventions

| Ambiguous Term | Recommended Backend / DB Name | Recommended UI Terminology | Rule |
|---|---|---|---|
| **Project** | `Project` / `projects` | **Project** | Top-level operational, RBAC, locking, and archival boundary |
| **Facility** | `Facility` / `facilities` | **Facility** (or domain-contextual label like Road Corridor, Building, Network, Site) | Physical infrastructure system/site inside a Project |
| **FacilityPart** | `FacilityPart` / `facility_parts` | **Facility Part** (with `part_type` e.g. `BLOCK`, `FLOOR`, `ROOM`, `PIER`, `SPAN`, `SEGMENT`, `NODE`) | Avoid hardcoding road-only names like "Road Segment" as a universal table |
| **Section** | *(Do not create separate table)* | Display label / `part_type = 'SECTION'` or `LinearReference` range | A "section" is either a `FacilityPart` or a chainage interval on an `Alignment` |
| **WorkArea** | *(Conceptual term only — no new table)* | **Work Zone** (Dynamic) / **Static Zone** (Predefined) | Concrete implementation remains `work_zones` + `static_zones` via `ZoneResolverService` |
| **Zone** | `WorkZone` (`work_zones`) & `StaticZone` (`static_zones`) | **Dynamic Zone** / **Static Zone** | Preserve existing names, APIs, and immutable static trigger |
| **Work Package** | `WorkPackage` / `work_packages` | **Work Package** | Strictly the operational execution unit (existing lifecycle) |
| **Contract Package** | `ContractPackage` / `contract_packages` *(deferred)* | **Contract Package** (or Tender Package) | Commercial/procurement bundle only — never abbreviate to "Package" |
| **Civil Package** | *(Avoid as canonical entity name)* | Describe as discipline tag or **Contract Package (Civil)** | Avoid introducing a third competing "Package" entity |

---

## 8. Spatial and Geospatial Architecture Review

### 8.1 Verified Current Stack & PostGIS Usage

| Aspect | Verified Implementation | Location(s) |
|---|---|---|
| **DB Extension** | `CREATE EXTENSION IF NOT EXISTS postgis` (migration `d0cbec7f6c49`) | `backend/migrations/versions/d0cbec7f6c49_initial_schema_and_reference_data.py:53` |
| **Storage SRID & Axes** | **EPSG:4326 (WGS 84)**, `dimension=2` (2D `[longitude, latitude]`), enforced by DB `CHECK` constraints (`ST_SRID(geometry) = 4326`) | `work_zone.py`, `static_zone.py`, `reservation.py`, `evidence_location.py` |
| **Geometry Types Persisted** | `MULTIPOLYGON` (`work_zones.geometry`, `static_zones.geometry`, `reservations.reserved_geometry`); `POINT` (`evidence_locations.location_point`) | Same models above |
| **LineString / M / Z Support** | **None persisted** (no `LineString`, `MultiLineString`, `Z`, or `M` columns anywhere) | Verified across all 34 ORM models |
| **Spatial Indexes** | GiST on `work_zones.geometry` (`ix_work_zones_geometry_gist`), `static_zones.geometry` (`ix_static_zones_geometry_gist`), `reservations.reserved_geometry` (`ix_reservations_geometry_gist`), `evidence_locations.location_point` (`ix_evidence_locations_point_gist`) | ORM `__table_args__` |
| **Metric Calculations** | **Ellipsoidal `::geography` casts** used for `ST_Area(geometry::geography)`, `ST_Distance(...::geography)`, `ST_DWithin(...::geography, radius_m)`, and `ST_Buffer(geometry::geography, radius_m)` | `work_zone_repository.py`, `geofence_repository.py` |
| **Planar Predicates** | `ST_Intersects`, `ST_Covers`, `ST_Equals`, `ST_Touches`, `ST_Relate(..., '2********')`, `ST_ShortestLine` run in planar EPSG:4326 geometry | `work_zone_repository.py`, `static_zone_repository.py`, `reservation_repository.py`, `geofence_repository.py` |
| **CRS Transformations** | **Zero `ST_Transform` calls** anywhere in backend code | Verified via repository-wide search |
| **Linear Referencing Functions** | **Zero** (`ST_LineLocatePoint`, `ST_LineInterpolatePoint`, `ST_LineSubstring`, `ST_M` unused) | Verified via repository-wide search |
| **Geometry Validation** | Two-tier: Pydantic (`GeoJsonPolygonGeometry`: max `5000` vertices, `512 KB`, closed rings, finite WGS84 bounds) + PostGIS (`ST_IsEmpty`, `ST_IsValid`, `ST_IsValidReason`, `ST_SRID=4326`, `GeometryType='MULTIPOLYGON'`) | `backend/app/schemas/work_zone.py`, `work_zone_repository.py` |
| **Frontend Map Stack** | Leaflet + React-Leaflet + `@geoman-io/leaflet-geoman-free`; `enableDraw('Polygon', ...)` only; CARTO raster basemap (`maxNativeZoom: 18`) or custom tile URL; Chennai default center (`13.0827, 80.2707`) | `WorkZoneMap.tsx`, `mapConfig.ts` |
| **GPS Telemetry Handling** | Self-reported browser WGS84 (`latitude`, `longitude`, `accuracy_m`); clock-skew checked (`5 min` future, `24 h` past); EXIF stripped from SeaweedFS images; advisory-only geofence with `GEOFENCE_MAX_ACCURACY_M = 100.0` | `evidence_location.py`, `evidence_location_validator.py`, `geofence_service.py`, `config.py` |

### 8.2 Geospatial Strategy Recommendations

1. **Keep EPSG:4326 as Canonical Storage & API CRS:** Retaining `EPSG:4326` avoids multi-region projection mismatches and integrates natively with GeoJSON (`[lon, lat]`), browser GPS, and Leaflet.
2. **Projected CRS vs `::geography`:**
   - For **global/city-scale** area, distance, proximity, and geofencing, PostGIS `::geography` casts (already in use!) are accurate, require **zero** hardcoded projection zones, and avoid regional distortion errors.
   - **Never** substitute a new SRID using `ST_SetSRID` in place of coordinate transformation. Only use `ST_Transform(geom, projected_srid)` (e.g., an appropriate local UTM zone such as **UTM Zone 44N / `EPSG:32644`** *only* for projects confirmed inside its longitude band `78°E–84°E`, such as Chennai) if true planar engineering drafting, chainage-offset geometry generation, or CAD survey export requires a projected CRS. Make any projected CRS **project-configurable**, never hardcoded globally.
3. **Minor Accuracy Improvement Opportunity (Future Fix — Do Not Implement Now):** `WorkZoneRepository.analyze_proximity` (`work_zone_repository.py:545`) computes `ST_ShortestLine(t.geometry, w.geometry)` in planar EPSG:4326 degrees while returning distance in `::geography` meters. For larger distances or high latitudes, consider computing shortest-line endpoints in a local projected CRS or documenting that the line is visual-only.
4. **Supporting Point, Line, and Polygon Work Locations:**
   - **Do not** break `work_zones`, `static_zones`, or `reservations.reserved_geometry` (`MultiPolygon` `CHECK` constraints).
   - Store optional **original source geometry** (`Point`/`MultiPoint`, `LineString`/`MultiLineString`, `Polygon`/`MultiPolygon`) in **additive** tables (`alignments.centerline_geometry`, `assets.geometry`, `work_package_locations.source_geometry`) with explicit `ST_SRID = 4326`, `ST_IsValid`, `NOT ST_IsEmpty`, and GiST indexes.
   - For operational reservation conflict detection on linear/point works, derive or pair a **validated polygon work corridor / buffer** (e.g., `ST_Buffer(line::geography, half_width_m)::geometry`) stored in `work_zones` so the existing 3D `ST_Intersects` + half-open UTC + `activity_compatibility` conflict engine continues working untouched!
5. **Linear Referencing & Source Preservation:**
   - Use PostGIS `ST_LineLocatePoint` / `ST_LineInterpolatePoint` / `ST_LineSubstring` *only* on validated `alignments.centerline_geometry` when generating derived geometry previews from chainage intervals.
   - Always preserve **original imported geometry** (and hash/source metadata, following the proven `geometry_sha256` + `boundary_source` pattern already established by `static_zones`).
   - No new GIS library or external GIS service is needed — PostgreSQL/PostGIS + GeoAlchemy2 + Leaflet + Geoman Free satisfy every verified requirement.

---

## 9. Backward Compatibility & Migration Impact Assessment

### 9.1 Impact Matrix

| Existing Component | Proposed Change (Future Phased Evolution) | Risk | Backward Compatibility Strategy |
|---|---|---|---|
| **Existing `projects`** | None required immediately; remains root operational boundary | **Low** | No column renames, no breaking changes; `ON DELETE RESTRICT` links from `payment_*` and `audit_events` preserved |
| **Existing `work_zones` (`DYNAMIC`)** | Retain unchanged; optionally add nullable `facility_id` later if project-level mapping is desired | **Low** | Never auto-reassign; existing polygons, statuses, and drafts remain 100% intact |
| **Existing `static_zones` (`STATIC`)** | Retain unchanged; **do not** modify `trg_static_zones_immutable_boundary` trigger | **Low** | Trigger enforces immutability on existing columns; any optional grouping should live in a separate linking table (`facility_static_zones`) so the immutable trigger never needs DDL replacement |
| **Existing `reservations`** | Retain unchanged (`MultiPolygon` `reserved_geometry`, `work_zone_id` XOR `static_zone_id`, GiST index) | **Low** | Existing 3D conflict engine and advisory-lock protocol (`1001 → 1003 → 2001 → 2002`) remain untouched |
| **Existing `work_packages`** | Retain all columns, 11-state machine, and `work_zone_id` XOR `static_zone_id`; add optional `work_package_locations` / `work_package_assets` join tables later | **Low–Med** | Existing API payloads, FKs, and `payment_milestone_work_packages` links remain valid without backfill |
| **Existing map data & GeoJSON APIs** | Retain `GET /work-zones` (`FeatureCollection` of `MultiPolygon`s) verbatim; add separate `/facilities`, `/alignments`, `/assets` endpoints later | **Low** | Additive API routes only; existing Leaflet `WorkZoneMap` continues rendering zones without schema change |
| **Work Package creation flow** | Keep `POST /work-packages` accepting existing payload (`zone_id`/`work_zone_id`, `zone_mode`, `activity_type_id`, UTC window) | **Low** | Optional `facility_id` / `location_refs[]` fields added strictly as optional/nullable |
| **Dependency checks (`task_dependencies`)** | Zero change required | **None** | DAG remains `work_package_id → work_package_id` |
| **Evidence & geofence checks** | Zero change required; retain `evidence_locations` & `evidence_geofence_checks` pinned to assigned zone | **None** | Geofencing continues verifying photos against assigned `work_zone`/`static_zone` polygon |
| **Inspection decisions & AI findings** | Zero change required | **None** | Strictly separate `ai_findings` and `human_decisions` tables untouched |
| **Historical & audit records** | Zero change required; add new audit action codes (`FACILITY_CREATED`, `ALIGNMENT_CREATED`, etc.) when implemented | **None** | Append-only `audit_events` immutability triggers untouched |
| **RBAC & authorization** | Zero new role required initially; reuse `PROJECT_MANAGE` / `WORK_ZONE_MANAGE` for `facilities`/`alignments`/`assets` admin writes, `PROJECT_READ` for reads | **Low** | All new endpoints enforce `require_project_permission` backed by PostgreSQL `user_project_roles` |
| **Existing API consumers** | Keep all existing routes and response fields unchanged | **Low** | Additive optional fields and new sub-resources only |
| **TanStack Query caching & invalidation** | Add new keys (`['facilities', projectId]`, `['alignments', projectId]`, `['assets', projectId]`) in `queryKeys.ts` | **Low** | Existing query keys untouched; follow `queryKeys.ts` centralization pattern |
| **Frontend forms & map components** | Add optional facility selector & optional linear-ref drawer when approved; add `LineString`/`Point` overlay layers separately from polygon draw mode | **Low–Med** | Existing `WorkZoneMap` polygon draw/edit and `StaticZoneFormPanel` remain untouched when features are unused |

### 9.2 Explicit Data Classification

- **Retained Completely Unchanged:** All `projects`, `work_zones`, `static_zones`, `reservations`, `work_packages`, `task_dependencies`, `activity_types`, `activity_compatibility`, `evidence_requirements`, `evidence_submissions`, `evidence`, `evidence_locations`, `evidence_geofence_checks`, `ai_findings`, `human_decisions`, `audit_events`, RBAC tables, and all 9 `payment_*` tables.
- **Requires Additional References (Optional / Additive Only):** New multi-infrastructure Work Packages wishing to record facility, facility part, alignment/chainage, or asset associations (via `work_package_locations` / `work_package_assets`).
- **Needs Manual Domain Mapping (Never Automated):** Associating legacy `work_zones` or `static_zones` with newly created `facilities` or `facility_parts`. **Do not** run automatic spatial matching heuristics to guess facility ownership of historical zones.
- **Cannot Be Safely Migrated Automatically:** Assigning historical Work Packages to `FacilityParts`, `Alignments`, `Chainage` ranges, or `Assets` (that information was never captured). Historical records remain honestly `NULL`/unlinked.
- **Additive APIs Recommended (Future):** `/projects/{project_id}/facilities`, `/projects/{project_id}/facilities/{facility_id}/parts`, `/projects/{project_id}/alignments`, `/projects/{project_id}/assets`, plus optional `location_refs` on `WorkPackage` detail/create DTOs.
- **Workflows That Must Remain Untouched:** Dual-mode zone switching (`DYNAMIC` ↔ `STATIC`), `trg_static_zones_immutable_boundary`, 3D conflict engine (`ST_Intersects` + half-open UTC + `activity_compatibility` fail-closed), `pg_advisory_xact_lock` ordering, mandatory predecessor `ACCEPTED` gate, SeaweedFS SHA-256 verification, AI advisory separation, `QUALITY_INSPECTOR`-only decisions, rework lineage, and `audit_events` immutability.

---

## 10. Architecture Alternatives & Decision Matrix

| Evaluation Criterion | Option A: Minimal Evolution *(Add `facilities` + nullable FK only)* | **Option B: Phased Reusable Infrastructure Domain Model *(Recommended)*** | Option C: Comprehensive Standards Model *(OGC LandInfra / BIM-grade)* |
|---|---|---|---|
| **Fit with Existing Repository** | High — tiny diff | **Very High — reuses dual-mode zones, `WorkPackage`, `ZoneResolverService`, PostGIS `::geography`, and advisory locks verbatim** | Low — conflicts with lean 3-layer modular monolith and existing zone tables |
| **Implementation Complexity** | Very Low | **Low–Medium (delivered in small additive slices)** | Very High (dozens of specialized tables, complex inheritance & ETL) |
| **Backward Compatibility** | Very High | **Very High — 100% additive, zero breaking changes, zero rewrites** | Low–Medium — strong temptation to replace `work_zones`/`work_packages` |
| **Geospatial Capability** | Polygon-only (same as today) | **High — Polygon zones preserved + optional `LineString` Alignments, `Point`/`Line`/`Poly` Assets/locations, optional LRS** | Very High — full 3D solids, TINs, survey traverses, topology graphs |
| **Extensibility Across Domains** | Weak (cannot model parts, linear chainage, or multi-asset work) | **High — supports roads, rail, water, drainage, cables, bridges, buildings, large sites via common core** | Very High — native domain-specific sub-schemas |
| **Performance** | Excellent | **Excellent (GiST indexes, shallow queries, optional joins loaded lazily)** | Risk of heavy joins and complex spatial indexing |
| **Dev & Maintenance Cost** | Lowest | **Balanced — only build increments actually needed** | Prohibitive for student/hackathon/small team |
| **Suitability for Student Prototype** | Good, but undershoots multi-domain goal | **Optimal — architecturally sound, demonstrable, incremental** | Poor — high risk of unfinished abstractions |
| **Future Production Readiness** | Limited (requires refactor later for linear/asset history) | **Strong — clean extension points without locking into rigid road-only assumptions** | Strong theoretically, but high operational burden |

**Recommendation: Option B (Phased, Additive Reusable Infrastructure Domain Model).**  
It directly solves the multi-infrastructure requirement while honoring every existing invariant, avoiding premature complexity (no universal asset taxonomy, no marker-row chainage table, no duplicate `work_areas` table, no premature `contract_packages`), and keeping every migration strictly additive and reversible.

---

## 11. Risks, Assumptions, and Mitigations

### 11.1 Architectural Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **Duplicate concepts between `Zone` and `WorkArea`** | High if unguarded | High (split spatial truth, conflicting reservations) | **Do not** create a `work_areas` table. Document `WorkArea` strictly as the conceptual term fulfilled by `work_zones` (`DYNAMIC`) and `static_zones` (`STATIC`). |
| **Confusion between `ContractPackage` and `WorkPackage`** | Medium | Medium–High (contract vs execution errors) | Reserve `WorkPackage` solely for execution; defer `ContractPackage` and ban bare "Package" in specs/UI. |
| **Overengineering `FacilityPart` taxonomy** | Medium | High (UI/schema bloat, stalled delivery) | Use one optional shallow self-referencing table with extensible `part_type` codes, **not** domain-specific tables per asset class. |
| **Treating chainage as a universal identifier** | Medium | High (wrong locations on branches/realignments/buildings) | Always bind chainage (`start_measure`/`end_measure`/`measure_unit`) to a specific `alignment_id`; keep strictly optional and never create marker rows. |
| **Incorrect CRS / SRID handling** | Low–Medium | High (wrong distances/buffers/geofences) | Keep storage in `EPSG:4326`; continue using `::geography` for metric calculations; never call `ST_SetSRID` as a substitute for `ST_Transform`. |
| **Breaking existing reservation or static-zone immutability logic** | Low if additive | Critical | Leave `work_zones`, `static_zones`, `trg_static_zones_immutable_boundary`, `reservations`, and `ZoneResolverService` untouched. |
| **Trigger/role-grant omissions on new Alembic tables** | Medium | Medium (runtime permission errors) | Follow existing `infrapulse_runtime` `GRANT` pattern seen in `c52b2853da27` and test round-trips only on disposable `infrapulse_migration_test`. |
| **UI clutter for non-linear or simple projects** | Medium | Medium (UX regression after P0 UX repair) | Keep `Facility`, `Alignment`, `Chainage`, and `Asset` UI controls strictly optional and hidden/collapsed when a project does not configure them. |

### 11.2 Assumptions Made Explicit

- Existing `infrapulse` dev/test databases match the schema defined by the 23 inspected migration files (head `a9d4e2f7c105`); live DB state was not queried.
- `payment_*` tables remain frozen/independent of this domain audit.
- Existing `activity_types` global seeds (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`) remain intact so existing demos and tests continue passing.
- Multi-region support beyond Chennai (`EPSG:4326` + `::geography`) should remain feasible without code rewrites.

---

## 12. Open Questions Requiring Mentor / Team Confirmation

| # | Question | Why It Matters | Available Options | Recommended Default | Impact If Changed Later |
|---|---|---|---|---|---|
| **Q1** | Should `facilities` be mandatory or optional for new Projects? | Affects project creation UX, existing CLI/platform-admin provisioning, and tests | (a) Optional (nullable), (b) Mandatory 1 default facility per project | **(a) Optional** — zero breaking impact on existing provisioning and tests | Making mandatory later requires backfill UI + default facility creation |
| **Q2** | Does the team want `facility_parts` and `assets` in the near-term milestone, or only `facilities` + `alignments` first? | Controls scope and maintenance overhead | (a) Facilities + Alignments only first, (b) Facilities + Parts + Alignments + Assets together | **(a) Staged: `facilities` → `alignments`+`LinearRef` → `facility_parts`+`assets`** | Additive tables make adding Parts/Assets later low-risk |
| **Q3** | What `facility_type` catalog style should be used? | Determines extensibility across new infrastructure sectors | (a) Extensible string/check catalog (`ROAD`, `RAILWAY`, `WATER_NETWORK`, `DRAINAGE`, `POWER_CABLE`, `TELECOM`, `BRIDGE_STRUCTURE`, `BUILDING`, `INDUSTRIAL_SITE`, `OTHER`), (b) Admin-managed DB table | **(a) Extensible string enum/check catalog** (simple, queryable) | Converting to a DB catalog table later is a straightforward additive migration |
| **Q4** | For linear/point work requests (without a pre-drawn polygon), should the system auto-generate a reservation buffer polygon from an `Alignment` + chainage + corridor width, or require selecting/drawing a `WorkZone`/`StaticZone`? | Determines whether the 3D conflict engine needs new geometry-generation inputs | (a) Keep selecting/drawing `WorkZone`/`StaticZone` manually (optionally aided by alignment preview), (b) Auto-generate buffered `MultiPolygon` on backend | **(a) First**, with **(b)** as an optional helper later (never auto-persisting without operator confirmation) | Adding buffer-assist later is purely additive |
| **Q5** | Should a single `WorkPackage` be restricted to one `Facility`, or allowed to span multiple `Facilities`? | Shapes `work_package_locations` vs a simple `work_packages.facility_id` FK | (a) Optional single `facility_id` on `work_packages`, (b) M:N via `work_package_locations` | **(b) `work_package_locations`** (supports cross-facility interface works like road-to-bridge tie-ins without schema change) | Starting with single FK requires backfill if cross-facility packages are later needed |
| **Q6** | Will non-road **global** `activity_types` and `evidence_requirements` be seeded, or configured per project by `PROJECT_ADMINISTRATOR`? | Drives demo generality across railways/water/buildings | (a) Keep existing 3 global road seeds + add project-scoped activities as needed, (b) Seed global generic activities per domain | **(a) Keep existing 3 global seeds untouched**; add optional domain templates in demo seeding only | Adding global seed rows later is additive; removing existing ones breaks tests |
| **Q7** | Are **station equations** (discontinuous chainage jumps) required in the POC, or is continuous monotonic measure sufficient initially? | Affects PostGIS linear referencing math (`ST_LineInterpolatePoint`) vs storing raw station text | (a) Monotonic `start_measure`..`end_measure` + optional free-text `station_equation_note`, (b) Full multi-equation stationing table | **(a) Monotonic measure + free-text note** for POC | Adding an equations table later is additive if CAD survey fidelity is ever needed |
| **Q8** | Should `ContractPackage` (tender/contract grouping) stay deferred until after the core infrastructure layer is complete? | Prevents conflating procurement with operational coordination | (a) Defer, (b) Add now | **(a) Defer** | Independent additive grouping table later |

---

## 13. Recommended Next Implementation Phases (Do Not Start Without Approval)

| Phase | Scope (Strictly Additive) | Explicit Non-Goals |
|---|---|---|
| **P1 — Foundation: Optional `Facility` Registry** | Alembic migration adding `facilities` (with optional `boundary_geometry` `MultiPolygon` 4326 + GiST, `facility_type`, `code`, `name`, `status`, `infrapulse_runtime` grant), `audit_events` actions, CRUD API under `/projects/{project_id}/facilities`, RBAC (`PROJECT_READ`/`PROJECT_MANAGE`), minimal optional UI selector/section in Project Detail | No changes to `work_zones`, `static_zones`, `reservations`, `work_packages` FKs, or `payment_*` |
| **P2 — Structured Location Links & Optional Linear Referencing** | Alembic migration adding `alignments` (`LineString`/`MultiLineString` 4326 + GiST, `measure_unit`, `start_measure`, `end_measure`) and `work_package_locations` (optional links to `facility_id`, `alignment_id`, embedded `LinearReference` value fields, optional source geometry); additive API endpoints + read-only `Alignment` overlay on `WorkZoneMap` + optional Work Package reference panel | No replacement of `work_zone_id`/`static_zone_id`; no change to 3D conflict predicate; no marker-row chainage table; no mandatory alignment |
| **P3 — Optional `FacilityPart` Hierarchy & Persistent `Asset` Registry** | Alembic migration adding shallow self-referencing `facility_parts` (with service-layer cycle prevention), `assets` (optional `Point`/`LineString`/`MultiPolygon` 4326), and `work_package_assets` M:N join; add optional `facility_part_id` on `work_package_locations`; UI tabs only when configured | No deep BIM/IFC taxonomy; no automatic migration of legacy zones/packages |
| **P4 — Documentation & Copy Alignment** | Update stale claims in `AGENTS.md`, `docs/ARCHITECTURE.md`, and road-centric UI microcopy (only where generic phrasing improves clarity); centralize remaining TanStack Query keys into `queryKeys.ts` | No behavioral changes to existing workflows |

---

## 14. Acceptance Criteria for Subsequent Implementation Phase (P1)

Before any P1 implementation is marked done:

1. Migration is **strictly additive**, preserves `spatial_ref_sys`, grants `infrapulse_runtime` privileges, passes `alembic check`, and passes `upgrade → downgrade → upgrade` round-trip **only** on disposable `infrapulse_migration_test`.
2. Zero edits to `work_zones`, `static_zones`, `trg_static_zones_immutable_boundary`, `reservations`, `task_dependencies`, `evidence_*`, `ai_findings`, `human_decisions`, `audit_events` immutability triggers, or `payment_*`.
3. Backend RBAC tests verify negative permissions (`CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, `FINANCE_APPROVER`, non-members cannot mutate `facilities`; cross-project access returns `403`/`404`; archived project returns `409`).
4. PostGIS geometry validation tests verify optional `facilities.boundary_geometry` rejects empty/invalid/non-4326 geometries (`422`) and accepts valid `Polygon`/`MultiPolygon` normalized to `MultiPolygon`.
5. All existing backend (`pytest`, `ruff`, `mypy`, `alembic check`) and frontend (`typecheck`, `lint`, `test -- --run`, `build`) quality gates pass without weakening or skipping any existing assertions.
6. Zero automatic guessing/backfill of legacy zones or Work Packages into `facilities`.
7. Dev database contains zero leftover test rows.

---

## 15. References (Verified Repository Files)

### Backend Models & Migrations
- `backend/app/models/__init__.py` (34 ORM model registry)
- `backend/app/models/project.py`, `work_zone.py`, `static_zone.py`, `work_package.py`, `reservation.py`, `task_dependency.py`
- `backend/app/models/contractor.py`, `project_contractor.py`, `activity_type.py`, `activity_compatibility.py`
- `backend/app/models/evidence_requirement.py`, `evidence_submission.py`, `evidence.py`, `evidence_location.py`, `evidence_geofence_check.py`
- `backend/app/models/ai_finding.py`, `human_decision.py`, `audit_event.py`
- `backend/app/models/role.py`, `platform_role.py`, `user_project_role.py`, `user_platform_role.py`, `project_invitation.py`
- `backend/app/models/payment_milestone.py`, `payment_milestone_work_package.py` *(FK inspection only — out of scope)*
- `backend/migrations/versions/d0cbec7f6c49_initial_schema_and_reference_data.py` (PostGIS extension & road-centric global seeds)
- `backend/migrations/versions/c52b2853da27_add_dual_mode_zone_management.py` (`static_zones`, immutable trigger, exclusive zone FKs)
- `backend/migrations/versions/a9d4e2f7c105_harden_phase2_outbox_and_recon.py` (latest Alembic head in repo)

### Backend Core, Repositories, Services & Routers
- `backend/app/db/base.py`, `backend/app/db/locks.py`
- `backend/app/core/config.py`, `backend/app/core/permissions.py`
- `backend/app/repositories/work_zone_repository.py`, `static_zone_repository.py`, `reservation_repository.py`, `geofence_repository.py`
- `backend/app/services/zone_resolver_service.py`, `work_zone_service.py`, `static_zone_service.py`, `work_request_service.py`, `work_execution_service.py`, `dependency_service.py`, `geofence_service.py`, `evidence_location_validator.py`, `project_service.py`
- `backend/app/schemas/work_zone.py`, `backend/app/schemas/work_package.py`
- `backend/app/api/v1/routers/{projects,work_zones,static_zones,work_packages,dependencies,activities,contractors,evidence,inspection}.py`

### Frontend
- `frontend/src/app/App.tsx`
- `frontend/src/services/queryKeys.ts`
- `frontend/src/config/mapConfig.ts`
- `frontend/src/types/{project,workZone,workPackage,domain}.ts`
- `frontend/src/components/maps/WorkZoneMap.tsx`
- `frontend/src/components/zones/{ProjectZoneModeControl,StaticZoneFormPanel}.tsx`
- `frontend/src/features/coordination/{CoordinationPage,WorkRequestFormPanel,WorkPackageWorkspacePage}.tsx`

### Existing Documentation Reviewed
- `AGENTS.md`
- `docs/ARCHITECTURE.md`
- `docs/geospatial/WORK_ZONE_GEOMETRY_AND_MAP.md`
- `docs/ux/P0-STRUCTURAL-UX-REPAIR-IMPLEMENTATION-REPORT.md`
- `docs/audit/P0-V5-BASELINE-CLOSURE-REPORT.md`
