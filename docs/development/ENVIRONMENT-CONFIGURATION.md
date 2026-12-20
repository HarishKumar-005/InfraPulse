# InfraPulse — Environment Configuration Reference

Back to [README](../../README.md) · Related: [Local Setup](LOCAL-SETUP.md) · [Database Guide](../database/DATABASE-GUIDE.md) · [AI-03 Report](../ai/AI-03-MULTIMODEL-QUOTA-AWARE-VISION-EXPLANATION-IMPLEMENTATION-REPORT.md)

This reference is compiled directly from `backend/app/core/config.py` (`101` Pydantic `Settings` fields), `docker-compose.yml`, `.env.example`, `backend/scripts/provision_db_roles.py`, `backend/migrations/env.py`, `backend/tests/db_cleanup.py`, and frontend `import.meta.env` / `vite.config.ts` lookups.

> **Secrets rule:** Never commit `.env`, API tokens, JWT secrets, passwords, or private evidence URLs. Never place backend AI keys in `VITE_*` variables (which are bundled into browser JavaScript).

---

## 1. Important Notes About Precedence & Compose Mapping

1. **Defaults differ in a few places** between `.env.example`, `docker-compose.yml`, and `backend/app/core/config.py`. Both values are explicitly called out below.
2. **Container restart required:** Any change to `.env` values consumed by Docker Compose requires recreating/restarting the affected container (`docker compose up -d backend` or `docker compose up -d frontend`).
3. **Not forwarded in `docker-compose.yml`:** The current `docker-compose.yml` does **not** forward `SMTP_*`, `INVITATION_EXPIRE_HOURS`, `AUTH_RATE_LIMIT_*`, `INVITATION_RATE_LIMIT_*`, `GEOFENCE_MAX_ACCURACY_M`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_REFRESH_COOKIE_*`, or `DEMO_*` into the `backend` container. Those use `config.py` defaults inside Compose and take `.env` overrides when run on the host (`uvicorn` or `python -m app.cli`).
4. **Placeholder secret enforcement:** When `APP_ENV` is `staging` or `production`, `JWT_SECRET_KEY` cannot match placeholder prefixes (`replace_with_`, `local_only_replace_with_`, `dev-only-insecure-secret`, `changeme`) or the test-only default.

---

## 2. Application & URLs

| Variable | Purpose | `config.py` Default | `.env.example` / Compose | Required? | Sensitive? | Component |
|---|---|---|---|---|---|---|
| `APP_ENV` | Runtime environment (`development`, `test`, `staging`, `production`) | `development` | `development` | No | No | Backend |
| `APP_HOST` | Bind address for Uvicorn | `0.0.0.0` | `0.0.0.0` | No | No | Backend |
| `APP_PORT` | Backend HTTP port | `8000` | `8000` | No | No | Backend |
| `APP_LOG_LEVEL` | Logging level (`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`) | `INFO` | `INFO` | No | No | Backend |
| `APP_TIMEZONE` | Display/date-boundary IANA timezone (DB stays UTC) | `Asia/Kolkata` | `Asia/Kolkata` | No | No | Backend |
| `CORS_ORIGINS` | Allowed CORS & CSRF origins (CSV or JSON list) | `["http://localhost:5173"]` | `http://localhost:5173` | Yes (non-local) | No | Backend |
| `FRONTEND_BASE_URL` | Base URL used for invitation links & CSRF origins | `http://localhost:5173` | `http://localhost:5173` | Yes (invitations) | No | Backend |
| `API_BASE_URL` | External/internal API base URL | `http://localhost:8000/api/v1` | `.env.example`: `http://backend:8000`; Compose: `http://localhost:8000/api/v1` | No | No | Backend |

---

## 3. Database Connection & Separated Roles

See [DATABASE-GUIDE.md](../database/DATABASE-GUIDE.md) for the full least-privilege role architecture.

