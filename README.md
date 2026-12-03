# InfraPulse

**Smart work-zone coordination and evidence-linked quality assurance for multi-contractor infrastructure projects.**

> **Project status:** Phase 1 / Week 1 / Day 1 — Foundation scaffold and development environment ready.  
> **Competition:** Virtusa Jatayu Season 6 — Use Case 2  
> **Team:** Tech Igniters (Harish Kumar S P, Akshaya S, Pooja S, Haresh S)

InfraPulse coordinates multiple contractors performing interdependent road-infrastructure works (`ROAD_CUTTING` → `UNDERGROUND_CABLE_INSTALLATION` → `ROAD_RESTORATION`) using geospatial work-zone boundaries, three-dimensional reservation conflict checks, task dependency enforcement, private photographic evidence storage, CPU-only AI pothole screening (advisory only), and authorised Quality Inspector acceptance.

> **Important scope note:** Only Phase 1 / Week 1 / Day 1 scaffolding (health endpoints, application shell, repository structure, and Docker Compose topology) is currently implemented. Domain tables, authentication/RBAC, map polygons, reservation conflicts, evidence uploads, and ONNX vision screening are scheduled across Phases 1–4 below.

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

## 5. Verification Commands

**Backend (repository root):**
```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
```

**Frontend (`frontend/`):**
```powershell
npm run typecheck
npm run lint
npm run build
npm test -- --run
```

---

## 6. Four-Week Delivery Roadmap

| Phase | Week | Planned Scope |
|---|---|---|
| **Phase 1** | **Week 1** | Foundation: repo/env setup, Docker Compose (PostGIS + SeaweedFS), DB schema/migrations, JWT/Argon2 auth, 4-role RBAC, project/contractor APIs, Leaflet + Geoman persisted work zones |
| **Phase 2** | **Week 2** | Coordination engine: activity compatibility, work packages, 3D PostGIS/UTC/activity conflict checks, advisory locking, task dependencies & readiness |
| **Phase 3** | **Week 3** | Evidence & inspection: execution states, validated image upload to SeaweedFS, checklist completeness, CPU-only YOLOX-S ONNX screening, human inspector decisions, rework loop, audit |
| **Phase 4** | **Week 4** | Integration & release: end-to-end hardening, security audit, automated tests, responsive UI polish, demo fixtures, measured evaluation, documentation |
