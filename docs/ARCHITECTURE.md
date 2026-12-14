# InfraPulse — Technical Architecture

**Status:** Implementation baseline v1.0  
**Style:** Three-layer modular monolith  
**Deployment:** Local Docker Compose POC  
**Product specification:** `docs/PRD.md`

## 1. Architecture overview

InfraPulse separates presentation, business services, and data/infrastructure. The backend is one deployable FastAPI application with explicit feature modules, not microservices.

### 1.1 Logical layers

1. **Presentation:** React + TypeScript + Vite. Handles interaction, map rendering, forms and API calls. It is never the security or business-rule authority.
2. **Business services:** FastAPI. Handles authentication, backend RBAC, domain validation, reservation transactions, dependencies, evidence orchestration, AI screening, inspections and audit.
3. **Data/infrastructure:** PostgreSQL + PostGIS, SeaweedFS S3 API and ONNX Runtime CPU. Repositories isolate persistence; storage/vision adapters isolate external/runtime details.

## 2. Backend structure and strict boundaries

```text
backend/
├── app/
│   ├── api/
│   │   └── v1/
│   │       ├── routers/
│   │       ├── dependencies.py
│   │       └── error_handlers.py
│   ├── services/
│   │   ├── auth_service.py
│   │   ├── project_service.py
│   │   ├── zone_service.py
│   │   ├── work_package_service.py
│   │   ├── reservation_service.py
│   │   ├── dependency_service.py
│   │   ├── evidence_service.py
│   │   ├── screening_service.py
│   │   ├── inspection_service.py
│   │   └── audit_service.py
│   ├── repositories/
│   │   ├── user_repository.py
│   │   ├── project_repository.py
│   │   ├── zone_repository.py
│   │   ├── reservation_repository.py
│   │   ├── evidence_repository.py
│   │   └── audit_repository.py
│   ├── models/
│   ├── schemas/
│   ├── vision/
│   │   ├── contracts.py
│   │   ├── preprocessing.py
│   │   ├── postprocessing.py
│   │   └── onnx_runner.py
│   ├── storage/
│   │   ├── contracts.py
│   │   └── seaweedfs_s3.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── permissions.py
│   │   └── logging.py
│   ├── db/
│   │   ├── session.py
│   │   └── base.py
│   └── main.py
├── migrations/
└── tests/
```

Boundary rules:
- `api/`: HTTP routing, auth dependencies, request/response schemas, status codes. No domain rules or complex SQL.
- `services/`: business rules and transaction orchestration. Coordinates repositories, storage and vision adapters.
- `repositories/`: database queries/persistence only; no role or workflow decisions.
- `models/`: SQLAlchemy persistence models/relationships; no HTTP logic.
- `schemas/`: Pydantic DTOs; never expose ORM objects directly.
- `vision/`: narrow inference contract; structured findings or typed failure; cannot write human decisions or accept work.
- `storage/`: private object-storage operations; return object metadata, not permanent public URLs.
- `core/`: configuration, security primitives, permissions and logging.
- `db/`: engine/session/base and transaction integration.
- Cross-module calls use service interfaces/contracts; avoid circular imports.
- Frontend cannot bypass backend permissions or state transitions.
- One FastAPI deployment for POC. In-process CPU inference is acceptable with bounded execution; no task queue in MVP.

## 3. Frontend structure

```text
frontend/
└── src/
    ├── app/
    ├── components/{ui,layout,maps}/
    ├── features/
    │   ├── auth/
    │   ├── dashboard/
    │   ├── projects/
    │   ├── contractors/
    │   ├── work-zones/
    │   ├── activities/
    │   ├── work-packages/
    │   ├── reservations/
    │   ├── dependencies/
    │   ├── evidence/
    │   └── inspections/
    ├── services/
    ├── hooks/
    ├── types/
    └── routes/
```

