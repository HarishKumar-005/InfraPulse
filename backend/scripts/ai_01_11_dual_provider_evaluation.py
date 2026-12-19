"""Controlled AI-01.11 dual-provider A/B evaluation script (Gemini Decision 2 vs Clef-flash).

Strictly adheres to all AI-01.11 safety, privacy, dataset-integrity, and budget invariants:
- Evaluates ONLY the 15 synthetic PNG images listed in
  ``AI-01-9-Synthetic-Evaluation-Dataset/AI-01-9-EVALUATION-LABELS.csv``.
- Never touches ``Sample/``, duplicate staging copies, ``AI-01-8-Pilot-Images/``,
  private SeaweedFS objects, or human inspection decisions.
- Reuses ``prepare_ai_image_derivative`` (AI-01.4) once per image so both providers receive
  identical derivative bytes and identical ``2026-12-v2`` criterion semantics.
- Instantiates ``CloudflareClefProvider`` and ``GeminiDecisionProvider`` explicitly without
  mutating application default settings (``AI_INSPECTION_ENABLED=false``,
  ``AI_PROVIDER=cloudflare``).
- Enforces hard live API call limits: <= 15 Gemini attempts, <= 15 Cloudflare attempts,
  <= 30 total attempts, concurrency <= 2 per provider, zero retries (``max_retries=0``).
- Never persists secrets, tokens, API keys, or base64 image payloads in outputs.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import math
import pathlib
import statistics
import sys
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Any

import httpx
from PIL import Image

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.domain.criteria import DEFAULT_CRITERION_CATALOG, DEFAULT_CRITERION_POLICY_VERSION  # noqa: E402
from app.ai.domain.vocabulary import (  # noqa: E402
    DEFAULT_VISUAL_PERMITTED_OUTCOMES,
    EvidenceMediaMimeType,
    VisualAssessmentOutcome,
)
from app.ai.infrastructure.context_assembler import assemble_sanitized_inspection_context  # noqa: E402
from app.ai.infrastructure.image_derivative import prepare_ai_image_derivative  # noqa: E402
from app.ai.providers.base import (  # noqa: E402
    ImageInput,
    VisionInspectionRequest,
    VisionInspectionResult,
)
from app.ai.providers.cloudflare_clef import (  # noqa: E402
    CLEF_PROMPT_VERSION,
    DEFAULT_CLOUDFLARE_CLEF_MODEL_ID,
    CloudflareClefProvider,
)
from app.ai.providers.errors import VisionProviderError  # noqa: E402
from app.ai.providers.gemini_decision import (  # noqa: E402
    DEFAULT_GEMINI_DECISION_MODEL_ID,
    GEMINI_API_VERSION,
    GEMINI_PROMPT_VERSION,
    GeminiDecisionProvider,
    build_gemini_sdk_client,
)
from app.core.config import PLACEHOLDER_CLOUDFLARE_PREFIXES, Settings, get_settings  # noqa: E402

DATASET_ROOT = REPO_ROOT / "AI-01-9-Synthetic-Evaluation-Dataset"
LABELS_CSV = DATASET_ROOT / "AI-01-9-EVALUATION-LABELS.csv"
V2_REF_CSV = (
    REPO_ROOT
    / "docs"
    / "ai"
    / "AI-01-10-RESULTS"
    / "SYNTHETIC-DATASET-REVALIDATION"
    / "validated_reference_labels.csv"
)
OUT_DIR = REPO_ROOT / "docs" / "ai" / "AI-01-11-RESULTS"

# Hard Section 15.5 budget bounds
MAX_ELIGIBLE_IMAGES = 15
MAX_GEMINI_ATTEMPTS = 15
MAX_CLOUDFLARE_ATTEMPTS = 15
MAX_TOTAL_ATTEMPTS = 30
MAX_CONCURRENCY = 2

# Published paid-tier reference rates (output tokens = $0 for decision models)
GEMINI_INPUT_USD_PER_M = 0.10
CLEF_FLASH_INPUT_USD_PER_M = 0.038

REQUIREMENT_HUMAN_CONTEXT: dict[tuple[str, str], tuple[str, str, str]] = {
    (
        "ROAD_RESTORATION",
        "COMPLETED_SURFACE",
    ): (
        "Road Restoration",
        "Completed Surface Inspection",
        (
            "Assess restored carriageway wearing-course completion, surface integrity, "
            "and tie-in edge flushness."
        ),
    ),
    (
        "ROAD_CUTTING",
        "ACTIVE_EXCAVATION_SAFETY",
    ): (
        "Road Cutting",
        "Active Excavation Safety Controls",
        (
            "Assess visible perimeter barriers, trench shoring, spoil edge setback, "
            "and hazard signage."
        ),
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "TRENCH_BEDDING",
    ): (
        "Underground Cable Installation",
        "Trench Bedding Layer",
        "Assess continuous sand or fine-granular bedding along the open trench floor.",
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "CONDUIT_PLACEMENT",
    ): (
        "Underground Cable Installation",
        "Conduit Alignment & Physical Condition",
        "Assess visible conduit alignment/spacers and structural integrity prior to backfill.",
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "WARNING_TAPE_LAYER",
    ): (
        "Underground Cable Installation",
        "Buried Warning Tape Placement",
        "Assess continuous underground utility warning tape visibility in open trenches.",
    ),
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _percentile_sorted(sorted_vals: list[float], pct: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    rank = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    val = sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (rank - lo)
    return round(val, 2)


def _secret_is_valid(val: str | None) -> bool:
    if not val:
        return False
    cleaned = val.strip()
    if not cleaned:
        return False
    lowered = cleaned.lower()
    return not any(lowered.startswith(prefix) for prefix in PLACEHOLDER_CLOUDFLARE_PREFIXES)


def _audit_dataset_and_prepare(
    settings: Settings,
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, str]], dict[str, Any]]:
    if not LABELS_CSV.exists():
        raise FileNotFoundError(f"Missing synthetic dataset CSV: {LABELS_CSV}")
    if not V2_REF_CSV.exists():
        raise FileNotFoundError(f"Missing v2 reference breakdown CSV: {V2_REF_CSV}")

    v2_ref_map: dict[tuple[str, str], dict[str, str]] = {}
    with V2_REF_CSV.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            assert not row["human_verified_outcome"].strip(), (
                f"Unexpected non-blank human_verified_outcome in {row['image_id']}"
            )
            v2_ref_map[(row["image_id"].strip(), row["criterion_id"].strip())] = dict(row)

    with LABELS_CSV.open("r", encoding="utf-8", newline="") as f:
        csv_rows = list(csv.DictReader(f))

    if len(csv_rows) > MAX_ELIGIBLE_IMAGES:
        raise RuntimeError(
            f"Safety halt: found {len(csv_rows)} rows in CSV (> hard cap {MAX_ELIGIBLE_IMAGES})."
        )

    extra_pngs: list[str] = []
    expected_rel_paths = {r["relative_path"].replace("\\", "/").strip() for r in csv_rows}
    for p in sorted(DATASET_ROOT.rglob("*.png")):
        rel = p.relative_to(DATASET_ROOT).as_posix()
        if rel not in expected_rel_paths:
            extra_pngs.append(rel)

    items: list[dict[str, Any]] = []
    activity_counts: Counter[str] = Counter()
    total_visual_checks = 0

    for row in csv_rows:
        image_id = row["image_id"].strip()
        rel_path = row["relative_path"].strip()
        file_path = DATASET_ROOT / rel_path
        if not file_path.is_file():
            raise FileNotFoundError(f"Dataset image missing: {file_path}")

        raw_bytes = file_path.read_bytes()
        sha256 = _sha256_bytes(raw_bytes)
        csv_sha = row["actual_image_sha256"].strip().lower()
        if sha256 != csv_sha:
            raise RuntimeError(
                f"SHA-256 mismatch for {image_id} ({rel_path}): disk={sha256} != csv={csv_sha}"
            )

        with Image.open(file_path) as img:
            fmt = (img.format or "").upper()
            width, height = img.size
            exif_count = len(img.getexif())
            if fmt != "PNG":
                raise RuntimeError(f"Expected PNG for {image_id}, found {fmt}")

        act = row["activity_type"].strip().upper()
        req = row["inspection_criterion"].strip().upper()
        activity_counts[act] += 1

        act_name, req_label, req_desc = REQUIREMENT_HUMAN_CONTEXT[(act, req)]
        sanitized_ctx = assemble_sanitized_inspection_context(
            activity_code=act,
            activity_name=act_name,
            requirement_code=req,
            requirement_label=req_label,
            requirement_description=req_desc,
            photo_guidance=row["inspection_context"].strip() or None,
            policy_version=DEFAULT_CRITERION_POLICY_VERSION,
            catalog=DEFAULT_CRITERION_CATALOG,
        )

        # Verify that every v2 visual criterion is mapped in validated_reference_labels.csv
        for crit in sanitized_ctx.visual_criteria:
            if (image_id, crit.criterion_id) not in v2_ref_map:
                raise RuntimeError(
                    f"Missing v2 provisional label for ({image_id}, {crit.criterion_id})"
                )

        derivative = prepare_ai_image_derivative(
            raw_bytes=raw_bytes,
            expected_content_type=EvidenceMediaMimeType.PNG,
            source_sha256=sha256,
            settings=settings,
        )

        request = VisionInspectionRequest(
            correlation_id=uuid.uuid4(),
            activity_code=sanitized_ctx.activity_code,
            requirement_code=sanitized_ctx.requirement_code,
            criteria=sanitized_ctx.visual_criteria,
            images=(
                ImageInput(
                    image_ref="img-1",
                    content_type=derivative.content_type,
                    image_bytes=derivative.image_bytes,
                    sha256=derivative.derivative_sha256,
                ),
            ),
            policy_version=sanitized_ctx.policy_version,
            activity_name=sanitized_ctx.activity_name,
            requirement_label=sanitized_ctx.requirement_label,
            requirement_description=sanitized_ctx.requirement_description,
            photo_guidance=sanitized_ctx.photo_guidance,
        )
        total_visual_checks += len(sanitized_ctx.visual_criteria)

        items.append(
            {
                "image_id": image_id,
                "relative_path": rel_path,
                "source_sha256": sha256,
                "source_width": width,
                "source_height": height,
                "source_size_bytes": len(raw_bytes),
                "exif_count": exif_count,
                "derivative_sha256": derivative.derivative_sha256,
                "derivative_mime": derivative.content_type.value,
                "derivative_width": derivative.derivative_width,
                "derivative_height": derivative.derivative_height,
                "derivative_size_bytes": derivative.derivative_size_bytes,
                "activity_code": act,
                "requirement_code": req,
                "v1_provisional_expected": row["proposed_expected_outcome"].strip(),
                "human_review_status": "PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER",
                "human_verified_outcome": None,
                "sanitized_ctx": sanitized_ctx,
                "request": request,
            }
        )

    audit_summary = {
        "dataset_root": str(DATASET_ROOT.relative_to(REPO_ROOT).as_posix()),
        "labels_csv": str(LABELS_CSV.relative_to(REPO_ROOT).as_posix()),
        "v2_reference_csv": str(V2_REF_CSV.relative_to(REPO_ROOT).as_posix()),
        "eligible_image_count": len(items),
        "activity_breakdown": dict(sorted(activity_counts.items())),
        "total_v2_visual_checks": total_visual_checks,
        "excluded_staging_files_found": extra_pngs,
        "all_source_sha256_verified": True,
        "all_exif_gps_tags_zero": all(item["exif_count"] == 0 for item in items),
        "policy_version": DEFAULT_CRITERION_POLICY_VERSION,
        "label_status": "PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER",
        "civil_engineer_verified_count": 0,
    }
    return items, v2_ref_map, audit_summary


async def _run_provider_batch(
    *,
    provider_name: str,
    provider: CloudflareClefProvider | GeminiDecisionProvider | None,
    items: list[dict[str, Any]],
    max_attempts: int,
    missing_reason: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one provider sequentially/bounded (concurrency <= 2) up to hard call limit."""
    attempts_used = 0
    budget_lock = asyncio.Lock()
    sem = asyncio.Semaphore(MAX_CONCURRENCY)

    async def _eval_one(item: dict[str, Any]) -> dict[str, Any]:
        nonlocal attempts_used
        req: VisionInspectionRequest = item["request"]
        base_rec = {
            "image_id": item["image_id"],
            "source_sha256": item["source_sha256"],
            "derivative_sha256": item["derivative_sha256"],
            "derivative_mime": item["derivative_mime"],
            "activity_code": item["activity_code"],
            "requirement_code": item["requirement_code"],
            "policy_version": req.policy_version,
            "prompt_version": (
                provider.prompt_version if provider is not None else None
            ),
            "provider_id": provider.provider_id if provider is not None else provider_name,
            "model_id": provider.model_id if provider is not None else None,
            "correlation_id": str(req.correlation_id),
        }

        if provider is None:
            return {
                **base_rec,
                "execution_status": "NOT_RUN",
                "error_code": "missing_credentials",
                "error_message": missing_reason or "Provider credentials not configured.",
                "latency_ms": None,
                "usage": None,
                "findings": [],
            }

        async with sem:
            async with budget_lock:
                if attempts_used >= max_attempts:
                    return {
                        **base_rec,
                        "execution_status": "SKIPPED_BUDGET",
                        "error_code": "budget_exhausted",
                        "error_message": f"Hard budget cap ({max_attempts}) reached.",
                        "latency_ms": None,
                        "usage": None,
                        "findings": [],
                    }
                attempts_used += 1

            try:
                res: VisionInspectionResult = await provider.evaluate(req)
                res.validate_against_request(req)
                return {
                    **base_rec,
                    "execution_status": "COMPLETED",
                    "error_code": None,
                    "error_message": None,
                    "model_version": res.model_version,
                    "latency_ms": res.latency_ms,
                    "usage": res.usage.model_dump(mode="json") if res.usage else None,
                    "findings": [f.model_dump(mode="json") for f in res.findings],
                }
            except VisionProviderError as exc:
                return {
                    **base_rec,
                    "execution_status": "FAILED",
                    "error_code": exc.code,
                    "error_message": exc.message,
                    "model_version": None,
                    "latency_ms": None,
                    "usage": None,
                    "findings": [],
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    **base_rec,
                    "execution_status": "FAILED",
                    "error_code": "unexpected_error",
                    "error_message": type(exc).__name__,
                    "model_version": None,
                    "latency_ms": None,
                    "usage": None,
                    "findings": [],
                }

    records = await asyncio.gather(*(_eval_one(it) for it in items))
    meta = {
        "provider_name": provider_name,
        "provider_id": provider.provider_id if provider else provider_name,
        "model_id": provider.model_id if provider else None,
        "prompt_version": provider.prompt_version if provider else None,
        "attempts": attempts_used,
        "completed": sum(1 for r in records if r["execution_status"] == "COMPLETED"),
        "failed": sum(1 for r in records if r["execution_status"] == "FAILED"),
        "not_run": sum(
            1 for r in records if r["execution_status"] in ("NOT_RUN", "SKIPPED_BUDGET")
        ),
        "missing_reason": missing_reason,
    }
    return list(records), meta


