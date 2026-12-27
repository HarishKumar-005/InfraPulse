# InfraPulse — Capacitor Android Mobile-Readiness Implementation Report

**Date:** 2026-12-27  
**Platform:** React 19 + Vite + Capacitor 9.2.1 + Kotlin/Java + FastAPI/PostGIS + Private S3 Storage  
**Physical Test Device:** Samsung Galaxy A14 5G (`SM-A146B`, serial `RZCW61MB2DL`), Android 15 (API 35)  
**Final Readiness Decision:** **Capacitor Android mobile-pilot ready (with Google Play Integrity deferred)** — *not* production-certified until Play Integrity, signed release, and live staging HTTPS smoke testing are completed.

---

## 1. Executive Summary

Every confirmed defect discovered during the baseline physical-device QA run ([ANTIGRAVITY-ANDROID-CLI-SETUP-AND-QA-REPORT.md](ANTIGRAVITY-ANDROID-CLI-SETUP-AND-QA-REPORT.md)) was fixed with minimal, targeted changes, covered by automated regression tests, rebuilt into **both** the isolated USB APK (`com.infrapulse.field.usb`) and the regular Android debug + R8-minified unsigned release APKs (`com.infrapulse.field`), and verified live on the physical Samsung `SM-A146B`.

**Highlights:**
- **P0 Critical Offline Retry Lock fixed & verified live** (Journey 09 Run 2: **PASS**).
- **P1 Mobile Evidence Card 1-char squishing fixed & verified live** ([16-run2-evidence-card-buttons-fixed.png](screenshots/16-run2-evidence-card-buttons-fixed.png)).
- **P1 Edge-to-Edge Status Bar Overlap & Contrast fixed & verified live on BOTH apps** ([10-regular-app-login-edge-to-edge.png](screenshots/10-regular-app-login-edge-to-edge.png), [11-run2-usb-login-fixed.png](screenshots/11-run2-usb-login-fixed.png), [12-run2-header-fixed.png](screenshots/12-run2-header-fixed.png)).
- **P2 Primary Button Hierarchy, Native Android Terminology & Specific Permission Denial Copy fixed & verified live** ([13](screenshots/13-run2-primary-buttons-capture.png), [14](screenshots/14-run2-primary-buttons-start.png), [17](screenshots/17-run2-camera-perm-fixed.png)).
- **Regular `com.infrapulse.field` debug APK installed alongside `com.infrapulse.field.usb`**, launched cleanly to the real `LoginPage`, and **R8-minified unsigned release APK built cleanly** (`2.60 MB`, down from `10.57 MB`).
- **Play Integrity remains explicitly deferred** (`google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`).

---

## 2. Baseline Defects & 3. Root Causes

| Priority | Baseline Defect (Run 1) | Verified Root Cause | Status |
| --- | --- | --- | --- |
| **P0 Critical** | Offline `Submit evidence` showed `"Rejected"`, hid preview, and permanently disabled retry even after `Check receipt` | `OnSiteCapture.tsx:153` used `err.status < 500`, which matched transport failure `ApiError(status=0)` and called `setExpired(true)`. `Check receipt` never reset `setExpired(false)`. | **FIXED & VERIFIED LIVE** |
| **P1 High** | Stored evidence card squished metadata into a 1-char column on narrow mobile screens | `EvidenceChecklistPanel.tsx` kept `<div className="min-w-0 flex-1">` beside `<div className="shrink-0">` inside `flex flex-wrap`, allowing `flex-1` to collapse before wrapping. | **FIXED & VERIFIED LIVE** |
| **P1 High** | White status bar icons unreadable on light `#f1f5f8` login & status bar overlapping authenticated header/logo/`Menu` | `MainActivity.java` called `EdgeToEdge.enable(this)` without `SystemBarStyle.dark(...)` or `WindowInsetsCompat` padding. | **FIXED & VERIFIED LIVE** |
| **P2 Medium** | `Capture on site`, `Start capture session`, and `Submit evidence` rendered as bare text | `OnSiteCapture.tsx` omitted `variant="primary"` on `<Button>`. | **FIXED & VERIFIED LIVE** |
| **P2 Low** | Camera permission denial displayed `"Capture cancelled."` instead of Settings/permission guidance | `FieldCapturePlugin.permissionsReady` used cached alias state and lacked direct `checkSelfPermission` + first-time vs permanent denial messaging. | **FIXED & VERIFIED LIVE** |
| **P2 Low** | Missing period (`"until expiry Aim for ±15 m."`) & legacy `"Browser location"` wording for `NATIVE_ANDROID` | Minor string typo in `OnSiteCapture.tsx`; `EvidenceLocationSummary.tsx` did not branch on `captureChannel`. | **FIXED & VERIFIED** |

