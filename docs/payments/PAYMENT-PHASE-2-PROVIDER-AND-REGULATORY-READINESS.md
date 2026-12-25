# InfraPulse — Payment Phase 2: Provider & Regulatory Readiness Assessment

**Document Status:** `PROPOSED — SANDBOX_ONLY` *(External Legal, Compliance, Finance & Provider Approvals Required Before Live Use)*  
**Date (UTC):** `2026-12-25`  
**Currency Scope:** **`INR` only** (zero multi-currency or FX support in Phase 2)  
**Baseline:** Payment Phase 1 accepted for student prototype (`PHASE_1_ACCEPTED_FOR_STUDENT_PROTOTYPE`), Migrations `8f3c1e7a2b94` → `c4a9d2e6f183`, dev DB `infrapulse` untouched at `2d9ef637df79`.

> **Critical Regulatory Notice:** InfraPulse is a **Technology Service Provider / operational verification and orchestration platform**. InfraPulse is **NOT** authorized by the Reserve Bank of India (RBI) to operate as a Payment Aggregator (PA), Prepaid Payment Instrument (PPI) issuer, bank, or escrow custodian. InfraPulse **must not** pool, hold, custody, or receive contractor settlement funds into its own accounts.

---

## 1. Official Regulatory Sources Reviewed

