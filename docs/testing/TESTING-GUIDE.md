# InfraPulse — Testing & Quality Assurance Guide

Back to [README](../../README.md) · Related: [Local Setup](../development/LOCAL-SETUP.md) · [Database Guide](../database/DATABASE-GUIDE.md) · [Known Limitations](../KNOWN-LIMITATIONS.md)

This guide covers all automated checks, test isolation conventions, static analysis tools, and verification levels configured in InfraPulse.

---

## 1. Test Categories & What Each Proves

| Layer / Type | Location / Tool | Notes |
|---|---|---|
| **Backend unit & mocked AI tests** | `backend/tests/test_ai_*.py` | Run offline with mocked Gemini / Cloudflare responses (`429`, `503`, `404`, billing errors, prompt v2 semantics). Never exhaust live quotas. |
| **Backend API & integration tests** | `backend/tests/test_*.py` (`35` files total) | FastAPI `TestClient` against the isolated disposable `infrapulse_test` database (`backend/tests/conftest.py` enforces `_test` suffix). |
| **Backend static checks** | `ruff`, `mypy`, `alembic check` | Configured in `backend/pyproject.toml` (`target-version = "py313"`, strict mypy flags, `line-length = 100`). |
| **Frontend component & service tests** | `frontend/src/**/*.test.{ts,tsx}` (`43` files total) | Vitest `5.1.2`, React Testing Library, `jsdom`, and `axe-core` accessibility checks. |
| **Frontend static & build checks** | `tsc -b --noEmit`, `eslint .`, `vite build` | Configured in `frontend/package.json`. |
| **Browser / E2E walkthroughs** | Manual / IDE browser agent | No Playwright/Cypress runner is configured in `frontend/package.json` scripts. |
| **Real external AI smoke tests** | Controlled manual execution only | Disabled by default (`AI_INSPECTION_ENABLED=false`, `AI_EXPLANATIONS_ENABLED=false`). Never run automatically in CI or offline suites. |

---

## 2. Backend Testing & Quality Gates

Always use the backend virtual environment (`backend/.venv/Scripts/python.exe` on Windows; `backend/.venv/bin/python` on Linux/macOS).

> **Note:** `backend/tests/conftest.py` routes DB-backed pytest runs to `TEST_DB_NAME` (default `infrapulse_test`) via `backend/tests/db_cleanup.py`. Make sure `docker compose up -d db` is running and `TEST_ADMIN_DB_USER` / `TEST_ADMIN_DB_PASSWORD` are set in `.env` before running DB-backed tests.

```powershell
# Full backend suite (35 test modules)
backend/.venv/Scripts/python.exe -m pytest backend/tests -q

# Run a single test file
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_ai_03_routing_and_explanations.py -q

# Targeted AI, evidence & inspection suite (10 modules)
backend/.venv/Scripts/python.exe -m pytest `
  backend/tests/test_ai_03_routing_and_explanations.py `
  backend/tests/test_ai_contracts.py `
  backend/tests/test_ai_gemini_decision_provider.py `
  backend/tests/test_ai_cloudflare_provider.py `
  backend/tests/test_ai_orchestration_unit.py `
  backend/tests/test_ai_inspection_api.py `
  backend/tests/test_ai_config_and_migration.py `
  backend/tests/test_ai_evidence_preparation.py `
  backend/tests/test_ai_image_prep_and_context.py `
  backend/tests/test_audit_trail_and_inspection_history.py -q

# Lint (Ruff)
backend/.venv/Scripts/python.exe -m ruff check backend

# Static type checking (Mypy)
backend/.venv/Scripts/python.exe -m mypy backend/app

# Verify Alembic models match migration head (requires db running)
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
```