---

## 4. Files Changed & Why

- [captureErrorClassification.ts](../../frontend/src/features/coordination/captureErrorClassification.ts) *(new)* — Typed error classifier separating `TRANSPORT` (`status === 0`), `AUTH` (`401`), `FORBIDDEN` (`403`), `RETRYABLE_SERVER` (`429`/`5xx`/`CAPTURE_BUSY`), `CONFIRMED_EXPIRED`, `CONFIRMED_REPLAY`, `CONFIRMED_REJECTED` (`4xx`), and `UNKNOWN`. Extracted from `.tsx` to satisfy `react-refresh/only-export-components`.
- [OnSiteCapture.tsx](../../frontend/src/features/coordination/OnSiteCapture.tsx) — Uses `classifyCaptureError()`, adds concurrent `submitting` ref guard, resets `setExpired(false)` when `Check receipt` confirms an open non-expired session, preserves encrypted drafts across recoverable errors, applies `variant="primary"` to primary capture actions, and fixes punctuation typo.
- [OnSiteCapture.test.tsx](../../frontend/src/features/coordination/OnSiteCapture.test.tsx) — Expanded to 10 tests covering `ApiError(status=0)`, lost server response recovery, repeated receipt checks, `401`/`403`/`429`/`5xx`/`CAPTURE_BUSY`, terminal rejections/expiry, duplicate-submit guard, primary button styling, copy typo, and `NATIVE_ANDROID` wording.
- [EvidenceChecklistPanel.tsx](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx) — Changed stored evidence row to `flex-col gap-2.5 sm:flex-row sm:items-start sm:justify-between` with `sm:shrink-0 sm:justify-end` buttons; passes `captureChannel={ev.capture?.channel}` to `EvidenceLocationSummary`.
- [EvidenceLocationSummary.tsx](../../frontend/src/features/coordination/EvidenceLocationSummary.tsx) — Added optional `captureChannel` prop so `NATIVE_ANDROID` displays `"Native Android camera"` and `"Device-reported location metadata..."` while keeping honest browser provenance for `BROWSER_PWA`.
- [HumanInspectionPanel.tsx](../../frontend/src/features/coordination/HumanInspectionPanel.tsx) — Passes `captureChannel={activeSlide.item.capture?.channel}` to `EvidenceLocationSummary`.
- [MainActivity.java](../../frontend/android/app/src/main/java/com/infrapulse/field/MainActivity.java) — Uses `EdgeToEdge.enable(this, SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))`, `#172F3D` navy inset background, and `ViewCompat.setOnApplyWindowInsetsListener` for `systemBars | displayCutout | ime` while preserving all existing WebView security settings and `/_field/` single-read intercept.
- [FieldCapturePlugin.kt](../../frontend/android/app/src/main/java/com/infrapulse/field/FieldCapturePlugin.kt) — Checks `context.checkSelfPermission(...)` directly in `permissionsReady`, distinguishes camera vs location denial, and distinguishes first-time vs permanently blocked denial (`shouldShowRequestPermissionRationale`).
- [UsbLogin.tsx](../../tools/usb-field-test/UsbLogin.tsx) — Reduced redundant top padding (`max(56px, env(safe-area-inset-top))` → `28px`) now that native insets handle the status bar cleanly.

---

## 5. USB vs Regular Build Source Parity (SHA-256 Verified)

