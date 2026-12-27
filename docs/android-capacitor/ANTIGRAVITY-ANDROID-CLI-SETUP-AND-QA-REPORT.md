# Antigravity Android CLI Setup & Physical Device QA Report

**Project:** InfraPulse (`D:\Hackathons\Virtusa Jatayu S6\The Project\InfraPulse`)  
**Phase / Week:** Phase 4 — Week 4 (Physical Device & USB Harness QA)  
**Date:** 2026-12-27 (Local time ~14:46–14:53 IST)  
**Device Tested:** Physical Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)  
**Play Integrity Status (USB Test):** **Disabled** (`google: false`, `device: NOT_EVALUATED`). No synthetic verdict is presented as a genuine Google Play verdict.

---

## 1. Plugin Installation & Sidecar Status

| Component | Status | Observed Details |
| --- | --- | --- |
| Official Android CLI Plugin | **Installed & Enabled** | `android-cli-plugin` (`displayName: "Android CLI"`, `version: "1.0.16625370"`, author: Android Developer Tools Team) at `C:\Users\Hp\.gemini\config\plugins\android-cli-plugin\` |
| Android Device Hub Sidecar | **Running** | `android.exe sidecar run device-hub` (PID `14512`), `sidecar-web-server.exe` (PID `29480`) listening on loopback `http://127.0.0.1:64037` (`/api/status` → `"ok"`) |
| Compose Preview Sidecar | **Running** | `android.exe sidecar run compose-preview` (PID `29344`), `sidecar-web-server.exe` (PID `28156`) listening on loopback `127.0.0.1:64040` |
| Device Hub Physical Visibility | **PASS** | `GET http://127.0.0.1:64037/api/devices` lists `SM A146B` (`RZCW61MB2DL`, `Android 15 (API 35)`, `arm64-v8a`, `status: "Online"`, `form_factor: "phone"`) |

---

## 2. Android CLI Version & Command Verification

- **Binary:** `C:\Users\Hp\AppData\Local\Android\Sdk\cmdline-tools\latest\bin\android.exe`
- **Version:** `1.1.17205650` (`launcher_version: 1.0.15498356`)
- **SDK:** `C:\Users\Hp\AppData\Local\Android\Sdk`
- **ADB:** `C:\platform-tools-latest-windows\platform-tools\adb.exe`
- **Official Docs Comparison:** Fetched `kb://android/tools/agents/android-cli/commands/index` (index built with 5,768 items). All **24** commands in the installed CLI match the official Android CLI command reference.

| Command | Available | Verification Performed |
| --- | --- | --- |
| `android info` | ✅ | Returned `sdk`, `version: 1.1.17205650`, `launcher_version: 1.0.15498356` |
| `android device hub` | ✅ | Confirmed in `android device --help`; Device Hub sidecar active on `127.0.0.1:64037` |
| `android layout` | ✅ | Tested live on `RZCW61MB2DL` (instrumentation server auto-installed; returned full WebView JSON tree) |
| `android screen` | ✅ | `capture` and `capture --annotate` executed live on `RZCW61MB2DL` |
| `android input` | ✅ | Confirmed subcommands in `--help`: `key`, `scroll`, `swipe`, `tap`, `text` |
| `android run` | ✅ | Confirmed in `--help` (supports `--apks`, `--activity`, `--device`, `--use-delta-install`) |
| `android describe` | ✅ | Executed on `frontend/android` — parsed `:app` variants `debug` (`app-debug.apk`) and `release` (`app-release-unsigned.apk`), both existing |
| `android analyze` | ✅ | Executed `--analysis=basic,permissions` on `session-f8sdohqo\InfraPulse-USB.apk` |
| `android profiler` | ✅ | Confirmed subcommands in `--help`: `heapdump`, `leakcanary`, `session`, `systemtrace` |
| `android docs` | ✅ | Downloaded Knowledge Base zip; executed `search` and `fetch` |
| `android skills` | ✅ | Executed `list`; retrieved official Android skills catalog |

---

## 3. Skills Discovered & Loaded

