# Architecture Document for InfraPulse

| Metadata Field | Value |
|---|---|
| **Project Name** | InfraPulse — Smart Work-Zone Coordination & Evidence-Linked Quality Assurance |
| **Application Name** | InfraPulse Web Platform (Three-Layer Modular Monolith POC) |
| **Document ID** | `InfraPulse-System-AD-1.0` |
| **Template Reference** | Virtusa Architecture Document Template (`TMP-AD-AD-5-002`) |
| **Version** | `1.0 (Draft — Pending Mentor Review)` |
| **Date** | `2026-12-20` |
| **Authors / Team** | Team Tech Igniters — Harish Kumar S P, Akshaya S, Pooja S, Haresh S *(Competition: Virtusa Jatayu Season 6 — Use Case 2)* |
| **Client / Organization** | `[To be confirmed]` |
| **Document Status** | **Draft** — Markdown technical baseline generated from live repository inspection; not a signed or formally approved deliverable |

---

## Document Revisions

| Date | Version | Description | Author |
|---|---|---|---|
| `2026-12-20` | `1.0 (Draft)` | Comprehensive initial Architecture Document generated directly from live InfraPulse codebase, PostgreSQL 17.5 / PostGIS 3.5 schema, Docker Compose configuration, dependency manifests, and verified P0–P3 & AI-01/AI-02 reports, aligned to Virtusa Template `TMP-AD-AD-5-002`. | Team Tech Igniters / `[To be confirmed]` |

## Document Approval

> **Status: Pending Review — Not Signed.** No formal Virtusa, client, or faculty-mentor approval signature has been recorded in the repository.

| Reviewer / Approver | Organization | Role | Signature | Date |
|---|---|---|---|---|
| `[To be confirmed]` | `[Client / Faculty Mentor]` | Reviewer / Approver | *Pending* | `[To be confirmed]` |
| `[To be confirmed]` | Virtusa Corporation | Mentor / Architect Reviewer | *Pending* | `[To be confirmed]` |

---

## Table of Contents

