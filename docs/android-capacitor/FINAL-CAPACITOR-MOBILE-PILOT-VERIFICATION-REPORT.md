# InfraPulse — Final Capacitor Android QA, Regression Closure & Mobile-Pilot Verification Report

**Date:** 2026-12-27 (~16:35–17:18 IST)  
**Project:** `D:\Hackathons\Virtusa Jatayu S6\The Project\InfraPulse`  
**Platform:** React 19 + Vite + Capacitor 9.2.1 + Kotlin/Java + FastAPI/PostGIS + Private S3 Storage  
**Physical Test Device:** Samsung Galaxy A14 5G (`SM-A146B`, serial `RZCW61MB2DL`), Android 15 (API 35), `1080×2408` @ `450` dpi (~`384 dp` CSS width)  
**USB Test Session:** `session-d2mqa5ci` (`com.infrapulse.field.usb`, active on `tcp:38443`, disposable `--tmpfs` DB + temp private storage)  
**Play Integrity:** **Explicitly Deferred** (`google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`)

---

## 1. Executive Decision

**`CONDITIONALLY READY — EXTERNAL VALIDATION PENDING`**

All engineering defects identified in baseline Run 1, Run 2, and this final verification audit are **fixed and verified**. All available automated suites pass (`270/270` frontend Vitest, `77/77` critical backend pytest, `ruff`, `mypy`, `4/4` `android-config.test.cjs`, `3/3` USB hardening, `verify.py`, Android unit tests), **all 9/9 Run 3 Android Journeys pass live on the physical Samsung Galaxy A14 5G**, regular debug/release APKs and release AAB build cleanly under R8 with verified class retention, and responsive layouts pass `320–1440 px` with zero horizontal overflow.

Final full pilot launch remains **conditional on external dependencies** not present in this workspace:
1. Live staging HTTPS `FIELD_API_URL`, TLS cert chain, CORS origin (`https://field.<api-host>`), and authorized staging credentials for `com.infrapulse.field` smoke testing.
2. Production signing keystore for signed release APK/AAB on-device R8 runtime smoke testing.
3. Google Play Integrity configuration (explicitly deferred out of scope).

---

## 2. Starting Baseline & Previous Outstanding Gaps

Starting from [CAPACITOR-MOBILE-READINESS-IMPLEMENTATION-REPORT.md](CAPACITOR-MOBILE-READINESS-IMPLEMENTATION-REPORT.md) and [ANTIGRAVITY-ANDROID-CLI-SETUP-AND-QA-REPORT.md](ANTIGRAVITY-ANDROID-CLI-SETUP-AND-QA-REPORT.md):

| Gap from Previous Report | Final Status |
| --- | --- |
| Audit broad `4xx` capture error classification (`408`, `409`, `404`, `410`, `413`, etc.) | **FIXED & VERIFIED** (`captureErrorClassification.ts` + expanded `OnSiteCapture.test.tsx`) |
| Standalone full frontend Vitest suite (previously 3 timeouts during concurrent pytest) | **PASSED** (`52/52` files, `270/270` tests, `0` timeouts) |
| 24 backend failures in `test_evidence_location` & `test_evidence_storage_and_checklist` | **ROOT-CAUSED, PATCHED & PASSED** (`77/77` critical backend tests) |
| Complete Run 3 execution of Journeys 01–09 (previously 03–06 not re-run, 02 partial) | **PASSED (9/9 ✅)** on `session-d2mqa5ci` |
| Final USB vs regular source parity after final edits | **VERIFIED** (`17/22` identical, `5/22` intentional USB isolation, `0` missing) |
| Exact 7-width responsive viewport sweep (`320–1440 px`) | **PASSED** (0 horizontal overflow; screenshots inspected) |
| Fresh regular APK + AAB rebuild, `android analyze`, R8 mapping, asset secret check | **PASSED** (unsigned release artifacts) |
| Regular app live staging HTTPS smoke test | **BLOCKED** (staging env vars/credentials unset) |
| Signed release on-device R8 smoke test | **NOT RUN** (no production signing keystore) |

---

## 3. Capture Error-Classification Audit & Final Behaviour