**Loaded directly in this session:**
- `android-cli` (`C:\Users\Hp\.gemini\config\plugins\android-cli-plugin\skills\SKILL.md`), plus `references/interact.md` and `references/journeys.md`
- `android-device-hub` (`C:\Users\Hp\.gemini\config\plugins\android-cli-plugin\skills\device-hub\SKILL.md`)
- `ui-plugin-navigation` (`C:\Users\Hp\.gemini\antigravity\builtin\skills\ui-plugin-navigation\SKILL.md`)

**Additional relevant skills available via `android skills list` (installed for `android-studio`):**
- `camerax`
- `edge-to-edge`
- `android-permissions-security`
- `android-intent-security`
- `android-profiler`
- `anr-audit-and-fix`
- `testing-setup`
- `play-policy-insights`
- `r8-analyzer`

---

## 4. Repository-Specific Android Inspection

Inspected source files (no speculative modifications made):

- `frontend/package.json` — `@capacitor/android: 9.2.1`, `@capacitor/core: 9.2.1`, `@capacitor/cli: 9.2.1`, `react: ^19.3.1`, `vite: ^8.4.0`. Scripts: `android:build`, `android:sync`, `android:pilot`.
- `frontend/capacitor.config.ts` & `frontend/android/app/src/main/assets/capacitor.config.json` — Regular app `appId: "com.infrapulse.field"`, `appName: "InfraPulse"`, `androidScheme: "https"`, `hostname: "field.api.infrapulse.invalid"`, `cleartext: false`, `allowMixedContent: false`, `webContentsDebuggingEnabled: false`.
- `frontend/android/variables.gradle` — `minSdkVersion = 26`, `compileSdkVersion = 37`, `targetSdkVersion = 37`.
- `frontend/android/app/build.gradle` — `applicationId "com.infrapulse.field"`, CameraX `1.7.0` (`camera-camera2`, `camera-lifecycle`, `camera-view`), `play-services-location:21.4.0`, `play:integrity:1.7.0`, `release.minifyEnabled true`.
- `frontend/android/app/src/main/AndroidManifest.xml` — `allowBackup="false"`, `usesCleartextTraffic="false"`, `FieldCameraActivity` (`exported="false"`), `MainActivity` (`launchMode="singleTask"`, `exported="true"`), permissions `INTERNET`, `CAMERA`, `ACCESS_COARSE_LOCATION`, `ACCESS_FINE_LOCATION`.
- `frontend/android/app/src/main/java/com/infrapulse/field/`:
  - `MainActivity.java` — Registers `FieldCapturePlugin`, calls `EdgeToEdge.enable(this);`, hardens WebView (`setAllowFileAccess(false)`, `setAllowContentAccess(false)`, `MIXED_CONTENT_NEVER_ALLOW`, disables third-party cookies), intercepts `/_field/` single-read preview handles via `DraftStore.consume(...)`.
  - `FieldCapturePlugin.kt` — Capabilities check (camera, rotation vector, Play Integrity project number > 0), ticket/clock/policy validation, runtime permission request (`camera`, `location`), Activity launch & result handling, `restore`, `discard`, `cancel`, `attest`.
  - `FieldCameraActivity.kt` — `FLAG_SECURE`, CameraX `DEFAULT_BACK_CAMERA` preview + `ImageCapture` (1920×1080 target), Fused Location `PRIORITY_HIGH_ACCURACY` with `setMaxUpdateAgeMillis(0)`, mock flag on API 31+, `TYPE_ROTATION_VECTOR` orientation sampling, SHA-256 hashing, AES-256-GCM save via `DraftStore`, aborts cleanly on `onStop()`.
  - `CaptureProtocol.kt` — Strict UUID validation, canonical sorted JSON serialization, SHA-256 hex & Base64URL digest, freshness/precision/mock helpers.
  - `DraftStore.kt` — Single-threaded worker, AndroidKeyStore `AES/GCM/NoPadding` encrypted pending drafts in `noBackupFilesDir/pending`, AAD-bound filename/metadata length, one-read WebView handle.
