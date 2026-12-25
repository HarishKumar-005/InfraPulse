# Payment Phase 1 — Milestone Eligibility & Payment Authorization Specification

**Document Status:** **`APPROVED_FOR_PROTOTYPE_IMPLEMENTATION` — Design Spec Only (Zero Code Implemented; External Stakeholder Approval Not Obtained)**  
**Approval Reference:** **B1–B5** (incl. **`INR`-only** amendment to **B2**) approved for the **Virtusa Jatayu Season 6 student prototype** by **Harish Kumar S P (Team Lead, Tech Igniters)** on `2026-12-25` (UTC) in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) *(NOT external client/Finance/legal approval)*  
**Prepared During:** Use Case 2 Final Implementation Baseline Audit (historical baseline: Branch `v5.0`, Commit `9b975b6`; current implementation target baseline: `v5.0` HEAD `56931a512edcaa83e3d96ebc8bd034e33b35e6b4`, `P0_BASELINE_PRESERVED`, Alembic Head `2d9ef637df79`)  
**Canonical Companions:** [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) · [PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md](PAYMENT-PHASE-1-IMPLEMENTATION-BLUEPRINT.md) · [PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md](PAYMENT-PHASE-1-TEST-AND-ACCEPTANCE-PLAN.md)  
*(Note: Where earlier draft text differed, this file has been reconciled to match the ADR & Blueprint — notably `LOCK_NAMESPACE_PAYMENT = 2004`, `is_active`, `ON DELETE RESTRICT`, mandatory `MISSING_CONTRACT_AMOUNT`, and `PLATFORM_ADMINISTRATOR` assign/revoke rules for `FINANCE_APPROVER`.)*  
**Scope Boundary:** Defines the first payment-adjacent increment (**eligibility assessment + authorization workflow**). **Excludes** actual bank transfers, payment gateways, escrow custody, cryptocurrency, blockchain, smart contracts, and automated fund release.

> [!CAUTION]
> **Advisory AI & Non-Transfer Invariant:** An `AUTHORIZED` status in Payment Phase 1 records internal authorization approval **only** — it does **not** move money, instruct a bank, release escrow, or prove settlement. No `SETTLED` or `PAID` state exists in Phase 1. AI confidence scores are **never** used as engineering quality scores and **never** satisfy payment eligibility.

---

## 1. Business Purpose

The original Virtusa Jatayu Season 6 — Use Case 2 challenge describes linking verified infrastructure work (`VERIFIED` milestones) to downstream vendor payout eligibility. While InfraPulse's 4-week POC intentionally excluded financial settlement, the platform already records the authoritative operational prerequisites:
- Scoped multi-contractor Work Packages (`work_packages`).
- Immutable submitted evidence snapshots (`evidence_submissions` + `evidence`).
- Exclusive human Quality Inspector acceptance (`human_decisions`, `ACCEPTED` / `REWORK_REQUIRED`).
- Append-only audit events (`audit_events`).

Payment Phase 1 bridges operations to finance **safely and auditable-first** by providing contractual milestone mapping, deterministic eligibility evaluation, explicit hold reasons, segregation-of-duties authorization requests, and idempotent audit records — without taking on banking, escrow, or custody risk.

---

## 2. User Roles and Authorization

### Evaluation Against the 5 Existing Roles

