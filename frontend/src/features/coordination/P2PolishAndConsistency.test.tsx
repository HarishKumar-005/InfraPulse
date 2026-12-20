import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { selectionOutlineStyle } from '../../components/maps/mapStyles'
import { FormattedEmail, Select } from '../../components/ui/Primitives'
import { ToastProvider, useToast } from '../../components/ui/ToastProvider'
import { AuthContext } from '../../hooks/useAuth'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { contractorApi } from '../../services/contractorApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectContractorRead } from '../../types/contractor'
import type { ProjectDetailResponse } from '../../types/project'
import type {
  ReservationRead,
  WorkPackageEvidenceChecklistResponse,
  WorkPackageRead,
} from '../../types/workPackage'
import { ProjectContractorsPage } from '../contractors/ProjectContractorsPage'
import { ProjectAdministratorWorkspace } from '../dashboard/ProjectAdministratorWorkspace'
import { ProjectDetailPage } from '../projects/ProjectDetailPage'
import { WorkZonesPage } from '../work-zones/WorkZonesPage'
import { HumanInspectionPanel } from './HumanInspectionPanel'
import {
  auditActionLabel,
  computeProjectOverviewMetrics,
  evidenceLocationStatusLabel,
  evidenceSubmissionStatusLabel,
  humanizeAuditSummary,
  permissionDeniedMessage,
  pluralize,
  roleLabelOrSystem,
} from './statusHelpers'

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_1_ID = '22222222-2222-4222-8222-222222222221'
const ZONE_1_ID = '33333333-3333-4333-8333-333333333331'
const CONTRACTOR_ID = '44444444-4444-4444-8444-444444444441'

const ADMIN_USER: UserPublic = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'admin@infrapulse.example.com',
  display_name: 'Priya Admin',
  is_active: true,
  is_platform_admin: false,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

const SAMPLE_PROJECT: ProjectDetailResponse = {
  id: PROJECT_ID,
  name: 'Corridor North Upgrade',
  description: 'Subsurface utility and resurfacing coordination',
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  created_by: ADMIN_USER.id,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  my_role_code: 'PROJECT_ADMINISTRATOR',
  my_contractor_id: null,
  my_permissions: [
    'project:manage',
    'work_package:read',
    'reservation:read',
    'work_zone:read',
    'work_zone:manage',
    'contractor:read',
    'contractor:manage',
    'membership:read',
    'audit:read',
  ],
  active_member_count: 5,
  active_contractor_count: 2,
}

function makeWp(overrides: Partial<WorkPackageRead> = {}): WorkPackageRead {
  return {
    id: WP_1_ID,
    project_id: PROJECT_ID,
    title: 'WP-NORTH-001',
    description: 'Excavation section A',
    activity_type_id: 'act-1',
    activity_code: 'ROAD_CUTTING',
    activity_name: 'Road Cutting',
    contractor_id: CONTRACTOR_ID,
    contractor_name: 'Apex Infrastructure Ltd',
    work_zone_id: ZONE_1_ID,
    work_zone_name: 'North Carriageway',
    assigned_zone_mode: 'DYNAMIC',
    zone_code: null,
    assigned_engineer_id: null,
    assigned_engineer_name: null,
    planned_start_at: '2026-12-20T04:00:00Z',
    planned_end_at: '2026-12-20T08:00:00Z',
    status: 'READY_TO_START',
    created_by: ADMIN_USER.id,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  }
}

