# AI-01.9 — Synthetic Dataset Evaluation & Vision Model Benchmark

**Branch:** `v4.0`  
**Phase:** AI-01.9 — Synthetic Dataset Evaluation & Vision Model Benchmark  
**Evaluation Date:** 2026-12-14  
**Related Artifacts:**
- Dataset Inventory: [`docs/ai/AI-01-9-DATASET-INVENTORY.md`](AI-01-9-DATASET-INVENTORY.md)
- Reference & Baseline CSV: [`AI-01-9-Synthetic-Evaluation-Dataset/AI-01-9-EVALUATION-LABELS.csv`](../../AI-01-9-Synthetic-Evaluation-Dataset/AI-01-9-EVALUATION-LABELS.csv)
- Raw & Summary Results: [`docs/ai/AI-01-9-RESULTS/benchmark_results.csv`](AI-01-9-RESULTS/benchmark_results.csv), [`docs/ai/AI-01-9-RESULTS/benchmark_summary.json`](AI-01-9-RESULTS/benchmark_summary.json)
- Visualizations & Overlays: [`docs/ai/AI-01-9-RESULTS/benchmark_visualizations.png`](AI-01-9-RESULTS/benchmark_visualizations.png), [`docs/ai/AI-01-9-RESULTS/rdd2022_overlays/`](AI-01-9-RESULTS/rdd2022_overlays/)
- Live Browser E2E Screenshot: [`docs/ai/AI-01-9-RESULTS/e2e_inspector_ai_and_human_decision.png`](AI-01-9-RESULTS/e2e_inspector_ai_and_human_decision.png)

> [!IMPORTANT]
> **Methodological Caveat (`n = 15`, Provisional Labels):** All accuracy, precision, recall, F1, and confusion-matrix figures in this report are **preliminary / exploratory** over 15 synthetic images whose reference outcomes remain marked `PROVISIONAL_VISUAL_INSPECTION` pending independent civil-engineering sign-off. Metrics do **not** represent calibrated production performance. Consistent with InfraPulse domain invariants, AI visual screening remains **strictly advisory**; final QA acceptance and rework authority stays exclusively with the human `QUALITY_INSPECTOR`.

---

## 1. Executive Summary

We evaluated InfraPulse's AI visual inspection pipeline end to end across **15 synthetic infrastructure photographs** spanning `ROAD_RESTORATION` (`n=5`), `ROAD_CUTTING` (`n=5`), and `UNDERGROUND_CABLE_INSTALLATION` (`n=5`), as well as live SeaweedFS + PostgreSQL + browser workflows:

1. **Multi-activity Visual QA (`@cf/cloudflare/clef-flash` vs `@cf/cloudflare/clef-2` vs `@cf/google/gemma-4-26b-a4b-it`):**
   - **`@cf/cloudflare/clef-flash` (Current Baseline)** achieved **14 / 15 (93.3%)** provisional exact match across all three construction activities (`0` false approvals, `0` failed requests, median latency **740 ms**, p95 **949 ms**, `0` output tokens). Its sole discrepancy (`IMG-005`) predicted `INCONCLUSIVE` instead of `INSUFFICIENT_EVIDENCE` — still non-approving and safe for Quality Inspector escalation.
   - **`@cf/google/gemma-4-26b-a4b-it` (Workers AI Vision-Language Model)** achieved **13 / 15 (86.7%)** provisional exact match (median latency **4,024 ms**, p95 **4,943 ms**) and produced useful factual observation bullets (`visible_observations` + `limitations`), **but** over-flagged `IMG-008` (`VISIBLE_ISSUE` on unshored upper bank despite perimeter barricades) and `IMG-010` (`VISIBLE_ISSUE` on a close-up shoring frame where perimeter barriers were out of frame).
   - **`@cf/cloudflare/clef-2`** achieved **12 / 15 (80.0%)** provisional exact match (median latency **843 ms**, p95 **1,519 ms**). It correctly identified `INSUFFICIENT_EVIDENCE` on `IMG-005` where `clef-flash` chose `INCONCLUSIVE`, **but** predicted `VISIBLE_ISSUE` on `IMG-008`, `IMG-010` (near-uniform confidence `0.0651`), and `IMG-015` (backfilled trench).
