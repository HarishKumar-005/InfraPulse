# AI-01.10 — Inspection Criteria Refinement & Real-World Validation Report

**Branch:** `v4.0`  
**Phase:** AI-01.10 — Inspection Criteria Refinement & Real-World Validation  
**Date:** 2026-12-14  
**Feature Flags:** `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`  
**External API Policy:** Strictly **offline** (zero additional Cloudflare inference calls incurred during AI-01.10; all live model data reflects persisted AI-01.8 / AI-01.9 runs plus new local CPU ONNX runs).  

---

## 1. Initial Repository Audit

Pre-edit inspection across `backend/app/ai/`, `backend/app/core/config.py`, `backend/app/models/ai_finding.py`, `backend/app/api/v1/routers/ai_inspection.py`, `frontend/src/features/coordination/AIScreeningPanel.tsx`, `AI-01-8-Pilot-Images/`, `evidences/`, and `docs/ai/AI-01-9-*` established:
1. **Architecture & Boundaries:** The three-layer modular monolith, SeaweedFS private S3 storage, SHA-256 verification, in-memory derivative preparation (`AI-01.4`), `CloudflareClefProvider`, `AIInspectionService`, `ai_findings` JSONB persistence, and exclusive `QUALITY_INSPECTOR` `human_decisions` isolation are cleanly separated.
2. **Real-World Image Deficit:** `evidences/` is empty (`0` files). `AI-01-8-Pilot-Images/` contains only **6** real-world photographs (`1` excavation safety `.jpg`, `2` underground installation `.jfif`, `3` road restoration `.jfif`).
3. **AI-01.8 Filename-Swap Defect Discovered:** Cross-checking pixel dimensions in PostgreSQL `evidence` against `AI-01-8-Pilot-Images/` proved that `road.jfif` (`1011x675`, SHA-256 prefix `c76ff3d9a7e6` — showing two large open centerline potholes) was mistakenly labeled/uploaded as `road_before_resurface.jpg` (`BEFORE_RESTORATION`, `fe75e121378b`), whereas `restored road.jfif` (`900x549`, `2ed46f87ab5c` — half-primed mountain tack coat) was uploaded as `restored_road_potholes.jpg` (`COMPLETED_SURFACE`, `117f21b0e950`). On the true pothole photograph, `@cf/cloudflare/clef-flash` had actually returned `VISIBLE_ISSUE` (`54.0%`).
4. **Provisional AI-01.9 Labels:** All 15 synthetic records in `AI-01-9-EVALUATION-LABELS.csv` remain `PROVISIONAL_VISUAL_INSPECTION` (`human_verified_outcome` empty) without qualified civil-engineering sign-off.

---

## 2. Existing Criteria (`2026-12-v1`) and Identified Weaknesses

1. **`ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING`:** Combined perimeter barricades, trench-wall shoring/benching, and spoil-pile setback into a single question. On synthetic `IMG-008` (`08_trench_barricades.png`), barricades were present while upper earthen walls lacked shoring, splitting `@cf/cloudflare/clef-flash` (`VISIBLY_SATISFIED`) vs `@cf/cloudflare/clef-2` / `@cf/google/gemma-4-26b-a4b-it` (`VISIBLE_ISSUE`).
2. **`ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS`:** Combined paving completion, absence of potholes/cracks, flushness, and joint sealing, collapsing active half-width paving (`IMG-004`), open potholes (`IMG-002`), and alligator cracking (`IMG-003`) into one undifferentiated finding and biasing Gemma-4 to hallucinate absent *"perimeter joints"* on mid-lane cracks (`IMG-003`).
3. **`UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.ALIGNMENT_AND_COUPLERS` & `WARNING_TAPE_LAYER.TAPE_CONTINUITY`:** Combined structural damage and alignment, and lacked explicit instructions preventing backfilled trenches (`IMG-015`) from being misclassified as defective (`@cf/cloudflare/clef-2` -> `VISIBLE_ISSUE`).

---

## 3. Final Refined Criterion Catalog (`2026-12-v2`)

Implemented in [`backend/app/ai/domain/criteria.py`](../../backend/app/ai/domain/criteria.py) (`DEFAULT_CRITERION_POLICY_VERSION = "2026-12-v2"`, synced to `backend/app/core/config.py`, `.env.example`, and `docker-compose.yml`), keeping all `INSTRUMENT_OR_DOCUMENT` checks strictly separate and historical `2026-12-v1` `ai_findings` readable:

| Activity & Requirement | Refined Visual Criteria (`VerificationMethod.VISUAL`) | Non-Visual Criteria (`INSTRUMENT_OR_DOCUMENT`) |
|---|---|---|
| `ROAD_CUTTING.TRENCH_MARKOUT` | `CORRIDOR_MARKINGS_VISIBLE` | — |
| `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY` | `BARRIERS_AND_CONES`, `TRENCH_SHORING`, `SPOIL_SETBACK`, `WARNING_SIGNAGE` | — |
| `ROAD_CUTTING.TRENCH_COMPLETION` | `SIDEWALLS_AND_SUBGRADE` | `EXACT_DEPTH_MEASUREMENT` |
| `UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING` | `BEDDING_COVERAGE` *(backfill -> `INSUFFICIENT_EVIDENCE`)* | `COMPACTION_DENSITY` |
| `UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT` | `CONDUIT_ARRANGEMENT`, `CONDUIT_PHYSICAL_CONDITION` | — |
| `UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER` | `TAPE_VISIBILITY_AND_CONTINUITY` *(tape visible -> `VISIBLY_SATISFIED`; open & absent -> `VISIBLE_ISSUE`; backfilled -> `INSUFFICIENT_EVIDENCE`)* | — |
| `ROAD_RESTORATION.BEFORE_RESTORATION` | `PREPARED_BOUNDARY`, `CLEAN_BASE_SURFACE` | `SUBBASE_COMPACTION` |
| `ROAD_RESTORATION.COMPLETED_SURFACE` | `SURFACE_COMPLETION`, `PAVEMENT_INTEGRITY`, `JOINTS_AND_FLUSHNESS` | `PAVEMENT_THICKNESS_CORE` |
| `ROAD_RESTORATION.FINAL_WIDE_VIEW` | `CORRIDOR_SURFACE_CONTINUITY`, `CORRIDOR_EQUIPMENT_CLEARANCE` | — |

---

## 4. Outcome Definitions and Policy Changes

Canonical non-overlapping definitions were added in [`backend/app/ai/domain/vocabulary.py`](../../backend/app/ai/domain/vocabulary.py) (`OUTCOME_SEMANTICS`, `get_outcome_semantics`), exposed via [`backend/app/ai/domain/policy.py`](../../backend/app/ai/domain/policy.py), and aligned in [`backend/app/ai/providers/cloudflare_clef.py`](../../backend/app/ai/providers/cloudflare_clef.py) (`CLEF_PROMPT_VERSION = "clef-prompt-v2"`):
- **`VISIBLY_SATISFIED`:** Required visual condition is sufficiently observable in the photo and appears visibly satisfied.
- **`VISIBLE_ISSUE`:** Specific, identifiable visible condition conflicts with the inspection requirement.
- **`INCONCLUSIVE`:** Relevant visual information is present, but visual ambiguity prevents reliably determining satisfaction vs. issue *(removed overlapping "partially obscured" wording)*.
- **`INSUFFICIENT_EVIDENCE`:** Missing detail, obstruction, backfill/concealment, poor framing, blur, or out-of-frame view renders photographic verification unsuitable.
- **`NOT_VISUALLY_VERIFIABLE`:** Condition cannot be established through photography (depth, compaction, thickness, strength, electrical continuity) and requires instruments, documents, or deterministic checks.

---

## 5. Dataset Inventory & 6. Synthetic vs. Real-World Breakdown

All artifacts are generated reproducibly by [`docs/ai/AI-01-10-RESULTS/recompute_ai_01_10_validation.py`](AI-01-10-RESULTS/recompute_ai_01_10_validation.py) into [`docs/ai/AI-01-10-RESULTS/`](AI-01-10-RESULTS/) without overwriting AI-01.9 files:

- **Synthetic Dataset (`n = 15`, [`synthetic_dataset_v2_reassessment.csv`](AI-01-10-RESULTS/synthetic_dataset_v2_reassessment.csv)):** `5` `ROAD_RESTORATION`, `5` `ROAD_CUTTING`, `5` `UNDERGROUND_CABLE_INSTALLATION` PNGs (`1672x940`/`1672x941`, `0` EXIF/GPS, `0` duplicates).
- **Real-World Dataset (`n = 6`, [`real_world_dataset_inventory.csv`](AI-01-10-RESULTS/real_world_dataset_inventory.csv)):**
  - `RW-001`: `Trench_safety...jpg` (`960x1440`, `ROAD_CUTTING`, `SUITABLE_LIMITED_FRAME`, provisional `INSUFFICIENT_EVIDENCE`; live Cloudflare `NOT_RUN_OFFLINE_CONSTRAINT`).
  - `RW-002`: `pipe.jfif` (`980x670`, `UNDERGROUND_CABLE_INSTALLATION`, `SUITABLE`, provisional `VISIBLY_SATISFIED`; live Cloudflare `NOT_RUN_OFFLINE_CONSTRAINT`).
  - `RW-003`: `work.jfif` (`3200x2368`, **`UNSUITABLE_EXCLUDED`** — identifiable worker faces / out-of-scope concrete vault).
  - `RW-004`: `road.jfif` (`1011x675`, corrected true potholes image, `SUITABLE`, provisional `VISIBLE_ISSUE`; persisted AI-01.8 Clef-flash = `VISIBLE_ISSUE`; offline RDD2022 = `VISIBLE_ISSUE` with 1 SSD / 2 YOLOv8s `D40` boxes).
  - `RW-005`: `restored road.jfif` (`900x549`, corrected mountain half-primed tack coat, `SUITABLE`, provisional `INCONCLUSIVE` under `BEFORE_RESTORATION`; persisted AI-01.8 Clef-flash = `INCONCLUSIVE`).
  - `RW-006`: `restore.jfif` (`1280x853`, active urban paving crew + paver + roller, `SUITABLE` for `FINAL_WIDE_VIEW`, provisional `VISIBLE_ISSUE`; persisted AI-01.8 Clef-flash = `INCONCLUSIVE`).

**Dataset Splitting:** Because only `6` real-world photos exist (`0` in `evidences/`), formal train/val/held-out splitting and statistical generalization **remain Pending (Insufficient Real-World Sample Size)**.

---

## 7. Human Reference-Label Review Status

- Both synthetic (`n=15`) and real-world (`n=6`) inventories separate `provisional_reference_outcome` from `human_verified_outcome` (blank) with `human_review_status` explicitly set to `PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER` / `AWAITING_CIVIL_ENGINEER_SIGN_OFF`.
- **No qualified civil-engineering reviewer sign-off exists in this phase**; zero reviewer identities or engineering certifications were fabricated.

---

## 8. Evaluation Methodology & 9. Model Comparison Tables

All offline predictions and metrics are stored in [`offline_raw_predictions.csv`](AI-01-10-RESULTS/offline_raw_predictions.csv), [`offline_benchmark_summary.json`](AI-01-10-RESULTS/offline_benchmark_summary.json), and [`offline_confusion_matrices.json`](AI-01-10-RESULTS/offline_confusion_matrices.json).

### 9A. Synthetic Benchmark Results (`n = 15`, Exploratory — `2026-12-v1` Recorded Runs)

| Model | Scope (`n`) | Exact Match | Macro F1 (Present) | False-Satisfactory (`n/denom`) | False-Issue (`n/denom`) | Insufficient-Evid. Hit | Med / P95 Latency | Failure Rate |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `@cf/cloudflare/clef-flash` | `15/15` | **93.3%** (`14/15`) | **0.9333** | **0.0%** (`0/10`) | **0.0%** (`0/8`) | `2/3` (`66.7%`) | `740 / 949 ms` | `0.0%` (`0/15`) |
| `@cf/google/gemma-4-26b-a4b-it` | `15/15` | 86.7% (`13/15`) | 0.8546 | **0.0%** (`0/10`) | 25.0% (`2/8`) | `2/3` (`66.7%`) | `4024 / 4943 ms` | `0.0%` (`0/15`) |
| `@cf/cloudflare/clef-2` | `15/15` | 80.0% (`12/15`) | 0.7375 | **0.0%** (`0/10`) | 37.5% (`3/8`) | `1/3` (`33.3%`) | `843 / 1519 ms` | `0.0%` (`0/15`) |
| `rdd2022/ssd-mobilenetv2-sgd-onnx` | `5/15` road | 80.0% (`4/5` road; `26.7%` all) | 0.5556 | **25.0%** (`1/4` road) | `0.0%` (`0/2`) | `0/1` (`0.0%`) | `166 / 282 ms` | `0.0%` (`0/15`) |
| `rdd2022/yolov8s-adam-onnx` | `5/15` road | 80.0% (`4/5` road; `26.7%` all) | 0.6190 | `0.0%` (`0/4` road) | `50.0%` (`1/2`) | `0/1` (`0.0%`) | `483 / 573 ms` | `0.0%` (`0/15`) |

### 9B. Real-World Dataset Results (`AI-01-8-Pilot-Images/`, Kept Strictly Separate)