| Variable | Purpose | Default (`config.py` / script) | `.env.example` / Compose | Required? | Sensitive? | Component |
|---|---|---|---|---|---|---|
| `POSTGRES_IMAGE` | Docker image for `db` | `postgis/postgis:17-3.5` (Compose) | `postgis/postgis:17-3.5` | No | No | Compose `db` |
| `POSTGRES_DB` | Database name | `infrapulse` | `infrapulse` | Yes | No | `db` / Backend / Alembic |
| `POSTGRES_USER` | Cluster bootstrap superuser (init & `provision_db_roles.py` only; never passed to `backend`) | `infrapulse` (Compose fallback) | `infrapulse_app` (`.env.example`) | Yes (`db` init) | Yes (admin) | `db` / Provisioning |
| `POSTGRES_PASSWORD` | Cluster bootstrap password | Compose placeholder | Placeholder | Yes (`db` init) | **Yes** | `db` / Provisioning |
| `APP_DB_HOST` | Runtime DB host (`db` in Compose; `resolve_database_url()` maps `db`→`localhost` on host) | `None` (`localhost` fallback) | Compose forces `db` | No | No | Backend |
| `APP_DB_PORT` | Runtime DB port | `5432` | Compose forces `5432` | No | No | Backend |
| `APP_DB_NAME` | Runtime DB name (falls back to `POSTGRES_DB`) | `None` | Compose uses `${POSTGRES_DB:-infrapulse}` | No | No | Backend |
| `APP_DB_USER` | Least-privilege runtime login (`NOSUPERUSER`, `NOINHERIT`) | `None` (`infrapulse_runtime` fallback) | `infrapulse_runtime` | Yes | No | Backend |
| `APP_DB_PASSWORD` | Runtime login password | `None` | Required in Compose (`:?`) | **Yes** | **Yes** | Backend |
| `DATABASE_URL` | Explicit SQLAlchemy URL override (host fallback when `APP_DB_*` not used) | `""` (built from `APP_DB_*`) | Not in `.env.example` | No | **Yes** | Backend |
| `MIGRATOR_DB_USER` | Dedicated Alembic migration principal (`SET LOCAL ROLE infrapulse_owner`) | — (read by `migrations/env.py` & `provision_db_roles.py`) | `infrapulse_migrator` | Yes (migrations) | No | Alembic / Provisioning |
| `MIGRATOR_DB_PASSWORD` | Migrator login password | — | Placeholder | Yes (migrations) | **Yes** | Alembic / Provisioning |
| `ALEMBIC_DATABASE_URL` | Optional explicit Alembic URL override | `""` | Not in `.env.example` | No | **Yes** | Alembic |
| `ALEMBIC_DB_HOST` | Optional Alembic host override | `localhost` | Not in `.env.example` | No | No | Alembic |
| `ALEMBIC_DB_PORT` | Optional Alembic port override | `5432` | Not in `.env.example` | No | No | Alembic |
| `ALEMBIC_DB_NAME` | Optional Alembic DB name override | `POSTGRES_DB` | Not in `.env.example` | No | No | Alembic |
| `TEST_DB_NAME` | Isolated disposable Pytest database (must end in `_test`) | `infrapulse_test` (in `db_cleanup.py`) | `infrapulse_test` | For DB tests | No | Pytest |
| `TEST_ADMIN_DB_USER` | Admin user for disposable test DB setup/teardown (never passed to `backend`) | — | `infrapulse_test_admin` | For DB tests | No | Pytest |
| `TEST_ADMIN_DB_PASSWORD` | Password for test admin user | — | Placeholder | For DB tests | **Yes** | Pytest |

---

## 4. Authentication, Cookies & Rate Limiting