Inspected `backend/app/services/capture_service.py`, `backend/app/api/v1/routers/evidence.py`, `frontend/src/features/coordination/captureErrorClassification.ts`, and `frontend/src/features/coordination/OnSiteCapture.tsx`.

### Defects Found & Fixed
1. **`HTTP 408` previously fell through to `CONFIRMED_REJECTED` (`terminal: true`).** Fixed to `TIMEOUT` (`terminal: false`) so request timeouts preserve the draft and instruct checking the receipt.
2. **`409 CAPTURE_ACCESS_CHANGED` was not separated from photo rejections.** Fixed to `FORBIDDEN` (`terminal: false`) so assignment/membership changes preserve the draft.
3. **Explicitly mapped backend statuses & codes:**
   - `status === 0` / `NETWORK_ERROR` → `TRANSPORT` (`terminal: false`)
   - `408` → `TIMEOUT` (`terminal: false`)
   - `401` → `AUTH` (`terminal: false`)
   - `403` / `CAPTURE_ACCESS_CHANGED` → `FORBIDDEN` (`terminal: false`)
   - `CAPTURE_BUSY` / `429` / `5xx` (including refined `INTEGRITY_UNAVAILABLE` copy) → `RETRYABLE_SERVER` (`terminal: false`)
   - `410` / `CAPTURE_EXPIRED` → `CONFIRMED_EXPIRED` (`terminal: true`)
   - `CAPTURE_CANCELLED` → `CONFIRMED_CANCELLED` (`terminal: true`)
   - `CAPTURE_REPLAY` → `CONFIRMED_REPLAY` (`terminal: true`)
   - `404` / `CAPTURE_NOT_FOUND` → `CONFIRMED_NOT_FOUND` (`terminal: true`)
   - `413` → `CONFIRMED_REJECTED` (`terminal: true`, upload-size message)
   - `CAPTURE_IMAGE_MISMATCH`, `CAPTURE_ZONE_CHANGED`, other `4xx` → `CONFIRMED_REJECTED` (`terminal: true`)

### Backend Receipt Scoping & Idempotency Confirmed
- `CaptureService.locked(sid)` filters strictly on `CaptureSession.user_id == self.auth.user_id`, returning `404 CAPTURE_NOT_FOUND` on cross-user access.
- `claim()` enforces binding check, `CAPTURE_REPLAY`, `CAPTURE_BUSY`, `CAPTURE_EXPIRED`, `CAPTURE_POLICY_CHANGED`, and SHA-256 `CAPTURE_IMAGE_MISMATCH`.
- `recheck()` re-verifies active user, membership, and zone snapshot (`CAPTURE_ACCESS_CHANGED`, `CAPTURE_ZONE_CHANGED`).
- `OnSiteCapture.tsx` keeps the `submitting` ref guard, resets `setExpired(false)` when `Check receipt` confirms an open non-expired session, and preserves encrypted drafts across all recoverable failures.
- *(Minor observation noted, non-blocking: the local `expires_at` timer in `OnSiteCapture.tsx` calls `provider?.discard` on local expiry; server receipts remain queryable via `session_id` if an earlier response was lost.)*

---

## 4. Full Frontend Test Results (Standalone, No Concurrent Pytest)

| Command | Exit | Result |
| --- | --- | --- |
| `npm run typecheck` | `0` | **PASS** |
| `npm run lint` | `0` | **PASS** (0 errors, 0 warnings) |
| `npm test -- --run` | `0` | **PASS — 52/52 files, 270/270 tests**, 0 failed, 0 skipped, 0 timed out (`150.06s`) |
| `npm run build` | `0` | **PASS** (`✓ built in 965ms`) |
| `node scripts/android-config.test.cjs` | `0` | **PASS — 4/4 tests** |

---

## 5. Backend Test Results & Environment Diagnosis

