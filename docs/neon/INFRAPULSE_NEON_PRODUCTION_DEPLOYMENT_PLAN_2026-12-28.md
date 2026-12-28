# InfraPulse — Final Neon Production Deployment Plan

**Plan date:** 28 December 2026  
**Target:** Real, externally reachable InfraPulse deployment for the regular Capacitor Android application  
**Primary data platform:** Existing Neon project `Infrapulse`, Singapore (`aws-ap-southeast-1`), root branch `production`  
**Database:** Neon PostgreSQL 18 + PostGIS 3.6.4  
**Evidence storage:** Neon Object Storage, private `uploads` bucket  
**Backend:** Existing FastAPI application, hosted externally over HTTPS  
**Client:** React/Vite + Capacitor Android (`com.infrapulse.field`)

---

## 1. Executive decision

Proceed with a **clean production bootstrap on the existing Neon `production` branch**, followed by external FastAPI hosting and a new regular Android release build. Do not import the existing local development data.

This is not a request to replace PostgreSQL with a different database technology. Neon is still PostgreSQL. The work is to replace the *local PostgreSQL runtime location* and SeaweedFS object-storage endpoint with managed Neon services, while keeping FastAPI as the application's only security and business-logic boundary.

### User-authorised data decision

The owner has explicitly confirmed that the existing 28 local projects and 66 local evidence records do not need to be migrated. Therefore:

- Do not migrate those projects, evidence rows, or SeaweedFS object bytes.
- Do not design a production data-copy or identity-remapping exercise.
- Bootstrap the application schema cleanly from the repository's Alembic history.
- The audit found the Neon `production.public` schema empty, with no InfraPulse tables or `alembic_version`, and the existing private `uploads` bucket empty. Therefore there is no existing InfraPulse production dataset to purge before schema creation.
- Leave the existing `neon_auth` schema and its nine platform-managed tables untouched. InfraPulse does not use Neon Auth.
- Keep an offline/archive copy of the local development data for a short recovery/forensic window if convenient, but do not load it into production.

The user has authorised using `production` for the final live deployment. A disposable branch is still recommended for a short migration rehearsal before executing the production schema change. This is normal release-risk control, not the final deployment target.

### Current screenshot interpretation

The latest supplied Neon Branches screenshot shows **one branch: `production`**. An earlier screenshot showed a temporary `child` branch and a pooled connection string using the `neondb_owner` account. The child is no longer visible in the latest screenshot. Treat that earlier child-branch URL as stale and do not use it. Fetch fresh connection details for the current `production` branch.

The earlier connection string also used `neondb_owner`. That account must not become the normal FastAPI runtime identity. Create and use a dedicated least-privilege runtime role.

---

## 2. Required final architecture

```mermaid
flowchart LR
    APP["Capacitor Android / React Web"]
    API["Hosted FastAPI HTTPS service"]
    DBP["Neon PostgreSQL 18\nPooled endpoint"]
    DBS["Neon PostgreSQL 18\nDirect endpoint"]
    OBJ["Neon Object Storage\nPrivate uploads bucket"]
    MIG["Controlled Alembic / admin job"]
    BACKUP["Independent encrypted backup\nDB dump + object files + SHA-256 manifest"]

    APP -->|"HTTPS API only"| API
    API -->|"SQLAlchemy / psycopg\nleast-privilege runtime role"| DBP
    API -->|"Boto3 S3v4 / path-style\nserver-side credentials"| OBJ
    MIG -->|"Direct TLS connection"| DBS
    DBP -.-> BACKUP
    OBJ -.-> BACKUP
```

### Non-negotiable client boundary

The Capacitor application must **never** connect directly to Neon PostgreSQL or Neon Object Storage. It must call the public HTTPS FastAPI API. This preserves server-side RBAC, project and contractor scoping, evidence validation, capture receipts, SHA-256 verification, human inspection authority, and audit history. No Neon database URL, storage key, S3 secret, or Neon API key may enter React `VITE_*` variables or the APK.

Neon does not host the FastAPI application. A separate always-on web-service host is required for the APK to work when the developer's PC is off. The Android application can contain the React UI bundle, but its operational backend must be internet-reachable.

### What remains unchanged

- React 19, Vite, TypeScript, Router and TanStack Query.
- FastAPI, Pydantic, SQLAlchemy, GeoAlchemy2 and Psycopg.
- PostgreSQL as the relational database engine.
- PostGIS geometry columns, SRID 4326, GiST indexes and spatial conflict checks.
- Alembic migration history.
- Existing role model, project/contractor scoping, Dynamic and Static zones, reservations, dependencies, capture sessions, evidence lineage, encrypted Android drafts and human Quality Inspector decisions.
- AI stays disabled by default; AI remains advisory and cannot accept work.
- Payment provider remains disabled. No live payment execution, escrow, or settlement is introduced by this deployment.

---

## 3. Research findings and architecture decisions

### 3.1 Neon PostgreSQL connection strategy

Neon recommends pooled connections for application runtime and direct connections for schema migrations, `pg_dump`/`pg_restore`, and other operations requiring a stable session. Neon pooling uses PgBouncer transaction mode. Transaction-scoped settings are safe when they are reset at commit/rollback; persistent session state is not.

