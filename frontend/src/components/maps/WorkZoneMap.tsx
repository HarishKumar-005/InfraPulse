import { L } from './leafletGlobal'
import '@geoman-io/leaflet-geoman-free'
import '@geoman-io/leaflet-geoman-free/dist/leaflet-geoman.css'
import { useEffect, useId, useRef, useState } from 'react'
import { mapColor } from './mapTheme'
import { MapContainer, useMap } from 'react-leaflet'
import { BasemapLayer } from './BasemapLayer'
import { MapFurniture } from './MapFurniture'
import { zoneStyle, warningStyle, zoneDescription, ZONE_STATES } from './mapStyles'
import {
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
  MAP_TILE_URL,
} from '../../config/mapConfig'
import type {
  GeoJsonZoneGeometry,
  WorkZoneFeature,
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

const EMPTY_IDS: readonly string[] = []

function addHatch(layer: L.GeoJSON, id: string, conflict: boolean) {
  layer.eachLayer((child) => {
    const element = (child as L.Path).getElement()
    const svg = (element as SVGElement | undefined)?.ownerSVGElement
    if (!svg || svg.querySelector(`[id="${id}"]`)) return
    const ns = 'http://www.w3.org/2000/svg'
    let defs = svg.querySelector('defs')
    if (!defs) { defs = document.createElementNS(ns, 'defs'); svg.prepend(defs) }
    const pattern = document.createElementNS(ns, 'pattern')
    pattern.id = id
    pattern.setAttribute('width', '12')
    pattern.setAttribute('height', '12')
    pattern.setAttribute('patternUnits', 'userSpaceOnUse')
    pattern.setAttribute('patternTransform', conflict ? 'rotate(45)' : 'rotate(-45)')
    const line = document.createElementNS(ns, 'line')
    line.setAttribute('x1', '0'); line.setAttribute('y1', '0')
    line.setAttribute('x2', '0'); line.setAttribute('y2', '12')
    line.setAttribute('stroke', warningStyle(conflict).color!)
    line.setAttribute('stroke-width', '2')
    pattern.append(line); defs.append(pattern)
  })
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
  conflictZoneIds = EMPTY_IDS,
  blockedZoneIds = EMPTY_IDS,
  focusZoneId = null,
  focusZoneRequestKey = 0,
}: WorkZoneMapProps) {
  const map = useMap()
  const patternId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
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

    const orderedZones = [...zones].sort((a, b) => Number(a.id === selectedZoneId) - Number(b.id === selectedZoneId))
    for (const feature of orderedZones) {
      if (mode === 'edit-draft' && editingZone?.id === feature.id) {
        continue
      }
      const isSelected = feature.id === selectedZoneId
      const isConflict = conflictSet.has(feature.id)
      const isBlocked = blockedSet.has(feature.id)
      const lifecycle = zoneStyle(feature.properties.status, isSelected)
      const bundle = L.featureGroup()
      // Casing and warning geometry are decoration only, never editable/hit targets.
      const casing = L.geoJSON(feature, { pmIgnore: true, interactive: false,
        style: { color: '#FFFFFF', weight: isConflict || isBlocked ? 11 : isSelected ? 8 : 5,
          opacity: 1, fill: false, interactive: false } })
      markNonEditableRecursively(casing)
      bundle.addLayer(casing)
      let warning: L.GeoJSON | null = null
      if (isConflict || isBlocked) {
        warning = L.geoJSON(feature, { pmIgnore: true, interactive: false,
          style: { ...warningStyle(isConflict), fillColor: `url(#${patternId}-${isConflict ? 'conflict' : 'blocked'})` } })
        markNonEditableRecursively(warning)
        bundle.addLayer(warning)
      }
      const geoLayer = L.geoJSON(feature, {
        pmIgnore: true,
        style: () => lifecycle,
      })
      markNonEditableRecursively(geoLayer)
      const tooltip = document.createElement('span')
      tooltip.textContent = zoneDescription(feature.properties.name, feature.properties.status, isConflict, isBlocked)
      geoLayer.bindTooltip(tooltip, { sticky: true, className: 'zone-tooltip' })
      geoLayer.on('click', () => { onSelectRef.current(feature.id) })
      geoLayer.on('mouseover', () => { geoLayer.setStyle({ weight: (lifecycle.weight ?? 3) + 1 }) })
      geoLayer.on('mouseout', () => { geoLayer.setStyle(lifecycle) })
      bundle.addLayer(geoLayer)
      group.addLayer(bundle)
      if (warning) addHatch(warning, `${patternId}-${isConflict ? 'conflict' : 'blocked'}`, isConflict)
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
        map.fitBounds(bounds, { padding: [32, 32], maxZoom: 17, animate: false })
        hasFittedInitialRef.current = true
      }
      lastFitKeyRef.current = fitRequestKey
    }
  }, [map, zones, selectedZoneId, mode, editingZone, fitRequestKey, conflictZoneIds, blockedZoneIds, patternId])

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
      map.fitBounds(targetBounds, { padding: [44, 44], maxZoom: 17, animate: false })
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
          weight: 3,
          dashArray: '6 4',
          fillColor: mapColor('survey-blue-700', '#245D78'),
          fillOpacity: 0.14,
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
      pathOptions: { color: mapColor('survey-blue-700', '#245D78'), weight: 3, fillOpacity: 0.14 },
      templineStyle: { color: mapColor('survey-blue-700', '#245D78'), weight: 3 },
      hintlineStyle: { color: mapColor('survey-blue-700', '#245D78'), weight: 2, dashArray: '4 4' },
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
        fillColor: mapColor('survey-blue-700', '#245D78'),
        fillOpacity: 0.14,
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
      map.getContainer().querySelectorAll(`[id^="${patternId}-"]`).forEach(node => node.remove())
    }
  }, [map, patternId])

  return null
}

