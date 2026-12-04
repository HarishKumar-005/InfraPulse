# InfraPulse — Evidence Requirements, Upload Validation & Private SeaweedFS S3 Storage

**Phase / Week / Day:** Phase 3 / Week 3 / Day 14  
**Scope:** Applicable evidence checklist evaluation, multipart JPEG/PNG validation & EXIF normalization, SHA-256 integrity hashing, private SeaweedFS S3 storage (`infrapulse-evidence`), authenticated blob retrieval, and fail-closed `EVIDENCE_PENDING → UNDER_INSPECTION` gating.

---

## 1. Architecture & Privacy Boundaries

1. **Zero Binary Blobs in PostgreSQL:** PostgreSQL stores `evidence_requirements`, `evidence_submissions`, and `evidence` metadata (`object_key`, `original_filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `uploaded_by`, `uploaded_at`, `status`) without storing raw bytes (`backend/app/models/evidence*.py`).
2. **Private SeaweedFS S3 Storage (`backend/app/storage/seaweedfs_s3.py`):**
   - `SeaweedFSStorageClient` persists images exclusively to bucket `infrapulse-evidence` without public-read ACLs, local-disk fallback, or presigned public URLs.
   - Provisioned/verified idempotently via `python -m app.cli init-storage`.
   - `resolve_s3_connection_params()` translates internal Docker hostname (`seaweedfs`) to `localhost` for host CLI/pytest runs while reading credentials securely from `Settings` / repository `.env` without printing secrets.
3. **API Serialization Separation:** Authenticated evidence retrieval routes stream bytes through FastAPI (`Cache-Control: private, no-store`, `ETag: "<sha256>"`) only after RBAC and checksum verification. S3 keys, endpoints, and credentials are never emitted to frontend clients or audit payloads.

---

## 2. Backend Endpoints (`backend/app/api/v1/routers/evidence.py`)

| Method & Route | Authorization | Purpose |
|---|---|---|
| `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/checklist` | `Permission.EVIDENCE_READ` + contractor/engineer scope | Evaluates active requirements for `wp.activity_type_id` and server-persisted `STORED` evidence counts/completeness |
| `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence` | `RoleCode.FIELD_ENGINEER` + active contractor + assigned engineer + `wp.status == "EVIDENCE_PENDING"` | Validates/normalizes upload, writes to private S3, commits `Evidence` row atomically, or compensates by deleting S3 object on DB error |
| `GET /api/v1/projects/{project_id}/evidence/{evidence_id}/content` | `Permission.EVIDENCE_READ` + contractor/engineer scope + project match (`404` across projects) | Fetches S3 bytes, recomputes SHA-256 & byte length (`409` on mismatch, `502`/`503` on storage failure), streams normalized bytes |
| `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/history` | `Permission.EVIDENCE_READ` + contractor/engineer scope | Returns chronological `submission_number ASC` submission cycles with stored cycle items and human decisions |
| `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/submit-for-inspection` | `RoleCode.FIELD_ENGINEER` + active contractor + assigned engineer | Locks `2001 -> 2002`, fails closed on unconfigured/incomplete checklist, verifies S3 bytes + SHA-256 for every `STORED` item, locks `SUBMITTED` submission, and moves `EVIDENCE_PENDING → UNDER_INSPECTION` |
| `POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/reopen-for-rework` | `RoleCode.FIELD_ENGINEER` + active contractor + assigned engineer + `wp.status == "REWORK_REQUIRED"` | Marks rejected cycle `SUPERSEDED` (preserving prior S3 objects and `STORED` `Evidence` rows), creates new `DRAFT` with `supersedes_submission_id`, transitions `REWORK_REQUIRED → EVIDENCE_PENDING` |

Note: Uploading evidence (`upload_work_package_evidence`) streams multipart payloads with `read_upload_bounded` and executes blocking DB locks, Pillow processing, and `boto3` S3 calls inside `fastapi.concurrency.run_in_threadpool` so concurrent asyncio requests are never blocked.

---

## 3. Image Validation, EXIF Normalization & SHA-256 (`backend/app/storage/image_processor.py`)

Every uploaded file undergoes bounded streaming and strict normalization before reaching SeaweedFS:
1. **Bounded Chunk Read:** `read_upload_bounded` reads in 64 KiB chunks and aborts immediately with `413 UPLOAD_TOO_LARGE` when exceeding `MAX_UPLOAD_BYTES` (`10_485_760` bytes default). Empty files return `422 EMPTY_UPLOAD_FILE`.
2. **Magic-Byte Inspection:** Checks binary signature for JPEG (`FF D8 FF`) or PNG (`89 50 4E 47 0D 0A 1A 0A`); rejects unsupported formats (`422 UNSUPPORTED_IMAGE_FORMAT`).
3. **MIME & Extension Checks:** Requires non-empty declared `Content-Type` matching detected signature (`422 MIME_SIGNATURE_MISMATCH`) and requires an allowlisted filename extension (`.jpg`, `.jpeg`, `.png`) matching the signature whenever filename metadata is present (`422 INVALID_IMAGE_EXTENSION`).
4. **Thread-Safe Decompression Bomb & Dimension Guards:** Guarded by `_PILLOW_GLOBAL_CONFIG_LOCK`, configures Pillow `MAX_IMAGE_PIXELS` and `DecompressionBombWarning` error escalation, verifying initial and post-orientation width/height/total pixel bounds against `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, and `MAX_IMAGE_PIXELS` (`422 IMAGE_DIMENSIONS_EXCEEDED` / `422 MALFORMED_IMAGE_FILE`).
5. **Orientation & Metadata Stripping:** Applies `ImageOps.exif_transpose` so rotated camera JPEGs store upright pixel geometry, reconstructs pixels cleanly via `Image.frombytes` (preserving PNG `RGBA` transparency while dropping EXIF, GPS, comments, and embedded profiles), re-encodes as baseline JPEG (`quality=90`, `optimize=True`) or PNG, and computes SHA-256 strictly on the **normalized persisted bytes**.
6. **Canonical Object Key:** `projects/{project_id}/work-packages/{work_package_id}/submissions/{submission_id}/evidence/{evidence_id}/original.{ext}`. Raw client filenames are sanitized solely for display metadata (`original_filename`) and never used in S3 keys.

---

## 4. Compensating Delete, Concurrency & Fail-Closed Inspection Gate

- **Advisory Lock Ordering (`backend/app/db/locks.py`):** Both uploads and `submit-for-inspection` acquire project-scoped locks in canonical order `LOCK_NAMESPACE_RESERVATION (2001)` → `LOCK_NAMESPACE_DEPENDENCY (2002)`, call `session.expire_all()`, lock `Project` (`FOR SHARE`), lock `WorkPackage` (`FOR UPDATE`), and lock the active `DRAFT` `EvidenceSubmission` (`FOR UPDATE`).
- **Compensating S3 Delete:** Because S3 `put_object` precedes DB commit (avoiding holding DB row locks across slow object writes), any DB exception during `flush()` / `commit()` triggers best-effort `delete_object` cleanup with safe non-secret structured logging if cleanup also fails.
- **Fail-Closed Checklist Gate:** `ROAD_RESTORATION` ships with 3 seeded mandatory `evidence_requirements` (`BEFORE_RESTORATION`, `COMPLETED_SURFACE`, `FINAL_WIDE_VIEW`). Activities with zero configured mandatory requirements (e.g., `ROAD_CUTTING`) fail closed with `409 CHECKLIST_NOT_CONFIGURED`.
- **Day 14 Boundaries:** Neither uploads nor `submit-for-inspection` write `ai_findings` or `human_decisions`, and no work package can skip `EVIDENCE_PENDING` or enter `ACCEPTED` / `REWORK_REQUIRED`.