| Regulation / Direction | Official Reference / Update Date | Key Verified Obligations | Official Source |
|---|---|---|---|
| **RBI Master Direction on Regulation of Payment Aggregators, 2025** | `RBI/DPSS/2025-26/141`, `CO.DPSS.POLC.No.S-633/02-14-008/2025-26`, issued `2025-09-15`, **updated `2026-11-11`** | Consolidates PA-Online (`PA-O`), PA-Physical (`PA-P`), and PA-Cross Border (`PA-CB`). Pure-play Technology Service Providers (TSPs) and Payment Gateways that do **not** handle funds are structurally distinct from PAs. Non-bank PAs require ₹15 Cr net worth at application (₹25 Cr by end of Year 3), strict escrow segregation, merchant due diligence, and grievance redressal. | [rbi.org.in](https://www.rbi.org.in) *(Master Directions — Payment Systems)* |
| **RBI Master Directions on Cyber Resilience and Digital Payment Security Controls (Non-bank PSOs)** | Dated **`2026-11-05`** (harmonized in Nov 11, 2026 PA MD Para 9) | Mandates strong encryption, API security controls, fraud monitoring, incident response, and regular security assessments for regulated non-bank PSOs. | [rbi.org.in](https://www.rbi.org.in) |
| **RBI Master Directions on Authorisation to Operate a Payment System** | Dated **`2026-06-15`** (harmonized in Nov 11, 2026 PA MD) | Net-worth computation, fit-and-proper promoter checks, and authorization procedures for regulated payment system operators. | [rbi.org.in](https://www.rbi.org.in) |
| **RBI (Commercial Banks — Know Your Customer) Directions / KYC Master Direction** | Cross-referenced in Nov 11, 2026 PA MD | Customer/merchant due diligence (CDD), Officially Valid Documents (OVDs), Beneficial Owner (BO) identification, bank-account name matching, risk categorization, ongoing transaction monitoring, and periodic KYC refresh. | [rbi.org.in](https://www.rbi.org.in) |
| **RBI (Managing Risks in Outsourcing) Directions** | Cross-referenced in Nov 11, 2026 PA MD Para 10(h) | Board oversight, audit rights, subcontractor controls, data security, and contractual SLAs when regulated entities outsource technology/operational functions. | [rbi.org.in](https://www.rbi.org.in) |

### Crucial Distinction: Payment Aggregation (PA) vs. Contractor Payouts
- **Verified Fact:** A PA license (`PA-O`, `PA-P`, `PA-CB`) governs **collecting customer payments on behalf of merchants** and settling them from a regulated escrow account.
- **Verified Fact:** **B2B contractor payouts** (disbursing project owner funds to verified contractor bank accounts via `IMPS`, `NEFT`, `RTGS`, or `UPI`) typically operate via a **corporate current account** or **partnered bank API** integrated through a payout platform (e.g., RazorpayX, Cashfree Payouts), NOT solely under a PA collection license.
- **Legal Dependency (Unverified / Pending Counsel):** Exact legal structure (direct corporate bank payout vs. PA marketplace split vs. dedicated Phase 3 bank-managed escrow) **must** be signed off by qualified Indian payments counsel before any live transaction is enabled.

---

## 2. Candidate Provider Comparison

| Criterion | Razorpay / RazorpayX Payouts | Cashfree Payments / Payouts V2 | Local `SandboxPaymentProvider` *(Increment 1)* |
|---|---|---|---|
| **Role / Regulatory Classification** | RBI-authorized PA (`PA-O`, `PA-P`, `PA-CB`); payouts execute via partnered regulated banks *(verified via public announcements; exact live contract entity TBD)* | RBI-authorized PA; Payouts V2 executes bank-rail disbursements via partnered banks *(exact live entity & bank terms TBD)* | **Simulated test adapter only** — zero regulatory authorization, zero external calls, zero real money |
| **Beneficiary Onboarding / Delegated KYC** | Contacts + Fund Accounts + penny-drop/bank validation *(hosted vendor KYC varies by product tier — requires contractual review)* | Beneficiary API + bank/UPI verification *(hosted KYC varies by tier — requires contractual review)* | Simulated hosted session URL (`sandbox://...`), state transitions (`SESSION_CREATED` → `VERIFIED` / `REJECTED` / `EXPIRED`), zero PII/OVD storage |
| **Sandbox Availability** | Public test mode available (requires merchant account registration — **not provisioned in this repo**) | Sandbox base URL `https://sandbox.cashfree.com/payout` (requires merchant sandbox credentials — **not provisioned in this repo**) | Built-in offline local adapter; works deterministically with zero external credentials |
| **API Auth Mechanism** | HTTP Basic Auth (`key_id:key_secret`) over TLS *(unverified live account)* | `x-client-id` + `x-client-secret` / signed token over TLS *(unverified live account)* | Local test secret (`SecretStr`) via `PAYMENT_WEBHOOK_SECRET` |
| **Idempotency** | Mandatory `X-Payout-Idempotency` header (4–36 chars) on payout creation; same payload required on retry | Transfer ID uniqueness (`transfer_id`) | Enforced via DB unique `(project_id, idempotency_key)` + payload SHA-256 hash |
| **Webhook Signature Algorithm** | `HMAC-SHA256(webhook_secret, raw_body)` hex → `x-razorpay-signature`; dedup via `x-razorpay-event-id` | `Base64(HMAC-SHA256(client_secret, x-webhook-timestamp + raw_body))` → `x-webhook-signature` | `HMAC-SHA256(sandbox_secret, f"{timestamp}.{raw_body}")` hex → `X-InfraPulse-Sandbox-Signature`, `X-InfraPulse-Sandbox-Timestamp`, `X-InfraPulse-Sandbox-Event-Id` |
| **Reconciliation & Statements** | Payout fetch API (`GET /v1/payouts?reference_id=...`) + webhook events (`payout.processed`, `payout.failed`) + bank statements | Transfer status API + Payouts V2 webhooks (`TRANSFER_SUCCESS`, `TRANSFER_FAILED`) + settlement reports | Sandbox API query + batch reconciliation importer detecting exact match, mismatch, duplicate, missing, unknown, pending, reversal, and unreflected settlement |
| **INR Transaction Types** | `IMPS`, `NEFT`, `RTGS`, `UPI` *(subject to bank limits & approval)* | `IMPS`, `NEFT`, `RTGS`, `UPI` *(subject to bank limits & approval)* | Simulated `INR` bank-rail reference only (`SIM_BANK_TRANSFER`) |
| **Live Integration Status** | **`NOT_RUN`** *(no approved account/contract/credentials)* | **`NOT_RUN`** *(no approved account/contract/credentials)* | **`IMPLEMENTED_AND_TESTED_IN_SANDBOX`** |

---

## 3. Verified Facts vs. Assumptions & Unresolved Questions

### Verified Facts
- RBI's PA Master Direction was issued September 15, 2025 and updated November 11, 2026 to align cyber resilience (Nov 5, 2026), authorisation (June 15, 2026), KYC, and outsourcing references.
- Razorpay and Cashfree both publish official webhook signature specifications requiring **raw unparsed request body** verification via `HMAC-SHA256`.
- InfraPulse currently holds **zero** live merchant accounts, **zero** provider contracts, **zero** bank API agreements, and **zero** legal/compliance approvals.

### Assumptions (Must NOT Be Treated as Approved Facts)
- Assumes Indian corporate-payout partner onboarding can be delegated via hosted provider sessions so InfraPulse stores only minimal opaque external references.
- Assumes INR-only domestic B2B project disbursements (no cross-border `PA-CB` flows, no consumer card acquiring).

### Unresolved Blockers Before Increment 2 / External Sandbox
1. **Legal & Regulatory Opinion:** Confirm whether the intended client disbursement model uses direct project-owner corporate bank accounts, partnered payout APIs, or Phase 3 bank-managed escrow.
2. **External Stakeholder Selection & Approval:** Formal Finance Department / client sign-off selecting a regulated provider (e.g., RazorpayX vs. Cashfree vs. direct bank).
3. **Contractual Agreements & SLAs:** Executed MSA, DPA (DPDP Act 2023 alignment), outsourcing annexures, fee schedule, reversal/dispute SLAs, and incident-notification windows.
4. **Sandbox Merchant Provisioning:** Provisioning approved sandbox credentials outside source control (never committed to Git).
5. **External Security Review:** Webhook endpoint TLS/IP-allowlist, secret rotation procedure, WAF/rate-limiting, and log-redaction audit.
