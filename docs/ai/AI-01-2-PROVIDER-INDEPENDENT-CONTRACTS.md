# AI-01.2: Provider-Independent AI Inspection Contracts & Domain Foundation

**Phase / Task:** AI-01.2 — Provider-Independent AI Inspection Contracts & Domain Foundation  
**Branch:** `v4.0`  
**Date:** 2026-12-10  
**Status:** Implemented (Offline Domain & Contract Foundation; No Provider HTTP Adapter Yet)

---

## 1. Overview & Purpose

AI-01.2 establishes the pure, provider-independent domain vocabulary, infrastructure inspection criteria catalog, normalized request/response contracts, asynchronous `VisionProvider` protocol, and sanitized exception hierarchy under `backend/app/ai/`.

This layer contains **zero** Cloudflare, HTTP client, SQLAlchemy, FastAPI, or repository dependencies, enabling future vision providers (starting with Cloudflare Workers AI `@cf/cloudflare/clef-flash`, or alternatives such as Gemini) to be plugged in via adapter implementation without changing InfraPulse's core QA or domain logic.

---

## 2. Implemented Files

| File | Responsibility |
|---|---|
| [backend/app/ai/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/__init__.py) | Package root for provider-independent AI inspection domain and contracts |
| [backend/app/ai/domain/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/__init__.py) | Public domain exports |
| [vocabulary.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/vocabulary.py) | Execution lifecycle (`AIExecutionStatus`), visual outcomes (`VisualAssessmentOutcome`), verification methods (`VerificationMethod`), evidence kinds, and media MIME types |
| [criteria.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/criteria.py) | `InspectionCriterion`, `CriterionResolutionResult`, and extensible `InspectionCriterionCatalog` mapped to seeded `ActivityType` / `EvidenceRequirement` codes |
| [policy.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/policy.py) | `AdvisoryPolicyMetadata`, `AdvisoryPolicyDecision`, visual-only filtering, and outcome-permission validation |
| [backend/app/ai/providers/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/__init__.py) | Public provider contract and error exports |
| [base.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/base.py) | `ImageInput`, `InspectionCriterionRequest`, `VisionInspectionRequest`, `CriterionFinding`, `ProviderUsageMetadata`, `VisionInspectionResult`, and `VisionProvider` Protocol |
| [errors.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/errors.py) | Sanitized `VisionProviderError` hierarchy and `sanitize_provider_error_message` |
| [test_ai_contracts.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_ai_contracts.py) | 11 offline unit tests covering vocabulary, criteria, contracts, redaction, fake provider conformance, errors, and import boundaries |

No existing backend, frontend, migration, dependency, or `.env` files were modified. `VISION_ENABLED` remains `false`.

---

## 3. Domain Vocabulary

Defined in [vocabulary.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/vocabulary.py):

- **Execution Lifecycle (`AIExecutionStatus`):** `PENDING`, `COMPLETED`, `FAILED`. Tracks screening execution only—never inspection verdicts or QA acceptance.
- **Visual Assessment Outcomes (`VisualAssessmentOutcome`):**
  - `VISIBLY_SATISFIED` — Available visual evidence supports the criterion.
  - `VISIBLE_ISSUE` — A visible concern or potential defect was identified.
  - `INCONCLUSIVE` — The assessment cannot confidently determine the result.
  - `INSUFFICIENT_EVIDENCE` — Required visual evidence is missing or inadequate.
  - `NOT_VISUALLY_VERIFIABLE` — The criterion requires non-visual verification.
  - Explicitly excludes `APPROVED`, `REJECTED`, `ACCEPTED`, `REWORK_REQUIRED`, or payment-release outcomes.
- **Verification Methods (`VerificationMethod`):** `VISUAL`, `INSTRUMENT_OR_DOCUMENT`, `DETERMINISTIC`.
- **Evidence Types (`RequiredEvidenceKind` & `EvidenceMediaMimeType`):** `PHOTOGRAPH`, `CALIBRATED_GAUGE_PHOTO`, `FIELD_INSTRUMENT_RECORD`, `DOCUMENT_CERTIFICATE`, `SYSTEM_TELEMETRY`; `image/jpeg`, `image/png`.

---

## 4. Infrastructure Criteria & Verification Separation

Defined in [criteria.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/criteria.py) and [policy.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/domain/policy.py):

