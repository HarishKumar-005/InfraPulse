---
name: verify-end-to-end
description: Verifies the complete InfraPulse local stack, backend quality gates, frontend tests, database readiness, storage integration and critical business invariants. Don't use for a single-file lint request or UI-only visual inspection.
---

# InfraPulse End-to-End Verification Skill

## Purpose and phase context

Use this skill after meaningful integration work and before a milestone/release.

- **Phase 1 — Week 1:** confirm Docker services, PostgreSQL/PostGIS, SeaweedFS, migrations, authentication/RBAC, projects and persisted work zones.
- **Phase 2 — Week 2:** verify the three-dimensional reservation engine, concurrency lock, dependencies/readiness and explainable conflicts.
- **Phase 3 — Week 3:** verify secure upload, SeaweedFS object retrieval, evidence completeness, ONNX CPU screening, human decisions, rework and audit.
- **Phase 4 — Week 4:** run full regression, failure-path, security, end-to-end and release verification.

Read `@AGENTS.md`, `@docs/PRD.md`, `@docs/ARCHITECTURE.md` and applicable `.agents/rules/*.md` before starting. Do not invent health endpoints, credentials, service ports or seed accounts.

## 1. Preflight and change review

1. Run `git status --short`, `git diff --stat`, `git diff -- backend/tests frontend`.
2. Inspect changed tests first for removed assertions, skipped tests, weakened expectations, disabled checks or deleted negative cases.
3. Confirm the current phase/week and the acceptance criteria under test.
4. Confirm `.env` is not read or printed. Use documented environment injection and `.env.example` only.
5. Inspect `docker-compose.yml`, `frontend/package.json`, backend config and README to learn actual startup commands, ports and health checks.

## 2. Docker Compose and service readiness

From repository root:

```bash
docker compose config
docker compose up -d --build
docker compose ps
```

Expected Priority 1 service topology is `db`, `seaweedfs`, `backend`, and `frontend`. Confirm actual service names in Compose before running service-specific commands.

Verify:
- `db` is healthy and accepts a connection.
- PostGIS extension is installed and enabled. Use the configured DB container environment without printing credentials; run `SELECT PostGIS_Full_Version();` through `docker compose exec -T db` using in-container `POSTGRES_USER` and `POSTGRES_DB`.
- Alembic revision is at the expected `head`; do not run destructive downgrade/volume removal as part of routine E2E.
- `seaweedfs` master/volume/filer/S3 gateway processes are ready according to Compose health checks (`docker compose ps`; note `guard_policy.py` blocks explicit `seaweedfs` tokens in `run_command`).
- Backend starts with required environment and can connect to PostGIS and SeaweedFS; `GET /health` and `GET /api/v1/health` return HTTP `200`.
- Frontend is served on port `5173`.
- Persistent volumes remain intact. Never use `docker compose down -v`.

Do not assume `/ready`, `/metrics`, or additional health endpoints unless verified in source code.

## 3. Backend static checks and tests

From repository root, run exactly:

```powershell
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
```

Review the full output and exit code for each command. Do not stop after the first failure; capture all results where safe.

The backend suite must include tests for:
- Four-role RBAC and project/contractor/assignment resource scoping.
- Geometry type, non-empty, SRID 4326, `ST_IsValid`, and invalid geometry structured 422.
- `ST_Intersects` including boundary contact.
- UTC half-open time intervals: adjacent windows do not overlap.
- All three reservation conflict dimensions and unconfigured activity pair fail-closed behaviour.
- Concurrent reservation creation using independent DB sessions/connections.
- Reservation plus `audit_events` atomic insertion and rollback.
- Dependency cycle prevention, mandatory predecessor acceptance and blocked readiness.
- Evidence file size/type/signature/decode/pixel limit validation.
- SeaweedFS upload, metadata, checksum, authorised retrieval and storage failure.
- ONNX CPU provider only, model/load/input/timeout failure, valid zero-detection COMPLETED and explicit FAILED / `inference_failed` path.
- Invariant that failed inference cannot be clean/pass/accepted.
- Only Quality Inspector can insert `human_decisions`; AI findings remain in `ai_findings`.
- Append-only `audit_events`.