function makeAuthWrapper(ui: React.ReactNode, initialRoute = `/projects/${PROJECT_ID}`) {
  const qc = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  return render(
    <QueryClientProvider client={qc}>
      <AuthContext.Provider
        value={{
          user: ADMIN_USER,
          accessToken: 'test-token',
          isAuthenticated: true,
          isInitializing: false,
          sessionNotice: null,
          login: vi.fn(),
          establishSession: vi.fn(),
          logout: vi.fn(),
          clearSession: vi.fn(),
          updateUser: vi.fn(),
          clearSessionNotice: vi.fn(),
        }}
      >
        <ToastProvider>
          <MemoryRouter initialEntries={[initialRoute]}>{ui}</MemoryRouter>
        </ToastProvider>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('P2 Polish and Consistency (UX-E2E-012 through UX-E2E-015)', () => {
  it('P2-A: humanizes backend enums, audit actions, pluralization, permission denials, and unknown tokens safely', () => {
    expect(auditActionLabel('USER_CREATED_CLI')).toBe('User account provisioned')
    expect(auditActionLabel('DECISION_RECORDED')).toBe('Inspection decision recorded')
    expect(auditActionLabel('UNKNOWN_CUSTOM_EVENT')).toBe('Unknown Custom Event')

    expect(roleLabelOrSystem('CLI_OPERATOR')).toBe('Platform Operator')
    expect(evidenceSubmissionStatusLabel('UNDER_REVIEW')).toBe('Under review')
    expect(evidenceLocationStatusLabel('SKIPPED')).toBe('Location skipped')
    expect(pluralize(1, 'issue')).toBe('1 issue')
    expect(pluralize(4, 'issue')).toBe('4 issues')
    expect(permissionDeniedMessage('membership:read')).toMatch(
      /view project team memberships/i,
    )

    const humanized = humanizeAuditSummary(
      'USER_CREATED_CLI by CLI_OPERATOR on TRENCH_MARKOUT -> DECISION_RECORDED (11111111-1111-4111-8111-111111111111)',
    )
    expect(humanized).not.toContain('USER_CREATED_CLI')
    expect(humanized).not.toContain('CLI_OPERATOR')
    expect(humanized).not.toContain('TRENCH_MARKOUT')
    expect(humanized).not.toContain('DECISION_RECORDED')
    expect(humanized).not.toContain('11111111-1111-4111-8111-111111111111')
  })

  it('P2-A: renders readable AI issue pluralization, requirement labels, and actor roles in HumanInspectionPanel', async () => {
    const checklist: WorkPackageEvidenceChecklistResponse = {
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      work_package_status: 'UNDER_INSPECTION',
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
          requirement_id: 'req-1',
          code: 'TRENCH_MARKOUT',
          label: 'Trench Markout Photo',
          description: null,
          photo_guidance: null,
          is_required: true,
          display_order: 1,
          is_satisfied: true,
          evidence_count: 1,
          evidence_items: [
            {
              id: 'ev-1',
              project_id: PROJECT_ID,
              work_package_id: WP_1_ID,
              submission_id: 'sub-1',
              requirement_id: 'req-1',
              object_key: 'evidence/markout.jpg',
              status: 'ACTIVE',
              uploaded_by: ADMIN_USER.id,
              original_filename: 'markout.jpg',
              content_type: 'image/jpeg',
              size_bytes: 120000,
              width: 1280,
              height: 720,
              sha256: 'a'.repeat(64),
              uploaded_at: '2026-12-20T05:00:00Z',
              location: null,
              geofence: null,
            } as unknown as WorkPackageEvidenceChecklistResponse['items'][number]['evidence_items'][number],
          ],
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue(checklist)
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      submissions: [
        {
          submission_id: 'sub-1',
          submission_number: 1,
          status: 'SUBMITTED',
          supersedes_submission_id: null,
          submitted_by: ADMIN_USER.id,
          submitted_at: '2026-12-20T05:10:00Z',
          evidence_items: [
            {
              ...checklist.items[0].evidence_items[0],
              requirement_code: 'TRENCH_MARKOUT',
              requirement_label: 'Trench Markout Photo',
              is_required: true,
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [
        {
          entry_id: 'tl-1',
          record_kind: 'AUDIT_EVENT',
          occurred_at: '2026-12-20T05:10:00Z',
          stage_code: 'SUBMITTED',
          title: 'Submitted for inspection',
          description: 'Field engineer submitted evidence package.',
          actor_user_id: ADMIN_USER.id,
          actor_display_name: 'Rohan Field',
          actor_role_code: 'FIELD_ENGINEER',
          submission_id: 'sub-1',
          submission_number: 1,
          supersedes_submission_id: null,
          human_decision_id: null,
          evidence_id: null,
          previous_status: null,
          new_status: 'UNDER_INSPECTION',
          reason: null,
          comments: null,
          audit_event_id: 'aud-1',
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
    })
    vi.spyOn(workPackageApi, 'getWorkPackageAIScreeningSummary').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'Advisory only.',
      work_package_id: WP_1_ID,
      ai_inspection_enabled: true,
      has_pending_runs: false,
      items: [
        {
          evidence_id: 'ev-1',
          submission_id: 'sub-1',
          requirement_id: 'req-1',
          activity_code: 'ROAD_RESTORATION',
          requirement_code: 'TRENCH_MARKOUT',
          criterion_catalog_supported: true,
          has_visual_criteria: true,
          has_non_visual_criteria: false,
          run_count: 1,
          latest_finding: {
            id: 'ai-1',
            evidence_id: 'ev-1',
            evaluation_sequence: 1,
            request_id: null,
            provider_id: 'google_gemini',
            model_name: 'gemini-decision-2',
            model_version: null,
            preprocessing_version: 'v1',
            policy_version: '2026-12-v2',
            prompt_version: 'v2',
            evidence_sha256: 'a'.repeat(64),
            status: 'COMPLETED',
            is_advisory: true,
            criterion_findings: [1, 2, 3, 4].map((idx) => ({
              criterion_id: `c-${idx}`,
              outcome: 'VISIBLE_ISSUE',
              confidence: 0.88,
              outcome_probabilities: null,
              explanation: 'Visible concern',
            })),
            error_code: null,
            error_message: null,
            latency_ms: 420,
            usage: null,
            started_at: '2026-12-20T05:11:00Z',
            completed_at: '2026-12-20T05:11:01Z',
            created_at: '2026-12-20T05:11:00Z',
          },
        },
      ],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(new Blob(['img']))
    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'Advisory only.',
      evidence_id: 'ev-1',
      work_package_id: WP_1_ID,
      activity_code: 'ROAD_RESTORATION',
      requirement_code: 'TRENCH_MARKOUT',
      ai_inspection_enabled: true,
      criterion_catalog_supported: true,
      criteria_specs: [],
      latest_finding: null,
      findings: [],
    })

    makeAuthWrapper(
      <HumanInspectionPanel
        projectId={PROJECT_ID}
        isProjectActive
        myRoleCode="QUALITY_INSPECTOR"
        selectedWorkPackage={makeWp({ status: 'UNDER_INSPECTION' })}
      />,
    )

    expect(await screen.findByText(/1\. Trench Markout Photo · 4 potential issues/i)).toBeInTheDocument()
    expect(screen.getByText(/By Rohan Field · Field Engineer/i)).toBeInTheDocument()
    expect(screen.getByText(/Submission #1 \(Submitted\)/i)).toBeInTheDocument()
    expect(screen.queryByText(/AI: 4 issues/i)).not.toBeInTheDocument()
  })

  it('P2-B: FormattedEmail preserves exact email text while exposing wbr breakpoints, and Select keeps ui-select chevron spacing', () => {
    const email = 'christopher.superintendent@vanguard-infrastructure.example.com'
    const { container } = render(
      <div>
        <FormattedEmail email={email} />
        <Select aria-label="Zone choice">
          <option value="z1">Zone 1</option>
        </Select>
      </div>,
    )
    expect(screen.getByText(email)).toBeInTheDocument()
    expect(container.querySelectorAll('wbr').length).toBeGreaterThanOrEqual(3)
    const select = screen.getByLabelText('Zone choice')
    expect(select).toHaveClass('ui-select', 'pr-9')
  })

  it('P2-C & P2-E: Contractor creation validates blank/invalid inputs inline with focus, preserves input, and omits duplicate error toasts', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT)
    vi.spyOn(contractorApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 })
    vi.spyOn(contractorApi, 'listAvailable').mockResolvedValue([])
    const createSpy = vi.spyOn(contractorApi, 'createAndAssociate').mockResolvedValue({
      association_id: 'assoc-1',
      project_id: PROJECT_ID,
      contractor_id: CONTRACTOR_ID,
      contractor_name: 'Meridian Civil Works',
      contractor_status: 'ACTIVE',
      is_active: true,
      contact_name: 'Ravi Kumar',
      contact_email: 'ravi@meridian.example.com',
      contact_phone: '+91 98400 11223',
      added_by_user_id: ADMIN_USER.id,
      added_by_display_name: ADMIN_USER.display_name,
      created_at: '2026-12-20T04:00:00Z',
      updated_at: '2026-12-20T04:00:00Z',
      deactivated_at: null,
      deactivated_by_user_id: null,
    } satisfies ProjectContractorRead)

    makeAuthWrapper(
      <Routes>
        <Route path="/projects/:projectId/contractors" element={<ProjectContractorsPage />} />
      </Routes>,
      `/projects/${PROJECT_ID}/contractors`,
    )

    const submitBtn = await screen.findByRole('button', { name: /create & associate contractor/i })

    await user.click(submitBtn)
    expect(await screen.findByText(/Contractor organisation name is required\./i)).toBeInTheDocument()
    const nameInput = screen.getByLabelText(/Organisation name/i)
    expect(nameInput).toHaveAttribute('aria-invalid', 'true')
    expect(nameInput).toHaveFocus()
    expect(createSpy).not.toHaveBeenCalled()

    await user.type(nameInput, 'Meridian Civil Works')
    const emailInput = screen.getByLabelText(/Contact email/i)
    const phoneInput = screen.getByLabelText(/Contact phone/i)
    await user.type(emailInput, 'not-an-email')
    await user.type(phoneInput, 'abc')
    await user.click(submitBtn)

    expect(await screen.findByText(/Please fix 2 validation errors/i)).toBeInTheDocument()
    expect(screen.getByText(/Enter a valid contact email address/i)).toBeInTheDocument()
    expect(screen.getByText(/Enter a valid phone number/i)).toBeInTheDocument()
    expect(emailInput).toHaveFocus()
    expect(emailInput).toHaveValue('not-an-email')
    expect(phoneInput).toHaveValue('abc')
    expect(createSpy).not.toHaveBeenCalled()

    await user.clear(emailInput)
    await user.type(emailInput, 'ravi@meridian.example.com')
    await user.clear(phoneInput)
    await user.type(phoneInput, '+91 98400 11223')

    createSpy.mockRejectedValueOnce(new ApiError(409, 'DUPLICATE_CONTRACTOR', 'Contractor already exists.'))
    await user.click(submitBtn)

    expect(await screen.findByText('Contractor already exists.')).toBeInTheDocument()
    expect(document.querySelectorAll('.ui-toast')).toHaveLength(0)

    await user.click(submitBtn)
    await waitFor(() => {
      expect(document.querySelectorAll('.ui-toast')).toHaveLength(1)
    })
  })

  it('P2-D: calculates active completion progress excluding cancelled packages and shows specific archive blockers', async () => {
    const emptyMetrics = computeProjectOverviewMetrics([])
    expect(emptyMetrics.completionPct).toBe(0)
    expect(emptyMetrics.activeDenominator).toBe(0)

    const partialMetrics = computeProjectOverviewMetrics([
      makeWp({ id: 'wp-1', status: 'ACCEPTED' }),
      makeWp({ id: 'wp-2', status: 'IN_PROGRESS' }),
      makeWp({ id: 'wp-3', status: 'CANCELLED' }),
    ])
    expect(partialMetrics.accepted).toBe(1)
    expect(partialMetrics.cancelled).toBe(1)
    expect(partialMetrics.activeDenominator).toBe(2)
    expect(partialMetrics.completionPct).toBe(50)

    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT)
    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [
        makeWp({ id: 'wp-1', title: 'WP-DONE', status: 'ACCEPTED' }),
        makeWp({ id: 'wp-2', title: 'WP-OPEN-NORTH', status: 'IN_PROGRESS' }),
        makeWp({ id: 'wp-3', title: 'WP-VOID', status: 'CANCELLED' }),
      ],
      total: 3,
      limit: 100,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(workPackageApi, 'listAllReservations').mockResolvedValue({
      items: [
        {
          id: 'res-1',
          project_id: PROJECT_ID,
          work_package_id: 'wp-2',
          work_zone_id: ZONE_1_ID,
          work_zone_name: 'North Carriageway',
          activity_type_id: 'act-1',
          activity_code: 'ROAD_CUTTING',
          activity_name: 'Road Cutting',
          start_at: '2026-12-20T04:00:00Z',
          end_at: '2026-12-20T08:00:00Z',
          status: 'CONFIRMED',
          cancellation_reason: null,
          created_by: ADMIN_USER.id,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        } satisfies ReservationRead,
      ],
      total: 1,
      limit: 100,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(activityApi, 'listActivities').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(projectApi, 'archive').mockRejectedValue(
      new ApiError(
        409,
        'PROJECT_HAS_ACTIVE_WORK',
        'Cannot archive project while active work packages or confirmed reservations remain open.',
      ),
    )

    makeAuthWrapper(
      <Routes>
        <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
      </Routes>,
    )

    const progress = await screen.findByRole('progressbar', {
      name: /project work acceptance progress/i,
    })
    expect(progress).toHaveAttribute('aria-valuenow', '50')
    expect(screen.getByText(/1 of 2 active accepted · excludes 1 cancelled/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /archive project/i }))
    const dialog = screen.getByRole('dialog', { name: /Archive Project\?/i, hidden: true })
    expect(within(dialog).getByText('WP-OPEN-NORTH')).toBeInTheDocument()
    expect(within(dialog).getByText(/Active confirmed reservations: 1/i)).toBeInTheDocument()

    await user.click(within(dialog).getByRole('button', { name: /confirm archive/i }))
    expect(
      await screen.findByText(/Open work packages blocking archive \(1\): WP-OPEN-NORTH/i),
    ).toBeInTheDocument()
    expect(document.querySelectorAll('.ui-toast')).toHaveLength(0)
  })

  it('P2-D: renders Accepted work packages progress bar in ProjectAdministratorWorkspace with zero-package empty state', async () => {
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT)
    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [] })
    vi.spyOn(activityApi, 'listActivities').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({ items: [], total: 0 })

    const projectSummary = {
      ...SAMPLE_PROJECT,
      updated_at: '2026-12-01T00:00:00Z',
    }

    makeAuthWrapper(
      <ProjectAdministratorWorkspace
        workspaceState={{
          kind: 'PROJECT_WORKSPACE',
          projects: [projectSummary],
          scopeMode: 'SINGLE_PROJECT',
          activeProject: projectSummary,
          activeProjectsInScope: [projectSummary],
          activeRole: 'PROJECT_ADMINISTRATOR',
          hasDistinctRoles: false,
          supportsAllProjectsQueue: false,
          requestedProjectUnavailable: false,
        }}
        onSelectProjectContext={vi.fn()}
      />,
      '/',
    )

    const bar = await screen.findByRole('progressbar', {
      name: /project work acceptance progress/i,
    })
    expect(bar).toHaveAttribute('aria-valuenow', '0')
    expect(screen.getByText('No work packages yet')).toBeInTheDocument()
  })

  it('P2-E & P2-F: preserves dashed stroke on selected DRAFT zones and replaces misleading browse-only wording in WorkZonesPage', async () => {
    expect(selectionOutlineStyle('DRAFT').dashArray).toBe('8 5')
    expect(selectionOutlineStyle('ACTIVE').dashArray).toBeUndefined()

    function ToastHarness() {
      const { pushToast } = useToast()
      return (
        <button
          type="button"
          onClick={() =>
            pushToast({
              tone: 'info',
              title: 'Saved',
              description: 'VeryLongUnbrokenNotificationDescriptionTokenWithoutSpacesForWrapCheck',
            })
          }
        >
          Trigger toast
        </button>
      )
    }

    const user = userEvent.setup()
    const { container } = render(
      <ToastProvider>
        <ToastHarness />
      </ToastProvider>,
    )
    await user.click(screen.getByRole('button', { name: 'Trigger toast' }))
    const toastRegion = container.querySelector('[aria-label="Notifications"]')
    expect(toastRegion?.className).toContain('top-16')
    expect(screen.getByText(/VeryLongUnbroken/i).parentElement).toHaveClass('[overflow-wrap:break-word]')
    cleanup()

    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT)
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [] })
    vi.spyOn(workZoneApi, 'listStaticZones').mockResolvedValue({
      project_id: PROJECT_ID,
      project_zone_mode: 'DYNAMIC',
      items: [],
      total: 0,
      active_count: 0,
    })

    makeAuthWrapper(
      <Routes>
        <Route path="/projects/:projectId/work-zones" element={<WorkZonesPage />} />
      </Routes>,
      `/projects/${PROJECT_ID}/work-zones`,
    )

    expect(await screen.findByText('Zone mode view:')).toBeInTheDocument()
    expect(screen.queryByText(/Browse registry \(view only\)/i)).not.toBeInTheDocument()
  })
})
