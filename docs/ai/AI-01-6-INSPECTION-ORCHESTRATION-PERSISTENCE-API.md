# AI-01.6: Inspection Orchestration, Persistence & API

**Phase:** AI-01.6 — Inspection Orchestration, Persistence & API  
**Branch:** `v4.0`  
**Feature Flags:** `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false` (live Cloudflare API inference disabled)

---

## 1. End-to-End Orchestration Architecture

The orchestration layer in `backend/app/ai/services/inspection_service.py` (`AIInspectionService`) connects the completed AI-01.2 contracts, AI-01.4 private evidence preparation, AI-01.5 `CloudflareClefProvider`, PostgreSQL `ai_findings` persistence, append-only `audit_events`, and protected FastAPI routes:

1. **Feature Flag & Permission Gate:** Verifies `settings.AI_INSPECTION_ENABLED=True` (failing closed with HTTP `503 AI_INSPECTION_DISABLED` before creating DB rows or invoking any provider) and checks `Permission.AI_SCREENING_RUN` + `Permission.EVIDENCE_READ`.
2. **Provider Resolution:** Uses injected test `VisionProvider` when provided, or lazily builds the configured provider via `build_vision_provider(settings, http_client=request.app.state.http_client)` without startup network calls or global mutable state.
3. **Authorization & Scope Check:** Resolves the non-archived project and project-scoped `STORED` evidence record via `EvidenceRepository.get_evidence_for_ai_preparation()`, enforcing `AuthorizationService.enforce_contractor_scope(..., require_engineer_assignment=True)`.
4. **Transaction 1 (`PENDING`):** Acquires a per-evidence PostgreSQL advisory lock, allocates the next monotonic `evaluation_sequence`, inserts a `PENDING` `ai_findings` record + `AI_SCREENING_REQUESTED` `audit_events` row, and commits immediately.
5. **Private Evidence Preparation (Outside Write Transaction):** Calls AI-01.4 `EvidenceInspectionPreparer.prepare_for_inspection()` (SeaweedFS retrieval, byte-size + SHA-256 verification, in-memory derivative preparation, fail-closed catalog visual-criteria assembly), verifies `source_sha256` matches the snapshot, and releases the read transaction via `session.rollback()` before awaiting external HTTP I/O.
6. **Provider Evaluation & Validation:** Constructs `VisionInspectionRequest` with opaque `image_ref="img-1"` (zero DB IDs, GPS, contractor/user PII, storage keys, or URLs), awaits `provider.evaluate(request)`, and runs `result.validate_against_request(request)`.
7. **Transaction 2 (`COMPLETED` / `FAILED`):** Updates the `ai_findings` row in a separate transaction to `COMPLETED` (with normalized `criterion_findings_json`, `latency_ms`, `usage_json`, genuine `model_version` if returned) or `FAILED` (with sanitized `error_code` and `error_message`), records `AI_SCREENING_COMPLETED` / `AI_SCREENING_FAILED`, and commits.

---

## 2. Provider Construction & Dependency Injection

- `backend/app/ai/providers/factory.py` provides `build_vision_provider(settings, http_client=...)`, building `CloudflareClefProvider.from_settings(...)` using the FastAPI lifespan `app.state.http_client` when `AI_PROVIDER == "cloudflare"`.
- Missing `http_client` raises `VisionProviderUnavailableError`; missing Cloudflare credentials raise `VisionAuthenticationError` without exposing secrets.
- `backend/app/api/v1/dependencies.py` exposes `get_http_client`, `get_vision_provider_override` (returning `None` in production and cleanly overridable in tests), and `get_ai_inspection_service`.

---

## 3. Database Lifecycle, Concurrency & Additive Migration

### Schema Necessity (Revision `d707e4385b03`)

Inspection of `backend/app/models/ai_finding.py` showed `model_version` had a legacy `nullable=False` constraint. Because `@cf/cloudflare/clef-flash` does not return a separate `model_version` string and AI-01.6 prohibits fabricating model versions or persisting premature values on `PENDING`, Alembic revision `d707e4385b03` (`down_revision = 'af4297707628'`) alters `ai_findings.model_version` to `nullable=True`, preserves `infrapulse_runtime` table grants, and provides a safe `downgrade()`.

### Concurrent `evaluation_sequence` Allocation

- `backend/app/db/locks.py` adds `LOCK_NAMESPACE_AI_SCREENING = 2003` and `acquire_evidence_advisory_lock(session, namespace=2003, evidence_id=evidence_id)` (`SELECT pg_advisory_xact_lock(:ns, :key)`).
- `AIFindingRepository.allocate_next_evaluation_sequence()` acquires this transaction-scoped advisory lock per `evidence_id` before computing `COALESCE(MAX(evaluation_sequence), 0) + 1` inside Transaction 1, preventing duplicate sequence allocation under concurrent requests while never holding DB locks across SeaweedFS or Cloudflare I/O.

