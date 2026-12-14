export type WorkZoneStatus = 'DRAFT' | 'ACTIVE' | 'SUSPENDED' | 'ARCHIVED'
export type ZoneMode = 'DYNAMIC' | 'STATIC'

export type ZoneConflictStatus =
  | 'CONFLICT_DETECTED'
  | 'NO_DETECTED_CONFLICT'
  | 'NOT_ANALYSED'

export interface GeoJsonPolygonGeometry {
  type: 'Polygon'
  coordinates: number[][][]
}

export interface GeoJsonMultiPolygonGeometry {
  type: 'MultiPolygon'
  coordinates: number[][][][]
}

export type GeoJsonZoneGeometry = GeoJsonPolygonGeometry | GeoJsonMultiPolygonGeometry

export interface WorkZoneProperties {
  id: string
  project_id: string
  name: string
  status: WorkZoneStatus
  suspension_reason: string | null
  conflict_status?: ZoneConflictStatus
  conflict_count?: number
  zone_mode?: ZoneMode
  zone_code?: string | null
  pincode?: string | null
  locality_name?: string | null
  boundary_source?: string | null
  is_demo_placeholder?: boolean
  is_boundary_locked?: boolean
  is_active_mode?: boolean
  static_is_active?: boolean | null
  created_by: string
  created_at: string
  updated_at: string
}

export interface WorkZoneFeature {
  type: 'Feature'
  id: string
  geometry: GeoJsonMultiPolygonGeometry
  properties: WorkZoneProperties
}

export interface WorkZoneFeatureCollection {
  type: 'FeatureCollection'
  project_zone_mode?: ZoneMode
  resolved_mode?: ZoneMode
  features: WorkZoneFeature[]
}

export interface StaticZoneCreateRequest {
  zone_code: string
  name: string
  pincode?: string | null
  locality_name?: string | null
  boundary_source?: string
  is_demo_placeholder?: boolean
  is_active?: boolean
  geometry: GeoJsonZoneGeometry
}

export interface StaticZoneActivationRequest {
  is_active: boolean
}

export interface StaticZoneRead {
  id: string
  project_id: string
  zone_mode: 'STATIC'
  zone_code: string
  name: string
  pincode: string | null
  locality_name: string | null
  boundary_source: string
  is_demo_placeholder: boolean
  is_active: boolean
  is_boundary_locked: boolean
  geometry: GeoJsonMultiPolygonGeometry
  geometry_sha256: string
  created_by: string
  created_at: string
  updated_at: string
}

export interface StaticZoneListResponse {
  project_id: string
  project_zone_mode: ZoneMode
  items: StaticZoneRead[]
  total: number
  active_count: number
}

export interface WorkZoneCreateRequest {
  name: string
  geometry: GeoJsonZoneGeometry
}

export interface WorkZoneUpdateRequest {
  name?: string
  geometry?: GeoJsonZoneGeometry
}

export interface WorkZoneStatusTransitionRequest {
  status: WorkZoneStatus
  suspension_reason?: string | null
}

export type GeoJsonGeometry =
  | GeoJsonPolygonGeometry
  | GeoJsonMultiPolygonGeometry
  | { type: 'Point'; coordinates: number[] }
  | { type: 'MultiPoint'; coordinates: number[][] }
  | { type: 'LineString'; coordinates: number[][] }
  | { type: 'MultiLineString'; coordinates: number[][][] }
  | { type: 'GeometryCollection'; geometries: GeoJsonGeometry[] }

export type SpatialRelationship =
  | 'EQUALS'
  | 'CONTAINS'
  | 'WITHIN'
  | 'PARTIAL_OVERLAP'
  | 'TOUCHES'
  | 'DISJOINT'

export type ProximityRelationship =
  | 'INTERSECTING'
  | 'TOUCHING'
  | 'WITHIN_DISTANCE'

export interface SpatialAnalysisRequest {
  include_disjoint?: boolean
  limit?: number
}

export interface SpatialAnalysisZoneSummary {
  id: string
  name: string
  status: WorkZoneStatus
  area_m2: number
  area_ha: number
  geometry: GeoJsonMultiPolygonGeometry
}

export interface SpatialAnalysisComparisonResult {
  zone_id: string
  zone_name: string
  zone_status: WorkZoneStatus
  relationship: SpatialRelationship
  area_m2: number
  area_ha: number
  shared_area_m2: number
  shared_area_ha: number
  overlap_pct_selected: number
  overlap_pct_comparison: number
  geometry: GeoJsonMultiPolygonGeometry
  intersection_geojson: GeoJsonGeometry | null
  shared_polygon_geojson: GeoJsonGeometry | null
  shared_boundary_geojson: GeoJsonGeometry | null
  touch_points_geojson: GeoJsonGeometry | null
}

export interface SpatialAnalysisResponse {
  selected_zone: SpatialAnalysisZoneSummary
  total_compared: number
  returned_count: number
  relationship_counts: Record<SpatialRelationship, number>
  warnings: string[]
  advisory_note: string
  results: SpatialAnalysisComparisonResult[]
}

export interface ProximityAnalysisRequest {
  radius_m?: number
  include_buffer?: boolean
  limit?: number
  comparison_zone_id?: string | null
}

export interface ProximityComparisonResult {
  zone_id: string
  zone_name: string
  zone_status: WorkZoneStatus
  relationship: ProximityRelationship
  distance_m: number
  distance_km: number
  geometry: GeoJsonMultiPolygonGeometry
  shortest_line_geojson: GeoJsonGeometry | null
}

export interface ProximityBufferGeometry {
  radius_m: number
  radius_km: number
  area_m2: number
  area_ha: number
  geometry: GeoJsonMultiPolygonGeometry
  persisted: false
}

export interface ProximityAnalysisResponse {
  selected_zone: SpatialAnalysisZoneSummary
  radius_m: number
  radius_km: number
  total_matching: number
  returned_count: number
  buffer: ProximityBufferGeometry | null
  warnings: string[]
  advisory_note: string
  results: ProximityComparisonResult[]
}

export type SpatialAnalysisToolId =
  | 'intersection'
  | 'proximity'
  | 'distance'
  | 'buffer'

export interface SpatialAnalysisOverlayState {
  tool: SpatialAnalysisToolId
  selectedZoneId: string
  highlightedResultZoneId: string | null
  comparisonGeometries: Array<{
    zoneId: string
    zoneName: string
    geometry: GeoJsonMultiPolygonGeometry
    highlighted: boolean
    kind: 'comparison' | 'nearby'
  }>
  sharedPolygons: Array<{
    zoneId: string
    geometry: GeoJsonGeometry
    highlighted: boolean
  }>
  sharedBoundaries: Array<{
    zoneId: string
    geometry: GeoJsonGeometry
    highlighted: boolean
  }>
  touchPoints: Array<{
    zoneId: string
    geometry: GeoJsonGeometry
    highlighted: boolean
  }>
  bufferGeometry: GeoJsonMultiPolygonGeometry | null
  bufferVisible: boolean
  shortestLines: Array<{
    zoneId: string
    geometry: GeoJsonGeometry
    highlighted: boolean
  }>
}
