# Payment Phase 1 — Increment 2 Implementation Report

**Status:** `IMPLEMENTED_AND_VERIFIED_FOR_PROTOTYPE`  
**Phase / Increment:** Payment Phase 1 — Increment 2 (Database Migration B, Eligibility Engine, INR-Only Validation, Manual Holds, Maker-Checker Authorization & Backend APIs)  
**Target Baseline:** Branch `v5.0` (`P0_BASELINE_PRESERVED`, Increment 1 foundation revision `8f3c1e7a2b94`, new head `c4a9d2e6f183`)  
**Approval Context:** Project-level student prototype baseline **B1–B5** (incl. **`INR`-only** **B2** amendment) approved by **Harish Kumar S P** (Team Lead, Tech Igniters) on `2026-12-25`. **External client, Finance Department, legal, and production stakeholder approvals have NOT been obtained.**  
**Report Date (UTC):** `2026-12-25`

> **Scope & Boundary Notice:** Increment 2 is a **backend-only** increment. InfraPulse Phase 1 remains strictly **non-custodial and non-settlement** (`AUTHORIZED` = internal authorization only; zero fund transfer or payout). Zero payment UI screens, payment navigation items, Finance Approver workspace screens, payment providers, bank transfers, escrow accounts, or automated releases were implemented. **Increment 3, Phase 2, and Phase 3 were NOT started.** No Git operations were performed.

---

## 1. Phase 0 — Increment 1 Regression Verification Results

Executed before introducing Increment 2 functionality:

| Gate / Command | Status | Observed Output |
|---|---|---|
| `alembic -c backend/alembic.ini current` (`infrapulse_migration_test`) | **PASS** | `8f3c1e7a2b94 (head)` |
| `alembic -c backend/alembic.ini check` (`infrapulse_migration_test`) | **PASS** | `No new upgrade operations detected.` |
| `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 150 source files` |
| Full `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | `228 passed, 1 warning in 355.55s (0:05:55)` (Alembic `path_separator` deprecation warning) |
| Frontend `npm run typecheck` | **PASS** | `tsc -b --noEmit`, exit `0` |
| Frontend `npm run lint` | **PASS** | `eslint .`, exit `0` |
| Frontend full `npm test -- --run` (44 files) | **FAIL (pre-existing timeout + cascade)** | `1 failed | 43 passed (44)` files, `2 failed | 224 passed (226)` tests in `182.85s`. **`PlatformAdminPage.test.tsx` (7/7) and `MembershipsPage.test.tsx` passed completely.** |
| Frontend `npm run build` (post-Increment-2 clean check) | **PASS** | `tsc -b && vite build`, `✓ built in 1.15s`, exit `0` |

### Root-Cause Investigation of Pre-Existing `CoordinationPage.test.tsx` Timeout
- `src/features/coordination/CoordinationPage.test.tsx:1137` (`allows assigned FIELD_ENGINEER to Start Work and Mark Work Completed...`) executes `signInAtRoute()` + full Coordination workspace/map mount **5 times sequentially** inside one `it(...)` block (once for `FIELD_ENGINEER` `ACTIVE`, plus a 4-iteration loop for `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `QUALITY_INSPECTOR`, and `FIELD_ENGINEER` `ARCHIVED`), hitting Vitest's default `5000ms` timeout under 44-worker contention.
- When Vitest aborted test `:1137`, its uncancelled async login completed during the next test (`:1244`, `displays server blockers...`), redirecting the DOM past `/login` so `getByRole('button', { name: /sign in/i })` failed.
- **Not attributable to Increment 1 or Increment 2.** Left unmodified (assertions not weakened, timeouts not raised) to respect the backend-only Increment 2 boundary.

---

## 2. Files Created and Modified

Observed directly via filesystem timestamps (`UTC`):

