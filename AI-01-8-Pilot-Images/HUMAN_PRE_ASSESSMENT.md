# AI-01.8 — Human Pre-Assessment (Completed Prior to Live Inference)

This file records the independent visual inspection and human pre-assessment of every candidate image in `AI-01-8-Pilot-Images/` **before** any live Cloudflare Workers AI (`@cf/cloudflare/clef-flash`) request is executed.

---

## Candidate Image Inventory & Triage

| # | Image Path | Detected Container / Format | Dimensions | Size (bytes) | SHA-256 (prefix) | EXIF / GPS Status | Triage Decision | Target Activity & Criterion |
|---|---|---|---|---|---|---|---|---|
| 1 | `01_Excavation_Safety/Trench_safety_-_backhoe_lowering_trench_box_into_trench_(9247884221).jpg` | JPEG (`.jpg`) | `960 × 1440` | `175,268` | `b248d232aa62` | EXIF `Artist`, `ImageDescription` only; **no GPS** | **SELECTED (Pilot 1)** | `ROAD_CUTTING` / `ACTIVE_EXCAVATION_SAFETY` (`BARRIERS_AND_SHORING`) |
| 2 | `02_Underground_Installation/pipe.jfif` | JPEG (`jfif` ext) | `980 × 670` | `200,839` | `e4b869d3e9ec` | No EXIF; **no GPS** | **SELECTED (Pilot 2)** *(staged as byte-identical `.jpg` for upload allowlist)* | `UNDERGROUND_CABLE_INSTALLATION` / `WARNING_TAPE_LAYER` (`TAPE_CONTINUITY`) |
| 3 | `03_Road_Restoration/restored road.jfif` | JPEG (`jfif` ext) | `900 × 549` | `93,453` | `2ed46f87ab5c` | No EXIF; **no GPS** | **SELECTED (Pilot 3)** *(staged as byte-identical `.jpg` for upload allowlist)* | `ROAD_RESTORATION` / `COMPLETED_SURFACE` (`SURFACE_FINISH_AND_JOINTS`) |
| 4 | `03_Road_Restoration/restore.jfif` | JPEG (`jfif` ext) | `1280 × 853` | `349,204` | `fb5529a81309` | No EXIF; **no GPS** | **SELECTED (Pilot 4 — `FINAL_WIDE_VIEW`)** *(staged as byte-identical `.jpg`)* | `ROAD_RESTORATION` / `FINAL_WIDE_VIEW` (`CORRIDOR_REINSTATEMENT`) |
| 5 | `02_Underground_Installation/work.jfif` | JPEG (`jfif` ext) | `3200 × 2368` | `1,043,759` | `1876b1f04df8` | No EXIF; **no GPS** | **REJECTED / EXCLUDED** | Urban vault excavation shows worker faces and city vehicles without buried conduit/warning tape; `pipe.jfif` is cleaner (`0` faces) |
| 6 | `03_Road_Restoration/road.jfif` | JPEG (`jfif` ext) | `1011 × 675` | `116,197` | `c76ff3d9a7e6` | No EXIF; **no GPS** | **SELECTED (Pilot 5 — `BEFORE_RESTORATION`)** *(staged as byte-identical `.jpg`)* | `ROAD_RESTORATION` / `BEFORE_RESTORATION` (`PREPARED_BOUNDARY`) |

