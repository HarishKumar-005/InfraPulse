# Payment Phase 1 — Milestone Eligibility & Payment Authorization Specification

**Document Status:** **PROPOSAL ONLY — NOT IMPLEMENTED (Reconciled with Final ADR)**  
**Prepared During:** Use Case 2 Final Implementation Baseline Audit (Branch `v5.0`, Commit `9b975b6`)  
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
| `PLATFORM_ADMINISTRATOR` | Optional audit only | No (project-scoped) | No | No | Installation admin; must not approve vendor payouts. |
| `PROJECT_ADMINISTRATOR` | Yes (project) | Yes (`payment:manage`) | **NO** | **NO** | Configures projects, contractors, zones, checklists, and milestones. Cannot request or approve payments. |
| `CONTRACTOR_SUPERVISOR` | Own contractor only | No | Yes (own eligible milestone only) | No | Submits payment authorization request once eligible. |
| `FIELD_ENGINEER` | **NO** | No | No | No | Operational execution role only; zero financial visibility. |
| `QUALITY_INSPECTOR` | **NO** *(default; Q1.4)* | No | No | **NO** | Owns technical QA (`ACCEPTED` / `REWORK_REQUIRED`), insulated from payment amounts and authorization outcomes unless explicitly approved. |

### Proposed New Role (Requires Stakeholder Sign-Off — Not Yet Implemented)

**`FINANCE_APPROVER`** (project-scoped role in `roles` / `user_project_roles`):
- **Why required:** Separating technical QA (`QUALITY_INSPECTOR`), project/milestone setup (`PROJECT_ADMINISTRATOR`), request submission (`CONTRACTOR_SUPERVISOR`), and financial authorization (`FINANCE_APPROVER`) prevents single-user self-approval fraud.
- **Assign / Revoke Governance (Proposed B1 / Q1.1–Q1.4):** Only **`PLATFORM_ADMINISTRATOR`** may assign or revoke `FINANCE_APPROVER` (`target_user_id != actor_user_id`, **no active `PLATFORM_ADMINISTRATOR` may receive `FINANCE_APPROVER`**, and no active `FINANCE_APPROVER` may be granted `PLATFORM_ADMINISTRATOR`; immutable `audit_events` row with actor, target, project, action, mandatory reason, UTC timestamp, and `request_id`). Multi-project service allowed via separate project-scoped rows; **multiple `FINANCE_APPROVER` accounts may exist per project**, with **1 distinct approver required per authorization request**. `FINANCE_APPROVER` holds `PROJECT_READ` (restricted project-context permission) plus the five payment permissions **`PAYMENT_READ`**, **`PAYMENT_EVALUATE`**, **`PAYMENT_AUTHORIZE`**, **`PAYMENT_CANCEL`**, and **`PAYMENT_HOLD`** (strictly **no `PAYMENT_MANAGE`** and no unrestricted project-wide evidence/inspection/WP/audit reads). `PROJECT_ADMINISTRATOR` retains `PAYMENT_MANAGE`, `PAYMENT_CANCEL`, and receives **`PAYMENT_HOLD`**. `PAYMENT_HOLD` (`payment:hold`) is a dedicated permission for applying and clearing manual compliance holds — neither `PAYMENT_EVALUATE` nor `PAYMENT_MANAGE` is reused for Finance Approver hold operations. All other four roles lack `PAYMENT_HOLD`.

---

## 3. Proposed Data Model (Additive Alembic Migration — Future)

All monetary amounts use exact fixed-point `NUMERIC(18, 2)` (never `FLOAT`/`DOUBLE`) paired with an active **`currency_code`** (`CHAR(3)`) validated against a **maintained, versioned ISO 4217 allowlist** (official SIX Group List One; rejects unknown, obsolete, and non-currency codes such as `ZZZ`, `XXX`, `XTS`, `TRL`, `EEK`). DB regex `^[A-Z]{3}$` is syntax defense-in-depth only.

