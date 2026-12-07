import { describe, expect, it } from 'vitest'
import {
  DEFAULT_CHENNAI_LAT,
  DEFAULT_CHENNAI_LNG,
  DEFAULT_CHENNAI_ZOOM,
  DEFAULT_MAP_LOCATION_LABEL,
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
  resolveBasemap,
} from './mapConfig'

describe('mapConfig Chennai default location', () => {
  it('configures Chennai, Tamil Nadu, India (13.0827, 80.2707) as default map center', () => {
    expect(DEFAULT_CHENNAI_LAT).toBe(13.0827)
    expect(DEFAULT_CHENNAI_LNG).toBe(80.2707)
    expect(DEFAULT_CHENNAI_ZOOM).toBe(12)
    expect(DEFAULT_MAP_LOCATION_LABEL).toBe('Chennai, Tamil Nadu, India')

    expect(MAP_DEFAULT_CENTER).toEqual([13.0827, 80.2707])
    expect(MAP_DEFAULT_ZOOM).toBe(12)
  })

  it('does not fall back to London coordinates or null-island [0, 0]', () => {
    const [lat, lng] = MAP_DEFAULT_CENTER
    expect(lat).not.toBeCloseTo(51.5074, 1)
    expect(lng).not.toBeCloseTo(-0.1278, 1)
    expect([lat, lng]).not.toEqual([0, 0])
  })
})

describe('basemap configuration', () => {
  it('makes no unauthenticated CARTO requests when a key is missing', () => {
    expect(resolveBasemap({}).url).toBe('')
    expect(resolveBasemap({ VITE_CARTO_BASEMAP_API_KEY: '  ' }).url).toBe('')
  })
  it('uses Positron with an encoded environment key and required linked attribution', () => {
    const config = resolveBasemap({ VITE_CARTO_BASEMAP_API_KEY: 'test-only&value' })
    expect(config.url).toContain('/light_all/{z}/{x}/{y}{r}.png?key=test-only%26value')
    expect(config.attribution).toContain('https://www.openstreetmap.org/copyright')
    expect(config.attribution).toContain('https://carto.com/attribution/')
    expect(config.maxNativeZoom).toBe(18)
  })
  it('does not leak the CARTO key to a custom provider or silently use legacy URLs', () => {
    const env = { VITE_CARTO_BASEMAP_API_KEY: 'test-only', VITE_MAP_TILE_URL: 'https://tiles.example.test/{z}/{x}/{y}.png', VITE_MAP_ATTRIBUTION: 'Example tiles' }
    expect(resolveBasemap(env).url).toContain('basemaps.cartocdn.com/rastertiles/light_all')
    expect(resolveBasemap({ ...env, VITE_MAP_PROVIDER: 'custom' }).url).toBe(env.VITE_MAP_TILE_URL)
    expect(resolveBasemap({ VITE_MAP_PROVIDER: 'custom', VITE_MAP_TILE_URL: env.VITE_MAP_TILE_URL }).url).toBe('')
  })
})
