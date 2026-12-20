# InfraPulse

**Smart work-zone coordination, geospatial conflict prevention, and evidence-linked quality assurance for multi-contractor infrastructure projects.**

> **Competition:** Virtusa Jatayu Season 6 — Use Case 2  
> **Team:** Tech Igniters (Harish Kumar S P, Akshaya S, Pooja S, Haresh S)  
> **Branch:** `main` · **Database Schema Head:** `2d9ef637df79` (PostgreSQL 17.5 + PostGIS 3.5, 25 tables, 4 GiST spatial indexes)

---

## 1. The Problem

Urban road-infrastructure corridors routinely involve multiple independent contractors performing interdependent activities such as road cutting, underground cable installation, and road restoration. Without a shared geospatial and temporal coordination layer:

- Contractors overlap on the same road stretch during incompatible activities, causing rework, safety hazards, and traffic disruption.
- Successor works start before prerequisite works are inspected and accepted.
- Inspection photos are scattered across messaging apps without integrity verification, location provenance, or traceable human approval.
- Project administrators lack a reliable, append-only audit trail tying work zones, reservations, evidence, and inspection decisions together.

## 2. The InfraPulse Solution

InfraPulse is a three-layer modular monolith that coordinates the complete lifecycle from project provisioning through accepted handover:

1. **Project & Contractor Governance:** Installation-wide platform provisioning (`PLATFORM_ADMINISTRATOR`), project-scoped memberships, contractor associations, and onboarding invitations.
2. **Geospatial Work Zones (Dual-Mode):** Supports both **Dynamic Zones** (`DRAFT` → `ACTIVE` → `SUSPENDED` / `ARCHIVED`) and boundary-immutable **Static Zones**, stored as validated SRID 4326 `MultiPolygon` geometries with PostGIS GiST indexes, spatial relationship analysis, and proximity/buffer analysis.
3. **3D Conflict & Dependency Engine:** Checks (a) PostGIS `ST_Intersects` (boundary contact counts), (b) half-open UTC time-interval overlap, and (c) symmetric `activity_compatibility` rules (`INCOMPATIBLE` blocks; missing rules fail closed). Revalidates atomically under project-scoped `pg_advisory_xact_lock`. Mandatory predecessor edges keep successor packages blocked until every prerequisite is `ACCEPTED`.
4. **Execution & Private Evidence Integrity:** Enforces server-side work-package transitions, mandatory configurable evidence checklists, JPEG/PNG image validation, private SeaweedFS S3 storage (`infrapulse-evidence`), SHA-256 checksums, capture-location provenance, and advisory PostGIS geofence evaluation.
5. **Advisory AI Visual Screening & Explanations (Optional, Disabled by Default):** Dual-chain architecture combining Chain A decision classifiers (`@cf/cloudflare/clef-flash` / `gemini-decision-2`) with optional Chain B multimodal generative visual explanations (`gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` → `gemini-3.8-flash`), quota-aware failover, and strict failure isolation. AI is **strictly advisory** and never accepts or rejects work.
6. **Human QA, Rework & Append-Only Audit Trail:** Only an authorised `QUALITY_INSPECTOR` records `ACCEPTED` or `REWORK_REQUIRED`. Rework opens a fresh evidence submission cycle while keeping prior submissions immutable. All key events append to a trigger-hardened insert-only `audit_events` log.

---

## 3. Roles & Responsibilities

| Role | Scope | Key Responsibilities |
|---|---|---|
| `PLATFORM_ADMINISTRATOR` | Installation-wide (`user_platform_roles`) | Create and archive projects, assign/invite `PROJECT_ADMINISTRATOR` users, manage platform admins, inspect installation-wide audit events. |
| `PROJECT_ADMINISTRATOR` | Project-scoped (`user_project_roles`) | Manage project metadata, zone mode (`DYNAMIC` ↔ `STATIC`), contractors, memberships, work zones, activity compatibility, evidence checklists, dependencies, engineer assignment, reservation cancellation, geofence re-evaluation, and project audit trail. |
| `CONTRACTOR_SUPERVISOR` | Project + contractor-scoped | Submit work-package requests, preview/reserve non-conflicting slots, cancel own contractor's eligible reservations, assign/reassign `FIELD_ENGINEER` users within their contractor. |
| `FIELD_ENGINEER` | Project + contractor + assigned work package | Start ready packages, mark work ready for evidence, upload mandatory photographs, submit complete checklists for inspection, reopen `REWORK_REQUIRED` packages for resubmission. |
| `QUALITY_INSPECTOR` | Project-scoped | Inspect original private evidence, review optional advisory AI screening, re-evaluate geofences, view audit trail, and record binding `ACCEPTED` or `REWORK_REQUIRED` decisions. |

