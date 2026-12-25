# Payment Phase 1 — Business Decision Record (ADR)

**Document Status:** **`PROPOSED` — Pending Explicit Stakeholder Sign-Off**  
**Scope:** Payment Phase 1 — Milestone Eligibility & Payment Authorization Workflow (Design & Planning Only; Zero Code Implemented)  
**Baseline:** Branch `v5.0`, Commit `9b975b6e3a22a825f69c3fe885ea1e8e41771e00` (with uncommitted P0 baseline-hardening edits), Alembic Head `2d9ef637df79`  
**Related Documents:**
- Previous Concept Spec: [PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md](PAYMENT-MILESTONE-PHASE-1-READINESS-AND-IMPLEMENTATION-SPEC.md)
- Implementation Blueprint: [PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md)
- Test & Acceptance Plan: [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md)
- P0 Closure Report: [P0-V5-BASELINE-CLOSURE-REPORT.md](../audit/P0-V5-BASELINE-CLOSURE-REPORT.md)
- Final Use Case 2 Audit: [USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md](../audit/USE-CASE-2-FINAL-IMPLEMENTATION-GAP-AUDIT.md)

> [!IMPORTANT]
> **Approval Rule:** None of the decisions below are approved yet. Every decision is recorded as **`PROPOSED`** pending explicit written stakeholder sign-off in Section 4. Implementation (migrations, models, endpoints, UI) **must not begin** until this record is reviewed and approved.

---

## 1. Preflight Baseline Snapshot

| Check | Observed Value |
|---|---|
| Active Branch | `v5.0` |
| HEAD Commit | `9b975b6e3a22a825f69c3fe885ea1e8e41771e00` (`Completely Redesigned Shiftover`) |
| Alembic Head | `2d9ef637df79` (`add_ai_finding_routing_metadata_json`) |
| Working Tree | P0 closure edits uncommitted (`.env.example`, `docker-compose.yml`, `backend/app/core/config.py`, `backend/app/ai/services/inspection_service.py`, `backend/app/models/__init__.py`, `backend/requirements-dev.txt`, AI tests, AI-03 report, plus untracked `docs/audit/` and `docs/payments/`). All preserved intact. |
| P0 Closure Decision | `READY_WITH_DOCUMENTED_LIMITATIONS` (`222` backend pytest passing, `44/44` Vitest files passing across full + standalone rerun, disposable `infrapulse_migration_test` round-trip clean) |
| Known Dev-DB Artifact | Leftover test project `7cb938b5-aeec-4db7-93bd-b136bb9363ee` (`Live AI Prep 90916b01`, `2` audit events) in `infrapulse` from P0 `--noconftest` incident (documented for owner admin cleanup) |
| Payment Implementation Status | **Zero** payment models, tables, migrations, routers, services, or UI exist in `v5.0` |

---

## 2. Proposed Business Decisions (B1–B5)

All five decisions carry status **`PROPOSED`** (not approved).

### B1 — New Project-Scoped `FINANCE_APPROVER` Role
- **Status:** `PROPOSED`
- **Decision Statement:** Introduce a new project-scoped role code **`FINANCE_APPROVER`** in `roles` / `user_project_roles`, strictly separate from `QUALITY_INSPECTOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `PROJECT_ADMINISTRATOR`, and `PLATFORM_ADMINISTRATOR`.
- **Rationale:**
  - `QUALITY_INSPECTOR` owns technical quality sign-off (`inspection:decide` → `ACCEPTED` / `REWORK_REQUIRED`), not financial release.
  - `PROJECT_ADMINISTRATOR` configures projects, contractors, zones, memberships, and milestones; letting PA unilaterally approve payments breaks segregation of duties.
  - `user_project_roles` enforces partial unique index `uq_user_project_active_membership` (`WHERE is_active IS true` on `(user_id, project_id)`), meaning one active role per user per project. Adding `FINANCE_APPROVER` structurally guarantees that a user acting as `FINANCE_APPROVER` on a project **cannot simultaneously** hold `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, or `QUALITY_INSPECTOR` on that project.
