# InfraPulse — Backend API Reference

Back to [README](../../README.md) · Related: [Local Setup](../development/LOCAL-SETUP.md) · [Environment Configuration](../development/ENVIRONMENT-CONFIGURATION.md) · [Database Guide](../database/DATABASE-GUIDE.md)

This reference documents **every registered FastAPI endpoint** verified directly from `app.openapi()` (`76` unique paths, `92` HTTP operations, `158` OpenAPI component schemas) and the 16 router modules under `backend/app/api/v1/routers/`.

---

## 1. Live Interactive Documentation (Source of Truth)

When `APP_ENV` is **not** `production`, FastAPI generates live interactive OpenAPI documentation directly from the running backend code:

- **Swagger UI:** `http://localhost:8000/api/v1/docs`
- **ReDoc:** `http://localhost:8000/api/v1/redoc`
- **OpenAPI JSON:** `http://localhost:8000/api/v1/openapi.json`

Use Swagger UI to inspect exact field-level Pydantic request/response schemas and try authenticated requests. The static tables below summarize the verified contract, authorization rules, and route locations.

---

## 2. Authentication, Headers & Error Envelope

### Authentication Model
- **Access token:** Short-lived HS256 JWT passed as `Authorization: Bearer <access_token>`. Stored in React memory (not `localStorage`).
- **Refresh session:** Rotating opaque token stored in an `HttpOnly` cookie (`AUTH_REFRESH_COOKIE_NAME`, default `infrapulse_refresh_token`, path `/api/v1/auth`). Cookie-authenticated `POST /auth/refresh` and `POST /auth/logout` enforce origin checks against `CORS_ORIGINS` + `FRONTEND_BASE_URL`.
- **Server-side RBAC:** Every protected route queries PostgreSQL for active membership, role, contractor scope, and (where applicable) assigned engineer. JWT role claims are never trusted on their own.
- **Correlation ID:** Clients may pass `X-Request-ID`; responses always echo `X-Request-ID`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: same-origin`.

### Standard JSON Error Envelope
Implemented in `backend/app/api/v1/error_handlers.py`:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed.",
    "details": [
      { "code": "MISSING", "message": "Field required", "field": "body.title" }
    ],
    "request_id": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

Common HTTP status codes: `400` (`BAD_REQUEST`), `401` (`UNAUTHENTICATED`), `403` (`FORBIDDEN`), `404` (`NOT_FOUND`), `409` (`CONFLICT` — e.g. reservation overlap or invalid state transition), `413` (`PAYLOAD_TOO_LARGE`), `415` (`UNSUPPORTED_MEDIA_TYPE`), `422` (`VALIDATION_ERROR`), `429` (rate limited), `500` (`INTERNAL_ERROR`), `503` (e.g. `AI_INSPECTION_DISABLED`).

### Operations by Tag
`health` (2) · `auth` (6) · `invitations` (3) · `platform-admin` (12) · `projects` (6) · `memberships` (6) · `contractors` (7) · `work-zones` (7) · `static-zones` (3) · `activities` (5) · `work-packages` / `reservations` (11) · `dependencies` (5) · `evidence` (13) · `ai-inspection` (3) · `inspection` (2) · `audit` (1). *(Total = 92 operations across 76 paths.)*

---

## 3. Health & System (`main.py`, `routers/health.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Root liveness probe used by Docker healthcheck (`{"status":"ok","service":"InfraPulse API"}`). |
| `GET` | `/api/v1/health` | Public | API v1 liveness check (`status`, `service`, `environment`, `vision_enabled`). Note: `vision_enabled` reflects legacy ONNX flag `VISION_ENABLED`, not cloud AI. |

---

## 4. Authentication & Sessions (`routers/auth.py`)

| Method | Path | Auth | Purpose / Key Rules |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | Public (rate-limited) | Verify email + Argon2id password; return bearer `access_token`, user summary, and set `HttpOnly` refresh cookie. |
| `POST` | `/api/v1/auth/refresh` | Refresh cookie + Origin check | Rotate refresh session cookie and return a fresh JWT access token. Returns `401` if missing/revoked/expired. |
| `POST` | `/api/v1/auth/logout` | Bearer JWT | Increment `token_version` and revoke refresh sessions for current user. |
| `GET` | `/api/v1/auth/me` | Bearer JWT | Return authenticated user profile, platform roles, and active project memberships. |
| `PATCH` | `/api/v1/auth/me` | Bearer JWT | Update permitted profile fields (e.g., `display_name`). |
| `POST` | `/api/v1/auth/change-password` | Bearer JWT | Verify current password, update Argon2id hash (12–128 chars), and revoke prior tokens. |

