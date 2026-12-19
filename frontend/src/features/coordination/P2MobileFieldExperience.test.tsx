import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axe from 'axe-core'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { ProjectSummary } from '../../types/project'
import type {
  EvidenceItemRead,
  EvidenceUploadResponse,
  WorkPackageEvidenceChecklistResponse,
  WorkPackageRead,
} from '../../types/workPackage'
import * as deviceMedia from '../../utils/deviceMedia'
import { FieldEngineerWorkspace } from '../dashboard/FieldEngineerWorkspace'
import { resolveWorkspaceContext } from '../dashboard/workspaceContext'
import { EvidenceChecklistPanel } from './EvidenceChecklistPanel'
import { HumanInspectionPanel } from './HumanInspectionPanel'
import { WorkRequestFormPanel } from './WorkRequestFormPanel'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({ zones }: { zones: Array<{ id: string }> }) => (
    <div data-testid="p2-mock-zone-map" data-zone-count={zones.length}>
      Mock WorkZoneMap
    </div>
  ),
}))

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '22222222-2222-4222-8222-222222222222'
const FE_ID = '33333333-3333-4333-8333-333333333333'
const REQ_ID = '44444444-4444-4444-8444-444444444444'
const ZONE_ID = '66666666-6666-4666-8666-666666666666'

const PROJECT_FIXTURE: ProjectSummary = {
  id: PROJECT_ID,
  name: 'Anna Salai Corridor',
  description: 'Mobile field coordination test corridor',
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  my_role_code: 'FIELD_ENGINEER',
  active_contractor_count: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

function makeWorkPackage(overrides: Partial<WorkPackageRead> = {}): WorkPackageRead {
  return {
    id: WP_ID,
    project_id: PROJECT_ID,
    contractor_id: '55555555-5555-4555-8555-555555555555',
    contractor_name: 'Metro Civil Works',
    work_zone_id: ZONE_ID,
    work_zone_name: 'Zone A — Arterial Patch',
    zone_code: 'ZA-01',
    assigned_zone_mode: 'DYNAMIC',
    activity_type_id: '77777777-7777-4777-8777-777777777777',
    activity_code: 'ROAD_RESTORATION',
    activity_name: 'Road Restoration',
    title: 'Restore Northbound Asphalt',
    description: 'Patch and seal trench cut.',
    status: 'EVIDENCE_PENDING',
    planned_start_at: '2026-12-09T09:00:00Z',
    planned_end_at: '2026-12-09T14:00:00Z',
    assigned_engineer_id: FE_ID,
    assigned_engineer_name: 'Field Engineer One',
    created_by: '88888888-8888-4888-8888-888888888888',
    created_at: '2026-12-09T08:00:00Z',
    updated_at: '2026-12-09T09:05:00Z',
    ...overrides,
  }
}

function makeChecklist(
  overrides: Partial<WorkPackageEvidenceChecklistResponse> = {},
): WorkPackageEvidenceChecklistResponse {
  return {
    work_package_id: WP_ID,
    project_id: PROJECT_ID,
    work_package_status: 'EVIDENCE_PENDING',
    activity_type_id: '77777777-7777-4777-8777-777777777777',
    activity_code: 'ROAD_RESTORATION',
    activity_name: 'Road Restoration',
    active_submission_id: null,
    active_submission_number: null,
    active_submission_status: null,
    supersedes_submission_id: null,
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
        description: 'Capture restored pavement.',
        photo_guidance: 'Stand 3m back facing restored joint.',
        is_required: true,
        scope: 'GLOBAL',
        overrides_global: false,
        display_order: 1,
        evidence_count: 0,
        is_satisfied: false,
        evidence_items: [],
      },
    ],
    ...overrides,
  }
}