2. **Task-Specific Pavement Detector (`RDD2022` ONNX CPU Models):**
   - Both **`rdd2022/ssd-mobilenetv2-sgd-onnx`** (median **166 ms** CPU) and **`rdd2022/yolov8s-adam-onnx`** (median **483 ms** CPU) achieved **4 / 5 (80.0%)** on `ROAD_RESTORATION` (`IMG-001`..`IMG-004`) and localized real potholes (`D40`) and alligator cracks (`D20`) with bounding boxes.
   - However, **both failed on `IMG-005` (`05_road_insufficient_evidence.png`)** — SSD produced 0 detections (falsely mapping to `VISIBLY_SATISFIED` without an occlusion/frame-quality gate), while YOLOv8s hallucinated a `D10` crack on a foreground concrete gutter — and **both have 0 / 10 domain applicability on excavation safety and underground cable installation** (plus SSD hallucinated a `D40 Pothole (0.5848)` on backfilled dirt `IMG-015`).
3. **Production Engineering Fixes & Live E2E Verification:**
   - Verified and fixed the `HumanInspectionPanel.tsx` slide transition image preview bug by adding `key={activeSlide.item.id}` on both inline and lightbox `<img>` elements (`frontend/src/features/coordination/HumanInspectionPanel.tsx`), backed by a Vitest regression test (`AIScreeningPanel.test.tsx`).
   - Added clean `@cf/cloudflare/clef-2` model-selector/response validation support in `CloudflareClefProvider` (`backend/app/ai/providers/cloudflare_clef.py`) and unit test coverage (`test_ai_cloudflare_provider.py`).
   - Verified full live browser Field Engineer uploads, `UNDER_INSPECTION` transitions, `HumanInspectionPanel` slide switching, live Cloudflare Clef-flash screenings, PostgreSQL persistence, and Quality Inspector `REWORK_REQUIRED` sign-off on an isolated project (`AI-01.9 Synthetic Evaluation Corridor`), preserving all 4 AI-01.8 pilot records untouched, and restored `AI_INSPECTION_ENABLED=false` afterward.

---

## 2. Dataset Audit & AI-01.8 Baseline Verification

### 2.1 AI-01.8 Baseline Integrity Check
Prior to running AI-01.9, live PostgreSQL queries against `infrapulse` confirmed all **4** baseline `ai_findings` records in `Metro Corridor Phase 1 (Demo)` remain intact and linked cleanly by SHA-256 prefix:
- `fe75e121378b` (`road_before_resurface.jpg`, `BEFORE_RESTORATION`) -> `VISIBLE_ISSUE` (seq 1, `1923 ms`)
- `117f21b0e950` (`restored_road_potholes.jpg`, `COMPLETED_SURFACE`) -> `INCONCLUSIVE` (seq 1 `1045 ms`, seq 2 `827 ms`)
- `16e41e118c4c` (`restore_asphalt_paving.jpg`, `FINAL_WIDE_VIEW`) -> `INCONCLUSIVE` (seq 1, `1435 ms`)

### 2.2 AI-01.9 Synthetic Dataset Audit Findings
Detailed per-image visual inspection (`docs/ai/AI-01-9-DATASET-INVENTORY.md`) before any model run established:
- All **15** files are valid, unique **PNG (`RGB`)** images (`1672x940` / `1672x941`, `3.18–3.92 MB`), with **0 EXIF/GPS tags** and **0 SHA-256 duplicates**.
- `AI-01-9-EVALUATION-LABELS.csv` previously listed `.jpg` paths and blank `actual_image_sha256` fields; these were corrected to `.png` paths with real SHA-256 digests and `human_review_status = PROVISIONAL_VISUAL_INSPECTION` (`human_verified_outcome` left blank).
- Every PNG exceeded `AI_IMAGE_MAX_BYTES = 2,097,152` and `AI_IMAGE_MAX_DIMENSION = 1536`, so InfraPulse's `prepare_ai_image_derivative` normalized every image identically to `1536x864` EXIF-free `image/jpeg` derivatives (`412–516 KB`) before evaluating any model.

