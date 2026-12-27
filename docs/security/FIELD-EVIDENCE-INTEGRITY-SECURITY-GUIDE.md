# Operating field capture

Phase 4 — Week 4. Keep strict enforcement off until field sign-off.

See [Google Play and physical-device pilot](../android-capacitor/PLAY-INTEGRITY-AND-PHYSICAL-DEVICE-PILOT.md) for the exact build commands, same-site WebView origin, backend environment, internal-track setup and test sequence.

## Configuration

Pass FIELD_CAPTURE to the backend as one JSON object. Pydantic rejects unknown fields. Do not put service credentials in this value. The default is disabled. Empty projects selects all projects, so set an explicit list of canonical UUID strings for a pilot. Example for a single illustrative project:

```json
{
  "enabled": true,
  "projects": ["00000000-0000-4000-8000-000000000001"],
  "version": "pilot-1",
  "android_required": false,
  "geofence": "OBSERVE",
  "attestation": "OBSERVE",
  "google": false,
  "package": "com.infrapulse.field",
  "ttl_s": 300,
  "preferred_m": 15,
  "maximum_m": 25,
  "margin_m": 0,
  "age_ms": 10000,
  "samples": 3,
  "timeout_ms": 25000,
  "interval_ms": 800,
  "token_age_s": 120
}
```

1. Apply the additive migration through normal release controls before serving the new code. Record every policy change with operator, time and rationale in the deployment audit system. Bump version. Session events record version, actor, scope and decision. Changes invalidate outstanding captures. Finish existing drafts before switching.
2. OBSERVE retains legacy uploads and marks lower assurance for human review. WARN adds retry guidance. Review mock signals, age, accuracy, boundary uncertainty, service failures and rejection rates by coarse groups. Never export raw GPS, tokens, request bodies, file bytes or one-time challenges to telemetry.
3. For a real Play test set google true in OBSERVE with a scoped staging project and the configured server identity. Only after device testing, set attestation and geofence to ENFORCE and android_required true. This closes legacy and browser paths. The server checks evidence again when counting mandatory items for inspection. A channel-only restriction also requires device integrity. No manual bypass of a hard rejection exists. If service fails, keep the pending draft until expiry or retry with a new capture.
4. Roll back by disabling FIELD_CAPTURE in a controlled deployment. Preserve the table and audit records. Explain the return to lower assurance to the field team. Never relabel historical evidence.

## External verification

Register the final application ID in Play Console. Configure Play App Signing, enable the Play Integrity API in a dedicated Cloud project and link that project in Play Console. Check quota and use an internal testing track with the intended Play signing certificate. Provision backend-only Application Default Credentials for the linked project's service identity. Prefer workload identity. Restrict outbound verification to Google over HTTPS and exclude token requests from body logging. Set the public project number at Android build time. Supply certificates as an optional list of base64url SHA-256 signing digests, including approved rotating keys. Never bundle service JSON. Use separate projects and identities for staging and production. Keep Play test responses out of real pilots.

The Standard request binds the digest to the app request. Backend verification expects the package, PLAY_RECOGNIZED and an exact MEETS_DEVICE_INTEGRITY array entry. The policy does not require strong integrity. Missing verdicts do not qualify. Test doubles live under tests only. Treat device time, accuracy, coordinates, orientation and mock detection as signals. Even a successful check cannot prove the scene, camera exposure time or true physical position.

See [Google setup](https://developer.android.com/google/play/integrity/setup), [Standard requests](https://developer.android.com/google/play/integrity/standard) and [verdicts](https://developer.android.com/google/play/integrity/verdicts).

## Privacy and recovery

Use HTTPS, no request-body logging at the gateway and a bounded multipart size above the configured file cap. Restrict database access. Precise positions stay in the evidence location record. Retain linked assessments with evidence under project retention rules. Challenge digests, policy snapshots and failed sessions are operational records. Review expired unlinked records for authorized retention cleanup. Never purge audit events. No background tracking, motion history or persistent device identifiers are needed.

After interruption, open the same assignment and requirement under the same account. Check receipt before resending. Use the original draft for retry. Browser drafts only survive while mounted. Android needs an online challenge and online verification. Expiry requires recapture. An inspector reviews provenance alongside the advisory check and the image. The inspector alone signs acceptance or requests rework.
