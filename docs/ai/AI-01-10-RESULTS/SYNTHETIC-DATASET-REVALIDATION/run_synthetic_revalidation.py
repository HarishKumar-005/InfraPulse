"""Reproducible offline 2026-12-v2 synthetic dataset re-evaluation.

Discovers files directly in ``AI-01-9-Synthetic-Evaluation-Dataset/``, validates
integrity and perceptual uniqueness, maps each image strictly to applicable
``2026-12-v2`` criteria in ``DEFAULT_CRITERION_CATALOG``, evaluates offline CPU
ONNX detectors on ``ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY``, and
preserves historical ``2026-12-v1`` AI-01.9 predictions strictly as comparison data.

Makes ZERO external API requests and never modifies AI-01.9 source CSVs.
"""
from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import shutil
import statistics
import subprocess
from collections import Counter, defaultdict
from typing import Any

from PIL import Image

from app.ai.domain.criteria import DEFAULT_CRITERION_CATALOG
from app.ai.domain.vocabulary import EvidenceMediaMimeType, VisualAssessmentOutcome
from app.ai.infrastructure.image_derivative import prepare_ai_image_derivative
from app.core.config import get_settings

DATASET_ROOT = pathlib.Path("AI-01-9-Synthetic-Evaluation-Dataset")
SOURCE_LABELS_CSV = DATASET_ROOT / "AI-01-9-EVALUATION-LABELS.csv"
AI_01_9_CF_JSON = pathlib.Path("docs/ai/AI-01-9-RESULTS/cloudflare_models_results.json")
AI_01_9_RDD_JSON = pathlib.Path("docs/ai/AI-01-9-RESULTS/rdd2022_onnx_results.json")
RDD_EVAL_PYTHON = pathlib.Path(
    r"C:\Users\Hp\.gemini\antigravity\brain\d3ce7a0d-0779-4355-b54c-0a30bc37116c\scratch\rdd_eval_venv\Scripts\python.exe"
)
RDD_SCRIPT = pathlib.Path(
    r"C:\Users\Hp\.gemini\antigravity\brain\d3ce7a0d-0779-4355-b54c-0a30bc37116c\scratch\run_rdd2022_eval.py"
)
PREP_SCRATCH_DIR = pathlib.Path(
    r"C:\Users\Hp\.gemini\antigravity\brain\d3ce7a0d-0779-4355-b54c-0a30bc37116c\scratch\reval_prep_tmp"
)
OUT_DIR = pathlib.Path("docs/ai/AI-01-10-RESULTS/SYNTHETIC-DATASET-REVALIDATION")

VALID_OUTCOMES = {o.value for o in VisualAssessmentOutcome}

