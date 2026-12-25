# InfraPulse — Payment Phase 1, Increment 3 Implementation Report

**Scope:** Frontend Payment Workspace, Role-Aware Navigation & Complete User Experience (`INR`-only, non-custodial, non-settlement)  
**Date (UTC):** `2026-12-25`  
**Approval Basis:** `APPROVED_FOR_PROTOTYPE_IMPLEMENTATION` (B1–B5 and `INR`-only currency amendment approved for the Virtusa Jatayu Season 6 student prototype by Harish Kumar S P, Team Lead, Tech Igniters; **external client/Finance/legal stakeholder approval has not been obtained**).  
**Protected Baseline:** `P0_BASELINE_PRESERVED`; Increment 1 Migration A (`8f3c1e7a2b94`); Increment 2 Migration B (`c4a9d2e6f183`).  
**Status:** **`INCREMENT_3_COMPLETE_WITH_TRUTHFUL_CAVEATS`** *(Frontend, backend, migration checks, and isolated 6-role API E2E passed; live authenticated browser E2E against a running Vite + Uvicorn + SeaweedFS + `infrapulse_test` stack was `NOT RUN` because dev `infrapulse` remains intentionally unmigrated at `2d9ef637df79`.)*

---

## 1. Frontend Architecture & Routes

Built cleanly within the existing React 19 + TypeScript + Vite + Tailwind CSS v4 + TanStack Query + React Router architecture (`frontend/src/`), reusing existing shell, navigation, dialogs, badges, skeletons, alerts, progressive-disclosure `<TechnicalDetails>`, and toast primitives.

### Registered Lazy Routes (`frontend/src/app/App.tsx`)
| Route | Component | Access Rule |
|---|---|---|
| `/projects/:projectId/payments` | `PaymentsListPage` | Gated on `payment:read` in `project.my_permissions`; direct unauthorized URL renders `HTTP 403` denial without calling `paymentMilestoneApi.list` / `listAll` |
| `/projects/:projectId/payments/:milestoneId` | `PaymentMilestoneDetailPage` | Gated on `payment:read` in `project.my_permissions`; direct unauthorized URL renders `HTTP 403` denial without calling `paymentMilestoneApi.getDetail` |
| `/` *(role dispatch)* | `FinanceApproverWorkspace` | Rendered inside `MyWorkspacePage` strictly for `my_role_code === 'FINANCE_APPROVER'` project memberships |

Native `<dialog>` modals and `@container` responsive stacked table CSS follow Modern Web Guidance (`dialog:modal` / `dialog::backdrop` `overscroll-behavior: contain` without redundant `role="dialog"` / `aria-modal`, and accessible scrollable table container with `<caption>` + `data-label`).

---

## 2. Files Created & Modified

### Created (14 files)
- `frontend/src/types/paymentMilestone.ts`
- `frontend/src/services/paymentMilestoneApi.ts`
- `frontend/src/features/payments/paymentHelpers.ts`
- `frontend/src/features/payments/PaymentStatusBadge.tsx`
- `frontend/src/features/payments/CreatePaymentMilestoneDialog.tsx`
- `frontend/src/features/payments/MilestoneEvidenceModal.tsx`
- `frontend/src/features/payments/PaymentsListPage.tsx`
- `frontend/src/features/payments/PaymentMilestoneDetailPage.tsx`
- `frontend/src/features/dashboard/FinanceApproverWorkspace.tsx`
- `frontend/src/features/payments/PaymentsListPage.test.tsx`
- `frontend/src/features/payments/PaymentMilestoneDetailPage.test.tsx`
- `frontend/src/features/dashboard/FinanceApproverWorkspace.test.tsx`
- `frontend/src/features/layout/PaymentAccessibilityAxe.test.tsx`
- `docs/payments/PAYMENT-PHASE-1-INCREMENT-3-IMPLEMENTATION-REPORT.md` *(this report)*

