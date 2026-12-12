# AI-01.1: InfraPulse AI Integration Audit & Readiness Report

**Phase / Task:** AI-01.1 — Read-Only AI Integration Audit & Readiness  
**Target Provider / Model:** Cloudflare Workers AI — `@cf/cloudflare/clef-flash`  
**Audit Date:** 2026-12-10  
**Repository Branch:** `v4.0`  
**Mode:** Strictly read-only audit & architecture blueprint (zero runtime, schema, dependency, or environment modifications)

---

## Status Classification Key

- **VERIFIED** — Directly confirmed in repository source files, configuration, schemas, or tool output during this session.
- **PARTIALLY VERIFIED** — Some aspects confirmed in repository files, while other aspects depend on runtime services or unconfigured components.
- **NOT VERIFIED** — Insufficient runtime evidence (for example, live PostgreSQL/Docker checks when the Docker daemon was not running).
- **GAP** — Required capability, configuration, schema field, or safeguard is not currently present.

---

## 1. Executive Summary

InfraPulse has a **production-oriented core platform** for geospatial work-zone coordination, PostGIS 3D conflict detection, private SeaweedFS evidence storage, EXIF-stripped image validation, and Quality Inspector human sign-off, **but zero runtime AI inference capability currently exists**.

Key findings:

1. **No Groq SDK or Legacy LLM Client Exists (`VERIFIED`):** Contrary to assumptions about a prior Groq integration, there is no `groq` package in [requirements.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements.in), [requirements.txt](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements.txt), or [requirements-dev.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements-dev.in), and zero Groq references in `backend/`, `frontend/`, `infrastructure/`, `docs/`, or `git log`.
2. **Legacy AI Scaffold Is YOLOX-S ONNX Pothole Placeholder Only (`VERIFIED`):** Existing AI placeholders—`VISION_*` settings in [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py), [backend/app/vision/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/vision/__init__.py), `AIFinding` in [ai_finding.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/ai_finding.py), and pothole wording in [ScreeningAdvisory.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/components/ui/ScreeningAdvisory.tsx)—assume single-class local YOLOX-S pothole detection, whereas InfraPulse is a **multi-activity infrastructure QA platform** (trenching/excavation, underground utility/cable placement, road restoration, concrete/civil works, safety compliance).
3. **Strong Reusable Evidence & Separation Boundaries (`VERIFIED`):** Upload validation, EXIF orientation transpose, complete metadata stripping, SHA-256 integrity hashing ([image_processor.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/storage/image_processor.py)), private SeaweedFS S3 storage ([seaweedfs_s3.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/storage/seaweedfs_s3.py)), RBAC/contractor scoping ([authorization_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/authorization_service.py)), separate `human_decisions` ([human_inspection_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/human_inspection_service.py)), and isolated advisory evaluation patterns ([geofence_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/geofence_service.py)) are directly reusable.
4. **Cloudflare Readiness Gaps (`GAP`):** `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are not yet modeled in `Settings` or passed in [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml); `httpx` is only a dev dependency ([requirements-dev.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements-dev.in)), not a runtime dependency; `ai_findings` lacks provider/prompt/policy/criterion-assessment metadata; and no AI inspection domain contracts, service layer, or API endpoints exist.

---

## 2. Repository Architecture Overview

InfraPulse is a **three-layer modular monolith** (`VERIFIED`):

| Layer | Technology & Entry Points | Primary Verified Paths |
|---|---|---|
| **Presentation** | React 19, TypeScript, Vite 8, Tailwind CSS v4, TanStack Query, React Router, Leaflet / Geoman | [App.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/app/App.tsx), [apiClient.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/services/apiClient.ts), [HumanInspectionPanel.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/coordination/HumanInspectionPanel.tsx), [ScreeningAdvisory.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/components/ui/ScreeningAdvisory.tsx) |
| **Application & Domain Services** | Python 3.13, FastAPI, Pydantic v2 (`extra="forbid"`), SQLAlchemy 2 ORM + Repositories | [main.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/main.py), [dependencies.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/dependencies.py), [error_handlers.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/error_handlers.py), [evidence_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/evidence_service.py), [human_inspection_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/human_inspection_service.py) |
| **Data & Infrastructure** | PostgreSQL 17 + PostGIS 3.5, Alembic (13 revisions), SeaweedFS S3 (Boto3), Docker Compose | [session.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/db/session.py), [locks.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/db/locks.py), [seaweedfs_s3.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/storage/seaweedfs_s3.py), [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml) |

### Environment & Secrets Architecture (`VERIFIED` / `GAP`)

- **Pydantic Settings Loader (`VERIFIED`):** [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py) defines `Settings(BaseSettings)` using `pydantic-settings==2.16.4` with `SettingsConfigDict(env_file=(str(_REPO_ROOT_ENV), ".env"), env_file_encoding="utf-8", extra="ignore", case_sensitive=True)` and `@lru_cache(maxsize=1) def get_settings()`.
- **Git Ignore Hygiene (`VERIFIED`):** [.gitignore](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.gitignore#L18-L23) ignores `.env`, `.env.*`, `*.pem`, and `*.key`, while keeping `!.env.example`.
- **Frontend Secret Isolation (`VERIFIED`):** [vite.config.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/vite.config.ts) and frontend config files ([mapConfig.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/config/mapConfig.ts), [timezoneConfig.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/config/timezoneConfig.ts), [apiClient.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/services/apiClient.ts)) read only `VITE_*` variables. [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml#L142-L152) passes only `VITE_*` variables to `frontend`.
- **API Health Exposure (`VERIFIED`):** `GET /api/v1/health` in [health.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/routers/health.py#L15-L34) returns only `status`, `service`, `environment`, and `vision_enabled: bool`—never credentials, model paths, or tokens.
- **Cloudflare Environment Variables Missing (`GAP`):** `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are **not referenced anywhere** in `backend/`, `frontend/`, [.env.example](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.env.example), or [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml).
- **Docker Compose Pass-Through (`GAP`):** [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml#L76-L115) passes `backend` variables explicitly via `${VAR:-default}` / `${VAR:?...}` without `env_file`, so `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` will not reach the containerized backend unless explicitly added to `services.backend.environment` (e.g., `CLOUDFLARE_ACCOUNT_ID: ${CLOUDFLARE_ACCOUNT_ID:-}` and `CLOUDFLARE_API_TOKEN: ${CLOUDFLARE_API_TOKEN:-}`).
- **Safe Missing-Credential Detection (`GAP` / `VERIFIED` pattern):** `Settings` already validates `JWT_SECRET_KEY` and `APP_TIMEZONE` without echoing secret values ([config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py#L150-L189)), and `EmailService` checks `SMTP_ENABLED` + non-empty `SMTP_HOST`/`SMTP_FROM_EMAIL` ([email_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/email_service.py#L38-L49)). No validator currently validates `CLOUDFLARE_ACCOUNT_ID` or `CLOUDFLARE_API_TOKEN` (note: because `Settings.case_sensitive=True` and `extra="ignore"`, `Settings` currently ignores `CLOUDFLARE_*` env vars completely).

---

## 3. Existing AI Implementation Inventory

| Area | Current State | Status | Exact File Paths & Symbols |
|---|---|---|---|
| **Database ORM Model** | `AIFinding` (`ai_findings` table) exists with `evidence_id`, `model_name`, `model_version`, `preprocessing_version`, `status` (`PENDING`/`COMPLETED`/`FAILED`), `detections_json` (JSONB), `error_code`, `error_message`, `started_at`, `completed_at`, `created_at`. | **VERIFIED** | [ai_finding.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/ai_finding.py), [evidence.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/evidence.py#L102-L105) |
| **Pydantic Schemas** | No schemas exist for AI screening requests, findings, or advisory DTOs. | **GAP** | Absent from `backend/app/schemas/` ([evidence.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/schemas/evidence.py), [inspection.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/schemas/inspection.py)) |
| **API Routes & Services** | No AI endpoints, no AI repository, no AI service or orchestration. `HumanInspectionService` explicitly ignores `ai_findings`. | **GAP** | [api/v1/routers/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/routers/__init__.py), [human_inspection_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/human_inspection_service.py#L283) |
| **Vision Package** | Empty placeholder package with 1-line docstring: `"""Computer vision adapter package (ONNX Runtime CPU in Phase 3)."""` | **VERIFIED** | [backend/app/vision/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/vision/__init__.py#L1) |
| **Groq SDK / Client** | Zero occurrences in dependencies, source code, docs, or git commit history. | **VERIFIED (Absent)** | [requirements.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements.in), [requirements.txt](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements.txt), [requirements-dev.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements-dev.in) |
| **Feature Flag & Vision Config** | `VISION_ENABLED: bool = False`, plus 9 ONNX/YOLOX-specific keys (`VISION_MODEL_PATH`, `VISION_MODEL_NAME`, `VISION_MODEL_VERSION`, `VISION_CONFIDENCE_THRESHOLD`, `VISION_INPUT_WIDTH`, `VISION_INPUT_HEIGHT`, `VISION_TIMEOUT_SECONDS`, `VISION_MAX_CONCURRENCY`, `VISION_EXECUTION_PROVIDER`). Exposed via `HealthResponse.vision_enabled`. | **VERIFIED** | [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py#L90-L100), [health.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/routers/health.py#L21-L34), [.env.example](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.env.example#L67-L82), [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml#L106-L115) |
| **Lifecycle Statuses & Error/Retry** | DB constraint enforces `status IN ('PENDING', 'COMPLETED', 'FAILED')`. Zero runtime state transitions, retries, or error mapping implemented. | **PARTIALLY VERIFIED** | [ai_finding.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/ai_finding.py#L23-L26) |
| **Frontend AI Contract & UI** | `ScreeningAdvisory` renders static `AI ADVISORY — NON-BINDING` / `Screening unavailable` / pothole message above `HUMAN INSPECTION DECISION` inside `HumanInspectionPanel`. Zero AI TypeScript types or API calls exist. | **VERIFIED** | [ScreeningAdvisory.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/components/ui/ScreeningAdvisory.tsx#L4-L20), [HumanInspectionPanel.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/features/coordination/HumanInspectionPanel.tsx#L684-L686), [PresentationContracts.test.tsx](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/components/ui/PresentationContracts.test.tsx#L31-L39), [workPackageApi.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/frontend/src/services/workPackageApi.ts) |
| **Tests & Fixtures** | All test settings force `VISION_ENABLED=False`; schema tests verify `ai_findings` vs `human_decisions` separation & status constraint; inspection tests prove `PENDING`/`FAILED` `AIFinding` rows never block QA. | **VERIFIED** | [conftest.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/conftest.py#L34-L35), [test_health.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_health.py#L19-L29), [test_models_and_schema.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_models_and_schema.py#L117-L140), [test_human_inspection_decisions.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_human_inspection_decisions.py#L374-L395) |
| **Migrations** | `ai_findings` created in initial revision `d0cbec7f6c49`; no subsequent AI revisions. | **VERIFIED** | [d0cbec7f6c49_initial_schema_and_reference_data.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/migrations/versions/d0cbec7f6c49_initial_schema_and_reference_data.py#L352-L370) |

**Observed Config Drift (`VERIFIED`):** Defaults differ across [.env.example](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.env.example#L60-L81), [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py#L79-L100), and [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml#L101-L115): e.g., `MAX_IMAGE_WIDTH` (`12000` vs `4096`), `MAX_IMAGE_PIXELS` (`40000000` vs `16777216`), `VISION_MODEL_PATH` (`yolox-s-pothole.onnx` vs `yolox_s_pothole.onnx`), `VISION_TIMEOUT_SECONDS` (`20` vs `15`), `VISION_MAX_CONCURRENCY` (`1` vs `2`).

---

## 4. Provider-Specific vs. Reusable Component Analysis

| Component | Classification | Recommendation | Rationale & Evidence |
|---|---|---|---|
| `Evidence`, `EvidenceRequirement`, `EvidenceSubmission`, `HumanDecision`, `AuditEvent` models & tables | **Reusable Business Logic** | **Retain** | Provider-agnostic domain model with strict separation between evidence, checklists, human decisions, and append-only audit logs (`test_models_and_schema.py`). |
| `image_processor.py` (`read_upload_bounded`, `validate_and_normalize_image`, `_strip_metadata_from_image`, `build_evidence_object_key`) | **Reusable Infrastructure** | **Retain & Extend** | Already validates MIME/magic bytes/pixels, applies EXIF orientation, strips EXIF/ICC/XMP, and computes immutable `sha256`. Add a *separate* in-memory AI derivative helper later rather than modifying original bytes. |
| `seaweedfs_s3.py` (`EvidenceObjectStorage`, `SeaweedFSStorageClient`, typed `Storage*Error`) | **Reusable Infrastructure** | **Retain** | Protocol-based S3 abstraction with explicit failure exceptions (`StorageUnavailableError`, `StorageObjectNotFoundError`) enables safe private image retrieval for AI workers and clean test doubles. |
| `GeofenceService.evaluate_for_evidence` pattern | **Reusable Architectural Pattern** | **Adapt Pattern** | Demonstrates non-blocking post-commit advisory evaluation with sequence tracking, fallback `*_FAILED` persistence, and safe `audit_events` logging without rolling back uploaded evidence. |
| `audit_sanitizer.py` (`FORBIDDEN_EXACT_KEYS`, `FORBIDDEN_SUFFIXES`, `_BEARER_PATTERN`) | **Reusable Security Guard** | **Retain & Extend** | `_token` suffix already blocks `cloudflare_api_token`; `_BEARER_PATTERN` blocks Bearer leaks. Extend with base64/image-payload and Cloudflare header/account safeguards. |
| `ScreeningAdvisory.tsx` & `PresentationContracts.test.tsx` | **Reusable UI Shell (Wording Coupled)** | **Adapt Later** | Preserves `AI ADVISORY — NON-BINDING` and `FAILED != clean` invariants, but copy (`"Automated pothole screening"`) is pothole-specific and must generalize to infrastructure inspection criteria once AI UI is built. |
| `AIFinding` (`ai_findings`) table | **Partially Reusable (Coupled Column Naming)** | **Evolve via Migration** | `status` (`PENDING`/`COMPLETED`/`FAILED`), `evidence_id` FK, `model_name`, `model_version`, `preprocessing_version`, `error_code`, `error_message`, timestamps are reusable. `detections_json` naming reflects bounding-box object detection; needs additive columns for `provider_name`, `policy_version`, `prompt_version`, `assessment_status`, structured criteria results, `evaluation_sequence`, `latency_ms`, `usage_json`. |
| `VISION_MODEL_PATH`, `VISION_INPUT_WIDTH`, `VISION_INPUT_HEIGHT`, `VISION_CONFIDENCE_THRESHOLD`, `VISION_EXECUTION_PROVIDER=CPUExecutionProvider` | **Provider-Specific (ONNX/YOLOX)** | **Isolate / Retire Later** | Coupled to local YOLOX-S ONNX tensor execution; keep `VISION_ENABLED=False` intact during migration and replace or scope behind provider configuration in later AI phases. |
| `backend/app/vision/__init__.py` | **Legacy Placeholder** | **Isolate / Replace** | Currently 1-line ONNX comment; replace or refactor into clean domain/application/provider/infrastructure modules when AI-01.2+ begins. |

---

## 5. Evidence Pipeline Findings (End-to-End Audit)

Verified against [evidence.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/api/v1/routers/evidence.py), [image_processor.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/storage/image_processor.py), [seaweedfs_s3.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/storage/seaweedfs_s3.py), and [evidence_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/evidence_service.py):

1. **Upload Entrypoint (`VERIFIED`):** `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence` (`upload_work_package_evidence`) reads multipart `requirement_id`, `file`, and optional `location_metadata` via async `read_upload_bounded` (64 KiB chunks, `MAX_UPLOAD_BYTES`), then runs `EvidenceService.upload_evidence` via `run_in_threadpool`.
2. **Layered Validation (`VERIFIED`):** Pre-flight checks writable project, active `FIELD_ENGINEER` + active `Contractor` + active `ProjectContractor`, `WorkPackage.status == "EVIDENCE_PENDING"`, applicable active `EvidenceRequirement`, and `parse_and_validate_location_metadata`. Image validation checks non-empty, byte limit, magic bytes (`\xff\xd8\xff` or `\x89PNG\r\n\x1a\n`), declared MIME match, extension allowlist (`.jpg`/`.jpeg`/`.png`), Pillow decode with `DecompressionBombWarning` promoted to error, and width/height/pixel bounds before and after orientation transpose.
3. **EXIF Stripping (`VERIFIED`):** `validate_and_normalize_image` runs `ImageOps.exif_transpose(img)` and `_strip_metadata_from_image`, which copies raw pixels via `Image.frombytes(...)` and re-encodes JPEG (`quality=92, optimize=True`) or PNG (`optimize=True`) with **zero EXIF, GPS, ICC, XMP, or text metadata**.
4. **SHA-256 Generation & Verification (`VERIFIED`):** `hashlib.sha256(normalized_bytes).hexdigest()` is computed on the **EXIF-stripped normalized bytes** and persisted in `evidence.sha256` (`char_length(sha256) = 64`). Both `download_evidence_content` and `submit_for_inspection` re-read bytes from SeaweedFS and verify both `sha256` and `size_bytes`.
5. **Private SeaweedFS Storage (`VERIFIED`):** `SeaweedFSStorageClient` writes to private bucket `infrapulse-evidence` under server-generated key `projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{ext}` **before** DB commit (`put_object`), with compensating `delete_object` if the DB transaction fails.
6. **Retrieval (`VERIFIED`):** `GET /api/v1/projects/{project_id}/evidence/{evidence_id}/content` streams validated bytes from `SeaweedFSStorageClient.get_object` with `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, and `ETag: "{sha256}"`. No presigned URLs are exposed to browsers.
7. **RBAC Enforcement (`VERIFIED`):** Upload requires `RoleCode.FIELD_ENGINEER` (`require_project_roles`); read/download requires `Permission.EVIDENCE_READ` (`require_project_permission`); `AuthorizationService.enforce_contractor_scope(..., require_engineer_assignment=True)` restricts `FIELD_ENGINEER` to own assigned packages, `CONTRACTOR_SUPERVISOR` to own contractor, and returns HTTP `404` across project boundaries.
8. **MIME & File Size Limits (`VERIFIED`):** `ALLOWED_IMAGE_TYPES = ["image/jpeg", "image/png"]`, `MAX_UPLOAD_BYTES = 10_485_760` (10 MiB); pixel limits enforced via `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`.
9. **Reusable Image Utilities (`VERIFIED`):** `Pillow==12.3.0`, `_PILLOW_GLOBAL_CONFIG_LOCK`, `ImageValidationError`, and `_strip_metadata_from_image` provide a safe foundation for generating a **separate in-memory AI derivative** (downscaled/compressed to provider payload limits) without touching `original.{ext}` or `evidence.sha256`.
10. **Metadata Separation (`VERIFIED`):** Self-reported GPS lives strictly in `evidence_locations` ([evidence_location.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/evidence_location.py)); PostGIS checks live in `evidence_geofence_checks` ([evidence_geofence_check.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/evidence_geofence_check.py)); SeaweedFS stores only EXIF-stripped pixels.

### Safest Integration Point & Data Minimization

- **Integration Point:** Do **not** call an external AI API inside the `upload_evidence` lock/write path (that would couple uploads to third-party latency and break offline/deterministic upload reliability). Instead, integrate AI screening **after** `Evidence` commit—either as (a) an explicit post-commit non-blocking advisory dispatch or `submit_for_inspection` trigger (mirroring `GeofenceService.evaluate_for_evidence` isolation) and/or (b) an authorized on-demand/retry endpoint—reading stored normalized bytes from `EvidenceObjectStorage` (`object_key`) and verifying `sha256` before constructing an in-memory derivative.
- **Data Minimization Boundary:** Send **only**:
  - Derivative image bytes derived from already EXIF-stripped `original.{ext}`
  - Activity context (`activity_code`, `activity_name`) and requirement visual criteria (`requirement.code`, `label`, `description`, `photo_guidance`)
  - **Never send:** `evidence_locations` (GPS lat/lon/accuracy), `users` (uploader/engineer/inspector names or emails), `contractors` names, `project` identifiers/locations, `work_zones` geometry, `object_key`, or `original_filename`.

---

## 6. Infrastructure Inspection Requirements Analysis

### What Already Exists vs. What Is Missing

- **Existing Multi-Activity Catalog (`VERIFIED`):** `activity_types` seeds `ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, and `ROAD_RESTORATION`, and supports project-scoped custom `ActivityType` rows ([activity_type.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/activity_type.py)).
- **Existing Activity-Specific Photographic Checklists (`VERIFIED`):** `evidence_requirements` + migration `f9273ecd87a9` already seed 9 detailed global baseline requirements across trenching/excavation (`TRENCH_MARKOUT`, `ACTIVE_EXCAVATION_SAFETY`, `TRENCH_COMPLETION`), utility/cable placement (`TRENCH_BEDDING`, `CONDUIT_PLACEMENT`, `WARNING_TAPE_LAYER`), and road resurfacing (`BEFORE_RESTORATION`, `COMPLETED_SURFACE`, `FINAL_WIDE_VIEW`), plus `ChecklistAdminService` for project-level overrides/additions ([checklist_admin_service.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/services/checklist_admin_service.py)).
- **Missing AI Inspection Domain Constructs (`GAP`):**
  1. No mapping from `ActivityType` / `EvidenceRequirement` codes to structured **visual inspection criteria** or **Clef decision questions**.
  2. No domain assessment vocabulary (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, `NOT_VISUALLY_VERIFIABLE`).
  3. No distinction in metadata between **visually verifiable** vs **instrument/document-only** vs **deterministic backend** checks.
  4. No versioned prompt/policy catalog (`prompt_version`, `policy_version`).

### Separation of Verification Responsibilities

| Category | Examples in InfraPulse | Owner |
|---|---|---|
| **1. Visual Checks AI Can Assist With** | Presence of perimeter barriers/shoring (`ACTIVE_EXCAVATION_SAFETY`), spoil-pile setback visible, warning tape centered above conduit (`WARNING_TAPE_LAYER`), conduit couplers/spacers visible (`CONDUIT_PLACEMENT`), surface flushness/sealed joints/cleared debris (`COMPLETED_SURFACE`, `FINAL_WIDE_VIEW`), concrete formwork/honeycombing visibility. | Advisory AI Provider (`ai_findings` only; mapped to `VISIBLY_SATISFIED` / `VISIBLE_ISSUE` / `INCONCLUSIVE` / `INSUFFICIENT_EVIDENCE`) |
| **2. Deterministic Backend Checks** | Magic bytes, MIME/extension match, max pixels/bytes, EXIF stripping, SHA-256 integrity, checklist completeness (`mandatory_satisfied == mandatory_total`), 3D PostGIS reservation conflicts, `evidence_geofence_checks`, predecessor `ACCEPTED` dependency gates, UTC schedule bounds. | Backend Services & PostgreSQL/PostGIS (`EvidenceService`, `GeofenceService`, `DependencyService`, `WorkRequestService`) |
| **3. Instrument / Documentary Checks (Not Visually Verifiable by AI Alone)** | Exact trench depth unless calibrated gauge clearly legible (`TRENCH_COMPLETION`), Proctor/soil compaction percentage, concrete compressive strength / slump, electrical continuity / megger / pressure tests, asphalt core thickness/temperature, subsurface utility clearance permits. | Field instruments, test certificates, or explicit `NOT_VISUALLY_VERIFIABLE` AI classification |
| **4. Authoritative QA Acceptance & Rework** | `ACCEPTED`, `REWORK_REQUIRED`, `rework_reasons`, unlocking dependent downstream `WorkPackage` readiness, and any downstream commercial/milestone progression. | **Exclusively `QUALITY_INSPECTOR`** via `HumanInspectionService.record_decision` → `human_decisions` |

---

## 7. Database and Migration Findings

### Schema Audit (`ai_findings` and Related Tables)

- **Existing `ai_findings` Columns (`VERIFIED`):**
  - `id` (`Uuid` PK)
  - `evidence_id` (`Uuid` FK `evidence.id`, `ON DELETE CASCADE`, indexed `ix_ai_findings_evidence_id`)
  - `model_name` (`String(120)`, not null)
  - `model_version` (`String(64)`, not null)
  - `preprocessing_version` (`String(32)`, not null)
  - `status` (`String(32)`, `PENDING | COMPLETED | FAILED`, `CheckConstraint valid_ai_finding_status`, indexed `ix_ai_findings_status`)
  - `detections_json` (`JSONB`, nullable)
  - `error_code` (`String(64)`, nullable)
  - `error_message` (`Text`, nullable)
  - `started_at`, `completed_at`, `created_at` (`DateTime(timezone=True)`)
- **Assessment Against Future Requirements (`VERIFIED` / `GAP`):**
  - **Evidence Reference (`VERIFIED`):** `evidence_id` FK links directly to `evidence` (and via joins to `submission_id`, `work_package_id`, `requirement_id`).
  - **Execution Statuses (`VERIFIED`):** `PENDING`, `COMPLETED`, `FAILED` are sufficient for job execution state, provided domain visual verdicts (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, `NOT_VISUALLY_VERIFIABLE`) are stored as structured result fields inside a `COMPLETED` finding—never merged into `status` or `human_decisions`.
  - **Provider Coupling & Missing Audit Columns (`GAP`):**
    1. No `provider_name` (e.g., `cloudflare_workers_ai`) column.
    2. No `policy_version` or `prompt_version` columns.
    3. `detections_json` is semantically coupled to bounding-box object detection (`yolox-s-pothole`); normalized infrastructure inspection needs structured criterion-level results (`overall_assessment`, `criteria_results`, summary/confidence/caveats) either in a new `findings_json` / `assessment_json` column or versioned schema inside JSONB.
    4. No `evaluation_sequence` / retry lineage or `request_id` / `latency_ms` / `usage_json` / `evidence_sha256` snapshot column (compare `evidence_geofence_checks`, which stores `evaluation_sequence`, `zone_geometry_sha256`, `trigger_source`, and `evaluated_by_user_id`).
    5. No `requirement_code` / `activity_code` / `submission_id` snapshot on `ai_findings` (helpful if checklist overrides evolve later, though `evidence_submissions.checklist_snapshot_json` already snapshots submitted requirements).
  - **Human Decision Isolation (`VERIFIED`):** `ai_findings` and `human_decisions` have zero foreign keys between them (`test_models_and_schema.py#L117-L125`).

### Migration History & Permissions Audit

- **Revision Chain (`VERIFIED` via `alembic history` & `alembic heads`):** Linear 13-revision chain from `<base> -> d0cbec7f6c49` through `1d3d5454f0cd (head)` (`add_evidence_geofence_checks_table`). No multiple heads or broken `down_revision` links in migration scripts.
- **Role Grants Pattern (`VERIFIED`):** [provision_db_roles.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/scripts/provision_db_roles.py#L265-L297) grants `SELECT, INSERT, UPDATE, DELETE` to `infrapulse_runtime` on all existing tables except `audit_events` (`SELECT, INSERT`) and `alembic_version` (`SELECT`). Later migrations (`8aeb8bf02078`, `acb0602c15f1`, `1d3d5454f0cd`) include `DO $$ ... GRANT ... TO infrapulse_runtime` blocks for new tables. Any new AI tables in future migrations **must** include this grant block.
- **Live Schema Parity (`NOT VERIFIED`):** `alembic -c backend/alembic.ini check` could not complete because Docker Desktop / PostgreSQL was not running during the audit.
- **Minor Doc Drift (`VERIFIED`):** [models/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/__init__.py#L1) docstring reads `"all 17 core tables"`, whereas `__all__` and `EXPECTED_TABLES` in [test_models_and_schema.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_models_and_schema.py#L19-L45) contain **23** tables.

---

## 8. Cloudflare Integration Readiness (`@cf/cloudflare/clef-flash`)

Target endpoint pattern:
`POST https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/@cf/cloudflare/clef-flash`

| Requirement | Current Readiness | Status | Notes |
|---|---|---|---|
| **Credentials (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`)** | Not declared in `Settings`, `.env.example`, or `docker-compose.yml` | **GAP** | Developer already configured `.env`; code must bind exact names without renaming or adding aliases. |
| **Bearer Auth & Endpoint Builder** | Not implemented | **GAP** | Must live solely inside Cloudflare provider adapter, never leaked into logs, exceptions, or `audit_events`. |
| **Async HTTP Client (`httpx`)** | `httpx==0.29.0` exists only in `requirements-dev.in` / `requirements-dev.txt` | **GAP** | Must promote `httpx` to `backend/requirements.in` and re-compile `backend/requirements.txt` in implementation phase; manage shared `httpx.AsyncClient` lifecycle on FastAPI `app.state`/lifespan for connection reuse. |
| **Clef Decision-Question Mapping** | No domain-to-Clef prompt/question mapper exists | **GAP** | Must translate InfraPulse `ActivityType` + `EvidenceRequirement` visual criteria into deterministic structured prompts/decision questions and strict output schemas. |
| **Response Parsing & Normalization** | Not implemented | **GAP** | Must validate untrusted external JSON strictly with Pydantic v2 (`extra="ignore"` or explicit schema validation) and map to InfraPulse assessment vocabulary (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, `NOT_VISUALLY_VERIFIABLE`). |
| **Error Mapping, Timeouts, Retries** | Not implemented | **GAP** | Must distinguish 401/403 auth/permission, 400/422 validation (non-retryable), 429 rate-limit (`Retry-After` aware), 5xx/network/timeout (bounded retry with exponential backoff + jitter), all mapping to `status="FAILED"` with safe `error_code` and `error_message`. |
| **Usage & Latency Metadata** | No storage columns in `ai_findings` | **GAP** | Needs additive columns or structured metadata persistence for latency ms, token/usage counts, model identifier, and request correlation. |

---

## 9. Security & Privacy Assessment

| Control | Current State | Status | Evidence & Gap Notes |
|---|---|---|---|
| **Backend-Only Credentials** | `.gitignore` excludes `.env`; frontend only uses `VITE_*`; `config.py` loads `.env` server-side. | **PARTIALLY VERIFIED** | Pattern is sound (`VERIFIED`), but `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are not yet wired (`GAP`). |
| **Least-Privilege API Token** | Token scope is external to repo; backend only needs Workers AI Run permission. | **NOT VERIFIED** | Must be verified operationally in Cloudflare dashboard; backend cannot inspect token scopes without API calls. |
| **No GPS / PII Sent to AI Provider** | `evidence_locations` is separate from EXIF-stripped SeaweedFS image bytes. | **VERIFIED (Pipeline) / GAP (AI Adapter)** | Image bytes are already EXIF/GPS-stripped (`image_processor.py`). Future AI orchestration must enforce an explicit allowlisted DTO excluding `evidence_locations`, `users`, `contractors`, `work_zones`, `object_key`, and `original_filename`. |
| **No Base64 Image or Raw Payload Logging** | [logging.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/logging.py) formats JSON logs; [audit_sanitizer.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/audit_sanitizer.py) rejects `raw_bytes`, `file_bytes`, `*_token`, `*_secret`, `Bearer ...` in `audit_events`. | **PARTIALLY VERIFIED** | `audit_sanitizer.py` blocks tokens and bytes in `audit_events`, **but** Python `logger` has no automated base64/payload redaction filter (`GAP`). Provider adapter must never log request bodies, base64 strings, headers, or unredacted raw provider payloads. |
| **Original Evidence Immutability** | `original.{ext}` in SeaweedFS + `evidence.sha256` checked on download and submission. | **VERIFIED** | Future AI resizing/re-encoding must occur strictly as an ephemeral or separate derivative, never overwriting `original.{ext}` or `evidence.sha256`. |
| **AI vs. Human Decision Separation** | Separate tables (`ai_findings` vs `human_decisions`), `QUALITY_INSPECTOR`-only `inspection:decide`, `HumanInspectionService` ignores `ai_findings`. | **VERIFIED** | Must preserve invariant: AI adapter/service has zero write path to `human_decisions` or `work_packages.status`. |
| **Auditability of Provider, Model & Policy Versions** | `ai_findings` stores `model_name`, `model_version`, `preprocessing_version` only. | **GAP** | Missing `provider_name`, `policy_version`, `prompt_version`, and AI lifecycle `audit_events` actions (`AI_SCREENING_COMPLETED`, `AI_SCREENING_FAILED`, etc.). |
| **Feature Flag Default Disabled** | `VISION_ENABLED: bool = False` in `config.py`, `.env.example`, `docker-compose.yml`, and test fixtures. | **VERIFIED** | Keep disabled (`AI_ENABLED=false` / `VISION_ENABLED=false`) until evaluation & safety gates pass. |

---

## 10. Reliability & Performance Gap Analysis

| Requirement | Existing Capability | Gap |
|---|---|---|
| **Async HTTP Client & Connection Reuse** | FastAPI async route support (`upload_work_package_evidence` is `async def`); `httpx` in dev deps only. | **GAP:** No runtime `httpx` dependency, no shared `httpx.AsyncClient` managed via FastAPI lifespan (`app.state`), and existing `dependencies.py` services are synchronous (`Session`). |
| **Explicit Connect & Read Timeouts** | `SeaweedFSStorageClient` sets `connect_timeout=5, read_timeout=15` (`Boto3`); `EmailService` sets `SMTP_TIMEOUT_SECONDS=10`. | **GAP:** No Cloudflare HTTP connect/read/write/pool timeout configuration or `httpx.Timeout` wrapper. |
| **Bounded Concurrency** | `VISION_MAX_CONCURRENCY` setting exists in `config.py` (unused). | **GAP:** No `asyncio.Semaphore` or worker concurrency limiter implemented; unbounded outbound AI fan-out could exhaust sockets or hit Cloudflare 429 limits. |
| **Bounded Retries with Exponential Backoff & Jitter** | `Boto3` uses `retries={"max_attempts": 2, "mode": "standard"}` for S3 only. | **GAP:** No retry policy with exponential backoff + jitter for transient Cloudflare 429 / 5xx / timeout errors, and no retry-budget cap to avoid tying up request handlers. |
| **Error Classification (401/403 vs 422 vs 429 vs 5xx)** | `AppError` envelope in `error_handlers.py` maps domain errors cleanly to HTTP status codes. | **GAP:** No provider exception hierarchy separating auth/config failures, malformed request/schema errors, rate limits, timeouts, and transient upstream failures. |
| **Provider Failure Isolation** | `GeofenceService.evaluate_for_evidence` commits upload first and isolates advisory failures in a separate rollback/fallback flow. | **GAP:** AI screening is not wired; must guarantee that Cloudflare outages, invalid JSON, or timeouts persist `AIFinding(status="FAILED")` without failing evidence upload, submission, or human inspection. |
| **Database Connection Pool & Sync/Async Boundary** | `session.py` uses synchronous `psycopg` (`pool_pre_ping=True`). | **GAP:** Calling async `httpx` while holding a sync SQLAlchemy DB session/connection or advisory lock would risk pool exhaustion under slow external AI latency. DB reads/writes must happen *around* (never *across*) the external HTTP call. |

---

## 11. Testing Infrastructure Assessment

### Observed Conventions (`VERIFIED`)

- **Runner & Scope:** `pytest==9.2.0` (`pyproject.toml` sets `pythonpath = ["."]`, `testpaths = ["tests"]`).
- **Database Isolation:** [conftest.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/conftest.py) binds all pytest runs via `pytest_configure` to `TEST_DB_NAME` (`infrapulse_test`) using [db_cleanup.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/db_cleanup.py). **Important caveat:** Because `pytest_configure` unconditionally calls `ensure_test_database_ready()`, even pure unit tests currently require a live PostgreSQL instance unless `pytest` configuration/test layout decouples pure unit tests or runs with DB available.
- **Transaction Rollback Pattern:** Tests use `db_connection` + `Session(..., join_transaction_mode="create_savepoint")` (`test_evidence_storage_and_checklist.py`, `test_timezone_config.py`), while committed concurrency tests clean up via `delete_test_audit_events`.
- **Storage Doubles & API Testing:** FastAPI `TestClient` (`httpx`) overrides `get_db_session` and `get_evidence_storage` (`InMemoryEvidenceStorage`).
- **Config Validation Testing:** Direct `Settings(...)` instantiation + `pytest.raises(ValidationError)` ([test_timezone_config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_timezone_config.py#L48-L50)).
- **Async Testing Gap (`GAP`):** Neither `pytest-asyncio` nor `anyio` pytest fixtures are in [requirements-dev.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements-dev.in); `httpx.MockTransport` is available in `httpx==0.29.0` for deterministic offline HTTP mocking without network calls.
- **Frontend Testing (`VERIFIED`):** Vitest `5.1.2` + Testing Library (`PresentationContracts.test.tsx`, `npm run typecheck`, `npm run lint`).

### Recommended Tests for Future AI Phases (Offline / Mocked, Zero Real Credentials)

1. **Provider-Independent Contract Tests:** Validate domain assessment enums (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, `NOT_VISUALLY_VERIFIABLE`), strict `extra="forbid"` / schema validation, and provider registry resolution.
2. **Configuration & Secret Hygiene Tests:** Missing `CLOUDFLARE_ACCOUNT_ID` / `CLOUDFLARE_API_TOKEN` when Cloudflare provider enabled fails validation cleanly without printing secret values; `HealthResponse` never exposes credentials.
3. **Cloudflare Request Mapping Tests (`httpx.MockTransport`):** Verify exact URL (`.../accounts/{id}/ai/run/@cf/cloudflare/clef-flash`), Bearer header, Clef decision-question payload, and **zero GPS/PII/object-key fields** in outbound JSON.
4. **Cloudflare Response Mapping & Invalid Payload Tests:** Valid Clef responses normalize accurately; malformed JSON, unexpected keys, missing fields, or invalid enum values map to `status="FAILED"` (`invalid_provider_response`) and **never** map to `VISIBLY_SATISFIED` or clean.
5. **Auth, Permission & Rate-Limit Error Tests:** Mocked HTTP `401`/`403` (non-retryable auth error), `400`/`422` (non-retryable request error), `429` (bounded retry respecting backoff/cap), and `500`/`503` (bounded retry then `FAILED`).
6. **Timeout & Concurrency Bound Tests:** Mocked slow transport triggers `connect`/`read` timeout (`FAILED`); concurrent calls obey `Semaphore` max concurrency.
7. **Evidence Integrity & Derivative Tests:** AI derivative resizing preserves original SeaweedFS bytes and `evidence.sha256` unchanged; corrupt/tampered S3 object fails checksum before provider call.
8. **Provider Failure Isolation & Human Decision Immutability Tests:** Cloudflare outage/timeout does not block evidence upload, `submit-for-inspection`, or `QUALITY_INSPECTOR` `ACCEPTED`/`REWORK_REQUIRED` decisions; AI execution never writes `human_decisions` or mutates `work_packages.status`.
9. **Work-Package Criterion Evaluation Tests:** Different activities (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`, concrete/safety items) resolve distinct visual criteria vs `NOT_VISUALLY_VERIFIABLE` instrument checks.
10. **Migration Parity & Grants Tests:** Verify new `ai_findings` columns/tables grant `SELECT, INSERT, UPDATE, DELETE` to `infrapulse_runtime` and pass `alembic check`.

---

## 12. Recommended Provider-Independent Architecture

To replace local pothole detection with a **provider-independent infrastructure visual QA engine** inside the existing FastAPI modular monolith (without microservices, Redis, Celery, or message brokers):

### 1. Domain Layer (`backend/app/ai/domain/`)
- **Canonical Vocabulary:**
  - Execution status (DB lifecycle): `PENDING`, `COMPLETED`, `FAILED`.
  - Visual criterion verdict (advisory domain outcome): `VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, `NOT_VISUALLY_VERIFIABLE`.
- **Inspection Criteria & Policy Mapping:** Maps `(activity_code, requirement_code)` plus `EvidenceRequirement` text (`label`, `description`, `photo_guidance`) to structured `VisualInspectionCriterion` specs—explicitly marking instrument/documentary checks as non-visual (`NOT_VISUALLY_VERIFIABLE`) rather than asking an AI model to guess subsurface density or strength.
- **Advisory Invariant:** Pure domain models carry no dependency on Cloudflare, SQLAlchemy, or `human_decisions`.

### 2. Application Layer (`backend/app/ai/application/` & `backend/app/services/ai_inspection_service.py`)
- **Orchestration Flow (No DB Transaction Held Across Network I/O):**
  1. Authorize access / validate `Evidence` (`status == "STORED"`), load sanitized activity + requirement context (strip all GPS, user PII, contractor, zone, and storage keys).
  2. Insert `AIFinding(status="PENDING", ...)` with `provider_name`, `model_name`, `model_version`, `policy_version`, `prompt_version` and commit short transaction.
  3. Fetch EXIF-stripped image from `EvidenceObjectStorage`, verify `sha256` against `evidence.sha256`, and generate an **in-memory AI derivative** (`ai_image_prep.py`).
  4. Execute `VisionProvider.analyze(request)` asynchronously under bounded concurrency (`asyncio.Semaphore`) and explicit timeouts.
  5. Normalize and validate provider output against domain policy; open a short DB transaction to update `AIFinding` (`COMPLETED` with structured results + latency/usage metadata, or `FAILED` with safe `error_code`/`error_message`) and append an `audit_events` record.
- **No Write Path to QA Decisions:** Service never imports `HumanDecisionRepository` or mutates `WorkPackage.status`.

### 3. Provider Integration Layer (`backend/app/ai/providers/`)
- **`VisionProvider` Protocol (`base.py`):** Accepts normalized `VisionInspectionRequest` (sanitized criteria + derivative image bytes/MIME) and returns `NormalizedVisionResponse` (criterion assessments + provider/model/usage/latency metadata) or raises typed `VisionProviderError` (`VisionAuthError`, `VisionRateLimitError`, `VisionTimeoutError`, `VisionInvalidResponseError`, `VisionUpstreamError`).
- **Provider Registry (`registry.py`):** Resolves configured provider (`cloudflare`, `disabled`, or future providers like local ONNX/custom HTTP) from `Settings` without changing application or domain logic.
- **Cloudflare Clef Adapter (`cloudflare_clef.py`):** Isolates `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `POST .../accounts/{ACCOUNT_ID}/ai/run/@cf/cloudflare/clef-flash`, Clef decision-question formatting, response parsing, error mapping, and bounded retry with exponential backoff + jitter.

### 4. Infrastructure Layer (`backend/app/ai/infrastructure/`, `storage/`, `repositories/`, `core/`)
- **Private Evidence Retrieval:** Reuses `EvidenceObjectStorage` (`SeaweedFSStorageClient`) with SHA-256 verification before inference.
- **Image Derivative Preparation:** Reuses Pillow + `_PILLOW_GLOBAL_CONFIG_LOCK` to resize/re-encode ephemeral AI input bytes without altering `original.{ext}`.
- **Configuration & HTTP Lifecycle:** `Settings` holds `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, and future AI settings (`AI_ENABLED` / `VISION_ENABLED`, provider selector, model ID, timeouts, concurrency); FastAPI lifespan owns shared `httpx.AsyncClient`.
- **Persistence:** `AIFindingRepository` manages `ai_findings` rows; `AuditRepository` logs sanitized AI lifecycle events.

---

## 13. Proposed Directory Structure

Aligned with InfraPulse's existing `backend/app/` conventions (`api/v1/routers/`, `core/`, `models/`, `repositories/`, `schemas/`, `services/`, `storage/`):

```text
backend/app/
├── ai/                                  # Replaces/supersedes empty app/vision/ placeholder
│   ├── __init__.py
│   ├── domain/
│   │   ├── __init__.py
│   │   ├── criteria.py                  # Work-package & requirement visual criteria catalog
│   │   ├── policy.py                    # Advisory policy versions & non-visual rules
│   │   └── vocabulary.py                # VISIBLY_SATISFIED / VISIBLE_ISSUE / etc. enums
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── base.py                      # VisionProvider Protocol + normalized request/response DTOs
│   │   ├── errors.py                    # Provider-agnostic error hierarchy
│   │   ├── registry.py                  # Config-driven provider lookup
│   │   └── cloudflare_clef.py           # @cf/cloudflare/clef-flash HTTP adapter, retries, parser
│   └── infrastructure/
│       ├── __init__.py
│       └── image_derivative.py          # In-memory Pillow AI derivative (preserves original SHA-256)
├── api/v1/routers/
│   └── ai_inspection.py                 # Future AI advisory read / trigger / retry endpoints
├── repositories/
│   └── ai_finding_repository.py         # Persistence for ai_findings
├── schemas/
│   └── ai_inspection.py                 # API response DTOs (strict ConfigDict(extra="forbid"))
└── services/
    └── ai_inspection_service.py         # Orchestration, isolation, audit logging
```

*(Keep `backend/app/vision/__init__.py` untouched until the cleanup/retirement phase or deprecate cleanly once `app/ai/` is ready.)*

---

## 14. Ordered Implementation Roadmap (AI-01.2 Onward)

1. **AI-01.2 — Provider-Independent Contracts & Domain Vocabulary:** Define `backend/app/ai/domain/` (`vocabulary.py`, `criteria.py`, `policy.py`), `backend/app/ai/providers/base.py`, `errors.py`, and pure contract unit tests. Keep feature flags disabled.
2. **AI-01.3 — Configuration, Secrets Hygiene & Database Migration:** Add `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, and structured AI settings to `Settings` (`.env.example`, `docker-compose.yml` pass-through), promote `httpx` to `requirements.in`/`requirements.txt`, add additive Alembic migration for `ai_findings` (`provider_name`, `policy_version`, `prompt_version`, `assessment_status`, `findings_json`, `evaluation_sequence`, `latency_ms`, `usage_json`, `request_id`, plus `infrapulse_runtime` grant check), and add `AIFindingRepository`.
3. **AI-01.4 — Image Derivative & Privacy-Minimized Context Builder:** Implement `image_derivative.py` (in-memory resize from SeaweedFS-verified original bytes without mutating `original.{ext}` or `evidence.sha256`) and strict PII/GPS-free context builder.
4. **AI-01.5 — Cloudflare Clef Adapter & Reliability Controls:** Implement `cloudflare_clef.py` with shared `httpx.AsyncClient`, explicit timeouts, `asyncio.Semaphore` concurrency bound, exponential backoff + jitter on 429/5xx/timeouts, strict Clef response parsing, and comprehensive `httpx.MockTransport` test suite.
5. **AI-01.6 — Application Orchestration, API Endpoints & Audit Logging:** Implement `AiInspectionService`, `ai_inspection.py` router (RBAC-protected read, trigger, and retry endpoints), safe `audit_events` recording, and failure-isolation / human-decision-immutability integration tests.
6. **AI-01.7 — Inspector UI Advisory Integration & Legacy Cleanup:** Update frontend types, API client, and `ScreeningAdvisory.tsx` / `HumanInspectionPanel.tsx` to display criterion-level `AI ADVISORY — NON-BINDING` results (preserving Fault Rust error states and `FAILED != clean`), run live sandboxed evaluation while flag remains gated, and retire legacy YOLOX-specific config/placeholder once verified.

---

## 15. Risks, Dependencies & Unresolved Questions

1. **Cloudflare Clef Input/Output Contract (`NOT VERIFIED` without live API / docs check):** Exact Clef request JSON schema (image encoding format, size limits, multi-question vs single-question format) and exact response payload shape from `@cf/cloudflare/clef-flash` must be verified against official Cloudflare Workers AI docs before AI-01.5 coding.
2. **Docker / PostgreSQL Offline During Audit (`NOT VERIFIED`):** Docker Desktop daemon was not running, so live `alembic check` and `pytest backend/tests` execution could not be observed in this audit.
3. **`pytest` Coupling to Live DB (`VERIFIED`):** `conftest.py` unconditionally connects to `infrapulse_test` in `pytest_configure`, which prevents running pure AI unit tests offline without Postgres unless unit tests are isolated or DB is running.
4. **Config Drift Cleanup (`VERIFIED`):** Default mismatches between `.env.example`, `config.py`, and `docker-compose.yml` (`MAX_IMAGE_*`, `VISION_*`) should be reconciled when AI settings are introduced.
5. **Trigger Timing Decision (Unresolved Design Choice):** Decide before AI-01.6 whether AI screening runs automatically on `submit-for-inspection` (when `UNDER_INSPECTION` begins, avoiding wasted calls on draft uploads replaced before submission), on `upload_evidence` post-commit, or on-demand by `QUALITY_INSPECTOR` (or both automatic on submission + manual retry).
6. **Prompt Content vs. `WorkPackage.title`/`description`:** `WorkPackage.title` and `description` are free-text fields that could accidentally contain contractor/person names; safer to send only `ActivityType` + `EvidenceRequirement` fields unless explicitly sanitized.

---

## 16. Explicit Out-of-Scope Items

- Autonomous AI approval or rejection (`human_decisions` writes or `WorkPackage` transitions to `ACCEPTED` / `REWORK_REQUIRED`).
- Payment release, invoicing, or milestone financial triggers.
- Microservices, Kubernetes, Redis, Celery, RabbitMQ, or a separate AI database.
- Replacing or weakening `image_processor.py` EXIF stripping or mutating original SeaweedFS evidence bytes / `sha256`.
- Sending GPS coordinates (`evidence_locations`), user identities, contractor profiles, or presigned/storage URLs to Cloudflare.
- Implementing AI-01.2+ code, editing `requirements.in`, editing `.env`, or making live Cloudflare API calls during AI-01.1.

---

## Audit Verification Summary

| Check | Command / Inspection | Outcome |
|---|---|---|
| Git branch & working tree | `git status; git branch --show-current` | **PASS** — Branch `v4.0`, clean working tree before audit |
| Backend lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** — `All checks passed!` |
| Backend typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** — `Success: no issues found in 114 source files` |
| Compose syntax | `docker compose config --quiet` | **PASS** — Exit code `0` |
| Alembic history | `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini history` & `heads` | **PASS** — Linear 13-revision chain to `1d3d5454f0cd (head)` |
| Frontend typecheck, lint & advisory contract test | `npm run typecheck`, `npm run lint`, `npx vitest run src/components/ui/PresentationContracts.test.tsx` | **PASS** — `tsc`, `eslint`, and `3/3` tests passed |
| Docker runtime & PostgreSQL checks | `docker compose ps`, `alembic -c backend/alembic.ini check` | **NOT VERIFIED** — Docker Desktop Linux engine pipe unavailable (daemon stopped); live DB/SeaweedFS/pytest runtime not executed |
