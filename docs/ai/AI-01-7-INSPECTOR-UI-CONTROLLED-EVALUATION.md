# AI-01.7: Inspector UI & Controlled Evaluation

**Phase:** AI-01.7 — Inspector UI & Controlled Evaluation  
**Branch:** `v4.0`  
**Feature Flags:** `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`  
**Completion Status:** **COMPLETE (Local Stack, Alembic, SeaweedFS, Frontend, & Full Backend Integration PASS; Live Cloudflare Clef API Calls Intentionally Withheld under `AI_INSPECTION_ENABLED=false`)**

---

## 1. Implementation Summary

AI-01.7 integrates the advisory **AI Visual Screening** interface directly into the existing Quality Inspector evidence review workspace (`HumanInspectionPanel.tsx`), connects it cleanly to the AI-01.6 backend screening APIs (`POST` and `GET /api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening`), enriches the backend screening response schemas with authoritative catalog criterion metadata (`criteria_specs`, `criterion_catalog_supported`, `ai_inspection_enabled`) so the UI never fabricates criterion names or verification methods, and executes controlled mock-provider evaluation across frontend and backend suites.

The human inspection workflow (`HumanInspectionPanel` sign-off ledger, `HumanInspectionService`, `INSPECTION_DECIDE`) remains strictly separate and authoritative.

---

## 2. Files Created & Modified (AI-01.7)

### Added

- `frontend/src/features/coordination/AIScreeningPanel.tsx` — Inspector advisory screening UI component (execution status handling, criterion-level findings, non-visual vs visual distinction, screening history switcher, disabled/unsupported handling, permission-gated `Run AI Screening` / `Retry AI Screening` controls, and non-binding advisory disclaimer).
- `frontend/src/features/coordination/AIScreeningPanel.test.tsx` — Component and split-pane separation tests (`4` tests covering `COMPLETED`, `PENDING`, `FAILED` + Retry, disabled/unsupported states, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, role/archive visibility, and `HumanInspectionPanel` independence).
- `docs/ai/AI-01-7-INSPECTOR-UI-CONTROLLED-EVALUATION.md` — This AI-01.7 deliverable and controlled evaluation report.

### Modified

- `backend/app/schemas/ai_inspection.py` — Added `InspectionCriterionSpecRead` plus `ai_inspection_enabled`, `activity_code`, `requirement_code`, `criterion_catalog_supported`, and `criteria_specs` to `AIScreeningExecutionResponse` and `AIScreeningHistoryResponse`.
- `backend/app/ai/services/inspection_service.py` — Populated catalog-resolved `criteria_specs` (both `VISUAL` and `INSTRUMENT_OR_DOCUMENT` / `DETERMINISTIC` specs via `DEFAULT_CRITERION_CATALOG`) and `ai_inspection_enabled` without modifying database tables or provider requests.
- `backend/app/api/v1/routers/ai_inspection.py` — Passed `Settings` into `list_screening_history()` so `ai_inspection_enabled` reflects live backend configuration.
- `backend/tests/test_ai_orchestration_unit.py` — Added assertions verifying `criteria_specs` verification-method separation (`VISUAL` + `INSTRUMENT_OR_DOCUMENT`), `ai_inspection_enabled`, and `criterion_catalog_supported`.
- `frontend/src/types/workPackage.ts` — Added TypeScript contracts matching backend AI screening schemas without `any`.
- `frontend/src/services/workPackageApi.ts` — Added `getEvidenceAIScreeningHistory()` and `triggerEvidenceAIScreening()` using the shared `apiRequest` client.
- `frontend/src/services/workPackageApi.test.ts` — Added unit tests for AI screening `GET`/`POST` routes, empty trigger body invariant, and `503 AI_INSPECTION_DISABLED` handling.
- `frontend/src/features/coordination/HumanInspectionPanel.tsx` — Integrated `<AIScreeningPanel />` above the physically separate `HUMAN INSPECTION DECISION` ledger (preserving `ScreeningAdvisory.tsx` for existing presentation contract tests).

---

## 3. Frontend Architecture & UI Integration

- **Placement:** Rendered inside `HumanInspectionPanel.tsx` above the `HUMAN INSPECTION DECISION` section, keyed by `activeEvidenceId` so switching evidence slides or submission cycles resets local view selection cleanly.
- **TanStack Query Integration:**
  - Queries `['evidence-ai-screening', projectId, evidenceId]` via `workPackageApi.getEvidenceAIScreeningHistory`.
  - Triggers screening via `useMutation` calling `workPackageApi.triggerEvidenceAIScreening` (no body parameters) and invalidating both `['evidence-ai-screening', projectId, evidenceId]` and `['project-audit-events', projectId]` on both success and error (since failed attempts persist `FAILED` findings and `AI_SCREENING_FAILED` audit events).
