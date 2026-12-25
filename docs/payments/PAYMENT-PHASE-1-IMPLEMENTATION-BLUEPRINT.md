# Payment Phase 1 — Implementation Blueprint

**Document Status:** **`PROPOSED` — Implementation-Ready Blueprint (Zero Code Implemented)**  
**Prerequisite:** Explicit stakeholder approval of **B1–B5** in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md)  
**Baseline:** Branch `v5.0`, Commit `9b975b6e3a22a825f69c3fe885ea1e8e41771e00`, Alembic Head `2d9ef637df79`  
**Related Documents:** [Decision Record](PAYMENT-PHASE-1-DECISION-RECORD.md) · [Test & Acceptance Plan](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md)

> [!CAUTION]
> **Strict Non-Settlement & Non-AI Invariant:** Phase 1 implements **eligibility evaluation and internal authorization only**. No `SETTLED`, `PAID`, or `DISBURSED` state exists. AI findings (`ai_findings`) and confidence scores are **never** queried by eligibility logic and **never** authorize payments.

---

## 1. Architecture Alignment & Module Map (Reusing `v5.0` Conventions)

No separate payment microservice, broker, or duplicate Work Package logic is introduced. Payment Phase 1 extends InfraPulse's existing 3-layer modular monolith directly:

| Layer / Concern | Existing `v5.0` Pattern / File | Payment Phase 1 Addition / Extension |
|---|---|---|
| **Role constraint & seed** | `backend/app/models/role.py` (`valid_role_code`) | Update CHECK constraint + seed `FINANCE_APPROVER` row (Alembic) |
| **Permissions & RBAC** | `backend/app/core/permissions.py` (`RoleCode`, `PROJECT_WIDE_ROLES`, `ROLE_PERMISSIONS`, `Permission`) | Add `RoleCode.FINANCE_APPROVER`; add `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_REQUEST_AUTH`, `PAYMENT_AUTHORIZE`, **`PAYMENT_CANCEL`**, **`PAYMENT_HOLD`** |
| **Authz & scoping** | `backend/app/services/authorization_service.py` (`resolve_project_context`, `enforce_contractor_scope`) | Reuse directly (`404` cross-project, `403` cross-contractor). Add guard preventing `PLATFORM_ADMINISTRATOR` self-grant of `FINANCE_APPROVER` in `platform_admin_service.py` / `membership_service.py` |
| **Advisory locks** | `backend/app/db/locks.py` (`LOCK_NAMESPACE_AI_SCREENING = 2003` already taken!) | Add **`LOCK_NAMESPACE_PAYMENT = 2004`** at the end of canonical order (`1000 → 1001 → 1002 → 1003 → 1004 → 1005 → 2001 → 2002 → 2003 → 2004`) |
| **ORM Models** | `backend/app/models/` + `models/__init__.py` (currently 25 models) | Add `payment_milestone.py`, `payment_milestone_work_package.py`, `payment_authorization_event.py` (+ ORM immutability hooks mirroring `audit_event.py`) |
| **Repositories** | `backend/app/repositories/` | Add `payment_milestone_repository.py`; **reuse** `work_package_repository.py`, `human_decision_repository.py`, `evidence_repository.py`, `geofence_repository.py`, `project_repository.py`, `audit_repository.py` |
| **Services** | `backend/app/services/` | Add `payment_milestone_service.py`; **reuse** `resolve_submission_checklist_specs()` from `evidence_service.py` (never duplicate snapshot logic!) |
| **Schemas** | `backend/app/schemas/` | Add `payment_milestone.py` (`ConfigDict(extra="forbid")`, `Decimal` serialized cleanly, UTC `AwareDatetime`) |
| **API Router** | `backend/app/api/v1/routers/__init__.py` | Add `payment_milestones.py` under `/api/v1/projects/{project_id}/payment-milestones` |
| **DI Wiring** | `backend/app/api/v1/dependencies.py` | Add `get_payment_milestone_service()` |
| **Audit Sanitizer** | `backend/app/core/audit_sanitizer.py` | Defensively add forbidden keys: `account_number`, `routing_number`, `iban`, `ifsc`, `upi_id`, `card_number`, `cvv`, `beneficiary_account`, `bank_account` |
| **DB Role Grants** | `backend/scripts/provision_db_roles.py` + Alembic | Grant `SELECT, INSERT, UPDATE` only (no `DELETE`, no `TRUNCATE`) on `payment_milestones` and `payment_milestone_work_packages`, and **`SELECT, INSERT` only** on `payment_authorization_events` to `infrapulse_runtime` |
| **Frontend Types** | `frontend/src/types/domain.ts`, `frontend/src/types/` | Extend `RoleCode` union with `'FINANCE_APPROVER'`; add `paymentMilestone.ts` |
| **Frontend API & Cache** | `frontend/src/services/`, `queryKeys.ts` | Add `paymentMilestoneApi.ts`; add `projectPaymentMilestonesKey(projectId)` to `queryKeys.ts` |
| **Frontend Nav & Routes** | `frontend/src/components/layout/ProjectSubNav.tsx`, `frontend/src/app/App.tsx` | Add permission-gated `Payments` tab (`payment:read`), lazy routes `/projects/:projectId/payments` and `/projects/:projectId/payments/:milestoneId` |

