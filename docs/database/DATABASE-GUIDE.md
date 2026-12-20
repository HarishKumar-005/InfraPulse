# InfraPulse — Database & Migration Guide

Back to [README](../../README.md) · Related: [Local Setup](../development/LOCAL-SETUP.md) · [Environment Configuration](../development/ENVIRONMENT-CONFIGURATION.md) · [API Reference](../api/API-REFERENCE.md)

This guide documents InfraPulse's actual PostgreSQL `17.5` + PostGIS `3.5` schema (`25` SQLAlchemy tables, `4` GiST indexes, `19` Alembic migrations ending at head `2d9ef637df79`), separated database roles, advisory locks, and safe maintenance workflows.

> Never publish actual database passwords or full connection strings. Always store credentials in Git-ignored `.env`.

---

## 1. Architecture & Separated Database Roles

InfraPulse separates database principals following least privilege (`backend/scripts/provision_db_roles.py`):

| Principal | Env Variables | Privileges | Used By |
|---|---|---|---|
| Cluster Bootstrap Admin | `POSTGRES_USER` / `POSTGRES_PASSWORD` | Superuser (container init & role provisioning script only) | `db` container init, `provision_db_roles.py` — **never passed to `backend`** |
| Non-login Schema Owner | `infrapulse_owner` (`NOLOGIN`) | Owns `public` schema objects & runs DDL via `SET LOCAL ROLE` | Assumed transiently inside `migrations/env.py` |
| Migrator Login | `MIGRATOR_DB_USER` / `MIGRATOR_DB_PASSWORD` | `NOSUPERUSER`, `NOINHERIT`, member of `infrapulse_owner` | Alembic migrations (`upgrade`, `check`, `revision`) |
| Runtime Login | `APP_DB_USER` / `APP_DB_PASSWORD` | `NOSUPERUSER`, `NOINHERIT`; DML on app tables; **`SELECT` + `INSERT` only on `audit_events`** | FastAPI runtime (`backend`), `app.cli` |
| Test Admin Login | `TEST_ADMIN_DB_USER` / `TEST_ADMIN_DB_PASSWORD` | Scoped to disposable `*_test` DBs (enforced via `current_database()`) | `backend/tests/db_cleanup.py` — **never passed to `backend`** |

Runtime URL resolution lives in `backend/app/db/session.py` (`resolve_database_url()`): inside Docker Compose, `APP_DB_HOST=db` resolves over container DNS; on host runs (`pytest`, CLI), hostname `db` automatically falls back to `localhost`.

---

## 2. Entity Relationship Overview (`25` Tables)

```mermaid
erDiagram
    users ||--o{ auth_refresh_sessions : "rotates"
    users ||--o{ user_platform_roles : "holds"
    platform_roles ||--o{ user_platform_roles : "defines"
    users ||--o{ user_project_roles : "member"
    roles ||--o{ user_project_roles : "defines"
    projects ||--o{ user_project_roles : "scopes"
    contractors ||--o{ project_contractors : "joins"
    projects ||--o{ project_contractors : "has"
    contractors ||--o{ user_project_roles : "scopes CS/FE"
    projects ||--o{ project_invitations : "invites PA"

    projects ||--o{ work_zones : "dynamic zones"
    projects ||--o{ static_zones : "immutable zones"
    projects ||--o{ activity_types : "catalog"
    activity_types ||--o{ activity_compatibility : "symmetric rules"
    activity_types ||--o{ evidence_requirements : "checklist"

    projects ||--o{ work_packages : "owns"
    work_zones ||--o{ work_packages : "assigned dynamic"
    static_zones ||--o{ work_packages : "assigned static"
    work_packages ||--o{ reservations : "reserves 3D slot"
    work_packages ||--o{ task_dependencies : "predecessor/successor"

    work_packages ||--o{ evidence_submissions : "cycles"
    evidence_submissions ||--o{ evidence : "items"
    evidence ||--o{ evidence_locations : "provenance point"
    evidence ||--o{ evidence_geofence_checks : "advisory checks"
    evidence ||--o{ ai_findings : "advisory runs"
    evidence_submissions ||--o{ human_decisions : "QI verdict"
    projects ||--o{ audit_events : "insert-only log"
```

### Complete Table Inventory (Verified from `Base.metadata.tables`)

