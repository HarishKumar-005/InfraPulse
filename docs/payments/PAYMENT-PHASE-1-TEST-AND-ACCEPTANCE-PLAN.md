# Payment Phase 1 — Test and Acceptance Plan

**Document Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION`** — Companion to Implementation Blueprint *(Zero Tests Executed Yet; External Stakeholder Approval Not Obtained)*  
**Approval Reference:** **B1–B5** (incl. **`INR`-only** amendment to **B2**) approved for the **Virtusa Jatayu Season 6 student prototype** by **Harish Kumar S P (Team Lead, Tech Igniters)** on `2026-12-25` (UTC) in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md)  
**Target Isolation:** Disposable `infrapulse_test` (API/integration tests) and `infrapulse_migration_test` (round-trip migration tests) — **never** run destructive fixtures against dev `infrapulse` and **never** use `--noconftest` on DB-backed tests.

---

## 1. Backend Test Scenarios

### 1.1 Domain Model, Constraints & Migration Tests (`test_payment_migrations_and_schema.py`)
| ID | Scenario | Expected Result |
|---|---|---|
| PM-M1 | `alembic upgrade head → downgrade -1 → upgrade head → check` on `infrapulse_migration_test` | Clean round-trip; `spatial_ref_sys` untouched; `alembic check` reports no drift |
| PM-M2 | Downgrade Migration A while a `FINANCE_APPROVER` membership exists | Fails safely (refuses orphaned role reference) |
| PM-M3 | `roles` CHECK constraint accepts `FINANCE_APPROVER`, rejects arbitrary role | Accepted / `IntegrityError` |
| PM-M4 | `payment_milestones` paired amount/currency checks & **`INR`-only** constraint | Rejects `amount <= 0`, `amount` without `currency_code`, `currency_code` without `amount`, lowercase `'inr'`, any non-`INR` currency code, and unknown/obsolete/test 3-letter codes (`ZZZ`, `XXX`, `XTS`, `TRL`, `EEK`) with `422` / `IntegrityError`; accepts **`'INR'`** with positive exact `Decimal` / `NUMERIC(18,2)` only |
| PM-M5 | DB CHECK `authorized_by <> requested_by` | Rejects direct SQL self-authorization |
| PM-M6 | Partial unique index `uq_pmwp_active_work_package` + `ON DELETE RESTRICT` | Rejects binding same `work_package_id` to two active milestones (`is_active = true`); **allows** re-binding after first milestone is `CANCELLED` (flips `is_active = false`, row retained); deleting a milestone with bindings fails via `ON DELETE RESTRICT` |
| PM-M7 | `infrapulse_runtime` attempts `UPDATE`/`DELETE`/`TRUNCATE` on `payment_authorization_events` or `DELETE`/`TRUNCATE` on `payment_milestones` / `payment_milestone_work_packages` | Rejected with SQLSTATE `42501` (`ENABLE ALWAYS` triggers & grants intact) |
| PM-M8 | SQLAlchemy ORM `before_update`, `before_delete`, and bulk `do_orm_execute` on `PaymentAuthorizationEvent` | Raises immutable error |
| PM-M9 | `audit_sanitizer` rejects forbidden bank/payment keys (`account_number`, `iban`, `ifsc`, `card_number`, `cvv`, `upi_id`) | Raises `ValueError` on write / stripped on read |

### 1.2 Eligibility & Hold Rules Tests (`test_payment_eligibility.py`)
| ID | Scenario | Expected Result |
|---|---|---|
| PM-E1 | **AI Exclusion:** WP is `UNDER_INSPECTION` with `ai_findings` = `VISIBLY_SATISFIED` (confidence `0.99`) | Milestone stays `HELD` (`PENDING_HUMAN_ACCEPTANCE`); AI never queried |
| PM-E2 | All mandatory WPs `ACCEPTED`, valid snapshot, complete evidence, contractual attested, no hold | Transitions to `ELIGIBLE` |
| PM-E3 | 1 of 2 mandatory WPs `ACCEPTED`, 1 `IN_PROGRESS` (**B5**) | `HELD` (`PENDING_HUMAN_ACCEPTANCE`) |
| PM-E4 | Mandatory WP in `REWORK_REQUIRED` | `HELD` (`REWORK_REQUIRED`); clearing rework & reaching `ACCEPTED` unlocks `ELIGIBLE` |
| PM-E5 | Accepted decision references incomplete frozen evidence snapshot | `HELD` (`EVIDENCE_INCOMPLETE`) |
| PM-E6 | Newer `DRAFT` or `SUBMITTED` cycle exists after prior `ACCEPTED` decision | `HELD` (`STALE_OR_NEWER_SUBMISSION`) |
| PM-E7 | `contractual_conditions_met = false` | `HELD` (`CONTRACTUAL_CONDITION_UNMET`) |
| PM-E8 | Manual compliance hold active | `HELD` (`MANUAL_COMPLIANCE_HOLD`) even if all WPs accepted |
| PM-E9 | **Advisory Geofence — Warning Present (B4 / Q4.1–Q4.2):** WP has `OUTSIDE_ZONE` / `LOW_ACCURACY` / `BOUNDARY_UNCERTAIN` geofence check, all QA/evidence/amount rules pass | Still **`ELIGIBLE`**; calling `authorize` **without** `geofence_warning_acknowledged = true` is **blocked**; authorizing **with** explicit `geofence_warning_acknowledged = true` persists `geofence_warning_acknowledged = true`, `geofence_warning_acknowledged_by` (= authorizing `actor_user_id`), and `geofence_warning_acknowledged_at` (UTC, = event `occurred_at`) on **both** `payment_milestones` and immutable `payment_authorization_events` (with `geofence_advisory_summary_json`) |
| PM-E10 | Nullable `amount`, `currency_code`, & `contract_reference` at creation (**B2 / Q2.1–Q2.3**) | Created cleanly in `PENDING`/`HELD`; missing `amount` **or** missing `currency_code` triggers `MISSING_CONTRACT_AMOUNT` and blocks `ELIGIBLE`/`request-authorization`/`authorize`; modifying `amount`/`currency_code`/`contract_reference` once `AUTHORIZATION_REQUESTED`/`AUTHORIZED` returns `409`; `amount_snapshot`, `currency_code_snapshot`, and nullable `contract_reference_snapshot` persisted in events |
| PM-E11 | Archived project | Read-only; all mutations return `409` (`PROJECT_ARCHIVED`) |
| PM-E12 | No linked mandatory WPs / attempt optional `is_mandatory=false` link (**Q5.1**) | `HELD` (`NO_LINKED_WORK_PACKAGES`); `is_mandatory=false` rejected (`422` / CHECK constraint) |
| PM-E13 | WP regresses / un-accepted after milestone already reached `ELIGIBLE` or `AUTHORIZATION_REQUESTED` | `GET` flags `eligibility_stale: true`; calling `request-authorization` or `authorize` revalidates under lock, **commits `HELD` + event rows**, and returns `409` (`MILESTONE_PLACED_ON_HOLD`) |
| PM-E14 | **Manual Hold Application (`POST .../hold`):** Milestone would otherwise be `ELIGIBLE`; `PA` or `FINANCE_APPROVER` applies manual hold with valid non-blank `reason` | Sets `manual_hold_active = true`, stores `manual_hold_reason`, `manual_hold_by` (actor ID), and `manual_hold_at` (UTC); transitions milestone to **`HELD`**; adds **`MANUAL_COMPLIANCE_HOLD`**; creates immutable **`PAYMENT_MANUAL_HOLD_APPLIED`** event (`previous_manual_hold_active = false`, `new_manual_hold_active = true`, matching `actor_user_id`, `actor_role_code`, `notes`, UTC `occurred_at`, `request_id`) |
| PM-E15 | **Manual Hold Clearing (`POST .../hold/clear`):** Milestone has active manual hold; `PA` or `FINANCE_APPROVER` clears hold with valid non-blank `reason` | Sets `manual_hold_active = false` and resets `manual_hold_reason`, `manual_hold_by`, and `manual_hold_at` to `NULL`; preserves original `PAYMENT_MANUAL_HOLD_APPLIED` event intact; creates separate immutable **`PAYMENT_MANUAL_HOLD_CLEARED`** event (`previous_manual_hold_active = true`, `new_manual_hold_active = false`, clear `actor_user_id`, `actor_role_code`, UTC `occurred_at`, mandatory release reason `notes`, `request_id`); re-evaluates **every** eligibility condition (never auto-sets `ELIGIBLE` — stays **`HELD`** if any other check fails, **`ELIGIBLE`** only when all pass) |
| PM-E16 | **Hold During Authorization Request:** Milestone is in `AUTHORIZATION_REQUESTED`; authorized user applies manual hold; `FINANCE_APPROVER` subsequently calls `authorize` | Revalidation under lock `2001 → 2002 → 2004` detects `MANUAL_COMPLIANCE_HOLD`, **blocks authorization**, milestone becomes/remains **`HELD`**, and corresponding immutable event records the transition |
| PM-E17 | **Optional `contract_reference IS NULL` (B2):** Milestone has valid positive `amount` and **`currency_code = 'INR'`**, all other rules pass, and `contract_reference` is `NULL` | Passes the monetary readiness gate; `MISSING_CONTRACT_AMOUNT` is **NOT** raised; milestone reaches **`ELIGIBLE`**; event persists `contract_reference_snapshot = NULL` and `currency_code_snapshot = 'INR'` *(zero invented reference values)* |
| PM-E18 | **Advisory Geofence — No Warning Present (B4 / Q4.1):** All linked evidence items have no advisory geofence warnings (`WITHIN_ZONE` only or none) | `authorize` succeeds with `geofence_warning_acknowledged = false`; both `payment_milestones` and immutable `payment_authorization_events` retain `geofence_warning_acknowledged = false`, `geofence_warning_acknowledged_by = NULL`, `geofence_warning_acknowledged_at = NULL`, and an empty/no-warning `geofence_advisory_summary_json` |

### 1.3 RBAC, Maker-Checker & Isolation Tests (`test_payment_rbac_api.py`)
| ID | Scenario | Expected Result |
|---|---|---|
| PM-R1 | Unauthenticated calls to all payment endpoints | `401` |
| PM-R2 | Non-member / cross-project UUID | `403` / `404` (project existence concealed) |
| PM-R3 | `FIELD_ENGINEER` calls list/detail/create/authorize | `403` on all endpoints |
| PM-R4 | `QUALITY_INSPECTOR` calls payment milestone endpoints | **`403`** by default (**Q1.4** — payment amounts & authorization outcomes hidden from QA) |
| PM-R5 | `CONTRACTOR_SUPERVISOR` A lists/reads Contractor B's milestone | `403` / filtered out of list |
| PM-R6 | `CONTRACTOR_SUPERVISOR` A attempts to create/edit/authorize/cancel | `403` |
| PM-R7 | `PROJECT_ADMINISTRATOR` attempts `request-authorization` or `authorize` | `403` |
| PM-R8 | `FINANCE_APPROVER` attempts `create`, `edit`, `request-authorization`, or `inspection:decide` | `403` |
| PM-R9 | `PLATFORM_ADMINISTRATOR` attempts self-assign/self-revoke **or** assigning `FINANCE_APPROVER` to another active `PLATFORM_ADMINISTRATOR` **or** granting `PLATFORM_ADMINISTRATOR` to an active `FINANCE_APPROVER`; `PROJECT_ADMINISTRATOR` attempts assign/revoke | `403` / `409` explicitly rejected; `PLATFORM_ADMINISTRATOR` assigning/revoking a *different non-platform-admin* user succeeds (including multiple `FINANCE_APPROVER`s on one project per **Q1.3**) |
| PM-R10 | Cross-contractor or cross-project `work_package_id` binding | `422` / `404` |
| PM-R11 | Same user attempts both request and authorize | `403` / `409` (structurally impossible via single-active-role index + explicit check) |
| PM-R12 | `amount` / `currency_code` never appear in `GET /work-packages`, `GET /ai-screening`, or FE API responses | Verified absent |
| PM-R13 | `FINANCE_APPROVER` assignment & revocation immutable audit | Emits `FINANCE_APPROVER_ASSIGNED` / `FINANCE_APPROVER_REVOKED` in `audit_events` with `actor_user_id`, `target_user_id`, `project_id`, `action`, mandatory non-blank `reason` (blank rejected `422`), UTC `occurred_at`, and `request_id` |
| PM-R14 | `FINANCE_APPROVER` least-privilege & unrelated-record denial | Direct reads of project-wide `/work-packages`, `/evidence/{unrelated_id}/content`, `/inspection-decisions`, `/audit-events`, `/contractors`, and unrelated milestone-unlinked records return **`403` / `404`**; linked records succeed only via milestone-scoped DTOs/endpoints |
| PM-R15 | `PAYMENT_CANCEL` RBAC & post-`AUTHORIZED` guard | `PA` and `FINANCE_APPROVER` can cancel pre-`AUTHORIZED` milestones with mandatory non-blank reason (blank → `422`); cancelling `AUTHORIZED` → `409`; `PLATFORM_ADMINISTRATOR`, `CS`, `FE`, `QI` receive `403`; `FINANCE_APPROVER` still receives `403` on `PAYMENT_MANAGE` (`POST`/`PATCH`/contractual-verification) |
| PM-R16 | `PAYMENT_HOLD` Manual Hold Permission Enforcement (`/hold` & `/hold/clear` — Increment 2 scope) | `PA` and `FINANCE_APPROVER` can apply and clear manual holds; `PLATFORM_ADMINISTRATOR`, `CS`, `FE`, and `QI` receive `403`; any user without `PAYMENT_HOLD` cannot use either endpoint; empty or whitespace-only `reason` returns `422`; `AUTHORIZED` and `CANCELLED` milestones reject hold mutations with `409`; `FINANCE_APPROVER` still receives `403` for operations requiring `PAYMENT_MANAGE` |
| PM-R17 | **Exact Six-Role Permission Matrix & Contractor Evaluation Prohibition** | `CONTRACTOR_SUPERVISOR` can read own milestone status and existing eligibility info via `PAYMENT_READ`, but calling `POST .../evaluate` returns **`403`** (lacks `PAYMENT_EVALUATE`) and lacks `PAYMENT_MANAGE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, `PAYMENT_HOLD`; only `PA` and `FINANCE_APPROVER` hold `PAYMENT_EVALUATE`, `PAYMENT_HOLD`, and `PAYMENT_CANCEL`; `FINANCE_APPROVER` lacks `PAYMENT_MANAGE` and `PAYMENT_REQUEST_AUTH`; `PLATFORM_ADMINISTRATOR`, `FIELD_ENGINEER`, and `QUALITY_INSPECTOR` hold zero payment operation permissions |

