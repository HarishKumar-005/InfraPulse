# Payment Phase 1 — Test and Acceptance Plan

**Document Status:** **`PROPOSED` — Companion to Implementation Blueprint (Zero Tests Executed Yet)**  
**Prerequisite:** Approval of [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) (**B1–B5**) and implementation of [PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md)  
**Target Isolation:** Disposable `infrapulse_test` (API/integration tests) and `infrapulse_migration_test` (round-trip migration tests) — **never** run destructive fixtures against dev `infrapulse` and **never** use `--noconftest` on DB-backed tests.

---

## 1. Backend Test Scenarios

### 1.1 Domain Model, Constraints & Migration Tests (`test_payment_migrations_and_schema.py`)
| ID | Scenario | Expected Result |
|---|---|---|
| PM-M1 | `alembic upgrade head → downgrade -1 → upgrade head → check` on `infrapulse_migration_test` | Clean round-trip; `spatial_ref_sys` untouched; `alembic check` reports no drift |
| PM-M2 | Downgrade Migration A while a `FINANCE_APPROVER` membership exists | Fails safely (refuses orphaned role reference) |
| PM-M3 | `roles` CHECK constraint accepts `FINANCE_APPROVER`, rejects arbitrary role | Accepted / `IntegrityError` |
| PM-M4 | `payment_milestones` paired amount/currency checks | Rejects `amount <= 0`, `amount` without `currency_code`, `currency_code` without `amount`, lowercase currency |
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
| PM-E9 | **Advisory Geofence (B4 / Q4.1–Q4.2):** WP has `OUTSIDE_ZONE` / `LOW_ACCURACY` geofence check, all QA/evidence/amount rules pass | Still **`ELIGIBLE`**; `authorize` requires explicit `geofence_warning_acknowledged = true` and records actor/timestamp in `payment_authorization_events` |
| PM-E10 | Nullable `amount` & `contract_reference` at creation (**B2 / Q2.1–Q2.3**) | Created cleanly in `PENDING`/`HELD`; missing `amount` triggers `MISSING_CONTRACT_AMOUNT` and blocks `ELIGIBLE`/`request-authorization`/`authorize`; modifying `amount`/`currency_code`/`contract_reference` once `AUTHORIZATION_REQUESTED`/`AUTHORIZED` returns `409`; `amount_snapshot` + `currency_code_snapshot` persisted in events |
| PM-E11 | Archived project | Read-only; all mutations return `409` (`PROJECT_ARCHIVED`) |
| PM-E12 | No linked mandatory WPs / attempt optional `is_mandatory=false` link (**Q5.1**) | `HELD` (`NO_LINKED_WORK_PACKAGES`); `is_mandatory=false` rejected (`422` / CHECK constraint) |
| PM-E13 | WP regresses / un-accepted after milestone already reached `ELIGIBLE` or `AUTHORIZATION_REQUESTED` | `GET` flags `eligibility_stale: true`; calling `request-authorization` or `authorize` revalidates under lock, **commits `HELD` + event rows**, and returns `409` (`MILESTONE_PLACED_ON_HOLD`) |

