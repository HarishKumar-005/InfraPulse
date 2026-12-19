import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { authApi } from '../../services/authApi'
import { dependencyApi } from '../../services/dependencyApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import { ApiError } from '../../services/apiClient'
import type { RoleCode } from '../../types/domain'
import type { ProjectDetailResponse } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import { AuthProvider } from '../auth/AuthContext'
import { DependencyReadinessPanel } from './DependencyReadinessPanel'
import { HumanInspectionPanel } from './HumanInspectionPanel'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: () => <div data-testid="heuristic-mock-map">Mock Map</div>,
}))

vi.mock('../../components/maps/EvidenceLocationMap', () => ({
  EvidenceLocationMap: () => <div data-testid="heuristic-mock-evidence-map">Mock Location Map</div>,
}))

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '77777777-7777-4777-8777-777777777701'
const WP_NEXT_ID = '77777777-7777-4777-8777-777777777702'
const ZONE_ID = '22222222-2222-4222-8222-222222222201'
const CONTRACTOR_ID = '55555555-5555-4555-8555-555555555501'

const SAMPLE_USER = {
  id: '99999999-9999-4999-8999-999999999901',
  email: 'tester@infrapulse.example.com',
  display_name: 'Arjun Tester',
  is_active: true,
  is_platform_admin: false,
  platform_roles: [],
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}

function makeProject(roleCode: RoleCode): ProjectDetailResponse {
  return {
    id: PROJECT_ID,
    name: 'Corridor Package H-01',
    description: 'Heuristic test corridor',
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    created_by: SAMPLE_USER.id,
    my_role_code: roleCode,
    my_contractor_id:
      roleCode === 'CONTRACTOR_SUPERVISOR' || roleCode === 'FIELD_ENGINEER' ? CONTRACTOR_ID : null,
    my_permissions:
      roleCode === 'PROJECT_ADMINISTRATOR'
        ? [
            'project:read',
            'project:manage',
            'work_zone:read',
            'work_zone:manage',
            'work_package:read',
            'dependency:manage',
          ]
        : ['project:read', 'work_zone:read', 'work_package:read'],
    active_contractor_count: 1,
    active_member_count: 3,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
  }
}

function makeWorkPackage(overrides: Partial<WorkPackageRead> = {}): WorkPackageRead {
  return {
    id: WP_ID,
    project_id: PROJECT_ID,
    contractor_id: CONTRACTOR_ID,
    contractor_name: 'Apex Civil Works',
    work_zone_id: ZONE_ID,
    work_zone_name: 'Sector 01 Junction',
    activity_type_id: '33333333-3333-4333-8333-333333333301',
    activity_code: 'ROAD_RESTORATION',
    activity_name: 'Road Restoration',
    assigned_engineer_id: null,
    assigned_engineer_name: null,
    title: 'WP-H01-RESTORE',
    description: 'Asphalt reinstatement with edge seal',
    status: 'UNDER_INSPECTION',
    planned_start_at: '2026-12-07T04:00:00Z',
    planned_end_at: '2026-12-07T09:00:00Z',
    created_by: SAMPLE_USER.id,
    created_at: '2026-12-02T10:00:00Z',
    updated_at: '2026-12-02T10:00:00Z',
    ...overrides,
  }
}

async function signInAtRoute(
  user: ReturnType<typeof userEvent.setup>,
  initialEntry: string | { pathname: string; search?: string; state?: unknown },
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-heuristic-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: SAMPLE_USER,
  })
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  const view = render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialEntry]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
  await user.type(await screen.findByLabelText(/email address/i), SAMPLE_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'Password123456')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
  return view
}

