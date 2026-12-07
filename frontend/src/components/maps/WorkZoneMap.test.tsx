import { StrictMode, type ReactNode } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { WorkZoneFeature } from '../../types/workZone'

const state = vi.hoisted(() => ({
  groups: [] as Array<{ attached: boolean; layers: unknown[] }>,
  map: { getContainer: () => document.createElement('div'), pm: { disableDraw: vi.fn(), disableGlobalEditMode: vi.fn(), globalEditModeEnabled: vi.fn(() => false) }, fitBounds: vi.fn() },
}))
vi.mock('../../config/mapConfig', () => ({ MAP_TILE_URL: 'https://tiles.example.test/{z}/{x}/{y}.png', MAP_DEFAULT_CENTER: [13.0827, 80.2707], MAP_DEFAULT_ZOOM: 12 }))
vi.mock('./BasemapLayer', () => ({ BasemapLayer: ({ onFailure }: { onFailure: () => void }) => <button onClick={onFailure}>Simulate tile error</button> }))
vi.mock('@geoman-io/leaflet-geoman-free', () => ({}))
vi.mock('./leafletGlobal', () => ({ L: {
  control: { scale: () => ({ addTo() { return this }, remove: vi.fn() }) },
  featureGroup: (layers: unknown[] = []) => {
    const group = {
      attached: false, layers,
      addTo() { this.attached = true; return this },
      clearLayers() { this.layers = []; return this },
      remove() { this.attached = false; return this },
      addLayer(layer: unknown) { this.layers.push(layer); return this },
      getBounds() { return { isValid: () => true } },
    }
    state.groups.push(group)
    return group
  },
  geoJSON: () => ({ options: {}, bindTooltip: vi.fn(), on: vi.fn(), eachLayer: vi.fn() }),
} }))
vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  TileLayer: () => null,
  useMap: () => state.map,
}))

import { WorkZoneMap } from './WorkZoneMap'

describe('Leaflet group lifecycle', () => {
  it('keeps persisted boundaries attached after StrictMode effect replay and removes them on unmount', () => {
    state.groups.length = 0
    const zone: WorkZoneFeature = {
      type: 'Feature', id: 'zone-a',
      geometry: { type: 'MultiPolygon', coordinates: [[[[80, 13], [80.01, 13], [80, 13.01], [80, 13]]]] },
      properties: { id: 'zone-a', project_id: 'project', name: 'Zone A', status: 'ACTIVE',
        suspension_reason: null, created_by: 'admin', created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z' },
    }
    const { unmount } = render(<StrictMode><WorkZoneMap zones={[zone]} selectedZoneId={zone.id}
      onSelectZone={vi.fn()} mode="view" pendingNewGeometry={null} editingZone={null}
      fitRequestKey={0} onDraftGeometryCaptured={vi.fn()} onEditedGeometryChange={vi.fn()} /></StrictMode>)
    expect(state.groups.filter(group => group.attached && group.layers.length === 1)).toHaveLength(1)
    // Tile failure and retry must not detach the operational feature groups.
    fireEvent.click(screen.getByRole('button', { name: 'Simulate tile error' }))
    expect(screen.getByText('Basemap unavailable.')).toBeInTheDocument()
    expect(state.groups.filter(group => group.attached && group.layers.length === 1)).toHaveLength(1)
    expect(screen.getByText('Zone A · ACTIVE')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Retry basemap' }))
    expect(screen.getByRole('button', { name: 'Simulate tile error' })).toBeInTheDocument()
    unmount()
    expect(state.groups.filter(group => group.attached)).toHaveLength(0)
    expect(state.map.pm.disableGlobalEditMode).not.toHaveBeenCalled()
  })
})
