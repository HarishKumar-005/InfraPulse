# Field capture protocol v1

Phase 4 — Week 4 · Decision record

Use one React app with a platform provider. Browser camera streams are BROWSER_PWA. The bundled Android WebView invokes a local CameraX plugin. Imported photos remain a separate legacy action. Clients report measurements. FastAPI decides the assurance. Human decisions, screening, reservations and payment are independent.

## Protocol

Under /api/v1/projects/{project_id}/work-packages/{work_package_id}, POST capture-sessions accepts requirement_id and channel. Return the scoped session ID, one-time 256-bit challenge, UTC issue and expiry, zone mode, ID, geometry digest and deployment policy. GET capture-sessions/{id} returns state and receipt without the challenge. DELETE cancels an unused session. POST evidence adds capture_envelope and optional integrity_token to the existing multipart contract. The capture_id is the immutable idempotency key within a session.

Canonical v1 is UTF-8 compact JSON with lexicographically sorted ASCII keys, explicit nulls, bounded ASCII strings and integers only. Use lowercase UUIDs and SHA-256 hex, Unix and elapsed milliseconds, coordinates in ten-millionths of a degree and accuracy in millimetres. The Google requestHash is unpadded URL-safe base64 of SHA-256 of these bytes. Credentials and the optional token are transport data outside this digest. Check scope and challenge against server state. Check raw file SHA-256 before normalization. Evidence.sha256 still identifies the normalized private object.

## Transactions

One additive capture_sessions table holds both the challenge binding and the final one-to-one assessment. Row lock the actor-scoped session, record receipt and pin the request digest. ISSUED → RECEIVED → VERIFYING → VERIFIED, REVIEW_REQUIRED or REJECTED. Unused sessions can expire or be cancelled. Identical concurrent requests receive a busy response or the original receipt. A bounded lease permits recovery after interruption. Persist a verified provider summary before storage to avoid decoding a Standard token twice. Never hold the database transaction during image decoding or Google calls. Reauthorize and compare the zone snapshot at finalization under the existing locks. Changed geometry or policy requires recapture. Link the result and append audit events in the Evidence commit. Reuse existing object compensation and advisory geofence history.

## Decision and trust

Use ST_Covers and geography distance to the boundary. Inside and outside fixes touching the estimated accuracy radius plus margin are uncertain. Flag mock, missing, approximate, stale and low-quality signals. Only an in-window native capture meeting the Google and geofence policies qualifies as NATIVE_ATTESTED. Browser and unresolved native evidence require review unless blocked. A malformed binding, changed bytes or definitive verifier mismatch fails closed. Strict mode also closes the legacy upload route. Status is never a QA decision.

The Android provider keeps pending metadata and photos encrypted for foreground retry after sign-in. Browser staging is memory-only. No offline extension or automatic acceptance. A compromised client can still misreport location, substitute a scene or manipulate clock readings. A device verdict binds a request and adds risk information. It cannot attest GPS truth or camera exposure.

Test against disposable PostGIS, a test-only verifier and separate real Play distribution. Require field validation before escalation. See the security guide and implementation report for operational limits.
