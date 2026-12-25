# AI-03 — Quota-Aware Multi-Model Vision Intelligence, Automatic Failover & Evidence-Grounded Explanations Report

**Project:** InfraPulse  
**Milestone:** `AI-03`  
**Date:** 2026-12-20  
**Branch:** `main`  
**Migration Revision:** `2d9ef637df79` (parent `4434a4cb32d8`, strictly additive nullable `JSONB` column)  
**Operational Defaults Preserved:** `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`, `AI_EXPLANATIONS_ENABLED=false`, `GEMINI_HELIUM_ENABLED=false`, `AI_CLASSIFIER_FALLBACK_ENABLED=true`

> [!NOTE]
> **P0 Baseline Reconciliation Note (2026-12-25):** Early sections of this report document the original AI-03 rollout order (`gemini-3.5-flash-lite → gemini-3.1-flash-lite → gemini-3.8-flash`). The current authoritative runtime default in `backend/app/core/config.py` (per Section 12 below) is **`gemini-3.8-flash → gemini-3.5-flash-lite → gemini-3.1-flash-lite`**. Additionally, P0-A added explicit default Chain A quota budgets (`gemini-decision-2` = `200 RPM / 50,000 TPM / 10,000 RPD` per Google Free Tier; `@cf/cloudflare/clef-flash` = `500 RPM` documented + conservative Neurons-derived `250,000 TPM / 1,000 RPD` local guardrails) and routed single-provider Chain A calls through `execute_with_model_chain` so quota tracking and circuit breaking cannot be silently bypassed.

---

## 1. Executive Summary

AI-03 evolves InfraPulse's AI inspection pipeline from single-provider zero-output-token decision classification into a **dual-chain, quota-aware, fail-safe visual inspection architecture**:

1. **Chain A — Classification:** Preserves existing Decision models (`gemini-decision-2` and `@cf/cloudflare/clef-flash`). Uses `AI_PROVIDER` as primary and the alternate configured provider as automatic failover on eligible quota or transient overload failures.
2. **Chain B — Generative Vision Explanation:** Adds `GeminiExplanationProvider` on top of the existing `google-genai==3.11.0` SDK (`client.aio.models.generate_content`) with strict JSON schema outputs, private byte transfer (`Part.from_bytes`), and configurable multi-model failover (`gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` → `gemini-3.8-flash`, optional gated `gemini-helium`).
3. **Central Quota-Aware Orchestrator:** Classifies Gemini RPC `QuotaFailure`/`RetryInfo` details (RPM, TPM, RPD), transient `503` overloads, and terminal non-failover failures (auth, permission, billing/limit-0, invalid model, invalid request/schema/image). Enforces task-scoped model circuit breakers and conservative local sliding-window usage budgets without Redis or Celery.
4. **Evidence-Grounded Explanations & Failure Isolation:** Batches applicable criteria (`VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`; skips ordinary `VISIBLY_SATISFIED` by default to conserve quota), validates strict JSON against originating criteria and opaque `evidence_refs`, flags `CONTRADICTS_CLASSIFICATION` disagreements without overwriting classifier outcomes, and **never fails screening or erases classifications when Chain B is unavailable**.
5. **Advisory Governance Intact:** AI remains strictly advisory (`is_advisory: true`). Only an authorized `QUALITY_INSPECTOR` records final inspection decisions in `human_decisions`.

---

## 2. Architecture & Two Independent Model Chains

```mermaid
flowchart LR
    FE["Evidence Submission / Manual Trigger"] --> PREP["EvidenceInspectionPreparer<br/>(RBAC, SeaweedFS, SHA-256, EXIF-stripped derivative)"]
    PREP --> CHA["Chain A: Classification<br/>Primary: AI_PROVIDER<br/>Fallback: alternate configured provider"]
    CHA -->|"gemini-decision-2 / clef-flash"| CLS["Criterion Classifications<br/>(outcome, probabilities, confidence)"]
    CLS -->|"Applicable criteria<br/>(ISSUE / INCONCLUSIVE / INSUFFICIENT)"| CHB["Chain B: Generative Explanation<br/>gemini-3.5-flash-lite → 3.1-flash-lite → 3.8-flash<br/>(+ optional gated gemini-helium)"]
    CHB -->|"Strict JSON Schema<br/>+ Part.from_bytes"| MERGE["Merge Structured Narratives<br/>(never overwrites classifier outcome)"]
    CLS --> MERGE
    MERGE --> DB["PostgreSQL ai_findings<br/>(criterion_findings_json + routing_metadata_json)"]
    DB --> UI["AIScreeningPanel.tsx<br/>(Inspector Review + Technical Details)"]
```