| Variable | Purpose | `config.py` Default | `.env.example` / Compose | Required? | Sensitive? | Component |
|---|---|---|---|---|---|---|
| `JWT_SECRET_KEY` | HS256 signing key (min 32 chars) | Test-only default | Placeholder (replace!) | **Yes** (non-dev) | **Yes** | Backend Auth |
| `JWT_ALGORITHM` | Signing algorithm (only `HS256` allowed) | `HS256` | `HS256` | No | No | Backend Auth |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Access token TTL in minutes (`AliasChoices` accepts `ACCESS_TOKEN_EXPIRE_MINUTES`) | `30` | `.env.example`: `30`; Compose fallback: `60` | No | No | Backend Auth |
| `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | Rotating `HttpOnly` refresh cookie lifetime (days) | `7` | Not in `.env.example` / Compose | No | No | Backend Auth |
| `AUTH_REFRESH_COOKIE_NAME` | Cookie name for refresh token | `infrapulse_refresh_token` | Not in `.env.example` / Compose | No | No | Backend Auth |
| `AUTH_REFRESH_COOKIE_SAMESITE` | Cookie `SameSite` (`lax`/`strict`/`none`) | `lax` | Not in `.env.example` / Compose | No | No | Backend Auth |
| `AUTH_REFRESH_COOKIE_SECURE` | Override `Secure` cookie flag (`None` = `true` in `staging`/`production`) | `None` | Not in `.env.example` / Compose | No | No | Backend Auth |
| `AUTH_REFRESH_COOKIE_PATH` | Cookie path scope | `/api/v1/auth` | Not in `.env.example` / Compose | No | No | Backend Auth |
| `ARGON2_TIME_COST` | Argon2id iteration cost | `3` | `3` | No | No | Backend Auth |
| `ARGON2_MEMORY_COST` | Argon2id memory cost (KiB) | `65536` | `65536` | No | No | Backend Auth |
| `AUTH_RATE_LIMIT_MAX_ATTEMPTS` | Max auth attempts per window | `30` | `30` (not forwarded in Compose) | No | No | Backend Auth |
| `AUTH_RATE_LIMIT_WINDOW_SECONDS` | Auth rate-limit window (seconds) | `60` | `60` (not forwarded in Compose) | No | No | Backend Auth |
| `INVITATION_RATE_LIMIT_MAX_ATTEMPTS` | Max invitation calls per window | `20` | `20` (not forwarded in Compose) | No | No | Backend Invitations |
| `INVITATION_RATE_LIMIT_WINDOW_SECONDS` | Invitation rate-limit window (seconds) | `60` | `60` (not forwarded in Compose) | No | No | Backend Invitations |

---

## 5. SeaweedFS / S3 Private Evidence Storage

| Variable | Purpose | `config.py` Default | `.env.example` / Compose | Required? | Sensitive? | Component |
|---|---|---|---|---|---|---|
| `SEAWEEDFS_IMAGE` | Docker image for `seaweedfs` | `chrislusf/seaweedfs:4.56` (Compose) | `chrislusf/seaweedfs:4.56` | No | No | Compose `seaweedfs` |
| `S3_ENDPOINT_URL` | S3 gateway endpoint | `http://localhost:8333` | `.env.example` & Compose force `http://seaweedfs:8333` | Yes | No | Backend / CLI |
| `S3_REGION` | S3 region string | `us-east-1` | `us-east-1` | No | No | Backend / CLI |
| `S3_BUCKET` | Private evidence bucket name | `infrapulse-evidence` | `infrapulse-evidence` | Yes | No | Backend / CLI |
| `S3_ACCESS_KEY_ID` | SeaweedFS S3 identity access key | `infrapulse-local-key` | `infrapulse_local_access` | Yes | **Yes** | `seaweedfs` / Backend |
| `S3_SECRET_ACCESS_KEY` | SeaweedFS S3 identity secret key | `infrapulse-local-secret` | Placeholder | Yes | **Yes** | `seaweedfs` / Backend |
| `S3_PRESIGNED_URL_TTL_SECONDS` | Presigned URL TTL config (evidence is currently streamed through backend RBAC proxy) | `300` | `300` | No | No | Backend Storage |

---

## 6. Image Upload & Geofence Validation