function LegendLine({ color, dashArray }: L.PathOptions) {
  return <svg width="32" height="16" viewBox="0 0 32 16" aria-hidden="true">
    <line x1="1" y1="8" x2="31" y2="8" stroke={color} strokeWidth="3" strokeDasharray={Array.isArray(dashArray) ? dashArray.join(' ') : dashArray} />
  </svg>
}

export function WorkZoneMap(props: WorkZoneMapProps) {
  const [tilesFailed, setTilesFailed] = useState(false)
  const selected = props.zones.find(zone => zone.id === props.selectedZoneId)
  const unavailable = !MAP_TILE_URL || tilesFailed
  return (
    <div className="map-frame h-full min-h-[420px] w-full flex-1 bg-survey-50">
      {unavailable && <div className="map-basemap-notice" role="status">
        <span><strong>Basemap unavailable.</strong> Zone geometry and controls remain available. Street context is missing.</span>
        {MAP_TILE_URL && <button type="button" className="ui-button ui-button--secondary" onClick={() => setTilesFailed(false)}>Retry basemap</button>}
      </div>}
      <MapContainer
        center={[MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]]}
        zoom={MAP_DEFAULT_ZOOM}
        maxZoom={22}
        zoomAnimation={false}
        fadeAnimation={false}
        markerZoomAnimation={false}
        className="h-full min-h-[420px] w-full flex-1 z-0 operational-map"
        scrollWheelZoom
      >
        {!unavailable && <BasemapLayer onFailure={() => setTilesFailed(true)} />}
        <MapFurniture />
        <WorkZoneMapController {...props} />
      </MapContainer>
      {selected && <div className="map-selection" role="status">
        <strong>Selected work zone</strong>
        <span>{zoneDescription(selected.properties.name, selected.properties.status,
          props.conflictZoneIds?.includes(selected.id) ?? false, props.blockedZoneIds?.includes(selected.id) ?? false)}</span>
      </div>}
      <div aria-label="Work-zone cartographic legend" className="map-legend font-medium text-graphite-900">
        <div className="map-legend-group"><strong>Zone states</strong>
          {ZONE_STATES.map(status => <span key={status}><LegendLine {...zoneStyle(status)} />{status}</span>)}
        </div>
        {props.showCoordinationLegend && <div className="map-legend-group"><strong>Operational overlays</strong>
          <span><LegendLine {...warningStyle(true)} />Conflicting Work Zone</span>
          <span><LegendLine {...warningStyle(false)} />Blocked package</span>
          <small>Whole-zone indicators; lifecycle remains visible.</small>
        </div>}
      </div>
    </div>
  )
}