> [!WARNING]
> **Critical Correction from Earlier Draft Spec:** `backend/app/db/locks.py:21` already assigns `LOCK_NAMESPACE_AI_SCREENING = 2003`. Payment Phase 1 **must** use **`LOCK_NAMESPACE_PAYMENT = 2004`** — never `2003`.

---

## 2. Domain Model & Database Schema Design

### 2.1 Entity-Relationship Overview

```mermaid
erDiagram
    PROJECTS ||--o{ PAYMENT_MILESTONES : contains
    CONTRACTORS ||--o{ PAYMENT_MILESTONES : owns
    PAYMENT_MILESTONES ||--o{ PAYMENT_MILESTONE_WORK_PACKAGES : binds
    WORK_PACKAGES ||--o{ PAYMENT_MILESTONE_WORK_PACKAGES : "max 1 active"
    PAYMENT_MILESTONES ||--o{ PAYMENT_AUTHORIZATION_EVENTS : logs
    WORK_PACKAGES ||--o{ HUMAN_DECISIONS : "technical QA"
    EVIDENCE_SUBMISSIONS ||--o| HUMAN_DECISIONS : "accepted snapshot"
    EVIDENCE_SUBMISSIONS ||--o{ EVIDENCE : contains
```

### 2.2 Table: `payment_milestones`
| Column | Type / Constraints | Notes |
|---|---|---|
| `id` | `UUID PK` | `UUIDPrimaryKeyMixin` |
| `project_id` | `UUID NOT NULL FK projects.id ON DELETE RESTRICT` | Indexed |
| `contractor_id` | `UUID NOT NULL FK contractors.id ON DELETE RESTRICT` | Indexed; enforces vendor scope |
| `milestone_code` | `VARCHAR(64) NOT NULL` | Unique index `uq_payment_milestones_project_code_lower` on `(project_id, lower(milestone_code))` |
| `title` | `VARCHAR(200) NOT NULL` | Display title |
| `description` | `TEXT NULL` | Scope notes |
| `contract_reference` | `VARCHAR(120) NULL` | Tender / PO / contract ref (nullable per **B2**) |
| `amount` | `NUMERIC(18, 2) NULL` | `CHECK (amount IS NULL OR amount > 0)` (nullable per **B2**) |
| `currency_code` | `CHAR(3) NULL` | DB CHECK `^[A-Z]{3}$` (syntax guard only) + **mandatory backend allowlist validation against maintained ISO 4217 active currency list** (SIX Group List One, versioned with update date); rejects unknown/obsolete/non-currency codes (`ZZZ`, `XXX`, `XTS`, `TRL`, `EEK`). Paired nullability check with `amount`. |
| `status` | `VARCHAR(32) NOT NULL DEFAULT 'PENDING'` | `CHECK (status IN ('PENDING','HELD','ELIGIBLE','AUTHORIZATION_REQUESTED','AUTHORIZED','CANCELLED'))` |
| `hold_reason_codes_json` | `JSONB NOT NULL DEFAULT '[]'::jsonb` | Structured codes (Section 4.2) |
| `hold_details_json` | `JSONB NOT NULL DEFAULT '[]'::jsonb` | Per-package / per-reason details (never AI scores) |
| `manual_hold_active` | `BOOLEAN NOT NULL DEFAULT false` | Explicit compliance hold toggle |
| `manual_hold_reason` | `TEXT NULL` | Required when `manual_hold_active = true` |
| `manual_hold_by` / `manual_hold_at` | `UUID FK users.id` / `TIMESTAMPTZ NULL` | Who placed manual hold |
| `contractual_conditions_met` | `BOOLEAN NOT NULL DEFAULT false` | Explicit human attestation for off-platform terms |
| `contractual_verified_by` / `contractual_verified_at` | `UUID FK users.id` / `TIMESTAMPTZ NULL` | Attesting actor + UTC timestamp |
| `contractual_verification_notes` | `TEXT NULL` | Supporting document reference |
| `last_evaluated_at` | `TIMESTAMPTZ NULL` | Last eligibility evaluation UTC timestamp |
| `requested_by` / `requested_at` | `UUID FK users.id` / `TIMESTAMPTZ NULL` | Maker (Contractor Supervisor) |
| `request_idempotency_key` | `VARCHAR(128) NULL` | Unique per `(project_id, request_idempotency_key)` where not null |
| `request_payload_hash` | `CHAR(64) NULL` | SHA-256 of canonical request body (detects key reuse mismatch → `409`) |
| `authorized_by` / `authorized_at` | `UUID FK users.id` / `TIMESTAMPTZ NULL` | Checker (`FINANCE_APPROVER`); DB CHECK: `authorized_by IS NULL OR requested_by IS NULL OR authorized_by <> requested_by` |
| `authorize_idempotency_key` | `VARCHAR(128) NULL` | Unique per `(project_id, authorize_idempotency_key)` where not null |
| `authorize_payload_hash` | `CHAR(64) NULL` | SHA-256 of canonical authorize body |
| `geofence_warning_acknowledged` | `BOOLEAN NOT NULL DEFAULT false` | Required `true` at `AUTHORIZED` whenever advisory geofence warnings exist (**Q4.1**) |
| `geofence_warning_acknowledged_by` / `_at` | `UUID FK users.id` / `TIMESTAMPTZ NULL` | Who acknowledged advisory geofence warning + UTC timestamp |
| `cancellation_reason` | `TEXT NULL` | Required when `status = 'CANCELLED'` |
| `cancelled_by` / `cancelled_at` | `UUID FK users.id` / `TIMESTAMPTZ NULL` | Audit fields |
| `version` | `INTEGER NOT NULL DEFAULT 1` | Optimistic concurrency version |
| `created_by`, `created_at`, `updated_at` | Standard mixins | UTC `TIMESTAMPTZ` |