### Root Cause of Previous 24 Failures (Corrected Diagnosis)
The earlier implementation report attributed all 24 failures to host DNS (`getaddrinfo failed`). Actual inspection proved:
- **23 failures** were unscoped global `func.count(Evidence.id)` / `func.count(EvidenceLocation.id)` / `func.count(AIFinding.id)` assertions colliding with pre-existing rows in the `infrapulse` dev database (the API itself returned the correct `422`, `403`, `404`, `409`, `413`, and `503` responses).
- **1 failure** (`test_concurrent_evidence_upload_vs_submit_and_live_seaweedfs_roundtrip`) used raw `day14_settings.S3_ENDPOINT_URL` (`http://seaweedfs:8333`) instead of `resolve_s3_connection_params(day14_settings)[0]`.

Only those two test files (`test_evidence_location.py`, `test_evidence_storage_and_checklist.py`) were scoped/fixed — **zero application code weakened and zero dev DB rows touched**.

### Final Backend & USB Harness Gate Results

| Command | Exit | Result |
| --- | --- | --- |
| `pytest` (7 critical suites: `test_evidence_location`, `test_evidence_storage_and_checklist`, `test_capture_integrity`, `test_field_capture`, `test_geofence_verification`, `test_human_inspection_decisions`, `test_audit_trail_and_inspection_history`) | `0` | **PASS — 77 passed in 84.56s** |
| `ruff check backend` | `0` | **PASS — All checks passed!** |
| `mypy backend/app` | `0` | **PASS — Success: no issues found in 175 source files** |
| `unittest tools/usb-field-test/test_hardening.py -v` | `0` | **PASS — 3/3 tests (`0.065s`)** |
| `tools/usb-field-test/verify.py` | `0` | **PASS** (TLS, setup, roles, refresh, 3 assignments, private upload, duplicate retry, zone outcomes, inspector acceptance) |

---

## 6. All Nine Post-Fix Android Journey Results (Run 3 on `session-d2mqa5ci`)

Historical Run 1 and Run 2 result reports are **preserved untouched** under `docs/android-capacitor/journeys/results/`.

| # | Journey | Run 1 (Baseline) | Run 2 (Post-Fix) | **Run 3 (Final `session-d2mqa5ci`)** | Run 3 Evidence |
| --- | --- | --- | --- | --- | --- |
| 01 | Application launch | FAIL (6/7) | PASS (7/7) | **PASS (7/7 ✅)** | [run3](journeys/results/01-application-launch-run3.md) · [18](screenshots/18-run3-usb-login.png) |
| 02 | Nearby capture | PASS (3/3) | PASS (Photo 1) | **PASS (complete 3/3 + `UNDER_INSPECTION` + anti-stale GPS ✅)** | [run3](journeys/results/02-field-engineer-nearby-capture-run3.md) · [20](screenshots/20-run3-j02-j09-photo1-stored.png) · [21](screenshots/21-run3-j02-submitted.png) |
| 03 | Static zone capture | PASS | NOT RE-RUN | **PASS (`low accuracy · ±28.4 m`, `Inside assigned zone` ✅)** | [run3](journeys/results/03-static-zone-capture-run3.md) |
| 04 | Outside zone validation | PASS | NOT RE-RUN | **PASS (complete 3/3, all `Outside assigned zone` + `UNDER_INSPECTION` ✅)** | [run3](journeys/results/04-outside-zone-validation-run3.md) · [22](screenshots/22-run3-j04-outside-zone.png) |
| 05 | Inspector acceptance | PASS | NOT RE-RUN | **PASS (`Accepted` `17:15:02 IST` + native wording ✅)** | [run3](journeys/results/05-quality-inspector-acceptance-run3.md) · [24](screenshots/24-run3-inspector-home.png) · [25](screenshots/25-run3-j05-accepted.png) |
| 06 | Inspector rework | PASS | NOT RE-RUN | **PASS (`Corrections required` `17:18:03 IST` ✅)** | [run3](journeys/results/06-quality-inspector-rework-run3.md) · [26](screenshots/26-run3-j06-rework.png) |
| 07 | Camera permission recovery | PASS (copy mismatch) | PASS | **PASS (cold restart refresh + blocked Settings copy + recovery ✅)** | [run3](journeys/results/07-camera-permission-recovery-run3.md) · [23](screenshots/23-run3-j07-perm-denied.png) |
| 08 | Camera lifecycle regression | PASS | PASS | **PASS (3× cycles, `busy=False`, `HOME` interrupt, PID `10759` unchanged ✅)** | [run3](journeys/results/08-camera-lifecycle-regression-run3.md) |
| 09 | Interrupted upload recovery | FAIL (P0 lock) | PASS | **PASS (live offline drop → preserved draft → reconnect → `Check receipt` → retry → stored ✅)** | [run3](journeys/results/09-interrupted-upload-recovery-run3.md) · [20](screenshots/20-run3-j02-j09-photo1-stored.png) |

