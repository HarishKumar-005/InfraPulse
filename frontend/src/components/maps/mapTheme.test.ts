import { afterEach, describe, expect, it } from 'vitest'
import { mapColor } from './mapTheme'

describe('Leaflet semantic colour resolution', () => {
  afterEach(() => document.documentElement.style.removeProperty('--color-survey-blue-700'))

  it('uses the CSS theme value rather than retaining the old hardcoded map colour', () => {
    document.documentElement.style.setProperty('--color-survey-blue-700', ' #245D78 ')
    expect(mapColor('survey-blue-700', '#000000')).toBe('#245D78')
  })

  it('keeps a visible fallback when CSS tokens are absent in tests', () => {
    expect(mapColor('missing-map-token', '#245D78')).toBe('#245D78')
  })
})