### 3.1 `payment_milestones`
| Column | Type / Constraint | Purpose |
|---|---|---|
| `id` | `UUID PK` | Primary key |
| `project_id` | `UUID FK projects.id RESTRICT`, indexed | Tenant isolation |
| `contractor_id` | `UUID FK contractors.id RESTRICT`, indexed | Vendor ownership & scoping |
| `milestone_code` | `VARCHAR(64) NOT NULL` | Unique per `(project_id, lower(milestone_code))` |
| `title` | `VARCHAR(200) NOT NULL` | Human-readable milestone label |
| `description` | `TEXT NULL` | Scope description |
| `contract_reference` | `VARCHAR(120) NULL` | External tender/PO/contract ID (display & traceability only) |
| `amount` | `NUMERIC(18, 2) NULL CHECK (amount IS NULL OR amount > 0)` | Nullable when authoritative contract source is pending |
| `currency_code` | `CHAR(3) NULL` | ISO 4217; required iff `amount IS NOT NULL` |
| `status` | `VARCHAR(32) NOT NULL` | `PENDING`, `HELD`, `ELIGIBLE`, `AUTHORIZATION_REQUESTED`, `AUTHORIZED`, `CANCELLED` |
| `hold_reason_codes_json` | `JSONB NOT NULL DEFAULT '[]'` | Structured machine-readable hold reasons |
| `hold_details_json` | `JSONB NOT NULL DEFAULT '[]'` | Per-package / per-reason details (never AI scores) |
| `manual_hold_active` / `manual_hold_reason` | `BOOLEAN` / `TEXT NULL` | Explicit compliance hold toggle & mandatory reason |
| `contractual_conditions_met` | `BOOLEAN NOT NULL DEFAULT false` | Explicit human confirmation for non-WP terms (e.g., BOQ/certificates) |
| `contractual_verified_by` | `UUID FK users.id NULL` | Actor who attested external contractual conditions |
| `contractual_verified_at` | `TIMESTAMPTZ NULL` | UTC attestation timestamp |
| `requested_by` / `requested_at` | `UUID FK` / `TIMESTAMPTZ NULL` | Authorization requester |
| `request_idempotency_key` / `request_payload_hash` | `VARCHAR(128)` / `CHAR(64) NULL` | Unique per `(project_id, request_idempotency_key)`; detects replay mismatch |
| `authorized_by` / `authorized_at` | `UUID FK` / `TIMESTAMPTZ NULL` | Approver (`authorized_by <> requested_by`) |
| `authorize_idempotency_key` / `authorize_payload_hash` | `VARCHAR(128)` / `CHAR(64) NULL` | Unique per `(project_id, authorize_idempotency_key)`; detects replay mismatch |
| `geofence_warning_acknowledged` / `_by` / `_at` | `BOOLEAN` / `UUID FK` / `TIMESTAMPTZ NULL` | Explicit acknowledgement recorded when advisory geofence warnings exist (**Q4.1**) |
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
- `id`, `milestone_id`, `project_id`, `event_type`, `previous_status`, `new_status`, `actor_user_id`, `actor_role_code`, `idempotency_key`, `amount_snapshot`, `currency_code_snapshot`, `contract_reference_snapshot`, `hold_reason_codes_json`, `previous_manual_hold_active`, `new_manual_hold_active`, `geofence_warning_acknowledged`, `geofence_advisory_summary_json`, `notes` (mandatory non-blank reason for hold/clear/cancel), `occurred_at` (UTC), `request_id`.
- **Manual-hold event types:** **`PAYMENT_MANUAL_HOLD_APPLIED`** and **`PAYMENT_MANUAL_HOLD_CLEARED`** (append-only; distinguish apply reason from release reason and record actor, previous hold state, resulting hold state, UTC timestamp, and `request_id`). No duplicate audit table is introduced.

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
5. Authoritative `amount > 0` and uppercase ISO 4217 `currency_code` must be set before `ELIGIBLE`, `request-authorization`, or `authorize` (nullable permitted at creation only; else `MISSING_CONTRACT_AMOUNT`). Financial terms lock immutably once `status IN ('AUTHORIZATION_REQUESTED', 'AUTHORIZED')`.
6. No active manual compliance hold.
7. **AI Exclusion Rule:** `ai_findings` outcomes (`VISIBLY_SATISFIED`, confidence, explanation consistency) are **never** read by the eligibility evaluator.