Key backend domain suites include:
- **Auth & RBAC:** `test_auth.py`, `test_rbac_memberships.py`, `test_platform_administration.py`
- **Coordination & GIS:** `test_work_zones.py`, `test_dual_mode_zones.py`, `test_spatial_analysis.py`, `test_activity_compatibility.py`, `test_activity_compatibility_impact.py`, `test_work_requests_reservations.py`, `test_reservation_lifecycle_and_graph.py`, `test_task_dependencies.py`
- **Evidence, Geofence & QA:** `test_evidence_storage_and_checklist.py`, `test_evidence_location.py`, `test_geofence_verification.py`, `test_work_execution_lifecycle.py`, `test_human_inspection_decisions.py`, `test_rework_resubmission_lifecycle.py`, `test_audit_trail_and_inspection_history.py`
- **Schema & Seeding:** `test_models_and_schema.py`, `test_demo_seed.py`, `test_phase1_e2e_signoff.py`

> **Dependency note:** Ensure both `backend/requirements-dev.txt` **and** `backend/requirements.txt` are installed in `backend/.venv` so `google-genai==3.11.0` is available alongside `pytest`, `ruff`, and `mypy`.

---

## 3. Frontend Testing & Quality Gates

Run from `frontend/`:

```powershell
cd frontend
npm install        # or npm ci for clean lockfile install
npm run typecheck  # tsc -b --noEmit
npm run lint       # eslint .
npm test -- --run  # full Vitest suite (43 files)
npm run build      # tsc -b && vite build
```

Targeted component examples:
```powershell
npm test -- --run src/features/coordination/AIScreeningPanel.test.tsx
npm test -- --run src/features/dashboard/DashboardWayfinding.test.tsx
npm test -- --run src/features/layout/P1AccessibilityAxe.test.tsx
```

---

## 4. Integration & Operational Smoke Checks

```powershell
# 1. Validate Docker Compose configuration & verify running containers
docker compose config
docker compose ps

# 2. Backend root & v1 health endpoints
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/api/v1/health

# 3. Frontend HTTP availability
(Invoke-WebRequest -Uri http://localhost:5173/ -UseBasicParsing).StatusCode

# 4. Verify Alembic revision matches expected head
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current

# 5. Confirm default AI flags remain disabled without loading .env
$env:PYTHONPATH='backend'; backend/.venv/Scripts/python.exe -c "from app.core.config import Settings; s = Settings(_env_file=None); print(s.AI_INSPECTION_ENABLED, s.VISION_ENABLED, s.AI_EXPLANATIONS_ENABLED, s.GEMINI_HELIUM_ENABLED)"
```

For manual multi-role browser testing (login, work-zone drawing, 3D conflict blocking, evidence upload, rework loop, audit RBAC), follow [INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.pdf](../guides/INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.pdf).

---

## 5. Verification Executed During This Documentation Finalization

Recorded **actual results** executed during this documentation pass (not copied historical totals):

| Command | Status | Observed Result |
|---|---|---|
| `docker compose config --quiet` | **PASS** | Exit code `0` |
| `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current` | **PASS** | `2d9ef637df79 (head)` |
| `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check` | **PASS** | `No new upgrade operations detected.` |
| `GET http://localhost:8000/health` | **PASS** | `{"status":"ok","service":"InfraPulse API"}` |
| `GET http://localhost:8000/api/v1/health` | **PASS** | `{"status":"ok","service":"InfraPulse API","environment":"development","vision_enabled":false}` |
| `GET http://localhost:5173/` | **PASS** | HTTP `200` |
| `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` (full 35-file suite) | **NOT RUN** in this doc-only pass | Targeted 10-file AI/inspection suite passed (`73 passed`) in the immediately preceding AI-03 closure; full suite omitted to avoid unnecessary long DB run for doc-only changes |
| `frontend` `npm test -- --run` (full 43-file suite) | **NOT RUN** in this doc-only pass | Targeted 3-file suite (`AIScreeningPanel`, `P2PolishAndConsistency`, `DashboardWayfinding`) passed (`27 passed`) in the immediately preceding AI-03 closure |
| Live external AI API calls | **NOT RUN** | Intentionally avoided per zero-cost & documentation-only scope |

See [CODE-DOCUMENTATION-IMPLEMENTATION-REPORT.md](../CODE-DOCUMENTATION-IMPLEMENTATION-REPORT.md) for the exact command outputs captured at the end of this documentation pass.