Synthetic login example:
```json
// POST /api/v1/auth/login
{ "email": "admin@infrapulse.example.com", "password": "<your-password>" }
```

---

## 5. Invitations (`routers/invitations.py`)

| Method | Path | Auth | Purpose / Key Rules |
|---|---|---|---|
| `POST` | `/api/v1/invitations/preview` | Public (rate-limited) | Validate single-use invitation token passed in POST body (never query string) and return sanitized metadata. |
| `POST` | `/api/v1/invitations/register-and-accept` | Public (rate-limited) | Create an invitation-only account and atomically accept `PROJECT_ADMINISTRATOR` invitation. |
| `POST` | `/api/v1/invitations/accept` | Bearer JWT | Accept a pending invitation as the authenticated matching-email user. |

---

## 6. Platform Administration (`routers/platform_admin.py`)

All endpoints require installation-wide `PLATFORM_ADMINISTRATOR` membership (`user_platform_roles`).

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/platform-admin/projects` | `platform:project:list` | List projects across the installation with admin/invitation counts. |
| `POST` | `/api/v1/platform-admin/projects` | `platform:project:create` | Atomically create a project and assign or invite its initial `PROJECT_ADMINISTRATOR`. |
| `GET` | `/api/v1/platform-admin/projects/{project_id}` | `platform:project:list` | Retrieve installation-level project overview, administrators, and invitations. |
| `POST` | `/api/v1/platform-admin/projects/{project_id}/admins` | `platform:project:manage` | Assign an existing active user as `PROJECT_ADMINISTRATOR`. |
| `POST` | `/api/v1/platform-admin/projects/{project_id}/archive` | `platform:project:manage` | Archive a project when no open work packages or confirmed reservations remain. |
| `POST` | `/api/v1/platform-admin/projects/{project_id}/invitations` | `platform:project:manage` | Issue a single-use `PROJECT_ADMINISTRATOR` invitation (SMTP if enabled, otherwise manual link). |
| `POST` | `/api/v1/platform-admin/projects/{project_id}/invitations/{invitation_id}/revoke` | `platform:project:manage` | Revoke a pending invitation before acceptance. |
| `GET` | `/api/v1/platform-admin/users` | `platform:project:list` | List active users eligible for Project or Platform Admin assignment. |
| `GET` | `/api/v1/platform-admin/platform-admins` | `platform:admin:manage` | List active `PLATFORM_ADMINISTRATOR` assignments. |
| `POST` | `/api/v1/platform-admin/platform-admins` | `platform:admin:manage` | Grant `PLATFORM_ADMINISTRATOR` to an active user. |
| `DELETE` | `/api/v1/platform-admin/platform-admins/{user_id}` | `platform:admin:manage` | Revoke `PLATFORM_ADMINISTRATOR` (refuses revoking the last active admin). |
| `GET` | `/api/v1/platform-admin/audit-events` | `platform:audit:read` | Query sanitized system-level and installation-wide audit events. |

---

## 7. Projects & Zone Mode (`routers/projects.py`)

| Method | Path | Auth / Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects` | Bearer JWT | List projects where the user holds an active project membership. |
| `GET` | `/api/v1/projects/{project_id}` | Active project member | Return project detail summary (`status`, `zone_mode`, membership info). |
| `PATCH` | `/api/v1/projects/{project_id}` | `project:manage` (`PA`) | Update permitted project metadata. |
| `POST` | `/api/v1/projects/{project_id}/archive` | `project:manage` (`PA`) | Safely archive project when no active work remains. |
| `GET` | `/api/v1/projects/{project_id}/zone-mode/validate` | `project:manage` (`PA`) | Validate switching between `DYNAMIC` and `STATIC` zone modes. |
| `PATCH` | `/api/v1/projects/{project_id}/zone-mode` | `project:manage` (`PA`) | Switch project `zone_mode` (`DYNAMIC` ↔ `STATIC`), preserving both zone datasets. |

---

## 8. Memberships & Contractors (`routers/memberships.py`, `routers/contractors.py`)

