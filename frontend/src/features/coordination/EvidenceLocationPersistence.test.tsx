import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type {
  EvidenceItemRead,
  EvidenceUploadResponse,
  WorkPackageEvidenceChecklistResponse,
  WorkPackageRead,
} from '../../types/workPackage'
import type { WorkZoneFeature } from '../../types/workZone'
import * as deviceMedia from '../../utils/deviceMedia'
import { EvidenceChecklistPanel } from './EvidenceChecklistPanel'
import { EvidenceLocationSummary } from './EvidenceLocationSummary'
import { HumanInspectionPanel } from './HumanInspectionPanel'

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '22222222-2222-4222-8222-222222222222'
const FE_ID = '33333333-3333-4333-8333-333333333333'
const REQ_ID = '44444444-4444-4444-8444-444444444444'

const WP_FIXTURE: WorkPackageRead = {
  id: WP_ID,
  project_id: PROJECT_ID,
  contractor_id: '55555555-5555-4555-8555-555555555555',
  contractor_name: 'Metro Civil Works',
  work_zone_id: '66666666-6666-4666-8666-666666666666',
  work_zone_name: 'Anna Salai Corridor',
  activity_type_id: '77777777-7777-4777-8777-777777777777',
  activity_code: 'ROAD_RESTORATION',
  activity_name: 'Road Restoration',
  title: 'Restore Surface Patch',
  description: null,
  status: 'EVIDENCE_PENDING',
  planned_start_at: '2026-12-09T09:00:00Z',
  planned_end_at: '2026-12-09T14:00:00Z',
  assigned_engineer_id: FE_ID,
  assigned_engineer_name: 'Field Engineer One',
  created_by: '88888888-8888-4888-8888-888888888888',
  created_at: '2026-12-09T08:00:00Z',
  updated_at: '2026-12-09T09:05:00Z',
}

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <EvidenceChecklistPanel
        projectId={PROJECT_ID}
        isProjectActive
        myRoleCode="FIELD_ENGINEER"
        currentUserId={FE_ID}
        selectedWorkPackage={WP_FIXTURE}
      />
    </QueryClientProvider>,
  )
}