describe('P2 Mobile-First Field Experience & Accessibility', () => {
  beforeEach(() => {
    vi.spyOn(URL, 'createObjectURL').mockImplementation(() => 'blob:mock-p2-preview')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('orders Field Engineer My Tasks by rework/evidence urgency with primary action first and opens lazy zone map preview', async () => {
    const user = userEvent.setup()
    const reworkWp = makeWorkPackage({
      id: '22222222-2222-4222-8222-222222222201',
      title: 'South Joint Sealing',
      status: 'REWORK_REQUIRED',
    })
    const evidenceWp = makeWorkPackage({
      id: '22222222-2222-4222-8222-222222222202',
      title: 'Central Asphalt Patch',
      status: 'EVIDENCE_PENDING',
    })
    const readyWp = makeWorkPackage({
      id: '22222222-2222-4222-8222-222222222203',
      title: 'North Trench Opening',
      status: 'READY_TO_START',
    })

    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [readyWp, evidenceWp, reworkWp],
      total: 3,
      limit: 100,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(workZoneApi, 'get').mockResolvedValue({
      type: 'Feature',
      id: ZONE_ID,
      geometry: {
        type: 'MultiPolygon',
        coordinates: [
          [
            [
              [80.27, 13.08],
              [80.28, 13.08],
              [80.28, 13.09],
              [80.27, 13.09],
              [80.27, 13.08],
            ],
          ],
        ],
      },
      properties: {
        id: ZONE_ID,
        project_id: PROJECT_ID,
        name: 'Zone A — Arterial Patch',
        status: 'ACTIVE',
        suspension_reason: null,
        created_by: FE_ID,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    })

    const resolvedState = resolveWorkspaceContext([PROJECT_FIXTURE], PROJECT_ID)
    if (resolvedState.kind !== 'PROJECT_WORKSPACE') {
      throw new Error('Expected PROJECT_WORKSPACE')
    }

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <FieldEngineerWorkspace
            workspaceState={resolvedState}
            isPlatformAdmin={false}
            onSelectProjectContext={vi.fn()}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await screen.findByText('South Joint Sealing')
    const items = screen.getAllByRole('listitem')
    const taskCards = items.filter((el) => el.querySelector('a[href*="/work-packages/"]'))
    expect(taskCards).toHaveLength(3)
    expect(taskCards[0]).toHaveTextContent('South Joint Sealing')
    expect(taskCards[1]).toHaveTextContent('Central Asphalt Patch')
    expect(taskCards[2]).toHaveTextContent('North Trench Opening')

    const reworkCta = within(taskCards[0]).getByRole('link', { name: /Review Corrections/i })
    const reworkZoneBtn = within(taskCards[0]).getByRole('button', { name: /view zone/i })
    expect(reworkCta).toHaveClass('min-h-12')

    await user.click(reworkZoneBtn)
    expect(await screen.findByTestId('p2-mock-zone-map')).toBeInTheDocument()
  })

  it('supports device camera fallback, plain-language GPS with collapsed technical details, upload failure recovery with Retry, and double-tap protection', async () => {
    const user = userEvent.setup()
    let checklistState = makeChecklist()
    let uploadAttempts = 0
    let resolveSecondUpload: ((value: EvidenceUploadResponse) => void) | null = null

    vi.spyOn(deviceMedia, 'requestRearCameraStream').mockRejectedValue(
      new Error('Browser camera stream unavailable'),
    )
    vi.spyOn(deviceMedia, 'acquireFreshDeviceLocation').mockResolvedValue({
      latitude: 13.082711,
      longitude: 80.270722,
      accuracy_m: 12,
      location_acquired_at: '2026-12-09T09:30:00Z',
      location_status: 'ACQUIRED',
      status_detail: 'Fresh device fix acquired (±12 m).',
    })
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockImplementation(async () => checklistState)

    const uploadSpy = vi.spyOn(workPackageApi, 'uploadEvidence').mockImplementation(
      async (_proj, _wp, _req, file) => {
        uploadAttempts += 1
        if (uploadAttempts === 1) {
          throw new ApiError(503, 'STORAGE_TEMP_UNAVAILABLE', 'Temporary cellular network drop.')
        }
        return await new Promise<EvidenceUploadResponse>((resolve) => {
          resolveSecondUpload = (payload) => resolve(payload)
          void file
        })
      },
    )
    const submitSpy = vi.spyOn(workPackageApi, 'submitWorkPackageForInspection').mockResolvedValue({
      work_package_id: WP_ID,
      previous_status: 'EVIDENCE_PENDING',
      status: 'UNDER_INSPECTION',
      transitioned_at: '2026-12-09T10:00:00Z',
      mutation_status: 'SUBMITTED_FOR_INSPECTION',
      submission_id: 'sub-p2-1',
      submission_number: 1,
      completeness_percent: 100,
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { container } = render(
      <QueryClientProvider client={qc}>
        <EvidenceChecklistPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="FIELD_ENGINEER"
          currentUserId={FE_ID}
          selectedWorkPackage={makeWorkPackage()}
        />
      </QueryClientProvider>,
    )

    await screen.findByText('Completed Surface')

    const submitBar = screen.getByRole('region', { name: 'Evidence submission bar' })
    const submitBtn = within(submitBar).getByRole('button', { name: /Submit for Inspection/i })
    expect(submitBtn).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Take Photo' }))
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    await screen.findByText(/Camera unavailable/i)
    expect(screen.getAllByRole('button', { name: 'Use Device Camera App' }).length).toBeGreaterThanOrEqual(1)

    const nativeCameraInput = screen.getByLabelText(
      /Capture photo with device camera app for Completed Surface/i,
    )
    await user.upload(
      nativeCameraInput,
      new File([new Uint8Array([0xff, 0xd8, 0xff])], 'field-joint.jpg', { type: 'image/jpeg' }),
    )

    const previewImg = await screen.findByAltText('Draft photograph 1 for Completed Surface')
    expect(previewImg).toHaveClass('h-44')
    expect(screen.getByText('No location attached')).toBeInTheDocument()
    const techDetails = screen.getByText(/Technical location & capture details/i).closest('details')
    expect(techDetails).not.toHaveAttribute('open')

    await user.click(screen.getByRole('button', { name: 'Upload draft' }))
    expect(await screen.findByText('Upload could not be saved')).toBeInTheDocument()
    expect(screen.getByText(/Retry below when ready/i)).toBeInTheDocument()
    expect(screen.getByAltText('Draft photograph 1 for Completed Surface')).toBeInTheDocument()

    const retryBtn = screen.getByRole('button', { name: 'Retry upload' })
    await user.click(retryBtn)
    await waitFor(() => expect(uploadSpy).toHaveBeenCalledTimes(2))
    await user.click(retryBtn)
    expect(uploadSpy).toHaveBeenCalledTimes(2)

    const axeResults = await axe.run(container, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] },
    })
    expect(
      axeResults.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious'),
    ).toEqual([])

    const persistedEvidence: EvidenceItemRead = {
      id: 'ev-p2-1',
      submission_id: 'sub-p2-1',
      work_package_id: WP_ID,
      requirement_id: REQ_ID,
      object_key: 'projects/p/wp/ev/field-joint.jpg',
      original_filename: 'field-joint.jpg',
      content_type: 'image/jpeg',
      size_bytes: 12000,
      width: 800,
      height: 600,
      sha256: 'a'.repeat(64),
      uploaded_by: FE_ID,
      uploaded_at: '2026-12-09T09:35:00Z',
      status: 'STORED',
      location: null,
      geofence: null,
    }

    checklistState = makeChecklist({
      active_submission_id: 'sub-p2-1',
      active_submission_number: 1,
      active_submission_status: 'DRAFT',
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          ...makeChecklist().items[0],
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [persistedEvidence],
        },
      ],
    })

    resolveSecondUpload!({
      evidence: persistedEvidence,
      checklist: checklistState,
    })

    await waitFor(() => expect(submitBtn).toBeEnabled())
    await user.click(submitBtn)
    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(1))
  })

  it('passes axe accessibility checks on mobile-refined HumanInspectionPanel and WorkRequestFormPanel', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue(
      makeChecklist({
        work_package_status: 'UNDER_INSPECTION',
        mandatory_satisfied: 1,
        completeness_percent: 100,
        is_complete: true,
        missing_requirement_ids: [],
      }),
    )
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
    })
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: null,
      submissions: [],
    })

    const { container: inspContainer } = render(
      <QueryClientProvider client={qc}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={makeWorkPackage({ status: 'UNDER_INSPECTION' })}
        />
      </QueryClientProvider>,
    )
    await screen.findByText(/HUMAN INSPECTION DECISION/i)
    const inspAxe = await axe.run(inspContainer, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] },
    })
    expect(
      inspAxe.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious'),
    ).toEqual([])

    const { container: reqContainer } = render(
      <QueryClientProvider client={qc}>
        <WorkRequestFormPanel
          projectId={PROJECT_ID}
          projectZoneMode="DYNAMIC"
          activeZones={[]}
          activeActivities={[]}
          activitiesLoading={false}
          activitiesError={null}
          onRetryActivities={vi.fn()}
          onPreviewed={vi.fn()}
          onSubmitted={vi.fn()}
        />
      </QueryClientProvider>,
    )
    const reqAxe = await axe.run(reqContainer, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] },
    })
    expect(
      reqAxe.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious'),
    ).toEqual([])
  })
})
