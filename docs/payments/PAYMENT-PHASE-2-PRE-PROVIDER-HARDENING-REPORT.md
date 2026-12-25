# InfraPulse — Payment Phase 2: Pre-Provider Reliability & Security Hardening Report

**Status:** **`HARDENED_AND_READY_FOR_APPROVED_PROVIDER_SELECTION`** *(sandbox-only; `PAYMENT_PROVIDER_MODE=disabled` default; `live` hard-blocked; zero external provider calls; zero real money movement)*  
**Date (UTC):** `2026-12-25`  
**Currency Scope:** **`INR` only** (`NUMERIC(18,2)`)  
**Migration Head:** **`a9d4e2f7c105`** *(single head; ancestry `2d9ef637df79` → `8f3c1e7a2b94` → `c4a9d2e6f183` → `f1b7c3e9a204` → `a9d4e2f7c105`)*

---

## 1. Source-Code Verification

Directly inspected prior to changes:
- `backend/app/payments/` (`provider_base.py`, `sandbox_provider.py`, `__init__.py`)
- `backend/app/services/payment_execution_service.py`
- `backend/app/api/v1/routers/payment_sandbox.py`
- All 5 Increment 1 Phase 2 models & Migration `f1b7c3e9a204`
- `backend/app/core/permissions.py`, `backend/app/core/config.py`, `backend/app/db/locks.py`, `backend/tests/test_ai_config_and_migration.py`
- Verified **no** Celery, Redis, RabbitMQ, or APScheduler infrastructure exists anywhere under `backend/app/` (consistent with `AGENTS.md` MVP exclusions).

---

## 2. Defects Found & Fixed

| ID | Finding in Increment 1 Source | Hardening Fix Applied |
|---|---|---|
| `P2H-01` | `create_instruction()` invoked `adapter.create_payment_instruction()` **inside** the open DB transaction holding `pg_advisory_xact_lock`, risking hung DB connections and lost submissions | Added durable **`payment_execution_outbox`** table (Migration D `a9d4e2f7c105`). `create_instruction()` now commits `payment_instructions` (`INSTRUCTION_CREATED`) + outbox job (`PENDING`) atomically and returns **`202 Accepted`**. `process_outbox_once()` claims jobs via `FOR UPDATE SKIP LOCKED`, commits & releases DB transaction **before** calling provider, and records the result in a separate short transaction. |
| `P2H-02` | `ingest_webhook()` processed webhook business logic **synchronously** inside the HTTP request | `POST /payment-sandbox/webhooks/{provider_id}` now verifies HMAC-SHA256 + replay window, persists the verified receipt durably as `RECEIVED` (with `IntegrityError` handling for concurrent duplicates), commits, and returns **`202 Accepted`**. `process_pending_webhooks()` processes asynchronously via `FOR UPDATE SKIP LOCKED` with exponential backoff (`10s * 2^(retry-1)`), `error_message` preservation, and **`DEAD_LETTER`** at `max_attempts`. |
| `P2H-03` | No distinct reconciliation status on `payment_instructions` — risked conflating provider-reported webhook success with reconciled success | Added `reconciliation_status` (`UNRECONCILED` \| `MATCHED` \| `EXCEPTION` \| `RECONCILIATION_REQUIRED`), `reconciled_at`, and `last_reconciliation_batch_id`. Verified `instruction.succeeded` webhook sets `execution_status = 'PROVIDER_CONFIRMED_SUCCESS'` while **`reconciliation_status` stays `'UNRECONCILED'`**; only `run_reconciliation()` advances to `'MATCHED'` (with `reconciled_at`). |
| `P2H-04` | Broad router permissions on `POST .../onboardings/{id}/refresh` and `POST .../reconciliations` (`Permission.PAYMENT_READ` instead of explicit mutating gates) | Tightened `refresh_onboarding` → **`PAYMENT_MANAGE` (`PA` only)**; `run_reconciliation` → **`PAYMENT_AUTHORIZE` (`FA` only)**; added dedicated `GET .../events` (`PA` \| `FA`), `GET .../outbox` (`FA` only), `GET .../webhooks` (`FA` only), and `POST .../webhooks/{receipt_id}/retry` (`FA` only, strictly project-scoped to linked instructions — **no cross-project access to orphan receipts**). |
| `P2H-05` | No retry/dead-letter handling for transient `ProviderUnavailableError` on instruction submission | Outbox worker retries `ProviderUnavailableError` with exponential backoff (`5s * 2^(attempt-1)`), transitions exhausted jobs to **`DEAD_LETTER`** and marks instruction `RECONCILIATION_REQUIRED`; `ProviderTimeoutError` immediately marks `RECONCILIATION_REQUIRED` + `DEAD_LETTER` (**never** blindly resubmits uncertain payments). |
| `P2H-06` | Duplicate/out-of-order regression tests lacked multi-threaded worker contention verification | Added `backend/tests/test_payment_phase2_hardening.py` exercising real `ThreadPoolExecutor` concurrent `SKIP LOCKED` claims for both outbox and async webhook workers against PostgreSQL `infrapulse_test`. |

