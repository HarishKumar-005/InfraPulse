# AI-01.11 — Gemini Decision 2 Adapter & Dual-Provider A/B Evaluation Report

**Project:** InfraPulse  
**Phase / Milestone:** `AI-01.11 — Gemini Decision 2 Provider Adapter & Dual-Provider A/B Evaluation`  
**Branch:** `v4.0`  
**Evaluation Timestamp (UTC):** `2026-12-16T18:22:10+00:00`  
**Criteria Policy Version:** `2026-12-v2`  
**Production Operational Flags Preserved:** `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`, `AI_PROVIDER=cloudflare`  

---

## 1. Executive Summary

AI-01.11 integrated Google's `gemini-decision-2` model through the official Google AI Studio Developer Decisions API (`v1beta`, `google-genai==3.11.0`, `client.aio.decisions.create`) as a second provider (`GeminiDecisionProvider`) behind InfraPulse's existing provider-independent `VisionProvider` protocol, while preserving `@cf/cloudflare/clef-flash` (`CloudflareClefProvider`) as the default provider and keeping autonomous AI disabled (`AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`).

A controlled, shared-derivative A/B evaluation was executed across all **15 eligible synthetic images** (**41 visual checks** under `2026-12-v2`) with bounded live concurrency (`max_concurrency=2`) and a hard call cap of **15 Gemini + 15 Cloudflare = 30 attempts**:

- **Operational Reliability:** Both `gemini-decision-2` (`google_gemini`) and `@cf/cloudflare/clef-flash` (`cloudflare_workers_ai`) achieved **15/15 successful live requests (0% failure rate, 0 malformed responses, 0 retries)**.
- **Alignment with Provisional `2026-12-v2` Labels:** `gemini-decision-2` matched **33/41 (80.49%)** provisional reference checks (`1/27` / `3.70%` false-satisfactory rate, `7/26` / `26.92%` false-issue rate, `8/11` / `72.73%` `INSUFFICIENT_EVIDENCE` hit rate) versus **29/41 (70.73%)** for `@cf/cloudflare/clef-flash` (`2/27` / `7.41%` false-satisfactory rate, `5/26` / `19.23%` false-issue rate, `6/11` / `54.55%` `INSUFFICIENT_EVIDENCE` hit rate).
- **Inter-Model Agreement:** Both models selected the same outcome on **31/41 (75.61%)** visual checks.
- **Latency & Usage (`n=15` requests):** `gemini-decision-2` measured **1639.0 ms median / 2118.5 ms p95** (`31,629` input tokens, `$0.003163` paid-tier equivalent / `$0.00` Free Tier), compared to **1261.0 ms median / 1711.7 ms p95** (`32,795` input tokens reported, `$0.001246` paid-tier equivalent) for `@cf/cloudflare/clef-flash`.
- **Mandatory Epistemic Caveat:** All 41 visual checks carry `PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER` status with **0 civil-engineer-verified labels** (`n=15` synthetic images). Neither production accuracy nor statistical significance is claimed, and no automated QA threshold is enabled.

---

## 2. Preserved Architecture & Protocol Boundaries

AI-01.11 extends the existing provider boundary (`backend/app/ai/providers/base.py`) without altering `HumanInspectionService`, `EvidenceService`, `ai_findings` database persistence semantics, or human QA inspector authority:

- **Shared Protocol:** `GeminiDecisionProvider` implements `VisionProvider` (`provider_id`, `model_id`, `async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult`).
- **Existing Providers Intact:** `CloudflareClefProvider` remains unaltered and remains the default configured provider (`AI_PROVIDER="cloudflare"`).
- **Provider Isolation:** Core orchestration (`AIInspectionService`) and API routers depend solely on `VisionProvider`; Gemini contains zero database, SeaweedFS, or human inspection logic.
- **Strict Non-Autonomous Guardrails:** `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false` remain enforced by default, and neither confidence scores nor outcome probabilities trigger automatic approvals, payments, or rework directives.

