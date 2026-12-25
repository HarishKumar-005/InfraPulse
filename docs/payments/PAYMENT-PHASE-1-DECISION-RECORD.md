# Payment Phase 1 — Business Decision Record (ADR)

**Document Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION`** *(Project-level team approval for the Virtusa Jatayu Season 6 student prototype only — external client/Finance/legal stakeholder approval has **NOT** been obtained)*  
**Scope:** Payment Phase 1 — Milestone Eligibility & Payment Authorization Workflow (Design & Planning Only; Zero Code Implemented; **`INR` / `₹` Only**)  
**Baseline:** Branch `v5.0`, Commit `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (`Approved payment docs`; P0 hardening preserved intact in commit `399213a`), Alembic Head `2d9ef637df79`  
**Prerequisite B Status:** **`P0_BASELINE_PRESERVED`** *(Approved `2026-12-25` UTC by Harish Kumar S P, Team Lead, Tech Igniters; verified clean working tree)*  
**Related Documents:**
- Previous Concept Spec: [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md)
- Implementation Blueprint: [PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md)
- Test & Acceptance Plan: [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md)
- Stakeholder Sign-Off Package: [PAYMENT-PHASE-1-STAKEHOLDER-SIGN-OFF-PACKAGE.md](PAYMENT-PHASE-1-STAKEHOLDER-SIGN-OFF-PACKAGE.md)
- P0 Closure Report: [P0-V5-BASELINE-CLOSURE-REPORT.md](../audit/P0-V5-BASELINE-CLOSURE-REPORT.md)
- Final Use Case 2 Audit: [USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md](../audit/USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md)

> [!IMPORTANT]
> **Approval Scope & Limitation:** **B1–B5** (including the **INR-only** amendment to **B2**) are **`APPROVED`** as the **InfraPulse project team's design baseline for the Virtusa Jatayu Season 6 student prototype** by **Harish Kumar S P (Team Lead, Tech Igniters)** on **2026-12-25 (UTC)**. This is **NOT** approval from an external client, Finance Department, legal authority, or independent business stakeholder. **External stakeholder approval has not been obtained because no external stakeholder is currently available.** Formal production/business approval remains separate and required before any production or commercial rollout. No additional approvers, names, roles, or signatures are asserted.

---

## 1. Preflight Baseline Snapshot

