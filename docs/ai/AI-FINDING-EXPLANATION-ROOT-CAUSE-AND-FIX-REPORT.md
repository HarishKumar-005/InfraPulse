# InfraPulse AI Finding Explanation: Root-Cause Investigation and Correction Report

**Project:** InfraPulse  
**Date:** 2026-12-20  
**Scope:** End-to-end AI finding explanation pipeline (provider responses, provider adapters, normalized contracts, database persistence, backend screening API, and Quality Inspector UI)  
**Branch:** `main`  

---

## 1. Executive Summary

InfraPulse's AI Inspection UI displayed generic, repeated sentences such as:

> `Potential issue detected`  
> `A possible visible concern was flagged. Verify against the original photo.`

An end-to-end audit across the provider APIs, adapters, PostgreSQL `ai_findings` table, API schemas, and React frontend proved **three compounding root causes** — not a frontend-only bug:

1. **Upstream decision-model limitation (`output_tokens: 0`):** Both configured providers — Google **`gemini-decision-2`** (`client.aio.decisions.create`, `v1beta`) and Cloudflare Workers AI **`@cf/cloudflare/clef-flash` / `@cf/cloudflare/clef-2`** — are non-generative **decision classifiers**. They return categorical choice outcomes, confidence metrics, and probability distributions with **zero output tokens** (`output_tokens: 0`). Neither API generates visual observations, bounding locations, or free-text rationales.
2. **Adapter hardcoding & narrow finding contract:** Both provider adapters hardcoded `explanation=None` on every finding parser path (`choice`, `noul`, `score`). The normalized `CriterionFinding` contract (`extra="forbid"`) only supported a single optional `explanation` field — with no structured fields for `criterion_name`, `visual_observation`, `reason_flagged`, `evidence_refs`, `suggested_inspection_focus`, or `uncertainty_or_limitation`. Additionally, the API's `InspectionCriterionSpecRead` dropped the governed catalog's `inspection_guidance`.
3. **Frontend generic fallback masking:** `AIScreeningPanel.tsx` defined hardcoded generic fallback prose (`shortExplanation`) in `OUTCOME_DISPLAY_MAP` and executed `finding.explanation?.trim() || meta.shortExplanation`, disguising missing provider explanations (`null`) as if they were photo-specific findings.

Live verification against the `infrapulse` PostgreSQL database confirmed that across **30 completed `ai_findings` rows** (`23` `google_gemini` / `gemini-decision-2`, `7` `cloudflare_workers_ai` / `@cf/cloudflare/clef-flash`) containing **53 criterion findings** (`35` `VISIBLE_ISSUE`, `9` `INSUFFICIENT_EVIDENCE`, `6` `VISIBLY_SATISFIED`, `3` `INCONCLUSIVE`), **`0 / 53` contained a non-empty `explanation`**.

Without inventing explanations, adding an unauthorized generative AI provider, or altering human QA authority, we corrected the entire pipeline so that:

- Structured explanation fields are validated and preserved whenever an upstream provider returns them.
- Missing explanations are honestly surfaced as **`No detailed explanation returned`** (never masked by generic boilerplate).
- `INCONCLUSIVE` continues to surface as **`Unable to assess`**.
- Governed criterion guidance (`inspection_guidance`) is exposed separately as **`Criterion guide:`** so inspectors never confuse static rubric text with an AI observation.
- Prompt versions were bumped to `gemini-decision-prompt-v3` and `clef-prompt-v3` with stricter visible-evidence-only and non-visual-exclusion wording.

---

## 2. Exact Root Cause by Pipeline Stage

| Pipeline Stage | File / Artifact | Finding |
|---|---|---|
| **1. Upstream Provider API** | `gemini-decision-2` (`v1beta` Decisions API), `@cf/cloudflare/clef-flash` (`clef-prompt-v1`/`v2`) | Strictly non-generative classifiers (`output_tokens: 0`). Confirmed in official docs and benchmark artifacts (`docs/ai/AI-01-11-RESULTS/gemini_raw_predictions.json`, `clef_raw_predictions.json`). No explanation/observation/rationale field is returned. |
| **2. Provider Adapters** | `backend/app/ai/providers/gemini_decision.py` (`_parse_choice_answer`, `_parse_noul_answer`, `_parse_score_answer`), `backend/app/ai/providers/cloudflare_clef.py` (`_parse_choice_answer`, `_parse_noul_answer`) | Hardcoded `explanation=None` in every parser return statement, discarding any structured explanation fields if a provider ever supplies them. |
| **3. Normalized Contract** | `backend/app/ai/providers/base.py` (`CriterionFinding`) | `extra="forbid"` with only 5 fields (`criterion_id`, `outcome`, `confidence`, `outcome_probabilities`, `explanation`). No distinct structured fields for observation, flag reason, photo refs, suggested check, or uncertainty/limitation. |
| **4. Database Persistence** | `ai_findings.criterion_findings_json` (`JSONB`) | Live DB query verified **30 completed rows / 53 criterion findings**, **`0 / 53` with any explanation text**. `JSONB` allows backward-compatible optional keys with no schema migration required. |
| **5. Backend API Schema** | `backend/app/schemas/ai_inspection.py` (`InspectionCriterionSpecRead`), `backend/app/ai/services/inspection_service.py` | Dropped `inspection_guidance` from `InspectionCriterion` when building `InspectionCriterionSpecRead`. |
| **6. Frontend Inspector UI** | `frontend/src/features/coordination/AIScreeningPanel.tsx` | `OUTCOME_DISPLAY_MAP` held hardcoded boilerplate (`"A possible visible concern was flagged. Verify against the original photo."`, etc.) and line 632 substituted `finding.explanation?.trim() || meta.shortExplanation`. `prompt_version` was also omitted from `Technical details`. |

