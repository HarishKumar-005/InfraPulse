---
name: postgis-migration
description: Guides safe Alembic schema changes for InfraPulse PostgreSQL and PostGIS, including SRID 4326 geometry, GiST indexes, spatial validation and migration verification. Don't use for ordinary application features or frontend-only changes.
---

# InfraPulse PostGIS Migration Skill

## Purpose and phase context

Use this skill when changing SQLAlchemy/GeoAlchemy2 models, PostGIS geometry, indexes, constraints or Alembic revisions.

- **Phase 1 — Week 1:** establish PostGIS, core schema, geometry columns and indexes.
- **Phase 2 — Week 2:** evolve reservation/dependency schema and spatial conflict query support.
- **Phase 3 — Week 3:** evidence/inspection persistence changes only when required by PRD.
- **Phase 4 — Week 4:** verify schema integrity and prepare a reproducible release.

Source of truth: `@docs/PRD.md`, `@docs/ARCHITECTURE.md`, and `@AGENTS.md`. The Priority 1 migration directory is `backend/migrations/`. Do not create a new root-level `alembic/` directory or move migrations without approval.

## 1. Inspect before changing

1. Inspect `git status --short`, `git diff`, and `git diff --cached`. Preserve unrelated user changes.
2. Inspect SQLAlchemy models under `backend/app/models/`, DB setup under `backend/app/db/`, current files in `backend/migrations/`, and the repository's Alembic configuration.
3. Confirm the configured Alembic `script_location` resolves to `backend/migrations/` when invoked from the backend working directory.
4. Confirm PostGIS is enabled in the target database and note the current revision (`backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current`, `heads`, `check`).
5. Read `references/spatial-index-patterns.md` before implementing geometry columns, indexes or spatial predicates.
6. State the exact phase/week, proposed model/schema delta, expected data impact, affected migrations and test plan. Wait for owner approval before destructive or broad schema changes.

## 2. Migration decision tree

```text
Does the change add a new table/nullable field/index/constraint
without removing or changing the meaning of existing data?
|
+-- YES --> ADDITIVE
|           - Add table or nullable column.
|           - Add index/constraint in a compatible migration.
|           - Deploy code that can read old + new shape if rollout overlap exists.
|           - Backfill only through an explicit, bounded and restartable step.
|           - Validate counts, nullability, SRID and indexes.
|           - Make a later migration enforce NOT NULL/tightened constraints
|             only after validation.
|
+-- NO --> Does it rename, drop, narrow, reinterpret or replace stored data?
            |
            +-- YES --> EXPAND-AND-CONTRACT (destructive-risk path)
                        A. EXPAND: add replacement field/table/index; preserve old.
                        B. COMPATIBILITY: deploy code that reads/writes safely
                           across both representations if needed.
                        C. BACKFILL: migrate data in a bounded, observable,
                           restartable operation; compare counts/checksums.
                        D. VERIFY: prove new representation is complete and used.
                        E. CONTRACT: remove old structure only in a later,
                           separately approved migration.
                        Never combine expand, backfill and destructive contract
                        in one unreviewed migration.
```

If data loss is possible, if a column/table is dropped, or if geometry is transformed/reinterpreted, treat it as destructive. Ask before applying it. Do not infer that a change is safe just because Alembic autogenerate proposes it.

## 3. Model and migration implementation

1. Update the relevant SQLAlchemy model in `backend/app/models/` using the exact table and column names from `@docs/ARCHITECTURE.md`.
2. Use GeoAlchemy2 geometry with SRID 4326 and canonical `MULTIPOLYGON` for `work_zones.geometry` and `reservations.reserved_geometry`.
3. Preserve `ai_findings`, `human_decisions`, and `audit_events` as separate tables.
4. Generate a focused revision using the repository's configured Alembic command. Do not assume a config filename that is not present.
5. Inspect every generated operation. Confirm that only intended tables, columns, constraints and indexes are touched.
6. Make PostGIS extension setup explicit and idempotent where required. Do not attempt to recreate extension-owned objects manually.
7. Add geometry validity, SRID and time-window constraints where they can be enforced safely by the database; retain service-level checks for domain graph rules.
8. Ensure the geometry GiST indexes exist on `work_zones.geometry` and `reservations.reserved_geometry`.

### Critical `spatial_ref_sys` protection

Alembic autogenerate can produce noise around PostGIS-managed objects. Inspect the revision for any `DROP TABLE spatial_ref_sys`, `drop_table("spatial_ref_sys")`, or equivalent operation. Remove accidental operations against `spatial_ref_sys` and other extension-owned objects. Never drop `spatial_ref_sys` to make a migration pass. If an extension ownership or version issue appears, stop and diagnose it rather than editing PostGIS system objects.

## 4. Mandatory migration checks

Before applying:
- Confirm the database target is the intended local/disposable environment.
- Inspect generated SQL (`alembic upgrade head --sql` where supported by the configured setup) or review the revision operations.
- Confirm no accidental drop/rename, no `spatial_ref_sys` operation, correct SRID 4326 and GiST index DDL.
- Confirm the migration is reversible only where downgrade is genuinely safe.

After applying, verify with SQL:
- PostGIS extension is present.
- `work_zones.geometry` and `reservations.reserved_geometry` have SRID 4326 and MultiPolygon type.
- Both named GiST indexes exist.
- Existing rows remain valid and row counts match expected values.
- `ST_IsValid` returns true for every stored geometry.

## 5. Upgrade/downgrade round-trip

Run the round-trip **only against a disposable database (`infrapulse_migration_test`) with no user data**. Never downgrade the shared `infrapulse` development database, demo database, or production database.

From repository root using the repository's configured Alembic config (`-c backend/alembic.ini`):

```powershell
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini downgrade -1
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
```

If the actual Alembic config requires `-c <config-path>`, use the discovered config path and explain it in the report. Do not create or guess an `alembic.ini` file to satisfy these commands. Capture output and confirm the final revision is the expected head.

## 6. Spatial and backend tests

Run focused spatial tests first, then the full backend suite:

```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests -q -k "spatial or geometry or reservation"
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
```

The focused selection may match no tests in an early bootstrap repository; report that explicitly and run the full suite. Never change or weaken assertions to obtain a pass.

Required cases:
- empty, invalid/self-intersecting and unsupported geometry;
- SRID mismatch and Polygon-to-MultiPolygon canonicalisation;
- `ST_IsValid` and boundary-touch `ST_Intersects`;
- half-open UTC interval adjacency and overlap;
- GiST index presence and index-aware conflict query;
- transaction/advisory lock behaviour for concurrent reservation attempts;
- reservation plus `audit_events` atomicity and rollback;
- upgrade on fresh DB and the disposable upgrade → downgrade → upgrade round-trip.

## 7. Completion report

Return:
- Phase and week.
- Migration revision ID and parent revision.
- Tables/columns/indexes/constraints changed.
- Whether change was additive or expand-and-contract.
- Confirmation that no `spatial_ref_sys` drop is present.
- Database target used for round-trip.
- Exact commands and actual results.
- Spatial test count/pass/fail/skip.
- Data-loss or downgrade caveats.
- Any owner approval still required.

Do not report a migration as safe or complete based only on successful autogeneration.