- **Concrete Impact:**
  - Alembic migration updating `roles` CHECK constraint `valid_role_code` and seeding row `FINANCE_APPROVER`.
  - Add `RoleCode.FINANCE_APPROVER` to `PROJECT_WIDE_ROLES` and `ROLE_PERMISSIONS` in `backend/app/core/permissions.py`.
  - Add `'FINANCE_APPROVER'` to `RoleCode` in `frontend/src/types/domain.ts`, membership admin dropdowns, and role display helpers.
  - **Assign & Revoke Authority:** Only **`PLATFORM_ADMINISTRATOR`** may assign or revoke `FINANCE_APPROVER` memberships on a project (via a dedicated platform-admin project-finance-approver endpoint or strictly gated membership branch), **with mandatory anti-self-assignment and anti-self-revocation** (`target_user_id != actor_user_id`). `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, and `FINANCE_APPROVER` **cannot** assign or revoke `FINANCE_APPROVER`.
  - **Project-Level Isolation:** Assignments are strictly project-scoped rows in `user_project_roles`. Granting `FINANCE_APPROVER` on Project A confers zero read or approval access on Project B.
  - **Separation Guarantee:** `uq_user_project_active_membership` prevents holding `FINANCE_APPROVER` alongside `QUALITY_INSPECTOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, or `PROJECT_ADMINISTRATOR` in the same project.
- **Rejected Alternative:** Dual-PA approval using two `PROJECT_ADMINISTRATOR` accounts (rejected because it weakens role clarity and fails to separate operational admin from financial governance).
- **Resolved Design Baselines (Pending Final Stakeholder Sign-Off):**
  - **Q1.1 (Assign/Revoke Authority):** **`PLATFORM_ADMINISTRATOR` only**, strictly excluding self-assignment/self-revocation (`target_user_id != actor_user_id`).
  - **Q1.2 (Multi-Project Service):** **Yes** — a `FINANCE_APPROVER` may serve in multiple projects via separate project-scoped `user_project_roles` memberships (each project isolated independently).
  - **Q1.3 (Approver Count):** **One distinct `FINANCE_APPROVER`** (`authorized_by != requested_by`) is sufficient for Phase 1. Tiered multi-approver thresholds are deferred to Phase 2+.

---

### B2 — Nullable Milestone Amount & Contract Reference Until Authoritative Source Exists
- **Status:** `PROPOSED`
- **Decision Statement:** Make `amount` (`NUMERIC(18, 2)`), `currency_code` (`CHAR(3)` ISO 4217 uppercase), and `contract_reference` (`VARCHAR(120)`) **nullable during milestone creation** (`PENDING` / `HELD`). Never invent, estimate, or hardcode contract amounts. However, **missing `amount` (or `currency_code`) MUST prevent `ELIGIBLE`, `request-authorization`, and `authorize`**, placing the milestone on `HELD` with hold reason **`MISSING_CONTRACT_AMOUNT`**.
- **Rationale:** InfraPulse has **zero** tender, BOQ, ERP, or contract-value tables today. Allowing nullable creation avoids fabricated numbers while blocking financial authorization until an authoritative amount and currency are supplied.
- **Concrete Impact:**
  - DB constraints: `amount IS NULL OR amount > 0`; `currency_code IS NULL OR currency_code ~ '^[A-Z]{3}$'`; `(amount IS NULL AND currency_code IS NULL) OR (amount IS NOT NULL AND currency_code IS NOT NULL)`.
  - Hold rule: `amount IS NULL` adds **`MISSING_CONTRACT_AMOUNT`** and prevents `ELIGIBLE`, `request-authorization`, and `authorize`.
  - **Financial Term Lock:** Once `status IN ('AUTHORIZATION_REQUESTED', 'AUTHORIZED')`, `amount`, `currency_code`, `contract_reference`, and linked `work_package` bindings are **locked immutably** (`409 Conflict` on modification attempts).
  - **Immutable Event Snapshots:** Every `payment_authorization_events` row (and corresponding `audit_events` payload) snapshots `amount_snapshot`, `currency_code_snapshot`, and `contract_reference_snapshot` at the moment of the event.
  - API & UI render `"Not configured (pending authoritative contract source)"` instead of `$0.00` or `₹0.00`.
