2
# InfraPulse

**Smart work-zone coordination and evidence-linked quality assurance for multi-contractor infrastructure projects.**

> **Project status:** Phase 3 / Week 3 / Day 18 complete (Day 15 CPU-only AI pothole screening deferred; Phase 4 / Week 4 upcoming).  
> **Competition:** Virtusa Jatayu Season 6 — Use Case 2  
> **Team:** Tech Igniters (Harish Kumar S P, Akshaya S, Pooja S, Haresh S)

InfraPulse coordinates multiple contractors performing interdependent road-infrastructure works (`ROAD_CUTTING` → `UNDERGROUND_CABLE_INSTALLATION` → `ROAD_RESTORATION`) using geospatial work-zone boundaries, three-dimensional reservation conflict checks, task dependency enforcement, private photographic evidence storage, CPU-only AI pothole screening (advisory only), and authorised Quality Inspector acceptance.

> **Current implementation scope:** Foundation (Phase 1), Coordination Engine & 3D Conflict/Dependency UI (Phase 2), and Execution, Private SeaweedFS Evidence Storage, Human Quality Inspection, Rework/Resubmission, and Append-Only Audit Trail & Inspection Timeline (Phase 3 Days 13–14 & 16–18) are implemented. Day 15 (YOLOX-S ONNX CPU screening) is currently deferred (`VISION_ENABLED=false`), and Phase 4 (full integration, benchmarks, UI polish, and release rehearsal) is pending.

---

## 1. Approved Technology Stack

| Layer | Technologies |
|---|---|
| Presentation | React 19, TypeScript, Vite, Tailwind CSS v4, React Router, TanStack Query, Leaflet, React Leaflet, Leaflet-Geoman Free |
| Business Services | Python 3.13, FastAPI, Pydantic v2, Pydantic Settings, SQLAlchemy 2, GeoAlchemy2, Psycopg 3, Alembic |
| Persistence & Storage | PostgreSQL 17 + PostGIS 3.5, SeaweedFS S3 API (via Boto3) |
| Computer Vision *(Phase 3)* | OpenCV, fine-tuned YOLOX-S pothole detector (ONNX), ONNX Runtime (`CPUExecutionProvider` only) |
| Infrastructure & Quality | Docker Compose, Pytest, HTTPX, Ruff, Mypy, Vitest, React Testing Library |

---

## 2. Repository Structure

```text
InfraPulse/
├── AGENTS.md                        # Global agent operating instructions
├── DESIGN.md                        # Swiss topographic / instrument design system
├── docs/
│   ├── PRD.md                       # Product requirements & acceptance criteria
│   └── ARCHITECTURE.md              # Technical boundaries, schema & API contracts
├── .agents/
│   ├── rules/                       # Domain, UI, vision/QA, and release audit rules
│   ├── skills/                      # postgis-migration, verify-end-to-end, ui-browser-audit
│   ├── agents/qa-verifier.md        # Read-only adversarial QA subagent
│   └── hooks.json                   # PreToolUse guard & PostToolUse quick lint
├── scripts/
│   └── agent_hooks/                 # guard_policy.py, quick_lint.py
├── frontend/
│   └── src/
│       ├── app/                     # App root, providers, router & smoke tests
│       ├── components/{ui,layout,maps}/
│       ├── features/                # Domain UI modules (Phases 1–3)
│       ├── services/
│       ├── hooks/
│       ├── types/
│       └── routes/
├── backend/
│   ├── app/
│   │   ├── api/v1/{routers/,dependencies.py,error_handlers.py}
│   │   ├── services/                # Business rules & transaction orchestration
│   │   ├── repositories/            # Database persistence queries
│   │   ├── models/                  # SQLAlchemy + GeoAlchemy2 ORM models
│   │   ├── schemas/                 # Pydantic DTOs
│   │   ├── vision/                  # ONNX CPU screening adapter (Phase 3)
│   │   ├── storage/                 # Private SeaweedFS S3 adapter (Phase 3)
│   │   ├── core/                    # Config, security, permissions, logging
│   │   ├── db/                      # Engine, session, declarative Base
│   │   └── main.py                  # FastAPI entry point (/health + /api/v1)
│   ├── migrations/                  # Alembic environment & revisions
│   ├── tests/                       # Pytest + HTTPX suite
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── requirements.in / requirements.txt
│   └── requirements-dev.in / requirements-dev.txt
├── infrastructure/
│   └── docker/                      # backend.Dockerfile, frontend.Dockerfile
├── models/                          # Local ONNX model artefacts (git-ignored)
├── .env.example
├── .gitignore
└── docker-compose.yml
```

