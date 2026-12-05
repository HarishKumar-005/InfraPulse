# InfraPulse — Audit Immutability Security Hardening (Day 18.1)

**Milestone:** Phase 3 / Week 3 / Day 18.1 (Priority 0 Security Hardening)  
**PostgreSQL Version:** PostgreSQL 17.12 (`postgis/postgis:17-3.7`)  
**Alembic Revision:** `04cdab598373 (head)`

---

## 1. Runtime Application Database Role & Privilege Boundary

The running FastAPI backend (`infrapulse-backend` container and host CLI/session factory via `resolve_database_url()`) connects exclusively as **`infrapulse_runtime`**:

- **Role Attributes (`pg_roles`):** `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`, `NOINHERIT`.
- **Role Memberships (`pg_auth_members`):** None (zero memberships in `infrapulse_owner`, `infrapulse_migrator`, `infrapulse_test_admin`, or `pg_*` admin groups). `SET ROLE infrapulse_owner` and `SET ROLE infrapulse_migrator` fail with SQLSTATE `42501`.
- **Database & Schema Privileges:**
  - `CONNECT, TEMP` on `infrapulse`; `USAGE` only on schema `public` (`CREATE` revoked from `PUBLIC` and `infrapulse_runtime`).
- **Object Privileges in `infrapulse`:**
  - `public.audit_events`: **`SELECT, INSERT` only** (`UPDATE`, `DELETE`, `TRUNCATE`, `TRIGGER`, `REFERENCES` explicitly revoked from `PUBLIC` and `infrapulse_runtime`).
  - `public.alembic_version`: `SELECT` only.
  - Other 17 application domain tables: `SELECT, INSERT, UPDATE, DELETE` (`TRUNCATE`, `TRIGGER` denied).
  - PostGIS extension objects (`spatial_ref_sys`, `geometry_columns`, `geography_columns`): `SELECT` only (remain owned by cluster bootstrap admin, untouched).

---

## 2. Role, Schema Owner & Migration Principal Separation

| Role | Login | Attributes | Ownership / Scope | Used By |
|---|---|---|---|---|
| `infrapulse_owner` | `NOLOGIN` | `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`, `NOINHERIT` | Owns schema `public`, all 19 non-extension tables (`audit_events`, `alembic_version`, 17 domain tables), and `prevent_audit_events_*()` functions | Ownership anchor only (`SET LOCAL ROLE` by migrator) |
| `infrapulse_migrator` | `LOGIN` | `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`, `NOINHERIT` | `SET`-only membership (`INHERIT FALSE, SET TRUE, ADMIN FALSE`) in `infrapulse_owner` | Alembic migrations (`backend/migrations/env.py`) |
| `infrapulse_runtime` | `LOGIN` | `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`, `NOINHERIT` | Zero ownership, zero role memberships, `SELECT`/`INSERT` only on `audit_events` | FastAPI backend (`APP_DB_USER` / `APP_DB_PASSWORD`) |
| `infrapulse_test_admin` | `LOGIN` | `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS`, `NOINHERIT` | `CONNECT` denied on `infrapulse` dev DB (`REVOKE ALL ON DATABASE infrapulse FROM PUBLIC`); `CONNECT` + `SET` membership in `infrapulse_owner` strictly for disposable `infrapulse_test` cleanup | Isolated pytest teardown (`backend/tests/db_cleanup.py`) |
| `infrapulse_app` *(existing bootstrap)* | `LOGIN` | Cluster bootstrap superuser (`POSTGRES_USER`) | Owns cluster extensions (`postgis`, `postgis_topology`) and runs idempotent `backend/scripts/provision_db_roles.py` only | Postgres container bootstrap & operator provisioning (never passed to `backend` container) |

Docker Compose ([docker-compose.yml](../../docker-compose.yml)) removes `env_file: .env` from `backend:` and injects only `APP_DB_HOST`, `APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`, and `APP_DB_PASSWORD`. `POSTGRES_USER`, `POSTGRES_PASSWORD`, `MIGRATOR_DB_*`, `TEST_DB_NAME`, and `TEST_ADMIN_DB_*` are never passed into `infrapulse-backend` or Vite/frontend bundles.

---

## 3. Unconditional Audit Triggers & Defense-in-Depth ORM Guards

- **PostgreSQL Triggers (`04cdab598373`):**
  - `prevent_audit_events_mutation()`: Unconditionally raises SQLSTATE `42501` for both `UPDATE` and `DELETE` on `public.audit_events`.
  - `prevent_audit_events_truncate()`: Unconditionally raises SQLSTATE `42501` for `TRUNCATE` on `public.audit_events`.
  - Both triggers (`trg_audit_events_immutable` and `trg_audit_events_no_truncate`) are configured with `ENABLE ALWAYS TRIGGER` (`pg_trigger.tgenabled = 'A'`) so trigger execution does not rely on default `origin` mode, and `infrapulse_runtime` cannot set `session_replication_role = replica`.
- **SQLAlchemy ORM & Session Guards ([audit_event.py](../../backend/app/models/audit_event.py)):**
  - `before_update`, `before_delete`, and unconditional `Session` `do_orm_execute` bulk guards raise `AuditEventImmutableError` without consulting any `session.info` flag.

