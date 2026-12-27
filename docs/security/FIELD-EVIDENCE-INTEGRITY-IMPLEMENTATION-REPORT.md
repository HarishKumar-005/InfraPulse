# Field evidence implementation record

Phase 4 — Week 4

0. Audited the upload pipeline, tools, test routing and UI. See the baseline.
1. Selected a scoped single-use session and an additive assessment. See the architecture decision.
2. Added b6fc47a92061 after a9d4e2f7c105. Disposable upgrade, downgrade to parent, re-upgrade and check passed.
3. Connected the streaming digest and session claim to EvidenceService and private storage.
4. Exercised real geography checks including both sides of the boundary. First field suite passed 11 tests.
5. Added browser capture and the shared typed submission interface. Browser staging is memory-only.
6. Installed Capacitor 9.2.1 with the API 37.0 platform. The first local-only shell built and the sign-in screen was observed on a fresh API 35 emulator after a slow first boot. No physical device claim.
7. Added the Kotlin bridge, CameraX, one-shot fused fixes, rotation vector and private one-read preview. The first native compile found two nullable JSObject lookups. Validated them through JSONObject.
8. Added Standard Integrity preparation, ADC decoding, typed unavailable behavior and verdict parser tests. Live Play configuration is absent.
9. Capture timing uses separate wall, elapsed, fix, issue, receipt and decoded timestamp fields. Android reports milliseconds rather than nanoseconds to avoid JavaScript precision loss.
10. Keystore-backed drafts support foreground recovery from an online session. No background worker or persistent browser queue. Google tokens are obtained on submission and never saved to the queue.
11. Mounted the capture controller in EvidenceChecklistPanel. CaptureSummary is shared with HumanInspectionPanel. Eleven targeted frontend tests passed.
12. Documented policy setup and privacy controls. Strict enforcement is off by default.
13. Regression checks use an isolated copy of application and test sources without the workspace environment file. The disposable PostGIS instance has separate infrapulse_test and infrapulse_migration_test databases. Private storage uses a dedicated loopback S3 instance. No development data, migrations or container configuration were applied.
14. The security guide describes staged activation, security limits and rollback.

## Delivery status

**Partially complete.** The implementation is opt-in. Use the [pilot procedure](../android-capacitor/PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md) for the current build and device instructions. It has separate server, browser and emulator evidence. A signed Play installation on physical hardware using the intended deployment is still required for release. Neither the development database nor production has been migrated.

## Implementation inventory

Paths are relative to the repository. Braces group related files in one directory.

| Area | Files created or updated |
| --- | --- |
| Backend configuration | docker-compose.yml, backend/requirements.in, backend/app/core/config.py |
| Schema | backend/app/models/{__init__,capture,evidence}.py, backend/app/schemas/{capture,evidence}.py, backend/migrations/versions/b6fc47a92061_field_capture.py |
| HTTP and verification | backend/app/api/v1/routers/evidence.py, backend/app/services/{capture_checks,capture_service,capture_upload,integrity,evidence_service}.py, backend/app/storage/image_processor.py |
| Regression and integration tests | backend/tests/{test_capture_integrity,test_field_capture,test_ai_config_and_migration,test_models_and_schema,test_evidence_storage_and_checklist}.py |
| Web and Android build | frontend/{package.json,package-lock.json,capacitor.config.ts,eslint.config.js,index.html}, frontend/public/manifest.webmanifest, frontend/scripts/android-build.mjs |
| Platform adapters | frontend/src/services/{fieldCapture,androidCapture}.ts and their .test.ts files, frontend/src/types/workPackage.ts |
| Workspace | frontend/src/features/coordination/{EvidenceChecklistPanel,HumanInspectionPanel,OnSiteCapture,CaptureSummary}.tsx and OnSiteCapture.test.tsx, CaptureSummary.test.tsx |
| Android project | frontend/android/ scaffold, wrapper, settings, Gradle configuration, app build script, manifest, resources and restricted paths |
| Native bridge | Under frontend/android/app/src/main/java/com/infrapulse/field/ the files are MainActivity.java, FieldCapturePlugin.kt, FieldCameraActivity.kt, CaptureProtocol.kt and DraftStore.kt |
| Android tests | Under frontend/android/app/src/ the tests include test/.../CaptureProtocolTest.kt and androidTest/.../{DraftTest,CameraTest,ShellTest}.kt plus the package identity assertion in ExampleInstrumentedTest |
| Documentation | [Baseline](FIELD-EVIDENCE-INTEGRITY-BASELINE.md), [architecture](FIELD-EVIDENCE-INTEGRITY-ARCHITECTURE.md), [security guide](FIELD-EVIDENCE-INTEGRITY-SECURITY-GUIDE.md), [decision](../architecture/ADR-FIELD-CAPTURE-INTEGRITY.md), [Android setup](../android-capacitor/ANDROID-CAPTURE-SETUP-AND-TESTING.md), this report and field-capture-qa/ screenshots |

