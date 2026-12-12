# AI-01.5: Cloudflare Clef Provider Adapter

**Phase:** AI-01.5 — Cloudflare Clef Provider Adapter (`@cf/cloudflare/clef-flash`)  
**Branch:** `v4.0`  
**Status:** Implemented and tested via mocked HTTP transport (`AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false`, zero live Cloudflare API calls)

---

## 1. Official References

- Clef-flash model documentation: https://developers.cloudflare.com/workers-ai/models/clef-flash/
- Workers AI decision models concepts: https://developers.cloudflare.com/workers-ai/concepts/decision-models/
- Workers AI REST `run` method reference: https://developers.cloudflare.com/api/resources/ai/methods/run/

---

## 2. Opaque Provider Image Reference Correction

To eliminate database identifier leakage across the external provider boundary, `ImageInput` in `backend/app/ai/providers/base.py` was updated from `evidence_id: uuid.UUID` to an opaque per-request reference `image_ref: str`:

- Enforces `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$` (for example, `"img-1"`, `"img-2"`).
- Explicitly rejects any string that parses as a `uuid.UUID` so real database `evidence_id`, `project_id`, `work_package_id`, or `work_zone_id` keys cannot enter `ImageInput`.
- `VisionInspectionRequest` enforces uniqueness of `image_ref` across all images in a single request and accepts optional sanitized context metadata (`activity_name`, `requirement_label`, `requirement_description`, `photo_guidance`) aligned with AI-01.4 `SanitizedInspectionContext`.
- `VisionInspectionResult.validate_against_request()` verifies `correlation_id`, allowed outcomes, and completeness (no missing or unexpected `criterion_id` findings).
- `CloudflareClefProvider` does **not** include `image_ref` in Clef's outgoing `state` or `images` fields; local correlation remains inside the trusted InfraPulse boundary.

---

## 3. Adapter Architecture

`CloudflareClefProvider` in `backend/app/ai/providers/cloudflare_clef.py` implements the provider-independent `VisionProvider` protocol (`provider_id = "cloudflare_workers_ai"`, `model_id = "@cf/cloudflare/clef-flash"`):

- No provider adapter calls are wired into application routers, upload workflows, or inspection orchestration in this phase.
- `CloudflareClefProvider.from_settings(settings, http_client=...)` reuses the FastAPI lifespan `app.state.http_client` (`httpx.AsyncClient`) without creating/leaking per-call HTTP clients or performing network calls during construction.
- Core InfraPulse domain modules (`backend/app/ai/domain/*`) and `backend/app/ai/providers/base.py`, `backend/app/ai/providers/errors.py` remain completely free of `httpx`, `cloudflare`, or settings imports.

---

## 4. Endpoint, Authentication & Secret Handling

- **Endpoint:** `POST https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/@cf/cloudflare/clef-flash`
- **Headers:**
  - `Authorization: Bearer <CLOUDFLARE_API_TOKEN>` (read from `SecretStr.get_secret_value()` only when dispatching the request)
  - `Content-Type: application/json`
  - `Accept: application/json`
- **Secret Hygiene:**
  - `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` are never embedded in `repr()`, `str()`, error messages, or `app.ai` log statements.
  - Missing, blank, or malformed credentials fail closed at `evaluate()` time with `VisionAuthenticationError` without performing HTTP requests.
  - Upfront credential absence still allows the application to start cleanly while `AI_INSPECTION_ENABLED=false`.

---

## 5. Request Structure & Clef Typed-Question Mapping

Outgoing JSON payload matches Cloudflare's Clef decision-model REST schema directly:

```json
{
  "model": "clef-flash",
  "state": {
    "work_activity_code": "ROAD_CUTTING",
    "evidence_requirement_code": "ACTIVE_EXCAVATION_SAFETY",
    "policy_version": "2026-12-v1",
    "image_count": 1,
    "inspection_scope_note": "Advisory photographic screening only...",
    "work_activity_name": "...",
    "evidence_requirement_label": "...",
    "evidence_requirement_description": "...",
    "photo_guidance": "..."
  },
  "images": [
    "data:image/jpeg;base64,..."
  ],
  "questions": {
    "<criterion_id>": {
      "type": "choice",
      "instructions": "...",
      "criteria": {
        "VISIBLY_SATISFIED": "...",
        "VISIBLE_ISSUE": "...",
        "INCONCLUSIVE": "...",
        "INSUFFICIENT_EVIDENCE": "..."
      }
    }
  }
}
```

### Question Mapping Rules

- Multi-outcome visual criteria (`len(allowed_outcomes) >= 2`) default to Clef `"choice"` questions mapping each criterion 1-to-1 to a stable Clef question key (`[A-Za-z0-9_.-]{1,100}`).
- Optional binary `"noul"` mapping (`use_noul_for_binary=True`) is supported explicitly for strict `{VISIBLY_SATISFIED, VISIBLE_ISSUE}` criteria and mapped cleanly in response parsing.
- Any criterion containing `NOT_VISUALLY_VERIFIABLE` (or any non-visual outcome) is independently rejected pre-flight with `VisionInvalidRequestError`.
- Questions instruct the model strictly to screen visible photographic elements and prohibit inferring hidden dimensions, depth, strength, compaction, or engineering compliance.
- Prohibited workflow outcomes (`APPROVED`, `REJECTED`, `ACCEPTED`, `REWORK_REQUIRED`) and payment/milestone terms never appear in Clef options.

---

## 6. Documented Image & Payload Constraints

Validated pre-flight before semaphore acquisition or network transmission (`VisionInvalidRequestError`):

| Constraint | Clef-flash Limit | Pre-flight Guard |
|---|---|---|
| Images per request | Maximum 4 | Reject `len(request.images) > 4` |
| Image formats | PNG, JPEG, WebP | Validate `EvidenceMediaMimeType` (`image/jpeg`, `image/png`) and Pillow container header |
| Single image size | Maximum 4 MiB | Reject `len(image_bytes) > 4 * 1024 * 1024` |
| Image pixel count | Maximum 16 megapixels | Check Pillow header `(width * height) <= 16_000_000` without decompressing full pixels |
| Total decoded image bytes | Maximum 8 MiB | Reject `sum(len(img.image_bytes)) > 8 * 1024 * 1024` |
| Serialized JSON request body | Maximum 13 MiB | Reject `len(serialized_bytes) > 13 * 1024 * 1024` |
| Questions per request | 1 to 64 | Reject `len(request.criteria) > 64` |

AI-01.4's stricter derivative limits (1536 px max edge, 2 MiB max derivative) remain intact and are not relaxed.

---

## 7. Response Parsing, Probabilities & Confidence

`CloudflareClefProvider._parse_response()` parses the Workers AI REST envelope (`{"success", "errors", "messages", "result"}`):

- Rejects non-JSON, non-dict payloads, missing/false `success`, missing `result`, mismatched `result.model`, missing/empty `answers`, or any mismatch (`missing` or `unexpected`) between requested question IDs and returned `answers` keys (`VisionInvalidResponseError`).
- Validates optional `type`, required `selected` (for `choice`) or `noul` probability (for `noul`), finite `[0.0, 1.0]` numeric values (rejecting booleans/NaN/Inf), exact `probabilities` key sets matching `allowed_outcomes`, distribution sum tolerance (`abs(sum - 1.0) <= 0.02`), and optional token `usage`.
- Leaves `CriterionFinding.explanation = None` rather than fabricating prose not returned by Clef.
- Preserves the domain boundary between model-reported `outcome_probabilities` / `confidence` and human engineering judgment: Clef `confidence` reflects distribution concentration only and is never treated as calibrated real-world QA correctness or an approval threshold.

---

## 8. Timeout, Concurrency & Safe Retry Classification