| Group | Table | Key Columns / Notes |
|---|---|---|
| **Identity & Auth** | `users` | Email (lower unique index), Argon2id hash, `token_version` |
| | `auth_refresh_sessions` | Rotating refresh token hashes, `replaced_by_id` chain |
| | `platform_roles`, `user_platform_roles` | `PLATFORM_ADMINISTRATOR` installation-wide role |
| | `roles`, `user_project_roles` | 4 project roles, lifecycle columns, single active role constraint |
| | `project_invitations` | Single-use `PENDING`/`ACCEPTED`/`REVOKED`/`EXPIRED` PA invitations |
| **Projects & Orgs** | `projects` | `status` (`ACTIVE`/`ARCHIVED`), `zone_mode` (`DYNAMIC`/`STATIC`) |
| | `contractors`, `project_contractors` | Global contractor records + project association links |
| **Geospatial Zones** | `work_zones` | Dynamic `MultiPolygon` (SRID 4326), `DRAFT`/`ACTIVE`/`SUSPENDED`/`ARCHIVED` |
| | `static_zones` | Boundary-immutable `MultiPolygon` (SRID 4326), activation toggle |
| **Coordination** | `activity_types` | Standard/project activity catalogue |
| | `activity_compatibility` | Symmetric `COMPATIBLE` / `INCOMPATIBLE` pair rules |
| | `work_packages` | 11 statuses (`DRAFT`…`ACCEPTED`/`CANCELLED`), `assigned_zone_mode` |
| | `reservations` | `reserved_geometry` (SRID 4326), half-open UTC interval, `CONFIRMED`/`CANCELLED` |
| | `task_dependencies` | Directed `predecessor_work_package_id` → `successor_work_package_id` |
| **Evidence & QA** | `evidence_requirements` | Global baseline & project-specific mandatory checklist overrides |
| | `evidence_submissions` | Versioned cycles (`DRAFT`/`SUBMITTED`/`SUPERSEDED`), `supersedes_submission_id` |
| | `evidence` | Private SeaweedFS `object_key`, MIME, size, dimensions, **SHA-256 checksum** |
| | `evidence_locations` | Optional `location_point` (SRID 4326), `capture_method`, `location_status`, `location_provenance` |
| | `evidence_geofence_checks` | Advisory `WITHIN_ZONE`/`OUTSIDE_ZONE`/`BOUNDARY_UNCERTAIN`/`LOW_ACCURACY`/etc. |
| | `ai_findings` | 22 cols; advisory runs, `criterion_findings_json` (JSONB), `routing_metadata_json` (nullable JSONB) |
| | `human_decisions` | Binding `ACCEPTED` / `REWORK_REQUIRED` linked to `submission_id` & `inspector_id` |
| **Audit** | `audit_events` | Insert-only log with UTC `occurred_at`, actor, role, entity, `request_id`, trigger-protected against `UPDATE`/`DELETE`/`TRUNCATE` |

---

## 3. Spatial Data, GiST Indexes & Advisory Locks

- **CRS:** All persisted geometries use **SRID 4326** (WGS 84 lon/lat).
- **4 Verified PostGIS GiST Indexes:**
  1. `work_zones.ix_work_zones_geometry_gist`
  2. `static_zones.ix_static_zones_geometry_gist`
  3. `reservations.ix_reservations_geometry_gist`
  4. `evidence_locations.ix_evidence_locations_point_gist`
- **PostGIS extension tables protected in `migrations/env.py`:** `spatial_ref_sys`, `geometry_columns`, `geography_columns`, `topology`, `layer` are excluded from Alembic autogenerate diffs.
- **Transaction-scoped advisory locks (`backend/app/db/locks.py`):**
  Canonical acquisition order prevents deadlocks across subsystems:
  `1000` (Platform Admin) → `1001` (Membership) → `1002` (Contractor) → `1003` (Work Zone) → `1004` (Activity Compatibility) → `1005` (Evidence Requirement) → `2001` (Reservation) → `2002` (Dependency) → `2003` (AI Screening).

---

## 4. Evidence Storage, Integrity & Audit Immutability

- **Object storage separation:** Raw JPEG/PNG bytes live exclusively in private SeaweedFS bucket `infrapulse-evidence`. PostgreSQL stores only `object_key`, metadata, and **SHA-256** digest.
- **Tamper detection:** `GET /api/v1/projects/{project_id}/evidence/{evidence_id}/content` recomputes SHA-256 against the persisted hash before streaming bytes.
- **Audit immutability:** Database triggers block `UPDATE`, `DELETE`, and `TRUNCATE` on `audit_events` (hardened by revisions `76d50998f444`, `d062b40339ab`, and `04cdab598373`; see [AUDIT_IMMUTABILITY_HARDENING.md](../security/AUDIT_IMMUTABILITY_HARDENING.md)).

---

## 5. Complete Alembic Migration Chain (`19` Revisions)

**Current head:** `2d9ef637df79` (verified in both migration scripts and live `infrapulse` DB `alembic_version`).

