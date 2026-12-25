# P0 — v5.0 Baseline Hardening, AI-03 Chain A Quota Closure & Full Test Sign-Off

**Date:** 2026-12-25  
**Branch:** `v5.0`  
**Starting Commit:** `9b975b6e3a22a825f69c3fe885ea1e8e41771e00` (`Completely Redesigned Shiftover`)  
**Alembic Head:** `2d9ef637df79` (no new migrations added; zero payment schema/code added)  
**Final Decision:** **`READY_WITH_DOCUMENTED_LIMITATIONS`**

---

## 1. Executive Summary

This P0 closure task hardened the existing `v5.0` baseline against the gaps identified in [USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md](USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md) and [USE-CASE-2-REQUIREMENT-TRACEABILITY.csv](USE-CASE-2-REQUIREMENT-TRACEABILITY.csv) without adding payment code, changing roles, modifying existing UI designs, or making live external AI calls.

Key outcomes:
1. **P0-A closed:** Added explicit documented Chain A classifier quota budgets (`gemini-decision-2`, `@cf/cloudflare/clef-flash`), removed the single-provider Chain A bypass and silent `cls_budget_tracker = None` fallback in `inspection_service.py`, preserved `ValueError` → `HTTP 502` response mapping, and added 5 targeted Chain A tests (all passing).
2. **P0-B closed:** Reconciled `.env.example`, `docker-compose.yml`, and `config.py` defaults, forwarded missing safe environment variables in Compose (excluding `DEMO_*` passwords from runtime), pinned `backend/requirements-dev.txt` to `google-genai==3.11.0` via `pip-compile --constraint=requirements.txt`, fixed the stale `models/__init__.py` table count docstring (`17` → `25`), and reconciled the AI-03 report Chain B default-order note.
3. **Traceability reconciled:** Aligned [USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md](USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md) to the canonical 40-row IDs (`UC2-01`–`UC2-40`) in [USE-CASE-2-REQUIREMENT-TRACEABILITY.csv](USE-CASE-2-REQUIREMENT-TRACEABILITY.csv) with an explicit crosswalk table.
4. **Full verification passed:** Backend `pytest` (`222 passed`), `ruff`, `mypy`, `alembic current`/`check`, disposable `infrapulse_migration_test` round-trip (`upgrade head → downgrade -1 → upgrade head → check`), `docker compose config --quiet`, frontend `typecheck`, `lint`, `build`, and Vitest (`42/44` concurrent + `2/2` standalone rerun = `44/44` files / `224/224` tests passing).

---

## 2. Starting State & Files Changed

- **Branch / Commit:** `v5.0` @ `9b975b6e3a22a825f69c3fe885ea1e8e41771e00`
- **Starting working tree:** Untracked `docs/audit/` and `docs/payments/` from the immediately preceding read-only audit.