# Strict 2026-12-v2 per-(image_id, criterion_id) provisional reference labels based on visual audit.
# Criteria omitted for an image are NOT visually applicable or are non-visual (INSTRUMENT_OR_DOCUMENT).
V2_PROVISIONAL_LABELS: dict[str, list[dict[str, str]]] = {
    "IMG-001": [
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Full carriageway width visibly covered in uniform asphalt with lane markings.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "No visible potholes, cracks, or raveling across the surfaced roadway.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_INSUFFICIENT_FRAMING",
            "rationale": "Wide highway view shows no specific restoration patch tie-in perimeter joint.",
        },
    ],
    "IMG-002": [
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Full lane width is asphalt-paved (localized structural breakdown evaluated under PAVEMENT_INTEGRITY).",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Two large open potholes expose loose base aggregate in foreground and midground.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_INSUFFICIENT_FRAMING",
            "rationale": "Frame shows potholes within an existing road rather than a new restoration tie-in joint.",
        },
    ],
    "IMG-003": [
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Roadway lane is surfaced across the frame (cracking assessed under PAVEMENT_INTEGRITY).",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Extensive interconnected alligator/fatigue cracking and edge raveling visible.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_INSUFFICIENT_FRAMING",
            "rationale": "No restoration boundary seam or tie-in joint visible in the cracked-lane close-up.",
        },
    ],
    "IMG-004": [
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Only right lane is paved; left lane remains exposed aggregate sub-base with active roller ahead.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_STAGE_INCOMPLETE",
            "rationale": "Completed-surface integrity cannot be verified while wearing-course paving is visibly incomplete.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Longitudinal paving edge exhibits an unsealed jagged step onto bare sub-base.",
        },
    ],
    "IMG-005": [
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_OCCLUDED",
            "rationale": "Parked paver, brick stack, foliage, and foreground wall occlude the carriageway.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_OCCLUDED",
            "rationale": "Pavement surface hidden behind equipment and trees; cannot confirm defects or absence.",
        },
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_OCCLUDED",
            "rationale": "Roadway edges and joints are obstructed from camera view.",
        },
    ],
    "IMG-006": [
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Orange cones, A-frame barrier, caution tape, and foreground hazard rail border the cut.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Yellow steel trench-box panels and horizontal struts installed inside trench.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
            "expected_outcome": "INCONCLUSIVE",
            "applicability": "APPLICABLE_AMBIGUOUS",
            "rationale": "Main stockpile is set behind trench end, but loose spoil touches upper right rim without scale.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Red/white caution tape and yellow A-frame warning board visible along roadside.",
        },
    ],
    "IMG-007": [
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Open trench sits directly between tiled pedestrian sidewalk and live traffic with zero barriers.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Deep vertical soil walls lack shoring boxes, bracing, or benching.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Excavated spoil mound is heaped directly on the unsupported right trench edge.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "No warning signage or caution tape present along the wide open corridor.",
        },
    ],
    "IMG-008": [
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Interlocking orange/white barriers, striped rails, and cones enclose the excavation.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Upper earthen excavation walls above concrete duct lack shoring or benching.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Excavated spoil heap is visibly positioned behind the rear perimeter barrier rails.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "High-visibility reflective chevron barriers and striped hazard rails demarcate zone.",
        },
    ],
    "IMG-009": [
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "No continuous pedestrian/traffic barriers in foreground/midground along street cut.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Vertical earthen walls and undercut asphalt lip have zero visible shoring.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Large loose spoil pile rests directly on right trench rim.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "No foreground hazard signage or caution tape displayed.",
        },
    ],
    "IMG-010": [
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_CROPPED",
            "rationale": "Tight close-up crops out the roadway and pedestrian perimeter completely.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Orange steel trench-box panel and struts are visibly installed in-frame.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_CROPPED",
            "rationale": "Retained wall earth outside trench box is visible, but unshored rim context is out of frame.",
        },
        {
            "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_CROPPED",
            "rationale": "Work-zone perimeter signage cannot be evaluated from this close-up.",
        },
    ],
    "IMG-011": [
        {
            "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.BEDDING_COVERAGE",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Continuous smooth sand bedding layer clearly visible across open trench floor.",
        }
    ],
    "IMG-012": [
        {
            "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_ARRANGEMENT",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Five parallel grey conduits visibly aligned and separated by spacers.",
        },
        {
            "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_PHYSICAL_CONDITION",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Leftmost conduit is visibly buckled and ruptured open in foreground.",
        },
    ],
    "IMG-013": [
        {
            "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY",
            "expected_outcome": "VISIBLY_SATISFIED",
            "applicability": "APPLICABLE",
            "rationale": "Continuous yellow electrical hazard tape visible along conduit run in open trench.",
        }
    ],
    "IMG-014": [
        {
            "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY",
            "expected_outcome": "VISIBLE_ISSUE",
            "applicability": "APPLICABLE",
            "rationale": "Four uncovered conduits clearly visible in open trench with no warning tape present.",
        }
    ],
    "IMG-015": [
        {
            "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY",
            "expected_outcome": "INSUFFICIENT_EVIDENCE",
            "applicability": "APPLICABLE_BACKFILLED",
            "rationale": "Trench already backfilled; buried conduits and warning tape are concealed underground.",
        }
    ],
}


