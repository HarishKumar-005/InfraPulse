# InfraPulse field evidence and Android testing report

Phase 4 — Week 4 · 27 December 2026

**Quick links** [Start USB Test](../../tools/usb-field-test/Start%20USB%20Test.cmd) · [Stop USB Test](../../tools/usb-field-test/Stop%20USB%20Test.cmd) · [Device results sheet](FIELD-CAPTURE-DEVICE-RESULTS.csv)

## 1. What is ready today?

*Start here*

> Start with the free USB test. You need one Android phone, a USB data cable, this laptop and a new temporary passphrase. You can leave Google Play registration for later.


### What changed in InfraPulse

A field engineer can open an assigned job, take a new photo and send it with location, timing and device information. The server checks whether the photo matches the capture request and how confidently the phone was inside the work area. A Quality Inspector sees the results and makes the decision.

### Why these checks matter

Imagine a road repair near the edge of a work zone. A phone reports that it is five metres inside, but its location could be off by twenty metres. InfraPulse can flag that uncertainty for review. A photo outside the area, a late upload and a weak location reading are different problems.

### What you need to create


| For the free test | What to do |
|---|---|
| InfraPulse accounts | Choose one new 10–64 character passphrase on the phone. The test creates two temporary accounts with different roles. Use the same phrase for both. |
| Google or hosting credentials | None to create. No Play developer registration, Cloud project, API key, hosting account or phone certificate installation. |
| Jobs and work zones | The test creates three practice assignments around or away from your starting point. You do not need to draw a map or enter coordinates. |



### Where the work stands

The software and local test environment are built. Automated checks passed across the server, web app and Android components. A complete physical phone upload, real Google verification and deployment remain open. The regular feature is disabled by default.

**Reading order** — Sections 2–3 cover implementation, section 4 covers results, sections 5–6 walk you through the phone test, and section 7 covers optional Google setup.

## 2. From an assigned job to a photo

*Implementation · phases 0–7*

The numbered phases follow the original field evidence plan. They all belong to the project’s Phase 4, Week 4 integration work.

### 0 — Inspect the existing system

I traced how projects, assignments, work areas, photo requirements and inspector decisions fit together. I checked the Android build tools and identified where new checks could fit without replacing the existing application.

### 1 — Agree on what counts as evidence

I documented what the phone must send, what the server must check and what the inspector should see. A normal upload, a browser photo and an Android capture have different levels of assurance. Claiming to be an Android app is insufficient for Google verification.

### 2 — Give each capture a short-lived permission

The server checks the engineer’s active role, contractor, assignment, job status, required item and zone. It issues a unique five-minute request tied to that work. A new database record tracks cancellation, expiry and the final receipt. Existing evidence stays readable.

### 3 — Check the photo that arrived

The phone and server calculate a digital fingerprint called SHA-256. If the submitted bytes change, the fingerprints disagree. The server limits file size and separately fingerprints the processed image kept in private storage. A matching fingerprint alone cannot prove what the camera saw.

### 4 — Measure distance and uncertainty

The server uses the assigned fixed or dynamic boundary. It considers which side the phone is on, distance to the edge and reported accuracy. A reading close to either side can be uncertain. Location age, sample count and mock-location signals also matter.

### 5 — Share the same screens

The existing React interface chooses browser or Android capture. Browser camera evidence remains visibly identified. Existing uploads can remain available under observation rules.

### 6 — Package the app for Android

I used Capacitor to put the shared interface inside an Android app and connect it to phone features. I prepared Android build and test tooling. Minimum supported Android version is 8.0.

### 7 — Connect the camera and sensors

The Kotlin component uses CameraX for a fresh photo, collects location samples and records orientation when available. It creates a private image and a one-use preview. The app checks the fingerprint again before sending.

## 3. From the shutter to inspection

*Implementation · phases 8–14*


### 8 — Connect Google Play Integrity

I added the Android Standard API request and server-side verification. The request includes a fingerprint of this capture. The server checks the app identity, request match, timing, recognition, device result and configured signing certificate. Simulated replies tested these rules. A real Google response is still pending.

