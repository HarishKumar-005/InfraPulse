import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { dependencyApi } from '../../services/dependencyApi'
import { platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { RoleCode } from '../../types/domain'
import type { ProjectSummary } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import type { WorkZoneFeature } from '../../types/workZone'
import { AuthProvider } from '../auth/AuthContext'
import {
  ALL_SAME_ROLE_VALUE,
  resolveWorkspaceContext,
} from './workspaceContext'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({ zones }: { zones: WorkZoneFeature[] }) => (
    <div data-testid="p1-mock-zone-map" data-zone-count={zones.length}>
      Mock Assigned Zone Map
    </div>
  ),
}))

const PROJ_A_ID = '11111111-1111-4111-8111-111111111111'
const PROJ_B_ID = '11111111-1111-4111-8111-111111111112'
const ZONE_A_ID = '22222222-2222-4222-8222-222222222201'
const ZONE_B_ID = '22222222-2222-4222-8222-222222222202'
const USER_ID = '99999999-9999-4999-8999-999999999901'
const CTR_A_ID = '55555555-5555-4555-8555-555555555501'
const CTR_B_ID = '55555555-5555-4555-8555-555555555502'

function makeSummary(
  id: string,
  name: string,
  role: RoleCode,
  status: 'ACTIVE' | 'ARCHIVED' = 'ACTIVE',
): ProjectSummary {
  return {
    id,
    name,
    description: `${name} corridor`,
    status,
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
    work_zone_name: 'Zone A — North Arterial Corridor',
    zone_code: 'ZA-01',
    assigned_zone_mode: 'DYNAMIC',
    activity_type_id: '33333333-3333-4333-8333-333333333301',
    activity_code: 'ROAD_CUTTING',
    activity_name: 'Road Cutting',
    assigned_engineer_id: USER_ID,
    assigned_engineer_name: 'Demo Field Engineer',
    title: 'Trench Excavation — North',
    description: 'Cut asphalt for trunk duct',
    status: 'EVIDENCE_PENDING',
    planned_start_at: '2026-12-07T03:30:00Z',
    planned_end_at: '2026-12-07T07:30:00Z',
    created_by: USER_ID,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-05T10:00:00Z',
    ...overrides,
  }
}

async function signInToRoot(
  user: ReturnType<typeof userEvent.setup>,
  options: { isPlatformAdmin?: boolean; route?: string } = {},
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-p1-test',
    token_type: 'bearer',
    expires_in: 3600,
    user: {
      id: USER_ID,
      email: 'operator@infrapulse.example.com',
      display_name: 'Test Operator',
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
      <AuthProvider>
        <MemoryRouter initialEntries={[options.route ?? '/']}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )

  await user.type(await screen.findByLabelText(/email address/i), 'operator@infrapulse.example.com')
  await user.type(screen.getByLabelText(/^password/i), 'InfraPulse#2026')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
}