### Created (14 files)
- `backend/migrations/versions/c4a9d2e6f183_add_payment_phase_1_tables.py`
- `backend/app/models/payment_milestone.py`
- `backend/app/models/payment_milestone_work_package.py`
- `backend/app/models/payment_authorization_event.py`
- `backend/app/schemas/payment_milestone.py`
- `backend/app/repositories/payment_milestone_repository.py`
- `backend/app/services/payment_milestone_service.py`
- `backend/app/api/v1/routers/payment_milestones.py`
- `backend/tests/payment_test_helpers.py`
- `backend/tests/test_payment_migrations_and_schema.py`
- `backend/tests/test_payment_eligibility.py`
- `backend/tests/test_payment_rbac_api.py`
- `backend/tests/test_payment_concurrency.py`
- `docs/payments/PAYMENT-PHASE-1-INCREMENT-2-IMPLEMENTATION-REPORT.md` (this report)

### Modified (9 files)
- `backend/app/db/locks.py` (added `LOCK_NAMESPACE_PAYMENT = 2004`, canonical order updated through `2004`)
- `backend/app/models/__init__.py` (registered the 3 new models; updated registry docstring to `28 tables: 25 P0 baseline + 3 Payment Phase 1`)
- `backend/scripts/provision_db_roles.py` (added least-privilege runtime grants for the 3 payment tables)
- `backend/app/services/audit_service.py` (added `_ACTION_LABELS` for all 12 payment audit actions)
- `backend/app/api/v1/dependencies.py` (added `get_payment_milestone_service()`)
- `backend/app/api/v1/routers/__init__.py` (registered `payment_milestones.router`)
- `backend/tests/db_cleanup.py` (added `delete_test_payment_records()` isolated cleanup helper + grant-drift checks for payment tables)
- `backend/tests/test_models_and_schema.py` (added the 3 payment tables to `EXPECTED_TABLES`)
- `backend/tests/test_ai_config_and_migration.py` (updated expected head to `c4a9d2e6f183` and asserted `c4a9d2e6f183 -> 8f3c1e7a2b94`)

*(Note: Zero files created or modified under `frontend/`. Zero historical migrations modified.)*

---

## 3. Alembic Revision & Migration B Details

- **Revision ID:** `c4a9d2e6f183` (`add_payment_phase_1_tables`)
- **Parent (`down_revision`):** `8f3c1e7a2b94` (`add_finance_approver_role`)
- **Type:** Purely additive (zero edits to existing tables, `spatial_ref_sys = 8500` untouched)
- **Downgrade Guard:** Refuses downgrade with `RuntimeError` if any rows remain in `payment_authorization_events`, `payment_milestone_work_packages`, or `payment_milestones`. On an empty database, drops triggers, functions, indexes, and the 3 tables cleanly.
- **Explicit ≤63-char FK Names:** Used `fk_pmwp_milestone`, `fk_pmwp_work_package`, `fk_pmwp_acc_decision`, `fk_pmwp_acc_submission`, and `fk_pae_geofence_ack_by` identically in ORM models and Migration B to avoid PostgreSQL identifier truncation.

### Observed Round-Trip Results (`infrapulse_migration_test`)
- `upgrade head` (`8f3c1e7a2b94 -> c4a9d2e6f183`): `RC: 0`
- `alembic check`: `RC: 0` (`No new upgrade operations detected.`)
- `triggers`: `[('trg_payment_auth_events_immutable', 'A'), ('trg_payment_auth_events_no_truncate', 'A')]` (`ENABLE ALWAYS`)
- `downgrade 8f3c1e7a2b94`: `RC: 0` (all 3 payment tables removed)
- `PM-M2` Migration A downgrade refusal with active `FINANCE_APPROVER` row: `PASS` (`Cannot downgrade migration '8f3c1e7a2b94'`)
- Re-`upgrade head`: `RC: 0`, `spatial_ref_sys = 8500`, final `alembic check`: `RC: 0`

---

## 4. Database Schema, Constraints & Runtime Privileges