describe('Geo-02 EvidenceChecklistPanel Location Persistence', () => {
  beforeEach(() => {
    vi.spyOn(URL, 'createObjectURL').mockImplementation(() => 'blob:mock-preview')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('sends captured camera location metadata with exact photo and only confirms persistence after backend 201', async () => {
    const user = userEvent.setup()

    const initialChecklist: WorkPackageEvidenceChecklistResponse = {
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'EVIDENCE_PENDING',
      activity_type_id: WP_FIXTURE.activity_type_id,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: null,
      active_submission_number: null,
      active_submission_status: null,
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 0,
      completeness_percent: 0,
      is_complete: false,
      missing_requirement_ids: [REQ_ID],
      items: [
        {
          requirement_id: REQ_ID,
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          is_required: true,
          display_order: 1,
          evidence_count: 0,
          is_satisfied: false,
          evidence_items: [],
        },
      ],
    }

    const persistedEvidence = {
      id: '99999999-9999-4999-8999-999999999999',
      submission_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      work_package_id: WP_ID,
      requirement_id: REQ_ID,
      object_key: 'projects/p/wp/ev/original.jpg',
      original_filename: 'cam-shot.jpg',
      content_type: 'image/jpeg' as const,
      size_bytes: 12345,
      sha256: 'a'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: FE_ID,
      uploaded_at: '2026-12-09T10:00:05Z',
      status: 'STORED' as const,
      location: {
        id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        evidence_id: '99999999-9999-4999-8999-999999999999',
        latitude: 13.082711,
        longitude: 80.270722,
        accuracy_m: 9.5,
        location_acquired_at: '2026-12-09T10:00:00Z',
        photo_captured_at: '2026-12-09T10:00:02Z',
        capture_method: 'IN_APP_CAMERA' as const,
        location_provenance: 'CAPTURE_TIME_DEVICE_FIX' as const,
        location_status: 'ACQUIRED' as const,
        timestamp_delta_ms: 2000,
        status_detail: 'Fresh device fix acquired.',
        created_at: '2026-12-09T10:00:05Z',
      },
    }

    const updatedChecklist: WorkPackageEvidenceChecklistResponse = {
      ...initialChecklist,
      active_submission_id: persistedEvidence.submission_id,
      active_submission_number: 1,
      active_submission_status: 'DRAFT',
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          ...initialChecklist.items[0],
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [persistedEvidence],
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceChecklist')
      .mockResolvedValueOnce(initialChecklist)
      .mockResolvedValue(updatedChecklist)

    const uploadSpy = vi
      .spyOn(workPackageApi, 'uploadEvidence')
      .mockResolvedValueOnce({
        evidence: persistedEvidence,
        checklist: updatedChecklist,
      } satisfies EvidenceUploadResponse)

    vi.spyOn(deviceMedia, 'requestRearCameraStream').mockResolvedValue({
      getTracks: () => [{ stop: vi.fn() }],
    } as unknown as MediaStream)
    vi.spyOn(deviceMedia, 'captureVideoFrameToJpegFile').mockResolvedValue(
      new File([new Uint8Array([0xff, 0xd8, 0xff])], 'cam-shot.jpg', { type: 'image/jpeg' }),
    )
    vi.spyOn(deviceMedia, 'acquireFreshDeviceLocation').mockResolvedValue({
      latitude: 13.082711,
      longitude: 80.270722,
      accuracy_m: 9.5,
      location_acquired_at: '2026-12-09T10:00:00.000Z',
      location_status: 'ACQUIRED',
      status_detail: 'Fresh device fix acquired.',
    })

    renderPanel()
    expect(await screen.findByText('Completed Surface')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Take Photo' }))
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    await user.click(screen.getByRole('button', { name: 'Capture with Location' }))

    // Draft shows "not saved until upload succeeds" before upload
    expect(await screen.findByText(/not saved until upload succeeds/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Upload draft' }))

    await waitFor(() => expect(uploadSpy).toHaveBeenCalledTimes(1))
    const sentMetadata = uploadSpy.mock.calls[0][4]
    expect(sentMetadata).toMatchObject({
      latitude: 13.082711,
      longitude: 80.270722,
      accuracy_m: 9.5,
      capture_method: 'IN_APP_CAMERA',
      location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
      location_status: 'ACQUIRED',
    })

    // Persisted notice & checklist item readout appear after backend confirms
    expect(
      await screen.findByText(/Location: Location recorded \(Capture-time device fix \(in-app camera\)\)/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/13\.082711, 80\.270722 \(±9\.5 m\)/i)).toBeInTheDocument()
  })

  it('renders persisted submission-time, skipped, poor-accuracy, and legacy location states accurately without approval-pine styling', () => {
    const { rerender } = render(
      <EvidenceLocationSummary
        location={{
          id: 'loc-1',
          evidence_id: 'ev-1',
          latitude: 13.081111,
          longitude: 80.271111,
          accuracy_m: 185,
          location_acquired_at: '2026-12-09T10:00:00Z',
          photo_captured_at: null,
          capture_method: 'EXISTING_PHOTO',
          location_provenance: 'SUBMISSION_TIME_DEVICE_FIX',
          location_status: 'POOR_ACCURACY',
          timestamp_delta_ms: null,
          status_detail: null,
          created_at: '2026-12-09T10:00:05Z',
        }}
      />,
    )

    expect(screen.getByText('POOR_ACCURACY')).toBeInTheDocument()
    expect(screen.getByText('Location metadata saved')).toBeInTheDocument()
    expect(screen.getByText(/Submission-time device fix/i)).toBeInTheDocument()
    expect(screen.getByText('Not established (existing photo)')).toBeInTheDocument()
    expect(screen.getByText(/±185 m \(Poor accuracy\)/i)).toBeInTheDocument()
    expect(document.body.innerHTML).not.toContain('approval-pine')

    rerender(
      <EvidenceLocationSummary
        location={{
          id: 'loc-2',
          evidence_id: 'ev-2',
          latitude: null,
          longitude: null,
          accuracy_m: null,
          location_acquired_at: null,
          photo_captured_at: '2026-12-09T10:05:00Z',
          capture_method: 'IN_APP_CAMERA',
          location_provenance: 'NONE',
          location_status: 'SKIPPED',
          timestamp_delta_ms: null,
          status_detail: null,
          created_at: '2026-12-09T10:05:05Z',
        }}
      />,
    )
    expect(screen.getByText('SKIPPED')).toBeInTheDocument()
    expect(screen.getByText(/No device location recorded/i)).toBeInTheDocument()

    rerender(<EvidenceLocationSummary location={null} />)
    expect(screen.getByText(/Not provided \(legacy upload\)/i)).toBeInTheDocument()
  })

  it('renders advisory geofence verification statuses, distances, stale warnings, and re-evaluate callback cleanly', async () => {
    const user = userEvent.setup()
    const onReEvaluate = vi.fn()
    const { rerender } = render(
      <EvidenceLocationSummary
        location={{
          id: 'loc-gf-1',
          evidence_id: 'ev-gf-1',
          latitude: 13.0825,
          longitude: 80.2705,
          accuracy_m: 12,
          location_acquired_at: '2026-12-10T04:00:00Z',
          photo_captured_at: '2026-12-10T04:00:02Z',
          capture_method: 'IN_APP_CAMERA',
          location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
          location_status: 'ACQUIRED',
          timestamp_delta_ms: 2000,
          status_detail: null,
          created_at: '2026-12-10T04:00:05Z',
        }}
        geofence={{
          id: 'gf-1',
          evidence_id: 'ev-gf-1',
          work_zone_id: 'wz-1',
          work_zone_name: 'Corridor Alpha',
          evaluation_sequence: 1,
          geofence_status: 'OUTSIDE_ZONE',
          location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
          reported_accuracy_m: 12,
          max_accuracy_threshold_m: 100,
          distance_to_boundary_m: 142.35,
          is_point_within_geometry: false,
          zone_geometry_sha256: 'a'.repeat(64),
          trigger_source: 'UPLOAD',
          evaluated_at: '2026-12-10T04:00:05Z',
          reason: 'Reported point lies 142.35 m outside Corridor Alpha.',
          is_advisory: true,
          is_stale: true,
          stale_reason: 'Assigned work-zone geometry has changed since evaluation.',
        }}
        onReEvaluateGeofence={onReEvaluate}
      />,
    )

    expect(screen.getByText('OUTSIDE_ZONE')).toBeInTheDocument()
    expect(screen.getByText('STALE')).toBeInTheDocument()
    expect(screen.getByText('Corridor Alpha')).toBeInTheDocument()
    expect(screen.getByText('142.35 m')).toBeInTheDocument()
    expect(
      screen.getByText(/Reported point lies 142\.35 m outside Corridor Alpha\./i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Does not decide QA acceptance/i)).toBeInTheDocument()
    expect(document.body.innerHTML).not.toContain('approval-pine')

    await user.click(screen.getByRole('button', { name: 'Re-evaluate' }))
    expect(onReEvaluate).toHaveBeenCalledTimes(1)

    rerender(
      <EvidenceLocationSummary
        compact
        location={null}
        geofence={{
          id: 'gf-2',
          evidence_id: 'ev-gf-2',
          work_zone_id: 'wz-1',
          work_zone_name: 'Corridor Alpha',
          evaluation_sequence: 1,
          geofence_status: 'NOT_CHECKED',
          max_accuracy_threshold_m: 100,
          trigger_source: 'UPLOAD',
          evaluated_at: '2026-12-10T04:00:05Z',
          reason: 'Legacy upload without GPS.',
          is_advisory: true,
          is_stale: false,
        }}
      />,
    )
    expect(screen.getByText(/Not checked/i)).toBeInTheDocument()
  })

  it('wires reEvaluateEvidenceGeofence inside HumanInspectionPanel for QUALITY_INSPECTOR on stale checks', async () => {
    const user = userEvent.setup()
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wpInspect: WorkPackageRead = {
      ...WP_FIXTURE,
      status: 'UNDER_INSPECTION',
    }
    const staleEv: EvidenceItemRead = {
      id: 'ev-stale-1',
      submission_id: 'sub-1',
      work_package_id: WP_ID,
      requirement_id: REQ_ID,
      object_key: 'projects/p/wp/ev/stale.jpg',
      original_filename: 'stale.jpg',
      content_type: 'image/jpeg',
      size_bytes: 1234,
      sha256: 'd'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: FE_ID,
      uploaded_at: '2026-12-10T04:00:05Z',
      status: 'STORED',
      location: null,
      geofence: {
        id: 'gf-stale-1',
        evidence_id: 'ev-stale-1',
        work_zone_id: 'wz-1',
        work_zone_name: 'Corridor Alpha',
        evaluation_sequence: 1,
        geofence_status: 'OUTSIDE_ZONE',
        max_accuracy_threshold_m: 100,
        distance_to_boundary_m: 50,
        is_point_within_geometry: false,
        trigger_source: 'UPLOAD',
        evaluated_at: '2026-12-10T04:00:05Z',
        reason: 'Initially outside zone.',
        is_advisory: true,
        is_stale: true,
        stale_reason: 'Assigned work-zone geometry has changed since evaluation.',
      },
    }
    const freshCheck = {
      ...staleEv.geofence!,
      id: 'gf-fresh-2',
      evaluation_sequence: 2,
      geofence_status: 'WITHIN_ZONE' as const,
      is_point_within_geometry: true,
      trigger_source: 'RE_EVALUATION' as const,
      reason: 'Now inside updated zone.',
      is_stale: false,
      stale_reason: null,
    }

    const freshEv: EvidenceItemRead = {
      ...staleEv,
      geofence: freshCheck,
    }
    const buildChecklist = (evItem: EvidenceItemRead) => ({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION' as const,
      activity_type_id: WP_FIXTURE.activity_type_id,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'sub-1',
      active_submission_number: 1,
      active_submission_status: 'SUBMITTED' as const,
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          requirement_id: REQ_ID,
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          is_required: true,
          display_order: 1,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [evItem],
        },
      ],
    })
    const buildHistory = (evItem: EvidenceItemRead) => ({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION' as const,
      active_submission_id: 'sub-1',
      submissions: [
        {
          submission_id: 'sub-1',
          submission_number: 1,
          status: 'SUBMITTED' as const,
          supersedes_submission_id: null,
          submitted_by: FE_ID,
          submitted_at: '2026-12-10T04:01:00Z',
          evidence_items: [
            {
              ...evItem,
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
            },
          ],
          human_decision: null,
        },
      ],
    })

    vi.spyOn(workPackageApi, 'getEvidenceChecklist')
      .mockResolvedValueOnce(buildChecklist(staleEv))
      .mockResolvedValue(buildChecklist(freshEv))
    vi.spyOn(workPackageApi, 'getSubmissionHistory')
      .mockResolvedValueOnce(buildHistory(staleEv))
      .mockResolvedValue(buildHistory(freshEv))
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )
    const assignedZoneFeature: WorkZoneFeature = {
      type: 'Feature',
      id: WP_FIXTURE.work_zone_id,
      geometry: {
        type: 'MultiPolygon',
        coordinates: [
          [
            [
              [80.268, 13.08],
              [80.273, 13.08],
              [80.273, 13.085],
              [80.268, 13.085],
              [80.268, 13.08],
            ],
          ],
        ],
      },
      properties: {
        id: WP_FIXTURE.work_zone_id,
        project_id: PROJECT_ID,
        name: 'Anna Salai Corridor',
        status: 'ACTIVE',
        suspension_reason: null,
        created_by: FE_ID,
        created_at: '2026-12-09T06:00:00Z',
        updated_at: '2026-12-09T06:00:00Z',
      },
    }
    const zoneGetSpy = vi.spyOn(workZoneApi, 'get').mockResolvedValue(assignedZoneFeature)
    const reEvalSpy = vi
      .spyOn(workPackageApi, 'reEvaluateEvidenceGeofence')
      .mockResolvedValueOnce({
        evidence_id: 'ev-stale-1',
        work_package_id: WP_ID,
        assigned_work_zone_id: 'wz-1',
        assigned_work_zone_name: 'Corridor Alpha',
        latest_check: freshCheck,
        history: [staleEv.geofence!, freshCheck],
      })

    render(
      <QueryClientProvider client={qc}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={wpInspect}
        />
      </QueryClientProvider>,
    )

    const reEvalBtns = await screen.findAllByRole('button', { name: 'Re-evaluate' })
    expect(screen.getAllByText(/Outside assigned zone/i)).not.toHaveLength(0)
    await user.click(reEvalBtns[0])
    await waitFor(() => expect(reEvalSpy).toHaveBeenCalledWith(PROJECT_ID, 'ev-stale-1'))
    await user.click(screen.getByRole('button', { name: 'Zone Map' }))
    expect(zoneGetSpy).toHaveBeenCalledWith(PROJECT_ID, WP_FIXTURE.work_zone_id)
    expect(screen.getByLabelText('Inspector evidence location map')).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Evidence Photo' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Evidence Photo' }))
    await waitFor(() => {
      expect(screen.getAllByText(/Inside assigned zone/i)).not.toHaveLength(0)
      expect(screen.queryByText(/STALE ZONE EVALUATION/i)).not.toBeInTheDocument()
    })
  })

  it('surfaces backend error alert when geofence re-evaluation fails', async () => {
    const user = userEvent.setup()
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wpInspect = {
      ...WP_FIXTURE,
      status: 'UNDER_INSPECTION' as const,
    }
    const failedEv: EvidenceItemRead = {
      id: 'ev-fail-1',
      submission_id: 'sub-1',
      work_package_id: WP_ID,
      requirement_id: REQ_ID,
      object_key: 'projects/p/wp/ev/fail.jpg',
      original_filename: 'fail.jpg',
      content_type: 'image/jpeg',
      size_bytes: 1234,
      sha256: 'e'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: FE_ID,
      uploaded_at: '2026-12-10T04:00:05Z',
      status: 'STORED',
      location: {
        id: 'loc-fail-1',
        evidence_id: 'ev-fail-1',
        latitude: 13.081,
        longitude: 80.271,
        accuracy_m: 15,
        location_acquired_at: '2026-12-10T04:00:00Z',
        photo_captured_at: '2026-12-10T04:00:02Z',
        capture_method: 'IN_APP_CAMERA',
        location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
        location_status: 'ACQUIRED',
        timestamp_delta_ms: 2000,
        created_at: '2026-12-10T04:00:05Z',
      },
      geofence: {
        id: 'gf-fail-1',
        evidence_id: 'ev-fail-1',
        work_zone_id: 'wz-1',
        work_zone_name: 'Corridor Alpha',
        evaluation_sequence: 1,
        geofence_status: 'CHECK_FAILED',
        max_accuracy_threshold_m: 100,
        distance_to_boundary_m: null,
        is_point_within_geometry: null,
        trigger_source: 'UPLOAD',
        evaluated_at: '2026-12-10T04:00:05Z',
        reason: 'Transient PostGIS error.',
        is_advisory: true,
        is_stale: false,
        stale_reason: null,
      },
    }

    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: WP_FIXTURE.activity_type_id,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'sub-1',
      active_submission_number: 1,
      active_submission_status: 'SUBMITTED',
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          requirement_id: REQ_ID,
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          is_required: true,
          display_order: 1,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [failedEv],
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      submissions: [
        {
          submission_id: 'sub-1',
          submission_number: 1,
          status: 'SUBMITTED',
          supersedes_submission_id: null,
          submitted_by: FE_ID,
          submitted_at: '2026-12-10T04:01:00Z',
          evidence_items: [
            {
              ...failedEv,
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )
    vi.spyOn(workZoneApi, 'get').mockRejectedValue(
      new ApiError(404, 'WORK_ZONE_NOT_FOUND', 'Zone not found'),
    )
    vi.spyOn(workPackageApi, 'reEvaluateEvidenceGeofence').mockRejectedValue(
      new ApiError(403, 'GEOFENCE_REEVALUATE_DENIED', 'Forbidden'),
    )

    render(
      <QueryClientProvider client={qc}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={wpInspect}
        />
      </QueryClientProvider>,
    )

    const reEvalBtns = await screen.findAllByRole('button', { name: 'Re-evaluate' })
    await user.click(reEvalBtns[0])
    expect(await screen.findByText(/GEOFENCE_REEVALUATE_DENIED: Forbidden/i)).toBeInTheDocument()
  })
})
