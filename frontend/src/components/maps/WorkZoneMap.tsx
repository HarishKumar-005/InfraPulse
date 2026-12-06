import { L } from './leafletGlobal'
import '@geoman-io/leaflet-geoman-free'
import '@geoman-io/leaflet-geoman-free/dist/leaflet-geoman.css'
import { useEffect, useRef } from 'react'
import { mapColor } from './mapTheme'
import { MapContainer, TileLayer, useMap } from 'react-leaflet'
import {
  MAP_ATTRIBUTION,
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
  MAP_TILE_URL,
} from '../../config/mapConfig'
import type {
  GeoJsonZoneGeometry,
  WorkZoneFeature,
  WorkZoneStatus,
} from '../../types/workZone'

export interface WorkZoneMapProps {
  zones: WorkZoneFeature[]
  selectedZoneId: string | null
  onSelectZone: (zoneId: string) => void
  mode: 'view' | 'draw-new' | 'edit-draft'
  pendingNewGeometry: GeoJsonZoneGeometry | null
  editingZone: WorkZoneFeature | null
  fitRequestKey: number
  onDraftGeometryCaptured: (geometry: GeoJsonZoneGeometry) => void
  onEditedGeometryChange: (geometry: GeoJsonZoneGeometry) => void
  conflictZoneIds?: readonly string[]
  blockedZoneIds?: readonly string[]
  focusZoneId?: string | null
  focusZoneRequestKey?: number
  showCoordinationLegend?: boolean
}

function styleForZone(
  status: WorkZoneStatus,
  isSelected: boolean,
  isConflict: boolean,
  isBlocked: boolean,
): L.PathOptions {
  if (isConflict) {
    return {
      color: mapColor('hazard-crimson-700', '#A12E40'),
      weight: isSelected ? 4 : 3,
      dashArray: '2 4',
      opacity: 1,
      fillColor: mapColor('hazard-crimson-100', '#FBECEF'),
      fillOpacity: isSelected ? 0.34 : 0.24,
    }
  }
  if (isBlocked) {
    return {
      color: mapColor('graphite-700', '#52616A'),
      weight: isSelected ? 3.5 : 2.5,
      dashArray: '6 3 1 3',
      opacity: 1,
      fillColor: mapColor('survey-50', '#EAEDEB'),
      fillOpacity: isSelected ? 0.3 : 0.2,
    }
  }
  switch (status) {
    case 'ACTIVE':
      return {
        color: mapColor('survey-blue-700', '#245D78'),
        weight: isSelected ? 4 : 2.5,
        opacity: 1,
        fillColor: mapColor('survey-blue-100', '#E7F0F5'),
        fillOpacity: isSelected ? 0.3 : 0.18,
      }
    case 'SUSPENDED':
      return {
        color: mapColor('fault-rust-700', '#994619'),
        weight: isSelected ? 3.5 : 2.5,
        dashArray: '6 3 1 3',
        opacity: 1,
        fillColor: mapColor('fault-rust-100', '#FFF0E5'),
        fillOpacity: isSelected ? 0.28 : 0.14,
      }
    case 'ARCHIVED':
      return {
        color: mapColor('graphite-500', '#5D6C74'),
        weight: isSelected ? 2.5 : 1.5,
        dashArray: '2 4',
        opacity: 0.75,
        fillColor: mapColor('survey-50', '#EAEDEB'),
        fillOpacity: 0.08,
      }
    case 'DRAFT':
    default:
      return {
        color: mapColor('graphite-500', '#5D6C74'),
        weight: isSelected ? 3.5 : 2,
        dashArray: '8 5',
        opacity: 1,
        fillColor: mapColor('graphite-500', '#5D6C74'),
        fillOpacity: isSelected ? 0.22 : 0.12,
      }
  }
}

function extractGeometryFromLayer(layer: L.Layer): GeoJsonZoneGeometry | null {
  if (!('toGeoJSON' in layer) || typeof layer.toGeoJSON !== 'function') {
    return null
  }
  const geo = (layer as L.Polygon | L.FeatureGroup).toGeoJSON()
  if (geo.type === 'Feature') {
    const g = geo.geometry
    if (g.type === 'Polygon' || g.type === 'MultiPolygon') {
      return g
    }
    return null
  }
  if (geo.type === 'FeatureCollection') {
    const polygons: number[][][][] = []
    for (const feature of geo.features) {
      if (feature.geometry.type === 'Polygon') {
        polygons.push(feature.geometry.coordinates)
      } else if (feature.geometry.type === 'MultiPolygon') {
        polygons.push(...feature.geometry.coordinates)
      }
    }
    if (polygons.length > 0) {
      return { type: 'MultiPolygon', coordinates: polygons }
    }
  }
  return null
}

function markNonEditableRecursively(layer: L.Layer): void {
  const target = layer as L.Layer & {
    options: L.LayerOptions & { pmIgnore?: boolean }
    eachLayer?: (fn: (child: L.Layer) => void) => void
  }
  target.options.pmIgnore = true
  if (typeof target.eachLayer === 'function') {
    target.eachLayer((child) => markNonEditableRecursively(child))
  }
}

