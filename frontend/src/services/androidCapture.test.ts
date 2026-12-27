import { afterEach, expect, it, vi } from 'vitest'
import { Capacitor } from '@capacitor/core'
import { selectProvider } from './androidCapture'

vi.mock('@capacitor/core', () => ({
  registerPlugin: vi.fn(),
  Capacitor: { getPlatform: vi.fn(), isNativePlatform: vi.fn(), isPluginAvailable: vi.fn() },
}))
afterEach(() => { vi.resetAllMocks() })

it('keeps the browser provider for a mobile website', () => {
  vi.mocked(Capacitor.isNativePlatform).mockReturnValue(false)
  expect(selectProvider().channel).toBe('BROWSER_PWA')
})
it('uses native only with the installed bridge', () => {
  vi.mocked(Capacitor.isNativePlatform).mockReturnValue(true)
  vi.mocked(Capacitor.getPlatform).mockReturnValue('android')
  vi.mocked(Capacitor.isPluginAvailable).mockReturnValue(true)
  expect(selectProvider().channel).toBe('NATIVE_ANDROID')
})
it('refuses silent fallback in a broken Android install', () => {
  vi.mocked(Capacitor.isNativePlatform).mockReturnValue(true)
  vi.mocked(Capacitor.getPlatform).mockReturnValue('android')
  vi.mocked(Capacitor.isPluginAvailable).mockReturnValue(false)
  expect(selectProvider).toThrow(/Native capture unavailable/)
})
