---
trigger: model_decision
description: "Load when implementing evidence uploads, SeaweedFS S3 storage, image validation, OpenCV preprocessing, ONNX Runtime CPU inference, AI findings, or human QA inspection and review logic."
---

# Vision, Evidence & QA Integrity Rules

## Scope and phase context

Follow `@AGENTS.md`, `@.agents/rules/backend-standards.md`, `@docs/PRD.md`, and `@docs/ARCHITECTURE.md`. Phase 3 / Week 3 implements secure evidence upload, SeaweedFS storage, checklist completeness, YOLOX-S ONNX CPU screening, human inspection, rework and audit; Phase 4 / Week 4 verifies integration and failure paths. Keep the MVP strictly scoped to single-class pothole screening.

## Binary storage boundary

- Original image bytes live in private SeaweedFS S3-compatible object storage. Never store image BLOBs in PostgreSQL.
- PostgreSQL table `evidence` stores object key and metadata: `original_filename` (display only), validated `content_type`, `size_bytes`, `sha256`, `width`, `height`, uploader and UTC timestamp, plus submission/work-package/requirement relationships.
- Use bucket `infrapulse-evidence` by default, configurable through environment.
- Server-generated object key pattern:
  `projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{ext}`
- Determine extension from validated decoded format. Never use an uploaded filename as a path.
- Calculate SHA-256 over the accepted original bytes. A checksum supports integrity verification; do not claim tamper-proof storage.
- Bucket remains private. Fetch only after backend resource authorisation, using backend streaming or short-lived presigned URL.
- Keep S3 credentials and endpoint secrets on the backend; never expose them via `VITE_` variables, logs or browser code.

## Upload validation and failure handling

Accept JPEG and PNG only for the MVP. Apply layered checks:
1. authenticated role/project/work-package permission and valid package state;
2. request size limit and streaming/bounded memory;
3. allowlisted extension and declared MIME;
4. file signature/content check;
5. successful image decode;
6. dimensions and maximum pixel count;
7. server-generated key and checksum;
8. private SeaweedFS upload;
9. metadata persistence and append-only `audit_events` insert.

Handle partial failures explicitly. If object upload succeeds and the DB transaction fails, attempt controlled compensating deletion. If cleanup fails, log safe details and mark for orphan reconciliation. Never return upload success when the binary was not stored.

## ONNX Runtime contract

- Model scope is pothole only. Baseline is the selected fine-tuned YOLOX-S ONNX detector.
- Runtime provider must be **`CPUExecutionProvider` only**. Do not add CUDA, TensorRT or GPU fallback.
- OpenCV performs safe image decoding and the exact preprocessing/post-processing verified for the actual ONNX export.
- Do not assume a generic YOLOX tensor layout. Verify model input shape, channel ordering, resize/letterbox, normalisation, output tensors, decoding and NMS against the actual model artefact.
- Record `model_name`, `model_version`, `preprocessing_version`, inference timestamps, detections, confidence and bounding boxes.
- Bound image dimensions, inference duration and concurrency. Use controlled thread execution; do not block the FastAPI event loop with unbounded CPU work.
- No broker, Celery, Redis or separate AI microservice in the MVP.
- Verify model-file licence and attribution before redistribution. Evaluate on held-out images; model-card metrics are not InfraPulse metrics.

## Explicit screening states

The `ai_findings` table is only for model output. Use:
- `PENDING`: screening created/awaiting execution.
- `COMPLETED`: valid inference result returned. Zero detections is meaningful only in this state.
- `FAILED`: inference did not produce a valid result.

For processing exceptions, persist a stable failure code such as `inference_failed` (or a more specific safe code), `status = FAILED`, and a safe message. Include model/runtime/input/timeout/storage failure context without stack traces or secrets.

**Never map `inference_failed` or `FAILED` to zero detections, “no pothole detected”, clean, pass, accepted, or any success state.** A failed run must display a prominent Fault Rust failure state and may be retried by an authorised role. If vision is disabled or model unavailable, show unavailable/failed—not clean.

## AI findings and human decision separation

The exact independent tables are:
- `ai_findings`: model, version, preprocessing version, screening status, detections, safe error details and inference timestamps.
- `human_decisions`: inspector ID, decision (`ACCEPTED` or `REWORK_REQUIRED`), comments/rework reasons and decision timestamp.

Never merge these concepts into a single status field or table. AI findings cannot write `human_decisions`, cannot transition a work package to `ACCEPTED`, and cannot release payments. Only a backend-authorised `QUALITY_INSPECTOR` may record human acceptance or rework. `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR` and `FIELD_ENGINEER` cannot impersonate that decision.

The UI must label model output `AI ADVISORY — NON-BINDING`. A persisted human `ACCEPTED` decision is separate and may use Approval Pine in the UI. `REWORK_REQUIRED` remains an inspector decision with its own reason.

## Evidence completeness and audit

- Evidence checklist requirements are in `evidence_requirements`; upload grouping is in `evidence_submissions`; image metadata is in `evidence`.
- Completeness is `accepted_required_items / total_required_items * 100`. It is checklist coverage, not an AI quality score.
- Record evidence upload, screening completion/failure, retries, inspector decisions and rework in append-only `audit_events`.
- Audit timestamps are timezone-aware UTC. Do not update or delete prior audit rows.
- Preserve original photos; draw AI boxes only as a separate toggleable overlay.

## Required tests

Test corrupt/oversized/unsupported images, MIME/signature mismatch, maximum pixel count, SeaweedFS outage, partial upload/DB failure, SHA-256 metadata, authorised fetch, model missing/load failure, invalid tensor output, timeout, zero-detection COMPLETED result, `inference_failed`/FAILED result, retry behaviour, and the invariant that AI never creates or alters `human_decisions` or accepts a work package.