- **Criteria & Verification Method Separation:**
  - Visual findings (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`) are matched against backend `criteria_specs`, rendering genuine `confidence` / `outcome_probabilities` / `explanation` only when non-null.
  - Non-visual criteria (`INSTRUMENT_OR_DOCUMENT`, `DETERMINISTIC`) render in a dedicated `Non-Visual & Deterministic Criteria` section as `NOT_VISUALLY_VERIFIABLE` with an explicit statement that photographs cannot verify concrete strength, compaction density, exact trench depth, asphalt thickness, electrical continuity, or pipeline pressure.
- **No Fabricated Data:** Absent `model_version`, `confidence`, `outcome_probabilities`, `explanation`, `latency_ms`, and `usage` fields are omitted rather than invented.

---

## 4. Backend API Integration Details

- **`GET /api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening`:** Enforces `Permission.EVIDENCE_READ` + contractor/engineer scoping; returns `ai_inspection_enabled`, catalog `criteria_specs`, `criterion_catalog_supported`, `latest_finding`, and deterministic `findings` history.
- **`POST /api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening`:** Enforces `Permission.AI_SCREENING_RUN` (`QUALITY_INSPECTOR` / `PROJECT_ADMINISTRATOR` only); rejects client provider/image/prompt overrides (`422`); enforces `AI_INSPECTION_ENABLED` (`503 AI_INSPECTION_DISABLED`) before creating rows or invoking providers.

---

## 5. Security & Privacy Verification

- Zero Cloudflare credentials (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`) or backend secrets appear in `frontend/` (`VITE_` env or API schemas).
- Browser receives only authorized, normalized `AIFindingRead` DTOs and catalog `InspectionCriterionSpecRead` entries — never raw provider payloads, S3 object keys, presigned URLs, or GPS coordinates.
- No AI credentials or evidence bytes are persisted in `localStorage` or `sessionStorage`.
- Backend remains authoritative on RBAC, scope, and feature flags; UI hides `Run AI Screening` for contractor roles and archived projects as convenience only.

---

## 6. Human Inspection Separation Verification

- Displayed verbatim disclaimer: *"AI-generated visual findings are advisory only. Final quality acceptance or rejection must be determined by an authorized human Quality Inspector."*
- Zero AI buttons or shortcuts interact with `recordInspectionDecision`, `human_decisions`, `work_packages.status`, or milestone/payment transitions.
- Verified in `AIScreeningPanel.test.tsx` inside `<HumanInspectionPanel />` that when AI screening is disabled or `FAILED` (`vision_timeout`), Quality Inspector controls (`Record Inspection Decision`) remain enabled and independent.

---

## 7. Database, Storage & Live Integration Results

- **Docker Compose Stack (`docker compose up -d --build`, `docker compose ps`):** All four containers running (`infrapulse-db` PostGIS 17-3.7 healthy, `infrapulse-seaweedfs` 4.56 healthy, `infrapulse-backend` healthy with `AI_INSPECTION_ENABLED=False` and `VISION_ENABLED=False`, `infrapulse-frontend` up on port `5173`).
- **Alembic Dev DB (`infrapulse`):** Upgraded cleanly to `d707e4385b03 (head)`; `alembic -c backend/alembic.ini check` reports `No new upgrade operations detected.` Row counts remain clean (`users: 14`, `projects: 4`, `evidence: 8`, `ai_findings: 0`).
- **Alembic Test DB (`infrapulse_test`) & Runtime Grants:** Executed `downgrade af4297707628` → `upgrade head` → `alembic check` (`No new upgrade operations detected.`); verified `infrapulse_runtime` grants on `public.ai_findings` (`DELETE`, `INSERT`, `SELECT`, `UPDATE`). Post-test `infrapulse_test` cleanup confirmed clean (`users: 0`, `projects: 0`, `evidence: 0`, `ai_findings: 0`).
- **Live PostgreSQL + SeaweedFS + FastAPI Integration (`pytest`):**
  - `backend/tests/test_ai_evidence_preparation.py` verified private SeaweedFS upload, SHA-256 & byte-size check, EXIF stripping, and original S3 object immutability against running SeaweedFS (`localhost:8333`).
  - `backend/tests/test_ai_inspection_api.py` verified RBAC (`403` for contractor/field engineer, `422` client payload override rejection), `503 AI_INSPECTION_DISABLED` when `AI_INSPECTION_ENABLED=false`, PostgreSQL `pg_advisory_xact_lock` monotonic `evaluation_sequence` `[1, 2, 3, 4]` across 4 concurrent threads, sanitized failure persistence, and complete `human_decisions` independence against live PostgreSQL.