### 1.4 Idempotency, Concurrency & Audit Tests (`test_payment_concurrency.py`)
| ID | Scenario | Expected Result |
|---|---|---|
| PM-C1 | Sequential replay of `POST .../request-authorization` with identical `Idempotency-Key` & body | `200`, `mutation_status: "UNCHANGED"`, zero duplicate events |
| PM-C2 | Replay of `Idempotency-Key` with modified body | `409` (`IDEMPOTENCY_KEY_CONFLICT`) |
| PM-C3 | Two concurrent `POST .../authorize` requests (same or different keys) | Exactly 1 `AUTHORIZED` transition, 1 `payment_authorization_events` row, 1 `audit_events` row; loser gets `UNCHANGED` (same key) or `409` |
| PM-C4 | Two concurrent `POST /payment-milestones` binding the same `work_package_id` | Exactly 1 succeeds (`201`), 1 fails (`409` / `uq_pmwp_active_work_package`) |
| PM-C5 | Concurrent `cancel` vs `authorize` | Serialized by `LOCK_NAMESPACE_PAYMENT = 2004`; valid final state only, zero torn records |
| PM-C6 | Every mutation emits both `payment_authorization_events` and sanitized `audit_events` atomically | Rollback on error leaves zero orphan rows in either table |
| PM-C7 | Lock-order audit test | Acquires `2001 → 2002 → 2004` strictly (no deadlock with reservation/dependency/AI locks) |