### Modified (7 files)
- `frontend/src/app/App.tsx` — lazy routes for `/projects/:projectId/payments` and `/projects/:projectId/payments/:milestoneId`
- `frontend/src/components/layout/ProjectSubNav.tsx` — `'payments'` tab gated strictly on `perms.has('payment:read')`; hides `'Team & Standards'` when `FINANCE_APPROVER` lacks member/contractor permissions
- `frontend/src/features/dashboard/MyWorkspacePage.tsx` — dispatches `case 'FINANCE_APPROVER'` to `FinanceApproverWorkspace`
- `frontend/src/features/dashboard/workspaceContext.ts` — `FINANCE_APPROVER` subtitle and `supportsAllProjectsQueue` inclusion
- `frontend/src/services/queryKeys.ts` — `projectPaymentMilestonesKey`, `projectPaymentMilestoneDetailKey`, `financeApproverQueueKey`
- `frontend/src/index.css` — modal overscroll containment and `.payment-table-wrapper` / `.payment-table` `@container (width < 720px)` stacked responsive rules
- `frontend/src/features/coordination/CoordinationPage.test.tsx` — refactored monolithic 5-mount test at line 1137 into focused independently scoped tests

### Zero Backend Modifications in Increment 3
File modification timestamps verified:
- `backend/app/api/v1/routers/payment_milestones.py`: `2026-12-25T10:38:27Z` *(Increment 2)*
- `backend/app/services/payment_milestone_service.py`: `2026-12-25T10:39:33Z` *(Increment 2)*
- `frontend/src/features/payments/PaymentsListPage.tsx`: `2026-12-25T11:00:28Z` *(Increment 3)*
- `frontend/src/features/payments/PaymentMilestoneDetailPage.tsx`: `2026-12-25T11:02:07Z` *(Increment 3)*

---

## 3. API Integration & DTO Mapping

`frontend/src/types/paymentMilestone.ts` mirrors `backend/app/schemas/payment_milestone.py` directly with zero invented fields or mock business logic.

`frontend/src/services/paymentMilestoneApi.ts` implements all **14** backend endpoint wrappers under `/projects/{projectId}/payment-milestones` (plus the `listAll` pagination helper via `fetchAllPaginated`):
1. `list` (`GET`) — supports `status`, `contractor_id`, `limit`, `offset`
2. `listAll` (`GET` paginated helper via `fetchAllPaginated`)
3. `getDetail` (`GET /{milestoneId}`)
4. `create` (`POST`)
5. `update` (`PATCH /{milestoneId}`)
6. `linkWorkPackage` (`POST /{milestoneId}/work-packages`, forces `is_mandatory: true`)
7. `unlinkWorkPackage` (`DELETE /{milestoneId}/work-packages/{workPackageId}`)
8. `verifyContractualConditions` (`POST /{milestoneId}/contractual-verification`)
9. `evaluate` (`POST /{milestoneId}/evaluate`)
10. `applyHold` (`POST /{milestoneId}/hold`)
11. `clearHold` (`POST /{milestoneId}/hold/clear`)
12. `requestAuthorization` (`POST /{milestoneId}/request-authorization` with `Idempotency-Key` header)
13. `authorize` (`POST /{milestoneId}/authorize` with `Idempotency-Key` header)
14. `cancel` (`POST /{milestoneId}/cancel`)
15. `downloadEvidenceContent` (`GET /{milestoneId}/evidence/{evidenceId}/content` via `apiRequestBlob`)

---

## 4. Payments List Implementation (`PaymentsListPage.tsx`)

- Route `/projects/:projectId/payments` with UUID validation, loading skeletons (`CardListSkeleton`), error + `Retry` recovery, clear empty/filtered-empty states, status filter (`PAYMENT_STATUS_OPTIONS`), and client-side code/title/contractor search.
- Displays persistent `NonSettlementBanner`: internal authorization workflow only; does not hold funds, execute transfers, release escrow, or settle payments.
- Columns: `Milestone Code`, `Title`, `Contractor`, `Amount (INR)`, `Work Packages`, `Status`, `Hold Summary`, `Updated`, `Action` (`View details`).
- Human-readable status labels (`Pending`, `Held`, `Eligible`, `Authorization Requested`, `Authorized (Not Settled)`, `Cancelled`). Zero `Paid` / `Settled` / `Released` claims.
- `Create Milestone` button and `CreatePaymentMilestoneDialog` shown strictly to `PROJECT_ADMINISTRATOR` (`payment:manage`) on active projects. Dialog lazy-loads contractors & work packages only while open, enforces fixed `INR (₹) — Fixed`, allows optional amount & contract reference, validates fields before submit, and surfaces backend `422`/`409` errors.

---

## 5. Payment Milestone Detail Implementation (`PaymentMilestoneDetailPage.tsx`)