- **Rejected Alternative:** Mandatory `amount > 0` at milestone creation (rejected because no authoritative contract source exists yet) or allowing `AUTHORIZED` with `amount IS NULL` (rejected because authorizing an unpriced financial commitment creates ambiguous liability).
- **Resolved Design Baselines (Pending Final Stakeholder Sign-Off):**
  - **Q2.1 (Missing Amount Gate):** `amount IS NULL` **must block** financial authorization (`MISSING_CONTRACT_AMOUNT`).
  - **Q2.2 (Term Lock):** Financial terms lock immutably upon entering `AUTHORIZATION_REQUESTED` or `AUTHORIZED`.
  - **Q2.3 (Currency Codes):** Uppercase ISO 4217 3-letter code (`^[A-Z]{3}$`) required iff `amount IS NOT NULL`.

---

### B3 — One Active Payment Milestone per Work Package (No Partial Percentage Splits)
- **Status:** `PROPOSED`
- **Decision Statement:** Enforce **at most one active (non-`CANCELLED`) payment milestone per `work_package_id`**. Do not implement percentage-based partial splits, retention holdbacks, or multi-milestone drawdowns in Phase 1.
- **Rationale:** Eliminates double-claiming risk across overlapping milestones without adding complex fractional allocation ledgers in Phase 1.
- **Concrete Impact:**
  - Standardized boolean column name across **all** documents, schema, indexes, and application logic: **`is_active`** (`BOOLEAN NOT NULL DEFAULT true`) on `payment_milestone_work_packages`. *(Legacy draft name `is_milestone_active` is retired.)*
  - Partial unique index: `uq_pmwp_active_work_package ON payment_milestone_work_packages (work_package_id) WHERE is_active IS true`.
  - When a milestone transitions to `CANCELLED`, its association rows flip atomically to **`is_active = false`** (never hard-deleted), freeing the `work_package_id` for a replacement milestone while preserving full cancelled association history.
  - **Foreign-Key History Protection:** `payment_milestone_work_packages.milestone_id`, `payment_milestone_work_packages.work_package_id`, and `payment_authorization_events.milestone_id` ALL use **`ON DELETE RESTRICT`** (NOT `ON DELETE CASCADE`) so database deletion can **never** destroy financial history. Furthermore, `infrapulse_runtime` receives `SELECT, INSERT, UPDATE` only (no `DELETE`, no `TRUNCATE`) on `payment_milestones` and `payment_milestone_work_packages`, and `SELECT, INSERT` only on `payment_authorization_events`.
  - One milestone **may** bind `1..N` Work Packages belonging to the **same `project_id` and `contractor_id`**.
- **Rejected Alternative:** Percentage-split allocations across multiple milestones (deferred to Phase 2+ if BOQ/RA-billing is introduced) and `ON DELETE CASCADE` (rejected because it risks destroying financial history).
- **Resolved Design Baseline (Pending Final Stakeholder Sign-Off):**
  - **Q3.1 (Cancelled Association History):** **Preserve** cancelled association rows with `is_active = false` and `ON DELETE RESTRICT`; zero hard-deletes.

---

### B4 — Advisory Geofence Handling (Do Not Auto-Block Financial Eligibility)
- **Status:** `PROPOSED`
- **Decision Statement:** Keep PostGIS geofence evaluation results (`WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY`, etc.) **advisory only by default**. Do **not** automatically block payment eligibility solely on self-reported browser GPS readings.
- **Rationale:** As verified in the Use Case 2 audit, browser geolocation is optional, unattested telemetry prone to urban-canyon/indoor drift, and cannot cryptographically prove physical presence. Auto-blocking payouts on unreliable browser GPS would create unfair contractor holds and operational deadlocks.
- **Concrete Impact:**
  - Eligibility assessment surfaces a **non-blocking advisory warning summary** (e.g., `has_geofence_advisory_warning: true`, count of `OUTSIDE_ZONE` / `LOW_ACCURACY` checks) for `FINANCE_APPROVER` visibility.
  - A `FINANCE_APPROVER` or `PROJECT_ADMINISTRATOR` may still place an explicit `MANUAL_COMPLIANCE_HOLD` after human review.
