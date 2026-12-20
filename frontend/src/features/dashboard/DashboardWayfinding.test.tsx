import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { activityApi } from '../../services/activityApi'
import { authApi } from '../../services/authApi'
import { platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { RoleCode } from '../../types/domain'
import type { ProjectSummary } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import { AuthProvider } from '../auth/AuthContext'
import {
  formatElapsedDuration,
  formatRefreshedTime,
  getAttentionOwnership,
  isActiveUnassignedPackage,
  isScheduledToday,
  isWorkPackageOverdue,
} from './workspaceContext'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({
    zones,
    focusZoneId,
  }: {
    zones: unknown[]
    focusZoneId?: string | null
  }) => (
    <div
      data-testid="mock-wayfinding-map"
      data-zone-count={zones.length}
      data-focus-zone-id={focusZoneId ?? ''}
    >
      Mock Wayfinding Map
    </div>
  ),
}))

const PROJ_A_ID = '11111111-1111-4111-8111-111111111111'
const PROJ_B_ID = '11111111-1111-4111-8111-111111111112'
const ZONE_A_ID = '22222222-2222-4222-8222-222222222201'
const ZONE_B_ID = '22222222-2222-4222-8222-222222222202'
const USER_ID = '99999999-9999-4999-8999-999999999901'
const CTR_A_ID = '55555555-5555-4555-8555-555555555501'

function makeProjectSummary(id: string, name: string, role: RoleCode): ProjectSummary {
  return {
    id,
    name,
    description: `${name} description`,
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    my_role_code: role,
    active_contractor_count: 2,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  }
}

function makeWp(overrides: Partial<WorkPackageRead> = {}): WorkPackageRead {
  return {
    id: '77777777-7777-4777-8777-777777777701',
    project_id: PROJ_A_ID,
    contractor_id: CTR_A_ID,
    contractor_name: 'Alpha Civil Works',
    work_zone_id: ZONE_A_ID,
    work_zone_name: 'Zone A — North Arterial',
    zone_code: 'ZA-01',
    assigned_zone_mode: 'DYNAMIC',
    activity_type_id: '33333333-3333-4333-8333-333333333301',
    activity_code: 'ROAD_CUTTING',
    activity_name: 'Road Cutting',
    assigned_engineer_id: USER_ID,
    assigned_engineer_name: 'Demo Field Engineer',
    title: 'North Trench Excavation',
    description: 'Excavate duct corridor',
    status: 'READY_TO_START',
    planned_start_at: '2026-12-20T04:00:00Z',
    planned_end_at: '2026-12-20T12:00:00Z',
    created_by: USER_ID,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-18T10:00:00Z',
    ...overrides,
  }
}

function LocationProbe() {
  const loc = useLocation()
  return (
    <output data-testid="location-probe">
      {loc.pathname}
      {loc.search}
    </output>
  )
}

async function signIn(
  user: ReturnType<typeof userEvent.setup>,
  options: { isPlatformAdmin?: boolean; route?: string } = {},
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-wayfinding-test',
    token_type: 'bearer',
    expires_in: 3600,
    user: {
      id: USER_ID,
      email: 'operator@infrapulse.example.com',
      display_name: 'Wayfinding Operator',
      is_active: true,
      is_platform_admin: options.isPlatformAdmin ?? false,
      platform_roles: options.isPlatformAdmin ? ['PLATFORM_ADMINISTRATOR'] : [],
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
  })

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[options.route ?? '/']}>
            <LocationProbe />
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  )

  await user.type(await screen.findByLabelText(/email address/i), 'operator@infrapulse.example.com')
  await user.type(screen.getByLabelText(/^password/i), 'InfraPulse#2026')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
}

