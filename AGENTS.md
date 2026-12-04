# InfraPulse — Agent Operating Instructions

## 1. Identity & Architecture

InfraPulse is a geospatial infrastructure work-zone coordination and evidence-linked QA platform for multi-contractor projects (`ROAD_CUTTING` → `UNDERGROUND_CABLE_INSTALLATION` → `ROAD_RESTORATION`, evidence, advisory AI pothole screening, Quality Inspector decision).

Three-layer modular monolith:
1. **Presentation:** React 19, TypeScript, Vite, Tailwind CSS v4, React Router, TanStack Query, Leaflet, React Leaflet, Leaflet-Geoman Free (`frontend/`).
2. **Business Services:** Python 3.13, FastAPI, Pydantic v2 (`backend/app/`).
3. **Data & Infrastructure:** PostgreSQL 17 + PostGIS, SQLAlchemy 2, GeoAlchemy2, Psycopg 3, Alembic (`backend/migrations/`), SeaweedFS S3 (Boto3), OpenCV + YOLOX-S ONNX (`CPUExecutionProvider` only), Docker Compose.

Read `@docs/PRD.md`, `@docs/ARCHITECTURE.md`, and `@DESIGN.md` before decisions. Where early illustrative doc summaries differ from implemented code (e.g., actual `/api/v1` routers or the 18-table schema), inspect the live models/routers as source of truth. Never invent absent file contents.

## 2. Git, Environment & Tooling Discipline

- **Branch & Git safety:** Work directly on `main`. Never create, switch, rename, or delete branches; never reset, clean, stash, or overwrite user work; never commit or push unless explicitly requested.
- **Secrets & `.env`:** Never read, print, expose, or edit `.env`, credentials, JWTs, password hashes, or private evidence URLs/bytes. Use `.env.example` only. Preserved Antigravity `PreToolUse` hooks block `.env`, `seaweedfs` path tokens, and destructive commands.
- **Runtime commands:** Run Python strictly via `backend/.venv/Scripts/python.exe` (never bare system `python`). Run CLI provisioning commands from `backend/` (or `PYTHONPATH=backend`) via `backend/.venv/Scripts/python.exe -m app.cli ...`.
- **DB connectivity & hygiene:** `resolve_database_url()` in `backend/app/db/session.py` maps Docker host `db` to `localhost` and `.env` credentials on host execution. Never leave fake/test projects, users, or domain rows in the `infrapulse` dev database; isolate tests with rolled-back transactions or explicit `finally` cleanup.
- **Containers:** Never run `docker compose down -v` or drop tables/volumes without explicit owner approval.

## 3. MVP Scope & Exclusions

In scope: project/contractor administration, work-zone polygons, work packages, symmetric activity compatibility, 3D spatial/time/activity conflict checks, task dependencies/readiness, evidence checklist/upload, private SeaweedFS storage, CPU-only pothole screening, human inspection, and append-only audit logs.

Out of scope (never add): microservices, Kubernetes, Redis, Celery, RabbitMQ, second DB, payments/invoicing, live GPS/worker tracking, native mobile apps, autonomous AI approvals, multi-class defect models, paid hosted AI APIs, GPU-only inference, chatbot, blockchain, or predictive scheduling. Never claim project accuracy from external model-card metrics.

## 4. Non-Negotiable Domain Invariants

