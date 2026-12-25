# Payment Phase 1 — Final Design Readiness Report

**Report Date:** 2026-12-25  
**Baseline:** Branch `v5.0`, Commit `9b975b6e3a22a825f69c3fe885ea1e8e41771e00` (with uncommitted P0 closure edits), Alembic Head `2d9ef637df79`  
**Final Readiness Status:** **`READY_FOR_STAKEHOLDER_SIGN_OFF`** *(NOT `READY_FOR_IMPLEMENTATION` — formal human approval of B1–B5 is pending)*  
**Scope:** Documentation-only finalization and design validation. Zero payment migrations, models, schemas, APIs, services, or UI files were created or modified.

> [!IMPORTANT]
> **Governance Separation:** Architecture review passed, and all seven core Payment Phase 1 documents are consistent. However, **architecture readiness is NOT stakeholder approval**. Decisions **B1–B5** remain strictly **`PROPOSED`** pending explicit sign-off by authorized human stakeholders (names, roles, and dates deliberately left blank — never fabricated).

---

## 1. Three-Phase Payment Architecture (Non-Custodial Charter)

InfraPulse **never directly holds, pools, custodies, or controls contractor funds** in any phase.

```mermaid
flowchart LR
    P1["Phase 1: Milestone Eligibility & Payment Authorization<br/>(Non-Custodial, Non-Settlement)<br/>AUTHORIZED != Paid"] --> P2["Phase 2: Regulated Payment Provider Integration<br/>(Licensed Provider / Bank Rails)<br/>Instructions, Webhooks, Reconciliation"]
    P2 --> P3["Phase 3: Provider-Managed Escrow & Conditional Payout<br/>(Bank / Escrow Provider Custody)<br/>InfraPulse = Verification & Orchestration Only"]
```

### Phase 1 — Milestone Eligibility & Payment Authorization
- **Planned capabilities:** Milestone creation/mapping, deterministic eligibility checks, structured hold reasons, contractor authorization requests, separate `FINANCE_APPROVER` decisions, maker-checker enforcement, immutable financial authorization history.
- **Strict exclusions:** Zero bank transfers, zero payment gateway transactions, zero escrow accounts or fund custody, zero automatic settlement, zero AI-driven financial authorization.
- **Meaning of `AUTHORIZED`:** Internal financial authorization **only** — does **not** mean money has moved.

### Phase 2 — Regulated Payment Provider Integration *(Deferred)*
- **Future capabilities:** Evaluate licensed payment providers and banking partners; contractor onboarding/KYC verification; payment instruction APIs; provider transaction references; webhook processing; settlement reconciliation; failure, refund, and reversal handling.
- **Critical selection guardrail:** The selected provider must hold regulatory authorization for every financial activity it performs. **Do not assume an ordinary payment gateway supports escrow or conditional disbursement**; verify contractual and regulatory capabilities prior to vendor selection.

### Phase 3 — Provider-Managed Escrow & Conditional Vendor Payout *(Deferred)*
- **Future capabilities:** Bank or regulated provider managing escrow custody; contractual milestone-based release conditions; authorized conditional release instructions; dispute and compliance holds; refunds, reversals, and release reconciliation; multi-party approvals where required.
- **Role of InfraPulse:** Strictly the operational verification and orchestration layer — **never** the custodian of contractor funds.
- **Unmet external dependencies:** Legal counsel review, regulatory/licensing verification, banking/escrow agreements, vendor KYC/tax compliance, and commercial SLAs are **not yet satisfied**.

---

## 2. Document Suite & Consistency Verification

All seven canonical documents under `docs/payments/` were inspected line-by-line and reconciled:
1. [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) (ADR — **B1–B5** `PROPOSED`)
2. [PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md)
3. [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md)
4. [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md)
5. [PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md](PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md)
6. [PAYMENT-PHASE-1-INCREMENT-1-FINAL-SECURITY-REVIEW.md](PAYMENT-PHASE-1-INCREMENT-1-FINAL-SECURITY-REVIEW.md)
7. [PAYMENT-PHASE-1-FINAL-DESIGN-READINESS-REPORT.md](PAYMENT-PHASE-1-FINAL-DESIGN-READINESS-REPORT.md) *(this report)*