Includes complete sections for:
- **Header & Actions:** code, status badge, stale-prerequisite badge (`eligibility_stale`), contractor, `INR` amount, optional contract ref, timestamps, `Edit terms`, `Re-evaluate Eligibility`, `Request Authorization`, `Authorize Milestone`, and `Cancel Milestone` strictly gated by role permission, project active state, contractor ownership, maker-checker (`requested_by !== user.id`), and milestone status.
- **`AUTHORIZED — Not Settled` Status Alert:** explicitly reiterates no bank transfer, escrow release, or settlement has occurred.
- **Deterministic Eligibility & Hold Checklist:** 9 server-aligned checklist items plus specific blocker descriptions (`hold_details`) and AI-exclusion statement.
- **Advisory Geofence Summary:** non-blocking warning list with `OUTSIDE_ZONE` / `LOW_ACCURACY` / `BOUNDARY_UNCERTAIN` labels and reviewer acknowledgement status.
- **Contractual Verification Card & Dialog:** PA attestation toggle and notes.
- **Manual Compliance Hold Card, Apply/Clear Dialogs & Hold History:** mandatory non-blank reason validation; clearing a hold re-evaluates all conditions without auto-promoting to `ELIGIBLE`.
- **Linked Work Packages & Frozen Evidence (`MilestoneEvidenceModal.tsx`):** links to work packages, human Quality Inspector decision & reviewer timestamp, PA-only `Link Work Package` dialog & `Unlink`, read-only frozen evidence modal fetching authenticated blobs (`URL.revokeObjectURL` cleanup on unmount/close), `403`/`404`/`502`/`503` handling, and progressive-disclosure SHA-256 metadata.
- **Append-Only Authorization & Hold Timeline:** chronological event list with `<TechnicalDetails>` exposing explicit UTC timestamp, `INR` amount snapshot, `Idempotency-Key`, and `request_id`.
- **Idempotency & Double-Submit Protection:** stable `requestIdemKeyRef` / `authorizeIdemKeyRef` preserved per open dialog across accidental retries; buttons disabled while pending; `409 MILESTONE_PLACED_ON_HOLD` refreshes caches automatically; `409 IDEMPOTENCY_KEY_CONFLICT` surfaced inside dialog; mandatory Q4.1 geofence acknowledgement checkbox disables `Confirm authorization` until checked whenever advisory warnings exist.

---

## 6. Finance Approver Workspace Implementation (`FinanceApproverWorkspace.tsx`)

- Rendered inside `MyWorkspacePage` strictly when `my_role_code === 'FINANCE_APPROVER'`; never shown to `QUALITY_INSPECTOR` or other roles.
- Aggregates `AUTHORIZATION_REQUESTED` milestones across assigned `FINANCE_APPROVER` projects (prioritized oldest-first), displays `INR` formatted amounts, contractor, work-package counts, and deep links to milestone detail pages.
- Provides `QueueFilters` and clear empty states when no items await review.

---

## 7. Exact Six-Role Visibility & Authorization Results

| Role | `Payments` Tab | Direct `/payments` & `/payments/:id` | Permitted Actions | Denied Actions Verified |
|---|---|---|---|---|
| `PLATFORM_ADMINISTRATOR` | Hidden (no project payment perm) | `403` without payment API calls (`PaymentsListPage.test.tsx`) | Platform-admin assign/revoke `FINANCE_APPROVER` (outside project payment UI) | Self-grant `403`, admin-to-admin grant `409`, project payment endpoints |
| `PROJECT_ADMINISTRATOR` | Visible | Allowed | Create/edit terms, link/unlink WP, contractual verification, evaluate, apply/clear hold, cancel | `Request Authorization` / `Authorize Milestone` hidden & `403` |
| `CONTRACTOR_SUPERVISOR` | Visible | Own contractor only | View own milestone status/eligibility, `Request Authorization` when `ELIGIBLE` | `evaluate`, `hold`, `cancel`, `create/edit` hidden & `403`; Contractor B denied (`403`) |
| `FIELD_ENGINEER` | Hidden | `403` without payment API calls | None | List & detail `403`; zero financial data rendered |
| `QUALITY_INSPECTOR` | Hidden | `403` without payment API calls | None (separate QA workspace preserved) | List & detail `403`; Finance Review workspace never rendered |
| `FINANCE_APPROVER` | Visible (`Team & Standards` hidden) | Assigned project milestones | Evaluate, apply/clear hold, cancel pre-`AUTHORIZED`, download linked frozen evidence, authorize with Q4.1 ack | `create/edit/link/unlink/contractual/request-auth` (`PAYMENT_MANAGE` / `PAYMENT_REQUEST_AUTH`) hidden & `403` |

---

## 8. INR Formatting Verification

