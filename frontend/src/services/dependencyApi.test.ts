import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, configureApiAuth } from './apiClient'
import { dependencyApi } from './dependencyApi'

describe('dependencyApi', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    configureApiAuth(() => null, () => {})
  })

  it('calls GET, POST, and DELETE dependency endpoints with auth headers and body', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            work_package_id: 'wp-2',
            project_id: 'proj-1',
            readiness: {
              work_package_id: 'wp-2',
              status: 'BLOCKED',
              is_ready: false,
              has_confirmed_reservation: true,
              total_predecessors: 1,
              accepted_predecessors: 0,
              blocking_predecessors: [
                { work_package_id: 'wp-1', title: 'Cutting', status: 'READY_TO_START' },
              ],
            },
            predecessors: [],
            successors: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            dependency: {
              dependency_id: 'dep-1',
              predecessor_work_package_id: 'wp-1',
              successor_work_package_id: 'wp-2',
              is_mandatory: true,
              created_by: 'pa-1',
              created_at: '2026-12-04T12:00:00Z',
              related_work_package_id: 'wp-1',
              related_work_package_title: 'Cutting',
              related_work_package_status: 'READY_TO_START',
              related_contractor_id: 'ctr-1',
              related_contractor_name: 'Apex Civil Works',
            },
            readiness: {
              work_package_id: 'wp-2',
              status: 'BLOCKED',
              is_ready: false,
              has_confirmed_reservation: true,
              total_predecessors: 1,
              accepted_predecessors: 0,
              blocking_predecessors: [],
            },
          }),
          { status: 201, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: 'DEPENDENCY_CYCLE_DETECTED',
              message: 'Cycle detected.',
              details: [],
              request_id: 'req-cyc',
            },
          }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    const deps = await dependencyApi.getDependencies('proj-1', 'wp-2')
    expect(deps.readiness.status).toBe('BLOCKED')
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-2\/dependencies$/,
    )

    const added = await dependencyApi.addDependency('proj-1', 'wp-2', {
      predecessor_work_package_id: 'wp-1',
    })
    expect(added.dependency.dependency_id).toBe('dep-1')
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')
    expect(fetchMock.mock.calls[1][1]?.body).toBe(
      JSON.stringify({ predecessor_work_package_id: 'wp-1' }),
    )

    await expect(
      dependencyApi.removeDependency('proj-1', 'wp-2', 'wp-1'),
    ).rejects.toMatchObject<Partial<ApiError>>({
      status: 409,
      code: 'DEPENDENCY_CYCLE_DETECTED',
    })
  })

  it('sends Authorization bearer headers, encodes IDs, and parses 200 DELETE responses', async () => {
    configureApiAuth(() => 'bearer-token-123', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          dependency_id: 'dep-99',
          project_id: 'proj/a',
          predecessor_work_package_id: 'wp/1',
          successor_work_package_id: 'wp/2',
          deleted: true,
          readiness: {
            work_package_id: 'wp/2',
            status: 'READY_TO_START',
            is_ready: true,
            has_confirmed_reservation: true,
            total_predecessors: 0,
            accepted_predecessors: 0,
            blocking_predecessors: [],
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const deleted = await dependencyApi.removeDependency('proj/a', 'wp/2', 'wp/1')
    expect(deleted.deleted).toBe(true)
    expect(deleted.readiness.status).toBe('READY_TO_START')

    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toMatch(/\/projects\/proj%2Fa\/work-packages\/wp%2F2\/dependencies\/wp%2F1$/)
    expect(init?.method).toBe('DELETE')
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer bearer-token-123')
  })
})
