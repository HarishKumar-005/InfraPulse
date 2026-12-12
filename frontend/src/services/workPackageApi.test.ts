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

  it('calls startWorkPackage and submitWorkPackageForEvidence endpoints cleanly', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const startRes = {
      work_package_id: 'wp-1',
      previous_status: 'READY_TO_START',
      status: 'IN_PROGRESS',
      transitioned_at: '2026-12-05T09:00:00Z',
      mutation_status: 'STARTED',
    }
    const submitRes = {
      work_package_id: 'wp-1',
      previous_status: 'IN_PROGRESS',
      status: 'EVIDENCE_PENDING',
      transitioned_at: '2026-12-05T17:00:00Z',
      mutation_status: 'SUBMITTED_FOR_EVIDENCE',
    }

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(startRes), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(submitRes), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: 'WORK_PACKAGE_NOT_READY',
              message: 'Blocked by prerequisites.',
              details: [
                {
                  code: 'PREDECESSOR_NOT_ACCEPTED',
                  message: 'WP-PRED [IN_PROGRESS]',
                  work_package_id: 'wp-pred',
                  title: 'WP-PRED',
                  status: 'IN_PROGRESS',
                },
              ],
              request_id: 'req-2',
            },
          }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    expect(await workPackageApi.startWorkPackage('proj-1', 'wp-1')).toEqual(startRes)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/start$/,
    )
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')

    expect(await workPackageApi.submitWorkPackageForEvidence('proj-1', 'wp-1')).toEqual(submitRes)
    expect(String(fetchMock.mock.calls[1][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/submit-for-evidence$/,
    )
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')

    await expect(workPackageApi.startWorkPackage('proj-1', 'wp-blocked')).rejects.toMatchObject({
      status: 409,
      code: 'WORK_PACKAGE_NOT_READY',
    })
  })

  it('handles evidence checklist, FormData upload without JSON Content-Type, blob download, and inspection submission', async () => {
    configureApiAuth(() => 'ev-jwt', () => {})

    const checklistPayload = {
      work_package_id: 'wp-1',
      project_id: 'proj-1',
      work_package_status: 'EVIDENCE_PENDING' as const,
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'sub-1',
      active_submission_number: 1,
      active_submission_status: 'DRAFT' as const,
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 0,
      completeness_percent: 0,
      is_complete: false,
      missing_requirement_ids: ['req-1'],
      items: [],
    }
    const uploadResponse = {
      evidence: {
        id: 'ev-1',
        submission_id: 'sub-1',
        work_package_id: 'wp-1',
        requirement_id: 'req-1',
        object_key: 'projects/proj-1/work-packages/wp-1/submissions/sub-1/evidence/ev-1/original.jpg',
        original_filename: 'before.jpg',
        content_type: 'image/jpeg' as const,
        size_bytes: 1024,
        sha256: 'a'.repeat(64),
        width: 800,
        height: 600,
        uploaded_by: 'user-1',
        uploaded_at: '2026-12-04T12:00:00Z',
        status: 'STORED' as const,
      },
      checklist: {
        ...checklistPayload,
        mandatory_satisfied: 1,
        completeness_percent: 100,
        is_complete: true,
        missing_requirement_ids: [],
      },
    }
    const inspectSubmitResponse = {
      work_package_id: 'wp-1',
      previous_status: 'EVIDENCE_PENDING' as const,
      status: 'UNDER_INSPECTION' as const,
      transitioned_at: '2026-12-04T12:05:00Z',
      mutation_status: 'SUBMITTED_FOR_INSPECTION' as const,
      submission_id: 'sub-1',
      submission_number: 1,
      completeness_percent: 100,
    }

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(checklistPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(uploadResponse), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(new Uint8Array([0xff, 0xd8, 0xff]), {
          status: 200,
          headers: { 'Content-Type': 'image/jpeg' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: 'EVIDENCE_CHECKSUM_MISMATCH',
              message: 'Checksum mismatch.',
              details: [],
              request_id: 'req-csum',
            },
          }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(inspectSubmitResponse), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )

    expect(await workPackageApi.getEvidenceChecklist('proj-1', 'wp-1')).toEqual(checklistPayload)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/evidence\/checklist$/,
    )

    const file = new File([new Uint8Array([0xff, 0xd8, 0xff])], 'before.jpg', {
      type: 'image/jpeg',
    })
    expect(await workPackageApi.uploadEvidence('proj-1', 'wp-1', 'req-1', file)).toEqual(
      uploadResponse,
    )
    const uploadInit = fetchMock.mock.calls[1][1]
    expect(uploadInit?.method).toBe('POST')
    expect(uploadInit?.body).toBeInstanceOf(FormData)
    expect((uploadInit?.body as FormData).get('location_metadata')).toBeNull()
    const uploadHeaders = uploadInit?.headers as Headers
    expect(uploadHeaders.get('Authorization')).toBe('Bearer ev-jwt')
    expect(uploadHeaders.has('Content-Type')).toBe(false)

    const blob = await workPackageApi.downloadEvidenceContent('proj-1', 'ev-1')
    expect(blob).toBeInstanceOf(Blob)
    expect(blob.size).toBe(3)

    await expect(workPackageApi.downloadEvidenceContent('proj-1', 'ev-bad')).rejects.toMatchObject({
      status: 409,
      code: 'EVIDENCE_CHECKSUM_MISMATCH',
    })

    expect(await workPackageApi.submitWorkPackageForInspection('proj-1', 'wp-1')).toEqual(
      inspectSubmitResponse,
    )
  })

  it('appends serialized location_metadata to FormData when provided during uploadEvidence', async () => {
    configureApiAuth(() => 'ev-jwt', () => {})
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ evidence: { id: 'ev-loc' }, checklist: { items: [] } }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const file = new File([new Uint8Array([0xff, 0xd8, 0xff])], 'cam.jpg', {
      type: 'image/jpeg',
    })
    const meta = {
      latitude: 13.0827,
      longitude: 80.2707,
      accuracy_m: 11.5,
      location_acquired_at: '2026-12-09T10:00:00.000Z',
      photo_captured_at: '2026-12-09T10:00:02.000Z',
      capture_method: 'IN_APP_CAMERA' as const,
      location_provenance: 'CAPTURE_TIME_DEVICE_FIX' as const,
      location_status: 'ACQUIRED' as const,
      timestamp_delta_ms: 2000,
      status_detail: 'Fresh fix acquired.',
    }

    await workPackageApi.uploadEvidence('proj-1', 'wp-1', 'req-1', file, meta)
    const body = fetchMock.mock.calls[0][1]?.body as FormData
    expect(body.get('requirement_id')).toBe('req-1')
    expect(body.get('file')).toBeInstanceOf(File)
    expect(JSON.parse(String(body.get('location_metadata')))).toEqual(meta)
  })

  it('calls geofence inspection and re-evaluation endpoints cleanly', async () => {
    configureApiAuth(() => 'qi-jwt', () => {})
    const gfPayload = {
      evidence_id: 'ev-1',
      work_package_id: 'wp-1',
      assigned_work_zone_id: 'wz-1',
      assigned_work_zone_name: 'Zone A',
      latest_check: null,
      history: [],
    }
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(gfPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(gfPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )

    expect(await workPackageApi.getEvidenceGeofence('proj-1', 'ev-1')).toEqual(gfPayload)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/projects\/proj-1\/evidence\/ev-1\/geofence$/)

    expect(await workPackageApi.reEvaluateEvidenceGeofence('proj-1', 'ev-1')).toEqual(gfPayload)
    expect(String(fetchMock.mock.calls[1][0])).toMatch(
      /\/projects\/proj-1\/evidence\/ev-1\/geofence\/re-evaluate$/,
    )
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')
  })

  it('fetches inspection decision ledger and posts authoritative Quality Inspector decision', async () => {
    configureApiAuth(() => 'qi-jwt', () => {})

    const decisionRecord = {
      id: 'dec-1',
      work_package_id: 'wp-1',
      submission_id: 'sub-1',
      inspector_id: 'qi-1',
      inspector_name: 'Elena Vance',
      decision: 'ACCEPTED' as const,
      comments: 'Surface verified on site.',
      rework_reasons: [],
      evidence_ids: ['ev-1'],
      decided_at: '2026-12-04T13:00:00Z',
    }
    const historyRes = {
      work_package_id: 'wp-1',
      project_id: 'proj-1',
      work_package_status: 'ACCEPTED' as const,
      latest_decision: decisionRecord,
      decisions: [decisionRecord],
    }
    const recordRes = {
      work_package_id: 'wp-1',
      previous_status: 'UNDER_INSPECTION' as const,
      status: 'ACCEPTED' as const,
      transitioned_at: '2026-12-04T13:00:00Z',
      mutation_status: 'DECISION_RECORDED' as const,
      human_decision: decisionRecord,
      downstream_readiness_updated: [],
    }

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(historyRes), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(recordRes), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: 'INVALID_WORK_PACKAGE_TRANSITION',
              message: 'Already decided.',
              details: [],
              request_id: 'req-dup',
            },
          }),
          { status: 409, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    expect(await workPackageApi.getInspectionDecisions('proj-1', 'wp-1')).toEqual(historyRes)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/inspection-decisions$/,
    )

    expect(
      await workPackageApi.recordInspectionDecision('proj-1', 'wp-1', {
        decision: 'ACCEPTED',
        comments: 'Surface verified on site.',
      }),
    ).toEqual(recordRes)
    expect(String(fetchMock.mock.calls[1][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/inspection-decision$/,
    )
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')

    await expect(
      workPackageApi.recordInspectionDecision('proj-1', 'wp-1', {
        decision: 'REWORK_REQUIRED',
        rework_reasons: ['Late defect'],
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'INVALID_WORK_PACKAGE_TRANSITION',
    })
  })

  it('fetches chronological submission history and reopens REWORK_REQUIRED for fresh cycle', async () => {
    configureApiAuth(() => 'fe-jwt', () => {})

    const historyPayload = {
      work_package_id: 'wp-1',
      project_id: 'proj-1',
      work_package_status: 'REWORK_REQUIRED' as const,
      active_submission_id: 'sub-1',
      submissions: [
        {
          submission_id: 'sub-1',
          submission_number: 1,
          status: 'SUBMITTED' as const,
          supersedes_submission_id: null,
          submitted_by: 'fe-1',
          submitted_at: '2026-12-04T12:00:00Z',
          evidence_items: [],
          human_decision: null,
        },
      ],
    }
    const reopenPayload = {
      work_package_id: 'wp-1',
      previous_status: 'REWORK_REQUIRED' as const,
      status: 'EVIDENCE_PENDING' as const,
      transitioned_at: '2026-12-04T14:00:00Z',
      mutation_status: 'REOPENED_FOR_REWORK' as const,
      previous_submission_id: 'sub-1',
      previous_submission_number: 1,
      previous_submission_status: 'SUPERSEDED' as const,
      new_submission_id: 'sub-2',
      new_submission_number: 2,
      new_submission_status: 'DRAFT' as const,
      supersedes_submission_id: 'sub-1',
      rework_decision_id: 'dec-1',
      checklist: {
        work_package_id: 'wp-1',
        project_id: 'proj-1',
        work_package_status: 'EVIDENCE_PENDING' as const,
        activity_type_id: 'act-1',
        activity_code: 'ROAD_RESTORATION',
        activity_name: 'Road Restoration',
        active_submission_id: 'sub-2',
        active_submission_number: 2,
        active_submission_status: 'DRAFT' as const,
        supersedes_submission_id: 'sub-1',
        is_checklist_configured: true,
        mandatory_total: 3,
        mandatory_satisfied: 0,
        completeness_percent: 0,
        is_complete: false,
        missing_requirement_ids: ['r1', 'r2', 'r3'],
        items: [],
      },
    }

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(historyPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(reopenPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )

    expect(await workPackageApi.getSubmissionHistory('proj-1', 'wp-1')).toEqual(historyPayload)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/evidence\/history$/,
    )

    expect(
      await workPackageApi.reopenWorkPackageForRework('proj-1', 'wp-1', {
        reviewed_rework_reasons: true,
        notes: 'Fixed curb joint',
      }),
    ).toEqual(reopenPayload)
    expect(String(fetchMock.mock.calls[1][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/reopen-for-rework$/,
    )
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')
  })

  it('requests work-package chronological inspection timeline cleanly', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const timelinePayload = {
      work_package_id: 'wp-1',
      project_id: 'proj-1',
      work_package_status: 'ACCEPTED',
      active_submission_id: 'sub-2',
      total_cycles: 2,
      timeline: [],
    }
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(timelinePayload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    expect(await workPackageApi.getInspectionTimeline('proj-1', 'wp-1')).toEqual(timelinePayload)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/inspection-timeline$/,
    )
  })

  it('lists scoped assignable engineers and patches work-package engineer assignment', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const listPayload = {
      items: [
        {
          user_id: 'fe-1',
          display_name: 'Arjun FE',
          email: 'fe1@example.com',
          contractor_id: 'ctr-1',
          contractor_name: 'Apex Civil Works Ltd',
        },
      ],
    }
    const assignPayload = {
      work_package: {
        ...SAMPLE_WP,
        assigned_engineer_id: 'fe-1',
        assigned_engineer_name: 'Arjun FE',
      },
      previous_assigned_engineer_id: null,
      assigned_engineer_id: 'fe-1',
      mutation_status: 'ASSIGNED' as const,
    }
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(listPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(assignPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )

    expect(await workPackageApi.listAssignableEngineers('proj-1', 'ctr-1')).toEqual(listPayload)
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/assignable-engineers\?contractor_id=ctr-1$/,
    )
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET')

    expect(
      await workPackageApi.assignEngineer('proj-1', 'wp-1', {
        assigned_engineer_id: 'fe-1',
        reason: 'Primary shift',
      }),
    ).toEqual(assignPayload)
    expect(String(fetchMock.mock.calls[1][0])).toMatch(
      /\/projects\/proj-1\/work-packages\/wp-1\/assign$/,
    )
    expect(fetchMock.mock.calls[1][1]?.method).toBe('PATCH')
    expect(fetchMock.mock.calls[1][1]?.body).toBe(
      JSON.stringify({ assigned_engineer_id: 'fe-1', reason: 'Primary shift' }),
    )
  })

  it('fetches, creates, updates, and deactivates project checklist requirements', async () => {
    configureApiAuth(() => 'pa-jwt', () => {})

    const configPayload = {
      project_id: 'proj-1',
      activity_type_id: 'act-1',
      activity_code: 'ROAD_CUTTING',
      activity_name: 'Road Cutting',
      activity_scope: 'GLOBAL' as const,
      inherited_global_items: [],
      project_items: [],
      effective_items: [],
    }
    const mutationPayload = {
      requirement: {
        id: 'req-p1',
        project_id: 'proj-1',
        activity_type_id: 'act-1',
        scope: 'PROJECT' as const,
        code: 'UTILITY_SIGN',
        label: 'Utility Sign',
        description: null,
        photo_guidance: null,
        is_required: true,
        display_order: 4,
        is_active: true,
        overrides_global: false,
        is_overridden_by_project: false,
        project_override_active: null,
        created_at: '2026-12-08T10:00:00Z',
        updated_at: '2026-12-08T10:00:00Z',
      },
      mutation_status: 'CREATED' as const,
      config: configPayload,
    }

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(configPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(mutationPayload), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...mutationPayload, mutation_status: 'UPDATED' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...mutationPayload, mutation_status: 'DEACTIVATED' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )

    expect(await workPackageApi.getActivityChecklistConfig('proj-1', 'act-1', true)).toEqual(
      configPayload,
    )
    expect(String(fetchMock.mock.calls[0][0])).toMatch(
      /\/projects\/proj-1\/activities\/act-1\/evidence-requirements\?include_inactive=true$/,
    )

    await workPackageApi.createProjectRequirement('proj-1', 'act-1', {
      code: 'UTILITY_SIGN',
      label: 'Utility Sign',
      is_required: true,
      display_order: 4,
    })
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')

    await workPackageApi.updateProjectRequirement('proj-1', 'req-p1', {
      label: 'Updated Sign',
    })
    expect(String(fetchMock.mock.calls[2][0])).toMatch(
      /\/projects\/proj-1\/evidence-requirements\/req-p1$/,
    )
    expect(fetchMock.mock.calls[2][1]?.method).toBe('PATCH')

    await workPackageApi.deactivateProjectRequirement('proj-1', 'req-p1')
    expect(fetchMock.mock.calls[3][1]?.method).toBe('DELETE')
  })

  it('calls AI screening history/trigger endpoints without client overrides and surfaces 503 disabled error', async () => {
    configureApiAuth(() => 'test-jwt', () => {})
    const historyPayload = {
      is_advisory: true,
      advisory_notice: 'AI ADVISORY - NON-BINDING.',
      ai_inspection_enabled: false,
      activity_code: 'ROAD_RESTORATION',
      requirement_code: 'COMPLETED_SURFACE',
      criterion_catalog_supported: true,
      criteria_specs: [],
      evidence_id: 'ev-1',
      work_package_id: 'wp-1',
      latest_finding: null,
      findings: [],
    }
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify(historyPayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            error: {
              code: 'AI_INSPECTION_DISABLED',
              message: 'Advisory AI visual inspection screening is currently disabled.',
              details: [],
              request_id: 'req-1',
            },
          }),
          {
            status: 503,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      )

    expect(await workPackageApi.getEvidenceAIScreeningHistory('proj-1', 'ev-1')).toEqual(
      historyPayload,
    )
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/projects\/proj-1\/evidence\/ev-1\/ai-screening$/)
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET')

    await expect(workPackageApi.triggerEvidenceAIScreening('proj-1', 'ev-1')).rejects.toMatchObject({
      name: 'ApiError',
      status: 503,
      code: 'AI_INSPECTION_DISABLED',
    })
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')
    expect(fetchMock.mock.calls[1][1]?.body).toBeUndefined()
  })
})
