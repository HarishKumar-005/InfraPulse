import { L } from './leafletGlobal'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { MapContainer, useMap } from 'react-leaflet'
import { Alert, Badge, Button, Input, Select } from '../ui/Primitives'
import { BasemapLayer } from './BasemapLayer'
import { MapFurniture } from './MapFurniture'
import { accuracyCircleStyle, geofenceStatusVisual, zoneStyle } from './mapStyles'
import { MAP_DEFAULT_CENTER, MAP_DEFAULT_ZOOM, MAP_TILE_URL } from '../../config/mapConfig'
import type { EvidenceCycleItemRead, EvidenceItemRead, GeofenceStatus } from '../../types/workPackage'
import type { WorkZoneFeature } from '../../types/workZone'
import { POOR_ACCURACY_THRESHOLD_M } from '../../utils/deviceMedia'
import {
  captureMethodLabel,
  evidenceLocationStatusLabel,
  formatAppDateTime,
  formatGeofencePlainLabel,
} from '../../features/coordination/statusHelpers'

export interface EvidenceMapItem {
  item: EvidenceItemRead | EvidenceCycleItemRead
  requirementCode: string
  requirementLabel: string
  slideIndex: number
}

export interface EvidenceLocationMapProps {
  assignedZone: WorkZoneFeature | null
  assignedZoneLoading?: boolean
  assignedZoneError?: string | null
  onRetryZone?: () => void
  evidenceItems: EvidenceMapItem[]
  selectedEvidenceId: string | null
  onSelectEvidence: (evidenceId: string) => void
  onOpenFullPreview?: (evidenceId: string) => void
  onReEvaluateGeofence?: (evidenceId: string) => void
  isReEvaluatingGeofence?: boolean
}

interface GeotaggedPointEntry {
  entry: EvidenceMapItem
  latitude: number
  longitude: number
  accuracyM: number | null
  anchorOffsetPx: [number, number]
}

const ALL_STATUS_FILTERS: readonly GeofenceStatus[] = [
  'WITHIN_ZONE',
  'OUTSIDE_ZONE',
  'BOUNDARY_UNCERTAIN',
  'LOW_ACCURACY',
  'NOT_CHECKED',
  'INVALID_LOCATION',
  'ZONE_UNAVAILABLE',
  'CHECK_FAILED',
]

function computeOverlapAnchorOffsets(entries: EvidenceMapItem[]): GeotaggedPointEntry[] {
  const geotagged: Array<{
    entry: EvidenceMapItem
    latitude: number
    longitude: number
    accuracyM: number | null
  }> = []

  for (const entry of entries) {
    const loc = entry.item.location
    if (
      loc &&
      loc.latitude !== null &&
      loc.longitude !== null &&
      Number.isFinite(loc.latitude) &&
      Number.isFinite(loc.longitude)
    ) {
      geotagged.push({
        entry,
        latitude: loc.latitude,
        longitude: loc.longitude,
        accuracyM: loc.accuracy_m,
      })
    }
  }

  // Group markers within ~5 m so co-located photos remain individually clickable
  // while keeping their true LatLng coordinates and accuracy circles exact.
  const buckets = new Map<string, number[]>()
  geotagged.forEach((pt, idx) => {
    const key = `${pt.latitude.toFixed(4)}:${pt.longitude.toFixed(4)}`
    const list = buckets.get(key)
    if (list) {
      list.push(idx)
    } else {
      buckets.set(key, [idx])
    }
  })

  return geotagged.map((pt, idx) => {
    const key = `${pt.latitude.toFixed(4)}:${pt.longitude.toFixed(4)}`
    const peers = buckets.get(key) ?? [idx]
    if (peers.length === 1) {
      return { ...pt, anchorOffsetPx: [0, 0] }
    }
    const posInBucket = peers.indexOf(idx)
    const angle = (2 * Math.PI * posInBucket) / peers.length
    const radiusPx = 15
    return {
      ...pt,
      anchorOffsetPx: [Math.round(Math.cos(angle) * radiusPx), Math.round(Math.sin(angle) * radiusPx)],
    }
  })
}

