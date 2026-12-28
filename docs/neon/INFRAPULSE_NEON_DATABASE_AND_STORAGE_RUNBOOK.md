# InfraPulse — Neon Database & Object Storage Operations Runbook

## 1. Everyday Commands (Safe, Non-Secret)

```powershell
# Inspect Neon branches & buckets
neon branches list --project-id round-glade-63377734 -o json
neon bucket list --project-id round-glade-63377734 --branch production -o json

# Inspect DB health via Neon CLI
neon inspect db table-sizes --project-id round-glade-63377734 --branch production
neon inspect db locks --project-id round-glade-63377734 --branch production
neon inspect db long-running-queries --project-id round-glade-63377734 --branch production

# Verify hosted readiness
curl.exe -i https://<api-host>/readyz
```

## 2. Running Future Schema Migrations Safely

1. Create a short-lived child branch from `production` (`--expires-at` set to a few hours ahead).
2. Rehearse `alembic upgrade head`, `provision_neon_roles.py --phase post-migrate`, and `neon_smoke_test.py --disposable-branch` against that child branch (NEVER use `-pooler`!).
3. Delete the child branch and revoke any temporary rehearsal credential.
4. For `production`, export `DB_PROVIDER=neon` and direct `DATABASE_URL_UNPOOLED` (`infrapulse_migrator`, NO `-pooler`), then run:
   ```powershell
   backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
   backend/.venv/Scripts/python.exe backend/scripts/provision_neon_roles.py --phase post-migrate
   backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
   ```
   *(Never run migrations automatically on FastAPI startup.)*

## 3. Credential Rotation (Every 90 Days)

### Storage Credential (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`)
1. In Neon Console or CLI (`production` branch), issue a new credential scoped ONLY to `storage:read` and `storage:write` with a 90-day expiry.
2. Update `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in the FastAPI host secret store and restart/redeploy.
3. Verify `GET /readyz` returns `200` (`"storage": "ok"`) and execute one authenticated evidence upload/download check.
4. Revoke the superseded storage credential.

### PostgreSQL Role Password (`infrapulse_runtime` / `infrapulse_migrator`)
1. Run `provision_neon_roles.py --phase pre-migrate` with `NEON_OWNER_DATABASE_URL` (direct) and freshly generated 48-char hex passwords in `NEON_MIGRATOR_PASSWORD` / `NEON_RUNTIME_PASSWORD`.
2. Update `DATABASE_URL` (and `DATABASE_URL_UNPOOLED` in operator vault) and redeploy FastAPI.
3. Confirm `GET /readyz` returns `200` (`"database": "ok"`).

## 4. Incident Response & Error Classification

| Code / Status | Root Cause | App Behavior | Operator Action |
|---|---|---|---|
| `503 STORAGE_QUOTA_EXCEEDED` (`HTTP 402`) | Neon Free 5 GB/mo shared public egress or storage quota exceeded | Zero retry loop; Android encrypted draft retained | Check Neon Console Usage/Billing; upgrade to Launch or wait for monthly reset |
| `503 DATABASE_QUOTA_EXCEEDED` (`SQLSTATE 53000`) | Neon Free 100 CU-hrs/mo or shared egress quota exhausted | Zero retry loop; recoverable error envelope | Check Neon Console Compute/Usage; upgrade to Launch or wait for monthly reset |
| `503 STORAGE_THROTTLED` (`429` / `503 SlowDown`) | Transient S3 throttling | Bounded 3-attempt exponential backoff with jitter | Monitor Neon logs (`neon logs query --branch production --source storage --since 1h`) |
| `503 STORAGE_AUTH_FAILED` (`HTTP 403`) | Expired/revoked/wrong-branch storage credential | Zero retry; safe error returned | Rotate credential per Section 3 |
| `502 EVIDENCE_OBJECT_MISSING` | Object deleted or missing outside DB transaction | Blocks submission & download; never treats as clean | Run orphan/integrity reconciliation against latest backup manifest |
| `409 EVIDENCE_CHECKSUM_MISMATCH` | Stored bytes SHA-256 differs from `evidence.sha256` | Blocks download & submission | Investigate tampering/corruption; restore object from encrypted backup archive |

## 5. Neon Storage Notes & Operational Guardrails

- **Do NOT call `PutBucketAcl` / `PutBucketPolicy`** against Neon (unsupported; returns `501`). `scripts/verify_infra.py` already skips ACL writes when `STORAGE_PROVIDER=neon_s3`.
- **Never compare S3 `ETag` with `evidence.sha256`** — confirmed `ETag != SHA-256` live on Neon Object Storage.
- **Default Bucket CORS:** Live `GetBucketCors` on `uploads` returned `AllowedOrigins: ["*"]` and `AllowedMethods: ["GET", "PUT", "POST", "HEAD", "DELETE"]`. Private access still enforces HTTP `403`, and InfraPulse performs zero browser-direct uploads. Tighten CORS XML later if desired.
- **Egress awareness:** `submit_for_inspection()` re-downloads draft images to verify SHA-256 (retained integrity invariant). On Neon Free (5 GB/mo shared), monitor transfer closely if >5–8 active field engineers upload multi-MB photos daily.

## 6. Local Development & USB Harness Isolation

- Local Docker Compose (`docker-compose.yml`) hardcodes `APP_DB_HOST: db` and `S3_ENDPOINT_URL: http://seaweedfs:8333` — immune to host `.env` Neon vars.
- Default `pytest` (`backend/tests/conftest.py`) forces `DB_PROVIDER=local` + `STORAGE_PROVIDER=local_s3`, strips `AWS_*`/`DATABASE_URL*`, and fails closed if any `*.neon.tech` endpoint appears.
- `com.infrapulse.field.usb` remains completely isolated from `com.infrapulse.field` and Neon `production`.
