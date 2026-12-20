import { L } from './leafletGlobal'
import '@geoman-io/leaflet-geoman-free'
import '@geoman-io/leaflet-geoman-free/dist/leaflet-geoman.css'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { MapContainer, useMap } from 'react-leaflet'
import type { Map as LeafletMap } from 'leaflet'
import { BasemapLayer } from './BasemapLayer'
import {
  type AnalysisLegendSummary,
  MapLeftControls,
  MapLegendOverlay,
} from './MapControlsPanels'
import { MapFurniture } from './MapFurniture'
import {
  type ConflictStatusFilter,
  DEFAULT_LAYER_VISIBILITY,
  EMPTY_ZONE_FILTERS,
  type LayerVisibilityState,
  type MapLayerId,
  type OperationalStatusFilter,
  type ZoneFilterState,
  countZonesByFilterOption,
  filterWorkZones,
  hasActiveZoneFilters,
  resolveZoneConflictStatus,
} from './mapFilters'
import {
  bufferOverlayStyle,
  comparisonZoneStyle,
  nearbyZoneStyle,
  selectionOutlineStyle,
  sharedBoundaryStyle,
  sharedPolygonStyle,
  shortestDistanceLineStyle,
  touchPointMarkerStyle,
  warningStyle,
  zoneDescription,
  zoneStyle,
} from './mapStyles'
import { mapColor } from './mapTheme'
import {
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
  MAP_TILE_URL,
} from '../../config/mapConfig'
import type {
  GeoJsonZoneGeometry,
  SpatialAnalysisOverlayState,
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
  analysisOverlay?: SpatialAnalysisOverlayState | null
  fitAnalysisKey?: number
  controlsPlacement?: 'rail' | 'overlay'
  canvasClassName?: string
}

const EMPTY_IDS: readonly string[] = []

function addHatch(layer: L.GeoJSON, id: string, conflict: boolean) {
  layer.eachLayer((child) => {
    const element = (child as L.Path).getElement()
    const svg = (element as SVGElement | undefined)?.ownerSVGElement
    if (!svg || svg.querySelector(`[id="${id}"]`)) return
    const ns = 'http://www.w3.org/2000/svg'
    let defs = svg.querySelector('defs')
    if (!defs) {
      defs = document.createElementNS(ns, 'defs')
      svg.prepend(defs)
    }
    const pattern = document.createElementNS(ns, 'pattern')
    pattern.id = id
    pattern.setAttribute('width', '12')
    pattern.setAttribute('height', '12')
    pattern.setAttribute('patternUnits', 'userSpaceOnUse')
    pattern.setAttribute('patternTransform', conflict ? 'rotate(45)' : 'rotate(-45)')
    const line = document.createElementNS(ns, 'line')
    line.setAttribute('x1', '0')
    line.setAttribute('y1', '0')
    line.setAttribute('x2', '0')
    line.setAttribute('y2', '12')
    line.setAttribute('stroke', warningStyle(conflict).color!)
    line.setAttribute('stroke-width', '2')
    pattern.append(line)
    defs.append(pattern)
  })
}