describe('Dashboard & Wayfinding Utilities', () => {
  it('computes IST today overlap, overdue flags, elapsed wait duration, refreshed label, and attention ownership honestly', () => {
    const nowMs = new Date('2026-12-20T06:00:00Z').getTime() // 2026-12-20 11:30 IST

    expect(isScheduledToday('2026-12-20T03:00:00Z', '2026-12-20T09:00:00Z', nowMs)).toBe(true)
    expect(isScheduledToday('2026-12-21T03:00:00Z', '2026-12-21T09:00:00Z', nowMs)).toBe(false)

    // 2026-12-19 20:00 UTC is 2026-12-20 01:30 IST -> still overlaps today in Asia/Kolkata!
    expect(isScheduledToday('2026-12-19T19:00:00Z', '2026-12-19T20:00:00Z', nowMs)).toBe(true)

    expect(isWorkPackageOverdue({ status: 'IN_PROGRESS', planned_end_at: '2026-12-19T12:00:00Z' }, nowMs)).toBe(true)
    expect(isWorkPackageOverdue({ status: 'ACCEPTED', planned_end_at: '2026-12-19T12:00:00Z' }, nowMs)).toBe(false)
    expect(isWorkPackageOverdue({ status: 'DRAFT', planned_end_at: '2026-12-19T12:00:00Z' }, nowMs)).toBe(false)
    expect(isWorkPackageOverdue({ status: 'CANCELLED', planned_end_at: '2026-12-19T12:00:00Z' }, nowMs)).toBe(false)

    expect(formatElapsedDuration('2026-12-18T02:00:00Z', nowMs)).toBe('2d 4h')
    expect(formatElapsedDuration('2026-12-20T03:30:00Z', nowMs)).toBe('2h 30m')
    expect(formatElapsedDuration('2026-12-20T05:59:30Z', nowMs)).toBe('less than 1 min')

    expect(formatRefreshedTime(nowMs)).toContain('IST')
    expect(formatRefreshedTime(0)).toBeNull()

    expect(getAttentionOwnership({ status: 'UNDER_INSPECTION', assigned_engineer_id: USER_ID }, 'QUALITY_INSPECTOR').kind).toBe('action')
    expect(getAttentionOwnership({ status: 'UNDER_INSPECTION', assigned_engineer_id: USER_ID }, 'FIELD_ENGINEER').kind).toBe('waiting')
    expect(getAttentionOwnership({ status: 'BLOCKED', assigned_engineer_id: USER_ID }, 'PROJECT_ADMINISTRATOR').kind).toBe('blocked')
    expect(getAttentionOwnership({ status: 'ACCEPTED', assigned_engineer_id: USER_ID }, 'QUALITY_INSPECTOR').kind).toBe('completed')

    expect(isActiveUnassignedPackage({ status: 'READY_TO_START', assigned_engineer_id: null })).toBe(true)
    expect(isActiveUnassignedPackage({ status: 'ACCEPTED', assigned_engineer_id: null })).toBe(false)
    expect(isActiveUnassignedPackage({ status: 'READY_TO_START', assigned_engineer_id: USER_ID })).toBe(false)
  })

  it('renders semantic ordered-list Breadcrumbs with aria-current="page"', () => {
    render(
      <MemoryRouter>
        <Breadcrumbs
          items={[
            { label: 'My Workspace', to: '/' },
            { label: 'Projects', to: '/projects' },
            { label: 'Metro Corridor A' },
          ]}
        />
      </MemoryRouter>,
    )

    const nav = screen.getByRole('navigation', { name: 'Breadcrumb' })
    expect(nav.querySelector('ol')).not.toBeNull()
    expect(within(nav).getAllByRole('listitem')).toHaveLength(3)
    expect(within(nav).getByText('Metro Corridor A')).toHaveAttribute('aria-current', 'page')
  })
})