### 4.1 `payment_milestones`
- References: `project_id`, `contractor_id`, `created_by`, `manual_hold_by`, `contractual_verified_by`, `requested_by`, `authorized_by`, `geofence_warning_acknowledged_by`, `cancelled_by` (all `ON DELETE RESTRICT`).
- Financial & state fields: `milestone_code`, `title`, `description`, `contract_reference` (nullable, optional), `amount NUMERIC(18,2) NULL`, `currency_code CHAR(3) NULL`, `status` (`PENDING`, `HELD`, `ELIGIBLE`, `AUTHORIZATION_REQUESTED`, `AUTHORIZED`, `CANCELLED`), `hold_reason_codes_json`, `hold_details_json`, `manual_hold_active/reason/by/at`, `contractual_conditions_met/verified_by/verified_at/verification_notes`, `last_evaluated_at`, `requested_by/at`, `request_idempotency_key/payload_hash`, `authorized_by/at`, `authorize_idempotency_key/payload_hash`, `geofence_warning_acknowledged/by/at`, `cancellation_reason/by/at`, `version`, `created_at`, `updated_at`.
- Key CHECKs: `positive_pm_amount`, `pm_currency_inr_only` (`currency_code IS NULL OR currency_code = 'INR'`), `pm_amount_currency_paired`, `pm_maker_checker_distinct` (`authorized_by <> requested_by`), `pm_positive_version`, `pm_cancelled_reason_required`, `pm_manual_hold_consistency`, `pm_geofence_ack_consistency`.
- Unique indexes: `uq_payment_milestones_project_code_lower`, partial `uq_payment_milestones_project_req_idem`, partial `uq_payment_milestones_project_auth_idem`.

### 4.2 `payment_milestone_work_packages`
- Fields: `milestone_id`, `project_id`, `contractor_id`, `work_package_id`, `is_mandatory` (`DEFAULT true`, `CHECK (is_mandatory IS true)`), `is_active` (`DEFAULT true`), `accepted_decision_id_snapshot`, `accepted_submission_id_snapshot`, `created_by`, `created_at`.
- All FKs strictly `ON DELETE RESTRICT` (verified via `pg_constraint.confdeltype = 'r'`).
- Unique constraints/indexes: `uq_pmwp_milestone_wp (milestone_id, work_package_id)` and partial unique `uq_pmwp_active_work_package (work_package_id) WHERE is_active IS true`.

### 4.3 `payment_authorization_events` (Append-Only Ledger)
- 12 allowed event types (`MILESTONE_CREATED`, `MILESTONE_UPDATED`, `WORK_PACKAGE_LINKED`, `WORK_PACKAGE_UNLINKED`, `CONTRACTUAL_VERIFIED`, `ELIGIBILITY_EVALUATED`, `PAYMENT_MANUAL_HOLD_APPLIED`, `PAYMENT_MANUAL_HOLD_CLEARED`, `AUTHORIZATION_REQUESTED`, `AUTHORIZATION_BLOCKED_HELD`, `MILESTONE_AUTHORIZED`, `MILESTONE_CANCELLED`).
- Snapshots: `amount_snapshot`, `currency_code_snapshot`, `contract_reference_snapshot`, `hold_reason_codes_json`, `previous_manual_hold_active`, `new_manual_hold_active`, `geofence_warning_acknowledged/by/at`, `geofence_advisory_summary_json`, `notes`, `occurred_at`, `request_id`.
- Checks: `pae_positive_amount`, `pae_currency_inr_only`, `pae_amt_curr_paired`, `pae_geofence_ack_valid`, `pae_reason_req_hold_cancel`, `pae_hold_transition_flags`.
- Immutability: SQLAlchemy `before_update`, `before_delete`, and `Session.do_orm_execute` bulk guards (`PaymentAuthorizationEventImmutableError`) + PostgreSQL `ENABLE ALWAYS` triggers (`trg_payment_auth_events_immutable`, `trg_payment_auth_events_no_truncate`, SQLSTATE `42501`).

### 4.4 Verified `infrapulse_runtime` Table Privileges
| Table | `SELECT` | `INSERT` | `UPDATE` | `DELETE` | `TRUNCATE` |
|---|---|---|---|---|---|
| `payment_milestones` | `True` | `True` | `True` | `False` | `False` |
| `payment_milestone_work_packages` | `True` | `True` | `True` | `False` | `False` |
| `payment_authorization_events` | `True` | `True` | `False` | `False` | `False` |