### Key Separation Invariants
- **Chain A and Chain B never substitute for one another:** A generative explanation model never fabricates or replaces a missing classification outcome.
- **Disagreements are preserved explicitly:** When Chain B returns `CONTRADICTS_CLASSIFICATION`, the classifier's `outcome` remains unchanged and a disagreement banner prompts the human Quality Inspector to verify the original photograph directly.
- **Chain B failure never fails screening:** If Chain A succeeds and Chain B fails across all configured models, `ai_findings.status` persists as `COMPLETED` with `routing_metadata.explanation_status = "ALL_MODELS_UNAVAILABLE"` (or `"UNAVAILABLE"`).

---

## 3. Model IDs, Configurable Priority & Disallowed Models

| Environment Variable | Default | Purpose |
|---|---|---|
| `AI_INSPECTION_ENABLED` | `false` | Master AI screening flag (preserved disabled default) |
| `AI_PROVIDER` | `cloudflare` | Primary Chain A classifier (`cloudflare` or `gemini`) |
| `AI_CLASSIFIER_FALLBACK_ENABLED` | `true` | Enables alternate Chain A provider when configured |
| `AI_EXPLANATIONS_ENABLED` | `false` | Enables Chain B multimodal explanation generation |
| `AI_EXPLAIN_SATISFIED_CRITERIA` | `false` | Conserves quota by skipping `VISIBLY_SATISFIED` by default |
| `GEMINI_EXPLANATION_MODEL_CHAIN` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.8-flash` | Ordered Chain B model priority (`gemini-3.1-flash-lite` scheduled shutdown **May 7, 2027** — temporary fallback only) |
| `GEMINI_HELIUM_ENABLED` | `false` | Gates optional reserve model (`gemini-helium`) |
| `GEMINI_HELIUM_MODEL` | `gemini-helium` | Reserve model ID (appended only when enabled with explicit quota config) |
| `GEMINI_EXPLANATION_MAX_OUTPUT_TOKENS` | `1200` | Bounded output token cap per batch call |
| `GEMINI_EXPLANATION_THINKING_LEVEL` | `LOW` | `ThinkingConfig.thinking_level` (`MINIMAL`/`LOW`/`MEDIUM`/`HIGH`) |
| `AI_MODEL_CHAIN_MAX_ATTEMPTS_PER_MODEL` | `1` | Max retries per model before failover |
| `AI_MODEL_CHAIN_MAX_FALLBACKS` | `3` | Max failover transitions per chain execution |
| `AI_MODEL_CHAIN_MAX_TOTAL_ATTEMPTS` | `4` | Hard cap on total invocations per chain execution |
| `AI_MODEL_QUOTA_BUDGETS` | `{"gemini-3.5-flash-lite":{"rpm":15,"tpm":250000,"rpd":500},"gemini-3.1-flash-lite":{"rpm":15,"tpm":250000,"rpd":500},"gemini-3.8-flash":{"rpm":5,"tpm":250000,"rpd":20}}` | Explicit per-model RPM/TPM/RPD guardrails; every enabled model must have an explicit entry (no silent permissive defaults) |
| `GEMINI_HELIUM_RPM` / `GEMINI_HELIUM_TPM` / `GEMINI_HELIUM_RPD` | unset (`None`) | **Mandatory** before enabling `GEMINI_HELIUM_ENABLED=true` (verified AI Studio quota: `5 RPM / 250000 TPM / 20 RPD`; never inherits 15 RPM / 500 RPD) |

### Model Lifecycle Note
| Model | Role | RPM / TPM / RPD | Lifecycle |
|---|---|---|---|
| `gemini-3.5-flash-lite` | Primary explanation model | `15 / 250,000 / 500` | Active |
| `gemini-3.1-flash-lite` | Temporary fallback only | `15 / 250,000 / 500` | **Scheduled shutdown: May 7, 2027** (`GEMINI_3_1_SHUTDOWN_DATE = "2027-05-07"`) — replace prior to cutoff |
| `gemini-3.8-flash` | Tertiary fallback model | `5 / 250,000 / 20` | Active |
| `gemini-helium` | Optional reserve (disabled) | `5 / 250,000 / 20` (explicit config required) | Opt-in only after access & billing verification |

**Excluded by Pydantic validator (`backend/app/core/config.py`):**
- `gemini-3.6-flash`
- Retired `gemini-2.5*` models
- Zero-quota `gemini-4*` models

---

## 4. Quota & Error Classification Strategy

Implemented in `backend/app/ai/routing/error_classifier.py`:

| Error / Signal | `FailureCategory` | Failover? | Same-Model Retry? | Cooldown / Behavior |
|---|---|---|---|---|
| Gemini `429` + `QuotaFailure` (`PerMinute` / RPM) | `QUOTA_RPM_LIMITED` | **Yes** | Bounded | `max(15s, retryDelay)` up to 300s |
| Gemini `429` + `QuotaFailure` (tokens / TPM) | `QUOTA_TPM_LIMITED` | **Yes** | Bounded | `max(15s, retryDelay)` up to 300s |
| Gemini `429` + `QuotaFailure` (`PerDay` / RPD) | `QUOTA_RPD_EXHAUSTED` | **Yes** | **No** | Until next `00:00 America/Los_Angeles` (`mark_daily_exhausted=True`) |
| Generic HTTP `429` | `RATE_LIMITED` | **Yes** | Bounded | `max(15s, retryDelay)` up to 300s |
| HTTP `503` / `5xx` overload | `PROVIDER_OVERLOAD` | **Yes** | Bounded | 30s (**never** marks daily quota exhausted) |
| Connect / read timeout (`408`) | `TIMEOUT` | **Yes** | Connect only | 20s |
| Transport / unavailable | `CONNECTION_ERROR` | **Yes** | Connect only | 30s |
| Invalid JSON / schema mismatch from model | `MALFORMED_RESPONSE` | **Yes** | **No** | 10s |
| HTTP `401` invalid key | `AUTH_FAILURE` | **No** (stop) | No | Terminal operational error |
| HTTP `403` permission denied | `PERMISSION_DENIED` | **No** (stop) | No | Terminal operational error |
| `quotaValue="0"` / billing / spending-cap | `BILLING_RESTRICTED` | **No** (stop) | No | Terminal operational error |
| HTTP `404` / unavailable model | `INVALID_MODEL` | **Yes** (skip candidate) | No | 300s model cooldown (**never** marks daily quota exhausted) |
| HTTP `400`/`413`/`415`/`422` / oversized / bad image | `INVALID_REQUEST` | **No** (stop) | No | Terminal operational error |

Structured Google RPC `QuotaFailure` and `RetryInfo` details are parsed via `inspect_gemini_error_details(...)`, preserving sanitized quota ID/metric/model/delay without ever logging API keys, tokens, or image bytes.

---

## 5. Circuit Breaker & Local Usage Budgets

Implemented in `backend/app/ai/routing/circuit_breaker.py`:
- **Task-scoped isolation:** Keys are `(task_type, provider_id, model_id)` — opening `("explanation", "google_gemini", "gemini-3.5-flash-lite")` does **not** affect `classification`.
- **Automatic recovery:** Entries expire automatically after their cooldown/reset timestamp (next PT midnight for RPD, short window for RPM/TPM/503).
- **Thread-safe:** Guarded by `threading.Lock` and attached to `app.state.ai_circuit_breaker` / `app.state.ai_budget_tracker`.
- **Shared per-model RPM/TPM/RPD budgets:** `LocalUsageBudgetTracker` enforces independent limits keyed by **`(provider_quota_scope_id, provider_id, model_id)`** — **NOT** InfraPulse `project_id` and **NOT** `task_type` — because upstream Gemini quota is shared at the Google AI Studio API project level across all InfraPulse projects and tasks using the same model:
  - `GEMINI_QUOTA_SCOPE_ID` (default `"google-ai-studio-default"`, non-secret logical ID)
  - `CLOUDFLARE_QUOTA_SCOPE_ID` (default `"cloudflare-workers-ai-default"`, non-secret logical ID)
  - Meanwhile, `ModelCircuitBreaker` stays **task-specific** (`(task_type, provider_id, model_id)`).
  - Zero hardcoded model quotas and zero permissive global defaults exist in routing logic:
  - `gemini-3.5-flash-lite`: `15 RPM / 250,000 TPM / 500 RPD`
  - `gemini-3.1-flash-lite`: `15 RPM / 250,000 TPM / 500 RPD` *(temporary fallback — scheduled shutdown May 7, 2027)*
  - `gemini-3.8-flash`: `5 RPM / 250,000 TPM / 20 RPD`
  - `gemini-helium`: disabled by default; requires explicit `GEMINI_HELIUM_RPM` / `GEMINI_HELIUM_TPM` / `GEMINI_HELIUM_RPD` (verified AI Studio quota: `5 RPM / 250,000 TPM / 20 RPD`) or `AI_MODEL_QUOTA_BUDGETS["gemini-helium"]` before enabling. Empty strings injected by Compose `${VAR:-}` normalize safely to `None` when disabled.
  - Any unlisted enabled model fails closed with `ValueError` / `MissingModelQuotaError` (`FailureCategory.UNCONFIGURED`).
- **Atomic reservation & dual reset windows:** `try_acquire()` atomically checks and reserves RPM/TPM (sliding 60-second window) and RPD (`America/Los_Angeles` daily reset boundary) under `threading.Lock`, preventing concurrent requests from overshooting a model's cap. Actual token counts are reconciled on success via `reconcile_tokens()`.
- **Local budget caveat:** These counters are **approximate client-side guardrails**, not Google's authoritative quota (other clients may share the same project quota). Provider-reported `429`, `QuotaFailure`, `RetryInfo`, and billing errors remain authoritative.
- **Process-local limitation:** Because InfraPulse prohibits adding Redis/Celery for this feature, circuit-breaker and budget state live in-process. In multi-worker or multi-replica deployments, each worker maintains independent state.

---

## 6. Before / After Data Contract & Database Migration

### Additive Alembic Migration
- **Revision:** `2d9ef637df79` (`down_revision = 4434a4cb32d8`)
- **File:** `backend/migrations/versions/2d9ef637df79_add_ai_finding_routing_metadata_json.py`
- **Change:** Adds nullable `JSONB` column `ai_findings.routing_metadata_json` (zero changes to existing columns, constraints, indexes, or PostGIS `spatial_ref_sys`).
- **Historical preservation:** Live DB verification confirmed **30 / 30 existing `ai_findings` rows preserved** with `routing_metadata_json = NULL`.

### Extended `CriterionFinding` (Backward-Compatible JSONB)
Added optional fields (default `None` on all historical rows):
- `classification_consistency`: `SUPPORTS_CLASSIFICATION` | `CONTRADICTS_CLASSIFICATION` | `UNABLE_TO_VERIFY`
- `explanation_status`: `COMPLETED` | `SKIPPED_SATISFIED` | `UNAVAILABLE` | `ALL_MODELS_UNAVAILABLE`
- `explanation_provider_id`, `explanation_model_name`, `explanation_prompt_version`, `explanation_error_code`

### Run-Level `AIRoutingMetadata` (`routing_metadata_json`)
```json
{
  "classification_provider_id": "google_gemini",
  "classification_model_name": "gemini-decision-2",
  "classification_prompt_version": "gemini-decision-prompt-v3",
  "classification_attempts": [
    {
      "task_type": "classification",
      "provider_id": "cloudflare_workers_ai",
      "model_id": "@cf/cloudflare/clef-flash",
      "attempt_number": 1,
      "started_at": "2026-12-20T13:30:00Z",
      "completed_at": "2026-12-20T13:30:01Z",
      "success": false,
      "failure_category": "QUOTA_RPM_LIMITED",
      "retry_delay_seconds": 12.0,
      "failover_triggered": true
    },
    {
      "task_type": "classification",
      "provider_id": "google_gemini",
      "model_id": "gemini-decision-2",
      "attempt_number": 2,
      "started_at": "2026-12-20T13:30:01Z",
      "completed_at": "2026-12-20T13:30:02Z",
      "success": true,
      "failover_triggered": false
    }
  ],
  "explanation_status": "COMPLETED",
  "explanation_provider_id": "google_gemini",
  "explanation_model_name": "gemini-3.1-flash-lite",
  "explanation_prompt_version": "gemini-explanation-prompt-v1",
  "explanation_latency_ms": 420,
  "explanation_attempts": [
    {
      "task_type": "explanation",
      "provider_id": "google_gemini",
      "model_id": "gemini-3.5-flash-lite",
      "attempt_number": 1,
      "success": false,
      "failure_category": "QUOTA_RPD_EXHAUSTED",
      "failover_triggered": true
    },
    {
      "task_type": "explanation",
      "provider_id": "google_gemini",
      "model_id": "gemini-3.1-flash-lite",
      "attempt_number": 2,
      "success": true,
      "failover_triggered": false
    }
  ]
}
```

---

## 7. Evidence Grounding & Explanation Validation

`GeminiExplanationProvider` (`backend/app/ai/providers/gemini_explanation.py`):
- Receives private validated derivative bytes via `types.Part.from_bytes` — **never** exposes private SeaweedFS URLs.
- Enforces `response_mime_type="application/json"` with strict `response_json_schema` (`additionalProperties: False`) — zero regex parsing of unstructured text.
- Supplies each classifier outcome strictly under key `unverified_classifier_hypothesis` so the model evaluates visible evidence independently.
- Rejects malformed JSON, empty responses, blank narrative fields, missing/duplicate/unexpected `criterion_id`s, invalid `classification_consistency` enums, UUIDs in `evidence_refs`, and unknown `evidence_refs` fail-closed via `VisionInvalidResponseError`.
- Batches all applicable criteria from the submission photo into **one** model request to minimize quota burn.

---

## 8. Frontend Inspection UI (`AIScreeningPanel.tsx`)

- **Top-level status badges (colour + icon + text):** `Screening in progress`, `Screening incomplete`, `Classification completed`, `Explanation completed`, `Explanation partially completed`, `Explanation unavailable`, `All configured models temporarily unavailable`.
- **Per-finding presentation:** Human-readable criterion title, preserved classifier outcome badge, explicit **`Classifier / explanation disagreement`** warning for `CONTRADICTS_CLASSIFICATION` (*"This AI visual interpretation conflicts with the `<outcome>` classification..."*), **`Consistency assessment`** for `SUPPORTS_CLASSIFICATION` (*"Consistency is not independent verification."*) and `UNABLE_TO_VERIFY`, structured **AI visual interpretation**, **Why this may matter (interpretation)**, **Suggested inspection focus**, **Uncertainty / limitation**, explicit caveat (*"Important: This is an AI-generated interpretation, not confirmation of actual site conditions or the classifier's internal reasoning."*), and separate **`Criterion guide:`**.
- **Provider label fix:** `formatProviderDisplay` renders `Google Gemini Decision 2` only for decision models and `Google Gemini` for generative explanation models.
- **Progressive disclosure (`Technical details`):** Isolates classification & explanation provider/model/prompt version, latency, execution ID, token counts, raw scores/distributions, run history, and full **Model chain attempts** failover audit trail.
- **Preserved separation:** Advisory notice (`Advisory only — inspector verifies`), location verification, mandatory non-visual criteria (`Not checked by photo AI`), and `QUALITY_INSPECTOR`-only human decisions remain unchanged.

---

## 9. Privacy & Data Handling

- Original SeaweedFS evidence stays private; AI receives only EXIF-stripped validated derivatives in memory via `Part.from_bytes`.
- Opaque per-request references (`"img-1"`) are sent instead of DB UUIDs, object keys, GPS coordinates, contractor names, or user PII.
- All error messages pass through `sanitize_provider_error_message` / `_sanitize_gemini_error_text` (scrubbing Bearer tokens, JWTs, `?key=`, `x-goog-api-key`, `AIza...`, and base64 image URIs).
- Audit events record safe routing summaries only.

---

## 10. Verification Results (Offline/Mocked vs. Controlled Live Smoke Test)

### 10.1 Offline / Mocked Automated Verification
*Quota failover (`429`, RPM/TPM/RPD, `503`, `404`), billing restrictions, cross-project shared quota caps, and concurrency were verified offline via mocks — never by deliberately exhausting live quota.*

| Gate / Suite | Command | Result |
|---|---|---|
| Backend AI & inspection pytest (10 suites incl. cross-project shared quota scope & prompt v2 semantics) | `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_ai_03_routing_and_explanations.py backend/tests/test_ai_contracts.py backend/tests/test_ai_gemini_decision_provider.py backend/tests/test_ai_cloudflare_provider.py backend/tests/test_ai_orchestration_unit.py backend/tests/test_ai_inspection_api.py backend/tests/test_ai_config_and_migration.py backend/tests/test_ai_evidence_preparation.py backend/tests/test_ai_image_prep_and_context.py backend/tests/test_audit_trail_and_inspection_history.py -q` | **PASS** (`73 passed, 1 warning in 33.14s`) |
| Backend lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** (`All checks passed!`) |
| Backend type check | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** (`Success: no issues found in 150 source files`) |
| Alembic check & upgrade | `alembic -c backend/alembic.ini upgrade head` & `check` | **PASS** (`2d9ef637df79 (head)`, `No new upgrade operations detected.`) |
| Live DB integrity check | Read-only SQLAlchemy query via `resolve_database_url()` | **PASS** (`31` total `ai_findings`: `30` legacy rows with `routing_metadata_json IS NULL` + `1` AI-03 run `bf5b7aff-af6b-466d-b2c4-d65f3a75af07`; `work_packages.status = 'UNDER_INSPECTION'`; `human_decisions` = `10` total / `1` on WP `690d31fb-852c-48ef-84a9-913900dc12dd`; append-only `audit_events` intact) |
| Frontend typecheck | `npm run typecheck` | **PASS** |
| Frontend lint | `npm run lint` | **PASS** |
| Frontend regression tests (3 suites incl. exact persisted finding `bf5b7aff` regression test) | `npm test -- --run src/features/coordination/AIScreeningPanel.test.tsx src/features/coordination/P2PolishAndConsistency.test.tsx src/features/dashboard/DashboardWayfinding.test.tsx` | **PASS** (`3/3` files, `27 passed`) |
| Frontend production build | `npm run build` | **PASS** (`built in 1.05s`) |
| Container health & frontend HTTP | `docker compose up -d --build backend frontend`, `docker compose ps` + `http://localhost:5173/` | **PASS** (`infrapulse-backend`, `infrapulse-db`, `infrapulse-seaweedfs` healthy; `infrapulse-frontend` up, HTTP `200`) |
| Authenticated live browser walkthrough | Browser check on `/projects/d85161ca-1cb1-4c88-a729-3d62dfe021a2/work-packages/690d31fb-852c-48ef-84a9-913900dc12dd` | **NOT RUN (auth-gated)** — redirected to `http://localhost:5173/login`; no credentials provided/entered; covered instead by exact-payload Vitest regression test in `AIScreeningPanel.test.tsx` |

