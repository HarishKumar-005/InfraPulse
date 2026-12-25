import { useId, useState } from 'react'
import { mapColor } from './mapTheme'
import { Icon } from '../ui/Icon'
import { Button } from '../ui/Primitives'
import {
  type ConflictStatusFilter,
  type LayerVisibilityState,
  type MapLayerId,
  type OperationalStatusFilter,
  UNAVAILABLE_GEO_LAYERS,
  type ZoneFilterCounts,
  type ZoneFilterState,
  hasActiveZoneFilters,
} from './mapFilters'
import {
  ZONE_STATES,
  bufferOverlayStyle,
  comparisonZoneStyle,
  nearbyZoneStyle,
  sharedBoundaryStyle,
  sharedPolygonStyle,
  shortestDistanceLineStyle,
  touchPointMarkerStyle,
  warningStyle,
  zoneStyle,
} from './mapStyles'

export interface AnalysisLegendSummary {
  hasComparisonZones?: boolean
  hasNearbyZones?: boolean
  hasSharedPolygons?: boolean
  hasSharedBoundaries?: boolean
  hasTouchPoints?: boolean
  hasBuffer?: boolean
  hasShortestLine?: boolean
}

export interface MapLeftControlsProps {
  layerVisibility: LayerVisibilityState
  onToggleLayer: (layerId: MapLayerId) => void
  basemapConfigured: boolean
  basemapFailed: boolean
  zoneFilters: ZoneFilterState
  onToggleOperationalFilter: (status: OperationalStatusFilter) => void
  onToggleConflictFilter: (status: ConflictStatusFilter) => void
  onClearFilters: () => void
  counts: ZoneFilterCounts
  filteredCount: number
  conflictOverlayCount: number
  blockedOverlayCount: number
  showBlockedOverlayLayer: boolean
  controlsPlacement?: 'rail' | 'overlay'
}

