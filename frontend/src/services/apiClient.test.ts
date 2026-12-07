import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest, configureApiAuth, resolveApiBaseUrl } from './apiClient'

describe('apiClient base URL resolution & auth headers', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    configureApiAuth(
      () => null,
      () => {},
    )
  })

  it('defaults to same-origin /api/v1 when VITE_API_BASE_URL is omitted', () => {
    expect(resolveApiBaseUrl(undefined, 'localhost')).toBe('/api/v1')
    expect(resolveApiBaseUrl('', 'localhost')).toBe('/api/v1')
  })

  it('keeps explicit localhost URL only on local hostnames and switches to /api/v1 on tunnel origins', () => {
    expect(resolveApiBaseUrl('http://localhost:8000/api/v1/', 'localhost')).toBe(
      'http://localhost:8000/api/v1',
    )
    expect(
      resolveApiBaseUrl('http://localhost:8000/api/v1', 'demo-5173.inc1.devtunnels.ms'),
    ).toBe('/api/v1')
    expect(
      resolveApiBaseUrl('https://api.example.com/api/v1/', 'demo-5173.inc1.devtunnels.ms'),
    ).toBe('https://api.example.com/api/v1')
  })

  it('sends relative /api/v1 requests with Bearer token', async () => {
    configureApiAuth(
      () => 'tunnel-jwt',
      () => {},
    )
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    await apiRequest<{ status: string }>('/health')
    const [url, init] = fetchSpy.mock.calls[0]
    expect(String(url)).toBe('/api/v1/health')
    expect((init?.headers as Headers).get('Authorization')).toBe('Bearer tunnel-jwt')
  })
})
