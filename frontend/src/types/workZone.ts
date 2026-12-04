export type WorkZoneStatus = 'DRAFT' | 'ACTIVE' | 'SUSPENDED' | 'ARCHIVED'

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
  features: WorkZoneFeature[]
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
