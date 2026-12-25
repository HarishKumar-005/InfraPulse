# Payment Phase 1 — Increment 1 Implementation Specification

**Document Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION`** *(Team-level student prototype approval recorded for **B1–B5** on `2026-12-25` UTC by **Harish Kumar S P, Team Lead, Tech Igniters** in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md); external stakeholder approval has **not** been obtained; zero code implemented in this documentation update)*  
**Baseline:** Implementation target `v5.0` HEAD `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (P0 hardening preserved intact in commit `399213a`; historical authoring baseline `9b975b6e3a22a825f69c3fe885ea1e8e41771e00`), Alembic Head `2d9ef637df79`  
**Prerequisite B Status:** **`P0_BASELINE_PRESERVED`** *(Satisfied `2026-12-25` UTC — zero direct file overlap between P0's 12 files and Increment 1's target files)*  
**Increment Scope:** `FINANCE_APPROVER` Role Migration, Permission Registration, `PLATFORM_ADMINISTRATOR` Assignment/Revocation Controls, Anti-Self-Assignment/Revocation, Project Isolation, Immutable Role Audit, and Six-Role Regression Tests.  
**Related Docs:** [Decision Record](PAYMENT-PHASE-1-DECISION-RECORD.md) · [Implementation Blueprint](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md) · [Test & Acceptance Plan](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md) · [Final Design Readiness Report](PAYMENT-PHASE-1-FINAL-DESIGN-READINESS-REPORT.md)

> [!IMPORTANT]
> **Implementation Boundary & Approval Scope:** **B1–B5** are **`APPROVED`** as a **project-level student prototype baseline only** (external client/Finance/legal approval has **not** been obtained). Prerequisite B (**`P0_BASELINE_PRESERVED`**) is **satisfied** at implementation target HEAD `56931a512edcaa83e3d96ebc8bd034e33b35e6b4` (all 12 P0 hardening files preserved intact in commit `399213a`). This increment creates **zero** payment tables, **zero** payment APIs, **zero** manual-hold APIs, **zero** payment UI, and **zero** escrow/settlement functionality (those belong to Increments 2–3 and future Phases 2–3).

---

## 1. Objective & Exact Scope Boundaries