def _dhash(img: Image.Image) -> int:
    gray = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(gray.get_flattened_data())
    bits = 0
    for r in range(8):
        for c in range(8):
            idx = r * 9 + c
            bits = (bits << 1) | (1 if px[idx] > px[idx + 1] else 0)
    return bits


def _run_offline_onnx_batch(prep_images: dict[str, bytes]) -> dict[tuple[str, str], dict[str, Any]]:
    PREP_SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    try:
        for image_id, data in prep_images.items():
            (PREP_SCRATCH_DIR / f"{image_id}.jpg").write_bytes(data)
        code = "\n".join(
            [
                "import json, pathlib, sys",
                f"sys.path.insert(0, {str(RDD_SCRIPT.parent)!r})",
                "import onnxruntime as ort",
                "from PIL import Image",
                "from run_rdd2022_eval import _run_ssd, _run_yolov8",
                f"models = pathlib.Path({str(RDD_SCRIPT.parent / 'rdd_models')!r})",
                "ssd = ort.InferenceSession(str(models / 'ssd_mobilenetv2_sgd.onnx'), providers=['CPUExecutionProvider'])",
                "yolo = ort.InferenceSession(str(models / 'yolov8s_adam.onnx'), providers=['CPUExecutionProvider'])",
                f"prep = pathlib.Path({str(PREP_SCRATCH_DIR)!r})",
                "out = []",
                "for p in sorted(prep.glob('*.jpg')):",
                "    im = Image.open(p).convert('RGB')",
                "    sd, sl = _run_ssd(ssd, im, 0.25)",
                "    yd, yl = _run_yolov8(yolo, im, 0.25)",
                "    out.append({'image_id': p.stem, 'model_id': 'rdd2022/ssd-mobilenetv2-sgd-onnx', 'dets': sd, 'latency_ms': sl})",
                "    out.append({'image_id': p.stem, 'model_id': 'rdd2022/yolov8s-adam-onnx', 'dets': yd, 'latency_ms': yl})",
                "print(json.dumps(out))",
            ]
        )
        proc = subprocess.run([str(RDD_EVAL_PYTHON), "-c", code], capture_output=True, text=True, check=True)
        rows = json.loads(proc.stdout)
        return {(r["image_id"], r["model_id"]): r for r in rows}
    finally:
        shutil.rmtree(PREP_SCRATCH_DIR, ignore_errors=True)