Use TanStack Query for server state. Leaflet renders maps; Leaflet-Geoman Free handles polygon creation/editing. Backend validates every submitted geometry. Shared API clients and UI components belong in shared directories.

## 4. PostgreSQL + PostGIS data model

Use SQLAlchemy + GeoAlchemy2, Psycopg 3 and Alembic. Enable PostGIS. Persist timezone-aware UTC timestamps in PostgreSQL and serialize API timestamps with explicit UTC (`Z` / `+00:00`). Application user-facing presentation, scheduling conversions, and calendar filters use the configured IANA timezone (`APP_TIMEZONE`, defaulting to `Asia/Kolkata` / IST via `backend/app/core/timezone.py` and `VITE_APP_TIMEZONE` on the frontend). Use UUID primary keys unless an existing repository has already standardised another key type; do not mix key strategies.

### 4.1 Core tables

| Table | Key fields and purpose |
|---|---|
| `roles` | `id`, unique `code`: PROJECT_ADMINISTRATOR, CONTRACTOR_SUPERVISOR, FIELD_ENGINEER, QUALITY_INSPECTOR |
| `users` | `id`, `email`, `password_hash`, `display_name`, `is_active`, timestamps |
| `user_project_roles` | `id`, `user_id`, `project_id`, `role_id`, optional `contractor_id`; project-scoped membership |
| `contractors` | `id`, `name`, `status`, contact metadata |
| `projects` | `id`, `name`, `description`, `status`, `zone_mode` (`DYNAMIC`/`STATIC`), `created_by`, timestamps |
| `work_zones` | `id`, `project_id`, `name`, `status`, `geometry geometry(MultiPolygon,4326)`, `created_by`, timestamps |
| `static_zones` | `id`, `project_id`, `zone_code`, `name`, `pincode`, `locality_name`, `boundary_source`, `is_demo_placeholder`, `is_active`, `geometry_sha256`, `geometry geometry(MultiPolygon,4326)`, trigger-locked immutable boundary |
| `activity_types` | `id`, scoped unique `code`, `name`, `description`, `is_active` |
| `activity_compatibility` | `id`, `project_id`, canonical `activity_a_id`, `activity_b_id`, `rule` (COMPATIBLE/INCOMPATIBLE), `updated_by`, timestamps |
| `work_packages` | `id`, `project_id`, `contractor_id`, `assigned_zone_mode`, exclusive `work_zone_id` XOR `static_zone_id`, `activity_type_id`, title/description/status, `planned_start_at`, `planned_end_at`, `created_by`, timestamps |
| `task_dependencies` | `id`, `predecessor_work_package_id`, `successor_work_package_id`, `is_mandatory`, `created_by`, `created_at` |
| `reservations` | `id`, `project_id`, `work_package_id`, `assigned_zone_mode`, exclusive `work_zone_id` XOR `static_zone_id`, `activity_type_id`, `reserved_geometry geometry(MultiPolygon,4326)`, `start_at`, `end_at`, `status`, `created_by`, timestamps |
| `evidence_requirements` | `id`, `activity_type_id`, `code`, `label`, `is_required`, `display_order`, `is_active` |
| `evidence_submissions` | `id`, `work_package_id`, `submitted_by`, `submission_number`, `status`, `submitted_at` |
| `evidence` | `id`, `submission_id`, `work_package_id`, `requirement_id`, `object_key`, `original_filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `uploaded_by`, `uploaded_at`, `status` |
| `ai_findings` | `id`, `evidence_id`, `model_name`, `model_version`, `preprocessing_version`, `status`, `detections_json`, `error_code`, safe error message, `started_at`, `completed_at`, `created_at` |
| `human_decisions` | `id`, `work_package_id`, `inspector_id`, `decision` (ACCEPTED/REWORK_REQUIRED), `comments`, `rework_reasons_json`, `decided_at` |
| `audit_events` | `id`, `project_id`, `actor_user_id`, `actor_role_code`, `action`, `entity_type`, `entity_id`, `occurred_at`, `request_id`, `details_json` |

### 4.2 Spatial columns and indexes

- Canonical work-zone and reservation geometry: `geometry(MultiPolygon, 4326)`.
- Convert valid incoming Polygon GeoJSON to MultiPolygon where required.
- Validate SRID and geometry validity before persistence.
- GiST indexes on `work_zones.geometry`, `static_zones.geometry`, and `reservations.reserved_geometry`.
- `trg_static_zones_immutable_boundary` PostgreSQL `BEFORE UPDATE` trigger prevents post-registration geometry or `geometry_sha256` edits on `static_zones` while permitting `is_active` activation toggles.
- `work_packages`, `reservations`, and `evidence_geofence_checks` enforce exclusive zone-mode foreign keys (`assigned_zone_mode` + `work_zone_id` XOR `static_zone_id`; `evidence_geofence_checks` permits both nulls for `ZONE_UNAVAILABLE` fallback states).
- B-tree indexes for `project_id`, reservation status/time fields, work-package status, contractor and foreign keys.
- Use index-aware PostGIS predicates such as `ST_Intersects`.
- Boundary contact counts as intersection.

Migration intent (adapt names to actual metadata):

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE INDEX ix_work_zones_geometry_gist
    ON work_zones USING GIST (geometry);
CREATE INDEX ix_reservations_geometry_gist
    ON reservations USING GIST (reserved_geometry);
```