---

## 4. Why `infrapulse.allow_test_audit_cleanup` Was Removed

PostgreSQL treats unvalidated two-part configuration names (`<prefix>.<name>`) as arbitrary custom placeholder GUCs that any authenticated session role can set via `SET` or `SET LOCAL` without superuser privilege. Treating `current_setting('infrapulse.allow_test_audit_cleanup', true) = 'on'` (or an analogous `session.info` dict entry) inside trigger/ORM enforcement allowed any caller executing SQL as the DB role to bypass `DELETE` protection. Both the GUC branch and `session.info` branch were completely removed.

---

## 5. Isolated Test Database & Teardown Strategy

1. `backend/tests/conftest.py` configures `pytest_configure` to route all test connections (`APP_DB_NAME = TEST_DB_NAME`, i.e., `infrapulse_test`, never `infrapulse`) while still authenticating tests as the restricted **`infrapulse_runtime`** role.
2. Single-connection tests use `tx.rollback()` without touching triggers or committing rows.
3. Multi-thread concurrency tests remove all `allow_test_audit_cleanup` calls and delegate committed audit cleanup to `delete_test_audit_events(...)` in `backend/tests/db_cleanup.py`:
   - Connects via `TEST_ADMIN_DB_USER` / `TEST_ADMIN_DB_PASSWORD` exclusively to `TEST_DB_NAME` (`infrapulse_test`).
   - Fails closed (`RuntimeError`) in both Python and PostgreSQL (`SELECT current_database()`) unless `current_database() == expected_test_db`, `current_database() != POSTGRES_DB`, and the name ends with `_test`.
   - `infrapulse_test_admin` cannot connect to `infrapulse` dev DB at all (`FATAL: permission denied for database "infrapulse"`).
   - Scopes targeted cleanup inside a transaction (`SET LOCAL ROLE infrapulse_owner` -> `DISABLE TRIGGER` -> targeted `DELETE` -> `ENABLE ALWAYS TRIGGER`) and asserts `tgenabled = 'A'` on both triggers before commit.

---

## 6. Catalog & Adversarial Verification Summary

Executed directly inside the live `infrapulse-backend` Docker container (`current_database()='infrapulse'`, `current_user='infrapulse_runtime'`, `session_user='infrapulse_runtime'`) and in `backend/tests/test_audit_trail_and_inspection_history.py`:

| Operation Under `infrapulse_runtime` | Result |
|---|---|
| `SELECT` audit events | **SUCCEEDED** |
| `INSERT` audit event | **SUCCEEDED** |
| `UPDATE` existing audit event | **REJECTED (`42501`)** — row unchanged |
| `DELETE` existing audit event | **REJECTED (`42501`)** — row unchanged |
| `TRUNCATE TABLE public.audit_events` | **REJECTED (`42501`)** — row unchanged |
| `ALTER TABLE ... DISABLE TRIGGER` | **REJECTED (`42501`)** |
| `DROP TRIGGER` / replace trigger | **REJECTED (`42501`)** |
| `CREATE OR REPLACE FUNCTION prevent_audit_events_mutation()` | **REJECTED (`42501`)** |
| `SET ROLE infrapulse_owner` / `SET ROLE infrapulse_migrator` | **REJECTED (`42501`)** |
| `SET session_replication_role = replica` | **REJECTED (`42501`)** |
| `SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'; DELETE ...` | **REJECTED (`42501`)** — row unchanged |

---

## 7. Migration & Rollback Considerations

- Previously applied revisions `76d50998f444` and `d062b40339ab` remain unmodified.
- Additive revision `04cdab598373` upgrades `prevent_audit_events_mutation()` unconditionally, enforces `ENABLE ALWAYS TRIGGER` (`'A'`), and asserts least-privilege grants on `public.audit_events`.
- `downgrade()` intentionally reverts **only** trigger mode (`ENABLE TRIGGER` back to `'O'`) and refuses to restore the legacy GUC exception. Reverting beyond trigger mode requires an explicit DBA-reviewed SQL change.
- Verified on disposable `infrapulse_migration_test` (`d062b40339ab -> 04cdab598373 -> downgrade -1 -> upgrade head`, `check` clean, `tgenabled = 'A'`, zero GUC in `pg_proc`).

---

## 8. Remaining Limitations

1. **Local POC Environment-Variable Injection:** Passwords in local Compose are injected via `.env` / environment variables rather than Docker Swarm/file-mounted secrets or an external KMS. In production deployments, mount credentials via secret files (`*_FILE`) or workload identity.
2. **PostgreSQL Administrative Trust Boundary:** Application-level role separation prevents the FastAPI service (`infrapulse_runtime`) from altering `audit_events` or triggers, while cluster superusers / infrastructure administrators with host OS or `POSTGRES_USER` credentials retain administrative PostgreSQL control; this is not external cryptographic/WORM ledger storage.
3. **Bootstrap Provisioning Step:** PostgreSQL cluster roles and object ownership must be provisioned once via `backend/scripts/provision_db_roles.py` using bootstrap `POSTGRES_USER` credentials before switching `backend` to `APP_DB_USER`.
