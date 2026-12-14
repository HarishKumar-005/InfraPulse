# InfraPulse — Geospatial Work-Zone Geometry & Map Architecture

**Status:** Phase 1 / Week 1 / Day 7 Baseline  
**Authoritative implementation:**
- ORM Model & Constraints: `backend/app/models/work_zone.py`
- Schemas & GeoJSON/BBox Validators: `backend/app/schemas/work_zone.py`
- Spatial Repository: `backend/app/repositories/work_zone_repository.py`
- Service & Lifecycle State Machine: `backend/app/services/work_zone_service.py`
- REST Router: `backend/app/api/v1/routers/work_zones.py`
- Map Component & Workspace UI: `frontend/src/components/maps/WorkZoneMap.tsx`, `frontend/src/features/work-zones/WorkZonesPage.tsx`, `frontend/src/config/mapConfig.ts`

---

## 1. PostGIS Geometry Model

Work zones are persisted in `work_zones` (created in Day 3 revision `d0cbec7f6c49` with zero schema modifications required in Day 7):

- Column `geometry`: GeoAlchemy2 `Geometry(geometry_type='MULTIPOLYGON', srid=4326, dimension=2, spatial_index=False)` (`NOT NULL`).
- Database `CHECK` constraints:
  - `ck_work_zones_work_zone_geometry_multipolygon`: `GeometryType(geometry) = 'MULTIPOLYGON'`
  - `ck_work_zones_work_zone_geometry_srid_4326`: `ST_SRID(geometry) = 4326`
  - `ck_work_zones_work_zone_geometry_non_empty`: `NOT ST_IsEmpty(geometry)`
  - `ck_work_zones_work_zone_geometry_valid`: `ST_IsValid(geometry)`
- Named spatial index: `ix_work_zones_geometry_gist` (`USING gist (geometry)`).

---

## 2. SRID 4326 Coordinate Conventions

- Canonical coordinate reference system: **WGS 84 (`EPSG:4326`)**.
- GeoJSON positions follow strict **`[longitude, latitude]`** ordering:
  - Longitude bounded to `[-180, 180]`
  - Latitude bounded to `[-90, 90]`
- Never swap `[latitude, longitude]` across API payloads. Leaflet internally renders `[lat, lng]`, and `L.geoJSON` / `layer.toGeoJSON()` handles bidirectional conversion safely.

---

## 3. GeoJSON API Format

- **`GET /api/v1/projects/{project_id}/work-zones`** returns a standard GeoJSON **`FeatureCollection`** (`{ "type": "FeatureCollection", "features": [...] }`).
- **`GET /{zone_id}`**, **`POST`**, **`PATCH`**, and **`PATCH /{zone_id}/status`** return a GeoJSON **`Feature`** (`{ "type": "Feature", "id": "<uuid>", "geometry": { "type": "MultiPolygon", ... }, "properties": { id, project_id, name, status, suspension_reason, created_by, created_at, updated_at } }`).
- `GET /work-zones` supports `?status=<DRAFT|ACTIVE|SUSPENDED|ARCHIVED>` and `?bbox=minLon,minLat,maxLon,maxLat` spatial filtering.

---

## 4. Geometry Normalization & Precision

- Incoming requests accept GeoJSON `Polygon` or `MultiPolygon` (`GeoJsonPolygonGeometry`).
- PostGIS normalizes via `ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326))` so single polygons seamlessly convert to `MultiPolygon` before DB persistence.
- API serialization uses `ST_AsGeoJSON(geometry, 15)` to preserve IEEE-754 float64 coordinate precision without boundary-distorting rounding.

---

## 5. Authoritative Geometry Validation Rules

Two-tier validation protects PostgreSQL:
1. **Pydantic structural check (`backend/app/schemas/work_zone.py`):** Rejects unsupported geometry types (`Point`, `LineString`, etc.), booleans/non-numeric strings, `NaN`/`Infinity`, out-of-range WGS84 bounds, empty coordinate arrays, rings with `< 4` positions, unclosed rings, and oversized payloads (`> 5000` vertices / `> 512 KB`).
2. **PostGIS topological validation (`WorkZoneRepository.validate_and_normalize_geometry`):** Runs `ST_IsEmpty`, `ST_SRID`, `GeometryType`, `ST_IsValid`, and `ST_IsValidReason` prior to inserting or updating rows. Invalid self-intersecting rings and topological errors fail with HTTP `422 INVALID_GEOMETRY` and never mutate `work_zones` or silently repair boundaries.