### 4.3 Integrity constraints

- `start_at < end_at` and `planned_start_at < planned_end_at`.
- Timestamp columns are timezone-aware.
- Dependency cannot point to itself; service validates graph acyclicity.
- Compatibility pairs are canonicalised; `(A,B)` and `(B,A)` cannot both be stored.
- Foreign keys protect relationships.
- State transitions are service-enforced.
- No application update/delete repository methods for `audit_events`.
- Unique user email, scoped activity code, evidence requirement code within activity, and dependency edge.
- Use database constraints where practical and services for graph/domain rules.

### 4.4 Reservation and concurrency contract

Conflict predicate:

```text
ST_Intersects(requested_geometry, existing_geometry)
AND existing.start_at < requested.end_at
AND requested.start_at < existing.end_at
AND activity_pair.rule = INCOMPATIBLE
```

An unconfigured activity pair fails closed with `ACTIVITY_RULE_UNCONFIGURED`.

Reservation creation:
1. Begin transaction.
2. Acquire transaction-scoped advisory lock derived consistently from project ID.
3. Revalidate project, zone, geometry, time, activity rule and dependencies.
4. Query active reservations using the three-dimensional predicate.
5. Insert reservation if no conflict.
6. Append audit event in same transaction.
7. Commit; rollback on error.

All writers use the same lock derivation and acquisition order. Keep transaction short. `/reservations/check` is advisory only.

## 5. SeaweedFS object-storage contract

### 5.1 Bucket and object key

- Bucket: `infrapulse-evidence`, configurable by environment.
- Private bucket; no public-read ACL.
- Server-generated object keys only; original filename is never a path.
- Pattern:

```text
projects/{project_id}/work-packages/{work_package_id}/
submissions/{submission_id}/evidence/{evidence_id}/original.{ext}
```

Extension is selected from validated decoded format, not blindly copied from user filename.

### 5.2 Metadata contract

PostgreSQL stores `object_key`, display-only `original_filename`, validated `content_type`, `size_bytes`, `sha256`, dimensions, uploader/time, and project/work-package/submission/requirement references.

Calculate SHA-256 over original accepted bytes before upload. A checksum supports integrity verification; it does not make storage tamper-proof.

### 5.3 Upload flow