| Existing Role | Can Read Milestones? | Can Configure Milestones? | Can Request Authorization? | Can Approve (`AUTHORIZED`)? | Notes |
|---|---|---|---|---|---|
| `PLATFORM_ADMINISTRATOR` | No (platform admin only) | No (project-scoped) | No | No | Zero payment operation permissions; assigns/revokes `FINANCE_APPROVER` via platform administration authority only. |
| `PROJECT_ADMINISTRATOR` | Yes (project) | Yes (`payment:manage`) | **NO** | **NO** | Holds `PAYMENT_READ`, `PAYMENT_MANAGE`, `PAYMENT_EVALUATE`, `PAYMENT_CANCEL`, and `PAYMENT_HOLD` (no `PAYMENT_REQUEST_AUTH`, no `PAYMENT_AUTHORIZE`). |
| `CONTRACTOR_SUPERVISOR` | Own contractor only | No | Yes (own eligible milestone only) | No | Holds `PAYMENT_READ` and `PAYMENT_REQUEST_AUTH` only — may view own milestone status/existing eligibility info, **cannot execute `PAYMENT_EVALUATE`**, and lacks `PAYMENT_MANAGE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, and `PAYMENT_HOLD`. |
| `FIELD_ENGINEER` | **NO** | No | No | No | Operational execution role only; zero financial visibility. |
| `QUALITY_INSPECTOR` | **NO** *(default; Q1.4)* | No | No | **NO** | Owns technical QA (`ACCEPTED` / `REWORK_REQUIRED`), insulated from payment amounts and authorization outcomes unless explicitly approved. |

### Approved Prototype Role (Team-Level Approval — Not Yet Implemented)

**`FINANCE_APPROVER`** (project-scoped role in `roles` / `user_project_roles`):
- **Why required:** Separating technical QA (`QUALITY_INSPECTOR`), project/milestone setup (`PROJECT_ADMINISTRATOR`), request submission (`CONTRACTOR_SUPERVISOR`), and financial authorization (`FINANCE_APPROVER`) prevents single-user self-approval fraud.
- **Assign / Revoke Governance (Approved B1 / Q1.1–Q1.4 for Student Prototype):** Only **`PLATFORM_ADMINISTRATOR`** may assign or revoke `FINANCE_APPROVER` (`target_user_id != actor_user_id`, **no active `PLATFORM_ADMINISTRATOR` may receive `FINANCE_APPROVER`**, and no active `FINANCE_APPROVER` may be granted `PLATFORM_ADMINISTRATOR`; immutable `audit_events` row with actor, target, project, action, mandatory reason, UTC timestamp, and `request_id`). Multi-project service allowed via separate project-scoped rows; **multiple `FINANCE_APPROVER` accounts may exist per project**, with **1 distinct approver required per authorization request**. `FINANCE_APPROVER` holds `PROJECT_READ` (restricted project-context permission) plus the five payment permissions **`PAYMENT_READ`**, **`PAYMENT_EVALUATE`**, **`PAYMENT_AUTHORIZE`**, **`PAYMENT_CANCEL`**, and **`PAYMENT_HOLD`** (strictly **no `PAYMENT_MANAGE`** and no unrestricted project-wide evidence/inspection/WP/audit reads). `PROJECT_ADMINISTRATOR` retains `PAYMENT_MANAGE`, `PAYMENT_CANCEL`, and receives **`PAYMENT_HOLD`**. `PAYMENT_HOLD` (`payment:hold`) is a dedicated permission for applying and clearing manual compliance holds — neither `PAYMENT_EVALUATE` nor `PAYMENT_MANAGE` is reused for Finance Approver hold operations. All other four roles lack `PAYMENT_HOLD`.

---

## 3. Proposed Data Model (Additive Alembic Migration — Future)

All monetary amounts use exact fixed-point `NUMERIC(18, 2)` (never `FLOAT`/`DOUBLE`) paired with **`currency_code = 'INR'`** (`CHAR(3)`). **Indian Rupees (`INR` / `₹`, displayed using `en-IN` locale formatting) is the sole supported currency in Payment Phase 1.** Any currency code other than `'INR'` is rejected (`422` at API/Pydantic + DB `CHECK (currency_code IS NULL OR currency_code = 'INR')`). Future non-`INR` currency support is explicitly outside Phase 1 scope.

### 3.1 `payment_milestones`
| Column | Type / Constraint | Purpose |
|---|---|---|
| `id` | `UUID PK` | Primary key |
| `project_id` | `UUID FK projects.id RESTRICT`, indexed | Tenant isolation |
| `contractor_id` | `UUID FK contractors.id RESTRICT`, indexed | Vendor ownership & scoping |
| `milestone_code` | `VARCHAR(64) NOT NULL` | Unique per `(project_id, lower(milestone_code))` |
| `title` | `VARCHAR(200) NOT NULL` | Human-readable milestone label |
| `description` | `TEXT NULL` | Scope description |
| `contract_reference` | `VARCHAR(120) NULL` | Optional external tender/PO/contract ID (display & traceability only; absence is **not** an independent eligibility failure or hold gate) |
| `amount` | `NUMERIC(18, 2) NULL CHECK (amount IS NULL OR amount > 0)` | Nullable when authoritative contract source is pending |
| `currency_code` | `CHAR(3) NULL` | **`'INR'` only** in Phase 1 (`CHECK (currency_code IS NULL OR currency_code = 'INR')`); required iff `amount IS NOT NULL` |
| `status` | `VARCHAR(32) NOT NULL` | `PENDING`, `HELD`, `ELIGIBLE`, `AUTHORIZATION_REQUESTED`, `AUTHORIZED`, `CANCELLED` |
| `hold_reason_codes_json` | `JSONB NOT NULL DEFAULT '[]'` | Structured machine-readable hold reasons |
| `hold_details_json` | `JSONB NOT NULL DEFAULT '[]'` | Per-package / per-reason details (never AI scores) |
| `manual_hold_active` | `BOOLEAN NOT NULL DEFAULT false` | Current manual compliance hold state |
| `manual_hold_reason` | `TEXT NULL` | Reason for the current active hold |
| `manual_hold_by` | `UUID FK users.id NULL` | User who applied the current manual hold |
| `manual_hold_at` | `TIMESTAMPTZ NULL` | UTC timestamp when the current manual hold was applied |
| `contractual_conditions_met` | `BOOLEAN NOT NULL DEFAULT false` | Explicit human confirmation for non-WP terms (e.g., BOQ/certificates) |
| `contractual_verified_by` | `UUID FK users.id NULL` | Actor who attested external contractual conditions |
| `contractual_verified_at` | `TIMESTAMPTZ NULL` | UTC attestation timestamp |
| `requested_by` / `requested_at` | `UUID FK` / `TIMESTAMPTZ NULL` | Authorization requester |
| `request_idempotency_key` / `request_payload_hash` | `VARCHAR(128)` / `CHAR(64) NULL` | Unique per `(project_id, request_idempotency_key)`; detects replay mismatch |
| `authorized_by` / `authorized_at` | `UUID FK` / `TIMESTAMPTZ NULL` | Approver (`authorized_by <> requested_by`) |
| `authorize_idempotency_key` / `authorize_payload_hash` | `VARCHAR(128)` / `CHAR(64) NULL` | Unique per `(project_id, authorize_idempotency_key)`; detects replay mismatch |
| `geofence_warning_acknowledged` | `BOOLEAN NOT NULL DEFAULT false` | Current/latest authorization acknowledgement state; required `true` at `AUTHORIZED` whenever advisory warnings exist (**Q4.1**); remains `false` when no warnings exist |
| `geofence_warning_acknowledged_by` | `UUID FK users.id NULL` | Authorizing user who acknowledged advisory geofence warning (`NULL` when no warning exists) |
| `geofence_warning_acknowledged_at` | `TIMESTAMPTZ NULL` | UTC timestamp of acknowledgement (`NULL` when no warning exists) |
| `version` | `INTEGER NOT NULL DEFAULT 1` | Optimistic concurrency token |
| `created_by`, `created_at`, `updated_at` | Standard mixins | UTC timestamps |

### 3.2 `payment_milestone_work_packages` (Join Table — 1 Milestone : N Work Packages)
| Column | Type / Constraint | Purpose |
|---|---|---|
| `id` | `UUID PK` | Primary key |
| `milestone_id` | `UUID FK payment_milestones.id ON DELETE RESTRICT` | Parent milestone (cascade delete prohibited to preserve financial history) |
| `work_package_id` | `UUID FK work_packages.id ON DELETE RESTRICT` | Linked package (must share `project_id` + `contractor_id`) |
| `is_mandatory` | `BOOLEAN NOT NULL DEFAULT true CHECK (is_mandatory IS true)` | All linked WPs are mandatory in Phase 1 (**Q5.1**) |
| `is_active` | `BOOLEAN NOT NULL DEFAULT true` | Flipped `false` on milestone `CANCELLED`; history retained (**B3 / Q3.1**) |
| Unique | `(milestone_id, work_package_id)` + partial `UNIQUE (work_package_id) WHERE is_active IS true` | Prevents duplicate & double-claimed active bindings |

### 3.3 `payment_authorization_events` (Append-Only Financial Ledger)
Protected by PostgreSQL `ENABLE ALWAYS` triggers identical to `audit_events` (`SELECT`, `INSERT` only for `infrapulse_runtime`; `payment_milestones` and `payment_milestone_work_packages` receive `SELECT`, `INSERT`, `UPDATE` only — zero `DELETE`/`TRUNCATE`):
- `id`, `milestone_id`, `project_id`, `event_type`, `previous_status`, `new_status`, `actor_user_id`, `actor_role_code`, `idempotency_key`, `amount_snapshot`, `currency_code_snapshot`, `contract_reference_snapshot` *(nullable)*, `hold_reason_codes_json`, `previous_manual_hold_active`, `new_manual_hold_active`, `geofence_warning_acknowledged` (`BOOLEAN NOT NULL DEFAULT false`), `geofence_warning_acknowledged_by` (`UUID FK users.id NULL`), `geofence_warning_acknowledged_at` (`TIMESTAMPTZ NULL`), `geofence_advisory_summary_json`, `notes` (mandatory non-blank reason for hold/clear/cancel), `occurred_at` (UTC), `request_id`.
- **Geofence acknowledgement snapshot rules:** This immutable event is the **authoritative historical record** of acknowledgement (while `payment_milestones` stores current/latest authorization state). When warnings exist at `authorize`: Finance Approver must explicitly acknowledge (`true`), `geofence_warning_acknowledged_by` matches authorizing `actor_user_id`, `geofence_warning_acknowledged_at` matches transaction UTC `occurred_at`, and `geofence_advisory_summary_json` snapshots the warnings. When no warnings exist: `false`, `_by = NULL`, `_at = NULL`, and an empty/no-warning summary is stored consistently. No extra event type or duplicate audit table is introduced.
- **Manual-hold event types (append-only; no duplicate audit table introduced):**
  - **`PAYMENT_MANUAL_HOLD_APPLIED`**: preserves `milestone_id`, `project_id`, `actor_user_id`, `actor_role_code`, `event_type`, `previous_manual_hold_active = false`, `new_manual_hold_active = true`, `notes` (mandatory hold reason), UTC `occurred_at`, and `request_id`.
  - **`PAYMENT_MANUAL_HOLD_CLEARED`**: preserves `milestone_id`, `project_id`, `actor_user_id`, `actor_role_code`, `event_type`, `previous_manual_hold_active = true`, `new_manual_hold_active = false`, `notes` (mandatory release reason), UTC `occurred_at`, and `request_id`.
  - Together with the four current-state columns on `payment_milestones`, this append-only ledger permanently records who applied/cleared the hold, when, and why (never overwritten or deleted).

---

## 4. Relationship to Work Packages

- One `payment_milestone` binds **1 to N** `work_packages` belonging to the **same `project_id` and `contractor_id`**. Every linked Work Package is mandatory in Phase 1 (`CHECK (is_mandatory IS true)` per **Q5.1**).
- Binding across different contractors or projects is **rejected** (`422` / `403`).
- At most **one active (non-`CANCELLED`) payment milestone per `work_package_id`** is allowed (`uq_pmwp_active_work_package` on `is_active = true`; cancelled milestones flip `is_active = false` and retain rows under `ON DELETE RESTRICT` per **B3 / Q3.1**).

---

## 5. Proposed State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> ELIGIBLE: All mandatory conditions pass
    PENDING --> HELD: Hold condition detected / manual hold
    HELD --> ELIGIBLE: All hold reasons cleared + re-evaluated
    ELIGIBLE --> HELD: New rework, hold, or condition revoked
    ELIGIBLE --> AUTHORIZATION_REQUESTED: Contractor Supervisor requests
    AUTHORIZATION_REQUESTED --> AUTHORIZED: Finance Approver approves (maker-checker)
    AUTHORIZATION_REQUESTED --> HELD: Approver holds / condition fails on revalidation
    PENDING --> CANCELLED: PA or FINANCE_APPROVER cancels
    HELD --> CANCELLED: PA or FINANCE_APPROVER cancels
    ELIGIBLE --> CANCELLED: PA or FINANCE_APPROVER cancels
    AUTHORIZATION_REQUESTED --> CANCELLED: PA or FINANCE_APPROVER cancels
```