| Check | Observed Value |
|---|---|
| Active Branch | `v5.0` |
| HEAD Commit | `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (`Approved payment docs`); commits atop `9b975b6`: `399213a` (`adding payment` — includes all 12 P0 hardening/audit files + initial 4 payment docs), `121f867` (`updated payment docs`), `56931a5` (`Approved payment docs`) |
| Alembic Head | `2d9ef637df79` (`add_ai_finding_routing_metadata_json`) |
| Working Tree | Clean (`git status --short` empty; zero unstaged/staged modifications). All 12 P0 baseline files are committed and preserved intact in `399213a` (`.env.example`, `docker-compose.yml`, `backend/app/core/config.py`, `backend/app/ai/services/inspection_service.py`, `backend/app/models/__init__.py`, `backend/requirements-dev.txt`, `backend/tests/test_ai_03_routing_and_explanations.py`, `backend/tests/test_ai_inspection_api.py`, `docs/ai/AI-03-MULTIMODEL-QUOTA-AWARE-VISION-EXPLANATION-IMPLEMENTATION-REPORT.md`, `docs/audit/P0-V5-BASELINE-CLOSURE-REPORT.md`, `docs/audit/USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md`, `docs/audit/USE-CASE-2-REQUIREMENT-TRACEABILITY.csv`). |
| Prerequisite B Decision | **`P0_BASELINE_PRESERVED`** — Approved `2026-12-25` UTC by **Harish Kumar S P (Team Lead, Tech Igniters)**. Existing P0 work is protected; do not overwrite, discard, or silently absorb it into Payment Phase 1 changes. **Zero direct file overlap** between these 12 P0 files and Increment 1's 16 target files + Migration A (`backend/app/models/__init__.py` is an adjacent touchpoint only in **Increment 2** when registering the 3 new ORM models). |
| P0 Closure Decision | `READY_WITH_DOCUMENTED_LIMITATIONS` (`222` backend pytest passing, `44/44` Vitest files passing across full + standalone rerun, disposable `infrapulse_migration_test` round-trip clean) |
| Known Dev-DB Artifact | Leftover test project `7cb938b5-aeec-4db7-93bd-b136bb9363ee` (`Live AI Prep 90916b01`, `2` audit events) in `infrapulse` from P0 `--noconftest` incident (documented for owner admin cleanup) |
| Payment Implementation Status | **Zero** payment models, tables, migrations, routers, services, or UI exist in `v5.0` |

---

## 2. Approved Prototype Business Decisions (B1–B5)

All five decisions carry status **`APPROVED`** *(team-level student prototype baseline only — external stakeholder/production approval has not been obtained)*.

### B1 — New Project-Scoped `FINANCE_APPROVER` Role
- **Status:** `APPROVED` *(student prototype baseline)*
- **Decision Statement:** Introduce a new project-scoped role code **`FINANCE_APPROVER`** in `roles` / `user_project_roles`, strictly separate from `QUALITY_INSPECTOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `PROJECT_ADMINISTRATOR`, and `PLATFORM_ADMINISTRATOR`.
- **Rationale:**
  - `QUALITY_INSPECTOR` owns technical quality sign-off (`inspection:decide` → `ACCEPTED` / `REWORK_REQUIRED`), not financial release.
  - `PROJECT_ADMINISTRATOR` configures projects, contractors, zones, memberships, and milestones; letting PA unilaterally approve payments breaks segregation of duties.
  - `user_project_roles` enforces partial unique index `uq_user_project_active_membership` (`WHERE is_active IS true` on `(user_id, project_id)`), meaning one active role per user per project. Adding `FINANCE_APPROVER` structurally guarantees that a user acting as `FINANCE_APPROVER` on a project **cannot simultaneously** hold `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, or `QUALITY_INSPECTOR` on that project.
- **Concrete Impact:**
  - Alembic migration updating `roles` CHECK constraint `valid_role_code` and seeding row `FINANCE_APPROVER`.
  - Add `RoleCode.FINANCE_APPROVER` to `PROJECT_WIDE_ROLES` and `ROLE_PERMISSIONS` in `backend/app/core/permissions.py`.
  - Add `'FINANCE_APPROVER'` to `RoleCode` in `frontend/src/types/domain.ts`, the `PLATFORM_ADMINISTRATOR` Finance Approver management UI (`PlatformAdminPage.tsx`; excluded from the `PROJECT_ADMINISTRATOR` `MembershipsPage.tsx` assignable role dropdown), and role display helpers.
  - **Assign & Revoke Authority:** Only **`PLATFORM_ADMINISTRATOR`** may assign or revoke `FINANCE_APPROVER` memberships on a project (via a dedicated platform-admin project-finance-approver endpoint or strictly gated membership branch), **with mandatory anti-self-assignment and anti-self-revocation** (`target_user_id != actor_user_id`) **and bidirectional separation from active `PLATFORM_ADMINISTRATOR` status**: users with active `PLATFORM_ADMINISTRATOR` status **cannot** be assigned `FINANCE_APPROVER` (even by a *different* Platform Admin), and active `FINANCE_APPROVER` users **cannot** be granted `PLATFORM_ADMINISTRATOR` (enforced server-side under locks `1000 → 1001`). Any future small-org exception requires separate explicit written stakeholder approval, time-bounding, and audit flagging.
  - **Least-Privilege Data Access:** `FINANCE_APPROVER` receives **only** `PROJECT_READ` (restricted project-context permission) plus the five payment permissions: `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, **`PAYMENT_CANCEL`** (pre-`AUTHORIZED` cancellation only with mandatory reason, locked revalidation, and immutable audit event), and **`PAYMENT_HOLD`** (apply/clear manual compliance holds before `AUTHORIZED` with mandatory non-blank reason, locked revalidation `2001 → 2002 → 2004`, and distinct immutable audit events `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED`). `FINANCE_APPROVER` receives **strictly NO `PAYMENT_MANAGE`**, **NO `PAYMENT_REQUEST_AUTH`**, and **no** unrestricted project-wide `CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, or `AUDIT_READ`. `PROJECT_ADMINISTRATOR` receives `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_CANCEL`, and **`PAYMENT_HOLD`** (no `PAYMENT_REQUEST_AUTH`, no `PAYMENT_AUTHORIZE`). `CONTRACTOR_SUPERVISOR` receives **`PAYMENT_READ`** and **`PAYMENT_REQUEST_AUTH`** for own contractor only (may view own milestone status and existing eligibility information via `PAYMENT_READ`, **cannot execute `PAYMENT_EVALUATE`**, and lacks `PAYMENT_MANAGE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, and `PAYMENT_HOLD`). `PLATFORM_ADMINISTRATOR` has **zero** payment operation permissions (performs `FINANCE_APPROVER` assignment/revocation via platform administration authority only). `FIELD_ENGINEER` has **zero** payment permissions. `PAYMENT_HOLD` is a proposed dedicated permission (`payment:hold`) — neither `PAYMENT_EVALUATE` nor `PAYMENT_MANAGE` is reused for Finance Approver hold operations. Financial review accesses strictly linked milestones, linked contractors, linked Work Packages, linked frozen evidence snapshots, corresponding `QUALITY_INSPECTOR` decisions, and relevant financial/operational audit records via milestone-scoped endpoints (Increment 2). **`QUALITY_INSPECTOR`** receives **zero** payment permissions by default so technical QA stays insulated from payment amounts and authorization outcomes unless an explicit business requirement is approved.
  - **Immutable Role-Change Audit:** Every `FINANCE_APPROVER` assignment and revocation must emit an append-only `audit_events` record (`FINANCE_APPROVER_ASSIGNED` / `FINANCE_APPROVER_REVOKED`) containing `actor_user_id`, `target_user_id`, `project_id`, `action`, mandatory non-blank `reason`, timezone-aware UTC `occurred_at`, and `request_id` (correlation ID).
  - **Project-Level Isolation:** Assignments are strictly project-scoped rows in `user_project_roles`. Granting `FINANCE_APPROVER` on Project A confers zero read or approval access on Project B.
  - **Separation Guarantee:** `uq_user_project_active_membership` prevents holding `FINANCE_APPROVER` alongside `QUALITY_INSPECTOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, or `PROJECT_ADMINISTRATOR` in the same project.
- **Rejected Alternative:** Dual-PA approval using two `PROJECT_ADMINISTRATOR` accounts (rejected because it weakens role clarity and fails to separate operational admin from financial governance) and permitting one Platform Admin to grant `FINANCE_APPROVER` to another active Platform Admin (rejected because it creates collusion/privilege-escalation risk).
- **Resolved Design Baselines (`APPROVED` for Student Prototype):**
  - **Q1.1 (Assign/Revoke Authority & Admin Exclusion):** **`PLATFORM_ADMINISTRATOR` only**, excluding self-assign/self-revoke (`target_user_id != actor_user_id`) **and** bidirectionally excluding active `PLATFORM_ADMINISTRATOR` accounts from `FINANCE_APPROVER`.
  - **Q1.2 (Multi-Project Service):** **Yes** — a `FINANCE_APPROVER` may serve in multiple projects via separate project-scoped `user_project_roles` memberships (each project isolated independently).
  - **Q1.3 (Approver Count):** **One distinct `FINANCE_APPROVER`** (`authorized_by != requested_by`) is required **per authorization request**. **Multiple `FINANCE_APPROVER` memberships may exist within a single project** (no single-approver-per-project restriction). Tiered multi-approver thresholds are deferred to Phase 2+.
  - **Q1.4 (`QUALITY_INSPECTOR` Financial Visibility):** **Denied by default** — do not expose payment amounts or authorization outcomes to `QUALITY_INSPECTOR` unless stakeholders approve a documented business requirement.

---

### B2 — Nullable Milestone Amount & Contract Reference Until Authoritative Source Exists (`INR`-Only)
- **Status:** `APPROVED` *(student prototype baseline — amended to **`INR`-only** on 2026-12-25)*
- **Decision Statement:** Make `amount` (`NUMERIC(18, 2)`), `currency_code` (`CHAR(3)` — **`'INR'` only** in Phase 1), and `contract_reference` (`VARCHAR(120)`) **nullable during milestone creation** (`PENDING` / `HELD`). Never invent, estimate, or hardcode contract amounts. However, **missing `amount` (or `currency_code`) MUST prevent `ELIGIBLE`, `request-authorization`, and `authorize`**, placing the milestone on `HELD` with hold reason **`MISSING_CONTRACT_AMOUNT`**. **Indian Rupees (`INR` / `₹`) is the only supported currency in Payment Phase 1.** **`contract_reference` is display and traceability metadata only — its absence is NOT an independent eligibility failure or hold gate in Phase 1** (it may be supplied when available, and if supplied it locks immutably alongside `amount` and `currency_code` at `AUTHORIZATION_REQUESTED` / `AUTHORIZED`).
- **Rationale:** InfraPulse has **zero** tender, BOQ, ERP, or contract-value tables today. Allowing nullable creation avoids fabricated numbers while blocking financial authorization until an authoritative `INR` amount is supplied. Restricting Phase 1 to `INR` avoids exchange-rate and cross-border complexity outside student prototype scope.
- **Concrete Impact:**
  - DB constraints: `amount IS NULL OR amount > 0`; **`currency_code IS NULL OR currency_code = 'INR'`**; `(amount IS NULL AND currency_code IS NULL) OR (amount IS NOT NULL AND currency_code IS NOT NULL)`.
  - **Phase 1 `INR`-Only Validation:** Backend Pydantic/service validation **must** require `currency_code == 'INR'` whenever `amount` is provided and **reject every other value** (`422` — including non-`INR` codes, lowercase values, obsolete codes, unknown codes, and test codes). Exact fixed-point arithmetic uses `NUMERIC(18, 2)` (`Decimal`, never `float`). Future non-`INR` currency support is explicitly **outside Phase 1 scope**.
  - Hold rule: `amount IS NULL` or `currency_code IS NULL` adds **`MISSING_CONTRACT_AMOUNT`** and prevents `ELIGIBLE`, `request-authorization`, and `authorize`. Missing `contract_reference` alone never triggers `MISSING_CONTRACT_AMOUNT` or any other hold.
  - **Financial Term Lock:** Once `status IN ('AUTHORIZATION_REQUESTED', 'AUTHORIZED')`, `amount`, `currency_code`, `contract_reference`, and linked `work_package` bindings are **locked immutably** (`409 Conflict` on modification attempts).
  - **Immutable Event Snapshots:** Every `payment_authorization_events` row (and corresponding `audit_events` payload) snapshots `amount_snapshot`, `currency_code_snapshot` (`'INR'` or `NULL`), and `contract_reference_snapshot` at the moment of the event.
  - API & UI render **`₹`** using Indian locale (**`en-IN`**) with `INR` currency formatting when configured, and `"Not configured (pending authoritative contract source)"` instead of `₹0.00` when `amount` is `NULL`.
- **Rejected Alternative:** Mandatory `amount > 0` at milestone creation (rejected because no authoritative contract source exists yet), allowing `AUTHORIZED` with `amount IS NULL` (rejected because authorizing an unpriced financial commitment creates ambiguous liability), regex-only currency validation (rejected because it permits invalid/non-`INR` 3-letter codes), and multi-currency processing in Phase 1 (deferred outside Phase 1 scope).
- **Resolved Design Baselines (`APPROVED` for Student Prototype):**
  - **Q2.1 (Missing Amount Gate):** `amount IS NULL` or `currency_code IS NULL` **must block** financial authorization (`MISSING_CONTRACT_AMOUNT`).
  - **Q2.2 (Term Lock):** Financial terms lock immutably upon entering `AUTHORIZATION_REQUESTED` or `AUTHORIZED`.
  - **Q2.3 (Currency Code — Amended to `INR`-Only):** **`INR` (Indian Rupees / `₹`, displayed via `en-IN` locale)** is the **sole supported currency** in Payment Phase 1, required iff `amount IS NOT NULL`. Any currency code other than `'INR'` is rejected (`422` + DB `CHECK`).

---

### B3 — One Active Payment Milestone per Work Package (No Partial Percentage Splits)
- **Status:** `APPROVED` *(student prototype baseline)*
- **Decision Statement:** Enforce **at most one active (non-`CANCELLED`) payment milestone per `work_package_id`**. Do not implement percentage-based partial splits, retention holdbacks, or multi-milestone drawdowns in Phase 1.
- **Rationale:** Eliminates double-claiming risk across overlapping milestones without adding complex fractional allocation ledgers in Phase 1.
- **Concrete Impact:**
  - Standardized boolean column name across **all** documents, schema, indexes, and application logic: **`is_active`** (`BOOLEAN NOT NULL DEFAULT true`) on `payment_milestone_work_packages`. *(Legacy draft name `is_milestone_active` is retired.)*
  - Partial unique index: `uq_pmwp_active_work_package ON payment_milestone_work_packages (work_package_id) WHERE is_active IS true`.
  - When a milestone transitions to `CANCELLED`, its association rows flip atomically to **`is_active = false`** (never hard-deleted), freeing the `work_package_id` for a replacement milestone while preserving full cancelled association history.
  - **Foreign-Key History Protection:** `payment_milestone_work_packages.milestone_id`, `payment_milestone_work_packages.work_package_id`, and `payment_authorization_events.milestone_id` ALL use **`ON DELETE RESTRICT`** (NOT `ON DELETE CASCADE`) so database deletion can **never** destroy financial history. Furthermore, `infrapulse_runtime` receives `SELECT, INSERT, UPDATE` only (no `DELETE`, no `TRUNCATE`) on `payment_milestones` and `payment_milestone_work_packages`, and `SELECT, INSERT` only on `payment_authorization_events`.
  - One milestone **may** bind `1..N` Work Packages belonging to the **same `project_id` and `contractor_id`**.
- **Rejected Alternative:** Percentage-split allocations across multiple milestones (deferred to Phase 2+ if BOQ/RA-billing is introduced) and `ON DELETE CASCADE` (rejected because it risks destroying financial history).
- **Resolved Design Baseline (`APPROVED` for Student Prototype):**
  - **Q3.1 (Cancelled Association History):** **Preserve** cancelled association rows with `is_active = false` and `ON DELETE RESTRICT`; zero hard-deletes.

---

### B4 — Advisory Geofence Handling (Do Not Auto-Block Financial Eligibility)
- **Status:** `APPROVED` *(student prototype baseline)*
- **Decision Statement:** Keep PostGIS geofence evaluation results (`WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY`, etc.) **advisory only by default**. Do **not** automatically block payment eligibility solely on self-reported browser GPS readings.
- **Rationale:** As verified in the Use Case 2 audit, browser geolocation is optional, unattested telemetry prone to urban-canyon/indoor drift, and cannot cryptographically prove physical presence. Auto-blocking payouts on unreliable browser GPS would create unfair contractor holds and operational deadlocks.
- **Concrete Impact:**
  - Eligibility assessment surfaces a **non-blocking advisory warning summary** (e.g., `has_geofence_advisory_warning: true`, count of `OUTSIDE_ZONE` / `LOW_ACCURACY` checks) for `FINANCE_APPROVER` visibility.
  - A `FINANCE_APPROVER` or `PROJECT_ADMINISTRATOR` may still place an explicit `MANUAL_COMPLIANCE_HOLD` after human review.
- **Rejected Alternative:** Hard-blocking eligibility automatically when any evidence photo reports `OUTSIDE_ZONE` or `LOW_ACCURACY`.
- **Resolved Design Baselines (`APPROVED` for Student Prototype):**
  - **Q4.1 (Geofence Warning Acknowledgement):** When any linked evidence item carries an advisory geofence warning (`OUTSIDE_ZONE`, `LOW_ACCURACY`, or `BOUNDARY_UNCERTAIN`), `FINANCE_APPROVER` **must** explicitly acknowledge it before authorization (authorization is blocked without acknowledgement). Record `geofence_warning_acknowledged = true`, `geofence_warning_acknowledged_by` (matching the authorizing `actor_user_id`), `geofence_warning_acknowledged_at` (UTC, matching transaction `occurred_at`), and `geofence_advisory_summary_json` both on `payment_milestones` (current/latest authorization state) and in the immutable `payment_authorization_events` row (authoritative historical snapshot). When **no** warning exists, acknowledgement remains `false`, `_by` and `_at` remain `NULL`, and an empty/no-warning summary is recorded consistently.
  - **Q4.2 (Strict Geofence Policy):** Remains **disabled** in Phase 1. Re-evaluation occurs only after physical mobile GPS pilot validation and potential hardware attestation in Phase 2+.

---

### B5 — All-or-Nothing Acceptance of Mandatory Linked Work Packages
- **Status:** `APPROVED` *(student prototype baseline)*
- **Decision Statement:** Every mandatory linked `work_package` on a milestone must have a valid human `QUALITY_INSPECTOR` `ACCEPTED` decision linked to a complete, frozen `SUBMITTED` evidence snapshot, with zero unresolved rework or newer unaccepted submissions, **before** the milestone can become `ELIGIBLE`.
- **Rationale:** Mirrors the existing dependency-readiness invariant (`READY_TO_START` requires every mandatory predecessor `ACCEPTED`) and prevents partial payouts for incomplete milestone scopes.
- **Concrete Impact:**
  - Milestones with `1..N` mandatory packages evaluate **all** mandatory packages atomically inside `LOCK_NAMESPACE_PAYMENT = 2004`.
  - If even one linked package is not `ACCEPTED`, lacks valid snapshot-complete evidence, or enters rework/re-submission, the milestone transitions to / remains in `HELD` with explicit per-package hold reasons.
  - **Phase 1 rule:** Every linked Work Package is mandatory (`is_mandatory = true`, enforced by DB CHECK and API validation). Optional links (`is_mandatory = false`) are excluded from Phase 1.
- **Rejected Alternative:** Partial pro-rata eligibility for subsets of accepted Work Packages within a single milestone.
- **Resolved Design Baseline (`APPROVED` for Student Prototype):**
  - **Q5.1 (Mandatory Links Only):** **All** linked Work Packages are mandatory in Phase 1 (`is_mandatory` is enforced `true` via DB `CHECK (is_mandatory IS true)` and API validation — no optional `is_mandatory = false` links in Phase 1).

---

## 2.6 Re-Evaluation, Lock Discipline & Future Void/Reversal Boundary

### Canonical Advisory Lock Constant (Reconciled)
Live inspection of `backend/app/db/locks.py` confirmed **9 existing constants**:
- `1000` `LOCK_NAMESPACE_PLATFORM_ADMIN` · `1001` `LOCK_NAMESPACE_MEMBERSHIP` · `1002` `LOCK_NAMESPACE_CONTRACTOR` · `1003` `LOCK_NAMESPACE_WORK_ZONE` · `1004` `LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY` · `1005` `LOCK_NAMESPACE_EVIDENCE_REQUIREMENT` · `2001` `LOCK_NAMESPACE_RESERVATION` · `2002` `LOCK_NAMESPACE_DEPENDENCY` · `2003` `LOCK_NAMESPACE_AI_SCREENING` *(occupied!)*

Therefore, **`LOCK_NAMESPACE_PAYMENT = 2004`** is the single canonical, collision-free constant across **all** Payment Phase 1 specifications, ADR, blueprint, and test plan. Canonical acquisition order: **`2001 → 2002 → 2004`** when all relevant lock domains are involved (and `1000 → 1001` when `PLATFORM_ADMINISTRATOR` assigns/revokes `FINANCE_APPROVER`).

### Mandatory Pre-Authorization Revalidation & Automatic Hold Rule
1. Never trust a previously cached `ELIGIBLE` or `AUTHORIZATION_REQUESTED` status.
2. Both `request-authorization` and `authorize` must revalidate inside a single transaction under locks `2001 → 2002 → 2004`: active project, active mandatory Work Packages, valid `QUALITY_INSPECTOR` `ACCEPTED` decisions, complete frozen `SUBMITTED` evidence snapshots, zero unresolved rework or newer unaccepted submissions, contractual attestation, absence of manual compliance hold, and non-null `amount` + `currency_code` (**`MISSING_CONTRACT_AMOUNT`**).
3. If **any** prerequisite fails or regressed before `AUTHORIZED`: **atomically transition the milestone to `HELD`** with exact `hold_reason_codes_json`, append `payment_authorization_events` + `audit_events` rows, **commit the `HELD` transition**, and return **`409 Conflict` (`MILESTONE_PLACED_ON_HOLD`)** with the committed hold summary.
4. **Already-`AUTHORIZED` Records Are Immutable:** Once `AUTHORIZED`, a milestone and its `payment_authorization_events` rows must **never** be silently modified, re-evaluated back to `HELD`, or deleted.
5. **Future Audited Void / Reversal Boundary (Phase 2+):** Corrections to an already-`AUTHORIZED` milestone require a future compensating workflow — adding `VOIDED` / `REVERSED` states and an append-only compensating event (`AUTHORIZATION_VOIDED` / `AUTHORIZATION_REVERSED`) referencing the original `authorized_event_id`, mandatory reason, and independent authorized approver — never altering or deleting the original authorization record.

---

## 3. Three-Phase Payment Roadmap & Deferred Boundaries

InfraPulse retains an explicit non-custodial architecture across all three phases — **InfraPulse never directly holds, pools, custodies, or controls contractor funds**:

| Phase | Scope | Key Guardrails / Dependencies |
|---|---|---|
| **Phase 1 — Milestone Eligibility & Payment Authorization** *(This ADR)* | Milestone creation, WP mapping, eligibility checks, hold reasons, CS requests, separate `FINANCE_APPROVER` authorization, maker-checker, immutable authorization history | Non-custodial, non-settlement. `AUTHORIZED` = internal authorization only (no money moved). Zero AI financial authority. |
| **Phase 2 — Regulated Payment Provider Integration** *(Deferred)* | Evaluate regulated payment providers & banking partners, onboarding/KYC, payment instruction APIs, provider transaction refs, webhooks, settlement reconciliation, failure/refund/reversal handling | Provider executes only the regulated activities it is licensed/authorized to perform. Do **not** assume an ordinary payment gateway supports escrow or conditional disbursement — verify contractual/regulatory capability before selection. |
| **Phase 3 — Provider-Managed Escrow & Conditional Vendor Payout** *(Deferred)* | Evaluate bank/regulated provider supporting escrow, provider-managed fund custody, contractual milestone release conditions, conditional release instructions, dispute/compliance holds, refunds/reversals/reconciliation, multi-party approvals | InfraPulse acts solely as operational verification & orchestration layer; never directly custodies contractor funds. Requires legal, regulatory, banking, and contractual sign-off (not yet satisfied). |
| **Prohibited / Out of Scope** | Cryptocurrency, blockchain, smart contracts, AI confidence ≥ 85% auto-release, direct InfraPulse fund custody | Excluded unless formally re-chartered. |

*Additional deferred accounting items (outside Phase 1 scope):* retention holdbacks, tax/TDS/GST calculations, beneficiary bank-account vault, tiered multi-approver thresholds, and any future non-`INR` currency or exchange-rate support.

---

## 4. Team-Level Prototype Approval Register

> [!NOTE]
> **External Stakeholder Disclaimer:** The approvals below are **project-level product and technical design approvals for the Virtusa Jatayu Season 6 student prototype**. They are **NOT** approvals from an external client, Finance Department, legal authority, or independent business stakeholder. **External stakeholder approval has not been obtained because no external stakeholder is currently available.** Separate formal production/business approval is required prior to any production or commercial deployment.

| Decision | Current Status | Approver Name / Role | Decision Date (UTC) | Scope / Evidence / Amendments |
|---|---|---|---|---|
| **B1** — `FINANCE_APPROVER` role incl. `PAYMENT_HOLD` & `PAYMENT_CANCEL` (`Q1.1–Q1.4`) | `APPROVED` *(prototype)* | **Harish Kumar S P** — Team Lead, Tech Igniters | `2026-12-25` | Project-level student prototype design approval; direct written instruction in InfraPulse session (`2026-12-25T09:20:45Z`). External approval not obtained. |
| **B2** — Nullable `amount`/`currency_code`/`contract_reference`; **`INR`-only** (`Q2.1–Q2.3`) | `APPROVED` *(prototype, amended)* | **Harish Kumar S P** — Team Lead, Tech Igniters | `2026-12-25` | Amended on `2026-12-25`: **Indian Rupees (`INR` / `₹`, `en-IN` locale) is the only supported Phase 1 currency.** Project-level student prototype approval only; external approval not obtained. |
| **B3** — One active milestone per WP, `is_active`, `ON DELETE RESTRICT` (`Q3.1`) | `APPROVED` *(prototype)* | **Harish Kumar S P** — Team Lead, Tech Igniters | `2026-12-25` | Project-level student prototype design approval; direct written instruction in InfraPulse session (`2026-12-25T09:20:45Z`). External approval not obtained. |
| **B4** — Advisory geofence + dual milestone/event acknowledgement; strict disabled (`Q4.1–Q4.2`) | `APPROVED` *(prototype)* | **Harish Kumar S P** — Team Lead, Tech Igniters | `2026-12-25` | Project-level student prototype design approval; direct written instruction in InfraPulse session (`2026-12-25T09:20:45Z`). External approval not obtained. |
| **B5** — All linked WPs mandatory & `ACCEPTED` (`Q5.1`) | `APPROVED` *(prototype)* | **Harish Kumar S P** — Team Lead, Tech Igniters | `2026-12-25` | Project-level student prototype design approval; direct written instruction in InfraPulse session (`2026-12-25T09:20:45Z`). External approval not obtained. |
