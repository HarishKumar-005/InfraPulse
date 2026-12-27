# InfraPulse — Geofenced Field Evidence Integrity & Verified Mobile Capture

**Implementation blueprint and Antigravity execution brief**  
**Prepared:** 26 December 2026  
**Target:** Existing InfraPulse repository  
**Architecture decision:** React PWA + Capacitor Android shell + custom Kotlin capture plugin + existing FastAPI/PostGIS/SeaweedFS backend  
**Scope:** Complete the field evidence integrity capability from repository audit through implementation, testing, rollout, and documentation.

> **Execution instruction:** Use this document as the source of truth for this workstream. Inspect the repository before changing anything. Adapt names, routes, models, and code structure to the actual implementation. Implement the feature in controlled phases, verify each phase, and produce the final report. Do not replace existing working workflows or claim security guarantees that the implementation cannot prove.

---

# 0. Executive decision

## 0.1 The chosen architecture

InfraPulse will retain one shared React application and add native Android capture capabilities through Capacitor and a custom Kotlin plugin.

- **Web application / PWA:** Existing React application remains the shared product interface for project administration, Coordination Hub, Work Package Workspace, inspection, and lower-assurance browser access.
- **Android application shell:** Capacitor hosts the same built React application locally in an Android WebView. Do not build a second native frontend.
- **Native capture module:** A narrow Kotlin Capacitor plugin owns native CameraX capture, fresh Android location acquisition, Android sensor snapshots, and Play Integrity token requests.
- **Backend:** Existing FastAPI, PostgreSQL/PostGIS, SQLAlchemy/GeoAlchemy2, SeaweedFS, evidence lifecycle, and audit infrastructure remain the system of record.
- **Verification authority:** The backend—not React, the Android client, or a client-provided status—makes the final capture-integrity and geofence decision.

The target is **PWA-first product architecture with Android-native high-assurance capture**, not PWA-only and not a separately maintained full native Android application.

## 0.2 Why this decision was made

A browser PWA can collect location, request high-accuracy positioning, use camera streams, read some orientation signals, and support offline application-shell behaviour. However, browser geolocation does not guarantee that coordinates represent the device's actual location; `enableHighAccuracy` is a request hint, not a guarantee. Browser camera access does not prove that a stream came from a physical camera. Browser JavaScript cannot directly invoke the native Android Play Integrity SDK.

Capacitor provides a native Android runtime and a bridge between JavaScript and Java/Kotlin. This allows InfraPulse to reuse React and add only the native functions that need platform-level APIs.

## 0.3 What the system may and may not claim

The feature must improve evidence provenance and detect common integrity risks. It must not claim that GPS spoofing, camera substitution, rooted-device manipulation, or image fraud are impossible.

Use accurate product language:

- **Allowed:** “Native capture path”, “device/app integrity signal”, “location confidence check”, “capture freshness check”, “server-verified evidence integrity”, “location verified against assigned work zone”.
- **Not allowed:** “GPS cannot be spoofed”, “fraud-proof photograph”, “100% authentic location”, “device-attested camera shutter time”, or “impossible to manipulate”.

Play Integrity assesses app/device/environment signals. It does not prove that GPS coordinates are genuine or that an image depicts the claimed work. Android mock-location detection is a signal, not complete spoof detection. A monotonic clock improves time ordering but does not independently prove the instant a camera sensor exposed an image.

## 0.4 Non-goals

This workstream must not:

1. Rebuild the whole InfraPulse frontend as native Android.
2. Replace the existing Work Package lifecycle.
3. Redesign reservation or conflict-detection business rules.
4. Introduce the previously discussed coexisting-work-zone redesign.
5. Replace Dynamic Zone or Static Zone functionality.
6. Turn AI findings into automatic human acceptance decisions.
7. Modify payment, escrow, or settlement functionality.
8. Add continuous/background location tracking unrelated to an active capture session.
9. Introduce paid OCR, paid GIS, or paid observability services.
10. Claim that Play Integrity alone proves GPS or photograph authenticity.

---

# 1. Product and repository context

## 1.1 InfraPulse purpose

InfraPulse is a centralized, geofenced Infrastructure Lifecycle and Quality Assurance Platform for multi-vendor infrastructure projects. It coordinates work across geographical locations, links execution to photographic evidence, performs location-aware checks and AI-assisted screening, and retains authoritative human Quality Inspector decisions and audit history.

The current operational workflow is:

```text
Project setup
  → Work allocation / request
  → Existing zone reservation
  → Planning and dependencies
  → Field execution
  → Evidence submission
  → Location/geofence validation
  → AI-assisted screening (advisory; feature currently disabled unless explicitly enabled)
  → Human Quality Inspector decision
  → Accepted / Rework
  → History and audit
```

This geofenced evidence workstream strengthens the **Field execution → Evidence submission → Location validation** portion. It must integrate with the existing lifecycle rather than create a second evidence workflow.

## 1.2 Baseline from the preceding domain-model audit

The uploaded `P0-INFRASTRUCTURE-DOMAIN-MODEL-AUDIT.md` reported the following baseline. Antigravity MUST re-verify every repository-specific item before implementation; this list is an orientation aid, not permission to assume the live workspace is unchanged.

- Backend: FastAPI, SQLAlchemy 2, GeoAlchemy2, PostgreSQL/PostGIS.
- Evidence storage: SeaweedFS S3-compatible object storage.
- Frontend: React 19 + Vite + TypeScript + Leaflet/React-Leaflet + TanStack Query.
- Existing evidence: `EvidenceSubmission`, `Evidence`, evidence requirements/checklists, versioned submissions, rework lineage, image hash, private object storage.
- Existing location: `EvidenceLocation` stores a device-reported GPS point and provenance metadata.
- Existing geofence: `EvidenceGeofenceCheck` records checks against the assigned Dynamic Zone or Static Zone polygon.
- Existing zone geometry: `MultiPolygon`, SRID 4326; evidence location is a `Point`, SRID 4326.
- Existing Work Package has a primary zone reference through Dynamic/Static zone mode and existing reservation/evidence lifecycle rules.
- Existing backend reportedly validates client timestamp skew (including configured future/past windows), strips image EXIF during processing, and uses a geofence accuracy setting currently reported as 100 metres.
- Existing geofence results are described as advisory. The actual current statuses, enum constraints, route contracts, storage order, and exact policy must be verified in code.
- Existing AI findings are advisory and distinct from authoritative `HumanDecision` records. AI live inference is currently paused/disabled unless the repository configuration proves otherwise.
- Existing payment subsystem is outside this scope; do not edit it.
- Previous audit reported the latest migration head as `a9d4e2f7c105`. Re-check current migrations and current DB state without querying or altering the development database.

## 1.3 Existing behaviour to preserve

Preserve the actual implementations and contracts for:

- Authentication and project-scoped RBAC.
- `FIELD_ENGINEER` evidence submission permissions.
- Work Package eligibility and allowed lifecycle transitions.
- Existing EvidenceRequirement/checklist relationships.
- EvidenceSubmission versioning, draft/submitted/superseded semantics, and rework lineage.
- SeaweedFS private object storage and image processing/EXIF handling.
- EvidenceLocation and its provenance semantics, unless a carefully justified additive extension is required.
- EvidenceGeofenceCheck history and assigned-zone reference behaviour.
- Work Package state changes and inspector decision rules.
- Existing audit immutability.
- TanStack Query caching and invalidation conventions.

Do not change an existing rule merely because a new capture module is being added. Document any unavoidable change and make it additive/backward-compatible.

---

# 2. Research-backed technology decisions

## 2.1 Capacitor

As of 26 December 2026, the Capacitor support-policy page lists v9 as the active major version, released on 30 November 2026. The page lists Node.js 24 as the v9 minimum, Android API 26 as the minimum Android platform, and Android Studio 2026.1.4 in its compatibility table.

**Implementation rule:** Inspect the repository's Node version, package manager, React/Vite build, Android Studio, JDK, Gradle, Android SDK, and any existing Capacitor packages. Use a mutually compatible, currently supported Capacitor major. Prefer v9 only if the actual environment and dependency tree meet its requirements. Do not blindly upgrade an existing Capacitor installation or mix major versions among `@capacitor/core`, `@capacitor/cli`, `@capacitor/android`, and plugin packages.

Official references:
- https://capacitorjs.com/docs/main/reference/support-policy
- https://capacitorjs.com/docs/android
- https://capacitorjs.com/docs/plugins/android

## 2.2 Native camera

Use Android CameraX `ImageCapture` for the strict Android capture path. CameraX is the Android-supported camera library and provides lifecycle-bound capture with asynchronous completion/error callbacks.