1. Authenticate and authorise project/package access and package state.
2. Stream with configured maximum size; avoid unbounded in-memory reads.
3. Allowlist JPEG and PNG for MVP.
4. Validate extension, declared MIME, signature, successful image decode and dimensions/pixel count.
5. Generate UUID-based object key and calculate SHA-256.
6. Upload to private SeaweedFS S3 endpoint.
7. Persist metadata and append audit event.
8. If object upload succeeds but DB transaction fails, attempt controlled compensating object deletion and log outcome. If cleanup fails, leave an orphan for an explicit reconciliation script. Never record successful evidence without stored bytes.

### 5.4 Fetch flow

1. Authenticated request for evidence.
2. Backend authorises evidence against project, contractor/assignment and role.
3. Backend streams object or issues short-lived presigned URL.
4. Never expose permanent public object URLs or storage credentials.
5. Signed URL lifetime is short and configurable.

## 6. Computer-vision architecture

### 6.1 Model scope

- One class: pothole.
- Baseline: AMD PAVS-AI fine-tuned YOLOX-S model in ONNX format.
- Runtime: ONNX Runtime CPU execution provider only.
- OpenCV handles decoding and model-specific preprocessing/post-processing.
- RDD2022 India D40 pothole data may support evaluation, subject to licence/attribution review.
- Verify actual model file, input shape, colour order, normalisation, output tensors, decoding and NMS before integration.
- Do not assume generic YOLOX output layout; encode verified model contract in one adapter and tests.
- Do not claim model-card metrics as InfraPulse performance; evaluate held-out data.

### 6.2 Inference contract

Input: evidence ID, private object bytes from storage adapter, model ID/version, confidence threshold and request/correlation ID.

Preprocessing:
1. Decode image safely and validate dimensions/pixel count.
2. Apply exact resize/letterbox, channel order, normalisation and tensor layout required by verified ONNX export.
3. Record preprocessing version.
4. Keep inference CPU-only.

Completed output shape:

```json
{
  "status": "COMPLETED",
  "model_name": "yolox-s-pothole",
  "model_version": "configured-model-version",
  "preprocessing_version": "1",
  "detections": [
    {
      "class": "pothole",
      "confidence": 0.87,
      "bbox": {"x_min": 120, "y_min": 85, "x_max": 310, "y_max": 240}
    }
  ],
  "started_at": "2026-12-03T05:00:00Z",
  "completed_at": "2026-12-03T05:00:01Z"
}
```

Values are illustrative schema examples, not actual model output or performance claims.

Statuses:
- `PENDING`: created/awaiting execution in synchronous POC flow.
- `COMPLETED`: valid inference completed; zero detections is permitted.
- `FAILED`: inference did not produce a valid result.

Failure cases: missing model, load failure, unsupported tensor shape, corrupt image, timeout, runtime exception, storage retrieval failure or invalid output. Store safe error code/message; never expose stack traces/secrets. Failed runs may be retried. Never map FAILED to zero detections or clean QA.

### 6.3 Execution and timeout

- CPU execution only; no CUDA/TensorRT providers.
- Bound image size and inference duration.
- Use controlled thread execution so inference does not block the async event loop.
- Configure timeout and maximum concurrency through environment.
- Synchronous request/response is acceptable for MVP. On timeout, persist FAILED and return explicit status.
- No broker/worker service in MVP.
- Screening failure does not prevent human review of original evidence; inspector must see failure.

### 6.4 AI/human separation

`ai_findings` stores model output only. `human_decisions` stores inspector decisions only. Vision code cannot write `human_decisions`; inference cannot transition a package to ACCEPTED. Only Quality Inspector workflow records ACCEPTED or REWORK_REQUIRED.

## 7. REST API contract summary

Base path: `/api/v1`. Use Pydantic schemas, typed responses, pagination and consistent errors.

