# InfraPulse — Production Configuration Contract

**No secret values are included in this document.**

## 1. Explicit Provider Selectors

| Environment | `APP_ENV` | `DB_PROVIDER` | `STORAGE_PROVIDER` | Database Target | Storage Target |
|---|---|---|---|---|---|
| Local Docker / CLI | `development` | `local` | `local_s3` | Local PostGIS (`db:5432` / `localhost:5432`) | Local SeaweedFS (`seaweedfs:8333` / `localhost:8333`) |
| Automated Tests (`pytest`) | `test` | `local` | `local_s3` | Isolated `infrapulse_test` (blocks `*.neon.tech`) | Local SeaweedFS or mocks (blocks `*.neon.tech`) |
| Production Hosted FastAPI | `production` | `neon` | `neon_s3` | Neon pooled `-pooler` (`infrapulse_runtime`, TLS required) | Neon Object Storage private `uploads` bucket (`AWS_*`) |

## 2. Production Hosting Environment Variables (`render.yaml`)

| Variable | Required | Value / Source | Notes |
|---|---|---|---|
| `APP_ENV` | Yes | `production` | Disables OpenAPI docs, enforces Secure cookies & JWT secret checks |
| `DB_PROVIDER` | Yes | `neon` | Disables `APP_DB_*` & `localhost` fallback |
| `DATABASE_URL` | Yes | Neon pooled URL (`-pooler`) with `infrapulse_runtime` & `sslmode=require&channel_binding=require` | Secret; copied from operator handoff `.env.neon.production` into host secret manager |
| `DATABASE_URL_UNPOOLED` | Migrations/Backups only | Neon direct URL (NO `-pooler`) with `infrapulse_migrator` & `sslmode=require` | Do NOT attach to everyday FastAPI web process unless running controlled admin jobs |
| `DB_POOL_SIZE` | No | `5` | Bounded for single worker |
| `DB_MAX_OVERFLOW` | No | `5` | Bounded burst allowance |
| `DB_POOL_TIMEOUT_SECONDS` | No | `30` | Explicit queue timeout |
| `DB_POOL_RECYCLE_SECONDS` | No | `300` | Matches Neon 5-min idle suspension window |
| `DB_CONNECT_TIMEOUT_SECONDS` | No | `10` | Explicit connect timeout |
| `STORAGE_PROVIDER` | Yes | `neon_s3` | Reads `AWS_*`, disables SeaweedFS fallback & implicit `CreateBucket` |
| `S3_BUCKET` | Yes | `uploads` | Private bucket on Neon `production` branch |
| `AWS_ENDPOINT_URL_S3` | Yes | `https://br-rapid-bar-brw2ecyk.storage.c-6.ap-southeast-1.aws.neon.tech` | Branch-scoped S3 endpoint |
| `AWS_REGION` | Yes | `ap-southeast-1` | Singapore |
| `AWS_ACCESS_KEY_ID` | Yes | Secret (90-day credential with `storage:read`, `storage:write`) | Rotate every 90 days |
| `AWS_SECRET_ACCESS_KEY` | Yes | Secret | Server-side only; never in `VITE_*` or APK |
| `JWT_SECRET_KEY` | Yes | Secret (`>= 32` chars, CSPRNG) | Generated fresh for production |
| `AUTH_REFRESH_COOKIE_SAMESITE` | Yes | `lax` | Compatible with `https://field.<api-host>` ↔ `https://<api-host>` same-site |
| `AUTH_REFRESH_COOKIE_SECURE` | Yes | `true` | HTTPS only |
| `CORS_ORIGINS` | Yes | `https://field.<api-host>` (+ web origin if hosted) | Exact origins only; no wildcard |
| `FRONTEND_BASE_URL` | Yes | `https://field.<api-host>` | Matches CSRF allowlist |
| `API_BASE_URL` | Yes | `https://<api-host>/api/v1` | Public HTTPS API URL |
| `VISION_ENABLED` | Yes | `false` | Legacy ONNX disabled |
| `AI_INSPECTION_ENABLED` | Yes | `false` | Advisory AI disabled by default |
| `AI_EXPLANATIONS_ENABLED` | Yes | `false` | Disabled by default |
| `PAYMENT_PROVIDER_MODE` | Yes | `disabled` | Hard-blocks live payment execution |
| `DEMO_SEED_ENABLED` | Yes | `false` | Refused outside `development` |
| `SMTP_ENABLED` | No | `false` | Optional; manual invite fallback works without SMTP |
| `MAX_UPLOAD_BYTES` | Yes | `10485760` | Reverse proxy must permit `>= 12 MiB` body & `>= 90 s` timeout |

## 3. PostgreSQL Role Model (Neon PG 18.7)

| Role | Login | Attributes | Purpose |
|---|---|---|---|
| `neondb_owner` | Yes | Neon managed (`neon_superuser`) | Initial one-time role/PostGIS bootstrap ONLY; NEVER used by FastAPI |
| `infrapulse_owner` | No (`NOLOGIN`) | `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT` | Owns all 36 `public` app tables & trigger functions |
| `infrapulse_migrator` | Yes | Same non-elevated attrs; `SET`-only member of `infrapulse_owner` | Runs direct Alembic migrations (`DATABASE_URL_UNPOOLED`) |
| `infrapulse_runtime` | Yes | Same non-elevated attrs; NO membership in owner/migrator | Everyday FastAPI SQL (`DATABASE_URL` pooled `-pooler`) |

### Privilege Boundaries Verified
- `audit_events`, `payment_authorization_events`, `payment_execution_events`: `SELECT, INSERT` ONLY (`UPDATE`/`DELETE`/`TRUNCATE` revoked + `ENABLE ALWAYS` triggers).
- `capture_sessions` and payment operational tables (`payment_milestones`, `payment_milestone_work_packages`, `contractor_provider_onboardings`, `payment_instructions`, `payment_execution_outbox`, `payment_webhook_receipts`, `payment_reconciliation_records`): `SELECT, INSERT, UPDATE` (no `DELETE`).
- `alembic_version`, `spatial_ref_sys`, `geometry_columns`, `geography_columns`: `SELECT` only.
- `neon_auth` schema: ZERO privileges for `infrapulse_runtime` (`42501`).

## 4. First Platform Administrator Bootstrap

Run once against the deployed production environment (with `DATABASE_URL` set in shell, never in source control):

```powershell
cd backend
.venv\Scripts\python.exe -m app.cli bootstrap-platform-admin --email <owner-email> --create-if-missing
```

Prompts securely via `getpass` for a 12–128 character password and locks permanently once an active `PLATFORM_ADMINISTRATOR` exists.

## 5. Health & Readiness Endpoints

- `GET /health` — liveness only (`200 OK`, no DB/S3 dependency).
- `GET /api/v1/health` — API v1 liveness only (`200 OK`).
- `GET /readyz` — readiness probe checking `database` (`SELECT 1`), `postgis`, `migrations` (`alembic_version == head`), and `storage` (`head_bucket`, read-only). Returns `200 ready` or `503 not_ready` with safe status labels (`ok`, `unavailable`, `quota_exceeded`, `throttled`, `auth_failed`, `bucket_missing`, `behind`, `missing`). Configure Render health check to `/readyz`.