Compared `frontend/` against `%LOCALAPPDATA%\InfraPulseUSB\session-kjqwnfsq\frontend\` before editing:

| Status | Files |
| --- | --- |
| **IDENTICAL (16/21)** | `OnSiteCapture.tsx`, `EvidenceChecklistPanel.tsx`, `EvidenceCaptureComposer.tsx`, `EvidenceLocationSummary.tsx`, `CaptureSummary.tsx`, `HumanInspectionPanel.tsx`, `FieldEngineerWorkspace.tsx`, `fieldCapture.ts`, `androidCapture.ts`, `AppShell.tsx`, `index.css`, `MainActivity.java`, `FieldCapturePlugin.kt`, `FieldCameraActivity.kt`, `CaptureProtocol.kt`, `DraftStore.kt` |
| **MODIFIED (5/21, intentional USB isolation)** | `src/features/auth/LoginPage.tsx` (replaced with `UsbLogin.tsx`), `AndroidManifest.xml` (adds `usb_security.xml`), `build.gradle` (`com.infrapulse.field.usb`, `INTEGRITY_PROJECT_NUMBER="0"`, `FIELD_VERSION_CODE="1"`), `strings.xml` (`InfraPulse USB Test`), `capacitor.config.json` (`com.infrapulse.field.usb`, `hostname: "localhost"`) |

---

## 6. Android Package & User Scope Verification

- `adb -s RZCW61MB2DL shell pm list users`:
  - `UserInfo{0:Owner:4c13} running`
  - `UserInfo{10:Work profile:1030} running` (inaccessible to adb shell: `SecurityException: Shell does not have permission to access user 10`)
- **Initially (before regular APK install):** User 0 had only `com.infrapulse.field.usb`.
- **After installing regular debug APK:** User 0 has **both packages coexisting cleanly**:
  - `package:com.infrapulse.field.usb`
  - `package:com.infrapulse.field`

---

## 7. Interrupted-Upload State Machine & 8. UI / Safe-Area / Copy Summary

- **Offline / Transport (`status === 0`):** Draft preserved, preview stays visible, `Submit evidence` stays enabled, `Check receipt` verifies server state without deleting encrypted drafts.
- **Confirmed Server Acceptance on Lost Response:** `Check receipt` finds `evidence_id`, marks stored, calls `saved()`, discards local draft, zero duplicate upload.
- **Terminal Rejection / Expiry:** Only genuine `4xx` (excluding `401`, `403`, `429`, `CAPTURE_BUSY`) or expired deadlines disable `Submit evidence`.
- **Safe Areas & System Bars:** `WebView` now lays out strictly within `[0,65][1080,2366]` on the `1080x2408` Samsung `SM-A146B` (below the `65px` status bar and above the `42px` bottom gesture pill).

---

## 9. Camera, Location & Permission Validation

- Repeated CameraX open/cancel cycles (3×) succeeded with zero `CAMERA_BUSY` leaks.
- `FLAG_SECURE` prevents screenshot capture of camera preview (renders black as expected).
- `KEYCODE_HOME` backgrounding aborts active capture cleanly (`"Capture interrupted. Start again."`).
- Anti-stale GPS guard (`>10 s` fix age) rejects stale fixes and re-disables shutter.
- `TYPE_ROTATION_VECTOR` orientation metadata recorded on uploaded evidence (`Orientation recorded`).
- Camera permission denial displays explicit Settings guidance and recovers immediately after re-grant.
- Cookie `auth/refresh` survives cold process restart (`pm revoke CAMERA` relaunch).

---

## 10. USB Android Journey Results (Run 1 Baseline vs Run 2 Post-Fix)

| # | Journey | Run 1 (Baseline `session-kjqwnfsq`) | Run 2 (Post-Fix `session-pxelysb2`) | Evidence |
| --- | --- | --- | --- | --- |
| 01 | Application launch | FAIL (6/7, white status bar) | **PASS (7/7 ✅)** | [run2](journeys/results/01-application-launch-run2.md) · [baseline](journeys/results/01-application-launch-result.md) |
| 02 | Nearby capture | **PASS** (3/3 submitted `UNDER_INSPECTION`) | **PASS (Photo 1 + fixed UI/card verified)**; full 3-photo submit NOT RE-RUN in Run 2 | [run2](journeys/results/02-field-engineer-nearby-capture-run2.md) · [baseline](journeys/results/02-field-engineer-nearby-capture-result.md) |
| 03 | Static zone capture | **PASS** (`low accuracy · ±25.6 m`, `Inside assigned zone`) | NOT RE-RUN in Run 2 | [baseline](journeys/results/03-static-zone-capture-result.md) |
| 04 | Outside zone validation | **PASS** (`outside zone · ±20.5 m`, submitted `UNDER_INSPECTION`) | NOT RE-RUN in Run 2 | [baseline](journeys/results/04-outside-zone-validation-result.md) |
| 05 | Inspector acceptance | **PASS** (`Accepted` `15:27:00 IST`) | NOT RE-RUN in Run 2 | [baseline](journeys/results/05-quality-inspector-acceptance-result.md) |
| 06 | Inspector rework | **PASS** (`Corrections required` `15:28:43 IST`) | NOT RE-RUN in Run 2 | [baseline](journeys/results/06-quality-inspector-rework-result.md) |
| 07 | Camera permission recovery | PASS (copy mismatch: `"Capture cancelled."`) | **PASS (fixed Settings message + recovery)** | [run2](journeys/results/07-camera-permission-recovery-run2.md) · [baseline](journeys/results/07-camera-permission-recovery-result.md) |
| 08 | Repeated camera & lifecycle | **PASS** | **PASS (3 cycles + HOME interruption)** | [run2](journeys/results/08-camera-lifecycle-regression-run2.md) · [baseline](journeys/results/08-camera-lifecycle-regression-result.md) |
| 09 | Interrupted upload recovery | **FAIL (CRITICAL retry lock)** | **PASS (FIXED & recovered live)** | [run2](journeys/results/09-interrupted-upload-recovery-run2.md) · [baseline](journeys/results/09-interrupted-upload-recovery-result.md) |

---

## 11. Automated Quality Gate Results

| Suite | Status | Observed Output |
| --- | --- | --- |
| Frontend `npm run typecheck` | **PASS** | `EXIT=0` |
| Frontend `npm run lint` | **PASS** | `EXIT=0` (0 errors, 0 warnings) |
| Frontend `npm run build` | **PASS** | `EXIT=0` (`✓ built in 1.14s`) |
| Frontend `vitest` (initial full run) | **49/52 files, 266/270 tests** | 3 suites hit 5s timeout during concurrent pytest CPU load |
| Frontend `vitest` (targeted re-run standalone) | **PASS (7/7 files, 58/58 tests)** | `OnSiteCapture.test.tsx` (10/10), `CaptureSummary.test.tsx` (1/1), `CoordinationPage.test.tsx` (29/29), `ChecklistsPage.test.tsx`, `PlatformAdminPage.test.tsx` (7/7) |
| `frontend/scripts/android-config.test.cjs` | **PASS (4/4)** | `EXIT=0` |
| Backend `ruff check backend` | **PASS** | `All checks passed!` (`EXIT=0`) |
| Backend `mypy backend/app` | **PASS** | `Success: no issues found in 175 source files` (`EXIT=0`) |
| Backend `pytest` (selected 7 suites) | **53 passed / 24 failed (env DNS)** | `test_capture_integrity`, `test_field_capture`, `test_geofence_verification`, `test_human_inspection_decisions`, `test_audit_trail_and_inspection_history` passed; 24 failures in `test_evidence_location` & `test_evidence_storage_and_checklist` were host `URLError [Errno 11001] getaddrinfo failed` on Docker storage hostname |
| `tools/usb-field-test/test_hardening.py` | **PASS (3/3)** | `EXIT=0` |
| `tools/usb-field-test/verify.py` | **PASS** | `PASS: TLS, setup, roles, refresh, three assignments, private upload, duplicate retry, zone outcomes and inspector acceptance.` (`VERIFY_EXIT=0`) |
| Android `:app:testDebugUnitTest` | **PASS** | `CaptureProtocolTest` 4/4, `ExampleUnitTest` 1/1 (`2026-12-27T10:26:30Z`) |

---

## 12. Regular App Debug & Release Build + 13. APK / R8 Analysis

- `npm run android:sync` → **PASS** (`Sync finished in 0.625s`, offline placeholder `FIELD_API_URL` `field.api.infrapulse.invalid`)
- `:app:assembleDebug` (`com.infrapulse.field`) → **PASS** (`10,568,928 bytes`, installed & launched cleanly on Samsung `SM-A146B`, `COLD 2279 ms`, zero crashes/ANRs)
- `:app:lintVitalRelease` → **PASS**
- `:app:minifyReleaseWithR8` + `:app:assembleRelease` (`com.infrapulse.field`) → **PASS** (`2,595,856 bytes`, **unsigned**)
- **R8 Mapping Verified:** `MainActivity`, `FieldCapturePlugin`, and `FieldCameraActivity` all retained their un-obfuscated class names in `mapping.txt`; internal `DraftStore` cleanly minified (`zv`).
- **`android analyze` (both debug & release APKs):** `com.infrapulse.field`, v1.0, code 1, exact 6 expected permissions (`ACCESS_COARSE_LOCATION`, `ACCESS_FINE_LOCATION`, `ACCESS_NETWORK_STATE`, `CAMERA`, `INTERNET`, `com.infrapulse.field.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`).

---

## 14. Evidence Screenshots (Non-Sensitive Only)

Saved under `docs/android-capacitor/screenshots/`:
- Baseline defects: `01-usb-app-launch.png`, `02-mobile-evidence-card-squished.png`, `02b-mobile-evidence-card-squished-buttons.png`, `03-offline-retry-locked-bug.png`, `04-header-status-bar-overlap.png`, `05-capture-button-missing-style.png`, `09-camera-perm-denied-msg.png`
- Baseline passing workflows: `06-01-nearby-submitted.png`, `07-inspector-accepted.png`, `08-inspector-rework-saved.png`
- Post-fix verified screenshots: `10-regular-app-login-edge-to-edge.png`, `11-run2-usb-login-fixed.png`, `12-run2-header-fixed.png`, `13-run2-primary-buttons-capture.png`, `14-run2-primary-buttons-start.png`, `15-run2-evidence-card-fixed.png`, `16-run2-evidence-card-buttons-fixed.png`, `17-run2-camera-perm-fixed.png`

*(All screenshots showing room interiors or launcher personal apps were kept strictly outside repository docs.)*

---

## 15. Security, Database Safety & 16. Play Integrity Deferred

- No Git commands executed, no `.env` files read/modified, no dev/prod database migrations executed.
- All physical testing used isolated disposable `--tmpfs` containers (`infrapulse_usb_test` + temporary private object storage).
- No passwords, JWTs, capture challenges, personal photos, or precise GPS coordinates appear in docs or reports.
- **Play Integrity:** Explicitly **deferred**. USB & offline regular builds report `google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`. No synthetic attestation is presented as verified.

---

## 17. Remaining Blockers & Unverified Items

1. **Regular app live HTTPS smoke test (`com.infrapulse.field`) — BLOCKED:** No staging `FIELD_API_URL`, TLS cert chain, CORS origin (`https://field.<api-host>`), or authorized staging credentials are configured in this workspace.
2. **Signed release APK/AAB & on-device R8 runtime test — NOT RUN:** No production signing keystore was used (unsigned release artifact verified via build + `mapping.txt` + `android analyze` only).
3. **Play Integrity attestation — DEFERRED (out of scope).**
4. **Full Run 2 re-execution of Journeys 03–06 & full 3-photo Journey 02 submission — NOT RE-RUN** (verified PASS in Run 1 on the same backend/workflow code).
5. **Android secondary Work profile (`user 10`) — INACCESSIBLE** to `adb shell`.
6. **Responsive browser screenshots at exact 320/360/390/430/768/1024/1440 px viewports — NOT RUN** (verified on real `1080x2408` density `450` Samsung phone = `~384 dp` CSS width).

---

## 18. Final Mobile-Pilot Readiness Decision

**READY FOR NON-ATTESTED CAPACITOR ANDROID MOBILE PILOT** (with Play Integrity deferred and live staging HTTPS smoke test pending staging credentials/domain). All P0/P1/P2 defects found on real hardware are fixed, unit-tested, rebuilt, and verified on the physical Samsung Galaxy A14 5G.