*Historical pre-closure baseline (prior to the prompt-v2 wording & `bf5b7aff` regression test additions): 72 backend tests passed and 26 frontend tests passed.*

### 10.2 Controlled Live Smoke Test (Real Free-Tier API Calls — Helium Disabled)
Executed once against existing authorized stored evidence inside `infrapulse-backend` using runtime `settings.model_copy(update={"AI_INSPECTION_ENABLED": True, "AI_EXPLANATIONS_ENABLED": True, "GEMINI_HELIUM_ENABLED": False, "AI_EXPLAIN_SATISFIED_CRITERIA": False})` (`.env` was **not** read or edited per `AGENTS.md`):

- **Evidence:** `46b6d8b6-c291-48f1-9cb4-a463f19ac010` (`07_trench_missing_protection.png`), Work Package `690d31fb-852c-48ef-84a9-913900dc12dd`, `UNDERGROUND_CABLE_INSTALLATION` / `WARNING_TAPE_LAYER`
- **Persisted `ai_findings` ID:** `bf5b7aff-af6b-466d-b2c4-d65f3a75af07` (`evaluation_sequence: 2`, `status: COMPLETED`, previous run #1 preserved intact)
- **Chain A Classifier:** `google_gemini` / **`gemini-decision-2`** (`gemini-decision-prompt-v3`), **`1615 ms`**, `1811` input tokens / `0` output tokens → **`VISIBLE_ISSUE`** (`confidence: 0.8835`, attempt 1 succeeded, no failover needed)
- **Chain B Explanation:** `google_gemini` / **`gemini-3.5-flash-lite`** (`gemini-explanation-prompt-v1`), **`3584 ms`**, `2022` total tokens (`usage_budget_snapshot`: `1/15 RPM`, `2022/250000 TPM`, `1/500 RPD`) → **`COMPLETED`**, **`SUPPORTS_CLASSIFICATION`**
- **Grounded Visual Observation:** *"An open excavation trench runs alongside a paved sidewalk and a roadway, with excavated soil piled high beside it. A pipe or conduit is visible running along the bottom of portions of the open trench, but no warning tape is visible above or along the conduit alignment in img-1."*
- **Reason Flagged:** *"The classifier returned VISIBLE_ISSUE because warning tape is not visible above the exposed conduit alignment in the open trench."*
- **Suggested Inspection Focus:** *"Verify on site whether warning tape is present in unexcavated sections or needs to be laid directly above the conduit run prior to final backfilling."*
- **Uncertainty / Limitation:** *"The angle and lighting only show parts of the open trench floor, and tape might be obscured or not yet installed."*
- **Human-Decision & Audit Integrity:** `work_packages.status` remained `UNDER_INSPECTION`; `human_decisions` count unchanged; append-only audit events recorded `AI_SCREENING_REQUESTED` and `AI_SCREENING_COMPLETED` (`explanation_status: "COMPLETED"`, `explanation_model_name: "gemini-3.5-flash-lite"`) under `QUALITY_INSPECTOR`.
- **Quota / API Errors:** None (`0` failures, `0` retries, `gemini-helium` never invoked).
- **Local `.env` Status Note:** Per `AGENTS.md` secrets discipline, `.env` was never read or edited. The running container already had `AI_INSPECTION_ENABLED=true`, `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, and `CLOUDFLARE_API_TOKEN` configured (verified by non-secret booleans only), while `AI_EXPLANATIONS_ENABLED` and `VISION_ENABLED` remain `false` in `.env` until toggled manually by the owner and restarted.

### 10.3 Final Closure Verification Notes

1. **Explanation Wording & Semantic Correction (`gemini-explanation-prompt-v2`):**
   - Historical live smoke-test run #2 (`bf5b7aff-af6b-466d-b2c4-d65f3a75af07`) remains **immutable** in PostgreSQL with `explanation_prompt_version = "gemini-explanation-prompt-v1"`, where `reason_flagged` phrased *"The classifier returned VISIBLE_ISSUE because..."* — risking conflating Chain B's interpretation with Chain A's internal reasoning.
   - `backend/app/ai/providers/gemini_explanation.py` was updated to **`gemini-explanation-prompt-v2`**: `_EXPLANATION_SYSTEM_INSTRUCTION` requires tentative observational language (`"appears to show"`), prohibits claiming classifier reasoning (`"NEVER write 'The classifier returned X because ...'"`), defines `reason_flagged` as the explanation model's own visual interpretation, clarifies `SUPPORTS_CLASSIFICATION` is NOT independent proof/verification, and keeps human verification mandatory.
   - `frontend/src/features/coordination/AIScreeningPanel.tsx` now labels generated narratives explicitly as **`AI visual interpretation:`** and **`Why this may matter (interpretation):`**, renders an explicit **`Consistency assessment:`** line noting *"Consistency is not independent verification."* for `SUPPORTS_CLASSIFICATION`, frames `CONTRADICTS_CLASSIFICATION` as a disagreement between AI visual interpretation and classification, and displays *"Important: This is an AI-generated interpretation, not confirmation of actual site conditions or the classifier's internal reasoning."* below every narrative (including immutable historical `v1` records).
2. **`VISION_ENABLED` Runtime Semantics (Verified by Code Search):**
   - Exact references across `backend/app` and `frontend/src`:
     - `backend/app/core/config.py:144` — `VISION_ENABLED: bool = False` (legacy local ONNX placeholder).
     - `backend/app/api/v1/routers/health.py:21,33` — echoes `vision_enabled=settings.VISION_ENABLED` on `GET /api/v1/health`.
   - Zero other runtime references exist. `VISION_ENABLED` is **NOT** required for Chain A (`AI_INSPECTION_ENABLED`), **NOT** required for Chain B (`AI_EXPLANATIONS_ENABLED`), and does **NOT** control image preprocessing or submission. The controlled live smoke test therefore validly exercised Chain A and Chain B with `VISION_ENABLED=false`.
3. **Operational Defaults Confirmed (`Settings(_env_file=None)`):**
   - `AI_INSPECTION_ENABLED: False`
   - `VISION_ENABLED: False`
   - `AI_EXPLANATIONS_ENABLED: False`
   - `GEMINI_HELIUM_ENABLED: False`
   - `AI_EXPLAIN_SATISFIED_CRITERIA: False`
   - `AI_CLASSIFIER_FALLBACK_ENABLED: True`
4. **No Additional Live API Calls Executed During Closure:** Existing finding `bf5b7aff-af6b-466d-b2c4-d65f3a75af07` and prior run #1 (`e32f63ec-d89f-423d-b1bf-2a3c8e5d8f4c`) were left untouched.

---

## 11. Model Availability, Billing & Remaining Risks

- **Live model availability not probed automatically:** Per safety & zero-cost policy, this implementation keeps `AI_EXPLANATIONS_ENABLED=false` and `GEMINI_HELIUM_ENABLED=false` and makes zero live network calls at startup or during offline tests. Before enabling `AI_EXPLANATIONS_ENABLED=true` in an environment, operators should verify project-level model access and free/paid tier quotas for each model ID in `GEMINI_EXPLANATION_MODEL_CHAIN` (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.8-flash`).
- **Helium billing gate:** `gemini-helium` is excluded unless `GEMINI_HELIUM_ENABLED=true` is explicitly set after verifying project access and acceptable billing.
- **Process-local circuit state:** In multi-worker deployments, cooldown windows and conservative local budgets are per-worker.
- **Disposable migration round-trip:** `upgrade head` and `check` passed on `infrapulse`; full `upgrade → downgrade → upgrade` round-trip was **NOT RUN** on `infrapulse_migration_test` in this turn (keep dev DB forward-only per `AGENTS.md`).
- **Full non-AI frontend/backend suites:** Final targeted AI/inspection/audit/dashboard suites passed (`73` backend tests across 10 files; `27` frontend tests across 3 files, including `13` in `AIScreeningPanel.test.tsx`). The entire unrelated backend/frontend regression suite was not re-run during AI-03 closure.
- **Authenticated browser walkthrough:** **NOT RUN** during closure because navigating to `/projects/d85161ca-1cb1-4c88-a729-3d62dfe021a2/work-packages/690d31fb-852c-48ef-84a9-913900dc12dd` redirected to `http://localhost:5173/login` and no credentials were supplied in context (never guessed or bypassed). Rendering of the exact persisted finding `bf5b7aff-af6b-466d-b2c4-d65f3a75af07` was verified via Vitest regression test instead.

