# AI-01.4: Private Evidence Retrieval & Image Preparation

**Phase / Task:** AI-01.4 — Private Evidence Retrieval & Image Preparation  
**Branch:** `v4.0`  
**Date:** 2026-12-10  
**Status:** Implemented & Verified Against Live PostgreSQL/PostGIS and SeaweedFS (No Provider Calls or Live AI Inference)

---

## 1. Summary of Changes

AI-01.4 implements the trusted backend preparation pipeline that retrieves authorized evidence from private SeaweedFS storage, verifies byte size and SHA-256 integrity, prepares an in-memory metadata-free image derivative, and assembles minimum sanitized inspection context without altering original evidence or calling any AI provider.

### Files Added
- [backend/app/ai/infrastructure/\_\_init\_\_.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/__init__.py) — Package exports for retrieval, preparation, and sanitized context assembly
- [errors.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/errors.py) — Typed, sanitized preparation exceptions (`EvidenceNotFoundError`, `EvidenceAccessDeniedError`, `EvidenceStorageUnavailableError`, `EvidenceIntegrityError`, `UnsupportedEvidenceMediaTypeError`, `InvalidEvidenceImageError`, `ImageDerivativePreparationError`, `UnsupportedInspectionContextError`)
- [evidence_retriever.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/evidence_retriever.py) — `PrivateEvidenceRetriever` and `VerifiedEvidenceBinary`
- [image_derivative.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/image_derivative.py) — `PreparedEvidenceImage` and `prepare_ai_image_derivative()`
- [context_assembler.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/context_assembler.py) — `SanitizedInspectionContext`, `PreparedEvidenceBundle`, `assemble_sanitized_inspection_context()`, and `EvidenceInspectionPreparer`
- [test_ai_image_prep_and_context.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_ai_image_prep_and_context.py) — Offline unit tests for image derivative prep and context sanitization
- [test_ai_evidence_preparation.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/tests/test_ai_evidence_preparation.py) — PostgreSQL RBAC, integrity/storage failure isolation, and live SeaweedFS round-trip integration tests
- [AI-01-4-PRIVATE-EVIDENCE-RETRIEVAL-IMAGE-PREPARATION.md](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docs/ai/AI-01-4-PRIVATE-EVIDENCE-RETRIEVAL-IMAGE-PREPARATION.md) — This report

### Files Modified
- [evidence_repository.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/repositories/evidence_repository.py) — Added `get_evidence_for_ai_preparation()` joining `WorkPackage.activity_type`, `Evidence.requirement`, and `Evidence.submission`
- [config.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/core/config.py), [.env.example](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/.env.example), [docker-compose.yml](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/docker-compose.yml) — Added validated AI image derivative bounds (`AI_PREPROCESSING_VERSION`, `AI_IMAGE_MAX_DIMENSION`, `AI_IMAGE_MAX_BYTES`, `AI_IMAGE_MAX_PIXELS`, `AI_IMAGE_JPEG_QUALITY`)

---

## 2. Private Retrieval, Authorization & Integrity Verification

Implemented in [evidence_retriever.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/evidence_retriever.py):

1. **Authorization Boundary:** `PrivateEvidenceRetriever.retrieve_verified_evidence()` requires `Permission.EVIDENCE_READ`, loads the evidence strictly scoped to `auth.project_id`, and delegates contractor/assigned-engineer enforcement to `AuthorizationService.enforce_contractor_scope(..., require_engineer_assignment=True)`. Cross-project lookups raise `EvidenceNotFoundError` (`404`); cross-contractor, unassigned engineer, or `REJECTED`/`SUPERSEDED` evidence raises `EvidenceAccessDeniedError` (`403`).
2. **Metadata & Storage Retrieval:** Validates persisted `content_type` (`image/jpeg` | `image/png`), `size_bytes > 0`, and 64-char `sha256` before calling `EvidenceObjectStorage.get_object(object_key=ev.object_key)`. SeaweedFS errors map to `EvidenceStorageUnavailableError` without exposing `object_key`, bucket names, endpoints, or credentials.
3. **Fail-Closed Integrity Verification:** Confirms `len(raw_bytes) == ev.size_bytes`, verifies `hashlib.sha256(raw_bytes).hexdigest() == ev.sha256`, and verifies JPEG/PNG magic bytes before returning `VerifiedEvidenceBinary` (`raw_bytes` redacted in `repr`/`str`). Any mismatch raises `EvidenceIntegrityError` or `InvalidEvidenceImageError` and halts before image preparation.
4. **Original Evidence Immutability:** `EvidenceService.upload_evidence` and existing SeaweedFS objects/SHA-256 hashes are untouched; no objects are overwritten or written back to SeaweedFS.

---

## 3. Image Derivative Preparation & Limits

Implemented in [image_derivative.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/image_derivative.py):

