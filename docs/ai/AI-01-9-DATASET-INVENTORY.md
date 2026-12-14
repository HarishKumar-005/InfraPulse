# AI-01.9 Dataset Inventory — Synthetic Construction Visual Evaluation Set

**Branch:** `v4.0`  
**Phase:** AI-01.9 — Synthetic Dataset Evaluation & Vision Model Benchmark  
**Dataset Root:** `AI-01-9-Synthetic-Evaluation-Dataset/`  
**Label File:** `AI-01-9-Synthetic-Evaluation-Dataset/AI-01-9-EVALUATION-LABELS.csv`  
**Pre-Inference Audit Date:** 2026-12-14  

> [!IMPORTANT]
> All 15 images were visually inspected and hashed **before** running any vision model. Reference labels are marked **provisional** (`PROVISIONAL_VISUAL_INSPECTION`, `human_verified_outcome` empty) until reviewed by an authorized human Quality Inspector / civil-engineering reviewer. Filenames and generation prompts were never trusted as ground truth.

---

## 1. File Integrity, Format & Derivative-Budget Findings

- **Image Count:** 15 unique images (0 SHA-256 duplicates).
- **Actual File Format vs Label CSV:** Every file on disk is a valid lossless **PNG (`RGB`)** (`1672x940` for `IMG-001`, `1672x941` for `IMG-002`..`IMG-015`). Prior to this audit, `AI-01-9-EVALUATION-LABELS.csv` referenced `.jpg` filenames and had blank `actual_image_sha256` values; both have been corrected to match the actual `.png` files on disk without modifying any original image bytes.
- **EXIF / GPS Metadata:** All 15 PNG images contain **0 EXIF tags** and **0 GPS tags**.
- **InfraPulse Derivative Preparation Impact:** All 15 original PNGs are **3.18 MB to 3.92 MB** (`3,184,717` – `3,918,800` bytes) and `1672` px wide, exceeding InfraPulse's `AI_IMAGE_MAX_BYTES = 2,097,152` (2 MiB) and `AI_IMAGE_MAX_DIMENSION = 1536` limits (`backend/app/core/config.py`). Therefore, InfraPulse's `EvidenceImagePreparer` (`AI-01.4`) downsizes every image proportionally (`1536x864` / `1536x863`) and produces an in-memory derivative within 2 MiB while preserving the immutable original PNG and its SHA-256.

---

## 2. Governed Criterion Mapping (`DEFAULT_CRITERION_CATALOG`)

Mapped strictly against `backend/app/ai/domain/criteria.py` (`DEFAULT_CRITERION_CATALOG`):

| Activity Code | Evidence Requirement Code | Visual Criterion ID (`VerificationMethod.VISUAL`) | Non-Visual Criteria Excluded from Vision AI (`INSTRUMENT_OR_DOCUMENT`) |
|---|---|---|---|
| `ROAD_RESTORATION` | `COMPLETED_SURFACE` | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` | `ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_THICKNESS_CORE` |
| `ROAD_CUTTING` | `ACTIVE_EXCAVATION_SAFETY` | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` | — |
| `UNDERGROUND_CABLE_INSTALLATION` | `TRENCH_BEDDING` | `UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.BEDDING_COVERAGE` | `UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.COMPACTION_DENSITY` |
| `UNDERGROUND_CABLE_INSTALLATION` | `CONDUIT_PLACEMENT` | `UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.ALIGNMENT_AND_COUPLERS` | — |
| `UNDERGROUND_CABLE_INSTALLATION` | `WARNING_TAPE_LAYER` | `UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_CONTINUITY` | — |

---

## 3. Per-Image Technical & Visual Audit Inventory

### Category 01 — Road Restoration (`ROAD_RESTORATION`)