---

## 3. Local Development Setup

### Prerequisites
- **Windows 11** (or compatible Linux/macOS host)
- **Python 3.13** (`py -3.13 --version`)
- **Node.js 24+** and **npm**
- **Docker Desktop** with Docker Compose v2+ (daemon running for Day 2+ infrastructure)

### Environment File (`.env`)
Copy `.env.example` to `.env` manually and replace placeholder passwords/secrets before starting services:

```powershell
Copy-Item .env.example .env
```

Never commit `.env`, private keys, or model credentials to Git.

### Backend Setup (Python 3.13)

```powershell
py -3.13 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install --upgrade pip
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
```

Run the backend API locally (from `backend/`):

```powershell
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

### Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

---

## 4. Docker Compose Topology

`docker-compose.yml` orchestrates four services for the local POC:
- `db`: `postgis/postgis:17-3.5` with persistent `postgres_data` volume.
- `seaweedfs`: `chrislusf/seaweedfs:4.56` running single-node master/volume/filer/S3 gateway with authenticated identities generated at startup from environment variables and persistent `seaweedfs_data` volume (local POC topology, not production HA).
- `backend`: FastAPI app built from `infrastructure/docker/backend.Dockerfile`.
- `frontend`: Vite dev server built from `infrastructure/docker/frontend.Dockerfile`.

Validate and start services (ensure Docker Desktop is running):

```powershell
docker compose --env-file .env.example config
docker compose up -d --build
docker compose ps
```

Stop services without deleting persistent volumes:

```powershell
docker compose down
```

---

## 5. Manual Run & End-to-End Testing Guide

Use this checklist to start the full stack and manually verify every feature in the browser.

### Step 1: Prepare `.env`, Python `.venv`, Start Services & Initialize DB / Storage

> **Port tip:** Choose **one** runtime mode so ports `8000` and `5173` do not conflict:
> - **Docker mode (recommended below):** runs `db`, `seaweedfs`, `backend`, and `frontend` in containers (`docker compose up -d --build`).
> - **Host-dev mode:** run `docker compose up -d db seaweedfs` only, then start `uvicorn` and `npm run dev` from Section 3 on the host.

From the repository root:

```powershell
# 0. First-time setup (skip if .env and backend/.venv already exist)
# Copy-Item .env.example .env   # then replace placeholder secrets in .env
# py -3.13 -m venv backend/.venv
# backend/.venv/Scripts/python.exe -m pip install --upgrade pip
# backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt

# 1. Start PostgreSQL/PostGIS and SeaweedFS first, then provision separated DB roles idempotently
docker compose up -d db seaweedfs
$env:PYTHONPATH='backend'; backend/.venv/Scripts/python.exe backend/scripts/provision_db_roles.py

# 2. Apply all Alembic database migrations (runs via MIGRATOR_DB_* and seeds reference data)
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current

# 3. Build & start Backend API and Frontend Vite server, then initialize private S3 storage
docker compose up -d --build
docker compose ps
Push-Location backend
.\.venv\Scripts\python.exe -m app.cli init-storage
Pop-Location
```

### Step 2: Verify Service Endpoints

Open or check the running endpoints:
- **Frontend App:** `http://localhost:5173`
- **Backend Liveness:** `http://localhost:8000/health` and `http://localhost:8000/api/v1/health` (returns `status: "ok"`, `vision_enabled: false`)
- **Interactive API Docs (Swagger):** `http://localhost:8000/api/v1/docs`

### Step 3: Provision Users & a Project via CLI

InfraPulse has no open self-registration; accounts and project roles are provisioned via the controlled CLI from `backend/`.

#### Option 1 — One-Command Development Demo Seeder (Recommended for Local Dev)

The `seed-demo` command is strictly guarded (`APP_ENV=development` and `DEMO_SEED_ENABLED=true` required; refused in `staging`, `production`, or `test`) and idempotently provisions the 4 project-role users, 1 project, 2 contractors, compatibility rules, 2 `ACTIVE` work zones, 3 sample work packages, reservations, and 1 dependency without overwriting modified data. When `DEMO_PLATFORM_ADMIN_PASSWORD` is also configured (or via `seed-demo-platform-admin`), it idempotently provisions the dedicated 5th development demo `PLATFORM_ADMINISTRATOR` account without disturbing existing administrators or bypassing the one-time `bootstrap-platform-admin` lock.

