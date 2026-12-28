# InfraPulse Neon Production Migration — Persistent Implementation Checklist

**Updated:** 2026-12-28 (IST)  
**Authoritative Plan:** `docs/neon/INFRAPULSE_NEON_PRODUCTION_DEPLOYMENT_PLAN_2026-12-28.md`  
**Target Neon Project:** `Infrapulse` (`round-glade-63377734`, `aws-ap-southeast-1`, PG 18.7, branch `production` / `br-rapid-bar-brw2ecyk`, DB `neondb`, private bucket `uploads`)  
**Regular Android Package:** `com.infrapulse.field` (USB harness `com.infrapulse.field.usb` stays isolated)  
**Alembic Head:** `b6fc47a92061`

## Work Packages

### WP-0 — Repository Inventory & Live Preflight
- [x] Read authoritative deployment plan completely
- [x] Read Neon skills (`neon`, `neon-postgres`, `neon-object-storage`, `roles.md`, `branching.md`) and `.agents/rules/vision-qa-integrity.md`
- [x] Reverify live Neon state (project, single `production` branch, PG 18.7, `public` empty, `neon_auth` 9 tables, `postgis 3.6.4` available/not installed, `uploads` private & empty, only `neondb_owner` role, 2 branch credentials metadata only)
- [x] Complete codebase reference audit (storage client, env vars, migrations, live S3 tests, `/health`, CLI/scripts, frontend API URLs)
- [x] Check host CLIs (`neon 9.25.0`, `openssl`, `adb`, `android`, `java`, `docker` present; `render`/`fly`/`railway`/`koyeb`/`rclone`/`pg_dump`/`pg_restore`/`psql`/`gpg` missing; `adb devices` empty)
- [x] Record baseline backend (`ruff`, `mypy`, `pytest`) and frontend (`typecheck`, `lint`, `vitest`) results

