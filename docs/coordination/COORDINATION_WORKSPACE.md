# InfraPulse — Coordination, Conflict & Dependency Workspace (Frontend)

**Phase / Week / Day:** Phase 2 / Week 2 / Day 11  
**Route:** `/projects/:projectId/coordination`  
**Navigation Entry:** `Coordination workspace` action link on [ProjectDetailPage.tsx](../../frontend/src/features/projects/ProjectDetailPage.tsx) for any member with `work_package:read` or `reservation:read`.

---

## 1. Architecture & Components

The Coordination Workspace reuses the single application shell (`AppShell`), shared `apiRequest` client, and Leaflet + Geoman map component (`WorkZoneMap`) without duplicating shell chrome or map infrastructure:

- **Main Page Container:** `frontend/src/features/coordination/CoordinationPage.tsx`
- **Work-Request Submission:** `frontend/src/features/coordination/WorkRequestFormPanel.tsx`
- **Conflict & Reservation Result Card:** `frontend/src/features/coordination/ConflictResultCard.tsx`
- **Work-Package & Reservation Ledger:** `frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx`
- **Dependency & Readiness Inspector:** `frontend/src/features/coordination/DependencyReadinessPanel.tsx`
- **Status & UTC Formatting Helpers:** `frontend/src/features/coordination/statusHelpers.ts`
- **Shared Plumbing Extensions:**
  - `frontend/src/services/apiClient.ts` (`ApiError.details` preserves backend `RequestValidationError` / `AppError` details)
  - `frontend/src/components/maps/WorkZoneMap.tsx` (additive `conflictZoneIds`, `blockedZoneIds`, `focusZoneId`, `focusZoneRequestKey`, and `showCoordinationLegend` props)
  - `frontend/src/components/layout/AppShell.tsx` (defaults the Day 4 placeholder right drawer to closed so coordination/zone workspaces utilize full desktop width cleanly)
  - `frontend/src/index.css` (keeps root `html` rem at default scale with `0.875rem` body size so `<1024px` `min-h-11` interactive targets measure exact `44px`; adds `.responsive-table-wrapper` / `.responsive-data-table` card stacking rules)

---

## 2. Backend APIs Consumed & Authority Rules

| Capability | Endpoint | Role / Scope Behavior |
|---|---|---|
| Project metadata & caller role | `GET /api/v1/projects/{project_id}` | Active project membership required (`403` / `404` handled cleanly) |
| Work-zone map geometry | `GET /api/v1/projects/{project_id}/work-zones` | Renders real GeoJSON `MultiPolygon` zones; populates Active Zones selector |
| Activity catalog | `GET /api/v1/projects/{project_id}/activities` | Populates Active Activities selector (`is_active === true`) |
| Work-request submission | `POST /api/v1/projects/{project_id}/work-packages` | Shown strictly for `CONTRACTOR_SUPERVISOR` when `project.status === 'ACTIVE'`; omits `contractor_id` and `status`; converts `datetime-local` values to UTC ISO-8601 (`toISOString()`) |
| Work-package overview & detail | `GET /api/v1/projects/{project_id}/work-packages` & `/{work_package_id}` | Backend scopes `CONTRACTOR_SUPERVISOR` (own contractor) and `FIELD_ENGINEER` (assigned packages); `PROJECT_ADMINISTRATOR` & `QUALITY_INSPECTOR` project-wide |
| Reservation overview | `GET /api/v1/projects/{project_id}/reservations` | Project-scoped reservation ledger with `CONFIRMED` / `CANCELLED` filter |
| Dependency & readiness graph | `GET /api/v1/projects/{project_id}/work-packages/{work_package_id}/dependencies` | Displays persisted readiness (`has_confirmed_reservation`, `blocking_predecessors`, accepted ratio), incoming predecessors, and downstream successors |
| Add / remove prerequisites | `POST .../dependencies`, `DELETE .../dependencies/{predecessor_id}` | Controls shown strictly for `PROJECT_ADMINISTRATOR` on `ACTIVE` projects; all cycle (`409 DEPENDENCY_CYCLE_DETECTED`) and edge checks remain server-side |

### HTTP 201 `BLOCKED` vs `CLEAR` & Geometry Integrity
- `POST /api/v1/projects/{project_id}/work-packages` returns HTTP `201` for both `CLEAR` and `BLOCKED` outcomes. The UI inspects `conflict_check.outcome`:
  - `CLEAR` renders **Reservation Confirmed** in Survey Blue (`#315A73`) — never Approval Pine (`#276247`), which remains reserved strictly for human-signed QA `ACCEPTED` states.
  - `BLOCKED` renders the Hazard Crimson (`#A8323A`) **RESERVATION CONFLICT** card listing `work_package.status = REQUESTED`, `reservation = NONE`, `reason_code`, and every competing reservation across all three dimensions (spatial intersection, UTC window overlap, activity compatibility).
- Because reservation/conflict API DTOs return `work_zone_id` without inline overlap intersection sub-geometry, `WorkZoneMap` renders only real `WorkZoneFeature` polygons fetched from `GET /work-zones`. If a conflict references a zone whose GeoJSON is unavailable in `zones`, **`Focus Overlap on Map`** is omitted and replaced with a text fallback notice so geometry is never fabricated client-side.

---

## 3. API Capabilities & Known Limitations

- Work-package list responses (`WorkPackageListResponse`) do not embed inline `readiness` blocker counts for every row; detailed readiness & predecessor blockers are retrieved per inspected package via `GET /work-packages/{work_package_id}/dependencies`.
- Reservation list responses (`ReservationListResponse`) omit contractor metadata and inline GeoJSON snapshots; geographic context reuses persisted `WorkZoneFeature` geometries returned by `GET /work-zones`.
- Reservation cancellation and `/work-packages/{id}/impact-graph` endpoints remain deferred per Day 11 negative constraints (not simulated client-side).