---

## 12. Inspector-Focused AI UX Simplification, Prompt v3 & Location Separation

### 12.1 Changes Implemented
- **Prompt v3 accuracy & brevity (`backend/app/ai/providers/gemini_explanation.py`):**
  - Bumped `GEMINI_EXPLANATION_PROMPT_VERSION` from `gemini-explanation-prompt-v2` to **`gemini-explanation-prompt-v3`**.
  - Added explicit anti-overinterpretation rules: never describe damaged/cracked asphalt as `"unpaved"`; never infer sub-base condition, structural integrity, compaction pass/fail, thickness, or strength from surface photos; never treat out-of-frame safety features as absent (distinguish `"not visible in frame"`, `"appears missing"`, and `"confirmed absent"`).
  - Added concise length targets: `visual_observation` (1 sentence, 15–25 words), `reason_flagged` (under 20 words), `suggested_inspection_focus` (under 20 words), `uncertainty_or_limitation` (under 20 words), preserving safety qualifications and uncertainty.
  - Retained classifier/explanation non-attribution rules (`NEVER write 'The classifier returned X because ...'`) and `SUPPORTS_CLASSIFICATION` non-verification semantics.
- **Compact `AI Visual Screening` panel (`frontend/src/features/coordination/AIScreeningPanel.tsx`):**
  - Header updated to **`AI VISUAL SCREENING`** with a single panel-level advisory disclaimer (*"AI findings are advisory. Verify the original evidence before making an inspection decision."*) — removing repetitive per-criterion boilerplate.
  - Summary badge now includes total checked count (e.g., `1 potential issue · 2 criteria checked`, `No visible issues detected · 1 criterion checked`).
  - Standardized inspector-facing outcome labels:
    - `VISIBLY_SATISFIED` → `No visible issue detected`
    - `VISIBLE_ISSUE` → `Potential issue detected`
    - `INCONCLUSIVE` → `Unable to determine`
    - `INSUFFICIENT_EVIDENCE` → `Insufficient visual evidence`
  - **Default card view:** Criterion title, status badge, 1 concise observation (or clean `No visible issue detected.` for satisfied / `SKIPPED_SATISFIED` items with zero misleading failure messages), optional `Suggested check:` line, and crisp inline `Disagreement:` alert for `CONTRADICTS_CLASSIFICATION`.
  - **Progressive disclosure (`Details` per card + `Technical details` per panel):** Preserves `Why this may matter`, `Additional interpretation`, `Consistency assessment`, `Uncertainty / limitation`, `Criterion guide`, photo/ref provenance, explanation model attribution, raw criterion IDs, uncalibrated provider scores, routing attempts, run history, and `Re-screen photo`.