### 2.3 Table: `payment_milestone_work_packages`
| Column | Type / Constraints | Notes |
|---|---|---|
| `id` | `UUID PK` | Primary key |
| `milestone_id` | `UUID NOT NULL FK payment_milestones.id ON DELETE RESTRICT` | Indexed; prevents cascade deletion of financial history |
| `project_id` | `UUID NOT NULL FK projects.id ON DELETE RESTRICT` | Denormalized for invariant checks |
| `contractor_id` | `UUID NOT NULL FK contractors.id ON DELETE RESTRICT` | Denormalized for invariant checks |
| `work_package_id` | `UUID NOT NULL FK work_packages.id ON DELETE RESTRICT` | Indexed |
| `is_mandatory` | `BOOLEAN NOT NULL DEFAULT true CHECK (is_mandatory IS true)` | All linked WPs are mandatory in Phase 1 (**Q5.1**) |
| `is_active` | `BOOLEAN NOT NULL DEFAULT true` | Standardized field name; flipped `false` on milestone `CANCELLED` (preserves history per **B3 / Q3.1**) |
| `accepted_decision_id_snapshot` | `UUID NULL FK human_decisions.id ON DELETE RESTRICT` | Captured at `AUTHORIZED` (freezes provenance) |
| `accepted_submission_id_snapshot` | `UUID NULL FK evidence_submissions.id ON DELETE RESTRICT` | Captured at `AUTHORIZED` |
| `created_by`, `created_at` | Standard | UTC |

**Critical Uniqueness Indexes:**
- `uq_pmwp_milestone_wp`: `UNIQUE (milestone_id, work_package_id)`
- `uq_pmwp_active_work_package`: `UNIQUE (work_package_id) WHERE is_active IS true` (**B3** structural guarantee!)

*Service-layer invariant (under `LOCK_NAMESPACE_PAYMENT = 2004`):* every bound `work_package` must match `milestone.project_id` AND `milestone.contractor_id` (else `422` / `404`).

### 2.4 Table: `payment_authorization_events` (Append-Only Financial Ledger)
Protected identically to `audit_events` — SQLAlchemy `before_update` / `before_delete` / bulk `do_orm_execute` guards **plus** PostgreSQL `ENABLE ALWAYS` triggers (`trg_payment_auth_events_immutable`, `trg_payment_auth_events_no_truncate`) raising SQLSTATE `42501`, and `infrapulse_runtime` granted **`SELECT, INSERT` only**.