---

## 5. INR-Only Financial Validation

- Implemented in `backend/app/schemas/payment_milestone.py` (`ConfigDict(extra="forbid")`), `payment_milestone_service.py`, and DB CHECK constraints:
  - Exact uppercase `'INR'` only (no auto-uppercasing; `'inr'`, `'USD'`, `'EUR'`, `'ZZZ'`, `'XXX'`, `'XTS'`, `'TRL'`, `'EEK'` all rejected with `422` and DB `IntegrityError`).
  - Rejects `bool`, `float`, `NaN`/`Infinity`, `<= 0`, `> 2` decimal places, and unpaired `(amount, currency_code)`.
  - Fixed-point `Decimal` serialized as 2-decimal string (e.g. `"125000.50"`); `currency_display = {"code": "INR", "symbol": "₹", "locale": "en-IN"}` when configured.
  - Missing `amount` or `currency_code` causes `HELD` with `MISSING_CONTRACT_AMOUNT`.
  - `contract_reference` is optional and never independently blocks eligibility (`PM-E17`).
  - Financial terms and WP bindings lock immutably (`409 MILESTONE_TERMS_LOCKED`) once `AUTHORIZATION_REQUESTED`, `AUTHORIZED`, or `CANCELLED`.
  - Audit event payloads serialize `amount_snapshot` as a 2dp decimal string (never float). Zero FX/exchange-rate support exists.

---

## 6. Deterministic Eligibility Engine & AI / Geofence Guarantees

Implemented in `PaymentMilestoneService._evaluate_milestone_rules()`:
1. Project is `ACTIVE` (`PROJECT_ARCHIVED`).
2. At least one active mandatory linked Work Package exists (`NO_LINKED_WORK_PACKAGES`).
3. Every active WP is `ACCEPTED` with a human `QUALITY_INSPECTOR` `ACCEPTED` decision (`REWORK_REQUIRED` / `PENDING_HUMAN_ACCEPTANCE`).
4. Decision references a valid `SUBMITTED` frozen snapshot with no newer `DRAFT`, `SUBMITTED`, or higher-numbered cycle (`STALE_OR_NEWER_SUBMISSION`).
5. Reuses `resolve_submission_checklist_specs()` from `backend/app/services/evidence_service.py` — every required spec in the frozen snapshot has `STORED` evidence (`EVIDENCE_INCOMPLETE`).
6. Zero open rework or cancelled WP (`REWORK_REQUIRED`).
7. Contractual conditions attested by a `PROJECT_ADMINISTRATOR` (`CONTRACTUAL_CONDITION_UNMET`).
8. Positive `amount` with `currency_code == 'INR'` (`MISSING_CONTRACT_AMOUNT`).
9. No active manual compliance hold (`MANUAL_COMPLIANCE_HOLD`).

- **AI Exclusion Verified:** Static scan across all `backend/app/**/payment_*.py` confirmed **zero code imports or queries** referencing `ai_findings`, `AIFinding`, or `AIInspection` (only 2 docstring comments stating exclusion). Verified by `PM-E1`.
- **Advisory Geofence Verified:** `OUTSIDE_ZONE`, `LOW_ACCURACY`, and `BOUNDARY_UNCERTAIN` never block eligibility. At `authorize`, warnings require explicit `geofence_warning_acknowledged = true` (else `422 GEOFENCE_WARNING_ACKNOWLEDGEMENT_REQUIRED`), persisting matching `True`, `actor_user_id`, UTC `occurred_at`, and warning summary on both `payment_milestones` and `payment_authorization_events` (`PM-E9`). Without warnings, both persist `False`, `None`, `None`, and an empty/no-warning summary (`PM-E18`). No raw GPS lat/lng coordinates are exposed.
- **Read-Time Drift Detection:** `GET /{milestone_id}` calculates `eligibility_stale: bool` non-mutatingly (`PM-E13`).

