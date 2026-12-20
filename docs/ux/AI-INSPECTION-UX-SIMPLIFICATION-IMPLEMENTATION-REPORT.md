# InfraPulse — AI Inspection UX Simplification & Automatic Screening Implementation Report

**Date:** 2026-12-20  
**Scope:** Work-Package Inspection experience (`AIScreeningPanel`, `HumanInspectionPanel`, `EvidenceChecklistPanel`)  
**Visual System:** Existing InfraPulse light drafting system (`DESIGN.md`) — no new visual identity introduced.

---

## 1. Problems Found in the Previous UI

1. **Technical jargon in default inspector view:** Raw dotted criterion identifiers (e.g., `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS`), raw enum codes (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`, `NOT_VISUALLY_VERIFIABLE`), provider IDs, execution numbers, token usage, latency, and policy versions appeared directly in the primary review workflow.
2. **Uncalibrated scores surfaced prominently:** Provider-reported choice probabilities / normalized scores (e.g., `78.0%`, `91.0%`) and probability distributions were displayed by default, risking non-technical reviewers misinterpreting uncalibrated scores as engineering accuracy.
3. **Competing action buttons:** A prominent `Run AI Screening` button remained visible even when automated screening had already completed, distracting inspectors from the primary task of reviewing evidence and recording the human inspection decision.
4. **Mixed visual vs. non-visual checks:** Non-visual requirements (core measurements, field instrument records, system checksums) were surfaced alongside raw `NOT_VISUALLY_VERIFIABLE` enum badges rather than clearly separated as manual checks not handled by photo AI.
5. **Noisy photo pills & technical status leakage:** Photo selector pills used abbreviated technical prefixes (`AI: 4 issues`), and error/disabled states leaked internal codes (`vision_timeout`, `AI_INSPECTION_DISABLED`).

---

## 2. Changes Implemented

No backend changes or database migrations were required; persisted enum values, RBAC rules, decision semantics, and automatic post-submission screening (`backend/app/api/v1/routers/evidence.py`) were preserved intact.

### 2.1 [AIScreeningPanel.tsx](../../frontend/src/features/coordination/AIScreeningPanel.tsx)
- **Plain-language outcome mapping (`OUTCOME_DISPLAY_MAP`):** Each persisted outcome maps strictly to a plain-language label paired with an icon and semantic badge color (never color alone):
  | Persisted Outcome | Display Label | Visual Treatment |
  | --- | --- | --- |
  | `VISIBLY_SATISFIED` | `No visible issue detected` | Muted light green (`#EDF6F0` / `#22543B`) + `checkCircle` icon (visually softer than human Approval Pine `Accepted` card) |
  | `VISIBLE_ISSUE` | `Potential issue detected` | Red/rose hazard badge + `alertTriangle` icon |
  | `INCONCLUSIVE` | `Unable to assess` | Amber badge + `clock` icon |
  | `INSUFFICIENT_EVIDENCE` | `Evidence insufficient` | Amber badge + `alertTriangle` icon |
  | `NOT_VISUALLY_VERIFIABLE` | `Additional verification required` | Neutral grey badge + `clipboardCheck` icon |
- **Finding rows:** Show only plain-language criterion name (`humanizeCriterionName()`), result badge (icon + text), short explanation (persisted `explanation` or plain-language fallback), photo filename reference, and `Verify directly as Quality Inspector`. No fabricated defect descriptions.
- **State clarity:**
  - Disabled: `AI screening unavailable for this project` (neutral grey, `eyeOff` icon, no spinner, no alarm; historical runs remain accessible in `Technical details`).
  - Pending: `Screening in progress` (neutral grey, `clock` icon, auto-polls every `2500ms`; explicitly states incomplete runs are never treated as clear).
  - Failed: `Screening incomplete` (`alertTriangle`, plain error message, keeps photo reviewable, direct `Retry screening` button for authorized `QUALITY_INSPECTOR` / `PROJECT_ADMINISTRATOR`).
  - Not yet run (enabled, active, non-terminal, QI/PA): compact secondary `Start screening` button (`skip_if_already_completed: true`).
  - Completed: **prominent `Run AI Screening` button removed**; quiet secondary `Re-screen photo` button moved inside collapsed `Technical details`.
  - Unsupported / non-visual catalog: `No automated photo checks for this item` (`clipboardCheck`).
- **Progressive disclosure (`Technical details`):** Single collapsed `<details>` section containing provider/model display, execution ID, run status & sequence, timestamp, latency, policy version, token count, error code (when failed), raw criterion identifiers + uncalibrated provider-reported scores & distributions (explicitly labelled uncalibrated), screening run history (`View #1`, `View #2`, `Return to latest`), and quiet `Re-screen photo` for authorized QI/PA on completed active non-terminal packages.
- **Separate non-visual section (`Additional verification required`):** Subtitled `Not checked by photo AI`, listing non-visual and deterministic specs with humanized evidence types (`Document or certificate`, `Instrument reading`, `Automatic system check`) and `Manual check` badges.

### 2.2 [HumanInspectionPanel.tsx](../../frontend/src/features/coordination/HumanInspectionPanel.tsx)
- Left column header simplified to `Evidence Review` with plain-language photo pills (`· Checking…`, `· Incomplete`, `· N potential issue(s)` instead of `· AI:`).
- Right column reordered strictly to:
  1. Submission & required-photos completeness summary (`Submission #N · Status`, `X of Y required photos (Z%)`, progress bar).
  2. AI screening status (`<AIScreeningPanel />`).
  3. Plain-language AI findings (`<AIScreeningPanel />`).
  4. `Additional verification required` (`<AIScreeningPanel />`).
  5. `HUMAN INSPECTION DECISION` (`Quality Inspector only` badge) — `selectedOutcome === null` default, confirmation dialog preserved, humanized `Accepted` / `Corrections required` labels, `inspector_id` moved into `<TechnicalDetails label="Decision reference">`, and API error alerts displaying plain `decisionApiError.message`.

### 2.3 [EvidenceChecklistPanel.tsx](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx)
- Aligned per-photo AI status pills with the exact plain-language vocabulary (`Screening pending`, `Additional verification required`, `AI screening unavailable`, `Screening in progress`, `Screening incomplete`, `N potential issue(s) detected`, `N check(s) unable to assess`, `No visible issue detected`).
- Added missing `pluralize` import from `./statusHelpers`.

### 2.4 Updated Frontend Tests
- [AIScreeningPanel.test.tsx](../../frontend/src/features/coordination/AIScreeningPanel.test.tsx) — Updated all affected tests to assert the plain-language default view, strict hidden-before-expand checks (`Execution ID:`, `vision_timeout`, `google_gemini`, `91.0%`), expanded `Technical details` interactivity, `Re-screen photo` placement, RBAC/archived restrictions, and QI independence on AI failure/disabled states.
- [P2PolishAndConsistency.test.tsx](../../frontend/src/features/coordination/P2PolishAndConsistency.test.tsx) — Updated pill expectation to `1. Trench Markout Photo · 4 potential issues` and confirmed `AI: 4 issues` is absent.
- [P0StructuralUx.test.tsx](../../frontend/src/features/coordination/P0StructuralUx.test.tsx) — Updated disabled AI expectation to `AI screening unavailable for this project` and kept negative checks against `AI_INSPECTION_ENABLED`.
- [CoordinationPage.test.tsx](../../frontend/src/features/coordination/CoordinationPage.test.tsx) — Updated humanized assertions (`Decision saved: Accepted`, `Package already decided elsewhere.`, `Submission #2 · Submitted`, `Viewing earlier submission (#1 · Superseded)`, `Read-only historical record`).

---

## 3. Jakob's Law & Usability Principles Applied

- **Jakob's Law:** Familiar two-column enterprise review layout (evidence viewer on the left, structured review and decision panel on the right), conventional tabs, collapsible `<details>` disclosure, and clear primary vs. secondary button hierarchy.
- **Visibility of system status:** Clear neutral/amber/red/green badges paired with icons and text for `Screening in progress`, `Screening incomplete`, `AI screening unavailable for this project`, and completed outcomes.
- **Match between system and real world:** Civil-engineering/inspection terminology (`Work-area preparation` / spec name, `Potential issue detected`, `Manual check`, `Corrections required`) replaces backend identifiers and raw probability jargon.
- **Recognition rather than recall:** Photo filename, checklist requirement, and completeness summary sit adjacent to AI findings and directly above the human decision card.
- **Minimalist design & progressive disclosure:** Technical diagnostics, uncalibrated scores, and historical runs are preserved for authorized review without cluttering the default workflow.
- **Consistency & standards:** Identical plain-language status labels across `EvidenceChecklistPanel`, `HumanInspectionPanel`, and `AIScreeningPanel`.

---

## 4. Before / After Interface Structure

| Area | Before | After |
| --- | --- | --- |
| Default AI header | `AI Visual Screening` + `AI ADVISORY — NON-BINDING` + prominent `Run AI Screening` | `AI Screening` + `Advisory only — inspector verifies` (no prominent trigger when completed) |
| Finding outcome labels | Raw enums (`VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, `INSUFFICIENT_EVIDENCE`) | Plain labels with icon + color (`No visible issue detected`, `Potential issue detected`, `Unable to assess`, `Evidence insufficient`) |
| Criterion identifiers & scores | Shown inline in default view (`ROAD_RESTORATION...`, `78.0%`, `Distribution:`) | Hidden behind single collapsed `Technical details` section, explicitly marked uncalibrated |
| Non-visual requirements | Tagged `NOT_VISUALLY_VERIFIABLE` alongside visual findings | Separate `Additional verification required` section (`Not checked by photo AI`, `Manual check`) |
| Re-screening completed photo | Prominent button next to heading | Quiet secondary `Re-screen photo` inside `Technical details` (QI/PA, active, non-terminal only) |
| Photo selector pills | `· AI: 4 issues` | `· 4 potential issues`, `· Checking…`, `· Incomplete` |
| Human decision ledger | Raw enum tokens (`SIGNED · ACCEPTED`, `inspector_id` inline) | Humanized `Accepted` / `Corrections required`, `inspector_id` inside `Decision reference` |

---

## 5. Automatic Screening Behavior

Already implemented and preserved unchanged in `backend/app/api/v1/routers/evidence.py` (`submit-for-inspection`):
- When `AI_INSPECTION_ENABLED=True` and submission transitions to `SUBMITTED_FOR_INSPECTION`, the backend schedules `ai_service.screen_submission_evidence_background(...)` via **FastAPI `BackgroundTasks`**.
- Returns `ai_screening_queued=True` and uses advisory-lock deduplication + `skip_if_already_completed` to avoid duplicate runs.
- AI screening never writes to `human_decisions` or mutates `work_packages.status`.
- **Important limitation:** FastAPI `BackgroundTasks` runs **in-process** and is **not a durable queue** (a backend container restart mid-run can interrupt an in-flight screening task; pending/incomplete runs remain visible as incomplete and never resolve as clear). No Redis/Celery/external queue was added, per MVP architecture rules.
- Repository defaults in `.env.example` and `docker-compose.yml` remain `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false`.

---

## 6. Role & Permission Verification

| Role / Project State | Observed / Tested Behavior |
| --- | --- |
| `QUALITY_INSPECTOR` (active, `UNDER_INSPECTION`) | Views plain-language findings & `Technical details`; sees `Start screening` (when not run), `Retry screening` (when failed), or quiet `Re-screen photo` inside `Technical details` (when completed); can record `Accepted` / `Corrections required` via confirmation dialog regardless of AI status. |
| `PROJECT_ADMINISTRATOR` (active, non-terminal) | Can view findings and trigger screening when enabled; cannot record human inspection decisions. |
| `FIELD_ENGINEER` | Read-only AI findings and status pills; zero screening trigger buttons; cannot record human inspection decisions. |
| `CONTRACTOR_SUPERVISOR` | Cannot trigger screening or record human inspection decisions. |
| Terminal (`ACCEPTED`) or `ARCHIVED` project | Zero screening trigger buttons (`Start screening`, `Retry screening`, `Re-screen photo`), verified both in unit tests and live on `ACCEPTED` package `Surface Reinstatement — East Junction`. |

---

## 7. Verification Results

Exact results observed after final edits:

### Frontend
| Check | Status | Details |
| --- | --- | --- |
| `npm run typecheck` (`tsc -b --noEmit`) | **PASS** | Zero errors (run before test-only edits; `npm run build` also ran `tsc -b` cleanly after all edits). |
| `npm run lint` (`eslint .`) | **PASS** | Zero errors. |
| `npm run build` (`tsc -b && vite build`) | **PASS** | Built in `913ms`. |
| `AIScreeningPanel.test.tsx` | **PASS** | `8/8` passed. |
| `P0StructuralUx.test.tsx` | **PASS** | `6/6` passed. |
| `P2PolishAndConsistency.test.tsx` | **PASS** | `7/7` passed. |
| `CoordinationPage.test.tsx` (history test re-run after assertion edit) | **PASS** | `displays chronological submission history...` passed (`1974ms`). Earlier targeted run passed `24/25`. |
| `CoordinationPage.test.tsx:1129` (`allows assigned FIELD_ENGINEER to Start Work...`) | **FAIL (pre-existing timeout)** | Hit Vitest's default `5000ms` limit (`5028ms` standalone; unrelated multi-role test, not weakened or modified). |
| Full `npm test -- --run` (initial run prior to final assertion edits) | **PARTIAL** | `201 passed / 6 failed` across `42` files (5 of 6 failures were stale pre-redesign text assertions fixed and individually re-verified above; 1 was the pre-existing `CoordinationPage.test.tsx:1129` timeout). Full 42-file suite was **NOT RE-RUN** after the final test-file assertion edits. |

### Backend
| Check | Status | Details |
| --- | --- | --- |
| `pytest backend/tests/test_ai_inspection_api.py backend/tests/test_ai_orchestration_unit.py -q` | **PASS** | `10 passed in 29.57s`. |
| `alembic check` | **NOT RUN** | No backend/model/migration files modified. |

### Docker & Live Browser QA (`http://localhost:5173`)
- `docker compose up -d --build frontend`: **PASS** — frontend container rebuilt and started; `infrapulse-db`, `infrapulse-seaweedfs`, and `infrapulse-backend` healthy.
- Read-only `QUALITY_INSPECTOR` walkthrough (via temporary account `qa-visual-18eabe2a@infrapulse-qa.com`, deactivated immediately afterward with `0` active sessions while preserving append-only `audit_events`):
  - **Desktop `1440×900` (`UNDER_INSPECTION` — `Trench Excavation — North Corridor`):** **PASS** — Two-column layout and exact right-column order verified; zero raw dotted IDs, percentages, `Model confidence`, `Distribution:`, `google_gemini`, or prominent `Run AI Screening` button in default collapsed view. Observed `4 checks unable to assess` / `Evidence insufficient` (Photo 1), `1 potential issue detected` / `Potential issue detected` (Photos 2 & 3), and `Additional verification required` (`Not checked by photo AI`, `Manual check`) on Photo 3.
  - **`Technical details` expanded:** **PASS** — Displayed `Google Gemini Decision 2 (gemini-decision-2)`, `Execution ID`, `Run status: #1 · COMPLETED`, timestamp, latency (`1712 ms` / `1595 ms`), policy `2026-12-v2`, token count, uncalibrated provider scores + distributions, `Screening history (1)`, and quiet `Re-screen photo` footer button.
  - **Decision modal (no save):** **PASS** — Neither radio preselected initially; `Record inspection decision` disabled until selecting `Accept completed work`; confirmation modal opened and cancelled cleanly without mutating state.
  - **Mobile `390×844`:** **PASS** — `0` horizontally overflowing elements (`body` / `main` `375.2px` inside `390px`), single-column stacking readable.
  - **Desktop `1440×900` (`ACCEPTED` — `Surface Reinstatement — East Junction`):** **PASS** — Host screenshot (`final_step_47.png`) confirms distinct Approval Pine `Accepted` card, `Decision reference` disclosure, `Remarks: GOOD`, `Cloudflare Workers AI (@cf/cloudflare/clef-flash)` inside `Technical details`, and `0` AI screening trigger buttons across Photos 1–3.
  - **Console / Network:** `0` console errors and `0` failed network requests (`status >= 400`) across 50 requests after sign-in.

---

## 8. Remaining Limitations & Minor Observations

1. **No sample of `No visible issue detected` in inspected live DB packages:** Both live packages inspected had `Potential issue detected`, `Unable to assess`, or `Evidence insufficient` findings; the muted-green `No visible issue detected` badge was verified via unit tests (`AIScreeningPanel.test.tsx`) rather than side-by-side live against the human `Accepted` card.
2. **Long criterion title badge wrapping:** Longer criterion names push their status badge onto a second line on narrow right-column widths.
3. **UUID mid-token wrapping:** `Execution ID` inside `Technical details` wraps mid-character via `break-all`.
4. **Location `Re-evaluate` button on `ACCEPTED` package:** While AI screening triggers are hidden on `ACCEPTED`, the existing geofence `Re-evaluate` button in `Evidence Review` remains visible (out of scope for this AI screening UX task).
5. **Column height asymmetry when expanded:** Expanding `Technical details` adds vertical height to the right column only, leaving open canvas space beneath the left `Evidence Review` panel.
6. **Non-visual requirement submission status:** Non-visual checklist specs are surfaced cleanly as `Manual check`, but separate document/instrument attachment tracking is not modeled separately from checklist photo items.
7. **In-process background screening:** FastAPI `BackgroundTasks` is non-durable across server restarts.
8. **Pre-existing test timeout:** `CoordinationPage.test.tsx:1129` exceeds Vitest's default `5000ms` timeout (`5028ms` standalone) and remains untouched.