*(Note on `.jfif` files: InfraPulse's strict allowlist in `backend/app/storage/image_processor.py` accepts `.jpg`, `.jpeg`, and `.png` extensions only. Original `.jfif` files in `AI-01-8-Pilot-Images/` are preserved unmodified; byte-identical `.jpg` copies with matching SHA-256 hashes are staged only for upload.)*

---

## Pilot 1 — `01_Excavation_Safety/Trench_safety_-_backhoe_lowering_trench_box_into_trench_(9247884221).jpg`

| Field | Entry |
|---|---|
| Test image filename | `Trench_safety_-_backhoe_lowering_trench_box_into_trench_(9247884221).jpg` |
| Source / creator | Tom Ziegler / NIOSH (U.S. Government public domain work, per EXIF and `README_SETUP.md`) |
| Activity type | `ROAD_CUTTING` |
| Criterion being evaluated | `ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING` (*Visible Excavation Barriers & Shoring Safety*) |
| What is visibly present in the photograph? | A yellow CAT backhoe boom rigging and suspending an orange steel Kundel trench box via 4-leg chains and a yellow lift strap outdoors against cloudy sky and grass. |
| What is visibly absent or unclear? | The open trench itself, pedestrian/traffic perimeter barriers or fencing, spoil-pile setback away from the trench edge, and whether the trench box is seated inside an active excavation pit are out of frame below the lower crop. |
| Human pre-assessment | `INSUFFICIENT_EVIDENCE` |
| Why is this the assessment? | While protective shoring equipment (a trench box) is visibly being rigged/lowered, the photograph does not capture the open excavation perimeter, pedestrian/traffic barriers, spoil setback, or installed in-trench shoring conditions required to assess `BARRIERS_AND_SHORING`. |
| What cannot be concluded from this photograph? | Trench depth, soil stability/classification, trench box rated load compliance, ground conditions below frame, or site safety compliance. |
| Reviewer and date | InfraPulse Pilot Reviewer — `2026-12-12` (recorded prior to AI execution) |

### After inference (complete only after the human pre-assessment is recorded)

| Field | Entry |
|---|---|
| Actual AI outcome | **Not screened via AI** (work package `Trench Excavation — North Corridor` remained at `1/3` mandatory evidence `EVIDENCE_PENDING` because only 1 excavation photo was supplied; not submitted to `UNDER_INSPECTION`) |
| AI explanation (if returned) | N/A |
| AI confidence/probabilities (if returned) | N/A |
| Agreement with human assessment | N/A |
| Reviewer notes | Upload via Field Engineer (`POST .../evidence` `201`) and EXIF removal (`3` EXIF tags -> `0`, SHA-256 `1d92feb3c6f9...`) were verified cleanly in SeaweedFS & PostgreSQL; kept unsubmitted without duplicating photos. |

---

## Pilot 2 — `02_Underground_Installation/pipe.jfif`

| Field | Entry |
|---|---|
| Test image filename | `pipe.jfif` (staged identically as `pipe.jpg`, SHA-256 `e4b869d3e9ec...`) |
| Source / creator | Public underground utility reference photo supplied in `AI-01-8-Pilot-Images/02_Underground_Installation/` |
| Activity type | `UNDERGROUND_CABLE_INSTALLATION` |
| Criterion being evaluated | `UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_CONTINUITY` (*Visible Buried Warning Tape Layer*) |
| What is visibly present in the photograph? | Inside a cut pavement trench, a worker in hi-vis orange coveralls, gloves, and white hard hat (face obscured/facing downward) is positioning a continuous bright yellow/red `"CAUTION ELECTRIC CABLE BELOW"` warning marker/cover layer alongside a green utility conduit. |
| What is visibly absent or unclear? | Remaining corridor spans outside the close-up trench section, backfill cover thickness above the conduit, and final surface cover. |
| Human pre-assessment | `VISIBLY_SATISFIED` |
| Why is this the assessment? | High-visibility `"CAUTION ELECTRIC CABLE BELOW"` warning markers are clearly present and continuously aligned over/alongside the utility conduit run inside the open trench. |
| What cannot be concluded from this photograph? | Electrical continuity, cable insulation test results, sand bedding compaction density, exact burial depth, or compliance along unphotographed corridor sections. |
| Reviewer and date | InfraPulse Pilot Reviewer — `2026-12-12` (recorded prior to AI execution) |

### After inference (complete only after the human pre-assessment is recorded)

| Field | Entry |
|---|---|
| Actual AI outcome | **Not screened via AI** (`WP-001` `UNDERGROUND_CABLE_INSTALLATION` remained unassigned/unstarted and only 2 of 3 required underground photos existed) |
| AI explanation (if returned) | N/A |
| AI confidence/probabilities (if returned) | N/A |
| Agreement with human assessment | N/A |
| Reviewer notes | Retained in `AI-01-8-Pilot-Images/` as staged candidate (`pipe.jfif` / `pipe.jpg`); not uploaded without full 3-item checklist coverage. |

---

## Pilot 3 — `03_Road_Restoration/restored road.jfif`

| Field | Entry |
|---|---|
| Test image filename | `restored road.jfif` (staged identically as `restored_road.jpg`, SHA-256 `2ed46f87ab5c...`) |
| Source / creator | Wikimedia Commons ("Potholes on road", CC BY-SA 4.0, per `README_SETUP.md`) |
| Activity type | `ROAD_RESTORATION` |
| Criterion being evaluated | `ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS` (*Visible Restored Surface Finish & Joint Sealing*) |
| What is visibly present in the photograph? | Close-up view of a two-lane asphalt road containing two large open potholes exposing broken pavement edges and loose gravel across the white dashed centerline, plus minor surface cracking nearby. No people or vehicles are present. |
| What is visibly absent or unclear? | No repaired/flush restored asphalt patch or sealed perimeter joints exist at the damaged centerline location. |
| Human pre-assessment | `VISIBLE_ISSUE` |
| Why is this the assessment? | Despite the filename `"restored road"`, the road surface clearly exhibits severe open potholes, spalled asphalt edges, and exposed aggregate along the centerline, indicating a visible surface defect rather than a completed restoration. |
| What cannot be concluded from this photograph? | Subbase compaction density, remaining pavement thickness outside the pothole edges, laboratory asphalt mix properties, or exact pothole volume/depth. |
| Reviewer and date | InfraPulse Pilot Reviewer — `2026-12-12` (recorded prior to AI execution) |

### After inference (complete only after the human pre-assessment is recorded)

| Field | Entry |
|---|---|
| Actual AI outcome | **Run #1 & Run #2 (`LIVE_CLOUDFLARE`):** `INCONCLUSIVE` |
| AI explanation (if returned) | `None` (Cloudflare Clef-flash does not generate free-form text; adapter strictly kept `explanation = None`) |
| AI confidence/probabilities (if returned) | Confidence `0.0766` (`7.7%`); `INCONCLUSIVE: 0.4156 (41.6%)`, `INSUFFICIENT_EVIDENCE: 0.3102 (31.0%)`, `VISIBLY_SATISFIED: 0.1582 (15.8%)`, `VISIBLE_ISSUE: 0.1160 (11.6%)` (`994` input tokens, `0` output tokens; `1,045 ms` / `827 ms`) |
| Agreement with human assessment | **DISAGREEMENT** (Human: `VISIBLE_ISSUE`; Clef-flash: `INCONCLUSIVE`) |
| Reviewer notes | Demonstrates a real false-negative/under-flagging limitation: Clef-flash scored `INCONCLUSIVE` (`41.6%`) rather than `VISIBLE_ISSUE` (`11.6%`) even though two large open asphalt potholes are clearly visible. Confirms why human `QUALITY_INSPECTOR` review remains essential. |

---

## Pilot 4 — `03_Road_Restoration/restore.jfif`

| Field | Entry |
|---|---|
| Test image filename | `restore.jfif` (staged identically as `restore_asphalt_paving.jpg`, SHA-256 `fb5529a81309...`) |
| Source / creator | Wikimedia Commons ("Heavy machines for asphalt pavement", CC BY-SA 4.0, per `README_SETUP.md`) |
| Activity type | `ROAD_RESTORATION` |
| Criterion being evaluated | `ROAD_RESTORATION.FINAL_WIDE_VIEW.CORRIDOR_REINSTATEMENT` (*Visible Corridor Reinstatement & Site Clearance*) |
| What is visibly present in the photograph? | Wide street corridor view showing crew in hi-vis PPE raking hot-mix asphalt along a concrete curb, an active asphalt paver ahead, a Caterpillar tandem steel-drum roller compacting the mat, and nearby residential trees/sidewalk/street signs. |
| What is visibly absent or unclear? | Corridor is **not yet cleared** of active paving machinery and tools; temporary white chalk/joint lines remain visible and paving is visibly incomplete. |
| Human pre-assessment | `VISIBLE_ISSUE` |
| Why is this the assessment? | Under `CORRIDOR_REINSTATEMENT`, active heavy paving equipment, raking tools, and crew occupy the lane and surface continuity/joint closure are still mid-construction rather than reinstated and cleared. |
| What cannot be concluded from this photograph? | Compacted asphalt density, mat thickness, binder mix compliance, subbase compaction, or long-term ride smoothness. |
| Reviewer and date | InfraPulse Pilot Reviewer — `2026-12-12` (recorded prior to AI execution) |

### After inference (complete only after the human pre-assessment is recorded)

| Field | Entry |
|---|---|
| Actual AI outcome | **`LIVE_CLOUDFLARE`:** `INCONCLUSIVE` |
| AI explanation (if returned) | `None` |
| AI confidence/probabilities (if returned) | Confidence `0.0538` (`5.4%`); `INCONCLUSIVE: 0.3962 (39.6%)`, `VISIBLE_ISSUE: 0.2798 (28.0%)`, `INSUFFICIENT_EVIDENCE: 0.1981 (19.8%)`, `VISIBLY_SATISFIED: 0.1259 (12.6%)` (`1,527` input tokens, `0` output tokens; `1,435 ms`) |
| Agreement with human assessment | **PARTIAL / CAUTIONARY** (Human: `VISIBLE_ISSUE`; Clef-flash: `INCONCLUSIVE` with `VISIBLE_ISSUE` second at `28.0%`) |
| Reviewer notes | Both human and AI declined to mark the active paving scene `VISIBLY_SATISFIED` (`12.6%`); low confidence (`5.4%`) properly signaled visual ambiguity/in-progress status to the inspector. |

---

## Pilot 5 — `03_Road_Restoration/road.jfif`

| Field | Entry |
|---|---|
| Test image filename | `road.jfif` (staged identically as `road_before_resurface.jpg`, SHA-256 `c76ff3d9a7e6...`) |
| Source / creator | Public road-surfacing reference photograph supplied in `AI-01-8-Pilot-Images/03_Road_Restoration/` |
| Activity type | `ROAD_RESTORATION` |
| Criterion being evaluated | `ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY` (*Visible Pre-Restoration Surface & Boundary Prep*) |
| What is visibly present in the photograph? | Mountain highway lane with half-width fresh black tack-coat/bitumen binder applied alongside an exposed pale aggregate base half-lane, 3 distant hi-vis workers, traffic cones, and a distributor truck ahead. |
| What is visibly absent or unclear? | Cut-back urban curb tie-in edges cannot be verified cleanly because only a rural mountain shoulder/rock cut exists, and subbase compaction cannot be seen. |
| Human pre-assessment | `INCONCLUSIVE` |
| Why is this the assessment? | While half the roadway base is visibly prepared and binder-sprayed with traffic cones in place, saw-cut pavement/curb tie-in edges for a patched trench boundary are not clearly applicable or confirmed in this open rural resurfacing frame. |
| What cannot be concluded from this photograph? | Subbase compaction density, moisture content, aggregate gradation, or binder application rate. |
| Reviewer and date | InfraPulse Pilot Reviewer — `2026-12-12` (recorded prior to AI execution) |

### After inference (complete only after the human pre-assessment is recorded)

| Field | Entry |
|---|---|
| Actual AI outcome | **`LIVE_CLOUDFLARE`:** `VISIBLE_ISSUE` |
| AI explanation (if returned) | `None` |
| AI confidence/probabilities (if returned) | Confidence `0.1622` (`16.2%`); `VISIBLE_ISSUE: 0.5396 (54.0%)`, `INSUFFICIENT_EVIDENCE: 0.2134 (21.3%)`, `INCONCLUSIVE: 0.1708 (17.1%)`, `VISIBLY_SATISFIED: 0.0762 (7.6%)` (`1,178` input tokens, `0` output tokens; `1,923 ms`) |
| Agreement with human assessment | **PARTIAL / CONSERVATIVE** (Human: `INCONCLUSIVE`; Clef-flash: `VISIBLE_ISSUE`) |
| Reviewer notes | Because the rural highway shoulder lacked urban saw-cut curb tie-in edges expected by `PREPARED_BOUNDARY`, Clef-flash flagged `VISIBLE_ISSUE` (`54.0%`) while human pre-assessment recorded `INCONCLUSIVE`; neither accepted the boundary preparation without further check. |

---

**Non-Visual Boundary Reminder:** Photographs alone cannot verify concrete compressive strength, compaction density, exact trench depth, asphalt thickness, electrical continuity, or pipeline pressure. AI visual findings are advisory only; final acceptance or rework remains solely with an authorized `QUALITY_INSPECTOR`.