| Area | Method/path | Purpose |
|---|---|---|
| Auth | POST `/auth/login` | Obtain access token |
| Auth | GET `/auth/me` | Current user/project roles |
| Projects | GET/POST `/projects` | List/create |
| Projects | GET/PATCH `/projects/{project_id}` | Read/update |
| Contractors | GET/POST `/contractors` | List/create |
| Zones | GET/POST `/projects/{project_id}/zones` | List/create |
| Zones | GET/PATCH `/zones/{zone_id}` | Read/update |
| Zones | POST `/zones/{zone_id}/transitions` | Explicit lifecycle transition |
| Activities | GET/POST `/activities` | List/configure |
| Compatibility | GET/PUT `/activity-compatibility` | Read/configure activity pairs |
| Work | GET/POST `/work-packages` | List/create |
| Work | GET/PATCH `/work-packages/{id}` | Read/update allowed fields |
| Reservations | POST `/reservations/check` | Advisory preview |
| Reservations | POST `/reservations` | Transactional revalidation/create |
| Reservations | POST `/reservations/{id}/cancel` | Explicit cancellation |
| Dependencies | POST `/dependencies` | Create dependency |
| Dependencies | GET `/work-packages/{id}/dependencies` | Dependency graph |
| Readiness | GET `/work-packages/{id}/readiness` | Blockers/readiness |
| Impact | GET `/work-packages/{id}/impact-graph` | Downstream impact |
| Execution | POST `/work-packages/{id}/transitions` | Validated state transition |
| Evidence | POST `/work-packages/{id}/evidence` | Multipart upload |
| Evidence | GET `/work-packages/{id}/evidence` | Evidence metadata |
| Evidence | GET `/evidence/{id}/content` | Authorised fetch |
| Screening | POST `/evidence/{id}/screening` | Run/retry |
| Screening | GET `/evidence/{id}/screening` | Findings/status |
| Inspection | POST `/work-packages/{id}/inspections` | Human decision |
| Audit | GET `/projects/{project_id}/audit-events` | Authorised filtered/paginated audit query (`audit:read`) |

Use PATCH only for explicitly mutable fields; never accept client-controlled status fields as shortcut around transition services. Document final schemas in OpenAPI and tests.

## 8. Structured JSON error format

```json
{
  "error": {
    "code": "RESERVATION_CONFLICT",
    "message": "The requested work reservation conflicts with an existing activity.",
    "details": [
      {
        "code": "SPATIAL_OVERLAP",
        "message": "The requested zone intersects an existing reserved zone.",
        "resource_type": "work_package",
        "resource_id": "00000000-0000-0000-0000-000000000000"
      }
    ],
    "request_id": "correlation-id"
  }
}
```

Example IDs are illustrative. Do not expose private resource details to unauthorised callers. Suggested HTTP status mapping: 400 malformed request, 401 unauthenticated, 403 unauthorised, 404 inaccessible/not found, 409 domain/state conflict, 413 too large, 415 unsupported media, 422 validation failure, 500 unexpected internal error. Stack traces stay in protected server logs.

## 9. Authentication and authorisation

- Password hashing: Argon2id via maintained library.
- Authentication: short-lived signed JWT access token for MVP; signing secret/key from environment.
- Backend dependencies resolve active user, project membership, role and contractor/assignment scope.
- Enforce object-level authorisation for every read/write.
- Project Administrator configures resources but cannot create inspector decisions.
- Quality Inspector alone records ACCEPTED/REWORK_REQUIRED.
- Never trust role, contractor ID, project ID or actor identity supplied in request body as authority.
- Restrict CORS origins by configuration.
- Never log passwords, tokens or signed storage URLs.

## 10. Audit architecture