**Explicit Non-State:** `SETTLED`, `PAID`, `DISBURSED`, and `ESCROW_RELEASED` are **deliberately omitted** from Phase 1 because no money moves.

---

## 6. Eligibility & Hold Conditions

### Mandatory Eligibility Conditions (ALL must hold inside transaction lock)
1. Project is `ACTIVE` (not `ARCHIVED`).
2. At least one mandatory linked `work_package` exists.
3. Every mandatory linked `work_package` has:
   - `status == 'ACCEPTED'` (backed by a real `human_decisions` row with `decision == 'ACCEPTED'` and `QUALITY_INSPECTOR` role).
   - Frozen `SUBMITTED` evidence submission covering **100%** of mandatory `evidence_requirements` (`is_complete == true`).
   - Zero open `REWORK_REQUIRED` cycles or unaccepted newer submissions.
4. `contractual_conditions_met == true` (attested by authorized human reviewer for off-platform engineering/BOQ/document requirements).
5. Authoritative `amount > 0` and **`currency_code = 'INR'`** (**Indian Rupees / `₹` only in Phase 1**; any other currency rejected with `422`) must be set before `ELIGIBLE`, `request-authorization`, or `authorize` (nullable permitted at creation only; missing `amount` or `currency_code` triggers `MISSING_CONTRACT_AMOUNT`). **`contract_reference` is optional display/traceability metadata only — its absence is NOT an independent eligibility failure or hold gate.** Financial terms (`amount`, `currency_code`, `contract_reference`, linked WPs) lock immutably once `status IN ('AUTHORIZATION_REQUESTED', 'AUTHORIZED')`.
6. No active manual compliance hold.
7. **AI Exclusion Rule:** `ai_findings` outcomes (`VISIBLY_SATISFIED`, confidence, explanation consistency) are **never** read by the eligibility evaluator.