If a test category does not exist yet, report it as missing; do not claim coverage.

## 4. PostGIS and SeaweedFS integration verification

Use the actual schema and connection setup. Verify:
- PostGIS extension is present.
- `work_zones.geometry` and `reservations.reserved_geometry` use canonical MultiPolygon SRID 4326.
- GiST indexes exist for both geometry columns.
- Existing geometries are valid and non-empty.
- SeaweedFS bucket `infrapulse-evidence` is private and reachable from backend.
- Upload creates object bytes in SeaweedFS and metadata in PostgreSQL `evidence`; no image BLOB is stored in Postgres.
- SHA-256 calculated from retrieved original matches metadata.
- Evidence read requires backend authorisation and uses stream or short-lived presigned URL.
- No S3 secret or permanent object URL reaches frontend bundles/logs.

Do not display access keys, passwords, presigned URLs or evidence bytes in the report.

## 5. Frontend quality gates

From `frontend/`, run:

```powershell
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

Verify:
- Role-aware routes/navigation do not replace backend RBAC.
- HTTP 403 produces safe explanatory UI.
- Map uses Leaflet + Geoman; polygon edits clean up listeners/layers.
- Conflict panel shows spatial/time/activity reasons and `Focus Overlap on Map`.
- Dependency-blocked work clearly lists predecessors.
- Evidence screen distinguishes original image, `AI ADVISORY — NON-BINDING`, Fault Rust failed state and solid-bordered human inspection ledger.
- Failed inference is never presented as zero detections or a clean result.
- Only Quality Inspector receives enabled decision controls.
- Responsive layout has no page-level horizontal overflow and touch targets are at least 44px below 1024px.

## 6. API and journey checks

Use test fixtures and documented test accounts, not invented credentials. Exercise the end-to-end PRD journeys:

1. Administrator creates project, contractor, activity rules, evidence requirements and valid work zone.
2. Supervisor creates a package and previews reservation.
3. A request with spatial intersection + overlapping UTC time + incompatible activity is rejected with structured reasons; an adjacent-time request is not falsely rejected.
4. Dependency successor remains BLOCKED until predecessor human decision is ACCEPTED.
5. Engineer uploads valid evidence; SeaweedFS stores original; Postgres stores metadata/checksum.
6. ONNX screening returns COMPLETED or explicit FAILED. Inject/test failure without mutating it into clean.
7. Quality Inspector independently records ACCEPTED or REWORK_REQUIRED.
8. Audit history contains the actor, action, entity and UTC timestamp; downstream readiness reflects the decision.

## 7. Result report

Return this structured report:

```text
INFRAPULSE END-TO-END VERIFICATION
Phase / Week:
Commit or working-tree reference:
Environment and OS:
Docker Compose config: PASS / FAIL / NOT RUN
PostgreSQL + PostGIS: PASS / FAIL / NOT RUN
SeaweedFS S3 integration: PASS / FAIL / NOT RUN
Alembic current revision:
Ruff: PASS / FAIL / NOT RUN
Mypy: PASS / FAIL / NOT RUN
Pytest: PASS / FAIL / NOT RUN (passed / failed / skipped)
Frontend typecheck: PASS / FAIL / NOT RUN
Frontend tests: PASS / FAIL / NOT RUN
RBAC coverage:
Spatial/time/activity conflict coverage:
Dependency coverage:
Evidence/storage coverage:
ONNX CPU and FAILED-path coverage:
Human QA separation:
Audit trail:
End-to-end journeys:
Known defects / missing tests:
Release recommendation: READY / NOT READY
```

Every PASS must have command output, test evidence or observed behaviour. Distinguish NOT RUN from PASS. Do not claim performance targets unless measured with sample count, hardware and method. Do not report the POC as production-certified.