## Decisions and guarantees

* **Schema.** Alembic b6fc47a92061 follows a9d4e2f7c105. The new CaptureSession model combines issuance, receipt, bounded verification lease and terminal assessment in capture_sessions. Unique challenge hash and evidence ID, linked actor, project, package and requirement, state and expiry constraints, indexes on expiry and package, and scoped runtime grants support a single atomic result. Historical Evidence rows need no backfill. Apply before deploying the new backend even when capture is disabled. The existing advisory geofence history is independent.
* **Protocol.** Under `/api/v1/projects/{project_id}/work-packages/{work_package_id}`, POST `capture-sessions` checks membership, role, assignment, contractor, active checklist, package state and usable Dynamic or Static Zone. The client receives an expiring random challenge and public policy. GET or DELETE `capture-sessions/{session_id}` checks a receipt or requests cancellation. POST `evidence` uses the existing multipart file and requirement, adding capture_envelope and optional integrity_token. A locked session pins the challenge, channel, immutable request digest including capture_id, and incoming bytes. Identical retries recover the receipt. A competing claim can receive CAPTURE_BUSY. A changed claim fails.
* **Image handling.** The server independently hashes the bounded stream before decoding. The existing normalized private image has its own digest. A cached decoded summary permits storage retry without repeating a successful Google decode. External verification runs outside the database transaction. Finalization rechecks authorization and geometry, links the original EvidenceSubmission and audits the outcome. A policy or geometry change requires a new capture.
* **Location and time.** ST_Covers and geography distance to the polygon boundary distinguish confident, uncertain and outside results. Accuracy plus margin applies on both sides. The server also evaluates sample count, precision, age, mock signal and clock consistency. The pilot defaults are three native samples, 15 m preferred, 25 m maximum, a 10 s freshness window and a 300 s challenge. The zone is identified by mode, ID and geometry digest. There is no second geometry model.
* **Application.** One React workspace chooses the provider via Capacitor runtime and plugin availability. A browser stream, fresh geolocation, optional orientation and Web Crypto produce browser-origin evidence. The Android shell loads the packaged production bundle. CameraX finalizes an app-private JPEG. Kotlin records elapsed and wall times, fused fixes and optional rotation vector, hashes the JPEG and exposes a one-use local preview. React checks the hash before sending the same bytes. Inspector summaries show provenance, device and location outcomes, age, accuracy and review reasons. The human decision and rework routes are unchanged.
* **Security limits.** The Play Standard request binds a canonical digest. The server checks package, request hash, timestamp, app recognition, optional certificates and an exact device verdict. Test verification exists only in test code and cannot qualify for native attestation. A client-supplied channel alone does not establish native origin. No device verdict proves the scene, shutter time, GPS truth or absence of manipulation. In observation mode a legacy import remains possible and lower assurance requires human judgment. Enforced policies close legacy submission paths and exclude ineligible drafts from mandatory satisfaction.
* **Offline behavior.** An online session is required before capture. Android protects pending data with Keystore-backed encryption and checks scope on recovery. Temporary plaintext is confined to camera processing in private cache with startup cleanup after interruption. Retry is foreground-only and uses the same session. Browser staging is memory-only. Expiry requires recapture. No background location, durable browser queue, new service worker, WorkManager job, automatic QA decision or change to payment logic was introduced.

## Verification record

### Backend and infrastructure

All Python commands used the repository virtual environment. Pytest ran in the isolated copy described below with `-q --tb=short --disable-warnings --show-capture=no`.

