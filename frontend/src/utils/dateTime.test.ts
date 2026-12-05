import { describe, expect, it, vi } from 'vitest'
import { APP_TIMEZONE, APP_TIMEZONE_LABEL, DEFAULT_APP_TIMEZONE } from '../config/timezoneConfig'
import {
  appDateBoundaryToUtcIso,
  appDateTimeInputToUtcIso,
  formatAppDateTime,
  formatExplicitUtc,
} from './dateTime'

describe('timezoneConfig & dateTime helpers (Asia/Kolkata IST)', () => {
  it('defaults to Asia/Kolkata IANA timezone and IST label', () => {
    expect(DEFAULT_APP_TIMEZONE).toBe('Asia/Kolkata')
    expect(APP_TIMEZONE).toBe('Asia/Kolkata')
    expect(APP_TIMEZONE_LABEL).toBe('IST')
  })

  it('converts UTC instants to IST display including date-boundary crossings', () => {
    expect(formatAppDateTime('2026-12-07T03:30:00Z')).toBe('2026-12-07 09:00:00 IST')
    // Midnight crossing: 18:30:00Z on Dec 9 is 00:00:00 IST on Dec 10
    expect(formatAppDateTime('2026-12-09T18:30:00Z')).toBe('2026-12-10 00:00:00 IST')
    // Just before IST midnight: 18:29:59Z on Dec 9 is 23:59:59 IST on Dec 9
    expect(formatAppDateTime('2026-12-09T18:29:59Z')).toBe('2026-12-09 23:59:59 IST')
  })

  it('formats explicit UTC preview unambiguously alongside IST display', () => {
    expect(formatExplicitUtc('2026-12-07T03:30:00Z')).toBe('2026-12-07 03:30:00 UTC')
  })

  it('converts IST datetime-local inputs into UTC ISO strings cleanly', () => {
    expect(appDateTimeInputToUtcIso('2026-12-07T09:00')).toBe('2026-12-07T03:30:00.000Z')
    // Midnight IST Dec 10 maps back to Dec 9 18:30Z
    expect(appDateTimeInputToUtcIso('2026-12-10T00:00')).toBe('2026-12-09T18:30:00.000Z')
    // Early morning IST 02:15 on Dec 10 maps to Dec 9 20:45Z
    expect(appDateTimeInputToUtcIso('2026-12-10T02:15')).toBe('2026-12-09T20:45:00.000Z')
    expect(appDateTimeInputToUtcIso('')).toBeNull()
    expect(appDateTimeInputToUtcIso('2026-02-30T10:00')).toBeNull()
  })

  it('converts IST calendar date boundaries (start/end) into inclusive UTC instants', () => {
    expect(appDateBoundaryToUtcIso('2026-12-10', 'start')).toBe('2026-12-09T18:30:00.000Z')
    expect(appDateBoundaryToUtcIso('2026-12-10', 'end')).toBe('2026-12-10T18:29:59.999Z')
    expect(appDateBoundaryToUtcIso('', 'start')).toBeUndefined()
    expect(appDateBoundaryToUtcIso('2026-13-01', 'end')).toBeUndefined()
  })

  it('does not depend on browser local timezone offset when converting or formatting', () => {
    // Simulate a non-IST browser environment (e.g., New York UTC-5 => getTimezoneOffset() = +300)
    const spy = vi.spyOn(Date.prototype, 'getTimezoneOffset').mockReturnValue(300)
    try {
      expect(formatAppDateTime('2026-12-07T03:30:00Z')).toBe('2026-12-07 09:00:00 IST')
      expect(appDateTimeInputToUtcIso('2026-12-07T09:00')).toBe('2026-12-07T03:30:00.000Z')
      expect(appDateBoundaryToUtcIso('2026-12-10', 'start')).toBe('2026-12-09T18:30:00.000Z')
      expect(appDateBoundaryToUtcIso('2026-12-10', 'end')).toBe('2026-12-10T18:29:59.999Z')
    } finally {
      spy.mockRestore()
    }
  })
})