### Memberships
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/memberships` | `membership:read` (`PA`) | List project role memberships. |
| `GET` | `/api/v1/projects/{project_id}/memberships/assignable-users` | `membership:manage` (`PA`) | List active provisioned users selectable for assignment. |
| `GET` | `/api/v1/projects/{project_id}/memberships/assignable-contractors` | `membership:manage` (`PA`) | List active contractors selectable for contractor-scoped roles. |
| `POST` | `/api/v1/projects/{project_id}/memberships` | `membership:manage` (`PA`) | Assign user to a project role or reactivate a prior membership. |
| `PATCH` | `/api/v1/projects/{project_id}/memberships/{membership_id}` | `membership:manage` (`PA`) | Update role, contractor link, or active status. |
| `DELETE` | `/api/v1/projects/{project_id}/memberships/{membership_id}` | `membership:manage` (`PA`) | Soft-deactivate membership while retaining audit history. |

### Contractors
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/contractors` | `contractor:read` | List contractors associated with the project. |
| `GET` | `/api/v1/projects/{project_id}/contractors/available` | `project:manage` (`PA`) | List globally active contractors available to attach. |
| `POST` | `/api/v1/projects/{project_id}/contractors` | `project:manage` (`PA`) | Attach existing global contractor or reactivate its link. |
| `POST` | `/api/v1/projects/{project_id}/contractors/create-and-associate` | `project:manage` (`PA`) | Atomically create global contractor and link to project. |
| `PATCH` | `/api/v1/projects/{project_id}/contractors/{contractor_id}` | `project:manage` (`PA`) | Deactivate or reactivate contractor participation in this project. |
| `DELETE` | `/api/v1/projects/{project_id}/contractors/{contractor_id}` | `project:manage` (`PA`) | Soft-deactivate contractor association. |
| `PATCH` | `/api/v1/projects/{project_id}/contractors/{contractor_id}/profile` | `project:manage` (`PA`) | Update global contractor profile (only when exclusively associated with this project). |

---

## 9. Work Zones & Static Zones (`routers/work_zones.py`, `routers/static_zones.py`)

All geometries are validated on the backend as non-empty, valid **GeoJSON `MultiPolygon` in SRID 4326** and stored with PostGIS GiST indexes.

### Dynamic Work Zones & Spatial Analysis (`work-zones`)
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/work-zones` | `work_zone:read` | List zones as GeoJSON `FeatureCollection` for active or inspected mode. |
| `GET` | `/api/v1/projects/{project_id}/work-zones/{zone_id}` | `work_zone:read` | Fetch single Dynamic or Static zone as GeoJSON `Feature`. |
| `POST` | `/api/v1/projects/{project_id}/work-zones` | `work_zone:manage` (`PA`) | Create new `DRAFT` work zone. |
| `PATCH` | `/api/v1/projects/{project_id}/work-zones/{zone_id}` | `work_zone:manage` (`PA`) | Update name or geometry of an editable `DRAFT` zone. |
| `PATCH` | `/api/v1/projects/{project_id}/work-zones/{zone_id}/status` | `work_zone:manage` (`PA`) | Transition status (`DRAFT` → `ACTIVE` → `SUSPENDED` / `ARCHIVED`). |
| `POST` | `/api/v1/projects/{project_id}/work-zones/{zone_id}/spatial-analysis` | `work_zone:read` | Analyze spatial relationships and overlap areas against same-mode zones (PostGIS). |
| `POST` | `/api/v1/projects/{project_id}/work-zones/{zone_id}/proximity-analysis` | `work_zone:read` | Proximity search, boundary-to-boundary distance, and temporary buffer analysis. |

### Static Zones (`static-zones`)
| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/static-zones` | `work_zone:read` | List predefined, boundary-immutable Static Zones in any project mode. |
| `POST` | `/api/v1/projects/{project_id}/static-zones` | `work_zone:manage` (`PA`) | Register a predefined immutable Static Zone. |
| `PATCH` | `/api/v1/projects/{project_id}/static-zones/{static_zone_id}/activation` | `work_zone:manage` (`PA`) | Activate or deactivate a Static Zone without altering its geometry. |

---