function buildPinIcon(args: {
  displayNumber: number
  status: GeofenceStatus | undefined
  isSelected: boolean
  isStale: boolean
  isSubmissionTime: boolean
  anchorOffsetPx: [number, number]
}): L.DivIcon {
  const visual = geofenceStatusVisual(args.status)
  const borderStyle = args.isSubmissionTime ? 'dashed' : 'solid'
  const ringStyle = args.isSelected
    ? 'box-shadow: 0 0 0 3px #172F3D, 0 2px 6px rgba(23,47,61,0.35); transform: scale(1.1);'
    : 'box-shadow: 0 1px 4px rgba(23,47,61,0.28);'
  const staleDot = args.isStale
    ? `<span style="position:absolute;top:-5px;right:-5px;width:11px;height:11px;border-radius:999px;background:#994619;border:1.5px solid #fff;font-size:8px;line-height:8px;color:#fff;text-align:center;">!</span>`
    : ''

  // Safe static-only values (integer index, static enum symbol & palette color)
  const html = `
    <div style="position:relative;display:inline-flex;align-items:center;gap:3px;min-width:34px;height:26px;padding:0 7px;border-radius:999px;background:${visual.fillColor};color:${visual.strokeColor};border:2px ${borderStyle} ${visual.strokeColor};font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11px;font-weight:700;${ringStyle}">
      <span aria-hidden="true">${visual.symbol}</span>
      <span>#${args.displayNumber}</span>
      ${staleDot}
    </div>
  `.trim()

  return L.divIcon({
    className: 'evidence-geofence-div-icon',
    html,
    iconSize: [42, 28],
    iconAnchor: [21 - args.anchorOffsetPx[0], 14 - args.anchorOffsetPx[1]],
  })
}

function provenanceDisplayText(provenance: string | undefined): string {
  switch (provenance) {
    case 'CAPTURE_TIME_DEVICE_FIX':
      return 'Capture-time device fix (in-app camera)'
    case 'SUBMISSION_TIME_DEVICE_FIX':
      return 'Submission-time device fix (existing photo — NOT original capture location)'
    case 'NONE':
      return 'No device location recorded'
    default:
      return 'Legacy upload (no location metadata)'
  }
}

interface ControllerProps {
  assignedZone: WorkZoneFeature | null
  showZoneBoundary: boolean
  showEvidenceMarkers: boolean
  showAccuracyCircles: boolean
  visiblePoints: GeotaggedPointEntry[]
  selectedEvidenceId: string | null
  onSelectEvidence: (evidenceId: string) => void
  fitMode: 'all' | 'zone' | 'selected'
  fitTriggerKey: number
}