function WorkZoneMapController({
  zones,
  selectedZoneId,
  onSelectZone,
  mode,
  pendingNewGeometry,
  editingZone,
  fitRequestKey,
  onDraftGeometryCaptured,
  onEditedGeometryChange,
  conflictZoneIds = [],
  blockedZoneIds = [],
  focusZoneId = null,
  focusZoneRequestKey = 0,
}: WorkZoneMapProps) {
  const map = useMap()
  const persistedGroupRef = useRef<L.FeatureGroup | null>(null)
  const previewGroupRef = useRef<L.FeatureGroup | null>(null)
  const editGroupRef = useRef<L.FeatureGroup | null>(null)
  const hasFittedInitialRef = useRef(false)
  const lastFitKeyRef = useRef(fitRequestKey)
  const lastZoneFocusKeyRef = useRef(focusZoneRequestKey)

  const onSelectRef = useRef(onSelectZone)
  const onDraftCaptureRef = useRef(onDraftGeometryCaptured)
  const onEditChangeRef = useRef(onEditedGeometryChange)

  useEffect(() => {
    onSelectRef.current = onSelectZone
    onDraftCaptureRef.current = onDraftGeometryCaptured
    onEditChangeRef.current = onEditedGeometryChange
  }, [onSelectZone, onDraftGeometryCaptured, onEditedGeometryChange])

  // Render persisted GeoJSON layers safely (pmIgnore = true for all non-edited layers)
  useEffect(() => {
    const group = persistedGroupRef.current ?? L.featureGroup().addTo(map)
    persistedGroupRef.current = group
    group.clearLayers()

    const conflictSet = new Set(conflictZoneIds)
    const blockedSet = new Set(blockedZoneIds)

    for (const feature of zones) {
      if (mode === 'edit-draft' && editingZone?.id === feature.id) {
        continue
      }
      const isSelected = feature.id === selectedZoneId
      const isConflict = conflictSet.has(feature.id)
      const isBlocked = !isConflict && blockedSet.has(feature.id)
      const geoLayer = L.geoJSON(feature, {
        pmIgnore: true,
        style: () => styleForZone(feature.properties.status, isSelected, isConflict, isBlocked),
      })
      markNonEditableRecursively(geoLayer)
      const coordTag = isConflict ? ' · CONFLICT' : isBlocked ? ' · BLOCKED' : ''
      geoLayer.bindTooltip(
        `${feature.properties.name} (${feature.properties.status}${coordTag})`,
        { sticky: true },
      )
      geoLayer.on('click', () => {
        onSelectRef.current(feature.id)
      })
      group.addLayer(geoLayer)
    }

    const shouldFit =
      (zones.length > 0 && !hasFittedInitialRef.current) ||
      lastFitKeyRef.current !== fitRequestKey
    if (shouldFit && zones.length > 0) {
      const boundsGroup = L.featureGroup(
        zones.map((z) => L.geoJSON(z)),
      )
      const bounds = boundsGroup.getBounds()
      if (bounds.isValid()) {
        map.fitBounds(bounds, { padding: [32, 32], maxZoom: 17 })
        hasFittedInitialRef.current = true
      }
      lastFitKeyRef.current = fitRequestKey
    }
  }, [map, zones, selectedZoneId, mode, editingZone, fitRequestKey, conflictZoneIds, blockedZoneIds])

  // Fit bounds to a single verified API zone feature on explicit focus request
  useEffect(() => {
    if (lastZoneFocusKeyRef.current === focusZoneRequestKey) {
      return
    }
    lastZoneFocusKeyRef.current = focusZoneRequestKey
    if (!focusZoneId) {
      return
    }
    const targetZone = zones.find((z) => z.id === focusZoneId)
    if (!targetZone) {
      return
    }
    const targetBounds = L.geoJSON(targetZone).getBounds()
    if (targetBounds.isValid()) {
      map.fitBounds(targetBounds, { padding: [44, 44], maxZoom: 17 })
    }
  }, [map, zones, focusZoneId, focusZoneRequestKey])

  // Preview unsaved newly drawn Polygon/MultiPolygon
  useEffect(() => {
    const previewGroup = previewGroupRef.current ?? L.featureGroup().addTo(map)
    previewGroupRef.current = previewGroup
    previewGroup.clearLayers()

    if (pendingNewGeometry) {
      const previewLayer = L.geoJSON(pendingNewGeometry, {
        pmIgnore: true,
        style: {
          color: mapColor('survey-blue-700', '#245D78'),
          weight: 2.5,
          dashArray: '6 4',
          fillColor: mapColor('survey-blue-100', '#E7F0F5'),
          fillOpacity: 0.25,
        },
      })
      markNonEditableRecursively(previewLayer)
      previewGroup.addLayer(previewLayer)
    }
  }, [map, pendingNewGeometry])

  // Geoman draw mode for new DRAFT work zone
  useEffect(() => {
    if (mode !== 'draw-new') {
      map.pm.disableDraw()
      return
    }

    map.pm.enableDraw('Polygon', {
      snappable: true,
      finishOn: 'dblclick',
      allowSelfIntersection: false,
    })

    const handleCreate = (event: { layer: L.Layer }) => {
      const captured = extractGeometryFromLayer(event.layer)
      event.layer.remove()
      map.pm.disableDraw()
      if (captured) {
        onDraftCaptureRef.current(captured)
      }
    }

    map.on('pm:create', handleCreate as L.LeafletEventHandlerFn)
    return () => {
      map.off('pm:create', handleCreate as L.LeafletEventHandlerFn)
      map.pm.disableDraw()
    }
  }, [map, mode])

  // Geoman layer edit mode strictly for a selected DRAFT work zone
  useEffect(() => {
    const editGroup = editGroupRef.current ?? L.featureGroup().addTo(map)
    editGroupRef.current = editGroup
    editGroup.clearLayers()

    if (mode !== 'edit-draft' || !editingZone || editingZone.properties.status !== 'DRAFT') {
      return
    }

    const editableGeoLayer = L.geoJSON(editingZone, {
      pmIgnore: false,
      style: {
        color: mapColor('survey-blue-700', '#245D78'),
        weight: 3,
        dashArray: '6 4',
        fillColor: mapColor('survey-blue-100', '#E7F0F5'),
        fillOpacity: 0.28,
      },
    })
    editGroup.addLayer(editableGeoLayer)

    const syncEdited = () => {
      const updated = extractGeometryFromLayer(editableGeoLayer)
      if (updated) {
        onEditChangeRef.current(updated)
      }
    }

    const childLayers: L.Layer[] = []
    editableGeoLayer.eachLayer((child) => {
      const pmChild = child as L.Layer & {
        options: L.LayerOptions & { pmIgnore?: boolean }
        pm?: {
          enable: (opts?: Record<string, unknown>) => void
          disable: () => void
        }
      }
      pmChild.options.pmIgnore = false
      pmChild.pm?.enable({
        allowSelfIntersection: false,
        snappable: true,
      })
      child.on('pm:edit', syncEdited)
      child.on('pm:vertexadded', syncEdited)
      child.on('pm:vertexremoved', syncEdited)
      child.on('pm:dragend', syncEdited)
      childLayers.push(child)
    })

    return () => {
      for (const child of childLayers) {
        child.off('pm:edit', syncEdited)
        child.off('pm:vertexadded', syncEdited)
        child.off('pm:vertexremoved', syncEdited)
        child.off('pm:dragend', syncEdited)
        const pmChild = child as L.Layer & {
          pm?: { disable: () => void }
        }
        pmChild.pm?.disable()
      }
      editGroup.clearLayers()
    }
  }, [map, mode, editingZone])

  // Clean up all imperative FeatureGroups on component unmount
  useEffect(() => {
    return () => {
      map.pm.disableDraw()
      // Geoman installs its global edit listeners only when that mode is enabled.
      if (map.pm.globalEditModeEnabled()) {
        map.pm.disableGlobalEditMode()
      }
      persistedGroupRef.current?.clearLayers().remove()
      previewGroupRef.current?.clearLayers().remove()
      editGroupRef.current?.clearLayers().remove()
      // StrictMode replays effects after cleanup. Never reuse detached groups.
      persistedGroupRef.current = null
      previewGroupRef.current = null
      editGroupRef.current = null
      hasFittedInitialRef.current = false
    }
  }, [map])

  return null
}