### Structured Hold Reason Codes (`hold_reason_codes_json`)
- `NO_LINKED_WORK_PACKAGES`
- `PENDING_HUMAN_ACCEPTANCE`
- `REWORK_REQUIRED`
- `STALE_OR_NEWER_SUBMISSION`
- `EVIDENCE_INCOMPLETE`
- `CONTRACTUAL_CONDITION_UNMET`
- `MISSING_CONTRACT_AMOUNT` (mandatory block when `amount IS NULL` or `currency_code IS NULL`; `contract_reference IS NULL` alone does **not** trigger this hold)
- `MANUAL_COMPLIANCE_HOLD`
- `PROJECT_ARCHIVED`

*(Note: Geofence checks are **advisory only** in Phase 1 per **B4 / Q4.1–Q4.2** — strict auto-blocking is disabled, and `FINANCE_APPROVER` explicitly acknowledges any advisory geofence warning before authorization.)*

---

## 7. Payment Authorization Workflow & Safety Rules

1. **Authoritative Revalidation & Automatic Hold:** `POST .../evaluate` updates eligibility explicitly. `request-authorization` and `authorize` revalidate **every** condition inside a DB transaction under `pg_advisory_xact_lock` (new collision-free namespace **`LOCK_NAMESPACE_PAYMENT = 2004`**, ordered strictly after `2001` → `2002`; note `2003` is occupied by `LOCK_NAMESPACE_AI_SCREENING`). If any prerequisite fails before `AUTHORIZED`, the milestone is atomically committed as `HELD` with event rows and the API returns `409 Conflict` (`MILESTONE_PLACED_ON_HOLD`).
2. **Maker-Checker (Separation of Duties):** `authorized_by != requested_by`. Neither `QUALITY_INSPECTOR` nor the requesting `CONTRACTOR_SUPERVISOR` can authorize.
3. **Immutability After `AUTHORIZED`:** Authorized milestones cannot have their `amount`, `currency_code`, or linked `work_packages` modified without explicit audited void/reversal in a future phase.
4. **No AI Authority:** AI screening cannot trigger eligibility, create requests, clear holds, or approve authorizations.
5. **Double-Count Prevention:** Default constraint prevents binding the same `work_package_id` to multiple non-cancelled milestones.
6. **Financial Data Isolation:** Contractor roles see **only** their own `contractor_id` milestones; cross-project requests return `404`/`403`. Zero financial values leak into general `work_packages`, `ai_findings`, or public logs.