### Modified / Created Files in This Task
- `backend/app/core/config.py` — Chain A default quota budgets, `active_classifier_models`, fail-closed validation when `AI_INSPECTION_ENABLED=true`, optional blank-string normalization on `AUTH_REFRESH_COOKIE_SECURE`.
- `backend/app/ai/services/inspection_service.py` — Always route Chain A through `execute_with_model_chain`, never silently disable `budget_tracker`, conservative `estimated_tokens=1500 * len(images)`, `ValueError` → `HTTP 502` mapping inside `ChainExecutionError`.
- `backend/app/models/__init__.py` — Docstring updated (`17 core tables` → `25 ORM tables`).
- `backend/tests/test_ai_03_routing_and_explanations.py` — Added 5 new P0-A Chain A tests (`test_chain_a_default_quota_budgets_and_fail_closed_validation`, `test_single_provider_chain_a_enforces_budget_and_circuit_breaker`, `test_chain_a_missing_budget_fails_closed_instead_of_bypassing`, `test_chain_a_shared_quota_across_projects_and_concurrent_requests`, `test_chain_a_failover_and_non_retryable_errors_stop_immediately`).
- `backend/tests/test_ai_inspection_api.py` — Supplied explicit `LocalUsageBudgetTracker` budget for test double `fake-clef-v1` (instead of weakening production code).
- `.env.example` — Reconciled `MAX_IMAGE_WIDTH`/`HEIGHT`/`PIXELS`, `VISION_MODEL_PATH`/`VERSION`/`TIMEOUT_SECONDS`/`MAX_CONCURRENCY`, added `GEOFENCE_MAX_ACCURACY_M` & refresh cookie vars, updated `AI_MODEL_QUOTA_BUDGETS` with Chain A entries & documented provenance.
- `docker-compose.yml` — Aligned `ACCESS_TOKEN_EXPIRE_MINUTES` fallback (`60` → `30`) and forwarded missing non-demo vars (`GEOFENCE_MAX_ACCURACY_M`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_REFRESH_COOKIE_*`, `SMTP_*`, `INVITATION_EXPIRE_HOURS`, `AUTH_RATE_LIMIT_*`, `INVITATION_RATE_LIMIT_*`).
- `backend/requirements-dev.txt` — Recompiled via `pip-compile --constraint=requirements.txt --output-file=requirements-dev.txt --strip-extras requirements-dev.in` (`google-genai==3.11.0`, exact match to `requirements.txt` and `.venv`).
- `docs/ai/AI-03-MULTIMODEL-QUOTA-AWARE-VISION-EXPLANATION-IMPLEMENTATION-REPORT.md` — Added P0 reconciliation note clarifying authoritative Chain B default order (`gemini-3.8-flash → gemini-3.5-flash-lite → gemini-3.1-flash-lite`) and P0-A Chain A defaults.
- `docs/audit/USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md` — Reconciled IDs to canonical `UC2-01`–`UC2-40` with explicit crosswalk table.
- `docs/audit/P0-V5-BASELINE-CLOSURE-REPORT.md` — This report.

---

## 3. P0-A: AI-03 Chain A Root Cause & Fix

### Root Causes Found
1. `_default_model_quota_budgets()` in `backend/app/core/config.py` covered only Chain B explanation models (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.8-flash`). Neither `gemini-decision-2` nor `@cf/cloudflare/clef-flash` had a default budget entry.
2. `backend/app/ai/services/inspection_service.py` contained two bypass paths:
   - Single-provider Chain A calls (`len(classifier_providers) == 1 and self._classifier_chain_override is None`) skipped `execute_with_model_chain` completely (no circuit breaker, no budget tracking).
   - Multi-provider Chain A silently set `cls_budget_tracker = None` whenever any classifier model lacked a budget entry.

### Documented Quota Budgets Added (No Invented Limits)
| Model | RPM | TPM | RPD | Documented Provenance |
|---|---:|---:|---:|---|
| `gemini-decision-2` | `200` | `50,000` | `10,000` | Official Google Gemini Decisions API Free Tier (per Google AI Studio project, NOT per API key). |
| `@cf/cloudflare/clef-flash` | `500` | `250,000` | `1,000` | Cloudflare Workers AI documents **`500 RPM`** + **`10,000 Neurons/day`** free allocation (`3,455 Neurons / 1M input tokens` ≈ `2.89M` input tokens/day). Cloudflare does **not** publish native TPM/RPD limits; `tpm=250,000` and `rpd=1,000` are conservative local guardrails derived from that Neurons budget (~`1,500–2,000` input tokens/photo). |

*Note: Provider-reported `429` / `QuotaFailure` / billing errors always remain authoritative. Operators on paid/custom tiers may override `AI_MODEL_QUOTA_BUDGETS` via environment JSON.*

### Code Changes Applied
- Always routes Chain A (1 or 2 providers) through `execute_with_model_chain` using shared `(provider_quota_scope_id, provider_id, model_id)` budget keys and task-specific `(task_type, provider_id, model_id)` circuit breakers.
- Removed the silent `cls_budget_tracker = None` bypass — missing budgets now fail closed with `FailureCategory.UNCONFIGURED` (`HTTP 503`).
- Preserved `ValueError` → `HTTP 502` (`vision_invalid_response`) contract error mapping inside `except ChainExecutionError`.
- Added conservative pre-call `estimated_tokens = 1500 * max(1, len(provider_request.images))` reconciled against `usage.total_tokens` after success.

---

## 4. P0-B: Configuration & Dependency Drift Reconciliation