| Model | Evaluated Subset | Exact Match | False-Satisfactory | Med / P95 Latency | Notes |
|---|---|---:|---:|---:|---|
| `@cf/cloudflare/clef-flash` *(persisted AI-01.8)* | `3/6` (`RW-004..006`) | **66.7%** (`2/3`) | **0.0%** (`0/3`) | `1435 / 1435 ms` | `RW-004` (`road.jfif` potholes) -> `VISIBLE_ISSUE`; `RW-005` -> `INCONCLUSIVE`; `RW-006` -> `INCONCLUSIVE`. (`RW-001..003` not run offline.) |
| `rdd2022/ssd-mobilenetv2-sgd-onnx` *(new CPU run)* | `1/6` applicable (`RW-004`) | 100% (`1/1`; `16.7%` of 6) | `0.0%` (`0/1`) | `194 / 227 ms` | Detected `D40 Pothole (0.7523)` on `RW-004`; fired false `D40` boxes on `RW-002` (pipe) & `RW-003` (vault). |
| `rdd2022/yolov8s-adam-onnx` *(new CPU run)* | `1/6` applicable (`RW-004`) | 100% (`1/1`; `16.7%` of 6) | `0.0%` (`0/1`) | `331.5 / 379 ms` | Localized both potholes cleanly (`D40 0.5631`, `0.4874`, see [`RW-004_yolov8s.png`](AI-01-10-RESULTS/real_world_rdd2022_overlays/RW-004_yolov8s.png)); fired 1 false `D40` on `RW-003`. |

### 9C. Gemma-4 Explanation Audit ([`gemma4_explanation_audit.csv`](AI-01-10-RESULTS/gemma4_explanation_audit.csv))
Manual inspection of all 15 stored Gemma-4 observations revealed: **`8` `FULLY_SUPPORTED`**, **`2` `OVERCLAIMED_DETAIL`** (`IMG-002`, `IMG-006`), **`1` `UNSUPPORTED_DETAIL`** (`IMG-003` claiming open perimeter patch joints where no patch boundary existed), **`1` `STAGE_MISINTERPRETATION`** (`IMG-004`), **`1` `CRITERION_CONFLATION`** (`IMG-008`), **`1` `UNSUPPORTED_OUTCOME`** (`IMG-010` claiming soil next to an installed trench box was an unshored setback hazard), and **`1` `MINOR_IMPRECISION`** (`IMG-013`).

---

## 10. Per-Criterion Breakdown & Confusion Matrices

Full confusion matrices are stored in [`offline_confusion_matrices.json`](AI-01-10-RESULTS/offline_confusion_matrices.json) and summarized by `v1` criterion in `SYNTHETIC_BY_V1_CRITERION` (`offline_benchmark_summary.json`):
- `ROAD_RESTORATION.COMPLETED_SURFACE` (`n=5`): `clef-2` & `gemma-4` = `5/5`, `clef-flash` = `4/5` (`IMG-005` -> `INCONCLUSIVE`).
- `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY` (`n=5`): `clef-flash` = `5/5`, `clef-2` & `gemma-4` = `3/5` (`IMG-008` conflation, `IMG-010` -> `VISIBLE_ISSUE`).
- `UNDERGROUND_CABLE_INSTALLATION`: `TRENCH_BEDDING` `1/1` across all 3 CF models; `CONDUIT_PLACEMENT` `1/1`; `WARNING_TAPE_LAYER` (`n=3`) `clef-flash` & `gemma-4` = `3/3`, `clef-2` = `2/3` (`IMG-015` backfilled -> `VISIBLE_ISSUE`).

---

## 11. False-Satisfactory & Safety Analysis

- All three Cloudflare-hosted vision/decision models (`clef-flash`, `clef-2`, `gemma-4-26b-a4b-it`) recorded **`0 / 10` (`0.0%`) false-satisfactory predictions** on synthetic data and **`0 / 3`** for `clef-flash` on persisted real-world runs.
- `rdd2022/ssd-mobilenetv2-sgd-onnx` recorded **`1 / 4` (`25.0%`) false-satisfactory** on synthetic `ROAD_RESTORATION` (`IMG-005` occluded framing mapped to `VISIBLY_SATISFIED` due to 0 boxes) because object detectors cannot evaluate frame sufficiency.

---

## 12. Latency Comparison

- Fastest local CPU localization: `rdd2022/ssd-mobilenetv2-sgd-onnx` (`166 ms` synthetic / `194 ms` real-world median) vs `yolov8s-adam-onnx` (`483 ms` / `331.5 ms`).
- Fastest multi-activity cloud decision model: `@cf/cloudflare/clef-flash` (`740 ms` median, `949 ms` p95), closely followed by `@cf/cloudflare/clef-2` (`843 ms` / `1,519 ms`). `@cf/google/gemma-4-26b-a4b-it` was ~`5.4x` slower (`4,024 ms` / `4,943 ms`).