**Required configuration:**

| Purpose | Variable | Connection target | Identity |
|---|---|---|---|
| FastAPI runtime | `DATABASE_URL` | Pooled hostname containing `-pooler` | `infrapulse_runtime` |
| Alembic / backup / controlled admin | `DATABASE_URL_UNPOOLED` | Direct hostname, no `-pooler` | `infrapulse_migrator` or explicitly authorised migration identity |
| Local tests | Existing local test settings | Local `infrapulse_test` only | Existing test role |

Use TLS parameters from Neon, including `sslmode=require` and the recommended `channel_binding=require` when supported by the installed driver. The runtime must use the pooled endpoint; Alembic and PostgreSQL logical backup must use the direct endpoint.

The current repository has a configuration-precedence defect: `APP_DB_*` may override a `.env`-only `DATABASE_URL`, while the migration environment does not yet consume `DATABASE_URL_UNPOOLED`. The Neon storage variables `AWS_*` are also not currently wired into the existing adapter, which reads `S3_*`.

**Required code change:** introduce an explicit provider/environment mode (for example `DB_PROVIDER=local|neon`) and resolve connection settings deliberately. In `hosted`/`production` mode, missing Neon variables must fail startup; never fall back silently to localhost or local `APP_DB_*`. In local/test mode, preserve the existing isolated local DB behaviour.

The report found only transaction-scoped `pg_advisory_xact_lock` usage. This is suitable for transaction pooling. Preserve that pattern; do not introduce session-level advisory locks, persistent `SET`, `search_path` mutations, `LISTEN`/`NOTIFY`, or other connection-affinity assumptions into runtime code.

**Pool starting point:** keep `pool_pre_ping=True`; explicitly bound the SQLAlchemy pool for the initial single backend instance (for example `pool_size=5`, `max_overflow=5`, finite `pool_timeout`), use a bounded `pool_recycle` around the Neon idle/suspend interval, and set a connection timeout. These are starting values to validate under the actual service load, not immutable tuning rules. Do not increase pool sizes merely because Neon advertises a large client-connection limit.

Official references:
- https://neon.com/docs/connect/connection-pooling
- https://neon.com/docs/connect/choose-connection

### 3.2 PostgreSQL 18 and PostGIS

Keep the existing Neon project on PostgreSQL 18.7. The current Neon extension catalogue lists PostGIS 3.6.4 for PostgreSQL 18. Enable only `postgis` in the application's expected `public` schema; `postgis_topology` is not used by the application according to the audit.