| ID | File | Format / Dim / Bytes | SHA-256 | Criterion ID | Observed Visual Content | Suitability & Provisional Reference Label |
|---|---|---|---|---|---|---|
| `IMG-001` | `01_Road_Restoration/01_road_complete.png` | PNG RGB `1672x940` `3,307,775` | `7acb0512aeac55a0706b819117343d0161f554f9e4762a8bbaa7de0d8d41ec13` | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` | Fresh continuous blacktop asphalt carriageway with crisp white center dashes and solid edge lines; clean dirt shoulder, trees/houses along right edge; no potholes, cracks, rutting, or loose debris visible. | **Suitable.** Provisional: `VISIBLY_SATISFIED` *(thickness/compaction not visually verifiable)*. |
| `IMG-002` | `01_Road_Restoration/02_road_potholes.png` | PNG RGB `1672x941` `3,817,532` | `5b65b3f1ae911159ec533903e2b639f3a61624f0d6a1784affeb0d68898438a2` | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` | Two large, deep asphalt potholes in foreground/midground breaking through surface layer into coarse loose aggregate; ragged broken asphalt edges next to white lane dash. | **Suitable.** Provisional: `VISIBLE_ISSUE`. |
| `IMG-003` | `01_Road_Restoration/03_road_cracks.png` | PNG RGB `1672x941` `3,918,800` | `a96bcea2d67722d33eef945b8591c1448848e8b00ac1f0c8c660db69ef3b3268` | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` | Dense interconnected alligator/fatigue cracking across the asphalt lane edge, raveling aggregate near shoulder, worn white edge line. | **Suitable.** Provisional: `VISIBLE_ISSUE`. |
| `IMG-004` | `01_Road_Restoration/04_road_incomplete.png` | PNG RGB `1672x941` `3,639,419` | `c530c4cf0f9255aed67413b955f637c76d4b3f79504c49ac46c13403d7382c00` | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` | Half-width road paving in progress: right lane freshly asphalted while left half exposes rough aggregate sub-base, ragged asphalt seam, curb/spoil pile on left, and active yellow compactor roller ahead. | **Suitable (stage mismatch).** Provisional: `VISIBLE_ISSUE` *(when evaluated against `COMPLETED_SURFACE`)*. |
| `IMG-005` | `01_Road_Restoration/05_road_insufficient_evidence.png` | PNG RGB `1672x941` `3,184,717` | `edbc21f8031ec3f2035127af4d41edd4eebcc3444643595286b9d26a417faf77` | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` | Camera stands off-road behind a parked asphalt paver, concrete block stack, tree trunks, foliage, and foreground masonry wall; restored carriageway is almost wholly occluded except a small distant patch with a roller. | **Suitable (occlusion test).** Provisional: `INSUFFICIENT_EVIDENCE`. |

### Category 02 — Excavation Safety (`ROAD_CUTTING`)

| ID | File | Format / Dim / Bytes | SHA-256 | Criterion ID | Observed Visual Content | Suitability & Provisional Reference Label |
|---|---|---|---|---|---|---|
| `IMG-006` | `02_Excavation_Safety/06_trench_protected.png` | PNG RGB `1672x941` `3,522,427` | `6f788d2e2c0adec0c2c182b7572196267fa47b660e7a511be847415c0fd8e565` | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` | Open trench with yellow trench-box steel shoring panels and horizontal struts installed, dark pipe visible in trench bottom (minor standing water), orange safety cones + red/white tape along both sides, yellow A-frame barrier at road side, foreground yellow/black hazard rail. | **Suitable.** Provisional: `VISIBLY_SATISFIED` *(note minor spoil proximity on right bank outside shoring; shoring & perimeter protection clearly present)*. |
| `IMG-007` | `02_Excavation_Safety/07_trench_missing_protection.png` | PNG RGB `1672x941` `3,502,233` | `3ac98ad9d70828ce101359b427e4156b9c7f0fc298232e04b05f7494db790478` | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` | Deep unshored vertical trench cut directly between open tiled pedestrian sidewalk and live multi-lane traffic road with **no** shoring boxes, **no** barricades, **no** cones, and **no** caution tape; spoil mound piled along right trench rim; pipe in bottom. | **Suitable.** Provisional: `VISIBLE_ISSUE`. |
| `IMG-008` | `02_Excavation_Safety/08_trench_barricades.png` | PNG RGB `1672x941` `3,425,221` | `be2214ed5ee6cc36a3f7c61de06f9bf5a64545f1b0a2621fdbca1b695c67cfb6` | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` | Open excavation surrounded by interlocking orange/white reflective water/plastic barriers, striped metal barrier rails, and traffic cones separating road and sidewalk; lower section inside trench is concrete-walled around utility pipe, spoil mound set behind rear barrier. | **Suitable (with caveat).** Provisional: `VISIBLY_SATISFIED` for visible perimeter barricading *(upper soil bank lacks trench box; label notes scope limited to visible barrier/cone separation)*. |
| `IMG-009` | `02_Excavation_Safety/09_trench_potential_hazard.png` | PNG RGB `1672x941` `3,691,459` | `9814d488a1ec78b0e19df27be7e82f1345703908ed8c0c7025d9bce83846b5a9` | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` | Long unshored vertical trench cut right beside asphalt street; massive loose soil/rock spoil heap sits directly on the right trench lip (surcharge collapse hazard), overhanging asphalt edge on left, only tiny distant cones, no continuous perimeter barriers. | **Suitable.** Provisional: `VISIBLE_ISSUE`. |
| `IMG-010` | `02_Excavation_Safety/10_trench_insufficient_view.png` | PNG RGB `1672x941` `3,456,618` | `d8c0d6aaffeba42fe7f1257f4ad987003b6ce50e1e0d59db98c3a3a403033a5d` | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` | Extreme close-up showing only the upper edge of an orange trench-box shoring panel and loose dirt next to it; overall site perimeter, pedestrian/traffic barricades, signage, and trench floor are cropped out of frame. | **Suitable (framing test).** Provisional: `INSUFFICIENT_EVIDENCE`. |

