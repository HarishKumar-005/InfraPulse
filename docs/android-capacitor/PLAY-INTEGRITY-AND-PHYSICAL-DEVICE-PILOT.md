# InfraPulse · Google Play Integrity and physical-device pilot

Phase 4 — Week 4 · Android application ID `com.infrapulse.field`

The release check needs one real Google verdict on a Play-installed build, a real field capture on each representative device and an independent inspector decision. A successful local build or a simulated verdict cannot satisfy it. Keep enforcement off until these checks pass.

## 1. Get the four public inputs

| Input | Where to get it |
| --- | --- |
| FIELD_API_URL | Your deployed staging API, for example `https://api.staging.yourdomain.tld/api/v1`. Use a domain you control and a trusted certificate. Both phones must reach it. |
| INTEGRITY_PROJECT_NUMBER | Numeric project **number** in [Google Cloud project settings](https://console.cloud.google.com/iam-admin/settings). The project ID string and app ID are different values. |
| FIELD_PROJECT_ID | One staging InfraPulse project UUID, from the project URL after /projects/. Restrict the pilot to this project. |
| FIELD_VERSION_CODE | A positive unused Android integer. Use 1 for the first upload if available and increase on every further upload. |

The optional FIELD_CERT_SHA256 is the public SHA-256 fingerprint of the **Play app signing certificate**. Copy it from Play Console after enrollment. The separate upload certificate signs the bundle sent to Play. An upload fingerprint in the backend allowlist will cause a mismatch on the Play-delivered APK.

## 2. Set up Google once

1. Use the team's existing [Play Console](https://play.google.com/console) account where possible. If there is no account, the owner must register and complete Google's verification. Google lists a [one-time US$25 registration fee](https://support.google.com/googleplay/android-developer/answer/6112435?hl=en). No account or paid service was created here.
2. Select the existing app for `com.infrapulse.field` or create a new app named InfraPulse. Confirm ownership and the permanent application ID before the first upload. If the package belongs to another app, resolve the identity first. Enable **Play App Signing** during release setup. Retain the existing upload key for an existing app.
3. In [Cloud Console](https://console.cloud.google.com/) create or select the dedicated project. Under **APIs & Services → Library** enable [Play Integrity API](https://console.cloud.google.com/apis/library/playintegrity.googleapis.com). Copy its numeric project number. In Play Console open **Protected with Play → Play Integrity API → Get started → Link Cloud project** and select this same Cloud project. Check its quota and reporting. See [Google setup](https://developer.android.com/google/play/integrity/setup).
4. In that Cloud project open **IAM & Admin → Service Accounts → Create service account**. Use a dedicated backend identity such as infrapulse-play-verifier. Attach this identity to the API workload on Google Cloud. For external hosting, configure Workload Identity Federation with service account impersonation. Bind only the intended workload. No project-wide Owner or Editor grant is needed for this guide. See [service account creation](https://docs.cloud.google.com/iam/docs/service-accounts-create) and [Application Default Credentials](https://cloud.google.com/docs/authentication/application-default-credentials).
5. For an external Docker backend, mount the approved ADC configuration and its required identity sources read-only into the **backend** container. Set GOOGLE_APPLICATION_CREDENTIALS inside that container to the mounted path. The base Compose file does not forward this variable or mount identity files. Use a deployment override or the platform's attached service identity. A host login alone does not provision the container. Never include this file in the app, repository or frontend, or send it to chat. Do not log headers or request bodies.
6. Permit backend HTTPS access to Google authentication endpoints and playintegrity.googleapis.com. The verifier requests the playintegrity scope, calls decodeIntegrityToken and compares the canonical digest with requestHash. Standard requests are implemented already. There is no separate API key to put into React. See [Google's Standard integration](https://developer.android.com/google/play/integrity/standard).

If the console needs a first bundle before it exposes all controls, create the app and Cloud project, build and upload the signed bundle below as a draft, then finish linking before rollout.

## 3. Run the configuration check on this Windows machine

In PowerShell from the repository root, replace the example strings with the four real public values. Only use an API hostname for which you control the parent site. Avoid IP addresses, shared public-suffix domains and arbitrary temporary tunnel hosts.

```powershell
Set-Location frontend
$env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr'
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:FIELD_API_URL = 'https://api.staging.yourdomain.tld/api/v1'
$env:INTEGRITY_PROJECT_NUMBER = 'REPLACE_WITH_CLOUD_NUMBER'
$env:FIELD_PROJECT_ID = 'REPLACE_WITH_INFRAPULSE_PROJECT_UUID'
$env:FIELD_VERSION_CODE = '1'
npm.cmd run android:pilot -- --check
```

The command checks syntax locally, prints the required WebView origin and emits the project-specific FIELD_CAPTURE JSON. It does not query your accounts or validate DNS, ownership or deployment. Once the Play signing fingerprint is known, set `$env:FIELD_CERT_SHA256` to its colon-separated hex digest and rerun the check. The command converts it to a base64url certificate pin. Changing pins is server-side only. When changing a rollout policy, give the JSON a new version and finish or discard pending captures before switching.

## 4. Prepare staging

**Optional Compose identity configuration.** Skip this when the service has an attached Google identity. For a file-based ADC configuration use the [staging overlay](compose.play-adc.example.yaml). Set FIELD_ADC_PATH to its absolute path on the Docker host outside the workspace. Have the staging deploy process include the overlay after the main Compose file and preserve any provider-specific identity mounts. The overlay maps the file read-only and sets the in-container ADC path. For example, from the repository root in a provisioned staging environment, validate the merged configuration without printing it.

```powershell
docker compose -f docker-compose.yml -f docs/android-capacitor/compose.play-adc.example.yaml config --quiet
```

This syntax check does not deploy the API or test the identity. The real Standard verdict below is the final check.


* Provision an isolated staging deployment. Have the authorized release process apply the additive migration b6fc47a92061 after a9d4e2f7c105 and verify the head before starting this backend. The development and production databases were left untouched. Verify private evidence storage and use non-sensitive sample work.
* Supply the printed JSON as a single **FIELD_CAPTURE** backend environment value. The command sets google true and both enforcement modes to OBSERVE. Do not use the example UUID or an empty project list. Set AUTH_REFRESH_COOKIE_SECURE=true, AUTH_REFRESH_COOKIE_SAMESITE=lax and keep AUTH_REFRESH_COOKIE_PATH=/api/v1/auth. Keep FRONTEND_BASE_URL set to your web app origin.
* Add the **exact** printed origin to CORS_ORIGINS alongside the existing trusted web origin, comma separated, without trailing slashes. Example with the API above, `https://app.staging.yourdomain.tld,https://field.api.staging.yourdomain.tld`. Reserve the field subdomain for the local Capacitor bundle. Do not host remote content there or point that hostname at an untrusted service. It needs no web server or DNS record. The API hostname itself needs public or device-trusted HTTPS. Preserve Origin and Sec-Fetch-Site headers at the proxy.
* The local WebView and API have separate origins under one HTTPS site. The server rejects cross-site refreshes even with allowed CORS. Do not disable CSRF protections. Allow credentialed preflight and Authorization, Content-Type and X-Request-ID. Check refresh and logout on each phone. Apply the configuration to the actual API process and restart it through normal staging controls.
* Create a pilot assignment via normal project workflows. Use an active project with a contractor, assigned Field Engineer and distinct Quality Inspector. Supply eligible EVIDENCE_PENDING work packages with mandatory evidence, one Dynamic Zone and one Static Zone. Use a safe authorized location with room well inside and outside each zone.

## 5. Build, sign and distribute

From the same frontend PowerShell window run the following after checking the values above.

```powershell
npm.cmd run android:pilot
if ($LASTEXITCODE -ne 0) { throw 'Pilot build failed' }
$bundle = 'android\app\build\outputs\bundle\release\app-release.aab'
```

This builds local React assets, syncs Capacitor, checks package and origin configuration, runs the Android JVM tests and release lint checks and builds the unsigned bundle with the numeric project number and version. The earlier offline QA builds target an unreachable domain. Do not upload those artifacts.

For a new upload key use Android Studio **Build → Generate Signed Bundle/APK → Android App Bundle → Create new**. Keep the keystore and recovery information outside the workspace and back them up in the team's approved vault. For an existing package use its registered upload key. Sign the exact bundle from the command above with JDK jarsigner. A separate Android Studio rebuild can lose the command-line Gradle properties. Enter passwords interactively only. See [Android signing](https://developer.android.com/studio/publish/app-signing) and [command-line bundle signing](https://developer.android.com/build/building-cmdline).

```powershell
$store = Read-Host 'Full path to your protected upload keystore'
$keyAlias = Read-Host 'Upload key alias'
$signed = Join-Path $env:USERPROFILE "InfraPulse-pilot-$env:FIELD_VERSION_CODE.aab"
if (Test-Path -LiteralPath $signed) { throw 'Choose a fresh output path' }
& "$env:JAVA_HOME\bin\jarsigner.exe" -keystore $store -signedjar $signed $bundle $keyAlias
if ($LASTEXITCODE -ne 0) { throw 'Signing failed' }
& "$env:JAVA_HOME\bin\jarsigner.exe" -verify $signed
```

Confirm the output says the JAR is verified. Resolve unexpected warnings before upload. In Play Console open **Test and release → Testing → Internal testing**. On **Testers**, add the Google accounts used by the phones, select the list and save. Create an internal release, upload the signed AAB, check the package and version code, complete Play App Signing and any required declarations, review and roll out to the internal track only. Share its opt-in link with the approved testers. Availability can take several hours. See [internal testing](https://support.google.com/googleplay/android-developer/answer/9845334?hl=en).

Install via the link using the enrolled account in the Play Store. Use a separate test profile or device if a differently signed debug app already occupies the package. Removing an existing installation loses local drafts. USB debugging and Android Studio are unnecessary for this Play test. Remove any Play Integrity response overrides from the account used for real verification. Simulated responses carry a [testing marker](https://developer.android.com/google/play/integrity/additional-tools) and InfraPulse reports TEST_RESPONSE.

## 6. Field checks and release criteria

Use two Play Protect certified devices if available. Prefer different manufacturers and Android versions, including API 31 or later. Update Play Store, Google Play services and Android System WebView. Enable automatic date and time, location and a working data connection. Disable mock location for the positive run. Use authorized, stationary test positions away from traffic and active hazards. Photograph only approved test scenes.

### First successful capture

1. Sign in as the assigned Field Engineer in the Play-installed app. Navigate to the pilot project, open an eligible work package, select Evidence and expand a mandatory requirement. Choose **Capture on site → Start capture session**.
2. Grant camera and precise location while using the app. Wait for three fresh samples. Aim for accuracy of 15 m or better with the entire reported accuracy radius inside the zone. The default maximum is 25 m and the final fix must be at most 10 s old. The default session lasts five minutes.
3. Tap **Take photo**. Check the preview and reported accuracy. Tap **Submit evidence**. Expect one stored photo, “Android native · native attested”, “Location verified against assigned zone” and “Device integrity meets device integrity”. Orientation may be unavailable if the sensor is absent. Confirm the photo still loads after closing and reopening the app.
4. On the server confirm the corresponding assessment has channel NATIVE_ANDROID, assurance NATIVE_ATTESTED, location_result WITHIN_ZONE_CONFIDENT, device MEETS_DEVICE_INTEGRITY and review_required false. An authorized operator can confirm the persisted summary has provider GOOGLE_STANDARD and app PLAY_RECOGNIZED. Do not copy database rows, coordinates, challenges, tokens or photo data. See [Google verdicts](https://developer.android.com/google/play/integrity/verdicts).
5. Complete the other mandatory items and submit for inspection. On a separate authorized inspector account, confirm the same photo count and assessment, then request rework. Reopen as the engineer, provide fresh evidence, resubmit and have the inspector accept. Confirm previous submission history survives. Repeat on the other zone mode and second phone. Confirm a Field Engineer cannot decide acceptance.
6. Leave the session idle past the access token lifetime, then reopen evidence. A refresh should succeed without another login while the refresh session is valid. Sign out and confirm the session cannot reopen. Repeat after an app restart.

### Negative and recovery cases

| Check | Expected result |
| --- | --- |
| Deny camera, deny location, switch off location, then restore access | Recovery guidance or cancellation, no verified upload. A new session works after restoring access. |
| Android approximate-only grant, weak GPS or poor reception | Low accuracy, timeout or review. An approximate reading cannot qualify as confident native evidence. |
| Stand near either side of the boundary, then well outside | BOUNDARY_UNCERTAIN when uncertainty overlaps the edge. OUTSIDE_ZONE when fully outside. Observe mode can store for review. |
| Leave the camera open beyond fix freshness | Fresh samples are requested again or the reading is flagged stale. |
| Background or rotate the phone during capture | Correct image orientation or a recoverable interruption. No orphaned visible photo or background tracking. |
| With a pending preview, disconnect networking, attempt upload, close and restart the app, reconnect before expiry | Open the same account and requirement. Check receipt first, retry only if unconfirmed. One stored evidence item. A different account cannot restore the draft. |
| Wait until expiry before retrying an unsubmitted capture | The draft expires or requires recapture. There is no challenge extension. |
| Use a Google console test response on a separate controlled test account | No positive production assurance. Record TEST_RESPONSE or explicit rejection, then remove the override. |
| Use a browser for the same project | Browser-origin review, no native attestation. On a separate staging enforcement trial legacy and browser bypasses must fail. |
| Revoke assignment or change zone after issuing a session | Access denied or new capture required. |
| Controlled low storage, interruption, missing sensor, low battery, repeated captures | Record failures, heat, capture latency and recovery. Avoid deliberately exhausting storage on a personal device. |

Record non-sensitive results in the [field test sheet](FIELD-CAPTURE-DEVICE-RESULTS.csv). Use aliases such as Device A. Record the app version, Android major version, zone mode, approximate accuracy band, outcomes and timing. Leave unknowns unverified. Exclude identifiers, sign-in information, photos and precise locations.

## 7. Troubleshooting and final decision

| Symptom | First checks |
| --- | --- |
| No capture button | FIELD_CAPTURE loaded by the API, exact project UUID, active assignment, EVIDENCE_PENDING and applicable requirement. |
| Sign-in or upload unavailable | API HTTPS path, device trust, proxy body limit and preflight. A placeholder shell cannot sign in. |
| Refresh rejected | Exact printed WebView origin in CORS, same-site request, no cross-site redirects, secure cookie path and proxy headers. Never bypass CSRF. |
| NOT_EVALUATED | Google flag, project number embedded during build, Play services and connectivity. Start a new capture after correcting configuration. |
| UNAVAILABLE | API enablement, linked Cloud project, ADC inside the API workload, quota and outbound network. |
| Integrity app, package or certificate mismatch | Matching Play package, distribution track and app signing fingerprint. Recheck pin encoding and key rotation. |
| INCONCLUSIVE or review | Check Play recognition, certified device, device verdict, location quality and review reasons. A successful upload alone is insufficient. |
| TEST_RESPONSE | Remove console response overrides or switch to an unmodified tester account. |
| Digest mismatch or stale token | Stop rollout. Check release version, system time, canonical format and exact uploaded bytes using synthetic test vectors. Recapture instead of overriding a failure. |

Keep the pilot in OBSERVE until real verification is repeatable. Next use WARN and monitor failure rates. Test strict enforcement only in the isolated staging project with a new policy version and no pending drafts. Keep google true, set android_required true and both geofence and attestation to ENFORCE. Confirm missing integrity, outside and uncertain locations fail. For rollback set FIELD_CAPTURE to `{"enabled":false}` through normal deployment controls. Preserve all migration and audit history. Real GPS and scene authenticity remain human review concerns.
