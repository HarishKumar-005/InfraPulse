import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { ProjectSummary } from '../../types/project'
import type { WorkPackageInspectionDecisionHistoryResponse, WorkPackageRead } from '../../types/workPackage'
import { EvidenceChecklistPanel } from '../coordination/EvidenceChecklistPanel'
import { FieldEngineerWorkspace } from './FieldEngineerWorkspace'

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '22222222-2222-4222-8222-222222222222'
const FE_ID = '33333333-3333-4333-8333-333333333333'

const projectSummary: ProjectSummary = {
  id: PROJECT_ID,
  name: 'Metro Line',
  description: null,
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  my_role_code: 'FIELD_ENGINEER',
  active_contractor_count: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

const reworkWp: WorkPackageRead = {
  id: WP_ID,
  project_id: PROJECT_ID,
  work_zone_id: '44444444-4444-4444-8444-444444444444',
  work_zone_name: 'Zone A',
  zone_code: 'Z-A',
  assigned_zone_mode: 'DYNAMIC',
  contractor_id: '55555555-5555-4555-8555-555555555555',
  contractor_name: 'Alpha Crew',
  activity_type_id: '66666666-6666-4666-8666-666666666666',
  activity_code: 'ROAD_RESTORATION',
  activity_name: 'Road Restoration',
  title: 'Rework Trench Package',
  description: null,
  status: 'REWORK_REQUIRED',
  planned_start_at: '2026-12-27T08:00:00Z',
  planned_end_at: '2026-12-27T10:00:00Z',
  assigned_engineer_id: FE_ID,
  assigned_engineer_name: 'Field Engineer',
  created_by: '77777777-7777-4777-8777-777777777777',
  created_at: '2026-12-27T07:00:00Z',
  updated_at: '2026-12-27T11:00:00Z',
}

// Backend returns decisions ordered newest-first (decided_at DESC).
const multiCycleDecisions: WorkPackageInspectionDecisionHistoryResponse = {
  work_package_id: WP_ID,
  project_id: PROJECT_ID,
  work_package_status: 'REWORK_REQUIRED',
  latest_decision: {
    id: 'dec-2',
    work_package_id: WP_ID,
    submission_id: 'sub-2',
    inspector_id: 'insp-1',
    inspector_name: 'Priya Inspector',
    decision: 'REWORK_REQUIRED',
    rework_reasons: ['Cycle 2: retake wide-angle surface shot in daylight.'],
    comments: 'Latest cycle remarks',
    evidence_ids: [],
    decided_at: '2026-12-27T11:30:00Z',
  },
  decisions: [
    {
      id: 'dec-2',
      work_package_id: WP_ID,
      submission_id: 'sub-2',
      inspector_id: 'insp-1',
      inspector_name: 'Priya Inspector',
      decision: 'REWORK_REQUIRED',
      rework_reasons: ['Cycle 2: retake wide-angle surface shot in daylight.'],
      comments: 'Latest cycle remarks',
      evidence_ids: [],
      decided_at: '2026-12-27T11:30:00Z',
    },
    {
      id: 'dec-1',
      work_package_id: WP_ID,
      submission_id: 'sub-1',
      inspector_id: 'insp-1',
      inspector_name: 'Older Inspector',
      decision: 'REWORK_REQUIRED',
      rework_reasons: ['Cycle 1: blurry edge photo.'],
      comments: null,
      evidence_ids: [],
      decided_at: '2026-12-27T09:00:00Z',
    },
  ],
}

afterEach(() => vi.restoreAllMocks())

function renderWithFreshClient(node: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Persisted rework reason visibility after Field Engineer re-login', () => {
  it('loads latest persisted rework reason from backend on fresh QueryClient (re-login) and handles error/retry', async () => {
    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [reworkWp],
      total: 1,
      limit: 200,
      offset: 0,
      isTruncated: false,
    })
    const decisionsSpy = vi
      .spyOn(workPackageApi, 'getInspectionDecisions')
      .mockRejectedValueOnce(new ApiError(500, 'SERVER_ERROR', 'Temporary error'))
      .mockResolvedValueOnce(multiCycleDecisions)

    renderWithFreshClient(
      <FieldEngineerWorkspace
        workspaceState={{
          kind: 'PROJECT_WORKSPACE',
          projects: [projectSummary],
          scopeMode: 'SINGLE_PROJECT',
          activeProject: projectSummary,
          activeProjectsInScope: [projectSummary],
          activeRole: 'FIELD_ENGINEER',
          hasDistinctRoles: false,
          supportsAllProjectsQueue: false,
          requestedProjectUnavailable: false,
        }}
        onSelectProjectContext={() => undefined}
      />,
    )

    expect(await screen.findByText('Unable to load latest correction reason.')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Retry reason' }))
    expect(await screen.findByText(/Cycle 2: retake wide-angle surface shot in daylight\./)).toBeVisible()
    expect(screen.getByText(/Remarks: Latest cycle remarks/)).toBeVisible()
    expect(screen.queryByText(/Cycle 1: blurry edge photo\./)).toBeNull()
    expect(decisionsSpy).toHaveBeenCalledTimes(2)
  })

  it('EvidenceChecklistPanel selects newest REWORK_REQUIRED decision (not oldest) in multi-cycle resubmission', async () => {
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'EVIDENCE_PENDING',
      activity_type_id: reworkWp.activity_type_id,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      is_checklist_configured: true,
      is_snapshot: false,
      active_submission_id: 'sub-3',
      active_submission_number: 3,
      active_submission_status: 'DRAFT',
      supersedes_submission_id: 'sub-999',
      mandatory_total: 1,
      mandatory_satisfied: 0,
      completeness_percent: 0,
      is_complete: false,
      missing_requirement_ids: ['req-1'],
      items: [],
      capture_policy: null,
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue(multiCycleDecisions)
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'EVIDENCE_PENDING',
      active_submission_id: 'sub-3',
      submissions: [],
    })
    vi.spyOn(workPackageApi, 'getWorkPackageAIScreeningSummary').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'Advisory only.',
      work_package_id: WP_ID,
      ai_inspection_enabled: false,
      has_pending_runs: false,
      items: [],
    })

    renderWithFreshClient(
      <EvidenceChecklistPanel
        projectId={PROJECT_ID}
        isProjectActive
        myRoleCode="FIELD_ENGINEER"
        currentUserId={FE_ID}
        selectedWorkPackage={{ ...reworkWp, status: 'EVIDENCE_PENDING' }}
      />,
    )

    await waitFor(() =>
      expect(screen.getByText('Cycle 2: retake wide-angle surface shot in daylight.')).toBeVisible(),
    )
    expect(screen.queryByText('Cycle 1: blurry edge photo.')).toBeNull()
  })
})