---

## 3. Model Selection & Credential/License Preflight

| Candidate Role | Model ID | Provider / Runtime | Availability & Credential Status | License & Constraints |
|---|---|---|---|---|
| **Model A (Baseline)** | `@cf/cloudflare/clef-flash` | Cloudflare Workers AI | Active via `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI decision model; Zero Data Retention; no output-token charges |
| **Model B (Gen-2 Decision)** | `@cf/cloudflare/clef-2` | Cloudflare Workers AI | Active via existing Cloudflare credentials (`"model": "clef-2"` schema verified) | `$0.24 / M` input tokens; 65K context window; up to 32 images |
| **Model C (Road-Damage Detector)** | `kypli/rdd2022-sempro-10pct-onnx` (`ssd_mobilenetv2_sgd.onnx`, `yolov8s_adam.onnx`) | Local CPU ONNX (`onnxruntime 1.32.0`, `CPUExecutionProvider`) in isolated scratch venv | Executed locally on CPU across all 15 derivatives | **Important nuance:** HF card declares `mit`, but `yolov8s_adam.onnx` embeds **`AGPL-3.0 (Ultralytics)`** in ONNX metadata; `ssd_mobilenetv2_sgd.onnx` uses TF OD API (**Apache-2.0**); both trained only on a **10% subset (`772` images)** (`36.03%` / `23.76%` mAP@50). Also noted `dronefreak/rdd2022-rfdetr-small` (**Apache-2.0**, `64.71%` mAP@50 upstream; not run to avoid adding PyTorch/`rfdetr` into backend). |
| **Model D (Multimodal VLM)** | `@cf/google/gemma-4-26b-a4b-it` | Cloudflare Workers AI | Active via existing Cloudflare credentials (`Vision: Yes`, `Zero Data Retention: Yes`) | Gemma 4 Terms (`$0.10/M` in, `$0.30/M` out); text/JSON chat completions |
| **Requested Check — Nemotron VL** | NVIDIA Nemotron 3.5 Super VL | Not available on configured credentials | **Not available:** `@cf/nvidia/nemotron-3-120b-a12b` on Cloudflare Workers AI is **text-only** (no Vision) and deprecated `11/20/2026`; no NVIDIA NIM API credentials exist in `Settings`. | Excluded — never fabricated or accessed via external accounts |

---

## 4. Quantitative Benchmark Comparison (`n = 15`, Exploratory)

![AI-01.9 Benchmark Visualizations](AI-01-9-RESULTS/benchmark_visualizations.png)

### 4.1 Overall & Latency Comparison

| Model | Scope Evaluated | Exact Match (Applicable) | Overall Accuracy (`n=15`) | Median Latency | p95 Latency | Total Tokens (`in / out`) |
|---|---|---:|---:|---:|---:|---:|
| `@cf/cloudflare/clef-flash` | All 3 activities (`n=15`) | **14 / 15 (93.3%)** | **93.3%** | 740 ms | 949 ms | `22,517 / 0` |
| `@cf/google/gemma-4-26b-a4b-it` | All 3 activities (`n=15`) | **13 / 15 (86.7%)** | **86.7%** | 4,024 ms | 4,943 ms | `8,098 / 1,999` |
| `@cf/cloudflare/clef-2` | All 3 activities (`n=15`) | **12 / 15 (80.0%)** | **80.0%** | 843 ms | 1,519 ms | `22,517 / 0` |
| `rdd2022/ssd-mobilenetv2-sgd-onnx` | `ROAD_RESTORATION` only (`n=5`) | 4 / 5 (80.0%) | 26.7% (`4/15`) | **166 ms** | **282 ms** | N/A (local CPU) |
| `rdd2022/yolov8s-adam-onnx` | `ROAD_RESTORATION` only (`n=5`) | 4 / 5 (80.0%) | 26.7% (`4/15`) | 483 ms | 573 ms | N/A (local CPU) |

### 4.2 Per-Activity Exact Match Breakdown

| Activity (`n=5` each) | `clef-flash` | `clef-2` | `gemma-4-26b-a4b-it` | `rdd2022-ssd` | `rdd2022-yolov8s` |
|---|---:|---:|---:|---:|---:|
| `ROAD_RESTORATION` | 4 / 5 (80%) | **5 / 5 (100%)** | **5 / 5 (100%)** | 4 / 5 (80%) | 4 / 5 (80%) |
| `ROAD_CUTTING` | **5 / 5 (100%)** | 3 / 5 (60%) | 3 / 5 (60%) | N/A | N/A |
| `UNDERGROUND_CABLE_INSTALLATION` | **5 / 5 (100%)** | 4 / 5 (80%) | **5 / 5 (100%)** | N/A | N/A |

### 4.3 Per-Class Precision / Recall / F1 (Provisional Reference)

| Model | `VISIBLY_SATISFIED` (`P / R / F1`) | `VISIBLE_ISSUE` (`P / R / F1`) | `INSUFFICIENT_EVIDENCE` (`P / R / F1`) |
|---|---|---|---|
| `@cf/cloudflare/clef-flash` | `1.00 / 1.00 / 1.00` | `1.00 / 1.00 / 1.00` | `1.00 / 0.67 / 0.80` |
| `@cf/google/gemma-4-26b-a4b-it` | `1.00 / 0.80 / 0.89` | `0.78 / 1.00 / 0.88` | `1.00 / 0.67 / 0.80` |
| `@cf/cloudflare/clef-2` | `1.00 / 0.80 / 0.89` | `0.70 / 1.00 / 0.82` | `1.00 / 0.33 / 0.50` |

*Note on `False Acceptance Rate` (critical safety metric where `VISIBLE_ISSUE` or `INSUFFICIENT_EVIDENCE` is mispredicted as `VISIBLY_SATISFIED`):* **`0 / 10 (0.0%)`** for `clef-flash`, `clef-2`, and `gemma-4-26b-a4b-it`; **`1 / 4 (25.0%)`** for `rdd2022/ssd-mobilenetv2-sgd-onnx` on `IMG-005`.

---

## 5. Error Analysis, RDD2022 Bounding Boxes & Qualitative Findings

1. **`IMG-008` (`08_trench_barricades.png`) — Criterion Granularity Nuance:**
   - Both `clef-2` and `gemma-4-26b-a4b-it` predicted `VISIBLE_ISSUE` (whereas `clef-flash` predicted `VISIBLY_SATISFIED`). Gemma explicitly cited: *"Orange plastic barricades and cones are present... No visible shoring or benching is present on the exposed vertical trench walls."* Because `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` combines barriers *and* shoring in one criterion while `IMG-008` was labeled solely for visible barricading, stricter holistic inspection models penalize the unshored upper earth bank. **Recommendation:** Split perimeter barricading vs trench shoring/benching into distinct visual criteria or clarify stage-dependent scope in `DEFAULT_CRITERION_CATALOG`.
2. **`IMG-010` (`10_trench_insufficient_view.png`) & `IMG-015` (`15_installation_backfilled.png`) — Insufficient Evidence vs Defect Confusion:**
   - `clef-flash` correctly returned `INSUFFICIENT_EVIDENCE` on both (`conf=0.0541` and `0.2731`), and `gemma-4-26b-a4b-it` correctly returned `INSUFFICIENT_EVIDENCE` on `IMG-015` (and `IMG-005`).
   - `clef-2` predicted `VISIBLE_ISSUE` on `IMG-010` with near-uniform confidence **`0.0651`** and on `IMG-015` with **`0.2815`**. Low-margin argmax flips on Clef decision probabilities reinforce why InfraPulse should consider explicit confidence/margin abstention or highlight low-confidence spreads to inspectors rather than treating argmax labels as definitive.
3. **`IMG-002` & `IMG-003` — RDD2022 Localization Strength vs Out-of-Domain Fragility:**
   - Look at `docs/ai/AI-01-9-RESULTS/rdd2022_overlays/IMG-002_yolov8s.png` (`4x D40 Pothole`, up to `0.77`) and `IMG-003_ssd.png` (`2x D20 Alligator Crack`, up to `0.84`): CPU ONNX detectors provide spatial bounding-box evidence inside `ROAD_RESTORATION` within `150–500 ms` that Clef/VLM models do not output.
   - Yet on `IMG-004_road_incomplete` both models fired false `D20`/`D40` boxes on the loose paving seam, on `IMG-005_road_insufficient_evidence` SSD output 0 boxes (false `VISIBLY_SATISFIED`) while YOLOv8s boxed the concrete gutter (`D10 0.48`), and on `IMG-015` SSD boxed compacted backfill dirt as `D40 Pothole (0.58)`. An RDD2022 detector is **strictly unsuitable** as a standalone QA engine; if ever integrated, it should run *only* as an optional `ROAD_RESTORATION` localization overlay behind `DEFAULT_CRITERION_CATALOG` and a VLM/Clef scene-suitability gate.

---

## 6. Live Browser E2E Verification & UI Transition Fix

### 6.1 `HumanInspectionPanel.tsx` Slide Image Transition Fix
During multi-photo inspection in `HumanInspectionPanel.tsx`, React previously reused the same `<img>` DOM element across evidence slides while `downloadEvidenceContent` fetched/decoded the next blob URL, risking stale bitmap retention during slide transitions.
- **Fix applied:** Added `key={activeSlide.item.id}` on both the inline canvas `<img>` and full-size lightbox `<img>` in [`frontend/src/features/coordination/HumanInspectionPanel.tsx`](../../frontend/src/features/coordination/HumanInspectionPanel.tsx).
- **Regression test added:** [`frontend/src/features/coordination/AIScreeningPanel.test.tsx`](../../frontend/src/features/coordination/AIScreeningPanel.test.tsx) (`replaces the evidence preview <img> element when switching slides without retaining stale bitmaps`).

### 6.2 Live Docker / SeaweedFS / PostgreSQL / Browser Walkthrough
Executed in isolated project **`AI-01.9 Synthetic Evaluation Corridor`** (`d85161ca-1cb1-4c88-a729-3d62dfe021a2`, zone `51fbbe69-e02d-44a6-99ed-a2e9bead570b`) with temporary container flag `AI_INSPECTION_ENABLED=true`:
1. **Field Engineer (`engineer@infrapulse.example.com`)** logged in at `http://localhost:5173/login`, uploaded synthetic PNGs via UI for:
   - `WP-SYN-ROAD-01` (`925450f2-cadd-4398-b98d-ec156e6dbc90`, `ROAD_RESTORATION`): `04_road_incomplete.png`, `02_road_potholes.png`, `03_road_cracks.png`, `01_road_complete.png` -> submitted (`UNDER_INSPECTION`).
   - `WP-SYN-CABLE-02` (`690d31fb-852c-48ef-84a9-913900dc12dd`, `UNDERGROUND_CABLE_INSTALLATION`): `11_conduit_bedding.png`, `12_conduit_damaged.png`, `13_warning_tape_present.png` -> submitted (`UNDER_INSPECTION`).