Columns: `id`, `milestone_id` (`FK RESTRICT`), `project_id` (`FK RESTRICT`), `event_type`, `previous_status`, `new_status`, `actor_user_id`, `actor_role_code`, `idempotency_key`, `amount_snapshot` (`NUMERIC(18,2)`), `currency_code_snapshot` (`CHAR(3)`), `contract_reference_snapshot` (`VARCHAR(120)`), `hold_reason_codes_json`, `previous_manual_hold_active` (`BOOLEAN NULL`), `new_manual_hold_active` (`BOOLEAN NULL`), `geofence_warning_acknowledged`, `geofence_advisory_summary_json`, `notes` (mandatory non-blank reason for hold/clear/cancel events), `occurred_at` (`TIMESTAMPTZ`), `request_id`.

**Manual Compliance Hold Audit Event Types (Append-Only — Reusing `payment_authorization_events`):**
- `PAYMENT_MANUAL_HOLD_APPLIED`: records `milestone_id`, `project_id`, `actor_user_id`, `event_type`, mandatory non-blank `notes` (hold reason), `previous_manual_hold_active`, `new_manual_hold_active` (`true`), UTC `occurred_at`, and `request_id`.
- `PAYMENT_MANUAL_HOLD_CLEARED`: records `milestone_id`, `project_id`, `actor_user_id`, `event_type`, mandatory non-blank `notes` (release reason), `previous_manual_hold_active`, `new_manual_hold_active` (`false`), UTC `occurred_at`, and `request_id`.
- Hold reason and release reason remain strictly distinguishable; no previous event may be overwritten or deleted, identifying who applied and who cleared the hold. `FINANCE_APPROVER` views only authorized milestone-scoped events. No duplicate audit table is introduced.

---

## 3. State-Transition Diagram

```mermaid
stateDiagram-v2
    [*] --> PENDING : Created by PA
    PENDING --> ELIGIBLE : Evaluate (all rules pass)
    PENDING --> HELD : Evaluate (rule fails) or Manual Hold
    HELD --> ELIGIBLE : Re-evaluate (all holds cleared)
    ELIGIBLE --> HELD : Re-evaluate (rework / regression / manual hold)
    ELIGIBLE --> AUTHORIZATION_REQUESTED : Request Auth (CS, own contractor, Idempotency-Key)
    AUTHORIZATION_REQUESTED --> AUTHORIZED : Authorize (FINANCE_APPROVER, maker != checker, revalidated)
    AUTHORIZATION_REQUESTED --> HELD : Hold / Revalidation failure
    PENDING --> CANCELLED : Cancel (PA or FINANCE_APPROVER)
    HELD --> CANCELLED : Cancel (PA or FINANCE_APPROVER)
    ELIGIBLE --> CANCELLED : Cancel (PA or FINANCE_APPROVER)
    AUTHORIZATION_REQUESTED --> CANCELLED : Cancel (PA or FINANCE_APPROVER)
```

**Terminal States:** `AUTHORIZED` (means **approved for future payment processing — NOT settled/paid**) and `CANCELLED` (releases active `work_package` bindings by setting `is_active = false`).

---

## 4. Deterministic Eligibility & Hold Rules