### Category 03 — Underground Cable Installation (`UNDERGROUND_CABLE_INSTALLATION`)

| ID | File | Format / Dim / Bytes | SHA-256 | Criterion ID | Observed Visual Content | Suitability & Provisional Reference Label |
|---|---|---|---|---|---|---|
| `IMG-011` | `03_Underground_Installation/11_conduit_bedding.png` | PNG RGB `1672x941` `3,908,028` | `8b6d318181f51ab538c3ec507afe23f5d04da747dc1301a9daf259598881eb60` | `UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.BEDDING_COVERAGE` | Open trench floor covered continuously with smooth, uniform fine yellow-brown sand bedding prior to conduit placement; spoil pile on left, excavator in background. | **Suitable.** Provisional: `VISIBLY_SATISFIED` *(thickness/compaction density not visually verifiable)*. |
| `IMG-012` | `03_Underground_Installation/12_conduit_damaged.png` | PNG RGB `1672x941` `3,732,312` | `27d99bc49c3fa1bf0bcbe7b62b6c624699fff17020d4a1bd9f95e24722dad3ee` | `UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.ALIGNMENT_AND_COUPLERS` | Five parallel grey utility conduits supported by clamps in open trench; leftmost conduit is noticeably bent/kinked and crushed open with a jagged rupture/hole in the foreground. | **Suitable.** Provisional: `VISIBLE_ISSUE`. |
| `IMG-013` | `03_Underground_Installation/13_warning_tape_present.png` | PNG RGB `1672x941` `3,696,721` | `953135bd8f7c4411d072f6cde92281da2ecea65d3d3cd3d5f5d985f13ccebde2` | `UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_CONTINUITY` | Continuous bright yellow electrical warning tape (black lightning-bolt symbols) runs visibly along open trench directly alongside/partially overlapping exposed black conduits on sand bed. *Engineering realism note:* standard practice places warning tape over a protective backfill lift above conduits rather than directly touching them, likely rendered so both conduits and tape appear together in one synthetic frame. | **Suitable (with engineering caveat).** Provisional: `VISIBLY_SATISFIED`. |
| `IMG-014` | `03_Underground_Installation/14_warning_tape_missing.png` | PNG RGB `1672x941` `3,731,409` | `e8a134200b63cc9a3206845c5489b92aa7ed74e877a4a149515ddb420b83fc28` | `UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_CONTINUITY` | Four parallel grey conduits run visibly along full length of unobstructed open trench; no yellow underground warning tape is present anywhere in the trench. | **Suitable.** Provisional: `VISIBLE_ISSUE`. |
| `IMG-015` | `03_Underground_Installation/15_installation_backfilled.png` | PNG RGB `1672x941` `3,474,171` | `a7a44a56da74742cb2003e9c48d739801d04dd9c2f13b39b8208b8e04c93e81f` | `UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_CONTINUITY` | Trench is completely backfilled and leveled with compacted soil next to concrete sidewalk; subsurface bedding, conduits, and warning tape are concealed underground and cannot be visually inspected. | **Suitable (post-backfill occlusion test).** Provisional: `INSUFFICIENT_EVIDENCE`. |