2. **Quality Inspector (`inspector@infrapulse.example.com`)**:
   - Verified immediate `<img>` swap across all 4 photos in `WP-SYN-ROAD-01` via `Next photo` with distinct blob URLs and zero stale frame lag.
   - Triggered live `Run AI Screening` (`@cf/cloudflare/clef-flash`) via UI and confirmed PostgreSQL persistence in `ai_findings`:
     - `02_road_potholes.png` -> `9d3ae296-7cf1-43ac-8be3-b5d19b1f45fd` (`COMPLETED`, `VISIBLE_ISSUE`, conf `0.4713`, `1038 ms`)
     - `03_road_cracks.png` -> `37c13cbb-d462-4984-b70a-23a8a4b18da7` (`COMPLETED`, `VISIBLE_ISSUE`, conf `0.4380`, `642 ms`)
     - `12_conduit_damaged.png` -> `8e2f499d-836b-4a59-bf21-cf367e0b5bf0` (`COMPLETED`, `VISIBLE_ISSUE`, conf `0.2781`, `1045 ms`)
   - Verified non-visual criterion separation (`Restored Pavement Thickness & Strength Compliance` marked `INSTRUMENT_OR_DOCUMENT` / `NOT_VISUALLY_VERIFIABLE`).
   - Recorded official Quality Inspector `REWORK_REQUIRED` decision on `WP-SYN-CABLE-02` (`human_decisions` ID `25ca1fe9-9881-4a0d-b3db-22dc725966eb`), transitioning package state `UNDER_INSPECTION` -> `REWORK_REQUIRED` (`docs/ai/AI-01-9-RESULTS/e2e_inspector_ai_and_human_decision.png`).
