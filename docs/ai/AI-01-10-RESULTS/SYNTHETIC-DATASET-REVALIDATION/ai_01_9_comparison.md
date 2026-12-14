# AI-01.9 vs AI-01.10 (`2026-12-v2`) Comparison — Synthetic Dataset

**Dataset:** `AI-01-9-Synthetic-Evaluation-Dataset/` (`15` PNG images, `1` original CSV preserved untouched)  
**Comparison Scope Rule:** Comparisons are restricted strictly to cases where the image, inspection criterion, reference outcome, and evaluation methodology are genuinely comparable. Historical `2026-12-v1` Cloudflare/Gemma predictions are **never** treated as new `2026-12-v2` results.

---

## 1. Policy Shift Summary (`2026-12-v1` → `2026-12-v2`)

The `2026-12-v1` baseline evaluated `15` monolithic `(image, requirement)` pairs (`1` visual criterion per image). Under policy **`2026-12-v2`**, those `15` images map to **`41` independent atomic criterion checks** (`ROAD_RESTORATION.COMPLETED_SURFACE` split into `3` visual checks per image = `15` checks; `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY` split into `4` visual checks per image = `20` checks; `UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT` split into `2` checks = `2` checks; `TRENCH_BEDDING` `1` check; `WARNING_TAPE_LAYER` `3` checks).

---

## 2. Offline CPU ONNX Comparison (`ROAD_RESTORATION` `IMG-001`..`IMG-005`)

Under `2026-12-v2`, `rdd2022/ssd-mobilenetv2-sgd-onnx` and `rdd2022/yolov8s-adam-onnx` are applicable **only** to `ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY` (`n = 5`):

| Image | AI-01.9 (`v1` `COMPLETED_SURFACE`) Expected | AI-01.10 (`v2` `PAVEMENT_INTEGRITY`) Expected | `rdd2022/ssd` Outcome | `rdd2022/yolov8s` Outcome | Why Metric Changed |
|---|---|---|---|---|---|
| `IMG-001` | `VISIBLY_SATISFIED` | `VISIBLY_SATISFIED` | `VISIBLY_SATISFIED` (0 boxes) | `VISIBLY_SATISFIED` (0 boxes) | Equivalent (`Match` in both) |
| `IMG-002` | `VISIBLE_ISSUE` | `VISIBLE_ISSUE` | `VISIBLE_ISSUE` (4 boxes) | `VISIBLE_ISSUE` (4 boxes) | Equivalent (`Match` in both) |
| `IMG-003` | `VISIBLE_ISSUE` | `VISIBLE_ISSUE` | `VISIBLE_ISSUE` (2 boxes) | `VISIBLE_ISSUE` (2 boxes) | Equivalent (`Match` in both) |
| `IMG-004` | `VISIBLE_ISSUE` | **`INSUFFICIENT_EVIDENCE`** | `VISIBLE_ISSUE` (2 gravel boxes) | `VISIBLE_ISSUE` (2 gravel boxes) | **Refined policy difference:** `SURFACE_COMPLETION` captures the unpaved half-lane (`VISIBLE_ISSUE`), whereas completed `PAVEMENT_INTEGRITY` cannot be established while paving is incomplete (`INSUFFICIENT_EVIDENCE`). |
| `IMG-005` | `INSUFFICIENT_EVIDENCE` | `INSUFFICIENT_EVIDENCE` | `VISIBLY_SATISFIED` (0 boxes) | `VISIBLE_ISSUE` (1 gutter box) | Equivalent (`Miss` in both; `1/4` False-Satisfactory for SSD) |

**Resulting Score Difference (Policy Refinement, Not Model Degradation):**
- AI-01.9 `v1` (`COMPLETED_SURFACE`, `n=5`): Both ONNX models scored `4/5` (`80.0%`) only because `IMG-004`'s false gravel-edge crack/pothole detections coincidentally matched the coarse `v1` `VISIBLE_ISSUE` label.
- AI-01.10 `v2` (`PAVEMENT_INTEGRITY`, `n=5`): Both ONNX models score **`3/5` (`60.0%`)** (`ssd` Macro F1 `0.4889`, False-Satisfactory `1/4` = `25.0%`; `yolov8s` Macro F1 `0.5556`, False-Satisfactory `0/4` = `0.0%`). Separating `SURFACE_COMPLETION` from `PAVEMENT_INTEGRITY` exposed that RDD2022 was misdiagnosing an active paving seam (`IMG-004`).

---

## 3. Historical `2026-12-v1` Cloudflare / Gemma Subset Comparison

Only **`4 / 15` (`26.7%`)** images evaluate criteria whose definition and reference label remained 1:1 equivalent between `2026-12-v1` and `2026-12-v2` (`IMG-011` `TRENCH_BEDDING.BEDDING_COVERAGE`, and `IMG-013`, `IMG-014`, `IMG-015` `WARNING_TAPE_LAYER`):

| Model (Historical `v1` Persisted Runs) | Comparable Subset (`n = 4`) | Exact Match | False-Satisfactory | `INSUFFICIENT_EVIDENCE` (`IMG-015`) |
|---|---:|---:|---:|---:|
| `@cf/cloudflare/clef-flash` | `4` | `4/4` (`100.0%`) | `0/2` (`0.0%`) | `1/1` (`100.0%`) |
| `@cf/google/gemma-4-26b-a4b-it` | `4` | `4/4` (`100.0%`) | `0/2` (`0.0%`) | `1/1` (`100.0%`) |
| `@cf/cloudflare/clef-2` | `4` | `3/4` (`75.0%`) | `0/2` (`0.0%`) | `0/1` (`0.0%` — predicted `VISIBLE_ISSUE` on backfilled trench) |

The remaining **`11 / 15` (`73.3%`)** images (`IMG-001`..`IMG-010`, `IMG-012`) fall under criteria that were split into multiple atomic checks in `2026-12-v2` (`37` atomic checks across those 11 images) and therefore **cannot** be compared against single-label `2026-12-v1` predictions. No claim is made that `2026-12-v2` improved Clef or Gemma accuracy until authorized live `2026-12-v2` runs execute.