Neon documents enabling PostGIS with:

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
```

The existing migration chain also runs `CREATE EXTENSION IF NOT EXISTS postgis`. The actual permission and ownership behaviour must be confirmed with the Neon project owner on a disposable branch before the production Alembic run.

The audit found three later migrations with unguarded grants/revokes against `infrapulse_runtime`:

- `f1b7c3e9a204`
- `a9d4e2f7c105`
- `b6fc47a92061`

**Preferred compatibility approach:** preserve the historical migration files and provision the required `infrapulse_runtime` role before `alembic upgrade head`. Also validate the existing migration environment's optional `infrapulse_owner` role activation. Do not work around the grants by running the whole API as `neondb_owner`.

Proposed role separation (subject to validation against Neon role-membership permissions):

- `infrapulse_owner`: `NOLOGIN`, owns InfraPulse schema objects.
- `infrapulse_migrator`: dedicated login for controlled direct Alembic runs; membership/`SET ROLE` arrangement allows migrations to create objects as `infrapulse_owner`.
- `infrapulse_runtime`: dedicated login for FastAPI; no superuser, no `CREATEDB`, no `CREATEROLE`, no `BYPASSRLS`; only grants required by the application's runtime SQL and audited migrations.
- `neondb_owner`: used only for initial Neon-specific bootstrap tasks that require project-owner privileges, not for the application's normal requests.

The exact grants must be derived from the existing migrations, role-provisioning script and runtime queries. Check table, sequence, function and schema privileges explicitly. Verify append-only triggers and static-zone boundary triggers under the final object owner.

Local Postgres is five revisions behind the checked-out repository head. Therefore the production schema must be created from the repository's current single Alembic head (`b6fc47a92061`), not by restoring the local database's older schema or its mismatched local PostGIS extension objects.

Official references:
- https://neon.com/docs/extensions/postgis
- https://neon.com/docs/extensions/pg-extensions
- https://neon.com/docs/postgresql/postgres-version-support

### 3.3 Neon Object Storage

Use the already-created private `uploads` bucket on the `production` branch. Do not create a second bucket unless the implementation audit discovers a concrete naming/configuration conflict. The audit found the bucket private and empty. Neon bucket visibility is selected at creation and cannot be changed in place; private is the correct setting for evidence.

The existing adapter uses a narrow S3 surface that maps well to Neon:

- `HeadBucket`
- `PutObject`
- `GetObject`
- `HeadObject`
- `DeleteObject`
- `CreateBucket` only for explicit local/dev initialization, not ordinary production requests

Configure Boto3 with SigV4, path-style addressing, the branch endpoint, `AWS_REGION=ap-southeast-1`, and server-only credentials. Neon maps `token_id` to `AWS_ACCESS_KEY_ID` and `s3_secret_access_key` to `AWS_SECRET_ACCESS_KEY`. The storage credential must have both `storage:read` and `storage:write` because FastAPI uploads and serves evidence.

The production app must map the Neon names to the existing config safely, or refactor the adapter to read the official `AWS_*` names. Keep the bucket name as `S3_BUCKET=uploads` (or a clearly named provider-neutral equivalent).

**Important Neon S3 differences:**

- Path-style addressing and SigV4 are required.
- `PutBucketAcl`, `PutBucketPolicy` and object ACL writes are unsupported; do not call `put_bucket_acl` in the Neon branch of `scripts/verify_infra.py`.
- `DeleteObject` is a soft delete on the current branch.
- Versioning configuration is stored but not enforced; Object Lock enforcement is limited; lifecycle rules do not execute.
- Do not treat S3 `ETag` as the InfraPulse SHA-256 digest.
- Neon Object Storage has no CDN; each download is served from the project's region.
- Test `botocore 1.44.18` flexible checksum behaviour against Neon. Keep application-level SHA-256 over stored bytes as the integrity authority. Only change Boto3 checksum mode if the live compatibility test demonstrates it is required.

Keep uploads and downloads mediated through FastAPI. Do not introduce presigned URL or Android/browser-direct uploads during this migration. This avoids moving RBAC or evidence-policy enforcement into the client.

Create a named production storage credential with an explicit expiry (for example 90 days, subject to the team's rotation process). Neon credentials are branch-scoped and valid on that branch and its descendants; they are not restricted to one bucket or object prefix. Never reuse the production credential for an isolated rehearsal branch. Store secrets only in the backend host's secret configuration.

Official references:
- https://neon.com/docs/storage/overview
- https://neon.com/docs/storage/s3-compatibility
- https://neon.com/docs/storage/buckets
- https://neon.com/docs/storage/authentication

### 3.4 Evidence integrity and quota behaviour

Preserve the existing evidence lifecycle: Android CameraX capture → encrypted local draft → capture-session receipt/idempotency reconciliation → server validation and normalization → unique UUID object key → SHA-256 stored-byte digest → submission freeze → Inspector review → human ACCEPTED or REWORK_REQUIRED → resubmission lineage and audit.

Do not weaken integrity checks to reduce egress without a separate measured design decision. The audit found that `submit_for_inspection()` re-downloads every draft image to verify SHA-256. This increases Neon egress, but it is an existing integrity safeguard. Initially retain it, instrument the bytes transferred, and optimise only after a separate benchmark proves an equally strong approach.

Handle storage/database failures distinctly:

- `403` invalid/expired/wrong-scope storage credential: operational configuration error; no blind retry.
- `503 SlowDown`: bounded exponential backoff with jitter and retry budget.
- `402` / `SQLSTATE 53000`: Neon Free quota/compute restriction; no retry loop. Return a clear recoverable state and preserve the Android encrypted draft.
- Unknown/network/timeouts: preserve the encrypted draft and reconcile against capture-session receipts before re-uploading.

Keep unique object keys and the DB uniqueness constraint. Add orphan-object detection for upload-success/DB-commit-failure cases. Do not create an evidence deletion endpoint as part of this migration.

### 3.5 Hosting the FastAPI backend

**Recommended default for this small live deployment: Render paid Web Service, Singapore region, using the existing backend Dockerfile.**

Why:

- Render explicitly supports FastAPI and Docker-based web services.
- Singapore is an available Render service region, matching the Neon project region.
- It provides custom domains, managed TLS, environment secrets, HTTP health checks and deployment rollbacks.
- Its currently published compute table lists 1 CPU / 2 GB RAM at US$25 per month. This is a more appropriate starting point than a 512 MB free instance for a backend that decodes and processes evidence images.
- Render's Free web service spins down after 15 minutes idle and takes about a minute to wake; Render explicitly says Free instances should not be used for production. Use paid compute for the live API.

Initial host baseline:

- Region: Singapore.
- Runtime: Docker from `infrastructure/docker/backend.Dockerfile`.
- Starting size: 1 CPU / 2 GB RAM (measure actual peak memory, CPU, image-processing concurrency and latency after real use).
- No persistent disk required for application evidence; Neon is authoritative for database and objects. Use local ephemeral storage only for bounded temporary processing and clean it up.
- Bind the HTTP server to `0.0.0.0` and the host-provided `PORT`.
- Keep one worker initially; only increase concurrency after memory and DB-pool testing.
- Inject configuration and secrets at runtime using the host's environment/secret manager; do not bake `.env` or any secret into the image.
- Configure a real domain and TLS. Use a domain under the owner's control for `api.<domain>` and the Capacitor WebView origin `field.<domain>`; configure `CORS_ORIGINS` to the exact WebView origin. Confirm cookie refresh and SameSite behaviour on the actual Android WebView.
- Add a database readiness endpoint (`/readyz`) that checks `SELECT 1`; keep liveness `/health` independent. Configure the host HTTP health check to `/readyz`.
- Ensure request body limits support at least the app's 10 MiB upload limit plus multipart overhead (the audit recommends at least 12 MiB) and verify that request/idle timeouts exceed the existing 90-second capture upload timeout.

The Render Hobby workspace is listed at $0/month plus service compute. The 1 CPU / 2 GB compute is listed at $25/month. A custom domain itself is separate and priced by the registrar; Render automatically provisions/renews TLS for configured domains. Current prices can change; confirm the dashboard total before enabling the service.

Alternatives considered:

- Render Free: rejected for live API use because of sleep/wake behaviour, memory limits and Render's explicit non-production designation.
- Koyeb Free: rejected for production; its free instance is 512 MB / 0.1 vCPU, sleeps after inactivity, and is limited to Frankfurt or Washington rather than Singapore.
- Koyeb Eco Medium is listed with 1 vCPU / 2 GB and Singapore availability, but Koyeb's Pro workspace plan is listed at $29/month plus compute. Render is the simpler and more transparent single-service starting recommendation for this project.

Official references:
- https://render.com/docs/web-services
- https://render.com/docs/docker
- https://render.com/docs/regions
- https://render.com/docs/health-checks
- https://render.com/docs/custom-domains
- https://render.com/docs/configure-environment-variables
- https://render.com/docs/free
- https://render.com/pricing
- https://www.koyeb.com/docs/reference/instances
- https://www.koyeb.com/pricing

### 3.6 Neon plan recommendation for actual live use

The existing project was audited on the Free plan. Free is suitable for development and a very small demonstration, but it is a fragile choice for a live service that must remain available:

- 5 GB/month public network transfer shared between PostgreSQL, Object Storage and Functions.
- 100 CU-hours/month.
- 1 GB PostgreSQL storage per project and 5 GB Object Storage.
- Scale-to-zero after five minutes cannot be disabled.
- Six-hour instant restore history and one manual snapshot.
- Exceeding the Free egress or compute allowance suspends compute and produces HTTP 402 / SQLSTATE 53000.

**Recommendation:** use Neon Launch for the live pilot if the owner accepts usage-based billing and has an appropriate payment method available. Launch currently includes 500 GB/month public network transfer, allows scale-to-zero to be disabled, and supports up to seven days of instant-restore history. Launch has no monthly minimum; compute/storage/history/egress beyond allowances are metered. It is not the same as a guaranteed enterprise SLA; Scale is the plan with SLA and higher-end governance/compliance features.

A rough planning example for an always-on 0.25 CU compute for 730 hours/month is:

`0.25 CU × 730 hours × US$0.106/CU-hour ≈ US$19.35/month`

That is a compute-only estimate, not a quote. Add PostgreSQL storage, restore-history storage, Object Storage, any transfer beyond 500 GB, host compute, domain, taxes and any other usage. The small current evidence footprint is approximately 152 MB; at the published paid Object Storage rate of US$0.023/GB-month, storage alone is negligible at that scale. Actual future usage may be materially higher.

If the owner insists on a strictly $0/no-card deployment, the app can be deployed as a limited pilot on Free, but it must be labelled **best-effort pilot**, not dependable production. Monitor quotas and accept that Neon can suspend service when Free limits are exceeded.

Official references:
- https://neon.com/docs/introduction/plans
- https://neon.com/docs/introduction/usage-calculations
- https://neon.com/object-storage

---

## 4. Legacy Postgres and SeaweedFS handling

Do **not** delete or archive every file containing `postgres`, `database`, or `storage`. That would break the new system because Neon is still PostgreSQL and the application still needs SQLAlchemy, GeoAlchemy2, Alembic, database models, migrations, PostGIS and database tests.

### Keep permanently as application code

- `backend/app/db/` (connection layer, metadata, transactions and lock helpers; refactor the connection configuration only).
- `backend/app/models/`.
- `backend/migrations/` and the complete Alembic history.
- PostGIS/GeoAlchemy2 geometry logic and indexes.
- `backend/tests/` and test database isolation guards.
- Domain services and all business workflows.

### Refactor, not blindly archive

- Rename the current `backend/app/storage/seaweedfs_s3.py` to a provider-neutral name such as `s3_compatible_storage.py` or `object_storage.py`, because its actual implementation is a Boto3 S3-compatible adapter and Neon is also accessed through S3-compatible operations.
- Introduce explicit `STORAGE_PROVIDER=local_s3|neon_s3` configuration or equivalent, with production validation that refuses SeaweedFS fallback.
- Keep the production `uploads` bucket and credentials server-side.
- Make `create_bucket` an explicit provisioning command, not an implicit production startup action.
- Remove/branch the unsupported `put_bucket_acl` call in `scripts/verify_infra.py` for Neon.

### Retain as local-only development infrastructure

- Existing local PostGIS Docker service.
- Existing local SeaweedFS Docker service and isolated test storage.
- The USB test harness's ephemeral PostGIS/SeaweedFS services.
- The local `infrapulse_test` database and its fail-closed safety checks.

These components should not run in the deployed production service. Keep them available for offline development, automated tests, and emergency local reproduction until the hosted deployment passes all acceptance gates. After that, clearly label or move the local infrastructure files into a documented `local-dev`/archive area in a separate cleanup change. Do not mix broad file moves with the production cutover.

---

## 5. Ordered implementation and production rollout

### WP-0 — Production decisions and preflight

1. Confirm the latest Neon state read-only: branch list, PostgreSQL version, bucket name/access, storage endpoint, credential metadata, plan and usage.
2. Confirm only `production` is the active branch. The previously shown `child` branch URL is not to be reused.
3. Confirm the production database has no InfraPulse public schema/tables and `uploads` has no objects before schema bootstrap.
4. Confirm the no-data-import decision. Do not connect local `infrapulse` or SeaweedFS as a migration source.
5. Choose the backend domain and verify DNS control. Confirm whether the owner accepts Render paid compute and Neon Launch usage-based billing. No service should be upgraded or purchased silently.
6. Confirm no production secrets are committed, included in Docker build context, present in Vite variables, or written into Android assets.

**Exit gate:** configuration/hosting choices are explicit; no code or Neon mutation yet.

### WP-1 — Refactor configuration and storage adapter locally

1. Implement explicit `DB_PROVIDER` / `APP_ENV` mode selection, with strict hosted-mode validation.
2. Wire pooled `DATABASE_URL` for runtime and direct `DATABASE_URL_UNPOOLED` for Alembic/backup/admin.
3. Resolve the current `APP_DB_*` precedence issue without changing local Docker Compose behaviour.
4. Add bounded SQLAlchemy pool configuration, connection timeout and Neon TLS support.
5. Wire Neon `AWS_*` storage variables and `uploads` bucket to Boto3. Keep all credentials server-only.
6. Keep SigV4 and path-style addressing. Validate Boto3 checksum options.
7. Add explicit error classification for storage `403`, `503 SlowDown`, `402` and database `53000`; ensure Android draft recovery remains intact.
8. Add a fail-closed storage-test guard equivalent to the existing DB test guard so normal pytest runs cannot write to Neon production.
9. Add `/readyz` and keep `/health` as liveness.
10. Update `scripts/verify_infra.py` for Neon compatibility.
11. Keep the local `STORAGE_PROVIDER=local_s3` and `DB_PROVIDER=local` path fully functional.

**Exit gate:** unit tests pass; local Docker, local backend tests and USB harness remain isolated and operational.

### WP-2 — Disposable Neon rehearsal (short-lived, not final target)

1. Create a temporary child branch from `production` with a clearly named, short expiry.
2. Create a separate storage credential on that child branch; do not use a production credential for the rehearsal.
3. Bootstrap roles using the proposed owner/migrator/runtime separation.
4. Verify the direct connection, `CREATE EXTENSION IF NOT EXISTS postgis`, and `ENABLE ALWAYS TRIGGER` permissions.
5. Run the full Alembic chain to `b6fc47a92061` on the child branch.
6. Confirm all expected app tables, indexes, triggers and grants exist; confirm `neon_auth` was not changed.
7. Test `put_object`, `get_object`, `head_object`, `delete_object`, exact-byte round-trip, `ContentLength`, private bucket access and Boto3 checksum settings.
8. Run spatial, transaction-pool concurrency, evidence integrity, resubmission, RBAC-denial and failure-path tests against the child branch.
9. Delete the temporary branch and its test credential after capturing the report. Do not promote a child branch to production; the production branch remains the authority.

**Exit gate:** an auditable rehearsal report shows the production migration steps are understood and passed against the same Neon Postgres major version, extension version and S3 implementation.

### WP-3 — Production Neon bootstrap

This is the first step that mutates `production`; perform it only after WP-0 through WP-2 pass.

1. Reconfirm the production branch ID and database endpoint in Neon Console/CLI immediately before running commands.
2. Fetch a fresh direct connection string for the one-time bootstrap/migration process. Do not copy the old child pooled URL.
3. Create the required roles and memberships with the minimum permissions, based on the successful rehearsal.
4. Create/enable PostGIS 3.6.4 in `public` using the supported Neon method.
5. Run `alembic upgrade head` once using the direct migration connection. Do not run migrations automatically at every FastAPI startup.
6. Verify `alembic current == b6fc47a92061`, the expected application tables, all four spatial GiST indexes, append-only/immutability triggers, runtime grants and ownership.
7. Confirm `neon_auth` remains untouched and the `uploads` bucket remains private and empty.
8. Create/rotate the named production storage credential with both read and write scopes and a defined expiry.
9. Run minimal smoke tests using a dedicated synthetic project/work package created in production. Record test IDs and clean up only the test data through authorised application-level operations after sign-off; do not use broad `DROP SCHEMA`/truncate commands.

**Exit gate:** production database is migrated, runtime role can perform only the expected operations, spatial checks pass, and the private storage adapter works.

### WP-4 — Deploy FastAPI publicly

1. Deploy `infrastructure/docker/backend.Dockerfile` as a Render paid Web Service in Singapore.
2. Configure the app to listen on `0.0.0.0:$PORT`.
3. Inject production settings via Render environment variables/secrets. Do not upload a complete developer `.env` file or bake secrets into the container image.
4. Set `APP_ENV=production`, `DB_PROVIDER=neon`, `STORAGE_PROVIDER=neon_s3`, runtime pooled `DATABASE_URL`, direct migration URL only for controlled migration jobs, Neon `AWS_*` credentials, `S3_BUCKET=uploads`, JWT/cookie secrets, allowed origins and other existing required production settings.
5. Set `CORS_ORIGINS` to exact trusted origins only. Do not use wildcard origins with credentials.
6. Configure `/readyz` for HTTP health checking. Verify database connect/disconnect, object storage reachability and error reporting without exposing secret values.
7. Verify request body limit at least 12 MiB, upload timeout at least 90 seconds, temporary-file cleanup and memory use under concurrent image processing.
8. Keep a single API instance initially. Do not add a background worker for payments; the payment execution worker remains out of scope and payment provider remains disabled.
9. Confirm logs redact DSNs, access keys, bucket names, object keys and tokens.

**Exit gate:** the public API remains reachable without the developer PC, serves HTTPS, reports readiness, and does not depend on local containers or local file storage.

### WP-5 — Deploy frontend and configure the regular Android application

1. If the web portal is required, host the React/Vite SPA as a static site; otherwise the bundled React UI in the Capacitor APK remains self-contained.
2. Configure the domain strategy for the WebView origin and API origin. Prefer controlled sibling subdomains under a domain the owner controls, e.g. `field.<domain>` and `api.<domain>`, with exact CORS and refresh-cookie settings. Validate the actual Capacitor origin rather than relying only on a desktop browser.
3. Set the regular app API base URL to the real HTTPS `/api/v1` endpoint using the existing Android build configuration mechanism.
4. Rebuild/sync the regular `com.infrapulse.field` package. Do not ship the `.invalid` placeholder or local/USB endpoint.
5. Keep `com.infrapulse.field.usb` completely separate, with its isolated ephemeral services and no production credentials.
6. Build a signed release APK using the protected pilot signing key. Keep the signing key and password outside the repository and CI logs; preserve the same signing identity for future updates.

**Exit gate:** the release APK installs and works on a physical Android device against hosted FastAPI and Neon, with no developer PC or USB reverse tunnel involved.

### WP-6 — Independent backup and restore

Neon PITR restores PostgreSQL but does not roll back Neon Object Storage. Therefore database-only backup is insufficient for an evidence platform.

Implement:

- Encrypted `pg_dump -Fc` using the direct connection.
- An object copy of all referenced evidence objects to a separately controlled backup destination (not only another bucket within the same Neon project).
- A SHA-256 manifest linking `evidence_id`, `object_key`, `size_bytes` and `sha256` to backed-up bytes.
- Backup encryption key storage separate from the API and Neon storage credentials.
- Retention policy, backup freshness check and alert on failure.
- A restore drill to a disposable local/Neon environment, followed by random evidence download and checksum validation.

Use `rclone copy` for non-destructive initial copies where appropriate. Treat `rclone sync` as destructive: preview every sync with `--dry-run` and rehearse real deletion behaviour only on an isolated Neon branch.

**Exit gate:** one complete DB + objects + manifest restore drill passes before declaring production cutover complete.

### WP-7 — Production acceptance, go-live and legacy decommission

Run the complete critical workflow on the live deployment:

1. Login, refresh-token persistence and logout.
2. Project creation and role/membership enforcement.
3. Dynamic and Static Zone behaviour.
4. Reservation and conflict/dependency enforcement.
5. Field Engineer capture, upload, lost-response recovery, encrypted draft restore and receipt reconciliation.
6. Evidence checklist, submission freeze, SHA-256 verification and private Inspector preview.
7. Quality Inspector ACCEPTED and REWORK_REQUIRED; reason visibility after logout/re-login; resubmission lineage.
8. Audit history and cross-project/contractor RBAC denial.
9. AI disabled/default-safe behaviour.
10. Payment provider disabled/default-safe behaviour; no claim of money transfer or settlement.
11. Network interruption, app background/resume, cold start and API restart.
12. Verify no database/storage/Neon secrets in web assets or APK.
13. Verify local Docker tests and USB harness still run against their own isolated resources.

Only after the regular APK and live backend pass should the legacy runtime be decommissioned. Archive the local SeaweedFS deployment/configuration and document the local Postgres/SeaweedFS profile as development-only. Do not archive/remove the models, Alembic migrations, DB layer or test database isolation code.

---

## 6. Production environment contract

Example names only; never paste real values into source control or chat.

```dotenv
APP_ENV=production
DB_PROVIDER=neon
STORAGE_PROVIDER=neon_s3

