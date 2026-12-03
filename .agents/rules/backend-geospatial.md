---
trigger: glob
globs: "backend/**/*.py, backend/migrations/**/*.py"
description: "Load for FastAPI backend, SQLAlchemy/GeoAlchemy2 persistence, PostGIS geometry, reservation conflict logic, RBAC, audit transactions, and Alembic migration work."
---

# Backend Geospatial & Transaction Rules

## Scope and source of truth

Follow `@docs/PRD.md` and `@docs/ARCHITECTURE.md`. Use the exact backend paths and contracts defined there. Phase mapping: Phase 1 / Week 1 establishes schema, auth and zones; Phase 2 / Week 2 implements reservations, conflicts and dependencies; Phase 3 / Week 3 adds evidence/inspection integration; Phase 4 / Week 4 hardens and verifies.

## Mandatory layering

Use the Priority 1 modular-monolith layout:
- `backend/app/api/v1/routers/`: HTTP routing, dependencies, request/response mapping and status codes only.
- `backend/app/services/`: business rules, state transitions, transaction orchestration and permissions.
- `backend/app/repositories/`: SQLAlchemy query and persistence operations only.
- `backend/app/models/`: SQLAlchemy models and relationships.
- `backend/app/schemas/`: Pydantic request/response DTOs.
- `backend/app/core/`: configuration, security, permissions and logging.
- `backend/app/db/`: engine, session and declarative base.
- `backend/app/vision/` and `backend/app/storage/`: isolated inference and object-storage adapters.

Do not put domain logic in routers or permission decisions in repositories. Do not let repositories decide whether a user is allowed to act. Avoid circular imports and cross-module direct table manipulation.

## PostGIS geometry contract

- Canonical work-zone and reservation geometry is `geometry(MultiPolygon, 4326)`.
- Convert acceptable Polygon GeoJSON to canonical MultiPolygon before persistence.
- Validate geometry server-side, including non-empty, expected type, SRID 4326 and `ST_IsValid`.
- Reject invalid geometry with structured HTTP 422 validation response; include stable error code such as `INVALID_GEOMETRY` and safe reason. Do not silently repair geometry without an explicit reviewed policy.
- Use PostGIS `ST_Intersects` for spatial conflict candidate checks. Boundary contact counts as intersection.
- Add/retain GiST indexes on `work_zones.geometry` and `reservations.reserved_geometry`. Do not wrap indexed geometry in transformations that prevent index use; normalise SRID before query.
- Keep indexes and constraints in Alembic migrations.

## Reservation conflict and transaction contract

A reservation conflicts only when all three dimensions hold:
1. `ST_Intersects(requested_geometry, existing_geometry)`;
2. UTC half-open interval overlap: `existing_start < requested_end AND requested_start < existing_end`;
3. `activity_compatibility.rule = INCOMPATIBLE`.

An unconfigured pair fails closed as `ACTIVITY_RULE_UNCONFIGURED`. Pair rules are symmetric. The initial activity codes are `ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, and `ROAD_RESTORATION`.

`POST /api/v1/reservations/check` is advisory only. `POST /api/v1/reservations` must revalidate and insert in one transaction:
- begin transaction;
- acquire the same project-scoped transaction advisory lock used by every reservation writer;
- validate project, zone state, geometry, time, compatibility and dependency constraints;
- query active reservations;
- insert reservation only when no conflict exists;
- insert associated `audit_events` row in the same transaction;
- commit, or roll back all database writes.

Never trust a prior preview result. Never add a reservation writer that bypasses the lock convention. Keep the transaction short.

## Backend-authoritative RBAC

Enforce permissions on every protected API operation using authenticated user, active status, `user_project_roles`, role, contractor ownership and assignment scope. The exact roles are:
- `PROJECT_ADMINISTRATOR`
- `CONTRACTOR_SUPERVISOR`
- `FIELD_ENGINEER`
- `QUALITY_INSPECTOR`

A Project Administrator configures projects but cannot record a human QA acceptance. Only Quality Inspector may create `human_decisions` with `ACCEPTED` or `REWORK_REQUIRED`. Contractor Supervisors are scoped to their contractor; Field Engineers to assigned work packages. UI hiding is not authorisation. Do not trust user/role/contractor/project IDs in request bodies as authority.

## UTC and audit requirements

- Persist timezone-aware timestamps in UTC. Reject naive timestamps at API boundaries.
- Use half-open intervals `[start, end)`.
- `audit_events` is append-only through application code. No update/delete repository methods or HTTP endpoints.
- Insert audit event atomically with the domain change where practical, especially reservation creation and inspection decisions.
- Record actor, role, action, entity, project, UTC timestamp, request ID and safe structured details.
- Never log secrets, passwords, access tokens, presigned URLs or raw image data.

## Alembic migration safety

- Review current model metadata and migration history before generating a revision.
- Generate one focused revision per cohesive schema change; inspect generated SQL and constraints manually.
- Include PostGIS extension, geometry types, SRID, GiST indexes, foreign keys, uniqueness and check constraints deliberately.
- Do not edit an already-applied migration to change live schema history; create a new forward migration.
- Test `upgrade` on a fresh database and from the previous revision. Test downgrade only where it is safe and non-destructive.
- Never use destructive downgrade, drop table/column, truncate, volume deletion or database reset without explicit owner approval.
- Preserve existing data and clearly report irreversible operations.
- Run backend verification: `python -m pytest backend/tests -q`, `python -m ruff check backend`, `python -m mypy backend/app`.

## Required tests

Test invalid/self-intersecting/empty geometry, SRID/type checks, boundary-touch intersection, adjacent non-overlapping UTC intervals, each conflict dimension, unconfigured activity pairs, concurrency with independent DB sessions, dependency cycles/readiness, every role/resource boundary, and atomic reservation-plus-audit rollback behaviour.