## 10. Activities & Compatibility (`routers/activities.py`)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/activities` | `project:read` | List effective activity catalogue (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`, etc.). |
| `GET` | `/api/v1/projects/{project_id}/activity-compatibility` | `project:read` | List symmetric compatibility rules (`COMPATIBLE` / `INCOMPATIBLE`). |
| `GET` | `/api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}/impact` | `project:read` | Preview overlapping confirmed reservations affected by a rule pair. |
| `PUT` | `/api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}` | `project:manage` (`PA`) | Idempotently set a symmetric compatibility rule (missing rules fail closed as `ACTIVITY_RULE_UNCONFIGURED` during conflict checks). |
| `DELETE` | `/api/v1/projects/{project_id}/activity-compatibility/{activity_a_id}/{activity_b_id}` | `project:manage` (`PA`) | Remove a project compatibility rule. |

---

## 11. Work Packages, Reservations & Execution (`routers/work_packages.py`)

**Isolation:** `CONTRACTOR_SUPERVISOR` sees/manages only own contractor's packages; `FIELD_ENGINEER` sees/executes only assigned packages.  
**3D Conflict Rule:** Conflict iff (a) `ST_Intersects` (boundary contact counts), (b) half-open UTC overlap (`existing_start < requested_end AND requested_start < existing_end`), and (c) `activity_compatibility.rule = 'INCOMPATIBLE'`. Mutations revalidate under `pg_advisory_xact_lock` (namespace `2001`).

| Method | Path | Role / Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/work-packages` | `work_package:read` | List authorised packages respecting contractor/engineer scope. |
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}` | `work_package:read` | Get a single authorised work package. |
| `GET` | `/api/v1/projects/{project_id}/work-packages/assignable-engineers` | `PA`, `CS` | List active `FIELD_ENGINEER` users eligible for assignment. |
| `POST` | `/api/v1/projects/{project_id}/work-packages` | `CONTRACTOR_SUPERVISOR` | Submit work request and run transactional 3D reservation conflict check. |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/reservation` | `CONTRACTOR_SUPERVISOR` | Reserve a non-conflicting slot for an existing `REQUESTED` package. |
| `PATCH` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/assign` | `PA`, `CS` | Assign, reassign, or clear a `FIELD_ENGINEER` (contractor-scoped for `CS`). |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/start` | `FIELD_ENGINEER` (assigned) | Transition `READY_TO_START` → `IN_PROGRESS`. |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/submit-for-evidence` | `FIELD_ENGINEER` (assigned) | Transition `IN_PROGRESS` → `EVIDENCE_PENDING`. |
| `GET` | `/api/v1/projects/{project_id}/reservations` | `reservation:read` | List reservations scoped to authorised project/role. |
| `POST` | `/api/v1/projects/{project_id}/reservations/check` | `CONTRACTOR_SUPERVISOR` | Advisory 3D conflict preview (no DB write). |
| `POST` | `/api/v1/projects/{project_id}/reservations/{reservation_id}/cancel` | `PA`, `CS` | Atomically cancel an eligible confirmed reservation and its work package. |

---

## 12. Task Dependencies & Readiness (`routers/dependencies.py`)

Dependent packages cannot enter `READY_TO_START` or `IN_PROGRESS` until every mandatory predecessor is `ACCEPTED`.

| Method | Path | Role / Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/dependencies` | `work_package:read` | Inspect predecessor/successor edges and readiness state. |
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/readiness` | `work_package:read` | Read persisted readiness and blocking prerequisites. |
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/impact-graph` | `work_package:read` | Retrieve full upstream/downstream dependency impact graph. |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{successor_id}/dependencies` | `project:manage` (`PA`) | Add directed prerequisite edge (cycle-checked under lock namespace `2002`). |
| `DELETE` | `/api/v1/projects/{project_id}/work-packages/{successor_id}/dependencies/{predecessor_id}` | `project:manage` (`PA`) | Remove prerequisite edge and re-evaluate successor readiness. |

---

## 13. Evidence, Checklists, Geofencing & Rework (`routers/evidence.py`)

Raw photos remain in private SeaweedFS (`infrapulse-evidence`). PostgreSQL stores object keys, metadata, SHA-256 checksums, capture-location provenance, and advisory PostGIS geofence checks.

