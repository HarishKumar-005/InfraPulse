# InfraPulse — Neon PostgreSQL + Object Storage Migration Readiness Audit

**Audit date:** 28 December 2026  
**Project:** InfraPulse — Virtusa Jatayu Season 6, Use Case 2  
**Target platform:** Existing Neon project (`Infrapulse`), Singapore (`aws-ap-southeast-1`)  
**Scope:** Local PostgreSQL/PostGIS + SeaweedFS → Neon PostgreSQL + Neon Object Storage  
**Mode:** Read-only audit and report generation only (no migrations, code edits, or remote mutations performed)  

---

## Finding Label Legend

- **VERIFIED** — directly established from inspected repository files, live read-only Neon MCP/CLI output, local read-only DB inspection, or official documentation fetched on 28 December 2026.
- **REPORTED** — supplied by the user prompt or earlier setup summary and not independently re-observed (e.g., `.env` contents, which were intentionally never read).
- **INFERRED** — logical conclusion derived from verified evidence; reasoning is stated explicitly.
- **BLOCKER** — must be resolved before executing the migration against Neon.
- **RISK** — could cause runtime failure, data loss, data exposure, quota exhaustion, or unavailable service if unmitigated.
- **DECISION REQUIRED** — requires explicit product/owner approval before implementation.
- **NOT APPLICABLE** — verified absent or outside the migration scope, with reason.

---

## 1. Executive Summary

InfraPulse is **architecturally well-suited** for moving its authoritative database to **Neon PostgreSQL 18 + PostGIS 3.6.4** and its private evidence store to **Neon Object Storage**, while keeping **React 19 + Vite + Capacitor Android** as the client and **FastAPI** as the sole API, RBAC, and security boundary.

The codebase already exhibits strong cloud-readiness properties:
- **PgBouncer transaction-pooler safe SQL & locking** (**VERIFIED**): Every advisory lock uses transaction-scoped `pg_advisory_xact_lock(:ns, :key)` inside transactions; there are zero session-level advisory locks, `LISTEN`/`NOTIFY`, `PREPARE`/`DEALLOCATE`, temporary tables, `WITH HOLD` cursors, or `search_path` mutations.
- **Minimal, clean S3 surface** (**VERIFIED**): All S3 traffic goes through one module (`backend/app/storage/seaweedfs_s3.py`) using only **6 core operations** (`head_bucket`, `create_bucket`, `put_object`, `get_object`, `head_object`, `delete_object`), already configured with SigV4 and path-style addressing. There are zero presigned URLs, zero browser-direct uploads, zero multipart uploads, and zero SeaweedFS filer/master HTTP calls in application code.
- **Strong evidence integrity & key design** (**VERIFIED**): Canonical object keys are server-derived, random-UUID-based (`projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{jpg|png}`), never reuse client filenames, never overwrite on retry/rework, and carry a DB `UNIQUE` constraint. SHA-256 verification uses application-computed digests over normalized stored bytes (and raw bytes for capture sessions), completely independent of S3 `ETag`.
- **Zero secret leaks to frontend/Android** (**VERIFIED**): A scan across all 136 built/asset files under `frontend/dist`, `frontend/dist-android`, and `frontend/android/app/src/main/assets` returned zero references to DB, Neon, AWS, S3, or backend secrets.

However, migration **must NOT begin** until concrete **BLOCKERS** are addressed:

| ID | Label | Summary |
|---|---|---|
| B-01 | **BLOCKER** | **3 Alembic migrations contain unguarded `GRANT`/`REVOKE ... infrapulse_runtime`** (`f1b7c3e9a204:432-441`, `a9d4e2f7c105:164-171`, `b6fc47a92061:95`) and will fail on a fresh Neon branch lacking role `infrapulse_runtime`. |
| B-02 | **BLOCKER** | **PostGIS is available (`3.6.4`) but not yet enabled** on Neon `production`; migration `d0cbec7f6c49:51` executes `CREATE EXTENSION IF NOT EXISTS postgis` and requires owner/extension privileges verified cleanly beforehand. |
| B-03 | **BLOCKER** | **Environment variable precedence & naming mismatch:** `backend/app/db/session.py` lets `APP_DB_*` override a `.env`-only `DATABASE_URL`; `backend/migrations/env.py` has no `DATABASE_URL_UNPOOLED` support; `backend/app/storage/seaweedfs_s3.py` reads `S3_*` and never reads Neon's `AWS_*` variables. |
| B-04 | **BLOCKER** | **No runtime TLS / pool / checksum configuration audit complete:** `session.py` sets no `pool_size`/`max_overflow`/`pool_recycle`/`sslmode` helper; `botocore 1.44.18` defaults to `request_checksum_calculation="when_supported"` and `response_checksum_validation="when_supported"`, which must be tested against Neon Object Storage before cutover. |
| B-05 | **BLOCKER** | **External FastAPI HTTPS hosting is not yet provisioned.** Hosting only Neon PostgreSQL + Object Storage does not make the Capacitor APK (`com.infrapulse.field`) work when the developer workstation is off. |
| B-06 | **BLOCKER** | **Backup/recovery scripts do not exist** in the repo; Neon instant restore does **not** rewind Object Storage, and the Free plan provides only a **6-hour** Postgres PITR window and **1 manual snapshot**. |

**Overall Verdict: NO-GO for immediate cutover; CONDITIONAL GO for a separately approved Phase 2 migration plan** once the blockers and scope decisions in Sections 23 and 26 are resolved.

---

### Direct Answers to the 17 Audit Questions

1. **Can current SQLAlchemy/GeoAlchemy2/Alembic run on Neon PG 18 + PostGIS?** **Yes, with migration fixes and validation** (**INFERRED** from verified specs): `sqlalchemy 2.1.9`, `geoalchemy2 0.21.0`, `psycopg 3.3.9`, `alembic 1.20.1` support PG 18 + PostGIS 3.6.4, and every PostGIS function used is standard PostGIS 3.x. However, the 3 unguarded `infrapulse_runtime` migrations (B-01) and `ENABLE ALWAYS TRIGGER` privileges under `neondb_owner` (not `rolsuper`, member of `neon_superuser`) must be validated on a disposable branch first.
2. **What must change in DB URL selection and precedence?** Introduce explicit environment/provider mode and ensure: runtime uses pooled `DATABASE_URL` (with `sslmode=require`), Alembic/admin/backup uses direct `DATABASE_URL_UNPOOLED`, and `APP_DB_*` / `MIGRATOR_DB_*` do not silently override Neon URLs in hosted mode. See Section 7.
3. **Which code paths require direct connections?** Alembic migrations (`backend/migrations/env.py`), `pg_dump`/`pg_restore` backups, role provisioning (`backend/scripts/provision_db_roles.py`), and any future DDL/`CREATE INDEX CONCURRENTLY`/`LISTEN`/`NOTIFY`. All FastAPI runtime routes and `pg_advisory_xact_lock` calls are safe on the pooled endpoint. See Section 10.
4. **Does the existing migration chain safely build the full schema on empty Neon `production`?** **No — blocked by B-01.** Three later revisions (`f1b7c3e9a204`, `a9d4e2f7c105`, `b6fc47a92061`) issue unguarded `GRANT`/`REVOKE ... infrapulse_runtime`. Early revisions guard with `IF EXISTS (SELECT 1 FROM pg_roles ...)`. Also, `neon_auth` is safely ignored by `env.py:51-53`. See Section 9.
5. **Which actual SeaweedFS S3 operations are compatible with Neon?** All 6 runtime operations (`head_bucket`, `create_bucket`, `put_object`, `get_object`, `head_object`, `delete_object`) are listed as supported by Neon Object Storage (docs checked 2026-12-28). **Exception outside runtime:** `scripts/verify_infra.py:126` calls `put_bucket_acl(ACL="private")`, which returns **`501 Not Implemented`** on Neon. See Section 12.
6. **Which storage behaviors need code changes?** (a) Support `AWS_*` env vars (or map them cleanly to `S3_*`) and branch-scoped credentials; (b) skip `create_bucket` when targeting a pre-provisioned Neon bucket or handle `storage:write` absence gracefully; (c) validate `botocore 1.44.18` flexible checksum behavior (`when_supported` vs `when_required`); (d) add explicit `503 SlowDown` backoff/retry (beyond `max_attempts=2`); (e) remove `put_bucket_acl` from `scripts/verify_infra.py` for Neon targets; (f) add orphan object reconciliation for failed post-upload DB commits. See Sections 11–14.
7. **Can existing hashes, object references, upload receipts, idempotency, and rework history be preserved?** **Yes** (**VERIFIED**). All hashes, receipts, idempotency state (`capture_sessions`), lineage (`supersedes_submission_id`), and frozen checklists (`checklist_snapshot_json`) live in PostgreSQL; S3 keys are arbitrary server-generated paths with zero provider-specific format assumptions; HTTP `ETag` is InfraPulse's normalized SHA-256 hex digest, not S3's `ETag`. See Section 13.
8. **Is the current object-key strategy safe against key collisions/overwrites?** **Yes** (**VERIFIED**): Every upload creates a fresh `uuid.uuid4()` `evidence_id` and builds `projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{ext}` with a DB `UNIQUE` constraint on `evidence.object_key`. Local DB confirms **66 distinct keys across 66 rows**. See Section 14.
9. **Is the existing `uploads` bucket actually present and private?** **Yes** (**VERIFIED** via Neon MCP `list_storage_buckets` and CLI `neon buckets list`): bucket `uploads`, `access_level: "private"`, created `2026-12-28T12:42:38Z`, currently empty (`objects: []`, `folders: []`). See Section 15.
10. **Are Neon storage credentials scoped correctly and kept server-side?** **Partially** (**VERIFIED**): The default branch credential (`a3c534ebe907`, `nak_live_***`) is branch-scoped to `production` (and descendants) with `storage:read` + `storage:write`, no expiry configured, and not present in any frontend/Android bundle. **Gap:** no separate dev/test branch credential exists yet, and **FastAPI does not yet consume `AWS_*`**. See Section 16.
11. **Are any secrets or storage credentials at risk of entering React or Android APK?** **None found currently** (**VERIFIED** across 136 built/asset files). `android-build.mjs:10` sets `envDir: false`. Keep `AWS_*`, `DATABASE_URL*`, and `NEON_*` strictly out of `VITE_*`. See Sections 16 & 19.
12. **Can local Docker dev and tests continue safely after hosted migration?** **Yes** (**VERIFIED**), because `docker-compose.yml` isolates local `db` + `seaweedfs` with explicit env overrides, `backend/tests/conftest.py` pops `DATABASE_URL` and fails closed unless DB ends in `_test`, and `tools/usb-field-test/` runs completely isolated. One caution: host-side CLI/pytest runs must never accidentally read Neon `.env` credentials without isolation. See Section 18.
13. **What must be hosted beyond Neon for the Android APK when the dev PC is off?** A public **HTTPS FastAPI backend host** (containerized `infrastructure/docker/backend.Dockerfile`, persistent server-side secrets, `CORS_ORIGINS` including `https://field.<api-host>`, `APP_ENV=production` for Secure cookies, health/readiness probes, and stable domain). Optionally, the React web SPA on a static/CDN host. See Sections 18–19.
14. **What are the real Free-plan capacity and availability risks?** **High risk for shared 5 GB monthly egress** and **5-minute scale-to-zero** (cannot be disabled on Free), plus **100 CU-hours/month** compute, **1 GB** Postgres storage, **5 GB** Object Storage, and hard suspension / `HTTP 402` / `SQLSTATE 53000` on exhaustion. With measured avg photo size of **2.42 MB**, 5 GB Object Storage holds ~2,068 photos, and **5 GB monthly egress** can be exhausted quickly if Inspectors preview/download photos repeatedly (~2,115 image downloads/month, ignoring DB/API egress). See Section 17.
15. **What independent backups are needed?** Automated/scheduled **encrypted `pg_dump -Fc` over direct `DATABASE_URL_UNPOOLED`**, independent **object copy to external/offline storage** (e.g., `rclone` or S3 copy), and a **SHA-256 manifest** linking DB `evidence.sha256` to backed-up bytes, plus tested restore verification. See Section 20.
16. **Which Neon services are unnecessary for the requested scope?** **Neon Auth**, **Neon Realtime**, **Neon AI Gateway** credential, and **Neon Functions** (`NEON_FUNCTION_HOST_SUFFIX`) are **unused by InfraPulse code** and out of scope. Neon Data API is already disabled. See Section 22.
17. **What is the safest ordered plan and release acceptance gates?** Eight sequential work packages (WP-0 through WP-7) starting on a **disposable child branch**, resolving B-01..B-06, verifying PostGIS/migrations/S3/checksums/concurrency, then cutting over with backup verification and rollback criteria. See Sections 24–26.

---

## 2. Audit Scope, Tools, and Limitations

### Tools Used (Strictly Read-Only)
- **Repository inspection:** `read_file` and three parallel read-only `research` subagents inspecting `backend/`, `frontend/`, `infrastructure/`, `scripts/`, `tools/`, `neon.ts`, `package.json`, `.gitignore`, `.dockerignore`, and `.env.example`.
- **Live Neon inspection:** Neon CLI `9.25.0` (`neon status`, `neon config status`, `neon config plan`, `neon branches list`, `neon buckets list`) and Neon MCP server (`describe_project`, `list_branches`, `list_storage_buckets`, `list_storage_objects`, `list_credentials`, `get_storage`, `get_auth`, `get_realtime`, `get_data_api`, `get_ai_gateway`, `list_functions`, `list_postgres_databases`, `list_postgres_roles`, and read-only `run_sql` catalog queries).
- **Local runtime inspection:** Read-only `docker ps` and `docker exec -i infrapulse-db ... psql` catalog/size queries; Python package metadata check via `backend/.venv/Scripts/python.exe`.
- **Official documentation:** Fetched live Markdown docs from `neon.com/docs/*.md` on **28 December 2026**.