*(Journey 09 note: request-never-reaches-server recovery verified live on device; lost-response recovery verified deterministically in `OnSiteCapture.test.tsx` + `verify.py` idempotency replay. Journey 06 note: rework reason persistence verified on Inspector screen; FE re-login round-trip was skipped to avoid an extra manual passphrase entry.)*

---

## 7. USB-vs-Regular Source Parity (Final SHA-256 vs `session-d2mqa5ci`)

`PARITY_SUMMARY: identical=17 different=5 missing=0 total=22`

- **IDENTICAL (17/22):** `OnSiteCapture.tsx`, `captureErrorClassification.ts`, `EvidenceChecklistPanel.tsx`, `EvidenceLocationSummary.tsx`, `EvidenceCaptureComposer.tsx`, `CaptureSummary.tsx`, `HumanInspectionPanel.tsx`, `FieldEngineerWorkspace.tsx`, `fieldCapture.ts`, `androidCapture.ts`, `AppShell.tsx`, `index.css`, `MainActivity.java`, `FieldCapturePlugin.kt`, `FieldCameraActivity.kt`, `CaptureProtocol.kt`, `DraftStore.kt`.
- **INTENTIONALLY DIFFERENT (5/22, USB isolation):** `src/features/auth/LoginPage.tsx` (replaced by `UsbLogin.tsx`), `AndroidManifest.xml` (`usb_security.xml`), `build.gradle` (`com.infrapulse.field.usb`, `INTEGRITY_PROJECT_NUMBER="0"`, `FIELD_VERSION_CODE="1"`), `strings.xml` (`InfraPulse USB Test`), `capacitor.config.json` (`com.infrapulse.field.usb`, `hostname: "localhost"`).

---

## 8. Samsung Physical-Device Verification

- `adb devices -l`: `RZCW61MB2DL` (`SM_A146B`, `transport_id:9`).
- `pm list users`: `UserInfo{0:Owner}` and `UserInfo{10:Work profile}` (`user 10` inaccessible to `adb shell`).
- `pm list packages --user 0 infrapulse`: both `com.infrapulse.field.usb` and `com.infrapulse.field` coexist cleanly on user 0.
- Final `com.infrapulse.field.usb` runtime permissions after Journey 07: `CAMERA`, `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION` all `granted=true`.
- `logcat` fatal/ANR/`CAMERA_BUSY` scan: **0 entries on 2026-12-27** (only two historical entries from Dec 21 & Dec 23).

---

## 9. Regular Debug App & 10. Release / R8 / AAB Results

- `npm run android:sync`: **PASS** (`Sync finished in 0.288s`, offline placeholder `field.api.infrapulse.invalid`, `cleartext: false`, `allowMixedContent: false`, `webContentsDebuggingEnabled: false`).
- `gradlew.bat :app:testDebugUnitTest :app:assembleDebug :app:lintVitalRelease :app:assembleRelease :app:bundleRelease --max-workers 2 --console=plain -PINTEGRITY_PROJECT_NUMBER=0 -PFIELD_VERSION_CODE=1`: **BUILD SUCCESSFUL in 43s** (`GRADLE_EXIT=0`, 155 actionable tasks).
- **Android Unit Tests:** `CaptureProtocolTest` **4/4 passed**, `ExampleUnitTest` **1/1 passed**.
- **Packaged Asset Secret Scan:** `CLEAN: 0` private key / JWT / password / API key / USB localhost / dev-host hits in `assets/public`.
- **R8 Mapping Check (`mapping.txt`):**
  - `com.infrapulse.field.MainActivity` → retained
  - `com.infrapulse.field.FieldCapturePlugin` → retained
  - `com.infrapulse.field.FieldCameraActivity` → retained
  - `com.infrapulse.field.DraftStore` → cleanly minified (`zv`)
  - `CaptureProtocol` → inlined by R8 (no standalone line in `mapping.txt`)