- `frontend/src/services/fieldCapture.ts` & `androidCapture.ts` — Shared `captureApi`, `BrowserCapture` fallback, `AndroidCapture` native bridge.
- `frontend/scripts/android-build.mjs`, `android-config.cjs`, `android-pilot.mjs` — Strict CSP injection, HTTPS domain validation, pilot config checks.
- `tools/usb-field-test/` — Isolated USB harness (`bundle.py`, `run.py`, `services.py`, `fixture.py`, `verify.py`, `UsbLogin.tsx`, `test_hardening.py`, `Start USB Test.cmd`, `Stop USB Test.cmd`). Builds separate package `com.infrapulse.field.usb` with ephemeral in-memory CA for `localhost:38443` only, disposable `--tmpfs` PostGIS (`infrapulse_usb_test`) + private temporary storage containers, and Play Integrity disabled (`google: false`).
- **Evidence & inspection UI components inspected:** `FieldEngineerWorkspace.tsx`, `EvidenceChecklistPanel.tsx`, `EvidenceCaptureComposer.tsx`, `OnSiteCapture.tsx`, `CaptureSummary.tsx`, `HumanInspectionPanel.tsx`.

### Verified Package Separation

| Build | `applicationId` / Package | Label | Backend Target | Play Integrity |
| --- | --- | --- | --- | --- |
| Regular App | `com.infrapulse.field` | `InfraPulse` | Configured HTTPS `FIELD_API_URL` | Configurable via `INTEGRITY_PROJECT_NUMBER` |
| Isolated USB Test | `com.infrapulse.field.usb` | `InfraPulse USB Test` | Loopback `https://localhost:38443/api/v1` via ADB reverse | **Disabled** (`"0"`) |

---

## 5. Physical Samsung Device Verification

- **Serial:** `RZCW61MB2DL` (`transport_id: 2`, `product: a14xxx`, `device: a14x`)
- **Model:** Samsung `SM-A146B`
- **Android / API:** Android 15 (API 35), Security Patch `2026-05-05`
- **Display:** `1080x2408`, density `450`
- **Sensors (verified via `dumpsys sensorservice`):**
  - `Samsung Rotation Vector Sensor` (`android.sensor.rotation_vector(11)`) — **Present**
  - `Samsung Game Rotation Vector Sensor` (`android.sensor.game_rotation_vector(15)`) — **Present**
- **Cameras (verified via `dumpsys media.camera`):** 3 camera devices reported (including Back camera)
- **Location setting:** `[u0] true` (enabled)
- **Installed InfraPulse package:** **`com.infrapulse.field.usb`** ONLY (`com.infrapulse.field` is not installed)
  - `versionName=1.0`, `versionCode=1`, `minSdk=26`, `targetSdk=37`
  - `flags=[ DEBUGGABLE HAS_CODE ALLOW_CLEAR_USER_DATA ]`
  - Last updated: `2026-12-27 12:59:53` (matches active session `session-f8sdohqo`)
  - Runtime permissions granted: `CAMERA`, `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION`
- **Initial state:** App was **not running** (`pidof` returned empty); launcher was foregrounded showing the `InfraPulse ...` icon.
- **After launch:** Cold launch `Status: ok`, `TotalTime: 1627 ms`, PID `30547`, window `com.infrapulse.field.usb/com.infrapulse.field.MainActivity`.
- **Logcat check:** Zero `Exception`, `FATAL`, `ANR`, or `CAMERA_BUSY` entries for PID `30547`.
- **Screenshots & UI Inspection:**
  - `android screen capture` captured cleanly: [01-usb-app-launch.png](screenshots/01-usb-app-launch.png).
  - `android layout` returned complete Capacitor WebView accessibility hierarchy (text labels, password field, disabled `Sign in` button, exact bounds).
  - **Note on `android layout` reliability:** One subsequent call returned transient `Error communicating with instrumentation server: Error reading response from server` while the device was awake on the WebView; retrying with `--no-idle` and default flags both succeeded immediately. Always pair `android layout` with `android screen capture` on Capacitor WebView screens.
  - Launcher/home screenshot with personal apps was kept only in the conversation scratch directory and deliberately excluded from repository docs.

---

## 6. Isolated USB Test Environment Status