export function MapLeftControls({
  layerVisibility,
  onToggleLayer,
  basemapConfigured,
  basemapFailed,
  zoneFilters,
  onToggleOperationalFilter,
  onToggleConflictFilter,
  onClearFilters,
  counts,
  filteredCount,
  conflictOverlayCount,
  blockedOverlayCount,
  showBlockedOverlayLayer,
  controlsPlacement = 'rail',
}: MapLeftControlsProps) {
  const isOverlay = controlsPlacement === 'overlay'
  const [layersOpen, setLayersOpen] = useState(
    () => (isOverlay ? false : typeof window === 'undefined' ? true : window.innerWidth >= 1024),
  )
  const [filtersOpen, setFiltersOpen] = useState(
    () => (isOverlay ? false : typeof window === 'undefined' ? true : window.innerWidth >= 1024),
  )
  const layersBodyId = useId()
  const filtersBodyId = useId()
  const activeFilters = hasActiveZoneFilters(zoneFilters)

  return (
    <aside
      aria-label="Map layers and zone filters"
      className={isOverlay ? 'map-controls-overlay' : 'map-left-rail'}
    >
      {/* Collapsible Layers Panel */}
      <section aria-label="Layers" className="map-control-card">
        <button
          type="button"
          className="map-control-toggle"
          aria-expanded={layersOpen}
          aria-controls={layersBodyId}
          onClick={() => setLayersOpen((prev) => !prev)}
        >
          <span className="flex items-center gap-2 font-semibold text-graphite-900">
            <Icon name="layers" size={15} />
            <span>Layers</span>
          </span>
          <Icon
            name={layersOpen ? 'chevronLeft' : 'chevronRight'}
            size={15}
            className="text-graphite-700"
          />
        </button>

        {layersOpen && (
          <div id={layersBodyId} className="map-control-body">
            <div className="map-control-group">
              <p className="map-control-group-title">Geographic Layers</p>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={layerVisibility.workZones}
                  onChange={() => onToggleLayer('workZones')}
                />
                <span className="flex-1 text-graphite-900">Work Zones</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {filteredCount}
                </span>
              </label>
            </div>

            <div className="map-control-group">
              <p className="map-control-group-title">Operational Overlays</p>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={layerVisibility.conflictOverlays}
                  onChange={() => onToggleLayer('conflictOverlays')}
                />
                <span className="flex-1 text-graphite-900">Conflict Overlays</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {conflictOverlayCount}
                </span>
              </label>

              {showBlockedOverlayLayer && (
                <label className="map-check-row">
                  <input
                    type="checkbox"
                    className="ui-check"
                    checked={layerVisibility.blockedOverlays}
                    onChange={() => onToggleLayer('blockedOverlays')}
                  />
                  <span className="flex-1 text-graphite-900">Blocked Overlays</span>
                  <span className="tabular-nums-mono text-xs text-graphite-700">
                    {blockedOverlayCount}
                  </span>
                </label>
              )}
            </div>

            <div className="map-control-group">
              <p className="map-control-group-title">Reference Context</p>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={layerVisibility.basemap && basemapConfigured && !basemapFailed}
                  disabled={!basemapConfigured || basemapFailed}
                  onChange={() => onToggleLayer('basemap')}
                />
                <span className="flex-1 text-graphite-900">Street Basemap</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {!basemapConfigured || basemapFailed ? 'N/A' : 'CARTO'}
                </span>
              </label>
            </div>

            <details className="map-unavailable-details">
              <summary className="cursor-pointer text-[12px] font-semibold text-graphite-700">
                Unavailable layers ({UNAVAILABLE_GEO_LAYERS.length})
              </summary>
              <ul className="mt-1.5 space-y-1 text-xs leading-[16px] text-graphite-700">
                {UNAVAILABLE_GEO_LAYERS.map((layer) => (
                  <li key={layer.id}>
                    <strong className="text-graphite-900">{layer.label}:</strong>{' '}
                    <span>{layer.reason}</span>
                  </li>
                ))}
              </ul>
            </details>
          </div>
        )}
      </section>

      {/* Collapsible Zone Filters Panel */}
      <section aria-label="Zone Filters" className="map-control-card">
        <button
          type="button"
          className="map-control-toggle"
          aria-expanded={filtersOpen}
          aria-controls={filtersBodyId}
          onClick={() => setFiltersOpen((prev) => !prev)}
        >
          <span className="flex items-center gap-2 font-semibold text-graphite-900">
            <Icon name="sliders" size={15} />
            <span>Zone Filters</span>
          </span>
          <span className="tabular-nums-mono text-xs font-semibold text-survey-blue-700">
            {filteredCount}/{counts.total}
          </span>
        </button>

        {filtersOpen && (
          <div id={filtersBodyId} className="map-control-body">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="tabular-nums-mono text-xs font-medium text-graphite-700" role="status">
                Showing {filteredCount} of {counts.total} zones
              </span>
              <Button
                type="button"
                variant="secondary"
                className="ui-button--compact"
                disabled={!activeFilters}
                onClick={onClearFilters}
              >
                All Zones
              </Button>
            </div>

            <fieldset className="map-control-group">
              <legend className="map-control-group-title">Operational status (OR)</legend>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={zoneFilters.operationalStatuses.includes('ACTIVE')}
                  onChange={() => onToggleOperationalFilter('ACTIVE')}
                />
                <span className="flex-1 text-graphite-900">Active Zones</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {counts.active}
                </span>
              </label>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={zoneFilters.operationalStatuses.includes('INACTIVE')}
                  onChange={() => onToggleOperationalFilter('INACTIVE')}
                />
                <span className="flex-1 text-graphite-900">Inactive Zones</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {counts.inactive}
                </span>
              </label>
            </fieldset>

            <fieldset className="map-control-group">
              <legend className="map-control-group-title">Conflict status (OR)</legend>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={zoneFilters.conflictStatuses.includes('CONFLICT_DETECTED')}
                  onChange={() => onToggleConflictFilter('CONFLICT_DETECTED')}
                />
                <span className="flex-1 text-graphite-900">Conflict Detected</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {counts.conflictDetected}
                </span>
              </label>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={zoneFilters.conflictStatuses.includes('NO_DETECTED_CONFLICT')}
                  onChange={() => onToggleConflictFilter('NO_DETECTED_CONFLICT')}
                />
                <span className="flex-1 text-graphite-900">No Detected Conflict</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {counts.noDetectedConflict}
                </span>
              </label>
              <label className="map-check-row">
                <input
                  type="checkbox"
                  className="ui-check"
                  checked={zoneFilters.conflictStatuses.includes('NOT_ANALYSED')}
                  onChange={() => onToggleConflictFilter('NOT_ANALYSED')}
                />
                <span className="flex-1 text-graphite-900">Not Analysed</span>
                <span className="tabular-nums-mono text-xs text-graphite-700">
                  {counts.notAnalysed}
                </span>
              </label>
            </fieldset>
          </div>
        )}
      </section>
    </aside>
  )
}

