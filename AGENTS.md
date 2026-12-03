# InfraPulse — Agent Operating Instructions

## 1. Project identity

InfraPulse is a geospatial infrastructure work-zone coordination and evidence-linked quality-assurance platform for multi-contractor projects. The MVP workflow covers road cutting, underground utility installation, road restoration, photographic evidence, AI-assisted pothole screening, and authorised human inspection.

Architecture: a **three-layer modular monolith**:
1. Presentation: React + TypeScript + Vite.
2. Business services: Python 3.13 + FastAPI, organised into bounded modules.
3. Data/infrastructure: PostgreSQL + PostGIS and SeaweedFS S3-compatible object storage, orchestrated locally with Docker Compose.

Read these sources before making decisions:
- @docs/PRD.md
- @docs/ARCHITECTURE.md
- @DESIGN.md

PRD governs product behaviour and acceptance criteria. ARCHITECTURE governs technical boundaries and contracts. DESIGN.md governs visual language and interaction patterns. If a referenced file is absent, report that fact; do not invent its contents.

## 2. Pinned technology baseline

- Frontend: React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Leaflet, React Leaflet, Leaflet-Geoman Free.
- Backend: Python 3.13, FastAPI, Pydantic.
- Persistence: PostgreSQL + PostGIS, SQLAlchemy, GeoAlchemy2, Psycopg 3, Alembic.
- Evidence storage: SeaweedFS S3 API through Boto3.
- Vision: OpenCV + selected YOLOX-S pothole detector exported to ONNX; ONNX Runtime CPU execution only.
- Local services: Docker Compose.
- Quality: Pytest, HTTPX, Ruff, Mypy, Vitest, React Testing Library.

Do not add microservices, Redis, Celery, RabbitMQ, Kubernetes, paid hosted model APIs, GPU dependencies, or a second database for the MVP.

## 3. Non-negotiable domain invariants

1. **Backend-authoritative RBAC:** enforce authentication, role permissions, project membership and resource ownership on every protected API operation. UI visibility is not authorisation. Roles: Project Administrator, Contractor Supervisor, Field Engineer, Quality Inspector.
2. **Geometry validity:** accept only valid, non-empty polygonal work-zone geometry in SRID 4326. Validate on the backend; persist with PostGIS and maintain a GiST spatial index.
3. **Three-dimensional reservation conflict:** evaluate (a) spatial intersection, including boundary contact, (b) overlapping UTC intervals, and (c) configured activity incompatibility. A conflict exists only when all three dimensions match. Use half-open `[start, end)` intervals; equal end/start boundaries do not overlap.
4. **Concurrency safety:** reservation preview is advisory. Revalidate during creation inside a transaction. Every reservation writer uses the same project-scoped transaction advisory-lock convention.
5. **Dependencies:** a dependent package may be planned/reserved, but cannot become READY_TO_START or begin execution until all mandatory predecessors are ACCEPTED. Rework keeps downstream packages blocked.
6. **Binary separation:** image bytes live in private SeaweedFS. PostgreSQL stores object keys, metadata, checksums and relationships—not image blobs.
7. **AI/human separation:** AI findings and human inspection decisions are separate records and permissions. AI is advisory and never accepts work.
8. **Inference failure is not clean:** FAILED, PENDING or unavailable inference must never be represented as “no defect detected.”
9. **Audit immutability:** audit events are append-only from application workflows. Do not update/delete historical events. Record actor, action, entity, UTC timestamp and structured details.
10. **UTC:** persist timezone-aware UTC timestamps; convert to local time only for display. Never compare naive timestamps.
11. **State transitions:** validate zone, work-package, evidence and inspection transitions in backend services.
12. **Human acceptance:** only an authorised Quality Inspector can record ACCEPTED or REWORK_REQUIRED.

## 4. MVP scope and exclusions

MVP includes project/contractor administration, work-zone drawing, work packages, configurable activity compatibility, spatial/time conflict checking, dependency enforcement, evidence requirements and upload, private object storage, checklist completeness, CPU pothole screening, human inspection, audit history and dashboards.

Explicitly out of scope:
- Microservices, Kubernetes, service mesh, distributed event infrastructure.
- Payments, invoicing or automatic payment release.
- Live GPS tracking or continuous worker tracking.
- Native Android/iOS applications.
- Autonomous AI approvals or AI-generated inspection decisions.
- Chatbot, blockchain, predictive scheduling or multiple defect classes.
- Paid cloud dependencies or GPU-only inference.