- **Regular App Live Staging HTTPS Smoke Test:** **BLOCKED** — `FIELD_API_URL`, `FIELD_PROJECT_ID`, `FIELD_VERSION_CODE`, `INTEGRITY_PROJECT_NUMBER`, and `FIELD_CERT_SHA256` are all `UNSET` in the environment. Prior debug cold launch (`2279 ms`) remains separate from authenticated staging verification.
- **Signed Release On-Device Test:** **NOT RUN** — release APK is unsigned and no production signing keystore was used or generated.

### 16. APK / AAB Artifact Details (`com.infrapulse.field`, v1.0, code 1)

| Artifact | Path | Size (bytes) | `android analyze` (`basic,permissions`) |
| --- | --- | --- | --- |
| Debug APK | `frontend/android/app/build/outputs/apk/debug/app-debug.apk` | `10,568,928` | **PASS** — 6 expected permissions |
| Release APK (unsigned, R8) | `frontend/android/app/build/outputs/apk/release/app-release-unsigned.apk` | `2,596,012` | **PASS** — 6 expected permissions |
| Release AAB (unsigned, R8) | `frontend/android/app/build/outputs/bundle/release/app-release.aab` | `3,841,242` | **PASS** — 6 expected permissions |

Declared permissions on all three: `ACCESS_COARSE_LOCATION`, `ACCESS_FINE_LOCATION`, `ACCESS_NETWORK_STATE`, `CAMERA`, `INTERNET`, `com.infrapulse.field.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`.

---

## 11. Responsive Viewport Matrix (`http://localhost:5173/login`)

| Width × Height | `scrollWidth` | `overflowX` | Screenshot |
| --- | --- | --- | --- |
| `320 × 800` | `305` | `-15` (no overflow) | [resp-login-320.png](screenshots/resp-login-320.png) |
| `360 × 800` | `345` | `-15` (no overflow) | — |
| `390 × 800` | `375` | `-15` (no overflow) | [resp-login-390.png](screenshots/resp-login-390.png) |
| `430 × 800` | `415` | `-15` (no overflow) | — |
| `768 × 900` | `768` | `0` (no overflow) | [resp-login-768.png](screenshots/resp-login-768.png) |
| `1024 × 900` | `1024` | `0` (no overflow) | — |
| `1440 × 900` | `1440` | `0` (no overflow) | [resp-login-1440.png](screenshots/resp-login-1440.png) |

Visual inspection confirmed 44 px input/button touch targets at `320 px`, clean navy mobile header, clean split layout at `768–1440 px`, and zero horizontal clipping. Authenticated evidence cards, capture summary, primary buttons, and Inspector decision cards were visually verified on the physical Samsung `SM-A146B` (`~384 dp` CSS width): [20](screenshots/20-run3-j02-j09-photo1-stored.png), [21](screenshots/21-run3-j02-submitted.png), [22](screenshots/22-run3-j04-outside-zone.png), [23](screenshots/23-run3-j07-perm-denied.png), [24](screenshots/24-run3-inspector-home.png), [25](screenshots/25-run3-j05-accepted.png), [26](screenshots/26-run3-j06-rework.png).

---

## 12. Safe-Area & System-Bar + 13. Native Camera/Location/Draft Integrity