### 4.1 Mandatory Eligibility Checks (Evaluated in Order Under Lock `2004`)
1. **Active Project:** `project.status == 'ACTIVE'` (else `PROJECT_ARCHIVED`).
2. **Active Bindings Exist:** At least 1 active mandatory row in `payment_milestone_work_packages` (else `NO_LINKED_WORK_PACKAGES`).
3. **Human Acceptance on Every Mandatory WP (B5):** `work_package.status == 'ACCEPTED'` AND a linked `human_decisions` row exists with `decision == 'ACCEPTED'` (else `PENDING_HUMAN_ACCEPTANCE` or `REWORK_REQUIRED` when `status == 'REWORK_REQUIRED'`).
4. **Valid Submitted Evidence Snapshot:** The `human_decision.submission_id` points to an `evidence_submissions` row with `status == 'SUBMITTED'` belonging to that `work_package_id`, with no newer `DRAFT` / `SUBMITTED` / unaccepted submission (`STALE_OR_NEWER_SUBMISSION`).
5. **Complete Mandatory Evidence:** Reusing `resolve_submission_checklist_specs()` from `evidence_service.py`, every mandatory requirement in the frozen `checklist_snapshot_json` has at least one `STORED` row in `evidence` (`EVIDENCE_INCOMPLETE`).
6. **Zero Open Rework / Regression:** None of the mandatory linked packages are `REWORK_REQUIRED`, `CANCELLED`, or reverted from `ACCEPTED` (`REWORK_REQUIRED`).
7. **Contractual Attestation:** `contractual_conditions_met == true` with non-null `contractual_verified_by` and `contractual_verified_at` (`CONTRACTUAL_CONDITION_UNMET`).
8. **Authoritative Contract Amount & ISO 4217 Currency (B2 / Q2.1, Q2.3):** `amount IS NOT NULL AND amount > 0` (`NUMERIC(18,2)` / `Decimal` exact arithmetic) AND `currency_code` is present in the **maintained, versioned ISO 4217 active currency-code allowlist** (else **`MISSING_CONTRACT_AMOUNT`** — blocks `ELIGIBLE`, `request-authorization`, and `authorize`). Unknown, obsolete, or non-currency codes (`XXX`, `XTS`, `ZZZ`, etc.) are rejected (`422`).
9. **Manual Compliance Hold:** `manual_hold_active == false` (`MANUAL_COMPLIANCE_HOLD`).
10. **AI Exclusion Guarantee:** `ai_findings` table is **never queried** by `PaymentMilestoneService.evaluate_eligibility()`. Zero AI status, probability, or explanation fields can approve, hold, or influence eligibility.
11. **Advisory Geofence Summary & Acknowledgement (B4 / Q4.1–Q4.2):** Reads latest `evidence_geofence_checks` per evidence item to populate a **non-blocking** `geofence_advisory_summary`. Strict auto-blocking remains **disabled**. If warnings (`OUTSIDE_ZONE`, `LOW_ACCURACY`, `BOUNDARY_UNCERTAIN`) exist, `authorize` requires explicit `geofence_warning_acknowledged = true`, recorded with actor + UTC timestamp in `payment_authorization_events`.

### 4.2 Structured Hold Reason Codes
`PROJECT_ARCHIVED` · `NO_LINKED_WORK_PACKAGES` · `PENDING_HUMAN_ACCEPTANCE` · `REWORK_REQUIRED` · `STALE_OR_NEWER_SUBMISSION` · `EVIDENCE_INCOMPLETE` · `CONTRACTUAL_CONDITION_UNMET` · `MISSING_CONTRACT_AMOUNT` · `MANUAL_COMPLIANCE_HOLD`

### 4.3 Recalculation Triggers
- **Explicit:** `POST .../evaluate` (PA or `FINANCE_APPROVER`).
- **Mandatory Revalidation & Automatic Hold:** Inside the same transaction under locks `2001 → 2002 → 2004`, both `request-authorization` and `authorize` revalidate all eligibility checks (never trusting cached `ELIGIBLE`). If any prerequisite fails or regressed before `AUTHORIZED`, **commit transition to `HELD`** + append `payment_authorization_events` & `audit_events` rows, and return **`409 Conflict` (`MILESTONE_PLACED_ON_HOLD`)**. Already-`AUTHORIZED` records are immutable and never silently altered; future corrections require Phase 2+ compensating `AUTHORIZATION_VOIDED` / `AUTHORIZATION_REVERSED` events.
- **Optional Read-Time Drift Flag:** `GET` endpoints compute a lightweight non-mutating `eligibility_stale: bool` flag when any bound WP's current `status` is no longer `ACCEPTED` while milestone is `ELIGIBLE`/`AUTHORIZATION_REQUESTED`. *(Automatic mutation inside `human_inspection_service.py` is intentionally NOT required in Phase 1 to keep QA decoupled from finance.)*

---

## 5. Role-Permission Matrix (6 Roles)

| Action / Permission | `PLATFORM_ADMIN` | `PROJECT_ADMIN` | `CONTRACTOR_SUP` | `FIELD_ENG` | `QUALITY_INSP` | `FINANCE_APPROVER` *(Proposed)* |
|---|---|---|---|---|---|---|
| List / read milestones (`payment:read`) | No *(audit only)* | Project | Own contractor | No | **No** *(default; Q1.4)* | Project *(milestone-scoped only)* |
| Create / edit milestone metadata & WPs (`payment:manage`) | No | Yes (`PENDING`/`HELD`) | No | No | No | No |
| Verify contractual conditions (`payment:manage`) | No | Yes | No | No | No | No |
| Run eligibility evaluation (`payment:evaluate`) | No | Yes | Read-only | No | No | Yes |
| Place / clear manual compliance hold (`payment:hold`) | No | **Yes** (`PAYMENT_HOLD`) | No | No | No | **Yes** (`PAYMENT_HOLD` pre-`AUTHORIZED` only; no `PAYMENT_MANAGE`) |
| Request authorization (`payment:request_auth`) | No | No | Own contractor (`ELIGIBLE` only) | No | No | No |
| Approve `AUTHORIZED` (`payment:authorize`) | No | No | No | No | No | **Yes** (`maker != checker`) |
| Cancel pre-authorized milestone (`payment:cancel`) | No | **Yes** (`PAYMENT_CANCEL`) | No | No | No | **Yes** (`PAYMENT_CANCEL` pre-`AUTHORIZED` only; no `PAYMENT_MANAGE`) |
| Assign / revoke `FINANCE_APPROVER` | **`PLATFORM_ADMINISTRATOR` only (`target_user_id != actor_user_id`)** | **No** | No | No | No | **No** |