Authorization is always enforced on the backend against PostgreSQL state — never by JWT role claims or frontend visibility alone.

---

## 4. Technology Stack (Verified)

| Layer | Technologies & Verified Versions |
|---|---|
| **Presentation** (`frontend/`) | React `19.3.1`, TypeScript `~6.0.3`, Vite `8.4.0`, Tailwind CSS `4.3.5`, React Router DOM `7.18.7`, TanStack Query `5.108.4`, Leaflet `1.9.4`, React Leaflet `5.0.0`, `@geoman-io/leaflet-geoman-free` `2.20.8`, Vitest `5.1.2`, React Testing Library `16.3.3`, ESLint `10.15.0`, `axe-core` `4.14.1` |
| **Business Services** (`backend/`) | Python `3.13` (`>=3.13,<3.14`; Docker: `python:3.13.18-slim`), FastAPI `0.165.1`, Pydantic `2.14.4`, Pydantic Settings `2.16.4`, SQLAlchemy `2.1.9`, GeoAlchemy2 `0.21.0`, Psycopg `3.3.9`, Alembic `1.20.1`, Boto3 `1.44.18`, Pillow `12.3.0`, PyJWT `2.15.1`, `pwdlib` `0.4.2` + `argon2-cffi` `25.1.0`, HTTPX `0.29.0`, `google-genai` `3.11.0`, Uvicorn `0.55.0` |
| **Data & Storage** | PostgreSQL `17.5` + PostGIS `3.5` (`postgis/postgis:17-3.5`), SeaweedFS `4.56` (`chrislusf/seaweedfs:4.56`) single-node S3-compatible private bucket |
| **Infrastructure & QA** | Docker Compose, Node.js `24.23.0-alpine` (Docker frontend image), Pytest `9.2.0`, Ruff `0.17.6`, Mypy `1.20.2` |

> **Note on local ONNX vision:** The legacy `VISION_ENABLED` settings block (`yolox-s-pothole` / `CPUExecutionProvider`) remains disabled (`false`). Neither `onnxruntime` nor `opencv-python` is currently installed in `backend/requirements.txt`. Cloud AI inspection (`AI_INSPECTION_ENABLED`) and generative explanations (`AI_EXPLANATIONS_ENABLED`) also default to `false`.

---

## 5. Architecture Overview

```mermaid
flowchart TB
    subgraph Client["Presentation Layer (React 19 + Vite :5173)"]
        UI["Role-Aware Dashboards & Coordination Hub"]
        MAP["Leaflet + Geoman Work-Zone & Evidence Maps"]
        INSP["Inspection Workspace & Advisory AI Panel"]
    end

    subgraph API["Business Services Layer (FastAPI :8000)"]
        ROUTERS["/api/v1 Routers (16 modules, 76 paths / 92 ops)"]
        AUTH["JWT + HttpOnly Refresh Cookie + PostgreSQL RBAC"]
        SVC["Domain Services (Coordination, Locks, Evidence, QA, Audit)"]
        AI["Optional Dual-Chain AI Orchestrator<br/>(Chain A: Classifiers · Chain B: Explanations)"]
    end

    subgraph Data["Data & Infrastructure Layer"]
        PG[("PostgreSQL 17.5 + PostGIS 3.5<br/>25 tables · 4 GiST indexes · pg_advisory_xact_lock")]
        S3[("SeaweedFS 4.56 S3 API (:8333)<br/>Private Bucket: infrapulse-evidence")]
        EXT["Optional External AI APIs<br/>(Cloudflare Workers AI / Google Gemini)"]
    end

    UI & MAP & INSP -->|"Same-origin /api/v1 proxy"| ROUTERS
    ROUTERS --> AUTH --> SVC
    SVC --> PG
    SVC --> S3
    SVC -.->|"Disabled by default"| AI
    AI -.->|"EXIF-stripped bytes only"| EXT
```

### High-Level Work-Package Workflow

```mermaid
flowchart LR
    REQ["REQUESTED"] -->|"Non-conflicting 3D reservation"| RES["RESERVED / BLOCKED"]
    RES -->|"All mandatory predecessors ACCEPTED"| RDY["READY_TO_START"]
    RDY -->|"Assigned FE starts"| IP["IN_PROGRESS"]
    IP -->|"Work complete"| EP["EVIDENCE_PENDING"]
    EP -->|"Complete checklist + private photos"| UI["UNDER_INSPECTION"]
    UI -->|"Optional advisory AI screening"| UI
    UI -->|"QI: ACCEPTED"| ACC["ACCEPTED"]
    UI -->|"QI: REWORK_REQUIRED"| RW["REWORK_REQUIRED"]
    RW -->|"FE reopens fresh cycle"| EP
    RES -.->|"Eligible cancel"| CAN["CANCELLED"]
```

---

## 6. Repository Structure

