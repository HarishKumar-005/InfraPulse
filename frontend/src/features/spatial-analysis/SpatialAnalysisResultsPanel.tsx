import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import type {
  ProximityAnalysisResponse,
  ProximityRelationship,
  SpatialAnalysisComparisonResult,
  SpatialAnalysisResponse,
  SpatialAnalysisToolId,
  SpatialRelationship,
} from '../../types/workZone'

export type DistanceDisplayUnit = 'both' | 'm' | 'km'

export interface SpatialAnalysisResultsPanelProps {
  activeTool: SpatialAnalysisToolId
  selectedZoneId: string | null
  selectedZoneName: string | null
  isLoading: boolean
  errorMessage: string | null
  onRetry: () => void
  intersectionData: SpatialAnalysisResponse | null
  proximityData: ProximityAnalysisResponse | null
  distanceData: ProximityAnalysisResponse | null
  bufferData: ProximityAnalysisResponse | null
  bufferVisible: boolean
  distanceUnit: DistanceDisplayUnit
  highlightedZoneId: string | null
  onSelectResultZone: (zoneId: string) => void
  onClearHighlight: () => void
  onClearAnalysis: () => void
}

const SPATIAL_RELATIONSHIP_LABELS: Record<SpatialRelationship, string> = {
  EQUALS: 'EQUALS',
  CONTAINS: 'CONTAINS',
  WITHIN: 'WITHIN',
  PARTIAL_OVERLAP: 'PARTIAL OVERLAP',
  TOUCHES: 'TOUCHES',
  DISJOINT: 'DISJOINT',
}

const PROXIMITY_RELATIONSHIP_LABELS: Record<ProximityRelationship, string> = {
  INTERSECTING: 'INTERSECTING',
  TOUCHING: 'TOUCHING',
  WITHIN_DISTANCE: 'WITHIN DISTANCE',
}

function relationshipBadgeClass(rel: SpatialRelationship | ProximityRelationship): string {
  switch (rel) {
    case 'EQUALS':
    case 'CONTAINS':
    case 'WITHIN':
    case 'PARTIAL_OVERLAP':
    case 'INTERSECTING':
      return 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
    case 'TOUCHES':
    case 'TOUCHING':
      return 'border-advisory-indigo-700 bg-advisory-indigo-100 text-advisory-indigo-700'
    case 'WITHIN_DISTANCE':
      return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
    case 'DISJOINT':
    default:
      return 'border-line-300 bg-survey-50 text-graphite-700'
  }
}

function formatNumber(value: number, maximumFractionDigits = 2): string {
  return value.toLocaleString('en-IN', {
    minimumFractionDigits: 0,
    maximumFractionDigits,
  })
}

function formatTouchDetail(item: SpatialAnalysisComparisonResult): string | null {
  if (item.relationship === 'TOUCHES') {
    if (item.shared_boundary_geojson && item.touch_points_geojson) {
      return 'Boundary-only edge and point contact (0 m² shared area)'
    }
    if (item.shared_boundary_geojson) {
      return 'Boundary-only edge contact (0 m² shared area)'
    }
    if (item.touch_points_geojson) {
      return 'Boundary-only point contact (0 m² shared area)'
    }
    return 'Boundary-only contact (0 m² shared area)'
  }
  if (item.relationship === 'CONTAINS') {
    return 'Selected work zone completely covers this comparison zone'
  }
  if (item.relationship === 'WITHIN') {
    return 'Selected work zone lies completely inside this comparison zone'
  }
  if (item.relationship === 'EQUALS') {
    return 'Geometries are spatially equivalent'
  }
  return null
}

function formatDistanceValue(
  distanceM: number,
  distanceKm: number,
  unit: DistanceDisplayUnit,
): string {
  if (unit === 'm') {
    return `${formatNumber(distanceM, 2)} m`
  }
  if (unit === 'km') {
    return `${formatNumber(distanceKm, 4)} km`
  }
  return `${formatNumber(distanceM, 2)} m (${formatNumber(distanceKm, 4)} km)`
}