- **Rejected Alternative:** Hard-blocking eligibility automatically when any evidence photo reports `OUTSIDE_ZONE` or `LOW_ACCURACY`.
- **Resolved Design Baselines (Pending Final Stakeholder Sign-Off):**
  - **Q4.1 (Geofence Warning Acknowledgement):** When any linked evidence item carries an advisory geofence warning (`OUTSIDE_ZONE`, `LOW_ACCURACY`, or `BOUNDARY_UNCERTAIN`), `FINANCE_APPROVER` **must** explicitly acknowledge it before authorization. Record `geofence_warning_acknowledged = true`, `geofence_warning_acknowledged_by`, `geofence_warning_acknowledged_at`, and `geofence_advisory_summary_json` in the immutable `payment_authorization_events` row.
  - **Q4.2 (Strict Geofence Policy):** Remains **disabled** in Phase 1. Re-evaluation occurs only after physical mobile GPS pilot validation and potential hardware attestation in Phase 2+.

---

### B5 — All-or-Nothing Acceptance of Mandatory Linked Work Packages
- **Status:** `PROPOSED`
- **Decision Statement:** Every mandatory linked `work_package` on a milestone must have a valid human `QUALITY_INSPECTOR` `ACCEPTED` decision linked to a complete, frozen `SUBMITTED` evidence snapshot, with zero unresolved rework or newer unaccepted submissions, **before** the milestone can become `ELIGIBLE`.
- **Rationale:** Mirrors the existing dependency-readiness invariant (`READY_TO_START` requires every mandatory predecessor `ACCEPTED`) and prevents partial payouts for incomplete milestone scopes.
- **Concrete Impact:**
  - Milestones with `1..N` mandatory packages evaluate **all** mandatory packages atomically inside `LOCK_NAMESPACE_PAYMENT = 2004`.
  - If even one mandatory package is not `ACCEPTED`, lacks valid snapshot-complete evidence, or enters rework/re-submission, the milestone transitions to / remains in `HELD` with explicit per-package hold reasons.
  - Optional linked packages (`is_mandatory = false`), if allowed, are informational only and do not block eligibility.
- **Rejected Alternative:** Partial pro-rata eligibility for subsets of accepted Work Packages within a single milestone.
- **Resolved Design Baseline (Pending Final Stakeholder Sign-Off):**
  - **Q5.1 (Mandatory Links Only):** **All** linked Work Packages are mandatory in Phase 1 (`is_mandatory` is enforced `true` via DB `CHECK (is_mandatory IS true)` and API validation — no optional `is_mandatory = false` links in Phase 1).

---

## 2.6 Re-Evaluation, Lock Discipline & Future Void/Reversal Boundary

### Canonical Advisory Lock Constant (Reconciled)
Live inspection of `backend/app/db/locks.py` confirmed **9 existing constants**:
- `1000` `LOCK_NAMESPACE_PLATFORM_ADMIN` · `1001` `LOCK_NAMESPACE_MEMBERSHIP` · `1002` `LOCK_NAMESPACE_CONTRACTOR` · `1003` `LOCK_NAMESPACE_WORK_ZONE` · `1004` `LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY` · `1005` `LOCK_NAMESPACE_EVIDENCE_REQUIREMENT` · `2001` `LOCK_NAMESPACE_RESERVATION` · `2002` `LOCK_NAMESPACE_DEPENDENCY` · `2003` `LOCK_NAMESPACE_AI_SCREENING` *(occupied!)*