def _summarize_provider(
    *,
    label: str,
    records: list[dict[str, Any]],
    v2_ref_map: dict[tuple[str, str], dict[str, str]],
    input_usd_per_m: float,
) -> dict[str, Any]:
    completed_reqs = [r for r in records if r["execution_status"] == "COMPLETED"]
    failed_reqs = [r for r in records if r["execution_status"] == "FAILED"]
    not_run_reqs = [r for r in records if r["execution_status"] in ("NOT_RUN", "SKIPPED_BUDGET")]

    latencies = sorted(
        float(r["latency_ms"]) for r in completed_reqs if r.get("latency_ms") is not None
    )

    input_tokens = sum(
        (r.get("usage") or {}).get("input_tokens") or 0 for r in completed_reqs
    )
    output_tokens = sum(
        (r.get("usage") or {}).get("output_tokens") or 0 for r in completed_reqs
    )
    total_tokens = sum(
        (r.get("usage") or {}).get("total_tokens") or 0 for r in completed_reqs
    )

    outcome_counts: Counter[str] = Counter()
    confidences: list[float] = []
    prob_by_outcome: dict[str, list[float]] = defaultdict(list)

    provisional_matches = 0
    provisional_total = 0
    false_sat_num = 0
    false_sat_den = 0
    false_iss_num = 0
    false_iss_den = 0
    insuff_hit = 0
    insuff_den = 0
    inconclusive_count = 0

    confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_activity: dict[str, dict[str, int]] = defaultdict(lambda: {"matched": 0, "total": 0})

    for rec in completed_reqs:
        img_id = rec["image_id"]
        act = rec["activity_code"]
        for f in rec["findings"]:
            crit_id = f["criterion_id"]
            pred = f["outcome"]
            outcome_counts[pred] += 1
            if f.get("confidence") is not None:
                confidences.append(float(f["confidence"]))
            if isinstance(f.get("outcome_probabilities"), dict):
                for k, v in f["outcome_probabilities"].items():
                    prob_by_outcome[k].append(float(v))

            if pred == VisualAssessmentOutcome.INCONCLUSIVE.value:
                inconclusive_count += 1

            ref_row = v2_ref_map.get((img_id, crit_id))
            if ref_row:
                ref_out = ref_row["v2_provisional_expected_outcome"]
                provisional_total += 1
                confusion[ref_out][pred] += 1
                by_activity[act]["total"] += 1
                if pred == ref_out:
                    provisional_matches += 1
                    by_activity[act]["matched"] += 1
                if ref_out != VisualAssessmentOutcome.VISIBLY_SATISFIED.value:
                    false_sat_den += 1
                    if pred == VisualAssessmentOutcome.VISIBLY_SATISFIED.value:
                        false_sat_num += 1
                if ref_out != VisualAssessmentOutcome.VISIBLE_ISSUE.value:
                    false_iss_den += 1
                    if pred == VisualAssessmentOutcome.VISIBLE_ISSUE.value:
                        false_iss_num += 1
                if ref_out == VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value:
                    insuff_den += 1
                    if pred == VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value:
                        insuff_hit += 1

    attempts = len(completed_reqs) + len(failed_reqs)
    conf_sorted = sorted(confidences)
    return {
        "provider_label": label,
        "attempts": attempts,
        "successful_requests": len(completed_reqs),
        "failed_requests": len(failed_reqs),
        "not_run_requests": len(not_run_reqs),
        "failure_rate": round(len(failed_reqs) / attempts, 4) if attempts else None,
        "criterion_evaluations_completed": sum(len(r["findings"]) for r in completed_reqs),
        "provisional_v2_exact_matches": provisional_matches,
        "provisional_v2_total": provisional_total,
        "provisional_v2_agreement_rate": (
            round(provisional_matches / provisional_total, 4) if provisional_total else None
        ),
        "false_satisfactory_count": false_sat_num,
        "false_satisfactory_denominator": false_sat_den,
        "false_satisfactory_rate": (
            round(false_sat_num / false_sat_den, 4) if false_sat_den else None
        ),
        "false_issue_count": false_iss_num,
        "false_issue_denominator": false_iss_den,
        "false_issue_rate": (
            round(false_iss_num / false_iss_den, 4) if false_iss_den else None
        ),
        "insufficient_evidence_hits": insuff_hit,
        "insufficient_evidence_total": insuff_den,
        "insufficient_evidence_rate": (
            round(insuff_hit / insuff_den, 4) if insuff_den else None
        ),
        "inconclusive_count": inconclusive_count,
        "outcome_distribution": {
            o.value: outcome_counts.get(o.value, 0) for o in DEFAULT_VISUAL_PERMITTED_OUTCOMES
        },
        "probability_distribution_summary": {
            k: {
                "mean": round(statistics.mean(vals), 4),
                "min": round(min(vals), 4),
                "max": round(max(vals), 4),
            }
            for k, vals in sorted(prob_by_outcome.items())
            if vals
        },
        "confidence_summary": {
            "count": len(conf_sorted),
            "mean": round(statistics.mean(conf_sorted), 4) if conf_sorted else None,
            "median": round(statistics.median(conf_sorted), 4) if conf_sorted else None,
            "min": round(min(conf_sorted), 4) if conf_sorted else None,
            "max": round(max(conf_sorted), 4) if conf_sorted else None,
        },
        "latency_ms_median": round(statistics.median(latencies), 2) if latencies else None,
        "latency_ms_p95": _percentile_sorted(latencies, 95.0),
        "latency_note": (
            f"Sample size n={len(latencies)} requests; p95 on n<=15 equals near-max observation."
        ),
        "token_usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
        },
        "estimated_cost_usd_paid_tier": (
            round((input_tokens / 1_000_000.0) * input_usd_per_m, 6) if input_tokens else 0.0
        ),
        "by_activity_provisional_v2": dict(sorted(by_activity.items())),
        "confusion_matrix_vs_provisional_v2": {
            ref_k: dict(pred_map) for ref_k, pred_map in sorted(confusion.items())
        },
        "errors": [
            {
                "image_id": r["image_id"],
                "error_code": r["error_code"],
                "error_message": r["error_message"],
            }
            for r in failed_reqs
        ],
    }


