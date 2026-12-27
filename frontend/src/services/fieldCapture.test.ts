import { describe, expect, it, vi } from 'vitest'
import { BrowserCapture, captureApi, nativeOnly, sessionRequired, type Policy, type Ticket } from './fieldCapture'
import { apiRequest } from './apiClient'

const media = vi.hoisted(() => ({ open: vi.fn(), stop: vi.fn() }))
vi.mock('../utils/deviceMedia', () => ({
  requestRearCameraStream: media.open, stopMediaStream: media.stop,
}))
vi.mock('./apiClient', () => ({ apiRequest: vi.fn() }))
const scope = { project_id: 'p', work_package_id: 'w', requirement_id: 'r', user_id: 'u' }

describe('field capture', () => {
  it('stops an unattended camera at expiry and detaches the stream', async () => {
    const now = Date.now()
    const clock = vi.spyOn(Date, 'now').mockReturnValue(now)
    const timers = vi.spyOn(window, 'setTimeout')
    vi.stubGlobal('isSecureContext', true)
    vi.stubGlobal('crypto', { subtle: {} })
    try {
      const provider = new BrowserCapture()
      const ticket = { expires_at: new Date(Date.now() + 1000).toISOString() } as Ticket
      const video = document.createElement('video')
      video.play = vi.fn().mockResolvedValue(undefined)
      const stream = {} as MediaStream
      media.open.mockResolvedValueOnce(stream)
      let ready!: (status: string) => void
      const status = new Promise<string>(resolve => { ready = resolve })
      const pending = provider.capture(scope, ticket, video, ready)
      const expired = expect(pending).rejects.toThrow('Session expired')
      expect(await status).toBe('Ready to capture')
      expect(video.srcObject).toBe(stream)
      const timer = timers.mock.calls.find(([, delay]) => delay === 1000)
      const expire = timer?.[0]
      if (typeof expire !== 'function') throw new Error('Expiry callback missing')
      clock.mockReturnValue(now + 1000)
      expire()
      await expired
      expect(media.stop).toHaveBeenCalledWith(stream)
      expect(video.srcObject).toBeNull()
    } finally {
      timers.mockRestore()
      clock.mockRestore()
      vi.unstubAllGlobals()
    }
  })
  it('binds a browser request to its assigned checklist, without an attestation', async () => {
    const provider = new BrowserCapture()
    await captureApi(scope).start(provider.channel)
    expect(apiRequest).toHaveBeenCalledWith('/projects/p/work-packages/w/capture-sessions', {
      method: 'POST', body: JSON.stringify({ channel: 'BROWSER_PWA', requirement_id: 'r' }),
    })
    provider.cancel()
  })
  it('cancels on the scoped route', async () => {
    await captureApi(scope).receipt('s', true)
    expect(apiRequest).toHaveBeenCalledWith('/projects/p/work-packages/w/capture-sessions/s',
      { method: 'DELETE', cache: 'no-store' })
  })
  it('separates native-only and geofence enforcement', () => {
    const p = { android_required: false, geofence: 'ENFORCE', attestation: 'WARN' } as Policy
    expect(sessionRequired(p)).toBe(true)
    expect(nativeOnly(p)).toBe(false)
    expect(nativeOnly({ ...p, attestation: 'ENFORCE' })).toBe(true)
  })
})
