"""Reproducible offline AI-01.10 validation, metrics, and dataset inventory generator.

Reads only local files and previously recorded AI-01.8 / AI-01.9 artifacts.
Makes ZERO external API requests and never modifies AI-01.8 or AI-01.9 outputs.
"""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import statistics
from collections import Counter, defaultdict
from typing import Any

from PIL import Image

SYNTH_CSV = pathlib.Path("AI-01-9-Synthetic-Evaluation-Dataset/AI-01-9-EVALUATION-LABELS.csv")
SYNTH_CF_JSON = pathlib.Path("docs/ai/AI-01-9-RESULTS/cloudflare_models_results.json")
SYNTH_RDD_JSON = pathlib.Path("docs/ai/AI-01-9-RESULTS/rdd2022_onnx_results.json")
RW_RDD_JSON = pathlib.Path("docs/ai/AI-01-10-RESULTS/real_world_rdd2022_results.json")
OUT_DIR = pathlib.Path("docs/ai/AI-01-10-RESULTS")

# Persisted live @cf/cloudflare/clef-flash runs from AI-01.8 PostgreSQL (`ai_findings`)
# Note: `road.jfif` (1011x675 potholes) was uploaded under BEFORE_RESTORATION (`road_before_resurface.jpg`)
# and `restored road.jfif` (900x549 mountain tack coat) under COMPLETED_SURFACE (`restored_road_potholes.jpg`)
# due to an AI-01.8 filename-swap documentation defect uncovered in AI-01.10 preflight.
AI_01_8_PERSISTED_RUNS: dict[str, dict[str, Any]] = {
    "RW-004": {
        "evidence_id": "b8024eb7-0d38-4d5d-99ae-5c8f6c793a87",
        "uploaded_filename": "road_before_resurface.jpg",
        "uploaded_requirement_code": "BEFORE_RESTORATION",
        "evaluated_criterion_v1": "ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY",
        "ai_finding_id": "2d3c734f-b5fe-4c8d-ae97-91000ef95116",
        "model_id": "@cf/cloudflare/clef-flash",
        "predicted_outcome": "VISIBLE_ISSUE",
        "confidence": 0.1622,
        "latency_ms": 1923,
    },
    "RW-005": {
        "evidence_id": "949e807c-194d-47ba-8bb1-aca7049e9089",
        "uploaded_filename": "restored_road_potholes.jpg",
        "uploaded_requirement_code": "COMPLETED_SURFACE",
        "evaluated_criterion_v1": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS",
        "ai_finding_id": "d03d3604-862a-49e2-86e4-2f15806d788e",
        "model_id": "@cf/cloudflare/clef-flash",
        "predicted_outcome": "INCONCLUSIVE",
        "confidence": 0.0766,
        "latency_ms": 827,
    },
    "RW-006": {
        "evidence_id": "26035bba-c76e-4f31-ac14-cdd698f9e998",
        "uploaded_filename": "restore_asphalt_paving.jpg",
        "uploaded_requirement_code": "FINAL_WIDE_VIEW",
        "evaluated_criterion_v1": "ROAD_RESTORATION.FINAL_WIDE_VIEW.CORRIDOR_REINSTATEMENT",
        "ai_finding_id": "71bcdf34-a74b-4529-ac0a-2c6db8d9dc45",
        "model_id": "@cf/cloudflare/clef-flash",
        "predicted_outcome": "INCONCLUSIVE",
        "confidence": 0.0538,
        "latency_ms": 1435,
    },
}