- **Configured Defaults (`Settings`):**
  - `AI_PREPROCESSING_VERSION = "ai-prep-v1"`
  - `AI_IMAGE_MAX_DIMENSION = 1536` (`256..4096`)
  - `AI_IMAGE_MAX_BYTES = 2_097_152` (`65_536..10_485_760`)
  - `AI_IMAGE_MAX_PIXELS = 16_777_216` (`65_536..40_000_000`)
  - `AI_IMAGE_JPEG_QUALITY = 88` (`70..95`)
- **Reuse-When-Safe Fast Path:** If the validated source image is already within `AI_IMAGE_MAX_DIMENSION` and `AI_IMAGE_MAX_BYTES`, has canonical orientation (`orientation == 1`), and contains zero EXIF/ICC/XMP/PNG-text metadata, `prepare_ai_image_derivative()` reuses the verified bytes without needless re-encoding (`was_reencoded=False`, `was_resized=False`).
- **Proportional Resize & Metadata Stripping:** Oversized images resize proportionally (`Image.Resampling.LANCZOS`, never cropped), apply `ImageOps.exif_transpose()`, and copy pixels via `Image.frombytes(...)` to strip EXIF, GPS, ICC, XMP, and PNG text chunks.
- **Encoding & Quality Floor:** PNG outputs stay PNG if within `AI_IMAGE_MAX_BYTES`; oversized PNGs flatten alpha over white and encode to clean JPEG (`AI_IMAGE_JPEG_QUALITY`, stepping down no lower than quality `70` to preserve surface/joint/tape detail). Images that still exceed `AI_IMAGE_MAX_BYTES` fail explicitly with `ImageDerivativePreparationError`.
- **Output Verification & Redaction:** Every re-encoded derivative is re-opened and verified for format, dimension/pixel limits, byte budget, and absence of residual metadata. `PreparedEvidenceImage` redacts `image_bytes` in `repr()`/`str()` and forbids DB/storage/GPS/PII fields.

### Note on AI-01.2 `ImageInput` Contract (`backend/app/ai/providers/base.py`)
- Audit inspection confirmed that [base.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/base.py#L49) currently defines `evidence_id: uuid.UUID` on `ImageInput`. Per AI-01.4 boundaries, `ImageInput` was **not** silently modified here, and `PreparedEvidenceImage` intentionally omits `evidence_id`.
- **Recommended Minimal Adjustment Before AI-01.5/01.6:** Update `ImageInput` to accept an opaque per-request `image_ref: str` (e.g., `"img-1"`) instead of a real database `evidence_id` so external AI providers never receive internal database primary keys.

---

## 4. Sanitized Inspection Context Assembly

Implemented in [context_assembler.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/infrastructure/context_assembler.py):

- **Permitted Fields (`SanitizedInspectionContext`):** `activity_code`, sanitized `activity_name`, `requirement_code`, sanitized `requirement_label`, optional sanitized `requirement_description` and `photo_guidance` (preferring frozen `checklist_snapshot_json` on submitted cycles), `visual_criteria` (`VISUAL` criteria resolved strictly from `InspectionCriterionCatalog`), `excluded_non_visual_criterion_ids`, and `policy_version`.
- **Fail-Closed Behavior:** Unknown/unsupported requirements or requirements with zero `VISUAL` criteria raise `UnsupportedInspectionContextError`—never inventing generic prompts or forwarding `INSTRUMENT_OR_DOCUMENT` / `DETERMINISTIC` checks.
- **Strict Exclusions (`ConfigDict(frozen=True, extra="forbid")`):** Excludes GPS (`evidence_locations`), EXIF metadata, user/uploader/inspector PII, contractor names/IDs, project names/IDs, work-package IDs, work-zone geometries/IDs, SeaweedFS `object_key`, presigned URLs, and credentials.

---

## 5. Verification Results

| Verification Area | Command | Status | Observed Result |
|---|---|---|---|
| AI-01.4 + AI-01.2 + AI-01.3 tests (including live SeaweedFS round-trip) | `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_ai_image_prep_and_context.py backend/tests/test_ai_evidence_preparation.py backend/tests/test_ai_contracts.py backend/tests/test_ai_config_and_migration.py -v` | **PASS** | `28 passed` |
| Full backend test suite (Postgres/PostGIS + SeaweedFS + regression) | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** | `166 passed` |
| Backend Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `All checks passed!` |
| Backend Mypy typecheck | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** | `Success: no issues found in 127 source files` |
| Compose & Alembic parity | `docker compose config --quiet`, `alembic -c backend/alembic.ini check` | **PASS** | Exit code `0`; `No new upgrade operations detected.` |

---

## 6. Remaining Work for AI-01.5

- Adjust `ImageInput` in [base.py](file:///d:/Hackathons/Virtusa%20Jatayu%20S6/The%20Project/InfraPulse/backend/app/ai/providers/base.py) to use an opaque `image_ref` rather than raw DB `evidence_id`.
- Implement the Cloudflare Workers AI adapter (`@cf/cloudflare/clef-flash`) in `backend/app/ai/providers/cloudflare_clef.py` using `app.state.http_client`, bounded `asyncio.Semaphore` concurrency, exponential backoff + jitter retries, Clef question/response mapping, and `httpx.MockTransport` tests.