1. **Backend RBAC:** Enforce auth, active membership, role, and contractor/engineer scope in PostgreSQL on every protected endpoint (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`). Never trust JWT role/project claims or UI gating.
2. **Geometry:** Persist only valid, non-empty `MultiPolygon` in SRID 4326 with PostGIS GiST indexes; validate on backend.
3. **3D Conflict Predicate:** Conflict holds iff (a) `ST_Intersects` (boundary contact counts), (b) half-open UTC interval overlap (`existing_start < requested_end AND requested_start < existing_end`), and (c) `activity_compatibility.rule = 'INCOMPATIBLE'`. Missing rules fail closed as `ACTIVITY_RULE_UNCONFIGURED`.
4. **Concurrency & Locking:** Conflict preview endpoints are advisory; revalidate inside a transaction under project-scoped `pg_advisory_xact_lock` (`backend/app/db/locks.py`).
5. **Dependencies:** Dependent packages may be planned/reserved, but cannot become `READY_TO_START` or `IN_PROGRESS` until every mandatory predecessor is `ACCEPTED`.
6. **Storage Separation:** Raw images stay in private SeaweedFS (`infrapulse-evidence`); PostgreSQL stores object keys, metadata, and SHA-256 only.
7. **AI / Human Separation:** `ai_findings` (advisory only) and `human_decisions` (`QUALITY_INSPECTOR` only) are strictly separate.
8. **Inference Failure != Clean:** `FAILED`, `PENDING`, or disabled vision must never render or resolve as "no defect detected" or QA acceptance.
9. **Append-Only Audit & UTC:** `audit_events` is insert-only with timezone-aware UTC timestamps (`occurred_at`), actor, role, entity, `request_id`, and safe details. Never compare naive timestamps.
10. **Backend State Machines:** Enforce project, zone, work-package, evidence, and inspection transitions server-side.

## 5. Migration & Test Integrity

- **Alembic:** Never edit previously applied revisions. Run from repo root with `-c backend/alembic.ini`. Inspect generated SQL, preserve `spatial_ref_sys`, keep dev DB forward-only, and run downgrade/upgrade round-trips only on disposable `infrapulse_migration_test`.
- **Tests:** Never weaken, skip, delete, or loosen tests or assertions to achieve a green run. Cover negative permissions, failure paths, transitions, and concurrency.

## 6. Phases & Standard Daily Workflow

Always state both phase and week:
- **Phase 1 — Week 1 (Foundation):** Repo, Compose, PostGIS, SeaweedFS, schema, auth/RBAC, projects/contractors, work-zone map.
- **Phase 2 — Week 2 (Coordination Engine):** Activities/compatibility, work packages, 3D reservation conflicts, locks, dependencies/readiness, conflict UI.
- **Phase 3 — Week 3 (Evidence & Inspection):** Execution states, upload validation, SeaweedFS, checklist, ONNX CPU screening, inspector decisions, rework, audit.
- **Phase 4 — Week 4 (Integration & Release):** Integration, error recovery, security audit, full tests, UI polish, demo seed, benchmarks, release rehearsal.

Never silently move features across phases or advance automatically across multiple days. Follow this 4-step workflow for each daily task:
1. **Reconnaissance & Planning:** Inspect actual code/models/routers/DB state using `@file` references; state Phase/Week, goal, files to change, and verification plan; **stop for approval before broad edits**.
2. **Implementation:** Deliver only the approved day's vertical slice; avoid unrelated refactors; add targeted tests for every new invariant/permission/failure path.
3. **Verification:** Run applicable quality gates; inspect `git diff` for regressions or weakened assertions.
4. **Closeout:** Invoke `@day-closeout`; report actual results without inventing checks, list blockers/limitations, and recommend the next task without starting it.

### Daily Prompt Contract (Keep Prompts Lean)
Future daily prompts need only: (1) Day & task objective, (2) `@file` references, (3) exact business rules, (4) acceptance criteria, and (5) task-specific checks. Standing rules, personas, repeated PRD summaries, and standard closeout checklists belong here and in `.agents/`, not in daily prompts.

## 7. Canonical Quality Gates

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

**Infrastructure & Browser (repository root):**
`docker compose config`, `docker compose up -d --build`, `docker compose ps`. Use Antigravity `/browser` for live UI walkthroughs when UI changes are in scope.

## 8. Definition of Done & Truthful Reporting

Report only commands, checks, counts, symbols, and file outputs directly observed after the final edit. Distinguish `PASS`, `FAIL`, and `NOT RUN`. A task is done only when acceptance criteria, permission/failure coverage, clean diffs, and relevant documentation updates pass without unapproved regressions.