---

## 13. Inspector UI Changes

Updated [`frontend/src/features/coordination/AIScreeningPanel.tsx`](../../frontend/src/features/coordination/AIScreeningPanel.tsx) and [`AIScreeningPanel.test.tsx`](../../frontend/src/features/coordination/AIScreeningPanel.test.tsx):
- Visually differentiated `INSUFFICIENT_EVIDENCE` (dashed border/light ground) from `INCONCLUSIVE` (solid amber) and `NOT_VISUALLY_VERIFIABLE` (neutral).
- Added concise per-outcome meaning guidance (`outcomeMeaningHint`) explaining to inspectors what each outcome means and explicitly stating `INSUFFICIENT_EVIDENCE` does not prove a defect.
- Labeled multi-criterion cards explicitly (`N separate checks — evaluated independently`) rather than collapsing them into one score, and added explicit read-only traceability hints (`Historical criterion record (policy 2026-12-v1) preserved read-only for audit traceability.`) when viewing historical findings alongside `2026-12-v2` specs.

---

## 14. Test & Browser Verification Results

- **Backend:** `pytest backend/tests -q` (**185 passed**, 2 warnings); `ruff check backend` (**All checks passed**); `mypy backend/app` (**No issues in 134 source files**); `alembic -c backend/alembic.ini check` (**No new upgrade operations detected**).
- **Frontend:** `npm run typecheck` (**PASS**); `npm run lint` (**PASS**); `npm test -- --run` (**31 files, 134 tests passed**); `npm run build` (**PASS**, `dist/` built in `363ms`).
- **Docker Stack:** `infrapulse-db`, `infrapulse-seaweedfs`, `infrapulse-backend`, and `infrapulse-frontend` healthy with `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false`.
- **Offline Browser UI Check (`http://localhost:5173/login`):** Verified Quality Inspector UI with `AI_INSPECTION_ENABLED=false` across both `WP-SYN-ROAD-01` and `Metro Corridor Phase 1 (Demo)` (`restored_road_potholes.jpg`), confirming historical `2026-12-v1` traceability notice, `INCONCLUSIVE` / `VISIBLE_ISSUE` / `NOT_VISUALLY_VERIFIABLE` rendering, disabled `Run AI Screening` button, and independent Human Inspection controls ([`inspector_ui_offline_v1_traceability.png`](AI-01-10-RESULTS/inspector_ui_offline_v1_traceability.png)).
- **Reproducible Offline Validation Script:** `recompute_ai_01_10_validation.py` executed cleanly with `0` external API calls.

---

## 15. Known Limitations & 16. Recommended Next Steps

1. **No Live Re-Run Under `2026-12-v2` Yet (By Design):** Per offline constraint, live Cloudflare screening on the split `2026-12-v2` criteria and the remaining 3 real-world pilot photos (`RW-001`, `RW-002`, `RW-003`) has not yet executed.
2. **Insufficient Real-World Sample (`n = 6`, `0` in `evidences/`) & Unverified Civil-Engineer Labels:** Production accuracy cannot be claimed until real multi-contractor site photographs across all three activities are collected and signed off by an authorized civil engineer.
3. **Model Recommendations (Answering Workstream E):**
   - **Primary Advisory Multi-Activity Candidate:** **`@cf/cloudflare/clef-flash`** (best synthetic balance: `93.3%`, `0%` false-satisfactory, `740 ms` median latency, `0` output tokens, Zero Data Retention) — *pending* `2026-12-v2` live benchmark once authorized.
   - **Road-Restoration Localization Aid Only:** `rdd2022/ssd-mobilenetv2-sgd-onnx` (non-AGPL, `~170–194 ms` CPU) or upstream Apache-2.0 `dronefreak/rdd2022-rfdetr-small` **only** behind a scene-suitability gate, never standalone (`25%` false-satisfactory on occluded frames; avoid `yolov8s_adam.onnx` in production due to embedded `AGPL-3.0` metadata).
   - **Gemma-4 (`@cf/google/gemma-4-26b-a4b-it`):** Not recommended as primary gate due to `4.0s` latency and `7/15` explanations containing minor overclaims/stage misinterpretations.
4. **Next Action (Requires Approval):** Collect a real-world multi-vendor evaluation set (`>= 50–100` photos per activity with civil-engineer `human_verified_outcome` labels) and authorize a bounded live `2026-12-v2` Cloudflare Clef-flash validation run before considering any non-default pilot activation.
