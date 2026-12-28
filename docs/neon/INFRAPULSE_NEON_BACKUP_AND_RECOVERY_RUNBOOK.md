# InfraPulse — Paired Backup & Recovery Runbook

## 1. Why Database-Only Backups Are Insufficient

Neon Instant Restore / PITR rewinds **PostgreSQL (`public` + `neon_auth`) only**. It does **NOT** roll back Neon Object Storage (`uploads`). Therefore, InfraPulse maintains a **paired encrypted backup** combining:

1. Logical PostgreSQL 18 dump (`pg_dump -Fc --no-owner --no-acl`) via direct `DATABASE_URL_UNPOOLED` (never `-pooler`).
2. Independent archive of all `STORED` evidence objects from private `uploads` (prefer a dedicated read-only credential).
3. `manifest-<UTC>.json` linking `alembic_version`, encrypted/plaintext dump SHA-256, archive SHA-256, and per-object `(evidence_id, object_key, size_bytes, sha256)`.
4. OpenSSL **AES-256-CBC PBKDF2 (200,000 iterations, salted)** encryption with `BACKUP_ENCRYPTION_KEY` stored separately from Neon/hosting credentials and never committed to source control.

## 2. Creating a Paired Backup

Run outside production API runtime using direct unpooled connection and Docker `postgres:18-alpine` (if host lacks PG 18 `pg_dump`):

```powershell
$env:DATABASE_URL_UNPOOLED = "<direct-neon-url-no-pooler>"
$env:BACKUP_ENCRYPTION_KEY = "<>=24-char-random-passphrase-from-vault>"
$env:AWS_ENDPOINT_URL_S3   = "https://br-rapid-bar-brw2ecyk.storage.c-6.ap-southeast-1.aws.neon.tech"
$env:AWS_REGION            = "ap-southeast-1"
$env:AWS_ACCESS_KEY_ID     = "<read-only-storage-key>"
$env:AWS_SECRET_ACCESS_KEY = "<read-only-storage-secret>"
$env:S3_BUCKET             = "uploads"

backend/.venv/Scripts/python.exe scripts/backup_neon.py `
  --output-dir backups/prod-manual `
  --branch-label production `
  --use-docker-pg
```

> **Note on Neon Free plan egress:** Every object backup downloads all `STORED` evidence bytes once (~2.42 MB average/photo in prior dev baseline). Budget backups appropriately against the 5 GB/month shared public transfer cap, or upgrade to Neon Launch (500 GB/month included).

Copy the resulting encrypted `.dump.enc`, `.tar.gz.enc`, and `manifest-*.json` to off-provider encrypted storage (never only a second bucket in the same Neon project).

## 3. Verifying & Restoring Into an Isolated Target

`scripts/restore_verify_neon.py` **fails closed** against any `*.neon.tech` target unless `--allow-disposable-neon-target` is explicitly supplied, and **always rejects `-pooler` hostnames**.

```powershell
$env:BACKUP_ENCRYPTION_KEY       = "<passphrase-from-vault>"
$env:RESTORE_TARGET_DATABASE_URL = "<isolated-pg18-direct-target-url>"

backend/.venv/Scripts/python.exe scripts/restore_verify_neon.py `
  --manifest backups/prod-manual/manifest-<UTC>.json `
  --use-docker-pg
```

## 4. Verified Drill Evidence (28 December 2026)

Executed end-to-end on disposable branch `rehearsal-wp2-20261228` (`br-super-frost-br8qu0gu`, deleted after drill):

- Seeded 1 synthetic FK-valid project → zone (SRID 4326 polygon) → work package → submission → `STORED` evidence row + matching `16,416`-byte S3 object.
- `scripts/backup_neon.py --use-docker-pg`: **PASS** (`docker_postgres_18_alpine`, `alembic_version=b6fc47a92061`, `db_encrypted_bytes=224352`, `objects_backed_up=1`, `objects_plaintext_bytes=16416`).
- `scripts/restore_verify_neon.py --allow-disposable-neon-target --use-docker-pg` against fresh `infrapulse_restore_drill` DB: **PASS** (`status=verified`, `objects_verified=1`, `db_evidence_rows_matched=1`, restored PostGIS geometry `srid=4326`, `is_valid=true`).
- Post-drill cleanup: dropped `infrapulse_restore_drill`, deleted synthetic S3 probe, deleted scratch backup files, revoked temp credential, and deleted disposable Neon branch.