| Consistency Check | Canonical Definition Across All 7 Core Payment Phase 1 Documents | Status |
|---|---|---|
| Advisory Lock Namespace | `LOCK_NAMESPACE_PAYMENT = 2004` (`2003` reserved by `LOCK_NAMESPACE_AI_SCREENING`); acquisition order `2001 → 2002 → 2004` (and `1000 → 1001` for role ops) | **ALIGNED** |
| Association Active Field | `is_active` (`BOOLEAN NOT NULL DEFAULT true`); legacy `is_milestone_active` retired | **ALIGNED** |
| Deletion & History Safety | `ON DELETE RESTRICT` on all payment FKs (`milestone_id`, `work_package_id`, `payment_authorization_events.milestone_id`); zero `ON DELETE CASCADE`; runtime has no `DELETE`/`TRUNCATE` | **ALIGNED** |
| State Machine | `PENDING`, `HELD`, `ELIGIBLE`, `AUTHORIZATION_REQUESTED`, `AUTHORIZED`, `CANCELLED` (no `SETTLED`/`PAID`/`DISBURSED`) | **ALIGNED** |
| Cancel Authority | Explicit **`PAYMENT_CANCEL`** (`payment:cancel`) held by `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` (pre-`AUTHORIZED` only; mandatory non-blank reason; locked `2001→2002→2004`; immutable audit event; `FINANCE_APPROVER` does **not** hold `PAYMENT_MANAGE`) | **ALIGNED** |
| Manual Compliance Hold Authority | Explicit **`PAYMENT_HOLD`** (`payment:hold`) held by `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` only (all other 4 roles excluded; `FINANCE_APPROVER` does **not** hold `PAYMENT_MANAGE`); explicit `POST .../hold` and `POST .../hold/clear` (mandatory non-blank reason; pre-`AUTHORIZED` only; `AUTHORIZED`/`CANCELLED` → `409`; locked `2001→2002→2004`; clearing re-evaluates without auto-`ELIGIBLE`); immutable `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` events | **ALIGNED** |
| Contractual Verification | `PROJECT_ADMINISTRATOR` only (mandatory non-blank notes) | **ALIGNED** |
| Request / Authorize Authority | `CONTRACTOR_SUPERVISOR` (own, `ELIGIBLE`) requests; distinct `FINANCE_APPROVER` (`authorized_by <> requested_by`) authorizes | **ALIGNED** |
| `FIELD_ENGINEER` Visibility | Strictly excluded (`403`; hidden tab) — zero financial leakage | **ALIGNED** |
| `MISSING_CONTRACT_AMOUNT` | Mandatory block preventing `ELIGIBLE`, `request-authorization`, and `authorize` when `amount IS NULL` | **ALIGNED** |
| Mandatory WP Links (**Q5.1**) | All linked Work Packages mandatory in Phase 1 (`CHECK (is_mandatory IS true)`) | **ALIGNED** |
| Geofence Policy (**B4 / Q4.1–Q4.2**) | Advisory only (strict auto-blocking disabled); explicit acknowledgement + actor + UTC timestamp recorded when warnings exist | **ALIGNED** |
| Revalidation & Void Boundary | Revalidate under lock before request & authorize; failures commit `HELD` + events and return `409 MILESTONE_PLACED_ON_HOLD`; future corrections via compensating `AUTHORIZATION_VOIDED`/`_REVERSED` only | **ALIGNED** |

---

## 3. Database & Domain Model Review

- **3 New Payment Tables + 1 Additive `roles` Constraint Extension:**
  - Creates **3 new additive payment tables**: `payment_milestones`, `payment_milestone_work_packages`, and `payment_authorization_events`.
  - Extends the existing **`roles`** table schema additively by updating the `valid_role_code` CHECK constraint to include `'FINANCE_APPROVER'` and idempotently seeding the `'FINANCE_APPROVER'` catalogue row (Migration A).
  - **Previous migration files (`d0cbec7f6c49` → `2d9ef637df79`) must never be modified.**
  - All existing project/user/Work-Package/inspection/audit data and business behavior across the remaining 24 tables are preserved untouched; **no destructive schema changes** are permitted.
- **Double-Claim Prevention:** Partial unique index `uq_pmwp_active_work_package ON payment_milestone_work_packages (work_package_id) WHERE is_active IS true`; cancelling flips `is_active = false` while preserving rows.
- **Immutability:** `payment_authorization_events` protected by SQLAlchemy ORM hooks + PostgreSQL `ENABLE ALWAYS` triggers (`42501`) + `infrapulse_runtime` `SELECT, INSERT` only. `payment_milestones` and `payment_milestone_work_packages` grant `SELECT, INSERT, UPDATE` only (zero `DELETE`/`TRUNCATE`).
- **Financial Term Lock:** `amount`, `currency_code`, `contract_reference`, and linked `work_package` bindings lock immutably once `status IN ('AUTHORIZATION_REQUESTED', 'AUTHORIZED')`.
- **Event Snapshots:** Every event captures `amount_snapshot`, `currency_code_snapshot`, and `contract_reference_snapshot`.

---

## 4. Role, Permission & Immutable Role-Audit Review