---

## 8. API Proposal (`/api/v1/projects/{project_id}`)

| Method & Path | Role / Permission | Purpose |
|---|---|---|
| `GET /payment-milestones` | `FINANCE_APPROVER`, `PA`, `CS` (own contractor) | List milestones with current status, hold reasons, linked WP summaries (`QI` excluded by default per **Q1.4**) |
| `POST /payment-milestones` | `PROJECT_ADMINISTRATOR` | Create milestone with optional contract ref/amount/currency & linked WPs |
| `GET /payment-milestones/{id}` | Scoped read | Milestone detail + eligibility assessment + append-only event timeline |
| `PATCH /payment-milestones/{id}` | `PROJECT_ADMINISTRATOR` | Edit metadata/linked WPs while in `PENDING`/`HELD` |
| `POST /payment-milestones/{id}/evaluate` | **`payment:evaluate`** (`PA`, `FINANCE_APPROVER` only) | Re-evaluate eligibility atomically, updating `PENDING`/`HELD`/`ELIGIBLE` (`CONTRACTOR_SUPERVISOR` → `403`; reads existing status via `PAYMENT_READ`) |
| `POST /payment-milestones/{id}/contractual-verification` | `PROJECT_ADMINISTRATOR` | Record external contractual conditions attestation |
| `POST /payment-milestones/{id}/hold` | **`payment:hold`** (`PA`, `FINANCE_APPROVER`) | Apply manual compliance hold (`{ "reason": "..." }`, mandatory non-blank; sets `manual_hold_active = true`, `manual_hold_reason`, `manual_hold_by`, `manual_hold_at` UTC; re-evaluates → `HELD`; emits `PAYMENT_MANUAL_HOLD_APPLIED`) |
| `POST /payment-milestones/{id}/hold/clear` | **`payment:hold`** (`PA`, `FINANCE_APPROVER`) | Clear active manual compliance hold (`{ "reason": "..." }`, mandatory non-blank; confirms active hold exists; sets `manual_hold_active = false`, resets `manual_hold_reason`, `manual_hold_by`, `manual_hold_at` to `NULL`; re-evaluates all rules without auto-setting `ELIGIBLE`; emits `PAYMENT_MANUAL_HOLD_CLEARED`) |
| `POST /payment-milestones/{id}/request-authorization` | `CONTRACTOR_SUPERVISOR` (own) | Transition `ELIGIBLE → AUTHORIZATION_REQUESTED` (`Idempotency-Key` required) |
| `POST /payment-milestones/{id}/authorize` | `FINANCE_APPROVER` | Transition `AUTHORIZATION_REQUESTED → AUTHORIZED` (`Idempotency-Key` required; maker-checker enforced) |
| `POST /payment-milestones/{id}/cancel` | **`payment:cancel`** (`PA`, `FINANCE_APPROVER`) | Cancel pre-authorized milestone with mandatory non-blank reason (locks `2001→2002→2004`, flips `is_active = false`, immutable audit event; `FINANCE_APPROVER` does **not** hold `PAYMENT_MANAGE`) |

