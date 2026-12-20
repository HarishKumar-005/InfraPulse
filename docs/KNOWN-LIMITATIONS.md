# InfraPulse — Known Limitations & Caveats

Back to [README](../README.md) · Related: [Architecture](ARCHITECTURE.md) · [AI-03 Report](ai/AI-03-MULTIMODEL-QUOTA-AWARE-VISION-EXPLANATION-IMPLEMENTATION-REPORT.md) · [Testing Guide](testing/TESTING-GUIDE.md)

This document records verified limitations, design boundaries, and unverified areas in the current repository. Status tags indicate whether an item is **Implemented**, **Partially implemented**, **Known limitation**, **Not verified**, or **Planned**.

---

## 1. AI & Model Limitations

| Area | Status | Details |
|---|---|---|
| **Advisory-only authority** | Implemented | AI screening never approves, rejects, or transitions `work_packages.status` or writes to `human_decisions`. Final authority belongs exclusively to `QUALITY_INSPECTOR`. |
| **Uncalibrated confidence scores** | Known limitation | Provider confidence/probability numbers are uncalibrated model outputs — **not** measured real-world engineering accuracy or defect probability. |
| **Generated explanations != site facts** | Known limitation | Chain B (`GeminiExplanationProvider`) generates tentative visual interpretations from the photograph. It does not prove actual construction conditions and never reveals Chain A's internal reasoning. |
| **Process-local quota & circuit state** | Known limitation | `ModelCircuitBreaker` and `LocalUsageBudgetTracker` live in process memory (`app.state`, no Redis/Celery). In multi-worker or multi-replica deployments, each worker tracks independent counters. |
| **Approximate local quota guardrails** | Known limitation | Local RPM/TPM/RPD counters cannot see other API clients sharing the same upstream Google AI Studio or Cloudflare account. Provider-reported `429` / `QuotaFailure` responses remain authoritative. |
| **Default-disabled feature flags** | Implemented | `AI_INSPECTION_ENABLED`, `AI_EXPLANATIONS_ENABLED`, `GEMINI_HELIUM_ENABLED`, `AI_EXPLAIN_SATISFIED_CRITERIA`, and legacy `VISION_ENABLED` all default to `false`. |
| **Gemini 3.1 Flash Lite shutdown** | Known limitation | `gemini-3.1-flash-lite` is scheduled for shutdown on **May 7, 2027** (`GEMINI_3_1_SHUTDOWN_DATE`) and is retained only as a temporary fallback. Replace before that cutoff. |
| **Upstream quota/availability volatility** | Known limitation | Free-tier quotas, model access, and billing policies depend on the operator's Google AI Studio / Cloudflare project and may change without notice. |
| **Legacy local ONNX placeholder** | Partially implemented | `VISION_ENABLED` (`yolox-s-pothole` / `CPUExecutionProvider`) exists in `config.py` and `/api/v1/health`, but neither `onnxruntime` nor `opencv-python` is installed in `backend/requirements.txt`. |

---

## 2. Visual Inspection Limitations

- **Known limitation:** Photographs cannot establish non-visual engineering properties such as compaction density, material strength, pavement thickness, asphalt grade, subsurface depth, pipeline pressure, or electrical continuity. Those require instrument/document verification (`verification_method = INSTRUMENT_OR_DOCUMENT` or `DETERMINISTIC`).
- **Known limitation:** Shadows, camera angle, occlusion, motion blur, or poor lighting can produce `INCONCLUSIVE` or `INSUFFICIENT_EVIDENCE` outcomes.

---

## 3. Location & Geofencing Limitations

- **Implemented:** `evidence_locations` stores optional capture-location provenance separately from photo bytes, and `evidence_geofence_checks` records **advisory** PostGIS evaluations (`WITHIN_ZONE`, `OUTSIDE_ZONE`, `BOUNDARY_UNCERTAIN`, `LOW_ACCURACY`, etc.; default warning threshold `GEOFENCE_MAX_ACCURACY_M = 100.0`).
- **Known limitation:** Browser/device geolocation coordinates submitted at upload time and embedded photo EXIF GPS data are distinct concepts and can be inaccurate indoors, in urban canyons, or spoofed on untrusted devices. Geofence checks are advisory cues for inspectors, not cryptographic proof of physical presence.

---

## 4. Evidence Authenticity & Integrity Limitations

