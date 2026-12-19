import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MapLegendOverlay } from '../../components/maps/MapControlsPanels'
import { DEFAULT_LAYER_VISIBILITY } from '../../components/maps/mapFilters'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { ToastProvider, useToast } from '../../components/ui/ToastProvider'
import { activityApi } from '../../services/activityApi'
import { dependencyApi } from '../../services/dependencyApi'
import { membershipApi } from '../../services/membershipApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { ProjectDetailResponse } from '../../types/project'
import type {
  WorkPackageEvidenceChecklistResponse,
  WorkPackageRead,
} from '../../types/workPackage'
import { computeCompatibilityPairSummary } from '../activities/compatibilityUtils'
import { FieldEngineerWorkspace } from '../dashboard/FieldEngineerWorkspace'
import { ProjectAdministratorWorkspace } from '../dashboard/ProjectAdministratorWorkspace'
import { MembershipsPage } from '../memberships/MembershipsPage'
import { AIScreeningPanel } from './AIScreeningPanel'
import { ConflictResultCard } from './ConflictResultCard'
import { DraftNavigationGuardProvider } from './DraftNavigationGuardContext'
import { WorkPackageWorkspacePage } from './WorkPackageWorkspacePage'

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '22222222-2222-4222-8222-222222222222'
const ZONE_ID = '33333333-3333-4333-8333-333333333333'
const CONTRACTOR_ID = '44444444-4444-4444-8444-444444444444'
const ENGINEER_ID = '55555555-5555-4555-8555-555555555555'
const ACT_1_ID = '66666666-6666-4666-8666-666666666661'
const ACT_2_ID = '66666666-6666-4666-8666-666666666662'
const ACT_3_ID = '66666666-6666-4666-8666-666666666663'
const REQ_1_ID = '77777777-7777-4777-8777-777777777771'

vi.mock('../../hooks/useAuth', () => ({
  useAuth: () => ({
    user: {
      id: ENGINEER_ID,
      email: 'fe@infrapulse.local',
      display_name: 'Field Engineer',
      is_active: true,
      is_platform_admin: false,
      created_at: '2026-12-01T00:00:00Z',
    },
    isAuthenticated: true,
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshMe: vi.fn(),
  }),
}))

function makeProject(overrides: Partial<ProjectDetailResponse> = {}): ProjectDetailResponse {
  return {
    id: PROJECT_ID,
    name: 'P1 Demo Corridor',
    description: 'Corridor works',
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    created_by: ENGINEER_ID,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    my_role_code: 'FIELD_ENGINEER',
    my_contractor_id: CONTRACTOR_ID,
    my_permissions: ['project:read', 'work_package:read', 'evidence:read', 'evidence:upload'],
    active_contractor_count: 1,
    active_member_count: 4,
    ...overrides,
  }
}

function makeWorkPackage(overrides: Partial<WorkPackageRead> = {}): WorkPackageRead {
  return {
    id: WP_ID,
    project_id: PROJECT_ID,
    contractor_id: CONTRACTOR_ID,
    contractor_name: 'Metro Civil Works',
    assigned_zone_mode: 'DYNAMIC',
    zone_id: ZONE_ID,
    work_zone_id: ZONE_ID,
    work_zone_name: 'North Corridor Segment A',
    zone_code: 'DZ-A',
    activity_type_id: ACT_1_ID,
    activity_code: 'ROAD_RESTORATION',
    activity_name: 'Road Restoration',
    assigned_engineer_id: ENGINEER_ID,
    assigned_engineer_name: 'Field Engineer',
    title: 'WP-P1-EVIDENCE-01',
    description: 'Restore wearing course',
    status: 'EVIDENCE_PENDING',
    planned_start_at: '2026-12-10T03:30:00Z',
    planned_end_at: '2026-12-10T11:30:00Z',
    created_by: ENGINEER_ID,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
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
    activity_type_id: ACT_1_ID,
    activity_code: 'ROAD_RESTORATION',
    activity_name: 'Road Restoration',
    active_submission_id: '88888888-8888-4888-8888-888888888882',
    active_submission_number: 2,
    active_submission_status: 'DRAFT',
    supersedes_submission_id: '88888888-8888-4888-8888-888888888881',
    is_snapshot: false,
    is_checklist_configured: true,
    mandatory_total: 1,
    mandatory_satisfied: 0,
    completeness_percent: 0,
    is_complete: false,
    missing_requirement_ids: [REQ_1_ID],
    items: [
      {
        requirement_id: REQ_1_ID,
        code: 'COMPLETED_SURFACE',
        label: 'Completed Road Surface',
        description: 'Clear view of compacted asphalt surface.',
        photo_guidance: 'Stand 3m clear showing full lane width.',
        is_required: true,
        display_order: 1,
        scope: 'GLOBAL',
        overrides_global: false,
        evidence_count: 0,
        is_satisfied: false,
        evidence_items: [],
      },
    ],
    ...overrides,
  }
}

function createQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

describe('P1 Real-User Workflow Improvements (P1-A through P1-F)', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:http://localhost:5173/mock-draft')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('P1-A & P1-B & P1-C: guards unsaved drafts across tabs/links, validates non-image MIME client-side, wraps all 5 tabs, and keeps rework reason visible after reopen', async () => {
    const user = userEvent.setup()
    const qc = createQueryClient()

    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject())
    vi.spyOn(workPackageApi, 'getWorkPackage').mockResolvedValue(makeWorkPackage())
    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: WP_ID,
      work_package_status: 'EVIDENCE_PENDING',
      reservation_status: 'CONFIRMED',
      has_confirmed_reservation: true,
      is_ready: false,
      predecessor_count: 0,
      accepted_predecessor_count: 0,
      blocking_predecessors: [],
      calculated_status: 'EVIDENCE_PENDING',
      is_status_consistent: true,
      inconsistency_reason: null,
    })
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue(makeChecklist())
    vi.spyOn(workPackageApi, 'getWorkPackageAIScreeningSummary').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'Advisory only.',
      work_package_id: WP_ID,
      ai_inspection_enabled: false,
      active_provider_id: null,
      active_model_name: null,
      has_pending_runs: false,
      items: [],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'EVIDENCE_PENDING',
      latest_decision: {
        id: '99999999-9999-4999-8999-999999999991',
        work_package_id: WP_ID,
        submission_id: '88888888-8888-4888-8888-888888888881',
        inspector_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        inspector_name: 'Priya Inspector',
        decision: 'REWORK_REQUIRED',
        comments: 'Edge compaction photo is blurry near north kerb.',
        rework_reasons: ['Retake surface edge compaction photo in daylight'],
        evidence_ids: [],
        decided_at: '2026-12-09T10:00:00Z',
      },
      decisions: [
        {
          id: '99999999-9999-4999-8999-999999999991',
          work_package_id: WP_ID,
          submission_id: '88888888-8888-4888-8888-888888888881',
          inspector_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
          inspector_name: 'Priya Inspector',
          decision: 'REWORK_REQUIRED',
          comments: 'Edge compaction photo is blurry near north kerb.',
          rework_reasons: ['Retake surface edge compaction photo in daylight'],
          evidence_ids: [],
          decided_at: '2026-12-09T10:00:00Z',
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'EVIDENCE_PENDING',
      active_submission_id: '88888888-8888-4888-8888-888888888882',
      submissions: [
        {
          submission_id: '88888888-8888-4888-8888-888888888881',
          submission_number: 1,
          status: 'SUPERSEDED',
          supersedes_submission_id: null,
          submitted_by: ENGINEER_ID,
          submitted_at: '2026-12-09T09:00:00Z',
          evidence_items: [],
          human_decision: null,
        },
      ],
    })
    const uploadSpy = vi.spyOn(workPackageApi, 'uploadEvidence')

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/work-packages/${WP_ID}?tab=evidence`]}>
          <DraftNavigationGuardProvider>
            <Routes>
              <Route
                path="/projects/:projectId/work-packages/:workPackageId"
                element={<WorkPackageWorkspacePage />}
              />
              <Route
                path="/projects/:projectId/coordination"
                element={<h1>Coordination Destination</h1>}
              />
            </Routes>
          </DraftNavigationGuardProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    // P1-A: All 5 workspace tabs render in a wrapping tablist (no horizontal clipping)
    const tablist = await screen.findByRole('tablist', { name: 'Work package sections' })
    expect(tablist.className).toContain('flex-wrap')
    for (const label of ['Overview', 'Planning', 'Evidence', 'Inspection', 'History']) {
      expect(within(tablist).getByRole('tab', { name: label })).toBeInTheDocument()
    }

    // P1-C: After Reopen for Rework (status=EVIDENCE_PENDING, supersedes Submission #1), rework feedback stays visible
    expect(
      await screen.findByText(/Corrections requested for Submission #1/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Retake surface edge compaction photo in daylight/i)).toBeInTheDocument()
    expect(screen.getByText(/Edge compaction photo is blurry near north kerb\./i)).toBeInTheDocument()
    expect(screen.getByText(/Submission #2 \(resubmission replacing Submission #1\)/i)).toBeInTheDocument()

    // Switch composer to Upload Existing Photo & test client-side MIME rejection without server call
    await user.click(screen.getByRole('button', { name: 'Upload Existing Photo' }))
    const fileInput = screen.getByLabelText(/Select JPEG or PNG photo for Completed Road Surface/i) as HTMLInputElement
    const invalidPdf = new File(['%PDF-1.4'], 'bad.pdf', { type: 'application/pdf' })
    fireEvent.change(fileInput, { target: { files: [invalidPdf] } })
    expect(
      await screen.findByText(/Unsupported file \(bad\.pdf\)\. Only JPEG \(\.jpg, \.jpeg\) and PNG \(\.png\) photographs are accepted\./i),
    ).toBeInTheDocument()
    expect(uploadSpy).not.toHaveBeenCalled()

    // Select a valid JPEG draft -> should stage draft and dismiss unsupported error
    const validPhoto = new File(['jpeg-bytes'], 'road-repair.jpg', { type: 'image/jpeg' })
    fireEvent.change(fileInput, { target: { files: [validPhoto] } })
    expect(await screen.findByText('road-repair.jpg')).toBeInTheDocument()
    expect(screen.queryByText(/Unsupported file \(bad\.pdf\)/i)).not.toBeInTheDocument()

    // P1-B: Switching tabs while dirty prompts confirmation & preserves draft when staying
    await user.click(within(tablist).getByRole('tab', { name: 'Overview' }))
    const stayDialog = screen.getByRole('dialog', {
      name: /Unsaved photo drafts will be discarded/i,
      hidden: true,
    })
    expect(within(stayDialog).getByText(/You have photos selected that haven't been uploaded yet/i)).toBeInTheDocument()
    await user.click(within(stayDialog).getByRole('button', { name: 'Stay on Evidence' }))
    expect(screen.getByText('road-repair.jpg')).toBeInTheDocument()

    // P1-B: Navigating via link while dirty prompts confirmation and discards draft when confirmed
    await user.click(screen.getByRole('link', { name: /Back to Work & Schedule/i }))
    const leaveDialog = screen.getByRole('dialog', {
      name: /Unsaved photo drafts will be discarded/i,
      hidden: true,
    })
    await user.click(within(leaveDialog).getByRole('button', { name: 'Discard Drafts and Leave' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Coordination Destination' })).toBeInTheDocument()
  })

  it('P1-C: FieldEngineerWorkspace renders real inspector rework reasons on My Tasks', async () => {
    const qc = createQueryClient()
    const reworkWp = makeWorkPackage({ status: 'REWORK_REQUIRED', title: 'WP-REWORK-REAL' })
    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [reworkWp],
      total: 1,
      limit: 200,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'REWORK_REQUIRED',
      latest_decision: {
        id: 'dec-1',
        work_package_id: WP_ID,
        submission_id: 'sub-1',
        inspector_id: 'insp-1',
        inspector_name: 'Rao QI',
        decision: 'REWORK_REQUIRED',
        comments: 'Include trench depth gauge marker.',
        rework_reasons: ['Barricade signage missing from east flank'],
        evidence_ids: [],
        decided_at: '2026-12-09T11:00:00Z',
      },
      decisions: [],
    })

    const proj = {
      id: PROJECT_ID,
      name: 'P1 Demo Corridor',
      description: null,
      status: 'ACTIVE' as const,
      zone_mode: 'DYNAMIC' as const,
      created_by: ENGINEER_ID,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
      my_role_code: 'FIELD_ENGINEER' as const,
      my_contractor_id: CONTRACTOR_ID,
      my_permissions: ['project:read', 'work_package:read'],
      active_contractor_count: 1,
      active_member_count: 4,
    }

    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <MemoryRouter>
            <FieldEngineerWorkspace
              workspaceState={{
                kind: 'PROJECT_WORKSPACE',
                projects: [proj],
                scopeMode: 'SINGLE_PROJECT',
                activeProject: proj,
                activeProjectsInScope: [proj],
                activeRole: 'FIELD_ENGINEER',
                hasDistinctRoles: false,
                supportsAllProjectsQueue: true,
                requestedProjectUnavailable: false,
              }}
              onSelectProjectContext={vi.fn()}
            />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    )

    expect(
      await screen.findByText(/Inspector correction \(Rao QI\): Barricade signage missing from east flank/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/Remarks: Include trench depth gauge marker\./i)).toBeInTheDocument()
  })

  it('P1-D: reconciles compatibility pair count (5 unconfigured), surfaces Guided Setup, reorders Team & Standards nav, and explains contractor prerequisite in MembershipsPage', async () => {
    const summary = computeCompatibilityPairSummary(
      [
        {
          id: ACT_1_ID,
          code: 'ROAD_CUTTING',
          name: 'Road Cutting',
          description: null,
          scope: 'GLOBAL',
          project_id: null,
          is_active: true,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
        {
          id: ACT_2_ID,
          code: 'UNDERGROUND_CABLE_INSTALLATION',
          name: 'Underground Cable Installation',
          description: null,
          scope: 'GLOBAL',
          project_id: null,
          is_active: true,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
        {
          id: ACT_3_ID,
          code: 'ROAD_RESTORATION',
          name: 'Road Restoration',
          description: null,
          scope: 'GLOBAL',
          project_id: null,
          is_active: true,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
      ],
      [
        {
          id: 'rule-1',
          project_id: PROJECT_ID,
          activity_a_id: ACT_1_ID,
          activity_a_code: 'ROAD_CUTTING',
          activity_a_name: 'Road Cutting',
          activity_b_id: ACT_2_ID,
          activity_b_code: 'UNDERGROUND_CABLE_INSTALLATION',
          activity_b_name: 'Underground Cable Installation',
          rule: 'INCOMPATIBLE',
          reason: 'Conflict',
          updated_by: ENGINEER_ID,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
      ],
    )
    expect(summary.totalPairs).toBe(6)
    expect(summary.totalUnconfigured).toBe(5)
    expect(summary.crossUnconfigured).toBe(2)
    expect(summary.selfUnconfigured).toBe(3)

    const qc = createQueryClient()
    const paProject = makeProject({
      my_role_code: 'PROJECT_ADMINISTRATOR',
      my_contractor_id: null,
      my_permissions: [
        'project:read',
        'project:manage',
        'contractor:read',
        'contractor:manage',
        'membership:read',
        'membership:manage',
        'work_zone:read',
        'work_package:read',
      ],
      active_contractor_count: 0,
      active_member_count: 1,
    })

    vi.spyOn(projectApi, 'get').mockResolvedValue(paProject)
    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [] })
    vi.spyOn(activityApi, 'listActivities').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({ items: [], total: 0 })

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ProjectSubNav project={paProject} activeSection="team" />
          <ProjectAdministratorWorkspace
            workspaceState={{
              kind: 'PROJECT_WORKSPACE',
              projects: [paProject],
              scopeMode: 'SINGLE_PROJECT',
              activeProject: paProject,
              activeProjectsInScope: [paProject],
              activeRole: 'PROJECT_ADMINISTRATOR',
              hasDistinctRoles: false,
              supportsAllProjectsQueue: false,
              requestedProjectUnavailable: false,
            }}
            onSelectProjectContext={vi.fn()}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    // Sub-nav renders Contractors before Team Members
    const teamNav = screen.getByRole('navigation', { name: 'Team and standards sub-views' })
    const links = within(teamNav).getAllByRole('link')
    expect(links.map((l) => l.textContent?.trim())).toEqual([
      'Contractors',
      'Team Members',
      'Activity Rules',
      'Evidence Checklists',
    ])

    // Empty project shows Project Setup Guide with Register Contractors as primary recommended CTA
    expect(
      await screen.findByRole('heading', { name: /Prepare this project before scheduling work/i }),
    ).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Register Contractors/i }).length).toBeGreaterThanOrEqual(1)

    cleanup()

    // MembershipsPage shows contractor prerequisite notice when no contractors exist
    const user = userEvent.setup()
    vi.spyOn(membershipApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 200, offset: 0 })
    vi.spyOn(membershipApi, 'listAssignableUsers').mockResolvedValue([])
    vi.spyOn(membershipApi, 'listAssignableContractors').mockResolvedValue([])

    render(
      <QueryClientProvider client={createQueryClient()}>
        <ToastProvider>
          <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/members`]}>
            <Routes>
              <Route path="/projects/:projectId/members" element={<MembershipsPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    )

    await screen.findByRole('heading', { level: 2, name: /Assign Membership/i })
    const roleSelect = document.getElementById('assign-role') as HTMLSelectElement
    await user.selectOptions(roleSelect, 'CONTRACTOR_SUPERVISOR')
    expect(await screen.findByText(/Register a contractor first/i)).toBeInTheDocument()
  })

  it('P1-E: hides unauthorized compatibility admin link from ConflictResultCard and hides AI re-screen instructions on ACCEPTED or non-permitted roles', async () => {
    render(
      <MemoryRouter>
        <ConflictResultCard
          preview={{
            response: {
              outcome: 'BLOCKED',
              reason_code: 'ACTIVITY_RULE_UNCONFIGURED',
              is_advisory: true,
              conflicts: [],
            },
            title: 'Test Request',
            workZoneId: ZONE_ID,
            workZoneName: 'Zone A',
            activityCode: 'ROAD_CUTTING',
            activityName: 'Road Cutting',
            plannedStartAt: '2026-12-10T03:30:00Z',
            plannedEndAt: '2026-12-10T11:30:00Z',
          }}
          availableZoneIds={new Set([ZONE_ID])}
          authorizedPackageIds={new Set()}
          onInspectPackage={vi.fn()}
          onDismiss={vi.fn()}
          compatibilityAdminPath={null}
        />
      </MemoryRouter>,
    )

    expect(screen.queryByRole('link', { name: /Configure compatibility rules/i })).not.toBeInTheDocument()
    expect(
      screen.getByText(/ask your Project Administrator to configure the compatibility rule/i),
    ).toBeInTheDocument()

    cleanup()

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'Advisory only.',
      evidence_id: 'ev-1',
      work_package_id: WP_ID,
      ai_inspection_enabled: true,
      active_provider_id: 'google_gemini',
      active_model_name: 'gemini-decision-2',
      criterion_catalog_supported: true,
      activity_code: 'ROAD_RESTORATION',
      requirement_code: 'COMPLETED_SURFACE',
      criteria_specs: [],
      latest_finding: {
        id: 'find-1',
        evidence_id: 'ev-1',
        provider_id: 'google_gemini',
        model_name: 'gemini-decision-2',
        model_version: null,
        preprocessing_version: 'v1',
        prompt_version: 'gemini-decision-prompt-v2',
        policy_version: '2026-12-v2',
        evidence_sha256: 'a'.repeat(64),
        request_id: null,
        latency_ms: 420,
        usage: null,
        status: 'COMPLETED',
        evaluation_sequence: 1,
        error_code: null,
        error_message: null,
        criterion_findings: [],
        started_at: '2026-12-10T10:00:00Z',
        created_at: '2026-12-10T10:00:00Z',
        completed_at: '2026-12-10T10:00:02Z',
        is_advisory: true,
      },
      findings: [],
    })

    render(
      <QueryClientProvider client={createQueryClient()}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          workPackageStatus="ACCEPTED"
          evidence={{
            id: 'ev-1',
            submission_id: 'sub-1',
            work_package_id: WP_ID,
            requirement_id: REQ_1_ID,
            object_key: 'k',
            original_filename: 'surface.jpg',
            content_type: 'image/jpeg',
            size_bytes: 1024,
            sha256: 'a'.repeat(64),
            width: 800,
            height: 600,
            uploaded_by: ENGINEER_ID,
            uploaded_at: '2026-12-10T09:00:00Z',
            status: 'STORED',
          }}
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText(/Google Gemini Decision 2 \(gemini-decision-2\)/i)).toBeInTheDocument()
    expect(screen.queryByText(/click Run AI Screening to re-screen/i)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Run AI Screening/i })).not.toBeInTheDocument()
  })

  it('P1-F: places toast container at top-right (non-occluding) and collapses MapLegendOverlay in drawing mode', async () => {
    const user = userEvent.setup()

    function ToastDemo() {
      const { pushToast } = useToast()
      return (
        <button type="button" onClick={() => pushToast({ tone: 'info', title: 'Saved' })}>
          Trigger Toast
        </button>
      )
    }

    render(
      <ToastProvider>
        <ToastDemo />
      </ToastProvider>,
    )

    const region = screen.getByRole('region', { name: 'Notifications' })
    expect(region.className).toContain('top-16')
    expect(region.className).toContain('sm:top-4')
    expect(region.className).not.toContain('bottom-4')
    await user.click(screen.getByRole('button', { name: 'Trigger Toast' }))
    expect(screen.getByText('Saved')).toBeInTheDocument()

    cleanup()

    render(
      <MapLegendOverlay
        layerVisibility={DEFAULT_LAYER_VISIBILITY}
        showBlockedOverlay={false}
        basemapVisible={false}
        isDrawingMode
      />,
    )

    const legendBtn = screen.getByRole('button', { name: /Legend/i })
    expect(legendBtn).toHaveAttribute('aria-expanded', 'false')
  })
})
