# AI-01.11 Closeout Verification Report

**Project:** InfraPulse  
**Branch:** `v4.0`  
**Phase:** `AI-01.11 — Closeout Verification`  
**Verification Mode:** Read-only-first closeout audit (zero external Gemini/Cloudflare inference calls, zero API quota spent)  
**Final Acceptance Decision:** **ACCEPTED WITH DOCUMENTED LIMITATIONS**

---

## 1. Executive Summary

Independent closeout verification was performed across the completed AI-01.11 Gemini Decision 2 adapter, configuration/container wiring, SDK exception handling, prompt reproducibility, and stored A/B evaluation artifacts (`docs/ai/AI-01-11-RESULTS/`). No external inference calls were made, no prompts or evaluation criteria were altered, and all preserved branch `v4.0` changes remained intact.

All three core verification checks resolved cleanly:
1. **`google-genai==3.11.0` Availability & Parity (`PASS`):** Confirmed identically installed in Windows `.venv` and the running Docker `backend` container with zero broken requirements (`pip check`), constrained in `backend/requirements.in` as `google-genai>=3.2.0,<4.0`, pinned cleanly in `backend/requirements.txt`, and confirmed latest/available on official PyPI (`LATEST: 3.11.0`).
2. **SDK Exception Compatibility (`PASS` after surgical isolation):** Verified that `client.aio.decisions.create` on `google-genai==3.11.0` dispatches via `_gaos` and raises internal `google.genai._interactions_errors.*` exceptions rather than subclasses of `google.genai.errors.APIError`. Private imports were isolated inside `backend/app/ai/providers/_gemini_sdk_compat.py` with `ImportError` protection, public `google.genai.errors` handling, structural `.status_code` fallback for unknown `google.genai.*` module exceptions, and zero `_interactions_errors`/`_gaos` leakage elsewhere in `backend/app` or in public `google.genai.decisions` test imports.
3. **Prompt Provenance & Artifact Consistency (`PASS`):** Recorded exact prompt version IDs (`gemini-decision-prompt-v2`, `clef-prompt-v2`), policy (`2026-12-v2`), catalog snapshot hashes, script SHA-256, and canonical rendered prompt SHA-256 hashes into `docs/ai/AI-01-11-RESULTS/prompt_provenance.json`, and deterministically recomputed all counts across all 6 existing evaluation artifacts with zero discrepancies.

| Verification Category | Status | Scope Summary |
|---|---|---|
| Branch & Repository Preservation | `PASS` | Confirmed branch `v4.0`; zero commits/resets; unrelated UX work preserved |
| Windows `.venv` `google-genai` & `pip check` | `PASS` | `google-genai==3.11.0`; `No broken requirements found.` |
| Docker `backend` `google-genai` & `pip check` | `PASS` | `google-genai==3.11.0`; `No broken requirements found.` |
| Official PyPI Availability & Pinning | `PASS` | PyPI `LATEST: 3.11.0`; `requirements.in` (`>=3.2.0,<4.0`), `requirements.txt` (`==3.11.0`) |
| Async Decisions API Support | `PASS` | `client.aio.decisions` (`AsyncGeminiNextGenDecisions.create`) verified |
| SDK Exception Compatibility & Isolation | `PASS` | Private `_interactions_errors` isolated in `_gemini_sdk_compat.py` |
| Prompt Provenance (`prompt_provenance.json`) | `PASS` | SHA-256 provenance generated without editing prompt wording |
| Evaluation Artifact Consistency (`17` rules) | `PASS` | `15` images, `41` checks, `30` live calls, `0` CSV/JSON/summary mismatches |
| Focused AI Tests (`--noconftest`) | `PASS` | `6 + 36 + 7 = 49` passed after final edit |
| Static Checks (`ruff`, `mypy`) | `PASS` | `ruff` clean (`All checks passed!`); `mypy` clean (`142 source files`) |
| Security & Operational Defaults | `PASS` | `AI_PROVIDER=cloudflare`, `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`, `0` secrets exposed |
| Full DB/Integration `pytest` Suite (post-compat edit) | `NOT VERIFIED` | Closeout scope ran focused `--noconftest` AI suites; prior `197 passed` predates `_gemini_sdk_compat.py` extraction |

