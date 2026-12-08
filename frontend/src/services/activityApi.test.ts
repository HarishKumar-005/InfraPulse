import { afterEach, describe, expect, it, vi } from 'vitest'
import { activityApi } from './activityApi'
import { configureApiAuth } from './apiClient'

describe('activityApi', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    configureApiAuth(() => null, () => {})
  })

  it('requests effective project activity catalogue with optional includeInactive query', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
    )

    await activityApi.listActivities('proj-1')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url1, opts1] = fetchMock.mock.calls[0]
    expect(String(url1)).toMatch(/\/projects\/proj-1\/activities$/)
    expect(opts1?.method).toBe('GET')

    await activityApi.listActivities('proj-1', { includeInactive: true })
    const [url2] = fetchMock.mock.calls[1]
    expect(String(url2)).toMatch(/\/projects\/proj-1\/activities\?include_inactive=true$/)
  })

  it('calls compatibility list, upsert PUT, and delete endpoints', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
    )

    await activityApi.listCompatibilityRules('proj-1')
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/activity-compatibility$/,
    )
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET')

    await activityApi.upsertCompatibilityRule('proj-1', 'act-a', 'act-b', {
      rule: 'INCOMPATIBLE',
      reason: 'Active excavation',
    })
    expect(String(fetchMock.mock.calls[1][0])).toMatch(
      /\/projects\/proj-1\/activity-compatibility\/act-a\/act-b$/,
    )
    expect(fetchMock.mock.calls[1][1]?.method).toBe('PUT')
    expect(fetchMock.mock.calls[1][1]?.body).toBe(
      JSON.stringify({ rule: 'INCOMPATIBLE', reason: 'Active excavation' }),
    )

    await activityApi.deleteCompatibilityRule('proj-1', 'act-a', 'act-b')
    expect(String(fetchMock.mock.calls[2][0])).toMatch(
      /\/projects\/proj-1\/activity-compatibility\/act-a\/act-b$/,
    )
    expect(fetchMock.mock.calls[2][1]?.method).toBe('DELETE')

    await activityApi.getCompatibilityImpact('proj-1', 'act-a', 'act-b')
    expect(String(fetchMock.mock.calls[3][0])).toMatch(
      /\/projects\/proj-1\/activity-compatibility\/act-a\/act-b\/impact$/,
    )
    expect(fetchMock.mock.calls[3][1]?.method).toBe('GET')
  })
})