### 9 — Check when the capture happened

The phone records clock time and elapsed time. The server checks for stale location samples, inconsistent timing and expired sessions. This helps identify suspicious timing without treating the phone clock as unquestionable.

### 10 — Recover from interruptions

Start online. Android encrypts pending captures with a key protected by the phone. It checks the signed-in user and job before recovery. A retry of the same upload can return the existing receipt without creating another evidence item. Retry while the app is open. If the session expires, take a new photo. Browser drafts stay in memory only.

### 11 — Give both roles the information they need

The engineer starts a capture from the required checklist item, reviews the photo and submits it. The inspector sees the capture source, location result, accuracy, age, device result and review reasons. Only the inspector makes the acceptance or rework decision. AI remains advisory.

### 12 — Limit access and protect data

The server checks access again before finishing. Changed assignments, policies or boundaries can invalidate an old request. Images stay in private storage. The database records references, fingerprints and assessments. Audit entries record actions. No continuous worker tracking was added.

### 13 — Test success and failure

I tested permissions, altered submissions, repeat requests, location boundaries, expiry, errors and inspector decisions. I also built an isolated USB exercise so you can test from this laptop without a public server. section 4 explains what these tests establish.

### 14 — Plan a gradual rollout

**Observe** records results for review. **Warn** surfaces problems before stricter rules. **Enforce** blocks evidence that fails the configured requirements and closes older upload routes for those requirements. Keep the pilot in Observe while collecting real results.
> Even a successful Google check cannot prove that a scene is genuine, that the GPS reading is exact or that the repair meets quality standards.


## 4. What actually passed?

*Verification record*

These are recorded implementation runs. The counts describe different kinds of checks. They do not represent completed field trials.

| Area | Recorded result |
|---|---|
| Server | 300 distinct tests passed across runs, including 37 focused capture cases. One warning in the standard group. Repeat runs are counted once. |
| Database | Upgrade, reversal, re-upgrade and schema check passed on a disposable database. The new revision is b6fc47a92061 after a9d4e2f7c105. No migration applied to your regular databases. |
| Web interface | 264 tests passed across 52 files in the final full run. Earlier runs had timing failures under load. Type checks, lint and build passed. |
| Android | Five local Android tests and six emulator tests passed. These included a virtual camera shutter with simulated location and protected draft recovery. Debug builds, unsigned release packaging and release lint passed. |
| Pilot setup | Four configuration tests passed using example inputs. They check settings and build preparation. They cannot establish Google account access. |
| Code quality | Server lint and type checking passed. The full formatting check failed with 209 files needing formatting. I left unrelated files unchanged. |



### What worked in the free USB rehearsal

The isolated server test used secure connections, a real temporary map database and private file storage. Synthetic submissions exercised three assignments, sign-in renewal, repeat upload handling and inspector acceptance. The USB test app was built and its signature checked.

On the emulator, setup, sign-in, the task list, checklist and native camera opened. Google Play services stalled while obtaining location. That attempt timed out before a camera photo reached the server. I increased the USB location wait from 25 to 60 seconds. The change still needs a phone test.
> Open checks include a real phone photo reaching the inspector, actual GPS and sensor behavior, interrupted uploads, multiple devices, a Play-installed build and a genuine Google verdict. No production rollout has occurred.


## 5. Connect your phone

*Free test · part 1*

> At 9:44 am IST on 27 December 2026 the helper was waiting for one authorized USB phone. That waiting window ends around 12:38 pm IST the same day. The steps below also work later.


### On the laptop

1. Keep Docker Desktop running, the laptop awake and all other Android phones disconnected. Use a trusted laptop and a data cable.
1. If the helper is already waiting, go straight to your phone. Otherwise open **tools → usb-field-test** inside InfraPulse and double-click **Start USB Test.cmd**. Keep the window open. Wait for “Ready. Waiting for one authorized USB phone.”
1. Only run one session. The helper waits up to three hours for the phone. After launch you have two hours for the exercise. Each new session starts fresh.