---

## 3. Affected Components & Files

### Backend
- `backend/app/ai/providers/base.py`
  - Extended `CriterionFinding` with optional, strictly validated fields: `criterion_name`, `visual_observation`, `reason_flagged`, `evidence_refs`, `suggested_inspection_focus`, `uncertainty_or_limitation` (keeping `extra="forbid"` and backward compatibility).
  - Added shared `extract_structured_finding_details(answer, *, provider_id)` helper that reads only explicit structured fields, validates string/length/null-byte/opaque-ref invariants fail-closed via `VisionInvalidResponseError`, never regex-scrapes unstructured prose, and never fabricates text.
- `backend/app/schemas/ai_inspection.py`
  - Added optional `inspection_guidance: str | None = None` to `InspectionCriterionSpecRead`.
- `backend/app/ai/services/inspection_service.py`
  - Populated `inspection_guidance` from the governed `InspectionCriterion` catalog in `_resolve_criteria_specs`.
- `backend/app/ai/providers/gemini_decision.py`
  - Bumped `GEMINI_PROMPT_VERSION` to `"gemini-decision-prompt-v3"`.
  - Refined context `Scope Note`, outcome descriptions, and `choice`/`noul` instructions to require visible-only evaluation, prohibit non-visual engineering claims (compaction density, material strength, pavement thickness, exact depth, mix grade, electrical continuity), prefer `INCONCLUSIVE`/`INSUFFICIENT_EVIDENCE` over inventing defects, and explicitly document `output_tokens: 0` decision-classifier behavior.
  - Replaced hardcoded `explanation=None` in `_parse_choice_answer`, `_parse_noul_answer`, and `_parse_score_answer` with `extract_structured_finding_details(...)`.
- `backend/app/ai/providers/cloudflare_clef.py`
  - Bumped `CLEF_PROMPT_VERSION` to `"clef-prompt-v3"`.
  - Applied matching scope, outcome description, and `choice`/`noul` instruction improvements.
  - Replaced hardcoded `explanation=None` in `_parse_choice_answer` and `_parse_noul_answer` with `extract_structured_finding_details(...)`.

### Frontend
- `frontend/src/types/workPackage.ts`
  - Extended `InspectionCriterionSpecRead` with `inspection_guidance?: string | null` and `CriterionFindingRead` with optional structured fields (`criterion_name?`, `visual_observation?`, `reason_flagged?`, `evidence_refs?`, `suggested_inspection_focus?`, `uncertainty_or_limitation?`).
- `frontend/src/features/coordination/AIScreeningPanel.tsx`
  - Removed `shortExplanation` generic fallback strings completely from `OUTCOME_DISPLAY_MAP`.
  - Renders structured narrative fields distinctly when returned: **Visual observation**, **Reason flagged**, **Explanation** (when non-redundant), **Suggested check**, **Limitation / uncertainty**, and **Photo / Ref**.
  - When no explanation/observation/reason is returned, explicitly renders **`No detailed explanation returned`**, plus a concise disclosure for decision-only providers (`google_gemini`, `cloudflare_workers_ai`).
  - Displays catalog `inspection_guidance` (when present) in a visually distinct **`Criterion guide:`** block so static rubric text is never mistaken for an AI observation.
  - Preserves **`Unable to assess`** for `INCONCLUSIVE` outcomes.
  - Keeps provider/model attribution, execution ID, latency, tokens, policy version, **prompt version** (newly added), raw criterion IDs, uncalibrated scores/distributions, and run history inside the collapsed **`Technical details`** section.
  - Preserves strict separation of AI visual findings (`Advisory only — inspector verifies`), location verification, mandatory non-visual criteria (`Additional verification required` / `Not checked by photo AI`), and human inspection decisions (`QUALITY_INSPECTOR` only).