---

## 3. Dependency, Configuration & Secret Management

### 3.1 SDK Pinning
- `backend/requirements.in` added `google-genai>=3.2.0`.
- Compiled via `pip-tools` into `backend/requirements.txt` resolving **`google-genai==3.11.0`** alongside `httpx2==2.18.1` and `google-auth==2.63.7`.
- Rebuilt into the `infrapulse-backend` Docker image cleanly (`docker compose up -d --build backend`).

### 3.2 Canonical Environment Settings (`backend/app/core/config.py`)
- `AI_PROVIDER: Literal["cloudflare", "gemini"] = "cloudflare"` (default preserved).
- `GEMINI_API_KEY: SecretStr | None = None` (single canonical AI Studio credential; no `GEMINI_DECISIONS_API`, `GEMINI_BASE_URL`, or `GEMINI_ENDPOINT` settings).
- `GEMINI_MODEL: str = "gemini-decision-2"`.
- `AI_INSPECTION_ENABLED: bool = False` and `VISION_ENABLED: bool = False`.
- `SettingsConfigDict(..., hide_input_in_errors=True)` prevents secret values from appearing in Pydantic `ValidationError` summaries.
- `model_post_init` enforces fail-closed validation **only** when `AI_INSPECTION_ENABLED=True`: populating `GEMINI_API_KEY` alone never enables AI screening, and missing `GEMINI_API_KEY` only fails when Gemini is actively selected (`AI_PROVIDER="gemini"`) or explicitly invoked.

### 3.3 Template & Container Wiring
- `.env.example`: Replaced a pre-existing stray `GEMINI_DECISIONS_API=xyz` line with empty `GEMINI_API_KEY=` and `GEMINI_MODEL=gemini-decision-2`.
- `docker-compose.yml`: Passed `GEMINI_API_KEY: ${GEMINI_API_KEY:-}` and `GEMINI_MODEL: ${GEMINI_MODEL:-gemini-decision-2}` to `backend` environment only.

---

## 4. `GeminiDecisionProvider` Design & SDK Behavior (`backend/app/ai/providers/gemini_decision.py`)

### 4.1 Verified Google AI Studio Decisions API Integration
- **Constructor:** `genai.Client(api_key=cleaned_key, http_options=HttpOptions(api_version="v1beta", retry_options=HttpRetryOptions(attempts=1)))` using Google AI Studio API-key authentication (no Vertex/Enterprise auth, no `generateContent`, no `streamGenerateContent`, no Interactions endpoint).
- **Async Operation:** `await client.aio.decisions.create(model=self._model_id, input=input_blocks, questions=questions)` using `model="gemini-decision-2"`.
- **Internal SDK Retry De-duplication:** `HttpRetryOptions(attempts=1)` disables the SDK's built-in 4-attempt HTTP retry wrapper so retry bounds remain strictly controlled by `GeminiDecisionProvider` (`max_retries`, `Retry-After` cap, no retry on permanent 400/401/403 errors).
- **Constants:**
  - `GEMINI_PROVIDER_ID = "google_gemini"`
  - `DEFAULT_GEMINI_DECISION_MODEL_ID = "gemini-decision-2"`
  - `GEMINI_API_VERSION = "v1beta"`
  - `GEMINI_PROMPT_VERSION = "gemini-decision-prompt-v2"`
  - `PROBABILITY_SUM_TOLERANCE = 0.02`

