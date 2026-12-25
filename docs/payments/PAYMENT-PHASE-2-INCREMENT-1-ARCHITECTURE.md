# InfraPulse — Payment Phase 2, Increment 1 Architecture & ADR

**Status:** `PROPOSED / SANDBOX_FOUNDATION` *(Live Mode Hard-Blocked)*  
**Date (UTC):** `2026-12-25`  
**Currency:** `INR`-only (`NUMERIC(18,2)`)  
**Migration:** `f1b7c3e9a204` (`down_revision = "c4a9d2e6f183"`)

---

## 1. Strict Lifecycle Separation (ADR-P2-01)

Phase 1's **`AUTHORIZED`** status means **internal approval only**. It is **NEVER** redefined or mutated into `PAID`, `SETTLED`, or `RELEASED`.

The eight distinct lifecycle concepts remain strictly separate across tables, APIs, and UI:

1. **Work Package completion** (`work_packages.status`)
2. **Human Quality Inspector acceptance** (`human_decisions.decision = 'ACCEPTED'`)
3. **Payment milestone eligibility** (`payment_milestones.status = 'ELIGIBLE' | 'HELD'`)
4. **Internal Finance Approver authorization** (`payment_milestones.status = 'AUTHORIZED'`)
5. **External payment instruction** (`payment_instructions.execution_status`)
6. **Provider transaction status** (`payment_instructions.provider_status_raw`)
7. **Provider-confirmed settlement** (`PROVIDER_CONFIRMED_SUCCESS`, recorded ONLY via verified provider status/webhook + reconciliation, never client input)
8. **Refund or reversal** (`REVERSED`, tracked in `payment_execution_events` and reconciliation)

```mermaid
flowchart LR
  subgraph P1["Phase 1 (Unchanged — Non-Custodial)"]
    WP["Work Package Completed"] --> HD["Human QI ACCEPTED"]
    HD --> EL["Milestone ELIGIBLE"]
    EL --> AU["Milestone AUTHORIZED (Not Settled)"]
  end
  subgraph P2["Phase 2 (Separate Execution Lifecycle — Sandbox Only)"]
    ONB["Contractor Provider Onboarding VERIFIED"]
    AU --> IC["INSTRUCTION_CREATED"]
    ONB --> IC
    IC --> SUB["SUBMITTED_TO_PROVIDER"]
    SUB --> PROC["PROCESSING"]
    SUB --> RR["RECONCILIATION_REQUIRED (timeout/uncertain)"]
    PROC --> OK["PROVIDER_CONFIRMED_SUCCESS"]
    PROC --> FAIL["FAILED"]
    PROC --> CANC["CANCELLED"]
    OK --> REV["REVERSED"]
    RR --> OK
    RR --> FAIL
    OK --> REC["Reconciliation Record (MATCHED / Exception)"]
  end
```

---

## 2. Proposed Phase 2 Permission Model (Zero Live Authority Expansion)

Existing Phase 1 `ROLE_PERMISSIONS` in `backend/app/core/permissions.py` are **NOT modified** in Increment 1.

| Proposed Permission Code | Status | Intended Future Role (Subject to Approval) | Increment 1 Sandbox Gate |
|---|---|---|---|
| `payment_execution:read` | `PROPOSED` | `PROJECT_ADMINISTRATOR`, `FINANCE_APPROVER`, own `CONTRACTOR_SUPERVISOR` | `PAYMENT_PROVIDER_MODE == "sandbox"` + `PA`/`FA` active membership |
| `payment_onboarding:manage` | `PROPOSED` | `PROJECT_ADMINISTRATOR` (initiate) + contractor self-service via hosted link | `PAYMENT_PROVIDER_MODE == "sandbox"` + `PA` active membership |
| `payment_instruction:initiate` | `PROPOSED` | `FINANCE_APPROVER` (or separate Treasury/Disbursement role TBD) | `PAYMENT_PROVIDER_MODE == "sandbox"` + `FA` active membership |
| `payment_reconciliation:manage` | `PROPOSED` | `FINANCE_APPROVER` / Finance Ops role TBD | `PAYMENT_PROVIDER_MODE == "sandbox"` + `FA` or `PA` active membership |
| `payment_execution:reverse` | `PROPOSED` | Dual-approval Finance role TBD | `PAYMENT_PROVIDER_MODE == "sandbox"` + `FA` active membership |