- **Concurrency:** Bounded via an `asyncio.Semaphore(max_concurrency)` (default `AI_MAX_CONCURRENCY = 2`) using `async with`, guaranteeing slot release across normal returns, mapped errors, timeouts, and `asyncio.CancelledError`.
- **Timeouts:** Uses explicit `httpx.Timeout(connect=AI_CONNECT_TIMEOUT_SECONDS, read=AI_READ_TIMEOUT_SECONDS, write=..., pool=...)`.
- **Retry Safety Matrix:**

| Failure Condition | Mapped Error | Retried? | Rationale |
|---|---|---|---|
| HTTP `401` or CF auth code `10000`/`9109` | `VisionAuthenticationError` | No | Invalid/missing credentials |
| HTTP `403` | `VisionPermissionError` | No | Insufficient token permissions |
| HTTP `400`, `404`, `413`, `422`, other `4xx` | `VisionInvalidRequestError` | No | Client/request contract issue |
| HTTP `429` | `VisionRateLimitError` | Yes (bounded) | Explicit rate-limit rejection prior to inference; honors `Retry-After` capped at `max_retry_after_seconds` with bounded exponential backoff + jitter |
| `httpx.ConnectTimeout` | `VisionTimeoutError` | Yes (bounded) | Connection not established; request never sent |
| `httpx.ConnectError` | `VisionProviderUnavailableError` | Yes (bounded) | Network failure prior to request acceptance |
| `httpx.PoolTimeout` | `VisionTimeoutError` | Yes (bounded) | Local pool exhaustion prior to send |
| `httpx.ReadTimeout`, `WriteTimeout` | `VisionTimeoutError(retryable=False)` | **No** | Request may already have reached Cloudflare inference/billing |
| HTTP `5xx` / malformed `5xx` HTML | `VisionTemporaryUpstreamError(retryable=False)` | **No** | Ambiguous server failure; avoid blind duplicate inference/billing |
| Invalid JSON / schema mismatch | `VisionInvalidResponseError` | No | Malformed upstream payload |
| `asyncio.CancelledError` | Re-raised | No | Cooperative task cancellation |

---

## 9. Mocked Test Coverage

Implemented in `backend/tests/test_ai_cloudflare_provider.py` using `httpx.MockTransport` (zero live Cloudflare requests):

- Protocol conformance, `from_settings()` factory, zero network calls on init, secret redaction in `repr()`/`str()`, missing credential handling.
- Exact POST URL, Bearer header, `model="clef-flash"`, base64 Data URI ordering, sanitized `state`, opaque `image_ref` exclusion, typed `choice` question schema, absence of forbidden IDs/GPS/PII/keys, and log-output secret scrubbing.
- Pre-flight rejection of `NOT_VISUALLY_VERIFIABLE`, >4 images, >4 MiB image, >8 MiB total images, >16 MP PNG header, >64 questions.
- Valid `choice` and `noul` parsing, `usage` metadata, `HTTP 200 success=False` mapping, missing/unexpected question IDs, invalid outcomes, boolean/invalid probabilities & confidence, answer type mismatch, wrong `model`, and malformed JSON.
- HTTP `401`, `403`, `400`, `502` non-retry verification and error-message sanitization; `429` `Retry-After` cap & backoff+jitter; `ConnectTimeout` retry vs `ReadTimeout` non-retry; `ConnectError` retry -> `VisionProviderUnavailableError`.
- Bounded `max_concurrency=2` execution across 5 concurrent evaluations and `asyncio.CancelledError` slot release verification.

---

## 10. Remaining Work for AI-01.6+

- Wire AI inspection orchestration (`SanitizedInspectionContext` + `PreparedImageDerivative` -> opaque `image_ref` -> `VisionInspectionRequest` -> `VisionProvider.evaluate()` -> `ai_findings` persistence) behind `AI_INSPECTION_ENABLED=false`.
- Expose strictly advisory read-only/triggered QA screening endpoints with RBAC and audit logging, keeping Quality Inspector `human_decisions` completely authoritative and independent.