---

## 2. Branch and Git Status (`PASS`)

- **Branch (`git branch --show-current`):** `v4.0`
- **Repository Hygiene:** Zero commits, pushes, stashes, resets, or branch switches executed. Pre-existing uncommitted UX refinement files on `v4.0` were preserved untouched.
- **Root / Nested Instructions:** Confirmed single repository `AGENTS.md` at `D:\Hackathons\Virtusa Jatayu S6\The Project\InfraPulse\AGENTS.md`.
- **AI-01.11 Working Tree Scope:**
  - Modified: `.env.example`, `docker-compose.yml`, `backend/requirements.in`, `backend/requirements.txt`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/ai/providers/factory.py`, `backend/app/ai/services/inspection_service.py`, `backend/app/api/v1/dependencies.py`, `backend/app/api/v1/routers/ai_inspection.py`, `backend/tests/test_ai_config_and_migration.py`, `backend/tests/test_ai_orchestration_unit.py`, `frontend/src/features/coordination/AIScreeningPanel.test.tsx`.
  - Created: `backend/app/ai/providers/_gemini_sdk_compat.py` *(added during closeout)*, `backend/app/ai/providers/gemini_decision.py`, `backend/scripts/ai_01_11_dual_provider_evaluation.py`, `backend/tests/test_ai_gemini_decision_provider.py`, `docs/ai/AI-01-11-RESULTS/` (including `prompt_provenance.json` added during closeout), `docs/ai/AI-01-11-GEMINI-DECISION-2-ADAPTER-AND-DUAL-PROVIDER-EVALUATION-REPORT.md`, and this closeout report.

---

## 3. SDK Version in Windows Environment (`PASS`)

- `backend\.venv\Scripts\python.exe -m pip show google-genai`:
  - `Name: google-genai`
  - `Version: 3.11.0`
  - `Summary: GenAI Python SDK`
  - `Home-page: https://github.com/googleapis/python-genai`
  - `License-Expression: Apache-2.0`
  - `Location: D:\Hackathons\Virtusa Jatayu S6\The Project\InfraPulse\backend\.venv\Lib\site-packages`
  - `Requires: anyio, distro, google-auth, httpx2, pydantic, requests, sniffio, tenacity, typing-extensions, websockets`
- `importlib.metadata.version('google-genai')`: `3.11.0`.
- `backend\.venv\Scripts\python.exe -m pip check`: `No broken requirements found.`
- Runtime constraints declared by `google-genai==3.11.0` (`anyio<5.0.0,>=4.8.0`, `google-auth[requests]<3.0.0,>=2.56.0`, `httpx2<3.0.0,>=2.0.0`, `pydantic<3.0.0,>=2.12.5`, `tenacity<9.2.0,>=8.2.3`, `websockets<18.0,>=13.0.0`) align with `backend/requirements.txt` (`anyio==4.16.0`, `google-auth==2.63.7`, `httpx2==2.18.1`, `httpx==0.29.0`, `pydantic==2.14.4`, `tenacity==9.1.4`, `websockets==17.4`) with no `httpx`/`httpx2` conflict.

---

## 4. SDK Version in Docker (`PASS`)

- `docker compose exec -T backend python -m pip show google-genai`:
  - `Name: google-genai`
  - `Version: 3.11.0`
  - `Location: /usr/local/lib/python3.13/site-packages`
- `importlib.metadata.version('google-genai')`: `3.11.0` (exact match with Windows `.venv`).
- `docker compose exec -T backend python -m pip check`: `No broken requirements found.`
- Running services (`docker compose ps`): `infrapulse-backend` (healthy), `infrapulse-db` (healthy), `infrapulse-seaweedfs` (healthy), `infrapulse-frontend` (up). Containers were not rebuilt or restarted because no package dependency changed during closeout.

---

## 5. Official Package-Index Verification (`PASS`)

- `backend\.venv\Scripts\python.exe -m pip config list`: Empty (default PyPI index; no private index override).
- `backend\.venv\Scripts\python.exe -m pip index versions google-genai`:
  - `INSTALLED: 3.11.0`
  - `LATEST: 3.11.0`
  - Published `3.x` series visible in index: `3.11.0`, `3.10.0`, `3.9.0`, `3.8.0`, `3.7.0`, `3.6.1`, `3.5.0`, `3.4.0`, `3.3.0`, `3.2.0`, `3.1.0`, `3.0.0`.
