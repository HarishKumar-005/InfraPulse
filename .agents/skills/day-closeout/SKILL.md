---
name: day-closeout
description: Runs the standard end-of-day verification, diff and test-integrity audit, database cleanliness check, and truthful completion report for an InfraPulse development day. Do not use during mid-task debugging or for Phase 4 full milestone release sign-off.
---

# InfraPulse Day Closeout

Use this skill at Step 4 of the daily workflow once implementation and targeted unit tests for the current day are complete.

## 1. Diff & Test-Integrity Inspection

From repository root, inspect actual working-tree changes:

```powershell
git branch --show-current
git status --short
git diff -- backend/tests frontend
```

Verify:
- Active branch is `main`.
- Zero unrelated changes or accidental edits to applied `backend/migrations/versions/` files or `.env`.
- Zero deleted tests, skipped assertions (`@pytest.mark.skip`, `xfail`, `.skip`), or weakened error/RBAC expectations.

## 2. Backend Quality Gates

Run all backend checks from repository root (never bare system `python`):

```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
```

If DB models, migrations, or DB-backed repositories changed, also verify Alembic state:

```powershell
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini heads
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
```

Confirm the `infrapulse` dev database retains intact seed rows (`roles`, global `activity_types`, `evidence_requirements`) and contains zero leftover test projects or users.

## 3. Frontend Quality Gates (When Frontend Files Changed)

From `frontend/`:

```powershell
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

If UI views or Leaflet interactions changed materially, also run `@ui-browser-audit` via `/browser` or explicitly mark browser verification `NOT RUN` with the reason.

## 4. Runtime Check (When Stack / Containers Changed)

When backend code, Dockerfile, or Compose config changed and containers are running:

```powershell
docker compose up -d --build backend
docker compose ps
```

Verify `GET /health` and `GET /api/v1/health` respond `200`, and unauthenticated calls to new protected routes return `401 UNAUTHENTICATED`. (Note: do not use bare `seaweedfs` token in `run_command`; use full `docker compose up -d` / `ps`, and never run `docker compose down -v`.)

## 5. Truthful Closeout Report

Write the day report under `docs/reports/` (if part of the day's deliverable) and summarize concisely in chat:
- **Phase / Week / Day** and `main` working-tree status.
- **Files created/modified** (exact paths).
- **Exact commands & observed outcomes** (`PASS`, `FAIL`, or `NOT RUN` — never extrapolate or omit failures).
- **Schema/migration & dev DB state**.
- **Known limitations / blockers / decisions needed**.
- **Recommended next development task** (do not implement it automatically).