async def _execute_evaluation(*, dry_run: bool = False) -> dict[str, Any]:
    settings = get_settings()
    items, v2_ref_map, audit_summary = _audit_dataset_and_prepare(settings)

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    gemini_key = (
        settings.GEMINI_API_KEY.get_secret_value().strip()
        if settings.GEMINI_API_KEY is not None
        else ""
    )
    cf_acct = (settings.CLOUDFLARE_ACCOUNT_ID or "").strip()
    cf_token = (
        settings.CLOUDFLARE_API_TOKEN.get_secret_value().strip()
        if settings.CLOUDFLARE_API_TOKEN is not None
        else ""
    )

    gemini_sdk_client = None
    gemini_provider: GeminiDecisionProvider | None = None
    gemini_missing_reason: str | None = None

    cf_provider: CloudflareClefProvider | None = None
    cf_missing_reason: str | None = None

    if dry_run:
        gemini_missing_reason = "DRY_RUN_NO_EXTERNAL_CALLS"
        cf_missing_reason = "DRY_RUN_NO_EXTERNAL_CALLS"
    else:
        if _secret_is_valid(gemini_key):
            gemini_sdk_client = build_gemini_sdk_client(
                api_key=gemini_key, api_version=GEMINI_API_VERSION
            )
            gemini_provider = GeminiDecisionProvider(
                client=gemini_sdk_client,
                api_key=gemini_key,
                model_id=settings.GEMINI_MODEL or DEFAULT_GEMINI_DECISION_MODEL_ID,
                api_version=GEMINI_API_VERSION,
                connect_timeout_seconds=settings.AI_CONNECT_TIMEOUT_SECONDS,
                read_timeout_seconds=settings.AI_READ_TIMEOUT_SECONDS,
                max_concurrency=MAX_CONCURRENCY,
                max_retries=0,  # strict budget adherence: <= 15 calls total
            )
        else:
            gemini_missing_reason = "GEMINI_API_KEY is missing or uses a placeholder value."

    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            connect=settings.AI_CONNECT_TIMEOUT_SECONDS,
            read=settings.AI_READ_TIMEOUT_SECONDS,
            write=10.0,
            pool=5.0,
        )
    )
    try:
        if not dry_run:
            if _secret_is_valid(cf_acct) and _secret_is_valid(cf_token):
                cf_provider = CloudflareClefProvider(
                    http_client=http_client,
                    account_id=cf_acct,
                    api_token=cf_token,
                    model_id=DEFAULT_CLOUDFLARE_CLEF_MODEL_ID,
                    connect_timeout_seconds=settings.AI_CONNECT_TIMEOUT_SECONDS,
                    read_timeout_seconds=settings.AI_READ_TIMEOUT_SECONDS,
                    max_concurrency=MAX_CONCURRENCY,
                    max_retries=0,  # strict budget adherence: <= 15 calls total
                )
            else:
                cf_missing_reason = (
                    "CLOUDFLARE_ACCOUNT_ID and/or CLOUDFLARE_API_TOKEN missing or placeholder."
                )

        gemini_records, gemini_meta = await _run_provider_batch(
            provider_name="google_gemini",
            provider=gemini_provider,
            items=items,
            max_attempts=MAX_GEMINI_ATTEMPTS,
            missing_reason=gemini_missing_reason,
        )
        clef_records, clef_meta = await _run_provider_batch(
            provider_name="cloudflare_workers_ai",
            provider=cf_provider,
            items=items,
            max_attempts=MAX_CLOUDFLARE_ATTEMPTS,
            missing_reason=cf_missing_reason,
        )
    finally:
        if gemini_sdk_client is not None:
            await gemini_sdk_client.aio.aclose()
        await http_client.aclose()

    total_live_attempts = gemini_meta["attempts"] + clef_meta["attempts"]
    if total_live_attempts > MAX_TOTAL_ATTEMPTS:
        raise RuntimeError(
            "Safety halt: exceeded max total attempts "
            f"({total_live_attempts} > {MAX_TOTAL_ATTEMPTS})."
        )

    # Side-by-side criterion comparison CSV (41 checks)
    gem_by_key: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    for rec in gemini_records:
        for f in rec["findings"]:
            gem_by_key[(rec["image_id"], f["criterion_id"])] = (rec, f)

    cf_by_key: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    for rec in clef_records:
        for f in rec["findings"]:
            cf_by_key[(rec["image_id"], f["criterion_id"])] = (rec, f)

    gem_req_by_img = {r["image_id"]: r for r in gemini_records}
    cf_req_by_img = {r["image_id"]: r for r in clef_records}

    comparison_rows: list[dict[str, Any]] = []
    inter_model_compared = 0
    inter_model_agreed = 0

    for item in items:
        img_id = item["image_id"]
        g_req = gem_req_by_img[img_id]
        c_req = cf_req_by_img[img_id]
        for crit in item["request"].criteria:
            cid = crit.criterion_id
            ref_row = v2_ref_map[(img_id, cid)]
            g_pair = gem_by_key.get((img_id, cid))
            c_pair = cf_by_key.get((img_id, cid))
            g_out = g_pair[1]["outcome"] if g_pair else None
            c_out = c_pair[1]["outcome"] if c_pair else None
            models_agree: bool | None = None
            if g_out is not None and c_out is not None:
                inter_model_compared += 1
                models_agree = g_out == c_out
                if models_agree:
                    inter_model_agreed += 1

            comparison_rows.append(
                {
                    "image_id": img_id,
                    "source_sha256": item["source_sha256"],
                    "derivative_sha256": item["derivative_sha256"],
                    "activity_code": item["activity_code"],
                    "requirement_code": item["requirement_code"],
                    "criterion_id": cid,
                    "policy_version": DEFAULT_CRITERION_POLICY_VERSION,
                    "comparison_eligibility": "ELIGIBLE_VISUAL_CHECK",
                    "reference_label_status": ref_row["label_verification_status"],
                    "provisional_v2_expected": ref_row["v2_provisional_expected_outcome"],
                    "human_verified_outcome": "",
                    "gemini_status": g_req["execution_status"],
                    "gemini_outcome": g_out or "",
                    "gemini_confidence": g_pair[1].get("confidence") if g_pair else "",
                    "gemini_probabilities": (
                        json.dumps(g_pair[1].get("outcome_probabilities"), sort_keys=True)
                        if g_pair
                        else ""
                    ),
                    "gemini_latency_ms": g_req.get("latency_ms") or "",
                    "clef_status": c_req["execution_status"],
                    "clef_outcome": c_out or "",
                    "clef_confidence": c_pair[1].get("confidence") if c_pair else "",
                    "clef_probabilities": (
                        json.dumps(c_pair[1].get("outcome_probabilities"), sort_keys=True)
                        if c_pair
                        else ""
                    ),
                    "clef_latency_ms": c_req.get("latency_ms") or "",
                    "models_agree": "" if models_agree is None else str(models_agree),
                }
            )

    gemini_summary = _summarize_provider(
        label=DEFAULT_GEMINI_DECISION_MODEL_ID,
        records=gemini_records,
        v2_ref_map=v2_ref_map,
        input_usd_per_m=GEMINI_INPUT_USD_PER_M,
    )
    clef_summary = _summarize_provider(
        label=DEFAULT_CLOUDFLARE_CLEF_MODEL_ID,
        records=clef_records,
        v2_ref_map=v2_ref_map,
        input_usd_per_m=CLEF_FLASH_INPUT_USD_PER_M,
    )

    benchmark_summary = {
        "evaluation_timestamp_utc": datetime.now(UTC).isoformat(),
        "dry_run": dry_run,
        "dataset_audit": audit_summary,
        "budget_enforcement": {
            "max_eligible_images": MAX_ELIGIBLE_IMAGES,
            "max_gemini_attempts": MAX_GEMINI_ATTEMPTS,
            "max_cloudflare_attempts": MAX_CLOUDFLARE_ATTEMPTS,
            "max_total_attempts": MAX_TOTAL_ATTEMPTS,
            "actual_gemini_attempts": gemini_meta["attempts"],
            "actual_cloudflare_attempts": clef_meta["attempts"],
            "actual_total_attempts": total_live_attempts,
            "max_concurrency_per_provider": MAX_CONCURRENCY,
        },
        "inter_model_agreement": {
            "criterion_checks_compared": inter_model_compared,
            "criterion_checks_agreed": inter_model_agreed,
            "agreement_rate": (
                round(inter_model_agreed / inter_model_compared, 4)
                if inter_model_compared
                else None
            ),
        },
        "accuracy_caveat": (
            "Synthetic sample size is n=15 images (41 visual checks). All reference "
            "outcomes are PROVISIONAL_VISUAL_INSPECTION_AWAITING_ENGINEER with 0 verified "
            "civil-engineer labels; no production accuracy or statistical significance is "
            "claimed."
        ),
        "providers": {
            "gemini": gemini_summary,
            "cloudflare": clef_summary,
        },
    }

    outcome_distributions = {
        "policy_version": DEFAULT_CRITERION_POLICY_VERSION,
        "gemini": gemini_summary["outcome_distribution"],
        "cloudflare": clef_summary["outcome_distribution"],
        "provisional_v2_reference": dict(
            Counter(row["v2_provisional_expected_outcome"] for row in v2_ref_map.values())
        ),
    }

    metadata = {
        "script": "backend/scripts/ai_01_11_dual_provider_evaluation.py",
        "executed_at_utc": benchmark_summary["evaluation_timestamp_utc"],
        "app_default_flags_preserved": {
            "AI_INSPECTION_ENABLED": settings.AI_INSPECTION_ENABLED,
            "VISION_ENABLED": settings.VISION_ENABLED,
            "AI_PROVIDER": settings.AI_PROVIDER,
            "AI_MODEL_ID": settings.AI_MODEL_ID,
            "GEMINI_MODEL": settings.GEMINI_MODEL,
        },
        "gemini_config": {
            "provider_id": "google_gemini",
            "model_id": settings.GEMINI_MODEL,
            "api_version": GEMINI_API_VERSION,
            "prompt_version": GEMINI_PROMPT_VERSION,
            "credential_configured": _secret_is_valid(gemini_key),
        },
        "cloudflare_config": {
            "provider_id": "cloudflare_workers_ai",
            "model_id": DEFAULT_CLOUDFLARE_CLEF_MODEL_ID,
            "prompt_version": CLEF_PROMPT_VERSION,
            "credential_configured": _secret_is_valid(cf_acct) and _secret_is_valid(cf_token),
        },
        "provider_execution_metadata": {
            "gemini": gemini_meta,
            "cloudflare": clef_meta,
        },
    }

    (OUT_DIR / "gemini_raw_predictions.json").write_text(
        json.dumps(gemini_records, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "clef_raw_predictions.json").write_text(
        json.dumps(clef_records, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "benchmark_summary.json").write_text(
        json.dumps(benchmark_summary, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "outcome_distributions.json").write_text(
        json.dumps(outcome_distributions, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "evaluation_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )

    if comparison_rows:
        fieldnames = list(comparison_rows[0].keys())
        with (OUT_DIR / "dual_provider_comparison.csv").open(
            "w", encoding="utf-8", newline=""
        ) as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(comparison_rows)

    return benchmark_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AI-01.11 dual-provider A/B evaluation.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate dataset audit and derivatives without making external API calls.",
    )
    args = parser.parse_args()
    summary = asyncio.run(_execute_evaluation(dry_run=args.dry_run))
    print(
        json.dumps(
            {
                "eligible_images": summary["dataset_audit"]["eligible_image_count"],
                "v2_visual_checks": summary["dataset_audit"]["total_v2_visual_checks"],
                "budget": summary["budget_enforcement"],
                "inter_model_agreement": summary["inter_model_agreement"],
                "gemini": {
                    k: summary["providers"]["gemini"][k]
                    for k in (
                        "attempts",
                        "successful_requests",
                        "failed_requests",
                        "not_run_requests",
                        "provisional_v2_exact_matches",
                        "provisional_v2_total",
                        "provisional_v2_agreement_rate",
                        "false_satisfactory_count",
                        "false_issue_count",
                        "latency_ms_median",
                        "latency_ms_p95",
                    )
                },
                "cloudflare": {
                    k: summary["providers"]["cloudflare"][k]
                    for k in (
                        "attempts",
                        "successful_requests",
                        "failed_requests",
                        "not_run_requests",
                        "provisional_v2_exact_matches",
                        "provisional_v2_total",
                        "provisional_v2_agreement_rate",
                        "false_satisfactory_count",
                        "false_issue_count",
                        "latency_ms_median",
                        "latency_ms_p95",
                    )
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