| Order | Revision | Parent | Description |
|---:|---|---|---|
| 1 | `d0cbec7f6c49` | `None` | `initial_schema_and_reference_data` |
| 2 | `8e26a8724235` | `d0cbec7f6c49` | `add_user_token_version_and_lower_email_index` |
| 3 | `ab699431e63d` | `8e26a8724235` | `add_user_project_role_lifecycle_columns` |
| 4 | `d1513d272205` | `ab699431e63d` | `add_project_contractors_and_single_active_role` |
| 5 | `1f1051d46786` | `d1513d272205` | `add_human_decision_submission_and_evidence_refs` |
| 6 | `25bf27307a0e` | `1f1051d46786` | `add_submission_lineage_and_single_draft_index` |
| 7 | `76d50998f444` | `25bf27307a0e` | `add_audit_events_immutability_trigger_and_index` |
| 8 | `d062b40339ab` | `76d50998f444` | `add_audit_events_truncate_trigger` |
| 9 | `04cdab598373` | `d062b40339ab` | `harden_audit_immutability_and_enable_always` |
| 10 | `f9273ecd87a9` | `04cdab598373` | `add_project_checklist_admin_and_snapshots` |
| 11 | `8aeb8bf02078` | `f9273ecd87a9` | `add_platform_roles_and_project_invitations` |
| 12 | `acb0602c15f1` | `8aeb8bf02078` | `add_evidence_locations_table` |
| 13 | `1d3d5454f0cd` | `acb0602c15f1` | `add_evidence_geofence_checks_table` |
| 14 | `af4297707628` | `1d3d5454f0cd` | `evolve_ai_findings_provider_independent_columns` |
| 15 | `d707e4385b03` | `af4297707628` | `make ai_findings model_version nullable` |
| 16 | `c52b2853da27` | `d707e4385b03` | `add_dual_mode_zone_management` |
| 17 | `51a6456075ac` | `c52b2853da27` | `add_auth_refresh_sessions` |
| 18 | `4434a4cb32d8` | `51a6456075ac` | `grant_runtime_auth_refresh_sessions` |
| 19 | `2d9ef637df79` | `4434a4cb32d8` | `add_ai_finding_routing_metadata_json` *(nullable JSONB)* |

> **Rule:** Never edit previously applied migrations. Always inspect autogenerated SQL before applying.

---

## 6. Common Migration & Initialization Commands

Run from repository root using `backend/.venv/Scripts/python.exe` (or `backend/.venv/bin/python` on Linux/macOS):

```powershell
# 1. Start PostgreSQL/PostGIS and provision roles idempotently
docker compose up -d db
$env:PYTHONPATH='backend'; backend/.venv/Scripts/python.exe backend/scripts/provision_db_roles.py

# 2. Apply migrations (uses MIGRATOR_DB_* automatically)
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head

# 3. Check current revision and detect schema drift against SQLAlchemy models
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini heads
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check

# 4. Generate a new migration (only when modifying ORM models)
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini revision --autogenerate -m "describe_change"
```

**Demo seeding:** See [LOCAL-SETUP.md §3](../development/LOCAL-SETUP.md#3-provisioning-accounts--sample-data-cli) for `seed-demo` and `seed-demo-platform-admin` (strictly guarded by `APP_ENV=development` and `DEMO_SEED_ENABLED=true`).

---

## 7. Safe Development Backup & Restore (PostgreSQL Custom Format)

*Commands below use container `infrapulse-db`; substitute your local `POSTGRES_USER` and `POSTGRES_DB` values from `.env` (not verified by running a restore against dev data to avoid touching live records):*

```powershell
# Backup (read-only dump to local file outside Git)
docker exec -t infrapulse-db pg_dump -U <POSTGRES_USER> -d <POSTGRES_DB> -Fc -f /tmp/infrapulse_backup.dump
docker cp infrapulse-db:/tmp/infrapulse_backup.dump ./infrapulse_backup.dump

# Restore ONLY into a fresh disposable database (never overwrite dev DB blindly)
docker exec -i infrapulse-db pg_restore -U <POSTGRES_USER> -d <TARGET_DISPOSABLE_DB> --no-owner --role=infrapulse_owner < ./infrapulse_backup.dump
```

---

## 8. Migration Rules & Troubleshooting

- **Forward-only dev DB:** Keep `infrapulse` forward-only. Run `upgrade → downgrade → upgrade` round-trip tests **only** on a disposable database (`infrapulse_migration_test`).
- **Missing grants after a new table migration:** Run `provision_db_roles.py` again (idempotent) or include explicit `GRANT` statements in the migration for `APP_DB_USER`.
- **Autogenerate mentions `spatial_ref_sys`:** Do not drop it — `migrations/env.py` excludes PostGIS extension tables via `include_object`. Inspect every generated migration before running `upgrade head`.
- **Permission denied on `upgrade head`:** Ensure `.env` defines `MIGRATOR_DB_USER` and `MIGRATOR_DB_PASSWORD`; `migrations/env.py` falls back to `APP_DB_USER` only when `MIGRATOR_DB_*` are absent, and `APP_DB_USER` intentionally lacks DDL privileges.