- **`InspectionCriterion` invariants:**
  - `VISUAL` criteria must use `PHOTOGRAPH` or `CALIBRATED_GAUGE_PHOTO` and may only permit visual outcomes (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`).
  - `INSTRUMENT_OR_DOCUMENT` and `DETERMINISTIC` criteria must **only** permit `NOT_VISUALLY_VERIFIABLE` and are excluded by `filter_visual_criteria()` and rejected by `InspectionCriterionRequest.from_criterion()`.
- **Seeded Repository Mappings (`DEFAULT_CRITERION_CATALOG`):**
  - `ROAD_CUTTING`: `TRENCH_MARKOUT` (visual), `ACTIVE_EXCAVATION_SAFETY` (visual), `TRENCH_COMPLETION` (visual sidewall/subgrade check + non-visual exact depth measurement).
  - `UNDERGROUND_CABLE_INSTALLATION`: `TRENCH_BEDDING` (visual bedding coverage + non-visual compaction density), `CONDUIT_PLACEMENT` (visual), `WARNING_TAPE_LAYER` (visual).
  - `ROAD_RESTORATION`: `BEFORE_RESTORATION` (visual boundary prep + non-visual subbase compaction), `COMPLETED_SURFACE` (visual finish/joints + non-visual thickness/strength core), `FINAL_WIDE_VIEW` (visual).
- **Extensible & Fail-Closed for Unknown Requirements:**
  - `InspectionCriterionCatalog.with_criteria(...)` extends the catalog cleanly without `if/elif` chains.
  - Unmapped `(activity_code, requirement_code)` pairs return `CriterionResolutionStatus.UNSUPPORTED_REQUIREMENT` with `criteria=()` and `recommended_fallback_outcome=INSUFFICIENT_EVIDENCE`—never synthesizing generic free-text prompts.

---

## 5. Normalized Provider Contracts & `VisionProvider` Interface

Defined in [base.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/base.py):

- **`ImageInput`:** Holds `evidence_id`, `content_type` (`image/jpeg` | `image/png`), `image_bytes` (validated against JPEG/PNG magic signatures), and optional `sha256`. Redacts `image_bytes` as `<N bytes redacted>` in `__repr_args__` and `__str__`.
- **`InspectionCriterionRequest` & `VisionInspectionRequest`:** Strict `ConfigDict(frozen=True, extra="forbid")` contracts carrying only `correlation_id`, `activity_code`, `requirement_code`, `criteria` (visual-only), `images`, and `policy_version`. Extra fields (such as GPS coordinates, user emails, contractor names, SeaweedFS keys, presigned URLs, or credentials) are rejected.
- **`CriterionFinding`, `ProviderUsageMetadata`, `VisionInspectionResult`:** Normalized advisory outputs with optional provider `confidence` (finite `[0.0, 1.0]`, booleans rejected), optional `outcome_probabilities` (finite distribution summing to ~1.0), optional `explanation`, `provider_id`, `model_id`, `model_version`, `latency_ms`, and scalar `usage`. Includes `validate_against_request()` to verify `correlation_id`, requested `criterion_id`s, and permitted outcomes.
- **`VisionProvider` Protocol:**
  ```python
  class VisionProvider(Protocol):
      @property
      def provider_id(self) -> str: ...
      @property
      def model_id(self) -> str: ...
      async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult: ...
  ```

### Adding a Future Provider Without Changing Core Business Logic

A future provider adapter (e.g., Cloudflare `@cf/cloudflare/clef-flash` in `backend/app/ai/providers/cloudflare_clef.py` or a Gemini adapter) implements `VisionProvider.evaluate(request)`:
1. Translates `VisionInspectionRequest.criteria` and `ImageInput.image_bytes` into the provider's wire format internally.
2. Enforces provider auth (`CLOUDFLARE_ACCOUNT_ID` / `CLOUDFLARE_API_TOKEN`), timeouts, and retries inside the adapter.
3. Parses and validates the provider payload into `VisionInspectionResult`, or raises a subclass of `VisionProviderError`.
4. Neither `app.ai.domain`, `HumanInspectionService`, nor `EvidenceService` needs to change when switching or adding providers.

---

## 6. Provider Error Hierarchy

Defined in [errors.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/errors.py):

- Base class: `VisionProviderError` (`code`, sanitized `message`, `provider_id`, `retryable`, `status_code`).
- Subclasses: `VisionAuthenticationError`, `VisionPermissionError`, `VisionRateLimitError` (with `retry_after_seconds`), `VisionTimeoutError`, `VisionInvalidRequestError`, `VisionInvalidResponseError`, `VisionTemporaryUpstreamError`, `VisionProviderUnavailableError`.
- `sanitize_provider_error_message()` strips control characters, `Bearer ...` tokens, JWTs, and `data:image/...;base64,...` payloads and caps length at 500 chars.

---

## 7. Dependency Boundaries

Verified by AST test `test_domain_and_provider_contracts_have_no_cloudflare_or_infra_imports`:
- `app.ai.domain.*` imports only Python stdlib + `pydantic` (no `app.ai.providers`, `cloudflare`, `httpx`, `sqlalchemy`, `fastapi`, `app.models`, `app.repositories`, `app.services`, or `app.core.config`).
- `app.ai.providers.base` and `errors` import only Python stdlib, `pydantic`, and `app.ai.domain.*`.

---

## 8. Verification Results

| Check | Command | Outcome | Notes |
|---|---|---|---|
| AI-01.2 unit tests | `backend/.venv/Scripts/python.exe -m pytest --noconftest backend/tests/test_ai_contracts.py -v` | **PASS** | `11 passed` offline (uses `--noconftest` to bypass `conftest.py` Postgres initialization) |
| Offline schema metadata unit tests | `backend/.venv/Scripts/python.exe -m pytest --noconftest backend/tests/test_models_and_schema.py -k "not postgres" -q` | **PASS** | `4 passed, 2 deselected` |
| Backend Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| Backend Mypy typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 122 source files` |
| Full backend DB test suite & `alembic check` | `pytest backend/tests`, `alembic check` | **NOT RUN** | PostgreSQL/Docker Desktop daemon offline during session; AI-01.2 introduced zero DB/migration changes |
| Git status & branch | `git status; git branch --show-current` | **PASS** | Branch `v4.0`; only `docs/ai/` and `backend/app/ai/` + `backend/tests/test_ai_contracts.py` added |

---

## 9. Explicit Limitations & Next Steps

- **No Runtime Inference Yet:** Cloudflare Workers AI (`@cf/cloudflare/clef-flash`) HTTP client, Clef prompt/response mapping, retries, `Settings` credential wiring, `ai_findings` schema evolution, image derivatives, and API endpoints remain intentionally unimplemented in AI-01.2.
- **Recommended Next Phase:** **AI-01.3 — Configuration, Secrets Hygiene & Database Migration** (or AI-01.3/01.4 per roadmap: wire `CLOUDFLARE_ACCOUNT_ID` / `CLOUDFLARE_API_TOKEN`, `httpx` runtime dependency, and `ai_findings` schema migration without enabling live inference until adapter & safety tests pass).