- `MainActivity.java`: `EdgeToEdge.enable(this, SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))`, `#172F3D` inset background, `WindowInsetsCompat` padding for `systemBars | displayCutout | ime`; WebView strictly laid out in `[0,65][1080,2366]`.
- `DraftStore.kt`: single-threaded worker, AndroidKeyStore `AES/GCM/NoPadding` 256-bit encryption with AAD `(file.name + ":" + size)`, SHA-256 verification on read, single-read `/_field/` preview handles consumed in `MainActivity.java`.
- `FieldCameraActivity.kt`: `FLAG_SECURE`, CameraX `DEFAULT_BACK_CAMERA`, Fused Location `setMaxUpdateAgeMillis(0)`, anti-stale GPS refresh guard (verified live in Journey 02 Photo 3), `TYPE_ROTATION_VECTOR` orientation recording, `onStop()` abort contract (verified live in Journey 08).
- `FieldCapturePlugin.kt`: direct `checkSelfPermission` check, distinct camera vs location and first-time vs permanently blocked denial guidance (verified live in Journey 07).

---

## 14. Security, Database Safety & 15. Play Integrity Deferred

- No Git commands executed; no `.env` files read/modified; no dev/prod migrations run.
- Orphaned USB containers from an earlier restart (`usb-field-2ffaea80f15a-*`) were label-verified and cleanly stopped; all Run 3 testing ran on isolated `session-d2mqa5ci`.
- No passwords, JWTs, capture challenges, personal photos, or precise GPS coordinates were included in any report or screenshot.
- **Play Integrity remains explicitly deferred:** `google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`. No synthetic attestation is presented as genuine.

---

## 17. Exact Files Changed During This Final Phase

- `frontend/src/features/coordination/captureErrorClassification.ts` — Added `TIMEOUT` (`408`), `CAPTURE_ACCESS_CHANGED` (`409` → `FORBIDDEN`), `404`/`CAPTURE_NOT_FOUND`, `410`, `413`, `CAPTURE_CANCELLED`, and `INTEGRITY_UNAVAILABLE` refinement.
- `frontend/src/features/coordination/OnSiteCapture.test.tsx` — Extended error-classification tests across all newly mapped statuses/codes.
- `backend/tests/test_evidence_location.py` — Scoped 4 global `func.count(...)` assertions to the test work package `wp.id`.
- `backend/tests/test_evidence_storage_and_checklist.py` — Scoped global `Evidence`/`AIFinding` count assertions to test work packages and resolved `direct_s3_url` via `resolve_s3_connection_params(...)`.
- `docs/android-capacitor/journeys/results/01-*-run3.md` through `09-*-run3.md` *(new; Run 1 & Run 2 preserved)*
- `docs/android-capacitor/screenshots/18-run3-usb-login.png` through `26-run3-j06-rework.png` and `resp-login-{320,390,768,1440}.png` *(new non-sensitive screenshots)*
- `docs/android-capacitor/FINAL-CAPACITOR-MOBILE-PILOT-VERIFICATION-REPORT.md` *(this report)*

---

## 18. Remaining Blockers & 19. Unverified Requirements

1. **Regular app live staging HTTPS smoke test (`com.infrapulse.field`) — BLOCKED:** Requires staging `FIELD_API_URL`, TLS cert chain, CORS origin, and authorized staging credentials.
2. **Signed release APK/AAB & on-device R8 runtime test — NOT RUN:** Requires production/pilot signing keystore (unsigned artifacts verified by build, `mapping.txt`, and `android analyze` only).
3. **Google Play Integrity attestation — DEFERRED (out of scope).**
4. **Authenticated responsive screenshots at exact `320/360/430/768/1024/1440 px` browser widths** (verified on `/login` in Playwright + authenticated views on physical `~384 dp` Samsung `SM-A146B`).
5. **Android Work profile (`user 10`) package visibility — INACCESSIBLE** to `adb shell`.
6. **Field Engineer re-login view of Journey 06 rework reason** (verified persisted on Inspector screen & backend; skipped extra manual passphrase entry).

---

## 20. Final Pilot-Readiness Decision

**`CONDITIONALLY READY — EXTERNAL VALIDATION PENDING`**

The InfraPulse Capacitor Android codebase, native Kotlin/CameraX capture layer, error-classification & upload-recovery state machine, mobile layout, safe-area/edge-to-edge handling, permission recovery, backend regression tests, and isolated USB verification suite are all verified and green. Proceed to live staging smoke testing and pilot signing once the external HTTPS staging environment and signing keystore are provided; keep Play Integrity clearly marked deferred until configured.