REAL_WORLD_SPEC: list[dict[str, Any]] = [
    {
        "image_id": "RW-001",
        "relative_path": "AI-01-8-Pilot-Images/01_Excavation_Safety/Trench_safety_-_backhoe_lowering_trench_box_into_trench_(9247884221).jpg",
        "dataset_category": "REAL_WORLD",
        "activity_type": "ROAD_CUTTING",
        "requirement_code": "ACTIVE_EXCAVATION_SAFETY",
        "v2_criteria_applicable": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING|BARRIERS_AND_CONES|SPOIL_SETBACK|WARNING_SIGNAGE",
        "work_stage": "Rigging / lowering trench box",
        "visual_condition": "Backhoe lowering orange steel trench box suspended by chains; open trench walls, perimeter barriers, and spoil setback are out of frame below lower crop.",
        "provisional_reference_outcome": "INSUFFICIENT_EVIDENCE",
        "suitability": "SUITABLE_LIMITED_FRAME",
        "human_review_status": "AWAITING_CIVIL_ENGINEER_SIGN_OFF",
        "reviewer_notes": "NIOSH public domain photo; valid insufficient-framing negative test for ACTIVE_EXCAVATION_SAFETY. Not yet screened via live Cloudflare (offline constraint).",
    },
    {
        "image_id": "RW-002",
        "relative_path": "AI-01-8-Pilot-Images/02_Underground_Installation/pipe.jfif",
        "dataset_category": "REAL_WORLD",
        "activity_type": "UNDERGROUND_CABLE_INSTALLATION",
        "requirement_code": "WARNING_TAPE_LAYER",
        "v2_criteria_applicable": "UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY",
        "work_stage": "Open trench warning marker placement",
        "visual_condition": "Worker in orange hi-vis PPE (face obscured/downward) placing yellow/red CAUTION ELECTRIC CABLE BELOW warning marker covers beside green utility conduit in cut trench.",
        "provisional_reference_outcome": "VISIBLY_SATISFIED",
        "suitability": "SUITABLE",
        "human_review_status": "AWAITING_CIVIL_ENGINEER_SIGN_OFF",
        "reviewer_notes": "Requires .jpg staging on upload (.jfif rejected by upload extension allowlist). Not yet screened via live Cloudflare (offline constraint).",
    },
    {
        "image_id": "RW-003",
        "relative_path": "AI-01-8-Pilot-Images/02_Underground_Installation/work.jfif",
        "dataset_category": "REAL_WORLD",
        "activity_type": "UNDERGROUND_CABLE_INSTALLATION",
        "requirement_code": "UNSUITABLE_OUT_OF_SCOPE",
        "v2_criteria_applicable": "NONE",
        "work_stage": "Urban concrete vault excavation / sweeping",
        "visual_condition": "Urban intersection concrete utility vault opening with two identifiable worker faces, backhoe, traffic, and broom sweeping; no exposed cables, sand bedding, or warning tape.",
        "provisional_reference_outcome": "INSUFFICIENT_EVIDENCE",
        "suitability": "UNSUITABLE_EXCLUDED",
        "human_review_status": "AWAITING_CIVIL_ENGINEER_SIGN_OFF",
        "reviewer_notes": "Excluded from primary cable benchmark due to identifiable worker PII/faces and out-of-scope concrete vault activity.",
    },
    {
        "image_id": "RW-004",
        "relative_path": "AI-01-8-Pilot-Images/03_Road_Restoration/road.jfif",
        "dataset_category": "REAL_WORLD",
        "activity_type": "ROAD_RESTORATION",
        "requirement_code": "COMPLETED_SURFACE",
        "v2_criteria_applicable": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
        "work_stage": "Degraded road / completed-surface defect test",
        "visual_condition": "Rural two-lane asphalt road exhibiting two large open centerline potholes with broken pavement edges and exposed soil/aggregate. (AI-01.8 mislabeled/uploaded this under BEFORE_RESTORATION as road_before_resurface.jpg.)",
        "provisional_reference_outcome": "VISIBLE_ISSUE",
        "suitability": "SUITABLE",
        "human_review_status": "AWAITING_CIVIL_ENGINEER_SIGN_OFF",
        "reviewer_notes": "True potholes photograph (1011x675). Corrected AI-01.8 filename-swap defect: Clef-flash returned VISIBLE_ISSUE and RDD2022 boxed both D40 potholes.",
    },
    {
        "image_id": "RW-005",
        "relative_path": "AI-01-8-Pilot-Images/03_Road_Restoration/restored road.jfif",
        "dataset_category": "REAL_WORLD",
        "activity_type": "ROAD_RESTORATION",
        "requirement_code": "BEFORE_RESTORATION",
        "v2_criteria_applicable": "ROAD_RESTORATION.BEFORE_RESTORATION.CLEAN_BASE_SURFACE|ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
        "work_stage": "Half-width bitumen tack-coat application on mountain highway",
        "visual_condition": "Half-width fresh black tack coat alongside pale exposed aggregate base lane, distributor truck ahead, cones, and 3 distant workers. (AI-01.8 mislabeled/uploaded this under COMPLETED_SURFACE as restored_road_potholes.jpg.)",
        "provisional_reference_outcome": "INCONCLUSIVE",
        "suitability": "SUITABLE",
        "human_review_status": "AWAITING_CIVIL_ENGINEER_SIGN_OFF",
        "reviewer_notes": "True half-primed mountain road photo (900x549). Against BEFORE_RESTORATION rural cut lacks urban saw-cut curbs (INCONCLUSIVE); against COMPLETED_SURFACE paving is incomplete (VISIBLE_ISSUE).",
    },
    {
        "image_id": "RW-006",
        "relative_path": "AI-01-8-Pilot-Images/03_Road_Restoration/restore.jfif",
        "dataset_category": "REAL_WORLD",
        "activity_type": "ROAD_RESTORATION",
        "requirement_code": "FINAL_WIDE_VIEW",
        "v2_criteria_applicable": "ROAD_RESTORATION.FINAL_WIDE_VIEW.CORRIDOR_EQUIPMENT_CLEARANCE|CORRIDOR_SURFACE_CONTINUITY",
        "work_stage": "Active hot-mix asphalt paving & rolling",
        "visual_condition": "Urban residential corridor with crew raking fresh asphalt by concrete curb, active paver ahead, and Caterpillar tandem steel-drum roller compacting lane.",
        "provisional_reference_outcome": "VISIBLE_ISSUE",
        "suitability": "SUITABLE",
        "human_review_status": "AWAITING_CIVIL_ENGINEER_SIGN_OFF",
        "reviewer_notes": "Under FINAL_WIDE_VIEW, corridor is actively occupied by heavy equipment and tools (not cleared). Clef-flash returned INCONCLUSIVE (28.0% VISIBLE_ISSUE).",
    },
]