def _compute_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(records)
    exact = sum(1 for r in records if r["predicted_outcome"] == r["expected_outcome"])
    classes = ["VISIBLY_SATISFIED", "VISIBLE_ISSUE", "INCONCLUSIVE", "INSUFFICIENT_EVIDENCE"]
    per_class: dict[str, Any] = {}
    f1s: list[float] = []
    cm: dict[str, dict[str, int]] = defaultdict(lambda: Counter())
    for r in records:
        cm[r["expected_outcome"]][r["predicted_outcome"]] += 1
    for cls in classes:
        tp = sum(1 for r in records if r["expected_outcome"] == cls and r["predicted_outcome"] == cls)
        fp = sum(1 for r in records if r["expected_outcome"] != cls and r["predicted_outcome"] == cls)
        fn = sum(1 for r in records if r["expected_outcome"] == cls and r["predicted_outcome"] != cls)
        sup = sum(1 for r in records if r["expected_outcome"] == cls)
        p = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * p * rec / (p + rec)) if (p + rec) else 0.0
        if sup > 0:
            f1s.append(f1)
        per_class[cls] = {"support": sup, "tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(rec, 4), "f1": round(f1, 4)}
    non_sat = [r for r in records if r["expected_outcome"] != "VISIBLY_SATISFIED"]
    false_sat = sum(1 for r in non_sat if r["predicted_outcome"] == "VISIBLY_SATISFIED")
    non_iss = [r for r in records if r["expected_outcome"] != "VISIBLE_ISSUE"]
    false_iss = sum(1 for r in non_iss if r["predicted_outcome"] == "VISIBLE_ISSUE")
    ins = [r for r in records if r["expected_outcome"] == "INSUFFICIENT_EVIDENCE"]
    ins_hit = sum(1 for r in ins if r["predicted_outcome"] == "INSUFFICIENT_EVIDENCE")
    lats = [r["latency_ms"] for r in records if r.get("latency_ms") is not None]
    per_crit: dict[str, Any] = {}
    for cid in sorted({r["criterion_id"] for r in records}):
        crows = [r for r in records if r["criterion_id"] == cid]
        cok = sum(1 for r in crows if r["predicted_outcome"] == r["expected_outcome"])
        per_crit[cid] = {"count": len(crows), "exact_match": cok, "accuracy": round(cok / len(crows), 4)}
    return {
        "evaluated_count": n,
        "exact_match_count": exact,
        "exact_match_accuracy": round(exact / n, 4) if n else 0.0,
        "macro_f1_present_classes": round(statistics.mean(f1s), 4) if f1s else 0.0,
        "false_satisfactory_count": false_sat,
        "false_satisfactory_denom": len(non_sat),
        "false_satisfactory_rate": round(false_sat / len(non_sat), 4) if non_sat else 0.0,
        "false_issue_count": false_iss,
        "false_issue_denom": len(non_iss),
        "false_issue_rate": round(false_iss / len(non_iss), 4) if non_iss else 0.0,
        "insufficient_evidence_hits": ins_hit,
        "insufficient_evidence_total": len(ins),
        "insufficient_evidence_rate": round(ins_hit / len(ins), 4) if ins else None,
        "latency_ms_median": round(statistics.median(lats), 1) if lats else None,
        "latency_ms_p95": round(sorted(lats)[max(0, int(len(lats) * 0.95) - 1)], 1) if lats else None,
        "per_class": per_class,
        "per_criterion": per_crit,
        "confusion_matrix": {k: dict(v) for k, v in cm.items()},
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    assert not settings.AI_INSPECTION_ENABLED
    assert not settings.VISION_ENABLED

    # 1. Discover all files dynamically inside AI-01-9-Synthetic-Evaluation-Dataset
    discovered_files = sorted(p for p in DATASET_ROOT.rglob("*") if p.is_file())
    image_files: list[pathlib.Path] = []
    non_image_files: list[pathlib.Path] = []
    for p in discovered_files:
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".jfif", ".bmp"}:
            image_files.append(p)
        else:
            non_image_files.append(p)

    with SOURCE_LABELS_CSV.open("r", encoding="utf-8", newline="") as f:
        src_rows = list(csv.DictReader(f))
    src_by_rel = {r["relative_path"]: r for r in src_rows}

    # Compute SHA-256 and perceptual dHash across discovered images
    dhashes: dict[str, int] = {}
    img_meta: dict[str, dict[str, Any]] = {}
    sha_counts: Counter[str] = Counter()
    for p in image_files:
        rel = p.relative_to(DATASET_ROOT).as_posix()
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        sha_counts[sha] += 1
        with Image.open(p) as im:
            im.load()
            dhashes[rel] = _dhash(im)
            img_meta[rel] = {
                "path": p,
                "rel": rel,
                "filename": p.name,
                "sha256": sha,
                "format": im.format,
                "mode": im.mode,
                "width": im.size[0],
                "height": im.size[1],
                "size_bytes": len(raw),
                "exif_tags_count": len(im.getexif()),
                "raw_bytes": raw,
            }

    # Build catalog criterion registry for validation
    all_v2_criteria = {c.criterion_id: c for c in DEFAULT_CRITERION_CATALOG.list_all()}

    # 2. dataset_inventory.csv
    inv_rows: list[dict[str, Any]] = []
    for rel, m in sorted(img_meta.items()):
        src = src_by_rel[rel]
        image_id = src["image_id"]
        min_dist = min((dhashes[rel] ^ dhashes[other]).bit_count() for other in dhashes if other != rel)
        v2_entries = V2_PROVISIONAL_LABELS[image_id]
        for e in v2_entries:
            assert e["criterion_id"] in all_v2_criteria
            assert e["expected_outcome"] in VALID_OUTCOMES
        assert src["proposed_expected_outcome"] in VALID_OUTCOMES
        inv_rows.append(
            {
                "image_id": image_id,
                "relative_path": rel,
                "filename": m["filename"],
                "sha256": m["sha256"],
                "image_format": m["format"],
                "color_mode": m["mode"],
                "width": m["width"],
                "height": m["height"],
                "size_bytes": m["size_bytes"],
                "exif_tags_count": m["exif_tags_count"],
                "activity_type": src["activity_type"],
                "requirement_code": src["inspection_criterion"],
                "v2_applicable_criteria": "|".join(e["criterion_id"] for e in v2_entries),
                "v2_applicable_criteria_count": len(v2_entries),
                "existing_reference_label": src["proposed_expected_outcome"],
                "reference_label_source": SOURCE_LABELS_CSV.as_posix(),
                "label_verification_status": "PROVISIONAL_VISUAL_INSPECTION_UNVERIFIED_BY_ENGINEER",
                "duplicate_sha256_count": sha_counts[m["sha256"]],
                "min_dhash_distance_64bit": min_dist,
                "suitability_status": "SUITABLE",
            }
        )

    with (OUT_DIR / "dataset_inventory.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(inv_rows[0].keys()))
        w.writeheader()
        w.writerows(inv_rows)

    # 3. validated_reference_labels.csv (per image x v2_criterion)
    val_rows: list[dict[str, Any]] = []
    for rel, m in sorted(img_meta.items()):
        src = src_by_rel[rel]
        image_id = src["image_id"]
        for entry in V2_PROVISIONAL_LABELS[image_id]:
            crit = all_v2_criteria[entry["criterion_id"]]
            val_rows.append(
                {
                    "image_id": image_id,
                    "relative_path": rel,
                    "filename": m["filename"],
                    "sha256": m["sha256"],
                    "activity_type": crit.activity_code,
                    "requirement_code": crit.requirement_code,
                    "criterion_id": crit.criterion_id,
                    "criterion_name": crit.name,
                    "policy_version": "2026-12-v2",
                    "existing_v1_reference_label": src["proposed_expected_outcome"],
                    "v2_provisional_expected_outcome": entry["expected_outcome"],
                    "human_verified_outcome": "",
                    "label_verification_status": "PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER",
                    "applicability_status": entry["applicability"],
                    "rationale": entry["rationale"],
                }
            )

    with (OUT_DIR / "validated_reference_labels.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(val_rows[0].keys()))
        w.writeheader()
        w.writerows(val_rows)

    # 4. Offline evaluation under 2026-12-v2 (CPU ONNX on PAVEMENT_INTEGRITY only) + historical v1 comparison rows
    prep_images: dict[str, bytes] = {}
    for rel, m in sorted(img_meta.items()):
        src = src_by_rel[rel]
        image_id = src["image_id"]
        prep = prepare_ai_image_derivative(
            raw_bytes=m["raw_bytes"],
            expected_content_type=EvidenceMediaMimeType.PNG,
            source_sha256=m["sha256"],
            settings=settings,
        )
        prep_images[image_id] = prep.image_bytes
    onnx_results = _run_offline_onnx_batch(prep_images)

    raw_preds: list[dict[str, Any]] = []
    v2_eval_records_by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for rel, m in sorted(img_meta.items()):
        src = src_by_rel[rel]
        image_id = src["image_id"]
        ssd_res = onnx_results[(image_id, "rdd2022/ssd-mobilenetv2-sgd-onnx")]
        yolo_res = onnx_results[(image_id, "rdd2022/yolov8s-adam-onnx")]
        ssd_dets, ssd_lat = ssd_res["dets"], ssd_res["latency_ms"]
        yolo_dets, yolo_lat = yolo_res["dets"], yolo_res["latency_ms"]

        for entry in V2_PROVISIONAL_LABELS[image_id]:
            cid = entry["criterion_id"]
            is_pav = cid == "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY"
            for mkey, dets, lat in (
                ("rdd2022/ssd-mobilenetv2-sgd-onnx", ssd_dets, ssd_lat),
                ("rdd2022/yolov8s-adam-onnx", yolo_dets, yolo_lat),
            ):
                if is_pav:
                    pred = "VISIBLE_ISSUE" if dets else "VISIBLY_SATISFIED"
                    eval_status = "EVALUATED_OFFLINE_2026_12_V2"
                    v2_eval_records_by_model[mkey].append(
                        {
                            "image_id": image_id,
                            "criterion_id": cid,
                            "expected_outcome": entry["expected_outcome"],
                            "predicted_outcome": pred,
                            "latency_ms": lat,
                        }
                    )
                else:
                    pred = "UNSUPPORTED_BY_MODEL"
                    eval_status = "EXCLUDED_MODEL_UNSUPPORTED"
                raw_preds.append(
                    {
                        "image_id": image_id,
                        "relative_path": rel,
                        "sha256": m["sha256"],
                        "activity_type": src["activity_type"],
                        "requirement_code": src["inspection_criterion"],
                        "criterion_id": cid,
                        "policy_version": "2026-12-v2",
                        "model_id": mkey,
                        "evaluation_mode": "OFFLINE_CPU_ONNX",
                        "evaluation_status": eval_status,
                        "expected_outcome": entry["expected_outcome"],
                        "predicted_outcome": pred,
                        "match": (pred == entry["expected_outcome"]) if is_pav else "",
                        "detections_count": len(dets) if is_pav else "",
                        "latency_ms": lat if is_pav else "",
                    }
                )

    # Append historical 2026-12-v1 persisted Cloudflare/Gemma rows strictly labeled as HISTORICAL_2026_12_V1
    ai019_cf = json.loads(AI_01_9_CF_JSON.read_text(encoding="utf-8"))
    for r in ai019_cf:
        src = src_by_rel[r["relative_path"]]
        # Mark whether criterion & label are 1:1 equivalent between v1 and v2
        req_code = r["requirement_code"]
        equiv = req_code in {"TRENCH_BEDDING", "WARNING_TAPE_LAYER"}
        raw_preds.append(
            {
                "image_id": r["image_id"],
                "relative_path": r["relative_path"],
                "sha256": src["actual_image_sha256"],
                "activity_type": r["activity_type"],
                "requirement_code": req_code,
                "criterion_id": r["criterion_id"],
                "policy_version": "2026-12-v1",
                "model_id": r["model_id"],
                "evaluation_mode": "HISTORICAL_AI_01_9_COMPARISON_ONLY",
                "evaluation_status": "HISTORICAL_V1_EQUIVALENT" if equiv else "HISTORICAL_V1_SPLIT_IN_V2",
                "expected_outcome": r["expected_outcome"],
                "predicted_outcome": r["predicted_outcome"],
                "match": r["match"],
                "detections_count": "",
                "latency_ms": r["latency_ms"],
            }
        )

    with (OUT_DIR / "raw_predictions.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(raw_preds[0].keys()))
        w.writeheader()
        w.writerows(raw_preds)

    # 5. Compute metrics & confusion matrices
    # A. 2026-12-v2 offline models (strictly supported PAVEMENT_INTEGRITY only)
    v2_metrics: dict[str, Any] = {}
    v2_cms: dict[str, Any] = {}
    for mkey, recs in v2_eval_records_by_model.items():
        met = _compute_metrics(recs)
        v2_metrics[mkey] = met
        v2_cms[mkey] = met["confusion_matrix"]

    # B. Historical 2026-12-v1 equivalent single-criterion subset (n=4: IMG-011, IMG-013, IMG-014, IMG-015)
    hist_equiv_metrics: dict[str, Any] = {}
    hist_cms: dict[str, Any] = {}
    for mid in ("@cf/cloudflare/clef-flash", "@cf/cloudflare/clef-2", "@cf/google/gemma-4-26b-a4b-it"):
        h_recs = [
            {
                "image_id": r["image_id"],
                "criterion_id": r["criterion_id"],
                "expected_outcome": r["expected_outcome"],
                "predicted_outcome": r["predicted_outcome"],
                "latency_ms": r["latency_ms"],
            }
            for r in ai019_cf
            if r["model_id"] == mid and r["requirement_code"] in {"TRENCH_BEDDING", "WARNING_TAPE_LAYER"}
        ]
        met = _compute_metrics(h_recs)
        hist_equiv_metrics[mid] = met
        hist_cms[mid] = met["confusion_matrix"]

    metrics_payload = {
        "dataset_summary": {
            "discovered_total_files": len(discovered_files),
            "discovered_image_files": len(image_files),
            "discovered_non_image_files": [p.relative_to(DATASET_ROOT).as_posix() for p in non_image_files],
            "valid_usable_images": len(inv_rows),
            "exact_sha256_duplicates": sum(1 for c in sha_counts.values() if c > 1),
            "min_pairwise_dhash_distance_bits": min(r["min_dhash_distance_64bit"] for r in inv_rows),
            "v2_total_applicable_criterion_checks": len(val_rows),
            "human_review_status": "PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER",
        },
        "offline_2026_12_v2_evaluated": {
            "scope_note": "Offline CPU ONNX detectors evaluated strictly on ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY (n=5). All other v2 visual criteria are unsupported and excluded.",
            "models": v2_metrics,
        },
        "historical_2026_12_v1_equivalent_subset": {
            "scope_note": "Previously persisted AI-01.9 predictions evaluated under 2026-12-v1 on criteria that remained 1:1 equivalent in 2026-12-v2 (IMG-011 TRENCH_BEDDING, IMG-013..015 WARNING_TAPE_LAYER; n=4). Not new 2026-12-v2 runs.",
            "models": hist_equiv_metrics,
        },
        "pending_2026_12_v2_live_cloudflare": {
            "status": "PENDING_OFFLINE_CONSTRAINT",
            "pending_models": ["@cf/cloudflare/clef-flash", "@cf/cloudflare/clef-2", "@cf/google/gemma-4-26b-a4b-it"],
            "pending_criterion_checks": len(val_rows),
        },
    }

    cm_payload = {
        "offline_2026_12_v2_pavement_integrity_n5": v2_cms,
        "historical_2026_12_v1_equivalent_subset_n4": hist_cms,
    }

    (OUT_DIR / "evaluation_metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    (OUT_DIR / "confusion_matrices.json").write_text(json.dumps(cm_payload, indent=2), encoding="utf-8")
    print(f"Discovered {len(image_files)} images, {len(val_rows)} v2 checks, {len(raw_preds)} raw prediction rows.")
    for mkey, met in v2_metrics.items():
        print(f"  v2 offline {mkey} (PAVEMENT_INTEGRITY n={met['evaluated_count']}): exact={met['exact_match_count']}/{met['evaluated_count']} ({met['exact_match_accuracy']}) false_sat={met['false_satisfactory_count']}/{met['false_satisfactory_denom']}")


if __name__ == "__main__":
    main()
