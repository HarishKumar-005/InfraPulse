# InfraPulse Android CLI Journeys

These journey XML definitions follow the Android CLI Journeys format documented in the official `android-cli` skill (`references/journeys.md`). Every UI label matches the live React/Capacitor and Kotlin source files inspected on 2026-12-27:

- `tools/usb-field-test/UsbLogin.tsx`
- `frontend/src/features/dashboard/FieldEngineerWorkspace.tsx`
- `frontend/src/features/coordination/EvidenceChecklistPanel.tsx`
- `frontend/src/features/coordination/OnSiteCapture.tsx`
- `frontend/src/features/coordination/CaptureSummary.tsx`
- `frontend/src/features/coordination/HumanInspectionPanel.tsx`
- `frontend/android/app/src/main/java/com/infrapulse/field/FieldCameraActivity.kt`
- `frontend/android/app/src/main/java/com/infrapulse/field/FieldCapturePlugin.kt`

## Journey Catalog

| # | File | Scope |
| --- | --- | --- |
| 01 | `01-application-launch.xml` | Cold launch, USB HTTPS reachability, login UI, honest Play disabled copy, status bar legibility |
| 02 | `02-field-engineer-nearby-capture.xml` | Dynamic zone `01 · Nearby` native CameraX capture + 3 fused GPS fixes + upload |
| 03 | `03-static-zone-capture.xml` | Static zone `02 · Static zone` native capture + upload |
| 04 | `04-outside-zone-validation.xml` | Offset zone `03 · Outside zone` (~2.8 km north) expected `outside zone` outcome |
| 05 | `05-quality-inspector-acceptance.xml` | Inspector accepts submitted work package via confirmation dialog |
| 06 | `06-quality-inspector-rework.xml` | Inspector requests corrections with required rework reason |
| 07 | `07-camera-permission-recovery.xml` | Denied camera permission handling and recovery |
| 08 | `08-camera-lifecycle-regression.xml` | Repeated open/cancel cycles, `onStop` background interruption, no `CAMERA_BUSY` leak |
| 09 | `09-interrupted-upload-recovery.xml` | Offline/tunnel drop during upload, `Check receipt` recovery, single evidence record |

## Mandatory Backend Verification Pairing

A visual UI result alone is **never** proof of backend persistence. For Journeys 02–06 and 09, pair UI execution with backend checks against the **isolated** USB test backend (`https://localhost:38443/api/v1/`, DB `infrapulse_usb_test`, private temporary object storage):

- **Capture-session issuance**: `POST /capture-sessions` returns HTTP `201` with `session_id`, 43-char `challenge`, `expires_at`, and `policy.google = false`.
- **Evidence upload**: `POST /evidence` returns HTTP `201` with stored metadata and SHA-256 checksum matching captured bytes.
- **Request idempotency**: Replaying the same `capture_envelope` / `session_id` returns the existing `evidence.id` (no duplicate rows).
- **Geofence result**: `WITHIN_ZONE_CONFIDENT` (or accuracy-appropriate review status) for `01 · Nearby` and `02 · Static zone`; `OUTSIDE_ZONE` for `03 · Outside zone`.
- **Honest attestation status**: `capture.device == "NOT_EVALUATED"` and `capture.assurance == "NATIVE_REVIEW_REQUIRED"` in the USB environment (Google Play Integrity is **disabled**).
- **Inspector visibility & human decision**: Quality Inspector sees the uploaded evidence, `CaptureSummary`, and records `ACCEPTED` or `REWORK_REQUIRED`.

Note: Never expose temporary passphrases, JWTs, capture challenges, or precise coordinates in logs or journey result files.