- `formatInrAmount` uses `Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2 })` with `BigInt` integer formatting via `formatToParts` to avoid IEEE-754 floating-point precision loss.
- Verified unit assertions:
  - `'125000.50'`, `'INR'` → `'₹1,25,000.50'`
  - `'75000.00'`, `'INR'` → `'₹75,000.00'`
  - `'9999999999999999.99'`, `'INR'` → `'₹9,99,99,99,99,99,99,999.99'`
  - `null`, `null` → `'Not configured'` *(never `₹0.00`)*
  - `'100.00'`, `'USD'` → `'Unsupported currency'`
  - `validateOptionalInrAmountInput('0.00')` → rejected (`greater than zero`)
  - `validateOptionalInrAmountInput('125.123')` → rejected (`2 decimal places`)
- Static keyword scan across `frontend/src/features/payments/`, `FinanceApproverWorkspace.tsx`, `paymentMilestoneApi.ts`, and `types/paymentMilestone.ts` confirmed zero `ai_findings`, zero payment gateways (`stripe` / `razorpay`), `'USD'` only inside the negative rejection unit test, and `'escrow'` only inside non-custodial disclaimers.

---

## 9. TanStack Query & Cache Behaviour

- Query keys (`frontend/src/services/queryKeys.ts`):
  - `projectPaymentMilestonesKey(projectId)` → `['payment-milestones', projectId]`
  - `projectPaymentMilestoneDetailKey(projectId, milestoneId)` → `['payment-milestone-detail', projectId, milestoneId]`
  - `financeApproverQueueKey()` → `['finance-approver-queue']`
- Payment queries are gated with `enabled: isValidIds && projectQuery.isSuccess && canReadPayments` so unauthorized roles issue **zero** payment HTTP requests.
- `CreatePaymentMilestoneDialog` gates contractor & work-package fetches on `open && Boolean(projectId)`.
- Mutations invalidate `projectPaymentMilestonesKey(projectId)`, `projectPaymentMilestoneDetailKey(projectId, milestoneId)` (on detail page), and `financeApproverQueueKey()` — explicitly verified via `vi.spyOn(queryClient, 'invalidateQueries')` in `PaymentMilestoneDetailPage.test.tsx`.

---

## 10. Responsive Design & Accessibility Results

- `.payment-table-wrapper` and `.payment-table` implement `@container (width < 720px)` stacked row presentation with `role="region"`, `tabIndex={0}`, `<caption>`, sticky headers, and `data-label` attributes so narrow viewports avoid horizontal overflow.
- Native `<dialog>` elements (`CreatePaymentMilestoneDialog`, `MilestoneEvidenceModal`, detail action dialogs) support Escape dismissal (blocked only during active mutations), `dialog:modal` / `dialog::backdrop` scroll containment, explicit labels, and `role="alert"` inline error notices.
- Automated `axe-core` suite:
  - `PaymentAccessibilityAxe.test.tsx` (`PM-F7`): **`1/1 PASS`** (`3647ms`) — zero critical or serious violations across `/projects/:id/payments`, `/projects/:id/payments/:milestoneId`, and Finance Approver `/`.
  - `P1AccessibilityAxe.test.tsx`: **`12/12 PASS`** (`12161ms`) — zero regressions.

---

## 11. `PM-F1` Through `PM-F7` Test Results

| Test ID | File | Status | Notes |
|---|---|---|---|
| `PM-F1` | `PaymentsListPage.test.tsx` | **`PASS`** | Shows `Payments` tab for `PA`, `CS`, `FA`; hides from `FE`, `QI`; hides `Team & Standards` for `FA`; blocks `PLATFORM_ADMINISTRATOR` direct route without API calls |
| `PM-F2` | `PaymentsListPage.test.tsx` | **`PASS`** | Exact `BigInt` `INR` `en-IN` formatting, `Not configured` for null, `Authorized (Not Settled)`, non-settlement banner, PA-only create dialog with fixed INR + blank validation + `422` error + list load error `Retry` |
| `PM-F3` | `PaymentMilestoneDetailPage.test.tsx` | **`PASS`** | Advisory geofence warning, human QI reviewer attribution, manual hold apply/clear (no auto-promote when `MISSING_CONTRACT_AMOUNT` remains), cancel + `409`, PA edit terms (`null` → `INR`), contractual verification, WP link/unlink, frozen evidence modal blob preview + `404` handling |
| `PM-F4` | `PaymentsListPage.test.tsx` & `PaymentMilestoneDetailPage.test.tsx` | **`PASS`** | Six-role UI action gating & direct `/payments` + `/payments/:id` denial (`FE`, `QI`, `PLATFORM_ADMINISTRATOR`) with zero unauthorized API calls |
| `PM-F5` | `PaymentMilestoneDetailPage.test.tsx` | **`PASS`** | Mandatory Q4.1 geofence checkbox disables confirm until checked; stable `Idempotency-Key` reused across retry; `409 MILESTONE_PLACED_ON_HOLD` & `409 IDEMPOTENCY_KEY_CONFLICT`; pending button disabled double-submit guard |
| `PM-F6` | `FinanceApproverWorkspace.test.tsx` | **`PASS`** (`2/2`, `1850ms`) | Aggregates `AUTHORIZATION_REQUESTED` across assigned `FA` projects with `INR` formatting; never renders for `QI` |
| `PM-F7` | `PaymentAccessibilityAxe.test.tsx` | **`PASS`** (`1/1`, `3647ms`) | Zero critical/serious `axe-core` violations across list, detail, and Finance Approver workspace |