| Check | Final observed result |
| --- | --- |
| pytest across 42 standard test modules | PASS · 284 passed, one warning in 915.54 s |
| pytest test_ai_inspection_api.py and test_ai_orchestration_unit.py with synthetic configuration required by their mocks | PASS · 10 passed in 41.24 s |
| pytest test_field_capture.py and test_capture_integrity.py with the final additional cases | PASS · 37 passed in 116.29 s |
| ruff check backend | PASS |
| mypy backend/app | PASS · 175 source files |
| ruff format --check on the nine new Python model, schema, service, migration and test files | PASS |
| ruff format --check backend | FAIL · 209 would be reformatted, 41 already formatted. Broad unrelated reformatting and edits to prior migrations were excluded. |

The two new backend files passed all 37 cases in the final focused run. This repeats 31 previous cases and adds six. The combined total is **300 distinct backend tests passed**, with one warning in the standard group.

The first combined attempt had 286 passes and six failures. The isolated database role needed inherited permissions, two mocked AI modules required a separate synthetic environment, and schema assertions needed the new table. All 21 cases in the affected modules passed after correction, followed by the two full regression groups above. No provider was activated. The dedicated storage and PostGIS instances were stopped and removed after verification.

The field suites exercise HTTP membership and assignment denial, invalid scope, cancellation, expiry, changed policy, replay and duplicate races, byte mismatch, stale and approximate location, mock flags, both sides of a boundary, invalid geometry health, changed geometry, storage failure and retry, audit creation, legacy bypass prevention, Google mismatch and unavailable outcomes, and simulated decode HTTP 200, 400 and 503 responses. The invalid zone case substitutes the invalid health flag without persisting a bad polygon. The HTTP lifecycle test fills all mandatory requirements with browser captures, submits the draft, reads the inspector's assessments, denies an engineer decision and confirms that the inspector accepts the same evidence IDs. This test uses real PostGIS with a test storage adapter. Private S3 behavior is covered separately.

### Client builds and regression

* **PASS** — `npm.cmd test -- --run --maxWorkers=1 --testTimeout=60000` passed 264 of 264 tests across 52 files in 384.24 s. The longer runner timeout was confined to this command. All test files ran with their existing assertions intact. The 12 new cases cover browser and Android providers, submission controls and the inspector summary.
* Earlier runs under concurrent load failed 13 of 263 tests, then five of 49 in four selected files. A subsequent combined run failed 11 of 264. Ten were UI lookups and one was the new camera expiry test. The expiry test now exercises the scheduled window callback at the recorded deadline because advancing a simulated clock alone did not fire it. All four browser service tests passed in isolation and the complete frontend suite then passed with other builds stopped.


* **PASS** — npm run typecheck, npm run lint, npm run build and npm run android:sync from frontend. The final test-only timer adjustment was followed by another typecheck and lint pass.
* **PASS** — Gradle :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease :app:assembleDebugAndroidTest with two workers. The full release build took 13 min 58 s. The post-sync build took 32 s. The final app-debug.apk (10,568,928 bytes) and minified app-release-unsigned.apk (2,595,348 bytes) each contained all 44 files from dist-android byte for byte. The unsigned build is for validation only. The emulator run preceded the browser-only camera cleanup change. The subsequent pilot readiness checks below supersede these initial build sizes and emulator results.
* **Toolchain** — Node 24.21, npm 12.0.2, Capacitor 9.2.1, Android Studio JBR 21.0.10, Gradle 9.8.2, compile and target API 37, minimum API 26. Android SDK and emulator tooling were installed into the local SDK as needed. The temporary virtual device was removed after testing.



### Environment and scope

The backend test harness copied application, migrations, scripts, tests and manifest files into a temporary workspace. It used backend/.venv/Scripts/python.exe, explicit test routing, isolated credentials, loopback-only storage and PostgreSQL 17 with PostGIS 3.7.0. Container identity, port, database names and extension version were checked before migration. All tests used synthetic data. No development or production database was a target. The storage privacy test now uses the configured test endpoint and still requires an unauthorized response. Schema tests require the additional table and migration head.