### Maker-Checker & Platform-Admin Safeguards
- **DB-enforced maker-checker:** `CHECK (authorized_by IS NULL OR requested_by IS NULL OR authorized_by <> requested_by)` plus service check.
- **Single active role per project:** Existing `uq_user_project_active_membership` ensures no dual-role conflict within the same project.
- **No `PLATFORM_ADMINISTRATOR` self-grant, Platform-Admin Exclusion & Immutable Role Audit:** `platform_admin_service.py` and `membership_service.py` must reject: (1) `target_user_id == actor.user_id` for assign/revoke of `FINANCE_APPROVER`; (2) assigning `FINANCE_APPROVER` to **any** user holding active `PLATFORM_ADMINISTRATOR` status (`409`); and (3) granting `PLATFORM_ADMINISTRATOR` to **any** user holding active `FINANCE_APPROVER` status on any project (`409`). Every assignment/revocation writes an immutable `audit_events` row (`FINANCE_APPROVER_ASSIGNED` / `FINANCE_APPROVER_REVOKED`) containing `actor_user_id`, `target_user_id`, `project_id`, `action`, mandatory non-blank `reason`, UTC `occurred_at`, and `request_id` (correlation ID).
- **Least-Privilege Milestone-Scoped Access:** `FINANCE_APPROVER` holds `PROJECT_READ` (restricted project-context permission) plus the five payment permissions **`PAYMENT_READ`**, **`PAYMENT_EVALUATE`**, **`PAYMENT_AUTHORIZE`**, **`PAYMENT_CANCEL`**, and **`PAYMENT_HOLD`** only — **no** `PAYMENT_MANAGE` and **no** unrestricted project-wide `CONTRACTOR_READ`, `WORK_PACKAGE_READ`, `EVIDENCE_READ`, `INSPECTION_READ`, or `AUDIT_READ`. `PAYMENT_HOLD` (`payment:hold`) is a dedicated permission for applying and clearing manual compliance holds (never reusing `PAYMENT_EVALUATE` or `PAYMENT_MANAGE`), restricted strictly to pre-`AUTHORIZED` milestones (`PENDING`, `HELD`, `ELIGIBLE`, `AUTHORIZATION_REQUESTED`; `AUTHORIZED`/`CANCELLED` → `409`), requiring mandatory non-blank reason, locked revalidation (`2001 → 2002 → 2004`), and immutable `PAYMENT_MANUAL_HOLD_APPLIED` / `PAYMENT_MANUAL_HOLD_CLEARED` events. `PAYMENT_CANCEL` is restricted strictly to pre-`AUTHORIZED` milestones, requires a mandatory non-blank reason, must perform the prescribed locked revalidation (`2001 → 2002 → 2004`), must write an immutable cancellation audit event, and must reject cancellation after `AUTHORIZED` with `409`. Linked contractor/WP/evidence-snapshot/human-decision/audit details are served strictly via milestone-scoped read DTOs on `/payment-milestones/{id}` (plus scoped frozen evidence download endpoint verifying linkage to an authorized milestone!).
- **No financial leakage:** `enforce_contractor_scope()` gates every read/write; `FieldEngineerWorkspace`, `QUALITY_INSPECTOR` views (**Q1.4** default), and `work_packages` API responses never include `amount`, `currency_code`, or authorization outcomes.

---

## 6. API Contract (`/api/v1/projects/{project_id}/payment-milestones`)

All endpoints require authentication + active project membership (`401`/`403`/`404` on auth/scope failures), use `ConfigDict(extra="forbid")`, return UTC ISO timestamps, and emit sanitized `audit_events` + `payment_authorization_events` atomically on every state change.