### Tests
- `backend/tests/test_ai_contracts.py` — legacy 5-key backward compatibility, full structured round-trip, deduplication, UUID rejection, blank-to-`None` collapsing, and `extract_structured_finding_details` fail-closed validation.
- `backend/tests/test_ai_gemini_decision_provider.py` — `gemini-decision-prompt-v3` guardrails, zero-output-token `None` truthfulness, distinct multi-criterion structured extraction, and malformed explanation rejection.
- `backend/tests/test_ai_cloudflare_provider.py` — `clef-prompt-v3` guardrails, distinct multi-criterion structured extraction, and malformed `evidence_refs` rejection.
- `backend/tests/test_ai_orchestration_unit.py` — updated expected `prompt_version` to `gemini-decision-prompt-v3`.
- `frontend/src/features/coordination/AIScreeningPanel.test.tsx` — updated legacy fallback assertions to verify honest `No detailed explanation returned` rendering, added test for Gemini null-explanation + separate `Criterion guide:` + `prompt_version` inside `Technical details`, and added test for distinct structured observations/reasons/suggested checks/limitations + `INCONCLUSIVE` (`Unable to assess`) + `INSUFFICIENT_EVIDENCE`.

---

## 4. Before / After Finding Structure

### Before (`CriterionFinding`)
```json
{
  "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
  "outcome": "VISIBLE_ISSUE",
  "confidence": 0.91,
  "outcome_probabilities": {
    "VISIBLY_SATISFIED": 0.04,
    "VISIBLE_ISSUE": 0.91,
    "INCONCLUSIVE": 0.03,
    "INSUFFICIENT_EVIDENCE": 0.02
  },
  "explanation": null
}
```
UI previously replaced `explanation: null` with hardcoded generic text:
> `A possible visible concern was flagged. Verify against the original photo.`

### After (`CriterionFinding`, Backward-Compatible)

**Case A — Zero-output-token decision provider (`gemini-decision-2`, `@cf/cloudflare/clef-flash`):**
```json
{
  "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
  "outcome": "VISIBLE_ISSUE",
  "confidence": 0.91,
  "outcome_probabilities": {
    "VISIBLY_SATISFIED": 0.04,
    "VISIBLE_ISSUE": 0.91,
    "INCONCLUSIVE": 0.03,
    "INSUFFICIENT_EVIDENCE": 0.02
  },
  "explanation": null,
  "criterion_name": null,
  "visual_observation": null,
  "reason_flagged": null,
  "evidence_refs": null,
  "suggested_inspection_focus": null,
  "uncertainty_or_limitation": null
}
```
UI displays:
- **No detailed explanation returned**
- *This classification model outputs a screening outcome only and does not generate photo-specific observations. Inspect the original photo directly.*
- **Criterion guide:** *(governed catalog guidance, clearly separated from AI output)*

**Case B — Provider returning structured explanation fields:**
```json
{
  "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
  "criterion_name": "Visible Surface Absence of Potholes & Cracks",
  "outcome": "VISIBLE_ISSUE",
  "confidence": 0.88,
  "outcome_probabilities": null,
  "explanation": "Visible surface depression near the left lane edge.",
  "visual_observation": "Circular asphalt cavity along the lower-left edge of the patch.",
  "reason_flagged": "Visible cavity conflicts with an intact wearing course.",
  "evidence_refs": ["img-1"],
  "suggested_inspection_focus": "Inspect edge raveling and check whether repair patch settled.",
  "uncertainty_or_limitation": "Subsurface compaction and asphalt thickness cannot be verified from a photo."
}
```

---

## 5. Sanitized Provider Response Examples

### Google Gemini Decision 2 (`docs/ai/AI-01-11-RESULTS/gemini_raw_predictions.json`, synthetic benchmark)
```json
{
  "provider_id": "google_gemini",
  "model_id": "gemini-decision-2",
  "prompt_version": "gemini-decision-prompt-v2",
  "usage": { "input_tokens": 2175, "output_tokens": 0, "total_tokens": 2175 },
  "findings": [
    {
      "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
      "outcome": "INSUFFICIENT_EVIDENCE",
      "confidence": 0.709,
      "outcome_probabilities": {
        "INCONCLUSIVE": 0.0688,
        "INSUFFICIENT_EVIDENCE": 0.709,
        "VISIBLY_SATISFIED": 0.1758,
        "VISIBLE_ISSUE": 0.0463
      },
      "explanation": null
    }
  ]
}
```