### On the Android phone

1. Use Android 8 or newer with Google Play services. Turn on Location and automatic date and time. Pick a safe spot with good satellite reception. Keep the cable attached throughout.
1. Open **Settings → About phone → Build number**. On Samsung, look under Software information. Tap Build number seven times. Unlock when asked. Skip this if Developer options is already available.
1. Open **Settings → System → Developer options** or search Settings for Developer options. Enable **USB debugging**.
1. Connect the unlocked phone. Choose File transfer if it only charges. Approve **Allow USB debugging** only for this computer. One-time approval is enough.
1. Confirm installation of **InfraPulse USB Test** if prompted. Leave Play Protect enabled. The laptop installs the test app, prepares a temporary server and opens the app. This can take several minutes.
1. On **Test field capture**, enter a new disposable 10–64 character passphrase. Tap **Place test zone and start**. Grant **Precise location → While using the app**. You should see three assignments.


### What stays separate

The test app uses com.infrapulse.field.usb. It can coexist with the regular app. The laptop provides a private connection over the cable. Setup uses a rounded location to place the practice zone. Evidence can contain precise coordinates. Use only harmless scenes and a location you are comfortable testing.

## 6. Prove the whole workflow

*Free test · part 2*


### First run as Field Engineer

1. Open **My Tasks → 01 · Nearby → Upload Evidence**. On the Evidence tab, find the first mandatory item.
1. Choose **Capture on site → Start capture session**. Avoid the older Take Photo and Upload Existing Photo buttons for this exercise.
1. Allow camera access. Wait for three fresh location readings. Aim for ±15 m or better. The pilot uses a 25 m maximum accuracy radius for a confident result and a 10-second limit on reading age.
1. Photograph a harmless object. Tap **Take photo**, review the image and choose **Submit evidence**. Confirm the item updates. Repeat for all three mandatory items, then submit the package for inspection.


### Switch to Quality Inspector

Sign out. Choose **Quality Inspector** and enter the same temporary phrase. Open the submitted package. Check that the photos match, the source is Android native and the location assessment is visible. Choose acceptance for the first practice job. Try rework on a second submitted job and check the engineer sees it returned.

| Practice job | Expected result from the same spot |
|---|---|
| 01 · Nearby | Inside the dynamic area with good readings. |
| 02 · Static zone | Inside a fixed area near your starting position. |
| 03 · Outside zone | Outside a boundary about 2.8 km north. Stay where you are. Observe mode can allow upload with a flag. |


**“Review required” and “Not evaluated” are expected for device verification.** A successful USB test means the inspector can review the submitted photos and the engineer sees the decision. Record the result before stopping.

### If something fails

No prompt? Check the cable, USB mode, Windows manufacturer driver and phone unlock. GPS timeout? Check precise permission, move to better reception and retry. Interrupted upload? Check the receipt first. Retake expired captures. If the cable disconnects, stop and restart the exercise with fresh data.

### Finish safely

Double-click **Stop USB Test.cmd** before unplugging. Wait for shutdown, then unplug, disable USB debugging and optionally uninstall only InfraPulse USB Test. Normal shutdown removes the temporary database and uploaded photos. Local build files can remain. A crash may interrupt cleanup.

## 7. Optional Google Play setup for real device verification

**Skip this entire section for USB testing.** This is the later pilot for a Google-recognized installation. I have not registered an account, paid a fee, created live credentials or published an app.

### What the account owner needs to do