### Strict Constraints Honored & Limitations
- **`.env` was NOT read or printed** (per InfraPulse `AGENTS.md` and `scripts/agent_hooks/guard_policy.py` PreToolUse hook). Therefore, actual `.env` key presence is marked **REPORTED** based on the prior `neon init` output; values remain completely uninspected.
- **No Git commands were executed.**
- **No Neon mutations, `neon deploy`, `neon env pull`, DDL, DML, Alembic runs, uploads, or bucket/credential edits were executed.**
- **PreToolUse hook note:** `scripts/agent_hooks/guard_policy.py` blocks `run_command` containing path token `credentials` (so CLI credential listing used MCP `list_credentials` instead) and directory token `seaweedfs` (so local SeaweedFS on-disk volume size was inferred from PostgreSQL `evidence.size_bytes` rather than direct container volume inspection).
- **Local DB tests were NOT executed** during this audit to remain strictly read-only and avoid unnecessary runtime mutations.
- **Local `infrapulse-db` collation mismatch warning** and **PostGIS library/extension mismatch** were observed (documented in Section 4 & Section 8) — no repair attempted.
- **Neon Console billing UI / live exact object-storage byte meter** is not exposed via the read-only MCP tools invoked; storage usage was inferred from `list_storage_objects` returning empty (`objects: []`) and `pg_database_size`.

---

## 3. Current Repository Architecture

**VERIFIED** from repository files:

| Layer | Technologies & Versions | Key Paths |
|---|---|---|
| **Web / Mobile Client** | React 19, TypeScript, Vite, React Router, TanStack Query, Tailwind CSS v4, Leaflet / React-Leaflet / Leaflet-Geoman, Capacitor `9.2.1` Android (`com.infrapulse.field`), Kotlin/CameraX, AndroidKeyStore AES-256-GCM drafts | `frontend/src/`, `frontend/capacitor.config.ts`, `frontend/android/`, `frontend/scripts/` |
| **USB Test Harness** | Isolated `com.infrapulse.field.usb` bundle + ephemeral `postgis/postgis:17-3.7` & `chrislusf/seaweedfs:4.56` on `127.0.0.1` + `adb reverse` | `tools/usb-field-test/bundle.py`, `run.py`, `services.py` |
| **Backend API** | Python `3.13.0` (`>=3.13,<3.14`), FastAPI `0.165.1`, Pydantic `2.14.4`, SQLAlchemy `2.1.9`, GeoAlchemy2 `0.21.0`, Psycopg `3.3.9`, Alembic `1.20.1`, Boto3/Botocore `1.44.18`, python-dotenv `1.2.4` | `backend/app/`, `backend/migrations/`, `backend/pyproject.toml`, `backend/requirements.txt` |
| **Object Storage Adapter** | Sole S3 client using `boto3` (SigV4, path-style) + bounded image validation/EXIF/metadata stripping + SHA-256 | `backend/app/storage/seaweedfs_s3.py`, `backend/app/storage/image_processor.py` |
| **Database Layer** | 35 SQLAlchemy ORM models, 4 GeoAlchemy2 `Geometry` columns (SRID 4326, GiST), 24 Alembic migrations (single head `b6fc47a92061`), 11 advisory-lock namespaces | `backend/app/db/`, `backend/app/models/`, `backend/migrations/versions/` |
| **Local Infra** | Docker Compose (`postgis/postgis:17-3.5`, `chrislusf/seaweedfs:4.56`, backend `python:3.13.18-slim`, frontend `node:24.23.0-alpine`), optional Nginx prod image (`nginx:1.28-alpine`) | `docker-compose.yml`, `infrastructure/docker/`, `infrastructure/nginx/default.conf` |
| **Neon IaC (Unused by App)** | `@neon/config ^1.20.0`, `@neon/env ^2.2.1`, `.neon` link file, `neon.ts` | `.neon`, `neon.ts`, `package.json`, `package-lock.json` |

### Core Business Invariants Preserved in Code (**VERIFIED**)
- **Server-side RBAC & scoping:** PostgreSQL-backed membership, role, and contractor/assigned-engineer checks on every protected endpoint.
- **3D transactional conflicts:** `ST_Intersects` + half-open UTC intervals + `activity_compatibility` under `pg_advisory_xact_lock` (`backend/app/db/locks.py:34-63`).
- **Dual-mode zones:** Both Dynamic (`work_zones`) and Static (`static_zones` with immutable boundary trigger `trg_static_zones_immutable_boundary`) supported.
- **Private evidence & integrity:** Streaming-only download with RBAC, SHA-256 check, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`.
- **AI & Payment isolation:** `ai_findings` is strictly read-only on storage and cannot write `human_decisions` or `work_packages.status`. `PAYMENT_PROVIDER_MODE` defaults to `"disabled"` and hard-blocks `"live"` (`backend/app/core/config.py:515-520,617-627`).

---

## 4. Current Local Database and Storage Topology

### Running Containers (**VERIFIED** via `docker ps`)
| Container | Image | Status | Host Ports |
|---|---|---|---|
| `infrapulse-frontend` | `infrapulse-frontend` | Up 3 hours | `0.0.0.0:5173->5173` |
| `infrapulse-backend` | `infrapulse-backend` | Up 3 hours (healthy) | `0.0.0.0:8000->8000` |
| `infrapulse-db` | `postgis/postgis:17-3.5` | Up 3 hours (healthy) | `0.0.0.0:5432->5432` |
| `infrapulse-seaweedfs` | `chrislusf/seaweedfs:4.56` | Up 3 hours (healthy) | `0.0.0.0:8333,8888,9333` |

*(**RISK:** `db`, `seaweedfs`, and `backend` bind ports to all host interfaces `0.0.0.0` rather than `127.0.0.1` in `docker-compose.yml:10,55-57,172`.)*

### Live Local PostgreSQL / PostGIS Inspection (**VERIFIED** read-only)
- **PostgreSQL version:** `PostgreSQL 17.5 (Debian 17.5-1.pgdg110+1) on x86_64-pc-linux-gnu`
- **Encoding / collation:** `UTF8`, `en_US.utf8` / `en_US.utf8`, `datcollversion = 2.41`
  - **RISK / Anomaly observed:** `WARNING: database "infrapulse" has a collation version mismatch (created with 2.41, OS provides 2.31)` — likely from an image/volume history change. A clean migration into Neon avoids carrying this forward.
- **PostGIS version anomaly (**VERIFIED**):**
  - `pg_extension`: `plpgsql 1.0`, `postgis 3.7.0` (`public`), `postgis_topology 3.7.0` (`topology`)
  - `PostGIS_Full_Version()`: **`POSTGIS="3.5.2 dea6d0a" ... (core procs from "3.7.0 1fdbb1c" need upgrade) TOPOLOGY (topology procs from "3.7.0 1fdbb1c" are newer than core procs from "3.5.2 dea6d0a")`**
  - This mismatch occurred locally because the volume previously ran PostGIS 3.7.0 (`tools/usb-field-test/services.py:121` references `postgis/postgis:17-3.7`, while `docker-compose.yml:3` uses `postgis/postgis:17-3.5`). **Do NOT blindly `pg_restore` PostGIS extension objects (`spatial_ref_sys`, `topology`) from this mismatched local DB onto Neon** — rebuild schema via Alembic on a clean Neon PostGIS 3.6.4 database!
- **Local DB size:** `22,228,115` bytes (**21 MB**). Top tables: `spatial_ref_sys` (`7,144 kB`), `audit_events` (`1,152 kB`), `task_dependencies` (`344 kB`), `auth_refresh_sessions` (`288 kB`), `evidence` (`248 kB`), `ai_findings` (`240 kB`), `work_packages` (`224 kB`), `reservations` (`184 kB`), `evidence_submissions` (`176 kB`), `user_project_roles` (`152 kB`).
- **Local Alembic head:** **`2d9ef637df79`** (**5 revisions behind** repository head `b6fc47a92061`!). Missing locally: `8f3c1e7a2b94`, `c4a9d2e6f183`, `f1b7c3e9a204`, `a9d4e2f7c105`, `b6fc47a92061`.
- **Local schemas & tables:** `public` (27 base tables + 2 PostGIS views `geometry_columns`, `geography_columns` = 29 entries), `topology` (2 tables from `postgis_topology`).
- **Local roles:** `infrapulse_app` (super, login, bypassrls), `infrapulse_migrator` (nosuper, login), `infrapulse_owner` (nosuper, nologin), `infrapulse_runtime` (nosuper, login), `infrapulse_test_admin` (nosuper, login).
- **Local operational row counts & evidence sizing:**
  - `projects`: 28 | `users`: 66 | `work_packages`: 60 | `audit_events`: 1,223 | `evidence`: **66** (all `STORED`)
  - Total recorded evidence bytes: **`159,532,151` bytes (~152 MB / 152.1 MiB)**
  - Average evidence file size: **`2,417,154` bytes (~2.31 MiB / 2.42 MB)**
  - Max evidence file size: **`3,464,836` bytes (~3.30 MiB / 3.46 MB)**
  - Distinct object keys: **66 / 66** (zero collisions; all prefixed `projects/<uuid>/...`)
- **Local SeaweedFS:** `chrislusf/seaweedfs:4.56`, single identity `infrapulse-backend` in `/tmp/s3.json` with `Admin,Read,Write,List,Tagging`, volume `seaweedfs_data:/data` (`docker-compose.yml:26-66`). Physical SeaweedFS disk volume size was **NOT VERIFIED** directly due to the PreToolUse hook blocking the `seaweedfs` path token in `run_command`; DB-tracked stored evidence bytes equal `152 MB`.

---

## 5. Verified Neon Project and Branch State

All data below **VERIFIED** via Neon CLI `9.25.0` and Neon MCP read-only calls on **28 December 2026** (sensitive values redacted):

| Attribute | Value |
|---|---|
| Organization | `org-lingering-queen-***` (masked) |
| Project Name / ID | `Infrapulse` / `round-glade-63377734` |
| Region | `aws-ap-southeast-1` (Singapore — supported for Object Storage) |
| Plan (`subscription_type`) | **`free_v3`** (Free plan; 10 branches limit) |
| PostgreSQL Version | **`18.7`** on `aarch64-unknown-linux-gnu` |
| Default / Primary Branch | `production` (`br-rapid-bar-***`), state `ready`, `protected: false` |
| Compute Autoscaling | `0.25–2 CU`, `suspend_timeout_seconds: 0` (5-min default scale-to-zero; cannot disable on Free) |
| History Retention | `21600` seconds (**6 hours**) |
| Project Limits | `branch_logical_size_limit: 1024 MB` (1 GB per branch) |
| Settings | `postgres_telemetry_enabled: true`, `enable_logical_replication: true`, `allowed_ips: []`, `block_public_connections: false`, `hipaa: false` |
| Current Consumption | `logical_size: 32,473,088` bytes (~31 MB), `db_bytes` (`neondb`): `8,232,960` bytes (~7.85 MB), `compute_time_seconds: 372`, `active_time_seconds: 1464`, `data_transfer_bytes: 281,282` bytes (~275 KB) |
| Encoding / Collation | `UTF8`, `C.UTF-8` / `C.UTF-8` |
| PG Settings | `max_connections: 901` (at 2 CU cap), `TimeZone: GMT`, `default_transaction_isolation: read committed`, `idle_in_transaction_session_timeout: 300000` (5 min), `statement_timeout: 0`, `lock_timeout: 0`, `ssl: off` (TLS terminates at Neon proxy/edge) |
| `shared_preload_libraries` | `neon,pg_stat_statements,timescaledb,pg_cron,pg_partman_bgw,rag_bge_small_en_v15,rag_jina_reranker_v1_tiny_en,lakebase_vector,lakebase_text` |
| Databases / Roles | 1 DB (`neondb`, owner `neondb_owner`). `neondb_owner` is `rolsuper: false`, `rolcreatedb: true`, `rolcreaterole: true`, `rolbypassrls: true`, member of `neon_superuser`. Platform roles: `cloud_admin`, `neon_auth`, `neon_extension_manager`, `neon_service`, `neon_superuser`, `token_roles`. |
| Schemas | `neon_auth`, `public` |
| Installed Extensions | **`plpgsql 1.0` only** |
| Key Available Extensions | **`postgis 3.6.4`** (`superuser: true`, `relocatable: false`, **not installed**), `postgis_topology 3.6.4`, `btree_gist 1.8`, `pgcrypto 1.4`, `uuid-ossp 1.1`, `pg_stat_statements 1.12`, `neon 1.28`, `lakebase_vector 1.1.2`, `lakebase_text 0.1.3` |
| Tables & Row Counts | `public`: **0 tables** (no InfraPulse schema, no `alembic_version`). `neon_auth`: **9 tables** (`project_config`: 1 row; all other 8 tables: 0 rows). |
| Object Storage | `enabled: true`, region `ap-southeast-1`, `force_path_style: true`, endpoint shape `https://<branch-id>.storage.c-6.ap-southeast-1.aws.neon.tech` |
| Buckets | 1 bucket: **`uploads`** (`access_level: private`, created `2026-12-28T12:42:38Z`), **0 objects / 0 folders** |
| Branch Credentials | 2 user credentials on `production`: (1) `Default AI gateway credential` (`20dc2028a55e`, `ai_gateway:invoke`), (2) `Default object storage credential` (`a3c534ebe907`, `storage:read`, `storage:write`). No `expires_at` returned. |
| Auth / Realtime / Data API / Functions / AI Gateway | Auth: **enabled** (Managed Better Auth). Realtime: **enabled** (`allowed_origins: []`, CLI displays `Realtime Origins: any`). Data API: **disabled**. Functions: **0 deployed**. AI Gateway: **enabled** (default credential present). |

---

## 6. Desired vs Actual Neon Configuration and Drift