- **Implemented:** SHA-256 checksum verification detects tampering or bit-rot **after** upload to private SeaweedFS (`infrapulse-evidence`).
- **Known limitation:** EXIF stripping (used for privacy on AI image derivatives) and SHA-256 hashing do **not** prove a photograph was genuinely taken at the reported time/location or was not manipulated prior to upload.

---

## 5. Database, Packaging & Deployment Limitations

- **Known limitation (POC topology):** `docker-compose.yml` deploys single-node SeaweedFS and Vite's dev server (`npm run dev`). It is intended for local POC/demo execution, **not** production high availability, TLS termination, or hardened static serving.
- **Known limitation (Compose env forwarding):** `SMTP_*`, `INVITATION_EXPIRE_HOURS`, `AUTH_RATE_LIMIT_*`, `INVITATION_RATE_LIMIT_*`, `GEOFENCE_MAX_ACCURACY_M`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_REFRESH_COOKIE_*`, and `DEMO_*` are not forwarded inside `docker-compose.yml` for the `backend` container; they fall back to `config.py` defaults inside Compose.
- **Known limitation (env default drift):** Minor default mismatches exist between `.env.example`, `docker-compose.yml`, and `config.py` (notably `MAX_IMAGE_WIDTH`/`HEIGHT`/`PIXELS` and `ACCESS_TOKEN_EXPIRE_MINUTES` — documented in [ENVIRONMENT-CONFIGURATION.md](development/ENVIRONMENT-CONFIGURATION.md)).
- **Known limitation (`requirements-dev.txt` drift):** `backend/requirements-dev.txt` omits `google-genai==3.11.0`, which is pinned in `backend/requirements.txt`. Install both files when building a host `.venv`.
- **Known limitation (in-memory rate limiter):** `SlidingWindowRateLimiter` in `app.state.rate_limiter` is process-local (independent per worker/replica).

---

## 6. Authentication & Role Limitations

- **Implemented:** Zero open self-registration; HS256 JWT in React memory + rotating `HttpOnly` refresh cookie + Origin CSRF check + PostgreSQL RBAC.
- **Known limitation:** Because the access token lives in React memory per browser tab, separate browser profiles/incognito sessions are recommended when testing different roles simultaneously (refresh cookie is origin-scoped).
- **Known limitation:** Outbound invitation email (`SMTP_ENABLED`) defaults to `false`; operators use the controlled manual one-time invitation-link fallback unless SMTP is configured outside Compose.

---

## 7. Performance & Scalability

- **Known limitation:** Spatial conflict checks serialize per project via `pg_advisory_xact_lock` — strong correctness for multi-contractor safety, but high-concurrency write contention is scoped to a single project transaction lock.
- **Not verified:** Load/stress benchmarks and multi-replica horizontal scaling have not been benchmarked.

---

## 8. Testing & Verification Gaps

- **Not verified (migration round-trip):** `alembic upgrade head` and `alembic check` were verified on `infrapulse`, while full `upgrade → downgrade → upgrade` round-trip testing on a disposable `infrapulse_migration_test` DB was **not** run in the AI-03 closure or this documentation pass.
- **Not verified (authenticated live browser walkthrough for AI-03 finding `bf5b7aff`):** Navigating to `/projects/d85161ca-1cb1-4c88-a729-3d62dfe021a2/work-packages/690d31fb-852c-48ef-84a9-913900dc12dd` redirected to `/login`; exact-payload rendering was verified via Vitest instead.
- **Not verified (full repository suites in this doc pass):** Neither the full 35-file backend Pytest suite nor the full 43-file frontend Vitest suite was re-run specifically for documentation-only edits.
- **Not verified (no dedicated E2E runner):** `frontend/package.json` has no automated Playwright/Cypress script.

---

## 9. Planned / Out-of-Scope Items

- **Planned:** Replace `gemini-3.1-flash-lite` before its May 7, 2027 shutdown date.
- **Planned:** Re-compile `backend/requirements-dev.txt` so it stays synchronized with `backend/requirements.txt` (`google-genai`), and reconcile `.env.example` vs `docker-compose.yml` image-size/token defaults.
- **Out of scope (per `AGENTS.md`):** Microservices, Kubernetes, Redis, Celery, RabbitMQ, paid hosted AI APIs, autonomous AI approvals, native mobile apps, payments/invoicing, live GPS worker tracking, chatbot, blockchain, predictive scheduling.
