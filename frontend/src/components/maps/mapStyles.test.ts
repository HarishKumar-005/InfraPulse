import { describe, expect, it } from 'vitest'
import { warningStyle, zoneDescription, zoneStyle, ZONE_STATES } from './mapStyles'

describe('independent map semantics', () => {
  it('retains every lifecycle and both operational warnings in accessible descriptions', () => {
    for (const status of ZONE_STATES) {
      expect(zoneDescription('Zone A', status, true, true)).toBe(`Zone A · ${status} · Conflicting Work Zone · Blocked package`)
      const normal = zoneStyle(status)
      const selected = zoneStyle(status, true)
      expect(selected.color).toBe(normal.color)
      expect(selected.dashArray).toBe(normal.dashArray)
      expect(selected.weight).toBeGreaterThan(normal.weight!)
    }
  })
  it('distinguishes lifecycle patterns without approval green or advisory indigo', () => {
    expect(ZONE_STATES.map(status => zoneStyle(status).dashArray)).toEqual(['8 5', undefined, '6 3 1 3', '2 4'])
    for (const status of ZONE_STATES) {
      expect(zoneStyle(status).color).not.toBe('#226344')
      expect(zoneStyle(status).color).not.toBe('#56538A')
    }
  })
  it('keeps warning decorations noninteractive and distinguishable without colour', () => {
    expect(warningStyle(true).interactive).toBe(false)
    expect(warningStyle(false).interactive).toBe(false)
    expect(warningStyle(true).dashArray).not.toBe(warningStyle(false).dashArray)
  })
})