- Official PyPI index & SDK `google-genai` 3.x highlights confirmed the shift to `httpx2` as the default transport alongside explicit `v1beta` selection via `HttpOptions` for preview/non-default endpoints.

---

## 6. Dependency Pinning Status (`PASS`)

- **`backend/requirements.in` (line 19):** `google-genai>=3.2.0,<4.0` — follows the repository's established bounded major-version constraint convention (`<4.0`) rather than remaining unbounded (`>=3.2.0` alone).
- **`backend/requirements.txt`:** Compiled via `pip-tools` pinning exact transitive versions (`google-genai==3.11.0`, `httpx2==2.18.1`, `httpcore2==2.18.1`, `google-auth==2.63.7`, `httpx==0.29.0`).
- **Outcome:** Version verified authentic, compatible, and reproducible across host `.venv` and container; no `requirements.in`/`requirements.txt` changes needed.

---

## 7. Async Decisions API Compatibility (`PASS`)

- Verified `genai.Client(...).aio.decisions` resolves to `google.genai._gaos.google_genai.AsyncGeminiNextGenDecisions`, exposing async `create(...)` targeting `model="gemini-decision-2"` on `api_version="v1beta"`.
- Verified `google.genai.decisions` publicly exports structured Decisions types (`Answer`, `ChoiceAnswer`, `CreateDecisionRequest`, `CreateDecisionResponse`, `NoulAnswer`, `PromptFeedback`, `ScoreAnswer`) and `google.genai.interactions` publicly exports `Usage`.
- Verified `GeminiDecisionProvider.evaluate(...)` calls `decisions_resource.create(...)` directly without substituting `generateContent`, blocking event loops, or issuing network calls at client construction time.

---

## 8. SDK Error Compatibility Findings (`PASS`)