| Method | Path | Role / Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/checklist` | `evidence:read` | Retrieve activity evidence requirements and server-calculated completeness. |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence` | `FIELD_ENGINEER` (assigned) | Multipart JPEG/PNG upload, EXIF/pixel validation, SeaweedFS storage, optional location metadata & geofence check. |
| `GET` | `/api/v1/projects/{project_id}/evidence/{evidence_id}/content` | `evidence:read` | Stream stored photo after RBAC and SHA-256 integrity verification (`nosniff`). |
| `GET` | `/api/v1/projects/{project_id}/evidence/{evidence_id}/geofence` | `evidence:read` | Read advisory PostGIS geofence evaluation status and history. |
| `POST` | `/api/v1/projects/{project_id}/evidence/{evidence_id}/geofence/re-evaluate` | `PA`, `QI` | Re-evaluate location against current assigned zone polygon. |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/submit-for-inspection` | `FIELD_ENGINEER` (assigned) | Verify complete mandatory checklist and transition `EVIDENCE_PENDING` → `UNDER_INSPECTION`. |
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence/history` | `evidence:read` | List chronological submission cycles and linked human decisions. |
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-timeline` | `evidence:read` | Chronological persisted inspection timeline for one work package. |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/reopen-for-rework` | `FIELD_ENGINEER` (assigned) | Supersede `REWORK_REQUIRED` submission and start fresh `DRAFT` cycle (`REWORK_REQUIRED` → `EVIDENCE_PENDING`). |
| `GET` | `/api/v1/projects/{project_id}/activities/{activity_type_id}/evidence-requirements` | `project:read` | List global baseline, project overrides, and effective checklist requirements. |
| `POST` | `/api/v1/projects/{project_id}/activities/{activity_type_id}/evidence-requirements` | `PROJECT_ADMINISTRATOR` | Create project-specific requirement or baseline override. |
| `PATCH` | `/api/v1/projects/{project_id}/evidence-requirements/{requirement_id}` | `PROJECT_ADMINISTRATOR` | Edit or toggle a project-specific requirement. |
| `DELETE` | `/api/v1/projects/{project_id}/evidence-requirements/{requirement_id}` | `PROJECT_ADMINISTRATOR` | Soft-deactivate a project-specific requirement. |

---

## 14. Advisory AI Screening (`routers/ai_inspection.py`)

Returns `is_advisory: true` on every response. Never changes `work_packages.status` or `human_decisions`. Returns `503 AI_INSPECTION_DISABLED` when `AI_INSPECTION_ENABLED=false` on manual trigger.

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/ai-screening` | `evidence:read` | Batched advisory AI screening summary across a package's evidence items. |
| `GET` | `/api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening` | `evidence:read` | Full advisory screening history, criterion findings, and `routing_metadata` for one evidence photo. |
| `POST` | `/api/v1/projects/{project_id}/evidence/{evidence_id}/ai-screening` | `ai_screening:run` (`PA`, `QI`) | Trigger explicit advisory screening (Chain A classifier + optional Chain B explanation). Reuses identical completed runs under advisory lock `2003` when deduplicated. |

Synthetic partial response snippet:
```json
{
  "is_advisory": true,
  "provider_id": "google_gemini",
  "model_name": "gemini-decision-2",
  "status": "COMPLETED",
  "routing_metadata": {
    "explanation_status": "COMPLETED",
    "explanation_provider_id": "google_gemini",
    "explanation_model_name": "gemini-3.5-flash-lite",
    "explanation_prompt_version": "gemini-explanation-prompt-v2"
  },
  "criterion_findings": [
    {
      "criterion_id": "UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY",
      "outcome": "VISIBLE_ISSUE",
      "classification_consistency": "SUPPORTS_CLASSIFICATION",
      "visual_observation": "Open trench appears to show conduit without visible warning tape."
    }
  ]
}
```

---

## 15. Human Inspection Decisions (`routers/inspection.py`)

| Method | Path | Role / Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-decisions` | `work_package:read` | Read recorded immutable human decisions (`ACCEPTED` / `REWORK_REQUIRED`). |
| `POST` | `/api/v1/projects/{project_id}/work-packages/{work_package_id}/inspection-decision` | `QUALITY_INSPECTOR` only | Record binding `ACCEPTED` or `REWORK_REQUIRED` decision atomically. `ACCEPTED` re-evaluates dependent successor packages (`BLOCKED` → `READY_TO_START`). |

---

## 16. Project Audit Trail (`routers/audit.py`)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/projects/{project_id}/audit-events` | `audit:read` (`PA`, `QI`) | Paginated, sanitized append-only audit log with filters (work package, action, actor, submission ID, UTC/IST date bounds). Returns `403` for `CONTRACTOR_SUPERVISOR` and `FIELD_ENGINEER`. |
