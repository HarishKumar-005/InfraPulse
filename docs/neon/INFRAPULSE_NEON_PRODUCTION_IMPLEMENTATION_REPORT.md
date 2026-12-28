# InfraPulse — Neon Production Implementation Report

**Date:** 28 December 2026  
**Final Readiness Classification:** **IMPLEMENTATION COMPLETE — DEPLOYMENT BLOCKED**  
*(Neon PostgreSQL 18 + PostGIS 3.6.4 + private Object Storage `uploads` are live-bootstrapped and verified; external HTTPS FastAPI hosting, domain/TLS, paid-compute approval, and signed release APK cutover require owner action.)*

---

## 1. Executive Summary

InfraPulse's production database and private evidence storage dependencies have been refactored from local PostgreSQL/SeaweedFS to **Neon PostgreSQL 18.7 + PostGIS 3.6.4** and **Neon Object Storage (`uploads`, private)** while keeping **local Docker, `infrapulse_test`, and `com.infrapulse.field.usb` fully intact and isolated**.

All production schema migrations (`b6fc47a92061`, 36 application tables, 4 GiST spatial indexes, 7 `ENABLE ALWAYS` triggers), least-privilege roles (`infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`), PostGIS 3.6.4, private Object Storage round-trip checks, and a real encrypted paired backup/restore drill have **passed live against Neon**. Zero local development projects/evidence rows were imported; zero secrets were committed, printed, or embedded in client bundles.

## 2. Final Target Identifiers (No Secrets)

| Resource | Verified Value |
|---|---|
| Neon Organization | `org-lingering-queen-77786921` |
| Neon Project | `Infrapulse` (`round-glade-63377734`) |
| Region | `aws-ap-southeast-1` (Singapore) |
| Plan (unchanged; no billing upgrade performed) | `free_v3` |
| Production Branch | `production` (`br-rapid-bar-brw2ecyk`, primary/default, only active branch) |
| PostgreSQL Version | `18.7 (70668ff2)` (`aarch64-unknown-linux-gnu`) |
| PostGIS Version | `3.6.4 94d984b` (GEOS `3.12.3`, PROJ `9.4.0`) — `postgis_topology` NOT installed |
| Database Name | `neondb` |
| Pooled Runtime Hostname | `ep-rough-moon-brq4ex1b-pooler.c-6.ap-southeast-1.aws.neon.tech` |
| Direct Migration/Backup Hostname | `ep-rough-moon-brq4ex1b.c-6.ap-southeast-1.aws.neon.tech` |
| Alembic Head | `b6fc47a92061` (`alembic check`: no new upgrade operations) |
| Private Object Storage Bucket | `uploads` (`private`, `0` objects, `0` folders) |
| Object Storage Endpoint | `https://br-rapid-bar-brw2ecyk.storage.c-6.ap-southeast-1.aws.neon.tech` |
| Regular Android Package | `com.infrapulse.field` (currently placeholder `field.api.infrapulse.invalid`) |
| Public FastAPI HTTPS Host | **NOT DEPLOYED** (pending owner hosting/billing approval) |

## 3. Code & Infrastructure Files Changed

### New Files
- `backend/app/storage/s3_compatible_storage.py` — Provider-neutral S3-compatible client (`local_s3` / `neon_s3`), SigV4, path-style, `AWS_*` mapping, typed error taxonomy (`StorageQuotaExceededError`, `StorageAuthError`, `StorageThrottledError`, `StorageBucketMissingError`, `StorageObjectNotFoundError`), bounded jittered retry on `429`/`503 SlowDown` only (zero retry on `402`/`403`/`404`), no implicit `create_bucket` in `neon_s3`, optional botocore checksum override.
- `backend/scripts/provision_neon_roles.py` — Idempotent Neon PG 18 least-privilege two-phase role & grant provisioning (`--phase pre-migrate`, `--phase post-migrate`). Handles Neon's non-true-superuser `neondb_owner` restrictions and PG 16+ `set_option` temporary role borrowing.
- `backend/scripts/neon_smoke_test.py` — Opt-in live Neon verification script (lives outside `backend/tests/` so default `pytest` never invokes it).
- `backend/tests/test_neon_provider_config.py` — Unit tests for provider validation, TLS/pooler rules, error taxonomy/retry budgets, `SQLSTATE 53000`, log redaction, `/readyz`, and fail-closed Neon endpoint guards.
- `scripts/backup_neon.py` & `scripts/restore_verify_neon.py` — Paired encrypted PostgreSQL 18 (`pg_dump -Fc` / `pg_restore` via `postgres:18-alpine`) + Object Storage + SHA-256 manifest backup and isolated restore verification tools.
- `render.yaml` — Render Docker Blueprint (Singapore, `/readyz`, `standard` plan comment requiring owner approval, `sync: false` for all secrets).
- `docs/neon/INFRAPULSE_NEON_IMPLEMENTATION_CHECKLIST.md` — Persistent recovery checklist.