### 4.2 Request Mapping & Privacy Minimization
- **Shared Multimodal Input:** One sanitized context block (built from `policy_version`, `activity_code`/`name`, `requirement_code`/`label`/`description`, `photo_guidance`, and image count, plus non-inference scope note) followed by base64 inline image blocks `{"type": "image", "data": encoded, "mime_type": image.content_type.value}`.
- **Image Validation:** Validates declared MIME (`image/jpeg`, `image/png`) against actual decoded PIL container format (`JPEG`/`MPO`, `PNG`), byte cap (`10 MiB`), and pixel cap (`40,000,000` pixels).
- **Strict Non-Leakage:** Never sends original unverified evidence, SeaweedFS keys, presigned URLs, GPS coordinates, contractor/user names, project addresses, database primary keys, or API credentials.
- **Per-Image Criterion Batching & Safe Keys:** All visual criteria in a `VisionInspectionRequest` are batched into a single `decisions.create` request using deterministic keys `criterion_001`, `criterion_002`, ... matching `^[A-Za-z0-9_-]{1,64}$`, mapped internally back to original domain `criterion_id` values.
- **Outcome Vocabulary:** Uses Gemini `choice` questions mapping each criterion's permitted visual outcomes (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`), excluding `NOT_VISUALLY_VERIFIABLE` (and rejecting requests that attempt to pass it). Optional binary `noul` (`use_noul_for_binary=True`) and `score` parsers are implemented and unit-tested, while categorical `choice` remains the canonical construction rubric mapping.

### 4.3 SDK Response Parsing & Error Handling
- **Full `[0.0, 1.0]` Range:** Preserves full Decision 2 probability distributions (`[0.0, 1.0]`, unlike legacy Decision 1 `[0.01, 0.99]`), rejects `bool`, `NaN`, and `Inf` numerics, verifies probability sum within `0.02`, checks confidence bounds `[0.0, 1.0]`, verifies complete 1-to-1 criterion coverage (rejecting missing, duplicate, unknown keys, or prompt-feedback blocks), and runs `result.validate_against_request(request)`.
- **Dual Exception Mapping (`_gaos` + `google.genai.errors`):** Handles both `google.genai._interactions_errors.*` (raised directly by `client.aio.decisions.create` in `google-genai==3.11.0`) and `google.genai.errors.*` / `httpx` / `httpx2` exceptions, mapping 400 -> `VisionInvalidRequestError`, 401 -> `VisionAuthenticationError`, 403 -> `VisionPermissionError`, 429 -> `VisionRateLimitError`, 5xx -> `VisionTemporaryUpstreamError`, timeouts/connect failures -> `VisionTimeoutError`/`VisionProviderUnavailableError`, and schema errors -> `VisionInvalidResponseError`.
- **Credential & Payload Scrubbing:** Strips `?key=...`, `x-goog-api-key=...`, and `AIza...` substrings from error/log messages before sanitization.

### 4.4 Shared Async Lifespan & Factory Integration
- `backend/app/main.py` initializes one reusable `gemini_client` via `build_gemini_sdk_client(...)` during FastAPI `lifespan` when `GEMINI_API_KEY` is configured (making zero network calls at startup), and awaits `gemini_client.aio.aclose()` on shutdown cleanly alongside `http_client.aclose()`.
- `backend/app/ai/providers/factory.py` (`build_vision_provider`) maps `"cloudflare" -> CloudflareClefProvider` and `"gemini" -> GeminiDecisionProvider`, failing closed on unsupported provider names or missing shared client/credentials without falling back across providers.
- `backend/app/api/v1/dependencies.py`, `backend/app/api/v1/routers/ai_inspection.py`, and `backend/app/ai/services/inspection_service.py` pass `gemini_client` via existing dependency injection.

---

## 5. Dataset Audit & Fair Evaluation Protocol (`AI-01.11`)

- **Script:** `backend/scripts/ai_01_11_dual_provider_evaluation.py` (instantiates `CloudflareClefProvider` and `GeminiDecisionProvider` explicitly without mutating app defaults).
- **Authoritative Dataset (`15` synthetic images, `41` checks):**
  - `ROAD_CUTTING`: 5 images (`IMG-006`–`IMG-010`, 4 checks each = 20 checks)
  - `ROAD_RESTORATION`: 5 images (`IMG-001`–`IMG-005`, 3 checks each = 15 checks)
  - `UNDERGROUND_CABLE_INSTALLATION`: 5 images (`IMG-011`–`IMG-015`, 6 checks total)