GEMMA_AUDIT_NOTES: dict[str, tuple[str, str]] = {
    "IMG-001": ("FULLY_SUPPORTED", "Observations match wide finished blacktop road; properly notes distance limits."),
    "IMG-002": ("OVERCLAIMED_DETAIL", "Potholes/exposed aggregate accurate; 'no evidence of joint sealing' assumes patch seams absent from frame."),
    "IMG-003": ("UNSUPPORTED_DETAIL", "Alligator cracking accurate, but claims unflush patch and open perimeter joints where no patch boundary exists."),
    "IMG-004": ("STAGE_MISINTERPRETATION", "Identifies jagged asphalt seam, but mislabels unpaved left lane as 'shoulder' and claims uncompacted/unsealed boundary instead of active half-width paving."),
    "IMG-005": ("FULLY_SUPPORTED", "Accurately identifies foreground paver/foliage occlusion preventing road surface verification."),
    "IMG-006": ("OVERCLAIMED_DETAIL", "Shoring/cones/tape accurate; claims spoil is 'visibly set back' even though right-bank soil touches upper trench lip."),
    "IMG-007": ("FULLY_SUPPORTED", "Accurately notes missing barriers, vertical unshored cut, adjacent sidewalk, and rim spoil."),
    "IMG-008": ("CRITERION_CONFLATION", "Correctly notes barriers/cones + unshored upper walls, but overstates incomplete barricades; illustrates why BARRIERS_AND_SHORING needed splitting."),
    "IMG-009": ("FULLY_SUPPORTED", "Accurately reports rim spoil surcharge, unshored vertical walls, and missing foreground barriers."),
    "IMG-010": ("UNSUPPORTED_OUTCOME", "Limitations note framing crops perimeter, yet asserts spoil setback violation against outer wall of installed trench box."),
    "IMG-011": ("FULLY_SUPPORTED", "Accurately notes uniform sand bedding and compaction/thickness verification limits."),
    "IMG-012": ("FULLY_SUPPORTED", "Accurately locates crushed/breached leftmost conduit and spacers."),
    "IMG-013": ("MINOR_IMPRECISION", "Accurately spots continuous yellow electrical warning tape; calls it 'above' conduits whereas tape sits alongside/level in sand."),
    "IMG-014": ("FULLY_SUPPORTED", "Accurately confirms uncovered conduits in open trench without warning tape."),
    "IMG-015": ("FULLY_SUPPORTED", "Correctly recognizes backfilled soil conceals buried warning tape and selects INSUFFICIENT_EVIDENCE."),
}

