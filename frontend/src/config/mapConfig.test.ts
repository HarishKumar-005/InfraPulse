import { describe, expect, it } from 'vitest'
import {
  DEFAULT_CHENNAI_LAT,
  DEFAULT_CHENNAI_LNG,
  DEFAULT_CHENNAI_ZOOM,
  DEFAULT_MAP_LOCATION_LABEL,
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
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