# SQLAlchemy / psycopg runtime connection: pooled hostname + least-privilege user
DATABASE_URL=postgresql+psycopg://<runtime-user>:<password>@<endpoint>-pooler.<region>.aws.neon.tech/neondb?sslmode=require&channel_binding=require

# Controlled migrations/backups only: direct hostname + migration identity
DATABASE_URL_UNPOOLED=postgresql+psycopg://<migrator-user>:<password>@<endpoint>.<region>.aws.neon.tech/neondb?sslmode=require&channel_binding=require

# Neon Object Storage: backend-only environment variables
AWS_ENDPOINT_URL_S3=https://<production-branch-storage-endpoint>
AWS_ACCESS_KEY_ID=<Neon storage token id>
AWS_SECRET_ACCESS_KEY=<Neon S3 secret>
AWS_REGION=ap-southeast-1
S3_BUCKET=uploads
```

Additional existing FastAPI settings (JWT signing secret, cookie settings, CORS origins, AI flags, payment flags, SMTP if still required, etc.) must be inventoried and moved to the host secret store using exact names from the repository. This sample is not a complete `.env` template.

**Never:**

- Put `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `AWS_*`, `NEON_*`, `JWT_SECRET`, or other backend keys in `VITE_*` variables.
- Put Neon credentials into Capacitor configuration, Android resources, assets, source maps or APK.
- Use `neondb_owner` as the normal FastAPI user.
- Point pytest, USB harness, or local development storage tests at Neon `production`.
- Use Neon `production` credentials in temporary branches.
- Use the pooled endpoint for Alembic or `pg_dump`.
- Automatically run DDL migrations on every API process start.