describe('P1 Role-Aware Workspace Resolution', () => {
  it('resolves single membership, same-role aggregation, distinct-role isolation, empty memberships, and stale projectId safely', () => {
    // Empty memberships
    expect(resolveWorkspaceContext([])).toEqual({
      kind: 'NO_PROJECTS',
      projects: [],
      requestedProjectUnavailable: false,
    })

    // Single project-role context
    const single = resolveWorkspaceContext([
      makeSummary(PROJ_A_ID, 'Corridor One', 'QUALITY_INSPECTOR'),
    ])
    expect(single.kind).toBe('PROJECT_WORKSPACE')
    if (single.kind === 'PROJECT_WORKSPACE') {
      expect(single.activeRole).toBe('QUALITY_INSPECTOR')
      expect(single.supportsAllProjectsQueue).toBe(false)
      expect(single.hasDistinctRoles).toBe(false)
    }

    // Multiple active projects with same FE role -> ALL_SAME_ROLE default + individual selection
    const multiSame = resolveWorkspaceContext([
      makeSummary(PROJ_A_ID, 'Corridor A', 'FIELD_ENGINEER'),
      makeSummary(PROJ_B_ID, 'Corridor B', 'FIELD_ENGINEER'),
    ])
    expect(multiSame.kind).toBe('PROJECT_WORKSPACE')
    if (multiSame.kind === 'PROJECT_WORKSPACE') {
      expect(multiSame.scopeMode).toBe('ALL_SAME_ROLE')
      expect(multiSame.activeProjectsInScope).toHaveLength(2)
      expect(multiSame.supportsAllProjectsQueue).toBe(true)
    }

    const narrowedSame = resolveWorkspaceContext(
      [
        makeSummary(PROJ_A_ID, 'Corridor A', 'FIELD_ENGINEER'),
        makeSummary(PROJ_B_ID, 'Corridor B', 'FIELD_ENGINEER'),
      ],
      PROJ_B_ID,
    )
    if (narrowedSame.kind === 'PROJECT_WORKSPACE') {
      expect(narrowedSame.scopeMode).toBe('SINGLE_PROJECT')
      expect(narrowedSame.activeProject.id).toBe(PROJ_B_ID)
    }

    // Multiple projects with DIFFERENT roles -> never uses global priority array
    const multiDistinct = resolveWorkspaceContext(
      [
        makeSummary(PROJ_A_ID, 'Corridor A', 'FIELD_ENGINEER'),
        makeSummary(PROJ_B_ID, 'Corridor B', 'PROJECT_ADMINISTRATOR'),
      ],
      PROJ_A_ID,
    )
    if (multiDistinct.kind === 'PROJECT_WORKSPACE') {
      expect(multiDistinct.activeRole).toBe('FIELD_ENGINEER')
      expect(multiDistinct.hasDistinctRoles).toBe(true)
      expect(multiDistinct.supportsAllProjectsQueue).toBe(false)
    }

    const switchedDistinct = resolveWorkspaceContext(
      [
        makeSummary(PROJ_A_ID, 'Corridor A', 'FIELD_ENGINEER'),
        makeSummary(PROJ_B_ID, 'Corridor B', 'PROJECT_ADMINISTRATOR'),
      ],
      PROJ_B_ID,
    )
    if (switchedDistinct.kind === 'PROJECT_WORKSPACE') {
      expect(switchedDistinct.activeRole).toBe('PROJECT_ADMINISTRATOR')
    }

    // Stale/unauthorized projectId falls back safely with flag
    const stale = resolveWorkspaceContext(
      [makeSummary(PROJ_A_ID, 'Corridor A', 'CONTRACTOR_SUPERVISOR')],
      'non-existent-id',
    )
    if (stale.kind === 'PROJECT_WORKSPACE') {
      expect(stale.requestedProjectUnavailable).toBe(true)
      expect(stale.activeProject.id).toBe(PROJ_A_ID)
    }
    expect(ALL_SAME_ROLE_VALUE).toBe('__ALL__')
  })
})