describe('Comprehensive Heuristic UX Regression Suite', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('UX-005: DependencyReadinessPanel reflects lifecycle state accurately for UNDER_INSPECTION', async () => {
    vi.spyOn(dependencyApi, 'getDependencies').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      readiness: {
        work_package_id: WP_ID,
        status: 'UNDER_INSPECTION',
        is_ready: false,
        has_confirmed_reservation: true,
        total_predecessors: 1,
        accepted_predecessor_count: 1,
        accepted_predecessors: 1,
        blocking_predecessors: [],
      } as never,
      predecessors: [],
      successors: [],
    })
    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: WP_ID,
      work_package_status: 'UNDER_INSPECTION',
      reservation_status: 'CONFIRMED',
      is_ready: false,
      has_confirmed_reservation: true,
      predecessor_count: 1,
      accepted_predecessor_count: 1,
      blocking_predecessors: [],
      calculated_status: 'UNDER_INSPECTION',
      is_status_consistent: true,
      inconsistency_reason: null,
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <DependencyReadinessPanel
          projectId={PROJECT_ID}
          selectedWorkPackage={makeWorkPackage({ status: 'UNDER_INSPECTION' })}
          allWorkPackages={[]}
          canManageDependencies={false}
          onSelectWorkPackage={vi.fn()}
        />
      </QueryClientProvider>,
    )

    expect(await screen.findAllByText(/^Awaiting inspection$/i)).toHaveLength(2)
    expect(screen.queryByText(/Waiting for mandatory prerequisites/i)).not.toBeInTheDocument()
  })

  it('UX-011, UX-022 & UX-029: HumanInspectionPanel renders checklist photo guide, omits duplicate map button, and offers Next pending inspection', async () => {
    const user = userEvent.setup()
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
        this.setAttribute('open', 'true')
      }
    }
    if (!HTMLDialogElement.prototype.close) {
      HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
        this.removeAttribute('open')
      }
    }

    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'sub-1',
      active_submission_number: 1,
      active_submission_status: 'SUBMITTED',
      is_snapshot: true,
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          requirement_id: 'req-1',
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          description: 'Show restored wearing course flush with adjacent asphalt.',
          photo_guidance: 'Stand 2 m clear looking obliquely across the patch.',
          scope: 'GLOBAL',
          overrides_global: false,
          is_required: true,
          display_order: 1,
          is_satisfied: true,
          evidence_count: 1,
          evidence_items: [
            {
              id: 'ev-1',
              submission_id: 'sub-1',
              work_package_id: WP_ID,
              requirement_id: 'req-1',
              object_key: 'k',
              original_filename: 'patch.jpg',
              content_type: 'image/jpeg',
              size_bytes: 1024,
              sha256: 'a'.repeat(64),
              width: 1200,
              height: 900,
              uploaded_by: SAMPLE_USER.id,
              uploaded_at: '2026-12-07T08:00:00Z',
              status: 'STORED',
              location: null,
              geofence: null,
            },
          ],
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
          submitted_by: SAMPLE_USER.id,
          submitted_at: '2026-12-07T08:00:00Z',
          human_decision: null,
          evidence_items: [
            {
              id: 'ev-1',
              submission_id: 'sub-1',
              work_package_id: WP_ID,
              requirement_id: 'req-1',
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
              object_key: 'k',
              original_filename: 'patch.jpg',
              content_type: 'image/jpeg',
              size_bytes: 1024,
              sha256: 'a'.repeat(64),
              width: 1200,
              height: 900,
              uploaded_by: SAMPLE_USER.id,
              uploaded_at: '2026-12-07T08:00:00Z',
              status: 'STORED',
              location: null,
              geofence: null,
            },
          ],
        },
      ],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )
    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'AI ADVISORY',
      ai_inspection_enabled: false,
      activity_code: 'ROAD_RESTORATION',
      requirement_code: 'COMPLETED_SURFACE',
      criterion_catalog_supported: true,
      criteria_specs: [],
      evidence_id: 'ev-1',
      work_package_id: WP_ID,
      latest_finding: null,
      findings: [],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })
    vi.spyOn(workPackageApi, 'recordInspectionDecision').mockResolvedValue({
      work_package_id: WP_ID,
      previous_status: 'UNDER_INSPECTION',
      status: 'ACCEPTED',
      transitioned_at: '2026-12-07T09:00:00Z',
      mutation_status: 'DECISION_RECORDED',
      human_decision: {
        id: 'dec-1',
        work_package_id: WP_ID,
        submission_id: 'sub-1',
        inspector_id: SAMPLE_USER.id,
        inspector_name: SAMPLE_USER.display_name,
        decision: 'ACCEPTED',
        comments: null,
        rework_reasons: [],
        evidence_ids: ['ev-1'],
        decided_at: '2026-12-07T09:00:00Z',
      },
      downstream_readiness_updated: [],
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [makeWorkPackage({ id: WP_NEXT_ID, title: 'WP-NEXT-QUEUE-02' })],
      total: 1,
      limit: 10,
      offset: 0,
    })

    const onOpenNext = vi.fn()
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={makeWorkPackage({ status: 'UNDER_INSPECTION' })}
          onOpenWorkPackage={onOpenNext}
        />
      </QueryClientProvider>,
    )

    expect(
      await screen.findByText(/Stand 2 m clear looking obliquely across the patch\./i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Show restored wearing course flush with adjacent asphalt\./i),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /View on zone map/i })).not.toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: /Accept completed work/i }))
    await user.click(screen.getByRole('button', { name: /Record inspection decision/i }))
    await user.click(screen.getByRole('button', { name: /^Confirm Decision$/i }))

    const nextBtn = await screen.findByRole('button', {
      name: /Next pending inspection: WP-NEXT-QUEUE-02/i,
    })
    await user.click(nextBtn)
    expect(onOpenNext).toHaveBeenCalledWith(WP_NEXT_ID)
  })

  it('UX-012, UX-017, UX-022 & UX-029: WorkPackageWorkspacePage supports Arrow/Home/End tabs, Assign engineer, context back link, and clean Overview', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('CONTRACTOR_SUPERVISOR'))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockResolvedValue(
      makeWorkPackage({ status: 'RESERVED' }),
    )
    vi.spyOn(dependencyApi, 'getDependencies').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      readiness: {
        work_package_id: WP_ID,
        status: 'RESERVED',
        is_ready: false,
        has_confirmed_reservation: true,
        total_predecessors: 0,
        accepted_predecessors: 0,
        blocking_predecessors: [],
      },
      predecessors: [],
      successors: [],
    })
    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: WP_ID,
      work_package_status: 'RESERVED',
      reservation_status: 'CONFIRMED',
      is_ready: false,
      has_confirmed_reservation: true,
      predecessor_count: 0,
      accepted_predecessor_count: 0,
      blocking_predecessors: [],
      calculated_status: 'RESERVED',
      is_status_consistent: true,
      inconsistency_reason: null,
    })
    vi.spyOn(dependencyApi, 'getImpactGraph').mockResolvedValue({
      root_work_package_id: WP_ID,
      nodes: [],
      edges: [],
      summary: { ancestor_count: 0, descendant_count: 0 },
    })
    vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({
      items: [
        {
          user_id: 'fe-1',
          display_name: 'Arjun Field',
          email: 'arjun@example.com',
          contractor_id: CONTRACTOR_ID,
          contractor_name: 'Apex Civil Works',
        },
      ],
    })

    await signInAtRoute(user, {
      pathname: `/projects/${PROJECT_ID}/work-packages/${WP_ID}`,
      search: '?tab=overview',
      state: { returnTo: '/', returnLabel: 'Back to Schedule & Requests' },
    })

    const backLink = await screen.findByRole('link', { name: /Back to Schedule & Requests/i })
    expect(backLink).toHaveAttribute('href', '/')
    expect(screen.getByRole('button', { name: /^Assign engineer$/i })).toBeInTheDocument()

    // Duplicate Overview tab-jump buttons are removed (UX-029)
    expect(screen.queryByRole('button', { name: /^Open Evidence$/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Open Planning$/i })).not.toBeInTheDocument()

    // WAI-ARIA roving tabindex + Arrow/Home/End keyboard navigation (UX-017)
    const overviewTab = screen.getByRole('tab', { name: 'Overview' })
    const planningTab = screen.getByRole('tab', { name: 'Planning' })
    const historyTab = screen.getByRole('tab', { name: 'History' })
    expect(overviewTab).toHaveAttribute('tabindex', '0')
    expect(planningTab).toHaveAttribute('tabindex', '-1')

    overviewTab.focus()
    fireEvent.keyDown(overviewTab, { key: 'ArrowRight' })
    expect(planningTab).toHaveFocus()
    expect(planningTab).toHaveAttribute('aria-selected', 'true')

    fireEvent.keyDown(planningTab, { key: 'End' })
    expect(historyTab).toHaveFocus()
    fireEvent.keyDown(historyTab, { key: 'Home' })
    expect(overviewTab).toHaveFocus()
  })

  it('UX-016, UX-018 & UX-019: verifies Login heading order & invitation link, Profile single Sign out & error association, and non-admin View Work Zones + Retry', async () => {
    const user = userEvent.setup()

    // 1. LoginPage heading order (UX-016)
    const qcLogin = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const loginView = render(
      <QueryClientProvider client={qcLogin}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/login']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
    const headings = loginView.container.querySelectorAll('h1, h2')
    expect(headings.length).toBe(1)
    expect(headings[0].tagName).toBe('H1')
    expect(screen.getByRole('link', { name: /accept an invitation/i })).toHaveAttribute(
      'href',
      '/invitations/accept',
    )
    cleanup()

    // 2. ProfilePage single Sign out & aria-describedby (UX-018)
    await signInAtRoute(user, '/profile')
    await screen.findByRole('heading', { name: 'Operator Profile' })
    // Only AppShell's single Sign out button renders on ProfilePage
    expect(screen.getAllByRole('button', { name: /sign out/i })).toHaveLength(1)
    expect(screen.getByText(/Technical account details/i)).toBeInTheDocument()

    const nameInput = screen.getByLabelText(/Display name/i)
    await user.clear(nameInput)
    await user.click(screen.getByRole('button', { name: /Save profile/i }))
    await waitFor(() => {
      expect(nameInput).toHaveAttribute('aria-invalid', 'true')
      expect(nameInput).toHaveAttribute('aria-describedby', 'profile-display-name-error')
    })
    cleanup()
    vi.restoreAllMocks()

    // 3. MapOverviewPage role-aware label + Retry (UX-019)
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [
        {
          id: PROJECT_ID,
          name: 'Corridor Package H-01',
          description: null,
          status: 'ACTIVE',
          zone_mode: 'DYNAMIC',
          my_role_code: 'FIELD_ENGINEER',
          active_contractor_count: 1,
          created_at: '2026-12-01T10:00:00Z',
          updated_at: '2026-12-01T10:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    const zoneSpy = vi
      .spyOn(workZoneApi, 'list')
      .mockRejectedValueOnce(new ApiError(503, 'TEMP_FAIL', 'Temporary zone failure'))
      .mockResolvedValueOnce({ type: 'FeatureCollection', features: [] })

    await signInAtRoute(user, '/work-zone-map')
    expect(await screen.findByRole('link', { name: /View Work Zones/i })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Manage Work Zones/i })).not.toBeInTheDocument()

    const retryBtn = await screen.findByRole('button', { name: /^Retry$/i })
    await user.click(retryBtn)
    await waitFor(() => expect(zoneSpy).toHaveBeenCalledTimes(2))
  })
})