export function SpatialAnalysisResultsPanel({
  activeTool,
  selectedZoneId,
  selectedZoneName,
  isLoading,
  errorMessage,
  onRetry,
  intersectionData,
  proximityData,
  distanceData,
  bufferData,
  bufferVisible,
  distanceUnit,
  highlightedZoneId,
  onSelectResultZone,
  onClearHighlight,
  onClearAnalysis,
}: SpatialAnalysisResultsPanelProps) {
  const rawResponse =
    activeTool === 'intersection'
      ? intersectionData
      : activeTool === 'proximity'
        ? proximityData
        : activeTool === 'distance'
          ? distanceData
          : bufferData
  const activeResponse =
    rawResponse && selectedZoneId && rawResponse.selected_zone.id === selectedZoneId
      ? rawResponse
      : null
  const scopedIntersection =
    intersectionData && selectedZoneId && intersectionData.selected_zone.id === selectedZoneId
      ? intersectionData
      : null
  const scopedProximity =
    proximityData && selectedZoneId && proximityData.selected_zone.id === selectedZoneId
      ? proximityData
      : null
  const scopedDistance =
    distanceData && selectedZoneId && distanceData.selected_zone.id === selectedZoneId
      ? distanceData
      : null
  const scopedBuffer =
    bufferData && selectedZoneId && bufferData.selected_zone.id === selectedZoneId
      ? bufferData
      : null

  const warnings = activeResponse?.warnings ?? []
  const advisoryNote =
    activeResponse?.advisory_note ??
    'GIS spatial analysis is advisory only and does not determine operational reservation conflicts or quality inspection approval.'

  return (
    <aside
      aria-label="Spatial analysis results and details"
      className="spatial-results-panel flex min-w-0 flex-col gap-4 bg-drafting-0 p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-3">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
            Results &amp; Details
          </p>
          <h2 className="text-[16px] font-semibold text-graphite-900">
            {activeTool === 'intersection'
              ? 'Intersection & Overlap'
              : activeTool === 'proximity'
                ? 'Proximity Search'
                : activeTool === 'distance'
                  ? 'Boundary Distance'
                  : 'Temporary Buffer'}
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {highlightedZoneId && (
            <Button
              type="button"
              variant="secondary"
              className="ui-button--compact text-[12px]"
              onClick={onClearHighlight}
            >
              Clear highlight
            </Button>
          )}
          {activeResponse && (
            <Button
              type="button"
              variant="quiet"
              className="ui-button--compact text-[12px]"
              onClick={onClearAnalysis}
            >
              Clear results
            </Button>
          )}
        </div>
      </div>

      {isLoading && (
        <div role="status" aria-live="polite" className="space-y-3">
          <p className="text-[13px] font-medium text-survey-blue-700">
            Running authoritative PostGIS analysis...
          </p>
          <CardListSkeleton cards={2} />
        </div>
      )}

      {!isLoading && errorMessage && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3.5 text-[13px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Analysis request failed</p>
          <p className="mt-1">{errorMessage}</p>
          <Button
            type="button"
            variant="secondary"
            className="mt-3"
            onClick={onRetry}
          >
            <Icon name="refresh" size={14} />
            <span>Retry</span>
          </Button>
        </Alert>
      )}

      {!isLoading && !errorMessage && !activeResponse && (
        <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
          <p className="font-semibold text-graphite-900">
            {selectedZoneName ? `Ready to analyse '${selectedZoneName}'` : 'Select a work zone'}
          </p>
          <p className="mt-1">
            Configure parameters in the Analysis Tools panel and run the operation to inspect
            PostGIS measurements and overlays.
          </p>
        </div>
      )}

      {!isLoading && !errorMessage && warnings.length > 0 && (
        <Alert
          role="status"
          className="rounded-control border border-fault-rust-700 bg-fault-rust-100 p-3 text-[12.5px] text-fault-rust-700"
        >
          <p className="font-semibold">Analysis notices</p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            {warnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </Alert>
      )}

      {/* Tool 1: Intersection & Overlap */}
      {!isLoading && !errorMessage && activeTool === 'intersection' && scopedIntersection && (
        <div className="space-y-3" aria-live="polite">
          <div className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12.5px]">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-graphite-900">
                {scopedIntersection.selected_zone.name}
              </span>
              <span className="tabular-nums-mono text-graphite-700">
                {formatNumber(scopedIntersection.selected_zone.area_m2)} m² ({formatNumber(scopedIntersection.selected_zone.area_ha, 4)} ha)
              </span>
            </div>
            <p className="mt-1 text-graphite-700">
              Showing{' '}
              <strong className="tabular-nums-mono text-graphite-900">
                {scopedIntersection.returned_count}
              </strong>{' '}
              of{' '}
              <strong className="tabular-nums-mono text-graphite-900">
                {scopedIntersection.total_compared}
              </strong>{' '}
              comparison zones
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {(Object.keys(SPATIAL_RELATIONSHIP_LABELS) as SpatialRelationship[]).map((rel) => {
                const count = scopedIntersection.relationship_counts[rel] ?? 0
                if (count === 0) return null
                return (
                  <Badge key={rel} className={`border ${relationshipBadgeClass(rel)}`}>
                    {SPATIAL_RELATIONSHIP_LABELS[rel]}: {count}
                  </Badge>
                )
              })}
            </div>
          </div>

          {scopedIntersection.results.length === 0 ? (
            <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
              No intersecting or overlapping work zones found for the current filter.
            </div>
          ) : (
            <ul className="space-y-2" aria-label="Intersection and overlap results">
              {scopedIntersection.results.map((item) => {
                const isSelected = highlightedZoneId === item.zone_id
                const touchNote = formatTouchDetail(item)
                return (
                  <li key={item.zone_id}>
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => onSelectResultZone(item.zone_id)}
                      className={`w-full rounded-control border p-3 text-left transition-colors ${
                        isSelected
                          ? 'border-survey-blue-700 bg-survey-blue-100'
                          : 'border-line-300 bg-drafting-0 hover:bg-survey-50'
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <span className="font-semibold text-graphite-900">{item.zone_name}</span>
                        <Badge className={`border ${relationshipBadgeClass(item.relationship)}`}>
                          {SPATIAL_RELATIONSHIP_LABELS[item.relationship]}
                        </Badge>
                      </div>

                      {touchNote && (
                        <p className="mt-1 text-[12px] text-graphite-700">{touchNote}</p>
                      )}

                      <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1.5 text-[12px]">
                        <div>
                          <dt className="text-graphite-500">Shared area</dt>
                          <dd className="tabular-nums-mono font-medium text-graphite-900">
                            {formatNumber(item.shared_area_m2)} m² ({formatNumber(item.shared_area_ha, 4)} ha)
                          </dd>
                        </div>
                        <div>
                          <dt className="text-graphite-500">Comparison area</dt>
                          <dd className="tabular-nums-mono font-medium text-graphite-900">
                            {formatNumber(item.area_m2)} m²
                          </dd>
                        </div>
                        <div>
                          <dt className="text-graphite-500">% of selected</dt>
                          <dd className="tabular-nums-mono font-medium text-graphite-900">
                            {formatNumber(item.overlap_pct_selected)}%
                          </dd>
                        </div>
                        <div>
                          <dt className="text-graphite-500">% of comparison</dt>
                          <dd className="tabular-nums-mono font-medium text-graphite-900">
                            {formatNumber(item.overlap_pct_comparison)}%
                          </dd>
                        </div>
                      </dl>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      {/* Tool 2: Proximity Search */}
      {!isLoading && !errorMessage && activeTool === 'proximity' && scopedProximity && (
        <div className="space-y-3" aria-live="polite">
          <div className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12.5px]">
            <p className="font-semibold text-graphite-900">
              {scopedProximity.total_matching} matching zone
              {scopedProximity.total_matching === 1 ? '' : 's'} within{' '}
              <span className="tabular-nums-mono">
                {formatNumber(scopedProximity.radius_m)} m ({formatNumber(scopedProximity.radius_km, 4)} km)
              </span>
            </p>
            {scopedProximity.results[0] && (
              <p className="mt-1 text-graphite-700">
                Nearest: <strong className="text-graphite-900">{scopedProximity.results[0].zone_name}</strong>{' '}
                —{' '}
                <span className="tabular-nums-mono">
                  {formatNumber(scopedProximity.results[0].distance_m)} m
                </span>
              </p>
            )}
          </div>

          {scopedProximity.results.length === 0 ? (
            <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
              No other work zones fall within {formatNumber(scopedProximity.radius_m)} m of the
              selected zone boundary.
            </div>
          ) : (
            <ul className="space-y-2" aria-label="Proximity search results">
              {scopedProximity.results.map((item) => {
                const isSelected = highlightedZoneId === item.zone_id
                return (
                  <li key={item.zone_id}>
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => onSelectResultZone(item.zone_id)}
                      className={`w-full rounded-control border p-3 text-left transition-colors ${
                        isSelected
                          ? 'border-survey-blue-700 bg-survey-blue-100'
                          : 'border-line-300 bg-drafting-0 hover:bg-survey-50'
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <span className="font-semibold text-graphite-900">{item.zone_name}</span>
                        <Badge className={`border ${relationshipBadgeClass(item.relationship)}`}>
                          {PROXIMITY_RELATIONSHIP_LABELS[item.relationship]}
                        </Badge>
                      </div>
                      <dl className="mt-2 grid grid-cols-2 gap-2 text-[12px]">
                        <div>
                          <dt className="text-graphite-500">Shortest distance</dt>
                          <dd className="tabular-nums-mono font-medium text-graphite-900">
                            {formatNumber(item.distance_m)} m
                          </dd>
                        </div>
                        <div>
                          <dt className="text-graphite-500">Kilometres</dt>
                          <dd className="tabular-nums-mono font-medium text-graphite-900">
                            {formatNumber(item.distance_km, 4)} km
                          </dd>
                        </div>
                      </dl>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      {/* Tool 3: Distance Measurement */}
      {!isLoading && !errorMessage && activeTool === 'distance' && scopedDistance && (
        <div className="space-y-3" aria-live="polite">
          <div className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12.5px]">
            <p className="font-semibold text-graphite-900">
              {scopedDistance.returned_count} boundary distance measurement
              {scopedDistance.returned_count === 1 ? '' : 's'}
            </p>
            <p className="mt-1 text-graphite-700">
              Measured between polygon boundaries via PostGIS <code className="font-mono">ST_Distance</code>{' '}
              (intersecting and touching zones report 0 m).
            </p>
          </div>

          {scopedDistance.results.length === 0 ? (
            <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
              No comparison zones found within the search range. Select a specific comparison zone
              to measure across longer distances.
            </div>
          ) : (
            <ul className="space-y-2" aria-label="Distance measurement results">
              {scopedDistance.results.map((item) => {
                const isSelected = highlightedZoneId === item.zone_id
                const distanceBadgeLabel =
                  item.relationship === 'WITHIN_DISTANCE' && item.distance_m > scopedDistance.radius_m
                    ? 'SEPARATED'
                    : PROXIMITY_RELATIONSHIP_LABELS[item.relationship]
                return (
                  <li key={item.zone_id}>
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => onSelectResultZone(item.zone_id)}
                      className={`w-full rounded-control border p-3 text-left transition-colors ${
                        isSelected
                          ? 'border-survey-blue-700 bg-survey-blue-100'
                          : 'border-line-300 bg-drafting-0 hover:bg-survey-50'
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <span className="font-semibold text-graphite-900">{item.zone_name}</span>
                        <Badge className={`border ${relationshipBadgeClass(item.relationship)}`}>
                          {distanceBadgeLabel}
                        </Badge>
                      </div>
                      <p className="mt-2 tabular-nums-mono text-[13px] font-semibold text-graphite-900">
                        {formatDistanceValue(item.distance_m, item.distance_km, distanceUnit)}
                      </p>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      {/* Tool 4: Buffer Generation */}
      {!isLoading && !errorMessage && activeTool === 'buffer' && scopedBuffer && (
        <div className="space-y-3" aria-live="polite">
          {scopedBuffer.buffer ? (
            <div className="rounded-control border border-line-300 bg-survey-50 p-3.5 text-[12.5px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-graphite-900">
                  Temporary Buffer Geometry
                </span>
                <Badge className="border border-advisory-indigo-700 bg-advisory-indigo-100 text-advisory-indigo-700">
                  {bufferVisible ? 'Visible on map' : 'Hidden'}
                </Badge>
              </div>
              <dl className="mt-2.5 grid grid-cols-2 gap-2">
                <div>
                  <dt className="text-graphite-500">Buffer distance</dt>
                  <dd className="tabular-nums-mono font-medium text-graphite-900">
                    {formatNumber(scopedBuffer.buffer.radius_m)} m ({formatNumber(scopedBuffer.buffer.radius_km, 4)} km)
                  </dd>
                </div>
                <div>
                  <dt className="text-graphite-500">Buffer area</dt>
                  <dd className="tabular-nums-mono font-medium text-graphite-900">
                    {formatNumber(scopedBuffer.buffer.area_m2)} m² ({formatNumber(scopedBuffer.buffer.area_ha, 4)} ha)
                  </dd>
                </div>
                <div>
                  <dt className="text-graphite-500">Geometry</dt>
                  <dd className="tabular-nums-mono text-graphite-900">
                    {scopedBuffer.buffer.geometry.type} · EPSG:4326
                  </dd>
                </div>
                <div>
                  <dt className="text-graphite-500">Persistence</dt>
                  <dd className="font-medium text-graphite-900">
                    Temporary (not persisted)
                  </dd>
                </div>
              </dl>
            </div>
          ) : (
            <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
              No buffer geometry generated.
            </div>
          )}

          <div className="rounded-control border border-line-200 bg-drafting-0 p-3 text-[12.5px]">
            <p className="font-semibold text-graphite-900">
              Zones intersecting buffer ({scopedBuffer.total_matching})
            </p>
            {scopedBuffer.results.length === 0 ? (
              <p className="mt-1 text-graphite-700">
                No other work zones fall within this buffer distance.
              </p>
            ) : (
              <ul className="mt-2 space-y-1.5" aria-label="Zones within generated buffer">
                {scopedBuffer.results.map((item) => {
                  const isSelected = highlightedZoneId === item.zone_id
                  return (
                    <li key={item.zone_id}>
                      <button
                        type="button"
                        aria-pressed={isSelected}
                        onClick={() => onSelectResultZone(item.zone_id)}
                        className={`flex w-full items-center justify-between gap-2 rounded-control border px-2.5 py-2 text-left text-[12.5px] ${
                          isSelected
                            ? 'border-survey-blue-700 bg-survey-blue-100'
                            : 'border-line-200 bg-drafting-0 hover:bg-survey-50'
                        }`}
                      >
                        <span className="truncate font-semibold text-graphite-900">
                          {item.zone_name}
                        </span>
                        <span className="tabular-nums-mono shrink-0 text-graphite-700">
                          {formatNumber(item.distance_m)} m
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </div>
      )}

      {/* Advisory separation footer */}
      <div className="ai-advisory mt-auto" role="note" aria-label="GIS advisory notice">
        <h3>ADVISORY GIS OUTPUT</h3>
        <p className="text-[12.5px] leading-[19px]">{advisoryNote}</p>
      </div>
    </aside>
  )
}