`audit_events` is append-only through application code, unconditional SQLAlchemy ORM/bulk-execute hooks (`AuditEventImmutableError`), least-privilege PostgreSQL runtime permissions (`infrapulse_runtime` has `SELECT, INSERT` only on `audit_events` and zero ownership/role memberships), and unconditional `ENABLE ALWAYS` PostgreSQL triggers (`trg_audit_events_immutable` blocking `UPDATE`/`DELETE` and `trg_audit_events_no_truncate` blocking `TRUNCATE`, SQLSTATE `42501`, hardened in migration `04cdab598373` and documented in [AUDIT_IMMUTABILITY_HARDENING.md](security/AUDIT_IMMUTABILITY_HARDENING.md)). Insert audit events atomically in the same DB transaction as domain mutations with `actor_user_id` (nullable for system events), `actor_role_code`, `action`, `entity_type`, `entity_id`, `project_id` (nullable), UTC `occurred_at`, `request_id`, and validated/sanitized `details_json` (omitting `object_key`, secrets, tokens, signed URLs, and raw bytes via `audit_sanitizer.py`). Composite index `ix_audit_events_project_occurred_id` supports deterministic `(occurred_at DESC, id DESC)` pagination via `GET /api/v1/projects/{project_id}/audit-events` (`Permission.AUDIT_READ`). This provides strong application + database immutability guards rather than external cryptographic ledgering.

## 11. Docker Compose topology

Local services:
- `db`: PostgreSQL image with PostGIS available, persistent named volume and health check.
- `seaweedfs`: SeaweedFS master/volume/filer/S3 gateway topology using a pinned compatible image/tag, persistent volume and supported health checks.
- `backend`: FastAPI app; depends on healthy DB and configured object storage.
- `frontend`: Vite dev server for development or built static assets for demo.
- Optional one-shot `migrate` service or documented migration command.

Only backend talks to PostgreSQL and SeaweedFS. Frontend talks to backend API. Pin tested image tags; no floating `latest` in final reproducible demo.

Topology intent (not a drop-in compose file; verify exact image, commands and health checks):

```yaml
services:
  db:
    image: ${POSTGRES_IMAGE}
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data

  seaweedfs:
    image: ${SEAWEEDFS_IMAGE}
    volumes:
      - seaweedfs_data:/data

  backend:
    build: ./backend
    env_file: .env
    depends_on:
      - db
      - seaweedfs

  frontend:
    build: ./frontend
    depends_on:
      - backend

volumes:
  postgres_data:
  seaweedfs_data:
```

SeaweedFS requires appropriate master/volume/filer/S3 startup configuration; select and pin a PostGIS-capable database image. Do not copy the illustrative topology as a complete production configuration.

## 12. Environment variable contract

Maintain `.env.example` with safe sample values. Actual `.env` is git-ignored.

**Application:** `APP_ENV`, `APP_HOST`, `APP_PORT`, `APP_LOG_LEVEL`, `CORS_ORIGINS`, `FRONTEND_BASE_URL`, `API_BASE_URL`.

**Database:** `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_IMAGE` (bootstrap/provisioning only, excluded from backend container); `APP_DB_USER`, `APP_DB_PASSWORD` (restricted runtime login); `MIGRATOR_DB_USER`, `MIGRATOR_DB_PASSWORD` (Alembic only); `TEST_DB_NAME`, `TEST_ADMIN_DB_USER`, `TEST_ADMIN_DB_PASSWORD` (isolated test DB only); URLs constructed via SQLAlchemy `URL.create()` (`ALEMBIC_DATABASE_URL` / `DATABASE_URL` supported as explicit overrides).

