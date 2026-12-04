import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, configureApiAuth } from './apiClient'
import { workPackageApi } from './workPackageApi'
import type { WorkPackageRead, WorkPackageSubmissionResponse } from '../types/workPackage'

const SAMPLE_WP: WorkPackageRead = {
  id: 'wp-1',
  project_id: 'proj-1',
  contractor_id: 'ctr-1',
  contractor_name: 'Apex Civil Works Ltd',
  work_zone_id: 'zone-1',
  work_zone_name: 'NQ-04 / Chainage 0+120–0+185',
  activity_type_id: 'act-1',
  activity_code: 'ROAD_RESTORATION',
  activity_name: 'Road Restoration',
  assigned_engineer_id: null,
  title: 'Road restoration - Zone A',
  description: null,
  status: 'RESERVED',
  planned_start_at: '2026-12-05T09:00:00Z',
  planned_end_at: '2026-12-05T17:00:00Z',
  created_by: 'user-1',
  created_at: '2026-12-04T10:00:00Z',
  updated_at: '2026-12-04T10:00:00Z',
}

describe('workPackageApi', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    configureApiAuth(() => null, () => {})
  })

  it('submits work-package request with serialized payload and auth header', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const submissionResponse: WorkPackageSubmissionResponse = {
      work_package: SAMPLE_WP,
      reservation: {
        id: 'res-1',
        project_id: 'proj-1',
        work_package_id: 'wp-1',
        work_zone_id: 'zone-1',
        work_zone_name: 'NQ-04 / Chainage 0+120–0+185',
        activity_type_id: 'act-1',
        activity_code: 'ROAD_RESTORATION',
        activity_name: 'Road Restoration',
        start_at: '2026-12-05T09:00:00Z',
        end_at: '2026-12-05T17:00:00Z',
        status: 'CONFIRMED',
        cancellation_reason: null,
        created_by: 'user-1',
        created_at: '2026-12-04T10:00:00Z',
        updated_at: '2026-12-04T10:00:00Z',
      },
      conflict_check: {
        outcome: 'CLEAR',
        reason_code: null,
        conflicts: [],
      },
    }
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(
      async () =>
        new Response(JSON.stringify(submissionResponse), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        }),
    )

    const payload = {
      title: 'Road restoration - Zone A',
      work_zone_id: 'zone-1',
      activity_type_id: 'act-1',
      planned_start_at: '2026-12-05T09:00:00Z',
      planned_end_at: '2026-12-05T17:00:00Z',
    }
    const result = await workPackageApi.submitRequest('proj/1', payload)
    expect(result).toEqual(submissionResponse)

    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toMatch(/\/projects\/proj%2F1\/work-packages$/)
    expect(init?.method).toBe('POST')
    expect(init?.body).toBe(JSON.stringify(payload))
    const headers = init?.headers as Headers
    expect(headers.get('Authorization')).toBe('Bearer test-jwt')
    expect(headers.get('Content-Type')).toBe('application/json')
  })

  it('reads work packages and reservations with filters and propagates ApiError envelopes', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [SAMPLE_WP], total: 1, limit: 10, offset: 5 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(SAMPLE_WP), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: 'WORK_ZONE_NOT_ACTIVE',
              message: 'Only ACTIVE work zones can be reserved.',
              details: [],
              request_id: 'req-1',
            },
          }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    const wpList = await workPackageApi.listWorkPackages('proj-1', {
      status: 'RESERVED',
      limit: 10,
      offset: 5,
    })
    expect(wpList.total).toBe(1)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\?status=RESERVED&limit=10&offset=5$/,
    )

    const wpDetail = await workPackageApi.getWorkPackage('proj-1', 'wp-1')
    expect(wpDetail.id).toBe('wp-1')
    expect(String(fetchMock.mock.calls[1][0])).toMatch(/\/projects\/proj-1\/work-packages\/wp-1$/)

    await workPackageApi.listReservations('proj-1', {
      status: 'CONFIRMED',
      workPackageId: 'wp-1',
    })
    expect(String(fetchMock.mock.calls[2][0])).toMatch(
      /\/projects\/proj-1\/reservations\?status=CONFIRMED&work_package_id=wp-1$/,
    )

    await expect(
      workPackageApi.submitRequest('proj-1', {
        title: 'Blocked zone',
        work_zone_id: 'zone-draft',
        activity_type_id: 'act-1',
        planned_start_at: '2026-12-05T09:00:00Z',
        planned_end_at: '2026-12-05T17:00:00Z',
      }),
    ).rejects.toMatchObject<Partial<ApiError>>({
      status: 409,
      code: 'WORK_ZONE_NOT_ACTIVE',
    })
  })
})