function PolygonLegendSwatch({
  stroke,
  dashArray,
  fillColor,
  fillOpacity,
  strokeWidth = 2,
  selectedCasing = false,
  pattern = 'none',
}: {
  stroke: string
  dashArray?: string
  fillColor: string
  fillOpacity: number
  strokeWidth?: number
  selectedCasing?: boolean
  pattern?: 'none' | 'conflict' | 'blocked' | 'not-analysed'
}) {
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const patternRefId = `legend-pat-${uid}`

  return (
    <svg width="26" height="16" viewBox="0 0 26 16" aria-hidden="true" className="shrink-0">
      <defs>
        {pattern === 'conflict' && (
          <pattern
            id={patternRefId}
            width="6"
            height="6"
            patternUnits="userSpaceOnUse"
            patternTransform="rotate(45)"
          >
            <line x1="0" y1="0" x2="0" y2="6" stroke={stroke} strokeWidth="1.5" />
          </pattern>
        )}
        {pattern === 'blocked' && (
          <pattern
            id={patternRefId}
            width="6"
            height="6"
            patternUnits="userSpaceOnUse"
            patternTransform="rotate(-45)"
          >
            <line x1="0" y1="0" x2="0" y2="6" stroke={stroke} strokeWidth="1.5" />
          </pattern>
        )}
        {pattern === 'not-analysed' && (
          <pattern id={patternRefId} width="6" height="6" patternUnits="userSpaceOnUse">
            <rect width="6" height="6" fill={fillColor} fillOpacity={fillOpacity} />
            <circle cx="2" cy="2" r="1" fill={mapColor('graphite-700')} fillOpacity="0.65" />
            <circle cx="5" cy="5" r="1" fill={mapColor('graphite-700')} fillOpacity="0.65" />
          </pattern>
        )}
      </defs>
      {selectedCasing && (
        <rect
          x="1.5"
          y="1.5"
          width="23"
          height="13"
          rx="2"
          fill="none"
          stroke={mapColor('navigation')}
          strokeWidth="4"
        />
      )}
      <rect
        x="2"
        y="2"
        width="22"
        height="12"
        rx="1.5"
        fill={pattern === 'none' ? fillColor : `url(#${patternRefId})`}
        fillOpacity={pattern === 'none' ? fillOpacity : 1}
        stroke={stroke}
        strokeWidth={strokeWidth}
        strokeDasharray={dashArray}
      />
    </svg>
  )
}

function LineLegendSwatch({
  stroke,
  dashArray,
  strokeWidth = 3,
}: {
  stroke: string
  dashArray?: string
  strokeWidth?: number
}) {
  return (
    <svg width="26" height="16" viewBox="0 0 26 16" aria-hidden="true" className="shrink-0">
      <line
        x1="2"
        y1="8"
        x2="24"
        y2="8"
        stroke={stroke}
        strokeWidth={strokeWidth}
        strokeDasharray={dashArray}
      />
    </svg>
  )
}

function PointLegendSwatch({
  stroke,
  fill,
}: {
  stroke: string
  fill: string
}) {
  return (
    <svg width="26" height="16" viewBox="0 0 26 16" aria-hidden="true" className="shrink-0">
      <circle cx="13" cy="8" r="5" fill={fill} stroke={stroke} strokeWidth="2.2" />
    </svg>
  )
}

export interface MapLegendOverlayProps {
  layerVisibility: LayerVisibilityState
  showBlockedOverlay: boolean
  basemapVisible: boolean
  analysisLegend?: AnalysisLegendSummary
  isDrawingMode?: boolean
}