### Interrupted `PENDING` Executions

If a worker crashes mid-evaluation after Transaction 1 commits, the persisted row remains `status = "PENDING"`, `completed_at = None`, and `criterion_findings = []`. `AIInspectionService.list_screening_history()` returns it strictly as `PENDING` and never misrepresents an incomplete run as `COMPLETED` or defect-free.

---

## 4. Protected API Endpoints, RBAC & Audit Logging

Mounted under `api_v1_router` in `backend/app/api/v1/routers/ai_inspection.py` with schemas in `backend/app/schemas/ai_inspection.py`:

- `POST /api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening`
  - Requires `Permission.AI_SCREENING_RUN` (`"ai_screening:run"`, granted exclusively to `QUALITY_INSPECTOR` and `PROJECT_ADMINISTRATOR` in `backend/app/core/permissions.py`; never granted to `FIELD_ENGINEER` or `CONTRACTOR_SUPERVISOR`, and never gated on `EVIDENCE_READ` alone).
  - Strictly validates empty `AIScreeningTriggerRequest` (`extra="forbid"`) so clients cannot inject provider names, models, prompts, image bytes, URLs, or storage keys.
  - Returns `AIScreeningExecutionResponse` (`is_advisory=True`, explicit `advisory_notice`, and normalized `AIFindingRead`), or structured `AppError` JSON (`503` when disabled/unavailable, `504` timeout, `502` upstream error, `422` unsupported context, `409` hash mismatch).
- `GET /api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening`
  - Requires `Permission.EVIDENCE_READ` plus `AuthorizationService.enforce_contractor_scope(..., require_engineer_assignment=True)`.
  - Returns `AIScreeningHistoryResponse` ordered deterministically by `(COALESCE(evaluation_sequence, 0), created_at, id)`.
- **Audit Events:** `AI_SCREENING_REQUESTED`, `AI_SCREENING_COMPLETED`, and `AI_SCREENING_FAILED` recorded via `AuditRepository.create_event()` (with human-readable labels in `backend/app/services/audit_service.py`) containing only safe internal metadata (`ai_finding_id`, `evidence_id`, `work_package_id`, `evaluation_sequence`, `correlation_id`, `provider_id`, `model_name`, `status`, `error_code`, `latency_ms`, `is_advisory`).

---

## 5. Human Decision Separation

- `AIInspectionService` never imports or modifies `HumanDecision`, `HumanInspectionService`, `WorkPackage.status`, `Evidence.sha256`, or payment/milestone state.
- `HumanInspectionService` retains exclusive `QUALITY_INSPECTOR` (`Permission.INSPECTION_DECIDE`) authority and functions independently whether AI screening is disabled, `PENDING`, `COMPLETED`, or `FAILED`.

---

## 6. Verification Status

- **PASS (Executed Offline / Mocked Dependencies):**
  - `backend/.venv/Scripts/python.exe -m pytest --noconftest backend/tests/test_ai_orchestration_unit.py backend/tests/test_ai_cloudflare_provider.py backend/tests/test_ai_contracts.py backend/tests/test_ai_image_prep_and_context.py backend/tests/test_ai_config_and_migration.py -v` (`38 passed`)
  - `backend/.venv/Scripts/python.exe -m ruff check backend` (`All checks passed!`)
  - `backend/.venv/Scripts/python.exe -m mypy backend/app` (`Success: no issues found in 134 source files`)
  - `docker compose config --quiet` (Exit `0`)
- **NOT VERIFIED (Docker Desktop / PostgreSQL `localhost:5432` & SeaweedFS `localhost:8333` Not Running):**
  - Live Alembic `upgrade head` / `downgrade af4297707628` / `upgrade head` / `alembic check` against `infrapulse` and `infrapulse_test`.
  - Live PostgreSQL + FastAPI integration tests in `backend/tests/test_ai_inspection_api.py` (including real `pg_advisory_xact_lock` concurrency threads and real `HumanInspectionService` DB regression) and full `backend/tests` suite.
  - Live Cloudflare Workers AI inference (intentionally prohibited until later evaluation phase; `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`).

---

## 7. Remaining Work for AI-01.7

- Build inspector-facing advisory AI screening UI panels (strictly labeled `AI ADVISORY — NON-BINDING`) consuming the `POST` / `GET` endpoints, preserving independent `QUALITY_INSPECTOR` decision controls, and run controlled evaluation with Docker/PostgreSQL/SeaweedFS live.
