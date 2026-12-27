# Field evidence integrity baseline

Phase 4 — Week 4 · Workstream 0 · Before the capture migration

The project brief authorizes an Android wrapper around the existing React interface. Earlier MVP exclusions still apply to standalone native product screens, tracking, reservation changes and automatic approvals.

## Existing behavior

* In backend/app/api/v1/routers/evidence.py, POST /api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence takes file, requirement_id and optional location_metadata. EvidenceService checks project writability, active FIELD_ENGINEER, contractor association, assignment, EVIDENCE_PENDING and effective activity requirements. It repeats the checks under reservation and dependency locks. EvidenceRepository creates or reuses the draft EvidenceSubmission. Submitted snapshots and superseded rework cycles have separate semantics.
* storage/image_processor.py reads 64 KiB chunks with a 10 MiB default limit. It validates signatures, MIME and Pillow decoding, limits axes to 4096 and pixels to 16,777,216, corrects orientation and strips metadata. Evidence.sha256 covers normalized private object bytes. The S3 write precedes metadata and EVIDENCE_UPLOADED commit. Database failure triggers compensating deletion. Authorized downloads check SHA-256.
* EvidenceLocation stores one reported WGS84 point, capture method, provenance, accuracy, timestamps and status. schemas/evidence.py and services/evidence_location_validator.py require aware times, allow 5 minutes future skew and 24 hours past, and bound capture relative to fix to −60 through +300 seconds. Existing photos cannot claim a known shutter time.
* GeofenceService separately appends advisory EvidenceGeofenceCheck after commit. GeofenceRepository already uses ST_Covers and geography distance to ST_Boundary, a geometry digest, 4326 validity checks and both zone modes. The default accuracy ceiling is 100 m. ZoneResolverService resolves composite references. No duplicate polygons are needed.
* frontend/src/features/coordination/EvidenceChecklistPanel.tsx manages in-memory drafts, authenticated viewers, upload progress and TanStack checklist/history invalidations. EvidenceCaptureComposer.tsx uses a browser camera stream, device location and file input. HumanInspectionPanel.tsx shows the existing location summary. services/workPackageApi.ts posts through apiClient.ts with bearer authentication and credentialed refresh. Vite proxies /api/v1 during development. No installed Capacitor, Android app, application ID, signing config, service worker or web manifest found.
* Regression coverage includes test_evidence_storage_and_checklist, test_evidence_location, test_geofence_verification, test_dual_mode_zones, test_human_inspection_decisions, EvidenceCaptureComposer and EvidenceLocationPersistence. No challenge, native capture or Google verdict tests found.

## Tooling and impact

Alembic head a9d4e2f7c105 by scripts only. No development database probe. FastAPI 0.165.1, SQLAlchemy 2.1.9, GeoAlchemy2 0.21.0, Pydantic 2.14.4, Pillow 12.3.0, Boto3 1.44.18 and google-auth 2.63.7 installed. Node 24.21.0, npm 12.0.2, package ranges React ^19.3.1, Vite ^8.4.0, TypeScript ~6.0.3, Query ^5.108.4. Java 25.0.4, Gradle path 9.2.1, Studio build AI-261.23567.138.2611.15646644, SDK 34/35, build tools 35.0.0 and 36.1.0. One ADB target reports API 35. Capacitor 9 requires a newer compile SDK. Play release identity and HTTPS deployment are external inputs.

Extend the router, evidence service/DTO, bounded reader and settings. Add a session model, migration, policy, verifier, tests and update the migration head assertion with its exact parent. Extend the checklist and inspector with a shared provider and add the local Android project. Key risks are duplicate finalization, stale assignment during external calls, inaccurate legacy labels, cross-origin refresh cookies, privileged WebView navigation and release signing. Preserve legacy mode and independent QA decisions.