Rules:
- Strict high-assurance capture must originate from the in-app CameraX capture flow.
- Do not offer gallery selection in the strict capture path.
- A separate imported-image path may exist only if it is visibly classified as `IMPORTED` / lower assurance and follows existing product policy.
- Capture to an app-private temporary file or another memory-safe app-private representation. Do not base64-encode large photos through the JavaScript bridge unless repository constraints prove it is unavoidable.
- Define exactly which bytes are hashed and uploaded. Hash the exact incoming bytes before server-side mutation. If the existing pipeline strips EXIF or re-encodes images, preserve a distinct incoming digest and, where appropriate, a distinct processed-object digest. Never compare a pre-processing client digest to different post-processing bytes.
- Do not rely on EXIF timestamps or EXIF GPS as authoritative. Existing EXIF stripping must remain intact unless a reviewed privacy/security reason requires otherwise.

Reference: https://developer.android.com/media/camera/camerax/take-photo

## 2.3 Native location

Use Android's fused location provider `getCurrentLocation()` for a fresh one-shot location fix when Google Play services are present. Do not treat `getLastLocation()` as sufficient for high-assurance evidence because it may be stale. If the app must support devices without Google Play services, implement a documented Android `LocationManager` fallback and report the provider path explicitly.

Runtime permissions:
- Request both `ACCESS_FINE_LOCATION` and `ACCESS_COARSE_LOCATION` together when a precise field location is required.
- Request permission only when the user starts the field capture flow and explain why.
- Android 12+ users can grant approximate location even when fine permission is requested. Detect this and do not silently treat approximate location as precise.
- Do not request background location for this feature. Capture operates while the Field Engineer is using the app.
- Stop location updates as soon as a capture session finishes, is cancelled, or times out.

Capture fresh location samples and use `Location.elapsedRealtimeNanos` / `SystemClock.elapsedRealtimeNanos()` for sample age and ordering within the same device boot. Never compare monotonic timestamps between devices or across boot cycles.

`Location.isMock()` is available from API 31. On lower API levels, report mock-location signal as unavailable rather than pretending it was checked. A false value does not prove that spoofing is impossible.

References:
- https://developer.android.com/develop/sensors-and-location/location/retrieve-current
- https://developer.android.com/develop/sensors-and-location/location/permissions/runtime
- https://developer.android.com/reference/android/location/Location

## 2.4 Orientation and motion metadata

Use `SensorManager.TYPE_ROTATION_VECTOR` for a compact device orientation snapshot when the sensor exists. It represents orientation using an axis/angle-derived rotation vector. The gyroscope reports angular velocity; it is not itself a complete absolute orientation solution.

Optionally collect a very short gyroscope summary around capture if it has a justified use. Do not continuously record motion or collect unnecessary sensor histories. Sensor absence must be reported as `UNAVAILABLE`; do not reject an otherwise valid capture unless an explicit, justified project policy requires a sensor that the supported device class can provide.

Reference: https://developer.android.com/develop/sensors-and-location/sensors/sensors_motion

## 2.5 Play Integrity Standard API

Use the **Play Integrity Standard API** for protected capture submission. The client prepares/warm-ups the token provider ahead of the critical capture interaction, computes a SHA-256 hash of a stable capture request, requests an integrity token with `requestHash`, and sends the token to the InfraPulse backend. The backend verifies/decrypts it through the Google Play server-side API and interprets the returned verdict.

Rules:
- Never verify the token only in client code.
- Never trust a client-supplied `PLAY_RECOGNIZED` or `MEETS_DEVICE_INTEGRITY` string.
- Keep Google service credentials and all server secrets only on the backend.
- Do not store raw Play Integrity tokens in normal evidence rows, logs, analytics, or client storage.
- Persist only the necessary verified verdict summary, timestamp, app version/package/certificate information where appropriate, request hash, policy version, and decision reasons.
- Include a versioned, deterministic digest of the capture request in `requestHash`. The backend must independently reconstruct the same canonical data and compare the hash extracted from the verified token.
- Do not include sensitive plaintext in `requestHash`; hash the canonical request envelope.
- Standard API requests include replay protections, but InfraPulse must still use its own single-use capture session, one-time challenge, expiry and idempotency controls.
- Do not require `MEETS_STRONG_INTEGRITY` by default. Start with a documented `MEETS_DEVICE_INTEGRITY` policy and evaluate whether stricter verdicts are justified for the target device fleet.
- `PLAY_RECOGNIZED`, licensing verdicts and device verdicts are separate signals. Define how an internal-test/sideloaded build is classified. Do not falsely report a test bypass as a genuine production verdict.
- App registration, Cloud project linking, Play Console setup, package name, signing certificate and distribution channel must be documented as external prerequisites.
- If Play Integrity is not configured, the system must show `NOT_EVALUATED` / `UNAVAILABLE` and follow an explicit test/observe/review/enforce policy. Never fabricate a positive result.

References:
- https://developer.android.com/google/play/integrity/overview
- https://developer.android.com/google/play/integrity/standard
- https://developer.android.com/google/play/integrity/setup
- https://developer.android.com/google/play/integrity/verdicts

## 2.6 Secure local storage and background upload

If an offline draft is supported:
- Store temporary files in app-private storage.
- Use Android Keystore-backed encryption for any locally persisted sensitive capture envelope or queue metadata. Use a modern authenticated-encryption scheme such as AES-GCM with correct nonce handling; do not invent cryptography.
- Avoid storing access tokens, raw Play Integrity tokens, or long-lived secrets in plaintext.
- Delete local temporary files after successful server acknowledgement or after a defined expiry/cleanup period.
- Use Android WorkManager only for durable, constraint-aware upload retry after the app is backgrounded or restarted. WorkManager is not a substitute for a valid, unexpired capture challenge or integrity verification.
- If the capture challenge expires or Play Integrity cannot be verified after an offline period, the upload must remain `PENDING_REVIEW` / `NOT_VERIFIED` according to policy. It must never be silently upgraded to high-assurance verified evidence.

References:
- https://developer.android.com/privacy-and-security/keystore
- https://developer.android.com/develop/background-work/background-tasks/persistent
- https://developer.android.com/develop/background-work/background-tasks/persistent/getting-started/define-work

## 2.7 Browser/PWA fallback

The browser implementation may use:
- `navigator.geolocation.watchPosition()` / `getCurrentPosition()` with `enableHighAccuracy: true`, `maximumAge: 0`, and an explicit timeout.
- `navigator.mediaDevices.getUserMedia()` for a live browser camera stream.
- Browser orientation APIs only when permission and support are available.

Classify this channel as `BROWSER_PWA`. It is not native device-attested capture. If a project uses strict high-assurance policy, browser capture must either be blocked or routed to a documented human-review exception. The UI must explain the lower assurance level.

Reference: https://www.w3.org/TR/geolocation/ and https://developer.mozilla.org/docs/Web/API/MediaDevices/getUserMedia

---

# 3. Threat model and assurance model

## 3.1 Threats to address

The implementation must consider:

1. Old photograph resubmitted as new evidence.
2. Gallery/imported photograph presented as live capture.
3. Image bytes changed after client hashing.
4. Client-provided hash or validation result forged.
5. Capture session replayed or reused.
6. Another user's capture challenge submitted.
7. Capture challenge used for a different Work Package or evidence requirement.
8. Expired or stale GPS location reused.
9. Reported location outside the assigned work zone.
10. Location uncertainty overlaps the zone boundary.
11. Android mock-location signal detected.
12. Approximate location permission granted instead of precise.
13. Device clock changed or wrong.
14. Unsupported or unavailable orientation sensor.
15. Play Integrity token missing, invalid, mismatched, or too old.
16. App package/signature not recognized.
17. Network loss during capture or upload.
18. Duplicate submission caused by retry or double tap.
19. API failure after a session is claimed but before the client receives a response.
20. Cross-project or cross-Work-Package reference manipulation.
21. Oversized, malformed, wrong-MIME, or decompression-bomb image uploads.
22. Sensitive location or token data leaked into logs.

## 3.2 Controls and their limits

| Threat | Control | Limit / correct interpretation |
|---|---|---|
| Stale cached location | Fresh native location request; monotonic age check | Does not prove physical authenticity |
| Mock provider | `Location.isMock()` where available | Detection signal only |
| Poor accuracy | Accuracy threshold and uncertainty-aware boundary classification | Accuracy is an estimate, not a guarantee |
| Replayed request | Single-use server challenge, expiry, atomic claim, idempotency, Play Integrity Standard replay protection | Does not stop every form of image reuse |
| Altered image | SHA-256 calculated on client and independently on server | Proves bytes match, not that the scene is genuine |
| Gallery image | No gallery path in strict CameraX flow | Compromised client may still evade UI-level controls; integrity signals help but do not prove camera origin |
| Modified app / risky device | Server-verified Play Integrity verdict | Verdict is risk evidence, not absolute trust |
| Wrong device time | Server challenge time, verified token timestamp, monotonic age | Camera sensor exposure time is not independently attested by this design |
| Wrong location | Server-side PostGIS check against current/assigned zone snapshot | Uses the reported device location and its uncertainty |
| Offline/retry | Local encrypted pending draft + WorkManager upload | Expired/unverifiable capture cannot be called verified |

## 3.3 Capture assurance levels

Use explicit assurance levels, not one boolean `verified` field.

Suggested logical classification:

- `NATIVE_ATTESTED`: Native capture flow completed, required app/device verdicts verified server-side, request hash matched, session valid, image hash matched, and location policy passed.
- `NATIVE_REVIEW_REQUIRED`: Native capture occurred but one or more signals are inconclusive or unavailable; policy allows human review.
- `BROWSER_ORIGIN`: Capture came through browser/PWA path. No native attestation claim.
- `IMPORTED`: Image was selected/imported rather than captured through the strict live camera path.
- `NOT_EVALUATED`: Attestation provider/configuration not available or not run.
- `REJECTED`: Hard integrity failure such as wrong user/package, expired/reused challenge, request-hash mismatch, corrupt/altered payload, or a definite geofence violation under enforcing policy.

The exact enum values must follow existing repository conventions. A capture assurance result must never itself transition a Work Package to `ACCEPTED`. Only the existing authorized Quality Inspector decision remains authoritative.

---

# 4. Required end-user workflow

## 4.1 Field Engineer workflow

1. Field Engineer signs in using the existing authentication flow.
2. Opens an assigned Work Package.
3. Opens the Evidence tab and selects the required evidence checklist item.
4. Selects **Capture on site**.
5. UI explains the required permissions and why location/camera are needed.
6. Backend validates user, role, project, Work Package, allowed lifecycle state, evidence requirement and current assigned zone.
7. Backend creates a short-lived capture session and returns a one-time challenge, session ID, server time, expiry, zone reference/snapshot hash, policy version and permitted capture parameters.
8. Android native plugin checks capabilities and permissions.
9. Native code requests fresh location samples. It does not silently reuse a stale last-known fix.
10. Native code checks mock-location signal when supported and records permission precision, provider, accuracy and monotonic sample time.
11. Native code reads a compact rotation-vector snapshot if available.
12. CameraX captures the photograph through the strict camera screen.
13. Native code stores the image in app-private temporary storage, calculates the digest for the exact bytes intended for upload, and records capture start/finish wall-clock and monotonic metadata.
14. Native code computes a deterministic request hash covering the session challenge, Work Package, evidence requirement, capture ID, image digest, location summary, native timing, and orientation/capability summary.
15. Native code requests a Play Integrity Standard token using that request hash if the provider is configured and available.
16. React submits the image, capture envelope, token (if available), and idempotency key through the existing evidence service/API integration.
17. Backend independently validates all required signals and performs authoritative PostGIS geofence evaluation.
18. UI displays `Verified`, `Review required`, `Not evaluated`, or `Rejected`, with understandable reason(s).
19. Valid evidence joins the existing EvidenceSubmission lifecycle. Human inspection and rework remain unchanged.
20. Temporary client files are deleted after confirmed upload or after expiry/cleanup.

## 4.2 Browser/PWA workflow

1. Same Work Package authorization and capture-session process where appropriate.
2. Browser obtains a location fix using W3C Geolocation API and uses `getUserMedia()` for camera capture.
3. Browser metadata is recorded as `BROWSER_PWA`; no Play Integrity fields are fabricated.
4. Backend applies browser channel policy. In observe mode it records signals; in strict mode it blocks or routes the submission to review according to project policy.
5. UI explains the difference between browser-origin and native high-assurance capture.

## 4.3 Failure UX

Never display only “Upload failed”. Provide actionable reason categories:

- Location permission denied.
- Approximate location only.
- Location unavailable.
- Location accuracy insufficient.
- Location fix is stale.
- Location is close to zone boundary.
- Device reports mock location.
- Camera unavailable or permission denied.
- Capture session expired.
- Device integrity not evaluated.
- Device/app integrity did not meet policy.
- Network unavailable; saved as unverified draft.
- Evidence hash mismatch.
- Duplicate/replayed capture.

Allow retry where appropriate. Do not allow a client-side “continue anyway” button to bypass a hard server rejection. For manual exceptions, use an existing authorized review workflow and record the reason and actor.

---

# 5. Capture protocol and backend trust flow

## 5.1 Server-issued capture session

Create or adapt an additive endpoint following current API conventions. Suggested logical route:

```http
POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/capture-sessions
```

Request should identify the intended evidence requirement and may include client platform/build metadata. Do not trust a client-supplied project/user/zone as authoritative.

Backend must:

- Authenticate the user.
- Require the existing Field Engineer permissions and project membership.
- Confirm that the Work Package belongs to the project.
- Confirm the user is authorized/assigned according to current business rules.
- Confirm the Work Package is in a state that permits evidence capture.
- Confirm evidence requirement belongs to the Work Package activity/checklist and is currently valid.
- Resolve the current assigned zone through existing ZoneResolverService or equivalent.
- Snapshot the zone mode, zone ID, geometry hash/version, and relevant capture policy.
- Generate a cryptographically secure random challenge with at least 128 bits of entropy (prefer 256 bits).
- Store only a server-side hash of the raw challenge when feasible.
- Set `issued_at` from server UTC and a configurable short expiry (initial proposal: 5 minutes; make configurable).
- Return session ID, raw one-time challenge, server-issued time, expiry, policy version, zone reference, geometry digest and constraints.
- Ensure the challenge is scoped to this user, project, Work Package, evidence requirement and assigned zone.

Do not create a session for unauthorized users or an invalid lifecycle state.

## 5.2 Logical session state machine

Adapt to actual repository conventions. Suggested states:

```text
ISSUED
  ├── RECEIVED
  │     └── VERIFYING
  │            ├── VERIFIED
  │            ├── REVIEW_REQUIRED
  │            └── REJECTED
  ├── EXPIRED
  └── CANCELLED
```

A session must be claimed atomically so two concurrent submissions cannot both consume it. A second identical request with the same idempotency key may return the original result; a different payload using a consumed challenge must be rejected.

## 5.3 Canonical capture envelope

Define a versioned, deterministic capture envelope. It must include only fields needed to bind and verify the capture. Suggested logical fields:

```json
{
  "schema_version": 1,
  "capture_session_id": "...",
  "challenge": "...",
  "capture_id": "...",
  "project_id": "...",
  "work_package_id": "...",
  "evidence_requirement_id": "...",
  "image_sha256": "...",
  "capture_channel": "ANDROID_NATIVE",
  "capture_started_wall_time": "...",
  "capture_completed_wall_time": "...",
  "capture_started_elapsed_realtime_ns": 0,
  "capture_completed_elapsed_realtime_ns": 0,
  "location": {
    "latitude": 0.0,
    "longitude": 0.0,
    "horizontal_accuracy_m": 0.0,
    "location_elapsed_realtime_ns": 0,
    "location_age_at_capture_ms": 0,
    "is_mock": false,
    "mock_signal_available": true,
    "provider": "..."
  },
  "orientation": {
    "available": true,
    "sensor_type": "TYPE_ROTATION_VECTOR",
    "quaternion_or_rotation_vector": [],
    "captured_elapsed_realtime_ns": 0
  },
  "app": {
    "package_name": "...",
    "version_name": "...",
    "version_code": 0
  }
}
```

This is an illustrative contract, not a mandate to copy fields blindly. Keep schemas bounded and validated. Do not include IMEI, serial number, advertising ID, raw tokens, passwords, or unrelated device identifiers.