### Structured Hold Reason Codes (`hold_reason_codes_json`)
- `NO_LINKED_WORK_PACKAGES`
- `PENDING_HUMAN_ACCEPTANCE`
- `REWORK_REQUIRED`
- `STALE_OR_NEWER_SUBMISSION`
- `EVIDENCE_INCOMPLETE`
- `CONTRACTUAL_CONDITION_UNMET`
- `MISSING_CONTRACT_AMOUNT` (mandatory block when `amount IS NULL`)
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
| `POST /payment-milestones/{id}/evaluate` | `PA`, `FINANCE_APPROVER` | Re-evaluate eligibility atomically, updating `PENDING`/`HELD`/`ELIGIBLE` |
| `POST /payment-milestones/{id}/contractual-verification` | `PROJECT_ADMINISTRATOR` | Record external contractual conditions attestation |
| `POST /payment-milestones/{id}/hold` | **`payment:hold`** (`PA`, `FINANCE_APPROVER`) | Apply manual compliance hold (`{ "reason": "..." }`, mandatory non-blank; `manual_hold_active = true`; re-evaluates → `HELD`; emits `PAYMENT_MANUAL_HOLD_APPLIED`) |
| `POST /payment-milestones/{id}/hold/clear` | **`payment:hold`** (`PA`, `FINANCE_APPROVER`) | Clear manual compliance hold (`{ "reason": "..." }`, mandatory non-blank; `manual_hold_active = false`; re-evaluates all rules without auto-setting `ELIGIBLE`; emits `PAYMENT_MANUAL_HOLD_CLEARED`) |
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
- **Requirements:** (1) `reason` is mandatory and non-blank (else `422`); (2) set `manual_hold_active = true`; (3) store mandatory `manual_hold_reason` (+ `manual_hold_by` / `manual_hold_at`); (4) re-evaluate the milestone under canonical lock order `2001 → 2002 → 2004`; (5) block eligibility and authorization (`MANUAL_COMPLIANCE_HOLD`) even when every linked WP is `ACCEPTED`; (6) resulting status must be `HELD`; (7) append immutable `PAYMENT_MANUAL_HOLD_APPLIED` event in `payment_authorization_events` (and sanitized `audit_events` mirror).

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
- **Requirements:** (1) `reason` is mandatory and non-blank (else `422`); (2) set `manual_hold_active = false`; (3) preserve previous hold and release history through immutable events; (4) re-evaluate **all** current eligibility conditions under canonical lock order `2001 → 2002 → 2004`; (5) do **not** automatically set `ELIGIBLE` merely because the hold was cleared; (6) remain `HELD` with unmet hold reasons if any evidence, inspection, contractual, amount, currency, WP, or other check fails; (7) become `ELIGIBLE` only when every eligibility condition passes; (8) append immutable `PAYMENT_MANUAL_HOLD_CLEARED` event in `payment_authorization_events` (and sanitized `audit_events` mirror).