---

## 7. API Endpoints & Authorization Matrix

Base path: `/api/v1/projects/{project_id}/payment-milestones`

| Method & Path | Permission / Role | Key Rules |
|---|---|---|
| `GET ""` | `payment:read` | `CS` forced to own `contractor_id` (`403` on foreign filter) |
| `POST ""` | `payment:manage` (`PA`) | Active project, active contractor, project/contractor WP match, B3 uniqueness |
| `GET "/{milestone_id}"` | `payment:read` (+ scope) | Milestone-scoped review DTO incl. human QA, evidence metadata, advisory geofence, `eligibility_stale`, events |
| `PATCH "/{milestone_id}"` | `payment:manage` (`PA`) | Optimistic `version`, locked in `AUTHORIZATION_REQUESTED`/`AUTHORIZED`/`CANCELLED` (`409`) |
| `POST "/{milestone_id}/work-packages"` | `payment:manage` (`PA`) | `is_mandatory=true` only (`422`), project/contractor match, locks `2001→2002→2004` |
| `DELETE "/{milestone_id}/work-packages/{work_package_id}"` | `payment:manage` (`PA`) | Soft-deactivates (`is_active=false`), retains history |
| `POST "/{milestone_id}/contractual-verification"` | `payment:manage` (`PA`) | Attests off-platform conditions & re-evaluates |
| `POST "/{milestone_id}/evaluate"` | `payment:evaluate` (`PA`, `FINANCE_APPROVER`) | `CS` denied `403`; terminal states `409` |
| `POST "/{milestone_id}/hold"` | `payment:hold` (`PA`, `FINANCE_APPROVER`) | Non-blank reason (`422`), forces `HELD`, emits `PAYMENT_MANUAL_HOLD_APPLIED`; terminal `409` |
| `POST "/{milestone_id}/hold/clear"` | `payment:hold` (`PA`, `FINANCE_APPROVER`) | Active hold required, resets 4 current fields, emits `PAYMENT_MANUAL_HOLD_CLEARED`, re-evaluates all rules |
| `POST "/{milestone_id}/request-authorization"` | `payment:request_auth` (owning `CS`) | Mandatory `Idempotency-Key`, revalidates (commits `HELD` + `409 MILESTONE_PLACED_ON_HOLD` on regression) |
| `POST "/{milestone_id}/authorize"` | `payment:authorize` (`FINANCE_APPROVER`) | Mandatory `Idempotency-Key`, `authorized_by != requested_by`, revalidates (commits `HELD` + `409`), Q4.1 geofence ack, snapshots bindings |
| `POST "/{milestone_id}/cancel"` | `payment:cancel` (`PA`, `FINANCE_APPROVER`) | Mandatory reason (`422`), pre-`AUTHORIZED` only (`409` after), flips active bindings `is_active=false` |
| `GET "/{milestone_id}/evidence/{evidence_id}/content"` | `payment:read` (+ scope) | Verifies frozen (`SUBMITTED`/`SUPERSEDED`) `STORED` evidence belongs to this milestone (`404` otherwise); reuses `EvidenceService.download_evidence_content()` |

---

## 8. Manual Hold, Cancellation, Idempotency & Locking Summary

