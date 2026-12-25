# Payment Phase 1 — Increment 1 Final RBAC Security Review

**Review Date:** 2026-12-25  
**Baseline:** Implementation target `v5.0` HEAD `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (`P0_BASELINE_PRESERVED`; P0 hardening preserved intact in `399213a`; historical review baseline `9b975b6e3a22a825f69c3fe885ea1e8e41771e00`), Alembic Head `2d9ef637df79`  
**Scope:** Documentation-only RBAC security review of Increment 1 (`FINANCE_APPROVER` role & governance). Zero application source code, migrations, models, APIs, UI, or Git state modified.  
**Final Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION`** *(All **B1–B5** decisions **`APPROVED`** for the Virtusa Jatayu Season 6 student prototype by **Harish Kumar S P, Team Lead, Tech Igniters** on `2026-12-25` UTC; external client/Finance/legal stakeholder approval has **NOT** been obtained)*

---

## 1. Security Findings & Corrections Applied

| # | Severity | Finding in Prior Draft | Correction Applied | Documents Updated |
|---|---|---|---|---|
| **SR-1** | **High** | Anti-self-assignment (`target_user_id != actor_user_id`) prevented a `PLATFORM_ADMINISTRATOR` from assigning themselves, **but did not block Platform Admin A from assigning `FINANCE_APPROVER` to another active Platform Admin B** (or vice versa in reverse order). | Enforced **bidirectional separation** in backend specification under locks `1000 → 1001`: (a) active `PLATFORM_ADMINISTRATOR` users **cannot** be assigned `FINANCE_APPROVER` (`409 PLATFORM_ADMIN_INELIGIBLE_FOR_FINANCE_ROLE`); (b) active `FINANCE_APPROVER` users on any project **cannot** be granted `PLATFORM_ADMINISTRATOR` (`409 FINANCE_APPROVER_INELIGIBLE_FOR_PLATFORM_ADMIN`). Any future small-org exception must be explicitly approved, time-bounded, flagged, and audited separately. | Increment 1 Spec, Decision Record (B1/Q1.1), Blueprint, Concept Spec, Test Plan |
| **SR-2** | **High** | Increment 1 previously proposed granting `FINANCE_APPROVER` broad project-wide permissions (`CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, `AUDIT_READ`), violating least privilege by exposing unrelated project evidence, inspections, contractors, and audit records. | Narrowed `FINANCE_APPROVER` permissions strictly to **`PROJECT_READ`** (restricted project-context) plus the five payment permissions **`PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`** (pre-`AUTHORIZED` cancellation only), and **`PAYMENT_HOLD`** (pre-`AUTHORIZED` manual-hold apply/clear only; **no `PAYMENT_MANAGE`**). Financial verification reads strictly linked contractors, linked Work Packages, linked frozen evidence snapshots, corresponding `QUALITY_INSPECTOR` decisions, and relevant financial/linked-entity audit records via **milestone-scoped endpoints** (Increment 2). Direct access to project-wide operational endpoints returns `403`. | Increment 1 Spec, Decision Record (B1), Blueprint, Concept Spec, Test Plan |
| **SR-5** | **Medium** | Manual compliance hold apply/clear operations were assigned to `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` without an explicit permission, risking conflating compliance holds with `PAYMENT_EVALUATE` or `PAYMENT_MANAGE`. | Added dedicated **`Permission.PAYMENT_HOLD = "payment:hold"`** strictly to `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` (all other four roles excluded; `FINANCE_APPROVER` still **never** receives `PAYMENT_MANAGE`). Least-privilege implication: `FINANCE_APPROVER` can place/release compliance holds only on pre-`AUTHORIZED` milestones inside its assigned project with mandatory non-blank reason, locked revalidation (`2001 → 2002 → 2004`), and immutable `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` events — without acquiring milestone creation/editing or contractual-verification rights. Increment 1 registers the permission only; hold/clear endpoints belong to Increment 2. | All 8 Payment Phase 1 Documents |
| **SR-6** | **Medium** | Blueprint matrix previously displayed `Read-only` for `CONTRACTOR_SUPERVISOR` on `Run eligibility evaluation (payment:evaluate)`, blurring the boundary between reading existing evaluation status and executing evaluation. | Updated Blueprint and test plan so **only** `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` hold `PAYMENT_EVALUATE`. `CONTRACTOR_SUPERVISOR` holds `PAYMENT_READ` and `PAYMENT_REQUEST_AUTH` (own contractor only) — may view own milestone status/existing eligibility info via `PAYMENT_READ`, and receives **`403`** on `POST .../evaluate`. `PLATFORM_ADMINISTRATOR`, `FIELD_ENGINEER`, and `QUALITY_INSPECTOR` hold zero payment operation permissions. | Decision Record (B1), Blueprint, Increment 1 Spec, Test Plan, Security Review, Sign-Off Package |
| **SR-3** | **Medium** | `QUALITY_INSPECTOR` was granted read-only `PAYMENT_READ`, risking exposing milestone amounts and authorization outcomes to technical QA inspectors without a documented business requirement. | Removed `PAYMENT_READ` from `QUALITY_INSPECTOR` by default (**Q1.4**). Technical QA remains completely insulated from financial amounts and authorization outcomes unless stakeholders approve a documented requirement. | Increment 1 Spec, Decision Record (Q1.4), Blueprint, Concept Spec, Test Plan |
| **SR-4** | **Low (Clarity)** | **Q1.3** wording (*"One distinct `FINANCE_APPROVER` is sufficient"*) could be misread as restricting a project to a single `FINANCE_APPROVER` account. | Explicitly clarified: **one distinct `FINANCE_APPROVER` is required per authorization request** (`authorized_by != requested_by`); **multiple `FINANCE_APPROVER` memberships may exist within one project** for backup/coverage (zero single-approver-per-project cap). | Increment 1 Spec, Decision Record (Q1.3), Concept Spec, Test Plan |

---

## 2. Preserved Design Invariants

- **Migration A scope only** (`roles.valid_role_code` CHECK extension + `'FINANCE_APPROVER'` seed row + safe downgrade refusal when referenced).
- **Zero payment tables or payment APIs in Increment 1** (deferred to Increment 2).
- **Canonical lock order:** `LOCK_NAMESPACE_PLATFORM_ADMIN (1000) → LOCK_NAMESPACE_MEMBERSHIP (1001)` for `FINANCE_APPROVER` assign/revoke; `LOCK_NAMESPACE_PAYMENT = 2004` reserved for Increment 2.
- **Immutable audit:** `FINANCE_APPROVER_ASSIGNED` and `FINANCE_APPROVER_REVOKED` written to append-only `audit_events` with `actor_user_id`, `target_user_id`, `project_id`, `action`, mandatory non-blank `reason`, UTC `occurred_at`, and `request_id`.
- **Anti-self-assignment & anti-self-revocation** retained (`403 SELF_FINANCE_ROLE_MUTATION_DENIED`).
- **Existing 5-role workflow integrity & 6-role regression tests** preserved.
- **Existing `uq_user_project_active_membership`** guarantees no user holds `FINANCE_APPROVER` concurrently with any other project role on the same project.

---

## 3. Security Test Additions Recorded

- **Negative Platform-Admin Separation:**
  - Platform Admin A attempts to assign `FINANCE_APPROVER` to active Platform Admin B → **`409 PLATFORM_ADMIN_INELIGIBLE_FOR_FINANCE_ROLE`**.
  - Attempt to grant `PLATFORM_ADMINISTRATOR` to a user holding active `FINANCE_APPROVER` on any project → **`409 FINANCE_APPROVER_INELIGIBLE_FOR_PLATFORM_ADMIN`**.
- **Least-Privilege & Unrelated-Record Denial (`PM-R14` + Increment 1 test #9):**
  - `FINANCE_APPROVER` calling project-wide `/work-packages`, `/evidence/{id}/content`, `/inspection-decisions`, `/audit-events`, or `/contractors` → **`403`**.
  - Cross-project `FINANCE_APPROVER` access → **`403` / `404`**.
  - `QUALITY_INSPECTOR` calling payment milestone endpoints → **`403`** (**Q1.4** default).
- **Manual-Hold Permission Enforcement (`PM-R16`):**
  - `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` can apply/clear manual holds before `AUTHORIZED` with mandatory non-blank reason (blank → `422`); `AUTHORIZED` and `CANCELLED` return `409`.
  - `PLATFORM_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, and `QUALITY_INSPECTOR` receive **`403`** on both `/hold` and `/hold/clear`.
  - `FINANCE_APPROVER` still receives **`403`** on all `PAYMENT_MANAGE` operations.
- **Six-Role Matrix & Contractor Evaluation Prohibition (`PM-R17`):**
  - `CONTRACTOR_SUPERVISOR` can read own milestone status/existing eligibility via `PAYMENT_READ`, but calling `POST .../evaluate` returns **`403`** (lacks `PAYMENT_EVALUATE`).
  - `PLATFORM_ADMINISTRATOR`, `FIELD_ENGINEER`, and `QUALITY_INSPECTOR` hold zero payment operation permissions (`403` on payment ops); `FINANCE_APPROVER` lacks `PAYMENT_MANAGE` and `PAYMENT_REQUEST_AUTH`.
- **Multiple Approvers per Project (`Q1.3`):**
  - Assigning two distinct eligible non-admin users as `FINANCE_APPROVER` on the same project both succeed (`201`/`200`).

---

## 4. Team-Level Prototype Decisions (`APPROVED` for Student Prototype — External Approval Not Obtained)

| ID | Decision Summary | Status | Approver / Date (UTC) |
|---|---|---|---|
| **B1** | Project-scoped `FINANCE_APPROVER`; `PLATFORM_ADMIN` assign/revoke only; anti-self & **bidirectional Platform-Admin exclusion**; **least-privilege milestone-scoped access** (`PROJECT_READ` + `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, **`PAYMENT_HOLD`**; **no `PAYMENT_MANAGE`**); `QI` excluded from payment amounts (**Q1.4**); multi-project (**Q1.2**); multiple approvers per project, 1 distinct per request (**Q1.3**) | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B2** | Nullable `amount`/`currency_code`/`contract_reference` at creation; **`INR` (`₹`, `en-IN` locale) only in Phase 1**; missing `amount` or `currency_code` triggers `MISSING_CONTRACT_AMOUNT` and blocks auth (`contract_reference` optional/non-gating); lock at `AUTHORIZATION_REQUESTED`; event snapshots | `APPROVED` *(prototype, amended)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B3** | One active milestone per Work Package (`is_active`), `ON DELETE RESTRICT`, cancelled history preserved | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B4** | Advisory geofence only; strict auto-blocking disabled; explicit acknowledgement recorded when warnings exist | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |
| **B5** | All linked Work Packages mandatory (`is_mandatory = true`) and must be `ACCEPTED` | `APPROVED` *(prototype)* | Harish Kumar S P — Team Lead, Tech Igniters (`2026-12-25`) |

*External client, Finance Department, legal, and independent business stakeholder approval has **not** been obtained because no external stakeholder is currently available. See [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md).*