3. **Post-Pilot Flag Restoration:** Recreated `infrapulse-backend` with `AI_INSPECTION_ENABLED=false` (`VISION_ENABLED=false`) and verified `GET .../ai-screening` returns `ai_inspection_enabled: false`.

---

## 7. Verification Gate Summary

| Check | Command | Outcome | Notes |
|---|---|---|---|
| Backend test suite | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | `183 passed` (2 warnings) |
| Backend lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | All checks passed |
| Backend typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | No issues in 134 source files |
| Alembic head check | `backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check` | **PASS** | No new upgrade operations detected |
| Frontend typecheck | `npm run typecheck` (`tsc -b --noEmit`) | **PASS** | Clean |
| Frontend lint | `npm run lint` (`eslint .`) | **PASS** | Clean |
| Frontend tests | `npm test -- --run` (`vitest --run`) | **PASS** | `31` files, `133` tests passed (includes new `HumanInspectionPanel` slide `<img>` replacement test; note an earlier simultaneous run timed out once on `CoordinationPage.test.tsx:1688` under concurrent pytest CPU load and passed standalone in `4272ms`) |
| Frontend prod build | `npm run build` (`tsc -b && vite build`) | **PASS** | `dist/` built cleanly |
| Docker Compose stack | `docker compose ps` | **HEALTHY** | `db`, `seaweedfs`, `backend`, `frontend` up; `AI_INSPECTION_ENABLED=false` verified live |