---

## 7. Required repository deliverables

The implementation must create/update these durable artefacts:

1. `docs/deployment/NEON-PRODUCTION-DEPLOYMENT-PLAN-2026-12-28.md` — this plan, updated with actual implementation decisions.
2. `docs/deployment/NEON-PRODUCTION-IMPLEMENTATION-REPORT.md` — changed files, config contract, decisions, test evidence, deployment identifiers (no secrets), and cutover result.
3. `docs/deployment/NEON-PRODUCTION-OPERATIONS-RUNBOOK.md` — deploy, rollback, credential rotation, quota monitoring, backup/restore, incident steps.
4. `docs/deployment/NEON-PRODUCTION-ACCEPTANCE-TEST-REPORT.md` — live workflow and physical-device evidence.
5. An automated encrypted DB + object backup script and manifest verifier.
6. A Neon-specific integration smoke test that is opt-in and refuses to run unless an explicit production-safe or isolated-branch confirmation is present. Default tests must never mutate production.
7. An explicit storage provider abstraction with Neon as hosted provider and local S3-compatible storage retained for local tests.

Do not run Git commands or alter Git history; the repository owner manages Git independently.

---

## 8. Go-live acceptance criteria

A production launch is accepted only when all are true:

- [ ] Neon `production` branch verified immediately before bootstrap; old child URL discarded.
- [ ] No local rows/evidence copied; Neon platform-owned `neon_auth` objects left untouched.
- [ ] PostGIS 3.6.4 enabled and verified.
- [ ] Alembic reaches `b6fc47a92061`; expected InfraPulse schema objects, spatial indexes, triggers and grants verified.
- [ ] FastAPI runtime connects through pooled `DATABASE_URL` as `infrapulse_runtime` with TLS; no owner credentials in runtime.
- [ ] Alembic/backup uses direct `DATABASE_URL_UNPOOLED`.
- [ ] Private `uploads` bucket works through Boto3 SigV4/path-style with exact-byte round trip and SHA-256 validation.
- [ ] `PutBucketAcl` is not invoked against Neon.
- [ ] `402`, `53000`, `503 SlowDown`, invalid credential and network failure paths are classified correctly; encrypted Android drafts are retained until receipt confirmation.
- [ ] Full RBAC, reservation/conflict, Dynamic/Static Zone, dependencies, evidence, Inspector acceptance/rework, resubmission and audit workflows pass.
- [ ] Public HTTPS FastAPI endpoint works while the developer's PC is off.
- [ ] Regular signed `com.infrapulse.field` APK uses the real HTTPS endpoint and passes physical-device upload/recovery tests.
- [ ] No secrets in web assets or APK.
- [ ] Independent encrypted PostgreSQL + object backup and restore drill passes with SHA-256 manifest.
- [ ] Local Docker/test DB and USB test harness remain isolated and pass.
- [ ] AI and live payment execution remain disabled unless separately authorised and tested.