---

## 6. GiST Spatial Index & Intersection Foundation

Queries in `WorkZoneRepository` never wrap `WorkZone.geometry` in SRID transformations, ensuring PostgreSQL leverages `ix_work_zones_geometry_gist`:
- `list_for_project(..., bbox=...)` uses `WorkZone.geometry.intersects(func.ST_MakeEnvelope(..., 4326))`.
- `list_intersecting_geometry(session, project_id=..., geometry=...)` uses exact PostGIS `ST_Intersects` semantics where **boundary-touching polygons count as intersecting**. Future Phase 2 Week 2 reservation conflict detection consumes this query pattern directly alongside reservation windows and `activity_compatibility`.

---

## 7. Work-Zone Lifecycle & Boundary Immutability

Allowed transitions (`WorkZoneService`):
- `DRAFT` -> `ACTIVE`, `ARCHIVED`
- `ACTIVE` -> `SUSPENDED`, `ARCHIVED`
- `SUSPENDED` -> `ACTIVE`, `ARCHIVED`
- `ARCHIVED` -> *(terminal; none)*

Rules:
- New zones always start as `DRAFT`.
- Geometry and name edits (`PATCH /work-zones/{zone_id}`) are permitted **only** while `status == 'DRAFT'`.
- `ACTIVE` and `SUSPENDED` zone geometries are immutable (`409 WORK_ZONE_NOT_EDITABLE`). Administrators archive old zones and create a new draft to change boundaries.
- `ARCHIVED` cannot be entered while `IN_PROGRESS` work packages or `CONFIRMED` reservations reference the zone (`409 WORK_ZONE_HAS_ACTIVE_WORK`).
- Archived projects (`project.status == 'ARCHIVED'`) reject all work-zone creations, edits, and transitions (`409 PROJECT_ARCHIVED`).

---

## 8. Role Permissions

Evaluated via `require_project_permission` against active `user_project_roles`:
- `PROJECT_ADMINISTRATOR`: `work_zone:read` and `work_zone:manage` (view, create, edit `DRAFT`, transition lifecycle while project is `ACTIVE`).
- `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`: `work_zone:read` only (`403` on create/edit/status mutations).
- Non-members receive `403 PROJECT_ACCESS_DENIED`; cross-project `zone_id` lookups return `404 WORK_ZONE_NOT_FOUND`.

---

## 9. Leaflet, React-Leaflet & Leaflet-Geoman Free Integration

- Packages: `leaflet` (`1.9.4`), `react-leaflet` (`5.0.0`), `@geoman-io/leaflet-geoman-free` (`2.20.8`).
- `WorkZoneMap` (`frontend/src/components/maps/WorkZoneMap.tsx`) manages dedicated `L.FeatureGroup` references:
  - All persisted non-edited layers set `pmIgnore: true` so active/suspended/archived zones cannot be accidentally dragged or edited on the canvas.
  - Drawing new boundaries invokes `map.pm.enableDraw('Polygon', { snappable: true, finishOn: 'dblclick', allowSelfIntersection: false })` and converts `pm:create` layers via `toGeoJSON()`.
  - Editing a selected `DRAFT` zone enables `layer.pm.enable(...)` strictly on that draft layer and emits live GeoJSON previews on `pm:edit`/`pm:vertexadded`/`pm:vertexremoved`/`pm:dragend`.
  - Cleanup effects detach all Geoman listeners, disable active draw/edit tools, and remove temporary `FeatureGroup`s cleanly on unmount.
  - A native `<details>` GeoJSON textarea fallback provides keyboard/non-pointer accessibility, paired with a native `<dialog>` unsaved-change discard guard.

---

## 10. Map Tile Configuration & Attribution

