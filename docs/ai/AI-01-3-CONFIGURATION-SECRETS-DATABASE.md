# AI-01.3: Configuration, Secrets Hygiene & Database Migration

**Phase / Task:** AI-01.3 — Configuration, Secrets Hygiene & Database Migration  
**Branch:** `v4.0`  
**Date:** 2026-12-10  
**Status:** Implemented (Configuration, Runtime HTTP Client Lifecycle & Additive Migration Ready; Live Inference Disabled)

---

## 1. Summary of Changes

AI-01.3 prepares InfraPulse's configuration, runtime HTTP dependency, Docker Compose pass-through, and `ai_findings` schema for future provider-independent AI inspection without implementing any Cloudflare API calls, provider adapters, or inference orchestration.

### Files Added
- [af4297707628_evolve_ai_findings_provider_independent_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/migrations/versions/af4297707628_evolve_ai_findings_provider_independent_.py) — Additive Alembic revision (`af4297707628`, revises `1d3d5454f0cd`)
- [test_ai_config_and_migration.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_ai_config_and_migration.py) — Offline tests for configuration defaults, secrets redaction, Compose forwarding, ORM parity, and migration symmetry
- [AI-01-3-CONFIGURATION-SECRETS-DATABASE.md](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docs/ai/AI-01-3-CONFIGURATION-SECRETS-DATABASE.md) — This report

### Files Modified
- [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py) — Added `AI_*` settings, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` (`SecretStr`), and conditional credential validation when `AI_INSPECTION_ENABLED=true`
- [.env.example](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.env.example) — Documented `AI_*` defaults and empty `CLOUDFLARE_ACCOUNT_ID=` / `CLOUDFLARE_API_TOKEN=` placeholders *(no `backend/.env.example` exists in repo)*
- [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml) — Forwarded `AI_*` and `CLOUDFLARE_*` variables to `services.backend.environment` only
- [requirements.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements.in) & [requirements.txt](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements.txt) — Promoted `httpx>=0.27,<1.0` (`httpx==0.29.0`, `httpcore==1.0.9`, `certifi==2026.11.20`) to runtime dependencies
- [requirements-dev.in](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements-dev.in) & [requirements-dev.txt](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/requirements-dev.txt) — Removed duplicate `httpx` entry from `requirements-dev.in` and re-compiled lockfiles
- [main.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/main.py) — Added minimal FastAPI `lifespan` managing shared `app.state.http_client` (`httpx.AsyncClient`)
- [ai_finding.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/models/ai_finding.py) — Added nullable normalized inspection metadata columns, check constraints, and `ix_ai_findings_evidence_seq` index

---

## 2. Configuration & Secrets Hygiene

### Exact Environment Variables Added ([config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py) & [.env.example](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.env.example))

| Variable | Type / Default | Notes |
|---|---|---|
| `AI_INSPECTION_ENABLED` | `bool = False` | Independent feature flag; legacy `VISION_ENABLED=false` preserved untouched |
| `AI_PROVIDER` | `Literal["cloudflare"] = "cloudflare"` | Provider identifier |
| `AI_MODEL_ID` | `str = "@cf/cloudflare/clef-flash"` | Target model ID |
| `AI_POLICY_VERSION` | `str = "2026-12-v1"` | Matches AI-01.2 `DEFAULT_INSPECTION_POLICY_VERSION` |
| `AI_CONNECT_TIMEOUT_SECONDS` | `float = 5.0` (`> 0`, `<= 60`) | Explicit HTTP connect timeout |
| `AI_READ_TIMEOUT_SECONDS` | `float = 30.0` (`> 0`, `<= 120`) | Explicit HTTP read timeout |
| `AI_MAX_CONCURRENCY` | `int = 2` (`1..20`) | Bounded outbound concurrency target |
| `AI_MAX_RETRIES` | `int = 2` (`0..5`) | Bounded retry budget target |
| `CLOUDFLARE_ACCOUNT_ID` | `str \| None = Field(default=None, repr=False)` | Backend-only; omitted from `repr`/`str` |
| `CLOUDFLARE_API_TOKEN` | `SecretStr \| None = None` | Backend-only; masked as `SecretStr('**********')` |

### Secret-Handling Behavior
- Both `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are optional when `AI_INSPECTION_ENABLED=false`; blank strings (such as `${VAR:-}` in Compose) normalize to `None`.
- When `AI_INSPECTION_ENABLED=true` and `AI_PROVIDER == "cloudflare"`, `Settings.model_post_init` fails closed if either credential is missing or uses placeholder prefixes (`replace_with_`, `your_`, `changeme`, `example_`), without echoing credential values in the `ValidationError`.
- `GET /api/v1/health` and `application.state` never expose Cloudflare credentials or tokens.
- User `.env` files were neither inspected nor modified.

---

## 3. Docker Compose & Runtime HTTP Lifecycle