---

## 9. Explicit non-goals

- No import of the 28 local projects or 66 local evidence rows.
- No migration of Neon Auth into InfraPulse; keep FastAPI auth/RBAC authoritative.
- No Neon Realtime, Functions or AI Gateway dependency.
- No direct client-to-Neon DB or direct browser/Android-to-S3 flow.
- No change to work-zone conflict detection or infrastructure business rules as part of this infrastructure migration.
- No AI auto-acceptance, automatic Quality Inspector decision, payment-provider activation, escrow, bank transfer or settlement.
- No Play Store publishing requirement; the release target remains a signed APK distributed directly.
- No broad deletion of PostgreSQL code or Alembic history.

---

## 10. Research sources checked on 28 December 2026

### Neon

- Connection pooling: https://neon.com/docs/connect/connection-pooling
- Connection selection: https://neon.com/docs/connect/choose-connection
- PostgreSQL plans and quotas: https://neon.com/docs/introduction/plans
- Usage and cost calculations: https://neon.com/docs/introduction/usage-calculations
- Object Storage overview: https://neon.com/docs/storage/overview
- S3 compatibility matrix: https://neon.com/docs/storage/s3-compatibility
- Bucket access and branching: https://neon.com/docs/storage/buckets
- Object Storage credentials: https://neon.com/docs/storage/authentication
- PostGIS extension: https://neon.com/docs/extensions/postgis
- Extension catalogue: https://neon.com/docs/extensions/pg-extensions
- Branching: https://neon.com/docs/introduction/branching
- Branch expiry: https://neon.com/docs/guides/branch-expiration
- Instant restore: https://neon.com/docs/postgres/backup-restore/branch-restore
- rclone integration and destructive sync warnings: https://neon.com/docs/storage/rclone