- **Manual Holds:** Dedicated `payment:hold` permission; `apply_manual_hold` sets all 4 current fields (`manual_hold_active/reason/by/at`) and appends `PAYMENT_MANUAL_HOLD_APPLIED`; `clear_manual_hold` resets all 4 fields, preserves ledger history, appends `PAYMENT_MANUAL_HOLD_CLEARED`, and re-evaluates every eligibility check (never blindly promotes to `ELIGIBLE`).
- **Cancellation:** Dedicated `payment:cancel` permission (`PA` and `FINANCE_APPROVER`); non-blank reason; pre-`AUTHORIZED` only (`409` after `AUTHORIZED`/`CANCELLED`); flips active associations to `is_active = false` without deletion.
- **Canonical Lock Order:** Strictly `LOCK_NAMESPACE_RESERVATION (2001) → LOCK_NAMESPACE_DEPENDENCY (2002) → LOCK_NAMESPACE_PAYMENT (2004)` verified by spy test (`PM-C7`). `2003` (AI screening) is never acquired.
- **Idempotency:** SHA-256 canonical payload hash + `Idempotency-Key` checked before status guards under locks; identical replay returns `200 UNCHANGED` with zero duplicate events; changed payload or cross-milestone reuse returns `409 IDEMPOTENCY_KEY_CONFLICT`.
- **Atomic `HELD` Persistence:** Pre-request and pre-authorization revalidation failures call `session.commit()` on the `HELD` state + `AUTHORIZATION_BLOCKED_HELD` event + `audit_events` row **before** raising `AppError(409, "MILESTONE_PLACED_ON_HOLD")`.

---

## 9. Immutable Event & Audit Verification

- Every mutation atomically writes both `payment_authorization_events` and sanitized `audit_events` (`PAYMENT_MILESTONE_CREATED`, `PAYMENT_MILESTONE_UPDATED`, `PAYMENT_MILESTONE_WP_LINKED`, `PAYMENT_MILESTONE_WP_UNLINKED`, `PAYMENT_CONTRACTUAL_VERIFIED`, `PAYMENT_ELIGIBILITY_EVALUATED`, `PAYMENT_MANUAL_HOLD_APPLIED`, `PAYMENT_MANUAL_HOLD_CLEARED`, `PAYMENT_AUTHORIZATION_REQUESTED`, `PAYMENT_AUTHORIZATION_BLOCKED_HELD`, `PAYMENT_MILESTONE_AUTHORIZED`, `PAYMENT_MILESTONE_CANCELLED`).
- Runtime role SQLSTATE `42501` verified for `UPDATE`/`DELETE`/`TRUNCATE` on `payment_authorization_events` and `DELETE`/`TRUNCATE` on `payment_milestones` / `payment_milestone_work_packages` (`PM-M7`).
- SQLAlchemy ORM `before_update`, `before_delete`, and bulk `UPDATE`/`DELETE` guards verified (`PM-M8`).
- Sensitive keys (`account_number`, `iban`, `ifsc`, `card_number`, `cvv`, `upi_id`) rejected on write and stripped on read (`PM-M9`).
- Transaction rollback verified to leave zero orphan events (`PM-C6`).

---

## 10. Six-Role RBAC Verification

- `PLATFORM_ADMINISTRATOR`: zero payment operation permissions (`403`), bidirectional separation and `FINANCE_APPROVER` role audit verified (`PM-R9`, `PM-R13`).
- `PROJECT_ADMINISTRATOR`: `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_CANCEL`, `PAYMENT_HOLD`; blocked from `request-authorization`/`authorize` (`PM-R7`).
- `CONTRACTOR_SUPERVISOR`: own-contractor `PAYMENT_READ` and `PAYMENT_REQUEST_AUTH` only; `403` on other contractor, `evaluate`, `hold`, `cancel`, `authorize` (`PM-R5`, `PM-R6`, `PM-R17`).
- `FIELD_ENGINEER` & `QUALITY_INSPECTOR`: zero payment permissions (`403` on all endpoints); `GET /work-packages` leaks zero `currency_code` or amounts (`PM-R3`, `PM-R4`, `PM-R12`).
- `FINANCE_APPROVER`: restricted `PROJECT_READ` + `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, `PAYMENT_HOLD`; strictly denied `PAYMENT_MANAGE`, `PAYMENT_REQUEST_AUTH`, and direct project-wide `/work-packages`, `/evidence/{unlinked}/content`, `/inspection-decisions`, `/audit-events`, `/contractors` (`PM-R8`, `PM-R14`, `PM-R15`, `PM-R16`, `PM-R17`); milestone-scoped frozen evidence download works for linked items (`200`, `private, no-store`) and returns `404` for unlinked items.

---

## 11. Final Backend Test Results & Quality Gates

| Gate / Command | Status | Observed Result |
|---|---|---|
| `alembic -c backend/alembic.ini check` (`infrapulse_migration_test`) | **PASS** | `No new upgrade operations detected.` |
| `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 157 source files` |
| Full `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | **`256 passed, 1 warning in 375.82s (0:06:15)`** (includes 28 new Payment Phase 1 tests across 4 files!) |