function EvidenceLocationMapController({
  assignedZone,
  showZoneBoundary,
  showEvidenceMarkers,
  showAccuracyCircles,
  visiblePoints,
  selectedEvidenceId,
  onSelectEvidence,
  fitMode,
  fitTriggerKey,
}: ControllerProps) {
  const map = useMap()
  const zoneGroupRef = useRef<L.FeatureGroup | null>(null)
  const accuracyGroupRef = useRef<L.FeatureGroup | null>(null)
  const markerGroupRef = useRef<L.FeatureGroup | null>(null)
  const selectCbRef = useRef(onSelectEvidence)
  const initialFitDoneRef = useRef(false)
  const lastFitTriggerRef = useRef(fitTriggerKey)
  const lastZoneIdRef = useRef<string | null>(null)

  useEffect(() => {
    selectCbRef.current = onSelectEvidence
  }, [onSelectEvidence])

  // Render authoritative assigned work-zone polygon (with holes and multi-components)
  useEffect(() => {
    const group = zoneGroupRef.current ?? L.featureGroup()
    zoneGroupRef.current = group
    if (!map.hasLayer(group)) {
      group.addTo(map)
    }
    group.clearLayers()

    if (!assignedZone || !showZoneBoundary) {
      return
    }

    const baseStyle = zoneStyle(assignedZone.properties.status, true)
    const casing = L.geoJSON(assignedZone, {
      pmIgnore: true,
      interactive: false,
      style: {
        color: '#FFFFFF',
        weight: 6,
        opacity: 0.95,
        fill: false,
      },
    })
    const polygonLayer = L.geoJSON(assignedZone, {
      pmIgnore: true,
      style: () => ({
        ...baseStyle,
        weight: 3.5,
        fillOpacity: 0.16,
      }),
    })
    const tooltip = document.createElement('span')
    tooltip.textContent = `${assignedZone.properties.name} · ${assignedZone.properties.status} (Assigned zone)`
    polygonLayer.bindTooltip(tooltip, { sticky: true, className: 'zone-tooltip' })

    group.addLayer(casing)
    group.addLayer(polygonLayer)
  }, [map, assignedZone, showZoneBoundary])

  // Render accuracy circles and evidence markers independently
  useEffect(() => {
    const accGroup = accuracyGroupRef.current ?? L.featureGroup()
    const markerGroup = markerGroupRef.current ?? L.featureGroup()
    accuracyGroupRef.current = accGroup
    markerGroupRef.current = markerGroup
    if (!map.hasLayer(accGroup)) {
      accGroup.addTo(map)
    }
    if (!map.hasLayer(markerGroup)) {
      markerGroup.addTo(map)
    }

    accGroup.clearLayers()
    markerGroup.clearLayers()

    for (const pt of visiblePoints) {
      const ev = pt.entry.item
      const isSelected = ev.id === selectedEvidenceId
      const status = ev.geofence?.geofence_status

      if (showAccuracyCircles && pt.accuracyM !== null && pt.accuracyM > 0) {
        const circle = L.circle([pt.latitude, pt.longitude], {
          radius: pt.accuracyM,
          pmIgnore: true,
          ...accuracyCircleStyle(status, isSelected),
        })
        accGroup.addLayer(circle)
      }

      if (showEvidenceMarkers) {
        const icon = buildPinIcon({
          displayNumber: pt.entry.slideIndex + 1,
          status,
          isSelected,
          isStale: Boolean(ev.geofence?.is_stale),
          isSubmissionTime: ev.location?.location_provenance === 'SUBMISSION_TIME_DEVICE_FIX',
          anchorOffsetPx: pt.anchorOffsetPx,
        })
        const marker = L.marker([pt.latitude, pt.longitude], {
          icon,
          zIndexOffset: isSelected ? 1000 : pt.entry.slideIndex * 10,
          title: `Photo #${pt.entry.slideIndex + 1}: ${ev.original_filename}`,
          keyboard: true,
        })
        const tip = document.createElement('span')
        const visual = geofenceStatusVisual(status)
        tip.textContent = `#${pt.entry.slideIndex + 1} ${ev.original_filename} · ${visual.symbol} ${status ?? 'NOT_CHECKED'}${pt.accuracyM !== null ? ` (±${pt.accuracyM} m)` : ''}`
        marker.bindTooltip(tip, { direction: 'top', offset: [0, -10] })
        marker.on('click', () => {
          selectCbRef.current(ev.id)
        })
        markerGroup.addLayer(marker)
      }
    }
  }, [map, visiblePoints, selectedEvidenceId, showAccuracyCircles, showEvidenceMarkers])

  // Fit bounds on initial data load, zone change, or explicit user zoom actions
  useEffect(() => {
    const explicitTrigger = fitTriggerKey !== lastFitTriggerRef.current
    const zoneChanged = (assignedZone?.id ?? null) !== lastZoneIdRef.current
    if (initialFitDoneRef.current && !explicitTrigger && !zoneChanged) {
      return
    }
    lastFitTriggerRef.current = fitTriggerKey
    lastZoneIdRef.current = assignedZone?.id ?? null

    if (explicitTrigger && fitMode === 'selected') {
      const target = visiblePoints.find((pt) => pt.entry.item.id === selectedEvidenceId)
      if (target) {
        const diameterMeters = Math.max(target.accuracyM ?? 25, 25) * 2
        const bounds = L.latLng(target.latitude, target.longitude).toBounds(diameterMeters)
        if (bounds.isValid()) {
          map.fitBounds(bounds, { padding: [36, 36], maxZoom: 19, animate: false })
          initialFitDoneRef.current = true
          return
        }
        map.setView([target.latitude, target.longitude], 18, { animate: false })
        initialFitDoneRef.current = true
        return
      }
    }

    if (explicitTrigger && fitMode === 'zone' && assignedZone) {
      const b = L.geoJSON(assignedZone).getBounds()
      if (b.isValid()) {
        map.fitBounds(b, { padding: [28, 28], maxZoom: 18, animate: false })
        initialFitDoneRef.current = true
        return
      }
    }

    const bounds = L.latLngBounds([])
    if (assignedZone) {
      const zb = L.geoJSON(assignedZone).getBounds()
      if (zb.isValid()) {
        bounds.extend(zb)
      }
    }
    for (const pt of visiblePoints) {
      bounds.extend([pt.latitude, pt.longitude])
    }

    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [30, 30], maxZoom: 18, animate: false })
      initialFitDoneRef.current = true
    } else if (!initialFitDoneRef.current) {
      map.setView([MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]], MAP_DEFAULT_ZOOM, {
        animate: false,
      })
      initialFitDoneRef.current = true
    }
  }, [map, assignedZone, visiblePoints, selectedEvidenceId, fitMode, fitTriggerKey])

  useEffect(() => {
    return () => {
      zoneGroupRef.current?.remove()
      zoneGroupRef.current = null
      accuracyGroupRef.current?.remove()
      accuracyGroupRef.current = null
      markerGroupRef.current?.remove()
      markerGroupRef.current = null
    }
  }, [])

  return null
}