---

## 12. Six-Role E2E Results

| Check | Status | Details |
|---|---|---|
| Isolated 6-role FastAPI `TestClient` E2E against `infrapulse_test` (rolled-back transaction) | **`PASS`** | `DB_VERIFIED=infrapulse_test`; self-grant `403`, admin-to-admin `409`, 2 eligible FAs assigned `201`; initial `HELD` with `CONTRACTUAL_CONDITION_UNMET`, `EVIDENCE_INCOMPLETE` (even with `ai_findings` = `VISIBLY_SATISFIED` seeded!), `MISSING_CONTRACT_AMOUNT`, `REWORK_REQUIRED`; `FE`/`QI` list & detail `403`; null-amount contractual attestation stayed `HELD`; setting `125000.50 INR` (`contract_reference=null`) + evaluate → `ELIGIBLE`; manual hold apply (`HELD`) & clear (`ELIGIBLE`); `CS_A` read `200`, `CS_A` evaluate `403`, `CS_B` detail `403`, cross-project `404`, `request-authorization` `200`; `FA` linked frozen evidence `200`, authorize without Q4.1 ack `422`, authorize with ack `200` (`is_internal_authorization_only=true`, `geofence_warning_acknowledged=true`); 10 ordered events & 12 audit rows matched; cancel flow `200` preserved `is_active=false`; `CLEANUP=ROLLED_BACK` |
| Live authenticated browser E2E (running Vite + Uvicorn + SeaweedFS + `infrapulse_test`) | **`NOT RUN`** | No isolated app server / SeaweedFS stack pointed at `infrapulse_test` was booted, and dev `infrapulse` remains intentionally unmigrated at `2d9ef637df79`. All UI screens were verified via Vitest + RTL + `axe-core` against exact backend DTO shapes. |

---

## 13. Full Backend & Frontend Regression Results

### Frontend (`frontend/`, sequential run after final edits)
| Command | Result | Observed Output |
|---|---|---|
| `npm run typecheck` | **`PASS`** | `tsc -b --noEmit` exit `0` |
| `npm run lint` | **`PASS`** | `eslint .` exit `0` |
| `npm test -- --run` | **`PASS`** | **`48 passed (48)`**, **`251 passed (251)`** in `140.96s` (`PaymentsListPage.test.tsx` `9/9`, `PaymentMilestoneDetailPage.test.tsx` `9/9`, `PlatformAdminPage.test.tsx` `7/7`, `P1AccessibilityAxe.test.tsx` `12/12`, `CoordinationPage.test.tsx` `29/29`, `PaymentAccessibilityAxe.test.tsx` `1/1`, `FinanceApproverWorkspace.test.tsx` `2/2`) |
| `npm run build` | **`PASS`** | `tsc -b && vite build` built in `887ms` (`PaymentsListPage` `18.91 kB`, `PaymentMilestoneDetailPage` `39.58 kB`, `PaymentStatusBadge` `10.27 kB`) |

### Backend (repo root, sequential run after frontend finished)
| Command | Result | Observed Output |
|---|---|---|
| `alembic -c backend/alembic.ini check` (`ALEMBIC_DB_NAME=infrapulse_migration_test`) | **`PASS`** | `No new upgrade operations detected.` |
| `ruff check backend` | **`PASS`** | `All checks passed!` |
| `mypy backend/app` | **`PASS`** | `Success: no issues found in 157 source files` |
| `pytest backend/tests -q` | **`PASS`** | **`256 passed, 1 warning`** in `262.28s` (`0:04:22`); single pre-existing Alembic `path_separator` deprecation warning |