**Authentication:** `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `ARGON2_TIME_COST`, `ARGON2_MEMORY_COST`.

**SeaweedFS/S3:** `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_PRESIGNED_URL_TTL_SECONDS`, `SEAWEEDFS_IMAGE`.

**Upload:** `MAX_UPLOAD_BYTES`, `ALLOWED_IMAGE_TYPES`, `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`.

**Vision:** `VISION_ENABLED`, `VISION_MODEL_PATH`, `VISION_MODEL_NAME`, `VISION_MODEL_VERSION`, `VISION_CONFIDENCE_THRESHOLD`, `VISION_INPUT_WIDTH`, `VISION_INPUT_HEIGHT`, `VISION_TIMEOUT_SECONDS`, `VISION_MAX_CONCURRENCY`, `VISION_EXECUTION_PROVIDER=CPUExecutionProvider`.

**Demo Seeder (CLI-only, `APP_ENV=development` + `DEMO_SEED_ENABLED=true` required):** `DEMO_SEED_ENABLED`, `DEMO_ADMIN_PASSWORD`, `DEMO_SUPERVISOR_PASSWORD`, `DEMO_ENGINEER_PASSWORD`, `DEMO_INSPECTOR_PASSWORD`.

**Frontend:** `VITE_API_BASE_URL`, `VITE_MAP_TILE_URL`, `VITE_MAP_ATTRIBUTION`.

Never prefix secrets with `VITE_`; Vite variables are exposed to browser code. Validate required backend environment at startup. Fail fast with safe configuration error if required secrets/model files are missing. Vision may be disabled in development, but UI must show unavailable—not clean.

## 13. Security and reliability controls

- Backend RBAC and object-level permissions on protected endpoints.
- Geometry validation and transaction-safe reservations.
- Private object storage and short-lived authorised fetches.
- Upload size/type/signature/decode/pixel limits.
- Server-generated object keys and SHA-256.
- Safe API errors; detailed exceptions only in protected logs.
- Bounded CPU inference and explicit timeout/failure status.
- Append-only audit events.
- Review migrations before execution; no destructive reset without approval.
- No secrets in source, frontend bundles, logs or screenshots.

## 14. Testing strategy

**Backend:** Pytest and HTTPX. Test all conflict dimensions, spatial boundaries, adjacent time windows, concurrency using independent DB sessions, geometry invalidity/SRID, dependency cycles/readiness, four-role permission boundaries, upload validation/storage failure/checksum/orphan cleanup, AI COMPLETED/FAILED distinction, inspector-only decisions and audit append-only behaviour.

**Frontend:** Vitest and React Testing Library. Test role-aware navigation, forms, conflict explanations, map geometry submission, readiness blockers, upload states, AI failure display and inspector decision UI. Use Antigravity `/browser` for real browser end-to-end verification.

Quality commands from repository root:
```bash
python -m pytest backend/tests -q
python -m ruff check backend
python -m mypy backend/app
docker compose config
docker compose up -d --build
docker compose ps
```

From `frontend/`:
```bash
npm run typecheck
npm test -- --run
```

## 15. Four-week phase mapping

Always state phase and week together.

| Phase | Week | Technical focus | Required exit |
|---|---|---|---|
| Phase 1 | Week 1 | Repo, Docker services, PostGIS/SeaweedFS, models/migrations, auth/RBAC, projects/contractors, map zones | Admin creates project and persistent valid polygon |
| Phase 2 | Week 2 | Activities/compatibility, work packages, PostGIS conflict query, UTC intervals, advisory lock, dependencies, explainable conflicts | Conflicting reservation blocked; successor readiness enforced |
| Phase 3 | Week 3 | Execution states, upload validation, SeaweedFS, checklist, ONNX CPU integration/evaluation, human decisions, rework and audit | Evidence stored, screened, reviewed and decided by inspector |
| Phase 4 | Week 4 | Integration, error paths, security, tests, UI polish, seed data, measurements, docs and rehearsal | Reproducible end-to-end demonstration |

## 16. Risks and limitations

- Verify model compatibility/inference quality against actual ONNX file and held-out data.
- Pothole screening cannot certify full road construction quality.
- RDD2022 and model weights have separate licensing/attribution conditions; verify before redistribution.
- Public OSM tile service is best-effort, not production tile hosting.
- Test SeaweedFS startup and S3 gateway early.
- Single-node Compose is a demo topology, not high-availability production architecture.
- Application-level append-only audit is not cryptographic tamper-proof storage.
- Proposed performance targets are not achieved results until measured.
