# InfraPulse Spatial Index & Query Patterns

Reference for the `postgis-migration` skill. Keep identifiers aligned with `@docs/ARCHITECTURE.md`.

## 1. GeoAlchemy2 model columns

Use MultiPolygon SRID 4326 as the canonical stored form for both project work zones and reserved geometry.

```python
from geoalchemy2 import Geometry
from sqlalchemy.orm import Mapped, mapped_column

class WorkZone(Base):
    __tablename__ = "work_zones"

    geometry: Mapped[object] = mapped_column(
        Geometry(
            geometry_type="MULTIPOLYGON",
            srid=4326,
            spatial_index=True,
            dimension=2,
        ),
        nullable=False,
    )


class Reservation(Base):
    __tablename__ = "reservations"

    reserved_geometry: Mapped[object] = mapped_column(
        Geometry(
            geometry_type="MULTIPOLYGON",
            srid=4326,
            spatial_index=True,
            dimension=2,
        ),
        nullable=False,
    )
```

The annotation may be replaced with the repository's established GeoAlchemy2 typing convention. Do not change table names or geometry column names.

## 2. Alembic GiST index pattern

If the model's `spatial_index=True` did not create the intended index in metadata/migration, create the explicit GiST index in the revision:

```python
from alembic import op

op.create_index(
    "ix_work_zones_geometry_gist",
    "work_zones",
    ["geometry"],
    unique=False,
    postgresql_using="gist",
)

op.create_index(
    "ix_reservations_geometry_gist",
    "reservations",
    ["reserved_geometry"],
    unique=False,
    postgresql_using="gist",
)
```

For a safe downgrade of indexes created by the same revision:

```python
op.drop_index(
    "ix_reservations_geometry_gist",
    table_name="reservations",
)
op.drop_index(
    "ix_work_zones_geometry_gist",
    table_name="work_zones",
)
```

Only drop indexes owned by the revision being downgraded. Never drop `spatial_ref_sys`, PostGIS extension objects, or indexes whose ownership has not been verified.

## 3. PostGIS validation queries

Inspect extension availability:

```sql
SELECT extname, extversion
FROM pg_extension
WHERE extname = 'postgis';
```

Inspect work-zone geometry metadata:

```sql
SELECT
    id,
    ST_SRID(geometry) AS srid,
    GeometryType(geometry) AS geometry_type,
    ST_IsEmpty(geometry) AS is_empty,
    ST_IsValid(geometry) AS is_valid
FROM work_zones;
```

Inspect reservation geometry:

```sql
SELECT
    id,
    ST_SRID(reserved_geometry) AS srid,
    GeometryType(reserved_geometry) AS geometry_type,
    ST_IsValid(reserved_geometry) AS is_valid
FROM reservations;
```

Find invalid work-zone geometries:

```sql
SELECT id
FROM work_zones
WHERE geometry IS NULL
   OR ST_IsEmpty(geometry)
   OR ST_SRID(geometry) <> 4326
   OR NOT ST_IsValid(geometry);
```

Equivalent reservation validation uses `reserved_geometry`.

## 4. Spatial overlap and full reservation conflict

Spatial predicate:

```sql
SELECT r.id, r.work_package_id
FROM reservations AS r
WHERE r.project_id = :project_id
  AND r.status = :active_status
  AND ST_Intersects(r.reserved_geometry, ST_GeomFromEWKT(:requested_ewkt));
```

Full three-dimensional conflict predicate. Keep the time window half-open and activity pair symmetric:

```sql
SELECT r.id, r.work_package_id, r.work_zone_id
FROM reservations AS r
JOIN activity_compatibility AS ac
  ON ac.project_id = r.project_id
 AND (
      (ac.activity_a_id = :requested_activity_id
       AND ac.activity_b_id = r.activity_type_id)
   OR (ac.activity_b_id = :requested_activity_id
       AND ac.activity_a_id = r.activity_type_id)
 )
WHERE r.project_id = :project_id
  AND r.status = :active_status
  AND ST_Intersects(
      r.reserved_geometry,
      ST_GeomFromEWKT(:requested_ewkt)
  )
  AND r.start_at < :requested_end_utc
  AND :requested_start_utc < r.end_at
  AND ac.rule = 'INCOMPATIBLE';
```

If no compatibility row exists for the pair, return `ACTIVITY_RULE_UNCONFIGURED`; do not silently classify it as compatible. The real service/repository may use SQLAlchemy expressions rather than raw SQL, but it must preserve these semantics.

## 5. Geometry validity check in service and query layer

At the API boundary:
- Parse supported GeoJSON.
- Reject empty and unsupported geometry.
- Validate/canonicalise to MultiPolygon.
- Set/verify SRID 4326.
- Use PostGIS `ST_IsValid` before persistence (and retain a database check where practical).
- Return structured HTTP 422 with stable code `INVALID_GEOMETRY` and a safe reason.

Illustrative SQLAlchemy expression:

```python
from sqlalchemy import func, select

validity_stmt = select(
    func.ST_IsValid(WorkZone.geometry),
    func.ST_SRID(WorkZone.geometry),
)
```

For a candidate geometry parameter, use the same validation functions against a bound geometry expression. Never concatenate client-supplied EWKT/WKT into SQL.

## 6. Index verification

Confirm the expected index definitions:

```sql
SELECT
    indexname,
    indexdef
FROM pg_indexes
WHERE tablename IN ('work_zones', 'reservations')
  AND indexdef ILIKE '%USING gist%';
```

For query-plan inspection on representative demo data:

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT id
FROM reservations
WHERE project_id = :project_id
  AND ST_Intersects(
      reserved_geometry,
      ST_GeomFromEWKT(:requested_ewkt)
  );
```

A small table may correctly use a sequential scan. Do not force planner settings just to make a demo display an index scan. Confirm index existence and query correctness separately.

## 7. Operational cautions

- Do not wrap indexed geometry columns in `ST_Transform` in the hot conflict predicate. Normalise the request geometry to SRID 4326 before query.
- Do not treat boundary contact as non-overlap; `ST_Intersects` includes shared boundary points.
- Do not change half-open interval logic to inclusive `BETWEEN`.
- Do not allow the preview endpoint to be the final reservation authority; recheck under the project transaction advisory lock.
- Do not remove PostGIS extension-owned objects such as `spatial_ref_sys`.