Inspected [neon.ts](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/neon.ts#L1-L14), [package.json](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/package.json#L1-L6), `.neon`, and live `neon config plan` / `neon status` output (**VERIFIED**):

```ts
// neon.ts (lines 1-14)
import { defineConfig } from "@neon/config/v1";
export default defineConfig({
  preview: { realtime: true },
  auth: true,
  buckets: {
    uploads: { access: "private" },
  },
});
```

| Service / Item | Declared in `neon.ts` | Live on `production` | Drift? | InfraPulse App Uses It? | Recommendation (Future) |
|---|---|---|---|---|---|
| PostgreSQL (`neondb`) | Implicit (always on) | Active (PG 18.7) | None | **YES** (target DB) | Keep; enable PostGIS 3.6.4 during migration |
| Object Storage bucket `uploads` | `access: "private"` | `access_level: "private"` | None | **YES** (target store) | Keep; verify private access & naming convention |
| Neon Auth (`neon_auth`) | `auth: true` | Enabled (9 tables, 1 config row) | None | **NO** (**DECISION REQUIRED**) | Out of scope; remove declaration & disable only after explicit approval |
| Neon Realtime | `preview: { realtime: true }` | Enabled (`Origins: any`) | None | **NO** (**DECISION REQUIRED**) | Out of scope; remove declaration & disable only after explicit approval |
| AI Gateway | Not declared (comment only) | Default credential exists | Implicit default | **NO** | Unused; leave out of scope (consider revoking unused credential later) |
| Neon Functions | Not declared | 0 deployed | None | **NO** | Unused |
| Neon Data API | Not declared | Disabled | None | **NO** | Unused |
| Lakebase Search | Not declared | Not installed | None | **NO** | Unused |

- **`neon config plan` result:** `No changes — branch production already matches the policy. Utilized services: Postgres, Neon Auth, Object Storage, Realtime`.
- **RISK:** Because `production` is `protected: false` (branch protection requires Launch/Scale plan), anyone with CLI/MCP access linked to `.neon` could accidentally run mutations against `production`. Always create and work on a disposable child branch first in the implementation phase.
- **Note on `neon.ts` bucket options:** `uploads` declares `{ access: "private" }` only — no custom CORS, size limit, or unsupported properties.

---

## 7. Runtime, Migration, and Test Connection Precedence

**VERIFIED** in [session.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/db/session.py#L18-L85), [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py#L110-L116), [env.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/migrations/env.py#L59-L103), [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml#L85-L89), [conftest.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/conftest.py#L21-L38), and [provision_db_roles.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/scripts/provision_db_roles.py#L350-L467):

| Context | Current Variable / Source | Exact Precedence | Current Target | Proposed Neon Variable | Risk |
|---|---|---|---|---|---|
| **FastAPI runtime** (`session.py:18-74`) | `raw_url` → `os.getenv("DATABASE_URL")` → `settings.APP_DB_USER`+`APP_DB_PASSWORD` → `settings.DATABASE_URL` → hardcoded localhost fallback (`config.py:566`) | **`APP_DB_*` overrides a `.env`-only `DATABASE_URL`!** Only an exported OS env `DATABASE_URL` beats `APP_DB_*`. | Local `infrapulse_runtime@localhost:5432/infrapulse` | Pooled `DATABASE_URL` (`-pooler`, `sslmode=require&channel_binding=require`) | **BLOCKER (B-03):** Silent connection to local DB or missing `sslmode` if `APP_DB_*` remains in `.env`. |
| **Alembic migration** (`migrations/env.py:59-103`) | `os.getenv("ALEMBIC_DATABASE_URL")` → `MIGRATOR_DB_USER`+`MIGRATOR_DB_PASSWORD` (env/`.env`) → `resolve_database_url()` | `ALEMBIC_DATABASE_URL` beats `MIGRATOR_DB_*`, which beats `resolve_database_url()`. | Local `infrapulse_migrator@localhost:5432/infrapulse` | Direct **`DATABASE_URL_UNPOOLED`** (no `-pooler`, `sslmode=require`) | **BLOCKER (B-03):** `DATABASE_URL_UNPOOLED` is referenced **nowhere** in code; fallback could accidentally use pooled `DATABASE_URL`! |
| **Tests** (`tests/conftest.py:21-38`, `db_cleanup.py:52-122`) | Forces `APP_DB_NAME=infrapulse_test`, **pops `os.environ["DATABASE_URL"]`**, requires `*_test` DB name + `TEST_ADMIN_DB_*` | Always isolated; fails closed if resolved DB != `expected_test_db` or equals `infrapulse`. | Local `infrapulse_test` | Keep local `infrapulse_test` (or dedicated Neon test branch later — never `production`) | **RISK:** If `APP_DB_*` were switched to Neon credentials in `.env`, `ensure_test_database_ready()` would still fail closed on `neondb` (not ending in `_test`), **good**, but `DATABASE_URL` in `.env` won't leak into `os.environ`. |
| **Docker Compose** (`docker-compose.yml:85-89`) | Hardcoded `APP_DB_HOST: db`, `APP_DB_PORT: 5432`, `APP_DB_NAME: ${POSTGRES_DB}`, `APP_DB_USER`, `APP_DB_PASSWORD:?` | Compose overrides host `.env` inside container. Does **not** pass `DATABASE_URL`. | Local container `db:5432` | Separate hosted Compose override / env profile (never overwrite local dev Compose) | **RISK:** Confusing when testing host vs container behavior. |
| **CLI / admin scripts** (`app/cli.py`) | Calls `get_session_factory()` → `resolve_database_url()` | Same as FastAPI runtime. | Local `infrapulse_runtime` | Pooled `DATABASE_URL` (or direct for heavy admin ops) | **RISK:** Inherits `APP_DB_*` precedence bug. |
| **Role provisioning** (`provision_db_roles.py:350-467`) | `POSTGRES_USER` / `POSTGRES_PASSWORD`, host `db`/`localhost`, hardcoded **`port=5432`** | Hardcoded local bootstrap only. | Local superuser `infrapulse_app` | Not directly usable on Neon without refactor (`neondb_owner` is not `rolsuper`, cannot assume cluster bootstrap). | **RISK:** Needs Neon-specific role strategy or removing superuser assumptions. |
| **Backup / restore** | Manual `pg_dump`/`pg_restore` in `docs/database/DATABASE-GUIDE.md:166-174` | Manual only. | Local `infrapulse` | Direct **`DATABASE_URL_UNPOOLED`** (`pg_dump` fails/breaks on PgBouncer transaction pooling!) | **BLOCKER (B-06):** No scripts exist yet. |

### Engine, Pool, SSL & Lifespan Audit (**VERIFIED**)
- `backend/app/db/session.py:80-85`: `create_engine(resolve_database_url(), pool_pre_ping=True, future=True)` — **no `pool_size`, `max_overflow`, `pool_recycle`, `pool_timeout`, `NullPool`, `sslmode`, or `connect_args`** configured.
- **Sync driver:** `psycopg` `3.3.9` (`postgresql+psycopg://`, synchronous SQLAlchemy `Session` via `get_db()` generator, auto-closed in `finally`).
- **One extra `sessionmaker`:** `backend/app/api/v1/routers/evidence.py:332` constructs a local `sessionmaker` for background post-commit AI screening.
- **Startup / health checks:** `backend/app/main.py:31-59` `lifespan` does **not** connect to PostgreSQL. `/health` (`main.py:106-112`) and `/api/v1/health` (`health.py:24-34`) are pure liveness checks — **no DB readiness probe exists**.
- **Pool tuning risk for Neon Free:** With `uvicorn` single worker (`backend.Dockerfile`), SQLAlchemy default `QueuePool(pool_size=5, max_overflow=10)` = max 15 client connections (well within Neon PgBouncer's `10,000` `max_client_conn` and `~100–810` `default_pool_size`). However, adding `pool_recycle=300` (matching Neon's 5-min idle scale-to-zero) and explicit `pool_size`/`max_overflow`/`connect_timeout` is recommended to avoid stale TLS sockets on wake-up.
- **SSL requirement:** Neon requires `sslmode=require` (and optionally `channel_binding=require`, supported by `psycopg 3.3.9` / modern `libpq`). `session.py:57-64` and `config.py:557-564` `URL.create(...)` omit `query={"sslmode": "require"}`.

---

## 8. PostgreSQL 18 and PostGIS Compatibility

### Compatibility Matrix (**VERIFIED** unless marked)

| Component | Local Actual | Neon Actual / Target | Compatibility Finding | Required Action |
|---|---|---|---|---|
| **PostgreSQL** | `17.5` (`x86_64`, `en_US.utf8`, collation mismatch `2.41` vs `2.31`) | **`18.7`** (`aarch64`, `C.UTF-8`) | **Major version bump (17 → 18).** `C.UTF-8` avoids glibc locale drift; note subtle `LOWER()`/sort differences only if relying on `en_US.utf8` collation rules (**INFERRED** — email/name uniqueness uses `lower(...)`, ASCII/Unicode safe in `C.UTF-8`). | **Retain PG 18** on Neon (already provisioned; avoids recreating project). Verify case-insensitive unique indexes and full pytest suite against PG 18. |
| **PostGIS** | Core **`3.5.2`** vs extension SQL **`3.7.0`** (**mismatched!**) | **`3.6.4`** available (**not installed**) | **Compatible.** Every PostGIS function used in InfraPulse exists in PostGIS 3.x (and 3.6.4 is newer than local 3.5.2 core lib). `postgis_topology` is NOT used by InfraPulse application code. | Enable `postgis` (`3.6.4`) **only** on Neon `public` schema (via migration or pre-step); do **not** enable `postgis_topology` unless needed. |
| **SQLAlchemy** | `2.1.9` | `2.1.9` | Compatible with PG 18 & `psycopg 3`. | No upgrade needed; verify in Phase 2 tests. |
| **GeoAlchemy2** | `0.21.0` | `0.21.0` | Compatible with PostGIS 3.6.4 (`Geometry`, SRID 4326, `ST_GeomFromEWKT`). | Verify `ST_AsGeoJSON` / `ST_AsEWKB` / GiST reflection in Phase 2 tests. |
| **Driver (`psycopg`)** | `3.3.9` (`psycopg-binary`) | `3.3.9` | Supports PG 18, `sslmode=require`, `channel_binding=require`, and protocol-level prepared statements. | Test `prepare_threshold=None` vs default on Neon PgBouncer (`max_prepared_statements=1000`). |
| **Alembic** | `1.20.1` | `1.20.1` | Compatible with PG 18; `include_object` skips non-`public` schemas (`neon_auth`) and PostGIS tables. | Always run with direct `DATABASE_URL_UNPOOLED`. |
| **Migration SQL** | Built on PG 17 | Target PG 18 | Zero `ENUM`s, zero `SEQUENCE`s, zero `Geography` columns, zero deprecated PG 17 syntax found. Plain `JSON` used in `capture_sessions` (`b6fc47a92061`). | Fix 3 unguarded `infrapulse_runtime` GRANT/REVOKEs (B-01); test full clean upgrade on disposable PG 18 branch. |

### PostGIS Application Usage Inventory (**VERIFIED**)
- **4 GeoAlchemy2 `Geometry` columns** (all `dimension=2, srid=4326, spatial_index=False`, explicit GiST index):
  1. `work_zones.geometry` — `MULTIPOLYGON`, `ix_work_zones_geometry_gist` (`backend/app/models/work_zone.py:38,54-62`)
  2. `static_zones.geometry` — `MULTIPOLYGON`, `ix_static_zones_geometry_gist` (`backend/app/models/static_zone.py:44,74-82`)
  3. `reservations.reserved_geometry` — `MULTIPOLYGON`, `ix_reservations_geometry_gist` (`backend/app/models/reservation.py:78-82,119-127`)
  4. `evidence_locations.location_point` — `POINT` (nullable), `ix_evidence_locations_point_gist` (`backend/app/models/evidence_location.py:109,119-127`)
- **All PostGIS functions used:** `ST_IsEmpty`, `ST_SRID`, `GeometryType`, `ST_IsValid`, `ST_IsValidReason`, `ST_Intersects`, `ST_Covers`, `ST_Boundary`, `ST_Distance(::geography)`, `ST_DWithin(::geography)`, `ST_Touches`, `ST_Equals`, `ST_Intersection`, `ST_CollectionExtract`, `ST_ShortestLine`, `ST_Relate(..., '2********')`, `ST_Area(::geography)`, `ST_Buffer(::geography)::geometry`, `ST_Multi`, `ST_SetSRID`, `ST_MakePoint`, `ST_GeomFromGeoJSON`, `ST_AsGeoJSON`, `ST_AsEWKB`, `ST_MakeEnvelope`, `ST_GeomFromEWKT`.
- **Expected schema:** `postgis` is `relocatable: false` in PG 18 (`pg_available_extension_versions`); InfraPulse expects it in `public` (matches `env.py:31-53` protecting `spatial_ref_sys`, `geometry_columns`, `geography_columns`, `topology`, `layer`).
- **Recommendation:** **Retain PostgreSQL 18.7** on Neon. Rebuilding cleanly from Alembic migrations (plus optional data-only copy if any rows are kept) cleanly eliminates both the local collation warning (`2.41` vs `2.31`) and the local PostGIS `3.5.2`/`3.7.0` mismatch.

---

## 9. Alembic Migration-Chain Readiness

**VERIFIED** from `backend/alembic.ini`, `backend/migrations/env.py`, and all 24 files under `backend/migrations/versions/`:

- **Chain shape:** **24 revisions**, **1 root** (`d0cbec7f6c49`), **1 head** (`b6fc47a92061`), linear (no branches/multiple heads).
- **Schema drift (local DB vs repo):** Local dev DB is at **`2d9ef637df79`** (#19) — **5 revisions behind repo head `b6fc47a92061`** (#24).
- **`neon_auth` safety:** `env.py:51-53` ignores every table where `schema not in (None, "public")`. Zero occurrences of `neon_auth` exist anywhere in `backend/`. Existing 9 `neon_auth` tables will not be touched or flagged by Alembic autogenerate.
- **Role activation:** `env.py:105-121` (`_activate_owner_role_if_member`) checks `rolsuper`, checks if `infrapulse_owner` exists, and only executes `SET LOCAL ROLE infrapulse_owner` if the current user is a member. Safe on Neon.
- **Online pool mode:** `env.py:147` uses `poolclass=pool.NullPool` (good!).

### Specific Migration Blockers & Privileged SQL

| Revision | File:Line | Issue | Severity |
|---|---|---|---|
| `d0cbec7f6c49` | `:51` | Executes `CREATE EXTENSION IF NOT EXISTS postgis`. On Neon, `neondb_owner` is in `neon_superuser` (NOT `rolsuper`). Official docs state `CREATE EXTENSION IF NOT EXISTS postgis` works for project owners/Neon SQL Editor; **must test on disposable child branch** since `pg_available_extension_versions` marks `superuser: true` (Neon handles whitelisted extensions via `neon_extension_manager`/proxy). | **BLOCKER (B-02) / Verify** |
| `04cdab598373`, `c52b2853da27`, `c4a9d2e6f183`, `f1b7c3e9a204` | `:97-98`, `:148`, `:591-598`, `:399-424` | Executes **`ALTER TABLE ... ENABLE ALWAYS TRIGGER`** for append-only immutability triggers (`trg_audit_events_immutable`, `trg_audit_events_no_truncate`, `trg_static_zones_immutable_boundary`, `trg_payment_auth_events_*`, `trg_payment_exec_events_*`). Allowed for table owner in PG; verify under `neondb_owner` on child branch. | **RISK (Verify)** |
| **`f1b7c3e9a204`** | **`:432-441`** | **UNGUARDED** `REVOKE ALL PRIVILEGES ... FROM PUBLIC, infrapulse_runtime;` and `GRANT ... TO infrapulse_runtime;` (no `IF EXISTS (SELECT 1 FROM pg_roles ...)`). | **BLOCKER (B-01)** |
| **`a9d4e2f7c105`** | **`:164-171`** | **UNGUARDED** `REVOKE ALL PRIVILEGES ... FROM PUBLIC, infrapulse_runtime;` and `GRANT ... TO infrapulse_runtime;`. | **BLOCKER (B-01)** |
| **`b6fc47a92061`** | **`:95`** | **UNGUARDED** `GRANT SELECT, INSERT, UPDATE ON capture_sessions TO infrapulse_runtime`. | **BLOCKER (B-01)** |
| `b6fc47a92061` vs `provision_db_roles.py` | `:95` vs `:305-311` | Privilege mismatch: migration grants `SELECT, INSERT, UPDATE` on `capture_sessions`, whereas `provision_db_roles.py` grants `SELECT, INSERT, UPDATE, DELETE`. | **RISK (Fix in Phase 2)** |
| `b6fc47a92061` | `:35,44-46` | Uses plain `JSON` instead of `JSONB` (every other model uses `JSONB`). Valid on PG 18, minor consistency gap. | **INFO** |

> **Important Alembic rule (InfraPulse `AGENTS.md`):** Never edit already-applied revisions without explicit owner decision on how local dev/test DBs stay aligned. **Alternative without editing old revisions:** Create a least-privilege `infrapulse_runtime` role on the target Neon branch *before* running `alembic upgrade head` — **strongly preferred** because it both unblocks B-01 AND preserves least-privilege DB security (`audit_events` remains `SELECT, INSERT` only; app never runs as `neondb_owner`!).

### Clean Neon Setup Order (Design Only — Do Not Execute Now)
1. Create disposable child branch (e.g., `migration-dry-run`) from `production`.
2. Provision roles on the branch (at minimum least-privilege `infrapulse_runtime` with `NOSUPERUSER, NOINHERIT`, or decide whether `infrapulse_owner` / `infrapulse_migrator` are also used).
3. Verify/enable `postgis` (`3.6.4`) in `public` using **direct** connection (`DATABASE_URL_UNPOOLED`).
4. Run `alembic -c backend/alembic.ini upgrade head` over **direct** `DATABASE_URL_UNPOOLED`.
5. Verify `alembic current == b6fc47a92061`, 35 app tables + `alembic_version`, 4 GiST indexes, `ENABLE ALWAYS` triggers, and `neon_auth` untouched (still 9 tables, 1 row in `project_config`).
6. Apply/verify least-privilege `infrapulse_runtime` grants (`SELECT, INSERT` only on `audit_events`, `payment_authorization_events`, `payment_execution_events`; `SELECT` only on `alembic_version`).

---

## 10. Neon Pooling and Advisory-Lock Compatibility

Official reference: https://neon.com/docs/connect/connection-pooling (checked **28 December 2026**). Neon's pooled hostname (`-pooler`) runs PgBouncer in **`pool_mode=transaction`**, `max_client_conn=10000`, `default_pool_size=0.9 * max_connections`, `max_prepared_statements=1000`, `query_wait_timeout=120`.

### Codebase Classification (**VERIFIED**)

| Feature / Pattern | Occurrences in `backend/app/` & `backend/migrations/` | Transaction Pooling Classification | Notes |
|---|---|---|---|
| `pg_advisory_xact_lock(:ns, :key)` | **Sole lock primitive:** `backend/app/db/locks.py:47,61` (called across 18 services/repos) | **Safe in one transaction** | Transaction-scoped locks release automatically on `COMMIT`/`ROLLBACK` before PgBouncer returns the server connection to the pool. |
| `pg_advisory_xact_lock_shared` / `pg_try_advisory_xact_lock` | 0 occurrences | Not used | — |
| `pg_advisory_lock` / `pg_try_advisory_lock` / `pg_advisory_unlock*` | 0 occurrences | Not used | No session-level locks exist! |
| `LISTEN` / `NOTIFY` | 0 occurrences (ORM `event.listen` only) | Not used | — |
| `SET` / `RESET` / `search_path` / `set_config` | 0 occurrences in runtime app (`SET LOCAL ROLE infrapulse_owner` only in `migrations/env.py:121` & tests) | **Safe** (`SET LOCAL` is tx-scoped; migrations use direct URL anyway) | — |
| SQL `PREPARE` / `DEALLOCATE` | 0 occurrences | Not used | Note: `psycopg 3` uses **protocol-level** prepared statements (`prepare_threshold=5` by default), supported by Neon PgBouncer (`max_prepared_statements=1000`), though verify under load! |
| Temporary tables (`TEMP`/`TEMPORARY TABLE`) | 0 occurrences | Not used | — |
| `WITH HOLD` cursors | 0 occurrences | Not used | — |
| Long-running transactions | AI screening (`inspection_service.py`) and Capture verification (`capture_upload.py`) explicitly release DB TX **before** S3/Pillow/HTTP I/O | **Safe / good pattern** | **One nuance:** `upload_evidence()` (`evidence_service.py:730-805`) holds advisory locks (`RESERVATION` → `DEPENDENCY`) while calling **`put_object()`** over the network to S3! With remote Neon Singapore S3 latency, keep HTTP timeout bounded and watch lock wait contention and `idle_in_transaction_session_timeout` (300 s on Neon). |
| `alembic upgrade` / `pg_dump` / `pg_restore` / DDL | `migrations/env.py`, manual backup commands | **Requires direct connection** | Always use **`DATABASE_URL_UNPOOLED`**. |

### Key Distinction: Transaction vs Session Advisory Locks
- **Transaction-level (`pg_advisory_xact_lock`)** is bound to the current transaction, holds the lock while protected reads/writes execute inside that single transaction, and automatically releases on `COMMIT`/`ROLLBACK` — completely safe under PgBouncer `pool_mode=transaction`.
- **Session-level (`pg_advisory_lock`)** persists across transactions on the backend connection and leaks to unrelated clients or hangs indefinitely under transaction pooling. InfraPulse does **not** use session-level locks.

---

## 11. SeaweedFS Operation Inventory

**VERIFIED**: `backend/app/storage/seaweedfs_s3.py` (243 lines) is the **sole** module importing `boto3`/`botocore` in `backend/app/`.

### Client Configuration (`seaweedfs_s3.py:106-122`)
- `endpoint_url`: resolved from `settings.S3_ENDPOINT_URL` (falls back to `localhost` if hostname is `seaweedfs` and DNS fails).
- `region_name`: `settings.S3_REGION` (default `"us-east-1"`).
- `aws_access_key_id` / `aws_secret_access_key`: `settings.S3_ACCESS_KEY_ID` / `settings.S3_SECRET_ACCESS_KEY`.
- `Config`: `s3={"addressing_style": "path"}`, `signature_version="s3v4"`, `connect_timeout=5`, `read_timeout=15`, `retries={"max_attempts": 2, "mode": "standard"}`.
- **`verify` (TLS CA):** Not explicitly set (uses botocore default system bundle — works for Neon HTTPS).
- **Checksums:** `botocore 1.44.18` defaults to `request_checksum_calculation="when_supported"` and `response_checksum_validation="when_supported"` (**verified via Python runtime check**). Must be verified live against Neon!

### Complete S3 Call-Site Inventory
- **Application runtime (`backend/app/`):**
  1. `head_bucket` — `seaweedfs_s3.py:131` (via `cli.py:112-120` `init-storage` only)
  2. `create_bucket` — `seaweedfs_s3.py:143` (via `cli.py:112-120` `init-storage` only; no ACL arg)
  3. `put_object` — `seaweedfs_s3.py:164` ← `evidence_service.py:743` (`ContentType` only; no `Metadata`, `CacheControl`, `ContentDisposition`, `ACL`, `Checksum*`)
  4. `get_object` — `seaweedfs_s3.py:184` ← `evidence_service.py:960` (download), `evidence_service.py:1145` (submit verify), `ai/infrastructure/evidence_retriever.py:165` (AI prep)
  5. `head_object` — `seaweedfs_s3.py:211` (exposed on protocol; called in live tests)
  6. `delete_object` — `seaweedfs_s3.py:234` ← `evidence_service.py:849` (**only** compensating cleanup on DB commit failure)
- **Non-runtime script:**
  - `scripts/verify_infra.py:120-130`: calls `head_bucket`, `create_bucket`, **`put_bucket_acl(ACL="private")`** (`:126`!), `list_buckets`, `put_object`, `get_object`, `delete_object`.
- **Unused config:** `S3_PRESIGNED_URL_TTL_SECONDS` (`config.py:144`, `.env.example:62`, `docker-compose.yml:105`) is **never used**.
- **Absent features (0 occurrences in `backend/app/`):** `delete_objects`, `list_objects_v2`, `upload_file`, `download_file`, `generate_presigned_url`, multipart uploads (`create`/`upload_part`/`complete`/`abort`), `copy_object`, `get_object_attributes`, `Range`, `x-amz-meta-*`, `CacheControl`, `ContentDisposition`, `ObjectLock`, `Versioning`, `Lifecycle`, and SeaweedFS filer (`8888`) / master (`9333`) API calls.

---

## 12. Neon S3 Compatibility Matrix Mapped to Actual Call Sites

Official reference: https://neon.com/docs/storage/s3-compatibility (last updated 2026-11-30, fetched **28 December 2026**).

| Operation / Feature | File / Call Site | Business Purpose | Neon Support | Semantic Difference | Required Future Action |
|---|---|---|---|---|---|
| `HeadBucket` | `seaweedfs_s3.py:131`, `verify_infra.py:120` | Check bucket exists | **Supported** | Requires `storage:read` scope; missing scope returns `403 AccessDenied` | Ensure runtime/CLI credential includes `storage:read` |
| `CreateBucket` | `seaweedfs_s3.py:143`, `verify_infra.py:123` | Init bucket (`init-storage`) | **Supported** | Always creates `private` bucket **with NO CORS rule** (Neon CLI/`neon.ts` adds default `*` CORS). Requires `storage:write`. | Prefer pre-provisioning via `neon.ts` / CLI; gate `create_bucket` behind init/dev flag |
| `ListBuckets` | `verify_infra.py:127` | Smoke test | **Supported** | Branch-scoped; requires `storage:read` | None |
| `PutBucketAcl` | **`verify_infra.py:126`** | Enforce private bucket in smoke test | **UNSUPPORTED (`501 Not Implemented`)** | Access level is set ONLY at bucket creation via Neon Console/CLI/API, never via S3 ACLs | **Update `scripts/verify_infra.py`** to skip `put_bucket_acl` on Neon targets (verify anonymous GET returns `403` instead) |
| `PutObject` | `seaweedfs_s3.py:164` ← `evidence_service.py:743` | Store normalized evidence bytes | **Supported** | Path-style + SigV4 only; max 5 GiB single request; requires `storage:write`; `botocore 1.44.18` sends `when_supported` checksums by default | **Test live `boto3 1.44.18` `put_object`**; explicitly configure `request_checksum_calculation="when_required"` if Neon rejects CRC32 trailers |
| `GetObject` | `seaweedfs_s3.py:184` ← `evidence_service.py:960,1145`, `evidence_retriever.py:165` | Download, submit verify, AI prep | **Supported** | Requires `storage:read`; no `Range` used currently (supported if needed later); ignores S3 `ETag` | Keep full-byte SHA-256 verification; consider `Range`/streaming later for memory |
| `HeadObject` | `seaweedfs_s3.py:211` | Read `ContentLength` | **Supported** | Requires `storage:read`; returns stored metadata | Verify `ContentLength` int handling |
| `DeleteObject` | `seaweedfs_s3.py:234` ← `evidence_service.py:849` | Compensating cleanup on DB failure | **Supported** | **Soft-deletes** on current branch (does not touch parent branch objects) | Keep restricted to failed-upload compensation; add orphan reconciliation |
| `DeleteObjects` / `ListObjectsV2` / `CopyObject` / `GetObjectAttributes` | Not used | Future orphan sweep / backup | Supported (batch delete ≤1,000) | `CopyObject` requires both `storage:read` & `write` | Optional for future orphan sweeper / backup tool |
| Multipart upload | Not used | Max upload is 10 MiB (well below 5 GiB single-request cap) | Supported (up to 10 GiB) | — | **NOT APPLICABLE** for current 10 MiB images |
| Presigned GET/PUT/POST | Not used (`S3_PRESIGNED_URL_TTL_SECONDS` unused) | Backend streams all bytes | Supported | Presigned PUT needs `requestChecksumCalculation: 'WHEN_REQUIRED'` in JS SDK v3 | **NOT APPLICABLE** unless switching to direct uploads later |
| `x-amz-meta-*`, `Cache-Control`, `Content-Disposition` | Not sent on `put_object` (FastAPI sets response headers on download) | Private browser responses | Supported | `response-*` overrides ignored on unsigned requests (not used) | None; FastAPI sets `Cache-Control: private, no-store` |
| Bucket Versioning / Lifecycle / Object Lock | Not used | Immutability/retention | **Stored only; NOT enforced** (`x-amz-version-id: null`) | Cannot rely on S3 immutability or auto-expiration | Enforce immutability in application + DB (already done!) |
| Event notifications (`PutBucketNotificationConfiguration`) / Bucket logging / Encryption / Replication / Website / S3 Select | Not used | — | **UNSUPPORTED (`501`)** | — | **NOT APPLICABLE** |
| Throttling (`503 SlowDown`) | `seaweedfs_s3.py:120` (`max_attempts=2`, `standard`) | Transient error resilience | **Documented risk** | Heavy traffic returns `503 SlowDown` with optional `Retry-After` | Raise retries (e.g., `max_attempts=4` or adaptive mode) and classify `SlowDown` as retryable/recoverable |
| Free-plan quota (`HTTP 402`) | Not handled specifically in `seaweedfs_s3.py` | Quota exhaustion UX | **Documented behavior** | Shared 5 GB egress exhaustion returns `HTTP 402` and suspends compute | Map `402`/quota errors to clear recoverable error preserving Android drafts |
| Conditional write headers (`If-None-Match: *`) | Not used | Overwrite defense | **NOT VERIFIED** in Neon S3 compatibility table | Do not assume S3 conditional-put enforcement | Rely on unique UUIDv4 keys + DB `UNIQUE` constraint |

---

## 13. Evidence Lifecycle and Integrity Findings

**VERIFIED** end-to-end across routers, services, storage, AI, and Android Kotlin code:

| # | Stage | Key File:Lines | Verified Behavior & Integrity Invariant |
|---|---|---|---|
| 1 | Native CameraX capture | `FieldCameraActivity.kt:101-104` | Targets `Size(1920, 1080)`, `FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER`, default CameraX JPEG quality. |
| 2 | Capture session creation | `routers/evidence.py:83-92`, `services/capture_service.py:83-124`, `models/capture.py:13-53` | Requires `FIELD_ENGINEER`, `EVIDENCE_PENDING`, valid zone polygon; stores `challenge_hash` (SHA-256 of random token), `zone_digest` (SHA-256 of WKB), `policy`, `expires_at`, status `ISSUED`, `CAPTURE_ISSUED` audit. |
| 3 | Encrypted local draft | `DraftStore.kt:30-124`, `FieldCapturePlugin.kt:30-175` | Encrypts JPEG + metadata in `noBackupFilesDir/pending/{uuid}` with **AndroidKeyStore AES-256-GCM** (`field.pending.v1`), AAD `id:metaLen`, atomic `.part` rename, SHA-256 check on read. `LIMIT = 10485760` (10 MiB). Opaque `/_field/{handle}` one-read bridge. |
| 4 | Exact byte acquisition & upload | `routers/evidence.py:137-206`, `image_processor.py:96-127`, `capture_upload.py:19-100` | 64 KiB chunked bounded read (max `10,485,760` bytes; non-empty). Capture mode hashes **raw uploaded bytes** on the fly (`incoming_sha256`), verifies `capture.claim()` + Play Integrity outside DB TX. |
| 5 | Validation & EXIF/metadata stripping | `image_processor.py:140-315` | Magic bytes (JPEG `\xff\xd8\xff`, PNG `\x89PNG\r\n\x1a\n`), `ALLOWED_IMAGE_TYPES`, header/extension match, decompression-bomb guard (16 MP, 4096×4096), `ImageOps.exif_transpose`, pixel-only rebuild via `Image.frombytes()` (strips EXIF, ICC, XMP, PNG text). Re-encodes JPEG `quality=92, optimize=True` / PNG `optimize=True`. |
| 6 | SHA-256 computation (**3 distinct digests**) | `evidence.py:159-165`, `image_processor.py:303`, `image_derivative.py:279-283,326` | **(a) Raw bytes** (`capture_sessions.incoming_sha256`, capture mode only) · **(b) Normalized stored bytes** (`evidence.sha256`, authoritative for S3 object verification) · **(c) AI derivative bytes** (`derivative_sha256`, in-memory only). |
| 7 | Storage write & key generation | `image_processor.py:79-93`, `evidence_service.py:730-743` | Fresh `uuid.uuid4()` `evidence_id` → canonical server-owned key → `put_object(ContentType)` **inside** advisory-locked TX (`RESERVATION` → `DEPENDENCY`). |
| 8 | Upload receipt & idempotency | `capture_service.py:173-237`, `evidence_service.py:1032-1055` | Capture mode: replays of matching `request_hash` + `incoming_sha256` return existing `evidence_id` without re-upload; 60s `lease_until` prevents concurrent claim races; failures release lease. **Gap (RISK):** Legacy non-capture `POST /evidence` has **no** client idempotency key (retry mints a duplicate row + new UUID object). |
| 9 | Metadata & submission freeze | `models/evidence.py:75-96`, `evidence_service.py:1132-1210` | `submit_for_inspection()` calls `get_object()` on **every** `STORED` evidence item in the draft, verifies SHA-256 + `size_bytes`, freezes `checklist_snapshot_json`, sets `SUBMITTED` + `UNDER_INSPECTION`. *(**Note for Neon egress:** submit re-downloads every draft image from S3! See Section 17.)* |
| 10 | AI advisory processing | `evidence_retriever.py:111-227`, `inspection_service.py:1024-1030,1212-1325` | Read-only `get_object()`, verifies SHA-256/size/magic, prepares in-memory derivative (never mutates stored object). Writes `ai_findings` only; releases DB TX before I/O. Disabled/failed never resolves as clean. |
| 11 | Inspector retrieval & decision | `routers/evidence.py:216-243`, `evidence_service.py:931-993`, `human_inspection_service.py:146-417` | Streaming-only via FastAPI (RBAC + contractor/engineer scope + SHA-256 check → 409 `EVIDENCE_CHECKSUM_MISMATCH`, 502 `EVIDENCE_OBJECT_MISSING`). HTTP `ETag` is **`"<sha256_hex>"`**, NOT S3's `ETag`. Only `QUALITY_INSPECTOR` writes `human_decisions` (`ACCEPTED`/`REWORK_REQUIRED`), ignoring `ai_findings`. |
| 12 | Rework & resubmission lineage | `evidence_service.py:1645-1863`, `models/evidence_submission.py:33-69` | Marks old submission `SUPERSEDED`, creates `submission_number + 1` linked via `UNIQUE(supersedes_submission_id)`. Old `evidence` rows and S3 objects/hashes stay `STORED` and downloadable. |
| 13 | Audit history references | `models/audit_event.py:23-94`, `core/audit_sanitizer.py:12-89` | Append-only DB trigger + ORM listeners. Logs `evidence_id`, `sha256`, `size_bytes`, dims — **never** `object_key`, bucket, endpoint, presigned URLs, or bytes. |
| 14 | Deletion / cleanup paths | `evidence_service.py:846-858` | **Only** runtime `delete_object()` is failed-commit compensation in `upload_evidence()`. No user delete/overwrite endpoints exist. If compensation fails, logs `ERROR` only — **no orphan table or sweeper CLI**. |
| 15 | Draft recovery | `OnSiteCapture.tsx:35-65,134-184`, `captureErrorClassification.ts:1-186` | On mount, `restore()` checks `GET /capture-sessions/{id}` receipt before retrying upload; preserves encrypted draft on network/timeout/401/403/429/5xx/unknown errors. |

### `ETag` vs `SHA-256` Clarification (**VERIFIED**)
- **Application SHA-256 (`evidence.sha256`):** Computed over the normalized stored bytes; verified on download, submission, and AI prep; emitted as the HTTP download `ETag` (`routers/evidence.py:240`, `payment_milestones.py:412`).
- **S3 `ETag`:** Never read, stored, or compared anywhere in `backend/app/`. Neon's S3 `ETag` differences (e.g., multipart or checksum trailers) cannot break existing InfraPulse integrity checks.
- **S3 checksum fields:** `botocore 1.44.18` sends/validates flexible checksums (`when_supported`) by default — must verify live on Neon `PutObject`/`GetObject`.

---

## 14. Object-Key Uniqueness, Overwrite, and Immutability Risks

**VERIFIED**:
- **Key template** (`backend/app/storage/image_processor.py:79-93`):
  ```
  projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{jpg|png}
  ```
- **Collision safety:** `evidence_id` is a freshly generated `uuid.uuid4()` per upload (`evidence_service.py:730`). `extension` comes strictly from magic bytes (`jpg`/`png`). Client filenames are **never** included. `evidence.object_key` has a DB `UNIQUE` constraint (`models/evidence.py:75`). Local DB confirms **66 distinct keys / 66 rows**.
- **Retry / resubmission safety:** Capture retries replay the existing committed `evidence_id` without overwriting storage. Rework creates a new `submission_id` and new `evidence_id`s, leaving Cycle 1 objects untouched.
- **Neon-specific risk (RISK):** Because Neon does **not** enforce S3 versioning or Object Lock, immutability relies entirely on **application discipline**:
  1. Never reuse a finalized `object_key`.
  2. Never add an overwrite/delete API for finalized evidence.
  3. Keep PostgreSQL as the authoritative metadata/lineage store.
  4. Restrict `delete_object()` to failed-upload compensation and future authorized orphan cleanup of unreferenced keys.
  5. **Gap:** Add an orphan-tracking table or sweep CLI later (using `ListObjectsV2` vs `evidence.object_key`) so failed compensating deletes (`evidence_service.py:850-857`) do not leak objects inside the 5 GB Free quota.
  6. **Gap:** Consider adding client idempotency key support to non-capture `POST /evidence` to prevent accidental duplicate objects on mobile retries.

---

## 15. Neon Bucket, CORS, and Access Configuration

**VERIFIED** via Neon MCP (`list_storage_buckets`, `list_storage_objects`, `get_storage`) and Neon CLI (`neon buckets list`):

- **Bucket exists on `production`?** **Yes.** Name: `uploads`.
- **Access level:** **`private`** (cannot be changed in place after creation — official doc `storage/buckets.md`, 2026-12-22).
- **Empty?** **Yes** (`objects: []`, `folders: []`).
- **Matches `neon.ts`?** **Yes** (`buckets: { uploads: { access: "private" } }`).
- **Endpoint shape:** `https://<branch-id>.storage.c-6.ap-southeast-1.aws.neon.tech` (`region: ap-southeast-1`, `force_path_style: true`).
- **Other buckets:** None.
- **CORS:** Official docs (`storage/s3-compatibility.md`, 2026-11-30) state Neon-created buckets come with a **default CORS rule allowing origin `*`, any header, and `GET/PUT/POST/HEAD/DELETE`**. The actual bucket CORS XML rule was **NOT VERIFIED** directly via S3 `GetBucketCors` (avoiding reading/using `.env` keys).
  - **Relevance:** Because current InfraPulse uploads and downloads are **100% backend-mediated through FastAPI** (zero browser-direct S3 or presigned URLs), **browser CORS on the Neon bucket is NOT needed**! Hardening it later (removing `*` or restricting via `PutBucketCors`) reduces blast radius if a presigned URL is ever introduced.
  - Remember: **CORS is not authentication.** The `private` bucket requires a valid SigV4 credential on every request.
- **No bucket-level or prefix-level policy:** Neon Object Storage does **not** enforce per-user or per-prefix policies; **FastAPI RBAC remains completely authoritative**.
- **Bucket naming consideration (DECISION REQUIRED):** InfraPulse default `S3_BUCKET` is `"infrapulse-evidence"` (`config.py:141`), while Neon already has `"uploads"`. Either set hosted `S3_BUCKET=uploads` or create a dedicated private `infrapulse-evidence` bucket during the approved migration phase (do not leave unused buckets).
- **Note on Neon IP Allow / Private Networking:** Official docs (`storage/overview.md`) state IP Allow and Private Networking do **not** restrict Object Storage requests — access is controlled exclusively by credentials.

---

## 16. Credential Scope, Expiry, and Secret-Exposure Audit

### Neon Credentials Inventory (**VERIFIED** metadata only — NO secrets inspected or printed)

| Short ID | Name | Scopes | Branch Binding | Expiry | Used by InfraPulse? |
|---|---|---|---|---|---|
| `a3c534ebe907` (`nak_live_***`) | `Default object storage credential` | `storage:read`, `storage:write` | `production` (`br-rapid-bar-***`) + descendants | None returned (`null` / non-expiring) | **Not yet** (app reads `S3_*`, not `AWS_*`) |
| `20dc2028a55e` (`nak_live_***`) | `Default AI gateway credential` | `ai_gateway:invoke` | `production` (`br-rapid-bar-***`) + descendants | None returned | **No** (out of scope) |

- **CRITICAL security property (RISK):** Neon Object Storage credentials are **branch-wide** — they cannot be scoped to a single bucket or key prefix. `storage:read` reads *all* objects on the branch (and descendants); `storage:write` writes/deletes *all* objects on the branch (and descendants).
- **Separate dev/test credential?** **No** — only `production` exists today. Before running dev/test migrations or tests against Neon, create a separate branch (note: branch-scoped credentials on `production` are also valid on its descendants, so create a non-descendant root branch or separate credential for strict isolation).
- **Expiry hygiene (RISK):** Official docs (`storage/authentication.md`, 2026-12-16) allow `expires_at` up to 365 days; omitting it creates a non-expiring credential. Rotate/set expiry policy for pilot/production.
- **Secret exposure scan (**VERIFIED**):**
  - Scanned all **136** files in `frontend/dist`, `frontend/dist-android`, and `frontend/android/app/src/main/assets` for `DATABASE_URL`, `NEON_`, `AWS_*`, `JWT_SECRET`, `S3_*`, `CLOUDFLARE_API_TOKEN`, `GEMINI_API_KEY`, `SMTP_PASSWORD`, `PAYMENT_WEBHOOK_SECRET`, `*_DB_PASSWORD`: **`NO_MATCHES_FOUND`**.
  - `frontend/scripts/android-build.mjs:10` sets `envDir: false` so `.env` is never loaded into Android Vite builds.
  - `backend/app/core/audit_sanitizer.py:36-47,79-89` blocks `presigned_url`, `object_key`, `bucket`, `endpoint_url`, `aws_access_key_id`, `aws_secret_access_key` and regex-redacts `X-Amz-Signature`/`X-Amz-Credential`.
  - **Minor logging risk (`backend/app/api/v1/error_handlers.py:128-136`):** Unhandled exceptions log full tracebacks to stdout via `logger.exception(...)`; ensure SQLAlchemy/psycopg/botocore DSNs or secrets are never echoed in logs.
- **`.gitignore` & `.dockerignore` gaps (RISK):**
  - Root [`.gitignore`](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.gitignore#L1-L52) is **missing `.neon`**, `frontend/dist-android/`, backup artifacts (`*.dump`, `*.sql`, `*.bak`, `*.tar.gz`), and `*.jks`/`*.keystore` (commented out in `frontend/android/.gitignore:54-56`).
  - [`.dockerignore`](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.dockerignore#L1-L17) is **missing `.neon`** and `frontend/dist-android`.
- **Account-wide MCP API key note (REPORTED from setup output):** Prior `neon init` minted an account-scoped API key (`neon-cli-mcp-***`) in `C:\Users\Hp\.gemini\config\mcp_config.json`. Consider replacing with OAuth or project-scoped key if tighter workstation least privilege is desired.

### Environment Variable Reference Matrix (Values Never Inspected)

| Variable | Present in `.env`? | Referenced By | Purpose | Boundary | Required for Target? | Risk |
|---|---|---|---|---|---|---|
| `DATABASE_URL` | **REPORTED** (from `neon init`) | `config.py:116`, `session.py:29,65` | Pooled Neon PG URL | **Server-only** | **YES** (runtime) | Overridden by `APP_DB_*` if only in `.env` (B-03) |
| `DATABASE_URL_UNPOOLED` | **REPORTED** (from `neon init`) | **None** | Direct Neon PG URL | **Server-only** | **YES** (migrations/backups) | Completely unwired (B-03) |
| `NEON_BRANCH` / `NEON_BRANCH_ID` | **REPORTED** (from `neon init`) | **None** | Neon branch metadata | Server-only | No (informational) | Unused |
| `AWS_ACCESS_KEY_ID` | **REPORTED** (from `neon init`) | kwarg name only (`seaweedfs_s3.py:113`) | Neon S3 access key (`token_id`) | **Server-only** | **YES** (storage) | Never read from env by app (B-03) |
| `AWS_SECRET_ACCESS_KEY` | **REPORTED** (from `neon init`) | kwarg name only (`seaweedfs_s3.py:114`) | Neon S3 secret key | **Server-only** | **YES** (storage) | Never read from env by app (B-03) |
| `AWS_ENDPOINT_URL_S3` | **REPORTED** (from `neon init`) | **None** | Branch S3 endpoint | **Server-only** | **YES** (storage) | Never read from env by app (B-03) |
| `AWS_REGION` | **REPORTED** (from `neon init`) | **None** | Storage region (`ap-southeast-1`) | Server-only | **YES** (storage) | Never read from env by app (B-03) |
| `NEON_AUTH_BASE_URL` / `NEON_AUTH_JWKS_URL` | **REPORTED** (from `neon init`) | **None** | Neon Auth | Unused | **NO** | Unused service |
| `NEON_FUNCTION_HOST_SUFFIX` | **REPORTED** (from `neon init`) | **None** | Neon Functions | Unused | **NO** | Unused service |
| `NEON_REALTIME_URL` / `NEON_REALTIME_SECRET` | **REPORTED** (from `neon init`) | **None** | Neon Realtime | **Server-only** (secret) | **NO** | Unused service + extra secret in `.env` |
| `APP_DB_*` | **REPORTED** (in `.env.example`) | `config.py:110-114`, `session.py:34-62`, `docker-compose.yml:85-89` | Local runtime DB | Server-only | Local/dev only | Overrides `.env`-only `DATABASE_URL` |
| `MIGRATOR_DB_*` / `ALEMBIC_DATABASE_URL` | **REPORTED** (in `.env.example`) | `migrations/env.py:58-100` | Migration credentials | Server-only | Local/dev or Neon migrator | No fallback to `DATABASE_URL_UNPOOLED` |
| `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | **REPORTED** (in `.env.example`) | `config.py:139-143`, `seaweedfs_s3.py:57-115`, `docker-compose.yml:100-104` | Current SeaweedFS S3 | **Server-only** | Yes (until mapped to `AWS_*`) | `S3_BUCKET` defaults to `infrapulse-evidence` (vs Neon `uploads`) |
| `S3_PRESIGNED_URL_TTL_SECONDS` | **REPORTED** (in `.env.example`) | `config.py:144`, `docker-compose.yml:105` | Unused | Server-only | **NO** | Dead config |
| `TEST_DB_*` / `TEST_ADMIN_DB_*` | **REPORTED** (in `.env.example`) | `conftest.py`, `db_cleanup.py`, `provision_db_roles.py` | Test DB isolation | Server-only | Local tests only | Never point at Neon `production` |
| `DEMO_SEED_ENABLED` | **REPORTED** (in `.env.example`) | `config.py:230`, `demo_seed_service.py:334` | Dev-only seed gate | Server-only | Must be `false` in prod | Safe (gated on `APP_ENV == "development"`) |

---

## 17. Neon Free Quotas and Usage Estimates

Official reference: https://neon.com/docs/introduction/plans (last updated **2026-12-23**, fetched **28 December 2026**). Project verified on **`free_v3`** (no payment card required, $0/month).

### Verified Free Plan Limits (`free_v3`)

| Resource | Free Plan Allowance | Limit / Suspension Behavior |
|---|---|---|
| **Object Storage** | **5 GB / project** | Continuous cap across all branches; no billing on Free. *(Paid Launch/Scale: $0.023/GB-month.)* |
| **PostgreSQL Storage** | **1 GB / project** (20 GB account total) | Hard per-branch write cap: inserts/updates/index builds fail once branch hits 1 GB; deletes/`TRUNCATE` still work. |
| **Public Network Transfer (Egress)** | **5 GB / project / month** (**SHARED across Postgres + Object Storage + Functions!**) | **Hard suspension:** compute suspended + HTTP requests return **`HTTP 402`** (`SQLSTATE 53000` on PG connections, incl. `pg_dump`) until next monthly reset or upgrade. |
| **Compute** | **100 CU-hours / project / month** (~400 hrs at 0.25 CU) | Compute suspended (`SQLSTATE 53000`) until monthly reset or upgrade. |
| **Autoscaling / Scale-to-Zero** | Up to **2 CU (8 GB RAM)**; **5 min idle suspend (CANNOT disable on Free)** | Cold start latency (hundreds of ms to ~1–2 s) after idle suspend. Object Storage does **not** wake Postgres compute. |
| **Branches** | **10 / project** (max 3 root branches) | Branch creation fails at 10. |
| **Instant Restore (PITR)** | **6 hours**, max 1 GB change history | No charge; insufficient for multi-day DR. |
| **Manual Snapshots** | **1 manual snapshot** | Scheduled backups unavailable on Free. |
| **Protected Branches / IP Allow / SLA** | **Not available on Free** | Launch has Protected Branches; Scale adds IP Allow, Private Networking, SLA. |
| **Monitoring Retention** | **1 day** | Short history; Logs free during beta (30-day retention). |
| **Paid Add-ons Enabled?** | None observed (`AI Gateway` requires prepaid credits only if called; no card needed for Postgres/Storage). | — |

### Illustrative Storage & Monthly Egress Estimates

**Grounded local baseline (**VERIFIED**):**
- Current local DB size = **21 MB** (`7.1 MB` `spatial_ref_sys` + ~`14 MB` app data & indexes). **1 GB Free PG cap holds ~47× current local DB size** (plenty for pilot!).
- Current local evidence photos = 66 files, **avg `2.42 MB`** (`2,417,154` bytes), **max `3.46 MB`**. Configured hard cap = `10 MiB` (`10,485,760` bytes).
- **Important multiplier found in code (**VERIFIED**):** `submit_for_inspection()` (`evidence_service.py:1145`) calls `get_object()` on **every** `STORED` draft photo to re-verify SHA-256 — so **each photo incurs 1 extra egress download on submit**, PLUS any Inspector/AI previews!

#### Capacity: How many photos fit in **5 GB Object Storage** (5,000 MB decimal)?
| Photo Size Assumption | Photos Fitting in 5 GB | Notes |
|---|---:|---|
| 1.0 MB | ~5,000 | Compact JPEG |
| 2.0 MB | ~2,500 | Typical 1080p JPEG |
| **2.42 MB (observed local avg)** | **~2,068** | **Measured from local `evidence` table (66 rows)** |
| 3.0 MB | ~1,666 | High-detail photo |
| 5.0 MB | ~1,000 | Near-upper field photo |

#### Monthly Public Egress Scenarios (**ILLUSTRATIVE** — NOT measured production traffic!)
*Assumptions per active field user/month: 20 working days × 4 photos/day = **80 photos/user/month** at **2.42 MB avg** (actual local avg). Egress per photo = **1× `submit_for_inspection()` verify** + **2× Inspector/engineer views** = **3× photo downloads = 7.26 MB egress/photo** (ignoring upload ingress, AI reads, and DB/API JSON responses; add **+15% buffer** for DB/API responses).*

| Scenario | Active Users | New Photos / Mo | Stored Growth / Mo | Est. Storage Egress / Mo | Est. +15% DB/API Egress | Total Est. Egress / Mo | vs **5 GB Free Cap** |
|---|---:|---:|---:|---:|---:|---:|---|
| **Evaluator Demo** | ~3 (light: 60 photos total) | 60 | 145 MB | 436 MB | 65 MB | **~0.50 GB** | **Fits comfortably (~10%)** |
| **5 Active Field Users** | 5 | 400 | 0.97 GB | 2.90 GB | 0.44 GB | **~3.34 GB** | **Tight (~67%; 5 mo to fill 5 GB storage)** |
| **10 Active Field Users** | 10 | 800 | 1.94 GB | 5.81 GB | 0.87 GB | **~6.68 GB** | **EXCEEDS 5 GB EGRESS (`HTTP 402`!)** |
| **25 Active Field Users** | 25 | 2,000 | 4.84 GB | 14.52 GB | 2.18 GB | **~16.70 GB** | **EXCEEDS BOTH egress (~3.3×) & storage in ~1 mo** |

*(Note: AI screening, if enabled, adds another **+1× egress/photo** because `evidence_retriever.py:165` fetches full stored bytes from S3. Also note: FastAPI downloading objects from Neon Storage into a non-AWS cloud host counts as public egress every single time!)*

### Recommended Quota-Exhaustion Behavior (Design Only)
- Classify `HTTP 402` / `SQLSTATE 53000` / `SlowDown` explicitly in FastAPI & storage adapter (distinct from `401`, `403`, or Inspector rejection).
- Return structured retryable/recoverable error JSON (`STORAGE_QUOTA_EXCEEDED` / `DB_QUOTA_EXCEEDED` / `STORAGE_THROTTLED`).
- Android `OnSiteCapture` **must preserve encrypted drafts** until receipt reconciliation confirms server persistence.
- Apply bounded exponential backoff (no infinite loops) only for transient `503 SlowDown`; **do not retry `402`/`53000`**.
- Monitor usage via **Neon Console → Project Overview** (Object Storage row) and **Projects / Monitoring** (Postgres storage, CU-hours, network transfer). *(Note: Spending notifications are unavailable on Free; note also `plans.md` states Console summary excludes Object Storage from the billing chart.)*

---

## 18. Local Docker / Test Environment Separation

**VERIFIED**:
- **Local Docker Compose** (`docker-compose.yml`): `backend` hardcodes `APP_DB_HOST: db`, `APP_DB_PORT: 5432`, `S3_ENDPOINT_URL: http://seaweedfs:8333` — completely immune to host `.env` Neon values **unless** a separate Compose override file is used.
- **Test suite safety (`backend/tests/conftest.py:21-38`, `db_cleanup.py:52-91`):** Pops `os.environ["DATABASE_URL"]`, forces `APP_DB_NAME=infrapulse_test`, and fails closed if live `SELECT current_database()` != `expected_test_db`, equals `infrapulse`, or doesn't end in `_test`. **Safe against accidental Neon `production` writes!**
- **Storage tests (live vs mock):** 4 test files (`test_evidence_storage_and_checklist.py`, `test_rework_resubmission_lifecycle.py`, `test_ai_evidence_preparation.py`, `test_phase1_e2e_signoff.py`) run against live S3 configured via `Settings` (`S3_*`). **RISK:** If `S3_*` is ever changed to Neon `production` in host `.env`, running pytest on host would write/delete probe objects on Neon `production`! Keep a dedicated test-environment guard (similar to `assert_isolated_test_database()`) for S3 tests.
- **USB test harness (`tools/usb-field-test/services.py:65`):** Refuses to run if `.env` exists in its temp work dir; uses ephemeral `127.0.0.1` `postgis:17-3.7` + `seaweedfs:4.56`. Completely isolated.
- **Proposed environment separation (design only):**
  1. `local` (`APP_ENV=development`, `DB_PROVIDER=local`, `STORAGE_PROVIDER=seaweedfs`): Docker Compose `db` + `seaweedfs` unchanged.
  2. `test` (`APP_ENV=test`): fail-closed local `infrapulse_test` + local SeaweedFS (or mock).
  3. `hosted` (`APP_ENV=staging|production`, `DB_PROVIDER=neon`, `STORAGE_PROVIDER=neon`): `DATABASE_URL` (pooled), `DATABASE_URL_UNPOOLED` (migrations/backups), `AWS_*` (branch-scoped credential), **no** local `db`/`seaweedfs` containers required.
- **External FastAPI hosting requirements (NOT yet chosen/provisioned — BLOCKER B-05):**
  - Container runtime for `infrastructure/docker/backend.Dockerfile` (`python:3.13.18-slim`, non-root `appuser`, single worker default).
  - Stable **HTTPS domain** with TLS termination.
  - Persistent server-side secret injection (no `.env` baked into image).
  - Request body limit `≥12 MiB` (matching `infrastructure/nginx/default.conf:8`) and upload timeout `≥90 s` (matching `fieldCapture.ts:103`).
  - Memory headroom for in-memory `BytesIO` image processing (`10 MiB` upload × concurrent uploads + Pillow decode up to 16 MP ≈ 64 MB bitmap per concurrent image).
  - Add a **DB readiness endpoint** (`/readyz` checking `SELECT 1`) separate from pure liveness `/health`.
  - Disable/remove host-bound ports `5432`/`8333`/`8888`/`9333` in hosted topology.

---

## 19. Capacitor Android and External API Readiness

**VERIFIED** from `frontend/capacitor.config.ts`, `frontend/android/`, `frontend/scripts/`, and Kotlin source:

- **Package separation:** Regular app is `com.infrapulse.field`; USB test harness patches a temp copy to `com.infrapulse.field.usb` with ephemeral CA and Play Integrity disabled.
- **API URL injection:** `frontend/scripts/android-config.cjs:4-16` & `android-build.mjs:6-23` require an explicit **HTTPS domain** ending in `/api/v1` (rejects `.localhost`, raw IPs, credentials, query, fragment). **Current synced placeholder:** `frontend/android/app/src/main/assets/capacitor.config.json:8` and `public/index.html:3` currently point to offline placeholder `api.infrapulse.invalid` — must be rebuilt with the real hosted HTTPS API URL before release.
- **Hardcoded URLs / live reload:** Zero `localhost`, LAN IPs, `server.url`, `seaweedfs`, `8333`, or `5432` in release Android config.
- **Cleartext & WebView hardening:** `cleartext: false`, `usesCleartextTraffic="false"`, `allowBackup="false"`, `allowMixedContent: false`, `webContentsDebuggingEnabled: false`, `setAllowFileAccess(false)`, `setAllowContentAccess(false)`, `setAcceptThirdPartyCookies(view, false)`, CSP locks `connect-src 'self' <endpoint.origin>`. *(Minor cleanup note: `frontend/android/app/src/main/res/xml/config.xml:3` retains default `<access origin="*" />` stub.)*
- **Same-site cookies & CORS:** Regular app sets WebView hostname to `field.<api-host>`, matching `AUTH_REFRESH_COOKIE_SAMESITE=lax` (`refresh_session_service.py:124-159`) and `Secure=true` when `APP_ENV in ("staging", "production")` (`config.py:260-265`). **Required hosted backend config:** include `https://field.<api-host>` in `CORS_ORIGINS`.
- **Direct S3 / presigned URLs:** **Not used** — Android uploads `FormData` to FastAPI (`fieldCapture.ts:97-105`, 90s timeout) and fetches previews as blobs from FastAPI (`workPackageApi.ts:231-236`). Zero changes needed to Android upload protocol for Phase 2!
- **Draft recovery:** `DraftStore.kt` (AES-256-GCM) + `OnSiteCapture.tsx` (`GET /capture-sessions/{id}` receipt check) survive restarts, network loss, 401/403/429/5xx, and API cold starts. **Watch:** cold-start delay (FastAPI wake + Neon 5-min scale-to-zero) must fit comfortably inside the **90 s** upload timeout!
- **Secrets check:** **Zero** Neon, AWS, DB, or S3 secrets in Android assets/APK.

---

## 20. Backup, Restore, and Disaster-Recovery Plan

**VERIFIED** gap: No automated backup or restore scripts exist in `scripts/`, `backend/scripts/`, or `tools/` (only manual `pg_dump`/`pg_restore` examples in `docs/database/DATABASE-GUIDE.md:166-174`).

### Critical Neon Recovery Domain Separation (Official Docs, 2026-12-22)
- **Postgres Instant Restore (PITR)** rewinds **PostgreSQL + `neon_auth` ONLY** — it **DOES NOT** rewind Neon Object Storage buckets/objects!
  - Restoring Postgres to T-1 after an evidence upload leaves an **orphaned object** in storage.
  - Deleting an object and restoring Postgres leaves a **dangling DB row** (returns `502 EVIDENCE_OBJECT_MISSING` on download/submit!).
- **Reset from parent** resets **BOTH** Postgres AND Object Storage buckets/objects to the parent branch's current state (irreversibly discarding child changes).
- **Free plan PITR window** is **only 6 hours** (1 manual snapshot; no scheduled snapshots).

### Required Future Backup Procedure (Design Only — Do Not Execute Now)
1. **PostgreSQL logical backup:** Periodic encrypted `pg_dump -Fc --no-owner` using **direct `DATABASE_URL_UNPOOLED`** (never pooled!). Note: `pg_dump` counts toward the **shared 5 GB monthly egress cap**.
2. **Independent object backup:** Mirror finalized evidence objects from `uploads` to encrypted offline/external storage (e.g., via `rclone` — https://neon.com/docs/storage/rclone) excluding unreferenced drafts. Note: also consumes shared 5 GB egress!
3. **SHA-256 manifest:** Export `(evidence_id, object_key, size_bytes, sha256)` alongside each backup; verify downloaded bytes match `evidence.sha256`.
4. **Restore drill:** Test restoring DB + objects into a disposable local PostGIS/SeaweedFS or disposable Neon branch and verify random evidence downloads pass SHA-256 checks.
5. **Credential protection:** Store backup encryption keys and read-only `storage:read` backup credentials separately from runtime credentials.

---

## 21. Required Implementation Test Matrix

Do **NOT** run any of these against Neon `production`. Use local `infrapulse_test` or a **disposable Neon child branch**.

| Domain | Test Scenario | Existing Test File | Current Coverage | Gap / New Test Needed |
|---|---|---|---|---|
| **DB / PostGIS** | Clean migrate from empty PG 18 + PostGIS 3.6.4 + `alembic current == head` | `test_payment_migrations_and_schema.py` | Local PG 17 only | Run on disposable Neon PG 18 child branch (verifies B-01, B-02, `ENABLE ALWAYS TRIGGER`, `neon_auth` untouched) |
| **DB / PostGIS** | Geometry/MultiPolygon/SRID 4326/`ST_Intersects`/`ST_DWithin`/GiST plans | `test_geofence_verification.py`, work-zone/reservation tests | Local PG 17 / PostGIS 3.5.2/3.7.0 | Re-run full spatial suite on Neon PG 18 + PostGIS 3.6.4; inspect `EXPLAIN` for GiST usage |
| **DB / Locking** | Concurrent `pg_advisory_xact_lock` reservation & payment races | `test_payment_concurrency.py`, reservation tests | Local direct PG | Re-run against **Neon `-pooler` URL** (verifies transaction-pooler locking & `psycopg 3` prepared statements) |
| **DB / Types** | UUID, JSONB, plain `JSON` (`capture_sessions`), `Numeric(18,2)`, `CHAR(3)/(64)`, UTC timestamps | Full `backend/tests/` | Local PG 17 | Verify `C.UTF-8` collation case-insensitive unique indexes + UTC round-trips on PG 18 |
| **DB / Pool & Routing** | Runtime pooled URL vs migration direct URL; `APP_DB_*` precedence; SSL required; cold-start reconnect | `test_db_isolation_guard.py` | Local fallback only | Add unit tests for new explicit provider selection, `DATABASE_URL_UNPOOLED`, `sslmode=require`, `pool_recycle` |
| **Storage** | Private bucket, SigV4 path-style, `put`/`get`/`head`/`delete` exact bytes & `boto3 1.44.18` checksums | `test_evidence_storage_and_checklist.py`, `test_phase1_e2e_signoff.py` | Live SeaweedFS | New live disposable-branch Neon S3 test (incl. anonymous `403`, `ContentLength`, checksum config) |
| **Storage** | Unique UUID keys, no overwrite, failed-commit compensating delete & orphan log | `test_evidence_storage_and_checklist.py`, `test_rework_resubmission_lifecycle.py` | Mock + SeaweedFS | Add orphan-sweep unit test if sweeper is added |
| **Storage** | `503 SlowDown` retry/backoff & `HTTP 402` / `SQLSTATE 53000` error classification | None | **Missing** | New unit tests in `test_evidence_storage_and_checklist.py` (draft preserved, no infinite retry) |
| **Storage Smoke** | `scripts/verify_infra.py` without `put_bucket_acl` on Neon | `scripts/verify_infra.py` | SeaweedFS only | Update + test against disposable Neon branch |
| **Evidence Lifecycle** | Capture, lost response, receipt check, idempotency replay, draft preservation | `test_field_capture.py`, `test_capture_integrity.py` | Mock | Verify against hosted HTTPS API + Neon branch |
| **Evidence Lifecycle** | RBAC cross-project/contractor denial, rework persistence, resubmission lineage, audit immutability | `test_rework_resubmission_lifecycle.py`, `test_human_inspection_decisions.py`, `test_audit_trail_and_inspection_history.py` | Mock + SeaweedFS | Re-run E2E on disposable Neon branch |
| **Android / API** | Regular `com.infrapulse.field` APK, no localhost, HTTPS API, cookie refresh, physical device upload/preview, interrupted network, background/resume, cold-start wake | Manual / USB harness (`com.infrapulse.field.usb`) | Local USB only | Dedicated release-candidate physical Android test against hosted HTTPS FastAPI + Neon |

---

## 22. Unrelated Neon Services and Scope Boundaries

| Neon Service | Current State | InfraPulse Code Dependency | Classification |
|---|---|---|---|
| **Neon Auth** (`neon_auth` schema, 9 tables) | Enabled + declared in `neon.ts` | **None** (InfraPulse uses FastAPI JWT + Argon2 + `auth_refresh_sessions`) | **Declared but unused / platform-owned state — out of scope** |
| **Neon Realtime** | Enabled + declared in `neon.ts` | **None** (zero references) | **Declared but unused — out of scope** |
| **Neon Functions** | 0 deployed; `NEON_FUNCTION_HOST_SUFFIX` pulled | **None** | **Unused — out of scope** |
| **Neon AI Gateway** | Default credential exists | **None** (InfraPulse uses Cloudflare/Gemini directly; disabled by default) | **Unused — out of scope** |
| **Neon Data API** | Disabled | **None** | **Not applicable / out of scope** |
| **Lakebase Search** (`lakebase_vector`/`text`) | Not installed | **None** | **Not applicable / out of scope** |

> **Recommendation (DECISION REQUIRED):** Before finalizing `neon.ts` for production, confirm removing `auth: true` and `preview: { realtime: true }` from `neon.ts` (and disabling unused services / revoking unused AI Gateway credential if no longer desired). Do **not** migrate InfraPulse auth, RBAC, or audit logic out of FastAPI/PostgreSQL.

---

## 23. Migration Blockers and Unknowns

### Blockers (Must Resolve Before Cutover)
- **B-01 [BLOCKER]:** 3 unguarded `GRANT`/`REVOKE ... infrapulse_runtime` migrations (`f1b7c3e9a204:432-441`, `a9d4e2f7c105:164-171`, `b6fc47a92061:95`).
- **B-02 [BLOCKER]:** `postgis 3.6.4` is not enabled on Neon `production`; verify `CREATE EXTENSION IF NOT EXISTS postgis` + `ENABLE ALWAYS TRIGGER` privileges under `neondb_owner` on a disposable branch.
- **B-03 [BLOCKER]:** URL/credential precedence mismatch: `APP_DB_*` overrides `.env`-only `DATABASE_URL`; `DATABASE_URL_UNPOOLED` unwired in `migrations/env.py`; `AWS_*` unwired in `seaweedfs_s3.py`.
- **B-04 [BLOCKER]:** `botocore 1.44.18` default flexible checksums (`when_supported`) and SQLAlchemy pool/TLS tuning (`sslmode=require`, `pool_recycle=300`) are unverified against live Neon.
- **B-05 [BLOCKER]:** No external HTTPS FastAPI hosting provisioned yet (required for Capacitor APK when workstation is off).
- **B-06 [BLOCKER]:** No automated DB + Object Storage backup/manifest/restore procedure exists (Free plan PITR is 6 hours and does not rewind Object Storage).

### Risks & Key Decisions Required
- **R-01 [RISK]:** Shared **5 GB/month egress** cap on Free plan (`HTTP 402` suspension) — `submit_for_inspection()` re-downloads every draft photo, multiplying egress (~3×–4×/photo).
- **R-02 [RISK]:** `scripts/verify_infra.py:126` calls `put_bucket_acl(ACL="private")` (`501 Not Implemented` on Neon).
- **R-03 [RISK]:** No orphan-object sweeper for failed compensating `delete_object()` calls (`evidence_service.py:850-857`).
- **R-04 [RISK]:** Legacy non-capture `POST /evidence` lacks client idempotency key.
- **R-05 [RISK]:** Root `.gitignore` & `.dockerignore` omit `.neon`, `frontend/dist-android/`, and backup files.
- **R-06 [RISK]:** Live S3 tests in pytest could hit Neon `production` if `S3_*` is accidentally changed in host `.env` without a fail-closed storage guard.
- **R-07 [RISK]:** `uploads` credential (`a3c534ebe907`) has no expiry and is branch-wide (not bucket/prefix-scoped); MCP API key is account-wide.
- **R-08 [RISK]:** Local DB is 5 migrations behind head and has collation (`2.41` vs `2.31`) + PostGIS (`3.5.2` vs `3.7.0`) mismatches.
- **D-01 [DECISION REQUIRED]:** Confirm **clean schema rebuild** vs **migrating existing 66 evidence items / 28 projects** from local dev DB.
- **D-02 [DECISION REQUIRED]:** Confirm bucket name: reuse Neon's existing private **`uploads`** bucket or create **`infrapulse-evidence`**.
- **D-03 [DECISION REQUIRED]:** Confirm disabling unused **Neon Auth**, **Neon Realtime**, and revoking unused **AI Gateway** credential.
- **D-04 [DECISION REQUIRED]:** Confirm target **external FastAPI HTTPS host** and **Android API hostname** (`https://<api-host>/api/v1`).
- **D-05 [DECISION REQUIRED]:** Confirm accepting Free-plan constraints (5-min cold start, 5 GB shared egress, 6-hour PITR) for pilot/evaluator scope vs future Launch upgrade if active users exceed ~5–8 field users.

### Items Marked `NOT VERIFIED`
- Actual `.env` contents/keys (blocked by `AGENTS.md` / `guard_policy.py`; reported from setup summary only).
- Actual Neon `uploads` bucket CORS XML rule (avoided calling S3 `GetBucketCors` with uninspected `.env` credentials; verify in WP-2 on disposable branch).
- Physical SeaweedFS `seaweedfs_data` container disk bytes (blocked by `guard_policy.py` token rule; DB reports 152 MB tracked).
- Live `boto3 1.44.18` `put_object` / `get_object` behavior with Neon checksum validation (verify in WP-2 on disposable branch).
- Live `CREATE EXTENSION postgis` + `ENABLE ALWAYS TRIGGER` execution under `neondb_owner` (verify in WP-2 on disposable branch).
- Exact Neon Console Object Storage byte counter (not exposed via invoked MCP tools; bucket currently has 0 objects).

---

## 24. Recommended Target Architecture (Design Only)

```mermaid
flowchart LR
    APK["Capacitor Android (com.infrapulse.field) / React Web"]
    API["Hosted FastAPI Backend (HTTPS, Docker, non-root, server-side secrets)"]
    PGP["Neon PG 18 Pooled (-pooler, sslmode=require)"]
    PGD["Neon PG 18 Direct (DATABASE_URL_UNPOOLED)"]
    OBJ["Neon Object Storage (private bucket, ap-southeast-1, SigV4 path-style)"]
    MIG["Alembic / pg_dump / Admin CLI"]
    BKP["Encrypted External Backup (DB dump + objects + SHA-256 manifest)"]

    APK -->|"HTTPS + Bearer + Same-Site Refresh Cookie"| API
    API -->|"Runtime SQL + pg_advisory_xact_lock (least-privilege role)"| PGP
    API -->|"boto3 S3v4 path-style (server-only AWS_*)"| OBJ
    MIG -->|"Direct TLS (no pooler)"| PGD
    MIG -.->|"Independent backup copy"| BKP
    OBJ -.->|"Independent rclone/S3 copy"| BKP
```

**Preserved boundaries:** FastAPI remains the sole auth, RBAC, validation, hashing, AI-advisory, and QA decision authority. Local Docker `db` + `seaweedfs` + `infrapulse_test` + USB harness remain intact for offline development and automated testing.

---

## 25. Ordered Migration Work Packages (Design Only — Do Not Execute)

| WP | Name | Scope & Exit Criteria |
|---|---|---|
| **WP-0** | Decisions & Hygiene | Resolve D-01..D-05; add `.neon`, `frontend/dist-android/`, `*.dump`, `*.sql`, `*.bak`, `*.jks`, `*.keystore` to `.gitignore` / `.dockerignore`; review MCP key scope. |
| **WP-1** | Explicit Config & Storage Refactor | Add explicit provider/env mode (`local` vs `neon`); wire pooled `DATABASE_URL` + `sslmode=require` + `pool_recycle=300` for runtime, `DATABASE_URL_UNPOOLED` for Alembic; map `AWS_*` safely in `seaweedfs_s3.py`; add `503 SlowDown` backoff & `402`/`53000` error classification; add DB `/readyz` endpoint; add fail-closed S3 test guard; remove `put_bucket_acl` from `verify_infra.py` for Neon targets; add unit tests. |
| **WP-2** | Disposable Neon Branch Rehearsal | Create non-production child branch; provision least-privilege `infrapulse_runtime` (resolves B-01); test `CREATE EXTENSION postgis` (`3.6.4`), `alembic upgrade head` (`b6fc47a92061`), `ENABLE ALWAYS TRIGGER`, `neon_auth` untouched, `boto3 1.44.18` checksums (`when_supported` vs `when_required`), and bucket CORS rule. |
| **WP-3** | Compatibility & Security Test Pass | Run spatial, advisory-lock concurrency (over `-pooler`), evidence SHA-256, rework lineage, AI/payment isolation, negative RBAC, and `503`/`402` failure tests against disposable branch. |
| **WP-4** | FastAPI External HTTPS Hosting | Deploy containerized FastAPI to chosen HTTPS host with server-side secrets, `APP_ENV=production`, `CORS_ORIGINS` incl. `https://field.<api-host>`, body limit ≥12 MiB, timeout ≥90 s, and `/readyz` check. |
| **WP-5** | Backup & Recovery Tooling | Implement encrypted `pg_dump -Fc` (via `DATABASE_URL_UNPOOLED`), object mirror + SHA-256 manifest, and execute one full restore drill before production cutover. |
| **WP-6** | Production Neon Setup & Optional Data Migration | Apply clean schema on `production` (using approved role setup + PostGIS + Alembic); clean up unused `neon.ts` services if approved (D-03); optionally transfer approved data/objects + verify SHA-256 manifest; rotate/set expiry on storage credential. |
| **WP-7** | Android Cutover & Release Sign-Off | Rebuild `com.infrapulse.field` against hosted HTTPS `/api/v1`; verify physical device capture, interrupted-network recovery, draft retention, cold-start wake, and rework/acceptance flow; keep local dev/USB harness intact. |

---

## 26. Go / No-Go Recommendation

- **Immediate cutover to Neon `production`: `NO-GO`** (blocked by B-01 through B-06).
- **Proceeding to a separately approved Migration Implementation Plan (starting with WP-0 → WP-2 on a disposable branch): `GO`.**
- **Release acceptance gates before declaring cutover complete:**
  1. Zero unguarded migration failures; `alembic current == b6fc47a92061` on PG 18.7 + PostGIS 3.6.4 with `neon_auth` untouched.
  2. Runtime connects as least-privilege role over pooled `DATABASE_URL` with TLS; migrations/backups use direct `DATABASE_URL_UNPOOLED`.
  3. All 6 runtime S3 operations + `boto3 1.44.18` checksums verified live on a private Neon bucket (anonymous GET returns `403`).
  4. Full advisory-lock concurrency, spatial, SHA-256, rework lineage, AI/payment isolation, and `503`/`402` error tests PASS.
  5. Zero secrets in `frontend/dist*` or APK; Android physical-device capture & draft recovery pass against hosted HTTPS FastAPI.
  6. One verified encrypted DB + object + SHA-256 manifest backup/restore drill completed.
  7. Local Docker dev, `infrapulse_test`, and `com.infrapulse.field.usb` remain completely functional and isolated.

---

## 27. Evidence Appendix

### Primary Repository Files & Line Ranges Inspected
- `backend/app/db/base.py:10-55` · `backend/app/db/session.py:18-104` · `backend/app/db/locks.py:13-63`
- `backend/app/core/config.py:92,102-168,182-186,230,260-265,515-520,553-568,617-627`
- `backend/app/core/logging.py:15-38` · `backend/app/core/audit_sanitizer.py:12-90` · `backend/app/api/v1/error_handlers.py:128-136`
- `backend/app/main.py:31-59,78-84,106-112` · `backend/app/api/v1/routers/health.py:24-34`
- `backend/alembic.ini:2-4` · `backend/migrations/env.py:31-166`
- `backend/migrations/versions/` (all 24 files; unguarded grants at `f1b7c3e9a204:432-441`, `a9d4e2f7c105:164-171`, `b6fc47a92061:95`; `CREATE EXTENSION postgis` at `d0cbec7f6c49:51`; `ENABLE ALWAYS TRIGGER` at `04cdab598373:97-98`, `c52b2853da27:148`, `c4a9d2e6f183:591-598`, `f1b7c3e9a204:399-424`)
- `backend/app/storage/seaweedfs_s3.py:1-243` · `backend/app/storage/image_processor.py:1-315` · `backend/app/storage/__init__.py:3-21`
- `backend/app/api/v1/dependencies.py:48,122-132` · `backend/app/api/v1/routers/evidence.py:83-250,322-353` · `backend/app/api/v1/routers/payment_milestones.py:409-412`
- `backend/app/services/evidence_service.py:604-884,931-1232,1645-1863` · `backend/app/services/capture_service.py:83-237` · `backend/app/services/capture_upload.py:19-100`
- `backend/app/services/human_inspection_service.py:146-417` · `backend/app/services/refresh_session_service.py:98-159` · `backend/app/services/payment_milestone_service.py:4-6,383,966-992,2021` · `backend/app/services/payment_execution_service.py:4,118-123`
- `backend/app/ai/infrastructure/evidence_retriever.py:111-227` · `backend/app/ai/infrastructure/image_derivative.py:43,211-345` · `backend/app/ai/services/inspection_service.py:5-6,105,1024-1030,1212-1325`
- `backend/app/models/evidence.py:1-117` · `evidence_submission.py:33-95` · `capture.py:13-53` · `work_zone.py:29-62` · `static_zone.py:25-82` · `reservation.py:53-127` · `evidence_location.py:85-127` · `ai_finding.py:28-93` · `audit_event.py:23-94`
- `backend/app/cli.py:23,39-287,369-397` · `backend/scripts/provision_db_roles.py:1-482` · `scripts/verify_infra.py:1-205`
- `backend/tests/conftest.py:21-38` · `backend/tests/db_cleanup.py:52-374` · `backend/requirements.txt` · `backend/pyproject.toml:5`
- `docker-compose.yml:1-218` · `infrastructure/docker/backend.Dockerfile:1-22` · `infrastructure/docker/frontend.Dockerfile:1-12` · `infrastructure/docker/frontend.prod.Dockerfile:1-16` · `infrastructure/nginx/default.conf:1-33`
- `.dockerignore:1-17` · `.gitignore:1-52` · `.env.example:1-204` · `neon.ts:1-14` · `package.json:1-6` · `.neon`
- `frontend/vite.config.ts:5-27` · `frontend/src/services/apiClient.ts:4-87` · `frontend/src/services/workPackageApi.ts:207-236` · `frontend/src/services/fieldCapture.ts:97-105` · `frontend/src/services/uploadTransport.ts:1-30` · `frontend/src/features/auth/AuthContext.tsx:8-57` · `frontend/src/features/capture/OnSiteCapture.tsx:35-184` · `frontend/src/features/capture/captureErrorClassification.ts:1-186` · `frontend/src/utils/deviceMedia.ts:35-179`
- `frontend/capacitor.config.ts:1-15` · `frontend/scripts/android-config.cjs:4-16` · `android-build.mjs:6-23` · `android-pilot.mjs:16-29`
- `frontend/android/app/build.gradle:11-24` · `AndroidManifest.xml:4-48` · `res/xml/config.xml:3` · `MainActivity.java:45-66` · `FieldCameraActivity.kt:101-104` · `DraftStore.kt:30-124` · `FieldCapturePlugin.kt:30-175`
- `tools/usb-field-test/bundle.py:17-22,126-240` · `run.py:100-185` · `services.py:60-260`
- `docs/database/DATABASE-GUIDE.md:162-174`

### Read-Only Commands & MCP Tools Run (Secrets Redacted)
- Neon CLI: `neon --version` (`9.25.0`), `neon status`, `neon config status`, `neon config plan`, `neon branches list`, `neon buckets list`
- Neon MCP: `describe_project`, `list_branches`, `list_storage_buckets`, `list_storage_objects`, `list_credentials`, `get_storage`, `get_auth`, `get_realtime`, `get_data_api`, `get_ai_gateway`, `list_functions`, `list_postgres_databases`, `list_postgres_roles`, read-only `run_sql` (`SELECT`/`pg_database`/`pg_namespace`/`pg_available_extension_versions`/`pg_roles`/`pg_auth_members`/`pg_settings`/`information_schema.tables`)
- Local read-only: `docker ps`, `docker exec -i infrapulse-db ... psql` (`version()`, `PostGIS_Full_Version()`, `pg_extension`, `pg_database_size`, `pg_database`, `alembic_version`, `information_schema.tables`, `pg_roles`, `evidence` aggregate stats), `backend/.venv/Scripts/python.exe` package/botocore version check

### Official Neon Documentation Consulted (Fetched 28 December 2026)
- https://neon.com/docs/storage/s3-compatibility.md (last updated 2026-11-30)
- https://neon.com/docs/storage/overview.md (last updated 2026-12-17)
- https://neon.com/docs/storage/get-started.md (last updated 2026-12-16)
- https://neon.com/docs/storage/buckets.md (last updated 2026-12-22)
- https://neon.com/docs/storage/authentication.md (last updated 2026-12-16)
- https://neon.com/docs/storage/objects.md (last updated 2026-12-07)
- https://neon.com/docs/storage/user-files.md (last updated 2026-12-17)
- https://neon.com/docs/storage/troubleshooting.md (last updated 2026-12-07)
- https://neon.com/docs/connect/connection-pooling.md (last updated 2026-12-22)
- https://neon.com/docs/extensions/postgis.md (last updated 2026-12-22)
- https://neon.com/docs/postgres/backup-restore/branch-restore.md (last updated 2026-12-22)
- https://neon.com/docs/concepts/branch-your-backend.md (fetched 2026-12-28)
- https://neon.com/docs/introduction/plans.md (last updated 2026-12-23)

*End of audit report. No application code, environment files, Git state, local volumes, or remote Neon resources were modified.*