---

## 8. Recommendations for Next Phase

1. **Retain `@cf/cloudflare/clef-flash` as the primary Workers AI screening model** while upgrading `VISION_ENABLED` / runtime policy conservatively only after human civil-engineer review of `AI-01-9-EVALUATION-LABELS.csv`. It delivered the highest provisional exact-match rate (**93.3%**), fast sub-second median latency (**740 ms**), zero output-token billing, and calibrated multi-option probability spreads across all 3 infrastructure activities.
2. **Optional Hybrid Advisory Enhancement (Gemma-4 Rationale / RDD2022 Localization):** If inspectors later request factual observation bullets alongside Clef probabilities, evaluate an opt-in secondary rationale pass using `@cf/google/gemma-4-26b-a4b-it` (or gate `ROAD_RESTORATION` bounding-box overlays behind an Apache-2.0 detector like `dronefreak/rdd2022-rfdetr-small` / `ssd_mobilenetv2` — strictly avoiding AGPL-3.0 Ultralytics weights in production builds).
3. **Refine `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY` Criteria:** Separate visible perimeter barricading (`BARRIERS_AND_CONES`) from trench shoring/benching (`TRENCH_SHORING_AND_SPOIL_SETBACK`) so mixed scenes like `IMG-008` are screened accurately without conflating barricade compliance and shoring compliance.
4. **Obtain Certified Human Engineering Sign-Off:** Populate `human_verified_outcome` and `human_reviewer` in `AI-01-9-EVALUATION-LABELS.csv` across a larger real-world site dataset before computing production precision/recall baselines or enabling `AI_INSPECTION_ENABLED=true` by default.