- **Strict Exclusions Enforced:** Excluded staging/duplicate files (`01_Road_Restoration/wide_angle_view.png`, `Sample/01_road_complete.png`, `Sample/before_restoration.png`, `Sample/wide_angle_view.png`) and excluded all private/real-world `AI-01-8-Pilot-Images/` from Gemini Free Tier transmission.
- **Integrity Verification:** `all_source_sha256_verified = true`, `all_exif_gps_tags_zero = true` (`EXIF` stripped via AI-01.4 `EvidenceInspectionPreparer`).
- **Controlled Fairness:** Both providers received byte-identical AI-01.4 image derivatives (`derivative_sha256`), equivalent sanitized activity/requirement context, and identical `2026-12-v2` visual criterion descriptions, under `MAX_CONCURRENCY = 2` and `max_retries = 0`.
- **Saved Evaluation Artifacts (`docs/ai/AI-01-11-RESULTS/`):**
  - `benchmark_summary.json`
  - `dual_provider_comparison.csv`
  - `outcome_distributions.json`
  - `evaluation_metadata.json`
  - `gemini_raw_predictions.json`
  - `clef_raw_predictions.json`

---

## 6. Dual-Provider Live A/B Results (`2026-12-v2`)

### 6.1 Summary Metrics (`n = 15` images, `41` visual checks)

| Metric | `gemini-decision-2` (`google_gemini`) | `@cf/cloudflare/clef-flash` (`cloudflare_workers_ai`) |
|---|---|---|
| Live Attempts / Succeeded / Failed | `15` / `15` / `0` (`0.0%` failure) | `15` / `15` / `0` (`0.0%` failure) |
| Completed Criterion Checks | `41` | `41` |
| Match vs Provisional `v2` Labels | **`33 / 41` (`80.49%`)** | `29 / 41` (`70.73%`) |
| `ROAD_CUTTING` Matches | **`17 / 20` (`85.00%`)** | `15 / 20` (`75.00%`) |
| `ROAD_RESTORATION` Matches | **`11 / 15` (`73.33%`)** | `9 / 15` (`60.00%`) |
| `UNDERGROUND_CABLE_INSTALLATION` Matches | `5 / 6` (`83.33%`) | `5 / 6` (`83.33%`) |
| False Satisfactory (`pred VISIBLY_SATISFIED` when ref != `VISIBLY_SATISFIED`, `n=27`) | **`1 / 27` (`3.70%`)** | `2 / 27` (`7.41%`) |
| False Issue (`pred VISIBLE_ISSUE` when ref != `VISIBLE_ISSUE`, `n=26`) | `7 / 26` (`26.92%`) | **`5 / 26` (`19.23%`)** |
| `INSUFFICIENT_EVIDENCE` Hit Rate (`n=11`) | **`8 / 11` (`72.73%`)** | `6 / 11` (`54.55%`) |
| `INCONCLUSIVE` Predictions | `0` | `3` |
| Inter-Model Agreement | **`31 / 41` (`75.61%`)** | **`31 / 41` (`75.61%`)** |
| Latency Median / p95 (`n=15` requests) | `1639.0 ms` / `2118.5 ms` | **`1261.0 ms` / `1711.7 ms`** |
| Token Usage (Input / Output) | `31,629` / `0` | `32,795` / `0` |
| Est. Paid-Tier API Cost (`n=15` images) | `$0.003163` (`$0.10/1M` input; Free Tier `$0`) | **`$0.001246`** (`$0.038/1M` input) |

### 6.2 Outcome & Confidence Distributions