1. Set the demo configuration in your Git-ignored `.env` (using your own 12–128 character passwords):
   ```ini
   DEMO_SEED_ENABLED=true
   DEMO_ADMIN_PASSWORD=<12-to-128-char-password>
   DEMO_SUPERVISOR_PASSWORD=<12-to-128-char-password>
   DEMO_ENGINEER_PASSWORD=<12-to-128-char-password>
   DEMO_INSPECTOR_PASSWORD=<12-to-128-char-password>
   DEMO_PLATFORM_ADMIN_PASSWORD=<12-to-128-char-password>
   ```
2. Preview changes first (makes zero database writes), then apply from the repository root:
   ```powershell
   # Preview without modifying the database
   Push-Location backend; .\.venv\Scripts\python.exe -m app.cli seed-demo --dry-run; Pop-Location

   # Provision (safe to rerun idempotently; reuses existing matching records without overwriting passwords)
   Push-Location backend; .\.venv\Scripts\python.exe -m app.cli seed-demo; Pop-Location

   # Or provision/verify only the dedicated demo PLATFORM_ADMINISTRATOR account (development-only)
   Push-Location backend; .\.venv\Scripts\python.exe -m app.cli seed-demo-platform-admin; Pop-Location
   ```
3. Open `http://localhost:5173/login` in **separate browser tabs** (sessions are stored in React memory per tab) and sign in using the password you set in `.env`:
   - `admin@infrapulse.example.com` → `PROJECT_ADMINISTRATOR`
   - `supervisor@infrapulse.example.com` → `CONTRACTOR_SUPERVISOR` (`Alpha Civil Works`)
   - `engineer@infrapulse.example.com` → `FIELD_ENGINEER` (`Alpha Civil Works`, assigned to the ready demo work packages)
   - `inspector@infrapulse.example.com` → `QUALITY_INSPECTOR`
   - `platformadmin@infrapulse.example.com` → `PLATFORM_ADMINISTRATOR` (installation-wide `/platform-admin`; local dev demo credential `123456789012345` when provisioned for local demo, disabled outside `APP_ENV=development` and `DEMO_SEED_ENABLED=true`)
4. **Disable demo seeding** at any time (or before any non-dev run) by setting `DEMO_SEED_ENABLED=false` in `.env` (the default in `.env.example`).

#### Option 2 — Manual CLI Provisioning

```powershell
cd backend

# Create users interactively (repeat for Admin, Contractor Supervisor, Field Engineer, Quality Inspector)
.\.venv\Scripts\python.exe -m app.cli create-user

# Create a project and assign the initial PROJECT_ADMINISTRATOR
.\.venv\Scripts\python.exe -m app.cli create-project --name "Metro Corridor Phase 1" --admin-email admin@example.com

# Assign additional project roles (use the project UUID printed above; contractor-scoped roles need --contractor-id after creating contractors in the UI)
.\.venv\Scripts\python.exe -m app.cli assign-project-role --project-id <PROJECT_UUID> --email inspector@example.com --role QUALITY_INSPECTOR
.\.venv\Scripts\python.exe -m app.cli assign-project-role --project-id <PROJECT_UUID> --email supervisor@example.com --role CONTRACTOR_SUPERVISOR --contractor-id <CONTRACTOR_UUID>
.\.venv\Scripts\python.exe -m app.cli assign-project-role --project-id <PROJECT_UUID> --email engineer@example.com --role FIELD_ENGINEER --contractor-id <CONTRACTOR_UUID>

cd ..
```

### Step 4: Manual Browser Walkthrough (`http://localhost:5173`)

1. **Login & RBAC (`/login`, `/profile`):**
   - Sign in as `PROJECT_ADMINISTRATOR` and verify `/profile` shows your active session and project membership.
2. **Contractors & Members (`/projects/:projectId/contractors`, `/projects/:projectId/members`):**
   - Create one or more contractors, then assign `CONTRACTOR_SUPERVISOR` / `FIELD_ENGINEER` (with contractor) and `QUALITY_INSPECTOR` (without contractor) via CLI or the Members UI.