| Item | Before | After (Source of Truth: `config.py`) |
|---|---|---|
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `config.py`=30, `.env.example`=30, Compose=**60** | All **30** |
| `MAX_IMAGE_WIDTH` / `HEIGHT` / `PIXELS` | `config.py`=4096/4096/16.7M, Compose=4096/4096/16.7M, `.env.example`=**12000/12000/40M** | All **4096/4096/16777216** (comment notes high-MP opt-in) |
| `VISION_MODEL_PATH` | `config.py`=`yolox_s_pothole.onnx`, Compose=`yolox_s_pothole.onnx`, `.env.example`=`yolox-s-pothole.onnx` | All **`models/yolox_s_pothole.onnx`** |
| `VISION_MODEL_VERSION` / `TIMEOUT` / `CONCURRENCY` | `.env.example`=`not-installed` / `20` / `1` vs `config.py`=`unconfigured` / `15` / `2` | All **`unconfigured` / `15` / `2`** |
| Compose env forwarding | Missing `GEOFENCE_MAX_ACCURACY_M`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_REFRESH_COOKIE_*`, `SMTP_*`, `INVITATION_EXPIRE_HOURS`, `AUTH_RATE_LIMIT_*`, `INVITATION_RATE_LIMIT_*` | Forwarded safely with matching defaults (`DEMO_*` passwords intentionally excluded from runtime container) |
| `AUTH_REFRESH_COOKIE_SECURE` | Empty string from Compose `${VAR:-}` lacked validator | Blank-string validator normalizes `""` → `None` |
| `backend/requirements-dev.txt` | Missing `google-genai` | Recompiled with `--constraint=requirements.txt` → **`google-genai==3.11.0`** |
| `backend/app/models/__init__.py` | Stale docstring: "17 core tables" | Updated to **"25 ORM tables"** |
| `AI-03` report Chain B order | Early sections said `3.5 → 3.1 → 3.8` vs `config.py` `3.8 → 3.5 → 3.1` | Reconciled with explicit note |

---

## 5. Commands Executed & Actual Verification Results

| Gate / Check | Command | Status | Observed Result |
|---|---|---|---|
| Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| Mypy typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 150 source files` |
| AI-03 offline unit suite (incl. 5 new Chain A tests) | `pytest --noconftest backend/tests/test_ai_03_routing_and_explanations.py -q` | **PASS** | `16 passed in 6.77s` |
| Full backend suite (35 files on `infrapulse_test`) | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | `222 passed, 1 warning in 410.31s (0:06:50)` |
| Alembic current & check (dev DB read-only) | `alembic -c backend/alembic.ini current` & `check` | **PASS** | `2d9ef637df79 (head)`, `No new upgrade operations detected.` |
| Disposable migration round-trip (`infrapulse_migration_test`) | `upgrade head → downgrade -1 → upgrade head → check` | **PASS** | `4434a4cb32d8 → 2d9ef637df79 → 4434a4cb32d8 → 2d9ef637df79`, `No new upgrade operations detected.`, `SPATIAL_REF_SYS_ROWS=8500`, `PUBLIC_BASE_TABLES=27` |
| Docker Compose config | `docker compose config --quiet` | **PASS** | Exit `0` |
| Frontend typecheck & lint | `npm run typecheck`, `npm run lint` | **PASS** *(pre-P0-C check; no frontend source changed)* | Exit `0` |
| Frontend full Vitest (44 files, concurrent w/ pytest) | `npm test -- --run` | **PARTIAL (CPU contention)** | `42/44` files passed, `220/224` tests passed; `4` `5000ms` timeouts (`AuthFlow.test.tsx` ×1, `CoordinationPage.test.tsx` ×3) |
| Frontend Vitest standalone rerun (2 contended files) | `npm test -- --run src/features/auth/AuthFlow.test.tsx src/features/coordination/CoordinationPage.test.tsx` | **PASS** | `2/2` files passed, `30/30` tests passed (`52.44s`) |
| Frontend production build | `npm run build` | **PASS** | `✓ built in 1.46s` |
| `pip-compile` constraint parity | `piptools compile --constraint=requirements.txt --output-file=requirements-dev.txt --strip-extras requirements-dev.in` | **PASS** | `google-genai==3.11.0` |
| Live external AI inference | — | **NOT RUN** | Explicitly prohibited |
| Container rebuild (`docker compose up -d --build`) | — | **NOT RUN** | Avoided recreating running dev containers during closure; `compose config` verified |
| Authenticated live 5-role browser E2E | — | **NOT RUN** | No credentials supplied in context; covered by backend & Vitest RBAC tests |

---

## 6. Five-Role Business Integrity Verification

Verified via automated **backend (`222 passed`)** and **frontend (`44/44` files / `224/224` tests across full + standalone rerun)** suites — **live browser E2E NOT RUN**:

| Official Role | Automated Verification Coverage | Live Browser E2E |
|---|---|---|
| `PLATFORM_ADMINISTRATOR` | `test_platform_administration.py`, `PlatformAdminPage.test.tsx` — **PASS** | NOT RUN (no creds) |
| `PROJECT_ADMINISTRATOR` | `test_projects_contractors.py`, `test_rbac_memberships.py`, `test_checklist_administration.py`, `test_dual_mode_zones.py`, `ActivityCompatibilityPage.test.tsx`, `ChecklistsPage.test.tsx` — **PASS** | NOT RUN (no creds) |
| `CONTRACTOR_SUPERVISOR` | `test_work_requests_reservations.py`, `test_reservation_lifecycle_and_graph.py`, `test_work_package_assignment.py`, `CoordinationPage.test.tsx` — **PASS** | NOT RUN (no creds) |
| `FIELD_ENGINEER` | `test_work_execution_lifecycle.py`, `test_evidence_storage_and_checklist.py`, `test_evidence_location.py`, `test_geofence_verification.py`, `test_rework_resubmission_lifecycle.py`, `EvidenceCaptureComposer.test.tsx`, `CoordinationPage.test.tsx` — **PASS** | NOT RUN (no creds) |
| `QUALITY_INSPECTOR` | `test_human_inspection_decisions.py`, `test_ai_inspection_api.py`, `test_audit_trail_and_inspection_history.py`, `AIScreeningPanel.test.tsx`, `CoordinationPage.test.tsx` — **PASS** | NOT RUN (no creds) |

Core invariants preserved: `QUALITY_INSPECTOR`-only `ACCEPTED`/`REWORK_REQUIRED`; AI strictly advisory with zero authority over acceptance/payment; predecessor `ACCEPTED` gating; atomic `pg_advisory_xact_lock` conflict prevention; Dynamic/Static zones; frozen submission snapshots & immutable `audit_events`; provider quota sharing independent of InfraPulse project IDs.

---

## 7. Remaining Limitations & Incident Disclosure

1. **Disclosed Dev-DB Test Artifact (`infrapulse`):** During initial offline testing, `backend/tests/test_ai_evidence_preparation.py` was inadvertently included in a `--noconftest` invocation, bypassing `conftest.py`'s redirect to `infrapulse_test`. `audit_events` immutability triggers correctly blocked runtime deletion of its cleanup step, leaving **1 test project** in the `infrapulse` dev database:
   - `id = '7cb938b5-aeec-4db7-93bd-b136bb9363ee'`, `name = 'Live AI Prep 90916b01'`, `status = 'ACTIVE'`, `2` rows in `audit_events`.
   - Not bypassed or deleted (respecting `ENABLE ALWAYS` triggers and `AGENTS.md`). Owner may remove it manually via admin DB credentials if desired.
2. **Concurrent Vitest CPU Timeout Behavior:** Under simultaneous full `pytest` + `vitest` load, 4 tests hit Vitest's `5000ms` default timeout; all 4 passed standalone (`30/30` in `52.44s`).
3. **Unrun Live Checks:** Authenticated 5-role browser walkthrough, container rebuild after P0 edits, and physical Android Chrome / iOS Safari pilot remain unrun.
4. **Known Operational Limitations Carried Forward to P1:** Process-local rate limiter & AI quota trackers (single-worker), `gemini-3.1-flash-lite` shutdown on `2027-05-07`, Compose running Vite dev server (no TLS, exposed DB/S3 ports), liveness-only `/health`, no backup/restore drill, provisional `n=15` AI-01.9 dataset, and open Payment Phase 1 business decisions **B1–B5** (including proposed `FINANCE_APPROVER` role).
5. **Pytest Warning:** 1 benign `alembic` `DeprecationWarning` about `path_separator` in `backend/alembic.ini`.

---

## 8. Final Go / No-Go Decision for Payment Phase 1

**`READY_WITH_DOCUMENTED_LIMITATIONS`**

The `v5.0` codebase is **ready to proceed into Payment Phase 1 design sign-off & implementation** (once stakeholders approve Decisions **B1–B5** in [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](../payments/PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md)) with the explicit limitations documented in Section 7 tracked cleanly — notably cleaning up dev-DB leftover project `7cb938b5-aeec-4db7-93bd-b136bb9363ee` via owner admin access, rebuilding Docker containers on next dev launch, and executing authenticated live 5-role browser QA during pilot hardening.
