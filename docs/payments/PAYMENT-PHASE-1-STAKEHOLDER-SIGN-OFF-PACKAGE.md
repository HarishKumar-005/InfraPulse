# Payment Phase 1 — Stakeholder Sign-Off Package

**Package Date:** 2026-12-25  
**Package Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION`** *(Project-level team approval recorded for **B1–B5**, incl. **`INR`-only** amendment to **B2**, for the Virtusa Jatayu Season 6 student prototype only)*  
**Implementation Status:** **APPROVED FOR PROTOTYPE (Increment 1 Ready to Execute)** *(Prerequisite B satisfied as **`P0_BASELINE_PRESERVED`** at `v5.0` HEAD `56931a512edcaa83e3d96ebc8bd034e33b35e6b4`; zero payment code, migrations, tables, APIs, or UI implemented at this package checkpoint)*  
**Source Authority:** [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) *(cross-checked against all eight canonical documents listed in Section 8)*  
**Document Purpose:** Record of the **project team's design baseline approval** for **B1–B5** (student prototype scope) and explicit limitation noting that external stakeholder approval has **not** been obtained.

> [!IMPORTANT]
> **Approval Scope & External Stakeholder Limitation:** **B1–B5** (including the **`INR`-only** Phase 1 amendment to **B2**) were **`APPROVED`** on **2026-12-25 (UTC)** by **Harish Kumar S P (Team Lead, Tech Igniters)** as the **InfraPulse project team's design baseline for the Virtusa Jatayu Season 6 student prototype**. This is **NOT** approval from an external client, Finance Department, legal authority, or independent business stakeholder. **External stakeholder approval has not been obtained because no external stakeholder is currently available.** Separate formal business/production approval is required before any production or commercial deployment. Zero additional approvers, names, roles, or signatures are asserted.

---

## 1. Project & Payment Phase 1 Background

InfraPulse is a geospatial multi-contractor work-zone coordination and evidence-linked quality assurance platform built for **Virtusa Jatayu Season 6 — Use Case 2** (*Photo Evidence-Based Quality Checks for Infrastructure and Multi-Vendor Management System*).

Today, InfraPulse already manages the operational side of infrastructure work:
- Scoped multi-contractor Work Packages (`ROAD_CUTTING` → `UNDERGROUND_CABLE_INSTALLATION` → `ROAD_RESTORATION`).
- Immutable submitted photographic evidence snapshots (`evidence_submissions` + `evidence`).
- Exclusive human Quality Inspector decisions (`human_decisions`: `ACCEPTED` / `REWORK_REQUIRED`).
- Append-only operational audit logs (`audit_events`).

The original Use Case 2 challenge also describes linking verified milestones to vendor payout eligibility. InfraPulse's four-week POC intentionally excluded financial settlement, escrow, and payment processing, so **zero payment tables, models, migrations, APIs, services, or UI screens currently exist** in the repository baseline (`v5.0`).

The Payment Phase 1 documentation suite has been updated and approved for student prototype implementation (`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION` — team-level approval only; external approval not obtained), establishing a **non-custodial, non-settlement**, **`INR`-only** design inside a **three-phase payment roadmap**:
- **Phase 1 — Milestone Eligibility & Payment Authorization *(subject of this sign-off)*:** Operational-to-finance verification and internal authorization only. **No money moves.**
- **Phase 2 — Regulated Payment Provider Integration *(deferred, out of scope)*:** Future licensed payment provider / banking partner integration, KYC, payment instructions, webhooks, reconciliation, and failure/refund handling.
- **Phase 3 — Provider-Managed Escrow & Conditional Vendor Payout *(deferred, out of scope)*:** Future bank/regulated provider escrow custody and conditional release orchestration. External legal, regulatory, banking, and contractual dependencies are **not yet satisfied**.

---

## 2. Business Purpose & How the Proposed Workflow Operates

### Business Purpose
Payment Phase 1 bridges InfraPulse's verified field operations to financial governance **safely and auditably** — ensuring no contractor work package can be claimed for payment authorization unless human Quality Inspectors have accepted every mandatory work package with complete frozen evidence, contractual conditions have been attested, an authoritative contract value exists, and an independent Finance Approver explicitly authorizes the milestone.

### Plain-English Workflow Overview

```mermaid
flowchart LR
    C["1. Create Milestone<br/>(Project Administrator)<br/>Links 1..N Work Packages<br/>(PENDING / HELD)"] --> E["2. Check Eligibility<br/>(Deterministic Rules)<br/>Human QA + Evidence + Contract<br/>+ Amount + No Manual Hold"]
    E -->|"Any rule unmet"| H["HELD<br/>(Structured hold reasons)"]
    H -->|"Issue resolved /<br/>Hold cleared + re-evaluated"| E
    E -->|"All rules pass"| EL["ELIGIBLE"]
    EL -->|"Contractor Supervisor<br/>requests (locks terms)"| R["AUTHORIZATION_REQUESTED"]
    R -->|"Revalidation fails or<br/>Manual Hold applied"| H
    R -->|"Distinct Finance Approver<br/>approves (Maker != Checker)"| A["AUTHORIZED<br/>(Not Settled —<br/>No Money Moved)"]
    C -.->|"Pre-AUTHORIZED only"| X["CANCELLED<br/>(Frees Work Packages,<br/>keeps history)"]
    H -.->|"Pre-AUTHORIZED only"| X
    EL -.->|"Pre-AUTHORIZED only"| X
    R -.->|"Pre-AUTHORIZED only"| X