export function MapLegendOverlay({
  layerVisibility,
  showBlockedOverlay,
  basemapVisible,
  analysisLegend,
  isDrawingMode = false,
}: MapLegendOverlayProps) {
  const [toggleOverride, setToggleOverride] = useState<{
    drawing: boolean
    open: boolean
  } | null>(null)
  const legendBodyId = useId()

  const defaultOpen = !isDrawingMode && (typeof window === 'undefined' ? true : window.innerWidth >= 1024)
  const open =
    toggleOverride !== null && toggleOverride.drawing === isDrawingMode
      ? toggleOverride.open
      : defaultOpen

  const showWorkZones = layerVisibility.workZones
  const showConflicts = layerVisibility.conflictOverlays
  const showBlocked = layerVisibility.blockedOverlays && showBlockedOverlay

  const activeStyle = zoneStyle('ACTIVE')
  const selectedStyle = zoneStyle('ACTIVE', true)
  const conflictOverlayStyle = warningStyle(true)
  const blockedOverlayStyle = warningStyle(false)
  const compStyle = comparisonZoneStyle()
  const nearbyStyle = nearbyZoneStyle()
  const sharedPolyStyle = sharedPolygonStyle()
  const sharedLineStyle = sharedBoundaryStyle()
  const touchStyle = touchPointMarkerStyle()
  const bufStyle = bufferOverlayStyle()
  const distLineStyle = shortestDistanceLineStyle()

  const hasAnalysisEntries = Boolean(
    analysisLegend &&
      (analysisLegend.hasComparisonZones ||
        analysisLegend.hasNearbyZones ||
        analysisLegend.hasSharedPolygons ||
        analysisLegend.hasSharedBoundaries ||
        analysisLegend.hasTouchPoints ||
        analysisLegend.hasBuffer ||
        analysisLegend.hasShortestLine),
  )

  const stateLabels: Record<(typeof ZONE_STATES)[number], string> = {
    ACTIVE: 'Active zone',
    DRAFT: 'Inactive (DRAFT)',
    SUSPENDED: 'Inactive (SUSPENDED)',
    ARCHIVED: 'Inactive (ARCHIVED)',
  }

  return (
    <section aria-label="Work-zone cartographic legend" className="map-key">
      <button
        type="button"
        className="map-legend-toggle"
        aria-expanded={open}
        aria-controls={legendBodyId}
        onClick={() =>
          setToggleOverride({ drawing: isDrawingMode, open: !open })
        }
      >
        <span className="font-semibold text-graphite-900">Legend</span>
        <Icon name={open ? 'chevronRight' : 'chevronLeft'} size={14} className="text-graphite-700" />
      </button>

      {open && (
        <div
          id={legendBodyId}
          tabIndex={0}
          role="region"
          aria-label="Work-zone legend key"
          className="map-legend-body text-graphite-900"
        >
          {showWorkZones && (
            <>
              <div className="map-legend-section">
                <strong className="map-legend-heading">Work zones</strong>
                {ZONE_STATES.map((status) => {
                  const st = zoneStyle(status)
                  return (
                    <div key={status} className="map-legend-item">
                      <PolygonLegendSwatch
                        stroke={st.color ?? mapColor('survey-blue-700')}
                        dashArray={typeof st.dashArray === 'string' ? st.dashArray : undefined}
                        fillColor={st.fillColor ?? mapColor('survey-blue-700')}
                        fillOpacity={st.fillOpacity ?? 0.2}
                      />
                      <span>{stateLabels[status]}</span>
                    </div>
                  )
                })}
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={selectedStyle.color ?? mapColor('survey-blue-700')}
                    fillColor={selectedStyle.fillColor ?? mapColor('survey-blue-700')}
                    fillOpacity={selectedStyle.fillOpacity ?? 0.36}
                    strokeWidth={2.5}
                    selectedCasing
                  />
                  <span>Selected zone</span>
                </div>
              </div>

              <div className="map-legend-section">
                <strong className="map-legend-heading">Analysis &amp; conflict state</strong>
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={activeStyle.color ?? mapColor('survey-blue-700')}
                    fillColor={activeStyle.fillColor ?? mapColor('survey-blue-700')}
                    fillOpacity={0.22}
                  />
                  <span>No detected conflict</span>
                </div>
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={mapColor('graphite-700')}
                    fillColor={mapColor('graphite-700')}
                    fillOpacity={0.14}
                    pattern="not-analysed"
                  />
                  <span>Not analysed</span>
                </div>
              </div>
            </>
          )}

          {(showConflicts || showBlocked) && (
            <div className="map-legend-section">
              <strong className="map-legend-heading">Operational overlays</strong>
              {showConflicts && (
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={conflictOverlayStyle.color ?? mapColor('hazard-crimson-700')}
                    dashArray="2 3"
                    fillColor={conflictOverlayStyle.color ?? mapColor('hazard-crimson-700')}
                    fillOpacity={0.25}
                    strokeWidth={2.5}
                    pattern="conflict"
                  />
                  <span>Conflict detected</span>
                </div>
              )}
              {showBlocked && (
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={blockedOverlayStyle.color ?? mapColor('graphite-700')}
                    dashArray="5 2 1 2"
                    fillColor={blockedOverlayStyle.color ?? mapColor('graphite-700')}
                    fillOpacity={0.2}
                    strokeWidth={2}
                    pattern="blocked"
                  />
                  <span>Blocked package</span>
                </div>
              )}
            </div>
          )}

          {hasAnalysisEntries && analysisLegend && (
            <div className="map-legend-section">
              <strong className="map-legend-heading">Spatial analysis overlays</strong>
              {analysisLegend.hasComparisonZones && (
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={compStyle.color ?? mapColor('map-comparison')}
                    dashArray={typeof compStyle.dashArray === 'string' ? compStyle.dashArray : undefined}
                    fillColor={compStyle.fillColor ?? mapColor('map-comparison')}
                    fillOpacity={compStyle.fillOpacity ?? 0.08}
                  />
                  <span>Comparison zone</span>
                </div>
              )}
              {analysisLegend.hasNearbyZones && (
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={nearbyStyle.color ?? mapColor('map-nearby')}
                    dashArray={typeof nearbyStyle.dashArray === 'string' ? nearbyStyle.dashArray : undefined}
                    fillColor={nearbyStyle.fillColor ?? mapColor('map-nearby')}
                    fillOpacity={nearbyStyle.fillOpacity ?? 0.1}
                  />
                  <span>Nearby zone</span>
                </div>
              )}
              {analysisLegend.hasSharedPolygons && (
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={sharedPolyStyle.color ?? mapColor('map-overlap')}
                    fillColor={sharedPolyStyle.fillColor ?? mapColor('map-overlap')}
                    fillOpacity={sharedPolyStyle.fillOpacity ?? 0.34}
                  />
                  <span>Shared overlap area</span>
                </div>
              )}
              {analysisLegend.hasSharedBoundaries && (
                <div className="map-legend-item">
                  <LineLegendSwatch
                    stroke={sharedLineStyle.color ?? mapColor('map-overlap')}
                    dashArray={typeof sharedLineStyle.dashArray === 'string' ? sharedLineStyle.dashArray : undefined}
                  />
                  <span>Shared boundary</span>
                </div>
              )}
              {analysisLegend.hasTouchPoints && (
                <div className="map-legend-item">
                  <PointLegendSwatch
                    stroke={touchStyle.color ?? mapColor('map-overlap')}
                    fill={touchStyle.fillColor ?? mapColor('warning-100')}
                  />
                  <span>Touch point</span>
                </div>
              )}
              {analysisLegend.hasBuffer && (
                <div className="map-legend-item">
                  <PolygonLegendSwatch
                    stroke={bufStyle.color ?? mapColor('map-buffer')}
                    dashArray={typeof bufStyle.dashArray === 'string' ? bufStyle.dashArray : undefined}
                    fillColor={bufStyle.fillColor ?? mapColor('map-buffer')}
                    fillOpacity={bufStyle.fillOpacity ?? 0.14}
                  />
                  <span>Temporary buffer</span>
                </div>
              )}
              {analysisLegend.hasShortestLine && (
                <div className="map-legend-item">
                  <LineLegendSwatch
                    stroke={distLineStyle.color ?? mapColor('advisory-indigo-700')}
                    dashArray={typeof distLineStyle.dashArray === 'string' ? distLineStyle.dashArray : undefined}
                    strokeWidth={2.5}
                  />
                  <span>Shortest distance</span>
                </div>
              )}
            </div>
          )}

          {!showWorkZones && !showConflicts && !showBlocked && !hasAnalysisEntries && (
            <p className="text-xs text-graphite-700">
              {basemapVisible
                ? 'All work-zone vector layers hidden. Basemap only.'
                : 'All map layers are currently hidden.'}
            </p>
          )}
        </div>
      )}
    </section>
  )
}