export function WorkZoneMap(props: WorkZoneMapProps) {
  return (
    <div className="map-frame h-full min-h-[420px] w-full flex-1 bg-survey-50">
      <MapContainer
        center={[MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]]}
        zoom={MAP_DEFAULT_ZOOM}
        className="h-full min-h-[420px] w-full flex-1 z-0"
        scrollWheelZoom
      >
        <TileLayer url={MAP_TILE_URL} attribution={MAP_ATTRIBUTION} />
        <WorkZoneMapController {...props} />
      </MapContainer>

      {/* Accessible cartographic legend following DESIGN.md section 6 */}
      <div
        aria-label="Work-zone cartographic legend"
        className="map-legend font-medium text-graphite-900"
      >
        <span className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0.5 w-5 border-t-2 border-dashed border-graphite-500"
          />
          DRAFT
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0.5 w-5 border-t-2 border-survey-blue-700"
          />
          ACTIVE
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0.5 w-5 border-t-2 border-dashed border-fault-rust-700"
          />
          SUSPENDED
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className="inline-block h-0.5 w-5 border-t-2 border-dotted border-graphite-500"
          />
          ARCHIVED
        </span>
        {props.showCoordinationLegend && (
          <>
            <span className="inline-flex items-center gap-1.5 text-hazard-crimson-700">
              <span
                aria-hidden="true"
                className="inline-block h-0.5 w-5 border-t-2 border-dotted border-hazard-crimson-700"
              />
              CONFLICT ZONE
            </span>
            <span className="inline-flex items-center gap-1.5 text-graphite-700">
              <span
                aria-hidden="true"
                className="inline-block h-0.5 w-5 border-t-2 border-dashed border-graphite-700"
              />
              BLOCKED PACKAGE
            </span>
          </>
        )}
      </div>
    </div>
  )
}