```

1. **Setup (`PENDING` / `HELD`):** A `PROJECT_ADMINISTRATOR` creates a payment milestone linking `1..N` Work Packages for the same project and contractor. `amount`, `currency_code`, and `contract_reference` may all be left blank (`NULL`) at creation; missing **`amount` or `currency_code`** keeps the milestone **`HELD`** with `MISSING_CONTRACT_AMOUNT`, whereas `contract_reference` is optional display/traceability metadata and never independently triggers a hold.
2. **Operational Completion & Verification:** `FIELD_ENGINEER` completes work and submits photographic evidence (zero visibility into payment amounts). `QUALITY_INSPECTOR` makes the official `ACCEPTED` or `REWORK_REQUIRED` decision (zero payment permissions by default). **AI screening results are strictly advisory and never enter payment eligibility.**
3. **Contractual & Financial Readiness (`ELIGIBLE`):** Once every linked Work Package is human-`ACCEPTED` with a complete frozen evidence snapshot and zero open rework or newer unaccepted submissions, the `PROJECT_ADMINISTRATOR` attests external contractual conditions and enters the authoritative positive `amount` and **`currency_code = 'INR'`** (**`₹`**, `en-IN` locale — plus optional `contract_reference` when available, not required for `ELIGIBLE`). Eligibility is evaluated deterministically by `PROJECT_ADMINISTRATOR` or `FINANCE_APPROVER` (`PAYMENT_EVALUATE`); only when every condition passes (and no manual compliance hold is active) does the milestone become **`ELIGIBLE`**.
4. **Manual Compliance Hold & Clear *(any time before `AUTHORIZED`)*:** Either a `PROJECT_ADMINISTRATOR` or a `FINANCE_APPROVER` holding the dedicated `PAYMENT_HOLD` permission may place a manual compliance hold with a mandatory non-blank reason (forcing `HELD` and blocking authorization even if all Work Packages are `ACCEPTED`). Clearing the hold requires a separate mandatory non-blank reason, resets the current-state hold fields, **re-evaluates all eligibility rules** (never automatically jumping to `ELIGIBLE`), and preserves the complete apply/clear history in immutable audit events.
5. **Authorization Request (`AUTHORIZATION_REQUESTED`):** The owning `CONTRACTOR_SUPERVISOR` (who can view own milestone status/existing eligibility info via `PAYMENT_READ` but cannot execute `PAYMENT_EVALUATE`) submits an idempotent authorization request. Financial terms (`amount`, `currency_code`, `contract_reference`) and linked Work Package bindings **lock immutably** (`409` on edits).
6. **Independent Financial Authorization (`AUTHORIZED — Not Settled`):** A distinct `FINANCE_APPROVER` reviews the milestone-scoped record (linked Work Packages, human QA decisions, frozen evidence snapshots, and any advisory geofence warning). Before finalizing, the system **atomically revalidates every prerequisite** under lock; if anything regressed or a manual hold was applied, authorization is blocked and the milestone is committed as `HELD`. If advisory geofence warnings exist, the approver must explicitly acknowledge them before authorizing, persisting `geofence_warning_acknowledged = true`, `geofence_warning_acknowledged_by` (= authorizing `actor_user_id`), `geofence_warning_acknowledged_at` (UTC, = event `occurred_at`), and `geofence_advisory_summary_json` on both `payment_milestones` (current/latest state) and immutable `payment_authorization_events` (authoritative historical snapshot). When no warnings exist, acknowledgement stays `false` with `_by` / `_at` as `NULL`. `AUTHORIZED` records **internal authorization only** — no bank transfer, escrow release, or settlement takes place.
7. **Pre-Authorization Cancellation (`CANCELLED`):** Before `AUTHORIZED`, a `PROJECT_ADMINISTRATOR` or `FINANCE_APPROVER` (`PAYMENT_CANCEL`) may cancel with a mandatory non-blank reason. Active Work Package links flip to `is_active = false` (retained as history, never deleted), freeing those Work Packages for a future replacement milestone. `AUTHORIZED` milestones cannot be cancelled or silently modified.

---

## 3. Team-Level Approved Decisions (B1–B5)

All descriptions below reflect the canonical wording and meaning in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md). All five decisions are **`APPROVED`** for the **Virtusa Jatayu Season 6 student prototype** only *(external stakeholder approval has **not** been obtained)*.

### B1 — New Project-Scoped `FINANCE_APPROVER` Role
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Included Sub-Baselines:** `Q1.1`, `Q1.2`, `Q1.3`, `Q1.4`
- **Purpose:** Separate technical quality sign-off (`QUALITY_INSPECTOR`), project/milestone administration (`PROJECT_ADMINISTRATOR`), contractor request submission (`CONTRACTOR_SUPERVISOR`), and independent financial authorization (`FINANCE_APPROVER`) to prevent single-user self-approval fraud.
- **Proposed Approach (from Decision Record):**
  - Introduce a new project-scoped role code **`FINANCE_APPROVER`** in `roles` / `user_project_roles`, strictly separate from all five existing roles (`PLATFORM_ADMINISTRATOR`, `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`).
  - **Assignment & Revocation (`Q1.1`):** Only **`PLATFORM_ADMINISTRATOR`** may assign or revoke `FINANCE_APPROVER`, with mandatory non-blank reason, immutable `audit_events` logging (`FINANCE_APPROVER_ASSIGNED` / `FINANCE_APPROVER_REVOKED` capturing actor, target, project, action, reason, UTC timestamp, and `request_id`), anti-self-assignment/anti-self-revocation (`target_user_id != actor_user_id`), and **bidirectional separation from active `PLATFORM_ADMINISTRATOR` status** (active Platform Admins cannot receive `FINANCE_APPROVER`, even from another Platform Admin, and active Finance Approvers cannot be granted `PLATFORM_ADMINISTRATOR`). Any future small-org exception requires separate written approval, time-bounding, and audit flagging.
  - **Least-Privilege Permissions (Exact 6-Role Mapping):**
    - `PLATFORM_ADMINISTRATOR`: **zero** payment operation permissions (assigns/revokes `FINANCE_APPROVER` via platform administration authority only).
    - `PROJECT_ADMINISTRATOR`: `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_CANCEL`, and **`PAYMENT_HOLD`** (no `PAYMENT_REQUEST_AUTH`, no `PAYMENT_AUTHORIZE`).
    - `CONTRACTOR_SUPERVISOR`: **`PAYMENT_READ`** and **`PAYMENT_REQUEST_AUTH`** for own contractor only (may view own milestone status and existing eligibility info via `PAYMENT_READ`, **cannot execute `PAYMENT_EVALUATE`**, and lacks `PAYMENT_MANAGE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, and `PAYMENT_HOLD`).
    - `FIELD_ENGINEER`: **zero** payment permissions.
    - `FINANCE_APPROVER`: **only** `PROJECT_READ` (restricted project-context permission) plus the five payment permissions: `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL` (pre-`AUTHORIZED` cancellation only with mandatory reason, locked revalidation, and immutable audit event), and **`PAYMENT_HOLD`** (`payment:hold` — dedicated permission for pre-`AUTHORIZED` manual compliance hold apply/clear with mandatory reason, locked revalidation, and immutable `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` events). **Strictly NO `PAYMENT_MANAGE`, NO `PAYMENT_REQUEST_AUTH`**, and no unrestricted project-wide operational read permissions (`CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, `AUDIT_READ`). Only `PROJECT_ADMINISTRATOR` and `FINANCE_APPROVER` hold `PAYMENT_EVALUATE`, `PAYMENT_HOLD`, and `PAYMENT_CANCEL`.
  - **Multi-Project & Approver Count (`Q1.2`, `Q1.3`):** A `FINANCE_APPROVER` may serve across multiple projects via separate project-scoped memberships (strictly isolated per project). **Multiple `FINANCE_APPROVER` memberships may exist within one project** for coverage; **one distinct `FINANCE_APPROVER`** (`authorized_by != requested_by`) is required per authorization request. Tiered multi-approver thresholds are deferred to Phase 2+.
  - **QA Insulation (`Q1.4`):** `QUALITY_INSPECTOR` receives **zero** payment permissions by default so technical QA remains insulated from payment amounts and authorization outcomes unless stakeholders approve a documented business requirement.
- **Important Consequences:**
  - Requires an additive update to the `roles.valid_role_code` CHECK constraint and a seeded `'FINANCE_APPROVER'` catalogue row (plus frontend role-union compatibility and Platform Admin assignment/revocation UI).
  - Existing single-active-role-per-project constraint (`uq_user_project_active_membership`) structurally blocks any user from concurrently holding `FINANCE_APPROVER` and another project role on the same project.
  - Organizations must provision separate non-admin user accounts for financial approval (no dual Platform Admin + Finance Approver accounts by default).
- **Security & Business Implications:** Strong segregation of duties, defense against privilege escalation/collusion, strict least privilege (milestone-scoped review only), full role-change auditability, and commercial insulation of technical inspectors. Rejected alternative: dual-PA approval using two `PROJECT_ADMINISTRATOR` accounts.
- **What Approval Means:** Authorizes registering the `FINANCE_APPROVER` role, the dedicated `PAYMENT_*` permissions (including `PAYMENT_HOLD` and `PAYMENT_CANCEL`), the `PLATFORM_ADMINISTRATOR` assignment/revocation governance rules, and the `Q1.1–Q1.4` baselines as the implementation standard.
- **Recommended Stakeholder Roles for Review *(function-based — no individuals assigned)*:** Executive / Product Owner, Finance & Treasury Lead, Platform / Access Governance (`PLATFORM_ADMINISTRATOR` function), Security & Audit Lead, Project Governance (`PROJECT_ADMINISTRATOR` function), Technical QA Lead (`QUALITY_INSPECTOR` perspective).

---

### B2 — Nullable Milestone Amount & Contract Reference Until Authoritative Source Exists (`INR`-Only)
- **Current Status:** `APPROVED` *(student prototype baseline — amended to **`INR`-only** on `2026-12-25`)*
- **Included Sub-Baselines:** `Q2.1`, `Q2.2`, `Q2.3`
- **Purpose:** Enable creating and tracking payment milestones linked to operational Work Packages without inventing, estimating, or hardcoding contract values while InfraPulse lacks a tender, BOQ, ERP, or contract-value source — while guaranteeing no unpriced milestone can be authorized and keeping Phase 1 strictly **`INR`-only (`₹`)**.
- **Approved Approach (from Decision Record):**
  - Make `amount` (`NUMERIC(18, 2)`), `currency_code` (`CHAR(3)` — **`'INR'` only** in Phase 1), and `contract_reference` (`VARCHAR(120)`) **nullable at milestone creation** (`PENDING` / `HELD`).
  - **Missing Amount Gate (`Q2.1`):** `amount IS NULL` or `currency_code IS NULL` **must prevent** `ELIGIBLE`, `request-authorization`, and `authorize`, holding the milestone with `MISSING_CONTRACT_AMOUNT`. UI/API display **`₹`** formatted with the **`en-IN`** locale when configured, and `"Not configured (pending authoritative contract source)"` rather than `₹0.00` when `amount` is `NULL`. **`contract_reference` is optional display and traceability metadata only — its absence is NOT an independent eligibility failure or hold gate in Phase 1.**
  - **Term Lock (`Q2.2`):** Once `status IN ('AUTHORIZATION_REQUESTED', 'AUTHORIZED')`, `amount`, `currency_code`, `contract_reference`, and linked Work Package bindings lock immutably (`409 Conflict` on modification attempts). Every `payment_authorization_events` row snapshots `amount_snapshot`, `currency_code_snapshot` (`'INR'` or `NULL`), and nullable `contract_reference_snapshot`.
  - **`INR`-Only Validation (`Q2.3`):** Backend Pydantic/service validation and DB `CHECK (currency_code IS NULL OR currency_code = 'INR')` require `currency_code = 'INR'` whenever `amount` is provided and reject every other currency code (`422` — including non-`INR`, lowercase, obsolete, unknown, and test codes). Paired nullability ensures `amount` and `currency_code` are both `NULL` or both present (`amount > 0`), using exact fixed-point `NUMERIC(18, 2)` / `Decimal` arithmetic (never `float`). Future non-`INR` currency support is outside Phase 1 scope.
- **Important Consequences:**
  - Milestone creation succeeds before final commercial pricing is uploaded, keeping operational tracking moving.
  - Authorization cannot proceed until an authorized `PROJECT_ADMINISTRATOR` supplies an authoritative positive `amount` and `currency_code = 'INR'`. A milestone with valid `amount` and `'INR'` can reach `ELIGIBLE` even when `contract_reference` is `NULL`.
  - Non-`INR` currencies and exchange-rate conversion are excluded from Phase 1.
- **Security & Business Implications:** Eliminates fabricated financial figures, prevents unpriced financial commitments, blocks invalid/obsolete currency entries, avoids floating-point rounding defects, and preserves exact historical pricing snapshots at authorization time.
- **What Approval Means:** Confirms the nullable-creation + hard-block-before-authorization pricing policy, immutable term locking at `AUTHORIZATION_REQUESTED`, and **`INR`-only (`₹`, `en-IN`)** validation for Phase 1.
- **Recommended Stakeholder Roles for Review *(function-based — no individuals assigned)*:** Finance & Treasury Lead, Commercial / Procurement / Contracts Lead, Project Governance (`PROJECT_ADMINISTRATOR` function), Product Owner.

---

### B3 — One Active Payment Milestone per Work Package (No Partial Percentage Splits)
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Included Sub-Baseline:** `Q3.1`
- **Purpose:** Eliminate double-claiming risk across overlapping payment milestones without introducing complex fractional allocation ledgers in Phase 1.
- **Proposed Approach (from Decision Record):**
  - Enforce **at most one active (non-`CANCELLED`) payment milestone per `work_package_id`** via standardized column **`is_active`** (`BOOLEAN NOT NULL DEFAULT true`) and partial unique index `uq_pmwp_active_work_package ON payment_milestone_work_packages (work_package_id) WHERE is_active IS true`. *(Legacy draft name `is_milestone_active` is retired.)*
  - Do **not** implement percentage-based partial splits, retention holdbacks, or multi-milestone drawdowns in Phase 1 (deferred to Phase 2+ if BOQ/RA billing is introduced).
  - One milestone may bind `1..N` Work Packages belonging to the **same `project_id` and `contractor_id`**.
  - **Cancelled Association History (`Q3.1`):** On `CANCELLED`, association rows flip atomically to `is_active = false` (never hard-deleted), freeing the `work_package_id` for a replacement milestone while preserving full cancelled history. All payment foreign keys (`milestone_id`, `work_package_id`, `payment_authorization_events.milestone_id`) use **`ON DELETE RESTRICT`** (zero `ON DELETE CASCADE`), and runtime DB permissions exclude `DELETE` and `TRUNCATE`.
- **Important Consequences:**
  - If a business contract requires paying 40% of a Work Package on one milestone and 60% on another, Phase 1 cannot split a single Work Package — work must instead be structured as separate Work Packages or deferred to Phase 2+ fractional billing.
  - Cancelled milestones and historical bindings stay permanently retained in the database.
- **Security & Business Implications:** Structural DB-level prevention of duplicate payment claims on the same Work Package (even under concurrent requests) and strong protection against accidental or malicious deletion of financial history.
- **What Approval Means:** Accepts the 1-active-milestone-per-Work-Package constraint (deferring partial percentage splits/RA billing/retention holdbacks) and permanent retention of cancelled association records under `ON DELETE RESTRICT`.
- **Recommended Stakeholder Roles for Review *(function-based — no individuals assigned)*:** Finance & Treasury Lead, Commercial / Contracts Lead, Project Governance (`PROJECT_ADMINISTRATOR` function), Contractor / Vendor Management (`CONTRACTOR_SUPERVISOR` perspective), Product Owner.

---

### B4 — Advisory Geofence Handling (Do Not Auto-Block Financial Eligibility)
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Included Sub-Baselines:** `Q4.1`, `Q4.2`
- **Purpose:** Prevent unreliable, unattested browser GPS readings from causing unfair automatic contractor payment holds or operational deadlocks while ensuring location anomalies remain visible and explicitly acknowledged before authorization.
- **Proposed Approach (from Decision Record):**
  - Keep PostGIS geofence evaluation outcomes (`WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY`, etc.) **advisory only by default** — do **not** automatically block payment eligibility solely on self-reported browser GPS readings.
  - Surface a non-blocking `geofence_advisory_summary` (warning flags and check counts) to the `FINANCE_APPROVER`. A `FINANCE_APPROVER` or `PROJECT_ADMINISTRATOR` may still place an explicit `MANUAL_COMPLIANCE_HOLD` after human review.
  - **Mandatory Warning Acknowledgement & Dual Storage (`Q4.1`):** Whenever any linked evidence item carries an advisory geofence warning (`OUTSIDE_ZONE`, `LOW_ACCURACY`, or `BOUNDARY_UNCERTAIN`), the `FINANCE_APPROVER` **must** explicitly acknowledge it before authorization (authorization is blocked without acknowledgement). Both `payment_milestones` (current/latest state) and the immutable `payment_authorization_events` row (authoritative historical snapshot) persist `geofence_warning_acknowledged = true`, `geofence_warning_acknowledged_by` (= authorizing `actor_user_id`), and `geofence_warning_acknowledged_at` (UTC, = event `occurred_at`), alongside `geofence_advisory_summary_json` on the event. When **no** warning exists, acknowledgement stays `false`, `_by` and `_at` stay `NULL`, and an empty/no-warning summary is stored consistently.
  - **Strict Geofence Policy (`Q4.2`):** Remains **disabled** in Phase 1; re-evaluation occurs only after physical mobile GPS pilot validation and potential hardware attestation in Phase 2+.
- **Important Consequences:**
  - Evidence flagged `OUTSIDE_ZONE` or `LOW_ACCURACY` will **not** automatically halt milestone eligibility if human QA accepted the work and all other rules pass — it relies on explicit human Finance Approver review and recorded acknowledgement (or manual hold if warranted).
  - Browser geolocation is **not** cryptographically attested device proof; stakeholders must understand and accept this residual telemetry limitation for Phase 1.
- **Security & Business Implications:** Balances operational fairness and anti-deadlock practicality against location-fraud oversight via mandatory human acknowledgement and immutable audit trail — without falsely presenting browser GPS as tamper-proof attestation.
- **What Approval Means:** Accepts advisory-only geofence handling with mandatory Finance Approver acknowledgement when warnings exist, keeping strict auto-blocking disabled until Phase 2+ pilot validation.
- **Recommended Stakeholder Roles for Review *(function-based — no individuals assigned)*:** Finance & Compliance Lead, Risk / Audit Lead, Project Governance (`PROJECT_ADMINISTRATOR` function), Field Operations / Technical QA Leads, Product Owner.

---

### B5 — All-or-Nothing Acceptance of Mandatory Linked Work Packages
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Included Sub-Baseline:** `Q5.1`
- **Purpose:** Ensure partial or incomplete milestone scopes cannot become eligible for payment authorization — mirroring InfraPulse's existing dependency-readiness rule (`READY_TO_START` requires every mandatory predecessor `ACCEPTED`).
- **Proposed Approach (from Decision Record):**
  - Every mandatory linked `work_package` on a milestone must have a valid human `QUALITY_INSPECTOR` `ACCEPTED` decision linked to a complete, frozen `SUBMITTED` evidence snapshot, with zero unresolved rework or newer unaccepted submissions, **before** the milestone can become `ELIGIBLE`.
  - Evaluate all linked packages atomically under `LOCK_NAMESPACE_PAYMENT = 2004`; if even one fails, regresses, or receives a newer unaccepted submission, the milestone transitions to / remains in `HELD` with explicit per-package hold reasons.
  - **Mandatory Links Only (`Q5.1`):** All linked Work Packages are mandatory in Phase 1 (`is_mandatory = true`, enforced by DB `CHECK (is_mandatory IS true)` and API validation). Optional (`is_mandatory = false`) links are excluded from Phase 1.
- **Important Consequences:**
  - No pro-rata or partial eligibility is supported when only a subset of linked Work Packages (e.g., 1 of 2) has been accepted.
  - If an accepted Work Package later enters rework or gains a newer unaccepted submission before `AUTHORIZED`, pre-authorization revalidation automatically commits `HELD` (`409 MILESTONE_PLACED_ON_HOLD`).
- **Security & Business Implications:** Eliminates premature authorization for incomplete deliverables, keeps technical QA acceptance strictly authoritative (AI findings can never satisfy acceptance), and removes ambiguity over "optional" milestone scope.
- **What Approval Means:** Accepts all-or-nothing acceptance across every linked Work Package and confirms that optional (`is_mandatory = false`) links are excluded in Phase 1.
- **Recommended Stakeholder Roles for Review *(function-based — no individuals assigned)*:** Finance & Treasury Lead, Project Governance (`PROJECT_ADMINISTRATOR` function), Commercial / Contracts Lead, Technical QA Lead (`QUALITY_INSPECTOR` perspective), Product Owner.

---

## 4. Dependencies Between Decisions & Delivery Sequence

```mermaid
flowchart TD
    B1["B1: FINANCE_APPROVER Role +<br/>PAYMENT_* Permissions (incl. PAYMENT_HOLD)<br/>(Q1.1-Q1.4)"]
    B2["B2: Nullable Amount +<br/>MISSING_CONTRACT_AMOUNT + INR-Only<br/>(Q2.1-Q2.3)"]
    B3["B3: 1 Active Milestone per WP +<br/>is_active + ON DELETE RESTRICT<br/>(Q3.1)"]
    B4["B4: Advisory Geofence +<br/>Mandatory Warning Acknowledgement<br/>(Q4.1-Q4.2)"]
    B5["B5: All Linked WPs Mandatory<br/>& Human-ACCEPTED<br/>(Q5.1)"]
    INC1["Increment 1:<br/>Role Migration + Permissions<br/>+ Platform Admin Governance<br/>(NO payment tables/APIs/UI)"]
    INC2["Increment 2:<br/>Payment Tables + INR Validator +<br/>Eligibility, Auth & Hold/Clear APIs"]
    INC3["Increment 3:<br/>Payment UI + Finance Workspace<br/>+ 6-Role E2E"]

    B1 --> INC1
    B1 --> B4
    B2 --> B5
    B3 --> B5
    INC1 --> INC2
    B2 --> INC2
    B3 --> INC2
    B4 --> INC2
    B5 --> INC2
    INC2 --> INC3
```

- **B1 → B4:** Advisory geofence acknowledgement (`Q4.1`) and discretionary manual compliance holds rely on the `FINANCE_APPROVER` role and dedicated `PAYMENT_HOLD` permission defined in **B1**.
- **B3 → B5:** All-or-nothing scope evaluation (**B5**) operates over the `payment_milestone_work_packages` bindings governed by **B3** (single active milestone per Work Package, `is_active`, `ON DELETE RESTRICT`).
- **B2 + B5 → Eligibility Gate:** A milestone reaches `ELIGIBLE` only when both **B2** (authoritative `amount > 0` + `currency_code = 'INR'`) and **B5** (all mandatory Work Packages human-`ACCEPTED` with complete frozen evidence) pass simultaneously.
- **ADR Gate Rule:** Per [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) and [PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md](PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md), **all five decisions (B1–B5)** must be explicitly approved (or formally amended and re-baselined) **before Increment 1 begins**.

### Final Approval Summary Matrix

| Decision | Title | Key Sub-Baselines | Recommended Review Roles *(Function-Based)* | Status | Blocks |
|---|---|---|---|---|---|
| **B1** | New Project-Scoped `FINANCE_APPROVER` Role | `Q1.1–Q1.4`, `PAYMENT_HOLD`, `PAYMENT_CANCEL` | Product Owner, Finance, Platform/Access Gov., Security/Audit, Project Gov., QA Lead *(external review not obtained)* | **`APPROVED`** *(prototype)* | Unblocked *(prototype)*; Increment 1 next |
| **B2** | Nullable Amount, **`INR`-Only** Currency & Optional Contract Reference | `Q2.1–Q2.3`, `MISSING_CONTRACT_AMOUNT` (`amount`/`currency_code` only; `contract_reference` optional/non-gating), **`INR` / `₹` (`en-IN`)** | Product Owner, Finance, Commercial/Contracts, Project Gov. *(external review not obtained)* | **`APPROVED`** *(prototype, amended)* | Unblocked *(prototype)*; core schema/logic in Increment 2 |
| **B3** | One Active Payment Milestone per Work Package | `Q3.1`, `is_active`, `ON DELETE RESTRICT` | Product Owner, Finance, Commercial/Contracts, Project Gov., Vendor Mgmt. *(external review not obtained)* | **`APPROVED`** *(prototype)* | Unblocked *(prototype)*; core schema/logic in Increment 2 |
| **B4** | Advisory Geofence Handling | `Q4.1–Q4.2`, mandatory warning acknowledgement | Product Owner, Finance/Compliance, Risk/Audit, Project Gov., Field/QA Leads *(external review not obtained)* | **`APPROVED`** *(prototype)* | Unblocked *(prototype)*; core logic/UI in Increments 2–3 |
| **B5** | All-or-Nothing Acceptance of Mandatory Linked Work Packages | `Q5.1`, `is_mandatory = true` | Product Owner, Finance, Commercial/Contracts, Project Gov., QA Lead *(external review not obtained)* | **`APPROVED`** *(prototype)* | Unblocked *(prototype)*; core logic in Increment 2 |

---

## 5. Recorded Team-Level Prototype Approval Register

*Mirrored from [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) Section 4. **External stakeholder disclaimer:** These approvals represent **project-level team approval for the Virtusa Jatayu Season 6 student prototype only** — NOT external client, Finance Department, legal authority, or independent business stakeholder approval. External stakeholder approval has **not** been obtained because no external stakeholder is currently available. Zero additional approvers, names, roles, or signatures are asserted.*

### B1 — New Project-Scoped `FINANCE_APPROVER` Role *(incl. `Q1.1–Q1.4`, `PAYMENT_CANCEL`, `PAYMENT_HOLD`)*
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Decision:** `[x] Approve` *(project-level student prototype)* &nbsp;&nbsp; `[ ] Reject` &nbsp;&nbsp; `[ ] Request changes`
- **Approver Name:** Harish Kumar S P
- **Approver Role / Designation:** Team Lead, Tech Igniters
- **Approval Date (UTC):** `2026-12-25`
- **Comments or Conditions:** Team-level student prototype approval only; external client/Finance/legal stakeholder approval has not been obtained.
- **Reference to Written Approval Evidence:** Direct written instruction by Harish Kumar S P in InfraPulse session (`2026-12-25T09:20:45Z`).

### B2 — Nullable Milestone Amount, **`INR`-Only** Currency & Optional Contract Reference *(incl. `Q2.1–Q2.3`)*
- **Current Status:** `APPROVED` *(student prototype baseline — amended to **`INR`-only**)*
- **Decision:** `[x] Approve` *(with `INR`-only amendment; project-level student prototype)* &nbsp;&nbsp; `[ ] Reject` &nbsp;&nbsp; `[ ] Request changes`
- **Approver Name:** Harish Kumar S P
- **Approver Role / Designation:** Team Lead, Tech Igniters
- **Approval Date (UTC):** `2026-12-25`
- **Comments or Conditions:** Amended on `2026-12-25`: **Indian Rupees (`INR` / `₹`, `en-IN` locale) is the only supported currency in Payment Phase 1.** Non-`INR` currencies rejected (`422` + DB `CHECK`); `contract_reference` remains optional/non-gating. Team-level student prototype approval only; external approval has not been obtained.
- **Reference to Written Approval Evidence:** Direct written instruction by Harish Kumar S P in InfraPulse session (`2026-12-25T09:20:45Z`).

### B3 — One Active Payment Milestone per Work Package *(incl. `Q3.1`)*
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Decision:** `[x] Approve` *(project-level student prototype)* &nbsp;&nbsp; `[ ] Reject` &nbsp;&nbsp; `[ ] Request changes`
- **Approver Name:** Harish Kumar S P
- **Approver Role / Designation:** Team Lead, Tech Igniters
- **Approval Date (UTC):** `2026-12-25`
- **Comments or Conditions:** Team-level student prototype approval only; external client/Finance/legal stakeholder approval has not been obtained.
- **Reference to Written Approval Evidence:** Direct written instruction by Harish Kumar S P in InfraPulse session (`2026-12-25T09:20:45Z`).

### B4 — Advisory Geofence Handling *(incl. `Q4.1–Q4.2`)*
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Decision:** `[x] Approve` *(project-level student prototype)* &nbsp;&nbsp; `[ ] Reject` &nbsp;&nbsp; `[ ] Request changes`
- **Approver Name:** Harish Kumar S P
- **Approver Role / Designation:** Team Lead, Tech Igniters
- **Approval Date (UTC):** `2026-12-25`
- **Comments or Conditions:** Team-level student prototype approval only; external client/Finance/legal stakeholder approval has not been obtained.
- **Reference to Written Approval Evidence:** Direct written instruction by Harish Kumar S P in InfraPulse session (`2026-12-25T09:20:45Z`).

### B5 — All-or-Nothing Acceptance of Mandatory Linked Work Packages *(incl. `Q5.1`)*
- **Current Status:** `APPROVED` *(student prototype baseline)*
- **Decision:** `[x] Approve` *(project-level student prototype)* &nbsp;&nbsp; `[ ] Reject` &nbsp;&nbsp; `[ ] Request changes`
- **Approver Name:** Harish Kumar S P
- **Approver Role / Designation:** Team Lead, Tech Igniters
- **Approval Date (UTC):** `2026-12-25`
- **Comments or Conditions:** Team-level student prototype approval only; external client/Finance/legal stakeholder approval has not been obtained.
- **Reference to Written Approval Evidence:** Direct written instruction by Harish Kumar S P in InfraPulse session (`2026-12-25T09:20:45Z`).

---

## 6. Implementation Boundary: What Approval Authorizes & Excludes

### What Explicit Approval of B1–B5 Authorizes
Approval authorizes starting **Payment Phase 1 implementation in sequential increments**, beginning with **Increment 1 only** ([PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md](PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md)):
- **Increment 1 — Role & Permission Registration Only:**
  - Additive Migration A (`add_finance_approver_role`): update `roles.valid_role_code` CHECK constraint and seed `'FINANCE_APPROVER'` (with safe downgrade refusal if referenced).
  - Register `RoleCode.FINANCE_APPROVER`, `PROJECT_WIDE_ROLES` membership, and payment permission constants — including **`Permission.PAYMENT_HOLD = "payment:hold"`** and **`Permission.PAYMENT_CANCEL = "payment:cancel"`** — strictly according to the approved role mappings (`FINANCE_APPROVER` never receives `PAYMENT_MANAGE`; `QUALITY_INSPECTOR` receives zero payment permissions by default).
  - `PLATFORM_ADMINISTRATOR` assignment/revocation endpoints with anti-self-assignment/anti-self-revocation, bidirectional active `PLATFORM_ADMINISTRATOR` exclusion, project isolation, multi-approver-per-project support, and immutable `FINANCE_APPROVER_ASSIGNED` / `FINANCE_APPROVER_REVOKED` audit events.
  - Defensive `audit_sanitizer.py` keys and minimal frontend role-type/admin-UI compatibility (`MembershipsPage.tsx` excludes `FINANCE_APPROVER` from PA assignment; `PlatformAdminPage.tsx` manages assignment/revocation).
  - Six-role regression tests (all proposed; **zero tests have been executed yet**).

### What Increment 1 Strictly Does NOT Implement *(Deferred to Increment 2 / Increment 3)*
- **Zero payment tables** (`payment_milestones`, `payment_milestone_work_packages`, `payment_authorization_events` belong to **Increment 2**).
- **Zero payment APIs** (CRUD, evaluation, contractual verification, request-authorization, authorize, and cancel endpoints belong to **Increment 2**).
- **Zero manual hold APIs** (`POST .../hold`, `POST .../hold/clear`, and `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` event implementation remain strictly deferred to **Increment 2**).
- **Zero payment UI** (`PaymentsListPage`, `PaymentMilestoneDetailPage`, and `FinanceApproverWorkspace` belong to **Increment 3**).
- **Zero payment processing** in Increment 1 (and zero settlement/escrow/transfers anywhere in Phase 1).

### Standing Non-Negotiable Exclusions (Even After B1–B5 Approval)
- **No Custody or Fund Movement:** InfraPulse must **never** hold, pool, custody, or control contractor funds, and `AUTHORIZED` must **never** represent that actual funds have been transferred, paid, settled, or released from escrow.
- **No Payment Providers or Escrow Yet:** Phase 2 (regulated payment providers) and Phase 3 (provider-managed escrow and conditional vendor payouts) remain completely deferred and require separate legal, regulatory, banking, and commercial approvals.
- **No AI Authority:** AI screening findings, scores, and explanations must **never** control human `QUALITY_INSPECTOR` decisions, payment eligibility, hold placement/clearing, or payment authorization.
- **No Prohibited Mechanisms:** Cryptocurrency, blockchain, smart contracts, and automated AI-confidence-based payout release remain out of scope unless formally re-chartered.

---

## 7. Implementation Prerequisites & Consolidated Reconciliation Notes

All previously identified permission, schema, and wording contradictions have been reconciled across all nine documents (see [PAYMENT-PHASE-1-FINAL-DOCUMENTATION-CLOSURE-REPORT.md](PAYMENT-PHASE-1-FINAL-DOCUMENTATION-CLOSURE-REPORT.md) for the full correction matrix), including: (a) removing `Read-only` from `CONTRACTOR_SUPERVISOR` on `PAYMENT_EVALUATE` (only `PA` and `FINANCE_APPROVER` execute evaluation; `CS` views own status via `PAYMENT_READ`); (b) clarifying `contract_reference` is optional display/traceability metadata and not an eligibility gate; (c) adding explicit `geofence_warning_acknowledged_by` / `_at` columns to immutable `payment_authorization_events` alongside `payment_milestones` current state; and (d) aligning Decision Record role-UI wording with Increment 1 (`PlatformAdminPage.tsx` manages `FINANCE_APPROVER`, excluded from `MembershipsPage.tsx`).

### Three Distinct Pre-Implementation Prerequisites

1. **Prerequisite A — Team-Level Prototype Approval *(Completed `2026-12-25` UTC — External Approval Not Obtained)*:** **B1–B5** (incl. **`INR`-only** **B2** amendment) were explicitly approved for the **Virtusa Jatayu Season 6 student prototype** by **Harish Kumar S P (Team Lead, Tech Igniters)** in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md). External client, Finance Department, legal, or independent business stakeholder approval has **not** been obtained and remains required before any production or commercial deployment.
2. **Prerequisite B — P0 Baseline Checkpoint *(Satisfied — `P0_BASELINE_PRESERVED`, `2026-12-25` UTC)*:** Verified against live `v5.0` `HEAD` `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (clean working tree; all 12 P0 hardening/audit files committed and preserved intact inside `399213a`). Zero direct file overlap with Increment 1's 16 target files + Migration A (`backend/app/models/__init__.py` is an adjacent touchpoint only in Increment 2).
3. **Prerequisite C — Development Database Cleanup *(Optional Hygiene, Non-Equivalent)*:** Owner-admin cleanup of the known leftover P0 test project (`7cb938b5-aeec-4db7-93bd-b136bb9363ee`) is optional hygiene prior to migration testing and must **not** be treated as equivalent to Prerequisite A or Prerequisite B. *(No database was accessed or modified during documentation preparation.)*

**Testing Status:** Zero Payment Phase 1 tests (`PM-M1`–`PM-M9`, `PM-E1`–`PM-E18`, `PM-R1`–`PM-R17`, `PM-C1`–`PM-C7`, `PM-F1`–`PM-F7`) have been executed; all remain proposed specifications awaiting implementation.

---

## 8. Companion Payment Phase 1 Documentation Suite (8 Documents Reviewed)

1. [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) *(Authoritative source for B1–B5)*
2. [PAYMENT-PHASE-1-FINAL-DESIGN-READINESS-REPORT.md](PAYMENT-PHASE-1-FINAL-DESIGN-READINESS-REPORT.md)
3. [PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md)
4. [PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md](PAYMENT-PHASE-1-INCREMENT-1-IMPLEMENTATION-SPEC.md)
5. [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md)
6. [PAYMENT-PHASE-1-INCREMENT-1-FINAL-SECURITY-REVIEW.md](PAYMENT-PHASE-1-INCREMENT-1-FINAL-SECURITY-REVIEW.md)
7. [PAYMENT-PHASE-1-FINAL-DOCUMENTATION-CLOSURE-REPORT.md](PAYMENT-PHASE-1-FINAL-DOCUMENTATION-CLOSURE-REPORT.md)
8. [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md)

---

## 9. Stakeholder Communication Draft *(DRAFT — NOT SENT)*

> **Subject:** Prototype Baseline Update: InfraPulse Payment Phase 1 Decisions (B1–B5, INR-Only)
>
> Hello everyone,
>
> For the **Virtusa Jatayu Season 6 student prototype**, the InfraPulse Payment Phase 1 business decisions (**B1–B5**) have been **approved at the project-team level** by **Harish Kumar S P (Team Lead, Tech Igniters)** on `2026-12-25` (UTC) and recorded in `docs/payments/PAYMENT-PHASE-1-DECISION-RECORD.md` and `docs/payments/PAYMENT-PHASE-1-STAKEHOLDER-SIGN-OFF-PACKAGE.md`.
>
> **Important scope limitation:** This is **team-level student prototype approval only** — external client, Finance Department, legal authority, or independent business stakeholder approval has **not** been obtained because no external stakeholder is currently available. Separate formal production/business approval is required before any production or commercial use.
>
> **Summary of approved prototype decisions:**
> - **B1 (`Q1.1–Q1.4`):** Add a project-scoped `FINANCE_APPROVER` role managed exclusively by `PLATFORM_ADMINISTRATOR` (with anti-self, bidirectional admin separation, immutable role audit, least-privilege milestone-scoped access including dedicated `PAYMENT_HOLD` and `PAYMENT_CANCEL` permissions, no `PAYMENT_MANAGE`, multiple approvers allowed per project with 1 distinct approver per request, `CONTRACTOR_SUPERVISOR` limited to `PAYMENT_READ` + `PAYMENT_REQUEST_AUTH` without `PAYMENT_EVALUATE`, and `QUALITY_INSPECTOR` insulated from payment data by default).
> - **B2 (`Q2.1–Q2.3`, amended to `INR`-only):** Allow nullable `amount`, `currency_code`, and `contract_reference` during milestone creation while strictly blocking eligibility and authorization (`MISSING_CONTRACT_AMOUNT`) until authoritative positive `amount` and **`currency_code = 'INR'`** (**Indian Rupees / `₹`, displayed using `en-IN` locale**) are supplied. Any currency other than `INR` is rejected in Phase 1; `contract_reference` is optional display/traceability metadata and not an independent eligibility gate; all financial terms lock at `AUTHORIZATION_REQUESTED`.
> - **B3 (`Q3.1`):** Enforce one active payment milestone per Work Package (no partial percentage splits in Phase 1), preserving cancelled association history via `is_active = false` and `ON DELETE RESTRICT`.
> - **B4 (`Q4.1–Q4.2`):** Keep browser-based geofence anomalies advisory only (strict auto-blocking disabled), requiring explicit `FINANCE_APPROVER` acknowledgement persisted on both the milestone and immutable authorization event when warnings exist (`false`/`NULL`/`NULL` when none exist).
> - **B5 (`Q5.1`):** Require all-or-nothing human `QUALITY_INSPECTOR` acceptance with complete frozen evidence across all linked Work Packages (all linked packages mandatory in Phase 1).
>
> **Next step:** With both **B1–B5** (prototype baseline) and Prerequisite B (**`P0_BASELINE_PRESERVED`** at `v5.0` HEAD `56931a512edcaa83e3d96ebc8bd034e33b35e6b4`) satisfied, prototype implementation starts strictly with **Increment 1** (role and permission registration only, including registering `PAYMENT_HOLD` — with no payment tables, payment APIs, manual hold APIs, payment UI, or payment processing).
>
> Thank you,  
> *[Sender Name / Role — to be filled in before sending]*