- **Provisional `v2` Reference Distribution (`41` checks):** `VISIBLY_SATISFIED: 14`, `VISIBLE_ISSUE: 15`, `INSUFFICIENT_EVIDENCE: 11`, `INCONCLUSIVE: 1`.
- **Gemini Outcome Distribution:** `VISIBLY_SATISFIED: 11`, `VISIBLE_ISSUE: 22`, `INSUFFICIENT_EVIDENCE: 8`, `INCONCLUSIVE: 0`.
- **Cloudflare Clef Outcome Distribution:** `VISIBLY_SATISFIED: 12`, `VISIBLE_ISSUE: 17`, `INSUFFICIENT_EVIDENCE: 9`, `INCONCLUSIVE: 3`.
- **Confidence Scale Divergence (Why No Shared Threshold Can Be Used):**
  - `gemini-decision-2` confidence (`n=41`): `mean=0.8957`, `median=0.9570`, `min=0.4875`, `max=0.9947` (`mean INCONCLUSIVE prob = 0.0300`, `max = 0.1050`).
  - `@cf/cloudflare/clef-flash` confidence (`n=41`): `mean=0.3517`, `median=0.3090`, `min=0.0146`, `max=0.8021` (`mean INCONCLUSIVE prob = 0.1436`, `max = 0.3170`).
  - Gemini assigns high confidence (`~0.88–0.99`) even on items where it disagrees with provisional labels (e.g., `IMG-002 / JOINTS_AND_FLUSHNESS`: `0.8883`, `IMG-008 / WARNING_SIGNAGE`: `0.8830`, `IMG-012 / CONDUIT_ARRANGEMENT`: `0.9637`), confirming confidence is model-specific and uncalibrated for autonomous decisions.

### 6.3 Confusion Matrices & Inter-Model Disagreement Analysis