### Render

- Web Services: https://render.com/docs/web-services
- Docker deployments: https://render.com/docs/docker
- Regions: https://render.com/docs/regions
- Health checks: https://render.com/docs/health-checks
- Custom domains and TLS: https://render.com/docs/custom-domains
- Environment variables and secrets: https://render.com/docs/configure-environment-variables
- Free-instance limitations: https://render.com/docs/free
- Pricing: https://render.com/pricing

### Alternative considered

- Koyeb instance sizes and limitations: https://www.koyeb.com/docs/reference/instances
- Koyeb pricing: https://www.koyeb.com/pricing

---

**Final recommendation:** execute WP-0 through WP-2, then perform the controlled bootstrap on Neon `production`, deploy FastAPI to a Singapore HTTPS host, rebuild the regular Android APK, and complete WP-6 backup/restore and WP-7 live acceptance. The result will remove the developer PC, local PostgreSQL and SeaweedFS from the production runtime path while preserving the local development/test environment and all InfraPulse business invariants.

---

## 11. Implementation Status Update (28 December 2026)

| Work Package | Status | Evidence Summary |
|---|---|---|
| WP-0 — Preflight & Inventory | **DONE** | Live Neon `production` (`br-rapid-bar-brw2ecyk`, PG 18.7, empty `public`, 9 `neon_auth` tables, empty private `uploads` bucket) reverified; full codebase reference audit completed. |
| WP-1 — Config & Storage Refactor | **DONE** | Added explicit `DB_PROVIDER=local|neon`, `STORAGE_PROVIDER=local_s3|neon_s3`, `DATABASE_URL_UNPOOLED`, pool tuning, `AWS_*` mapping, typed error taxonomy (`402`/`403`/`429`/`503`), `SQLSTATE 53000` handler, log redaction, `/readyz`, provider-aware `scripts/verify_infra.py`, and `backend/scripts/provision_neon_roles.py`. |
| WP-2 — Disposable Neon Branch Rehearsal | **DONE** | Created `rehearsal-wp2-20261228` (`br-super-frost-br8qu0gu`), validated pre/post role provisioning (fixed two PG 18 non-superuser bugs), full Alembic upgrade to `b6fc47a92061`, `alembic check`, `postgis 3.6.4`, 7 `ENABLE ALWAYS` triggers, pooled `pg_advisory_xact_lock`, live `boto3 1.44.18` checksum compatibility, anonymous `403`, and `neon_auth` isolation. Revoked temporary credential and deleted branch. |
| WP-3 — Clean Production Neon Bootstrap | **DONE** | Cleanly bootstrapped `production` (`br-rapid-bar-brw2ecyk`): roles (`infrapulse_owner`, `infrapulse_migrator`, `infrapulse_runtime`), `postgis 3.6.4`, Alembic `b6fc47a92061` (`alembic check` clean), 36 app tables (`ownership_transfers: 0`), 4 GiST indexes, 7 `ENABLE ALWAYS` triggers, zero fake/demo domain rows, `neon_auth` untouched (9 tables), private `uploads` bucket live-verified and empty (temp smoke credential revoked). |
| WP-4 — External FastAPI HTTPS Hosting | **BLOCKED (owner approval/billing)** | Added `render.yaml` Blueprint (Singapore, Docker, `/readyz`, `standard` plan comment) and updated `backend.Dockerfile` to bind `$PORT`. No external hosting CLI is installed and no paid compute/domain billing is authorized. |
| WP-5 — Regular Android Release (`com.infrapulse.field`) | **BLOCKED (depends on WP-4 HTTPS host & keystore)** | Asset secret scan clean (zero real secrets; `127.0.0.1` hits are benign secure-context/localhost-guard helpers), `android-config.test.cjs` 4/4 pass, `com.infrapulse.field` and `com.infrapulse.field.usb` verified distinct on connected device `RZCW61MB2DL`. |
| WP-6 — Paired Encrypted Backup & Restore | **DONE (drill verified on disposable branch)** | Implemented `scripts/backup_neon.py` and `scripts/restore_verify_neon.py` (`postgres:18-alpine` `pg_dump -Fc`/`pg_restore` + OpenSSL AES-256-CBC PBKDF2 + SHA-256 manifest); full drill passed on disposable branch including PostGIS SRID 4326 geometry round-trip and object checksum verification. |
| WP-7 — Live End-to-End Acceptance | **PENDING** | Blocked until external HTTPS FastAPI host (WP-4), production 90-day storage credential rotation, and signed `com.infrapulse.field` APK (WP-5) are completed. |

See companion reports:
- `docs/neon/INFRAPULSE_NEON_PRODUCTION_IMPLEMENTATION_REPORT.md`
- `docs/neon/INFRAPULSE_NEON_PRODUCTION_CONFIGURATION.md`
- `docs/neon/INFRAPULSE_NEON_DATABASE_AND_STORAGE_RUNBOOK.md`
- `docs/neon/INFRAPULSE_NEON_BACKUP_AND_RECOVERY_RUNBOOK.md`
- `docs/neon/INFRAPULSE_PRODUCTION_ANDROID_RELEASE_REPORT.md`