* **PASS** — Alembic heads, disposable upgrade to b6fc47a92061, downgrade to a9d4e2f7c105, upgrade to head again, current and check. No schema drift. Round-trip operations were confined to infrapulse_migration_test.
* **PASS** — Compose configuration validation with the example settings. No development stack deployment.
* **PASS** — Browser component exercise in Chrome with simulated media, geolocation and API responses. Session start, camera, preview and discard plus inspector summary were exercised. No horizontal overflow at the three tested widths. A stale synthetic fix was rejected before a refreshed fix allowed capture. Evidence is in [390 px](field-capture-qa/field-390.png), [768 px](field-capture-qa/field-768.png) and [1440 px](field-capture-qa/field-1440.png). This was a local component harness, without a live authenticated web session.
* **PASS** — Five Android JVM tests, including four protocol tests and the generated smoke test. The protocol checks permission classification, mock availability, age bounds, path rejection, exact byte hash and nested canonical JSON against a Python-derived digest.
* **PASS** — Five Android instrumentation tests in one API 35 Google APIs x86_64 emulator run, 97.527 seconds. The [shell](field-capture-qa/android-shell.png) reached local sign-in. Tests covered identity, bridge, virtual CameraX shutter with synthetic fresh samples, interruption without a session and encrypted draft recovery with single-read preview and discard. The first camera run failed with insufficient fixes. A competing UI automation client interrupted a diagnostic run. Repeating with a sustained synthetic feed and one automation client passed. See [emulator procedure](../android-capacitor/ANDROID-CAPTURE-SETUP-AND-TESTING.md). No live Google verdict was requested.
* **NOT RUN** — Play-signed build, real token issuance and server decode, physical-device matrix, real GPS and sensor accuracy, thermal and performance trials, live backend sign-in and WebView cookie refresh, and a single uninterrupted device-to-deployed-inspector flow. Approximate and denied permission decisions have unit coverage. The full OS permission, provider-off, process-kill, low-storage, offline and multi-device matrix remains a release gate.

### Pilot readiness follow-up

* **PASS** — Frontend typecheck and lint plus 12 focused Vitest cases in four files. These cases were already included in the previous 264-test full run. The full backend and browser suites were not repeated for this Android build and documentation follow-up.

* The API's CSRF guard rejects cross-site refresh. A local WebView hosted at localhost was incompatible with a separate staging domain. Configured builds now use the local HTTPS hostname `field.<API hostname>` with third-party cookies disabled. The WebView preview handler matches this configured host. No change to server CSRF rules. A Chrome experiment with intercepted requests and a synthetic Secure, HttpOnly, SameSite=Lax marker confirmed it was withheld cross-site and sent from the new same-site origin. This does not establish deployed login or refresh.
* Additional files include frontend/scripts/android-config.cjs, android-config.test.cjs and android-pilot.mjs, frontend/package.json, frontend/scripts/android-build.mjs, frontend/capacitor.config.ts, Android app/build.gradle, MainActivity.java, ShellTest.kt and DraftTest.kt. The [pilot guide](../android-capacitor/PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md), [ADC overlay](../android-capacitor/compose.play-adc.example.yaml), device sheet, Android setup and security guide cover rollout and testing.
* **PASS** — Four Node configuration tests. A synthetic npm run android:pilot -- --check invocation produced an exact scoped origin and policy accepted by the backend Policy model. Compose configuration with the optional read-only identity overlay passed using example settings and a placeholder path. No live identities, files or services were provisioned.
* **PASS** — Android sync, debug and unsigned release APKs, unsigned release AAB, release lint, five JVM tests and test APK assembly. The attempted testReleaseUnitTest task was absent, so the pilot command uses testDebugUnitTest plus lintVitalRelease and bundleRelease. The offline artifacts contain 44 matching web assets each. Debug APK 10,568,928 bytes, unsigned release APK 2,595,356 bytes and unsigned AAB 3,840,538 bytes. These are packaging checks with an unreachable endpoint and no Cloud project number. Never submit them to Play.
* **PASS** — Six of six instrumentation cases in 97.739 s on a fresh API 35 emulator. One cold-start attempt encountered system-wide startup timeouts. A second attempt had one camera failure. All six passed together after startup with a separate synthetic location feed. The new checks include mismatched user scope, corrupt file cleanup and reading the exact synthetic preview once through the configured WebView. The emulator was shut down and removed.
* **NOT RUN** — Actual account-specific pilot build, upload signing, Google deployment, internal-track release, live verdict and physical device checks. Device tests in the sheet remain marked NOT RUN.


## Acceptance checklist