describe('Role-Based Dashboard Actionability & Deep Links', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('shows Platform Admin operational summary cards, Needs Your Attention items, and setup filtering', async () => {
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
        this.setAttribute('open', 'true')
      }
    }
    const user = userEvent.setup()
    const projNeedsAdmin = {
      id: PROJ_A_ID,
      name: 'Alpha Unstaffed Corridor',
      description: 'Needs initial PA',
      status: 'ACTIVE' as const,
      created_by: USER_ID,
      active_admin_count: 0,
      active_contractor_count: 0,
      active_member_count: 0,
      pending_invitation_count: 0,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    }
    const projHealthy = {
      id: PROJ_B_ID,
      name: 'Beta Staffed Corridor',
      description: 'Running smoothly',
      status: 'ACTIVE' as const,
      created_by: USER_ID,
      active_admin_count: 1,
      active_contractor_count: 2,
      active_member_count: 5,
      pending_invitation_count: 1,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    }
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [projNeedsAdmin, projHealthy],
      total: 2,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(platformApi, 'getProject').mockImplementation(async (pid) => ({
      project: pid === PROJ_A_ID ? projNeedsAdmin : projHealthy,
      project_admins: [],
      invitations: [],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    }))

    await signIn(user, { isPlatformAdmin: true, route: '/platform-admin' })

    const summary = await screen.findByRole('region', { name: 'Platform operational summary' })
    expect(within(summary).getByRole('button', { name: /Total projects/i })).toHaveTextContent('2')
    expect(within(summary).getByRole('button', { name: /Needs administrator/i })).toHaveTextContent('1')
    expect(within(summary).getByRole('button', { name: /Pending invitations/i })).toHaveTextContent('1')

    const attention = screen.getByRole('region', { name: /Needs Your Attention/i })
    expect(within(attention).getByText('Alpha Unstaffed Corridor')).toBeInTheDocument()

    // Click Needs administrator summary card -> filters directory to ONLY Alpha Unstaffed Corridor
    await user.click(within(summary).getByRole('button', { name: /Needs administrator/i }))
    const table = screen.getByRole('table')
    expect(within(table).getByText('Alpha Unstaffed Corridor')).toBeInTheDocument()
    expect(within(table).queryByText('Beta Staffed Corridor')).not.toBeInTheDocument()
  })

  it('links Project Administrator summary cards and conflict exceptions to filtered Coordination URLs', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeProjectSummary(PROJ_A_ID, 'Corridor One', 'PROJECT_ADMINISTRATOR')],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...makeProjectSummary(PROJ_A_ID, 'Corridor One', 'PROJECT_ADMINISTRATOR'),
      created_by: USER_ID,
      my_contractor_id: null,
      my_permissions: [
        'project:read',
        'project:manage',
        'work_package:read',
        'work_zone:read',
        'contractor:read',
        'membership:read',
        'audit:read',
      ],
      active_member_count: 4,
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [
        makeWp({ id: '77777777-7777-4777-8777-777777777710', status: 'BLOCKED', title: 'Blocked Pkg' }),
        makeWp({ id: '77777777-7777-4777-8777-777777777711', status: 'UNDER_INSPECTION', title: 'Inspect Pkg' }),
        makeWp({ id: '77777777-7777-4777-8777-777777777712', status: 'REWORK_REQUIRED', title: 'Rework Pkg' }),
      ],
      total: 3,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          id: ZONE_A_ID,
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.24, 13.06], [80.25, 13.06], [80.25, 13.07], [80.24, 13.06]]]],
          },
          properties: {
            id: ZONE_A_ID,
            project_id: PROJ_A_ID,
            name: 'Conflict Arterial Zone',
            status: 'ACTIVE',
            conflict_status: 'CONFLICT_DETECTED',
            suspension_reason: null,
            created_by: USER_ID,
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        },
      ],
    })
    vi.spyOn(activityApi, 'listActivities').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({ items: [], total: 0 })

    await signIn(user, { route: '/' })

    const strip = await screen.findByRole('region', { name: 'Operational summary' })
    expect(within(strip).getByRole('link', { name: /Blocked/i })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/coordination?tab=packages&status=BLOCKED`,
    )
    expect(within(strip).getByRole('link', { name: /Awaiting inspection/i })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/coordination?tab=packages&status=UNDER_INSPECTION`,
    )
    expect(within(strip).getByRole('link', { name: /Corrections required/i })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/coordination?tab=packages&status=REWORK_REQUIRED`,
    )

    expect(screen.getByRole('link', { name: 'Focus Zone Conflict' })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/coordination?tab=reservations&zoneId=${ZONE_A_ID}`,
    )
    expect(screen.getByText('Blocked by prerequisite')).toBeInTheDocument()
    expect(screen.getByText('Waiting for contractor rework')).toBeInTheDocument()
  })

  it('gives Field Engineer distinct filter card states and Contractor Supervisor unassigned attention actions', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeProjectSummary(PROJ_A_ID, 'Corridor One', 'FIELD_ENGINEER')],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [
        makeWp({
          id: '77777777-7777-4777-8777-777777777721',
          status: 'REWORK_REQUIRED',
          title: 'Rework Trench',
        }),
        makeWp({
          id: '77777777-7777-4777-8777-777777777722',
          status: 'EVIDENCE_PENDING',
          title: 'Photo Upload Trench',
        }),
      ],
      total: 2,
      limit: 200,
      offset: 0,
    })

    await signIn(user, { route: '/' })

    const strip = await screen.findByRole('region', { name: 'Needs your attention' })
    const reworkCard = within(strip).getByRole('button', { name: /Corrections required/i })
    const evidenceCard = within(strip).getByRole('button', { name: /Evidence needed/i })

    await user.click(reworkCard)
    expect(reworkCard).toHaveAttribute('aria-pressed', 'true')
    expect(evidenceCard).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('Rework Trench')).toBeInTheDocument()
    expect(screen.queryByText('Photo Upload Trench')).not.toBeInTheDocument()

    await user.click(evidenceCard)
    expect(reworkCard).toHaveAttribute('aria-pressed', 'false')
    expect(evidenceCard).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByText('Rework Trench')).not.toBeInTheDocument()
    expect(screen.getByText('Photo Upload Trench')).toBeInTheDocument()
  })

  it('hydrates CoordinationPage filters and map focus directly from URL query parameters', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...makeProjectSummary(PROJ_A_ID, 'Corridor One', 'PROJECT_ADMINISTRATOR'),
      created_by: USER_ID,
      my_contractor_id: null,
      my_permissions: ['project:read', 'work_package:read', 'reservation:read', 'work_zone:read'],
      active_member_count: 4,
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          id: ZONE_B_ID,
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.24, 13.06], [80.25, 13.06], [80.25, 13.07], [80.24, 13.06]]]],
          },
          properties: {
            id: ZONE_B_ID,
            project_id: PROJ_A_ID,
            name: 'Zone B Focused',
            status: 'ACTIVE',
            suspension_reason: null,
            created_by: USER_ID,
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        },
      ],
    })
    const listWpSpy = vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listReservations').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    })

    await signIn(user, {
      route: `/projects/${PROJ_A_ID}/coordination?tab=packages&status=BLOCKED&zoneId=${ZONE_B_ID}&due=overdue`,
    })

    await waitFor(() => {
      expect(listWpSpy).toHaveBeenCalledWith(PROJ_A_ID, { status: 'BLOCKED', limit: 200 })
    })
    expect(await screen.findByTestId('mock-wayfinding-map')).toHaveAttribute(
      'data-focus-zone-id',
      ZONE_B_ID,
    )
    expect(screen.getByRole('button', { name: /Filter: Past planned end/i })).toBeInTheDocument()
  })

  it('surfaces Contractor Supervisor unassigned field work and Quality Inspector advisory/overdue cues', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeProjectSummary(PROJ_A_ID, 'Corridor One', 'CONTRACTOR_SUPERVISOR')],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...makeProjectSummary(PROJ_A_ID, 'Corridor One', 'CONTRACTOR_SUPERVISOR'),
      created_by: USER_ID,
      my_contractor_id: CTR_A_ID,
      my_permissions: ['project:read', 'work_package:read', 'work_package:manage', 'reservation:read'],
      active_member_count: 3,
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [
        makeWp({
          id: '77777777-7777-4777-8777-777777777731',
          contractor_id: CTR_A_ID,
          assigned_engineer_id: null,
          assigned_engineer_name: null,
          status: 'READY_TO_START',
          title: 'Unassigned Excavation Package',
        }),
        makeWp({
          id: '77777777-7777-4777-8777-777777777732',
          contractor_id: CTR_A_ID,
          assigned_engineer_id: USER_ID,
          status: 'UNDER_INSPECTION',
          title: 'Inspection Pending Package',
        }),
      ],
      total: 2,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listReservations').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    })

    await signIn(user, { route: '/' })

    const attention = await screen.findByRole('region', { name: /Needs Your Attention/i })
    expect(within(attention).getByText('Unassigned Excavation Package')).toBeInTheDocument()
    expect(within(attention).getByRole('link', { name: 'Assign Field Engineer' })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/work-packages/77777777-7777-4777-8777-777777777731?tab=planning`,
    )

    // Switch to Unassigned filter via summary card -> hides assigned Inspection Pending Package
    const strip = screen.getByRole('region', { name: 'Schedule summary' })
    await user.click(within(strip).getByRole('button', { name: /Unassigned field work/i }))
    expect(screen.queryByRole('link', { name: 'Inspection Pending Package' })).not.toBeInTheDocument()

    cleanup()
    vi.restoreAllMocks()

    // Quality Inspector: advisory notice + Past planned end + waiting duration
    const qiUser = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeProjectSummary(PROJ_A_ID, 'Corridor One', 'QUALITY_INSPECTOR')],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [
        makeWp({
          id: '77777777-7777-4777-8777-777777777741',
          status: 'UNDER_INSPECTION',
          title: 'Overdue Seal Review',
          planned_end_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-18T00:00:00Z',
        }),
      ],
      total: 1,
      limit: 200,
      offset: 0,
    })

    await signIn(qiUser, { route: '/' })

    expect(await screen.findByText(/AI ADVISORY — NON-BINDING:/i)).toBeInTheDocument()
    const qiStrip = screen.getByRole('region', { name: 'Inspection workload' })
    expect(within(qiStrip).getByRole('button', { name: /Past planned end/i })).toHaveTextContent('1')
    expect(screen.getByText(/· Waiting \d/i)).toBeInTheDocument()
    expect(screen.getByText('Needs your review')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /View zone for Overdue Seal Review/i })).toBeInTheDocument()
  })
})