| Method & Path | Permission / Role | Request / Headers | Response |
|---|---|---|---|
| `GET ""` | `payment:read` | `?status=&contractor_id=&limit=50&offset=0` | `200` `PaymentMilestoneListResponse` |
| `POST ""` | `PROJECT_ADMINISTRATOR` | `milestone_code`, `title`, `contractor_id`, `work_package_ids[]`, optional `contract_reference`, `amount`, `currency_code` | `201` `PaymentMilestoneRead` |
| `GET "/{milestone_id}"` | `payment:read` (+ contractor scope) | — | `200` `PaymentMilestoneDetailResponse` (incl. WP QA refs, `geofence_advisory_summary`, `eligibility_stale`, events) |
| `PATCH "/{milestone_id}"` | `PROJECT_ADMINISTRATOR` | Editable while `PENDING`/`HELD` only (`amount`/`currency_code`/`contract_reference`/WP bindings **locked** once `AUTHORIZATION_REQUESTED`/`AUTHORIZED` → `409`; `version` optimistic lock) | `200` `PaymentMilestoneRead` |
| `POST "/{milestone_id}/evaluate"` | `PA`, `FINANCE_APPROVER` | — | `200` `PaymentMilestoneEvaluationResponse` |
| `POST "/{milestone_id}/contractual-verification"` | `PROJECT_ADMINISTRATOR` | `contractual_conditions_met: bool`, `notes: str` | `200` `PaymentMilestoneRead` |
| `POST "/{milestone_id}/hold"` | **`payment:hold`** (`PA`, `FINANCE_APPROVER`) | `{ "reason": str }` (mandatory non-blank; locks `2001→2002→2004`; sets `manual_hold_active = true`, re-evaluates → `HELD`; valid in `PENDING`/`HELD`/`ELIGIBLE`/`AUTHORIZATION_REQUESTED`, rejected `409` in `AUTHORIZED`/`CANCELLED`; emits `PAYMENT_MANUAL_HOLD_APPLIED`) | `200` `PaymentMilestoneRead` |
| `POST "/{milestone_id}/hold/clear"` | **`payment:hold`** (`PA`, `FINANCE_APPROVER`) | `{ "reason": str }` (mandatory non-blank; locks `2001→2002→2004`; sets `manual_hold_active = false`, re-evaluates all conditions — remains `HELD` if any other check fails, becomes `ELIGIBLE` only if all pass; rejected `409` in `AUTHORIZED`/`CANCELLED`; emits `PAYMENT_MANUAL_HOLD_CLEARED`) | `200` `PaymentMilestoneRead` |
| `POST "/{milestone_id}/request-authorization"` | `CONTRACTOR_SUPERVISOR` (own) | Header `Idempotency-Key` (req), optional `notes` | `200` `PaymentMilestoneTransitionResponse` (`mutation_status`: `REQUESTED` / `UNCHANGED`) |
| `POST "/{milestone_id}/authorize"` | `FINANCE_APPROVER` | Header `Idempotency-Key` (req), optional `notes`, `geofence_warning_acknowledged` | `200` `PaymentMilestoneTransitionResponse` (`AUTHORIZED` / `UNCHANGED`) |
| `POST "/{milestone_id}/cancel"` | **`payment:cancel`** (`PA`, `FINANCE_APPROVER`) | `reason: str` (mandatory non-blank; locks `2001→2002→2004`; rejected `409` after `AUTHORIZED`; flips `is_active = false` + immutable audit event) | `200` `PaymentMilestoneTransitionResponse` |

**Locking & Idempotency Contract:**
- Canonical lock acquisition inside mutations: `LOCK_NAMESPACE_RESERVATION (2001)` → `LOCK_NAMESPACE_DEPENDENCY (2002)` → `LOCK_NAMESPACE_PAYMENT (2004)`.
- Replaying the same `Idempotency-Key` with the exact same payload SHA-256 returns `200 OK` (`mutation_status: "UNCHANGED"`) with zero duplicate events; reusing the key with a different payload returns `409 Conflict` (`IDEMPOTENCY_KEY_CONFLICT`).

---

## 7. UI Screen Breakdown (Reusing Atlas Design System)

- **Navigation (`ProjectSubNav.tsx`):** Add `Payments` tab visible only when `perms.has('payment:read')` (hidden from `FIELD_ENGINEER`).
- **Route 1 — `/projects/:projectId/payments` (`PaymentsListPage.tsx`):**
  - Prominent non-settlement banner: *"Authorization Workflow Only — InfraPulse does not perform bank transfers, escrow release, or payment settlement."*
  - Status filters (`All`, `Pending`, `Held`, `Eligible`, `Authorization Requested`, `Authorized (Not Settled)`, `Cancelled`).
  - Table displaying Milestone Code, Title, Contractor, Amount (`Not configured` when null per **B2**), Linked WPs count, Status badge (color + icon + text), Hold summary.
  - PA-only `Create Milestone` dialog.