### 8.1 Manual Compliance Hold Operations (`PAYMENT_HOLD = "payment:hold"`)

#### A. Apply Manual Hold
```http
POST /api/v1/projects/{project_id}/payment-milestones/{milestone_id}/hold
```
- **Authorization:** `PROJECT_ADMINISTRATOR` or `FINANCE_APPROVER` (required permission: `PAYMENT_HOLD`; unauthorized roles → `403`).
- **Request body:**
  ```json
  {
    "reason": "Compliance documentation requires further verification."
  }
  ```
- **Apply Lifecycle:**
  1. Validate that `reason` is non-blank (empty or whitespace-only → `422`).
  2. Require the milestone to be in an allowed pre-`AUTHORIZED` state (`PENDING`, `HELD`, `ELIGIBLE`, or `AUTHORIZATION_REQUESTED`; `AUTHORIZED` or `CANCELLED` → `409`).
  3. Set `manual_hold_active = true`.
  4. Set `manual_hold_reason` to the supplied reason.
  5. Set `manual_hold_by` to the authenticated actor's user ID.
  6. Set `manual_hold_at` to the current UTC timestamp.
  7. Re-evaluate milestone eligibility under canonical lock order `2001 → 2002 → 2004`.
  8. Set the milestone status to `HELD`.
  9. Include `MANUAL_COMPLIANCE_HOLD` in active `hold_reason_codes_json` (even when every linked WP is `ACCEPTED`).
  10. Append an immutable `PAYMENT_MANUAL_HOLD_APPLIED` event (`previous_manual_hold_active = false`, `new_manual_hold_active = true`, `notes` = hold reason, actor, role, UTC `occurred_at`, `request_id`) in `payment_authorization_events` (and sanitized `audit_events` mirror).

#### B. Clear Manual Hold
```http
POST /api/v1/projects/{project_id}/payment-milestones/{milestone_id}/hold/clear
```
- **Authorization:** `PROJECT_ADMINISTRATOR` or `FINANCE_APPROVER` (required permission: `PAYMENT_HOLD`; unauthorized roles → `403`).
- **Request body:**
  ```json
  {
    "reason": "Compliance verification completed and the hold is released."
  }
  ```
- **Clear Lifecycle:**
  1. Validate that `reason` is non-blank (empty or whitespace-only → `422`).
  2. Confirm that an active manual hold exists (`manual_hold_active == true`) and the milestone is in an allowed pre-`AUTHORIZED` state (`AUTHORIZED` or `CANCELLED` → `409`).
  3. Set `manual_hold_active = false`.
  4. Set `manual_hold_reason = NULL`.
  5. Set `manual_hold_by = NULL`.
  6. Set `manual_hold_at = NULL`.
  7. Re-evaluate **every** eligibility condition under canonical lock order `2001 → 2002 → 2004`.
  8. Preserve all previous hold and release information in immutable `payment_authorization_events`.
  9. Append an immutable `PAYMENT_MANUAL_HOLD_CLEARED` event (`previous_manual_hold_active = true`, `new_manual_hold_active = false`, `notes` = release reason, actor, role, UTC `occurred_at`, `request_id`, and original transition context) in `payment_authorization_events` (and sanitized `audit_events` mirror).
  10. Never automatically mark the milestone `ELIGIBLE` merely because the manual hold was cleared — the result must be `HELD` if any other eligibility condition remains unmet, and `ELIGIBLE` only if every eligibility condition passes.