- **Docker Compose ([docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml#L116-L125)):** Forwards `AI_INSPECTION_ENABLED` (default `false`), `AI_PROVIDER`, `AI_MODEL_ID`, `AI_POLICY_VERSION`, timeouts, concurrency, retries, `CLOUDFLARE_ACCOUNT_ID`, and `CLOUDFLARE_API_TOKEN` via `${VAR:-...}` interpolation to `services.backend.environment` only. `services.frontend.environment` receives zero `CLOUDFLARE_*` or `AI_*` variables.
- **Shared HTTP Client Lifecycle ([main.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/main.py#L26-L40)):** Audit confirmed no prior `lifespan` or `httpx.AsyncClient` existed. Added a minimal `lifespan` context manager initializing `application.state.http_client = httpx.AsyncClient(timeout=httpx.Timeout(...))` and closing it via `await http_client.aclose()` on shutdown—zero outbound requests are issued.

---

## 4. Additive `ai_findings` Schema Evolution

**New Migration Revision:** `af4297707628` (`revises: 1d3d5454f0cd`) — [af4297707628_evolve_ai_findings_provider_independent_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/migrations/versions/af4297707628_evolve_ai_findings_provider_independent_.py)

### Added Nullable Columns (`ai_findings`)

| Column | SQL Type | Nullable | Purpose |
|---|---|---|---|
| `provider_id` | `VARCHAR(128)` | `True` | Provider identifier (`VisionInspectionResult.provider_id`) |
| `policy_version` | `VARCHAR(64)` | `True` | Inspection/advisory policy version |
| `prompt_version` | `VARCHAR(64)` | `True` | Provider prompt/criterion mapping version |
| `evaluation_sequence` | `INTEGER` | `True` | Evaluation attempt sequence (`>= 1` check constraint) |
| `request_id` | `VARCHAR(128)` | `True` | Request correlation ID |
| `evidence_sha256` | `VARCHAR(64)` | `True` | Snapshot SHA-256 of evidence evaluated (`char_length = 64` check constraint) |
| `criterion_findings_json` | `JSONB` | `True` | Normalized list of `CriterionFinding` results |
| `latency_ms` | `INTEGER` | `True` | Provider evaluation latency (`>= 0` check constraint) |
| `usage_json` | `JSONB` | `True` | Normalized `ProviderUsageMetadata` |

### Legacy Compatibility & Constraints
- All 12 existing columns (`id`, `evidence_id`, `model_name`, `model_version`, `preprocessing_version`, `status`, `detections_json`, `error_code`, `error_message`, `started_at`, `completed_at`, `created_at`) remain untouched; `model_name` and `model_version` are reused without adding duplicate `model_id` columns.
- Added `ix_ai_findings_evidence_seq` on `(evidence_id, evaluation_sequence)` without adding any uniqueness assumption that could break retries or legacy `NULL` rows.
- Preserved `infrapulse_runtime` permissions (`GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.ai_findings TO infrapulse_runtime`) in `upgrade()`.
- `human_decisions` remains strictly separate (zero foreign keys between `ai_findings` and `human_decisions`).

---

## 5. Verification Results

| Verification Area | Command | Status | Observed Result |
|---|---|---|---|
| Full backend test suite (Postgres/PostGIS + SeaweedFS + AI-01.2/01.3) | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | `157 passed, 2 warnings in 133.91s` (auto-upgraded `infrapulse_test` to `af4297707628`) |
| AI-01.3 & AI-01.2 offline unit tests | `backend/.venv/Scripts/python.exe -m pytest --noconftest backend/tests/test_ai_config_and_migration.py backend/tests/test_ai_contracts.py -v` | **PASS** | `19 passed in 1.76s` (`8` AI-01.3 + `11` AI-01.2) |
| Backend Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| Backend Mypy typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 122 source files` |
| Dev DB forward migration & schema parity | `alembic -c backend/alembic.ini upgrade head`, `alembic check`, `alembic current` | **PASS** | Upgraded `1d3d5454f0cd -> af4297707628 (head)`; `No new upgrade operations detected.` |
| Migration downgrade/upgrade round-trip | `ALEMBIC_DB_NAME=infrapulse_test alembic downgrade 1d3d5454f0cd` → `upgrade head` → `check` | **PASS** | Clean downgrade and re-upgrade on `infrapulse_test`; `No new upgrade operations detected.` |
| Runtime DB grants (`infrapulse_runtime`) | `has_table_privilege('infrapulse_runtime', 'public.ai_findings', ...)` on `infrapulse` | **PASS** | `SELECT=True, INSERT=True, UPDATE=True, DELETE=True` |
| Docker Compose build, startup & forwarding | `docker compose config --quiet`, `docker compose up -d --build backend`, `docker compose ps`, `/api/v1/health` | **PASS** | `infrapulse-backend` healthy; `/api/v1/health` returns `vision_enabled: false`; Compose forwards `CLOUDFLARE_*` (`has_cf_account=True`, `has_cf_token=True`, `ai_enabled=False`) without exposing secrets |

---

## 6. Remaining Work for AI-01.4

- Implement safe, SHA-256-verified retrieval of normalized EXIF-stripped evidence from private SeaweedFS (`EvidenceObjectStorage`) and an in-memory AI image derivative preparation helper (preserving `original.{ext}` and `evidence.sha256` immutable) plus strict PII/GPS-minimized context assembly.
