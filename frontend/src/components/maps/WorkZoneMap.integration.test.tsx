import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { L } from './leafletGlobal'
import { WorkZoneMap, type WorkZoneMapProps } from './WorkZoneMap'
import type { SpatialAnalysisOverlayState, WorkZoneFeature } from '../../types/workZone'

vi.mock('../../config/mapConfig', () => ({
  MAP_TILE_URL: 'https://tiles.example.test/{z}/{x}/{y}.png',
  BASEMAP: { url: 'https://tiles.example.test/{z}/{x}/{y}.png', attribution: 'Test tiles', maxNativeZoom: 18 },
  MAP_DEFAULT_CENTER: [13.0827, 80.2707], MAP_DEFAULT_ZOOM: 12,
}))

// jsdom has no SVG layout detection; use Leaflet's real SVG renderer and Geoman.
beforeAll(() => { Object.defineProperty(L.Browser, 'svg', { value: true, configurable: true }) })
afterEach(() => vi.restoreAllMocks())

const zone: WorkZoneFeature = {
  type: 'Feature', id: 'zone',
  geometry: { type: 'MultiPolygon', coordinates: [[[[80.27, 13.08], [80.28, 13.08], [80.28, 13.09], [80.27, 13.08]]]] },
  properties: { id: 'zone', project_id: 'project', name: '<b>Literal zone name</b>', status: 'ACTIVE',
    suspension_reason: null, created_by: 'admin', created_at: '', updated_at: '' },
}
const props: WorkZoneMapProps = {
  zones: [zone], selectedZoneId: 'zone', onSelectZone: vi.fn(), mode: 'view',
  pendingNewGeometry: null, editingZone: null, fitRequestKey: 0,
  onDraftGeometryCaptured: vi.fn(), onEditedGeometryChange: vi.fn(),
}