- **Browser Landing Verification (`http://localhost:5173`):** Verified via live browser inspection that the rebuilt frontend serves `/login` (HTTP 200) cleanly with zero console errors or failed JS/CSS asset requests. (Authenticated browser walkthrough of an active Quality Inspector review screen remains covered by component/integration tests in `AIScreeningPanel.test.tsx` + `CoordinationPage.test.tsx` without entering credentials.)

---

## 8. Executed Commands & Observed Results

All checks below ran **after final edits**:

| Area | Exact Command | Observed Output | Status |
|---|---|---|---|
| Frontend TypeScript | `Push-Location frontend; npm run typecheck; Pop-Location` | Exit `0` (`tsc -b --noEmit`) | **PASS** |
| Frontend ESLint | `Push-Location frontend; npm run lint; Pop-Location` | Exit `0` (`eslint .`) | **PASS** |
| Frontend Vitest (full suite) | `Push-Location frontend; npm test -- --run; Pop-Location` | `Test Files 31 passed (31)`, `Tests 132 passed (132)` in `94.90s` | **PASS** |
| Frontend Production Build | `Push-Location frontend; npm run build; Pop-Location` | Exit `0` (`vite v8.4.1`, 172 modules, `built in 958ms`) | **PASS** |
| Backend AI Live + Unit Suite | `$aiTests = Get-ChildItem backend/tests/test_ai_*.py \| ForEach-Object { $_.FullName }; backend/.venv/Scripts/python.exe -m pytest $aiTests -v` | `41 passed, 2 warnings in 132.61s` | **PASS** |
| Backend Full Suite (DB + SeaweedFS + API) | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | `179 passed, 2 warnings in 354.74s` | **PASS** |
| Backend Ruff | `backend/.venv/Scripts/python.exe -m ruff check backend` | `All checks passed!` | **PASS** |
| Backend Mypy | `backend/.venv/Scripts/python.exe -m mypy backend/app` | `Success: no issues found in 134 source files` | **PASS** |
| Alembic Head & Model Sync (dev DB) | `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current` / `check` | `d707e4385b03 (head)` / `No new upgrade operations detected.` | **PASS** |
| Alembic Round-Trip & Runtime Grants (`infrapulse_test`) | `ALEMBIC_DB_NAME=infrapulse_test` `downgrade af4297707628` → `upgrade head` → `check` + table grants query | `No new upgrade operations detected.`; `infrapulse_runtime` grants: `['DELETE', 'INSERT', 'SELECT', 'UPDATE']` | **PASS** |
| Docker Compose Build, Config & Stack Health | `docker compose config --quiet`; `docker compose up -d --build`; `docker compose ps` | Exit `0`; `db`, `seaweedfs`, `backend` healthy, `frontend` up; container flags `AI_INSPECTION_ENABLED=False`, `VISION_ENABLED=False` | **PASS** |
| Live Browser Frontend Smoke Check | Browser navigation to `http://localhost:5173` | Loaded `/login` cleanly with 0 failed asset loads | **PASS** |
| Live Cloudflare Clef Inference | Intentionally withheld | `AI_INSPECTION_ENABLED=false`; zero external API calls | **NOT VERIFIED** |

---

## 9. Controlled Evaluation Matrix (Mock / Test Providers Only)

*Note: All evaluation entries below used controlled in-memory test fixtures and deterministic mock/fake providers (`test_mock_provider`, `_RecordingFakeProvider`, `httpx.MockTransport`). They validate software behavior and safety boundaries — **not** real-world Cloudflare Clef model accuracy or engineering compliance.*