Inspected MRO hierarchies across both error modules in `google-genai==3.11.0`:
- Public `google.genai.errors` exposes `APIError` -> `ClientError` / `ServerError`, plus `UnknownApiResponseError(ValueError)`.
- Decisions transport exceptions in `google.genai._interactions_errors` (`GeminiNextGenAPIClientError` -> `APIError` -> `APIStatusError` -> `BadRequestError`, `AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `RateLimitError`, `InternalServerError`, `APIConnectionError`, `APITimeoutError`, `APIResponseValidationError`) do **not** inherit from public `google.genai.errors.APIError`.
- Exception attributes verified directly from SDK source: `APIStatusError` and `APIResponseValidationError` expose `.response` and `.status_code`; `APITimeoutError` inherits from `APIConnectionError`.

Verified HTTP & transport exception normalization (`_map_sdk_exception` in `gemini_decision.py` + `test_ai_gemini_decision_provider.py`):
- HTTP `400` / `404` / generic `4xx` -> `VisionInvalidRequestError` (never retried)
- HTTP `401` -> `VisionAuthenticationError` (never retried)
- HTTP `403` -> `VisionPermissionError` (never retried)
- HTTP `429` -> `VisionRateLimitError` (bounded retry respecting `Retry-After` up to `max_retry_after_seconds`)
- HTTP `500` / `503` / `5xx` -> `VisionTemporaryUpstreamError` (`retryable=False` inside adapter)
- Timeout (`asyncio.TimeoutError`, `httpx.TimeoutException`, `httpx2.TimeoutException`, `APITimeoutError`) -> `VisionTimeoutError` (only connect timeouts retried; read timeouts `retryable=False`)
- Connection failure (`httpx.ConnectError`, `httpx2.ConnectError`, `APIConnectionError`) -> `VisionProviderUnavailableError` (`retryable=True`)
- Malformed response (`APIResponseValidationError`, `UnknownApiResponseError`, incomplete/unknown/missing/wrong-type `ChoiceAnswer`) -> `VisionInvalidResponseError`
- `asyncio.CancelledError`: explicitly re-raised, releasing semaphore cleanly.
- Credentials scrubbed (`?key=`, `x-goog-api-key=`, `AIza...`); base64 image bytes never logged.

---

## 9. Private API Dependency Assessment (`PASS`)

- **Initial finding:** Prior to closeout, `backend/app/ai/providers/gemini_decision.py` directly imported `google.genai._interactions_errors` at module scope, and `backend/tests/test_ai_gemini_decision_provider.py` imported from `google.genai._gaos.types.decisions` and `google.genai._interactions_errors`.
- **Closeout remediation implemented:**
  - Created `backend/app/ai/providers/_gemini_sdk_compat.py` documenting `PINNED_GOOGLE_GENAI_VERSION = "3.11.0"`, isolating `google.genai._interactions_errors` behind `import_module(...)` + `try ... except ImportError`, unifying public `google.genai.errors.*` with optional compat bases, and providing `is_sdk_status_error(exc)` fallback for any future `google.genai.*` exception exposing integer `.status_code` / `.response.status_code` (without fragile class-name substring heuristics) plus safe `VisionProviderUnavailableError(retryable=False)` fallback for unclassed failures.
  - Updated `backend/app/ai/providers/gemini_decision.py` to depend solely on `_gemini_sdk_compat.py` for SDK error inspection.
  - Verified across all `backend/app/**/*.py` files: `_gemini_sdk_compat.py` is the **sole** module referencing `_interactions_errors` (and zero application files reference `_gaos`).
  - Updated `backend/tests/test_ai_gemini_decision_provider.py` to import public `google.genai.decisions` and `google.genai.interactions.Usage`, routing `_interactions_errors` test checks through `_gemini_sdk_compat` and testing both public `google.genai.errors` (`ClientError`, `ServerError`) and future `google.genai.*` status-bearing fallback.

---

## 10. Prompt-Version Verification (`PASS`)

- Verified live prompt version identifiers, storage, and instruction parity without altering prompt text:
  - Policy: `2026-12-v2` (`backend/app/ai/domain/criteria.py`)
  - Gemini adapter: `GEMINI_PROMPT_VERSION = "gemini-decision-prompt-v2"` (`backend/app/ai/providers/gemini_decision.py`, `_build_context_text` lines `382-408` and `_validate_and_build_inputs` lines `410-558`)
  - Cloudflare adapter: `CLEF_PROMPT_VERSION = "clef-prompt-v2"` (`backend/app/ai/providers/cloudflare_clef.py`, `_validate_and_build_payload` lines `342-506`)
- Storage mechanism verified: prompts are **dynamically assembled Python templates** combining sanitized request metadata (`work_activity_code`, `evidence_requirement_code`, `policy_version`, scope note), catalog criterion descriptions/visual guidance (`DEFAULT_CRITERION_CATALOG`), and shared categorical outcome definitions (`_OUTCOME_CRITERIA_DESCRIPTIONS` for `VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`).
- Because prompt strings remained untouched and `_gemini_sdk_compat.py` altered zero prompt construction logic, historical AI-01.11 raw predictions remain completely valid.

---

## 11. SHA-256 Prompt Provenance (`PASS`)

Generated reproducible provenance file [`docs/ai/AI-01-11-RESULTS/prompt_provenance.json`](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docs/ai/AI-01-11-RESULTS/prompt_provenance.json) directly from live Python builders and catalog inspection:

- **Policy Version:** `2026-12-v2`
- **Criteria Catalog File SHA-256 (`backend/app/ai/domain/criteria.py`):**  
  `a623b2b1ce0484998a8072cf944826f011dabab94f94bbf2799b4504fce52950`
- **Criteria Catalog Canonical SHA-256:**  
  `80a0b362127bdf595c413d47001cabd3bd7f96f5344befc508321255f446e034`
- **Evaluation Script SHA-256 (`backend/scripts/ai_01_11_dual_provider_evaluation.py`):**  
  `b1bebe978ed37b04f96e0cfd8dd774c0b8c5540d01e3ebfe8c755501ad88c191`
- **`google_gemini` (`gemini-decision-2` / `gemini-decision-prompt-v2`):**
  - Combined `prompt_sha256`: `c9352a70d55bc606156b46febf7daa6b6071bb63f8ff65c2709b3200be31749c`
  - `source_template_sha256`: `2974ad447b92ba46483bc628c153ed0c63c9aecb6a548f211d881e8db5a661cb`
  - `rendered_catalog_sha256`: `a982b22dc7835b754771a705307182fabc013b8f51264ea019be3259b963e73d`
- **`cloudflare_workers_ai` (`@cf/cloudflare/clef-flash` / `clef-prompt-v2`):**
  - Combined `prompt_sha256`: `facbbb1fa100f3003f1aedfc0dc0cbc99105bd82bf81a8acd03b8e014e310994`
  - `source_template_sha256`: `3c2a084ac366e77f0d986a6702d9ffca1a755bc4add18442a9069251dff44c5d`
  - `rendered_catalog_sha256`: `5f519c649105a6f80bb3e8945bd48723944220f70c50c3d74ccea8e51031c3c8`

---

## 12. Offline Evaluation Artifact Consistency (`PASS`)

Ran deterministic validation across all 6 existing artifacts in `docs/ai/AI-01-11-RESULTS/` (`gemini_raw_predictions.json`, `clef_raw_predictions.json`, `dual_provider_comparison.csv`, `benchmark_summary.json`, `outcome_distributions.json`, `evaluation_metadata.json`) without executing inference:

1. **Image Record Counts:** `15` Gemini records + `15` Cloudflare records (`IMG-001`–`IMG-015`). (`PASS`)
2. **Comparison Row Count & Uniqueness:** `41` unique `(image_id, criterion_id)` pairs, `0` duplicates, `0` missing provider findings. (`PASS`)
3. **SHA & Context Parity:** Every CSV row's `source_sha256`, `derivative_sha256`, `activity_code`, and `requirement_code` matched both raw JSON records; all 41 checks carried `policy_version = "2026-12-v2"`. (`PASS`)
4. **Provider & Model IDs:** Verified `google_gemini` / `gemini-decision-2` and `cloudflare_workers_ai` / `@cf/cloudflare/clef-flash` on every record. (`PASS`)
5. **Probabilities & Argmax Consistency:** Max deviation from `1.0` probability sum across all 82 findings (`41 x 2`) was `2.22e-16`; `0` non-argmax findings (`non_argmax_cases = []`). (`PASS`)
6. **Confidence Semantics:** Verified `gemini` reported `confidence == top probability` (`max(outcome_probabilities)`) while `cloudflare` reported Clef API's normalized confidence scalar; all CSV values matched raw predictions verbatim. (`PASS`)
7. **Summary, Distributions & Metadata Reconciliation:** Recomputed `inter_model_agreement = 31/41`, `gemini_matches = 33/41`, `clef_matches = 29/41`, exact per-class outcome counts, token totals (`31,629` Gemini / `32,795` Cloudflare), and attempts (`15 + 15 = 30`); `0` discrepancies (`errors = []`). (`PASS`)
8. **Dataset Boundaries:** Confirmed only `IMG-001`–`IMG-015` appear; zero staging duplicates (`Sample/`, `wide_angle_view.png`) or real-world `AI-01-8-Pilot-Images/` were evaluated, and no live requests ran during closeout. (`PASS`)

---

## 13. Focused Test Results (`PASS`)

All commands ran strictly with `--noconftest` after the final closeout code edit (`_gemini_sdk_compat.py` line wrap):
- `backend\.venv\Scripts\python.exe -m pytest --noconftest backend/tests/test_ai_gemini_decision_provider.py -q` -> **`6 passed in 5.14s`**
- `backend\.venv\Scripts\python.exe -m pytest --noconftest backend/tests/test_ai_cloudflare_provider.py backend/tests/test_ai_contracts.py backend/tests/test_ai_config_and_migration.py backend/tests/test_ai_orchestration_unit.py -q` -> **`36 passed, 1 warning in 7.92s`** (pre-existing Alembic `path_separator` deprecation warning)
- `backend\.venv\Scripts\python.exe -m pytest --noconftest backend/tests/test_ai_image_prep_and_context.py -q` -> **`7 passed in 2.36s`**
- *Full DB/integration `backend/tests` suite:* `NOT VERIFIED` after `_gemini_sdk_compat.py` extraction (closeout scope required focused offline regression checks; prior full run of `197 passed` ran before closeout isolation refactor).

---

## 14. Static Check Results (`PASS`)

Ran cleanly after the final closeout code edit:
- `backend\.venv\Scripts\python.exe -m ruff check backend` -> **`All checks passed!`**
- `backend\.venv\Scripts\python.exe -m mypy backend/app` -> **`Success: no issues found in 142 source files`**

---

## 15. Security Checks (`PASS`)

- **Defaults Verified (`Settings(_env_file=None)` and `Settings()`):** `AI_PROVIDER="cloudflare"`, `AI_INSPECTION_ENABLED=False`, `VISION_ENABLED=False`, `GEMINI_MODEL="gemini-decision-2"`.
- **Credential Hygiene:** Single canonical `GEMINI_API_KEY` (`SecretStr | None`) configured; `hasattr(Settings(), "GEMINI_DECISIONS_API") == False` and `+GEMINI_DECISIONS_API` is absent from `git diff`. Zero `.env` reads or Docker env dumps performed. Regex scan of `git diff` found only synthetic dummy test tokens (`AIzaSyFakeIntegrationTestKey123`, `AIzaSySampleDisabledKey12345`).
- **Governance & Autonomy Constraints:** AI flags remain disabled; `HumanInspectionService` and `EvidenceService` remain untouched; `GeminiDecisionProvider` makes zero network calls on initialization and cannot approve work or trigger rework.

---

## 16. Exact Files Modified or Created During AI-01.11 Closeout

- **Created (Closeout):**
  - `backend/app/ai/providers/_gemini_sdk_compat.py` — Isolated `google.genai._interactions_errors` + structural error compatibility helper.
  - `docs/ai/AI-01-11-RESULTS/prompt_provenance.json` — Verified prompt templates and SHA-256 provenance registry.
  - `docs/ai/AI-01-11-CLOSEOUT-VERIFICATION.md` — This closeout verification report.
- **Modified (Closeout):**
  - `backend/app/ai/providers/gemini_decision.py` — Removed direct top-level `_interactions_errors` imports in favor of `_gemini_sdk_compat.py`.
  - `backend/tests/test_ai_gemini_decision_provider.py` — Switched decision model imports to public `google.genai.decisions` / `google.genai.interactions.Usage`, routed error compat checks through `_gemini_sdk_compat`, and added tests for public `google.genai.errors` and unrecognized SDK status-error fallback.
- *(All pre-existing AI-01.11 implementation and evaluation files in `backend/` and `docs/ai/AI-01-11-RESULTS/` were verified read-only without rewriting prompts, predictions, migrations, or dependency manifests.)*

---

## 17. Remaining Risks

1. **Provisional Ground Truth (`civil_engineer_verified_count = 0`):** Comparative numbers (`80.49%` Gemini vs `70.73%` Cloudflare) remain provisional agreement against `PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER` reference labels on `15` synthetic images, not certified civil-engineering accuracy.
2. **SDK Upstream Coupling on Decisions API (`google-genai==3.11.0`):** Because Google's official SDK transport routes `client.aio.decisions` through `_gaos` / `_interactions_errors` rather than `google.genai.errors.APIError`, future major SDK changes (`>=4.0.0`, excluded by `requirements.in`) or internal refactors require re-running `test_ai_gemini_decision_provider.py` before bumping the SDK.
3. **Container Image Sync Pending Routine Build:** Following closeout instructions not to rebuild containers when no dependencies change, the running `infrapulse-backend` container reflects the pre-closeout build (`gemini_decision.py` before `_gemini_sdk_compat.py` extraction). Next routine build (`docker compose up -d --build backend`) picks up `_gemini_sdk_compat.py`.
4. **Free-Tier Retention Posture:** Keep `AI_INSPECTION_ENABLED=false` and never transmit real-world site/worker evidence unless paid/zero-retention API terms are active.

---

## 18. Final Acceptance Decision

**ACCEPTED WITH DOCUMENTED LIMITATIONS**

All dependency, SDK compatibility, private-import isolation, prompt provenance, evaluation-artifact consistency, focused regression tests, static checks, and security invariants pass cleanly with zero quota spent during closeout. Remaining non-critical limitations (provisional civil-engineer label status, SDK transport reliance on `google.genai._interactions_errors` inside `_gemini_sdk_compat.py`, and skipping container rebuild when dependencies did not change) are explicitly bounded and documented above.