function addNotAnalysedStipple(
  layer: L.GeoJSON,
  id: string,
  fillColor: string,
  fillOpacity: number,
) {
  layer.eachLayer((child) => {
    const pathLayer = child as L.Path
    const element = pathLayer.getElement()
    const svg = (element as SVGElement | undefined)?.ownerSVGElement
    if (!svg) return
    if (!svg.querySelector(`[id="${id}"]`)) {
      const ns = 'http://www.w3.org/2000/svg'
      let defs = svg.querySelector('defs')
      if (!defs) {
        defs = document.createElementNS(ns, 'defs')
        svg.prepend(defs)
      }
      const pattern = document.createElementNS(ns, 'pattern')
      pattern.id = id
      pattern.setAttribute('width', '10')
      pattern.setAttribute('height', '10')
      pattern.setAttribute('patternUnits', 'userSpaceOnUse')

      const bg = document.createElementNS(ns, 'rect')
      bg.setAttribute('width', '10')
      bg.setAttribute('height', '10')
      bg.setAttribute('fill', fillColor)
      bg.setAttribute('fill-opacity', String(fillOpacity))

      const dot1 = document.createElementNS(ns, 'circle')
      dot1.setAttribute('cx', '3')
      dot1.setAttribute('cy', '3')
      dot1.setAttribute('r', '1.15')
      dot1.setAttribute('fill', mapColor('graphite-700', '#52616A'))
      dot1.setAttribute('fill-opacity', '0.55')

      const dot2 = document.createElementNS(ns, 'circle')
      dot2.setAttribute('cx', '8')
      dot2.setAttribute('cy', '8')
      dot2.setAttribute('r', '1.15')
      dot2.setAttribute('fill', mapColor('graphite-700', '#52616A'))
      dot2.setAttribute('fill-opacity', '0.55')

      pattern.append(bg, dot1, dot2)
      defs.append(pattern)
    }
    pathLayer.setStyle({ fillColor: `url(#${id})`, fillOpacity: 1 })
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

interface ControllerProps extends WorkZoneMapProps {
  visibleZones: WorkZoneFeature[]
  layerVisibility: LayerVisibilityState
}

function WorkZoneMapController({
  zones,
  visibleZones,
  layerVisibility,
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
  analysisOverlay = null,
  fitAnalysisKey = 0,
}: ControllerProps) {
  const map = useMap()
  const patternId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const persistedGroupRef = useRef<L.FeatureGroup | null>(null)
  const previewGroupRef = useRef<L.FeatureGroup | null>(null)
  const editGroupRef = useRef<L.FeatureGroup | null>(null)
  const analysisGroupRef = useRef<L.FeatureGroup | null>(null)
  const hasFittedInitialRef = useRef(false)
  const lastFitKeyRef = useRef(fitRequestKey)
  const lastZoneFocusKeyRef = useRef(focusZoneRequestKey)
  const lastAnalysisFitKeyRef = useRef(fitAnalysisKey)

  const modeRef = useRef(mode)
  const onSelectRef = useRef(onSelectZone)
  const onDraftCaptureRef = useRef(onDraftGeometryCaptured)
  const onEditChangeRef = useRef(onEditedGeometryChange)

  useEffect(() => {
    modeRef.current = mode
    onSelectRef.current = onSelectZone
    onDraftCaptureRef.current = onDraftGeometryCaptured
    onEditChangeRef.current = onEditedGeometryChange
  }, [mode, onSelectZone, onDraftGeometryCaptured, onEditedGeometryChange])

  // Render persisted GeoJSON layers safely (pmIgnore = true for all non-edited layers)
  useEffect(() => {
    const group = persistedGroupRef.current ?? L.featureGroup().addTo(map)
    persistedGroupRef.current = group
    group.clearLayers()

    const conflictSet = new Set(conflictZoneIds)
    const blockedSet = new Set(blockedZoneIds)

    const orderedZones = [...visibleZones].sort(
      (a, b) => Number(a.id === selectedZoneId) - Number(b.id === selectedZoneId),
    )

    for (const feature of orderedZones) {
      if (mode === 'edit-draft' && editingZone?.id === feature.id) {
        continue
      }
      const isSelected = feature.id === selectedZoneId
      const resolvedConflictStatus = resolveZoneConflictStatus(feature, conflictSet)
      const isConflict = resolvedConflictStatus === 'CONFLICT_DETECTED'
      const isBlocked = blockedSet.has(feature.id)
      const hasConflictOverlay = isConflict && layerVisibility.conflictOverlays
      const hasBlockedOverlay = isBlocked && !hasConflictOverlay && layerVisibility.blockedOverlays
      const showZoneLayer = layerVisibility.workZones

      if (!showZoneLayer && !hasConflictOverlay && !hasBlockedOverlay) {
        continue
      }

      const lifecycle = zoneStyle(feature.properties.status, isSelected)
      const bundle = L.featureGroup()

      if (showZoneLayer) {
        // Casing is decoration only, never editable/hit target.
        const selectedOutline = selectionOutlineStyle(feature.properties.status)
        const casing = L.geoJSON(feature, {
          pmIgnore: true,
          interactive: false,
          style: isSelected
            ? {
                ...selectedOutline,
                weight: hasConflictOverlay || hasBlockedOverlay ? 11 : selectedOutline.weight,
              }
            : {
                color: '#FFFFFF',
                weight: hasConflictOverlay || hasBlockedOverlay ? 11 : 5,
                dashArray: feature.properties.status === 'DRAFT' ? '8 5' : undefined,
                opacity: 1,
                fill: false,
                interactive: false,
              },
        })
        markNonEditableRecursively(casing)
        bundle.addLayer(casing)
      }

      let warning: L.GeoJSON | null = null
      if (hasConflictOverlay || hasBlockedOverlay) {
        warning = L.geoJSON(feature, {
          pmIgnore: true,
          interactive: false,
          style: {
            ...warningStyle(hasConflictOverlay),
            fillColor: `url(#${patternId}-${hasConflictOverlay ? 'conflict' : 'blocked'})`,
          },
        })
        markNonEditableRecursively(warning)
        bundle.addLayer(warning)
      }

      if (showZoneLayer) {
        const useNotAnalysedPattern =
          resolvedConflictStatus === 'NOT_ANALYSED' &&
          feature.properties.conflict_status !== undefined &&
          !hasConflictOverlay &&
          !hasBlockedOverlay
        const interactiveZone = mode === 'view'
        const geoLayer = L.geoJSON(feature, {
          pmIgnore: true,
          interactive: interactiveZone,
          style: () => lifecycle,
        })
        markNonEditableRecursively(geoLayer)
        geoLayer.eachLayer((child) => {
          if ('options' in child) {
            ;(child as L.Path).options.interactive = interactiveZone
          }
          const el = (child as L.Path).getElement?.()
          if (el instanceof SVGElement || el instanceof HTMLElement) {
            if (interactiveZone) {
              el.classList.add('leaflet-interactive')
              el.style.pointerEvents = ''
            } else {
              el.classList.remove('leaflet-interactive')
              el.style.pointerEvents = 'none'
            }
          }
        })
        if (mode === 'view') {
          const tooltip = document.createElement('span')
          tooltip.textContent = zoneDescription(
            feature.properties.name,
            feature.properties.status,
            isConflict,
            isBlocked,
            feature.properties.conflict_status !== undefined || conflictSet.has(feature.id)
              ? resolvedConflictStatus
              : undefined,
          )
          geoLayer.bindTooltip(tooltip, { sticky: true, className: 'zone-tooltip' })
          geoLayer.on('click', () => {
            if (modeRef.current !== 'view' || map.pm?.globalDrawModeEnabled?.()) {
              return
            }
            onSelectRef.current(feature.id)
          })
          geoLayer.on('mouseover', () => {
            if (modeRef.current !== 'view' || map.pm?.globalDrawModeEnabled?.()) {
              return
            }
            geoLayer.setStyle({ weight: (lifecycle.weight ?? 3) + 1 })
          })
          geoLayer.on('mouseout', () => {
            if (modeRef.current !== 'view' || map.pm?.globalDrawModeEnabled?.()) {
              return
            }
            geoLayer.setStyle({ weight: lifecycle.weight })
          })
        }
        bundle.addLayer(geoLayer)
        group.addLayer(bundle)

        if (warning) {
          addHatch(
            warning,
            `${patternId}-${hasConflictOverlay ? 'conflict' : 'blocked'}`,
            hasConflictOverlay,
          )
        }
        if (useNotAnalysedPattern) {
          const patKey = `${patternId}-na-${feature.properties.status}-${isSelected ? 'sel' : 'base'}`
          addNotAnalysedStipple(
            geoLayer,
            patKey,
            lifecycle.fillColor ?? '#52616A',
            lifecycle.fillOpacity ?? 0.16,
          )
        }
      } else {
        group.addLayer(bundle)
        if (warning) {
          addHatch(
            warning,
            `${patternId}-${hasConflictOverlay ? 'conflict' : 'blocked'}`,
            hasConflictOverlay,
          )
        }
      }
    }

    const shouldFit =
      (zones.length > 0 && !hasFittedInitialRef.current) ||
      lastFitKeyRef.current !== fitRequestKey
    if (shouldFit && zones.length > 0) {
      const boundsGroup = L.featureGroup(zones.map((z) => L.geoJSON(z)))
      const bounds = boundsGroup.getBounds()
      if (bounds.isValid()) {
        map.fitBounds(bounds, { padding: [32, 32], maxZoom: 17, animate: false })
        hasFittedInitialRef.current = true
      }
      lastFitKeyRef.current = fitRequestKey
    }
  }, [
    map,
    zones,
    visibleZones,
    layerVisibility,
    selectedZoneId,
    mode,
    editingZone,
    fitRequestKey,
    conflictZoneIds,
    blockedZoneIds,
    patternId,
  ])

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

  // Render non-editable temporary GIS-03 / GIS-04 analysis overlays cleanly without duplication
  useEffect(() => {
    const analysisGroup = analysisGroupRef.current ?? L.featureGroup().addTo(map)
    analysisGroupRef.current = analysisGroup
    analysisGroup.clearLayers()

    if (!analysisOverlay) {
      return
    }

    if (analysisOverlay.bufferVisible && analysisOverlay.bufferGeometry) {
      const bufferLayer = L.geoJSON(analysisOverlay.bufferGeometry, {
        pmIgnore: true,
        interactive: false,
        style: () => bufferOverlayStyle(),
      })
      markNonEditableRecursively(bufferLayer)
      analysisGroup.addLayer(bufferLayer)
    }

    for (const comp of analysisOverlay.comparisonGeometries) {
      const layer = L.geoJSON(comp.geometry, {
        pmIgnore: true,
        interactive: false,
        style: () =>
          comp.kind === 'nearby'
            ? nearbyZoneStyle(comp.highlighted)
            : comparisonZoneStyle(comp.highlighted),
      })
      markNonEditableRecursively(layer)
      analysisGroup.addLayer(layer)
    }

    for (const poly of analysisOverlay.sharedPolygons) {
      const layer = L.geoJSON(poly.geometry as GeoJSON.GeoJsonObject, {
        pmIgnore: true,
        interactive: false,
        style: () => sharedPolygonStyle(poly.highlighted),
      })
      markNonEditableRecursively(layer)
      analysisGroup.addLayer(layer)
    }

    for (const line of analysisOverlay.sharedBoundaries) {
      const layer = L.geoJSON(line.geometry as GeoJSON.GeoJsonObject, {
        pmIgnore: true,
        interactive: false,
        style: () => sharedBoundaryStyle(line.highlighted),
      })
      markNonEditableRecursively(layer)
      analysisGroup.addLayer(layer)
    }

    for (const distLine of analysisOverlay.shortestLines) {
      const layer = L.geoJSON(distLine.geometry as GeoJSON.GeoJsonObject, {
        pmIgnore: true,
        interactive: false,
        style: () => shortestDistanceLineStyle(distLine.highlighted),
      })
      markNonEditableRecursively(layer)
      analysisGroup.addLayer(layer)
    }

    for (const pt of analysisOverlay.touchPoints) {
      const layer = L.geoJSON(pt.geometry as GeoJSON.GeoJsonObject, {
        pmIgnore: true,
        interactive: false,
        pointToLayer: (_, latlng) => L.circleMarker(latlng, touchPointMarkerStyle(pt.highlighted)),
      })
      markNonEditableRecursively(layer)
      analysisGroup.addLayer(layer)
    }
  }, [map, analysisOverlay])

  // Fit bounds to active analysis result or overlay when requested
  useEffect(() => {
    if (lastAnalysisFitKeyRef.current === fitAnalysisKey) {
      return
    }
    lastAnalysisFitKeyRef.current = fitAnalysisKey
    if (!analysisOverlay) {
      return
    }

    const fitGroup = L.featureGroup()
    const selectedZone = zones.find((z) => z.id === analysisOverlay.selectedZoneId)
    if (selectedZone) {
      fitGroup.addLayer(L.geoJSON(selectedZone))
    }

    if (analysisOverlay.highlightedResultZoneId) {
      const targetComp = analysisOverlay.comparisonGeometries.find(
        (c) => c.zoneId === analysisOverlay.highlightedResultZoneId,
      )
      if (targetComp) {
        fitGroup.addLayer(L.geoJSON(targetComp.geometry))
      }
      const targetLine = analysisOverlay.shortestLines.find(
        (l) => l.zoneId === analysisOverlay.highlightedResultZoneId,
      )
      if (targetLine) {
        fitGroup.addLayer(L.geoJSON(targetLine.geometry as GeoJSON.GeoJsonObject))
      }
    } else {
      if (analysisOverlay.bufferVisible && analysisOverlay.bufferGeometry) {
        fitGroup.addLayer(L.geoJSON(analysisOverlay.bufferGeometry))
      }
      for (const comp of analysisOverlay.comparisonGeometries) {
        fitGroup.addLayer(L.geoJSON(comp.geometry))
      }
    }

    const bounds = fitGroup.getBounds()
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [44, 44], maxZoom: 18, animate: false })
    }
  }, [map, zones, analysisOverlay, fitAnalysisKey])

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
          fillOpacity: 0.22,
        },
      })
      markNonEditableRecursively(previewLayer)
      previewGroup.addLayer(previewLayer)
    }
  }, [map, pendingNewGeometry])

  // Geoman draw mode for new DRAFT work zone
  useEffect(() => {
    modeRef.current = mode
    const setPersistedInteractive = (interactive: boolean) => {
      const applyLayer = (layer: L.Layer) => {
        if ('eachLayer' in layer && typeof layer.eachLayer === 'function') {
          layer.eachLayer(applyLayer)
          return
        }
        const el = (layer as L.Path).getElement?.()
        if (el instanceof SVGElement || el instanceof HTMLElement) {
          el.style.pointerEvents = interactive ? '' : 'none'
          if (interactive) {
            if ((layer as L.Path).options?.interactive !== false) {
              el.classList.add('leaflet-interactive')
            }
          } else {
            el.classList.remove('leaflet-interactive')
          }
        }
      }
      if (persistedGroupRef.current && typeof persistedGroupRef.current.eachLayer === 'function') {
        persistedGroupRef.current.eachLayer(applyLayer)
      }
    }

    if (mode !== 'draw-new') {
      setPersistedInteractive(mode === 'view')
      map.pm.disableDraw()
      return
    }

    setPersistedInteractive(false)
    map.pm.enableDraw('Polygon', {
      snappable: true,
      finishOn: 'dblclick',
      pathOptions: { color: mapColor('survey-blue-700', '#245D78'), weight: 3, fillOpacity: 0.22 },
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
    const handleDrawStart = () => setPersistedInteractive(false)
    const handleDrawEnd = () => setPersistedInteractive(modeRef.current === 'view')

    map.on('pm:create', handleCreate as L.LeafletEventHandlerFn)
    map.on('pm:drawstart', handleDrawStart as L.LeafletEventHandlerFn)
    map.on('pm:drawend', handleDrawEnd as L.LeafletEventHandlerFn)
    return () => {
      map.off('pm:create', handleCreate as L.LeafletEventHandlerFn)
      map.off('pm:drawstart', handleDrawStart as L.LeafletEventHandlerFn)
      map.off('pm:drawend', handleDrawEnd as L.LeafletEventHandlerFn)
      map.pm.disableDraw()
      setPersistedInteractive(true)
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
        fillOpacity: 0.22,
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
      analysisGroupRef.current?.clearLayers().remove()
      // StrictMode replays effects after cleanup. Never reuse detached groups.
      persistedGroupRef.current = null
      previewGroupRef.current = null
      editGroupRef.current = null
      analysisGroupRef.current = null
      hasFittedInitialRef.current = false
      map.getContainer().querySelectorAll(`[id^="${patternId}-"]`).forEach((node) => node.remove())
    }
  }, [map, patternId])

  return null
}

function toggleItem<T extends string>(items: readonly T[], value: T): T[] {
  return items.includes(value) ? items.filter((item) => item !== value) : [...items, value]
}

export function WorkZoneMap(props: WorkZoneMapProps) {
  const [tilesFailed, setTilesFailed] = useState(false)
  const [basemapRetryKey, setBasemapRetryKey] = useState(0)
  const mapRef = useRef<LeafletMap | null>(null)
  const handleMapReady = useCallback((map: LeafletMap) => {
    mapRef.current = map
  }, [])
  const [layerVisibility, setLayerVisibility] = useState<LayerVisibilityState>(
    DEFAULT_LAYER_VISIBILITY,
  )
  const [zoneFilters, setZoneFilters] = useState<ZoneFilterState>(EMPTY_ZONE_FILTERS)

  const extraConflictSet = useMemo(
    () => new Set(props.conflictZoneIds ?? EMPTY_IDS),
    [props.conflictZoneIds],
  )
  const blockedSet = useMemo(
    () => new Set(props.blockedZoneIds ?? EMPTY_IDS),
    [props.blockedZoneIds],
  )

  const counts = useMemo(
    () => countZonesByFilterOption(props.zones, extraConflictSet),
    [props.zones, extraConflictSet],
  )
  const visibleZones = useMemo(
    () => filterWorkZones(props.zones, zoneFilters, extraConflictSet),
    [props.zones, zoneFilters, extraConflictSet],
  )

  const conflictOverlayCount = useMemo(
    () =>
      visibleZones.filter(
        (z) => resolveZoneConflictStatus(z, extraConflictSet) === 'CONFLICT_DETECTED',
      ).length,
    [visibleZones, extraConflictSet],
  )
  const blockedOverlayCount = useMemo(
    () => visibleZones.filter((z) => blockedSet.has(z.id)).length,
    [visibleZones, blockedSet],
  )

  const selected = props.zones.find((zone) => zone.id === props.selectedZoneId)
  const basemapConfigured = Boolean(MAP_TILE_URL)
  const basemapUnavailable = !basemapConfigured || tilesFailed
  const showBasemapTiles = !basemapUnavailable && layerVisibility.basemap
  const showBlockedOverlayLayer =
    Boolean(props.showCoordinationLegend) || (props.blockedZoneIds?.length ?? 0) > 0
  const filtersActive = hasActiveZoneFilters(zoneFilters)
  const controlsPlacement = props.controlsPlacement ?? 'rail'

  const analysisLegend = useMemo<AnalysisLegendSummary | undefined>(() => {
    const overlay = props.analysisOverlay
    if (!overlay) return undefined
    const hasComparisonZones = overlay.comparisonGeometries.some((c) => c.kind === 'comparison')
    const hasNearbyZones = overlay.comparisonGeometries.some((c) => c.kind === 'nearby')
    const hasSharedPolygons = overlay.sharedPolygons.length > 0
    const hasSharedBoundaries = overlay.sharedBoundaries.length > 0
    const hasTouchPoints = overlay.touchPoints.length > 0
    const hasBuffer = Boolean(overlay.bufferVisible && overlay.bufferGeometry)
    const hasShortestLine = overlay.shortestLines.length > 0
    if (
      !hasComparisonZones &&
      !hasNearbyZones &&
      !hasSharedPolygons &&
      !hasSharedBoundaries &&
      !hasTouchPoints &&
      !hasBuffer &&
      !hasShortestLine
    ) {
      return undefined
    }
    return {
      hasComparisonZones,
      hasNearbyZones,
      hasSharedPolygons,
      hasSharedBoundaries,
      hasTouchPoints,
      hasBuffer,
      hasShortestLine,
    }
  }, [props.analysisOverlay])

  function handleToggleLayer(layerId: MapLayerId) {
    setLayerVisibility((prev) => ({ ...prev, [layerId]: !prev[layerId] }))
  }

  function handleToggleOperationalFilter(status: OperationalStatusFilter) {
    setZoneFilters((prev) => ({
      ...prev,
      operationalStatuses: toggleItem(prev.operationalStatuses, status),
    }))
  }

  function handleToggleConflictFilter(status: ConflictStatusFilter) {
    setZoneFilters((prev) => ({
      ...prev,
      conflictStatuses: toggleItem(prev.conflictStatuses, status),
    }))
  }

  function handleClearFilters() {
    setZoneFilters(EMPTY_ZONE_FILTERS)
  }

  return (
    <div className="map-frame h-full min-h-[420px] w-full flex-1 bg-survey-50">
      {basemapUnavailable && (
        <div className="map-basemap-notice" role="status">
          <span>
            <strong>Basemap unavailable.</strong> Zone geometry and controls remain available.
            Street context is missing.
          </span>
          {basemapConfigured && (
            <button
              type="button"
              className="ui-button ui-button--secondary"
              onClick={() => {
                setTilesFailed(false)
                setBasemapRetryKey((k) => k + 1)
              }}
            >
              Retry basemap
            </button>
          )}
        </div>
      )}

      <div className="map-workspace">
        {controlsPlacement === 'rail' && (
          <MapLeftControls
            layerVisibility={layerVisibility}
            onToggleLayer={handleToggleLayer}
            basemapConfigured={basemapConfigured}
            basemapFailed={tilesFailed}
            zoneFilters={zoneFilters}
            onToggleOperationalFilter={handleToggleOperationalFilter}
            onToggleConflictFilter={handleToggleConflictFilter}
            onClearFilters={handleClearFilters}
            counts={counts}
            filteredCount={visibleZones.length}
            conflictOverlayCount={conflictOverlayCount}
            blockedOverlayCount={blockedOverlayCount}
            showBlockedOverlayLayer={showBlockedOverlayLayer}
            controlsPlacement="rail"
          />
        )}

        <div className="map-canvas-column">
          <div className={`map-canvas-wrap ${props.canvasClassName ?? ''}`}>
            <MapContainer
              center={[MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]]}
              zoom={MAP_DEFAULT_ZOOM}
              maxZoom={22}
              zoomAnimation={false}
              fadeAnimation={false}
              markerZoomAnimation={false}
              className="h-full min-h-[360px] w-full flex-1 z-0 operational-map"
              scrollWheelZoom
            >
              {showBasemapTiles && (
                <BasemapLayer key={basemapRetryKey} onFailure={() => setTilesFailed(true)} />
              )}
              <MapFurniture onMapReady={handleMapReady} />
              <WorkZoneMapController
                {...props}
                visibleZones={visibleZones}
                layerVisibility={layerVisibility}
              />
            </MapContainer>

            {controlsPlacement === 'overlay' && (
              <MapLeftControls
                layerVisibility={layerVisibility}
                onToggleLayer={handleToggleLayer}
                basemapConfigured={basemapConfigured}
                basemapFailed={tilesFailed}
                zoneFilters={zoneFilters}
                onToggleOperationalFilter={handleToggleOperationalFilter}
                onToggleConflictFilter={handleToggleConflictFilter}
                onClearFilters={handleClearFilters}
                counts={counts}
                filteredCount={visibleZones.length}
                conflictOverlayCount={conflictOverlayCount}
                blockedOverlayCount={blockedOverlayCount}
                showBlockedOverlayLayer={showBlockedOverlayLayer}
                controlsPlacement="overlay"
              />
            )}

            {filtersActive && visibleZones.length === 0 && props.zones.length > 0 && (
              <div className="map-empty-filter-notice" role="status">
                <span>No work zones match the active filters.</span>
                <button
                  type="button"
                  className="ui-button ui-button--secondary ui-button--compact"
                  onClick={handleClearFilters}
                >
                  All Zones
                </button>
              </div>
            )}

            <MapLegendOverlay
              layerVisibility={layerVisibility}
              showBlockedOverlay={showBlockedOverlayLayer}
              basemapVisible={showBasemapTiles}
              analysisLegend={analysisLegend}
              isDrawingMode={props.mode === 'draw-new' || props.mode === 'edit-draft'}
            />
          </div>

          <div
            className="map-pointer-nav"
            role="group"
            aria-label="Single-pointer map navigation"
          >
            <div className="map-pointer-nav-pad">
              <button
                type="button"
                className="ui-button ui-button--secondary map-pointer-nav-btn"
                onClick={() => mapRef.current?.panBy?.([-140, 0])}
              >
                Pan West
              </button>
              <button
                type="button"
                className="ui-button ui-button--secondary map-pointer-nav-btn"
                onClick={() => mapRef.current?.panBy?.([0, -140])}
              >
                Pan North
              </button>
              <button
                type="button"
                className="ui-button ui-button--secondary map-pointer-nav-btn"
                onClick={() => mapRef.current?.panBy?.([0, 140])}
              >
                Pan South
              </button>
              <button
                type="button"
                className="ui-button ui-button--secondary map-pointer-nav-btn"
                onClick={() => mapRef.current?.panBy?.([140, 0])}
              >
                Pan East
              </button>
            </div>
            <button
              type="button"
              className="ui-button ui-button--outline map-pointer-nav-btn"
              onClick={() => {
                const map = mapRef.current
                if (!map) return
                if (visibleZones.length > 0 && typeof L?.geoJSON === 'function') {
                  const bounds = L.geoJSON(
                    visibleZones.map((zone) => ({
                      type: 'Feature',
                      id: zone.id,
                      geometry: zone.geometry,
                      properties: zone.properties,
                    })) as GeoJSON.GeoJsonObject[],
                  ).getBounds?.()
                  if (bounds?.isValid?.()) {
                    map.fitBounds?.(bounds.pad(0.18), { maxZoom: 17 })
                    return
                  }
                }
                map.setView?.([MAP_DEFAULT_CENTER[0], MAP_DEFAULT_CENTER[1]], MAP_DEFAULT_ZOOM)
              }}
            >
              Reset view
            </button>
          </div>

          {selected && (
            <div className="map-selection" role="status">
              <strong>Selected work zone</strong>
              <span>
                {zoneDescription(
                  selected.properties.name,
                  selected.properties.status,
                  resolveZoneConflictStatus(selected, extraConflictSet) === 'CONFLICT_DETECTED',
                  blockedSet.has(selected.id),
                  selected.properties.conflict_status !== undefined || extraConflictSet.has(selected.id)
                    ? resolveZoneConflictStatus(selected, extraConflictSet)
                    : undefined,
                )}
              </span>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
