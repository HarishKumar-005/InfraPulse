import { describe, expect, it } from 'vitest'
import {
  selectionOutlineStyle,
  warningStyle,
  zoneDescription,
  zoneStyle,
  ZONE_STATES,
} from './mapStyles'

describe('independent map semantics', () => {
  it('retains every lifecycle and both operational warnings in accessible descriptions', () => {
    const LABEL_BY_STATUS: Record<(typeof ZONE_STATES)[number], string> = {
      DRAFT: 'Draft',
      ACTIVE: 'Active',
      SUSPENDED: 'Suspended',
      ARCHIVED: 'Archived',
    }
    for (const status of ZONE_STATES) {
      const label = LABEL_BY_STATUS[status]
      expect(zoneDescription('Zone A', status, true, true)).toBe(
        `Zone A · ${label} · Conflicting Work Zone · Blocked package`,
      )
      expect(zoneDescription('Zone A', status, false, false, 'NOT_ANALYSED')).toBe(
        `Zone A · ${label} · Not analysed`,
      )
      expect(zoneDescription('Zone A', status, false, false, 'NO_DETECTED_CONFLICT')).toBe(
        `Zone A · ${label} · No detected conflict`,
      )
      const normal = zoneStyle(status)
      const selected = zoneStyle(status, true)
      expect(selected.color).toBe(normal.color)
      expect(selected.dashArray).toBe(normal.dashArray)
      expect(selected.weight).toBeGreaterThan(normal.weight!)
      expect(normal.fillOpacity!).toBeGreaterThanOrEqual(0.14)
      expect(normal.fillOpacity!).toBeLessThanOrEqual(0.25)
      expect(selected.fillOpacity!).toBeGreaterThan(normal.fillOpacity!)
    }
    expect(selectionOutlineStyle().interactive).toBe(false)
    expect(selectionOutlineStyle().color).toBe('#172F3D')
  })
  it('distinguishes lifecycle patterns without approval green or advisory indigo', () => {
    expect(ZONE_STATES.map((status) => zoneStyle(status).dashArray)).toEqual([
      '8 5',
      undefined,
      '6 3 1 3',
      '2 4',
    ])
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