- **Route 2 — `/projects/:projectId/payments/:milestoneId` (`PaymentMilestoneDetailPage.tsx`):**
  - Header with status badge (`Authorized (Not Settled)` clearly avoids implying payout), amount/currency or `Not configured`, contract ref, and non-AI disclaimer.
  - **Linked Work Packages Panel:** Each WP links to `/projects/:projectId/work-packages/:wpId`, shows human QA decision (`ACCEPTED` + inspector + UTC/IST time), frozen evidence snapshot status, and **advisory-only** geofence warning pill (never auto-blocking).
  - **Eligibility & Hold Checklist Panel:** Structured hold reasons in plain English + `Re-evaluate` button (`PA`/`FINANCE_APPROVER`).
  - **Contractual Attestation & Manual Hold Panel:** Role-gated controls.
  - **Authorization Action Bar:** `Request Authorization` (`CONTRACTOR_SUPERVISOR` when `ELIGIBLE`, own contractor) / `Authorize Milestone` (`FINANCE_APPROVER` when `AUTHORIZATION_REQUESTED`, confirmation modal reminding *"Does not transfer funds"*).
  - **Progressive Disclosure (`Technical details`):** `idempotency_key`, `version`, accepted decision/submission snapshot IDs, and append-only `payment_authorization_events` timeline.
- **Dashboard (`MyWorkspacePage.tsx`):** Add `FinanceApproverWorkspace.tsx` showing milestones awaiting authorization across the user's projects (zero clutter for other roles).

---

## 8. Safe Additive Migration Sequence

*Do not edit any existing migration (`d0cbec7f6c49` → `2d9ef637df79`).*

1. **Migration A (`add_finance_approver_role`):**
   - Replace `roles.valid_role_code` CHECK constraint to add `'FINANCE_APPROVER'`.
   - Idempotently insert `('FINANCE_APPROVER', 'Finance Approver', ...)` into `public.roles`.
   - Downgrade check: refuse downgrade if any `user_project_roles` row references `FINANCE_APPROVER`.
2. **Migration B (`add_payment_phase_1_tables`):**
   - Create `payment_milestones`, `payment_milestone_work_packages`, and `payment_authorization_events` with all CHECK/UNIQUE/FK/GiST-free B-tree indexes.
   - Create `prevent_payment_auth_events_mutation()` and `prevent_payment_auth_events_truncate()` functions + `ENABLE ALWAYS` triggers (`trg_payment_auth_events_immutable`, `trg_payment_auth_events_no_truncate`).
   - Grant `infrapulse_runtime`: `SELECT, INSERT, UPDATE` only (no `DELETE`, no `TRUNCATE`) on `payment_milestones` and `payment_milestone_work_packages`; **`SELECT, INSERT` only** on `payment_authorization_events` (revoke `UPDATE, DELETE, TRUNCATE`).
   - Synchronize `backend/scripts/provision_db_roles.py` for fresh database bootstrap parity.
3. **Verification:** Test `upgrade head → downgrade -1 → upgrade head → alembic check` strictly on disposable `infrapulse_migration_test` (never dev `infrapulse`).

---

## 9. Three-Phase Payment Architecture & Explicitly Deferred Functionality

InfraPulse remains strictly **non-custodial** across all phases (never holds, pools, custodies, or controls contractor funds):
- **Phase 1 — Milestone Eligibility & Payment Authorization (This Blueprint):** Non-custodial, non-settlement workflow; `AUTHORIZED` = internal authorization only.
- **Phase 2 — Regulated Payment Provider Integration (Deferred):** Regulated payment provider / banking partner evaluation, contractor onboarding/KYC, payment instruction APIs, provider transaction references, webhook processing, settlement reconciliation, failure/refund/reversal handling. Do **not** assume an ordinary payment gateway supports escrow or conditional disbursement; verify contractual and regulatory authorization before selection.
- **Phase 3 — Provider-Managed Escrow & Conditional Vendor Payout (Deferred):** Bank or regulated provider supporting escrow custody, contractual milestone release conditions, conditional release instructions, dispute/compliance holds, refunds/reversals/reconciliation, multi-party approvals. InfraPulse remains the operational verification & orchestration layer only. Requires legal, regulatory, banking, and contractual dependencies (not yet satisfied).
- **Deferred / Excluded Capabilities:** Percentage-based partial milestone splits / RA billing / retention holdbacks; tax/TDS/GST; cryptocurrency, blockchain, smart contracts; autonomous AI-score releases; automatic `human_decisions` → `payment_milestones` coupling (explicit evaluation preserves QA/finance separation).