- [1 Introduction](#1-introduction)
  - [1.1 Purpose](#11-purpose)
  - [1.2 Scope](#12-scope)
  - [1.3 Definitions, Acronyms and Abbreviations](#13-definitions-acronyms-and-abbreviations)
  - [1.4 References](#14-references)
- [2 Architectural Goals and Constraints](#2-architectural-goals-and-constraints)
  - [2.1 Reusability](#21-reusability)
  - [2.2 Scalability](#22-scalability)
  - [2.3 Customizability](#23-customizability)
  - [2.4 Extensibility (Extendibility)](#24-extensibility-extendibility)
  - [2.5 Use of Existing Business Logic](#25-use-of-existing-business-logic)
  - [2.6 Time to Market](#26-time-to-market)
  - [2.7 Portability](#27-portability)
  - [2.8 Availability](#28-availability)
  - [2.9 Performance](#29-performance)
  - [2.10 Any Other Critical Goals Applicable](#210-any-other-critical-goals-applicable)
- [3 Productization Assessment](#3-productization-assessment)
  - [3.1 Re-Usable Components](#31-re-usable-components)
  - [3.2 Analyze Architectural Frameworks in Repository](#32-analyze-architectural-frameworks-in-repository)
  - [3.3 Identify and Analyze Open Source and COTS Products](#33-identify-and-analyze-open-source-and-cots-products)
- [4 System Architecture](#4-system-architecture)
  - [4.1 Overview](#41-overview)
  - [4.2 Logical/Functional View](#42-logicalfunctional-view)
  - [4.3 Use Case View](#43-use-case-view)
  - [4.4 Implementation/System View](#44-implementationsystem-view)
  - [4.5 Process/Thread View](#45-processthread-view)
  - [4.6 Deployment View](#46-deployment-view)
- [5 General Architecture for Core Technical Services](#5-general-architecture-for-core-technical-services)
  - [5.1 Persistence](#51-persistence)
  - [5.2 Inter-process Communication](#52-inter-process-communication)
  - [5.3 Authentication and Authorization](#53-authentication-and-authorization)
  - [5.4 Error Handling](#54-error-handling)
  - [5.5 Logging](#55-logging)
  - [5.6 Transaction Management](#56-transaction-management)
  - [5.7 Other Applicable Technical Services](#57-other-applicable-technical-services)
- [6 Risks/Limitation](#6-riskslimitation)
- [7 Alternative Solutions Considered](#7-alternative-solutions-considered)
- [Appendix](#appendix)
  - [Appendix 1 — Expected Software Response](#appendix-1--expected-software-response)
  - [Appendix 2 — Performance Bounds](#appendix-2--performance-bounds)
  - [Appendix 3 — Identification of Critical Components](#appendix-3--identification-of-critical-components)
  - [Appendix 4 — Review Comments on Architectural POC](#appendix-4--review-comments-on-architectural-poc)
  - [Appendix 5 — Justification of Changes to Existing Architecture (Optional)](#appendix-5--justification-of-changes-to-existing-architecture-optional)

---

## 1 Introduction

### 1.1 Purpose

This document presents the comprehensive technical architecture of the **InfraPulse** platform as currently implemented. Following the Virtusa Architecture Document Template (`TMP-AD-AD-5-002`), it captures the system's architectural views, module boundaries, runtime processes, persistence design, security model, concurrency guarantees, deployment topology, core technical services, verified limitations, and alternative solutions.

The document serves three audiences:
1. **Virtusa mentors and evaluators**, who review structural soundness, geospatial correctness, security enforcement, AI/human governance separation, and POC completeness.
2. **Faculty mentors and project leads**, who validate requirement traceability and engineering trade-offs before formal submission.
3. **Developers and operators**, who maintain, test, extend, or deploy the InfraPulse modular monolith.

Where earlier planning documents (`docs/ARCHITECTURE.md`, `README.md`) diverge from the live implementation—for example, documenting an earlier 18-table schema or a planned local ONNX detector (`backend/app/vision/`)—this document reflects the **actual inspected source code, live PostgreSQL 17.5 / PostGIS 3.5 schema, and dependency lockfiles**.

### 1.2 Scope

#### In Scope (Currently Implemented in POC)

| Domain | Status | Summary of Implemented Capability |
|---|---|---|
| Platform Governance & Project Provisioning | Implemented & Verified | Installation-wide `PLATFORM_ADMINISTRATOR` role, atomic project creation with direct PA assignment or single-use onboarding invitation (`/invitations/accept`), explicit opt-in self-assignment, platform admin roster, system audit trail, and archival guard. |
| Authentication & Session Restoration | Implemented & Verified | Argon2id password hashing, HS256 JWT access tokens in memory, rotating SHA-256-hashed `HttpOnly` refresh cookies (`auth_refresh_sessions`), family replay revocation, `token_version` invalidation, CSRF/Origin validation, and sliding-window rate limiting. |
| Contractors & Project Memberships | Implemented & Verified | Global contractor registry linked via `project_contractors`, four project-scoped RBAC roles (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`), strict contractor scoping, and backend enforcement on every protected endpoint. |
| Dual-Mode Geospatial Work Zones | Implemented & Verified | Dynamic Zones (`work_zones` — editable in `DRAFT`, frozen once `ACTIVE`) and Static Zones (`static_zones` — trigger-locked immutable boundaries), stored as valid non-empty `MultiPolygon` geometries in SRID 4326 with GiST indexes and Leaflet-Geoman drawing with pointer-event isolation during draw modes. |
| Activity Compatibility Rules | Implemented & Verified | Three seeded global activity types (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`), canonicalized symmetric `(A ↔ B)` project rules (`COMPATIBLE` / `INCOMPATIBLE`), and fail-closed `ACTIVITY_RULE_UNCONFIGURED` enforcement. |
| 3D Reservation & Conflict Engine | Implemented & Verified | Spatial intersection (`ST_Intersects`, boundary contact counts) × half-open UTC interval overlap × activity compatibility predicate; advisory `/reservations/check` preview; transactional revalidation under `pg_advisory_xact_lock`; recovery of `REQUESTED` packages via `POST .../reservation` without duplicates. |
| Work-Package Planning & Dependencies | Implemented & Verified | 11-state server-enforced work-package lifecycle (`DRAFT` through `ACCEPTED`/`CANCELLED`), acyclic DAG prerequisite enforcement (`task_dependencies`), blocking/unblocking transitions, and transitive impact visualization. |
| Evidence Capture, Storage & Geofencing | Implemented & Verified | Inherited global mandatory checklists (9 items across 3 activities) with project-scoped overrides, JPEG/PNG validation via Pillow (magic bytes, size/pixel limits, EXIF stripping, SHA-256), private SeaweedFS S3 storage with compensating delete on DB failure, optional client location provenance, and advisory PostGIS geofence checks. |
| AI Advisory Visual Screening | Implemented (Disabled by Default in Repo) | Provider-independent `VisionProvider` contract with **two implemented adapters**: Google Gemini Decision 2 (`gemini-decision-2`, `v1beta`) and Cloudflare Workers AI Clef-flash (`@cf/cloudflare/clef-flash`). Repository defaults keep `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false`. Live Gemini screening has been demonstrated locally; Cloudflare Clef has been validated in prior AI-01 phases and mocked integration tests. |
| Human Inspection, Rework & Audit | Implemented & Verified | Exclusive `QUALITY_INSPECTOR` decisions (`ACCEPTED` / `REWORK_REQUIRED`), non-preselected decision controls, mandatory rework reasons, immutable `SUPERSEDED` submission lineage, automatic downstream dependency unlock on `ACCEPTED`, and PostgreSQL-trigger-protected append-only `audit_events`. |
| Spatial Analysis & Role-Aware UX | Implemented & Verified | Spatial Analysis page, Coordination Hub (map + register sync), role-specific landing dashboards (`My Tasks`, `Pending Inspections`, `Schedule & Requests`, `Project Overview`), P0–P3 UX hardening, and IST (`Asia/Kolkata`) display with UTC storage. |

#### Outside Current POC Scope (Explicit Exclusions)

Confirmed absent from the repository:
- Microservices architecture, Kubernetes manifests, service meshes, Redis, Celery, RabbitMQ, Kafka, or a second database engine.
- Local GPU-only inference or active YOLOX-S ONNX pothole screening (`VISION_ENABLED=false`; `backend/app/vision/` contains only `__init__.py` with no model artifacts installed).
- Autonomous AI acceptance, rejection, payment authorization, or automated state transitions.
- Public user self-registration, self-service password reset, multi-factor authentication (MFA), or external SSO/OAuth2/OIDC providers.
- Live GPS/worker real-time tracking, WebSocket push updates, or native mobile applications.
- Billing, invoicing, contractor payouts, chatbot assistants, blockchain, or predictive ML scheduling.
- Production HA/DR infrastructure (multi-node PostgreSQL failover, distributed SeaweedFS cluster, cloud IaC, WAF, CDN, or centralized APM/SIEM).

### 1.3 Definitions, Acronyms and Abbreviations

| Term / Acronym | Definition |
|---|---|
| **AI** | Artificial Intelligence — used in InfraPulse strictly for non-binding advisory visual photo screening. |
| **AI Advisory** | Non-binding visual evaluation output stored in `ai_findings` (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`). Cannot approve or reject work. |
| **API** | Application Programming Interface — InfraPulse exposes a RESTful JSON/multipart HTTP API under `/api/v1`. |
| **Argon2id** | Memory-hard password hashing algorithm configured via `pwdlib[argon2]` (`time_cost=3`, `memory_cost=65536` default). |
| **COTS** | Commercial Off-The-Shelf software product. |
| **CSRF** | Cross-Site Request Forgery — mitigated on cookie-authenticated auth endpoints via `SameSite=lax`, `Sec-Fetch-Site`, and `Origin`/`Referer` allowlist validation. |
| **DAG** | Directed Acyclic Graph — enforces cycle-free work-package prerequisite dependencies. |
| **Dynamic Zone** | Editable draft road/corridor polygon (`work_zones`) drawn on the Leaflet map or entered as GeoJSON; geometry freezes upon transitioning to `ACTIVE`. |
| **Evidence** | Photographic proof (`JPEG`/`PNG`) uploaded against a mandatory checklist requirement and stored privately in SeaweedFS with SHA-256 checksum metadata. |
| **EXIF** | Exchangeable Image File Format — camera/GPS metadata stripped server-side during upload normalization and AI derivative generation. |
| **GeoJSON** | Standard JSON encoding for geographic features using WGS84 `[longitude, latitude]` coordinate order. |
| **GIS / PostGIS** | Geographic Information System; PostGIS 3.5 extends PostgreSQL 17.5 with spatial geometry types, GiST indexes, and predicates like `ST_Intersects`. |
| **GiST** | Generalized Search Tree — PostgreSQL index type enabling efficient spatial bounding-box queries on PostGIS columns. |
| **HTTP / HTTPS** | Hypertext Transfer Protocol (and TLS-secured variant). |
| **HttpOnly Cookie** | Browser cookie inaccessible to JavaScript, used to hold the opaque rotating refresh token scoped to `/api/v1/auth`. |
| **Human Inspection** | Authoritative acceptance or rework review executed exclusively by an active `QUALITY_INSPECTOR`. |
| **IST / UTC** | India Standard Time (`Asia/Kolkata`, UTC+05:30) used for user-facing display/scheduling; Coordinated Universal Time (`UTC`) used for all DB persistence and API serialization. |
| **JWT** | JSON Web Token — short-lived HS256 bearer access token carrying `sub`, `iat`, `exp`, `type`, and `ver` (no trusted role/project claims). |
| **ORM** | Object-Relational Mapping — SQLAlchemy 2.1 + GeoAlchemy2 0.21 map Python classes to PostgreSQL/PostGIS tables. |
| **POC** | Proof of Concept — local Docker Compose demonstration deployment of InfraPulse. |
| **RBAC** | Role-Based Access Control — server-side permission and contractor/membership enforcement backed by PostgreSQL. |
| **Reservation** | Confirmed spatial-temporal-activity booking (`reservations`) attached to a work package in `CONFIRMED` or `CANCELLED` state. |
| **REST** | Representational State Transfer — resource-oriented HTTP API architecture. |
| **Rework** | Quality Inspector `REWORK_REQUIRED` outcome that preserves the previous submission as `SUPERSEDED` and requires a fresh submission cycle. |
| **S3** | Amazon Simple Storage Service API — implemented locally by SeaweedFS for private object storage via `boto3`. |
| **SHA-256** | 256-bit cryptographic hash used for evidence integrity metadata, static-zone boundary digests, and refresh-token hashing. |
| **SPA** | Single-Page Application — React 19 + React Router 7 client served via Vite (dev) or Nginx (prod Dockerfile). |
| **SRID 4326** | Spatial Reference System Identifier for WGS84 geographic latitude/longitude coordinates. |
| **Static Zone** | Predefined fixed boundary (`static_zones`) with unique `zone_code`, optional pincode/locality, and database-trigger-locked geometry. |
| **Work Package** | Primary unit of coordinated contractor work linking zone, activity, contractor, engineer, reservation, dependencies, evidence, AI findings, human decisions, and audit history. |

### 1.4 References

| Ref ID | Title / Source | Version / Baseline | Location / URL | Purpose |
|---|---|---|---|---|
| `REF-01` | Virtusa Architecture Document Template | `TMP-AD-AD-5-002` | `D:\Hackathons\Virtusa Jatayu S6\dec task\Sample Architecture Document.doc` | Structural template for this document |
| `REF-02` | InfraPulse Repository Instructions | `AGENTS.md` | `AGENTS.md` | Operating invariants & non-negotiable domain rules |
| `REF-03` | InfraPulse Technical Architecture (Initial Baseline) | v1.0 | `docs/ARCHITECTURE.md` | Original architecture baseline (superseded where live code evolved) |
| `REF-04` | InfraPulse Product Requirements Document | `PRD.md` | `docs/PRD.md` | Functional requirements and MVP boundaries |
| `REF-05` | InfraPulse Design System | v3.0 | `DESIGN.md` | Visual language, semantic color rules, typography |
| `REF-06` | Complete End-to-End UX Audit Report | Current baseline | `docs/ux/INFRAPULSE-COMPLETE-END-TO-END-UX-AUDIT-REPORT.md` | End-to-end UX audit baseline (`UX-E2E-001`–`016`) |
| `REF-07` | P0 Operational Continuity Report | `2026-12-19` | `docs/ux/P0-OPERATIONAL-CONTINUITY-IMPLEMENTATION-REPORT.md` | Refresh-session auth, reservation recovery, polygon draw fix |
| `REF-08` | P1 Real-User Workflow Report | Current baseline | `docs/ux/P1-REAL-USER-WORKFLOW-IMPLEMENTATION-REPORT.md` | Mobile evidence UX, draft guard, rework clarity, guided setup |
| `REF-09` | P2 Polish & Consistency Report | Current baseline | `docs/ux/P2-POLISH-AND-CONSISTENCY-IMPLEMENTATION-REPORT.md` | Humanized enums, tables, contractor validation, completion progress |
| `REF-10` | P3 Minor UX Refinements Report | Current baseline | `docs/ux/P3-MINOR-UX-REFINEMENTS-IMPLEMENTATION-REPORT.md` | Login role guidance, landing redirect polish, PA filter, nav cleanup |
| `REF-11` | AI-01.11 Closeout Verification Report | Current baseline | `docs/ai/AI-01-11-CLOSEOUT-VERIFICATION.md` | `google-genai==3.11.0` SDK & dual-provider verification |
| `REF-12` | AI-02 Operational AI Inspection Report | Current baseline | `docs/ai/AI-02-OPERATIONAL-AI-INSPECTION-IMPLEMENTATION-REPORT.md` | Submission-time screening, idempotency, UI integration |
| `REF-13` | Complete User Guide & Demo Manual | Current baseline | `docs/guides/INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.md` | Live browser-verified walkthrough & 17 screenshots |
| `REF-14` | FastAPI Documentation | Official | https://fastapi.tiangolo.com/ | ASGI web framework reference |
| `REF-15` | PostGIS Documentation | `3.5` | https://postgis.net/documentation/ | Spatial types, GiST indexing, `ST_Intersects` |
| `REF-16` | SQLAlchemy 2.x Documentation | `2.1` | https://docs.sqlalchemy.org/ | ORM, session lifecycle, advisory lock integration |

---

## 2 Architectural Goals and Constraints

### 2.1 Reusability

- **Objective:** Avoid duplicated domain, API, security, and UI logic across InfraPulse's 14 frontend feature modules and 16 backend API routers.
- **Architectural Approach:** Shared backend domain services (`services/`), repository classes (`repositories/`), centralized RBAC definitions (`backend/app/core/permissions.py`), reusable transaction advisory locks (`backend/app/db/locks.py`), and the provider-independent `VisionProvider` protocol (`backend/app/ai/providers/base.py`). On the frontend, shared primitives (`components/ui/Primitives.tsx`), `apiClient.ts` (single-flight refresh + uniform error parsing), `statusHelpers.ts` (centralized status/enum humanization), and `WorkZoneMap.tsx` serve multiple pages.
- **Evidence:** `backend/app/services/`, `backend/app/repositories/`, `frontend/src/components/`, `frontend/src/features/coordination/statusHelpers.ts`.
- **Constraints:** Reuse occurs within a single modular monolith repository; no extracted private npm/PyPI packages exist.
- **Verification Status:** Verified in repository source and unit/component tests.

### 2.2 Scalability

- **Objective:** Support growth in projects, contractors, zones, work packages, and evidence photos without structural rewrites.
- **Architectural Approach:** Stateless bearer JWT validation (with DB-backed membership check), project-scoped PostgreSQL advisory locks (avoiding global lock contention across separate projects), PostGIS GiST indexes on spatial columns, batched work-package AI summary queries (`list_for_evidence_ids`) avoiding N+1 lookups, externalized private S3-compatible object storage (keeping large binary photos out of PostgreSQL), and bounded `asyncio.Semaphore(AI_MAX_CONCURRENCY)` around AI screening.
- **Constraints & Bottlenecks:** Current POC runs single-instance FastAPI, single-node PostgreSQL, single-node SeaweedFS, in-memory `SlidingWindowRateLimiter` (not shared across multiple API replicas), and in-process `FastAPI BackgroundTasks` (lost on abrupt container restart).
- **Verification Status:** Design inspected; **horizontal scaling and load capacity are not benchmarked in the current repository.**

### 2.3 Customizability

- **Objective:** Allow each infrastructure project to adapt operational rules without code changes.
- **Architectural Approach:** Project-scoped `activity_compatibility` rules (`COMPATIBLE` / `INCOMPATIBLE` with rationale), project-specific `evidence_requirements` overrides/custom items layered over global defaults, per-project `zone_mode` (`DYNAMIC` / `STATIC`), role-specific landing workspaces (`MyWorkspacePage.tsx`), environment-driven timezone (`APP_TIMEZONE` / `VITE_APP_TIMEZONE`, defaulting to `Asia/Kolkata`), and configurable `AI_PROVIDER` (`gemini` / `cloudflare`) and map tile provider (`VITE_MAP_PROVIDER`).
- **Evidence:** `backend/app/core/config.py`, `backend/app/services/activity_compatibility_service.py`, `backend/app/services/checklist_admin_service.py`, `frontend/src/config/mapConfig.ts`.
- **Constraints:** Customizing global activity types currently has no UI CRUD screen; three seeded global activities are used.
- **Verification Status:** Verified in live UI and backend services.

### 2.4 Extensibility (Extendibility)

- **Objective:** Enable adding future AI providers, checklist rules, zone modes, or project workflows with minimal ripple effects.
- **Architectural Approach:** Adapter/protocol boundaries isolate volatile integrations: `VisionProvider` (`ai/providers/base.py`) + `factory.py` for AI models, `EvidenceObjectStorage` (`storage/seaweedfs_s3.py`) for S3 storage, `ZoneResolverService` for `DYNAMIC` vs `STATIC` zone resolution, and versioned Alembic migrations (`backend/migrations/versions/`).
- **Evidence:** Adding `GeminiDecisionProvider` alongside `CloudflareClefProvider` in AI-01.11/AI-02 required zero changes to `HumanInspectionService`, `EvidenceService`, or the database schema.
- **Constraints:** Extending work-package lifecycle states requires updating PostgreSQL CHECK constraints, service transition checks, and frontend status helpers in lockstep.
- **Verification Status:** Verified via dual-provider AI implementation and 18 Alembic revisions.

### 2.5 Use of Existing Business Logic

- **Objective:** Ensure business rules execute identically regardless of UI entry point, CLI command, or direct API client.
- **Architectural Approach:** Strict server-authoritative layering: React handles presentation and advisory previews only; `api/v1/routers/` delegates HTTP validation to Pydantic v2 and invokes `services/`; `services/` enforce RBAC, state machines, 3D conflict predicates, DAG checks, and audit writes; `repositories/` execute parameterized SQLAlchemy/GeoAlchemy2 queries. Even `backend/app/cli.py` reuses `AuthService`, `ProjectService`, `MembershipService`, `PlatformAdminService`, and `DemoSeedService`.
- **Constraints:** None of the core backend services are packaged as external libraries/DLLs outside the FastAPI repository.
- **Verification Status:** Verified across routers, services, and `cli.py`.

### 2.6 Time to Market

- **Objective:** Deliver a working, end-to-end, testable multi-contractor POC rapidly within a 4-week hackathon roadmap.
- **Architectural Approach:** Selected high-leverage mature frameworks (FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, React 19, Vite, Tailwind CSS v4, TanStack Query, Leaflet + Geoman, PostGIS, SeaweedFS) and a single modular monolith rather than premature distributed infrastructure.
- **Constraints:** Exact team engineering hours and productivity metrics are **not verified in the current repository**.
- **Verification Status:** Iterative milestone delivery documented in `docs/reports/` (Days 4–18), `docs/ux/`, and `docs/ai/`.

### 2.7 Portability

- **Objective:** Run consistently across Windows developer hosts and Linux containers without hard-coded local paths.
- **Architectural Approach:** Dockerfiles pin exact base images (`python:3.13.18-slim`, `node:24.23.0-alpine`, `nginx:1.28-alpine`, `postgis/postgis:17-3.5`, `chrislusf/seaweedfs:4.56`). Environment variables configure database, S3, CORS, timezone, AI providers, and SMTP. `resolve_database_url()` and `resolve_s3_connection_params()` transparently map Compose hostnames (`db`, `seaweedfs`) to `localhost` when running CLI/tests on the host.
- **Constraints:** PostgreSQL **+ PostGIS** is a hard dependency (uses `pg_advisory_xact_lock`, `ST_Intersects`, `geometry(MultiPolygon, 4326)`, and PL/pgSQL triggers); switching to SQLite, MySQL, or Oracle is **not** drop-in portable. Developer workflow commands in `AGENTS.md` assume Windows PowerShell (`backend/.venv/Scripts/python.exe`).
- **Verification Status:** Verified in Docker Compose on Windows host.

### 2.8 Availability

- **Objective:** Ensure predictable startup, failure isolation, and clear degraded-mode behavior during POC operation.
- **Architectural Approach:** Docker Compose defines health checks for `db` (`pg_isready`), `seaweedfs` (HTTP `/cluster/status` + TCP `8333`), and `backend` (`GET /health`), `depends_on: condition: service_healthy`, and `restart: unless-stopped`. AI provider outages degrade gracefully: screening persists `FAILED` status without blocking human inspection of stored evidence. SQLAlchemy uses `pool_pre_ping=True`.
- **Constraints:** **Single-instance POC only.** No multi-node failover, no replication, no load balancer, no automated DB backup/restore jobs, no uptime SLA, and no durable retry queue for interrupted `BackgroundTasks`.
- **Verification Status:** Container health checks verified in runtime `docker compose ps`; **HA/DR is out of scope and not implemented.**

### 2.9 Performance

- **Objective:** Keep interactive map, conflict checking, evidence uploads, and AI screening responsive while bounding resource consumption.
- **Architectural Approach:** Spatial GiST indexes on all geometry/point columns, lazy-loaded frontend route chunks (`React.lazy` in `App.tsx`), TanStack Query caching with targeted polling (`2500ms` **only** while `PENDING` AI runs exist), batched WP AI summaries, short DB sessions released before SeaweedFS/Pillow/external AI I/O, bounded upload sizes (`MAX_UPLOAD_BYTES=10 MB`) and in-memory AI image derivatives (`1536 px` / `2 MB`).
- **Constraints:** No production load-test or latency SLA benchmarks exist. Only single-test suite timings and Vite build timings are recorded (see Appendix 2).
- **Verification Status:** Qualitative design verified; **production throughput/latency benchmarks are not verified in the current repository.**

### 2.10 Any Other Critical Goals Applicable

| Critical Goal | Architectural Realization |
|---|---|
| **Security & Least Privilege** | Separated PostgreSQL roles (`POSTGRES_USER` bootstrap vs `APP_DB_USER` runtime vs `MIGRATOR_DB_USER` Alembic); non-root Docker user (`appuser`); `SecretStr` wrapping for AI keys; Argon2id hashing; rotating `HttpOnly` refresh cookies with family replay revocation; `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, and Nginx `X-Frame-Options: DENY`. |
| **Data Privacy** | Raw evidence stays in private SeaweedFS (never public URLs); server-generated UUID object keys; EXIF metadata stripped on upload and again in AI derivatives; outbound AI payloads omit GPS, user identities, contractor names, DB primary keys, and project addresses. |
| **Auditability & Immutability** | Insert-only `audit_events` protected by **both** restricted DB grants and PostgreSQL `BEFORE UPDATE OR DELETE` + `BEFORE TRUNCATE` triggers; `static_zones` geometry protected by `BEFORE UPDATE` trigger; UTC timestamps with `request_id` correlation. |
| **Data Integrity** | 65 PostgreSQL CHECK constraints across domain tables enforcing valid status enums, `start_at < end_at`, `MULTIPOLYGON` non-empty SRID 4326 validity, exclusive `DYNAMIC`/`STATIC` zone XOR foreign keys, positive submission numbers, and SHA-256 hex lengths. |
| **Human Oversight of AI** | Strictly separate `ai_findings` and `human_decisions` tables; UI enforces `AI ADVISORY — NON-BINDING` dashed Indigo treatment, uncalibrated confidence notes, and `selectedOutcome === null` default requiring explicit human choice. |
| **Usability & Accessibility** | Role-aware landing pages, P0–P3 UX hardening, WCAG-oriented keyboard/focus/ARIA conventions (`axe-core` dev dependency), `DESIGN.md` semantic palette (Approval Pine reserved exclusively for persisted human `ACCEPTED`). |

---

## 3 Productization Assessment

### 3.1 Re-Usable Components

| Component | Repository Location | Responsibility | Reusability & Commonality/Variability | Evidence |
|---|---|---|---|---|
| **HTTP API Client & Single-Flight Refresh** | `frontend/src/services/apiClient.ts` | Centralized `fetch` wrapper attaching bearer JWT, `credentials: 'include'`, `401` single-retry refresh hook, and uniform `ApiError` parsing. | High — reused by all 11 domain API modules; base URL adapts cleanly between Vite proxy and Dev Tunnels. | Live source inspection |
| **Auth & Session Lifecycle** | `backend/app/services/refresh_session_service.py`, `frontend/src/features/auth/AuthContext.tsx` | Rotating hashed refresh cookies, family replay detection, CSRF/Origin checks, StrictMode-safe `sharedRefreshFlight` hydration. | High — domain-agnostic authentication shell reusable in any React + FastAPI SaaS app. | P0 report + source |
| **Advisory Lock Subsystem** | `backend/app/db/locks.py` | Deterministic `blake2b` UUID-to-int32 transaction-scoped `pg_advisory_xact_lock` helpers across 9 ordered namespaces. | High — prevents deadlocks & race conditions across multi-tenant PostgreSQL workflows. | Live source inspection |
| **3D Geospatial Conflict Engine** | `backend/app/services/work_request_service.py`, `activity_compatibility_service.py` | Generic polygon-overlap × half-open UTC interval × symmetric rule matrix conflict detector with fail-closed defaults. | High — adaptable to any corridor/room/airspace multi-contractor scheduling domain. | Live code + tests |
| **Acyclic Dependency Gate Engine** | `backend/app/services/dependency_service.py` | DAG cycle prevention, mandatory predecessor gating, transitive impact graph, automatic readiness unlock. | High — reusable for construction, manufacturing, or release-gating workflows. | Live code + tests |
| **Private Image Validation & S3 Adapter** | `backend/app/storage/image_processor.py`, `seaweedfs_s3.py` | Magic-byte check, Pillow decode, EXIF strip, SHA-256 hash, server-UUID S3 key, compensating delete on DB error. | High — `EvidenceObjectStorage` protocol works with any S3-compatible store (MinIO, AWS S3, R2). | Live source inspection |
| **Provider-Independent AI Boundary** | `backend/app/ai/providers/base.py`, `factory.py`, `infrastructure/image_derivative.py` | Protocol-based visual inspection contract with normalized criterion outcomes, redacted byte fields, and explicit provider factory. | High — isolates prompt/SDK/error drift from core business logic; swappable across providers. | AI-01/AI-02 + source |
| **Geoman Map Component** | `frontend/src/components/maps/WorkZoneMap.tsx` | Interactive Leaflet + Geoman map supporting dynamic draw/edit modes, static layers, tooltips, and pointer-event pass-through fix. | Medium-High — reusable in geospatial asset apps with zone-drawing requirements. | P0/P2 + source |
| **Status & Terminology Humanizer** | `frontend/src/features/coordination/statusHelpers.ts` | Centralized mapping from backend enums, permissions, audit actions, and GPS provenance tokens to plain-English UI labels. | Medium — pattern reusable; labels specific to InfraPulse domain. | P2 + source |

### 3.2 Analyze Architectural Frameworks in Repository

Exact versions verified from `frontend/package-lock.json` and `backend/.venv` installed metadata (`backend/requirements.txt`):

| Layer | Framework / Library | Exact Version | Architectural Role | Why Used | Constraints |
|---|---|---|---|---|---|
| Frontend UI | `react` / `react-dom` | `19.3.1` | Declarative component UI | Mature ecosystem, Suspense/lazy routes | Requires careful `useEffect` / StrictMode handling |
| Frontend Language | `typescript` | `6.0.3` | Static type checking | Strict API/UI contract safety | Compile-time only (no runtime schema validation) |
| Frontend Build | `vite` | `8.4.1` | Dev server, proxy, production bundler | Fast HMR & same-origin `/api/v1` proxy | Dev server not for production serving (`frontend.prod.Dockerfile` uses Nginx) |
| Styling | `tailwindcss` + `@tailwindcss/vite` | `4.3.5` | Utility-first CSS + design tokens | Consistent `DESIGN.md` token mapping | Custom CSS still needed for Leaflet/native `<select>` quirks |
| Routing | `react-router-dom` | `7.18.7` | Client-side SPA routing | Nested protected shell & deep-link support | Requires SPA fallback in Nginx (`try_files`) |
| Server State | `@tanstack/react-query` | `5.108.4` | Async fetching, caching, polling, invalidation | Eliminates manual loading/stale-data bugs | Cache invalidation keys must stay disciplined |
| Mapping | `leaflet` / `react-leaflet` / `@geoman-io/leaflet-geoman-free` | `1.9.4` / `5.0.0` / `2.20.8` | Interactive vector map & polygon drawing | Open-source, free-tier tiles, GeoJSON editing | Requires pointer-event guard during overlapping polygon drawing |
| Backend API | `fastapi` + `uvicorn` | `0.165.1` / `0.55.0` | Async ASGI REST API & OpenAPI | Fast development, DI security guards, typed DTOs | `BackgroundTasks` is in-process (non-durable) |
| Validation / Config | `pydantic` / `pydantic-settings` | `2.14.4` / `2.16.4` | Request/response DTOs & env validation | Strict `extra="forbid"`, `SecretStr`, typed bounds | Runtime overhead negligible for POC |
| ORM / Spatial ORM | `sqlalchemy` / `geoalchemy2` | `2.1.9` / `0.21.0` | Relational + PostGIS mapping & locking | Parameterized SQL, transaction control, PostGIS helpers | Raw SQL still used for advisory locks & triggers |
| DB Driver | `psycopg` (`psycopg-binary`) | `3.3.9` | PostgreSQL 17 protocol driver | Modern async/sync driver for SQLAlchemy 2 | Binary wheel simplifies Docker builds |
| Migrations | `alembic` | `1.20.1` | Versioned DDL & reference-data seeding | Forward-only auditable schema history (18 revisions) | Spatial `spatial_ref_sys` must be preserved manually |
| Object Storage SDK | `boto3` | `1.44.18` | S3 API client for SeaweedFS | Standard S3 interface (portable to AWS S3/R2) | Synchronous SDK called inside threadpool/sync services |
| Auth / Crypto | `pwdlib` / `argon2-cffi` / `PyJWT` | `0.4.2` / `25.1.0` / `2.15.1` | Argon2id password hashing & HS256 JWT | Modern memory-hard hashing & minimal JWT surface | HS256 shared secret (single-issuer monolith) |
| Image Processing | `pillow` | `12.3.0` | Decode, validate, EXIF-strip, JPEG derivatives | Lightweight Python image normalization | Global Pillow config guarded by `threading.Lock` |
| HTTP Client | `httpx` | `0.29.0` | Async client for Cloudflare Workers AI | Connection pooling & granular timeouts | Dual `httpx`/`httpx2` dependency (`httpx2==2.18.1` pulled by `google-genai`) |
| AI SDK | `google-genai` | `3.11.0` | Gemini Decisions API (`v1beta`) | Official async `client.aio.decisions.create` | Uses internal compat shim (`_gemini_sdk_compat.py`) |

*Note:* `frontend/package.json` uses caret ranges (`^`), while `frontend/package-lock.json` pins exact resolved versions. `backend/requirements.in` uses bounded ranges, while `backend/requirements.txt` pins exact versions generated via `pip-compile`.

### 3.3 Identify and Analyze Open Source and COTS Products

> **Legal Notice:** License identifiers below are extracted directly from installed package metadata (`importlib.metadata` and `frontend/package-lock.json`) and official container images. **Formal corporate legal/compliance approval is NOT documented in the repository and remains `[To be confirmed]`.**

| Product / Library | Version | Category | Classification | License (Verified Metadata) | Purpose & Attribution / Approval Considerations |
|---|---|---|---|---|---|
| PostgreSQL | `17.5` (`postgis/postgis:17-3.5`) | RDBMS | Open Source | PostgreSQL License *(verify upstream)* | Core relational persistence, RBAC, triggers, advisory locks. |
| PostGIS | `3.5` | Spatial DB Extension | Open Source | GPL-2.0 *(verify upstream)* | Geometry types, GiST indexes, `ST_Intersects`. Server-side extension; review distribution terms if repackaged. |
| SeaweedFS | `4.56` (`chrislusf/seaweedfs:4.56`) | Object Storage | Open Source | Apache-2.0 *(verify upstream)* | Private S3-compatible evidence bucket. |
| Nginx | `1.28-alpine` (prod Dockerfile) | Web / Reverse Proxy | Open Source | BSD-2-Clause *(verify upstream)* | Optional production static SPA serving & `/api/v1/` proxy. |
| FastAPI / Pydantic / SQLAlchemy / Alembic / GeoAlchemy2 | See §3.2 | Backend Libraries | Open Source | MIT | Core backend stack — permissive licenses. |
| `psycopg` / `psycopg-binary` | `3.3.9` | DB Driver | Open Source | `LGPL-3.0-only` | **Legal review item:** Dynamic linking / LGPL obligations if distributed as closed-source binary. |
| `boto3` / `python-multipart` / `google-genai` / `typescript` | See §3.2 | SDKs / Tools | Open Source | `Apache-2.0` | Permissive; retain NOTICE/license notices. |
| `uvicorn` / `httpx` | See §3.2 | ASGI / HTTP | Open Source | `BSD-3-Clause` | Permissive; retain copyright notices. |
| `cryptography` | `51.0.1` | Crypto Library | Open Source | `Apache-2.0 OR BSD-3-Clause` | Dual permissive license. |
| `pillow` | `12.3.0` | Image Library | Open Source | `MIT-CMU` | Permissive. |
| `email-validator` | `2.4.0` | Validation | Open Source | `Unlicense` | Public domain dedication. |
| `react` / `react-dom` / `react-router-dom` / `@tanstack/react-query` / `tailwindcss` / `vite` / `vitest` / `@geoman-io/leaflet-geoman-free` | See §3.2 | Frontend Stack | Open Source | `MIT` | Permissive; retain notices. |
| `leaflet` | `1.9.4` | Mapping Library | Open Source | `BSD-2-Clause` | Permissive. |
| `react-leaflet` | `5.0.0` | React Map Bindings | Open Source | **`Hippocratic-2.1`** | **Notable legal review item:** Ethical-use license (not OSI-approved MIT/BSD). Requires explicit legal clearance for enterprise/commercial distribution! |
| `axe-core` *(dev)* | `4.14.1` | Accessibility Testing | Open Source | `MPL-2.0` | Dev/test-only dependency; file-level copyleft. |
| **Google Gemini Developer API** (`gemini-decision-2`) | `v1beta` | External AI Service | **Commercial / Cloud API** | Proprietary Terms of Service | Optional external advisory screening (`AI_PROVIDER=gemini`). **Free-tier data-retention/logging terms apply — never send PII/real faces.** Legal & privacy approval pending. |
| **Cloudflare Workers AI** (`@cf/cloudflare/clef-flash`) | Hosted API | External AI Service | **Commercial / Cloud API** | Proprietary Terms of Service | Optional external advisory screening (`AI_PROVIDER=cloudflare`). Legal & privacy approval pending. |
| **CARTO Positron Basemap** | Free tier | Map Tile Service | **External Service** | Provider ToS + Attribution | Browser-loaded map tiles (`VITE_MAP_PROVIDER=carto`); check attribution and commercial-tier limits before production. |

---

## 4 System Architecture

### 4.1 Overview

InfraPulse is structured as a **modular monolith** comprising three primary runtime tiers plus an isolated external integration boundary:

1. **Presentation Tier (SPA):** React 19.3 + TypeScript 6.0 + Vite 8.4 (or Nginx 1.28 in `frontend.prod.Dockerfile`) running in the operator's browser. Handles role-aware workspaces, Leaflet/Geoman interactive mapping, forms, client-side previews, draft-navigation protection, and TanStack Query caching. It is **never** trusted for authorization or domain validation.
2. **Application & Business Services Tier (FastAPI Modular Monolith):** Single deployable Python 3.13 / FastAPI 0.165 application serving `/health` and 16 routers under `/api/v1`. Enforces JWT/refresh-session authentication, database-backed RBAC, Pydantic v2 validation, server-side state machines, 3D PostGIS conflict detection under PostgreSQL advisory locks, acyclic dependency gating, EXIF-stripping image validation, optional in-process AI screening orchestration, and append-only audit logging.
3. **Persistence & Storage Tier:**
   - **PostgreSQL 17.5 + PostGIS 3.5:** Authoritative store for 25 relational/spatial tables, 65 CHECK constraints, 4 GiST indexes, and immutability triggers.
   - **SeaweedFS 4.56 (S3 API):** Private object store (`infrapulse-evidence`) holding raw normalized photographic evidence bytes strictly separated from relational metadata.
4. **Optional External Integration Boundary:** Backend-only HTTPS calls to Google Gemini Decision 2 (`v1beta`) or Cloudflare Workers AI (when `AI_INSPECTION_ENABLED=true`), optional SMTP relay (`SMTP_ENABLED=true`), and browser-side CARTO Positron basemap tiles.

![Diagram 1 — System Context & Architecture Overview](./assets/01-system-context.svg)

```mermaid
flowchart TB
    subgraph Users["Authorised Operators (Browser — HTTP/HTTPS)"]
      PA_PLAT["Platform Administrator"]
      PA["Project Administrator"]
      CS["Contractor Supervisor"]
      FE["Field Engineer"]
      QI["Quality Inspector"]
    end

    subgraph Stack["InfraPulse Local Docker Compose Stack (Modular Monolith)"]
      FE_APP["Frontend SPA (React 19.3 + Vite 8.4 / Nginx 1.28)\nPort 5173 / 80"]
      API["Backend API (FastAPI 0.165 / Python 3.13)\nPort 8000"]
      DB[("PostgreSQL 17.5 + PostGIS 3.5\n25 Tables · GiST · Triggers · Port 5432")]
      S3[("SeaweedFS 4.56 Private S3\ninfrapulse-evidence · Port 8333")]
    end

    subgraph External["Optional External Services"]
      GEM["Google Gemini Decision 2 (v1beta)"]
      CF["Cloudflare Workers AI (clef-flash)"]
      SMTP["SMTP Mail Server (optional)"]
      TILES["CARTO Positron / Custom Map Tiles"]
    end

    Users --> FE_APP
    FE_APP -->|"/api/v1 REST JSON + Bearer JWT + HttpOnly Cookie"| API
    FE_APP -.-> TILES
    API -->|"SQLAlchemy 2.1 + Psycopg 3"| DB
    API -->|"Boto3 S3 (EXIF-stripped + SHA-256)"| S3
    API -.->|"AI_INSPECTION_ENABLED=true"| GEM
    API -.->|"AI_INSPECTION_ENABLED=true"| CF
    API -.->|"SMTP_ENABLED=true"| SMTP
```

*Figure 4.1 — High-level system context and container boundaries (`docs/architecture/assets/01-system-context.svg`).*

### 4.2 Logical/Functional View

InfraPulse follows the template's preferred **package-and-layering architecture**, separating HTTP transport, domain orchestration, cross-cutting security/locking primitives, data repositories, ORM models, and external adapters.

![Diagram 2 — Preferred Package & Layering Architecture](./assets/02-package-layering.svg)

*Figure 4.2 — Package and layering architecture across UI, API, services, domain/core, repositories, and persistence/integration adapters (`docs/architecture/assets/02-package-layering.svg`).*

**Layer Responsibilities & Dependency Rules:**
- **`api/v1/`** handles HTTP routing, dependency injection (`require_project_permission`, `require_platform_permission`), request/response DTO serialization, and consistent JSON error envelopes (`AppError`). Zero domain logic or direct SQL.
- **`services/` (23 modules)** own business invariants, state transitions, advisory-lock ordering, cross-repository orchestration, and transactional audit recording.
- **`ai/`** is a bounded subsystem mirroring clean layering internally: `ai/domain/` (vocabulary, criteria catalog `2026-12-v2`, policy), `ai/infrastructure/` (private evidence retriever, EXIF-free derivative generator, sanitized context assembler), `ai/providers/` (`VisionProvider` protocol, factory, Gemini & Cloudflare adapters), and `ai/services/` (`AIInspectionService`). It has **zero write access** to `human_decisions` or `work_packages`.
- **`core/`** provides settings validation, Argon2id/PyJWT helpers, RBAC permission tables, rate limiting, JSON request-ID logging, timezone conversion, and audit payload sanitization.
- **`db/`** provides engine/session lifecycle (`pool_pre_ping=True`), UTC base helpers, and transaction-scoped `pg_advisory_xact_lock` namespace helpers.
- **`repositories/` (19 modules)** isolate SQLAlchemy/GeoAlchemy2 persistence queries from business/role decisions.
- **`models/` (25 ORM classes)** and **`schemas/` (15 Pydantic DTO modules)** enforce that ORM objects are never exposed directly in API payloads.
- **`storage/`** isolates private SeaweedFS S3 I/O and Pillow image validation/normalization.

#### Twelve Principal Functional Domains

1. **Authentication & Identity** — Login, JWT issuance, rotating refresh cookie sessions, profile, password change, rate limiting.
2. **Project Administration** — Platform-level project creation, initial PA bootstrap/invitation, project details, zone mode switching, archival guard.
3. **Contractors & Memberships** — Global contractor orgs, `project_contractors` association, 4 project roles, contractor scoping.
4. **Activity Compatibility** — Global activity types and canonicalized symmetric `(A ↔ B)` rules failing closed on unconfigured pairs.
5. **Geospatial Zones** — Editable Dynamic Zones (`work_zones`), trigger-locked Static Zones (`static_zones`), Spatial Analysis, WGS84/SRID 4326 validation.
6. **Reservations & 3D Conflict Engine** — Advisory availability preview, `ST_Intersects` × UTC overlap × compatibility rule, conflict recovery on `REQUESTED` packages.
7. **Work-Package Planning** — Main work unit tying contractor, zone, activity, schedule, engineer, and 11-state lifecycle.
8. **Dependency Readiness** — Acyclic DAG prerequisites (`task_dependencies`), mandatory acceptance gates, automatic unlock on `ACCEPTED`.
9. **Evidence & Geofence Checks** — Activity checklists (inherited + project overrides), JPEG/PNG upload, EXIF stripping, SHA-256, optional GPS provenance & PostGIS geofence evaluation.
10. **AI Advisory Screening** — Submission-time background queueing, manual re-screen, dual provider adapters, immutable run history (`evaluation_sequence`), strictly non-binding.
11. **Human Inspection & Rework Cycles** — Exclusive `QUALITY_INSPECTOR` decisions, mandatory rework reasons, `SUPERSEDED` submission lineage, resubmission cycles.
12. **Append-Only Audit & History** — PostgreSQL-trigger-enforced insert-only `audit_events`, inspection timeline, platform system audit trail.

![Diagram 3 — Twelve Principal Functional Domains](./assets/03-functional-modules.svg)

*Figure 4.3 — Functional domain dependency map (`docs/architecture/assets/03-functional-modules.svg`).*

### 4.3 Use Case View

InfraPulse enforces five distinct human actors plus an optional external AI service actor. Permissions match `backend/app/core/permissions.py` verbatim:
- **`PLATFORM_ADMINISTRATOR`** holds installation-wide permissions (`platform_admin.py`) and **does not** implicitly receive project memberships unless explicitly assigned (e.g., via opt-in self-assignment checkbox during project creation).
- **`PROJECT_ADMINISTRATOR`** manages project setup, contractors, memberships, compatibility rules, checklists, zones, dependencies, manual AI screening, audit viewing, and archival—but **cannot** record `ACCEPTED`/`REWORK_REQUIRED` decisions.
- **`CONTRACTOR_SUPERVISOR`** manages work requests, availability checks, and slot reservations strictly scoped to their linked contractor.
- **`FIELD_ENGINEER`** executes assigned `READY_TO_START` packages, marks work completed, uploads mandatory evidence, submits for inspection, and reopens `REWORK_REQUIRED` packages.
- **`QUALITY_INSPECTOR`** holds exclusive `inspection:decide` authority (`ACCEPTED` / `REWORK_REQUIRED`), can inspect evidence/audit and trigger advisory AI re-screening, and cannot edit project setup or upload evidence.

![Diagram 4 — Use Case Diagram](./assets/04-use-case-diagram.svg)

*Figure 4.4 — Authorized actor-to-use-case mapping (`docs/architecture/assets/04-use-case-diagram.svg`).*

### 4.4 Implementation/System View

#### Component-to-Code Mapping

| Architectural Component | Actual Implementation Path | Main Responsibility |
|---|---|---|
| SPA Router & Shell | `frontend/src/app/App.tsx`, `components/layout/AppShell.tsx`, `ProjectSubNav.tsx` | 15+ React Router routes (lazy-loaded), protected shell, role-aware sidebar & project tabs |
| Auth Hydration & API Client | `frontend/src/features/auth/AuthContext.tsx`, `services/apiClient.ts`, `routes/ProtectedRoute.tsx` | In-memory access JWT, single-flight refresh cookie restore, deep-link preservation |
| Role-Aware Dashboards | `frontend/src/features/dashboard/` (`MyWorkspacePage`, `ProjectAdministratorWorkspace`, `ContractorSupervisorWorkspace`, `FieldEngineerWorkspace`, `QualityInspectorWorkspace`) | Tailored landing views (`My Tasks`, `Pending Inspections`, `Schedule & Requests`, `Project Overview`) |
| Mapping & Dual-Mode Zones | `frontend/src/components/maps/WorkZoneMap.tsx`, `components/zones/`, `features/work-zones/`, `features/spatial-analysis/` | Leaflet + Geoman polygon draw/edit with pointer-event guard, Dynamic/Static toggles, Spatial Analysis |
| Coordination & Lifecycle UI | `frontend/src/features/coordination/` (`CoordinationPage`, `WorkPackageWorkspacePage`, `WorkRequestFormPanel`, `ReserveExistingSlotDialog`, `DependencyReadinessPanel`, `EvidenceChecklistPanel`, `EvidenceCaptureComposer`, `AIScreeningPanel`, `HumanInspectionPanel`, `statusHelpers.ts`) | End-to-end 5-tab workspace (`Overview`, `Planning`, `Evidence`, `Inspection`, `History`), conflict recovery, draft guard, evidence composer, non-binding AI UI, human decision ledger |
| FastAPI Entry Point & Lifespan | `backend/app/main.py` | App factory, CORS, `X-Request-ID` & security-header middleware, shared `httpx.AsyncClient` and conditional `gemini_client` lifecycle |
| API v1 Routers (16) | `backend/app/api/v1/routers/*.py` | `health`, `auth`, `projects`, `platform_admin`, `invitations`, `contractors`, `memberships`, `work_zones`, `static_zones`, `activities`, `work_packages`, `dependencies`, `evidence`, `ai_inspection`, `inspection`, `audit` |
| Error Envelope & RBAC Deps | `backend/app/api/v1/error_handlers.py`, `api/v1/dependencies.py`, `core/permissions.py` | Consistent `{error: {code, message, details, request_id}}`, server-resolved `ProjectAuthContext` / `PlatformAuthContext` |
| Core Services (23) | `backend/app/services/*.py` | Business invariants, state machines, transactions, invitations, email, geofence validation, demo seeding |
| Advisory Locks & DB Session | `backend/app/db/locks.py`, `db/session.py`, `db/base.py` | 9 ordered `pg_advisory_xact_lock` namespaces, least-privilege URL resolution, `pool_pre_ping=True` |
| Repositories (19) & ORM (25) | `backend/app/repositories/*.py`, `backend/app/models/*.py` | Parameterized persistence, spatial PostGIS queries, 25 mapped tables |
| Private Evidence Storage | `backend/app/storage/image_processor.py`, `storage/seaweedfs_s3.py` | Pillow magic-byte validation, EXIF stripping, SHA-256, Boto3 S3 adapter with compensating delete |
| AI Inspection Subsystem | `backend/app/ai/{domain,infrastructure,providers,services}/` | `2026-12-v2` criteria, EXIF-free derivative, `VisionProvider` protocol, `GeminiDecisionProvider`, `CloudflareClefProvider`, `AIInspectionService` |
| Admin CLI | `backend/app/cli.py` | `create-user`, `create-project`, `assign-project-role`, `init-storage`, `bootstrap-platform-admin`, `seed-demo`, `seed-demo-platform-admin` |
| Schema Migrations | `backend/migrations/versions/` | 18 forward-only Alembic revisions (head: `4434a4cb32d8`) |
| Legacy Vision Placeholder | `backend/app/vision/__init__.py` | Empty placeholder package (ONNX detector disabled/uninstalled) |

#### Server-Enforced Work-Package State Machine

Verified directly against live PostgreSQL CHECK constraint `ck_work_packages_valid_work_package_status` (`11` enum values) and service implementations (`work_request_service.py`, `dependency_service.py`, `work_execution_service.py`, `evidence_service.py`, `human_inspection_service.py`):

| Current State | Trigger / Action | Authorized Role | Next State | Guard / Side Effects |
|---|---|---|---|---|
| *(new)* | Submit work request (conflict) | `CONTRACTOR_SUPERVISOR` | `REQUESTED` | Persists package with `reservation=None`; logs `RESERVATION_BLOCKED` |
| *(new)* | Submit work request (clear) | `CONTRACTOR_SUPERVISOR` | `RESERVED` → `READY_TO_START` / `BLOCKED` | Atomic `CONFIRMED` reservation + immediate dependency readiness evaluation |
| `REQUESTED` | `Reserve Slot` (`POST .../reservation`) | `CONTRACTOR_SUPERVISOR` | `READY_TO_START` / `BLOCKED` | Same `work_package_id`; acquires locks `2001`→`2002`; rejects duplicates |
| `READY_TO_START` | Add mandatory predecessor | `PROJECT_ADMINISTRATOR` | `BLOCKED` | DAG cycle check; reservation preserved intact |
| `BLOCKED` | Mandatory predecessor `ACCEPTED` | `QUALITY_INSPECTOR` (indirect) | `READY_TO_START` | Automatic re-evaluation inside acceptance transaction |
| `READY_TO_START` | `Start Work` (`POST .../start`) | Assigned `FIELD_ENGINEER` | `IN_PROGRESS` | Revalidates active project, contractor, readiness, confirmed reservation |
| `IN_PROGRESS` | `Mark Work Completed` | Assigned `FIELD_ENGINEER` | `EVIDENCE_PENDING` | Opens photo upload composer; does **not** count as accepted |
| `EVIDENCE_PENDING` | `Submit for Inspection` | Assigned `FIELD_ENGINEER` | `UNDER_INSPECTION` | Requires 100% mandatory checklist; locks submission snapshot; queues AI if enabled |
| `UNDER_INSPECTION` | `Request corrections` | `QUALITY_INSPECTOR` | `REWORK_REQUIRED` | Mandatory rework reason required; records `human_decisions` |
| `REWORK_REQUIRED` | `Reopen for Rework` | Assigned `FIELD_ENGINEER` | `EVIDENCE_PENDING` | Marks old submission `SUPERSEDED`; creates `DRAFT` Submission `#N+1` |
| `UNDER_INSPECTION` | `Accept completed work` | `QUALITY_INSPECTOR` | `ACCEPTED` | Final & immutable; unlocks downstream dependent packages |
| Pre-terminal (`REQUESTED`, etc.) | Cancel *(where supported)* | Authorized role | `CANCELLED` | Excluded from project completion denominator |

*Note:* `DRAFT` is permitted in the PostgreSQL CHECK constraint `ck_work_packages_valid_work_package_status` for schema completeness, though standard work requests enter directly as `REQUESTED` or `RESERVED`/`READY_TO_START`/`BLOCKED`.

![Diagram 5 — Server-Enforced Work-Package Lifecycle State Machine](./assets/05-work-package-lifecycle.svg)

*Figure 4.5 — Actual work-package lifecycle state machine (`docs/architecture/assets/05-work-package-lifecycle.svg`).*

### 4.5 Process/Thread View

#### Process 1 — Authentication & Session Restoration
1. **Trigger:** User submits credentials on `/login` (`POST /api/v1/auth/login`) or reloads any protected URL.
2. **Synchronous Operations:** Rate-limiter check → constant-time Argon2id verification (uses `DUMMY_PASSWORD_HASH` for unknown emails) → short-lived HS256 JWT minted (`sub`, `iat`, `exp`, `type="access"`, `ver=token_version`) → opaque 48-byte refresh token generated, SHA-256 hashed, saved to `auth_refresh_sessions`, and returned as `HttpOnly`, `SameSite=lax` cookie scoped to `/api/v1/auth`.
3. **Refresh / Rotation:** On page reload or `401`, `AuthContext` coalesces concurrent calls via module-level `sharedRefreshFlight` into a single `POST /api/v1/auth/refresh`. Backend validates CSRF (`Sec-Fetch-Site` + `Origin`/`Referer`), locks the session row (`SELECT ... FOR UPDATE`), detects replay (revoking entire `family_id` on reuse), rotates token, and returns a fresh access token.
4. **Failure Behavior:** Missing/invalid/expired/revoked cookie returns `401`, clears cookie, and redirects to `/login` while preserving intended deep-link `pathname + search + hash`.

#### Process 2 — Reservation & 3D Conflict Validation
![Diagram 6 — Reservation Sequence Diagram](./assets/06-reservation-sequence.svg)
- **Trigger:** Contractor Supervisor checks availability or submits a work request / `Reserve Slot` recovery.
- **Synchronous Transaction:** `/reservations/check` runs read-only preview. Authoritative writes acquire `LOCK_NAMESPACE_RESERVATION (2001)` then `LOCK_NAMESPACE_DEPENDENCY (2002)`, revalidate active project/zone/contractor, execute `ST_Intersects(existing, requested) AND existing.start_at < requested.end_at AND requested.start_at < existing.end_at AND rule = 'INCOMPATIBLE'` (missing rules fail closed as `ACTIVITY_RULE_UNCONFIGURED`), and atomically either hold the package as `REQUESTED` or insert `CONFIRMED` reservation + evaluate readiness + append `audit_events`.
- **Concurrency Safety:** PostgreSQL serializes concurrent writers per project; zero duplicate reservations can commit.

#### Process 3 & 4 — Field Evidence Upload & AI Advisory Screening
![Diagram 7 — Evidence Upload & AI Advisory Screening Sequence Diagram](./assets/07-evidence-ai-sequence.svg)
- **Upload (Sync):** Multipart image arrives at `evidence` router → `image_processor.py` validates magic bytes, size/dimensions, strips EXIF, computes SHA-256 → Boto3 `PutObject` writes to private SeaweedFS under UUID key → DB transaction writes `evidence`, optional `evidence_locations`, `evidence_geofence_checks`, and `audit_events`. If the DB commit fails, a compensating `DeleteObject` runs immediately.
- **Submit & Background Screening (Async In-Process):** `POST .../submit-for-inspection` runs DB submission locking in `run_in_threadpool`, commits `UNDER_INSPECTION`, and—when `AI_INSPECTION_ENABLED=true`—schedules `screen_submission_evidence_background` via **FastAPI `BackgroundTasks`** (in-process; **not** a durable message queue).
- **Short Transactions Around External I/O:** `AIInspectionService` bounds concurrency via `asyncio.Semaphore(settings.AI_MAX_CONCURRENCY)`, acquires `LOCK_NAMESPACE_AI_SCREENING (2003)` to deduplicate active `PENDING` runs and assign monotonic `evaluation_sequence`, releases the DB transaction during SeaweedFS fetch, Pillow EXIF-free derivative creation, and external HTTPS provider call, then opens a brief transaction to record `COMPLETED`/`FAILED` in `ai_findings` and append `audit_events`.
- **Failure Behavior:** Provider timeouts/errors persist `FAILED` with sanitized error metadata—never mapped to "clean" or blocking human inspection. Abrupt container restart mid-inference leaves the run `PENDING` until explicit manual retry.

#### Process 5, 6 & 7 — Human Inspection, Rework & Dependency Unlock
![Diagram 8 — Human Inspection, Rework & Dependency Unlock Sequence Diagram](./assets/08-human-inspection-rework-sequence.svg)
- **Inspection & Rework:** `QUALITY_INSPECTOR` opens `HumanInspectionPanel` (no outcome preselected). Selecting `Request corrections` requires non-blank rework reasons and transitions the package to `REWORK_REQUIRED`.
- **Reopen & Resubmission:** Assigned `FIELD_ENGINEER` confirms acknowledgment checkbox (`reviewed_rework_reasons=true`), invoking `reopen-for-rework` which marks Submission `#1` `SUPERSEDED` (preserving photos and decision permanently) and creates `DRAFT` Submission `#2`. Re-uploading 100% mandatory items and submitting locks `#2`.
- **Acceptance & Automatic Dependency Unlock:** Selecting `Accept completed work` inserts `human_decisions` (`ACCEPTED`), locks the work package, acquires namespaces `2001`→`2002`, and re-evaluates every downstream dependent package inside `DependencyService`, flipping unblocked successors from `BLOCKED` to `READY_TO_START` atomically in the same transaction.

### 4.6 Deployment View

#### Current Deployment — Local Docker Compose POC (Verified)

All four runtime containers execute on a single host over the default Docker Compose bridge network (`docker-compose.yml`).

![Diagram 9 — Actual Local Docker Compose POC Deployment](./assets/09-deployment-diagram.svg)

| Service / Container | Base Image | Internal / Exposed Ports | Persistent Volume | Health Check & Depends On |
|---|---|---|---|---|
| `infrapulse-frontend` | `node:24.23.0-alpine` (dev) | `5173:5173` (Vite proxy `/api/v1` → `http://backend:8000`) | None (code copied into image) | `depends_on: backend (healthy)` |
| `infrapulse-backend` | `python:3.13.18-slim` (runs as non-root `appuser`) | `8000:8000` (internal DNS `backend`) | None (stateless) | `GET http://127.0.0.1:8000/health` · `depends_on: db, seaweedfs (healthy)` |
| `infrapulse-db` | `postgis/postgis:17-3.5` (PostgreSQL `17.5`, PostGIS `3.5`) | `5432:5432` (internal DNS `db`) | `postgres_data` → `/var/lib/postgresql/data` | `pg_isready` (10 s interval) |
| `infrapulse-seaweedfs` | `chrislusf/seaweedfs:4.56` (single-node master/vol/filer/S3) | `8333:8333` (S3), `9333:9333`, `8888:8888` | `seaweedfs_data` → `/data` | `wget :9333/cluster/status && nc -z :8333` |

An optional production frontend Dockerfile (`infrastructure/docker/frontend.prod.Dockerfile`) builds static assets into `nginx:1.28-alpine` (port `80`) with `infrastructure/nginx/default.conf` (`client_max_body_size 12m`, security headers, `/api/v1/` proxy, SPA fallback).

#### Potential Future Production Deployment *(Not Currently Implemented)*

Moving beyond the local POC would require: TLS termination/reverse proxy, managed multi-AZ PostgreSQL/PostGIS with automated backups, multi-node S3 storage with replication/lifecycle policies, `AUTH_REFRESH_COOKIE_SECURE=true`, production `JWT_SECRET_KEY`, shared Redis-backed rate limiting (if running multiple backend replicas), a durable job queue (e.g., for AI screening retries), centralized logs/metrics/alerting, and formal secret management. **None of these are present in the current repository.**

---

## 5 General Architecture for Core Technical Services

### 5.1 Persistence

- **Current Design:** Hybrid persistence separating **relational/spatial truth** in PostgreSQL 17.5 + PostGIS 3.5 (25 live tables managed via 18 Alembic revisions, head `4434a4cb32d8`) from **private binary evidence bytes** in SeaweedFS 4.56 S3 (`infrapulse-evidence`).
- **Implementation Components:** `backend/app/db/session.py` (`pool_pre_ping=True`, `autoflush=False`, `expire_on_commit=False`), `backend/app/models/` (25 ORM models), `backend/app/repositories/` (19 repositories), `backend/app/storage/seaweedfs_s3.py`.
- **Database Integrity & Indexes:**
  - **25 Live Tables:** `activity_compatibility`, `activity_types`, `ai_findings`, `audit_events`, `auth_refresh_sessions`, `contractors`, `evidence`, `evidence_geofence_checks`, `evidence_locations`, `evidence_requirements`, `evidence_submissions`, `human_decisions`, `platform_roles`, `project_contractors`, `project_invitations`, `projects`, `reservations`, `roles`, `static_zones`, `task_dependencies`, `user_platform_roles`, `user_project_roles`, `users`, `work_packages`, `work_zones`.
  - **4 GiST Spatial Indexes:** `work_zones.geometry`, `static_zones.geometry`, `reservations.reserved_geometry`, `evidence_locations.point`.
  - **3 Domain Protection Triggers:** `trg_audit_events_immutable` (`UPDATE`/`DELETE` blocked), `trg_audit_events_no_truncate` (`TRUNCATE` blocked), `trg_static_zones_immutable_boundary` (geometry/`geometry_sha256` edits blocked while permitting `is_active` toggle).
  - **65 PostgreSQL CHECK Constraints** across status enums, UTC windows, SRID 4326 non-empty `MultiPolygon` validity, exclusive `DYNAMIC`/`STATIC` zone XOR foreign keys, submission lineage, and SHA-256 hex lengths.
- **Role Separation at DB Layer:** `POSTGRES_USER` (bootstrap superuser, container init only), `MIGRATOR_DB_USER` (Alembic migrations only), and `APP_DB_USER` (least-privilege runtime role with `SELECT/INSERT` only on `audit_events`).
- **Build/Buy/Reuse:** **Reuse** PostgreSQL + PostGIS + SQLAlchemy + Alembic + SeaweedFS S3.
- **Trade-offs & Risks:** Strong consistency and rich spatial indexing come with PostgreSQL/PostGIS lock-in and manual two-store compensation between SeaweedFS and DB during uploads.

![Diagram 10 — Core Database Entity-Relationship Diagram](./assets/10-database-erd.svg)

*Figure 5.1 — Verified entity-relationship diagram across all 25 live PostgreSQL tables (`docs/architecture/assets/10-database-erd.svg`).*

### 5.2 Inter-process Communication

- **Current Design:** Synchronous HTTP/REST JSON (plus multipart `FormData` for evidence upload and binary streaming for private evidence retrieval) over the Docker bridge network or same-origin Vite/Nginx `/api/v1/` proxy. Zero WebSockets, gRPC, Kafka, or RabbitMQ brokers exist.
- **Timeouts & Resilience:** Shared `httpx.AsyncClient` configured with `connect=5.0s`, `read=30.0s`, `write=10.0s`, `pool=5.0s`. External AI provider adapters apply bounded retries (`AI_MAX_RETRIES=2` default) with typed error normalization.
- **Internal Calls:** Backend services communicate via direct in-process Python method calls; submission-time AI screening runs via in-process `FastAPI BackgroundTasks` (using `run_in_threadpool` for sync DB/storage work).
- **Build/Buy/Reuse:** **Reuse** HTTP/REST + `httpx` + `boto3` + `google-genai`.
- **Trade-offs & Risks:** Simple debugging and zero broker overhead; however, in-process background tasks do not survive process restarts, and clients poll at `2500ms` only while `PENDING` AI runs exist.

### 5.3 Authentication and Authorization

- **Authentication:** Argon2id password hashing (`MIN_PASSWORD_LENGTH=12`, `MAX_PASSWORD_LENGTH=128`, dummy-hash timing guard for nonexistent users), HS256 JWT access tokens (`ACCESS_TOKEN_EXPIRE_MINUTES=30` in `.env.example`, validated with required `sub`, `iat`, `exp`, `type`, `ver`), and 7-day rotating opaque refresh cookies (`HttpOnly`, `SameSite=lax`, `Secure` auto-enabled in `staging`/`production`, path `/api/v1/auth`). Plaintext refresh tokens are **never** stored—only SHA-256 hashes in `auth_refresh_sessions`.
- **CSRF & Abuse Protection:** Same-origin check inspects `Sec-Fetch-Site != "cross-site"` and validates `Origin`/`Referer` against `allowed_csrf_origins`. `SlidingWindowRateLimiter` protects auth (`30/60s` default) and invitation (`20/60s` default) endpoints with HTTP `429` + `Retry-After`.
- **Authorization (Backend Authoritative):** JWT contains **no** trusted role or project claims. Every protected request queries active `users` + `token_version` + `user_project_roles` / `user_platform_roles` + `projects` rows from PostgreSQL:
  - `PLATFORM_ADMINISTRATOR`: Platform governance, project provisioning, initial PA assignment/invitation, admin roster, system audit, archive eligible projects (zero implicit project access).
  - `PROJECT_ADMINISTRATOR`: Project configuration, contractors, memberships, compatibility, checklists, zones, dependencies, manual AI screening, audit read, archive.
  - `CONTRACTOR_SUPERVISOR`: Contractor-scoped work requests, availability previews, slot reservations/recovery.
  - `FIELD_ENGINEER`: Assigned-package execution, evidence upload/submit, rework reopen/resubmit.
  - `QUALITY_INSPECTOR`: Exclusive `inspection:decide` (`ACCEPTED`/`REWORK_REQUIRED`), manual AI re-screen, audit read.
- **Frontend Cooperation:** Route guards (`ProtectedRoute.tsx`), role-aware workspace redirects, and conditional buttons improve UX only; direct unauthorized API calls always receive `401`/`403`.
- **Build/Buy/Reuse:** **Reuse** `pwdlib[argon2]`, `PyJWT`, standard `HttpOnly` cookies; **Build** DB-backed RBAC & refresh-family rotation.
- **Risks:** In-memory rate limiter resets on restart and does not coordinate across replicas; HS256 requires strong key management (`>=32` chars; placeholder prefixes rejected outside dev).

### 5.4 Error Handling

- **Backend Uniform Envelope (`error_handlers.py`):** Every `AppError`, `StarletteHTTPException`, `RequestValidationError`, and unhandled exception returns `{ "error": { "code": "...", "message": "...", "details": [...], "request_id": "..." } }`. Unhandled exceptions log stack traces internally and return generic `500 INTERNAL_ERROR` (never leaking secrets or traces).
- **Domain Error Codes:** Explicit machine-readable codes drive safe UI recovery: `ACTIVITY_RULE_UNCONFIGURED`, `DEPENDENCY_CYCLE_DETECTED`, `SELF_DEPENDENCY_NOT_ALLOWED`, `DUPLICATE_DEPENDENCY`, `WORK_PACKAGE_ALREADY_RESERVED`, `WORK_PACKAGE_NOT_RESERVABLE`, `WORK_PACKAGE_CONTEXT_MISMATCH`, `PROJECT_ARCHIVED`, `PROJECT_HAS_ACTIVE_WORK` (`409`), `CSRF_VALIDATION_FAILED` (`403`), `AUTH_REFRESH_REPLAY_DETECTED` / `AUTH_REFRESH_REVOKED` (`401`), `RATE_LIMIT_EXCEEDED` (`429`).
- **Frontend Presentation & Recovery:** `apiClient.ts` normalizes all errors into `ApiError`; `DraftNavigationGuardContext` prevents accidental loss of unsaved photo drafts; failed uploads keep drafts in memory with **`Retry upload`**; `ReserveExistingSlotDialog` recovers conflicted `REQUESTED` packages; AI failures display explicit error status rather than clean results.
- **Build/Buy/Reuse:** **Build** lightweight `AppError` envelope over FastAPI exception handlers.
- **Trade-offs & Risks:** A few UI banners still surface raw backend enum/UUID tokens (documented in `docs/guides/` §35 *Known Operational Friction*).

### 5.5 Logging

- **Operational Logging (`core/logging.py`):** Single-line JSON formatter writing UTC timestamp, level, logger name, `request_id` (`ContextVar` propagated via middleware & `X-Request-ID` response header), and message to `stdout`. Secrets (`SecretStr`) and binary image bytes (`repr=False`) are redacted from logs and model reprs.
- **Business Audit History (`audit_events`):** Distinct from operational logs. Stores append-only, PostgreSQL-trigger-protected domain events (`occurred_at` UTC, `actor_user_id`, `actor_role_code`, `action`, `entity_type`, `entity_id`, `request_id`, sanitized `details_json` via `audit_sanitizer.py`). Visible via `/projects/:id/audit` (PA/QI) and System Audit Trail (Platform Admin).
- **Not Implemented:** No centralized log aggregator (ELK/Loki/CloudWatch), OpenTelemetry tracing collector export (though `opentelemetry-api==1.45.3` appears transitively via FastAPI), Prometheus metrics endpoint, or automated alerting/SIEM.
- **Build/Buy/Reuse:** **Reuse** Python `logging` + PostgreSQL; **Build** `JsonLogFormatter` + `audit_sanitizer`.

### 5.6 Transaction Management

Transaction boundaries and deterministic lock ordering (`backend/app/db/locks.py`) are central to InfraPulse's correctness:

**Canonical Advisory Lock Acquisition Order (prevents deadlocks):**
`1000` (Platform Admin) → `1001` (Membership) → `1002` (Contractor) → `1003` (Work Zone) → `1004` (Activity Compatibility) → `1005` (Evidence Requirement) → `2001` (Reservation) → `2002` (Dependency) → `2003` (AI Screening — keyed by `evidence_id`).

Subkeys derive deterministically via `blake2b(uuid.bytes, digest_size=4)` signed 32-bit integer inside `SELECT pg_advisory_xact_lock(:ns, :key)`. Locks release automatically on `COMMIT` or `ROLLBACK`.

| Critical Operation | Locks Acquired | Atomic Guarantees |
|---|---|---|
| Project creation + initial PA assignment/invitation | Platform/membership locks | Single transaction — no orphan project without initial PA or pending invitation |
| Reservation create & `REQUESTED` recovery | `2001` → `2002` | Revalidates 3D predicate, inserts `CONFIRMED` reservation (or holds `REQUESTED`), evaluates readiness, writes `audit_events` |
| Dependency add/delete | `2002` | Acyclicity DFS check, self/duplicate prevention, immediate readiness recomputation, audit event |
| Field execution (`start`, `complete`) | `2001` → `2002` | Revalidates active project, contractor link, readiness, reservation, writes audit |
| Evidence upload | None during S3/Pillow I/O; brief DB tx after `PutObject` | Compensating `DeleteObject` attempted if DB commit fails |
| Human inspection (`ACCEPTED`/`REWORK_REQUIRED`) | `2001` → `2002` | Inserts `human_decisions`, updates package status, atomically unlocks downstream `BLOCKED` → `READY_TO_START` on `ACCEPTED`, writes audit |
| AI screening run allocation | `2003` (short tx only) | Deduplicates active `PENDING`, assigns monotonic `evaluation_sequence`; **no DB tx held during HTTP call** |
| Refresh-token rotation | Row lock (`SELECT ... FOR UPDATE`) | Prevents parallel rotation races; revokes full `family_id` on token replay |

### 5.7 Other Applicable Technical Services

- **Evidence Validation & Normalization:** Magic-byte sniffing (`\xff\xd8\xff` / `\x89PNG\r\n\x1a\n`), extension/MIME match, Pillow decode, dimension/pixel limits (`.env.example`: `12000×12000` / `40 MP`; `docker-compose.yml` fallback: `4096×4096` / `16 MP`), EXIF orientation normalization + metadata strip, SHA-256 digest (`image_processor.py`).
- **AI In-Memory Derivative Preparation:** Strips EXIF/ICC/XMP/IPTC/PNG text chunks, resizes within `1536 px` / `2 MB`, computes separate `derivative_sha256` bound to immutable `source_sha256` (`image_derivative.py`).
- **Geospatial & Geofence Verification:** `WorkZoneService` / `StaticZoneService` validate non-empty SRID 4326 `MultiPolygon`; `GeofenceService` performs advisory PostGIS point-in-zone checks against `GEOFENCE_MAX_ACCURACY_M=100.0` (self-reported browser GPS fix; **not** live tracking or cryptographic proof of location).
- **Caching & Polling:** TanStack Query v5 (`retry: false`, `refetchOnWindowFocus: false`) caches server state; targeted `2500ms` polling runs strictly while `PENDING` AI runs exist. Zero Redis cache exists.
- **Timezone & Internationalization:** All persisted/API timestamps are UTC; UI renders/converts using `APP_TIMEZONE` / `VITE_APP_TIMEZONE` (`Asia/Kolkata`). English UI only (no multi-language i18n framework).
- **Invitation Email Delivery:** Standard optional SMTP (`SMTP_ENABLED=false` default) with manual one-time `#token=...` link fallback to `/invitations/accept` (72-hour expiry default).
- **Frontend Initialization & Responsive UI:** `React.lazy` code splitting across 14 route pages; wrapping 5-tab workspace bar verified at `360×800` and `390×844` with zero horizontal overflow.

---

## 6 Risks/Limitation

| Risk / Limitation | Description | Impact | Current Mitigation | Remaining Limitation |
|---|---|---|---|---|
| **Single-Node POC Deployment** | Single container each for API, PostgreSQL, SeaweedFS, and frontend. | Host or container crash interrupts entire app. | Docker `restart: unless-stopped` & health checks. | No HA, failover, replicas, or automated backups. |
| **Non-Durable Background AI Tasks** | Submission-time AI runs inside FastAPI `BackgroundTasks`. | Container restart mid-call leaves `ai_findings` stuck in `PENDING`. | Manual `Run AI Screening` button for QI/PA. | No durable job queue or automatic stale-`PENDING` sweeper. |
| **In-Memory Rate Limiter** | `SlidingWindowRateLimiter` stores counters in Python RAM. | Resets on restart; ineffective across multiple API replicas. | Adequate for single-process POC. | Requires Redis or gateway rate limiting in multi-replica prod. |
| **External AI Data Privacy & ToS** | Cloud AI adapters send image derivatives to Google Gemini / Cloudflare HTTPS endpoints. | Free-tier terms may log/retain submitted photos; worker faces/plates risk PII exposure. | EXIF/GPS/user/project stripped; synthetic dataset used for demos. | Formal DPA/enterprise-tier agreement & policy review required before real site photos. |
| **AI Calibration & Accuracy Limits** | Model scores (e.g., Gemini choice probabilities) are non-calibrated outputs. | Over-reliance by inspectors could bias decisions; synthetic evaluation ≠ field accuracy. | Explicit `AI ADVISORY — NON-BINDING` badge, disclaimer, un-preselected human controls. | No real-world field accuracy SLA or calibration verified. |
| **Mocked vs Live AI Test Coverage** | AI-02 automated API tests used mocked transports; prior live tests covered limited samples (15 synthetic images in AI-01.11 + live walkthrough). | Upstream API schema/rate-limit changes may surface only at runtime. | Typed provider error handling & no silent fallback. | Continuous live smoke monitoring not automated. |
| **Upload Fallback Mismatch** | `.env.example` specifies `12000×12000` / `40 MP`, while `docker-compose.yml` fallback is `4096×4096` / `16 MP`. | Deployments omitting those env vars reject high-res phone photos unexpectedly. | Explicitly documented in operator manual. | Config defaults should be aligned in a future task. |
| **Licensing Review Pending** | `react-leaflet` (`Hippocratic-2.1`), `psycopg` (`LGPL-3.0`), `PostGIS` (`GPL-2.0`), external AI & CARTO ToS. | Potential legal blockers for commercial/client redistribution. | Metadata extracted transparently in §3.3. | Formal legal/compliance sign-off not completed. |
| **No Load Testing / Benchmarks** | No Locust/k6/JMeter load tests executed. | Unknown max concurrent users or spatial query latency under large zone counts. | GiST indexes, advisory locks, bounded semaphores. | Performance claims strictly unverified beyond unit/test timings. |
| **Limited Operational Observability** | Structured JSON logs to stdout only; no APM, metrics, or alerting. | Delayed detection of storage, DB, or AI degradation. | `request_id` correlation & health endpoints. | Centralized logging/alerting required for production. |
| **No Self-Service Password Reset / MFA** | Password recovery requires admin/CLI intervention; no MFA or SSO. | Higher admin overhead & weaker account security than enterprise IdP. | Strong 12-char password policy, Argon2id, `token_version` revocation. | Admin workflow friction in real deployments. |
| **Mobile Rework Fold Caveat** | On `390×844` phones, multi-cycle rework banner pushes the first upload composer below the fold (`y ≈ 1163.6 px`). | Field engineers scroll past rework instructions to tap `Take Photo`. | Zero overflow; 5 tabs wrap cleanly; improved by `567.6 px` in P1. | Full above-the-fold placement on multi-cycle rework remains open. |
| **Raw Tokens in Select Banners** | Minor UX leakage (`UNDER_INSPECTION`, `REWORK_REQUIRED`, raw UUIDs in reopen/unlock banners). | Slight readability friction for non-technical users. | Major labels humanized in P2 (`statusHelpers.ts`). | Remaining toast/banner strings still await polish. |
| **Two-Store Upload Compensation** | SeaweedFS write occurs before DB commit. | If DB fails and compensating delete also fails, an orphan object remains. | Compensating `DeleteObject` logged; never records DB row without stored bytes. | Explicit orphan-reconciliation script not yet verified as scheduled. |

---

## 7 Alternative Solutions Considered

> **Traceability Note:** Items marked *Documented project decision* reflect explicit constraints/history in `AGENTS.md`, `docs/ARCHITECTURE.md`, and AI-01/AI-02 reports. Items marked *Retrospective architectural comparison* explain objective trade-offs for this architecture document without claiming a formal decision record existed earlier.

| Decision Area | Selected Approach | Alternative(s) | Advantages of Selected | Disadvantages / Trade-offs | When Alternative Fits Better | Provenance |
|---|---|---|---|---|---|---|
| **Architectural Style** | Three-layer Modular Monolith | Microservices | Fast POC delivery, single transaction boundary, zero distributed-tx overhead | Single deployment scaling unit; shared process blast radius | Multi-team orgs needing independent scaling/deploy cadence | *Documented project decision* (`AGENTS.md`, `docs/ARCHITECTURE.md`) |
| **Database & Spatial Engine** | PostgreSQL 17.5 + PostGIS 3.5 | Document DB (MongoDB) / Non-spatial RDBMS | True ACID transactions, `pg_advisory_xact_lock`, exact `ST_Intersects`, GiST indexes, triggers | Stronger schema discipline; PostGIS extension dependency | Unstructured document logs without spatial ACID joins | *Documented project decision* |
| **API Protocol** | HTTP/REST JSON + multipart | GraphQL / gRPC | Simple OpenAPI docs, native `fetch`/FormData, easy Nginx proxying | Less flexible ad-hoc client field selection | High-throughput internal RPC (gRPC) or complex client graphs (GraphQL) | *Retrospective architectural comparison* |
| **Evidence Binary Storage** | Private SeaweedFS S3 | PostgreSQL `BYTEA` BLOBs | Keeps DB lean, fast backups, standard S3 API portability | Two-store compensating-delete complexity | Very small (<100 MB total) single-file deployments | *Documented project decision* |
| **AI Integration Architecture** | Provider-independent `VisionProvider` protocol + factory | Direct SDK coupling in `EvidenceService` | Swaps Gemini/Cloudflare via env var with zero code/DB changes; preserves immutable run history | Extra adapter/normalization layer | Single locked-in vendor with zero switching need | *Documented project decision* (AI-01/AI-02) |
| **AI Execution Model** | In-process `FastAPI BackgroundTasks` + `Semaphore` | Durable queue (Celery / Redis / RabbitMQ) | Zero extra infrastructure container in POC | Non-durable across restart; no cross-replica queue | Production SLAs requiring guaranteed retries/DLQ | *Documented project decision* (`AGENTS.md` MVP exclusion) |
| **Session Management** | Short-lived in-memory JWT + rotating hashed `HttpOnly` refresh cookie | `localStorage` JWT or server-side sticky sessions | Survives reload, immune to XSS stealing refresh token, replay-family revocation | Requires CSRF/Origin checks & refresh mutex | Pure server-rendered apps (cookie sessions) or B2B M2M (API keys) | *Documented project decision* (P0-A) |
| **Coordination & Dependencies** | Backend-enforced locks & acyclic DAG | Frontend-only UI gating | Immune to concurrent tabs/direct API bypasses | Slightly higher transaction complexity | Read-only planning prototypes | *Documented project decision* |
| **Quality Decision Authority** | Human-exclusive (`QUALITY_INSPECTOR`) with advisory AI | Autonomous AI approval/rejection | Safety, accountability, legal defensibility, immune to hallucinations | Requires human inspector throughput | Low-risk high-volume tasks with validated calibrated models | *Documented project decision* |

---

## Appendix

### Appendix 1 — Expected Software Response

| Scenario | Trigger / Input | Expected Software Response | Verification Evidence & Status |
|---|---|---|---|
| **Role-Specific Landing** | Login as each of 5 roles | Zero-membership PA → `/platform-admin`; Project Admin → `Project Overview`; CS → `Schedule & Requests`; FE → `My Tasks`; QI → `Pending Inspections` | **PASS** — Live browser (`docs/guides/` Stages 1–19) & P3 tests |
| **Session Reload Persistence** | Browser refresh on deep link `/projects/:id/work-packages/:wpId` | Neutral `Restoring session` indicator → silent `POST /api/v1/auth/refresh` → stays on exact deep link | **PASS** — P0 report & browser verification |
| **Project Creation & Separation** | Platform Admin submits `+ Create Project` (self-assign unchecked) | `201`/success banner; `Active` project with `Admins: 1`, `Members: 1`; Platform Admin has no workspace open link | **PASS** — Live browser (`docs/guides/` Stage 1) |
| **Valid Work Reservation** | Non-overlapping slot on active zone with `COMPATIBLE` rule | Advisory clear preview → `CONFIRMED` reservation + `READY_TO_START` | **PASS** — Live browser (`docs/guides/` Stage 9) |
| **3D Conflict Rejection & Recovery** | Overlapping `INCOMPATIBLE` slot (`Road Cutting` ↔ `Road Restoration`) → submit → `Reserve Slot` alternative | Rejected booking kept as `REQUESTED`; `Reserve Slot` attaches `CONFIRMED` reservation to **same `work_package_id`** (no duplicate) | **PASS** — Live browser (`docs/guides/` Stage 10) & P0 tests |
| **Unconfigured Activity Rule** | Overlapping slot with missing rule pair | Fails closed with `ACTIVITY_RULE_UNCONFIGURED` | **PASS** — Code verified (`activity_compatibility_service.py`) & backend suite |
| **Mandatory Dependency Block & Unlock** | Add mandatory predecessor `WP-1 → WP-2`; later QI accepts `WP-1` | `WP-2` transitions `BLOCKED` (cannot start) → auto-unlocks to `READY_TO_START` when `WP-1` is `ACCEPTED` | **PASS** — Live browser (`docs/guides/` Stages 11 & 18) |
| **Evidence Upload & Lock** | Upload 3 mandatory JPEG/PNG photos → `Submit for Inspection` | Private SeaweedFS store, EXIF stripped, SHA-256 saved, `LOCKED SUBMISSION SNAPSHOT` (`UNDER_INSPECTION`) | **PASS** — Live browser (`docs/guides/` Stage 13) |
| **AI Advisory Screening** | Submission with `AI_INSPECTION_ENABLED=true` (Gemini) | Background `PENDING` → `COMPLETED` with `AI ADVISORY — NON-BINDING` findings; never modifies WP status | **PASS** — Live Gemini run (`docs/guides/` Stage 14); Cloudflare tested via mocks in AI-02 |
| **Human Rework & Resubmission** | QI selects `Request corrections` + reason → FE reopens → fresh Submission `#2` → QI accepts | `#1` preserved `SUPERSEDED`; `#2` locked & `ACCEPTED`; chronological decision history `(#1, #2)` | **PASS** — Live browser (`docs/guides/` Stages 16–17) |
| **Unauthorized Audit / Decision** | FE or CS calls `/audit` or inspection decision endpoint | Blocked server-side with HTTP `403` | **PASS** — Backend RBAC tests & `permissions.py` |
| **Archive Blocker Guard** | Click `Archive project` while open WP or confirmed reservation exists | Modal lists exact blockers; forced submit returns `409 PROJECT_HAS_ACTIVE_WORK` | **PASS** — Live browser (`docs/guides/` Stage 19) & P2 report |

### Appendix 2 — Performance Bounds

| Parameter / Metric | Category | Observed / Configured Value | Source |
|---|---|---|---|
| Max evidence upload size | Configured limit | `10,485,760` bytes (`10 MB`) | `config.py` / `.env.example` |
| Max image dimensions / pixels | Configured limit | `.env.example`: `12000×12000` / `40 MP`; Compose fallback: `4096×4096` / `16 MP` | `.env.example` / `docker-compose.yml` |
| AI derivative max size / dimension | Configured limit | `2,097,152` bytes (`2 MB`), `1536 px`, JPEG quality `88` | `config.py` |
| AI HTTP timeouts | Configured limit | `connect=5.0s`, `read=30.0s`, `write=10.0s`, `pool=5.0s` | `main.py` / `config.py` |
| AI max concurrency / retries | Configured limit | `AI_MAX_CONCURRENCY=2`, `AI_MAX_RETRIES=2` | `config.py` |
| Auth / invitation rate limits | Configured limit | Auth: `30 / 60s`; Invitations: `20 / 60s` | `config.py` / `rate_limiter.py` |
| Frontend AI polling interval | Configured limit | `2500ms` (only while `PENDING` runs exist) | `AIScreeningPanel.tsx` / `EvidenceChecklistPanel.tsx` |
| Access JWT / refresh cookie TTL | Configured limit | Access: `30 min` (`.env.example`); Refresh: `7 days` | `config.py` / `.env.example` |
| Presigned URL TTL | Configured limit | `300 s` | `config.py` |
| SMTP timeout / invite expiry | Configured limit | `10 s` / `72 hours` | `config.py` |
| Nginx max body size (prod option) | Configured limit | `12m` | `infrastructure/nginx/default.conf` |
| Backend full test suite | Measured (dev) | `199 passed` in `204.16s` (AI-02); `203 passed` (P1) | `AI-02` / `P1` reports |
| Frontend production build | Measured (dev) | `761ms` (AI-02), `675ms` (P1), `1.39s` (P2) | `AI-02` / `P1` / `P2` reports |
| Concurrent user capacity / P95 API latency | **Not measured** | **No load/stress benchmarks executed in this repository.** | Not verified |

### Appendix 3 — Identification of Critical Components

| Critical Component | Why Critical | Potential Failure Modes | Required Validation Focus | Business Consequence |
|---|---|---|---|---|
| `RefreshSessionService` & `AuthContext` | Protects every authenticated session | Replay race, CSRF bypass, stale cookie clearing | Multi-tab rotation, replay family revocation, `Origin` mismatch, reload deep-link | Account hijacking or forced logouts mid-operation |
| `permissions.py` & `AuthorizationService` | Enforces 5-role & contractor isolation | Missing dependency guard, cross-contractor leak | Negative `403` tests on every router & direct UUID tampering | Unauthorized approvals or data leakage |
| `locks.py` (`pg_advisory_xact_lock`) | Prevents race conditions & deadlocks | Out-of-order lock acquisition, missing lock on new writer | Parallel concurrent reservation & dependency writes | Double-booked zones or deadlocks |
| `WorkRequestService` (3D Conflict Engine) | Core product safety promise | Inverted interval check, SRID mismatch, rule bypassed | Boundary contact (`ST_Intersects`), unconfigured pair fail-closed, `REQUESTED` recovery | Two contractors collide physically on the same road |
| `DependencyService` | Enforces work sequence (`Cut → Cable → Restore`) | Cycle allowed, start permitted before `ACCEPTED` | Cycle DFS rejection, unlock strictly on `ACCEPTED` | Paving over unfinished underground utilities |
| `WorkZoneService` / `StaticZoneService` | Spatial truth foundation | Invalid self-intersecting polygon, mutated active geometry | SRID 4326 validity CHECKs, `trg_static_zones_immutable_boundary` | Corrupted conflict checks & audit disputes |
| `image_processor.py` & `seaweedfs_s3.py` | Evidence integrity & privacy | EXIF/GPS leak, path traversal, orphan objects, partial DB row | Corrupt bytes, wrong MIME, >10 MB, DB failure compensating delete | Lost proof or leaked private metadata |
| `AIInspectionService` & `factory.py` | Non-binding advisory boundary | Silent fallback, provider error shown as "clean", open DB tx during HTTP | Timeout/failure → `FAILED`, missing key fail-closed, independent provider switch | False confidence or connection pool exhaustion |
| `HumanInspectionService` | Exclusive legal/quality authority | Non-QI recording decision, missing rework reason, mutable accepted record | Non-QI `403`, blank reason `422`, supersession lineage check | Compromised QA sign-off integrity |
| `audit_events` & PostgreSQL triggers | Compliance & traceability | Accidental `UPDATE`/`DELETE`/`TRUNCATE`, secret leak in `details_json` | Trigger enforcement tests under runtime role, sanitizer checks | Loss of tamper-evident audit trail |
| Project Archival Guard | Protects open operational work | Archiving project with open packages or active reservations | `409 PROJECT_HAS_ACTIVE_WORK` tests | Stranded live field work in read-only state |

### Appendix 4 — Review Comments on Architectural POC

> **Note:** No formal external Virtusa/faculty POC review sign-off record exists in the repository. The summary below is an **internal technical validation summary** compiled from verified repository reports (`P0`–`P3`, `AI-01.11`, `AI-02`, and live `docs/guides/` browser walkthrough).

- **Validated Architectural Strengths:**
  - Clean modular monolith boundaries separating 16 FastAPI routers, 23 services, 19 repositories, 25 ORM tables, and 14 React feature modules.
  - Strong database-level integrity (65 CHECK constraints, 4 GiST indexes, 3 immutability triggers, separated DB roles).
  - Resolved P0 operational-continuity defects (`UX-E2E-001` rotating refresh sessions, `UX-E2E-002` `REQUESTED` slot recovery, `UX-E2E-003` polygon draw click-through).
  - Delivered P1–P3 UX hardening (wrapping mobile tabs, draft navigation guard, rework clarity, humanized enums, contractor form validation, completion KPI + archive blocker modal, login role guidance, PA filtering).
  - Verified AI-02 dual-provider architecture (`google-genai==3.11.0` Gemini Decision 2 + Cloudflare Clef-flash) with safe `false` defaults, strict non-binding framing, and live Gemini execution during the operator-manual browser walkthrough.
- **Test Evidence Recorded Across Recent Reports:**
  - Backend: `199 passed` (`AI-02`) / `203 passed` (`P1`), `ruff` clean, `mypy` clean (`145` files in P1/P2), `alembic check` clean (`4434a4cb32d8 (head)`).
  - Frontend: `41 test files / 200 tests passed` (`P2`), `CoordinationPage.test.tsx` timeout fix (`25/25 passed`), `tsc -b --noEmit` & `eslint` clean, Vite build green.
  - Live Browser: `18 / 19` stages executed end-to-end on `OMR Guide Demo` (`17` screenshots under `docs/guides/assets/`).
- **Outstanding Review Items Before Production/Formal Sign-Off:**
  1. Formal legal review of `react-leaflet` (`Hippocratic-2.1`), `psycopg` (`LGPL-3.0`), `PostGIS` (`GPL-2.0`), and external AI / CARTO ToS.
  2. Decide production AI provider tier & privacy policy (avoid free-tier retention on real worker/site imagery).
  3. Execute load/performance testing and establish SLA targets.
  4. Resolve minor residual UI polish items (raw status tokens/UUIDs in 4 banners, upload fallback alignment between `.env.example` and `docker-compose.yml`, mobile multi-cycle rework fold).

### Appendix 5 — Justification of Changes to Existing Architecture (Optional)

InfraPulse evolved iteratively from its initial `v1.0` technical architecture (`docs/ARCHITECTURE.md`) within the single modular monolith POC rather than replacing a prior production system:

| Area | Original Baseline (`docs/ARCHITECTURE.md` v1.0) | Evolved Live Architecture | Reason for Change | Architectural Impact |
|---|---|---|---|---|
| **Database Schema** | 18 tables, single `work_zones` table, no refresh sessions or platform governance | **25 live tables**, dual-mode `static_zones`, `auth_refresh_sessions`, `platform_roles` / `user_platform_roles`, `project_invitations`, `project_contractors`, `evidence_locations`, `evidence_geofence_checks` | Multi-project governance, session persistence, fixed municipal boundaries, contractor reuse, GPS geofence provenance | Additive Alembic migrations (`18` revisions); strong DB CHECK/trigger hardening |
| **AI Screening Subsystem** | Local CPU-only YOLOX-S ONNX (`backend/app/vision/`) | Provider-independent `backend/app/ai/` supporting Google Gemini Decision 2 (`v1beta`) & Cloudflare Clef-flash; `vision/` left empty (`VISION_ENABLED=false`) | Broader multi-criterion visual advisory checks without GPU hardware or local model training | Zero coupling to `EvidenceService`/`HumanInspectionService`; safe `false` defaults preserved |
| **Authentication Lifecycle** | In-memory JWT only (lost on page reload) | Rotating SHA-256 `HttpOnly` refresh cookies + family replay revocation + `token_version` (`P0-A`) | Fixed `UX-E2E-001` reload/deep-link logout defect without weakening XSS protection | Added `auth_refresh_sessions` + CSRF/Origin validation + frontend single-flight refresh |
| **Reservation Recovery** | Conflicting requests stranded as `REQUESTED` | Added `POST .../work-packages/{id}/reservation` + `ReserveExistingSlotDialog` (`P0-B`) | Fixed `UX-E2E-002` duplicate-package friction | Reuses shared conflict engine & locks `2001`→`2002` atomically |
| **Audit Immutability** | Application-level insert-only convention | Database-enforced `BEFORE UPDATE/DELETE` & `BEFORE TRUNCATE` triggers + separated `APP_DB_USER` grants | Hardened compliance integrity against direct runtime mutation | Enforced even if application code has a bug |

---

*End of Architecture Document — `InfraPulse-System-AD-1.0` (Draft). See [`INFRAPULSE-ARCHITECTURE-REVIEW-CHECKLIST.md`](./INFRAPULSE-ARCHITECTURE-REVIEW-CHECKLIST.md) for open confirmations and review items.*