| Variable | Purpose | `config.py` Default | `.env.example` / Compose | Required? | Sensitive? | Component |
|---|---|---|---|---|---|---|
| `MAX_UPLOAD_BYTES` | Maximum raw upload size (bytes) | `10485760` (10 MiB) | `10485760` | No | No | Backend Evidence |
| `ALLOWED_IMAGE_TYPES` | Accepted MIME types (CSV or JSON list) | `["image/jpeg", "image/png"]` | `image/jpeg,image/png` | No | No | Backend Evidence |
| `MAX_IMAGE_WIDTH` | Max uploaded image width (px) | `4096` | **Mismatch:** `.env.example`: `12000`; Compose fallback: `4096` | No | No | Backend Evidence |
| `MAX_IMAGE_HEIGHT` | Max uploaded image height (px) | `4096` | **Mismatch:** `.env.example`: `12000`; Compose fallback: `4096` | No | No | Backend Evidence |
| `MAX_IMAGE_PIXELS` | Max total uploaded pixel count | `16777216` (~16 MP) | **Mismatch:** `.env.example`: `40000000`; Compose fallback: `16777216` | No | No | Backend Evidence |
| `GEOFENCE_MAX_ACCURACY_M` | Max accuracy threshold (m) before `LOW_ACCURACY` geofence warning | `100.0` | Not in `.env.example` / Compose | No | No | Backend Geofence |

---

## 7. Cloud AI Inspection (Chain A & Chain B — Disabled by Default)

> **Operational defaults:** `AI_INSPECTION_ENABLED=false`, `AI_EXPLANATIONS_ENABLED=false`, `GEMINI_HELIUM_ENABLED=false`, `AI_EXPLAIN_SATISFIED_CRITERIA=false`. Do **not** assume AI is enabled out of the box.