#### C. Manual-Hold State-Transition Safeguards & History Distinction
- Manual holds may be applied or cleared **only before `AUTHORIZED`**.
- `PENDING`, `HELD`, `ELIGIBLE`, and `AUTHORIZATION_REQUESTED` milestones may receive a manual hold.
- Applying a hold to an `AUTHORIZATION_REQUESTED` milestone ensures subsequent authorization revalidation detects `MANUAL_COMPLIANCE_HOLD`, blocks authorization, and places/keeps the milestone in `HELD`.
- `AUTHORIZED` and `CANCELLED` milestones **reject** manual-hold mutations with **`409 Conflict`**.
- An existing manual hold blocks eligibility even when every linked Work Package has been `ACCEPTED`.
- Clearing a manual hold never bypasses evidence, inspection, contractual, amount, currency, Work Package, or other eligibility checks.
- Uses existing canonical lock acquisition order `2001 → 2002 → 2004` (no new lock namespace introduced).
- **Current State vs. Immutable Hold History:** The four fields on `payment_milestones` (`manual_hold_active`, `manual_hold_reason`, `manual_hold_by`, `manual_hold_at`) represent the **current active hold state** only, not the complete hold history. Resetting those fields to `false`/`NULL` on clear is intentional and safe because the append-only `payment_authorization_events` ledger remains the permanent record of who applied the hold, when, and why, as well as who cleared it, when, and why. Historical hold events are never overwritten or deleted.

---

## 9. UI Requirements

- **Clear Non-Settlement Banner & `INR` Formatting:** Display prominently on every milestone screen: *"Authorization Workflow Only — No bank transfer, escrow release, or payment settlement is performed by InfraPulse."* Format all configured amounts in **`INR` (`₹`)** using the **`en-IN`** locale (`Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })`); render `"Not configured (pending authoritative contract source)"` when `amount` is `NULL` (never `₹0.00`).
- **Status Badges (color + icon + text):** `Pending`, `Held` (with plain-English hold reasons), `Eligible`, `Authorization Requested`, `Authorized (Not Settled)`, `Cancelled`.
- **Evidence & Human QA Traceability:** Link directly to each underlying Work Package's `human_decisions` record (`ACCEPTED` by inspector + timestamp) and evidence submission snapshot; show **"AI screening is advisory and excluded from eligibility"**.
- **Progressive Disclosure:** Surface `contract_reference`, `idempotency_key`, `event timeline`, and lock/audit metadata inside expandable `Technical details`.
- **Zero Financial Leakage:** Do not render amounts/currency fields on `FieldEngineerWorkspace` or unrelated coordination/map cards.

---

## 10. Audit, Idempotency & Security

- **Dual Append-Only Audit:** Every state mutation inserts both:
  1. A row in `payment_authorization_events` (financial ledger snapshot), and
  2. A sanitized row in `audit_events` (`PAYMENT_MILESTONE_CREATED`, `_ELIGIBLE`, `_HELD`, **`PAYMENT_MANUAL_HOLD_APPLIED`**, **`PAYMENT_MANUAL_HOLD_CLEARED`**, `_AUTH_REQUESTED`, `_AUTHORIZED`, `_CANCELLED`).
- **Idempotency:** `request-authorization` and `authorize` require an `Idempotency-Key` header (max 128 chars). Replaying the same key + actor + payload returns the original outcome (`200 OK`, `mutation_status: "UNCHANGED"`) without creating duplicate authorizations or events. Reusing the same key with a different payload returns `409 Conflict`.
- **Security Controls:** PostgreSQL RBAC lookup on every request; `NUMERIC(18,2)` arithmetic (no float rounding bugs); strict `ConfigDict(extra="forbid")`; no raw secrets/bank account details stored in Phase 1 (bank details belong exclusively in future regulated payment-rail integrations).

---

## 11. Test Scenarios & Acceptance Criteria

