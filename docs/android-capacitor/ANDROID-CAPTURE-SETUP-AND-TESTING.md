# InfraPulse Android capture

Phase 4 — Week 4 · Shared React shell · Application ID com.infrapulse.field

For a Play release, follow the [pilot guide](PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md) and [device results sheet](FIELD-CAPTURE-DEVICE-RESULTS.csv). The pilot command validates public settings, prints the backend policy, syncs assets and produces an unsigned AAB for protected signing.

## Build

For a free local exercise on your own Android phone, follow the [USB test guide](FREE-USB-PHONE-TEST.md). This uses a separate debug package and disposable services. Google attestation stays off.


Use Node 24+, npm, Android Studio 2026.1.4 or newer, JDK 21, SDK platform 37.0, Build Tools 36.0.0 and platform-tools. The project uses matching Capacitor 9.2.1 packages, Gradle wrapper 9.8.2 and Android Gradle Plugin 9.4.1 with built-in Kotlin. Minimum Android API 26, compile/target 37. See [Capacitor support](https://capacitorjs.com/docs/main/reference/support-policy) and the [Android toolchain notes](https://capacitorjs.com/docs/updating/9-0).

From frontend in PowerShell with JAVA_HOME and ANDROID_HOME configured:

```powershell
npm.cmd ci
$env:FIELD_API_URL = 'https://your-api.example/api/v1'
npm.cmd run android:sync
Set-Location android
./gradlew.bat :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
./gradlew.bat :app:connectedDebugAndroidTest
```

Replace the example with your HTTPS endpoint. Use the android:sync script whenever the shared app changes. It builds dist-android in isolation, injects a restricted CSP and copies assets into the app. Without FIELD_API_URL the placeholder is deliberately unreachable. It supports UI smoke tests only. No server.url or remote live reload. The signed-in client uses the same HTTP stack, bearer token and credentialed refresh as the browser. Use a controlled HTTPS API hostname. Reserve the local Capacitor hostname formed by prefixing the API hostname with field. For example, https://api.staging.yourdomain.tld/api/v1 uses the exact WebView origin https://field.api.staging.yourdomain.tld. Permit this origin with credentials and authorization headers on the API alongside the existing web origin. Set secure refresh cookies with SameSite=Lax. The API rejects cross-site refresh. The WebView rejects third-party cookies. Do not serve a remote app at the reserved hostname. Verify refresh on the deployed WebView before rollout. The development Vite proxy is unavailable inside the APK.

For Play, use npm run android:pilot from the pilot guide. Confirm the permanent package ID with the release owner. Link the Cloud project and enable the API. Set the non-secret INTEGRITY_PROJECT_NUMBER Gradle property, sync the shared bundle with the approved backend URL and run :app:bundleRelease. Use the team's protected upload signing workflow and Play App Signing. Pin the Play app-signing certificate digest on the backend if required. No release key or service account is supplied. Debug and sideloaded builds cannot establish the intended Play-distributed verdict. Use a licensed internal-track install and the [security guide](../security/FIELD-EVIDENCE-INTEGRITY-SECURITY-GUIDE.md). Monitor quota before increasing traffic.

## Field test

Use an isolated project with an assigned engineer and an EVIDENCE_PENDING package. Open Evidence, expand a requirement, choose Capture on site and read the permission notice. Accept camera and precise foreground location. Only the active capture screen requests fixes. Wait for the sample count, inspect the reported uncertainty, frame the work and take the photo. Review before submission. If connectivity fails after capture, return to the same account and requirement and check the receipt. Discard expired drafts. Confirm a single stored record, normalized photo and matching assessment. Sign in separately as inspector and review evidence, geofence, freshness and assurance. Exercise both rework and acceptance under the normal inspection permissions.

## Device matrix

The recorded emulator run used API 35 Google APIs x86_64, a virtual rear camera, enabled location and a continuous series of synthetic fixes during the test. Target a disposable emulator explicitly. Replace emulator-5578 below with its local emulator identifier. Install the two debug artifacts from app/build/outputs/apk after assembling them. Start the synthetic feed in a separate terminal just before instrumentation and let it end after testing. Do not run another UI automation client concurrently.

```powershell
adb -s emulator-5578 install -r app/build/outputs/apk/debug/app-debug.apk
adb -s emulator-5578 install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
1..180 | ForEach-Object {
  $lon = if ($_ % 2 -eq 0) { "0.005" } else { "0.005001" }
  adb -s emulator-5578 emu geo fix $lon 0.005 10 9
  Start-Sleep -Milliseconds 750
}
```

```powershell
adb -s emulator-5578 shell am instrument -w -r com.infrapulse.field.test/androidx.test.runner.AndroidJUnitRunner
```

Wait for Play services to finish startup even after Android reports boot completion. The camera test needs several distinct fresh fixes. Allow for cold camera startup on slower hosts. Run the connected Gradle task only on an isolated emulator host. For the manual field matrix use real devices, unsimulated GPS and authorized test accounts.


* API 26–30 with Google Play services: expect mock status unavailable. Test missing rotation sensor and denial.
* API 31+ with Google Play services: test precise and approximate grants, one-time access, settings revocation, mock location, GPS disabled, poor reception, stale fix, timeout and cancellation. Test camera rotation, backgrounding, interruption, storage exhaustion, process restart and expiry.
* On a disposable emulator use a virtual rear camera and simulated location. Run instrumentation against that emulator only. Simulated GPS and a virtual scene cannot establish field reliability.
* On at least two physical devices use real representative indoor, outdoor and boundary positions. Repeat on Dynamic and Static Zones. Record performance, thermal impact, network interruption, Play request-hash match and verified verdicts without logging tokens or coordinates.

For capture failures check the session time, camera permission, location services, Google Play services, accuracy and network. There is no last-known location or gallery fallback on the native path. For UNAVAILABLE check Cloud linkage, API availability, application credentials and quota. For app mismatches check distribution channel and signing identity. A failed check requires a new eligible capture or an authorized rollback, never an override in the WebView.

References include [CameraX](https://developer.android.com/media/camera/camerax/take-photo), [foreground location](https://developer.android.com/develop/sensors-and-location/location/permissions/runtime), [Keystore](https://developer.android.com/privacy-and-security/keystore) and [Standard Integrity](https://developer.android.com/google/play/integrity/standard).