- Configured via environment variables in `frontend/src/config/mapConfig.ts`:
  - `VITE_MAP_TILE_URL` (default `https://tile.openstreetmap.org/{z}/{x}/{y}.png`)
  - `VITE_MAP_ATTRIBUTION` (default `© OpenStreetMap contributors`)
  - Configured default center/zoom for Chennai, Tamil Nadu, India (`VITE_MAP_DEFAULT_LAT=13.0827`, `VITE_MAP_DEFAULT_LNG=80.2707`, `VITE_MAP_DEFAULT_ZOOM=12`, when no persisted work zones exist in the viewport).
- Attribution remains continuously visible; browser caching headers are honoured with zero bulk tile prefetching or backend proxying.

---

## 11. Dual-Mode Zone Management (`DYNAMIC` + `STATIC`)

Revision `c52b2853da27` extends the geospatial model to support both persistent `DYNAMIC` (`work_zones`) and predefined `STATIC` (`static_zones`) boundaries within a project (`projects.zone_mode`, defaulting to `'DYNAMIC'`):

- **Predefined Static Zones (`static_zones`):**
  - Enforces valid, non-empty `MultiPolygon` geometry in SRID `4326` with GiST index `ix_static_zones_geometry_gist`, `geometry_sha256` (SHA-256 of canonical RFC-8259 sorted JSON geometry), `zone_code`, optional `pincode`/`locality_name`, `boundary_source`, and `is_demo_placeholder`.
  - **PostgreSQL Immutability Trigger (`trg_static_zones_immutable_boundary`):** A `BEFORE UPDATE` `ENABLE ALWAYS` trigger rejects any SQL mutation to `geometry`, `geometry_sha256`, `zone_code`, `project_id`, `boundary_source`, `is_demo_placeholder`, or `created_by`, while allowing operational `is_active` activation/deactivation toggles (`PATCH /api/v1/projects/{project_id}/static-zones/{static_zone_id}/activation`).
  - **Overlap Check:** Uses a GiST-accelerated bounding-box prefilter (`&&`) paired with exact DE-9IM interior intersection (`ST_Relate(geometry, ..., '2********')`) so interior overlaps fail closed (`409 STATIC_ZONE_OVERLAP`) while adjacent shared-edge boundaries remain permitted.
  - **Pre-Configuration & Read-Only Inspection:** Administrators may register static zones (`POST /static-zones`) even while `project.zone_mode == 'DYNAMIC'`. Non-administrators may inspect inactive static/dynamic registries read-only without allocation ability.
- **Composite Zone Reference `(zone_mode, zone_id)` & Resolver:**
  - `ZoneResolverService` (`backend/app/services/zone_resolver_service.py`) resolves `(zone_mode, zone_id)` across all shared services. Unqualified `/work-zones/{zone_id}` lookups detect cross-table UUID collisions (`409 AMBIGUOUS_ZONE_REFERENCE`) unless `?mode=DYNAMIC|STATIC` is supplied.
  - Reservation checks and work-package submissions (`POST /reservations/check`, `POST /work-packages`) accept unambiguous `(zone_id, zone_mode)` while preserving backward compatibility for legacy `work_zone_id`-only clients in `DYNAMIC` mode.
- **Mode Switching, Continuity, & Cross-Mode Conflict Protection:**
  - `GET /projects/{project_id}/zone-mode/validate` and `PATCH /projects/{project_id}/zone-mode` serialize mode transitions inside a single transaction under canonical ascending advisory locks (`1001 -> 1003 -> 2001 -> 2002`).
  - Geometric definition overlaps between `work_zones` and `static_zones` never block mode switches; switching to `STATIC` requires at least one `is_active = TRUE` static zone (`409 STATIC_ZONES_NOT_CONFIGURED`). Open cross-mode allocations require explicit operator acknowledgment (`confirm_active_allocations=true`).
  - Existing work packages retain their immutable `assigned_zone_mode` + FK (`work_zone_id` XOR `static_zone_id`) so execution transitions, evidence geofencing (`evidence_geofence_checks`), and human inspections remain pinned to their originally assigned boundary across mode switches, while new allocations strictly target `project.zone_mode`.
  - All confirmed `CONFIRMED` reservations store an immutable `reserved_geometry` snapshot so 3D spatial/time/activity conflict detection (`ST_Intersects`) prevents incompatible new allocations across both modes.