- **Proposed Role (`B1`):** Project-scoped `FINANCE_APPROVER` added via `roles.valid_role_code` CHECK update + seed row.
- **Existing Structural Separation:** `user_project_roles.uq_user_project_active_membership` ensures at most one active role per `(user_id, project_id)` — preventing any `FINANCE_APPROVER` from concurrently holding `QUALITY_INSPECTOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, or `PROJECT_ADMINISTRATOR` on the same project.
- **Assign & Revoke Authority:** **`PLATFORM_ADMINISTRATOR` only**, strictly blocking self-assignment and self-revocation (`target_user_id != actor_user_id`).
- **Immutable `FINANCE_APPROVER` Role Audit Events:** Every assignment and revocation writes an append-only `audit_events` row (`FINANCE_APPROVER_ASSIGNED` / `FINANCE_APPROVER_REVOKED`) containing:
  - `actor_user_id` (acting administrator)
  - `target_user_id`
  - `project_id`
  - `action`
  - `reason` (mandatory non-blank string)
  - `occurred_at` (timezone-aware UTC timestamp)
  - `request_id` (correlation ID)
- **Least-Privilege `FINANCE_APPROVER` Access:** Holds **only** `PROJECT_READ` (restricted project-context permission) plus the five payment permissions **`PAYMENT_READ`**, **`PAYMENT_EVALUATE`**, **`PAYMENT_AUTHORIZE`**, **`PAYMENT_CANCEL`** (pre-`AUTHORIZED` only), and **`PAYMENT_HOLD`** (pre-`AUTHORIZED` manual-hold apply/clear only; **no `PAYMENT_MANAGE`**). Neither `PAYMENT_EVALUATE` nor `PAYMENT_MANAGE` is reused for hold operations. No unrestricted project-wide `CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, or `AUDIT_READ` — financial review accesses strictly linked records via milestone-scoped endpoints.
- **`QUALITY_INSPECTOR` Financial Insulation (`Q1.4`):** Zero payment permissions by default; payment amounts and authorization outcomes are hidden from QA unless stakeholders approve a documented business requirement.
- **Bidirectional `PLATFORM_ADMINISTRATOR` Separation (`Q1.1`):** Active `PLATFORM_ADMINISTRATOR` users **cannot** receive `FINANCE_APPROVER` (`409`), even from a *different* Platform Admin, and active `FINANCE_APPROVER` users **cannot** be granted `PLATFORM_ADMINISTRATOR` (`409`).
- **Project Isolation & Multiple Approvers:** Multi-project service uses separate project-scoped `user_project_roles` memberships (**Q1.2**); **multiple `FINANCE_APPROVER` memberships may exist per project**, with **one distinct `FINANCE_APPROVER` required per authorization request** (**Q1.3**).

---

## 5. Currency Validation Strategy (ISO 4217 Safeguard)

- **Regex alone is rejected as insufficient.** `CHECK (currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$')` serves purely as DB syntax defense-in-depth.
- **Authoritative Backend Allowlist:** Pydantic/service layer must validate `currency_code` against a **maintained, versioned ISO 4217 active currency-code allowlist** sourced from the official **SIX Group / ISO 4217 Maintenance Agency List One** (documented source URL/version/update date; reviewed semi-annually or per release cycle).
- **Rejections:** Unknown codes (`ZZZ`), obsolete currencies (`TRL`, `EEK`, `VEB`), non-currency/test codes (`XXX`, `XTS`), and unsupported codes return `422`.
- **Precision:** Exact fixed-point `NUMERIC(18, 2)` in PostgreSQL and `Decimal` in Python (never `float`/`double`). Zero fabricated or inferred contract amounts.

---

## 6. Eligibility & Authorization Invariants Verified in Design

All **12** invariants are unambiguously specified across ADR, Blueprint, Concept Spec, and Test Plan:
1. Project is `ACTIVE`.
2. At least 1 linked Work Package exists.
3. Every linked Work Package is mandatory in Phase 1 (`is_mandatory = true`).
4. Every linked Work Package has a genuine `QUALITY_INSPECTOR` `ACCEPTED` decision (`human_decisions`).
5. Mandatory evidence is complete against the frozen `SUBMITTED` checklist snapshot (reusing `resolve_submission_checklist_specs()`).
6. Zero unresolved rework or newer unaccepted submission (`STALE_OR_NEWER_SUBMISSION`).
7. Contractual conditions explicitly attested by `PROJECT_ADMINISTRATOR`.
8. Valid `amount > 0` and maintained ISO 4217 `currency_code` present before `ELIGIBLE`, `request-authorization`, and `authorize` (`MISSING_CONTRACT_AMOUNT`).
9. Manual compliance holds respected (`MANUAL_COMPLIANCE_HOLD`).
10. Geofence anomalies remain advisory by default (strict mode disabled), with explicit acknowledgement + actor + UTC timestamp persisted when warnings exist.
11. AI scores, `ai_findings`, and AI explanations **never** authorize payment or enter eligibility queries.
12. All conditions revalidated atomically under locks `2001 → 2002 → 2004` before both `request-authorization` and `authorize`; failures commit `HELD` + events and return `409 MILESTONE_PLACED_ON_HOLD`.