**Hard Fail-Closed Controls:**
- `PAYMENT_PROVIDER_MODE=disabled` *(default)* → every sandbox endpoint returns `503 PAYMENT_PROVIDER_DISABLED`.
- `PAYMENT_PROVIDER_MODE=live` → `Settings` startup validation **raises `ValueError`** refusing live mode.
- `PAYMENT_PROVIDER_MODE=sandbox` inside `APP_ENV=production` → `Settings` startup validation **raises `ValueError`**.

---

## 3. Lock Acquisition Ordering

Extends `backend/app/db/locks.py`:
- Existing: `1000 → 1001 → 1002 → 1003 → 1004 → 1005 → 2001 → 2002 → 2003 → 2004 (PAYMENT)`
- New: **`LOCK_NAMESPACE_PAYMENT_EXECUTION = 2005`** (always acquired **after** `2004` when validating an `AUTHORIZED` Phase 1 milestone before creating an execution instruction).

---

## 4. Database Schema — Five Additive Tables (Migration C `f1b7c3e9a204`)

1. **`contractor_provider_onboardings`**: Delegated onboarding metadata only (`project_id`, `contractor_id`, `provider_id`, `external_onboarding_ref`, `onboarding_status`, `hosted_session_ref`, `provider_status_code`, `consent_reference`, `initiated_by`, `verified_at`, `expires_at`, `is_sandbox`, timestamps). Zero Aadhaar, PAN, identity-document, bank-credential, or OTP fields.
2. **`payment_instructions`**: Separate execution lifecycle (`project_id`, `milestone_id` FK `ON DELETE RESTRICT`, `contractor_id`, `onboarding_id`, `provider_id`, `idempotency_key`, `payload_sha256`, `amount NUMERIC(18,2)`, `currency_code CHAR(3) CHECK = 'INR'`, `execution_status`, `provider_instruction_ref`, `provider_status_raw`, `failure_reason`, `is_sandbox CHECK = true`, `initiated_by`, `version`, timestamps).
3. **`payment_execution_events`**: Append-only execution event ledger (`ENABLE ALWAYS` immutable/no-truncate triggers SQLSTATE `42501` + SQLAlchemy ORM mutation guards + runtime `SELECT, INSERT` only).
4. **`payment_webhook_receipts`**: Signature verification audit & deduplication (`provider_id`, `provider_event_id` unique, `instruction_id`, `event_type`, `body_sha256`, `signature_verified`, `event_timestamp`, `processing_status`, `redacted_payload_json`, `error_message`, `retry_count`, `received_at`, `processed_at`).
5. **`payment_reconciliation_records`**: Batch matching & exception workflow (`project_id`, `report_batch_id`, `provider_id`, `provider_transaction_ref`, `instruction_id`, `milestone_id`, `expected_amount`, `provider_amount`, `currency_code`, `provider_status`, `reconciliation_status`, `exception_reason`, `matched_at`, `reviewed_by`, `reviewed_at`, `resolution_notes`, `is_sandbox`).

All foreign keys use `ON DELETE RESTRICT`. Runtime role `infrapulse_runtime` receives **zero `DELETE`/`TRUNCATE`** grants on all five tables, and **zero `UPDATE`** grant on `payment_execution_events`.

---

## 5. Webhook Security Architecture

- Raw request bytes read **before** JSON parsing (`await request.body()`).
- HMAC-SHA256 verified with `hmac.compare_digest` (constant-time).
- Explicit timestamp replay window (`PAYMENT_WEBHOOK_REPLAY_WINDOW_SECONDS`, default `300s`).
- Deduplication keyed by `(provider_id, provider_event_id)`.
- Out-of-order state regression guard (e.g., late `PROCESSING` webhook after `PROVIDER_CONFIRMED_SUCCESS` is stored as `IGNORED_OUT_OF_ORDER` without rolling state backward).
- Unrecognized event types persisted as `UNRECOGNIZED_EVENT` without altering instruction state.
- Webhook processing **never** mutates `payment_milestones`, `human_decisions`, or `contractual_conditions_met`.