### 1.3 RBAC, Maker-Checker & Isolation Tests (`test_payment_rbac_api.py`)
| ID | Scenario | Expected Result |
|---|---|---|
| PM-R1 | Unauthenticated calls to all payment endpoints | `401` |
| PM-R2 | Non-member / cross-project UUID | `403` / `404` (project existence concealed) |
| PM-R3 | `FIELD_ENGINEER` calls list/detail/create/authorize | `403` on all endpoints |
| PM-R4 | `QUALITY_INSPECTOR` reads milestones | `200` (read-only); `403` on create, hold, request-auth, authorize, cancel |
| PM-R5 | `CONTRACTOR_SUPERVISOR` A lists/reads Contractor B's milestone | `403` / filtered out of list |
| PM-R6 | `CONTRACTOR_SUPERVISOR` A attempts to create/edit/authorize/cancel | `403` |
| PM-R7 | `PROJECT_ADMINISTRATOR` attempts `request-authorization` or `authorize` | `403` |
| PM-R8 | `FINANCE_APPROVER` attempts `create`, `edit`, `request-authorization`, or `inspection:decide` | `403` |
| PM-R9 | `PLATFORM_ADMINISTRATOR` attempts self-assign/self-revoke of `FINANCE_APPROVER`; `PROJECT_ADMINISTRATOR` attempts to assign/revoke `FINANCE_APPROVER` | `403` / `409` explicitly rejected; `PLATFORM_ADMINISTRATOR` assigning a *different* user succeeds |
| PM-R10 | Cross-contractor or cross-project `work_package_id` binding | `422` / `404` |
| PM-R11 | Same user attempts both request and authorize | `403` / `409` (structurally impossible via single-active-role index + explicit check) |
| PM-R12 | `amount` / `currency_code` never appear in `GET /work-packages`, `GET /ai-screening`, or FE API responses | Verified absent |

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
| PM-F1 | `ProjectSubNav` | `Payments` tab visible to `PA`, `CS`, `QI`, `FINANCE_APPROVER`; **hidden** from `FIELD_ENGINEER` |
| PM-F2 | `PaymentsListPage.test.tsx` | Renders non-settlement disclaimer banner; displays `Not configured` when `amount` is `null`; renders `Authorized (Not Settled)` label; zero `Paid`/`Settled`/`Released` copy |
| PM-F3 | `PaymentMilestoneDetailPage.test.tsx` | Renders structured hold reasons, linked WP human QA decision links, advisory-only geofence warning pill, AI exclusion disclaimer, progressive-disclosure `Technical details` |
| PM-F4 | Role gating | `Create Milestone` shown only to `PA`; `Request Authorization` only to `CS` (own, `ELIGIBLE`); `Authorize` only to `FINANCE_APPROVER` (`AUTHORIZATION_REQUESTED`); read-only for `QI` |
| PM-F5 | Double-submit & idempotency | Sends stable `Idempotency-Key` header on request/authorize; disables button while pending; displays `409` conflict recovery message |
| PM-F6 | `FinanceApproverWorkspace.test.tsx` | Lists pending authorizations across assigned projects; empty state clear |
| PM-F7 | `P1AccessibilityAxe.test.tsx` | Zero critical/serious `axe-core` violations on `/payments` and `/payments/:milestoneId` |

---

## 3. Manual 6-Role Browser E2E Script (Post-Implementation)

1. **`PLATFORM_ADMINISTRATOR`:** Provisions project & verifies self-grant of `FINANCE_APPROVER` is blocked; invites separate `FINANCE_APPROVER` user.
2. **`PROJECT_ADMINISTRATOR`:** Creates milestone linked to 2 Contractor A Work Packages (1 `ACCEPTED`, 1 `IN_PROGRESS`), leaves `amount = null` (**B2**), confirms `HELD` (`PENDING_HUMAN_ACCEPTANCE`).
3. **`FIELD_ENGINEER`:** Confirms `Payments` tab hidden and direct route blocked; completes second WP and submits evidence with an `OUTSIDE_ZONE` advisory GPS reading.
4. **`QUALITY_INSPECTOR`:** Accepts second WP (`human_decisions` = `ACCEPTED`); opens `Payments` read-only and verifies zero approve buttons.
5. **`PROJECT_ADMINISTRATOR`:** Attests contractual conditions, clicks `Re-evaluate` → confirms **`ELIGIBLE`** with non-blocking advisory geofence warning (**B4**).
6. **`CONTRACTOR_SUPERVISOR`:** Clicks `Request Authorization` → `AUTHORIZATION_REQUESTED`; verifies Contractor B cannot view it.
7. **`FINANCE_APPROVER`:** Logs in, reviews linked human decisions & advisory geofence warning, acknowledges if **Q4.1** applies, clicks `Authorize Milestone` → **`AUTHORIZED (Not Settled)`**.
8. **`PROJECT_ADMINISTRATOR` / `QUALITY_INSPECTOR`:** Verifies full chronological trail in `Audit` and `payment_authorization_events` (IST display, UTC stored).

---

## 4. Acceptance Criteria & Quality Gates

Payment Phase 1 is complete only when:
1. All decisions **B1–B5** (and open sub-questions **Q1.1–Q5.1**) are explicitly marked `APPROVED` in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md).
2. Backend gates pass: `pytest backend/tests -q` (incl. all `PM-M*`, `PM-E*`, `PM-R*`, `PM-C*` tests), `ruff check backend`, `mypy backend/app`, `alembic check`, and disposable `infrapulse_migration_test` round-trip.
3. Frontend gates pass: `npm run typecheck`, `npm run lint`, `npm test -- --run` (zero failures/timeouts), `npm run build`.
4. Docker Compose stack builds cleanly with zero leaked financial secrets and passes the 6-role browser E2E walkthrough.
5. Zero `SETTLED`/`PAID` states, zero AI-triggered authorizations, and zero regressions in existing coordination, geofence, AI-03, inspection, and audit suites.

---

## 5. Explicitly Deferred Test Scope (Phase 2/3)
- Bank/payment-gateway sandbox webhooks & settlement reconciliation tests.
- Escrow custody & multi-currency FX rounding tests.
- Blockchain/smart-contract/crypto tests (out of scope).
- High-throughput load benchmarks (>100 concurrent approvals/sec).