- **Dedicated `LOCATION & GEOFENCE VERIFICATION` section (`frontend/src/features/coordination/HumanInspectionPanel.tsx`):**
  - Placed explicitly between `AI VISUAL SCREENING` and `HUMAN INSPECTION DECISION` with badge **`Separate from AI`**.
  - Maps real backend `location` / `geofence` fields truthfully to `Location not provided`, `Verification pending`, `Within assigned zone`, `Outside assigned zone`, `Location accuracy insufficient`, `Near zone boundary`, or `Unable to verify location` — never combining AI visual results with location verification or inventing GPS values.
  - Preserves upload-time self-reported metadata disclaimer (EXIF-stripped image bytes stored separately from device location).
- **Manual verification preserved (`ADDITIONAL VERIFICATION REQUIRED`):**
  - Clear heading (`Not checked by photo AI`), required supporting document/record description, and **`Not checked`** status badge so AI never satisfies non-visual engineering checks.
- **Chain B default model order update:** Default `GEMINI_EXPLANATION_MODEL_CHAIN` changed to `gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite` in `config.py`, `docker-compose.yml`, and `.env.example` (note: local `.env` overrides defaults when explicitly set).

### 12.2 Verification Results (Actual Run)
| Check | Status | Output |
|---|---|---|
| Backend AI/inspection pytest (10 suites incl. `prompt v3` rules) | **PASS** | `73 passed, 1 warning in 36.34s` |
| Backend `ruff check backend` | **PASS** | `All checks passed!` |
| Backend `mypy backend/app` | **PASS** | `Success: no issues found in 150 source files` |
| Frontend `typecheck` & `lint` | **PASS** | Exit code `0` |
| Frontend Vitest (`AIScreeningPanel`, `EvidenceLocationPersistence`, `P2PolishAndConsistency`, `DashboardWayfinding`) | **PASS** | `34/34` total (`15` in `AIScreeningPanel`, `5` in `EvidenceLocationPersistence`, `7` in `P2PolishAndConsistency`, `7` in `DashboardWayfinding`) |
| Frontend `build` | **PASS** | `built in 793ms` |
| Docker rebuild (`backend` + `frontend`) | **PASS** | `infrapulse-backend` healthy, `infrapulse-frontend` started |
| Authenticated live browser screenshots (5 views) | **NOT RUN (auth-gated)** | Earlier browser check on `/projects/.../work-packages/690d31fb-852c-48ef-84a9-913900dc12dd` redirected to `/login`; no credentials provided in context (never guessed/bypassed). Covered by automated Vitest regression tests (`AIScreeningPanel.test.tsx`, `EvidenceLocationPersistence.test.tsx`). |