export function EvidenceLocationMap({
  assignedZone,
  assignedZoneLoading = false,
  assignedZoneError = null,
  onRetryZone,
  evidenceItems,
  selectedEvidenceId,
  onSelectEvidence,
  onOpenFullPreview,
  onReEvaluateGeofence,
  isReEvaluatingGeofence = false,
}: EvidenceLocationMapProps) {
  const statusFilterId = useId()
  const [tileFailed, setTileFailed] = useState(false)
  const [basemapRetryKey, setBasemapRetryKey] = useState(0)
  const [showZoneBoundary, setShowZoneBoundary] = useState(true)
  const [showEvidenceMarkers, setShowEvidenceMarkers] = useState(true)
  const [showAccuracyCircles, setShowAccuracyCircles] = useState(true)
  const [statusFilter, setStatusFilter] = useState<GeofenceStatus | 'ALL'>('ALL')
  const [fitMode, setFitMode] = useState<'all' | 'zone' | 'selected'>('all')
  const [fitTriggerKey, setFitTriggerKey] = useState(0)

  const filteredItems = useMemo(() => {
    if (statusFilter === 'ALL') {
      return evidenceItems
    }
    return evidenceItems.filter(
      (entry) => (entry.item.geofence?.geofence_status ?? 'NOT_CHECKED') === statusFilter,
    )
  }, [evidenceItems, statusFilter])

  const allGeotaggedPoints = useMemo(
    () => computeOverlapAnchorOffsets(evidenceItems),
    [evidenceItems],
  )
  const visiblePoints = useMemo(
    () => computeOverlapAnchorOffsets(filteredItems),
    [filteredItems],
  )

  const selectedEntry = useMemo(
    () => evidenceItems.find((entry) => entry.item.id === selectedEvidenceId) ?? evidenceItems[0] ?? null,
    [evidenceItems, selectedEvidenceId],
  )

  const selectedPoint = useMemo(
    () =>
      selectedEntry
        ? (allGeotaggedPoints.find((pt) => pt.entry.item.id === selectedEntry.item.id) ?? null)
        : null,
    [allGeotaggedPoints, selectedEntry],
  )

  const activeLegendStatuses = useMemo(() => {
    const present = new Set<GeofenceStatus>()
    for (const pt of visiblePoints) {
      present.add(pt.entry.item.geofence?.geofence_status ?? 'NOT_CHECKED')
    }
    return ALL_STATUS_FILTERS.filter((s) => present.has(s))
  }, [visiblePoints])

  const availableStatusesForFilter = useMemo(() => {
    const present = new Set<GeofenceStatus>()
    for (const entry of evidenceItems) {
      present.add(entry.item.geofence?.geofence_status ?? 'NOT_CHECKED')
    }
    return ALL_STATUS_FILTERS.filter((s) => present.has(s))
  }, [evidenceItems])

  const anyStale = useMemo(
    () => evidenceItems.some((entry) => Boolean(entry.item.geofence?.is_stale)),
    [evidenceItems],
  )

  return (
    <section
      aria-label="Inspector evidence location map"
      className="flex flex-col gap-2.5 rounded-control border border-line-300 bg-drafting-0 p-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-[13px] font-semibold uppercase tracking-wide text-graphite-900">
            Evidence Location &amp; Work-Zone Map
          </h4>
          <p className="text-[12px] text-graphite-700">
            {assignedZone
              ? `${assignedZone.properties.name} (${assignedZone.properties.status})`
              : 'Assigned work-zone geometry'}{' '}
            · {allGeotaggedPoints.length} of {evidenceItems.length} photo(s) geotagged
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {anyStale && (
            <Badge className="rounded-badge border border-fault-rust-700 bg-fault-rust-100 px-2 py-0.5 tabular-nums-mono text-[11px] font-semibold text-fault-rust-700">
              STALE ZONE EVALUATION
            </Badge>
          )}
          <Button
            type="button"
            variant="outline"
            className="ui-button--compact min-h-11 lg:min-h-8"
            onClick={() => {
              setFitMode('all')
              setFitTriggerKey((k) => k + 1)
            }}
          >
            Reset map view
          </Button>
          <Button
            type="button"
            variant="outline"
            className="ui-button--compact min-h-11 lg:min-h-8"
            disabled={!assignedZone}
            onClick={() => {
              setFitMode('zone')
              setFitTriggerKey((k) => k + 1)
            }}
          >
            Zoom to zone
          </Button>
          <Button
            type="button"
            variant="outline"
            className="ui-button--compact min-h-11 lg:min-h-8"
            disabled={!selectedPoint}
            onClick={() => {
              setFitMode('selected')
              setFitTriggerKey((k) => k + 1)
            }}
          >
            Zoom to selected
          </Button>
        </div>
      </div>

      {/* Layer toggles and status filter */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[12px]">
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-graphite-900 lg:min-h-7">
            <Input
              type="checkbox"
              checked={showZoneBoundary}
              onChange={(e) => setShowZoneBoundary(e.target.checked)}
              className="h-4 w-4 accent-survey-blue-700"
            />
            <span>Assigned work zone</span>
          </label>
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-graphite-900 lg:min-h-7">
            <Input
              type="checkbox"
              checked={showEvidenceMarkers}
              onChange={(e) => setShowEvidenceMarkers(e.target.checked)}
              className="h-4 w-4 accent-survey-blue-700"
            />
            <span>Evidence markers</span>
          </label>
          <label className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-graphite-900 lg:min-h-7">
            <Input
              type="checkbox"
              checked={showAccuracyCircles}
              onChange={(e) => setShowAccuracyCircles(e.target.checked)}
              className="h-4 w-4 accent-survey-blue-700"
            />
            <span>GPS accuracy circles</span>
          </label>
        </div>

        <div className="flex items-center gap-1.5">
          <label htmlFor={statusFilterId} className="text-[11.5px] font-semibold text-graphite-700">
            Status filter:
          </label>
          <Select
            id={statusFilterId}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as GeofenceStatus | 'ALL')}
            className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-2 py-1 text-[12px] text-graphite-900 lg:min-h-8"
          >
            <option value="ALL">All statuses ({evidenceItems.length})</option>
            {availableStatusesForFilter.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {assignedZoneLoading && (
        <Alert
          role="status"
          className="rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[12px] text-graphite-700"
        >
          Loading assigned work-zone boundary...
        </Alert>
      )}

      {assignedZoneError && (
        <Alert
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 px-2.5 py-2 text-[12px] text-hazard-crimson-700"
        >
          <span>{assignedZoneError}</span>
          {onRetryZone && (
            <Button
              type="button"
              variant="secondary"
              className="ui-button--compact min-h-9"
              onClick={onRetryZone}
            >
              Retry zone
            </Button>
          )}
        </Alert>
      )}

      {!assignedZoneLoading && !assignedZoneError && !assignedZone && (
        <Alert
          role="status"
          className="rounded-control border border-fault-rust-700 bg-fault-rust-100 px-2.5 py-2 text-[12px] text-fault-rust-700"
        >
          Assigned work-zone geometry is unavailable (ZONE_UNAVAILABLE). Centered using Chennai default reference coordinates.
        </Alert>
      )}

      {evidenceItems.length > 0 && allGeotaggedPoints.length === 0 && (
        <Alert
          role="status"
          className="rounded-control border border-line-300 bg-survey-50 px-2.5 py-2 text-[12px] text-graphite-700"
        >
          No evidence photographs in this submission cycle carry usable GPS coordinates; no fabricated photo markers are shown on the map.
        </Alert>
      )}

      {/* Map Viewport */}
      <div className="evidence-location-map-frame relative h-[300px] w-full overflow-hidden rounded-control border border-line-300 sm:h-[340px]">
        {(!MAP_TILE_URL || tileFailed) && (
          <div className="absolute top-2 right-2 z-[450] flex items-center gap-2 rounded-control border border-line-300 bg-drafting-0/95 px-2.5 py-1.5 text-[11.5px] text-graphite-900 shadow-sm">
            <span>Basemap unavailable. Vector layers remain active.</span>
            {MAP_TILE_URL && (
              <Button
                type="button"
                variant="secondary"
                className="ui-button--compact min-h-7"
                onClick={() => {
                  setTileFailed(false)
                  setBasemapRetryKey((k) => k + 1)
                }}
              >
                Retry basemap
              </Button>
            )}
          </div>
        )}

        <MapContainer
          center={[MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]]}
          zoom={MAP_DEFAULT_ZOOM}
          maxZoom={22}
          className="h-full w-full"
          scrollWheelZoom
        >
          {MAP_TILE_URL && !tileFailed && (
            <BasemapLayer key={basemapRetryKey} onFailure={() => setTileFailed(true)} />
          )}
          <MapFurniture />
          <EvidenceLocationMapController
            assignedZone={assignedZone}
            showZoneBoundary={showZoneBoundary}
            showEvidenceMarkers={showEvidenceMarkers}
            showAccuracyCircles={showAccuracyCircles}
            visiblePoints={visiblePoints}
            selectedEvidenceId={selectedEntry?.item.id ?? null}
            onSelectEvidence={onSelectEvidence}
            fitMode={fitMode}
            fitTriggerKey={fitTriggerKey}
          />
        </MapContainer>
      </div>

      {/* Dynamic Legend for Active Layers */}
      <div
        role="region"
        aria-label="Evidence map legend"
        className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[11.5px] text-graphite-700"
      >
        <span className="font-semibold text-graphite-900">Legend:</span>
        {showZoneBoundary && assignedZone && (
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="inline-block h-3 w-4 rounded-xs border-2 border-survey-blue-700 bg-survey-blue-100"
            />
            Assigned work zone
          </span>
        )}
        {showEvidenceMarkers && (
          <>
            <span className="inline-flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block rounded-full border-2 border-solid border-graphite-700 bg-drafting-0 px-1.5 tabular-nums-mono text-[10px] font-bold"
              >
                #
              </span>
              Capture-time fix (solid)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block rounded-full border-2 border-dashed border-graphite-700 bg-drafting-0 px-1.5 tabular-nums-mono text-[10px] font-bold"
              >
                #
              </span>
              Submission-time fix (dashed)
            </span>
          </>
        )}
        {showAccuracyCircles && visiblePoints.some((pt) => pt.accuracyM !== null) && (
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="inline-block h-3.5 w-3.5 rounded-full border border-dashed border-survey-blue-700 bg-survey-blue-100/50"
            />
            Reported GPS accuracy radius (m)
          </span>
        )}
        {activeLegendStatuses.map((status) => {
          const vis = geofenceStatusVisual(status)
          return (
            <span key={status} className="inline-flex items-center gap-1">
              <Badge className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[10.5px] font-semibold ${vis.badgeClasses}`}>
                {vis.symbol} {status}
              </Badge>
            </span>
          )
        })}
      </div>

      {/* Selected Evidence Map Inspection Card */}
      {selectedEntry && (
        <div
          role="region"
          aria-label="Selected map evidence details"
          className="rounded-control border border-line-300 bg-survey-50 p-2.5 text-[12px]"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0 flex-1">
              <p className="truncate font-semibold text-graphite-900">
                Selected Photo #{selectedEntry.slideIndex + 1}: {selectedEntry.item.original_filename}
              </p>
              <p className="text-[11.5px] text-graphite-700">
                {selectedEntry.requirementLabel}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {(() => {
                const gfStatus = selectedEntry.item.geofence?.geofence_status ?? 'NOT_CHECKED'
                const vis = geofenceStatusVisual(gfStatus)
                return (
                  <Badge className={`rounded-badge border px-2 py-0.5 text-[11px] font-semibold ${vis.badgeClasses}`}>
                    {vis.symbol} {formatGeofencePlainLabel(gfStatus)}
                  </Badge>
                )
              })()}
              {selectedEntry.item.geofence?.is_stale && (
                <Badge className="rounded-badge border border-fault-rust-700 bg-fault-rust-100 px-1.5 py-0.5 text-[11px] font-semibold text-fault-rust-700">
                  Outdated check
                </Badge>
              )}
            </div>
          </div>

          {!selectedPoint && (
            <p className="mt-1.5 rounded-control border border-line-200 bg-drafting-0 px-2 py-1.5 text-[11.5px] text-graphite-700">
              No GPS coordinates recorded for this photograph (
              {selectedEntry.item.location?.location_status
                ? evidenceLocationStatusLabel(selectedEntry.item.location.location_status)
                : 'legacy upload'}
              ); no marker plotted.
            </p>
          )}

          {selectedEntry.item.location?.location_provenance === 'SUBMISSION_TIME_DEVICE_FIX' && (
            <p className="mt-1.5 rounded-control border border-fault-rust-700 bg-fault-rust-100 px-2 py-1.5 text-[11.5px] font-medium text-fault-rust-700">
              Submission-time device reading: uploaded existing photograph. Coordinates represent
              submission location, NOT original photograph capture location.
            </p>
          )}

          <dl className="mt-2 grid grid-cols-1 gap-x-3 gap-y-1.5 rounded-control border border-line-200 bg-drafting-0 p-2 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Assigned Work Zone</dt>
              <dd className="text-graphite-900">
                {assignedZone?.properties.name ??
                  selectedEntry.item.geofence?.work_zone_name ??
                  'Unavailable'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Capture Method</dt>
              <dd className="text-graphite-900">
                {captureMethodLabel(selectedEntry.item.location?.capture_method)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Location Provenance</dt>
              <dd className="text-graphite-900">
                {provenanceDisplayText(selectedEntry.item.location?.location_provenance)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">GPS Accuracy</dt>
              <dd
                className={`tabular-nums-mono ${
                  selectedEntry.item.location?.accuracy_m !== null &&
                  selectedEntry.item.location?.accuracy_m !== undefined &&
                  selectedEntry.item.location.accuracy_m > POOR_ACCURACY_THRESHOLD_M
                    ? 'font-semibold text-fault-rust-700'
                    : 'text-graphite-900'
                }`}
              >
                {selectedEntry.item.location?.accuracy_m !== null &&
                selectedEntry.item.location?.accuracy_m !== undefined
                  ? `±${selectedEntry.item.location.accuracy_m} m`
                  : 'N/A'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Boundary Distance</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {selectedEntry.item.geofence?.distance_to_boundary_m !== null &&
                selectedEntry.item.geofence?.distance_to_boundary_m !== undefined
                  ? `${selectedEntry.item.geofence.distance_to_boundary_m.toFixed(2)} m`
                  : 'N/A'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Location Acquired (IST)</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {selectedEntry.item.location?.location_acquired_at
                  ? formatAppDateTime(selectedEntry.item.location.location_acquired_at)
                  : 'Not recorded'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Photo Captured (IST)</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {selectedEntry.item.location?.capture_method === 'EXISTING_PHOTO'
                  ? 'Not established (existing photo)'
                  : selectedEntry.item.location?.photo_captured_at
                    ? formatAppDateTime(selectedEntry.item.location.photo_captured_at)
                    : 'Not recorded'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Geofence Evaluated (IST)</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {selectedEntry.item.geofence?.evaluated_at
                  ? formatAppDateTime(selectedEntry.item.geofence.evaluated_at)
                  : 'Not evaluated'}
              </dd>
            </div>
          </dl>

          {((selectedEntry.item.geofence?.is_stale && selectedEntry.item.geofence.stale_reason) ||
            selectedEntry.item.geofence?.geofence_status === 'CHECK_FAILED') && (
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-control border border-fault-rust-700 bg-fault-rust-100 px-2 py-1.5 text-[11.5px] text-fault-rust-700">
              <span>
                {selectedEntry.item.geofence.stale_reason ??
                  selectedEntry.item.geofence.reason ??
                  'Geofence verification did not complete cleanly. Re-evaluate to retry.'}
              </span>
              {onReEvaluateGeofence && (
                <Button
                  type="button"
                  variant="secondary"
                  className="ui-button--compact min-h-9"
                  disabled={isReEvaluatingGeofence}
                  onClick={() => onReEvaluateGeofence(selectedEntry.item.id)}
                >
                  {isReEvaluatingGeofence ? 'Re-evaluating...' : 'Re-evaluate'}
                </Button>
              )}
            </div>
          )}

          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <p className="text-[11px] text-advisory-indigo-700">
              Advisory location check only; never approves or rejects work automatically.
            </p>
            {onOpenFullPreview && (
              <Button
                type="button"
                variant="outline"
                className="ui-button--compact min-h-11 lg:min-h-8"
                onClick={() => onOpenFullPreview(selectedEntry.item.id)}
              >
                Inspect photo in viewer
              </Button>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