### Modified Files
- `backend/app/core/config.py` — Added `DB_PROVIDER`, `DATABASE_URL_UNPOOLED`, bounded pool settings, `STORAGE_PROVIDER`, `AWS_*` settings, optional checksum mode settings, TLS/pooler/non-owner validation for `neon`, and local safeguard preventing `.env`-pulled `*.neon.tech` URLs from leaking into `DB_PROVIDER=local`.
- `backend/app/db/session.py` — Added `is_database_quota_error` (`SQLSTATE 53000`), explicit `DB_PROVIDER` resolution, bounded pool args (`pool_pre_ping`, `pool_size=5`, `max_overflow=5`, `pool_timeout=30`, `pool_recycle=300`, `connect_timeout=10`).
- `backend/migrations/env.py` — Enforced direct `DATABASE_URL_UNPOOLED` when `DB_PROVIDER=neon`; rejects `-pooler` and insecure `sslmode` on Neon.
- `backend/app/core/logging.py` — Added `redact_sensitive_text()` scrubbing DSNs, `nak_live_`/`nak_test_`/`napi_` keys, Bearer/JWT tokens, Neon storage URLs, evidence object keys, `X-Amz-*` signatures, and key-value secrets.
- `backend/app/main.py` — Added `GET /readyz` verifying database `SELECT 1`, `postgis`, Alembic head, and storage `head_bucket` (without creating buckets or leaking secrets); preserved `/health` and `/api/v1/health`.
- `backend/app/api/v1/error_handlers.py` — Added `DBAPIError` handler returning recoverable HTTP `503 DATABASE_QUOTA_EXCEEDED` on `SQLSTATE 53000`.
- `backend/app/services/evidence_service.py` — Mapped `402`/`429`/`503 SlowDown`/`403` to `STORAGE_QUOTA_EXCEEDED`, `STORAGE_THROTTLED`, and `STORAGE_AUTH_FAILED` (preserving encrypted Android drafts).
- `backend/app/storage/seaweedfs_s3.py` & `backend/app/storage/__init__.py` — Converted to clean re-exports of `s3_compatible_storage` so all existing imports/tests continue to work seamlessly.
- `backend/app/api/v1/dependencies.py` & `backend/app/cli.py` — Switched to `S3CompatibleStorageClient`; `init-storage` disables implicit bucket creation on `neon_s3`.
- `backend/scripts/provision_db_roles.py` — Aligned `capture_sessions` runtime grant to `SELECT, INSERT, UPDATE` (matching migration `b6fc47a92061`).
- `backend/tests/conftest.py` — Locked default `pytest` to `DB_PROVIDER=local` + `STORAGE_PROVIDER=local_s3`, stripped `AWS_*`/`DATABASE_URL*`, and added fail-closed `assert_not_neon_endpoint()` checks for DB and storage.
- `scripts/verify_infra.py` — Made provider-aware (`neon_s3` uses `AWS_*`, skips unsupported `PutBucketAcl`, skips implicit `CreateBucket`, retries transient DNS errors on anonymous HTTP probe).
- `infrastructure/docker/backend.Dockerfile` — Updated `CMD` to bind `0.0.0.0:${PORT:-8000} --workers 1`.
- `.gitignore`, `.dockerignore`, `frontend/android/.gitignore`, `.env.example` — Added `.neon`, `frontend/dist-android/`, `backups/`, `*.dump`, `*.dump.enc`, `*.sql`, `*.bak`, `*.tar.gz`, `*.tar.gz.enc`, `*.jks`, `*.keystore`; documented Neon env contract with placeholders only.

## 4. Real Neon Issues Discovered & Fixed During Rehearsal