| Criterion | Evidence and disposition |
| --- | --- |
| Desktop React, mobile browser and PWA | Browser component smoke and the web regression results above. Manifest supplied. A full installed PWA, offline navigation and real field-browser matrix are unverified. No existing worker was found. |
| Eligible assigned engineer and evidence lifecycle | PASS at the HTTP boundary. Real PostGIS, authorization denials, checklist completeness, submitted IDs, human decision and audit coverage. |
| Android builds, local React and camera | Build and JVM evidence above. The API 35 emulator demonstrated local launch and CameraX with synthetic location. No claim of field accuracy or production distribution. |
| Orientation and location | Supporting rotation-vector acquisition and fallback implemented. Real sensor accuracy and OS behavior across devices remain open. Native collection uses foreground requests only. |
| Inspector and assurance | HTTP inspector read and decision plus React summary tests. Browser capture is review-required. Missing or test verdicts never become native attestation. |
| Challenge, hash, zone, replay and rejection | PASS in server integration and protocol tests, including two competing requests and PostGIS boundary cases. Invalid zone health is simulated. |
| Play Integrity | Adapter compiled and parser, transport, mismatch and unavailable tests passed. **Open** for Google-issued tokens on a recognized installation. |
| Existing behavior | Backend regression covers reservation conflicts, Dynamic and Static Zones, work-package transitions, rework and advisory AI separation. No payment code changed. Live inference, payment operations and deployment were excluded. |
| Migration and operational safety | PASS on the two named disposable targets. All real databases remain unmigrated. |
| Quality and documentation | Results and exceptions above. All five requested documents and the decision record are present. |

## Remaining release steps

### Free USB test path

The [USB exercise](../android-capacitor/FREE-USB-PHONE-TEST.md) uses com.infrapulse.field.usb, an app-scoped loopback CA, a one-time exercise setup and an ADB reverse tunnel. The normal Play build, production authentication and protected databases are unchanged. The isolated launcher, setup view, synthetic verification, infrastructure and shutdown code are in tools/usb-field-test/. Screenshots are in field-capture-qa/usb-test.png and usb-evidence.png.

* PASS — Standalone TLS test with the disposable API, actual PostGIS and private object storage. A request from an untrusted origin and a second provisioning request were denied. Engineer and inspector sign-in and refresh succeeded. Synthetic native envelopes exercised both zone modes, the outside case, retry, private storage, inspection submission and human acceptance. The assurance was NATIVE_REVIEW_REQUIRED. The certificate includes the CA signing key usage required by strict verification.
* PASS — The API 35 emulator installed the USB APK, used the reverse tunnel and reached the temporary setup screen. A simulated Android location allowed enrollment and sign-in, three work assignments loaded, and the selected assignment showed three mandatory items and opened the native capture activity.
* LIMIT — On this fresh emulator Google Play services reported startup timeouts and the USB camera attempt timed out awaiting location. No completed camera-to-server submission is claimed for this run. The USB-only timeout was increased to 60 seconds. The earlier CameraX instrumentation and separate server tests passed. Physical hardware, the actual USB authorization prompt, and live Play are unverified. This test route cannot establish Google recognition.


Use the [step-by-step Google and hardware guide](../android-capacitor/PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md). The [device sheet](../android-capacitor/FIELD-CAPTURE-DEVICE-RESULTS.csv) has 34 pending observations for two physical devices. No physical device was available to ADB during this pass.


1. Confirm com.infrapulse.field and the release identity. Provision a staging HTTPS API, apply the new migration under release controls and configure the exact WebView origin, credentialed CORS and secure refresh behavior. Build again with FIELD_API_URL. The local QA APKs use an unreachable placeholder.
2. Follow [Google setup](https://developer.android.com/google/play/integrity/setup) and the [security guide](FIELD-EVIDENCE-INTEGRITY-SECURITY-GUIDE.md). Link Play Console to the Cloud project, enable the API, configure backend-only ADC, set INTEGRITY_PROJECT_NUMBER and any signing certificate pins, and publish a signed internal-track build through the authorized release process.
3. Use a licensed Play install on representative physical devices. Verify session refresh, runtime permission changes, sensors, airplane-mode retry, restart, expiry, a real Standard request and backend decode, hash agreement, both zone modes, inspector acceptance and rework. Check provider failure and mismatched verdicts without recording sensitive request data.
4. Enable only the intended pilot project with FIELD_CAPTURE in observation mode. Review uncertainty, quota and failure rates before WARN or ENFORCE. Keep strict Android enforcement disabled until these checks pass. Disable the flag to roll back while preserving historical assessments.