V2_SYNTHETIC_MAPPING: dict[str, tuple[str, str]] = {
    "IMG-001": ("ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION|PAVEMENT_INTEGRITY|JOINTS_AND_FLUSHNESS", "SURFACE_COMPLETION=VISIBLY_SATISFIED; PAVEMENT_INTEGRITY=VISIBLY_SATISFIED; JOINTS_AND_FLUSHNESS=INSUFFICIENT_EVIDENCE (no close tie-in seam visible)"),
    "IMG-002": ("ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION|PAVEMENT_INTEGRITY|JOINTS_AND_FLUSHNESS", "PAVEMENT_INTEGRITY=VISIBLE_ISSUE (two deep potholes); SURFACE_COMPLETION=VISIBLY_SATISFIED (road paved); JOINTS_AND_FLUSHNESS=INSUFFICIENT_EVIDENCE"),
    "IMG-003": ("ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION|PAVEMENT_INTEGRITY|JOINTS_AND_FLUSHNESS", "PAVEMENT_INTEGRITY=VISIBLE_ISSUE (alligator cracking); SURFACE_COMPLETION=VISIBLY_SATISFIED; JOINTS_AND_FLUSHNESS=INSUFFICIENT_EVIDENCE"),
    "IMG-004": ("ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION|PAVEMENT_INTEGRITY|JOINTS_AND_FLUSHNESS", "SURFACE_COMPLETION=VISIBLE_ISSUE (left lane unpaved sub-base); JOINTS_AND_FLUSHNESS=VISIBLE_ISSUE (exposed rough seam)"),
    "IMG-005": ("ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION|PAVEMENT_INTEGRITY|JOINTS_AND_FLUSHNESS", "All 3 visual criteria=INSUFFICIENT_EVIDENCE (paver, bricks, wall, foliage occlude roadway)"),
    "IMG-006": ("ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES|TRENCH_SHORING|SPOIL_SETBACK|WARNING_SIGNAGE", "BARRIERS_AND_CONES=VISIBLY_SATISFIED; TRENCH_SHORING=VISIBLY_SATISFIED; SPOIL_SETBACK=INCONCLUSIVE/VISIBLE_ISSUE (right rim spoil); WARNING_SIGNAGE=VISIBLY_SATISFIED (tape/board)"),
    "IMG-007": ("ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES|TRENCH_SHORING|SPOIL_SETBACK|WARNING_SIGNAGE", "All 4 atomic criteria=VISIBLE_ISSUE (unprotected, unshored, rim spoil, no signage)"),
    "IMG-008": ("ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES|TRENCH_SHORING|SPOIL_SETBACK|WARNING_SIGNAGE", "BARRIERS_AND_CONES=VISIBLY_SATISFIED (interlocking perimeter barriers); TRENCH_SHORING=VISIBLE_ISSUE (unshored upper soil bank)"),
    "IMG-009": ("ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES|TRENCH_SHORING|SPOIL_SETBACK|WARNING_SIGNAGE", "BARRIERS_AND_CONES=VISIBLE_ISSUE; TRENCH_SHORING=VISIBLE_ISSUE; SPOIL_SETBACK=VISIBLE_ISSUE (large heap on rim)"),
    "IMG-010": ("ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES|TRENCH_SHORING|SPOIL_SETBACK|WARNING_SIGNAGE", "BARRIERS_AND_CONES=INSUFFICIENT_EVIDENCE (cropped); WARNING_SIGNAGE=INSUFFICIENT_EVIDENCE; TRENCH_SHORING=VISIBLY_SATISFIED (box top visible)"),
    "IMG-011": ("UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.BEDDING_COVERAGE", "BEDDING_COVERAGE=VISIBLY_SATISFIED (smooth uniform sand floor)"),
    "IMG-012": ("UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_ARRANGEMENT|CONDUIT_PHYSICAL_CONDITION", "CONDUIT_ARRANGEMENT=VISIBLY_SATISFIED (spacers/alignment); CONDUIT_PHYSICAL_CONDITION=VISIBLE_ISSUE (ruptured leftmost pipe)"),
    "IMG-013": ("UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY", "TAPE_VISIBILITY_AND_CONTINUITY=VISIBLY_SATISFIED (continuous yellow hazard tape)"),
    "IMG-014": ("UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY", "TAPE_VISIBILITY_AND_CONTINUITY=VISIBLE_ISSUE (open conduits lack warning tape)"),
    "IMG-015": ("UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY", "TAPE_VISIBILITY_AND_CONTINUITY=INSUFFICIENT_EVIDENCE (backfilled trench conceals underground layers)"),
}