### Cloudflare Workers AI Clef-flash (`docs/ai/AI-01-11-RESULTS/clef_raw_predictions.json`, synthetic benchmark)
```json
{
  "provider_id": "cloudflare_workers_ai",
  "model_id": "@cf/cloudflare/clef-flash",
  "prompt_version": "clef-prompt-v2",
  "usage": { "input_tokens": 2251, "output_tokens": 0, "total_tokens": null },
  "findings": [
    {
      "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
      "outcome": "VISIBLY_SATISFIED",
      "confidence": 0.6205,
      "outcome_probabilities": {
        "VISIBLY_SATISFIED": 0.8405,
        "VISIBLE_ISSUE": 0.0409,
        "INCONCLUSIVE": 0.0717,
        "INSUFFICIENT_EVIDENCE": 0.0469
      },
      "explanation": null
    }
  ]
}
```

---

## 6. Persistence & API Changes

- **Database migration:** **None required.** `ai_findings.criterion_findings_json` is PostgreSQL `JSONB`. All historical 5-key rows deserialize cleanly with `None` defaults for the six new optional fields.
- **Deduplication semantics:** Bumping `GEMINI_PROMPT_VERSION` (`gemini-decision-prompt-v3`) and `CLEF_PROMPT_VERSION` (`clef-prompt-v3`) preserves historical `v1`/`v2` rows untouched while ensuring new `skip_if_already_completed` checks do not conflate old prompt versions with new prompt runs.
- **API response:** `InspectionCriterionSpecRead` now includes optional `inspection_guidance`. `CriterionFinding` includes the six optional structured narrative fields (defaulting to `null` when absent).

---

## 7. Automated Verification Results

| Check | Command | Result |
|---|---|---|
| Backend AI & inspection tests (7 suites) | `pytest backend/tests/test_ai_contracts.py backend/tests/test_ai_gemini_decision_provider.py backend/tests/test_ai_cloudflare_provider.py backend/tests/test_ai_orchestration_unit.py backend/tests/test_ai_inspection_api.py backend/tests/test_ai_config_and_migration.py backend/tests/test_audit_trail_and_inspection_history.py -q` | **PASS** (`53 passed, 1 warning`) |
| Backend AI prep & image tests (2 suites) | `pytest backend/tests/test_ai_evidence_preparation.py backend/tests/test_ai_image_prep_and_context.py -q` | **PASS** (`9 passed`) |
| Backend lint | `ruff check backend` | **PASS** (`All checks passed!`) |
| Backend type check | `mypy backend/app` | **PASS** (`Success: no issues found in 145 source files`) |
| Alembic schema check | `alembic -c backend/alembic.ini check` | **PASS** (`No new upgrade operations detected.`) |
| Frontend typecheck | `npm run typecheck` | **PASS** |
| Frontend lint | `npm run lint` | **PASS** |
| Frontend `AIScreeningPanel` tests | `npm test -- --run src/features/coordination/AIScreeningPanel.test.tsx` | **PASS** (`10 passed`) |
| Frontend full Vitest suite | `npm test -- --run` (parallel during Docker build) + isolated `CoordinationPage.test.tsx` rerun | **PASS** (`42/43` files / `214/216` passed under parallel Docker build; `2` 5s timeouts in `CoordinationPage.test.tsx` passed **`25/25`** when re-run without CPU contention) |
| Frontend production build | `npm run build` | **PASS** (`built in 618ms`) |
| Docker rebuild | `docker compose up -d --build backend frontend` | **PASS** (`infrapulse-backend` healthy, `infrapulse-frontend` started) |

---

## 8. Remaining Limitations & Honesty Disclosure

- **Why live Gemini/Clef runs still show `No detailed explanation returned`:** Because **`gemini-decision-2`** and **`@cf/cloudflare/clef-flash`** are zero-output-token decision classifiers (`output_tokens: 0`), **they cannot emit per-photo natural-language visual observations or rationales**. This fix removes misleading hardcoded fallback prose and prepares the full contract, adapters, API, and UI to validate and display structured observations faithfully.
- **To obtain genuine photo-specific natural-language visual explanations in the future**, a separate architectural decision (outside this task's "no new AI provider" constraint) would be required to pair the decision classifier with an explicitly approved multimodal generative model outputting structured JSON matching `CriterionFinding` (`visual_observation`, `reason_flagged`, `evidence_refs`, `suggested_inspection_focus`, `uncertainty_or_limitation`).
- **Governance invariants preserved:** AI remains strictly advisory (`is_advisory: true`). Only an authorized `QUALITY_INSPECTOR` can record acceptance, rework, or rejection in `human_decisions`, and mandatory non-visual criteria cannot be bypassed.
- **Real-world accuracy caveat:** Uncalibrated provider probabilities are isolated inside `Technical details` and must never be interpreted as civil-engineering quality accuracy.