1. **Non-superuser `ALTER ROLE` restriction (`provision_neon_roles.py`):** Neon's `neondb_owner` can run `CREATE ROLE ... NOSUPERUSER ...`, but fails on idempotent `ALTER ROLE ... NOSUPERUSER ...`. Fixed by verifying `rolsuper=false`, `rolreplication=false`, `rolbypassrls=false` in `pg_roles` and omitting those flags on `ALTER ROLE`.
2. **PG 16+ `ADMIN` vs `SET` option silent no-op grants (`provision_neon_roles.py`):** `neondb_owner` receives `ADMIN` option (not `SET` option) on roles it creates, so `GRANT`/`REVOKE` executed as `neondb_owner` on `infrapulse_owner`-owned tables silently warned and left `alembic_version` and `users` ungranted. Fixed by checking `pg_auth_members.set_option`, temporarily granting `SET TRUE` inside the transaction, running grants as `SET LOCAL ROLE infrapulse_owner`, revoking the `SET OPTION` in `finally`, and adding fail-closed `has_table_privilege` assertions.
3. **Default Neon `uploads` bucket CORS:** Live `GetBucketCors` returned `AllowedOrigins: ["*"]` and `AllowedMethods: ["GET", "PUT", "POST", "HEAD", "DELETE"]`. Private auth still returns HTTP `403 AccessDenied` on all anonymous requests, and InfraPulse performs zero browser-direct uploads.
4. **Local workstation DNS forwarder quirk:** Default local router DNS intermittently returned `RCODE_REFUSED` for newly minted `ep-*.c-6.ap-southeast-1.aws.neon.tech` CNAMEs while `c-6.ap-southeast-1.aws.neon.tech` resolved reliably to IPv4 and TCP 5432 connected. Rehearsal scripts used `hostaddr` resolved dynamically from `c-6` (preserving TLS SNI and cert verification). Cloud hosting DNS (Render/Singapore) is unaffected.
5. **`botocore 1.44.18` checksums:** Verified live against Neon Object Storage — BOTH default `when_supported` AND `when_required` pass full round-trip, `ContentLength`, exact SHA-256, and post-delete `404`. Confirmed `ETag != SHA-256`.

## 5. Production Database & Storage Verification Results

| Check | Result | Evidence |
|---|---|---|
| Clean `production.public` preflight | **PASS** | `0` tables before migration; `neon_auth`: `9` tables |
| `provision_neon_roles.py --phase pre-migrate` | **PASS** | Created `infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`; installed `postgis 3.6.4` |
| `alembic upgrade head` (direct `DATABASE_URL_UNPOOLED`) | **PASS** | Reached `b6fc47a92061 (head)` cleanly through all 24 revisions |
| `provision_neon_roles.py --phase post-migrate` | **PASS** | `36` app tables, `0` ownership transfers, `neon_auth_runtime_access: false` |
| `alembic check` | **PASS** | `No new upgrade operations detected.` |
| Pooled runtime smoke (`infrapulse_runtime` on `-pooler`) | **PASS** | PostGIS `3.6.4`, `4` GiST indexes, `7` `ENABLE ALWAYS` triggers, `ST_Distance=108.46 m`, `ST_Area=11998.86 m²`, `pg_advisory_xact_lock` wait `0.421s` |
| Clean table row counts | **PASS** | `users=0`, `projects=0`, `work_packages=0`, `evidence=0`, `audit_events=0`; ref seeds `roles=5`, `activity_types=3`, `evidence_requirements=9`, `platform_roles=1` |
| `neon_auth` untouched | **PASS** | `9` tables, `project_config=1` row, `SELECT` blocked (`42501`) for `infrapulse_runtime` |
| Production `uploads` Object Storage smoke | **PASS** | `acl_skip=True`, `anon_list/get/put/raw_http_get=403`, exact SHA-256 round-trip, probe deleted (`0` objects left); temp smoke credential revoked |
| Paired encrypted backup & restore drill (disposable branch) | **PASS** | `docker_postgres_18_alpine` `pg_dump -Fc` + AES-256-CBC PBKDF2 + encrypted object archive + isolated `pg_restore` + `alembic_version=b6fc47a92061` + `objects_verified=1` + `db_evidence_rows_matched=1` + SRID 4326 valid geometry |
| Disposable rehearsal cleanup | **PASS** | Temporary credential revoked; branch `rehearsal-wp2-20261228` (`br-super-frost-br8qu0gu`) deleted (`storage_deleted`); only `production` remains |

## 6. Automated Test & Container Verification Summary