---

## 2. Frontend Test Scenarios (Vitest + RTL + `axe-core`)

| ID | File / Area | Scenario |
|---|---|---|
| PM-F1 | `ProjectSubNav` | `Payments` tab visible to `PA`, `CS`, `FINANCE_APPROVER`; **hidden** from `FIELD_ENGINEER` and `QUALITY_INSPECTOR` (**Q1.4** default) |
| PM-F2 | `PaymentsListPage.test.tsx` | Renders non-settlement disclaimer banner; formats configured amounts as **`₹` (`en-IN` locale / `INR`)**; displays `Not configured` when `amount` is `null` (never `₹0.00`); renders `Authorized (Not Settled)` label; zero `Paid`/`Settled`/`Released` copy |
| PM-F3 | `PaymentMilestoneDetailPage.test.tsx` | Renders structured hold reasons, linked WP human QA decision links, advisory-only geofence warning pill, AI exclusion disclaimer, progressive-disclosure `Technical details` |
| PM-F4 | Role gating | `Create Milestone` shown only to `PA`; `Request Authorization` only to `CS` (own, `ELIGIBLE`); `Authorize` only to `FINANCE_APPROVER` (`AUTHORIZATION_REQUESTED`); `Payments` route blocked for `FE` & `QI` (**Q1.4** default) |
| PM-F5 | Double-submit & idempotency | Sends stable `Idempotency-Key` header on request/authorize; disables button while pending; displays `409` conflict recovery message |
| PM-F6 | `FinanceApproverWorkspace.test.tsx` | Lists pending authorizations across assigned projects; empty state clear |
| PM-F7 | `P1AccessibilityAxe.test.tsx` | Zero critical/serious `axe-core` violations on `/payments` and `/payments/:milestoneId` |