The only MVP AI class is pothole. The selected YOLOX-S ONNX model is a baseline; verify the actual model file and evaluate it on held-out data. Never claim project accuracy from a model-card metric.

## 5. Phase plan — preserve week numbers

The user will request implementation prompts by **Phase 1–4**. Always state both phase and week in plans, task names, documentation and progress reports.

- **Phase 1 — Week 1: Foundation.** Repository/environment; Docker Compose; PostgreSQL/PostGIS; SeaweedFS; schema/migrations; authentication/RBAC; project/contractor setup; map and persisted work-zone polygons.
- **Phase 2 — Week 2: Coordination engine.** Activity catalogue/compatibility; work-package requests; geometry/time/activity conflict engine; transactional concurrency protection; dependencies/readiness; explainable conflict results and map overlays.
- **Phase 3 — Week 3: Evidence and inspection.** Execution states; secure image upload; SeaweedFS; evidence checklist/completeness; ONNX CPU model verification/evaluation/inference; inspector decisions; rework loop and audit.
- **Phase 4 — Week 4: Integration and release.** End-to-end integration; error handling/retries; security/permission review; automated tests; responsive UI polish; seed demo data; measured performance; setup/architecture documentation; rehearsal and release.

Do not silently move features between phases. Explain dependencies and ask approval if a phase change is necessary.

## 6. Engineering workflow

For every task:
1. Inspect repository, relevant files, branch and tests before editing.
2. Read applicable PRD and architecture sections. Read DESIGN.md before UI work.
3. State phase/week, goal, assumptions, files likely to change, implementation and verification plans.
4. For substantial features, present the plan and wait for approval before broad edits.
5. Implement the smallest complete vertical slice; reuse established patterns.
6. Add/update tests for every business rule, transition, permission and failure path.
7. Run relevant tests and quality checks; report exact commands and actual outcomes.
8. Review diffs for unrelated changes, security regressions, weakened assertions and undocumented schema changes.
9. Update documentation when contracts or behaviour change.

Never claim a command, test, browser check or feature succeeded unless it actually ran and succeeded.

## 7. Change control and safety

- Never silently change architecture, schema, API contracts, role matrix, state machine, conflict semantics, storage contract or AI decision boundary.
- Explain migration/compatibility implications before schema changes. Obtain approval before destructive or irreversible migrations.
- Ask before deleting data, dropping tables/volumes, resetting environments, force-pushing, overwriting user work or running destructive commands.
- Never expose secrets, tokens, private image URLs or credentials in logs, screenshots, commits or docs.
- Keep secrets in local environment files. Commit only safe `.env.example` values.
- Validate uploads by extension allowlist, MIME/content, file signature, actual decode, size and dimensions. Generate object keys; never trust filenames as paths.
- Use parameterised queries/ORM expressions. Never build SQL from untrusted strings.
- Never weaken, delete, skip or loosen tests/assertions merely to get a green run. Fix implementation or explain a legitimate requirement change.
- Keep inference CPU-only and bounded. Do not execute unverified model files or scripts.

## 8. Verification commands

Run from the indicated directory. Add the corresponding scripts/configuration rather than silently changing these commands.

**Backend (repository root):**
```bash
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
```

**Frontend (`frontend/`):**
```bash
npm run typecheck
npm test -- --run
```

**Infrastructure (repository root):**
```bash
docker compose config
docker compose up -d --build
docker compose ps
docker compose down
```

Do not run `docker compose down -v` without explicit approval; it removes persisted volumes.

**Browser verification:** use Antigravity's `/browser` workflow for a real browser walkthrough when relevant. Verify the running application, capture observed failures, and do not substitute source inspection for browser testing. `/browser` is an Antigravity workflow command, not a shell command.

## 9. Definition of done

A task is done only when acceptance criteria are met, relevant tests pass, permission/failure paths are handled, unrelated changes are absent, and documentation is updated where needed. Report phase/week, changes, files, exact tests and outcomes, limitations, and decisions requiring owner approval.

Prefer clear maintainable code over clever abstractions. Keep the four-week POC focused on one complete road-infrastructure workflow.