| # | Test Case | Expected Outcome | Actual Outcome | Provider Type | Layer | Result |
|---|---|---|---|---|---|---|
| 1 | `VISIBLY_SATISFIED` & `VISIBLE_ISSUE` criterion findings | Visual findings rendered with catalog name, `VISUAL` method, optional confidence | Rendered accurately; omitted absent `model_version` & `explanation` | Mock (`AIScreeningPanel.test.tsx`, `test_ai_orchestration_unit.py`) | UI + Orchestration | **PASS** |
| 2 | `INCONCLUSIVE` & `INSUFFICIENT_EVIDENCE` outcomes | Displayed clearly without implying pass/defect-free | Rendered distinct ambiguity/evidence notices | Mock (`AIScreeningPanel.test.tsx`, `test_ai_contracts.py`) | UI + Contracts | **PASS** |
| 3 | Non-visual / unsupported criteria (`INSTRUMENT_OR_DOCUMENT`, `DETERMINISTIC`, unknown req) | Excluded from AI request; UI shows `NOT_VISUALLY_VERIFIABLE` & unsupported banner; service fails 422 + `FAILED` | Verified in `criteria_specs` and UI; unsupported fails closed | Mock + Catalog (`test_ai_orchestration_unit.py`, `AIScreeningPanel.test.tsx`) | Domain + API + UI | **PASS** |
| 4 | Provider timeout (`VisionTimeoutError`) & upstream HTTP `401`/`403`/`429`/`5xx`/malformed JSON | Safe `FAILED` status (`vision_timeout` -> 504), no blind read-timeout/5xx retry, sanitized error text, Retry button offered to QI | All error paths mapped cleanly & tested | `httpx.MockTransport` + Mock (`test_ai_cloudflare_provider.py`, `test_ai_orchestration_unit.py`, `AIScreeningPanel.test.tsx`) | Adapter + Orchestration + UI | **PASS** |
| 5 | `PENDING` / interrupted execution & repeated screening history | `PENDING` never renders findings; history preserves `#1` and `#2` deterministically without overwriting | `#1` and `#2` selectable in history; `PENDING` hides criterion findings | Mock (`test_ai_orchestration_unit.py`, `AIScreeningPanel.test.tsx`) | Orchestration + UI | **PASS** |
| 6 | Evidence hash mismatch, missing object, unsupported MIME/image size | Fail closed pre-provider (`409` integrity mismatch, `422` invalid image); original bytes immutable | Verified in unit & prep suites (`test_ai_orchestration_unit.py`, `test_ai_image_prep_and_context.py`) | In-Memory Storage (`_FakeStorage`) | Infrastructure + Orchestration | **PASS** |
| 7 | Feature flag disabled (`AI_INSPECTION_ENABLED=false`) & unauthorized RBAC / archived project | Backend returns `503 AI_INSPECTION_DISABLED` with 0 DB writes / 0 provider calls; FE/CS get `403` on trigger; UI hides button & shows disabled banner | Verified in API client, FastAPI route unit test, and UI tests | Mock + FastAPI `TestClient` | API + UI | **PASS** |
| 8 | Concurrent `evaluation_sequence` (`pg_advisory_xact_lock`) & real DB `HumanInspectionService` isolation | Monotonic `[1,2,3,4]` in Postgres threads; human decision independent in Postgres | Verified across 4 concurrent threads against live PostgreSQL + SeaweedFS (`test_ai_inspection_api.py`) and UI split-pane checks (`AIScreeningPanel.test.tsx`) | Live PostgreSQL + SeaweedFS (`test_ai_inspection_api.py`) | Database + API + UI | **PASS** |

---

## 10. Operational Procedure & Conditions Before Enabling AI Screening

Keep `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false` until an authorized operator approves live Cloudflare Workers AI testing:

1. Re-confirm container health (`docker compose ps`) and clean Alembic state (`alembic -c backend/alembic.ini check`).
2. Obtain explicit operator authorization before setting `AI_INSPECTION_ENABLED=true` and evaluating `@cf/cloudflare/clef-flash` on authorized non-sensitive test images.

---

## 11. Known Limitations & Unresolved Issues

- **No Live Cloudflare Clef Evaluation:** Real Cloudflare Workers AI inference was intentionally not executed (`AI_INSPECTION_ENABLED=false`).
- **Live Browser Scope:** Verified landing/login shell against running Docker frontend (`http://localhost:5173`); interactive authenticated review UI flows were verified via component/mocked integration tests (`AIScreeningPanel.test.tsx`, `CoordinationPage.test.tsx`).
- **Single-Image Screening Scope per Execution:** `AIInspectionService` prepares and submits the selected single evidence photo (`image_ref="img-1"`).
- **Large Frontend Vendor Chunk Warning:** Vite production build emits an informational bundle-size notice (`dist/assets/index-DBOTkES6.js` 1,231.09 kB raw / 312.04 kB gzip) pre-existing from Leaflet/app dependencies.

---

## 12. Feature Flags, Git Branch & Final Status

- **Feature Flags:** Confirmed `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false` in `backend/app/core/config.py`, `.env.example`, `docker-compose.yml`, and the live `infrapulse-backend` container.
- **Git Branch & Cleanliness:** Branch `v4.0` preserved; zero commits, pushes, branch switches, or `.env` modifications performed.
- **Final Statement:** **AI-01.7 is COMPLETE** — frontend AI Visual Screening UI, TypeScript contracts, API client wiring, additive backend criterion metadata, Alembic `d707e4385b03` upgrade/round-trip + `infrapulse_runtime` grants, live Docker Compose stack (`db`, `seaweedfs`, `backend`, `frontend`), full backend test suite (`179 passed`), full frontend checks (`typecheck`, `lint`, `132` Vitest tests across `31` files, production `vite build`), `ruff`, `mypy`, and browser `/login` verification all **PASS**; real Cloudflare Clef inference remains intentionally `NOT VERIFIED` until explicitly enabled under `AI_INSPECTION_ENABLED=true`.