- **Initial Session Checked:** `session-f8sdohqo` (started `13:00:03`, expiring ~`15:00:03` IST; dropped `adb reverse tcp:38443` was restored and returned `200 {"ready":true}`).
- **Restarted Session Used for Full Journey Execution:** **`session-kjqwnfsq`** (active 2-hour window starting `14:57:52` IST → until ~`16:57:52` IST).
  - `14:55:01 Building isolated USB debug app`
  - `14:57:17 Installing InfraPulse USB Test.`
  - `14:57:52 Ready on phone. USB session active for up to two hours. Keep cable connected.`
  - `adb reverse --list` active: `UsbFfs tcp:38443 tcp:38443`
  - Separate package `com.infrapulse.field.usb`, disposable PostGIS + private temporary storage, Play Integrity **disabled** (`google: false`, `device: NOT_EVALUATED`).

---

## 7. Android Journeys Created & Live Execution Results

All 9 reusable XML journeys live under [docs/android-capacitor/journeys/](journeys/README.md) and have now been **executed on the physical Samsung `SM-A146B` (`RZCW61MB2DL`, Android 15 / API 35)**:

| # | Journey File | Result | Result Report | Summary |
| --- | --- | --- | --- | --- |
| 01 | `01-application-launch.xml` | **FAIL (6/7 ✅, 1 ❌)** | [01-application-launch-result.md](journeys/results/01-application-launch-result.md) | Cold launch, branding, honest Play-off copy, disabled `Sign in` passed. **Step 7 ❌:** white status bar icons on light `#f1f5f8` login background. |
| 02 | `02-field-engineer-nearby-capture.xml` | **PASS** | [02-field-engineer-nearby-capture-result.md](journeys/results/02-field-engineer-nearby-capture-result.md) | Captured & uploaded all 3 native CameraX photos (`Location verified against assigned zone · ±21.5 m`, `Fix age 2.5 s`, `Orientation recorded`, `Device integrity not evaluated`), locked `Submission #1 · SUBMITTED` (`UNDER_INSPECTION`). |
| 03 | `03-static-zone-capture.xml` | **PASS** | [03-static-zone-capture-result.md](journeys/results/03-static-zone-capture-result.md) | Uploaded Photo 1 against `02 · Static zone`. Weak indoor fix honestly flagged `low accuracy · ±25.6 m` (`Review required · low accuracy, not evaluated`); PostGIS badge showed `Inside assigned zone`. |
| 04 | `04-outside-zone-validation.xml` | **PASS** | [04-outside-zone-validation-result.md](journeys/results/04-outside-zone-validation-result.md) | Photo 1 (`±29.9 m`) flagged `low accuracy`; Photo 2 (`±20.5 m`) flagged **`outside zone · ±20.5 m`** (`Review required · outside zone, not evaluated`); Photo 3 uploaded and submitted (`UNDER_INSPECTION`). |
| 05 | `05-quality-inspector-acceptance.xml` | **PASS** | [05-quality-inspector-acceptance-result.md](journeys/results/05-quality-inspector-acceptance-result.md) | Signed in as `USB Inspector`, verified `01 · Nearby` evidence & geofence cards (`275.20 m` boundary clearance), confirmed dialog, saved **`Accepted`** (`15:27:00 IST`). |
| 06 | `06-quality-inspector-rework.xml` | **PASS** | [06-quality-inspector-rework-result.md](journeys/results/06-quality-inspector-rework-result.md) | Opened `03 · Outside zone`, selected `Request corrections`, entered rework reason, confirmed dialog, saved **`Corrections required`** (`15:28:43 IST`). |
| 07 | `07-camera-permission-recovery.xml` | **PASS (copy mismatch ⚠️)** | [07-camera-permission-recovery-result.md](journeys/results/07-camera-permission-recovery-result.md) | Session survived `pm revoke CAMERA` cold restart via cookie refresh. Denying system prompt did not crash and re-grant recovered `FieldCameraActivity` cleanly, but displayed `"Capture cancelled."` instead of `"Allow camera and precise location in Settings."`. |
| 08 | `08-camera-lifecycle-regression.xml` | **PASS** | [08-camera-lifecycle-regression-result.md](journeys/results/08-camera-lifecycle-regression-result.md) | 3 CameraX open/cancel cycles succeeded with zero `Camera busy` errors; `KEYCODE_HOME` backgrounding showed **`"Capture interrupted. Start again."`** safely (same PID `6832`). |
| 09 | `09-interrupted-upload-recovery.xml` | **FAIL (CRITICAL BUG)** | [09-interrupted-upload-recovery-result.md](journeys/results/09-interrupted-upload-recovery-result.md) | Dropping `tcp:38443` during `Submit evidence` wrongly showed **`"Rejected"`** (`status === 0 < 500`), hid the draft preview, and permanently disabled **`Submit evidence`** even after reconnecting and tapping `Check receipt` (`"Storage not confirmed. Retry with this draft."`). |