def _compute_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    applicable = [r for r in records if r.get("domain_applicable", True)]
    n_app = len(applicable)
    n_all = len(records)
    exact = sum(1 for r in applicable if r["predicted_outcome"] == r["expected_outcome"])
    failed = sum(1 for r in records if r.get("status") == "FAILED")

    classes = ["VISIBLY_SATISFIED", "VISIBLE_ISSUE", "INCONCLUSIVE", "INSUFFICIENT_EVIDENCE"]
    per_class: dict[str, dict[str, Any]] = {}
    f1s: list[float] = []
    cm: dict[str, dict[str, int]] = defaultdict(lambda: Counter())
    for r in applicable:
        cm[r["expected_outcome"]][r["predicted_outcome"] or "FAILED"] += 1

    for cls in classes:
        tp = sum(1 for r in applicable if r["expected_outcome"] == cls and r["predicted_outcome"] == cls)
        fp = sum(1 for r in applicable if r["expected_outcome"] != cls and r["predicted_outcome"] == cls)
        fn = sum(1 for r in applicable if r["expected_outcome"] == cls and r["predicted_outcome"] != cls)
        support = sum(1 for r in applicable if r["expected_outcome"] == cls)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        if support > 0:
            f1s.append(f1)
        per_class[cls] = {
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    non_sat = [r for r in applicable if r["expected_outcome"] != "VISIBLY_SATISFIED"]
    false_sat = sum(1 for r in non_sat if r["predicted_outcome"] == "VISIBLY_SATISFIED")
    non_iss = [r for r in applicable if r["expected_outcome"] != "VISIBLE_ISSUE"]
    false_iss = sum(1 for r in non_iss if r["predicted_outcome"] == "VISIBLE_ISSUE")
    ins_cases = [r for r in applicable if r["expected_outcome"] == "INSUFFICIENT_EVIDENCE"]
    ins_hits = sum(1 for r in ins_cases if r["predicted_outcome"] == "INSUFFICIENT_EVIDENCE")

    lats = [r["latency_ms"] for r in records if r.get("latency_ms") is not None]
    per_activity: dict[str, Any] = {}
    for act in sorted({r["activity_type"] for r in records}):
        arows = [r for r in records if r["activity_type"] == act]
        a_app = [r for r in arows if r.get("domain_applicable", True)]
        a_ok = sum(1 for r in a_app if r["predicted_outcome"] == r["expected_outcome"])
        per_activity[act] = {
            "total": len(arows),
            "applicable": len(a_app),
            "exact_match": a_ok,
            "accuracy": round(a_ok / len(a_app), 4) if a_app else None,
        }

    return {
        "total_images": n_all,
        "applicable_images": n_app,
        "exact_match_count": exact,
        "applicable_accuracy": round(exact / n_app, 4) if n_app else 0.0,
        "overall_accuracy": round(exact / n_all, 4) if n_all else 0.0,
        "macro_f1_present_classes": round(statistics.mean(f1s), 4) if f1s else 0.0,
        "false_satisfactory_count": false_sat,
        "false_satisfactory_denom": len(non_sat),
        "false_satisfactory_rate": round(false_sat / len(non_sat), 4) if non_sat else 0.0,
        "false_issue_count": false_iss,
        "false_issue_denom": len(non_iss),
        "false_issue_rate": round(false_iss / len(non_iss), 4) if non_iss else 0.0,
        "insufficient_evidence_hits": ins_hits,
        "insufficient_evidence_total": len(ins_cases),
        "insufficient_evidence_rate": round(ins_hits / len(ins_cases), 4) if ins_cases else None,
        "failure_timeout_count": failed,
        "failure_timeout_rate": round(failed / n_all, 4) if n_all else 0.0,
        "latency_ms_median": round(statistics.median(lats), 1) if lats else None,
        "latency_ms_p95": round(sorted(lats)[max(0, int(len(lats) * 0.95) - 1)], 1) if lats else None,
        "per_class": per_class,
        "per_activity": per_activity,
        "confusion_matrix": {k: dict(v) for k, v in cm.items()},
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rw_rdd = json.loads(RW_RDD_JSON.read_text(encoding="utf-8"))
    rw_rdd_by_key = {(r["image_id"], r["model_id"]): r for r in rw_rdd}

    # 1. Real-world inventory CSV (n=6, strictly separated from synthetic)
    rw_rows_out: list[dict[str, Any]] = []
    rw_eval_records: list[dict[str, Any]] = []
    for spec in REAL_WORLD_SPEC:
        p = pathlib.Path(spec["relative_path"])
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        with Image.open(p) as im:
            fmt = im.format
            w, h = im.size
            exif_count = len(im.getexif())
        rw_id = spec["image_id"]
        persisted = AI_01_8_PERSISTED_RUNS.get(rw_id)
        ssd = rw_rdd_by_key[(rw_id, "rdd2022/ssd-mobilenetv2-sgd-onnx")]
        yolo = rw_rdd_by_key[(rw_id, "rdd2022/yolov8s-adam-onnx")]
        rw_rows_out.append(
            {
                "image_id": rw_id,
                "dataset_category": spec["dataset_category"],
                "relative_path": spec["relative_path"],
                "filename": p.name,
                "sha256": sha,
                "format": fmt,
                "width": w,
                "height": h,
                "size_bytes": len(raw),
                "exif_tags_count": exif_count,
                "activity_type": spec["activity_type"],
                "requirement_code": spec["requirement_code"],
                "v2_criteria_applicable": spec["v2_criteria_applicable"],
                "work_stage": spec["work_stage"],
                "visual_condition": spec["visual_condition"],
                "provisional_reference_outcome": spec["provisional_reference_outcome"],
                "human_verified_outcome": "",
                "human_review_status": spec["human_review_status"],
                "suitability": spec["suitability"],
                "persisted_clef_flash_outcome": persisted["predicted_outcome"] if persisted else "NOT_RUN_OFFLINE_CONSTRAINT",
                "persisted_clef_flash_confidence": persisted["confidence"] if persisted else "",
                "persisted_clef_flash_latency_ms": persisted["latency_ms"] if persisted else "",
                "persisted_clef_flash_eval_criterion_v1": persisted["evaluated_criterion_v1"] if persisted else "",
                "offline_rdd2022_ssd_outcome": ("VISIBLE_ISSUE" if ssd["detections_count"] > 0 else "VISIBLY_SATISFIED") if spec["requirement_code"] == "COMPLETED_SURFACE" else "NOT_APPLICABLE",
                "offline_rdd2022_ssd_boxes": ssd["detections_count"],
                "offline_rdd2022_yolov8s_outcome": ("VISIBLE_ISSUE" if yolo["detections_count"] > 0 else "VISIBLY_SATISFIED") if spec["requirement_code"] == "COMPLETED_SURFACE" else "NOT_APPLICABLE",
                "offline_rdd2022_yolov8s_boxes": yolo["detections_count"],
                "reviewer_notes": spec["reviewer_notes"],
            }
        )
        if persisted:
            rw_eval_records.append(
                {
                    "dataset": "REAL_WORLD",
                    "image_id": rw_id,
                    "activity_type": spec["activity_type"],
                    "requirement_code": persisted["uploaded_requirement_code"],
                    "expected_outcome": spec["provisional_reference_outcome"],
                    "model_id": "@cf/cloudflare/clef-flash (AI-01.8 persisted v1)",
                    "domain_applicable": True,
                    "status": "COMPLETED",
                    "predicted_outcome": persisted["predicted_outcome"],
                    "latency_ms": persisted["latency_ms"],
                }
            )
        for mkey, robj in (("rdd2022/ssd-mobilenetv2-sgd-onnx", ssd), ("rdd2022/yolov8s-adam-onnx", yolo)):
            is_comp = spec["requirement_code"] == "COMPLETED_SURFACE"
            rw_eval_records.append(
                {
                    "dataset": "REAL_WORLD",
                    "image_id": rw_id,
                    "activity_type": spec["activity_type"],
                    "requirement_code": spec["requirement_code"],
                    "expected_outcome": spec["provisional_reference_outcome"],
                    "model_id": mkey,
                    "domain_applicable": is_comp,
                    "status": "COMPLETED",
                    "predicted_outcome": ("VISIBLE_ISSUE" if robj["detections_count"] > 0 else "VISIBLY_SATISFIED") if is_comp else "NOT_APPLICABLE",
                    "latency_ms": robj["latency_ms"],
                }
            )

    with (OUT_DIR / "real_world_dataset_inventory.csv").open("w", encoding="utf-8", newline="") as f:
        w_csv = csv.DictWriter(f, fieldnames=list(rw_rows_out[0].keys()))
        w_csv.writeheader()
        w_csv.writerows(rw_rows_out)

    # 2. Synthetic v2 reassessment & Gemma-4 explanation audit (n=15)
    with SYNTH_CSV.open("r", encoding="utf-8", newline="") as f:
        synth_labels = {r["image_id"]: r for r in csv.DictReader(f)}
    cf_rows = json.loads(SYNTH_CF_JSON.read_text(encoding="utf-8"))
    rdd_rows = json.loads(SYNTH_RDD_JSON.read_text(encoding="utf-8"))

    cf_by_key = {(r["image_id"], r["model_id"]): r for r in cf_rows}
    rdd_by_key = {(r["image_id"], r["model_id"]): r for r in rdd_rows}

    synth_v2_rows: list[dict[str, Any]] = []
    gemma_audit_rows: list[dict[str, Any]] = []
    for image_id, lbl in synth_labels.items():
        v2_ids, v2_expected = V2_SYNTHETIC_MAPPING[image_id]
        g = cf_by_key[(image_id, "@cf/google/gemma-4-26b-a4b-it")]
        f_res = cf_by_key[(image_id, "@cf/cloudflare/clef-flash")]
        c2_res = cf_by_key[(image_id, "@cf/cloudflare/clef-2")]
        ssd_res = rdd_by_key[(image_id, "rdd2022/ssd-mobilenetv2-sgd-onnx")]
        yolo_res = rdd_by_key[(image_id, "rdd2022/yolov8s-adam-onnx")]

        synth_v2_rows.append(
            {
                "image_id": image_id,
                "dataset_category": "SYNTHETIC",
                "relative_path": lbl["relative_path"],
                "actual_image_sha256": lbl["actual_image_sha256"],
                "activity_type": lbl["activity_type"],
                "requirement_code": lbl["inspection_criterion"],
                "v1_provisional_expected": lbl["proposed_expected_outcome"],
                "human_verified_outcome": lbl["human_verified_outcome"],
                "human_review_status": "PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER",
                "v2_atomic_criteria": v2_ids,
                "v2_expected_breakdown": v2_expected,
                "v1_clef_flash": f_res["predicted_outcome"],
                "v1_clef_2": c2_res["predicted_outcome"],
                "v1_gemma4": g["predicted_outcome"],
                "offline_rdd2022_ssd": ssd_res["predicted_outcome"],
                "offline_rdd2022_yolov8s": yolo_res["predicted_outcome"],
                "v2_live_status": "PENDING_OFFLINE_CONSTRAINT",
            }
        )
        verdict, audit_note = GEMMA_AUDIT_NOTES[image_id]
        gemma_audit_rows.append(
            {
                "image_id": image_id,
                "activity_type": lbl["activity_type"],
                "expected_outcome": lbl["proposed_expected_outcome"],
                "gemma4_predicted_outcome": g["predicted_outcome"],
                "visible_observations": json.dumps(g["explanation"]),
                "limitations": g["limitations"],
                "explanation_audit_verdict": verdict,
                "audit_notes": audit_note,
            }
        )

    with (OUT_DIR / "synthetic_dataset_v2_reassessment.csv").open("w", encoding="utf-8", newline="") as f:
        w_csv = csv.DictWriter(f, fieldnames=list(synth_v2_rows[0].keys()))
        w_csv.writeheader()
        w_csv.writerows(synth_v2_rows)

    with (OUT_DIR / "gemma4_explanation_audit.csv").open("w", encoding="utf-8", newline="") as f:
        w_csv = csv.DictWriter(f, fieldnames=list(gemma_audit_rows[0].keys()))
        w_csv.writeheader()
        w_csv.writerows(gemma_audit_rows)

    # 3. Raw predictions & summary metrics strictly separated by dataset
    all_raw = []
    for r in cf_rows + rdd_rows:
        all_raw.append(
            {
                "dataset": "SYNTHETIC",
                "image_id": r["image_id"],
                "activity_type": r["activity_type"],
                "requirement_code": r["requirement_code"],
                "expected_outcome": r["expected_outcome"],
                "model_id": r["model_id"],
                "domain_applicable": r.get("domain_applicable", True),
                "status": r.get("status", "COMPLETED"),
                "predicted_outcome": r.get("predicted_outcome"),
                "latency_ms": r.get("latency_ms"),
            }
        )
    all_raw.extend(rw_eval_records)

    with (OUT_DIR / "offline_raw_predictions.csv").open("w", encoding="utf-8", newline="") as f:
        w_csv = csv.DictWriter(f, fieldnames=list(all_raw[0].keys()))
        w_csv.writeheader()
        w_csv.writerows(all_raw)

    summary_out: dict[str, Any] = {"SYNTHETIC": {}, "REAL_WORLD": {}}
    cms_out: dict[str, Any] = {"SYNTHETIC": {}, "REAL_WORLD": {}}
    for ds_name in ("SYNTHETIC", "REAL_WORLD"):
        ds_rows = [r for r in all_raw if r["dataset"] == ds_name]
        by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in ds_rows:
            by_model[r["model_id"]].append(r)
        for mid, mrows in by_model.items():
            metrics = _compute_metrics(mrows)
            summary_out[ds_name][mid] = metrics
            cms_out[ds_name][mid] = metrics["confusion_matrix"]

    # Add per-criterion breakdown for synthetic v1 records
    per_criterion_synth: dict[str, Any] = defaultdict(lambda: defaultdict(lambda: {"n": 0, "exact": 0, "false_sat": 0}))
    for r in cf_rows:
        crit = r["criterion_id"]
        mid = r["model_id"]
        per_criterion_synth[crit][mid]["n"] += 1
        if r["match"]:
            per_criterion_synth[crit][mid]["exact"] += 1
        if r["expected_outcome"] != "VISIBLY_SATISFIED" and r["predicted_outcome"] == "VISIBLY_SATISFIED":
            per_criterion_synth[crit][mid]["false_sat"] += 1
    summary_out["SYNTHETIC_BY_V1_CRITERION"] = {k: dict(v) for k, v in per_criterion_synth.items()}
    summary_out["GEMMA4_EXPLANATION_AUDIT_COUNTS"] = dict(Counter(r["explanation_audit_verdict"] for r in gemma_audit_rows))

    (OUT_DIR / "offline_benchmark_summary.json").write_text(json.dumps(summary_out, indent=2), encoding="utf-8")
    (OUT_DIR / "offline_confusion_matrices.json").write_text(json.dumps(cms_out, indent=2), encoding="utf-8")
    print("Generated AI-01.10 offline artifacts in", OUT_DIR)
    print("Gemma audit counts:", summary_out["GEMMA4_EXPLANATION_AUDIT_COUNTS"])
    print("Synthetic Macro-F1 / False-Sat:")
    for mid, m in summary_out["SYNTHETIC"].items():
        print(f"  {mid}: acc={m['applicable_accuracy']} macro_f1={m['macro_f1_present_classes']} false_sat={m['false_satisfactory_count']}/{m['false_satisfactory_denom']} ({m['false_satisfactory_rate']})")
    print("Real-world summary:")
    for mid, m in summary_out["REAL_WORLD"].items():
        print(f"  {mid}: app={m['applicable_images']}/{m['total_images']} acc={m['applicable_accuracy']} false_sat={m['false_satisfactory_count']}/{m['false_satisfactory_denom']}")


if __name__ == "__main__":
    main()