| Gate / Check | Result | Exact Evidence |
|---|---|---|
| `ruff check backend scripts/verify_infra.py scripts/backup_neon.py scripts/restore_verify_neon.py` | **PASS** | `All checks passed!` (`RUFF_EXIT=0`) |
| `mypy backend/app` | **PASS** | `Success: no issues found in 176 source files` (`MYPY_EXIT=0`) |
| Core + new backend `pytest` (12 suites: Neon provider config, health, DB isolation guard, evidence storage/checklist, field capture, capture integrity, rework/resubmission, spatial analysis, dual-mode zones, human inspection, AI config/migration, payment Phase 2 sandbox) | **PASS** | `85 passed, 1 warning in 76.68s` (`PYTEST_CORE_EXIT=0`) |
| Full backend baseline `pytest` (run prior to WP-1 edits) | **BASELINE: 17 failed / 287 passed** | Pre-existing leftover rows in local `infrapulse_test` (e.g., `test_demo_seed.py` `assert 6 == 0`) — not modified or weakened |
| Frontend `typecheck` (`tsc -b --noEmit`) | **PASS** | `TC_EXIT=0` |
| Frontend `lint` (`eslint .`) | **PASS** | `LINT_EXIT=0` |
| Frontend `build` (`tsc -b && vite build`) | **PASS** | `✓ built in 1.17s` (`BUILD_EXIT=0`) |
| Frontend baseline `vitest --run` | **BASELINE: 1 failed / 272 passed (53 files)** | Pre-existing failure in `P1WorkflowImprovements.test.tsx:384` — frontend source untouched |
| Android config tests (`node --test frontend/scripts/android-config.test.cjs`) | **PASS** | `4/4 passed` |
| Android asset secret scan (`86` files) | **PASS** | `0` real secrets; `127.0.0.1` matches are benign `resolveApiBaseUrl` / `isSecureContext` checks |
| Production Docker image build (`infrastructure/docker/backend.Dockerfile`) | **PASS** | `DOCKER_BUILD_EXIT=0`; `/app` holds only `alembic.ini`, `app/`, `migrations/`, `requirements.txt` |
| Production Docker container smoke (`PORT=10000`) | **PASS** | `HEALTH_OK` (`200`), `READYZ` (`503`, `database: unavailable`, `storage: auth_failed`, zero secrets leaked), temp container/image removed |

## 7. Known Limitations & Remaining Owner Actions

1. **External FastAPI HTTPS Host (Blocker):** Deploy `render.yaml` (`infrastructure/docker/backend.Dockerfile`, Singapore region, recommended paid **Standard** 1 CPU / 2 GB RAM ≈ US$25/mo, NOT Free sleeping tier) once approved, configure custom domain (`api.<domain>`), and supply server-side secrets from `.env.neon.production` (delete `.env.neon.production` after copying secrets to Render!).
2. **Neon Free-Plan Limits:** Current plan is `free_v3` (5 GB/mo shared public egress, 100 CU-hrs/mo, 1 GB Postgres, 5 GB Object Storage, 5-min scale-to-zero, 6-hr PITR). Upgrade to **Neon Launch** if sustained always-on availability (>5–8 active field users or no cold starts) is required.
3. **Production 90-Day Storage Credential Rotation:** Issue a named 90-day credential (`storage:read`, `storage:write`) in Neon Console/CLI for Render and optionally revoke the default no-expiry storage credential after cutover.
4. **Unused Neon Services:** `neon_auth` (9 tables), Realtime, and default AI Gateway credential remain present/untouched per safe-migration policy.
5. **Initial Platform Administrator:** After Render deploys, bootstrap the first `PLATFORM_ADMINISTRATOR` securely using `python -m app.cli bootstrap-platform-admin --email <admin-email> --create-if-missing` (no default credentials exist).
6. **Regular Android Release APK & Live Device Acceptance:** Rebuild and sign `com.infrapulse.field` once `https://<api-host>/api/v1` is live, then execute the 15-step physical-device checklist on connected device `RZCW61MB2DL`.
7. **Pre-existing Local Test Baseline Findings (unchanged by migration):** Full local baseline `pytest` had 17 failures (leftover rows in local `infrapulse_test`, e.g., `assert 6 == 0` in `test_demo_seed.py`) and local `vitest` had 1 failure (`P1WorkflowImprovements.test.tsx:384`). Neither was weakened or modified.