---

## 8. Backend & Automated Test Verification

| Check | Status | Details |
| --- | --- | --- |
| USB HTTPS `/api/v1/usb-setup` (`session-f8sdohqo`) | **PASS** | `200 {"ready":true}` with ephemeral session CA |
| `tools/usb-field-test/test_hardening.py` | **PASS** | `3/3` tests OK in `0.110s` |
| `android analyze` (`InfraPulse-USB.apk`) | **PASS** | Package `com.infrapulse.field.usb`, v1.0, code 1, 6 expected permissions |
| Cookie `auth/refresh` across cold process restart | **PASS** | Survived `pm revoke CAMERA` cold relaunch (`1243 ms`) without re-login |
| End-to-end capture / upload / SHA-256 / geofence / inspector decisions on live phone | **PASS** | Verified `WITHIN_ZONE_CONFIDENT` (`±21.5 m`), `LOW_ACCURACY` (`±25.6 m`, `±29.9 m`), `OUTSIDE_ZONE` (`±20.5 m`), anti-stale GPS guard (`>10 s`), `Orientation recorded`, `Device integrity not evaluated`, `Accepted` (`01 · Nearby`), and `Corrections required` (`03 · Outside zone`). Zero crashes/ANRs/OOMs in `logcat` (PID `2816` active at end). |
| Runtime permissions restored after QA | **PASS** | `CAMERA`, `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION` all `granted=true` |
| `tools/usb-field-test/verify.py` | **NOT RUN** | Run only when phone session is stopped (shares port `38443`) |
| Exact backend SQL idempotency replay check on active `session-kjqwnfsq` | **NOT RUN** | Disposable DB password is kept ephemeral in-memory inside the launcher process; idempotency is tested by `verify.py` when stopped |

---

## 9. Reproduced Bugs & Findings (No Unrequested Code Edits Made)