**New Increment 2 Test Breakdown (28 collected, all passed):**
- `backend/tests/test_payment_migrations_and_schema.py` — 18 tests (`PM-M1`–`PM-M9`, incl. 12 parametrized `PM-M4` invalid monetary/currency cases)
- `backend/tests/test_payment_eligibility.py` — 6 tests (`PM-E1`–`PM-E18`)
- `backend/tests/test_payment_rbac_api.py` — 2 tests (`PM-R1`–`PM-R17`)
- `backend/tests/test_payment_concurrency.py` — 2 tests (`PM-C1`–`PM-C7`, incl. real multi-threaded `ThreadPoolExecutor` races)

---

## 12. Database Targets & Migration Revisions

| Database | Alembic Revision | `spatial_ref_sys` | Payment Tables Present | Role |
|---|---|---|---|---|
| `infrapulse` (dev) | `2d9ef637df79` (**untouched**) | `8500` | `[]` | Untouched; optional leftover project `7cb938b5-aeec-4db7-93bd-b136bb9363ee` not cleaned up |
| `infrapulse_test` | `c4a9d2e6f183` | `8500` | 3 (`payment_authorization_events`, `payment_milestone_work_packages`, `payment_milestones`) | Backend pytest target (`conftest.py` auto-migrated & granted) |
| `infrapulse_migration_test` | `c4a9d2e6f183` | `8500` | 3 (same as above) | Migration round-trip, downgrade refusal & `alembic check` target |

---

## 13. P0 & Increment 1 Preservation

- 11 of the 12 protected P0 files remain byte-for-byte untouched (`LastWriteTimeUtc` between `2026-12-25T06:06:32Z` and `06:24:29Z`).
- The 12th file, `backend/app/models/__init__.py`, was updated solely as explicitly instructed to register the 3 new Payment Phase 1 ORM models while keeping the docstring count accurate (`28 tables: 25 P0 baseline + 3 Payment Phase 1`).
- Increment 1 migration (`8f3c1e7a2b94`), role matrix, `PlatformAdminService` governance, `MembershipService` restrictions, and frontend role compatibility remain intact and passed full regression (`256/256` backend pytest).
- Zero Git operations performed.

---

## 14. Remaining Limitations & Unresolved Risks

1. **External stakeholder approval not obtained:** Baseline remains team-level student prototype approval by **Harish Kumar S P** (`Team Lead, Tech Igniters`, `2026-12-25`). External client, Finance Department, legal, and production approvals remain outstanding.
2. **Development DB not migrated:** `infrapulse` remains at `2d9ef637df79` (no `FINANCE_APPROVER` role or payment tables yet) pending explicit dev migration.
3. **Pre-existing Vitest test timeout (`CoordinationPage.test.tsx:1137`):** 5 sequential full app/map mounts inside a single `5000ms` test timed out under 44-worker contention and cascaded into `:1244`. Should be refactored into smaller tests separately.
4. **Live authenticated browser E2E not run:** Backend-only Increment 2; no payment UI exists yet (Increment 3).
5. **Alembic `path_separator` warning:** Pre-existing deprecation warning in `backend/alembic.ini`.
6. **Optional dev-DB leftover project `7cb938b5-aeec-4db7-93bd-b136bb9363ee`:** Untouched as instructed.

---

## 15. Explicit Stop Confirmation

- **Increment 3** (payment list/detail screens, Finance Approver workspace, `Payments` navigation tab, frontend payment workflow): **NOT STARTED.**
- **Phase 2** (regulated payment provider integration) & **Phase 3** (provider-managed escrow / conditional payout): **NOT STARTED.**
- Stopping after Payment Phase 1 — Increment 2 as instructed.
