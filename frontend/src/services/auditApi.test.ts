import { afterEach, describe, expect, it, vi } from 'vitest'
import { configureApiAuth } from './apiClient'
import { auditApi } from './auditApi'

describe('auditApi', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    configureApiAuth(() => null, () => {})
  })

  it('serializes filters cleanly using action query param and pagination parameters', async () => {
    configureApiAuth(() => 'audit-jwt', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [],
          total: 0,
          limit: 25,
          offset: 25,
          available_actions: ['HUMAN_INSPECTION_ACCEPTED'],
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    await auditApi.listProjectEvents('proj-1', {
      workPackageId: 'wp-1',
      action: 'HUMAN_INSPECTION_ACCEPTED',
      actorId: 'actor-1',
      submissionId: 'sub-1',
      startDate: '2026-12-01T00:00:00Z',
      endDate: '2026-12-04T23:59:59Z',
      limit: 25,
      offset: 25,
    })

    const [url, init] = fetchMock.mock.calls[0]
    expect(init?.method).toBe('GET')
    expect(String(url)).toContain('/projects/proj-1/audit-events?')
    expect(String(url)).toContain('work_package_id=wp-1')
    expect(String(url)).toContain('action=HUMAN_INSPECTION_ACCEPTED')
    expect(String(url)).toContain('actor_id=actor-1')
    expect(String(url)).toContain('submission_id=sub-1')
    expect(String(url)).toContain('limit=25')
    expect(String(url)).toContain('offset=25')
  })
})