---

## 3. Manual 6-Role Browser E2E Script (Post-Implementation)

1. **`PLATFORM_ADMINISTRATOR`:** Provisions project; verifies self-grant and Platform-Admin-to-Platform-Admin assignment of `FINANCE_APPROVER` are both blocked; invites two eligible non-admin `FINANCE_APPROVER` accounts (**Q1.3**).
2. **`PROJECT_ADMINISTRATOR`:** Creates milestone linked to 2 Contractor A Work Packages (1 `ACCEPTED`, 1 `IN_PROGRESS`) with **`amount = null`**, **`currency_code = null`**, and **`contract_reference = null`** (authoritative contract value not yet available). Confirms milestone remains **`HELD`** with **`MISSING_CONTRACT_AMOUNT`** and **`PENDING_HUMAN_ACCEPTANCE`** (**B2**, **PM-E10**).
3. **`FIELD_ENGINEER`:** Confirms `Payments` tab is hidden and direct route returns `403`; completes the second Work Package and submits evidence containing an **`OUTSIDE_ZONE`** advisory GPS reading.
4. **`QUALITY_INSPECTOR`:** Accepts the second Work Package (`human_decisions` = `ACCEPTED`); confirms `Payments` tab is hidden and direct access returns `403` (**Q1.4** default).
5. **`PROJECT_ADMINISTRATOR`:** Records contractual verification (`contractual_conditions_met = true`) and re-evaluates eligibility → confirms milestone **remains `HELD` (`MISSING_CONTRACT_AMOUNT`)** because no authoritative amount/currency has been entered yet.
6. **`PROJECT_ADMINISTRATOR`:** Supplies an actual authoritative positive contract `amount` and **`currency_code = 'INR'`** (optional `contract_reference` may be supplied when available or left `NULL` — `contract_reference` is display/traceability only and is **not** required for `ELIGIBLE`; UI displays **`₹`** using `en-IN` locale) and re-evaluates eligibility → **only now** transitions to **`ELIGIBLE`**, displaying the non-blocking **`OUTSIDE_ZONE` advisory geofence warning** (**B4**).
7. **`CONTRACTOR_SUPERVISOR`:** Verifies it can view own milestone status/eligibility via `PAYMENT_READ` and receives `403` attempting `POST .../evaluate`; clicks `Request Authorization` → **`AUTHORIZATION_REQUESTED`** (financial terms lock immutably); verifies Contractor B cannot view it.
8. **`FINANCE_APPROVER`:** Logs in, reviews linked human `ACCEPTED` decisions, frozen evidence snapshots, and the **`OUTSIDE_ZONE` advisory geofence warning**. **Explicitly acknowledges the geofence warning** (mandatory **Q4.1** checkbox — `Authorize` button blocked until checked), clicks `Authorize Milestone` → **`AUTHORIZED (Not Settled)`**. Confirms both `payment_milestones` and immutable `payment_authorization_events` persist `geofence_warning_acknowledged = true`, `geofence_warning_acknowledged_by` (= authorizing `actor_user_id`), `geofence_warning_acknowledged_at` (UTC, = transaction `occurred_at`), and `geofence_advisory_summary_json` alongside `amount_snapshot`, `currency_code_snapshot`, and nullable `contract_reference_snapshot`.
9. **`PROJECT_ADMINISTRATOR` / `FINANCE_APPROVER`:** Verifies full chronological trail in `Audit` (PA) and milestone-scoped `payment_authorization_events` (PA / `FINANCE_APPROVER`, IST display, UTC stored).

