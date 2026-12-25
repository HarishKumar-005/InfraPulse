# Payment Phase 1 — Final Design Readiness Report

**Report Date:** 2026-12-25  
**Baseline:** Branch `v5.0`, Commit `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (`Approved payment docs`; P0 hardening preserved intact in commit `399213a`), Alembic Head `2d9ef637df79`  
**Prerequisite B Status:** **`P0_BASELINE_PRESERVED`** *(Verified clean working tree; zero direct file overlap with Increment 1)*  
**Final Readiness Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION`** *(Project-level team approval for the **Virtusa Jatayu Season 6 student prototype** recorded on `2026-12-25` UTC by **Harish Kumar S P, Team Lead, Tech Igniters**; **external client/Finance/legal stakeholder approval has NOT been obtained**)*  
**Scope:** Documentation-only finalization, approval recording, and **`INR`-only** amendment. Zero payment migrations, models, schemas, APIs, services, or UI files were created or modified.

> [!IMPORTANT]
> **Approval Scope & Limitation:** Decisions **B1–B5** (including the **`INR`-only** amendment to **B2**) are **`APPROVED`** solely as the **InfraPulse project team's design baseline for the student prototype** in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md). **External stakeholder approval has not been obtained because no external stakeholder is currently available.** Formal production/business approval remains separate and required before any production or commercial deployment. Zero additional approvers, names, roles, or signatures are asserted.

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
1. [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) (ADR — **B1–B5** `APPROVED` *(student prototype baseline; external approval not obtained)*)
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
| Manual Compliance Hold Authority | Explicit **`PAYMENT_HOLD`** (`payment:hold`) held by `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` only (all other 4 roles excluded; `FINANCE_APPROVER` does **not** hold `PAYMENT_MANAGE`); four current-state columns (`manual_hold_active`, `manual_hold_reason`, `manual_hold_by`, `manual_hold_at`) matched identically across Blueprint & Milestone Spec; explicit `POST .../hold` (sets all 4 fields) and `POST .../hold/clear` (confirms active hold, resets to `false`/`NULL`; mandatory non-blank reason; pre-`AUTHORIZED` only; `AUTHORIZED`/`CANCELLED` → `409`; locked `2001→2002→2004`; re-evaluates without auto-`ELIGIBLE`); immutable `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` events preserve complete hold history | **ALIGNED** |
| Contractual Verification | `PROJECT_ADMINISTRATOR` only (mandatory non-blank notes) | **ALIGNED** |
| Request / Authorize Authority | `CONTRACTOR_SUPERVISOR` (own, `ELIGIBLE`) requests; distinct `FINANCE_APPROVER` (`authorized_by <> requested_by`) authorizes | **ALIGNED** |
| `FIELD_ENGINEER` Visibility | Strictly excluded (`403`; hidden tab) — zero financial leakage | **ALIGNED** |
| `MISSING_CONTRACT_AMOUNT` | Mandatory block preventing `ELIGIBLE`, `request-authorization`, and `authorize` when `amount IS NULL` or `currency_code IS NULL` (`contract_reference IS NULL` alone is **not** an independent eligibility failure or hold gate) | **ALIGNED** |
| Mandatory WP Links (**Q5.1**) | All linked Work Packages mandatory in Phase 1 (`CHECK (is_mandatory IS true)`) | **ALIGNED** |
| Geofence Policy (**B4 / Q4.1–Q4.2**) | Advisory only (strict auto-blocking disabled); explicit `geofence_warning_acknowledged`, `_by`, `_at` stored on both `payment_milestones` (current/latest) and immutable `payment_authorization_events` (authoritative snapshot with `geofence_advisory_summary_json`); `false`/`NULL`/`NULL` when no warning exists | **ALIGNED** |
| Six-Role Evaluation Permission | Only `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` hold `PAYMENT_EVALUATE`; `CONTRACTOR_SUPERVISOR` views own status/eligibility via `PAYMENT_READ` only (`403` on `POST .../evaluate`); `PLATFORM_ADMIN`, `FE`, `QI` hold zero payment op permissions | **ALIGNED** |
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
- **Event Snapshots, Hold History & Geofence Acknowledgement Separation:** Every event captures `amount_snapshot`, `currency_code_snapshot`, and nullable `contract_reference_snapshot`. The four `payment_milestones` manual-hold columns (`manual_hold_active`, `manual_hold_reason`, `manual_hold_by`, `manual_hold_at`) hold only the **current active hold state** (reset to `false`/`NULL` when cleared), while append-only `payment_authorization_events` (`PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED`, incl. `actor_role_code`, `previous_manual_hold_active`, `new_manual_hold_active`, `notes`, UTC `occurred_at`, `request_id`) permanently preserves complete hold/release history. Similarly, `geofence_warning_acknowledged`, `geofence_warning_acknowledged_by`, and `geofence_warning_acknowledged_at` appear on both `payment_milestones` (current/latest authorization state) and immutable `payment_authorization_events` (authoritative historical snapshot alongside `geofence_advisory_summary_json`; `false`/`NULL`/`NULL` when no warning exists).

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
- **Least-Privilege `FINANCE_APPROVER` Access:** Holds **only** `PROJECT_READ` (restricted project-context permission) plus the five payment permissions **`PAYMENT_READ`**, **`PAYMENT_EVALUATE`**, **`PAYMENT_AUTHORIZE`**, **`PAYMENT_CANCEL`** (pre-`AUTHORIZED` only), and **`PAYMENT_HOLD`** (pre-`AUTHORIZED` manual-hold apply/clear only; **no `PAYMENT_MANAGE`** and **no `PAYMENT_REQUEST_AUTH`**). Neither `PAYMENT_EVALUATE` nor `PAYMENT_MANAGE` is reused for hold operations. No unrestricted project-wide `CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, or `AUDIT_READ` — financial review accesses strictly linked records via milestone-scoped endpoints. `CONTRACTOR_SUPERVISOR` holds `PAYMENT_READ` and `PAYMENT_REQUEST_AUTH` (own contractor only; **no `PAYMENT_EVALUATE`**). `PLATFORM_ADMINISTRATOR` and `FIELD_ENGINEER` hold zero payment operation permissions.
- **`QUALITY_INSPECTOR` Financial Insulation (`Q1.4`):** Zero payment permissions by default; payment amounts and authorization outcomes are hidden from QA unless stakeholders approve a documented business requirement.
- **Bidirectional `PLATFORM_ADMINISTRATOR` Separation (`Q1.1`):** Active `PLATFORM_ADMINISTRATOR` users **cannot** receive `FINANCE_APPROVER` (`409`), even from a *different* Platform Admin, and active `FINANCE_APPROVER` users **cannot** be granted `PLATFORM_ADMINISTRATOR` (`409`).
- **Project Isolation & Multiple Approvers:** Multi-project service uses separate project-scoped `user_project_roles` memberships (**Q1.2**); **multiple `FINANCE_APPROVER` memberships may exist per project**, with **one distinct `FINANCE_APPROVER` required per authorization request** (**Q1.3**).

---

## 5. Currency Strategy (`INR`-Only in Payment Phase 1)

- **Sole Supported Currency:** Indian Rupees (**`INR`**) is the **only** supported currency in Payment Phase 1.
- **Database & API Enforcement:** `CHECK (currency_code IS NULL OR currency_code = 'INR')` paired with `amount` nullability (`(amount IS NULL AND currency_code IS NULL) OR (amount IS NOT NULL AND currency_code IS NOT NULL)`). Backend Pydantic/service validation rejects **every** value other than `'INR'` with `422` (including non-`INR` codes, lowercase values, obsolete codes, unknown codes, and test codes).
- **UI Formatting:** Currency symbol **`₹`** using Indian locale (**`en-IN`**, `Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })`). When `amount` is `NULL`, render `"Not configured (pending authoritative contract source)"` (never `₹0.00`).
- **Precision:** Exact fixed-point `NUMERIC(18, 2)` in PostgreSQL and `Decimal` in Python (never `float`/`double`). Zero fabricated or inferred contract amounts.
- **Deferred Outside Phase 1:** Any non-`INR` currency or exchange-rate conversion support is explicitly **outside Payment Phase 1 scope**.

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
8. Valid `amount > 0` and **`currency_code = 'INR'`** (**Indian Rupees / `₹` only in Phase 1**) present before `ELIGIBLE`, `request-authorization`, and `authorize` (`MISSING_CONTRACT_AMOUNT`; `contract_reference` is optional display/traceability metadata only and is **not** an eligibility gate).
9. Manual compliance holds respected (`MANUAL_COMPLIANCE_HOLD`).
10. Geofence anomalies remain advisory by default (strict mode disabled), with explicit `geofence_warning_acknowledged`, `_by`, `_at`, and `geofence_advisory_summary_json` persisted on both `payment_milestones` and immutable `payment_authorization_events` when warnings exist (`false`/`NULL`/`NULL` when no warning exists).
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

## 8. Approved Prototype Business Decisions (`APPROVED` — External Approval Not Obtained)

| Decision | Baseline Summary | Status | Approver / Date (UTC) |
|---|---|---|---|
| **B1** | New project-scoped `FINANCE_APPROVER`; `PLATFORM_ADMIN` assign/revoke only (anti-self & bidirectional Platform-Admin exclusion, immutable audit); least-privilege milestone-scoped access (`PROJECT_READ` + `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, **`PAYMENT_HOLD`**; **no `PAYMENT_MANAGE`**); `PA` retains `PAYMENT_MANAGE`, `PAYMENT_CANCEL`, receives **`PAYMENT_HOLD`**; `QI` excluded from payment amounts (**Q1.4**); multi-project (**Q1.2**); **multiple `FINANCE_APPROVER` memberships may exist per project, 1 distinct required per authorization request** (**Q1.3**) | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B2** | Nullable `amount`/`currency_code`/`contract_reference` at creation; **`INR` (`₹`, `en-IN` locale) is the only supported Phase 1 currency**; missing `amount` or `currency_code` triggers `MISSING_CONTRACT_AMOUNT` and blocks auth (`contract_reference` optional/non-gating display & traceability only); lock at `AUTHORIZATION_REQUESTED`; event snapshots | `APPROVED` *(prototype, amended)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B3** | One active milestone per Work Package (`is_active`), `ON DELETE RESTRICT`, cancelled history preserved | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B4** | Advisory geofence only; strict auto-blocking disabled; explicit `geofence_warning_acknowledged`, `_by`, `_at`, and summary persisted on milestone & immutable event when warnings exist (`false`/`NULL`/`NULL` when none) | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B5** | All linked Work Packages mandatory (`is_mandatory = true`) and must be `ACCEPTED` | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |

*External client, Finance Department, legal authority, and independent business stakeholder approval has **not** been obtained because no external stakeholder is currently available.*

---

## 9. Testing, Acceptance & Implementation Dependencies

- **Test Plan Ready (Unexecuted):** [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md) covers `PM-M1`–`PM-M9`, `PM-E1`–`PM-E18`, `PM-R1`–`PM-R17`, `PM-C1`–`PM-C7`, `PM-F1`–`PM-F7`, and a corrected 9-step 6-role manual browser E2E script.
- **Explicit Implementation Prerequisites:**
  1. **Prerequisite A — Team-Level Prototype Approval *(Completed `2026-12-25` UTC — External Approval Not Obtained)*:** **B1–B5** (incl. **`INR`-only** **B2** amendment) approved for the **Virtusa Jatayu Season 6 student prototype** by **Harish Kumar S P (Team Lead, Tech Igniters)** in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md). External client/Finance/legal approval remains unobtained and is required prior to any production/commercial rollout.
  2. **Prerequisite B — P0 Baseline Checkpoint *(Satisfied — `P0_BASELINE_PRESERVED`, `2026-12-25` UTC)*:** Verified against live `v5.0` `HEAD` `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (`git status --short` clean; all 12 P0 hardening/audit files preserved intact inside commit `399213a` and verified on disk). Explicit protection decision **`P0_BASELINE_PRESERVED`** approved by **Harish Kumar S P (Team Lead, Tech Igniters)**. **Zero direct file overlap** exists between the 12 P0 files and Increment 1's 16 target files + Migration A (`backend/app/models/__init__.py` is an adjacent touchpoint only in **Increment 2** when registering the 3 new ORM models).
  3. **Prerequisite C — Development Database Cleanup *(Optional Hygiene, Non-Equivalent)*:** Owner-admin cleanup of the P0-disclosed leftover dev-DB test project (`7cb938b5-aeec-4db7-93bd-b136bb9363ee`) is optional hygiene prior to migration testing and is **not** equivalent to Prerequisite A or Prerequisite B.

---

## 10. Next Implementation Milestone

**`Payment Phase 1 — Increment 1: Migration A (FINANCE_APPROVER role + RBAC incl. PAYMENT_HOLD/PAYMENT_CANCEL registration + anti-self/bidirectional separation + immutable role audit)`**  
Follow with **Increment 2** (Migration B tables + triggers + grants + `INR`-only validator + eligibility/authorization/hold/clear APIs) and **Increment 3** (Frontend `PaymentsListPage` with `₹`/`en-IN` formatting, `PaymentMilestoneDetailPage`, `FinanceApproverWorkspace`, `axe-core` & 6-role E2E).