### In Scope (Increment 1 Only)
1. **Additive Alembic Migration A (`add_finance_approver_role`):**
   - Replace CHECK constraint `valid_role_code` on existing table `public.roles` to permit `'FINANCE_APPROVER'` alongside the 4 existing role codes (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`).
   - Idempotently seed row `code='FINANCE_APPROVER'`, `name='Finance Approver'`, `description='Project-scoped financial authorization reviewer (non-custodial, separate from QA and contractors).'` into `public.roles`.
   - Update `backend/app/models/role.py` CHECK constraint definition to match the migration identically.
   - **Preserve** all previous migration files (`d0cbec7f6c49` → `2d9ef637df79`) untouched, all existing data intact, and perform zero destructive changes.
2. **Permission Registration (`backend/app/core/permissions.py`):**
   - Add `RoleCode.FINANCE_APPROVER = "FINANCE_APPROVER"`.
   - Add `RoleCode.FINANCE_APPROVER` to `PROJECT_WIDE_ROLES` (does **not** require `contractor_id`).
   - Add payment permission enum constants (`Permission.PAYMENT_READ = "payment:read"`, `Permission.PAYMENT_MANAGE = "payment:manage"`, `Permission.PAYMENT_EVALUATE = "payment:evaluate"`, `Permission.PAYMENT_REQUEST_AUTH = "payment:request_auth"`, `Permission.PAYMENT_AUTHORIZE = "payment:authorize"`, **`Permission.PAYMENT_CANCEL = "payment:cancel"`**, **`Permission.PAYMENT_HOLD = "payment:hold"`**).
   - **Permission mapping (strict least privilege — no unrestricted project-wide operational reads):**
     - `PLATFORM_ADMINISTRATOR`: **zero** payment operation permissions (performs `FINANCE_APPROVER` assignment/revocation through platform administration authority only).
     - `PROJECT_ADMINISTRATOR`: adds `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, **`PAYMENT_CANCEL`**, **`PAYMENT_HOLD`** (no `PAYMENT_REQUEST_AUTH`, no `PAYMENT_AUTHORIZE`).
     - `CONTRACTOR_SUPERVISOR`: adds `PAYMENT_READ`, `PAYMENT_REQUEST_AUTH` (own contractor only; may read own milestone status and existing eligibility information via `PAYMENT_READ`; **NO `PAYMENT_EVALUATE`**, no `PAYMENT_MANAGE`, no `PAYMENT_AUTHORIZE`, no `PAYMENT_CANCEL`, no `PAYMENT_HOLD`).
     - `FIELD_ENGINEER`: **zero** payment permissions (strictly excluded).
     - `QUALITY_INSPECTOR`: **zero** payment permissions by default (do **not** expose `amount`, `currency_code`, or authorization outcomes to QIs so technical QA remains insulated from commercial pressure, unless stakeholders formally approve a documented exception — see **Q1.4**).
     - `FINANCE_APPROVER`: grants **ONLY** `PROJECT_READ` (restricted project-context permission) plus the **five** payment permissions: **`PAYMENT_READ`**, **`PAYMENT_EVALUATE`**, **`PAYMENT_AUTHORIZE`**, **`PAYMENT_CANCEL`** (pre-`AUTHORIZED` cancellation only; mandatory non-blank reason, locked revalidation, immutable audit event), and **`PAYMENT_HOLD`** (apply/clear manual compliance holds before `AUTHORIZED`; mandatory non-blank reason, locked revalidation `2001 → 2002 → 2004`, immutable `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` events). **Strictly NO `PAYMENT_MANAGE` and NO `PAYMENT_REQUEST_AUTH`.** Neither `PAYMENT_EVALUATE` nor `PAYMENT_MANAGE` is reused for hold operations.
       - **Explicitly NOT granted** broad project-wide `CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, `AUDIT_READ`, `WORK_ZONE_READ`, `RESERVATION_READ`, `EVIDENCE_SUBMIT`, `INSPECTION_DECIDE`, `AI_SCREENING_RUN`, `MEMBERSHIP_MANAGE`, `PROJECT_MANAGE`, `PAYMENT_MANAGE`, or `PAYMENT_REQUEST_AUTH`.
       - **Milestone-scoped data access (implemented in Increment 2 read APIs):** `PAYMENT_READ` exposes *only* payment milestones inside the assigned project and, via milestone-scoped read DTOs/endpoints, strictly the **linked** contractors, **linked** Work Packages, **linked** frozen submitted evidence snapshots, corresponding `QUALITY_INSPECTOR` `human_decisions`, and **relevant** financial + linked-entity operational audit records — **never** unrelated project evidence, inspections, contractors, or audit events.
3. **`PLATFORM_ADMINISTRATOR` Assignment & Revocation Controls:**
   - Add dedicated endpoints under `/api/v1/platform-admin/projects/{project_id}/finance-approvers`:
     - `GET ""` — list active/inactive `FINANCE_APPROVER` memberships for `project_id` (`PLATFORM_PROJECT_LIST`).
     - `POST ""` — assign an active provisioned user (`user_id`, mandatory non-blank `reason`) as `FINANCE_APPROVER` on `project_id` (`PLATFORM_ADMIN_MANAGE`).
     - `DELETE "/{user_id}"` — soft-deactivate (`is_active=false`, `deactivated_at`, `deactivated_by_user_id`) the user's active `FINANCE_APPROVER` membership on `project_id` with mandatory non-blank `reason` (`PLATFORM_ADMIN_MANAGE`).
   - Acquire canonical advisory locks **`LOCK_NAMESPACE_PLATFORM_ADMIN (1000)` → `LOCK_NAMESPACE_MEMBERSHIP (1001)`**.
   - **Block `PROJECT_ADMINISTRATOR` and all non-platform roles** in `backend/app/services/membership_service.py`: reject `role_code == RoleCode.FINANCE_APPROVER` on `assign_membership()` and `update_membership()` (and reject deactivating an existing `FINANCE_APPROVER` via project membership `DELETE`) with `403 FORBIDDEN` (`FINANCE_APPROVER_ROLE_RESTRICTED`).
4. **Anti-Self-Assignment, Anti-Self-Revocation & Bidirectional Platform-Admin Separation:**
   - Both `POST` and `DELETE` endpoints MUST enforce `target_user_id != auth.user_id`; violations return **`403 FORBIDDEN`** (`SELF_FINANCE_ROLE_MUTATION_DENIED`).
   - **No active `PLATFORM_ADMINISTRATOR` may receive `FINANCE_APPROVER` (backend-enforced, even if assigned by a *different* Platform Admin):** Inside `LOCK_NAMESPACE_PLATFORM_ADMIN (1000) → LOCK_NAMESPACE_MEMBERSHIP (1001)`, `assign_finance_approver()` checks `user_platform_roles` for any active `PLATFORM_ADMINISTRATOR` assignment on `target_user_id`; if present, reject with **`409 Conflict` (`PLATFORM_ADMIN_INELIGIBLE_FOR_FINANCE_ROLE`)**.
   - **Reverse-order protection:** `grant_platform_admin()` in `platform_admin_service.py` checks `user_project_roles` for any active `FINANCE_APPROVER` membership held by `target_user_id` across **all** projects; if present, reject with **`409 Conflict` (`FINANCE_APPROVER_INELIGIBLE_FOR_PLATFORM_ADMIN`)** so the separation invariant cannot be bypassed by assigning `FINANCE_APPROVER` first and granting `PLATFORM_ADMINISTRATOR` second.
   - *(Stakeholder exception note: If a tiny organization ever requests a temporary exception permitting a separate Platform Admin to hold `FINANCE_APPROVER`, it must be approved explicitly in writing, time-bounded, flagged separately, and audited — no exception exists in the default design.)*
5. **Project Isolation, Multiple Approvers & Single-Active-Role Separation:**
   - Assignments create/update strictly project-scoped rows in `user_project_roles`. Assigning `FINANCE_APPROVER` on Project A grants zero access on Project B.
   - **Multiple `FINANCE_APPROVER` memberships per project allowed (Q1.3 clarified):** Do **not** place a single-approver uniqueness constraint on a project. Multiple distinct `FINANCE_APPROVER` accounts may hold active memberships on the same project for backup/coverage; **one distinct `FINANCE_APPROVER`** (`authorized_by != requested_by`) is required per authorization request.
   - Rely on existing partial unique index `uq_user_project_active_membership` (`WHERE is_active IS true` on `(user_id, project_id)`): if the target user already holds an active non-`FINANCE_APPROVER` role (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, or `QUALITY_INSPECTOR`) on `project_id`, reject with `409 Conflict` (`ACTIVE_CONFLICTING_PROJECT_ROLE`) — never silently overwrite their existing role!
   - Multi-project service (**Q1.2**): same user may hold `FINANCE_APPROVER` in Project A and Project B via separate rows.
6. **Immutable Role Assignment & Revocation Audit:**
   - Emit append-only `audit_events` row on every mutation inside the same DB transaction:
     - Action: **`FINANCE_APPROVER_ASSIGNED`** or **`FINANCE_APPROVER_REVOKED`**
     - Entity: `entity_type="user_project_role"`, `entity_id=str(membership.id)`
     - Required fields in event / `details_json`: `actor_user_id`, `target_user_id`, `project_id`, `action`, mandatory non-blank `reason`, timezone-aware UTC `occurred_at`, and `request_id` (correlation ID).
   - Also defensively extend `backend/app/core/audit_sanitizer.py` forbidden keys (`account_number`, `routing_number`, `iban`, `ifsc`, `upi_id`, `card_number`, `cvv`, `beneficiary_account`, `bank_account`).
7. **Minimal Frontend Role-Type Compatibility (No Payment UI Yet):**
   - Add `'FINANCE_APPROVER'` to `RoleCode` union in `frontend/src/types/domain.ts`.
   - Update role label display helpers (`statusHelpers.ts`) to render `"Finance Approver"`.
   - Ensure `MembershipsPage.tsx` **excludes** `FINANCE_APPROVER` from the `PROJECT_ADMINISTRATOR` assignable role dropdown (showing an informational note that `PLATFORM_ADMINISTRATOR` manages Finance Approvers).
   - Add a **Platform Admin** Finance Approver management section inside `PlatformAdminPage.tsx` (assign by user + mandatory reason, revoke with confirmation + mandatory reason, prevent selecting self in UI too — backend remains authoritative).
   - Route `FINANCE_APPROVER` safely to a minimal read-only empty state / existing workspace shell until Increment 3 adds `FinanceApproverWorkspace.tsx`.

### Out of Scope (Strictly Deferred to Later Increments / Phases)
- `payment_milestones`, `payment_milestone_work_packages`, `payment_authorization_events` tables (Increment 2).
- `LOCK_NAMESPACE_PAYMENT = 2004` constant usage (added in Increment 2 — reserve constant only when needed).
- `INR`-only currency validator, payment eligibility/authorization endpoints, **manual-hold apply/clear endpoints (`/hold`, `/hold/clear`), and `PAYMENT_MANUAL_HOLD_APPLIED`/`_CLEARED` event implementation** (Increment 2 — Increment 1 *only* registers `Permission.PAYMENT_HOLD = "payment:hold"`).
- `PaymentsListPage`, `PaymentMilestoneDetailPage`, `FinanceApproverWorkspace` (Increment 3).
- Payment providers, bank transfers, escrow custody, settlement (Phases 2–3).

---

## 2. Migration Upgrade / Downgrade Safety Specification

- **Parent revision:** `2d9ef637df79` (never edit prior revisions).
- **Upgrade (`add_finance_approver_role`):**
  1. Drop `valid_role_code` CHECK constraint on `public.roles`.
  2. Recreate `valid_role_code` CHECK constraint including `'FINANCE_APPROVER'`.
  3. `INSERT INTO public.roles (id, code, name, description) VALUES (...) ON CONFLICT (code) DO NOTHING`.
- **Downgrade Safety:**
  1. Query `SELECT COUNT(*) FROM public.user_project_roles upr JOIN public.roles r ON r.id = upr.role_id WHERE r.code = 'FINANCE_APPROVER'`.
  2. If count > 0: **abort with `RuntimeError`** (refuse destructive/orphaning downgrade!).
  3. Delete `'FINANCE_APPROVER'` row from `public.roles`, then restore the 4-role `valid_role_code` CHECK constraint.
- **Verification Target:** Run `upgrade head → downgrade -1 → upgrade head → alembic check` strictly on disposable **`infrapulse_migration_test`**, never on dev `infrapulse`. Verify `spatial_ref_sys` row count unchanged (`8500`).

---

## 3. File-Level Change Map (When Approved)

| File | Change Type |
|---|---|
| `backend/migrations/versions/<rev>_add_finance_approver_role.py` | New additive migration |
| `backend/app/models/role.py` | Update `valid_role_code` CHECK constraint |
| `backend/app/core/permissions.py` | Add `RoleCode.FINANCE_APPROVER`, payment `Permission` constants, `ROLE_PERMISSIONS` entries |
| `backend/app/core/audit_sanitizer.py` | Defensively add forbidden financial/bank keys |
| `backend/app/schemas/platform_admin.py` | Add `FinanceApproverAssignRequest`, `FinanceApproverRevokeRequest` (mandatory `reason`), `FinanceApproverRead` |
| `backend/app/services/platform_admin_service.py` | Add `list_finance_approvers`, `assign_finance_approver`, `revoke_finance_approver` (locks `1000→1001`, anti-self guard, **bidirectional active `PLATFORM_ADMINISTRATOR` exclusion**, conflict guard, immutable audit); add active `FINANCE_APPROVER` check inside `grant_platform_admin()` |
| `backend/app/services/membership_service.py` | Block `PROJECT_ADMINISTRATOR` from assigning/updating/revoking `FINANCE_APPROVER` |
| `backend/app/api/v1/routers/platform_admin.py` | Add `GET/POST/DELETE .../projects/{project_id}/finance-approvers` |
| `frontend/src/types/domain.ts`, `platformAdmin.ts` | Add `'FINANCE_APPROVER'` role union & DTOs |
| `frontend/src/services/platformApi.ts` | Add assign/revoke/list helpers |
| `frontend/src/features/coordination/statusHelpers.ts` | Add `"Finance Approver"` display label |
| `frontend/src/features/memberships/MembershipsPage.tsx` | Exclude `FINANCE_APPROVER` from PA assignable selector |
| `frontend/src/features/platform-admin/PlatformAdminPage.tsx` | Add Finance Approver assignment/revocation panel |
| `backend/tests/test_finance_approver_role.py` | New targeted backend & RBAC suite |
| `frontend/src/features/platform-admin/PlatformAdminPage.test.tsx`, `MembershipsPage.test.tsx` | New targeted frontend role tests |

---

## 4. Required Test Matrix (Six-Role Regression + Safety)

### Backend (`backend/tests/test_finance_approver_role.py` on `infrapulse_test`)
1. **Migration Round-Trip (`infrapulse_migration_test`):** Clean `upgrade → downgrade -1 → upgrade → alembic check`; downgrade **refuses** while any `FINANCE_APPROVER` row exists in `user_project_roles`.
2. **Constraint Checks:** `roles` accepts `FINANCE_APPROVER` and rejects arbitrary invalid role codes.
3. **`PLATFORM_ADMINISTRATOR` Controls:** Assigns & revokes another active user (`200`/`201`); blank `reason` rejected (`422`); archived project rejected (`409`); non-existent/inactive user rejected (`404`/`422`).
4. **Anti-Self-Assignment, Anti-Self-Revocation & Bidirectional Platform-Admin Separation:**
   - `PLATFORM_ADMINISTRATOR` attempting self-assign or self-revoke receives `403` (`SELF_FINANCE_ROLE_MUTATION_DENIED`).
   - Platform Admin A attempting to assign `FINANCE_APPROVER` to *different* active Platform Admin B receives **`409` (`PLATFORM_ADMIN_INELIGIBLE_FOR_FINANCE_ROLE`)**.
   - Granting `PLATFORM_ADMINISTRATOR` to a user holding active `FINANCE_APPROVER` on any project receives **`409` (`FINANCE_APPROVER_INELIGIBLE_FOR_PLATFORM_ADMIN`)**.
5. **Project Admin / Other Roles Blocked:** `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, and `FINANCE_APPROVER` receive `403` on platform-admin finance-approver endpoints **and** `PROJECT_ADMINISTRATOR` receives `403` trying to assign/update/revoke `FINANCE_APPROVER` via `/memberships`.
6. **Project Isolation, Multiple Approvers & Multi-Project Service:** Assigning User X on Project A grants zero access on Project B (`403`); assigning User X on both Project A and Project B succeeds cleanly (**Q1.2**); assigning **two distinct** eligible non-admin users (User X and User Y) as `FINANCE_APPROVER` on the **same** Project A both succeed (**Q1.3**).
7. **Conflicting Active Role Blocked:** Assigning `FINANCE_APPROVER` to a user who already holds an active `QUALITY_INSPECTOR` / `CONTRACTOR_SUPERVISOR` / `FIELD_ENGINEER` / `PROJECT_ADMINISTRATOR` membership in the same project fails with `409` (`ACTIVE_CONFLICTING_PROJECT_ROLE`).
8. **Immutable Role Audit Events:** Verify `FINANCE_APPROVER_ASSIGNED` and `FINANCE_APPROVER_REVOKED` written with `actor_user_id`, `target_user_id`, `project_id`, `action`, `reason`, UTC `occurred_at`, and `request_id`; verify `audit_events` remains immutable under `infrapulse_runtime`.
9. **Six-Role Permission Matrix & Least-Privilege Regression:** Assert exact permission sets for all 6 roles (`PLATFORM_ADMINISTRATOR`, `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, `FINANCE_APPROVER`) — verifying:
   - `FINANCE_APPROVER` **holds** only `PROJECT_READ`, `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL` (pre-`AUTHORIZED` only), and **`PAYMENT_HOLD`** (pre-`AUTHORIZED` apply/clear only) and **lacks** unrestricted `CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, `AUDIT_READ`, `WORK_ZONE_READ`, `RESERVATION_READ`, `INSPECTION_DECIDE`, `EVIDENCE_SUBMIT`, `MEMBERSHIP_MANAGE`, `PROJECT_MANAGE`, `PAYMENT_MANAGE`, `PAYMENT_REQUEST_AUTH`.
   - `PROJECT_ADMINISTRATOR` holds `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_CANCEL`, and **`PAYMENT_HOLD`** (no `PAYMENT_REQUEST_AUTH`, no `PAYMENT_AUTHORIZE`).
   - `CONTRACTOR_SUPERVISOR` holds **only** `PAYMENT_READ` and `PAYMENT_REQUEST_AUTH` (own contractor only) and **lacks** `PAYMENT_EVALUATE`, `PAYMENT_MANAGE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, and `PAYMENT_HOLD` (cannot execute eligibility evaluation).
   - `PLATFORM_ADMINISTRATOR` holds **zero** payment operation permissions (`PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_REQUEST_AUTH`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, `PAYMENT_HOLD` all absent).
   - `FIELD_ENGINEER` holds **zero** payment permissions.
   - Calling existing project-wide operational endpoints (`/work-packages`, `/evidence/{id}/content`, `/inspection-decisions`, `/audit-events`, `/contractors`) directly as `FINANCE_APPROVER` returns **`403`** (access in Increment 2 flows exclusively through milestone-scoped payment endpoints).
   - `QUALITY_INSPECTOR` **lacks** `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_REQUEST_AUTH`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, and `PAYMENT_HOLD` (no exposure to amounts/authorization outcomes).
   - Cross-project `FINANCE_APPROVER` calls return **`403`** / **`404`**.
10. **Audit Sanitizer Regression:** Forbidden bank/payment keys rejected on write / stripped on read.

### Frontend (Vitest + RTL)
1. `MembershipsPage.test.tsx`: `FINANCE_APPROVER` excluded from PA assignable role dropdown; existing `FINANCE_APPROVER` rows displayed read-only with label `"Finance Approver"`.
2. `PlatformAdminPage.test.tsx`: Assign/revoke `FINANCE_APPROVER` requires non-blank reason, hides/blocks self-target **and** active `PLATFORM_ADMINISTRATOR` targets, permits adding multiple eligible `FINANCE_APPROVER` accounts to one project, handles `403`/`409` cleanly, refreshes list.
3. Full existing frontend regression (`npm test -- --run`, `typecheck`, `lint`, `build`) — zero regressions across existing 5-role workspaces.

---

## 5. Acceptance Criteria for Increment 1
1. All **B1–B5** decisions recorded as `APPROVED` for the student prototype *(completed `2026-12-25` UTC by Harish Kumar S P, Team Lead, Tech Igniters; external stakeholder approval remains unobtained — required prior to production/commercial use)*.
2. All 10 backend test cases + 3 frontend test groups pass, plus full existing suites (`pytest`, `ruff`, `mypy`, `alembic check`, disposable `infrapulse_migration_test` round-trip, `vitest`, `typecheck`, `lint`, `build`).
3. Zero regressions in existing `PLATFORM_ADMINISTRATOR`, `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, and `QUALITY_INSPECTOR` workflows.
4. Zero payment tables, payment APIs, or payment UI created in Increment 1.