### Required Automated Test Scenarios
1. **AI Exclusion:** `ai_findings` with `VISIBLY_SATISFIED` (99% confidence) on an `UNDER_INSPECTION` WP still holds milestone as `PENDING_HUMAN_ACCEPTANCE`.
2. **Rework Blocking:** Linking a `REWORK_REQUIRED` WP forces `HELD` (`REWORK_REQUIRED`); clearing rework & achieving `ACCEPTED` unlocks `ELIGIBLE`.
3. **Evidence Completeness:** Simulated incomplete submission blocks eligibility with `EVIDENCE_INCOMPLETE`.
4. **RBAC Negative Tests:** `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, `PLATFORM_ADMINISTRATOR`, and cross-contractor `CONTRACTOR_SUPERVISOR` receive `403` on unauthorized reads/mutations; `CONTRACTOR_SUPERVISOR` cannot self-authorize.
5. **Maker-Checker:** Same user cannot both request and authorize (`403`/`409`).
6. **Cross-Project & Cross-Contractor Isolation:** Attempting to link Project B or Contractor B WP into Contractor A's milestone fails (`422`/`404`).
7. **Idempotency & Concurrency:** Simultaneous duplicate `POST .../authorize` calls produce exactly one `AUTHORIZED` transition and one `payment_authorization_events` row.
8. **Audit Immutability:** `infrapulse_runtime` cannot `UPDATE`/`DELETE`/`TRUNCATE` `payment_authorization_events`.
9. **Archived Project:** Read-only; mutations return `409`.
10. **Non-Settlement Labeling:** UI tests assert `Authorized (Not Settled)` copy and disclaimer banner render prominently.

### Phase 1 Acceptance Criteria
- Authorized team can create a milestone, link accepted Work Packages, verify eligibility/holds deterministically, submit an authorization request, and record an audited `AUTHORIZED` approval without touching banks, gateways, or AI scores.
- All quality gates (`pytest`, `ruff`, `mypy`, `alembic check`, `alembic` upgrade/downgrade round-trip on disposable DB, `typecheck`, `lint`, `vitest`, `build`) pass.

---

## 12. Dependencies, Open Business Decisions & Deferred Stages

### Dependencies
- P0 `v5.0` baseline hardening & test sign-off completed (`READY_WITH_DOCUMENTED_LIMITATIONS`; see [P0-V5-BASELINE-CLOSURE-REPORT.md](../audit/P0-V5-BASELINE-CLOSURE-REPORT.md)).
- **B1–B5** approved for the **Virtusa Jatayu Season 6 student prototype** by **Harish Kumar S P (Team Lead, Tech Igniters)** on `2026-12-25` (UTC) in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) *(external client/Finance/legal stakeholder approval has **not** been obtained)*.

### Approved Prototype Business Decisions (`APPROVED` for Student Prototype — External Approval Not Obtained)
| ID | Decision | Approved Prototype Design Baseline |
|---|---|---|
| **B1** | Role model for financial approval | Add project-scoped `FINANCE_APPROVER` (`PROJECT_READ` + `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, **`PAYMENT_HOLD`**; **no `PAYMENT_MANAGE`**); `PA` retains `PAYMENT_MANAGE`, `PAYMENT_CANCEL`, receives **`PAYMENT_HOLD`**; `PLATFORM_ADMIN` assign/revoke only (anti-self & bidirectional Platform-Admin exclusion, immutable audit); `QI` excluded by default (`Q1.4`); multi-project allowed; **multiple `FINANCE_APPROVER` accounts per project allowed, 1 distinct required per request** |
| **B2** | Authoritative contract value source (`INR`-only) | Nullable `amount`/`currency_code`/`contract_reference` at creation; **`INR` (`₹`, `en-IN` locale) is the only supported Phase 1 currency**; missing `amount` or `currency_code` triggers `MISSING_CONTRACT_AMOUNT` and blocks auth (`contract_reference` optional display/traceability only, not an eligibility gate); lock terms at `AUTHORIZATION_REQUESTED`; snapshot in events |
| **B3** | Work package reuse across milestones | One active milestone per WP (`is_active`), `ON DELETE RESTRICT`, cancelled association history preserved |
| **B4** | Geofence anomaly impact on payment | Advisory only; strict policy disabled; explicit acknowledgement recorded in event when warnings exist |
| **B5** | Partial vs full acceptance of milestone | All linked WPs mandatory (`is_mandatory = true`) and must be `ACCEPTED` before eligibility |

### Three-Phase Payment Roadmap (Non-Custodial Boundary)
InfraPulse never directly holds, pools, custodies, or controls contractor funds across any phase:
- **Phase 1 — Milestone Eligibility & Payment Authorization (This Spec):** Non-custodial, non-settlement workflow; `AUTHORIZED` = internal authorization only.
- **Phase 2 — Regulated Payment Provider Integration (Deferred):** Evaluate regulated payment providers & banking partners (do not assume an ordinary gateway supports escrow/conditional payout), onboarding/KYC, payment instruction APIs, transaction refs, webhooks, settlement reconciliation, failure/refund/reversal handling (`SETTLEMENT_PENDING` / `SETTLED` / `FAILED`).
- **Phase 3 — Provider-Managed Escrow & Conditional Vendor Payout (Deferred):** Bank or regulated provider managing escrow custody, contractual milestone release conditions, conditional release instructions, dispute/compliance holds, refunds/reversals/reconciliation, multi-party approvals. InfraPulse remains the operational verification & orchestration layer only. Legal, regulatory, banking, and contractual dependencies are not yet satisfied.
- **Out of Scope Unless Re-Chartered:** Cryptocurrency, blockchain, smart contracts, autonomous AI-score payout release.