Additional safeguards preserved: maker-checker (`authorized_by <> requested_by`), `Idempotency-Key` + SHA-256 payload-hash conflict detection (`409`), append-only financial ledger, zero silent modification of `AUTHORIZED` records, future void/reversal via compensating events only, and defensive `audit_sanitizer.py` keys (`account_number`, `routing_number`, `iban`, `ifsc`, `upi_id`, `card_number`, `cvv`, `beneficiary_account`, `bank_account`).

---

## 7. Provider Selection Considerations (Phase 2 / Phase 3 Future)

Before selecting any regulated provider or banking partner in Phase 2/3, evaluate and document:
- Specific regulatory license/authorization covering fund collection, disbursement, or escrow custody in the operating jurisdiction (e.g., RBI-regulated escrow/PA-PG frameworks in India or equivalent locally).
- Native support for conditional milestone releases, partial/full refunds, reversals, and webhook signing/idempotency.
- Vendor KYC/AML onboarding, tax withholding responsibilities, data residency, settlement SLA, and contractual dispute/insolvency ring-fencing.

---

## 8. Remaining Business Decisions (All `PROPOSED` — None Approved)

| Decision | Baseline Summary | Status | Approver / Date |
|---|---|---|---|
| **B1** | New project-scoped `FINANCE_APPROVER`; `PLATFORM_ADMIN` assign/revoke only (anti-self & bidirectional Platform-Admin exclusion, immutable audit); least-privilege milestone-scoped access (`PROJECT_READ` + `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, **`PAYMENT_HOLD`**; **no `PAYMENT_MANAGE`**); `PA` retains `PAYMENT_MANAGE`, `PAYMENT_CANCEL`, receives **`PAYMENT_HOLD`**; `QI` excluded from payment amounts (**Q1.4**); multi-project (**Q1.2**); **multiple `FINANCE_APPROVER` memberships may exist per project, 1 distinct required per authorization request** (**Q1.3**) | `PROPOSED` | *Pending* |
| **B2** | Nullable `amount`/`currency`/`contract_ref` at creation; `MISSING_CONTRACT_AMOUNT` blocks auth; maintained ISO 4217 allowlist; lock at `AUTHORIZATION_REQUESTED`; event snapshots | `PROPOSED` | *Pending* |
| **B3** | One active milestone per Work Package (`is_active`), `ON DELETE RESTRICT`, cancelled history preserved | `PROPOSED` | *Pending* |
| **B4** | Advisory geofence only; strict auto-blocking disabled; explicit acknowledgement recorded when warnings exist | `PROPOSED` | *Pending* |
| **B5** | All linked Work Packages mandatory (`is_mandatory = true`) and must be `ACCEPTED` | `PROPOSED` | *Pending* |

---

## 9. Testing, Acceptance & Implementation Dependencies

- **Test Plan Ready (Proposed, Unexecuted):** [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md) covers `PM-M1`–`PM-M9`, `PM-E1`–`PM-E16`, `PM-R1`–`PM-R16`, `PM-C1`–`PM-C7`, `PM-F1`–`PM-F7`, and a corrected 9-step 6-role manual browser E2E script.
- **Explicit Implementation Dependencies:**
  1. Formal written approval of **B1–B5** (and any amendments) in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md).
  2. Clean handling of the P0-disclosed leftover dev-DB test project (`7cb938b5-aeec-4db7-93bd-b136bb9363ee`) via owner admin access (optional hygiene prior to migration testing).
  3. Commit/checkpoint decision for existing uncommitted `v5.0` P0 hardening edits before starting Payment Phase 1 migrations.

---

## 10. Recommended Next Implementation Milestone (After Sign-Off)

**`Payment Phase 1 — Increment 1: Migration A (FINANCE_APPROVER role + RBAC + anti-self-assign/revoke + immutable role audit)`**  
Follow with **Increment 2** (Migration B tables + triggers + grants + ISO 4217 validator + eligibility/authorization service & API) and **Increment 3** (Frontend `PaymentsListPage`, `PaymentMilestoneDetailPage`, `FinanceApproverWorkspace`, `axe-core` & 6-role E2E).