---

## 3. Revised Lifecycle Semantics

1. **Phase 1 `payment_milestones.status = 'AUTHORIZED'`:** **Unchanged.** Internal approval only (`Not Settled`).
2. **Phase 2 `payment_instructions.execution_status`:** Tracks provider execution (`INSTRUCTION_CREATED` → `SUBMITTED_TO_PROVIDER` / `PROCESSING` → `PROVIDER_CONFIRMED_SUCCESS` / `FAILED` / `CANCELLED` / `REVERSED` / `RECONCILIATION_REQUIRED`). Monotonic rank prevents late/stale webhooks from reverting more advanced states.
3. **Phase 2 `payment_instructions.reconciliation_status`:** Tracks independent verification against reconciliation reports (`UNRECONCILED` → `MATCHED` *(with `reconciled_at`)* \| `EXCEPTION` \| `RECONCILIATION_REQUIRED`). A webhook **never** sets `MATCHED`.

---

## 4. Hardened Endpoint Permission Matrix (Sandbox-Only)

All endpoints require `PAYMENT_PROVIDER_MODE == "sandbox"` (else **`503 PAYMENT_PROVIDER_DISABLED`**). Existing Phase 1 `ROLE_PERMISSIONS` remain **unchanged** (zero unapproved live permissions granted).

| Endpoint | Router Permission | Service Role Gate | Unauthorized Denied (`403`/`404`) |
|---|---|---|---|
| `GET .../onboardings` | `PAYMENT_READ` | `PA`, `FA` | `PLAT`, `CS`, `FE`, `QI`, cross-project |
| `POST .../onboardings` | `PAYMENT_MANAGE` | `PA` only | `PLAT`, `FA`, `CS`, `FE`, `QI`, cross-project |
| `POST .../onboardings/{id}/refresh` | `PAYMENT_MANAGE` | `PA` only | `PLAT`, `FA`, `CS`, `FE`, `QI`, cross-project |
| `GET .../instructions` | `PAYMENT_READ` | `PA`, `FA` | `PLAT`, `CS`, `FE`, `QI`, cross-project |
| `POST .../instructions` (`202`) | `PAYMENT_AUTHORIZE` | `FA` only | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project |
| `POST .../instructions/{id}/reverse` | `PAYMENT_AUTHORIZE` | `FA` only | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project |
| `GET .../events` | `PAYMENT_READ` | `PA`, `FA` | `PLAT`, `CS`, `FE`, `QI`, cross-project |
| `GET .../outbox` | `PAYMENT_AUTHORIZE` | `FA` only | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project |
| `GET .../webhooks` | `PAYMENT_AUTHORIZE` | `FA` only | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project |
| `POST .../webhooks/{id}/retry` | `PAYMENT_AUTHORIZE` | `FA` only (project-linked only) | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project, unlinked orphans |
| `POST .../reconciliations` | `PAYMENT_AUTHORIZE` | `FA` only | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project |
| `POST .../reconciliations/{id}/review` | `PAYMENT_AUTHORIZE` | `FA` only | `PLAT`, `PA`, `CS`, `FE`, `QI`, cross-project |
| `POST /payment-sandbox/webhooks/{provider_id}` (`202`) | HMAC-SHA256 + replay window | Public signed intake | Invalid sig (`401`), expired ts (`401`), unknown provider (`404`) |

---

## 5. Background-Processing Design (Zero New External Infrastructure)

