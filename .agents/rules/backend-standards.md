---
trigger: glob
globs: "backend/**/*.py, backend/migrations/**/*.py"
description: "Load for FastAPI backend modules, SQLAlchemy/PostGIS persistence, RBAC/project isolation, advisory locking, audit transactions, API errors, and Alembic migrations."
---

# Backend Architecture, Geospatial & Transaction Standards

Follow `@AGENTS.md`, `@docs/PRD.md`, and `@docs/ARCHITECTURE.md`. Use `backend/.venv/Scripts/python.exe` for all Python, Pytest, Ruff, Mypy, and Alembic invocations.

## 1. Three-Layer Module Boundaries

Keep strict separation under `backend/app/`:
- `api/v1/routers/`: HTTP routing, FastAPI dependencies (`dependencies.py`), schema mapping, status codes only. Register routers in `api/v1/routers/__init__.py`.
- `services/`: business rules, state transitions, permission/scope checks, transaction commits/rollbacks.
- `repositories/`: parameterized SQLAlchemy queries and persistence only; never enforce role or workflow rules here.
- `models/`: SQLAlchemy + GeoAlchemy2 ORM definitions (`backend/app/models/__init__.py`).
- `schemas/`: Pydantic v2 DTOs (`ConfigDict(extra="forbid")` on strict inputs); never return raw ORM models.
- `core/`: config, security, RBAC permission registry (`permissions.py`), structured logging.
- `db/`: `base.py`, `session.py` (`resolve_database_url()`), advisory locking (`locks.py`).
- `vision/` & `storage/`: bounded ONNX CPU inference and private SeaweedFS S3 adapters.
- `cli.py`: controlled administrative provisioning (run from `backend/` as `../backend/.venv/Scripts/python.exe -m app.cli ...` or with `PYTHONPATH=backend`).

Avoid circular imports and direct cross-module table edits bypassing owning services. Never interpolate untrusted strings or client WKT/EWKT into SQL.

## 2. API Error Envelope & Cross-Project Concealment

Use `AppError` (`backend/app/api/v1/error_handlers.py`) so all errors match `{"error": {"code", "message", "details", "request_id"}}`:
- `401 UNAUTHENTICATED`: missing/invalid/expired/revoked Bearer token or inactive user.
- `403 PROJECT_ACCESS_DENIED`: user lacks active membership or project does not exist (conceals external project UUIDs).
- `403 PERMISSION_DENIED` / `INSUFFICIENT_PROJECT_ROLE` / `CONTRACTOR_SCOPE_DENIED`: role or contractor/engineer mismatch.
- `404 <ENTITY>_NOT_FOUND`: missing entity OR cross-project resource reference (prevents cross-project enumeration/IDOR).
- `409` conflict: e.g., `PROJECT_ARCHIVED` (mutations on archived projects must fail closed), invalid state transition, duplicate resource, or reservation conflict.
- `422`: schema/input validation (`VALIDATION_ERROR`), inactive referenced entity, or invalid geometry (`INVALID_GEOMETRY`).

Never leak stack traces, credentials, tokens, or signed URLs in client responses or logs.

## 3. Authoritative RBAC & Resource Isolation

- Resolve active user, active project membership, role, and active global/project contractor associations fresh from PostgreSQL via `AuthorizationService` (`require_project_permission`, `require_project_roles`, `require_contractor_scope` in `dependencies.py`).
- Use centralized `Permission` and `RoleCode` enums in `backend/app/core/permissions.py`. Do not scatter ad-hoc role strings in handlers.
- Contractor-scoped roles (`CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`) are bound to their active `project_contractors` association; `FIELD_ENGINEER` mutation/execution endpoints additionally require `assigned_engineer_id == auth.user_id`.
- Only `QUALITY_INSPECTOR` may hold `Permission.INSPECTION_DECIDE` and record `ACCEPTED` / `REWORK_REQUIRED`.

## 4. PostgreSQL, PostGIS & Time Conventions

- Persist canonical `geometry(MultiPolygon, 4326)` for `work_zones.geometry` and `reservations.reserved_geometry`; convert valid GeoJSON `Polygon` to `MultiPolygon` server-side before persistence.
- Validate non-empty geometry, type, SRID 4326, and `ST_IsValid` in PostGIS; reject failures with structured `422 INVALID_GEOMETRY`.
- Retain GiST indexes (`ix_work_zones_geometry_gist`, `ix_reservations_geometry_gist`). Never wrap indexed geometry columns in `ST_Transform` inside spatial predicates; normalise SRID beforehand.
- Use `ST_Intersects` (boundary contact counts as intersection).
- Persist all datetimes as timezone-aware UTC (`DateTime(timezone=True)`). Reject naive datetimes at API boundaries.
- Enforce half-open UTC intervals `[start_at, end_at)` (`existing_start < requested_end AND requested_start < existing_end`). Adjacent intervals do not overlap.

## 5. Concurrency Locking & Transactional Audit

- Serialize concurrent writers per project inside a transaction using `acquire_project_advisory_lock` (`backend/app/db/locks.py`). Reuse established namespaces (`1001` membership, `1002` contractor, `1003` work zone, `1004` activity compatibility, `2001` reservation) so every writer for a domain uses the exact same namespace + `project_id` lock, followed by `session.expire_all()`.
- Wrap domain writes + `AuditRepository.create_event(...)` in the same DB transaction before `session.commit()`; roll back on any failure.
- `audit_events` is strictly append-only: never add `update`/`delete` repository methods or HTTP endpoints, and always record `project_id`, `actor_user_id`, `actor_role_code`, `action`, `entity_type`, `entity_id`, UTC `occurred_at`, `request_id`, and safe `details_json`.

## 6. Alembic Migrations & Test Hygiene

- Invoke Alembic from repo root: `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini <cmd>`.
- Review generated SQL before applying; never remove or alter PostGIS `spatial_ref_sys`.
- Test integration scenarios inside rolled-back savepoints (`join_transaction_mode="create_savepoint"`). For multi-thread/session concurrency tests that commit independently, guarantee complete `finally` cleanup in reverse FK order.