| Severity | Finding | Evidence | Root Cause & Recommended Fix |
| --- | --- | --- | --- |
| **Critical** | **Offline `Submit evidence` permanently locks valid draft (`Rejected` + `disabled: true`)** | [03-offline-retry-locked-bug.png](screenshots/03-offline-retry-locked-bug.png), [Journey 09](journeys/results/09-interrupted-upload-recovery-result.md) | `frontend/src/features/coordination/OnSiteCapture.tsx` line 153 checks `err.status < 500`; network failures throw `ApiError` with `status === 0`, which triggers `setExpired(true)`. **Fix:** treat `err.status >= 400 && err.status < 500 && err.code !== 'CAPTURE_BUSY'` as rejected (exclude `status === 0`), and clear `setExpired(false)` when `Check receipt` confirms session is still open. |
| **High** | **Mobile evidence card squishes metadata into 1-char vertical column** | [02-mobile-evidence-card-squished.png](screenshots/02-mobile-evidence-card-squished.png), [02b-mobile-evidence-card-squished-buttons.png](screenshots/02b-mobile-evidence-card-squished-buttons.png) | `frontend/src/features/coordination/EvidenceChecklistPanel.tsx` wraps `<div className="min-w-0 flex-1">` beside `<div className="flex flex-wrap items-center gap-1.5 shrink-0">` inside a `flex-wrap` row without stacking on narrow screens (`flex-col sm:flex-row`). |
| **High** | **Edge-to-edge status bar overlap & white-on-light contrast bug** | [01-usb-app-launch.png](screenshots/01-usb-app-launch.png), [04-header-status-bar-overlap.png](screenshots/04-header-status-bar-overlap.png) | `frontend/android/app/src/main/java/com/infrapulse/field/MainActivity.java` line 19 calls `EdgeToEdge.enable(this);` without `SystemBarStyle.light(...)`, and the authenticated top header lacks `env(safe-area-inset-top)` padding so clock/`5G`/battery collide with the InfraPulse logo and `Menu` button. |
| **Medium** | **`OnSiteCapture` primary buttons render unstyled as bare text** | [05-capture-button-missing-style.png](screenshots/05-capture-button-missing-style.png) | `Capture on site`, `Start capture session`, and `Submit evidence` in `OnSiteCapture.tsx` omit `variant="primary"`, appearing less prominent than legacy `Take Photo` / `Open Camera` buttons below them. |
| **Low** | **Camera permission denial shows `"Capture cancelled."` instead of Settings prompt** | [09-camera-perm-denied-msg.png](screenshots/09-camera-perm-denied-msg.png), [Journey 07](journeys/results/07-camera-permission-recovery-result.md) | App recovers cleanly without crashing, but denied guidance should explicitly instruct `"Allow camera and precise location in Settings."`. Check `FieldCapturePlugin.permissionsReady` denial callback path. |
| **Low** | **Copy polish: missing period & legacy "Browser location" text for native captures** | [05-capture-button-missing-style.png](screenshots/05-capture-button-missing-style.png), [Journey 05](journeys/results/05-quality-inspector-acceptance-result.md) | `OnSiteCapture.tsx` prints `"until expiry Aim for ±15 m."` (missing period). `EvidenceLocationSummary` shows `"Browser location is self-reported metadata..."` and `"In-app camera"` even when `channel === 'NATIVE_ANDROID'`. |

---

## 10. Camera Lifecycle & Remaining Limitations

- **Verified live on Samsung `SM-A146B` (Android 15):**
  - `FieldCameraActivity` launches cleanly repeatedly (no `CAMERA_BUSY` leak across 3 open/cancel cycles).
  - `FLAG_SECURE` prevents screenshot capture of the camera preview (renders black as expected).
  - `onStop()` backgrounding (`KEYCODE_HOME`) cleanly aborts active capture and shows `"Capture interrupted. Start again."`.
  - Anti-stale GPS guard (`>10 s` fix age) automatically shows `"Refreshing stale location. Tap again when ready."` and re-disables `TAKE PHOTO`.
  - Hardware `TYPE_ROTATION_VECTOR` orientation metadata recorded on every uploaded photo (`Orientation recorded`).
  - Cookie `auth/refresh` survives cold process restarts.
- **Google Play Integrity:** Completely **disabled** in `com.infrapulse.field.usb` (`google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`). Real device attestation requires a signed Play Console / Cloud project pilot build (`com.infrapulse.field`).
- **Privacy note:** No passwords, JWTs, capture challenges, personal photos, or precise GPS coordinates are included in this report or repository `docs/android-capacitor/screenshots/`.

---

## 11. Recommended Next Steps

1. Fix the **Critical** `OnSiteCapture.tsx` `status === 0` offline retry lock + `Check receipt` recovery bug first, with a unit test covering `ApiError(status=0)`.
2. Fix the **High** mobile flex-stacking layout bug on stored evidence cards in `EvidenceChecklistPanel.tsx`.
3. Fix the **High** `MainActivity.java` `EdgeToEdge.enable(...)` `SystemBarStyle` + header safe-area top inset so status bar icons never overlap the logo/`Menu` or fade on light surfaces.
4. Add `variant="primary"` to `OnSiteCapture.tsx` action buttons and clean up the minor copy typos (`until expiry.`, `NATIVE_ANDROID` wording in `EvidenceLocationSummary`).
5. When finished testing on the phone, stop `session-kjqwnfsq` with `tools/usb-field-test/Stop USB Test.cmd` (or run `verify.py` after stopping to verify synthetic API idempotency replay).