```text
InfraPulse/
├── AGENTS.md                        # Repository engineering & safety rules
├── DESIGN.md                        # Visual design system
├── docker-compose.yml               # Local 4-service POC topology (db, seaweedfs, backend, frontend)
├── .env.example                     # Safe environment variable template (no real secrets)
├── backend/
│   ├── app/
│   │   ├── api/v1/routers/          # 16 FastAPI router modules mounted under /api/v1
│   │   ├── ai/                      # Optional Chain A/B providers, quota routing, circuit breaker
│   │   ├── core/                    # Config, security, RBAC permissions, logging, rate limiter, timezone
│   │   ├── db/                      # Engine/session resolution & pg_advisory_xact_lock helpers
│   │   ├── models/                  # 25 SQLAlchemy 2 + GeoAlchemy2 ORM tables
│   │   ├── repositories/            # Persistence query layer
│   │   ├── schemas/                 # Pydantic v2 DTOs (158 OpenAPI schemas)
│   │   ├── services/                # Business workflows & transaction orchestration
│   │   ├── storage/                 # Private SeaweedFS S3 client (Boto3)
│   │   ├── cli.py                   # Controlled admin/demo/storage CLI (7 commands)
│   │   └── main.py                  # FastAPI entry point (/health + /api/v1)
│   ├── migrations/                  # 19 Alembic revisions (base d0cbec7f6c49 -> head 2d9ef637df79)
│   ├── scripts/                     # provision_db_roles.py, ai_01_11_dual_provider_evaluation.py
│   ├── tests/                       # 35 Pytest + HTTPX test modules (isolated *_test DB)
│   ├── alembic.ini
│   ├── pyproject.toml               # Pytest, Ruff, Mypy configuration
│   ├── requirements.txt             # Pinned runtime deps (incl. google-genai==3.11.0)
│   └── requirements-dev.txt         # Pinned dev deps (see Testing Guide note on google-genai)
├── frontend/
│   ├── src/
│   │   ├── app/                     # App root, React Router routes, QueryClient
│   │   ├── components/{layout,maps,ui}/
│   │   ├── config/                  # Map & timezone configuration
│   │   ├── features/                # Domain pages & panels (dashboard, coordination, zones, etc.)
│   │   ├── hooks/
│   │   ├── routes/                  # ProtectedRoute guard
│   │   ├── services/                # Typed API clients (same-origin /api/v1)
│   │   ├── types/
│   │   └── utils/
│   ├── package.json
│   └── vite.config.ts               # Dev server + /api/v1 proxy
├── infrastructure/docker/           # backend.Dockerfile, frontend.Dockerfile
└── docs/
    ├── PRD.md                       # Product requirements
    ├── ARCHITECTURE.md              # Architecture & boundaries
    ├── KNOWN-LIMITATIONS.md         # Honest operational & model limitations
    ├── CODE-DOCUMENTATION-IMPLEMENTATION-REPORT.md
    ├── api/API-REFERENCE.md         # Complete verified FastAPI endpoint reference
    ├── database/DATABASE-GUIDE.md   # Schema, ERD, roles, PostGIS & migration guide
    ├── development/
    │   ├── LOCAL-SETUP.md           # Step-by-step developer setup & troubleshooting
    │   └── ENVIRONMENT-CONFIGURATION.md
    ├── testing/TESTING-GUIDE.md     # Backend, frontend & integration QA commands
    ├── guides/INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.pdf
    ├── ai/                          # AI-01 through AI-03 evaluation & implementation reports
    ├── security/                    # Audit immutability hardening report
    └── ux/                          # Role-based dashboard & P0–P3 UX reports
```

---

## 7. Quick Start (Docker Compose)

**Prerequisites:** Git, Docker Desktop (with Compose v2), Python 3.13 (for running host-side role provisioning, Alembic migrations, CLI commands, and backend tests), and Node.js 24+ (for frontend checks/dev).

From the repository root (PowerShell):

```powershell
# 1. Create your local .env from the template and replace placeholder secrets
Copy-Item .env.example .env

# 2. Create the backend Python 3.13 virtual environment (once)
py -3.13 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install --upgrade pip
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt

# 3. Start PostgreSQL/PostGIS and SeaweedFS, provision least-privilege DB roles, migrate
docker compose up -d db seaweedfs
$env:PYTHONPATH='backend'; backend/.venv/Scripts/python.exe backend/scripts/provision_db_roles.py
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head

# 4. Build and start the full stack, then initialize the private evidence bucket
docker compose up -d --build
docker compose ps
Push-Location backend; .\.venv\Scripts\python.exe -m app.cli init-storage; Pop-Location
```