- **Gemini vs Provisional `2026-12-v2`:**
  - `VISIBLE_ISSUE` (`15`): `15/15` predicted `VISIBLE_ISSUE` (`0` missed defects).
  - `VISIBLY_SATISFIED` (`14`): `10` predicted `VISIBLY_SATISFIED`, `4` flagged `VISIBLE_ISSUE`.
  - `INSUFFICIENT_EVIDENCE` (`11`): `8` predicted `INSUFFICIENT_EVIDENCE`, `3` flagged `VISIBLE_ISSUE`, **`0` falsely approved as `VISIBLY_SATISFIED`**.
  - `INCONCLUSIVE` (`1`): `1` predicted `VISIBLY_SATISFIED` (`IMG-006 / SPOIL_SETBACK`, Gemini's sole false satisfactory).
- **Cloudflare Clef vs Provisional `2026-12-v2`:**
  - `VISIBLE_ISSUE` (`15`): `12` predicted `VISIBLE_ISSUE`, `3` predicted `INSUFFICIENT_EVIDENCE`.
  - `VISIBLY_SATISFIED` (`14`): `10` predicted `VISIBLY_SATISFIED`, `3` predicted `VISIBLE_ISSUE`, `1` predicted `INCONCLUSIVE`.
  - `INSUFFICIENT_EVIDENCE` (`11`): `6` predicted `INSUFFICIENT_EVIDENCE`, `2` predicted `VISIBLE_ISSUE`, **`2` falsely marked `VISIBLY_SATISFIED`** (`IMG-001 / JOINTS_AND_FLUSHNESS`, `IMG-004 / PAVEMENT_INTEGRITY`), `1` predicted `INCONCLUSIVE`.
  - `INCONCLUSIVE` (`1`): `1` predicted `INCONCLUSIVE`.
- **10 Inter-Model Disagreements (`models_agree = False`):**
  1. `IMG-001 / JOINTS_AND_FLUSHNESS` (ref `INSUFFICIENT_EVIDENCE`): **Gemini `INSUFFICIENT_EVIDENCE` (0.7090)** vs Clef `VISIBLY_SATISFIED` (0.0752).
  2. `IMG-003 / JOINTS_AND_FLUSHNESS` (ref `INSUFFICIENT_EVIDENCE`): **Gemini `INSUFFICIENT_EVIDENCE` (0.4875)** vs Clef `VISIBLE_ISSUE` (0.0730).
  3. `IMG-004 / PAVEMENT_INTEGRITY` (ref `INSUFFICIENT_EVIDENCE`): Gemini `VISIBLE_ISSUE` (0.7466) vs Clef `VISIBLY_SATISFIED` (0.1179).
  4. `IMG-006 / SPOIL_SETBACK` (ref `INCONCLUSIVE`): Gemini `VISIBLY_SATISFIED` (0.6786) vs **Clef `INCONCLUSIVE` (0.0153)**.
  5. `IMG-007 / WARNING_SIGNAGE` (ref `VISIBLE_ISSUE`): **Gemini `VISIBLE_ISSUE` (0.9570)** vs Clef `INSUFFICIENT_EVIDENCE` (0.3367).
  6. `IMG-008 / SPOIL_SETBACK` (ref `VISIBLY_SATISFIED`): **Gemini `VISIBLY_SATISFIED` (0.5718)** vs Clef `INCONCLUSIVE` (0.0207).
  7. `IMG-008 / WARNING_SIGNAGE` (ref `VISIBLY_SATISFIED`): Gemini `VISIBLE_ISSUE` (0.8830) vs **Clef `VISIBLY_SATISFIED` (0.0552)**.
  8. `IMG-009 / BARRIERS_AND_CONES` (ref `VISIBLE_ISSUE`): **Gemini `VISIBLE_ISSUE` (0.9458)** vs Clef `INSUFFICIENT_EVIDENCE` (0.0292).
  9. `IMG-009 / WARNING_SIGNAGE` (ref `VISIBLE_ISSUE`): **Gemini `VISIBLE_ISSUE` (0.9383)** vs Clef `INSUFFICIENT_EVIDENCE` (0.0376).
  10. `IMG-010 / SPOIL_SETBACK` (ref `INSUFFICIENT_EVIDENCE`): Gemini `VISIBLE_ISSUE` (0.8058) vs Clef `INCONCLUSIVE` (0.0146).

---

## 7. Test Coverage & Quality Gate Verification

All quality gates ran after the final code edit (`ai_01_11_dual_provider_evaluation.py` line-wrap cleanup):

- **Backend Static & Schema Checks:**
  - `backend/.venv/Scripts/python.exe -m py_compile backend/scripts/ai_01_11_dual_provider_evaluation.py` -> **PASS**
  - `backend/.venv/Scripts/python.exe -m ruff check backend` -> **PASS** (`All checks passed!`)
  - `backend/.venv/Scripts/python.exe -m mypy backend/app` -> **PASS** (`Success: no issues found in 141 source files`)
  - `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check` -> **PASS** (`No new upgrade operations detected.`)
- **Backend Automated Tests (`--noconftest` offline & full suite):**
  - `backend/tests/test_ai_gemini_decision_provider.py` -> **6 passed** (`test_sdk_client_construction_no_network_and_lifespan_cleanup`, `test_provider_factory_selection_and_fail_closed_behavior`, `test_request_mapping_batching_mime_question_keys_and_no_sensitive_leakage`, `test_request_validation_rejects_bad_images_and_nonvisual_criteria`, `test_response_parsing_full_probability_range_noul_score_and_malformed_cases`, `test_sdk_error_mapping_bounded_retries_sanitization_and_cancellation`).
  - AI unit & regression suites (`test_ai_config_and_migration.py`, `test_ai_contracts.py`, `test_ai_cloudflare_provider.py`, `test_ai_image_prep_and_context.py`, `test_ai_orchestration_unit.py`) -> **43 passed**.
  - Full backend suite (`backend/.venv/Scripts/python.exe -m pytest backend/tests -q`) -> **197 passed, 1 warning in 167.01s** (pre-existing Alembic `path_separator` deprecation warning).
- **Frontend Verification:**
  - `npm --prefix frontend run typecheck` -> **PASS**
  - `npm --prefix frontend run lint` -> **PASS**
  - `npm --prefix frontend test -- --run` -> **PASS** (**39 test files, 181 tests passed**, including 7 tests in `src/features/coordination/AIScreeningPanel.test.tsx`)
  - `npm --prefix frontend run build` -> **PASS** (`✓ built in 665ms`)
- **Container & Health Check:**
  - `docker compose up -d --build backend`, `docker compose config -q`, `docker compose ps` -> **PASS** (`infrapulse-backend`, `infrapulse-db`, `infrapulse-seaweedfs` healthy; `infrapulse-frontend` up).
  - `GET http://localhost:8000/api/v1/health` -> **200 OK** (`{"status":"ok","service":"InfraPulse API","environment":"development","vision_enabled":false}`).

---

## 8. AI-01.11 Changed & Created Artifacts

*(Note: Pre-existing uncommitted frontend UX refinement changes already present on branch `v4.0` were preserved without modification, except for the targeted `AIScreeningPanel.test.tsx` multi-provider test addition.)*

- **Created:**
  - `backend/app/ai/providers/gemini_decision.py`
  - `backend/tests/test_ai_gemini_decision_provider.py`
  - `backend/scripts/ai_01_11_dual_provider_evaluation.py`
  - `docs/ai/AI-01-11-RESULTS/benchmark_summary.json`
  - `docs/ai/AI-01-11-RESULTS/dual_provider_comparison.csv`
  - `docs/ai/AI-01-11-RESULTS/outcome_distributions.json`
  - `docs/ai/AI-01-11-RESULTS/evaluation_metadata.json`
  - `docs/ai/AI-01-11-RESULTS/gemini_raw_predictions.json`
  - `docs/ai/AI-01-11-RESULTS/clef_raw_predictions.json`
  - `docs/ai/AI-01-11-GEMINI-DECISION-2-ADAPTER-AND-DUAL-PROVIDER-EVALUATION-REPORT.md`
- **Modified:**
  - `backend/requirements.in`, `backend/requirements.txt`
  - `.env.example`, `docker-compose.yml`
  - `backend/app/core/config.py`, `backend/app/main.py`
  - `backend/app/ai/providers/factory.py`, `backend/app/ai/services/inspection_service.py`
  - `backend/app/api/v1/dependencies.py`, `backend/app/api/v1/routers/ai_inspection.py`
  - `backend/tests/test_ai_config_and_migration.py`, `backend/tests/test_ai_orchestration_unit.py`
  - `frontend/src/features/coordination/AIScreeningPanel.test.tsx`

---

## 9. Limitations & Next Engineering Recommendations

1. **Provisional Ground Truth:** Because `civil_engineer_verified_count == 0`, the `80.49%` vs `70.73%` comparison measures agreement with provisional visual screening labels, not certified civil-engineering accuracy. Obtain licensed civil-engineer review of the 41 `2026-12-v2` checks before using metrics for release gating.
2. **Gemini Binary & Over-flagging Behavior (`0` `INCONCLUSIVE`, `26.92%` False-Issue Rate):** `gemini-decision-2` avoided every false approval on defective/insufficient views except `IMG-006 / SPOIL_SETBACK`, but flagged `4/14` provisionally satisfied checks and `3/11` insufficient checks as `VISIBLE_ISSUE`. Calibration and prompt/criteria tuning should be checked once civil-engineer ground truth is recorded.
3. **Free-Tier Data Retention Constraint:** While Free Tier is active on Google AI Studio, keep `AI_INSPECTION_ENABLED=false` and never transmit real-world contractor or identifiable worker images (such as `AI-01-8-Pilot-Images/` or production `infrapulse-evidence` objects) unless covered by an approved paid/zero-retention billing agreement.
4. **Recommended Operational Posture:** Keep `AI_PROVIDER=cloudflare` and `AI_INSPECTION_ENABLED=false` in development defaults; retain `GeminiDecisionProvider` as a verified candidate provider (`gemini-decision-2`) ready for paid-tier controlled pilot comparison once civil-engineer labels and billing/retention approval are complete.