---

## 4. Acceptance Criteria & Quality Gates

Payment Phase 1 is complete only when:
1. All decisions **B1–B5** (incl. **`INR`-only** **B2** amendment) are recorded as `APPROVED` for the student prototype in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) *(completed `2026-12-25` UTC; external client/Finance/legal approval remains unobtained)*.
2. Backend gates pass: `pytest backend/tests -q` (incl. all `PM-M*`, `PM-E*`, `PM-R*`, `PM-C*` tests), `ruff check backend`, `mypy backend/app`, `alembic check`, and disposable `infrapulse_migration_test` round-trip.
3. Frontend gates pass: `npm run typecheck`, `npm run lint`, `npm test -- --run` (zero failures/timeouts), `npm run build`.
4. Docker Compose stack builds cleanly with zero leaked financial secrets and passes the 6-role browser E2E walkthrough.
5. Zero `SETTLED`/`PAID` states, zero AI-triggered authorizations, and zero regressions in existing coordination, geofence, AI-03, inspection, and audit suites.

---

## 5. Explicitly Deferred Test Scope (Phase 2/3)
- Bank/payment-gateway sandbox webhooks & settlement reconciliation tests.
- Escrow custody and future non-`INR` currency / exchange-rate support (explicitly outside Payment Phase 1 scope — Phase 1 is **`INR`-only**).
- Blockchain/smart-contract/crypto tests (out of scope).
- High-throughput load benchmarks (>100 concurrent approvals/sec).
