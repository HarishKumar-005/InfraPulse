import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { L } from './leafletGlobal'
import { WorkZoneMap, type WorkZoneMapProps } from './WorkZoneMap'
import type { WorkZoneFeature } from '../../types/workZone'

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
    expect(screen.getByText('<b>Literal zone name</b> · ACTIVE · Conflicting Work Zone · Blocked package')).toBeInTheDocument()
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
})