Therefore, **`LOCK_NAMESPACE_PAYMENT = 2004`** is the single canonical, collision-free constant across **all** Payment Phase 1 specifications, ADR, blueprint, and test plan. Canonical acquisition order: **`2001 → 2002 → 2004`** (when combining with reservation/dependency checks).

### Mandatory Pre-Authorization Revalidation & Automatic Hold Rule
1. Never trust a previously cached `ELIGIBLE` or `AUTHORIZATION_REQUESTED` status.
2. Both `request-authorization` and `authorize` must revalidate inside a single transaction under locks `2001 → 2002 → 2004`: active project, active mandatory Work Packages, valid `QUALITY_INSPECTOR` `ACCEPTED` decisions, complete frozen `SUBMITTED` evidence snapshots, zero unresolved rework or newer unaccepted submissions, contractual attestation, absence of manual compliance hold, and non-null `amount` + `currency_code` (**`MISSING_CONTRACT_AMOUNT`**).
3. If **any** prerequisite fails or regressed before `AUTHORIZED`: **atomically transition the milestone to `HELD`** with exact `hold_reason_codes_json`, append `payment_authorization_events` + `audit_events` rows, **commit the `HELD` transition**, and return **`409 Conflict` (`MILESTONE_PLACED_ON_HOLD`)** with the committed hold summary.
4. **Already-`AUTHORIZED` Records Are Immutable:** Once `AUTHORIZED`, a milestone and its `payment_authorization_events` rows must **never** be silently modified, re-evaluated back to `HELD`, or deleted.
5. **Future Audited Void / Reversal Boundary (Phase 2+):** Corrections to an already-`AUTHORIZED` milestone require a future compensating workflow — adding `VOIDED` / `REVERSED` states and an append-only compensating event (`AUTHORIZATION_VOIDED` / `AUTHORIZATION_REVERSED`) referencing the original `authorized_event_id`, mandatory reason, and independent authorized approver — never altering or deleting the original authorization record.

---

## 3. Additional Deferred Decisions (Out of Phase 1)

| Topic | Phase | Reason Deferred |
|---|---|---|
| Bank / NEFT / RTGS / ACH / gateway transfers | Phase 2 | Regulated money-movement rails, KYC, reconciliation webhooks |
| Vendor beneficiary bank details vault | Phase 2 | Sensitive PII/PCI/financial secret storage out of Phase 1 |
| Escrow custody & legal settlement ledger | Phase 3 | Requires treasury & legal agreements |
| Cryptocurrency / blockchain / smart contracts | Out of Scope | Excluded by InfraPulse architecture charter |
| AI confidence ≥ 85% auto-release | Prohibited | Uncalibrated AI outputs must never authorize financial decisions |
| Retention holdbacks / tax / TDS / GST calculation | Phase 2+ | Requires accounting/jurisdiction specification |

---

## 4. Stakeholder Sign-Off Register

*Implementation may begin only after every row below is explicitly signed off as `APPROVED` (or amended).*

| Decision | Current Status | Approver Name / Role | Decision Date (UTC) | Notes / Amendments |
|---|---|---|---|---|
| **B1** — `FINANCE_APPROVER` role (`Q1.1–Q1.3` baselines drafted) | `PROPOSED` | *Pending* | *Pending* | Requires explicit human sign-off |
| **B2** — Nullable `amount` at creation; `MISSING_CONTRACT_AMOUNT` blocks auth (`Q2.1–Q2.3` drafted) | `PROPOSED` | *Pending* | *Pending* | Requires explicit human sign-off |
| **B3** — One active milestone per WP, `is_active`, `ON DELETE RESTRICT` (`Q3.1` drafted) | `PROPOSED` | *Pending* | *Pending* | Requires explicit human sign-off |
| **B4** — Advisory geofence + acknowledgement; strict disabled (`Q4.1–Q4.2` drafted) | `PROPOSED` | *Pending* | *Pending* | Requires explicit human sign-off |
| **B5** — All linked WPs mandatory & `ACCEPTED` (`Q5.1` drafted) | `PROPOSED` | *Pending* | *Pending* | Requires explicit human sign-off |