describe('P1 Role-Aware Homepages Integration', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('lands Platform Administrator with zero projects directly on Platform Administration and preserves empty-project state for project users', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 200, offset: 0 })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    })

    await signInToRoot(user, { isPlatformAdmin: true })

    expect(
      await screen.findByRole('heading', { level: 1, name: /^platform administration$/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /\+ Create Project/i })).toBeInTheDocument()
    expect(screen.queryByText(/my assigned work/i)).not.toBeInTheDocument()

    cleanup()
    vi.restoreAllMocks()

    const userNonAdmin = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 200, offset: 0 })
    await signInToRoot(userNonAdmin, { isPlatformAdmin: false })
    expect(
      await screen.findByRole('heading', { level: 1, name: /no active project assignments yet/i }),
    ).toBeInTheDocument()
  })

  it('renders Field Engineer My Tasks queue across roles safely, executes Start Work, and opens lazy zone preview without unauthorized calls', async () => {
    const user = userEvent.setup()
    const projA = makeSummary(PROJ_A_ID, 'Metro Corridor A', 'FIELD_ENGINEER')
    const projB = makeSummary(PROJ_B_ID, 'Drainage Corridor B', 'FIELD_ENGINEER')
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [projA, projB],
      total: 2,
      limit: 200,
      offset: 0,
    })

    let wpReadyStatus: WorkPackageRead['status'] = 'READY_TO_START'
    const wpRework = makeWp({
      id: '77777777-7777-4777-8777-777777777701',
      project_id: PROJ_A_ID,
      title: 'Fix East Curb',
      status: 'REWORK_REQUIRED',
    })
    const wpEvidence = makeWp({
      id: '77777777-7777-4777-8777-777777777702',
      project_id: PROJ_B_ID,
      work_zone_id: ZONE_B_ID,
      work_zone_name: 'Zone B — South',
      title: 'Upload Duct Evidence',
      status: 'EVIDENCE_PENDING',
    })
    const wpReady = makeWp({
      id: '77777777-7777-4777-8777-777777777703',
      project_id: PROJ_A_ID,
      title: 'Excavate Bay 3',
      status: 'READY_TO_START',
    })

    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async (pid) => {
      if (pid === PROJ_A_ID) {
        return {
          items: [{ ...wpReady, status: wpReadyStatus }, wpRework],
          total: 2,
          limit: 200,
          offset: 0,
        }
      }
      return { items: [wpEvidence], total: 1, limit: 200, offset: 0 }
    })

    const startSpy = vi.spyOn(workPackageApi, 'startWorkPackage').mockImplementation(async () => {
      wpReadyStatus = 'IN_PROGRESS'
      return {
        work_package_id: wpReady.id,
        previous_status: 'READY_TO_START',
        status: 'IN_PROGRESS',
        transitioned_at: '2026-12-07T04:00:00Z',
        mutation_status: 'STARTED',
      }
    })
    const zoneGetSpy = vi.spyOn(workZoneApi, 'get').mockResolvedValue({
      type: 'Feature',
      id: ZONE_A_ID,
      geometry: {
        type: 'MultiPolygon',
        coordinates: [[[[80.24, 13.06], [80.25, 13.06], [80.25, 13.07], [80.24, 13.07], [80.24, 13.06]]]],
      },
      properties: {
        id: ZONE_A_ID,
        project_id: PROJ_A_ID,
        name: 'Zone A — North Arterial Corridor',
        status: 'ACTIVE',
        suspension_reason: null,
        created_by: USER_ID,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    })
    const impactSpy = vi.spyOn(dependencyApi, 'getImpactGraph')
    const reservationsSpy = vi.spyOn(workPackageApi, 'listReservations')

    await signInToRoot(user)

    expect(
      await screen.findByRole('heading', { level: 1, name: 'My Tasks' }),
    ).toBeInTheDocument()
    expect(await screen.findByText(/Across 2 active projects/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Review Corrections' })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/work-packages/${wpRework.id}?tab=evidence`,
    )
    expect(screen.getByRole('link', { name: 'Upload Evidence' })).toHaveAttribute(
      'href',
      `/projects/${PROJ_B_ID}/work-packages/${wpEvidence.id}?tab=evidence`,
    )

    // Field Engineer never triggers Request Work, inspector controls, impact-graph, or reservations
    expect(screen.queryByRole('button', { name: /request work/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /record inspection decision/i })).not.toBeInTheDocument()
    expect(impactSpy).not.toHaveBeenCalled()
    expect(reservationsSpy).not.toHaveBeenCalled()
    expect(zoneGetSpy).not.toHaveBeenCalled()

    // Execute Start Work on READY_TO_START item
    await user.click(screen.getByRole('button', { name: /^Start Work$/i }))
    await waitFor(() => expect(startSpy).toHaveBeenCalledWith(PROJ_A_ID, wpReady.id))
    expect(await screen.findByRole('button', { name: /Mark Work Completed/i })).toBeInTheDocument()

    // Open lazy View zone dialog
    await user.click(screen.getByRole('button', { name: /View zone for Fix East Curb/i }))
    await waitFor(() =>
      expect(zoneGetSpy).toHaveBeenCalledWith(PROJ_A_ID, ZONE_A_ID, 'DYNAMIC'),
    )
    expect(await screen.findByTestId('p1-mock-zone-map')).toBeInTheDocument()
  })

  it('renders Quality Inspector Pending Inspections sorted oldest-first, links directly to ?tab=inspection, and handles API failures honestly', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeSummary(PROJ_A_ID, 'Metro Corridor A', 'QUALITY_INSPECTOR')],
      total: 1,
      limit: 200,
      offset: 0,
    })

    const newerPkg = makeWp({
      id: '77777777-7777-4777-8777-777777777711',
      title: 'Newer Submission',
      status: 'UNDER_INSPECTION',
      updated_at: '2026-12-10T12:00:00Z',
    })
    const olderPkg = makeWp({
      id: '77777777-7777-4777-8777-777777777712',
      title: 'Older Submission',
      status: 'UNDER_INSPECTION',
      updated_at: '2026-12-08T09:00:00Z',
    })

    const listSpy = vi
      .spyOn(workPackageApi, 'listWorkPackages')
      .mockRejectedValueOnce(new ApiError(503, 'DB_BUSY', 'Database temporarily unavailable.'))
      .mockResolvedValue({ items: [newerPkg, olderPkg], total: 2, limit: 200, offset: 0 })

    await signInToRoot(user)

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Pending Inspections' }),
    ).toBeInTheDocument()
    // API failure shows Retry alert and MUST NOT render fake 0 counters
    expect(await screen.findByText(/Unable to load inspection queue\./i)).toBeInTheDocument()
    expect(screen.queryByText('Inspection workload')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^Retry$/i }))
    await waitFor(() => expect(listSpy).toHaveBeenCalledTimes(2))

    const links = await screen.findAllByRole('link', { name: /Submission/i })
    expect(links[0]).toHaveTextContent('Older Submission')
    expect(links[1]).toHaveTextContent('Newer Submission')
    expect(links[0]).toHaveAttribute(
      'href',
      `/projects/${PROJ_A_ID}/work-packages/${olderPkg.id}?tab=inspection`,
    )
    expect(screen.queryByRole('button', { name: /^Start Work$/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /request work/i })).not.toBeInTheDocument()
  })

  it('scopes Contractor Supervisor Schedule & Requests strictly to contractor packages and opens Request Work lazily', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeSummary(PROJ_A_ID, 'Metro Corridor A', 'CONTRACTOR_SUPERVISOR')],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...makeSummary(PROJ_A_ID, 'Metro Corridor A', 'CONTRACTOR_SUPERVISOR'),
      created_by: USER_ID,
      my_contractor_id: CTR_A_ID,
      my_permissions: ['project:read', 'work_package:read', 'work_package:manage', 'reservation:read'],
      active_member_count: 3,
    })

    const ownWp = makeWp({
      id: '77777777-7777-4777-8777-777777777721',
      contractor_id: CTR_A_ID,
      title: 'Alpha Trench Work',
      status: 'READY_TO_START',
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [ownWp],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listReservations').mockResolvedValue({
      items: [
        {
          id: 'res-own',
          project_id: PROJ_A_ID,
          work_package_id: ownWp.id,
          work_zone_id: ZONE_A_ID,
          work_zone_name: 'Zone A — North Arterial Corridor',
          activity_type_id: '33333333-3333-4333-8333-333333333301',
          activity_code: 'ROAD_CUTTING',
          activity_name: 'Road Cutting',
          start_at: '2026-12-07T03:30:00Z',
          end_at: '2026-12-07T07:30:00Z',
          status: 'CONFIRMED',
          cancellation_reason: null,
          created_by: USER_ID,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
        {
          id: 'res-other-contractor',
          project_id: PROJ_A_ID,
          work_package_id: 'other-contractor-wp-id',
          work_zone_id: ZONE_B_ID,
          work_zone_name: 'External Secret Zone',
          activity_type_id: '33333333-3333-4333-8333-333333333302',
          activity_code: 'ROAD_RESTORATION',
          activity_name: 'Road Restoration',
          start_at: '2026-12-07T09:30:00Z',
          end_at: '2026-12-07T11:30:00Z',
          status: 'CONFIRMED',
          cancellation_reason: null,
          created_by: CTR_B_ID,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
      ],
      total: 2,
      limit: 200,
      offset: 0,
    })

    const zonesSpy = vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [],
    })
    const actSpy = vi.spyOn(activityApi, 'listActivities').mockResolvedValue({
      items: [],
      total: 0,
    })
    const engSpy = vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({
      items: [],
    })

    await signInToRoot(user)

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Schedule & Requests' }),
    ).toBeInTheDocument()
    expect(await screen.findByText('Alpha Trench Work')).toBeInTheDocument()
    // Cross-contractor reservation is filtered out strictly
    expect(screen.getByRole('tab', { name: /Reservations \(1\)/i })).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: /Reservations \(1\)/i }))
    expect(screen.queryByText('External Secret Zone')).not.toBeInTheDocument()

    // Zones/activities/engineers are not fetched until Request Work is clicked
    expect(zonesSpy).not.toHaveBeenCalled()
    expect(actSpy).not.toHaveBeenCalled()
    expect(engSpy).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: /Request Work/i }))
    expect(await screen.findByRole('heading', { name: /Request Work Slot/i })).toBeInTheDocument()
    expect(zonesSpy).toHaveBeenCalledWith(PROJ_A_ID)
    expect(actSpy).toHaveBeenCalledWith(PROJ_A_ID)
  })

  it('switches roles dynamically across multi-role projects and renders Project Administrator Project Overview exceptions accurately', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [
        makeSummary(PROJ_A_ID, 'Corridor Alpha', 'FIELD_ENGINEER'),
        makeSummary(PROJ_B_ID, 'Corridor Beta', 'PROJECT_ADMINISTRATOR'),
      ],
      total: 2,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...makeSummary(PROJ_B_ID, 'Corridor Beta', 'PROJECT_ADMINISTRATOR'),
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
      active_member_count: 5,
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async (pid) => {
      if (pid === PROJ_A_ID) {
        return {
          items: [makeWp({ project_id: PROJ_A_ID, title: 'FE Assigned Item', status: 'READY_TO_START' })],
          total: 1,
          limit: 200,
          offset: 0,
        }
      }
      return {
        items: [
          makeWp({
            id: '77777777-7777-4777-8777-777777777731',
            project_id: PROJ_B_ID,
            title: 'Blocked Restoration Package',
            status: 'BLOCKED',
          }),
          makeWp({
            id: '77777777-7777-4777-8777-777777777732',
            project_id: PROJ_B_ID,
            title: 'Rework Seal Package',
            status: 'REWORK_REQUIRED',
          }),
        ],
        total: 2,
        limit: 200,
        offset: 0,
      }
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [],
    })
    vi.spyOn(activityApi, 'listActivities').mockResolvedValue({
      items: [
        {
          id: 'act-1',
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
          id: 'act-2',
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
      total: 2,
    })
    vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({
      items: [],
      total: 0,
    })

    await signInToRoot(user, { isPlatformAdmin: true })

    // Defaults to first active project (PROJ_A_ID -> FIELD_ENGINEER -> My Tasks)
    expect(await screen.findByRole('heading', { level: 1, name: 'My Tasks' })).toBeInTheDocument()
    expect(await screen.findByText('FE Assigned Item')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Open Platform Administration/i })).toHaveAttribute(
      'href',
      '/platform-admin',
    )

    // Switch project context to PROJ_B_ID -> switches immediately to Project Administrator Project Overview
    const selector = screen.getByLabelText(/Project context/i)
    await user.selectOptions(selector, PROJ_B_ID)

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Project Overview' }),
    ).toBeInTheDocument()
    expect(await screen.findByText('Blocked Restoration Package')).toBeInTheDocument()
    expect(screen.getByText('Rework Seal Package')).toBeInTheDocument()
    expect(screen.getByText(/3 activity compatibility pairs need configuration/i)).toBeInTheDocument()

    // PA never receives official inspector Accept / Request Corrections controls
    expect(screen.queryByRole('radio', { name: /Accept completed work/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: /Request corrections/i })).not.toBeInTheDocument()

    const shortcutsNav = screen.getByRole('navigation', { name: /Project shortcuts/i })
    expect(within(shortcutsNav).getByRole('link', { name: /Audit Trail/i })).toHaveAttribute(
      'href',
      `/projects/${PROJ_B_ID}/audit`,
    )
  })
})