3. **Geospatial Work Zones (`/projects/:projectId/work-zones`):**
   - Draw a work-zone polygon on the Leaflet + Geoman map, save it (persisted as SRID 4326 `MultiPolygon`), and transition its status to `ACTIVE`.
4. **Coordination, Conflicts & Dependencies (`/projects/:projectId/coordination`):**
   - Create two work packages with overlapping zone + time + `INCOMPATIBLE` activities (`ROAD_CUTTING` vs `ROAD_RESTORATION`) and verify conflict detection blocks the conflicting reservation with an explanation.
   - Add a mandatory dependency (`ROAD_CUTTING` -> `UNDERGROUND_CABLE_INSTALLATION`) and verify the successor remains blocked until the predecessor is `ACCEPTED`.
5. **Execution & Evidence Upload (as `FIELD_ENGINEER`):**
   - Sign in as the assigned `FIELD_ENGINEER`, transition the ready work package `READY_TO_START` -> `IN_PROGRESS` -> `EVIDENCE_PENDING`.
   - Upload valid JPEG/PNG photos for all mandatory checklist items (stored privately in SeaweedFS with SHA-256 checksums) and submit for inspection (`UNDER_INSPECTION`).
6. **Human Inspection & Rework Loop (as `QUALITY_INSPECTOR` -> `FIELD_ENGINEER` -> `QUALITY_INSPECTOR`):**
   - Sign in as `QUALITY_INSPECTOR`, review the checklist/images, and record `REWORK_REQUIRED` with comments.
   - Sign back in as `FIELD_ENGINEER`, reopen for rework (`REWORK_REQUIRED` -> `EVIDENCE_PENDING`), upload fresh evidence, and resubmit (`UNDER_INSPECTION`).
   - Sign in as `QUALITY_INSPECTOR` and record `ACCEPTED`; verify any dependent successor work package automatically becomes `READY_TO_START`.
7. **Audit Trail & Inspection Timeline (`/projects/:projectId/audit`):**
   - As `PROJECT_ADMINISTRATOR` or `QUALITY_INSPECTOR`, open `/projects/:projectId/audit` and verify `AUDIT HISTORY — APPEND ONLY`, filters (`Work Package`, `Action`, `Actor`, `Submission ID`, IST `Asia/Kolkata` calendar date range converted to inclusive UTC bounds), and `Inspection Timeline (Read-Only)` inside the coordination inspection panel.
   - Note: All database timestamps remain UTC and API payloads serialize explicit UTC (`Z` / `+00:00`), while UI displays and schedules convert to `Asia/Kolkata` (IST) and initial empty maps center on Chennai (`13.0827`, `80.2707`, zoom `12`).
   - As `FIELD_ENGINEER` or `CONTRACTOR_SUPERVISOR`, navigate directly to `/projects/:projectId/audit` and confirm access is blocked with `403`.

### Step 5: Stop Containers When Done

```powershell
# Stops containers while keeping postgres_data and seaweedfs_data volumes intact
docker compose down
```

---

## 6. Automated Verification Commands

**Backend (repository root):**
```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
```

**Frontend (`frontend/`):**
```powershell
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

---

## 7. Four-Week Delivery Roadmap

| Phase | Week | Status & Scope |
|---|---|---|
| **Phase 1** | **Week 1** | **Complete** — Foundation: repo/env setup, Docker Compose (PostGIS + SeaweedFS), DB schema/migrations, JWT/Argon2 auth, 4-role RBAC, project/contractor APIs, Leaflet + Geoman persisted work zones |
| **Phase 2** | **Week 2** | **Complete** — Coordination engine: activity compatibility, work packages, 3D PostGIS/UTC/activity conflict checks, advisory locking, task dependencies & readiness |
| **Phase 3** | **Week 3** | **Days 13–14 & 16–18 Complete; Day 15 Deferred** — Evidence & inspection: execution states, validated image upload to SeaweedFS, checklist completeness, human inspector decisions, rework loop, append-only audit trail & timeline *(CPU-only YOLOX-S ONNX screening deferred)* |
| **Phase 4** | **Week 4** | **Pending** — Integration & release: end-to-end hardening, security audit, automated tests, responsive UI polish, demo fixtures, measured evaluation, documentation & rehearsal |