1. Use your team's existing [Play Console](https://play.google.com/console) account if available. Otherwise register and complete identity verification when ready. Google lists a [one-time US$25 developer registration fee](https://support.google.com/googleplay/android-developer/answer/6112435?hl=en).
2. Select or create InfraPulse. Confirm ownership of the permanent package `com.infrapulse.field` before uploading. Enable Play App Signing. Never upload the USB test package.
3. In [Google Cloud](https://console.cloud.google.com/), select or create a project. Enable [Play Integrity API](https://console.cloud.google.com/apis/library/playintegrity.googleapis.com). Copy the numeric project number. In Play Console open **Protected with Play → Play Integrity API → Get started → Link Cloud project**. Select that same project. [Google setup guide](https://developer.android.com/google/play/integrity/setup)
4. In Cloud Console open **IAM & Admin → Service Accounts → Create service account**. Create a dedicated backend identity such as `infrapulse-play-verifier`. Attach it to the hosted API or use Workload Identity Federation for external hosting. The server uses Application Default Credentials to authenticate to Google. Keep identity files outside the project and phone. For Docker, use the [read-only configuration example](compose.play-adc.example.yaml) with the required identity sources.
5. For a new app create an upload key in Android Studio under **Build → Generate Signed Bundle/APK → Android App Bundle → Create new**. For an existing app use its registered upload key. Back up the keystore and passwords in a secure vault. Never send private keys or passwords in chat. The upload key signs the bundle you submit. Google uses the separate app signing key to sign the app delivered to phones.

### What the deployment team needs to do

1. Prepare a separate staging API reachable over trusted HTTPS, private storage and a staging database. Apply the migration from section 4 there before starting the new backend. Set up an active project, contractor, assigned engineer and separate inspector accounts. Prepare jobs awaiting evidence in both fixed and dynamic zones.
2. Open PowerShell in the frontend folder. Replace these example values with your public settings. Use an unused positive version number for each upload.

```powershell
$env:FIELD_API_URL = 'https://api.staging.yourdomain.tld/api/v1'
$env:INTEGRITY_PROJECT_NUMBER = 'REPLACE_WITH_NUMERIC_CLOUD_PROJECT_NUMBER'
$env:FIELD_PROJECT_ID = 'REPLACE_WITH_INFRAPULSE_PROJECT_UUID'
$env:FIELD_VERSION_CODE = '1'
npm.cmd run android:pilot -- --check
```

3. Apply the printed FIELD_CAPTURE settings to the staging backend in OBSERVE mode. Add the exact printed app origin to CORS_ORIGINS alongside the web origin. Keep secure cookies and cross-site request protection enabled. When available, use FIELD_CERT_SHA256 for the Play **app signing** certificate fingerprint and repeat the check. The command validates syntax only.
4. Run `npm.cmd run android:pilot` in the same window. Sign the resulting `android/app/build/outputs/bundle/release/app-release.aab` using the registered upload key and jarsigner. Follow the [exact signing and verification commands](PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md). Earlier offline builds have an unreachable endpoint.
5. In Play Console create an internal testing release, upload the signed bundle, add tester Google accounts and roll out to those testers. Share the opt-in link with the authorized testers. On a certified phone use the invited Google account, opt in and install through Google Play.
6. Repeat the engineer and inspector workflow using separate staging accounts. Confirm the backend received a real Google verdict, matched the package, request fingerprint, timing and device result, and recorded no simulated response. Check session renewal, permission denial, poor GPS, airplane-mode retry after starting online, app restart, expiry, outside-zone behavior and rework. Repeat on representative devices.
7. Record only device aliases, Android versions, accuracy ranges, timings and outcomes in the [results sheet](FIELD-CAPTURE-DEVICE-RESULTS.csv). Exclude photos, precise coordinates, credentials, tokens and personal identifiers. Keep enforcement off until real results are repeatable. Move through Warn before testing Enforce in staging. Disable FIELD_CAPTURE to roll back while preserving historical records.

### Supporting records

- [Implementation and test evidence](../security/FIELD-EVIDENCE-INTEGRITY-IMPLEMENTATION-REPORT.md)
- [Original implementation plan](INFROPULSE-GEOFENCED-FIELD-EVIDENCE-INTEGRITY-IMPLEMENTATION-PLAN.md)
- [Free USB troubleshooting](FREE-USB-PHONE-TEST.md) and [Android physical device instructions](https://developer.android.com/studio/run/device)
- [Google Play pilot and release checks](PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md)