| Variable | Purpose | `config.py` Default | Required? | Sensitive? | Component |
|---|---|---|---|---|---|
| `AI_INSPECTION_ENABLED` | Master flag gating Chain A classification & background screening | `False` | No | No | Backend AI |
| `AI_PROVIDER` | Primary Chain A classifier (`cloudflare` or `gemini`) | `cloudflare` | No | No | Backend AI |
| `AI_MODEL_ID` | Cloudflare Workers AI model ID | `@cf/cloudflare/clef-flash` | When `cloudflare` | No | Chain A |
| `AI_POLICY_VERSION` | Inspection criterion policy version tag | `2026-12-v2` | No | No | Backend AI |
| `AI_PREPROCESSING_VERSION` | Derivative preprocessing pipeline tag | `ai-prep-v1` | No | No | Backend AI |
| `AI_CONNECT_TIMEOUT_SECONDS` | HTTP connect timeout for AI providers (0–60 s) | `5.0` | No | No | Backend AI |
| `AI_READ_TIMEOUT_SECONDS` | HTTP read timeout for AI providers (0–120 s) | `30.0` | No | No | Backend AI |
| `AI_MAX_CONCURRENCY` | Max concurrent AI calls (1–20) | `2` | No | No | Backend AI |
| `AI_MAX_RETRIES` | Provider-level retries (0–5) | `2` | No | No | Backend AI |
| `AI_IMAGE_MAX_DIMENSION` | Derivative max width/height in px (256–4096) | `1536` | No | No | AI Image Prep |
| `AI_IMAGE_MAX_BYTES` | Derivative max byte size (65536–10485760) | `2097152` (2 MiB) | No | No | AI Image Prep |
| `AI_IMAGE_MAX_PIXELS` | Derivative max pixels (65536–40000000) | `16777216` | No | No | AI Image Prep |
| `AI_IMAGE_JPEG_QUALITY` | Derivative JPEG quality (70–95) | `88` | No | No | AI Image Prep |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID (backend-only) | `None` | When `AI_INSPECTION_ENABLED=true` & `AI_PROVIDER=cloudflare` | **Yes** | Chain A |
| `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI token (`SecretStr`, backend-only) | `None` | Same as above | **Yes** | Chain A |
| `GEMINI_API_KEY` | Google Gemini API key (`SecretStr`, backend-only) | `None` | When `AI_INSPECTION_ENABLED=true` & `AI_PROVIDER=gemini` (or Chain B) | **Yes** | Chain A & B |
| `GEMINI_MODEL` | Gemini Decision classifier model ID | `gemini-decision-2` | When `gemini` | No | Chain A |
| `GEMINI_QUOTA_SCOPE_ID` | Non-secret logical ID for upstream Google AI Studio API project (shared across all InfraPulse projects) | `google-ai-studio-default` | No | No | Quota Tracker |
| `CLOUDFLARE_QUOTA_SCOPE_ID` | Non-secret logical ID for upstream Cloudflare Workers AI quota scope | `cloudflare-workers-ai-default` | No | No | Quota Tracker |
| `AI_CLASSIFIER_FALLBACK_ENABLED` | Enable alternate configured Chain A classifier on eligible failure | `True` | No | No | Chain A |
| `AI_EXPLANATIONS_ENABLED` | Enable Chain B multimodal generative visual explanations | `False` | No | No | Chain B |
| `AI_EXPLAIN_SATISFIED_CRITERIA` | If `false`, skips Chain B for ordinary `VISIBLY_SATISFIED` outcomes to conserve quota | `False` | No | No | Chain B |
| `GEMINI_EXPLANATION_MODEL_CHAIN` | Ordered fallback list (CSV/JSON). **Note:** `gemini-3.1-flash-lite` is scheduled for shutdown **May 7, 2027**. Excluded by validator: `gemini-3.6-flash`, `gemini-2.5*`, `gemini-4*`. | `["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"]` | No | No | Chain B |
| `GEMINI_HELIUM_ENABLED` | Enables optional reserve model (requires explicit RPM/TPM/RPD below) | `False` | No | No | Chain B |
| `GEMINI_HELIUM_MODEL` | Reserve model identifier | `gemini-helium` | No | No | Chain B |
| `GEMINI_HELIUM_RPM` | Explicit RPM cap for Helium (verified AI Studio quota: `5`) | `None` (`5` in `.env.example`) | **Yes if Helium enabled** | No | Chain B |
| `GEMINI_HELIUM_TPM` | Explicit TPM cap for Helium (verified AI Studio quota: `250000`) | `None` (`250000` in `.env.example`) | **Yes if Helium enabled** | No | Chain B |
| `GEMINI_HELIUM_RPD` | Explicit RPD cap for Helium (verified AI Studio quota: `20`) | `None` (`20` in `.env.example`) | **Yes if Helium enabled** | No | Chain B |
| `GEMINI_EXPLANATION_MAX_OUTPUT_TOKENS` | Max output tokens per batched Chain B request (128–8192) | `1200` | No | No | Chain B |
| `GEMINI_EXPLANATION_THINKING_LEVEL` | `MINIMAL`, `LOW`, `MEDIUM`, or `HIGH` | `LOW` | No | No | Chain B |
| `AI_MODEL_CHAIN_MAX_ATTEMPTS_PER_MODEL` | Max retries per candidate model (1–5) | `1` | No | No | AI Router |
| `AI_MODEL_CHAIN_MAX_FALLBACKS` | Max failover transitions per chain run (0–10) | `3` | No | No | AI Router |
| `AI_MODEL_CHAIN_MAX_TOTAL_ATTEMPTS` | Hard cap on total attempts per chain run (1–20) | `4` | No | No | AI Router |
| `AI_MODEL_QUOTA_BUDGETS` | JSON object mapping each enabled model ID to `{rpm, tpm, rpd}`; unlisted enabled models fail closed | `{"gemini-3.5-flash-lite":{"rpm":15,"tpm":250000,"rpd":500},"gemini-3.1-flash-lite":{"rpm":15,"tpm":250000,"rpd":500},"gemini-3.8-flash":{"rpm":5,"tpm":250000,"rpd":20}}` | No (defaults cover 3 chain models) | No | AI Router |

### Enabling AI Locally for a Controlled Demo

Only enable when you hold your own valid API credentials and have verified free-tier/billing access:
1. Keep `GEMINI_HELIUM_ENABLED=false` and `AI_EXPLAIN_SATISFIED_CRITERIA=false`.
2. Add your credential(s) (`GEMINI_API_KEY` and/or `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN`) to local Git-ignored `.env`.
3. Set `AI_PROVIDER=gemini` (or `cloudflare`), `AI_INSPECTION_ENABLED=true`, and optionally `AI_EXPLANATIONS_ENABLED=true`.
4. Recreate the backend container: `docker compose up -d backend`.
5. Restore `AI_INSPECTION_ENABLED=false` and `AI_EXPLANATIONS_ENABLED=false` when done if you want zero external API calls.

---

## 8. Legacy Local Computer Vision Variables (Placeholder — Unused by Cloud AI)

> **`VISION_ENABLED` is completely separate from cloud AI screening.** Code inspection confirms `VISION_ENABLED` is only referenced in `backend/app/core/config.py:144` and echoed on `GET /api/v1/health` (`backend/app/api/v1/routers/health.py:21,33`). It is **not** required for Chain A (`AI_INSPECTION_ENABLED`) or Chain B (`AI_EXPLANATIONS_ENABLED`), and neither `onnxruntime` nor `opencv-python` is installed in `backend/requirements.txt`.

| Variable | Status | `config.py` Default | `.env.example` / Compose Note |
|---|---|---|---|
| `VISION_ENABLED` | Legacy placeholder | `False` | Keep `false` |
| `VISION_MODEL_PATH` | Legacy placeholder | `models/yolox_s_pothole.onnx` | `.env.example`: `models/yolox-s-pothole.onnx` (filename separator mismatch) |
| `VISION_MODEL_NAME` | Legacy placeholder | `yolox-s-pothole` | — |
| `VISION_MODEL_VERSION` | Legacy placeholder | `unconfigured` | `.env.example`: `not-installed` |
| `VISION_CONFIDENCE_THRESHOLD` | Legacy placeholder | `0.25` | — |
| `VISION_INPUT_WIDTH` / `VISION_INPUT_HEIGHT` | Legacy placeholder | `640` / `640` | — |
| `VISION_TIMEOUT_SECONDS` | Legacy placeholder | `15` | `.env.example`: `20`; Compose: `15` |
| `VISION_MAX_CONCURRENCY` | Legacy placeholder | `2` | `.env.example`: `1`; Compose: `2` |
| `VISION_EXECUTION_PROVIDER` | Legacy placeholder | `CPUExecutionProvider` (literal) | CPU-only |

---

## 9. SMTP & Invitations (Optional — Not Forwarded in Compose)

| Variable | Purpose | `config.py` Default | Required? | Sensitive? | Component |
|---|---|---|---|---|---|
| `SMTP_ENABLED` | Enable SMTP email dispatch for invitations (`false` = manual one-time link fallback) | `False` | No | No | Invitations |
| `SMTP_HOST` | SMTP server hostname | `""` | When `SMTP_ENABLED=true` | No | Invitations |
| `SMTP_PORT` | SMTP port (1–65535) | `587` | No | No | Invitations |
| `SMTP_USERNAME` | SMTP username | `""` | Conditional | No | Invitations |
| `SMTP_PASSWORD` | SMTP password | `""` | Conditional | **Yes** | Invitations |
| `SMTP_USE_TLS` | Use STARTTLS | `True` | No | No | Invitations |
| `SMTP_USE_SSL` | Use implicit SSL/TLS | `False` | No | No | Invitations |
| `SMTP_FROM_EMAIL` | Sender address | `""` | When `SMTP_ENABLED=true` | No | Invitations |
| `SMTP_TIMEOUT_SECONDS` | Socket timeout (1–60 s) | `10` | No | No | Invitations |
| `INVITATION_EXPIRE_HOURS` | Single-use invitation expiry window (1–720 h) | `72` | No | No | Invitations |

---

## 10. Development Demo Seeder (Backend CLI Only)

Never forwarded to frontend/Vite and refused outside `APP_ENV=development`.

| Variable | Purpose | Default | Required? | Sensitive? |
|---|---|---|---|---|
| `DEMO_SEED_ENABLED` | Enables `seed-demo` & `seed-demo-platform-admin` CLI commands | `False` | To run demo seeder | No |
| `DEMO_ADMIN_PASSWORD` | Password for demo `PROJECT_ADMINISTRATOR` (12–128 chars) | `None` | When `DEMO_SEED_ENABLED=true` | **Yes** |
| `DEMO_SUPERVISOR_PASSWORD` | Password for demo `CONTRACTOR_SUPERVISOR` | `None` | When `DEMO_SEED_ENABLED=true` | **Yes** |
| `DEMO_ENGINEER_PASSWORD` | Password for demo `FIELD_ENGINEER` | `None` | When `DEMO_SEED_ENABLED=true` | **Yes** |
| `DEMO_INSPECTOR_PASSWORD` | Password for demo `QUALITY_INSPECTOR` | `None` | When `DEMO_SEED_ENABLED=true` | **Yes** |
| `DEMO_PLATFORM_ADMIN_PASSWORD` | Password for demo `PLATFORM_ADMINISTRATOR` | `None` | For `seed-demo-platform-admin` (unless `--prompt-password`) | **Yes** |

---

## 11. Frontend Environment Variables (`VITE_*`)

`VITE_*` variables (except `VITE_API_PROXY_TARGET` and `VITE_ALLOWED_HOSTS`, which are Vite server-only) are **public** in browser bundles. Never place secrets here.

| Variable | Purpose | Default | Required? | Sensitive? | Where Read |
|---|---|---|---|---|---|
| `VITE_API_BASE_URL` | API base URL (keep `/api/v1` for same-origin proxy & cookie refresh) | `/api/v1` | Yes | No | `frontend/src/services/apiClient.ts` |
| `VITE_API_PROXY_TARGET` | Vite dev-server proxy target for `/api/v1` | `http://localhost:8000` (Compose: `http://backend:8000`) | No | No | `frontend/vite.config.ts` |
| `VITE_ALLOWED_HOSTS` | Extra allowed dev-server hostnames (CSV; `.devtunnels.ms` built-in) | `""` | No | No | `frontend/vite.config.ts` |
| `VITE_APP_TIMEZONE` | Display IANA timezone for UI dates/times | `Asia/Kolkata` | No | No | `frontend/src/config/timezoneConfig.ts` |
| `VITE_MAP_PROVIDER` | Basemap provider (`carto` or `custom`) | `carto` | No | No | `frontend/src/config/mapConfig.ts` |
| `VITE_CARTO_BASEMAP_API_KEY` | Optional public CARTO free-tier key | `""` | No | Public | `frontend/src/config/mapConfig.ts` |
| `VITE_MAP_TILE_URL` | Custom raster tile URL template | `""` | Only if `VITE_MAP_PROVIDER=custom` | Public | `frontend/src/config/mapConfig.ts` |
| `VITE_MAP_ATTRIBUTION` | Custom tile attribution text | `""` | Only if `VITE_MAP_PROVIDER=custom` | Public | `frontend/src/config/mapConfig.ts` |
| `VITE_MAP_DEFAULT_LAT` | Initial empty-map center latitude (`-85`..`85`) | `13.0827` (Chennai) | No | No | `frontend/src/config/mapConfig.ts` |
| `VITE_MAP_DEFAULT_LNG` | Initial empty-map center longitude (`-180`..`180`) | `80.2707` (Chennai) | No | No | `frontend/src/config/mapConfig.ts` |
| `VITE_MAP_DEFAULT_ZOOM` | Initial empty-map zoom (`1`..`18`) | `12` | No | No | `frontend/src/config/mapConfig.ts` |
