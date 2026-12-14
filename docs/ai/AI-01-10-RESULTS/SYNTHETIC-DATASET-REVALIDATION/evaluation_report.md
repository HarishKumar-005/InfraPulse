# AI-01.10 Synthetic Dataset Re-evaluation Report (`2026-12-v2`, Offline)

**Dataset Inspected:** `./AI-01-9-Synthetic-Evaluation-Dataset`  
**Policy Evaluated:** `2026-12-v2` (`DEFAULT_CRITERION_CATALOG`)  
**Execution Mode:** Strictly **offline** (`AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`, zero external Cloudflare API requests)  
**Reproducibility Script:** [`run_synthetic_revalidation.py`](run_synthetic_revalidation.py) (verified twice sequentially with identical output hashes)

---

## 1. Dataset Discovery & Integrity Validation

Scanning `./AI-01-9-Synthetic-Evaluation-Dataset` recursively discovered **`16` total files**:
- **`15` valid lossless RGB PNG photographs** (`1` image `1672x940`, `14` images `1672x941`, `3.18–3.92 MB`, `0` EXIF/GPS tags each).
- **`1` original CSV file** (`AI-01-9-EVALUATION-LABELS.csv`, SHA-256 `b1ca6cd8b93baf78dc64316cd2803f6082c83aacb0b7c01dd4b4476f05723905`, preserved unmodified).
- **Duplicates & Near-Duplicate Scenes:** `0` exact SHA-256 duplicates; minimum pairwise 64-bit `dHash` distance across all 15 PNGs is **`17 / 64` bits** (`02_road_potholes.png <-> 11_conduit_bedding.png`), confirming `15` distinct synthetic scenes.
- **Label Quality:** All `15` original labels and all `41` refined `2026-12-v2` checks map cleanly to `VisualAssessmentOutcome`, **but remain marked `PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER` (`human_verified_outcome` blank)**. No qualified civil-engineering reviewer sign-off exists.
- **Inventory & Validated Labels:** [`dataset_inventory.csv`](dataset_inventory.csv) (`15` image rows) and [`validated_reference_labels.csv`](validated_reference_labels.csv) (`41` applicable `(image, criterion)` rows).

---

## 2. Applicability & Coverage Under Policy `2026-12-v2`

Every image was mapped strictly to its visually observable `2026-12-v2` criteria (`41` visual checks total; non-visual `PAVEMENT_THICKNESS_CORE` and `COMPACTION_DENSITY` remain `NOT_VISUALLY_VERIFIABLE` and excluded from vision evaluation):

- **`ROAD_RESTORATION` (`COMPLETED_SURFACE` -> `3` criteria × `5` images = `15` checks):**
  - `SURFACE_COMPLETION` (`5` applicable), `PAVEMENT_INTEGRITY` (`5` applicable), `JOINTS_AND_FLUSHNESS` (`5` applicable — `IMG-001`..`003` lack visible tie-in restoration joints so provisional reference = `INSUFFICIENT_EVIDENCE`; `IMG-004` = `VISIBLE_ISSUE`; `IMG-005` = `INSUFFICIENT_EVIDENCE`).
- **`ROAD_CUTTING` (`ACTIVE_EXCAVATION_SAFETY` -> `4` criteria × `5` images = `20` checks):**
  - `BARRIERS_AND_CONES`, `TRENCH_SHORING`, `SPOIL_SETBACK`, `WARNING_SIGNAGE`. Splitting resolves prior single-label conflicts on `IMG-008` (`BARRIERS_AND_CONES = VISIBLY_SATISFIED`, `TRENCH_SHORING = VISIBLE_ISSUE`) and `IMG-010` (`TRENCH_SHORING = VISIBLY_SATISFIED`, while perimeter/setback/signage = `INSUFFICIENT_EVIDENCE`).
- **`UNDERGROUND_CABLE_INSTALLATION` (`6` checks across `5` images):**
  - `IMG-011` (`BEDDING_COVERAGE`: `1`), `IMG-012` (`CONDUIT_ARRANGEMENT = VISIBLY_SATISFIED`, `CONDUIT_PHYSICAL_CONDITION = VISIBLE_ISSUE`: `2`), `IMG-013..015` (`TAPE_VISIBILITY_AND_CONTINUITY`: `3`, with backfilled `IMG-015` = `INSUFFICIENT_EVIDENCE`).

---

## 3. Offline Model Evaluation Results

### 3A. New `2026-12-v2` Offline Runs (Local CPU ONNX)

Only `ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY` (`n = 5`) is supported by RDD2022 road-damage detectors; the remaining `36` checks per model (`72` rows) are explicitly excluded (`UNSUPPORTED_BY_MODEL`):

| Model | Supported Scope (`n`) | Exact Match | Macro F1 (Present) | False-Satisfactory (`n/denom`) | False-Issue (`n/denom`) | Insuff.-Evid. Hit | Med / P95 Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| `rdd2022/ssd-mobilenetv2-sgd-onnx` | `5` / `41` (`12.2%`) | `3/5` (`60.0%`) | `0.4889` | **`1/4` (`25.0%`)** (`IMG-005`) | `1/3` (`33.3%`) (`IMG-004`) | `0/2` (`0.0%`) | `256 / 294 ms` |
| `rdd2022/yolov8s-adam-onnx` *(embedded `AGPL-3.0`)* | `5` / `41` (`12.2%`) | `3/5` (`60.0%`) | `0.5556` | `0/4` (`0.0%`) | `2/3` (`66.7%`) (`IMG-004`, `IMG-005`) | `0/2` (`0.0%`) | `624 / 636 ms` |

### 3B. Historical `2026-12-v1` Equivalent Subset (`n = 4`, Preserved for Comparison Only)

Across the `4` checks that remained 1:1 equivalent between `v1` and `v2` (`IMG-011`, `IMG-013..015`):
- `@cf/cloudflare/clef-flash`: **`4/4` (`100.0%`)**, Macro F1 `1.0`, False-Satisfactory `0/2` (`0.0%`), `Insufficient Evidence` `1/1`, median latency `719 ms`.
- `@cf/google/gemma-4-26b-a4b-it`: **`4/4` (`100.0%`)**, Macro F1 `1.0`, False-Satisfactory `0/2` (`0.0%`), `Insufficient Evidence` `1/1`, median latency `3,832.5 ms`.
- `@cf/cloudflare/clef-2`: **`3/4` (`75.0%`)**, Macro F1 `0.5556`, False-Satisfactory `0/2` (`0.0%`), `Insufficient Evidence` `0/1` (`IMG-015` backfilled misflagged `VISIBLE_ISSUE`).

*(All `41` `2026-12-v2` checks across `@cf/cloudflare/clef-flash`, `@cf/cloudflare/clef-2`, and `@cf/google/gemma-4-26b-a4b-it` remain **`PENDING_OFFLINE_CONSTRAINT`**.)*

---

## 4. Verification & Reproducibility Checks

- **Deterministic Reproducibility:** `run_synthetic_revalidation.py` executed twice consecutively; `confusion_matrices.json` matched byte-for-byte between Run 1 and Run 2.
- **Data Integrity:** All `15` discovered image counts, SHA-256 digests, `41` `v2` label rows, and `127` `raw_predictions.csv` rows cross-check consistently with [`evaluation_metrics.json`](evaluation_metrics.json) and [`confusion_matrices.json`](confusion_matrices.json).
- **Limitations:** Sample size (`n=15` synthetic images), provisional unverified reference labels, and offline prohibition on live `2026-12-v2` Cloudflare evaluation prevent claiming validated `2026-12-v2` multi-criterion accuracy.