### WP-1 — Explicit DB & Storage Provider Configuration Refactor
- [x] Add `DB_PROVIDER` (`local|neon`), `DATABASE_URL_UNPOOLED`, pool tuning settings (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_POOL_RECYCLE_SECONDS`, `DB_CONNECT_TIMEOUT_SECONDS`), `STORAGE_PROVIDER` (`local_s3|neon_s3`), and `AWS_*` settings mapping to `backend/app/core/config.py` with fail-closed hosted validation (no silent localhost/SeaweedFS fallback when `neon`/`neon_s3`)
- [x] Update `backend/app/db/session.py` (`resolve_database_url`, pooled engine args, TLS enforcement for Neon, SQLSTATE `53000` / quota error classification)
- [x] Update `backend/migrations/env.py` to prefer `DATABASE_URL_UNPOOLED` (and reject `-pooler` hostnames in Neon mode)
- [x] Create provider-neutral `backend/app/storage/s3_compatible_storage.py` (keeping `seaweedfs_s3.py` compatibility re-export so existing imports/tests remain intact), wire `STORAGE_PROVIDER=neon_s3` to `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`/`AWS_ENDPOINT_URL_S3`/`AWS_REGION`/`S3_BUCKET`, SigV4 + path-style, explicit error taxonomy (`StorageQuotaExceededError` for 402, `StorageAuthError` for 403, `StorageThrottledError` for 429/503 SlowDown, timeouts), bounded backoff (no retry on 402/403), optional checksum mode toggle validated against live Neon
- [x] Update `backend/app/services/evidence_service.py` to map new storage error subclasses cleanly (402 -> recoverable `503 STORAGE_QUOTA_EXCEEDED`, 403 -> `503 STORAGE_AUTH_FAILED`, 429/503 -> `503 STORAGE_THROTTLED`) and avoid logging raw `object_key` / bucket names
- [x] Add `backend/app/core/logging.py` secret/DSN/token/bucket/object-key redaction filter
- [x] Add `/readyz` readiness endpoint in `backend/app/main.py` (checks DB `SELECT 1`, Alembic head check, PostGIS check, storage configuration/bucket check without leaking secrets); keep `/health` and `/api/v1/health` as liveness
- [x] Add Neon-compatible role provisioning script `backend/scripts/provision_neon_roles.py` (least-privilege `infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`, resolving unguarded `f1b7c3e9a204`, `a9d4e2f7c105`, `b6fc47a92061` grants without editing applied migrations) and fix `capture_sessions` grant note / `provision_db_roles.py` consistency if needed
- [x] Update `scripts/verify_infra.py` to be provider-aware (skip `put_bucket_acl` on Neon; verify private access safely; clean up probes)
- [x] Update `.gitignore`, `.dockerignore`, `frontend/android/.gitignore`, and `.env.example` (add `.neon`, `frontend/dist-android/`, `*.dump`, `*.sql`, `*.bak`, `*.tar.gz`, `*.jks`, `*.keystore`; keep secrets out of templates)
- [x] Update `infrastructure/docker/backend.Dockerfile` to respect `$PORT` and run single worker cleanly with bounded memory

### WP-2 — Disposable Neon Branch Rehearsal
- [x] Create short-lived disposable child branch from `production` (with expiration)
- [x] Create isolated storage credential on disposable child branch (never reuse production credential)
- [x] Verify role bootstrap (`infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`), `CREATE EXTENSION IF NOT EXISTS postgis` (`3.6.4`), `ENABLE ALWAYS TRIGGER`, and full `alembic upgrade head` -> `b6fc47a92061` via direct connection
- [x] Verify `neon_auth` untouched, all tables/indexes/triggers/grants verified, `capture_sessions` + audit/payment append-only triggers enforced
- [x] Verify live `boto3 1.44.18` S3 round-trip (`put_object`, `get_object`, `head_object`, `delete_object`, private access denial, flexible checksum behavior) against child branch
- [x] Verify pooled runtime connection (`-pooler`), `pg_advisory_xact_lock` concurrency, spatial queries (`ST_Intersects`, `ST_DWithin`, `ST_Distance`, `ST_Area`), evidence SHA-256 round-trip, rework lineage, RBAC denials, and error handling against child branch
- [x] Delete temporary child branch and its storage credential after capturing results

### WP-3 — Test Isolation & Local Dev Preservation
- [x] Add fail-closed Neon/production storage guard in `backend/tests/conftest.py` and live-S3 tests (refuse any `*.neon.tech` / `STORAGE_PROVIDER=neon_s3` endpoint in default pytest)
- [x] Add opt-in Neon integration smoke test refusing to run without explicit disposable/non-production confirmation env var
- [x] Verify local Docker DB/SeaweedFS, `infrapulse_test`, USB harness docs/config, and frontend workflow remain intact
- [x] Verify unit tests for DB/storage provider selection, error classification, redaction, `/readyz`, and test guards

### WP-4 — Clean Production Neon Bootstrap
- [x] Reconfirm target project ID, branch `production` (`br-rapid-bar-brw2ecyk`), empty `public`, empty `uploads`
- [x] Provision `infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime` on `production` (store credentials safely via gitignored `.env.neon.production` / never print)
- [x] Enable `postgis` 3.6.4 in `public`
- [x] Run `alembic upgrade head` via direct `DATABASE_URL_UNPOOLED` (`b6fc47a92061`)
- [x] Verify tables, GiST spatial indexes, `ENABLE ALWAYS` triggers, grants, `neon_auth` untouched, `uploads` private & empty
- [x] Run live production `uploads` Object Storage smoke check via short-lived credential and immediately revoke it (owner to issue final 90-day Render credential)
- [x] Run minimal DB smoke check (`neon_smoke_test.py --allow-production-smoke --skip-storage`) with zero fake/demo rows left in production

### WP-5 — External FastAPI HTTPS Hosting Preparation & Deployment
- [x] Check available free/existing hosting options (no unauthorized billing/paid upgrade)
- [x] Add Render Blueprint (`render.yaml`) and deployment guide/configuration targeting Singapore Docker deployment using `infrastructure/docker/backend.Dockerfile`, `/readyz`, `$PORT`, >=12 MiB body & >=90s timeout notes
- [x] Verify production Docker image build and `PORT=10000` `/health` + `/readyz` smoke check (temp image/container removed)
- [ ] **BLOCKED (owner action):** Provision external HTTPS host (recommended Render Standard Singapore, paid) & custom domain

### WP-6 — Capacitor Android Production Configuration
- [x] Verify `com.infrapulse.field` vs `com.infrapulse.field.usb` separation (confirmed on `RZCW61MB2DL`)
- [x] Run Android config tests (`4/4 pass`) and scan built/synced assets (`86` files, `0` real secrets)
- [ ] **BLOCKED (depends on WP-5 HTTPS host & release keystore):** Build signed `com.infrapulse.field` APK & run 15-step device acceptance

### WP-7 — Paired Backup & Recovery Tooling & Verification Drill
- [x] Implement encrypted PostgreSQL backup script (`pg_dump -Fc` via `DATABASE_URL_UNPOOLED` + `openssl` AES-256-CBC/PBKDF2 encryption, supports Docker `postgres:18-alpine`)
- [x] Implement independent Object Storage backup + SHA-256 manifest builder + verifier + restore script
- [x] Execute real end-to-end backup + restore drill against disposable branch (`WP7_DRILL_EXIT=0`, PostGIS SRID 4326 valid geometry + SHA-256 manifest verified)

### WP-8 — Full Regression Gates & Final Reports
- [x] Run backend `ruff`, `mypy`, core+new `pytest` (`85 passed`), and `alembic check` (on Neon `production`)
- [x] Run frontend `typecheck`, `lint`, `build`, `android-config.test.cjs`, and record baseline `vitest` (`272/273`)
- [x] Write all required reports under `docs/neon/` (and update authoritative plan status section) with zero secrets and truthful evidence
- [x] Clean up all temporary branches, rehearsal/smoke credentials, and scratch containers/images