---

## 14. Existing `CoordinationPage.test.tsx` Timeout Fix

- **Root Cause (recorded in Increment 2):** The monolithic multi-role test at `CoordinationPage.test.tsx:1137` mounted the full coordination workspace/map five times sequentially inside one default `5000 ms` Vitest timeout, causing a timeout and cascading failure.
- **Fix Applied:** Split the test into one focused `FIELD_ENGINEER` Start/Complete test plus an `it.each` matrix over `['PROJECT_ADMINISTRATOR', 'ACTIVE']`, `['CONTRACTOR_SUPERVISOR', 'ACTIVE']`, `['QUALITY_INSPECTOR', 'ACTIVE']`, and `['FIELD_ENGINEER', 'ARCHIVED']` — **zero weakened assertions and zero inflated timeouts**.
- **Result:** All **`29/29`** tests in `frontend/src/features/coordination/CoordinationPage.test.tsx` passed in `48055ms` during the full 48-file Vitest run.

---

## 15. Database Targets & Migration State

| Database | Alembic Revision | `spatial_ref_sys` | Payment Tables & Row Counts | Notes |
|---|---|---|---|---|
| `infrapulse` *(dev)* | `2d9ef637df79` | `8500` | `[]` *(none)* | Intentionally untouched; leftover project `7cb938b5-aeec-4db7-93bd-b136bb9363ee` not cleaned up |
| `infrapulse_test` | `c4a9d2e6f183` | `8500` | `payment_milestones` (`0`), `payment_milestone_work_packages` (`0`), `payment_authorization_events` (`0`) | Clean after full pytest + rolled-back 6-role API E2E |
| `infrapulse_migration_test` | `c4a9d2e6f183 (head)` | `8500` *(verified in Inc 2)* | `alembic check` clean | Verified via `alembic current` and `alembic check` |

---

## 16. P0, Increment 1 & Increment 2 Preservation

- **P0 Hardening:** Preserved intact (no edits to AI-03 routing/quota files, `config.py`, `.env.example`, `docker-compose.yml`, or dependency pins; `backend/app/models/__init__.py` remains at Increment 2's `28` registered tables).
- **Increment 1:** Migration A (`8f3c1e7a2b94`), 6-role permission matrix, Platform Admin assign/revoke governance (`1000 → 1001`), and `PlatformAdminPage.test.tsx` (`7/7 PASS`) preserved unchanged.
- **Increment 2:** Migration B (`c4a9d2e6f183`), `LOCK_NAMESPACE_PAYMENT = 2004`, `INR`-only DB/API validation, append-only triggers, runtime grants, eligibility engine, and all backend payment tests (`256/256 PASS`) preserved unchanged.
- **Git Discipline:** Zero Git operations performed.

---

## 17. Known Issues, Caveats & Deferred Capabilities

### Known Issues & Caveats
1. **Live Browser E2E (`NOT RUN`):** Running an authenticated Chromium walkthrough against a live backend + SeaweedFS + `infrapulse_test` stack remains pending (dev `infrapulse` was intentionally kept at `2d9ef637df79`).
2. **External Stakeholder Approval:** Decisions B1–B5 and the `INR`-only requirement hold student-prototype team approval only (Harish Kumar S P, Team Lead, Tech Igniters, `2026-12-25`); external client, Finance Department, and legal approvals have **not** been obtained.
3. **Pre-existing non-blocking warnings:** Alembic `path_separator` deprecation warning in `pytest` (`1 warning`), and jsdom `HTMLCanvasElement.getContext()` + React `act(...)` stderr warnings in existing `P1AccessibilityAxe.test.tsx`.
4. **No real fund movement:** `AUTHORIZED` means internal authorization only (`Authorized (Not Settled)`).

### Explicitly Deferred Out of Increment 3 (Payment Phase 2 / Phase 3)
- Regulated payment provider / banking partner integration, contractor KYC/onboarding, payment instruction APIs, webhooks, and settlement reconciliation (**Phase 2**).
- Bank/provider-managed escrow accounts, conditional fund custody, dispute/release orchestration, refunds, and reversals (**Phase 3**).
- Multi-currency / foreign-exchange conversion (Phase 1 is strictly `INR`-only).
- AI-driven payment authorization, cryptocurrency, and blockchain (permanently out of scope).