- Uses pure PostgreSQL 17 transactional outbox (`payment_execution_outbox`) + durable webhook queue (`payment_webhook_receipts`) claimed via **`SELECT ... FOR UPDATE SKIP LOCKED`**.
- **No Redis, Celery, or RabbitMQ added** — fully aligned with `AGENTS.md`.
- **Two-phase outbox execution:** `TX1` claims row & commits → **no DB transaction held during provider call** → `TX2` records provider outcome or schedules exponential backoff (`5s * 2^(attempt-1)`) / `DEAD_LETTER`.
- **Durable webhook execution:** Intake verifies HMAC & timestamp → persists `RECEIVED` → returns `202 Accepted`. Worker processes asynchronously with `SKIP LOCKED`, monotonic rank check, exponential backoff (`10s * 2^(retry-1)`), `DEAD_LETTER` at `max_attempts`, and `FA`-only manual requeue.
- Least-privilege `infrapulse_runtime` grants updated in Migration D and `backend/scripts/provision_db_roles.py` (`SELECT, INSERT, UPDATE` only — zero `DELETE`/`TRUNCATE` on `payment_execution_outbox`).

---

## 6. Migration Consistency

Verified directly via `alembic heads`, `alembic check`, and PostgreSQL queries:
- **Preserved ancestry:** `2d9ef637df79` → `8f3c1e7a2b94` → `c4a9d2e6f183` → `f1b7c3e9a204` → **`a9d4e2f7c105` *(additive Migration D — never edited applied revision `f1b7c3e9a204`)***.
- **Single Alembic head:** `a9d4e2f7c105 (head)`.
- **`test_ai_config_and_migration.py`:** Updated cleanly to assert `heads == ["a9d4e2f7c105"]` and `rev_p2_h.down_revision == "f1b7c3e9a204"`.
- **`infrapulse_migration_test`:** Round-trip `upgrade head` → `check` → `downgrade f1b7c3e9a204` → `upgrade head` → `check` passed (`No new upgrade operations detected.`).
- **`infrapulse_test`:** At **`a9d4e2f7c105`**, all `9` Phase 1/2 tables present and verified empty (`0` rows each).
- **`infrapulse` *(dev)*:** **Untouched** at **`2d9ef637df79`**, `spatial_ref_sys=8500`, `payment_tables=[]`.

---

## 7. Test & Quality-Gate Results

| Command | Exit Code | Status | Observed Output |
|---|---|---|---|
| `alembic -c backend/alembic.ini heads` | `0` | **`PASS`** | `a9d4e2f7c105 (head)` |
| `alembic -c backend/alembic.ini check` (`infrapulse_migration_test`) | `0` | **`PASS`** | `No new upgrade operations detected.` |
| `backend/.venv/Scripts/python.exe -m ruff check backend` | `0` | **`PASS`** | `All checks passed!` |
| `backend/.venv/Scripts/python.exe -m mypy backend/app` | `0` | **`PASS`** | `Success: no issues found in 169 source files` |
| `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | `0` | **`PASS`** | **`263 passed, 1 warning`** in `332.95s` (`0:05:32`; pre-existing Alembic `path_separator` warning) |
| Frontend gates (`typecheck`, `lint`, `vitest`, `build`) | — | **`NOT RUN`** | Zero frontend files modified *(Phase 1 baseline: `48/48` files, `252/252` tests)* |

---

## 8. Remaining Provider-Specific Dependencies Before Increment 2

1. Stakeholder selection of one regulated provider (no provider selected in this task).
2. Legal/counsel confirmation of the RBI-compliant disbursement model (corporate bank payout vs. PA split vs. Phase 3 bank-managed escrow).
3. Executed MSA, DPA (DPDP Act 2023), outsourcing annexures, and SLAs.
4. Approved sandbox credentials provisioned outside source control.
5. Formal approval of the 5 `PROPOSED` Phase 2 execution permission codes.
6. Dedicated background scheduler/entrypoint wiring (e.g., supervising `process_outbox_once` + `process_pending_webhooks` in deployment) once an approved external provider adapter is introduced.

---

## 9. Explicit Safety Confirmations

- **No live provider selected or integrated** (zero RazorpayX or Cashfree HTTP calls).
- **`PAYMENT_PROVIDER_MODE=disabled` remains the safe default**; `live` remains hard-blocked.
- **No real money movement, no live credentials, no Aadhaar/PAN/bank/OTP collection, no escrow or fund custody.**
- **Development database `infrapulse` untouched at `2d9ef637df79`.**
- **Phase 1 eligibility, authorization, and `AUTHORIZED` semantics completely unchanged.**
- **No Git operations performed.**
- **Stopped after pre-provider hardening; provider-specific Increment 2 has NOT been started.**