describe('real Leaflet operational layers', () => {
  it('overzooms native tiles through map zoom 22 without requesting unsupported levels', async () => {
    const tileUrl = vi.spyOn(L.TileLayer.prototype, 'getTileUrl')
    const zoom = vi.spyOn(L.Map.prototype, 'setZoom')
    const { container, unmount } = render(<WorkZoneMap {...props} />)
    await waitFor(() => expect(container.querySelector('img.leaflet-tile')).toBeInTheDocument())
    for (let step = 0; step < 22; step++) {
      fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
    }
    expect((zoom.mock.contexts[0] as L.Map).getZoom()).toBe(22)
    expect(tileUrl.mock.calls.length).toBeGreaterThan(0)
    expect(tileUrl.mock.calls.every(([coords]) => coords.z <= 18)).toBe(true)
    const tiles = [...container.querySelectorAll<HTMLImageElement>('img.leaflet-tile')]
    expect(tiles.length).toBeGreaterThan(0)
    expect(tiles.every(tile => new URL(tile.src).pathname.startsWith('/18/'))).toBe(true)
    expect(screen.queryByText('Basemap unavailable.')).not.toBeInTheDocument()
    expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(2)
    unmount()
  })

  it('keeps lifecycle, warnings, selection and fitting usable across tile failure/retry', async () => {
    const fit = vi.spyOn(L.Map.prototype, 'fitBounds')
    const { container, rerender, unmount } = render(<WorkZoneMap {...props} conflictZoneIds={['zone']} blockedZoneIds={['zone']} showCoordinationLegend />)
    await waitFor(() => expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(3))
    const paths = container.querySelectorAll('.leaflet-overlay-pane path')
    expect(paths[0]).not.toHaveClass('leaflet-interactive')
    expect(paths[1]).not.toHaveClass('leaflet-interactive')
    expect(paths[1].getAttribute('fill')).toMatch(/^url\(#.+-conflict\)$/)
    expect(container.querySelector('pattern')).toBeInTheDocument()
    expect(paths[2]).toHaveAttribute('stroke', '#245D78')
    expect(paths[2]).toHaveAttribute('stroke-width', '5')
    expect(screen.getByText('<b>Literal zone name</b> · Active · Conflicting Work Zone · Blocked package')).toBeInTheDocument()
    fireEvent.click(paths[2])
    expect(props.onSelectZone).toHaveBeenCalledWith('zone')
    const initialFits = fit.mock.calls.length
    const tile = container.querySelector('img.leaflet-tile')!
    expect(tile).toBeInTheDocument()
    fireEvent.error(tile)
    expect(screen.getByText('Basemap unavailable.')).toBeInTheDocument()
    expect(container.querySelectorAll('img.leaflet-tile')).toHaveLength(0)
    expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(3)
    expect(fit).toHaveBeenCalledTimes(initialFits)
    fireEvent.click(screen.getByRole('button', { name: 'Zoom in' }))
    fireEvent.click(screen.getByRole('button', { name: 'Retry basemap' }))
    expect(container.querySelector('img.leaflet-tile')).toBeInTheDocument()
    rerender(<WorkZoneMap {...props} fitRequestKey={1} />)
    expect(fit).toHaveBeenCalledTimes(initialFits + 1)
    unmount()
  })

  it('captures new geometry and enables editing only for DRAFT without changing coordinates', async () => {
    const capture = vi.fn()
    const maps: L.Map[] = []
    const currentMap = () => maps[maps.length - 1]
    const fire = L.Map.prototype.fire
    vi.spyOn(L.Map.prototype, 'fire').mockImplementation(function (this: L.Map, ...args: Parameters<L.Map['fire']>) {
      maps.push(this)
      return fire.apply(this, args)
    })
    const { container, rerender, unmount } = render(<WorkZoneMap {...props} mode="draw-new" onDraftGeometryCaptured={capture} />)
    await waitFor(() => expect(currentMap().pm.globalDrawModeEnabled()).toBe(true))
    const drawn = L.polygon([[13.08, 80.27], [13.08, 80.28], [13.09, 80.28]])
    act(() => { currentMap().fire('pm:create', { layer: drawn }) })
    expect(capture).toHaveBeenCalledWith(drawn.toGeoJSON().geometry)
    const edited = vi.fn()
    const draft = { ...zone, properties: { ...zone.properties, status: 'DRAFT' as const } }
    rerender(<WorkZoneMap {...props} zones={[draft]} mode="edit-draft" editingZone={draft} onEditedGeometryChange={edited} />)
    expect(container.querySelectorAll('.marker-icon').length).toBeGreaterThan(0)
    act(() => { currentMap().eachLayer(layer => { if (layer instanceof L.Polygon && layer.pm?.enabled()) layer.fire('pm:edit') }) })
    expect(edited).toHaveBeenCalledWith(draft.geometry)
    rerender(<WorkZoneMap {...props} mode="edit-draft" editingZone={zone} />)
    expect(container.querySelectorAll('.marker-icon')).toHaveLength(0)
    unmount()
  })

  it('supports independent layer toggles, collapsible legend updates, unavailable layer honesty, and OR/AND zone filters', async () => {
    const activeClear: WorkZoneFeature = {
      type: 'Feature',
      id: 'zone-active-clear',
      geometry: {
        type: 'MultiPolygon',
        coordinates: [[[[80.27, 13.08], [80.28, 13.08], [80.28, 13.09], [80.27, 13.08]]]],
      },
      properties: {
        id: 'zone-active-clear',
        project_id: 'project',
        name: 'Active Clear Corridor',
        status: 'ACTIVE',
        suspension_reason: null,
        conflict_status: 'NO_DETECTED_CONFLICT',
        conflict_count: 0,
        created_by: 'admin',
        created_at: '',
        updated_at: '',
      },
    }
    const activeConflict: WorkZoneFeature = {
      type: 'Feature',
      id: 'zone-active-conflict',
      geometry: {
        type: 'MultiPolygon',
        coordinates: [[[[80.275, 13.082], [80.285, 13.082], [80.285, 13.092], [80.275, 13.082]]]],
      },
      properties: {
        id: 'zone-active-conflict',
        project_id: 'project',
        name: 'Active Conflict Corridor',
        status: 'ACTIVE',
        suspension_reason: null,
        conflict_status: 'CONFLICT_DETECTED',
        conflict_count: 1,
        created_by: 'admin',
        created_at: '',
        updated_at: '',
      },
    }
    const draftNotAnalysed: WorkZoneFeature = {
      type: 'Feature',
      id: 'zone-draft-unanalysed',
      geometry: {
        type: 'MultiPolygon',
        coordinates: [[[[80.29, 13.09], [80.3, 13.09], [80.3, 13.1], [80.29, 13.09]]]],
      },
      properties: {
        id: 'zone-draft-unanalysed',
        project_id: 'project',
        name: 'Draft Unanalysed Spur',
        status: 'DRAFT',
        suspension_reason: null,
        conflict_status: 'NOT_ANALYSED',
        conflict_count: 0,
        created_by: 'admin',
        created_at: '',
        updated_at: '',
      },
    }

    const fit = vi.spyOn(L.Map.prototype, 'fitBounds')
    const { container, unmount } = render(
      <WorkZoneMap
        {...props}
        zones={[activeClear, activeConflict, draftNotAnalysed]}
        selectedZoneId={activeClear.id}
      />,
    )

    // 3 zones: activeClear (2 paths: casing + geo), activeConflict (3 paths: casing + warning + geo), draftNotAnalysed (2 paths: casing + geo with stipple) => 7 paths
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(7),
    )
    const initialFits = fit.mock.calls.length

    // Translucent fills and selected darker casing
    const paths = [...container.querySelectorAll('.leaflet-overlay-pane path')]
    expect(paths.some((p) => p.getAttribute('stroke') === '#172F3D')).toBe(true)
    expect(paths.some((p) => (p.getAttribute('fill') ?? '').includes('-na-DRAFT-'))).toBe(true)

    // Matching counts and unavailable layers note
    expect(screen.getByText('Showing 3 of 3 zones')).toBeInTheDocument()
    expect(screen.getByText(/Unavailable layers \(4\)/i)).toBeInTheDocument()
    // Unavailable layers must NOT appear in the Legend
    const legend = screen.getByRole('region', { name: 'Work-zone cartographic legend' })
    expect(legend).not.toHaveTextContent(/Roads/i)
    expect(legend).not.toHaveTextContent(/Utilities/i)
    expect(legend).not.toHaveTextContent(/Infrastructure Assets/i)
    expect(legend).not.toHaveTextContent(/Restricted Areas/i)

    // Filter: Active Zones AND Conflict Detected => only activeConflict (3 paths)
    fireEvent.click(screen.getByLabelText(/^Active Zones/i))
    fireEvent.click(screen.getByLabelText(/^Conflict Detected/i))
    expect(screen.getByText('Showing 1 of 3 zones')).toBeInTheDocument()
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(3),
    )
    // Filtering must not re-fit the map viewport
    expect(fit).toHaveBeenCalledTimes(initialFits)

    // OR within Conflict status: also check Not Analysed while Active Zones is selected => still 1 (since draftNotAnalysed is DRAFT/Inactive)
    fireEvent.click(screen.getByLabelText(/^Not Analysed/i))
    expect(screen.getByText('Showing 1 of 3 zones')).toBeInTheDocument()

    // Add Inactive Zones (Active OR Inactive) => now 2 zones (activeConflict + draftNotAnalysed = 5 paths)
    fireEvent.click(screen.getByLabelText(/^Inactive Zones/i))
    expect(screen.getByText('Showing 2 of 3 zones')).toBeInTheDocument()
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(5),
    )

    // Clear filters ("All Zones") restores all 3 zones (7 paths)
    fireEvent.click(screen.getByRole('button', { name: 'All Zones' }))
    expect(screen.getByText('Showing 3 of 3 zones')).toBeInTheDocument()
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(7),
    )

    // Independent layer visibility: turn Conflict Overlays OFF => drops only warning overlay path (7 -> 6) and updates legend
    fireEvent.click(screen.getByLabelText(/^Conflict Overlays/i))
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(6),
    )
    expect(legend).not.toHaveTextContent('Conflict detected')
    expect(legend).toHaveTextContent('Active zone')

    // Turn Work Zones OFF while Conflict Overlays is turned back ON => only conflict overlay renders (1 path)
    fireEvent.click(screen.getByLabelText(/^Conflict Overlays/i))
    fireEvent.click(screen.getByLabelText(/^Work Zones/i))
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(1),
    )
    expect(legend).toHaveTextContent('Conflict detected')
    expect(legend).not.toHaveTextContent('Active zone')

    // Turn Street Basemap OFF independently without causing basemap error
    fireEvent.click(screen.getByLabelText(/^Street Basemap/i))
    expect(container.querySelectorAll('img.leaflet-tile')).toHaveLength(0)
    expect(screen.queryByText('Basemap unavailable.')).not.toBeInTheDocument()
    expect(fit).toHaveBeenCalledTimes(initialFits)

    // Collapsible panels: collapse Legend, Layers, and Zone Filters
    fireEvent.click(screen.getByRole('button', { name: /Legend/i }))
    expect(screen.getByRole('button', { name: /Legend/i })).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(screen.getByRole('button', { name: /Layers/i }))
    expect(screen.getByRole('button', { name: /Layers/i })).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(screen.getByRole('button', { name: /Zone Filters/i }))
    expect(screen.getByRole('button', { name: /Zone Filters/i })).toHaveAttribute(
      'aria-expanded',
      'false',
    )

    unmount()
  })

  it('allows Blocked Overlays to remain visible when Conflict Overlays is toggled off', async () => {
    const { container, unmount } = render(
      <WorkZoneMap
        {...props}
        conflictZoneIds={['zone']}
        blockedZoneIds={['zone']}
        showCoordinationLegend
      />,
    )
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(3),
    )
    // Initially conflict hatch takes precedence
    expect(
      container.querySelectorAll('.leaflet-overlay-pane path')[1].getAttribute('fill'),
    ).toMatch(/^url\(#.+-conflict\)$/)

    // Turn Conflict Overlays OFF => Blocked Overlays renders its counter-hatch instead
    fireEvent.click(screen.getByLabelText(/^Conflict Overlays/i))
    await waitFor(() =>
      expect(
        container.querySelectorAll('.leaflet-overlay-pane path')[1].getAttribute('fill'),
      ).toMatch(/^url\(#.+-blocked\)$/),
    )
    unmount()
  })

  it('renders non-editable GIS-03 and GIS-04 analysis overlays, syncs dynamic legend, and clears without duplication', async () => {
    const intersectionOverlay: SpatialAnalysisOverlayState = {
      tool: 'intersection',
      selectedZoneId: 'zone',
      highlightedResultZoneId: 'zone-b',
      comparisonGeometries: [
        {
          zoneId: 'zone-b',
          zoneName: 'Zone B',
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.275, 13.08], [80.285, 13.08], [80.285, 13.09], [80.275, 13.08]]]],
          },
          highlighted: true,
          kind: 'comparison',
        },
      ],
      sharedPolygons: [
        {
          zoneId: 'zone-b',
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.275, 13.082], [80.28, 13.082], [80.28, 13.088], [80.275, 13.082]]]],
          },
          highlighted: true,
        },
      ],
      sharedBoundaries: [
        {
          zoneId: 'zone-b',
          geometry: {
            type: 'LineString',
            coordinates: [[80.28, 13.08], [80.28, 13.09]],
          },
          highlighted: true,
        },
      ],
      touchPoints: [
        {
          zoneId: 'zone-b',
          geometry: {
            type: 'Point',
            coordinates: [80.28, 13.09],
          },
          highlighted: true,
        },
      ],
      bufferGeometry: null,
      bufferVisible: false,
      shortestLines: [],
    }

    const { container, rerender, unmount } = render(
      <WorkZoneMap {...props} analysisOverlay={intersectionOverlay} controlsPlacement="overlay" />,
    )

    // 2 persisted paths (casing + geo) + 1 comparison + 1 shared polygon + 1 shared boundary + 1 touch point circleMarker = 6 paths
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(6),
    )

    const paths = [...container.querySelectorAll('.leaflet-overlay-pane path')]
    expect(paths.some((p) => p.getAttribute('stroke') === '#0F766E')).toBe(true)
    expect(paths.some((p) => p.getAttribute('fill') === '#EA580C')).toBe(true)
    expect(paths.some((p) => p.getAttribute('stroke') === '#C2410C')).toBe(true)

    const legend = screen.getByRole('region', { name: 'Work-zone cartographic legend' })
    expect(legend).toHaveTextContent('Comparison zone')
    expect(legend).toHaveTextContent('Shared overlap area')
    expect(legend).toHaveTextContent('Shared boundary')
    expect(legend).toHaveTextContent('Touch point')
    expect(legend).not.toHaveTextContent('Temporary buffer')

    // Switch to GIS-04 buffer + nearby zone + shortest line overlay (must replace, never duplicate)
    const bufferOverlay: SpatialAnalysisOverlayState = {
      tool: 'proximity',
      selectedZoneId: 'zone',
      highlightedResultZoneId: 'zone-c',
      comparisonGeometries: [
        {
          zoneId: 'zone-c',
          zoneName: 'Zone C',
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.282, 13.08], [80.286, 13.08], [80.286, 13.085], [80.282, 13.08]]]],
          },
          highlighted: true,
          kind: 'nearby',
        },
      ],
      sharedPolygons: [],
      sharedBoundaries: [],
      touchPoints: [],
      bufferGeometry: {
        type: 'MultiPolygon',
        coordinates: [[[[80.269, 13.079], [80.281, 13.079], [80.281, 13.091], [80.269, 13.079]]]],
      },
      bufferVisible: true,
      shortestLines: [
        {
          zoneId: 'zone-c',
          geometry: {
            type: 'LineString',
            coordinates: [[80.28, 13.082], [80.282, 13.082]],
          },
          highlighted: true,
        },
      ],
    }

    rerender(<WorkZoneMap {...props} analysisOverlay={bufferOverlay} controlsPlacement="overlay" />)
    // 2 persisted + 1 buffer + 1 nearby + 1 shortest line = 5 paths
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(5),
    )
    expect(legend).toHaveTextContent('Temporary buffer')
    expect(legend).toHaveTextContent('Nearby zone')
    expect(legend).toHaveTextContent('Shortest distance')
    expect(legend).not.toHaveTextContent('Shared overlap area')

    // Clearing overlay removes all temporary paths and analysis legend entries
    rerender(<WorkZoneMap {...props} analysisOverlay={null} controlsPlacement="overlay" />)
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(2),
    )
    expect(legend).not.toHaveTextContent('Temporary buffer')
    expect(legend).not.toHaveTextContent('Nearby zone')
    unmount()
  })

  it('prevents existing zone polygons from intercepting clicks during draw-new and restores selection in view mode', async () => {
    const onSelect = vi.fn()
    const onCapture = vi.fn()
    const maps: L.Map[] = []
    const fire = L.Map.prototype.fire
    vi.spyOn(L.Map.prototype, 'fire').mockImplementation(function (
      this: L.Map,
      ...args: Parameters<L.Map['fire']>
    ) {
      maps.push(this)
      return fire.apply(this, args)
    })

    const { container, rerender, unmount } = render(
      <WorkZoneMap
        {...props}
        onSelectZone={onSelect}
        onDraftGeometryCaptured={onCapture}
        mode="draw-new"
      />,
    )

    await waitFor(() => {
      const current = maps[maps.length - 1]
      expect(current?.pm.globalDrawModeEnabled()).toBe(true)
    })

    const allOverlayPaths = [...container.querySelectorAll<SVGPathElement>('.leaflet-overlay-pane path')]
    const persistedZonePaths = allOverlayPaths.filter((p) => {
      const d = (p.getAttribute('d') ?? '').trim()
      return d.length > 0 && d !== 'M0 0'
    })
    expect(persistedZonePaths.length).toBeGreaterThanOrEqual(2)
    for (const p of persistedZonePaths) {
      expect(p).not.toHaveClass('leaflet-interactive')
      expect(p.style.pointerEvents).toBe('none')
    }
    for (const p of allOverlayPaths) {
      fireEvent.click(p)
    }
    expect(onSelect).not.toHaveBeenCalled()
    expect(maps[maps.length - 1].pm.globalDrawModeEnabled()).toBe(true)

    // Overlapping polygon overlapping Zone's coordinates captures cleanly without selection reset
    const overlapping = L.polygon([
      [13.081, 80.271],
      [13.081, 80.279],
      [13.088, 80.279],
    ])
    act(() => {
      maps[maps.length - 1].fire('pm:create', { layer: overlapping })
    })
    expect(onCapture).toHaveBeenCalledWith(overlapping.toGeoJSON().geometry)
    expect(onSelect).not.toHaveBeenCalled()

    // Returning to view mode restores clickable selection on persisted zone polygons
    rerender(
      <WorkZoneMap
        {...props}
        onSelectZone={onSelect}
        onDraftGeometryCaptured={onCapture}
        mode="view"
      />,
    )
    const viewModePaths = [...container.querySelectorAll<SVGPathElement>('.leaflet-overlay-pane path')]
    const interactivePath = viewModePaths.find((p) => p.classList.contains('leaflet-interactive'))
    expect(interactivePath).toBeDefined()
    fireEvent.click(interactivePath!)
    expect(onSelect).toHaveBeenCalledWith('zone')
    unmount()
  })
})