Verify the running stack:
- **Frontend:** `http://localhost:5173`
- **Root / API Health:** `http://localhost:8000/health` and `http://localhost:8000/api/v1/health`
- **Swagger UI (non-production):** `http://localhost:8000/api/v1/docs`
- **ReDoc (non-production):** `http://localhost:8000/api/v1/redoc`

For user provisioning, demo seeding (`seed-demo`), Linux/macOS equivalents, and troubleshooting, see [LOCAL-SETUP.md](docs/development/LOCAL-SETUP.md).

---

## 8. Documentation Map

| Guide | Purpose |
|---|---|
| [LOCAL-SETUP.md](docs/development/LOCAL-SETUP.md) | Prerequisites, Docker vs. host-dev setup, CLI provisioning, troubleshooting |
| [ENVIRONMENT-CONFIGURATION.md](docs/development/ENVIRONMENT-CONFIGURATION.md) | Complete reference of all backend, Docker, DB, storage, AI, SMTP, and Vite variables |
| [API-REFERENCE.md](docs/api/API-REFERENCE.md) | Verified inventory of all 76 paths / 92 FastAPI operations, RBAC rules, error envelope |
| [DATABASE-GUIDE.md](docs/database/DATABASE-GUIDE.md) | PostgreSQL/PostGIS schema (25 tables), Mermaid ERD, separated DB roles, 19-revision Alembic chain |
| [TESTING-GUIDE.md](docs/testing/TESTING-GUIDE.md) | Backend, frontend, static analysis, migration, and integration verification commands |
| [KNOWN-LIMITATIONS.md](docs/KNOWN-LIMITATIONS.md) | AI, visual inspection, geofencing, evidence authenticity, DB/deployment, and testing caveats |
| [CODE-DOCUMENTATION-IMPLEMENTATION-REPORT.md](docs/CODE-DOCUMENTATION-IMPLEMENTATION-REPORT.md) | Verification report, inconsistencies found, executed checks, and completion matrix |
| [User Guide & Demo Manual (PDF)](docs/guides/INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.pdf) | Full 19-stage end-to-end operator walkthrough (not duplicated here) |
| [PRD.md](docs/PRD.md) · [ARCHITECTURE.md](docs/ARCHITECTURE.md) · [DESIGN.md](DESIGN.md) | Product requirements, architectural boundaries, and visual design system |
| [AI-03 Report](docs/ai/AI-03-MULTIMODEL-QUOTA-AWARE-VISION-EXPLANATION-IMPLEMENTATION-REPORT.md) | Dual-chain AI routing, quota scoping, prompt v2 semantics, and live smoke-test notes |
| [Audit Immutability Hardening](docs/security/AUDIT_IMMUTABILITY_HARDENING.md) | Database trigger & least-privilege hardening for `audit_events` |

---

## 9. Security & AI Governance Highlights

- **Zero open self-registration:** Accounts are created via controlled CLI or single-use `PROJECT_ADMINISTRATOR` onboarding invitations.
- **Separated database privileges:** Runtime FastAPI connects as `APP_DB_USER` (`NOSUPERUSER`, `NOINHERIT`, insert/select-only on `audit_events`). Alembic runs as `MIGRATOR_DB_USER` via `SET LOCAL ROLE infrapulse_owner`.
- **Private evidence storage:** Photographs remain in private SeaweedFS (`infrapulse-evidence`) and are streamed only through RBAC-checked backend endpoints after SHA-256 verification.
- **Secrets hygiene:** Never commit `.env`, API tokens, JWT secrets, or real credentials. Cloud AI keys are backend-only (never exposed in `VITE_*` browser bundles).
- **Advisory AI only:** AI screening and generative explanations default to `false`, never alter `work_packages.status` or `human_decisions`, and frame generated narratives as tentative visual interpretations — not verified site facts or classifier reasoning.

---

## 10. Project Status & Known Limitations

InfraPulse has completed its core multi-role platform, dual-mode GIS work-zone coordination, 3D conflict/dependency engine, private evidence storage & geofencing, human QA/rework lifecycle, append-only audit trail, role-based dashboards, and optional AI-03 dual-chain screening & explanation architecture.

Key caveats (full list in [KNOWN-LIMITATIONS.md](docs/KNOWN-LIMITATIONS.md)):
- Local Docker Compose topology uses single-node SeaweedFS and Vite dev server (POC topology, not production HA).
- AI circuit-breaker and local RPM/TPM/RPD usage budgets are process-local (independent per worker in multi-worker deployments).
- AI provider confidence values are uncalibrated scores, not measured engineering accuracy.
- `gemini-3.1-flash-lite` is retained only as a temporary fallback (scheduled shutdown **May 7, 2027**).
- `VISION_ENABLED` (legacy local ONNX placeholder) remains disabled and unpopulated; cloud AI screening is controlled independently by `AI_INSPECTION_ENABLED` and `AI_EXPLANATIONS_ENABLED`.