Canonicalization:
- Use a deterministic serialization strategy with explicit field ordering and number formatting (or a vetted canonical JSON implementation).
- Version the serialization algorithm.
- Compute SHA-256 and encode it in the form required by the Play Integrity API (`requestHash` is a digest string; respect Google's documented size constraints).
- Do not place sensitive plaintext in `requestHash`.
- Backend reconstructs the envelope from received fields and server-side session data, recomputes the digest and compares with the verified token's request hash.
- Never trust a client-provided `hash_verified` boolean.

## 5.4 Play Integrity request and backend verification

Native client:
1. Prepare/warm the Standard Integrity token provider before capture or when app starts, without blocking application startup.
2. Request a token for the final canonical capture-envelope digest after the image bytes and capture metadata are fixed.
3. Send the opaque token to the backend over HTTPS.
4. Do not log the token.

Backend:
1. Validate capture session ownership, scope, expiry and state.
2. Verify token using the official Google Play Integrity server-side verification flow.
3. Verify request package/project configuration and expected application identity.
4. Validate `requestDetails.requestHash` against the independently recomputed digest.
5. Validate Google-provided token timestamp against a configurable freshness window and the session's server-issued time. Do not use the phone wall clock as the only timestamp authority.
6. Parse `appIntegrity.appRecognitionVerdict`, `deviceIntegrity.deviceRecognitionVerdict`, optional account/licensing/environment signals only when configured and relevant.
7. Apply a versioned server-side policy. Do not make decisions based on string fragments or unsafe substring checks; parse arrays/enums precisely.
8. Persist verified verdict summary and reason codes, not the raw token.
9. Never accept a token when verification fails, request hash mismatches, package identity is wrong, or the token is replayed.

Initial policy recommendation:
- Require `MEETS_DEVICE_INTEGRITY` for strict high-assurance Android production mode.
- Expect `PLAY_RECOGNIZED` for a production Google Play-distributed release when that distribution route is configured.
- Treat missing/inconclusive verdicts as `NOT_EVALUATED` or `REVIEW_REQUIRED` according to rollout mode; do not silently mark them verified.
- Do not require `MEETS_STRONG_INTEGRITY` by default.
- Internal development builds may use Google's documented test response configuration or an explicit fake verifier in automated tests. The fake verifier must be impossible to enable in production configuration and must never emit a production-positive attestation record.

External setup required for real Play Integrity:
- Confirm package name and final app signing certificate.
- Create/select Google Cloud project.
- Enable/link Play Integrity through Google Play Console as required by current Google setup flow.
- Configure server-side service identity/credentials using a secure deployment secret or workload identity where supported.
- Never put service-account secrets in Android resources, React environment variables, APK assets or frontend bundles.
- Confirm test distribution path and test-device requirements.
- Record setup status and quota/operational monitoring expectations.

## 5.5 Image hashing and storage boundary

Define exactly which byte sequence the hash represents.

Recommended order:

1. CameraX writes the original capture bytes to an app-private temporary file.
2. Native module finalizes any permitted orientation/encoding transformation before computing the upload digest.
3. Native module computes SHA-256 over the exact bytes it will upload.
4. The same bytes are uploaded. Do not recompress or mutate them in JavaScript after hashing.
5. Backend streams the received file and independently computes SHA-256 before any server-side transform.
6. Backend compares client digest with backend-computed incoming digest.
7. Existing image processing/EXIF stripping can then run according to current behaviour.
8. If a transformed derivative is stored, compute and record a separate digest for that derivative.

The stored-object digest and incoming-upload digest may differ if server-side processing changes the bytes. Document this explicitly. Do not break the existing evidence integrity contract.

## 5.6 Backend upload integration

Inspect the current evidence upload path and integrate capture verification into it. Prefer one coherent evidence creation flow over a parallel duplicate upload implementation.

Two acceptable implementation patterns after inspection:

**Pattern A — Synchronous verification before evidence finalization:** Backend receives upload and envelope, hashes bytes, atomically claims session, verifies attestation and location, then creates/finalizes the existing Evidence record and links assessment. This is appropriate if response times and upload sizes are reasonable.

**Pattern B — Quarantine/pending assessment:** Backend stores an upload in a private temporary/quarantine object key, creates a pending capture assessment, performs external verification outside long DB transactions, then promotes or marks the evidence for review. This is appropriate if Google verification or image handling makes synchronous processing unreliable. Must include orphan cleanup and bounded retry.

Do not hold a database transaction open while calling Google APIs or performing long file processing. Use atomic state transitions/conditional updates, short transactions and idempotency.

Do not bypass the existing EvidenceSubmission, EvidenceRequirement, SeaweedFS, rework, and inspection services. Keep the current APIs compatible or add optional fields/routes.

---

# 6. Location and geofence policy

## 6.1 Fresh location acquisition

Native path:
- Request foreground fine + coarse location only when capture starts.
- Prefer a fresh one-shot fused location request (`getCurrentLocation`) rather than trusting cached last-known location.
- If collecting multiple samples, make the sample count, interval, maximum total wait and stability algorithm configurable.
- Initial pilot proposal: 3 fresh samples over a short bounded interval; final fix age no more than 10 seconds at capture. These are starting parameters to test, not universal facts.
- Record horizontal accuracy in metres, provider, location elapsed-realtime timestamp and sample age.
- Detect approximate permission, permission denial, location services disabled, timeout, missing provider and mock-location signal.
- Stop collection immediately after final sample/capture/cancel/timeout.

Browser path:
- Require HTTPS secure context.
- Request `enableHighAccuracy: true`, `maximumAge: 0`, and bounded timeout.
- Record browser-origin metadata and do not claim native attestation.

## 6.2 Accuracy thresholds

The current baseline reportedly uses 100 metres and advisory geofence checks. Do not blindly replace this setting globally.

Introduce a versioned/configurable capture policy. Initial pilot values to validate on multiple real devices and field conditions:

- Preferred horizontal accuracy: 15 m or better.
- Maximum acceptable horizontal accuracy for automatic location verification: 25 m.
- Sample count: 3.
- Final sample age at capture: no more than 10 seconds.

These are proposed pilot settings, not guaranteed Android accuracy levels. Android's precise location can often be around 50 metres and sometimes a few metres or better; site conditions vary. The UI must show actual reported accuracy and the backend must use configured policy.

Do not hardcode these values in client code. The backend must return the active policy snapshot with each capture session. Admin changes must be auditable.

## 6.3 Accuracy-aware boundary decision

Do not use a plain `ST_Covers(point, polygon)` result as the sole truth when the reported horizontal accuracy circle overlaps the polygon boundary.

Use the current assigned zone geometry snapshot and an appropriate metric distance calculation. Candidate decision logic:

- Point is inside and distance to boundary is greater than reported accuracy plus configured safety margin: `WITHIN_ZONE_CONFIDENT`.
- Point is inside but reported uncertainty reaches/touches boundary: `BOUNDARY_UNCERTAIN`.
- Point is outside but uncertainty circle reaches/touches boundary: `BOUNDARY_UNCERTAIN`.
- Point is outside and distance beyond boundary exceeds reported uncertainty plus margin: `OUTSIDE_ZONE`.
- Accuracy is missing, approximate, stale or above policy: `LOW_ACCURACY` / `LOCATION_UNAVAILABLE` / `STALE_LOCATION` as appropriate.
- Mock-location signal detected: record `MOCK_LOCATION_SIGNAL`; apply policy rather than silently ignoring it.

Use PostGIS geography/metre-aware distance for uncertainty distance where appropriate. Preserve the existing SRID 4326 storage conventions unless the audit proves a necessary additive change. Do not use `ST_SetSRID` as a substitute for `ST_Transform`.

The backend is authoritative. The client may show a preview but cannot determine a verified server result.

## 6.4 Geometry and zone snapshot integrity

- Use the existing ZoneResolverService or equivalent to resolve Dynamic/Static zone.
- Record zone mode, zone ID and a digest/version of the geometry used in the check.
- If zone geometry changes after capture-session creation, decide whether the session is invalidated or evaluated against the exact snapshot. The rule must be explicit and tested.
- Keep Static Zone immutability and existing reservation checks intact.
- Do not create a duplicate work-area geometry table.

---

# 7. Native Android module design

## 7.1 Capacitor integration audit

Before adding packages or Android files, inspect:
- `package.json` and lockfile.
- React/Vite build output path.
- Current PWA manifest/service worker, if any.
- Capacitor package versions and configuration, if any.
- Node/npm versions.
- Android Studio, JDK, Gradle and Android SDK versions.
- Android package/application ID and signing configuration.
- Existing authentication persistence and API client behaviour inside a WebView.
- Existing navigation/deep-link assumptions and browser-only APIs.

If the app is not currently a PWA, decide whether to add a minimal PWA manifest/service worker as part of this workstream. Do not install an unnecessary PWA stack if it is already configured. Do not make offline application caching silently cache private API responses or evidence data.

## 7.2 Native plugin boundary

Implement a narrow local Capacitor plugin, with repository-appropriate naming such as `FieldCapturePlugin`.

Potential native methods (adapt after inspection):
- `getCapabilities()` — reports camera, location, rotation-vector, Play Integrity and platform availability.
- `requestPermissions()` — requests foreground camera/location permissions at point of use.
- `getFreshLocation()` or `collectLocationSamples()` — obtains fresh location samples and metadata.
- `capturePhoto()` — opens CameraX strict capture UI and writes app-private bytes.
- `getOrientationSnapshot()` — obtains rotation-vector snapshot if available.
- `prepareIntegrityProvider()` — prepares/warm-ups Standard API provider.
- `requestIntegrityToken(requestHash)` — returns opaque token or a typed error.
- `deleteTemporaryCapture(captureId)` — cleanup after acknowledgement/expiry.

The API must use typed inputs/outputs and typed error codes. Do not expose unrestricted native file paths, Android context, raw sensor streams or long-lived secrets to JavaScript.

The plugin should return an ephemeral file reference/web-accessible URI and metadata. Avoid base64 transfer for large images. Choose a safe, compatible way for the WebView to read the private capture file and ensure the URI cannot be used to read arbitrary app files.

## 7.3 CameraX requirements

- Use a lifecycle-bound CameraX preview + `ImageCapture` flow.
- Capture only after the capture session is active and location/capability checks pass according to policy.
- No gallery picker in strict native capture path.
- Provide flash/torch control only if it is useful and supported.
- Handle camera permission denied, camera unavailable, app backgrounding, orientation changes, low storage, capture error and cancellation.
- Store output in app-private cache/temporary storage.
- Limit image dimensions/file size to backend policy; do not over-compress evidence in a way that removes inspection value.
- Clean up temporary output after successful upload acknowledgement or expiry.
- Ensure UI clearly distinguishes `CAPTURED_LOCALLY` from `UPLOADED` and `VERIFIED`.

## 7.4 Location implementation

- Prefer Fused Location Provider `getCurrentLocation` for freshness and battery-conscious one-shot acquisition.
- If not available, use an explicit fallback provider and report it.
- Request `ACCESS_FINE_LOCATION` and `ACCESS_COARSE_LOCATION` together.
- Handle approximate-only grant, one-time grant, denial, revocation, location disabled, timeout, no fix, stale fix and mock signal.
- Use `Location.elapsedRealtimeNanos` and `SystemClock.elapsedRealtimeNanos` to assess fix age within the same boot.
- Use `Location.isMock()` on API 31+. For older versions, report `UNAVAILABLE` rather than a fake `false`.
- Do not request `ACCESS_BACKGROUND_LOCATION` and do not run continuous tracking after capture ends.

## 7.5 Sensor implementation

- Check `TYPE_ROTATION_VECTOR` availability before registering.
- Take one or a small bounded number of samples close to capture time.
- Record sensor type, values, timestamp, heading accuracy if provided and `available` state.
- If unavailable, continue unless project policy explicitly requires it; show a reason.
- Do not infer image orientation authenticity or scene quality from the sensor snapshot.

## 7.6 Play Integrity implementation

- Prepare provider once at app start or before the capture interaction, not before every request.
- Request token after final image hash and capture envelope are determined.
- Use Standard API with request hash.
- Keep cloud project number in Android configuration only if it is not a secret; never embed service-account credentials.
- Implement bounded retries and typed error mapping.
- Handle network error, outdated/missing Play services, token provider preparation failure, rate/quota issue, app not recognized, device verdict absent and unknown verdict.
- Avoid requesting tokens for every screen visit; request for the protected evidence action.

## 7.7 Capacitor application security

- Use bundled local web assets for production Android wrapper. Do not load arbitrary remote websites into a WebView that has a privileged native bridge.
- Require HTTPS for all backend communication.
- Configure narrow navigation allowlists and safe external-link handling.
- Do not expose native methods to untrusted origins or frames.
- Keep CSP and WebView settings restrictive and compatible with the existing frontend.
- Do not put Google service credentials or backend secrets in the APK or frontend environment.
- Review file URI access and ensure the WebView cannot read arbitrary private files.
- Do not enable WebView debugging in production builds.
- Keep debug/test bypass flags unavailable in production builds.

---

# 8. Backend architecture and data model

## 8.1 Repository-first rule

Inspect existing evidence, location, geofence and audit models before adding tables. Reuse existing fields and services wherever possible. Do not create duplicate copies of location, image hash or audit data.

Potential logical additions (names are illustrative):

### `capture_sessions`

A server-issued, single-use capture challenge and its lifecycle.

Potential fields:
- ID.
- Project ID.
- Work Package ID.
- Evidence requirement ID where applicable.
- User ID.
- Current zone mode and zone ID.
- Zone geometry digest/version.
- Challenge hash (not raw challenge if avoidable).
- Status.
- Issued/expires/claimed/consumed timestamps from server.
- Idempotency key/digest as needed.
- Capture policy snapshot/version.
- Created/updated metadata.

### `evidence_capture_assessments` or equivalent

Persist only the verification/assurance outcome linked to the existing Evidence or capture session.

Potential fields:
- Evidence ID and capture session ID.
- Capture channel (`ANDROID_NATIVE`, `BROWSER_PWA`, `IMPORTED`).
- Capture module/app version.
- Image incoming SHA-256 and optional processed-object SHA-256.
- Integrity provider and verification status.
- Verified Play app/device/account/environment verdict summaries as permitted.
- Request hash and verified token timestamp.
- Location policy result/reason codes (do not duplicate raw location if existing EvidenceLocation already owns it).
- Sensor availability summary.
- Overall assurance classification.
- Policy version and server decision time.

Consider append-only assessment history if retries or multiple checks must be retained. Do not store raw tokens. Avoid an unbounded untyped JSON field for all authoritative information; use structured fields plus a bounded metadata object for versioned supplemental signals.

If current models can represent the information without new tables, prefer the smaller additive design.

## 8.2 API contract

Follow existing `/api/v1` route and permission patterns. Suggested logical API surface:

```http
POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/capture-sessions
POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/capture-sessions/{session_id}/submit
GET  /api/v1/projects/{project_id}/work-packages/{work_package_id}/capture-sessions/{session_id}
```

The endpoint design may instead extend the existing evidence upload endpoint if this avoids duplicate evidence flows. Choose one coherent design and document it.

### Create session response (illustrative)

```json
{
  "capture_session_id": "...",
  "challenge": "...",
  "issued_at": "UTC ISO-8601",
  "expires_at": "UTC ISO-8601",
  "policy_version": "...",
  "capture_channel_policy": "ANDROID_NATIVE_REQUIRED",
  "zone": {
    "mode": "STATIC",
    "id": "...",
    "geometry_digest": "..."
  },
  "location_policy": {
    "preferred_accuracy_m": 15,
    "maximum_accuracy_m": 25,
    "max_location_age_ms": 10000,
    "minimum_samples": 3
  }
}
```

Do not expose sensitive server internals. The returned sample values are initial configurable pilot values, not global hardcoded constants.

### Submission request

Multipart upload or a two-step upload contract containing:
- Image bytes / secure upload reference.
- Capture session ID.
- Versioned capture envelope.
- Play Integrity token when native provider is configured.
- Idempotency key.

Backend must derive user/project/Work Package authority from authenticated context and route parameters, not trust values inside the envelope.

### Submission response (illustrative)

```json
{
  "evidence_id": "...",
  "capture_assurance": "NATIVE_ATTESTED",
  "decision": "VERIFIED",
  "reasons": [],
  "location_result": "WITHIN_ZONE_CONFIDENT",
  "device_integrity": "MEETS_DEVICE_INTEGRITY",
  "app_integrity": "PLAY_RECOGNIZED",
  "next_action": "CONTINUE_EXISTING_EVIDENCE_WORKFLOW"
}
```

The exact fields/status strings must match the implemented backend contracts. Never let a client submit `decision: VERIFIED` as an authoritative input.

## 8.3 Server verification sequence

1. Validate request size, MIME type, file signature and multipart fields.
2. Authenticate user and validate project-scoped permissions.
3. Validate Work Package ownership, lifecycle and evidence requirement.
4. Atomically claim capture session and validate challenge scope/expiry/not-used.
5. Compute SHA-256 over exact incoming image bytes before image processing.
6. Compare incoming digest to envelope digest.
7. Reconstruct canonical request envelope and expected request hash.
8. Verify Play Integrity token server-side if supplied and required by mode.
9. Compare verified request hash and token timestamp.
10. Evaluate app/device verdicts under versioned policy.
11. Validate location permission precision, sample age, accuracy, mock signal and sample stability.
12. Resolve the zone geometry snapshot and evaluate geofence/uncertainty using PostGIS.
13. Produce reason codes and overall assurance decision.
14. Persist verification assessment and geofence event using short transactions.
15. Store/promote evidence using the existing storage service.
16. Link evidence to existing EvidenceSubmission and requirements according to current lifecycle rules.
17. Append audit events without secrets or unnecessary raw location details.
18. Return an understandable decision and next action.

Do not hold a database transaction open while calling Google or processing a large image. Use a short atomic claim transaction, external calls outside that transaction, and a short finalization transaction. Handle failures and cleanup consistently.

## 8.4 Idempotency and concurrency

- Every session has one server-generated ID and unique challenge.
- Consume/claim must be atomic (conditional update or row lock following repository conventions).
- Use an idempotency key for submit requests.
- Same idempotency key + same payload returns the same result.
- Same session + different image/payload is rejected after claim.
- Expired, consumed, cancelled, wrong-user, wrong-project, wrong-Work-Package or wrong-requirement sessions are rejected.
- A client timeout after server processing must be recoverable through a session status endpoint or idempotent retry.
- Add concurrency tests for two simultaneous submissions using the same challenge.

## 8.5 Audit and logging

Add append-only audit actions using current audit architecture where appropriate:
- Capture session issued.
- Capture session expired/cancelled.
- Capture received.
- Integrity verification completed.
- Geofence verification completed.
- Capture marked review required.
- Capture rejected.

Audit details should include IDs, decision, policy version and reason codes. Do not log raw Play Integrity tokens, challenge secrets, auth tokens, complete image bytes, or unnecessary exact GPS coordinates. Restrict access to detailed capture integrity records according to existing RBAC.

---

# 9. Policy and rollout model

## 9.1 Separate policy dimensions

Do not use one generic `enabled` flag for every control. At minimum consider independent backend-controlled modes:

- `CAPTURE_CHANNEL_POLICY`: `BROWSER_ALLOWED`, `ANDROID_NATIVE_PREFERRED`, `ANDROID_NATIVE_REQUIRED`.
- `DEVICE_ATTESTATION_MODE`: `DISABLED`, `TEST`, `OBSERVE`, `WARN`, `ENFORCE`.
- `GEOFENCE_ENFORCEMENT_MODE`: `LEGACY_ADVISORY`, `OBSERVE`, `WARN`, `ENFORCE`.
- `LOCATION_QUALITY_POLICY_VERSION` and thresholds.

Use existing project-level configuration patterns where suitable. Avoid proliferating environment variables if project configuration is the correct level. Never allow a normal client to self-select a weaker policy.

## 9.2 Rollout stages

**Stage 1 — Observe**
- Capture native/browser signals.
- Record pass/fail/unknown outcomes.
- Do not reject solely on newly introduced thresholds unless the existing safety rule already requires it.
- Compare reported location accuracy against actual pilot locations/devices.

**Stage 2 — Warn / Review**
- Prompt retries for stale or inaccurate location.
- Mark missing/inconclusive attestation as review required.
- Allow only authorized, audited exceptions.

**Stage 3 — Enforce**
- Require Android native capture for projects configured for strict mode.
- Reject expired/replayed challenges and hash mismatches.
- Apply approved app/device integrity and geofence policies.
- Keep manual exception workflow explicit and auditable.

Do not set strict enforcement globally until real-device testing and mentor/project acceptance are complete.

---

# 10. Offline behaviour

Offline evidence is valuable on infrastructure sites, but it must not be confused with verified evidence.

Recommended behaviour:

1. If online, create a server-issued capture session before strict capture.
2. If the network disappears after a valid session is issued, allow the native camera to save an encrypted local draft only if the session and local policy permit it.
3. Store image bytes in app-private storage and encrypt persisted metadata using a key protected by Android Keystore.
4. Record the session expiry and monotonic capture metadata.
5. Use WorkManager to retry upload when network is available.
6. On server receipt, verify expiry, request hash, integrity token, image digest and geofence. If challenge/token freshness is not valid, classify as `REVIEW_REQUIRED` or `NOT_VERIFIED` per policy.
7. Never rewrite an expired offline capture as `NATIVE_ATTESTED` merely because upload later succeeds.
8. Show the Field Engineer that the evidence is a local draft / pending upload / pending verification.
9. Delete local files after confirmed server acknowledgement or retention expiry.

For the first high-assurance release, it is acceptable to require online session creation and online integrity token acquisition. Offline drafts can remain a separate lower-assurance or review path until a defensible offline attestation protocol is designed.

---

# 11. Frontend requirements

## 11.1 Shared TypeScript capture abstraction

Create a platform-neutral interface so React screens do not directly depend on Android plugin implementation details.

Potential shape:

```ts
interface FieldCaptureProvider {
  getCapabilities(): Promise<FieldCaptureCapabilities>;
  requestPermissions(): Promise<FieldCapturePermissionState>;
  capture(input: CaptureRequest): Promise<CapturedEvidenceEnvelope>;
  cancel(captureId: string): Promise<void>;
  cleanup(captureId: string): Promise<void>;
}
```

Implementations:
- `AndroidNativeCaptureProvider` backed by Capacitor plugin.
- `BrowserCaptureProvider` backed by web APIs and explicitly lower assurance.
- `UnsupportedCaptureProvider` for unsupported platforms.

Use runtime capability detection rather than user-agent sniffing. Never expose a fake native capability in a browser.

## 11.2 Field Engineer UI

Within the existing Work Package Evidence workflow:
- Add a clear **Capture on site** action.
- Show the assigned work area and a small location map/preview if useful.
- Show location acquisition state and actual accuracy (metres).
- Show whether precise location permission is granted.
- Show camera and sensor capability state without technical clutter.
- Show capture progress and retry controls.
- Show evidence status: Local draft, Uploading, Pending verification, Verified, Review required, Rejected.
- Explain why a capture is blocked or needs review.
- Do not expose raw Play Integrity token or sensitive diagnostics to the normal Field Engineer screen.

## 11.3 Quality Inspector UI

In the existing Evidence/Inspection screens:
- Show capture channel and assurance classification.
- Show location result and accuracy.
- Show whether the point was comfortably inside, near boundary or outside the assigned zone.
- Show attestation verdict summary in understandable wording.
- Show unavailable/inconclusive signals distinctly from failed signals.
- Provide detailed technical diagnostics behind an authorized details view if useful.
- Preserve the existing human Accept/Rework decision controls and permissions.

## 11.4 Responsiveness and accessibility

Test on narrow Android screens, tablets and desktop browsers. Keep camera preview/control layout touch-friendly. Provide text labels in addition to colors/icons. Permission explanations must precede system permission prompts. Ensure errors are announced accessibly and do not rely on color alone.

---

# 12. Privacy and data minimization

The feature processes precise location, photographs and device integrity metadata. Implement transparent, purpose-limited collection.

- Request location/camera permissions only when the Field Engineer starts the relevant action.
- Do not track engineers continuously in the background.
- Do not collect IMEI, phone serial number, advertising ID or unrelated persistent identifiers.
- Store only the location and metadata needed for the capture decision and audit.
- Do not log exact coordinates in application logs unless there is a justified, access-controlled diagnostic need.
- Do not log raw Play Integrity tokens or challenge secrets.
- Keep images in private object storage and preserve existing access control.
- Encrypt local offline drafts and delete them after server acknowledgement/expiry.
- Define retention/deletion behaviour consistent with the existing evidence retention model.
- Explain to Field Engineers what is collected, why, and who can review it.
- Document that GPS/sensor/attestation values are probabilistic or platform-provided signals, not absolute proof.

---

# 13. Configuration and secrets

Use the repository's current settings conventions. Proposed logical settings:

```text
FIELD_CAPTURE_ENABLED
CAPTURE_CHANNEL_POLICY
CAPTURE_SESSION_TTL_SECONDS
CAPTURE_POLICY_VERSION
LOCATION_PREFERRED_ACCURACY_M
LOCATION_MAX_ACCURACY_M
LOCATION_MAX_AGE_MS
LOCATION_MIN_SAMPLES
LOCATION_SAMPLE_INTERVAL_MS
LOCATION_BOUNDARY_SAFETY_MARGIN_M
DEVICE_ATTESTATION_MODE
PLAY_INTEGRITY_CLOUD_PROJECT_NUMBER
PLAY_INTEGRITY_PACKAGE_NAME
PLAY_INTEGRITY_EXPECTED_CERTIFICATE_DIGESTS
PLAY_INTEGRITY_SERVER_CREDENTIALS_REFERENCE
CAPTURE_UPLOAD_MAX_BYTES
CAPTURE_LOCAL_DRAFT_TTL_HOURS
```

These are illustrative names. Reuse existing naming, validation and environment settings patterns. Do not expose server credentials to frontend or APK. Keep secrets in secure environment configuration or a supported secret manager. Provide safe defaults that preserve current behaviour until rollout policy is explicitly enabled.

Separate `development`, `test`, and `production` configuration. A fake integrity verifier must be injected only in automated tests or an explicitly isolated local test profile. Production startup must fail or disable strict attestation clearly if required credentials are missing; it must never silently use a fake verifier.

---

# 14. Testing and verification plan

Implement automated tests at backend, frontend, native and end-to-end levels.

## 14.1 Backend unit tests

- Challenge generation uses secure randomness and stores challenge hash.
- Challenge expires correctly.
- Challenge cannot be consumed twice.
- Wrong user/project/Work Package/evidence requirement rejected.
- Work Package lifecycle eligibility enforced.
- Role/permission checks enforced.
- Canonical envelope hash deterministic across repeated serialization.
- Altered image digest rejected.
- Play Integrity request hash mismatch rejected.
- Invalid token rejected.
- Token timestamp outside policy rejected.
- Missing token maps to NOT_EVALUATED/REVIEW_REQUIRED/REJECTED according to mode.
- Fake verifier cannot be selected in production configuration.
- App/device verdict arrays parsed exactly.
- Duplicate request with same idempotency key returns same result.
- Different payload with same challenge rejected.
- No raw token/challenge appears in logs.

## 14.2 Geospatial tests

Use real PostGIS test database fixtures:
- Point clearly inside zone with good accuracy → confident inside.
- Point inside but uncertainty reaches boundary → boundary uncertain.
- Point outside but uncertainty overlaps boundary → boundary uncertain.
- Point clearly outside zone → outside.
- Missing accuracy → insufficient data.
- Accuracy above policy → low accuracy.
- Stale fix → stale location.
- Mock signal → mock-location risk reason.
- Dynamic and Static Zone resolution remains correct.
- Zone geometry snapshot/hash change handled by explicit rule.
- Geometry in wrong SRID or malformed coordinates rejected.
- Existing legacy advisory geofence tests still pass.

## 14.3 Backend integration tests

- Session creation + existing evidence upload integration.
- Evidence hash computed over exact incoming bytes.
- EXIF stripping/image processing still works.
- Stored object digest semantics documented and tested.
- SeaweedFS upload failure and cleanup.
- Google verification timeout/error handling.
- External verifier called outside long-running DB transaction.
- Concurrent same-session submissions.
- Client disconnect after server claim and status recovery.
- Append-only audit events created once.
- Cross-project access denied.
- Existing EvidenceSubmission and rework lineage unchanged.
- Existing Work Package state transitions unchanged.

## 14.4 Native Android tests

Unit/instrumentation tests for:
- CameraX capture success and failure.
- Camera permission denied/revoked.
- Location permission denied.
- Approximate-only location permission.
- Precise location permission.
- Location services disabled.
- No GPS fix / timeout.
- Stale last-known fix not accepted as fresh.
- `isMock()` true on API 31+.
- `isMock` unavailable on older API correctly represented.
- Monotonic age calculation.
- Rotation-vector sensor present and absent.
- App backgrounded or interrupted during capture.
- Low storage.
- Temporary image cleanup.
- Play Integrity provider preparation and request failure.
- Request hash is exactly the digest expected by backend.
- No token/secret written to logs.

Test on physical Android devices, not only emulator. Use emulator/mock-provider tests for negative scenarios, but label them as test simulations.

## 14.5 Frontend tests

- Browser path is classified as `BROWSER_PWA`.
- Native path only used when plugin capability is present.
- No fake Play Integrity verdict in browser.
- Permissions and unsupported states display correctly.
- Capture session expiry prompts refresh.
- Duplicate taps are prevented/handled idempotently.
- Upload states and verification states are distinct.
- Work Package tab navigation and existing query invalidation remain correct.
- QI can view assurance details without changing permission boundaries.

## 14.6 End-to-end acceptance scenarios

1. Valid Android capture inside assigned zone.
2. Capture clearly outside zone.
3. Capture near zone boundary.
4. Low-accuracy location.
5. Approximate-only location.
6. Mock-location test signal.
7. Expired challenge.
8. Replayed challenge.
9. Tampered image bytes after hash.
10. Invalid/mismatched Play Integrity request hash.
11. App/device verdict missing or not meeting policy.
12. Browser PWA capture.
13. Offline capture draft and later upload.
14. Network interruption after server session claim.
15. Duplicate upload retry.
16. Unauthorized role.
17. Wrong Work Package/project reference.
18. Existing legacy browser evidence upload regression.
19. Existing Quality Inspector Accept/Rework flow regression.
20. Existing Dynamic and Static Zone geofence regression.

## 14.7 Performance and usability checks

- Capture flow does not freeze the React UI.
- Large images are not base64-copied through multiple layers unnecessarily.
- Location acquisition has a bounded timeout and does not drain battery.
- Integrity provider is prepared before the critical path where possible.
- Upload retry is bounded and resumable/idempotent where supported.
- Test realistic poor-network behaviour and field-device thermal/battery conditions.

---

# 15. Rollout and operational readiness

## 15.1 Development/testing modes

- `DISABLED`: preserve old workflow; no new enforcement.
- `TEST`: fake verifier allowed only in isolated tests/local profile, never production.
- `OBSERVE`: collect native signals and assessments without newly blocking existing evidence except for established hard rules.
- `WARN`: prompt retry or route inconclusive evidence to review.
- `ENFORCE`: require configured high-assurance capture policy for selected projects.

The exact implementation can use separate policy settings for attestation, channel and geofence. Do not conflate them.

## 15.2 Gradual activation

1. Enable Android wrapper for a test project and test users.
2. Verify app package/signing and Play Integrity external setup.
3. Run all scenarios in observe mode.
4. Measure GPS accuracy distribution on real devices and representative sites.
5. Tune policy thresholds based on observed field performance.
6. Enable warn/review mode for a small project.
7. Obtain mentor/team acceptance.
8. Enable strict enforcement only where the Android capture app is distributed and supported.

Do not force browser users into an unusable workflow until Android distribution is ready.

## 15.3 Monitoring metrics

Collect privacy-minimized metrics:
- Capture sessions created, expired, cancelled.
- Native vs browser capture channel count.
- Location acquisition success and timeout rates.
- Accuracy distribution buckets.
- Geofence outcomes.
- Mock-location signal rate.
- Play Integrity success/unavailable/failure categories.
- Request hash mismatch/replay detection counts.
- Upload failure/retry rates.
- Median and p95 capture validation latency.
- Review-required rate and top reason codes.

Do not use raw exact coordinates as general analytics labels. Ensure logs and metrics never contain raw Integrity tokens or challenge secrets.

---

# 16. Phased Antigravity execution plan

Antigravity should execute the work in this order. Do not skip Phase 0. Do not jump directly to native UI implementation.

## Phase 0 — Repository and environment audit (read-only first)

Inspect:
- Existing evidence upload routes/services/models.
- EvidenceLocation and EvidenceGeofenceCheck schemas, repository and status enums.
- Current geofence accuracy config and advisory/enforcement behaviour.
- Existing image storage, hash calculation and EXIF stripping order.
- Authentication and Field Engineer authorization.
- Work Package state eligibility for evidence.
- Audit event patterns and immutable constraints.
- Frontend evidence submission components and TanStack query keys.
- React/Vite PWA setup and secure-context assumptions.
- Node/npm/package versions.
- Android/Capacitor/JDK/Gradle/SDK availability.
- Existing app signing/package ID and distribution assumptions.

Deliverable: `docs/security/FIELD-EVIDENCE-INTEGRITY-BASELINE.md` containing verified repository facts, gaps, compatibility risks, and a file-by-file impact map.

Do not modify files in Phase 0.

## Phase 1 — Architecture and API/data contract

- Produce a capture-session state machine.
- Define canonical capture envelope version 1.
- Define assurance levels and reason codes.
- Define exact backend policy decisions.
- Define proposed additive schema changes only where needed.
- Define the React provider interface and Kotlin plugin boundary.
- Define Play Integrity external prerequisites and test strategy.
- Define browser fallback behaviour.
- Define geofence uncertainty algorithm and test cases.

Deliverable: `docs/architecture/ADR-FIELD-CAPTURE-INTEGRITY.md` and an updated implementation checklist.

Stop for internal review if repository facts contradict this blueprint. Do not redesign existing Work Package/reservation rules.

## Phase 2 — Backend capture-session protocol

- Implement secure challenge/session issuance.
- Add expiry and atomic single-use semantics.
- Add idempotency.
- Add authorization and Work Package state checks.
- Add typed capture policy settings.
- Add session status/recovery endpoint.
- Add backend tests before native integration.

Use an additive Alembic migration only if required. Do not run migrations on the development database. Test migrations only against a disposable migration-test database. Never reset or mutate user development data without explicit approval.

## Phase 3 — Backend evidence integrity and geofence verification

- Inspect and integrate into existing upload service.
- Hash incoming bytes and validate envelope digest.
- Implement versioned canonical request-hash verification.
- Implement Play Integrity verifier interface and production server verifier.
- Implement isolated fake verifier for automated tests only.
- Implement accuracy-aware geofence decision using existing zone resolver.
- Persist capture assurance outcome and reason codes.
- Add audit events and secret-safe logging.
- Preserve existing evidence storage, EXIF stripping, checklist and lifecycle.

## Phase 4 — Shared React capture abstraction and PWA path

- Add platform capability detection.
- Implement browser fallback provider.
- Classify as `BROWSER_PWA`.
- Add capture session UI, upload states and validation messages.
- Ensure no false native-attestation claims.
- Keep existing desktop coordination and inspection interfaces intact.

## Phase 5 — Capacitor Android shell

- Add/align Capacitor packages only after compatibility audit.
- Configure Android project using current supported toolchain.
- Bundle local production web assets; do not use arbitrary remote site as the privileged WebView content.
- Confirm auth/session handling, deep links, status bar, file access and permissions.
- Add local custom Kotlin plugin scaffold.
- Build and run minimal Android shell before adding capture features.

If Capacitor v9 is selected, verify the current v9 support policy: Node 24+, Android API 26+, and compatible Android Studio/JDK/Gradle. Do not assume the user's installed Android toolchain meets it.

## Phase 6 — Native CameraX and location implementation

- Implement CameraX strict capture screen.
- Implement fresh location acquisition and bounded sample collection.
- Implement approximate/fine permission handling.
- Implement mock-location signal and monotonic fix-age checks.
- Implement orientation snapshot.
- Return app-private capture file reference and bounded metadata through Capacitor plugin.
- Add temporary-file cleanup.
- Add device instrumentation tests.

## Phase 7 — Play Integrity integration

- Implement provider preparation and Standard request.
- Compute request hash from final capture envelope and exact image digest.
- Send token only to backend.
- Implement server-side verification with secure credentials.
- Implement verdict policy and typed unavailable/error states.
- Document Google Cloud/Play Console configuration and real-test prerequisites.
- Verify real tokens using the intended release/test distribution channel before enabling enforcement.

## Phase 8 — End-to-end evidence integration

- Complete native capture → challenge → image hash → Integrity token → backend verification → geofence result → existing Evidence record → existing EvidenceSubmission workflow.
- Implement offline pending draft if needed, with explicit unverified status.
- Integrate existing QI display with assurance metadata.
- Preserve human decision authority.

## Phase 9 — Hardening, regression and security validation

- Run all backend, frontend, Android and integration tests.
- Run negative and concurrency scenarios.
- Verify privacy/logging and secret handling.
- Verify existing Dynamic/Static Zone, reservation, evidence, inspection and rework regressions.
- Validate on multiple physical Android devices and Android versions within supported range.
- Test browser-only fallback separately.

## Phase 10 — Pilot rollout and final documentation

Create:
- `docs/security/FIELD-EVIDENCE-INTEGRITY-IMPLEMENTATION-REPORT.md`
- Android build/run/setup instructions.
- Play Integrity external configuration checklist.
- Field Engineer user instructions.
- Quality Inspector interpretation guide.
- Test matrix and actual results.
- Known limitations and unsupported devices.
- Rollout/rollback procedure.

Do not mark the feature complete until the final acceptance criteria below are met.

---

# 17. Acceptance criteria — definition of done

## 17.1 Product behaviour

- [ ] Existing React application still works in a normal desktop/mobile browser.
- [ ] Existing PWA behaviour, if already present, remains functional.
- [ ] Capacitor Android shell builds and runs with bundled React assets.
- [ ] Field Engineer can start a capture session only for an authorized eligible Work Package.
- [ ] Strict Android capture uses CameraX and does not expose gallery selection.
- [ ] Native location collection is fresh and reports accuracy, age, provider and permission precision.
- [ ] Mock-location signal is represented accurately where supported.
- [ ] Orientation snapshot is captured when supported and reported unavailable otherwise.
- [ ] Capture UI clearly distinguishes local capture, upload, verification and acceptance.
- [ ] Browser evidence is classified as browser-origin and never called native-attested.

## 17.2 Security and integrity

- [ ] Server-issued challenges are unpredictable, scoped, expiring and single-use.
- [ ] Wrong user/project/Work Package/evidence requirement is rejected.
- [ ] Duplicate/replayed challenges are rejected or return the original idempotent result only for the exact same request.
- [ ] Backend hashes exact incoming bytes independently.
- [ ] Client and backend canonical request digests match.
- [ ] Play Integrity token is verified server-side when configured.
- [ ] Backend verifies requestHash and token timestamp.
- [ ] Missing/inconclusive attestation is never represented as successful verification.
- [ ] Production cannot use the fake test verifier.
- [ ] Raw Integrity tokens, challenge secrets, auth tokens and unnecessary exact coordinates do not appear in logs.
- [ ] Geofence decision accounts for reported location uncertainty and assigned zone snapshot.
- [ ] No claim is made that all spoofing or photograph manipulation is impossible.

## 17.3 Existing product regression

- [ ] Work Package lifecycle remains unchanged.
- [ ] Existing evidence requirement/checklist semantics remain intact.
- [ ] Evidence submission versioning and rework lineage remain intact.
- [ ] Existing SHA-256/object-storage integrity behaviour remains intact.
- [ ] Existing EXIF stripping behaviour remains intact.
- [ ] Dynamic Zone and Static Zone resolution remains intact.
- [ ] Existing reservation and dependency rules remain intact.
- [ ] Existing human Quality Inspector decision remains authoritative.
- [ ] Existing audit immutability remains intact.
- [ ] Payment subsystem remains untouched.

## 17.4 Quality gates

Run repository-defined commands, not invented replacements:
- Backend tests, lint, formatting and type checks.
- Alembic consistency/check.
- Frontend typecheck, lint, unit tests and production build.
- Android unit and instrumentation tests.
- Integration tests with PostGIS and test storage.
- Build Android debug and release variants as appropriate.

Report actual counts and failures. Do not weaken tests, delete assertions, skip failing suites, or claim unrun tests passed.

## 17.5 Operational readiness

- [ ] Development/test/production configurations are distinct.
- [ ] External Play Integrity setup requirements are documented.
- [ ] Device support matrix is documented.
- [ ] Observe → Warn → Enforce rollout is available.
- [ ] Rollback path to existing evidence workflow is documented.
- [ ] Privacy and retention behaviour is documented.

---

# 18. Stop conditions and safety rails

Stop and report instead of guessing if:

1. The current repository no longer matches the previous audit in a way that changes the architecture.
2. Existing evidence upload/storage semantics cannot safely support capture verification without a larger design decision.
3. A proposed change would require rewriting reservation, zone, Work Package or inspection lifecycle logic.
4. Play Integrity credentials/configuration are unavailable. Implement the interface and test mode, but do not fake production verification.
5. Required Android build tooling is missing or incompatible. Report the exact prerequisite and complete backend/web work that remains possible.
6. A migration would touch or risk the development database.
7. A proposed dependency introduces paid usage, a proprietary requirement, or a major licence obligation without approval.
8. A requested guarantee cannot technically be established. State the limitation and implement the strongest honest signal available.

**Database rule:** You may author additive migration files and test them only on a disposable migration-test database. Do not run migrations against the user's development database. Do not reset, seed, truncate or otherwise mutate the development database without explicit authorization.

**Git rule:** Do not run Git operations and do not provide Git instructions.

**No false completion:** A mocked Play Integrity response, a browser GPS result, a client-side hash, an emulator-only camera test, or a UI status badge is not proof that the full feature is complete.

---

# 19. Final Antigravity response format

At completion, report in this structure:

1. **Executive result:** Implemented / Partially implemented / Blocked, with precise reasons.
2. **Repository baseline:** Actual files/models/routes inspected and any differences from the prior audit.
3. **Architecture delivered:** React/PWA, Capacitor, Kotlin plugin, backend verifier, data model and API flow.
4. **Capture protocol:** Challenge lifecycle, canonical envelope, hash boundary, attestation and geofence validation.
5. **Security properties:** What is protected and what remains impossible to guarantee.
6. **Database changes:** Migration names, heads, test database used, and explicit confirmation that development DB was untouched.
7. **Files changed:** Grouped by backend, frontend, Android, tests and documentation.
8. **Test results:** Exact commands, pass/fail counts, physical-device test details, and unrun tests.
9. **External prerequisites:** Play Console/Cloud setup, app signing, credentials and release-channel requirements.
10. **Known limitations:** Browser fallback, older devices, missing sensors, offline capture, untrusted device verdicts, GPS uncertainty.
11. **Acceptance checklist:** Mark each criterion only with evidence.
12. **Next action:** Only items genuinely blocked by external setup or stakeholder decisions.

Do not start a separate redesign or unrelated enhancement. Complete this field evidence integrity feature end to end while preserving the existing InfraPulse product.

---

# 20. Official technical references

The following official documentation was reviewed on 26 December 2026. Re-check versioned documentation and requirements at implementation time.

## Capacitor

1. [Capacitor Support Policy (v9)](https://capacitorjs.com/docs/main/reference/support-policy) — current release/support status, Node and Android requirements.
2. [Capacitor Android](https://capacitorjs.com/docs/android) — Android runtime and project setup.
3. [Capacitor Android Plugin Guide](https://capacitorjs.com/docs/plugins/android) — Java/Kotlin native plugin integration.
4. [Capacitor Security](https://capacitorjs.com/docs/guides/security) — WebView/security practices; confirm route/version in current docs.

## Android camera, location, sensors and storage

5. [CameraX — Capture an image](https://developer.android.com/media/camera/camerax/take-photo) — `ImageCapture` workflow.
6. [Get the current location](https://developer.android.com/develop/sensors-and-location/location/retrieve-current) — Fused Location Provider and fresh location retrieval.
7. [Request location permissions at runtime](https://developer.android.com/develop/sensors-and-location/location/permissions/runtime) — precise/approximate permissions and foreground permission flow.
8. [Android Location API](https://developer.android.com/reference/android/location/Location) — `isMock`, elapsed realtime and accuracy metadata.
9. [Android motion sensors](https://developer.android.com/develop/sensors-and-location/sensors/sensors_motion) — rotation vector and sensor availability.
10. [Android Keystore](https://developer.android.com/privacy-and-security/keystore) — non-exportable key material and key-use restrictions.
11. [Android WorkManager](https://developer.android.com/develop/background-work/background-tasks/persistent) — durable constrained work and retry.

## Google Play Integrity

12. [Play Integrity overview](https://developer.android.com/google/play/integrity/overview) — what integrity signals mean and limitations.
13. [Standard API request](https://developer.android.com/google/play/integrity/standard) — provider preparation, request hash and server verification flow.
14. [Play Integrity setup](https://developer.android.com/google/play/integrity/setup) — Cloud/Play Console setup, quotas and configuration.
15. [Integrity verdicts](https://developer.android.com/google/play/integrity/verdicts) — app/device/account/environment verdict interpretation.
16. [Play Integrity demo](https://developer.android.com/google/play/integrity/demo) — sample test integration.

## Browser/PWA capabilities and limits

17. [W3C Geolocation API](https://www.w3.org/TR/geolocation/) — geolocation accuracy, cached position and `enableHighAccuracy` semantics.
18. [MDN `getUserMedia`](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) — browser media capture and secure-context requirements.

## InfraPulse internal baseline reference

19. `P0-INFRASTRUCTURE-DOMAIN-MODEL-AUDIT.md` — previous repository-grounded audit supplied for this project. Its repository claims must be reverified against the active workspace before implementation.

---

**End of implementation blueprint.**