#### C. Manual-Hold State-Transition Safeguards
- Manual holds may be applied or cleared **only before `AUTHORIZED`**.
- `PENDING`, `HELD`, `ELIGIBLE`, and `AUTHORIZATION_REQUESTED` milestones may receive a manual hold.
- Applying a hold to an `AUTHORIZATION_REQUESTED` milestone ensures subsequent authorization revalidation detects `MANUAL_COMPLIANCE_HOLD`, blocks authorization, and places/keeps the milestone in `HELD`.
- `AUTHORIZED` and `CANCELLED` milestones **reject** manual-hold mutations with **`409 Conflict`**.
- An existing manual hold blocks eligibility even when every linked Work Package has been `ACCEPTED`.
- Clearing a manual hold never bypasses evidence, inspection, contractual, amount, currency, Work Package, or other eligibility checks.
- Uses existing canonical lock acquisition order `2001 → 2002 → 2004` (no new lock namespace introduced).

---

## 9. UI Requirements

- **Clear Non-Settlement Banner:** Display prominently on every milestone screen: *"Authorization Workflow Only — No bank transfer, escrow release, or payment settlement is performed by InfraPulse."*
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
- Explicit stakeholder sign-off on **B1–B5** (all currently `PROPOSED`) in [PAYMENT-PHASE-1-DECISION-RECORD.md](PAYMENT-PHASE-1-DECISION-RECORD.md) before creating any migration or code.

### Open Business Decisions Requiring Stakeholder Sign-Off (`PROPOSED` — Pending Approval)
| ID | Decision | Finalized Design Baseline (Proposed) |
|---|---|---|
| **B1** | Role model for financial approval | Add project-scoped `FINANCE_APPROVER` (`PROJECT_READ` + `PAYMENT_READ`, `PAYMENT_EVALUATE`, `PAYMENT_AUTHORIZE`, `PAYMENT_CANCEL`, **`PAYMENT_HOLD`**; **no `PAYMENT_MANAGE`**); `PA` retains `PAYMENT_MANAGE`, `PAYMENT_CANCEL`, receives **`PAYMENT_HOLD`**; `PLATFORM_ADMIN` assign/revoke only (anti-self & bidirectional Platform-Admin exclusion, immutable audit); `QI` excluded by default (`Q1.4`); multi-project allowed; **multiple `FINANCE_APPROVER` accounts per project allowed, 1 distinct required per request** |
| **B2** | Authoritative contract value source | Nullable `amount`/`currency_code`/`contract_reference` at creation; `MISSING_CONTRACT_AMOUNT` blocks auth; lock terms at `AUTHORIZATION_REQUESTED`; snapshot in events |
| **B3** | Work package reuse across milestones | One active milestone per WP (`is_active`), `ON DELETE RESTRICT`, cancelled association history preserved |
| **B4** | Geofence anomaly impact on payment | Advisory only; strict policy disabled; explicit acknowledgement recorded in event when warnings exist |
| **B5** | Partial vs full acceptance of milestone | All linked WPs mandatory (`is_mandatory = true`) and must be `ACCEPTED` before eligibility |

### Three-Phase Payment Roadmap (Non-Custodial Boundary)
InfraPulse never directly holds, pools, custodies, or controls contractor funds across any phase:
- **Phase 1 — Milestone Eligibility & Payment Authorization (This Spec):** Non-custodial, non-settlement workflow; `AUTHORIZED` = internal authorization only.
- **Phase 2 — Regulated Payment Provider Integration (Deferred):** Evaluate regulated payment providers & banking partners (do not assume an ordinary gateway supports escrow/conditional payout), onboarding/KYC, payment instruction APIs, transaction refs, webhooks, settlement reconciliation, failure/refund/reversal handling (`SETTLEMENT_PENDING` / `SETTLED` / `FAILED`).
- **Phase 3 — Provider-Managed Escrow & Conditional Vendor Payout (Deferred):** Bank or regulated provider managing escrow custody, contractual milestone release conditions, conditional release instructions, dispute/compliance holds, refunds/reversals/reconciliation, multi-party approvals. InfraPulse remains the operational verification & orchestration layer only. Legal, regulatory, banking, and contractual dependencies are not yet satisfied.
- **Out of Scope Unless Re-Chartered:** Cryptocurrency, blockchain, smart contracts, autonomous AI-score payout release.
