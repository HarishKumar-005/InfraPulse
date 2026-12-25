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
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { ActivityTypeRead } from '../../types/activity'
import type { UserPublic } from '../../types/auth'
import type {
  WorkPackageDependenciesResponse,
  WorkPackageImpactGraphResponse,
  WorkPackageReadinessDetailResponse,
} from '../../types/dependency'
import type { ProjectDetailResponse } from '../../types/project'
import type {
  ReservationRead,
  WorkPackageEvidenceChecklistResponse,
  WorkPackageInspectionDecisionHistoryResponse,
  WorkPackageInspectionTimelineResponse,
  WorkPackageRead,
  WorkPackageSubmissionHistoryResponse,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import type { WorkZoneFeature } from '../../types/workZone'
import { AuthProvider } from '../auth/AuthContext'

// Mock WorkZoneMap cleanly so jsdom tests verify conflict/blocked/focus props without canvas errors.
vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({
    zones,
    selectedZoneId,
    conflictZoneIds = [],
    blockedZoneIds = [],
    focusZoneId = null,
    focusZoneRequestKey = 0,
    onSelectZone,
  }: {
    zones: WorkZoneFeature[]
    selectedZoneId: string | null
    conflictZoneIds?: readonly string[]
    blockedZoneIds?: readonly string[]
    focusZoneId?: string | null
    focusZoneRequestKey?: number
    onSelectZone: (id: string) => void
  }) => (
    <div
      data-testid="mock-coordination-map"
      data-selected-zone={selectedZoneId ?? ''}
      data-conflict-zones={conflictZoneIds.join(',')}
      data-blocked-zones={blockedZoneIds.join(',')}
      data-focus-zone={focusZoneId ?? ''}
      data-focus-key={String(focusZoneRequestKey)}
    >
      <div>Map Zones: {zones.length}</div>
      {zones.map((z) => (
        <button key={z.id} type="button" onClick={() => onSelectZone(z.id)}>
          Select Zone {z.properties.name}
        </button>
      ))}
    </div>
  ),
}))

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const ZONE_1_ID = '99999999-9999-4999-8999-999999999901'
const ZONE_2_ID = '99999999-9999-4999-8999-999999999902'
const ZONE_HIDDEN_ID = '99999999-9999-4999-8999-999999999999'
const ACT_CUT_ID = '88888888-8888-4888-8888-888888888801'
const ACT_CABLE_ID = '88888888-8888-4888-8888-888888888802'
const WP_1_ID = '77777777-7777-4777-8777-777777777701'
const WP_2_ID = '77777777-7777-4777-8777-777777777702'
const WP_3_ID = '77777777-7777-4777-8777-777777777703'

const SAMPLE_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'operator@infrapulse.example.com',
  display_name: 'Nadia Patel',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

function makeProject(
  roleCode: ProjectDetailResponse['my_role_code'],
  status: 'ACTIVE' | 'ARCHIVED' = 'ACTIVE',
): ProjectDetailResponse {
  const permsByRole: Record<ProjectDetailResponse['my_role_code'], string[]> = {
    PROJECT_ADMINISTRATOR: [
      'project:read',
      'project:manage',
      'work_zone:read',
      'work_zone:manage',
      'work_package:read',
      'work_package:manage',
      'reservation:read',
      'audit:read',
    ],
    CONTRACTOR_SUPERVISOR: [
      'project:read',
      'work_zone:read',
      'work_package:read',
      'work_package:manage',
      'reservation:read',
    ],
    FIELD_ENGINEER: ['project:read', 'work_zone:read', 'work_package:read', 'reservation:read'],
    QUALITY_INSPECTOR: [
      'project:read',
      'work_zone:read',
      'work_package:read',
      'reservation:read',
      'audit:read',
    ],
    FINANCE_APPROVER: [
      'project:read',
      'payment:read',
      'payment:evaluate',
      'payment:authorize',
      'payment:cancel',
      'payment:hold',
    ],
  }

  return {
    id: PROJECT_ID,
    name: 'North Quay Utility Renewal — Package NQ-04',
    description: 'Utility trenching coordination corridor',
    status,
    created_by: SAMPLE_USER.id,
    my_role_code: roleCode,
    my_contractor_id:
      roleCode === 'CONTRACTOR_SUPERVISOR' || roleCode === 'FIELD_ENGINEER'
        ? '55555555-5555-4555-8555-555555555501'
        : null,
    my_permissions: permsByRole[roleCode],
    active_contractor_count: 2,
    active_member_count: 4,
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-03T10:00:00Z',
  }
}

const ZONE_1: WorkZoneFeature = {
  type: 'Feature',
  id: ZONE_1_ID,
  geometry: {
    type: 'MultiPolygon',
    coordinates: [[[[0, 0], [0.01, 0], [0.01, 0.01], [0, 0.01], [0, 0]]]],
  },
  properties: {
    id: ZONE_1_ID,
    project_id: PROJECT_ID,
    name: 'NQ-04 / Chainage 0+120–0+185',
    status: 'ACTIVE',
    suspension_reason: null,
    created_by: SAMPLE_USER.id,
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-03T10:00:00Z',
  },
}

const ZONE_2: WorkZoneFeature = {
  ...ZONE_1,
  id: ZONE_2_ID,
  properties: {
    ...ZONE_1.properties,
    id: ZONE_2_ID,
    name: 'NQ-04 / Draft Spur',
    status: 'DRAFT',
  },
}

const ACTIVITIES: ActivityTypeRead[] = [
  {
    id: ACT_CUT_ID,
    code: 'ROAD_CUTTING',
    name: 'Road Cutting',
    description: 'Saw cutting and trench excavation',
    scope: 'GLOBAL',
    project_id: null,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  {
    id: ACT_CABLE_ID,
    code: 'UNDERGROUND_CABLE_INSTALLATION',
    name: 'Underground Cable Installation',
    description: 'High-voltage conduit installation',
    scope: 'GLOBAL',
    project_id: null,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
]

const WP_1: WorkPackageRead = {
  id: WP_1_ID,
  project_id: PROJECT_ID,
  contractor_id: '55555555-5555-4555-8555-555555555501',
  contractor_name: 'Apex Civil Works',
  work_zone_id: ZONE_1_ID,
  work_zone_name: 'NQ-04 / Chainage 0+120–0+185',
  activity_type_id: ACT_CUT_ID,
  activity_code: 'ROAD_CUTTING',
  activity_name: 'Road Cutting',
  assigned_engineer_id: null,
  title: 'WP-NQ04-CUT-001',
  description: 'Primary saw cut',
  status: 'ACCEPTED',
  planned_start_at: '2026-12-07T03:30:00Z',
  planned_end_at: '2026-12-07T07:30:00Z',
  created_by: SAMPLE_USER.id,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const WP_2: WorkPackageRead = {
  ...WP_1,
  id: WP_2_ID,
  activity_type_id: ACT_CABLE_ID,
  activity_code: 'UNDERGROUND_CABLE_INSTALLATION',
  activity_name: 'Underground Cable Installation',
  title: 'WP-NQ04-CABLE-002',
  status: 'BLOCKED',
  planned_start_at: '2026-12-07T08:00:00Z',
  planned_end_at: '2026-12-07T12:00:00Z',
}

const RESERVATION_1: ReservationRead = {
  id: '66666666-6666-4666-8666-666666666601',
  project_id: PROJECT_ID,
  work_package_id: WP_1_ID,
  work_zone_id: ZONE_1_ID,
  work_zone_name: 'NQ-04 / Chainage 0+120–0+185',
  activity_type_id: ACT_CUT_ID,
  activity_code: 'ROAD_CUTTING',
  activity_name: 'Road Cutting',
  start_at: '2026-12-07T03:30:00Z',
  end_at: '2026-12-07T07:30:00Z',
  status: 'CONFIRMED',
  cancellation_reason: null,
  created_by: SAMPLE_USER.id,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const DEPS_WP1: WorkPackageDependenciesResponse = {
  work_package_id: WP_1_ID,
  project_id: PROJECT_ID,
  readiness: {
    work_package_id: WP_1_ID,
    status: 'ACCEPTED',
    is_ready: false,
    has_confirmed_reservation: true,
    total_predecessors: 0,
    accepted_predecessors: 0,
    blocking_predecessors: [],
  },
  predecessors: [],
  successors: [],
}

const DEPS_WP2_BLOCKED: WorkPackageDependenciesResponse = {
  work_package_id: WP_2_ID,
  project_id: PROJECT_ID,
  readiness: {
    work_package_id: WP_2_ID,
    status: 'BLOCKED',
    is_ready: false,
    has_confirmed_reservation: true,
    total_predecessors: 1,
    accepted_predecessors: 0,
    blocking_predecessors: [
      { work_package_id: WP_3_ID, title: 'WP-NQ04-RESTORE-003', status: 'RESERVED' },
    ],
  },
  predecessors: [
    {
      dependency_id: '44444444-4444-4444-8444-444444444401',
      predecessor_work_package_id: WP_3_ID,
      successor_work_package_id: WP_2_ID,
      is_mandatory: true,
      created_by: SAMPLE_USER.id,
      created_at: '2026-12-03T11:00:00Z',
      related_work_package_id: WP_3_ID,
      related_work_package_title: 'WP-NQ04-RESTORE-003',
      related_work_package_status: 'RESERVED',
      related_contractor_id: WP_1.contractor_id,
      related_contractor_name: 'Apex Civil Works',
    },
  ],
  successors: [],
}

async function signInAtRoute(
  user: ReturnType<typeof userEvent.setup>,
  initialRoute: string,
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-coord-token',
    token_type: 'bearer',
    expires_in: 3600,
    user: SAMPLE_USER,
  })
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialRoute]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
  await user.type(await screen.findByLabelText(/email address/i), SAMPLE_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'InfraPulse#2026')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
}

function stubBaselineApis(
  roleCode: ProjectDetailResponse['my_role_code'],
  status: 'ACTIVE' | 'ARCHIVED' = 'ACTIVE',
  packages: WorkPackageRead[] = [WP_1, WP_2],
) {
  vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject(roleCode, status))
  vi.spyOn(workZoneApi, 'list').mockResolvedValue({
    type: 'FeatureCollection',
    features: [ZONE_1, ZONE_2],
  })
  vi.spyOn(workZoneApi, 'get').mockImplementation((_pid, zoneId) =>
    Promise.resolve(zoneId === ZONE_2.id ? ZONE_2 : ZONE_1),
  )
  vi.spyOn(activityApi, 'listActivities').mockResolvedValue({
    items: ACTIVITIES,
    total: ACTIVITIES.length,
  })
  vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation((_pid, params) => {
    const items = params?.status
      ? packages.filter((p) => p.status === params.status)
      : packages
    return Promise.resolve({ items, total: items.length, limit: 50, offset: 0 })
  })
  vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation((_pid, wpId) => {
    const match = packages.find((p) => p.id === wpId)
    return match ? Promise.resolve(match) : Promise.reject(new ApiError(404, 'WORK_PACKAGE_NOT_FOUND', 'Not found'))
  })
  vi.spyOn(workPackageApi, 'listReservations').mockImplementation((_pid, params) => {
    const items = params?.status
      ? [RESERVATION_1].filter((r) => r.status === params.status)
      : [RESERVATION_1]
    return Promise.resolve({
      items,
      total: items.length,
      limit: 200,
      offset: 0,
    })
  })
  vi.spyOn(dependencyApi, 'getDependencies').mockImplementation((_pid, wpId) => {
    if (wpId === WP_2_ID) {
      return Promise.resolve(DEPS_WP2_BLOCKED)
    }
    return Promise.resolve(DEPS_WP1)
  })
  vi.spyOn(dependencyApi, 'getReadiness').mockImplementation((_pid, wpId) => {
    const detail: WorkPackageReadinessDetailResponse =
      wpId === WP_2_ID
        ? {
            work_package_id: WP_2_ID,
            work_package_status: 'BLOCKED',
            reservation_status: 'CONFIRMED',
            is_ready: false,
            has_confirmed_reservation: true,
            predecessor_count: 1,
            accepted_predecessor_count: 0,
            blocking_predecessors: DEPS_WP2_BLOCKED.readiness.blocking_predecessors,
            calculated_status: 'BLOCKED',
            is_status_consistent: true,
            inconsistency_reason: null,
          }
        : {
            work_package_id: wpId,
            work_package_status: 'ACCEPTED',
            reservation_status: 'CONFIRMED',
            is_ready: false,
            has_confirmed_reservation: true,
            predecessor_count: 0,
            accepted_predecessor_count: 0,
            blocking_predecessors: [],
            calculated_status: 'ACCEPTED',
            is_status_consistent: true,
            inconsistency_reason: null,
          }
    return Promise.resolve(detail)
  })
  vi.spyOn(dependencyApi, 'getImpactGraph').mockImplementation((_pid, wpId) => {
    const graph: WorkPackageImpactGraphResponse =
      wpId === WP_2_ID
        ? {
            root_work_package_id: WP_2_ID,
            nodes: [
              {
                work_package_id: WP_3_ID,
                title: 'WP-NQ04-RESTORE-003',
                status: 'RESERVED',
                relation: 'ANCESTOR',
                contractor_id: WP_1.contractor_id,
                contractor_name: 'Apex Civil Works',
                work_zone_id: ZONE_1_ID,
                planned_start_at: WP_1.planned_start_at,
                planned_end_at: WP_1.planned_end_at,
              },
              {
                work_package_id: WP_2_ID,
                title: 'WP-NQ04-CABLE-002',
                status: 'BLOCKED',
                relation: 'ROOT',
                contractor_id: WP_1.contractor_id,
                contractor_name: 'Apex Civil Works',
                work_zone_id: ZONE_1_ID,
                planned_start_at: WP_2.planned_start_at,
                planned_end_at: WP_2.planned_end_at,
              },
            ],
            edges: [
              {
                predecessor_work_package_id: WP_3_ID,
                successor_work_package_id: WP_2_ID,
                is_mandatory: true,
              },
            ],
            summary: { ancestor_count: 1, descendant_count: 0 },
          }
        : {
            root_work_package_id: wpId,
            nodes: [
              {
                work_package_id: wpId,
                title: 'WP-NQ04-CUT-001',
                status: 'ACCEPTED',
                relation: 'ROOT',
                contractor_id: WP_1.contractor_id,
                contractor_name: 'Apex Civil Works',
                work_zone_id: ZONE_1_ID,
                planned_start_at: WP_1.planned_start_at,
                planned_end_at: WP_1.planned_end_at,
              },
            ],
            edges: [],
            summary: { ancestor_count: 0, descendant_count: 0 },
          }
    return Promise.resolve(graph)
  })
  vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockImplementation((_pid, wpId) => {
    const pkg = packages.find((p) => p.id === wpId) ?? packages[0]
    const defaultChecklist: WorkPackageEvidenceChecklistResponse = {
      work_package_id: wpId,
      project_id: PROJECT_ID,
      work_package_status: pkg?.status ?? 'RESERVED',
      activity_type_id: pkg?.activity_type_id ?? ACT_CUT_ID,
      activity_code: pkg?.activity_code ?? 'ROAD_CUTTING',
      activity_name: pkg?.activity_name ?? 'Road Cutting',
      active_submission_id: null,
      active_submission_number: null,
      active_submission_status: null,
      is_checklist_configured: false,
      mandatory_total: 0,
      mandatory_satisfied: 0,
      completeness_percent: 0,
      is_complete: false,
      missing_requirement_ids: [],
      items: [],
    }
    return Promise.resolve(defaultChecklist)
  })
  vi.spyOn(workPackageApi, 'getInspectionDecisions').mockImplementation((_pid, wpId) => {
    const pkg = packages.find((p) => p.id === wpId) ?? packages[0]
    const defaultHistory: WorkPackageInspectionDecisionHistoryResponse = {
      work_package_id: wpId,
      project_id: PROJECT_ID,
      work_package_status: pkg?.status ?? 'RESERVED',
      latest_decision: null,
      decisions: [],
    }
    return Promise.resolve(defaultHistory)
  })
  vi.spyOn(workPackageApi, 'getSubmissionHistory').mockImplementation((_pid, wpId) => {
    const pkg = packages.find((p) => p.id === wpId) ?? packages[0]
    const defaultCycles: WorkPackageSubmissionHistoryResponse = {
      work_package_id: wpId,
      project_id: PROJECT_ID,
      work_package_status: pkg?.status ?? 'RESERVED',
      active_submission_id: null,
      submissions: [],
    }
    return Promise.resolve(defaultCycles)
  })
  vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({
    items: [],
  })
  vi.spyOn(workPackageApi, 'getInspectionTimeline').mockImplementation((_pid, wpId) => {
    const pkg = packages.find((p) => p.id === wpId) ?? packages[0]
    const defaultTimeline: WorkPackageInspectionTimelineResponse = {
      work_package_id: wpId,
      project_id: PROJECT_ID,
      work_package_status: pkg?.status ?? 'RESERVED',
      active_submission_id: null,
      total_cycles: 0,
      timeline: [],
    }
    return Promise.resolve(defaultTimeline)
  })
}

describe('InfraPulse Phase 2 / Week 2 / Day 11 Coordination Workspace UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('redirects unauthenticated visitors from coordination route to login and exposes Coordination link on ProjectDetailPage', async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/coordination`]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()
    cleanup()

    const user = userEvent.setup()
    stubBaselineApis('CONTRACTOR_SUPERVISOR')
    await signInAtRoute(user, `/projects/${PROJECT_ID}`)
    const coordLink = await screen.findByRole('link', { name: /open work & schedule/i })
    expect(coordLink).toHaveAttribute('href', `/projects/${PROJECT_ID}/coordination`)

    // Clicking Coordination workspace link opens the coordination route cleanly
    await user.click(coordLink)
    expect(
      await screen.findByRole('heading', { name: /work & reservations register/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Work & Schedule', level: 1 })).toBeInTheDocument()
  })

  it('validates invalid project UUIDs cleanly', async () => {
    const user = userEvent.setup()
    await signInAtRoute(user, '/projects/not-a-uuid/coordination')
    expect(
      await screen.findByRole('heading', { name: /valid project uuid required/i }),
    ).toBeInTheDocument()
  })

  it('validates work request fields, prevents double submission, serializes UTC ISO, and renders CLEAR reservation outcome', async () => {
    const user = userEvent.setup()
    stubBaselineApis('CONTRACTOR_SUPERVISOR')

    let resolveSubmit!: (val: WorkPackageSubmissionResponse) => void
    const pendingPromise = new Promise<WorkPackageSubmissionResponse>((resolve) => {
      resolveSubmit = resolve
    })
    const submitSpy = vi.spyOn(workPackageApi, 'submitRequest').mockReturnValue(pendingPromise)

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    expect(
      screen.queryByRole('heading', { name: /request work slot/i }),
    ).not.toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: /request work/i }))

    const submitHeading = await screen.findByRole('heading', { name: /submit work request/i })
    expect(submitHeading).toBeInTheDocument()
    // Dependency mutation buttons must not appear for Contractor Supervisor
    expect(screen.queryByRole('button', { name: /add prerequisite/i })).not.toBeInTheDocument()

    // Submit empty form -> focuses title and shows validation without API POST
    const submitBtn = screen.getByRole('button', { name: /create work package/i })
    await user.click(submitBtn)
    expect(screen.getByText(/work-package title is required/i)).toBeInTheDocument()
    expect(document.activeElement).toBe(screen.getByLabelText(/work-package title/i))
    expect(submitSpy).not.toHaveBeenCalled()

    // Fill invalid reversed window -> catches start >= end client-side
    await user.type(screen.getByLabelText(/work-package title/i), 'WP-NQ04-CABLE-099')
    await user.selectOptions(screen.getByLabelText(/active work zone/i), ZONE_1_ID)
    // Draft ZONE_2 must NOT be offered in the Active Work Zone select
    expect(
      within(screen.getByLabelText(/active work zone/i)).queryByRole('option', {
        name: /NQ-04 \/ Draft Spur/i,
      }),
    ).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText(/active activity/i), ACT_CABLE_ID)

    await user.type(screen.getByLabelText(/planned start/i), '2026-12-08T10:00')
    await user.type(screen.getByLabelText(/planned end/i), '2026-12-08T09:00')
    await user.click(submitBtn)
    expect(
      screen.getByText(/planned end must be strictly after planned start/i),
    ).toBeInTheDocument()
    expect(submitSpy).not.toHaveBeenCalled()

    // Fix end time and submit cleanly -> verify loading disable prevents duplicate submit
    const endInput = screen.getByLabelText(/planned end/i)
    await user.clear(endInput)
    await user.type(endInput, '2026-12-08T14:00')
    await user.click(submitBtn)

    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(1))
    expect(
      screen.getByRole('button', { name: /submitting work request/i }),
    ).toBeDisabled()

    const expectedStartIso = '2026-12-08T04:30:00.000Z'
    const expectedEndIso = '2026-12-08T08:30:00.000Z'
    expect(submitSpy).toHaveBeenCalledWith(PROJECT_ID, {
      title: 'WP-NQ04-CABLE-099',
      description: null,
      work_zone_id: ZONE_1_ID,
      activity_type_id: ACT_CABLE_ID,
      planned_start_at: expectedStartIso,
      planned_end_at: expectedEndIso,
    })

    // Resolve with CLEAR reservation outcome
    resolveSubmit({
      work_package: {
        ...WP_2,
        id: '77777777-7777-4777-8777-777777777799',
        title: 'WP-NQ04-CABLE-099',
        status: 'READY_TO_START',
        planned_start_at: expectedStartIso,
        planned_end_at: expectedEndIso,
      },
      reservation: {
        ...RESERVATION_1,
        id: '66666666-6666-4666-8666-666666666699',
        work_package_id: '77777777-7777-4777-8777-777777777799',
        start_at: expectedStartIso,
        end_at: expectedEndIso,
        status: 'CONFIRMED',
      },
      conflict_check: {
        outcome: 'CLEAR',
        reason_code: null,
        conflicts: [],
      },
    })

    expect(
      await screen.findByRole('heading', { name: /reservation confirmed/i }),
    ).toBeInTheDocument()
    expect(screen.getByText(/66666666-6666-4666-8666-666666666699/)).toBeInTheDocument()
  })

  it('displays BLOCKED multi-conflict diagnostics with three dimensions, map focus, missing-geometry fallback, and backend error alerts', async () => {
    const user = userEvent.setup()
    stubBaselineApis('CONTRACTOR_SUPERVISOR')

    const submitSpy = vi
      .spyOn(workPackageApi, 'submitRequest')
      .mockRejectedValueOnce(
        new ApiError(422, 'VALIDATION_ERROR', 'Request validation failed.', [
          { code: 'VALUE_ERROR', field: 'body.planned_end_at', message: 'Window exceeds limit.' },
        ]),
      )
      .mockResolvedValueOnce({
        work_package: {
          ...WP_2,
          id: WP_3_ID,
          title: 'WP-NQ04-BLOCKED-REQ',
          status: 'REQUESTED',
        },
        reservation: null,
        conflict_check: {
          outcome: 'BLOCKED',
          reason_code: 'ACTIVITY_INCOMPATIBILITY',
          conflicts: [
            {
              reservation_id: 'res-conflict-1',
              work_package_id: WP_1_ID,
              work_package_title: 'WP-NQ04-CUT-001',
              work_zone_id: ZONE_1_ID,
              work_zone_name: 'NQ-04 / Chainage 0+120–0+185',
              activity_type_id: ACT_CUT_ID,
              activity_code: 'ROAD_CUTTING',
              activity_name: 'Road Cutting',
              start_at: '2026-12-07T03:30:00Z',
              end_at: '2026-12-07T07:30:00Z',
              reason_code: 'ACTIVITY_INCOMPATIBILITY',
              compatibility_rule: 'INCOMPATIBLE',
              message: 'Cannot install cables during active road cutting.',
            },
            {
              reservation_id: 'res-conflict-2',
              work_package_id: 'pkg-hidden-other',
              work_package_title: 'Adjacent Unmapped Trench',
              work_zone_id: ZONE_HIDDEN_ID,
              work_zone_name: 'Zone Not Returned In Filter',
              activity_type_id: ACT_CUT_ID,
              activity_code: 'ROAD_CUTTING',
              activity_name: 'Road Cutting',
              start_at: '2026-12-07T04:00:00Z',
              end_at: '2026-12-07T06:00:00Z',
              reason_code: 'ACTIVITY_RULE_UNCONFIGURED',
              compatibility_rule: null,
              message: 'No compatibility rule configured.',
            },
          ],
        },
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(await screen.findByRole('button', { name: /request work/i }))
    await user.type(await screen.findByLabelText(/work-package title/i), 'WP-NQ04-BLOCKED-REQ')
    await user.selectOptions(screen.getByLabelText(/active work zone/i), ZONE_1_ID)
    await user.selectOptions(screen.getByLabelText(/active activity/i), ACT_CABLE_ID)
    await user.type(screen.getByLabelText(/planned start/i), '2026-12-07T04:00')
    await user.type(screen.getByLabelText(/planned end/i), '2026-12-07T07:00')

    // First submit triggers structured 422 backend details
    await user.click(screen.getByRole('button', { name: /create work package/i }))
    expect(await screen.findByText(/body\.planned_end_at:/i)).toBeInTheDocument()
    expect(screen.getByText(/window exceeds limit/i)).toBeInTheDocument()

    // Second submit returns HTTP 201 BLOCKED outcome with 2 conflicts
    await user.click(screen.getByRole('button', { name: /create work package/i }))
    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(2))

    expect(
      await screen.findByRole('heading', { name: /RESERVATION CONFLICT/i }),
    ).toBeInTheDocument()
    expect(screen.getByText(/Not reserved \(blocked by conflict\)/i)).toBeInTheDocument()
    expect(screen.getAllByText(/1\. Spatial Intersection/i)).toHaveLength(2)
    expect(screen.getAllByText(/2\. Time-Window Overlap \(IST\)/i)).toHaveLength(2)
    expect(screen.getAllByText(/3\. Activity Compatibility/i)).toHaveLength(2)
    expect(screen.getByText(/Adjacent Unmapped Trench/i)).toBeInTheDocument()
    expect(
      screen.getByText(/Map geometry unavailable for this zone ID/i),
    ).toBeInTheDocument()
    // Only the authorised competing work package WP_1 shows "Open competing package" (not pkg-hidden-other)
    expect(screen.getAllByRole('button', { name: /open competing package/i })).toHaveLength(1)

    // Click Focus Work Zone on Map on first conflict (geometry exists in zones) -> updates map focus
    await user.click(screen.getByRole('button', { name: /focus work zone on map/i }))
    const mapEl = screen.getByTestId('mock-coordination-map')
    expect(mapEl).toHaveAttribute('data-conflict-zones', ZONE_1_ID)
    expect(mapEl).toHaveAttribute('data-focus-zone', ZONE_1_ID)
    expect(mapEl).toHaveAttribute('data-focus-key', '2')
  })

  it('allows PROJECT_ADMINISTRATOR to add/remove dependencies, displays cycle errors, refreshes readiness, and supports filters & reservations tab', async () => {
    const user = userEvent.setup()
    stubBaselineApis('PROJECT_ADMINISTRATOR')

    const addSpy = vi
      .spyOn(dependencyApi, 'addDependency')
      .mockRejectedValueOnce(
        new ApiError(
          409,
          'DEPENDENCY_CYCLE_DETECTED',
          'Adding this dependency would introduce a cycle.',
        ),
      )
      .mockResolvedValueOnce({
        dependency: {
          dependency_id: 'dep-new-1',
          predecessor_work_package_id: WP_1_ID,
          successor_work_package_id: WP_2_ID,
          is_mandatory: true,
          created_by: SAMPLE_USER.id,
          created_at: '2026-12-03T12:00:00Z',
          related_work_package_id: WP_1_ID,
          related_work_package_title: 'WP-NQ04-CUT-001',
          related_work_package_status: 'ACCEPTED',
          related_contractor_id: WP_1.contractor_id,
          related_contractor_name: 'Apex Civil Works',
        },
        readiness: {
          work_package_id: WP_2_ID,
          status: 'BLOCKED',
          is_ready: false,
          has_confirmed_reservation: true,
          total_predecessors: 2,
          accepted_predecessors: 1,
          blocking_predecessors: [
            { work_package_id: WP_3_ID, title: 'WP-NQ04-RESTORE-003', status: 'RESERVED' },
          ],
        },
      })

    const removeSpy = vi.spyOn(dependencyApi, 'removeDependency').mockResolvedValue({
      dependency_id: '44444444-4444-4444-8444-444444444401',
      project_id: PROJECT_ID,
      predecessor_work_package_id: WP_3_ID,
      successor_work_package_id: WP_2_ID,
      deleted: true,
      readiness: {
        work_package_id: WP_2_ID,
        status: 'READY_TO_START',
        is_ready: true,
        has_confirmed_reservation: true,
        total_predecessors: 0,
        accepted_predecessors: 0,
        blocking_predecessors: [],
      },
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    // Admin does not see Contractor Supervisor Work Request action
    expect(screen.queryByRole('button', { name: /request work/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create work package/i })).not.toBeInTheDocument()

    // Open blocked WP_2 workspace (auto-opens Planning tab for BLOCKED Admin)
    const wp2Row = (await screen.findByText('WP-NQ04-CABLE-002')).closest('tr')
    expect(wp2Row).not.toBeNull()
    await user.click(within(wp2Row!).getByRole('button', { name: /^open /i }))

    expect(
      await screen.findByText(/Unaccepted Prerequisites Blocking Start \(1\)/i),
    ).toBeInTheDocument()

    // Try adding WP_1 -> triggers 409 DEPENDENCY_CYCLE_DETECTED first
    await user.selectOptions(screen.getByLabelText(/prerequisite package/i), WP_1_ID)
    await user.click(screen.getByRole('button', { name: /add prerequisite/i }))
    expect(await screen.findByText(/DEPENDENCY_CYCLE_DETECTED/i)).toBeInTheDocument()

    // Switching to WP_1 via Back to Work & Schedule resets candidate predecessor & stale error banner cleanly
    await user.click(screen.getByRole('link', { name: /back to work & schedule/i }))
    const wp1Row = (await screen.findByText('WP-NQ04-CUT-001')).closest('tr')
    expect(wp1Row).not.toBeNull()
    await user.click(within(wp1Row!).getByRole('button', { name: /^open /i }))
    await user.click(await screen.findByRole('tab', { name: /^planning$/i }))
    expect(screen.queryByText(/DEPENDENCY_CYCLE_DETECTED/i)).not.toBeInTheDocument()
    expect(await screen.findByLabelText(/prerequisite package/i)).toHaveValue('')

    // Switch back to WP_2, uncheck mandatory flag, and verify is_mandatory: false on POST
    await user.click(screen.getByRole('link', { name: /back to work & schedule/i }))
    await user.click(
      within((await screen.findByText('WP-NQ04-CABLE-002')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )
    await user.selectOptions(await screen.findByLabelText(/prerequisite package/i), WP_1_ID)
    await user.click(screen.getByLabelText(/mandatory acceptance gate/i))
    await user.click(screen.getByRole('button', { name: /add prerequisite/i }))
    await waitFor(() => expect(addSpy).toHaveBeenCalledTimes(2))
    expect(addSpy).toHaveBeenLastCalledWith(PROJECT_ID, WP_2_ID, {
      predecessor_work_package_id: WP_1_ID,
      is_mandatory: false,
    })
    expect(
      await screen.findByText(/Added prerequisite 'WP-NQ04-CUT-001'/i),
    ).toBeInTheDocument()

    // Remove prerequisite via accessible confirmation modal
    await user.click(screen.getByRole('button', { name: /remove prerequisite/i }))
    expect(
      screen.getByRole('heading', { name: /remove dependency prerequisite\?/i }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm remove/i }))
    await waitFor(() =>
      expect(removeSpy).toHaveBeenCalledWith(PROJECT_ID, WP_2_ID, WP_3_ID),
    )
    expect(await screen.findByText(/Removed dependency edge\. Readiness: READY_TO_START/i)).toBeInTheDocument()

    // Return to Coordination Hub and verify Reservations tab + status filters
    await user.click(screen.getByRole('link', { name: /back to work & schedule/i }))
    await user.click(await screen.findByRole('tab', { name: /reservations/i }))
    expect(await within(screen.getByRole('table')).findByText('WP-NQ04-CUT-001')).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText(/reservation status/i), 'CANCELLED')
    expect(
      await screen.findByText(/no reservations found with status "Cancelled"/i),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /work packages/i }))
    expect(screen.getByText(/Slot reserved/i)).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText(/work-package status/i), 'REWORK_REQUIRED')
    expect(
      await screen.findByText(/no authorised work packages found with status "Corrections required"/i),
    ).toBeInTheDocument()
  })

  it('enforces read-only behaviour on ARCHIVED projects, FIELD_ENGINEER role, and responsive collapse toggle', async () => {
    const user = userEvent.setup()
    stubBaselineApis('FIELD_ENGINEER', 'ACTIVE')

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)
    expect(await screen.findByText('Field Engineer')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create work package/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /add prerequisite/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /remove prerequisite/i })).not.toBeInTheDocument()

    // Keyboard-accessible collapsible map toggle updates aria-expanded
    const toggleBtn = screen.getByRole('button', { name: /collapse map/i })
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true')
    await user.click(toggleBtn)
    expect(screen.getByRole('button', { name: /show map/i })).toHaveAttribute(
      'aria-expanded',
      'false',
    )

    // Archived project locks PA and CS mutations too
    const userArchived = userEvent.setup()
    vi.restoreAllMocks()
    stubBaselineApis('PROJECT_ADMINISTRATOR', 'ARCHIVED')
    await signInAtRoute(userArchived, `/projects/${PROJECT_ID}/coordination`)
    expect(await screen.findByText(/archived project read-only mode/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create work package/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /add prerequisite/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /remove prerequisite/i })).not.toBeInTheDocument()
  })

  it('handles 403 forbidden and transient retry errors cleanly', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockRejectedValueOnce(
      new ApiError(403, 'PROJECT_ACCESS_DENIED', 'Active project membership required.'),
    )
    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/HTTP 403/i)
    expect(alert).toHaveTextContent(/Coordination Access Denied/i)
    cleanup()

    // Also verify QUALITY_INSPECTOR sees read-only view and transient work-package load retry works
    const userQi = userEvent.setup()
    vi.restoreAllMocks()
    stubBaselineApis('QUALITY_INSPECTOR')
    const listSpy = vi
      .spyOn(workPackageApi, 'listWorkPackages')
      .mockRejectedValueOnce(new ApiError(503, 'SERVICE_UNAVAILABLE', 'Database temporarily busy.'))
      .mockResolvedValue({
        items: [WP_1],
        total: 1,
        limit: 50,
        offset: 0,
      })

    await signInAtRoute(userQi, `/projects/${PROJECT_ID}/coordination`)
    expect(await screen.findByText(/unable to load work packages/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create work package/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /add prerequisite/i })).not.toBeInTheDocument()

    await userQi.click(screen.getByRole('button', { name: /retry work packages/i }))
    await waitFor(() => expect(listSpy).toHaveBeenCalledTimes(2))
    expect(await screen.findAllByText('WP-NQ04-CUT-001')).not.toHaveLength(0)
    cleanup()

    // HTTP 401 session revocation clears auth and redirects to /login
    const user401 = userEvent.setup()
    vi.restoreAllMocks()
    vi.spyOn(authApi, 'refresh').mockRejectedValue(
      new ApiError(401, 'AUTH_REFRESH_MISSING', 'Missing session'),
    )
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-expired',
      token_type: 'bearer',
      expires_in: 3600,
      user: SAMPLE_USER,
    })
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: 'TOKEN_EXPIRED',
            message: 'Session expired.',
            details: [],
            request_id: 'req-401',
          },
        }),
        { status: 401, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/coordination`]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
    await user401.type(await screen.findByLabelText(/email address/i), SAMPLE_USER.email)
    await user401.type(screen.getByLabelText(/^password/i), 'InfraPulse#2026')
    await user401.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()
  })

  it('runs non-persistent Check availability preview and shows authoritative submit outcome even after CLEAR preview', async () => {
    const user = userEvent.setup()
    stubBaselineApis('CONTRACTOR_SUPERVISOR')

    const checkSpy = vi.spyOn(workPackageApi, 'checkAvailability').mockResolvedValueOnce({
      outcome: 'CLEAR',
      reason_code: null,
      conflicts: [],
      is_advisory: true,
    })
    const submitSpy = vi.spyOn(workPackageApi, 'submitRequest').mockResolvedValueOnce({
      work_package: { ...WP_2, id: WP_3_ID, title: 'WP-RACE-SUBMIT', status: 'REQUESTED' },
      reservation: null,
      conflict_check: {
        outcome: 'BLOCKED',
        reason_code: 'ACTIVITY_INCOMPATIBILITY',
        conflicts: [
          {
            reservation_id: 'res-race-1',
            work_package_id: WP_1_ID,
            work_package_title: 'WP-NQ04-CUT-001',
            work_zone_id: ZONE_1_ID,
            work_zone_name: 'NQ-04 / Chainage 0+120–0+185',
            activity_type_id: ACT_CUT_ID,
            activity_code: 'ROAD_CUTTING',
            activity_name: 'Road Cutting',
            start_at: '2026-12-07T03:30:00Z',
            end_at: '2026-12-07T07:30:00Z',
            reason_code: 'ACTIVITY_INCOMPATIBILITY',
            compatibility_rule: 'INCOMPATIBLE',
            message: 'Concurrent reservation committed after preview.',
          },
        ],
      },
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(await screen.findByRole('button', { name: /request work/i }))
    await within(screen.getByLabelText(/active work zone/i)).findByRole('option', {
      name: /NQ-04 \/ Chainage/i,
    })
    await screen.findByRole('option', { name: /Underground Cable Installation/i })
    await user.selectOptions(screen.getByLabelText(/active work zone/i), ZONE_1_ID)
    await user.selectOptions(screen.getByLabelText(/active activity/i), ACT_CABLE_ID)
    await user.type(screen.getByLabelText(/planned start/i), '2026-12-07T09:00')
    await user.type(screen.getByLabelText(/planned end/i), '2026-12-07T11:00')

    // Preview does NOT require title or persist records
    await user.click(screen.getByRole('button', { name: /check availability/i }))
    await waitFor(() => expect(checkSpy).toHaveBeenCalledTimes(1))
    expect(submitSpy).not.toHaveBeenCalled()
    expect(await screen.findByRole('heading', { name: /availability preview — clear/i })).toBeInTheDocument()

    // Authoritative submit still runs and reflects new race conflict
    await user.type(screen.getByLabelText(/work-package title/i), 'WP-RACE-SUBMIT')
    await user.click(screen.getByRole('button', { name: /create work package/i }))
    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(1))
    expect(await screen.findByRole('heading', { name: /^RESERVATION CONFLICT$/i })).toBeInTheDocument()
  })

  it('cancels eligible CONFIRMED reservations with required reason dialog, handles 409 rejections, and displays readiness mismatch + impact graph', async () => {
    const user = userEvent.setup()
    const readyWp: WorkPackageRead = { ...WP_1, status: 'READY_TO_START' }
    stubBaselineApis('CONTRACTOR_SUPERVISOR', 'ACTIVE', [readyWp, WP_2])

    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: readyWp.id,
      work_package_status: 'RESERVED',
      reservation_status: 'CONFIRMED',
      is_ready: false,
      has_confirmed_reservation: true,
      predecessor_count: 1,
      accepted_predecessor_count: 0,
      blocking_predecessors: [{ work_package_id: WP_2_ID, title: 'WP-NQ04-CABLE-002', status: 'BLOCKED' }],
      calculated_status: 'BLOCKED',
      is_status_consistent: false,
      inconsistency_reason: "Persisted status 'RESERVED' disagrees with calculated readiness 'BLOCKED'.",
    })
    vi.spyOn(dependencyApi, 'getImpactGraph').mockRejectedValue(
      new ApiError(403, 'CONTRACTOR_SCOPE_DENIED', 'Graph includes external contractor.'),
    )

    const cancelSpy = vi
      .spyOn(workPackageApi, 'cancelReservation')
      .mockRejectedValueOnce(
        new ApiError(409, 'RESERVATION_CANCELLATION_NOT_ALLOWED', 'Work already started.'),
      )
      .mockResolvedValueOnce({
        reservation_id: RESERVATION_1.id,
        reservation_status: 'CANCELLED',
        work_package_id: readyWp.id,
        work_package_status: 'CANCELLED',
        mutation_status: 'CANCELLED',
        cancellation_reason: 'Crew reassigned to emergency main',
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    // Switch to Reservations tab and cancel eligible reservation on Hub first
    await user.click(await screen.findByRole('tab', { name: /reservations/i }))
    await user.click(await screen.findByRole('button', { name: /cancel reservation/i }))
    expect(screen.getByRole('heading', { name: /cancel confirmed reservation\?/i })).toBeInTheDocument()

    // Empty reason blocked client-side
    await user.click(screen.getByRole('button', { name: /confirm cancel/i }))
    expect(screen.getByText(/cancellation reason is required/i)).toBeInTheDocument()
    expect(cancelSpy).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText(/cancellation reason/i), 'Crew reassigned to emergency main')
    await user.click(screen.getByRole('button', { name: /confirm cancel/i }))
    expect(await screen.findByText(/RESERVATION_CANCELLATION_NOT_ALLOWED/i)).toBeInTheDocument()

    // Retry succeeds cleanly
    await user.click(screen.getByRole('button', { name: /cancel reservation/i }))
    await user.type(screen.getByLabelText(/cancellation reason/i), 'Crew reassigned to emergency main')
    await user.click(screen.getByRole('button', { name: /confirm cancel/i }))
    await waitFor(() => expect(cancelSpy).toHaveBeenCalledTimes(2))
    expect(await screen.findByText(/Reservation CANCELLED \(CANCELLED\)/i)).toBeInTheDocument()

    // Open work package Planning tab and verify mismatch alert + 403 impact graph fallback
    await user.click(screen.getByRole('tab', { name: /work packages/i }))
    await user.click(
      within((await screen.findByText('WP-NQ04-CUT-001')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )
    await user.click(await screen.findByRole('tab', { name: /^planning$/i }))
    expect(await screen.findByText(/readiness state mismatch detected/i)).toBeInTheDocument()
    expect(
      await screen.findByText(/includes packages outside your contractor or assignment scope/i),
    ).toBeInTheDocument()
  })

  it('allows assigned FIELD_ENGINEER to Start Work and Mark Work Completed while preventing double-submit and hiding actions for other roles', async () => {
    const user = userEvent.setup()
    let currentStatus: WorkPackageRead['status'] = 'READY_TO_START'
    const assignedReadyWp: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-FE-ASSIGNED-01',
      status: 'READY_TO_START',
      assigned_engineer_id: SAMPLE_USER.id,
    }
    const unassignedReadyWp: WorkPackageRead = {
      ...WP_2,
      id: WP_2_ID,
      title: 'WP-FE-UNASSIGNED-02',
      status: 'READY_TO_START',
      assigned_engineer_id: null,
    }

    stubBaselineApis('FIELD_ENGINEER', 'ACTIVE', [assignedReadyWp, unassignedReadyWp])
    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async () => {
      const items = [
        { ...assignedReadyWp, status: currentStatus },
        unassignedReadyWp,
      ]
      return { items, total: items.length, limit: 50, offset: 0 }
    })
    vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation(async (_pid, wpId) =>
      wpId === WP_1_ID ? { ...assignedReadyWp, status: currentStatus } : unassignedReadyWp,
    )

    let resolveStart!: (value: Awaited<ReturnType<typeof workPackageApi.startWorkPackage>>) => void
    const startSpy = vi.spyOn(workPackageApi, 'startWorkPackage').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveStart = resolve
        }),
    )
    const completeSpy = vi
      .spyOn(workPackageApi, 'submitWorkPackageForEvidence')
      .mockImplementation(async () => {
        currentStatus = 'EVIDENCE_PENDING'
        return {
          work_package_id: WP_1_ID,
          previous_status: 'IN_PROGRESS',
          status: 'EVIDENCE_PENDING',
          transitioned_at: '2026-12-05T17:00:00Z',
          mutation_status: 'SUBMITTED_FOR_EVIDENCE',
        }
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    // Only 1 Start Work button renders (for assignedReadyWp, not unassignedReadyWp)
    const startButtons = await screen.findAllByRole('button', { name: /start work/i })
    expect(startButtons).toHaveLength(1)

    await user.click(startButtons[0])
    expect(startSpy).toHaveBeenCalledTimes(1)
    const pendingBtn = screen.getByRole('button', { name: /starting\.\.\./i })
    expect(pendingBtn).toBeDisabled()

    currentStatus = 'IN_PROGRESS'
    resolveStart({
      work_package_id: WP_1_ID,
      previous_status: 'READY_TO_START',
      status: 'IN_PROGRESS',
      transitioned_at: '2026-12-05T09:00:00Z',
      mutation_status: 'STARTED',
    })

    expect(
      await screen.findByText(/transitioned from READY_TO_START to IN_PROGRESS \(STARTED\)/i),
    ).toBeInTheDocument()

    // Once IN_PROGRESS, Mark Work Completed button renders cleanly
    const completeBtn = await screen.findByRole('button', { name: /mark work completed/i })
    await user.click(completeBtn)
    await waitFor(() => expect(completeSpy).toHaveBeenCalledTimes(1))
    expect(
      await screen.findByText(/Required completion evidence is now pending\./i),
    ).toBeInTheDocument()
  })

  it.each([
    ['PROJECT_ADMINISTRATOR', 'ACTIVE'],
    ['CONTRACTOR_SUPERVISOR', 'ACTIVE'],
    ['QUALITY_INSPECTOR', 'ACTIVE'],
    ['FIELD_ENGINEER', 'ARCHIVED'],
  ] as const)(
    'hides execution controls for %s on %s project',
    async (role, projStatus) => {
      const user = userEvent.setup()
      const assignedReadyWp: WorkPackageRead = {
        ...WP_1,
        id: WP_1_ID,
        title: 'WP-FE-ASSIGNED-01',
        status: 'READY_TO_START',
        assigned_engineer_id: SAMPLE_USER.id,
      }
      const pkgInProg: WorkPackageRead = {
        ...assignedReadyWp,
        id: WP_2_ID,
        title: 'WP-OTHER-INPROG',
        status: 'IN_PROGRESS',
      }
      stubBaselineApis(role, projStatus, [assignedReadyWp, pkgInProg])
      await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)
      await screen.findAllByText('WP-FE-ASSIGNED-01')
      expect(screen.queryByRole('button', { name: /start work/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /mark work completed/i })).not.toBeInTheDocument()
    },
  )

  it('displays server blockers and refreshes reconciled BLOCKED state when Start Work is rejected', async () => {
    const user = userEvent.setup()
    let statusAfterCheck: WorkPackageRead['status'] = 'READY_TO_START'
    const assignedWp: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-FE-STALE-01',
      status: 'READY_TO_START',
      assigned_engineer_id: SAMPLE_USER.id,
    }
    stubBaselineApis('FIELD_ENGINEER', 'ACTIVE', [assignedWp, WP_2])
    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async () => ({
      items: [{ ...assignedWp, status: statusAfterCheck }, WP_2],
      total: 2,
      limit: 50,
      offset: 0,
    }))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation(async () => ({
      ...assignedWp,
      status: statusAfterCheck,
    }))
    vi.spyOn(dependencyApi, 'getReadiness').mockImplementation(async () => ({
      work_package_id: WP_1_ID,
      work_package_status: statusAfterCheck,
      reservation_status: 'CONFIRMED',
      is_ready: statusAfterCheck === 'READY_TO_START',
      has_confirmed_reservation: true,
      predecessor_count: 1,
      accepted_predecessor_count: 0,
      blocking_predecessors:
        statusAfterCheck === 'BLOCKED'
          ? [{ work_package_id: WP_2_ID, title: 'WP-NQ04-CABLE-002', status: 'IN_PROGRESS' }]
          : [],
      calculated_status: statusAfterCheck,
      is_status_consistent: true,
      inconsistency_reason: null,
    }))

    vi.spyOn(workPackageApi, 'startWorkPackage').mockImplementationOnce(async () => {
      statusAfterCheck = 'BLOCKED'
      throw new ApiError(
        409,
        'WORK_PACKAGE_NOT_READY',
        'Work package is not ready to start; 1 mandatory prerequisite is not yet ACCEPTED.',
        [
          {
            code: 'PREDECESSOR_NOT_ACCEPTED',
            message: 'WP-NQ04-CABLE-002 [IN_PROGRESS]',
            work_package_id: WP_2_ID,
            title: 'WP-NQ04-CABLE-002',
            status: 'IN_PROGRESS',
          },
        ],
      )
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(await screen.findByRole('button', { name: /start work/i }))
    expect(await screen.findByText(/WORK_PACKAGE_NOT_READY/i)).toBeInTheDocument()
    expect(await screen.findByText(/WP-NQ04-CABLE-002 \[IN_PROGRESS\]/i)).toBeInTheDocument()
    // Reconciled BLOCKED status refreshes into table without needing a page reload
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /start work/i })).not.toBeInTheDocument()
    })
  })

  it('supports assigned FIELD_ENGINEER evidence upload, authenticated viewer modal, validation errors, and Submit for Inspection', async () => {
    const user = userEvent.setup()
    const restorePkg: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-FE-RESTORE-01',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'EVIDENCE_PENDING',
      assigned_engineer_id: SAMPLE_USER.id,
    }
    const req1Id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1'
    const req2Id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2'
    const ev1 = {
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1',
      submission_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
      work_package_id: WP_1_ID,
      requirement_id: req1Id,
      object_key: `projects/${PROJECT_ID}/work-packages/${WP_1_ID}/submissions/sub/evidence/ev1/original.jpg`,
      original_filename: 'before_trench.jpg',
      content_type: 'image/jpeg' as const,
      size_bytes: 2048,
      sha256: '1'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: SAMPLE_USER.id,
      uploaded_at: '2026-12-04T12:00:00Z',
      status: 'STORED' as const,
    }
    const ev2 = {
      ...ev1,
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2',
      requirement_id: req2Id,
      original_filename: 'finished_surface.png',
      content_type: 'image/png' as const,
      sha256: '2'.repeat(64),
    }

    let currentChecklist: WorkPackageEvidenceChecklistResponse = {
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'EVIDENCE_PENDING',
      activity_type_id: ACT_CUT_ID,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
      active_submission_number: 1,
      active_submission_status: 'DRAFT',
      is_snapshot: false,
      is_checklist_configured: true,
      mandatory_total: 2,
      mandatory_satisfied: 1,
      completeness_percent: 50,
      is_complete: false,
      missing_requirement_ids: [req2Id],
      items: [
        {
          requirement_id: req1Id,
          code: 'BEFORE_RESTORATION',
          label: 'Before Restoration',
          description: 'Pre-restoration corridor alignment before paving.',
          photo_guidance: 'Stand 4m back along corridor axis and include curb markings.',
          scope: 'GLOBAL',
          overrides_global: false,
          is_required: true,
          display_order: 1,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [ev1],
        },
        {
          requirement_id: req2Id,
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          description: 'Flush compacted wearing course across restored patch.',
          photo_guidance: 'Shoot directly overhead showing flush perimeter seam.',
          scope: 'PROJECT',
          overrides_global: true,
          is_required: true,
          display_order: 2,
          evidence_count: 0,
          is_satisfied: false,
          evidence_items: [],
        },
      ],
    }

    let currentStatus: WorkPackageRead['status'] = 'EVIDENCE_PENDING'
    stubBaselineApis('FIELD_ENGINEER', 'ACTIVE', [restorePkg])
    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async () => ({
      items: [{ ...restorePkg, status: currentStatus }],
      total: 1,
      limit: 50,
      offset: 0,
    }))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation(async () => ({
      ...restorePkg,
      status: currentStatus,
    }))
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockImplementation(
      async () => currentChecklist,
    )

    const createObjectUrlSpy = vi
      .spyOn(URL, 'createObjectURL')
      .mockReturnValue('blob:http://localhost:5173/mock-ev-1')
    const revokeObjectUrlSpy = vi
      .spyOn(URL, 'revokeObjectURL')
      .mockImplementation(() => {})
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValueOnce(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )

    const uploadSpy = vi
      .spyOn(workPackageApi, 'uploadEvidence')
      .mockRejectedValueOnce(
        new ApiError(
          422,
          'INVALID_IMAGE_FILE',
          'Uploaded file content does not match a valid JPEG or PNG image signature.',
        ),
      )
      .mockImplementationOnce(async () => {
        currentChecklist = {
          ...currentChecklist,
          mandatory_satisfied: 2,
          completeness_percent: 100,
          is_complete: true,
          missing_requirement_ids: [],
          items: [
            currentChecklist.items[0],
            {
              ...currentChecklist.items[1],
              evidence_count: 1,
              is_satisfied: true,
              evidence_items: [ev2],
            },
          ],
        }
        return { evidence: ev2, checklist: currentChecklist }
      })

    const submitSpy = vi
      .spyOn(workPackageApi, 'submitWorkPackageForInspection')
      .mockImplementationOnce(async () => {
        currentStatus = 'UNDER_INSPECTION'
        currentChecklist = {
          ...currentChecklist,
          work_package_status: 'UNDER_INSPECTION',
          active_submission_status: 'SUBMITTED',
          is_snapshot: true,
        }
        return {
          work_package_id: WP_1_ID,
          previous_status: 'EVIDENCE_PENDING',
          status: 'UNDER_INSPECTION',
          transitioned_at: '2026-12-04T12:10:00Z',
          mutation_status: 'SUBMITTED_FOR_INSPECTION',
          submission_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
          submission_number: 1,
          completeness_percent: 100,
        }
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-FE-RESTORE-01')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )

    expect(await screen.findByText(/1\/2 complete \(50%\)/i)).toBeInTheDocument()
    expect(
      screen.getByText(/Stand 4m back along corridor axis and include curb markings\./i),
    ).toBeInTheDocument()
    expect(screen.getByText('PROJECT OVERRIDE')).toBeInTheDocument()
    expect(screen.getByText('GLOBAL BASELINE')).toBeInTheDocument()
    const submitBtn = screen.getByRole('button', { name: /submit for inspection/i })
    expect(submitBtn).toBeDisabled()

    // Authenticated viewer loads photo via Blob API and revokes object URL on close
    await user.click(screen.getByRole('button', { name: /view photo/i }))
    expect(await screen.findByAltText(/Evidence photograph before_trench\.jpg/i)).toBeInTheDocument()
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1)
    await user.click(screen.getByRole('button', { name: /^Close$/i }))
    expect(revokeObjectUrlSpy).toHaveBeenCalledWith('blob:http://localhost:5173/mock-ev-1')

    // Invalid upload displays server validation error and keeps Submit for Inspection disabled
    const fileInput = screen.getByLabelText(/Select JPEG or PNG photo for Completed Surface/i)
    await user.upload(
      fileInput,
      new File(['not-an-image'], 'fake.jpg', { type: 'image/jpeg' }),
    )
    const uploadButtons = screen.getAllByRole('button', { name: /^Upload$/i })
    await user.click(uploadButtons[0])
    expect(await screen.findByText(/INVALID_IMAGE_FILE/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /submit for inspection/i })).toBeDisabled()

    // Valid upload satisfies checklist and enables Submit for Inspection
    await user.upload(
      screen.getByLabelText(/Select JPEG or PNG photo for Completed Surface/i),
      new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], 'finished_surface.png', {
        type: 'image/png',
      }),
    )
    await user.click(screen.getAllByRole('button', { name: /^Upload$/i })[0])
    expect(uploadSpy).toHaveBeenCalledTimes(2)
    await waitFor(() => {
      expect(screen.getByText(/2\/2 complete \(100%\)/i)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /submit for inspection/i })).toBeEnabled()
    })

    await user.click(screen.getByRole('button', { name: /submit for inspection/i }))
    expect(submitSpy).toHaveBeenCalledTimes(1)
    expect(
      await screen.findByText(/Work package is now UNDER_INSPECTION and awaiting Quality Inspector review/i),
    ).toBeInTheDocument()
    expect(await screen.findByText('LOCKED SUBMISSION SNAPSHOT')).toBeInTheDocument()
  })

  it('keeps QUALITY_INSPECTOR evidence checklist read-only and displays CHECKLIST_NOT_CONFIGURED clearly', async () => {
    const user = userEvent.setup()
    const unconfiguredPkg: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-QI-CUT-01',
      activity_code: 'ROAD_CUTTING',
      activity_name: 'Road Cutting',
      status: 'EVIDENCE_PENDING',
      assigned_engineer_id: '99999999-9999-4999-8999-999999999988',
    }
    stubBaselineApis('QUALITY_INSPECTOR', 'ACTIVE', [unconfiguredPkg])

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-QI-CUT-01')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )
    await user.click(await screen.findByRole('tab', { name: /evidence/i }))

    expect(
      await screen.findByText(/Quality Inspector read-only evidence inspection view/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/CHECKLIST_NOT_CONFIGURED/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Upload$/i })).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /submit for inspection/i }),
    ).not.toBeInTheDocument()
  })

  it('supports QUALITY_INSPECTOR multi-photo evidence review, ACCEPTED confirmation, and query refresh without AI dependencies', async () => {
    const user = userEvent.setup()
    const inspPkg: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-QI-RESTORE-01',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'UNDER_INSPECTION',
    }
    const req1Id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1'
    const req2Id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2'
    const ev1 = {
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1',
      submission_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
      work_package_id: WP_1_ID,
      requirement_id: req1Id,
      object_key: `projects/${PROJECT_ID}/work-packages/${WP_1_ID}/submissions/sub/evidence/ev1/original.jpg`,
      original_filename: 'before_work.jpg',
      content_type: 'image/jpeg' as const,
      size_bytes: 2048,
      sha256: '1'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: '99999999-9999-4999-8999-999999999988',
      uploaded_at: '2026-12-04T12:00:00Z',
      status: 'STORED' as const,
    }
    const ev2 = {
      ...ev1,
      id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2',
      requirement_id: req2Id,
      original_filename: 'final_surface.png',
      content_type: 'image/png' as const,
      sha256: '2'.repeat(64),
    }

    stubBaselineApis('QUALITY_INSPECTOR', 'ACTIVE', [inspPkg])
    let currentStatus: WorkPackageRead['status'] = 'UNDER_INSPECTION'
    let latestDecision: WorkPackageInspectionDecisionHistoryResponse['latest_decision'] = null

    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async () => ({
      items: [{ ...inspPkg, status: currentStatus }],
      total: 1,
      limit: 50,
      offset: 0,
    }))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation(async () => ({
      ...inspPkg,
      status: currentStatus,
    }))
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: ACT_CUT_ID,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
      active_submission_number: 1,
      active_submission_status: 'SUBMITTED',
      is_checklist_configured: true,
      mandatory_total: 2,
      mandatory_satisfied: 2,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          requirement_id: req1Id,
          code: 'BEFORE_RESTORATION',
          label: 'Before Restoration',
          is_required: true,
          display_order: 1,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [ev1],
        },
        {
          requirement_id: req2Id,
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          is_required: true,
          display_order: 2,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [ev2],
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockImplementation(async () => ({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: currentStatus,
      latest_decision: latestDecision,
      decisions: latestDecision ? [latestDecision] : [],
    }))

    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:http://localhost:5173/mock-qi-photo')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const dlSpy = vi
      .spyOn(workPackageApi, 'downloadEvidenceContent')
      .mockResolvedValue(new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }))

    const recordSpy = vi
      .spyOn(workPackageApi, 'recordInspectionDecision')
      .mockImplementationOnce(async () => {
        currentStatus = 'ACCEPTED'
        latestDecision = {
          id: 'dec-accepted-1',
          work_package_id: WP_1_ID,
          submission_id: 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
          inspector_id: SAMPLE_USER.id,
          inspector_name: SAMPLE_USER.display_name,
          decision: 'ACCEPTED',
          comments: 'Surface restoration complies with spec.',
          rework_reasons: [],
          evidence_ids: [ev1.id, ev2.id],
          decided_at: '2026-12-04T13:15:00Z',
        }
        return {
          work_package_id: WP_1_ID,
          previous_status: 'UNDER_INSPECTION',
          status: 'ACCEPTED',
          transitioned_at: '2026-12-04T13:15:00Z',
          mutation_status: 'DECISION_RECORDED',
          human_decision: latestDecision,
          downstream_readiness_updated: [
            {
              work_package_id: WP_2_ID,
              status: 'READY_TO_START',
              is_ready: true,
              has_confirmed_reservation: true,
              total_predecessors: 1,
              accepted_predecessors: 1,
              blocking_predecessors: [],
            },
          ],
        }
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-QI-RESTORE-01')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )

    expect(await screen.findByText(/HUMAN INSPECTION DECISION/i)).toBeInTheDocument()
    expect(await screen.findByText(/Photo 1 of 2/i)).toBeInTheDocument()
    expect(await screen.findByAltText(/Before Restoration: before_work\.jpg/i)).toBeInTheDocument()
    expect(dlSpy).toHaveBeenCalledWith(PROJECT_ID, ev1.id)

    await user.click(screen.getByRole('button', { name: /next photo/i }))
    expect(await screen.findByText(/Photo 2 of 2/i)).toBeInTheDocument()
    expect(await screen.findByAltText(/Completed Surface: final_surface\.png/i)).toBeInTheDocument()
    expect(dlSpy).toHaveBeenCalledWith(PROJECT_ID, ev2.id)

    // Neither inspection decision option is preselected initially (UX-001 safety guard)
    const recordBtn = screen.getByRole('button', { name: /record inspection decision/i })
    expect(recordBtn).toBeDisabled()
    await user.click(screen.getByRole('radio', { name: /Accept completed work/i }))
    expect(recordBtn).toBeEnabled()

    await user.type(
      screen.getByLabelText(/Inspection Remarks/i),
      'Surface restoration complies with spec.',
    )
    await user.click(recordBtn)

    const dialog = screen.getByRole('dialog', {
      name: /Confirm Quality Inspection Decision/i,
      hidden: true,
    })
    expect(within(dialog).getByText(/Confirm Quality Inspection Decision/i)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: /confirm decision/i }))

    expect(recordSpy).toHaveBeenCalledWith(PROJECT_ID, WP_1_ID, {
      decision: 'ACCEPTED',
      comments: 'Surface restoration complies with spec.',
      rework_reasons: null,
    })
    expect(await screen.findByText(/Decision saved: Accepted/i)).toBeInTheDocument()
    expect(await screen.findByRole('region', { name: 'Recorded human inspection decision' })).toHaveTextContent('Accepted')
    expect(screen.queryByRole('button', { name: /record inspection decision/i })).not.toBeInTheDocument()
  })

  it('requires defect reason for REWORK_REQUIRED and surfaces server errors', async () => {
    const user = userEvent.setup()
    const inspPkg: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-QI-REWORK-02',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'UNDER_INSPECTION',
    }
    stubBaselineApis('QUALITY_INSPECTOR', 'ACTIVE', [inspPkg])
    vi.spyOn(workPackageApi, 'recordInspectionDecision').mockRejectedValueOnce(
      new ApiError(409, 'INVALID_WORK_PACKAGE_TRANSITION', 'Package already decided elsewhere.'),
    )

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-QI-REWORK-02')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )

    await user.click(await screen.findByRole('radio', { name: /Request corrections/i }))
    await user.click(screen.getByRole('button', { name: /record inspection decision/i }))
    expect(
      await screen.findByText(/Enter a clear rework reason or defect explanation/i),
    ).toBeInTheDocument()

    await user.type(
      screen.getByLabelText(/Rework Reason \/ Defect Findings/i),
      'Asphalt joint unsealed along west curb',
    )
    await user.click(screen.getByRole('button', { name: /record inspection decision/i }))
    const dialog = screen.getByRole('dialog', {
      name: /Confirm Quality Inspection Decision/i,
      hidden: true,
    })
    await user.click(within(dialog).getByRole('button', { name: /confirm decision/i }))

    expect(await screen.findByText(/Package already decided elsewhere\./i)).toBeInTheDocument()
  })

  it.each(['PROJECT_ADMINISTRATOR', 'CONTRACTOR_SUPERVISOR', 'FIELD_ENGINEER'] as const)(
    'hides inspection decision actions for non-inspector role %s',
    async (nonInspectorRole) => {
      const inspPkg: WorkPackageRead = {
        ...WP_1,
        id: WP_1_ID,
        title: 'WP-QI-REWORK-02',
        activity_code: 'ROAD_RESTORATION',
        activity_name: 'Road Restoration',
        status: 'UNDER_INSPECTION',
      }
      stubBaselineApis(nonInspectorRole, 'ACTIVE', [inspPkg])
      const u = userEvent.setup()
      await signInAtRoute(u, `/projects/${PROJECT_ID}/coordination`)
      await u.click(
        within((await screen.findByText('WP-QI-REWORK-02')).closest('tr')!).getByRole('button', {
          name: /^open /i,
        }),
      )
      await u.click(await screen.findByRole('tab', { name: /inspection/i }))
      expect(await screen.findByText(/HUMAN INSPECTION DECISION/i)).toBeInTheDocument()
      expect(
        screen.queryByRole('button', { name: /record inspection decision/i }),
      ).not.toBeInTheDocument()
    },
  )

  it('allows assigned FIELD_ENGINEER to review rework reasons, confirm Reopen for Rework into fresh 0% Submission #2, and hides reopen from other roles', async () => {
    const user = userEvent.setup()
    const reworkPkg: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-FE-REWORK-01',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'REWORK_REQUIRED',
      assigned_engineer_id: SAMPLE_USER.id,
    }
    const req1Id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1'
    const sub1Id = 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1'
    const sub2Id = 'cccccccc-cccc-4ccc-8ccc-ccccccccccc2'
    const reworkDec = {
      id: 'dec-rework-1',
      work_package_id: WP_1_ID,
      submission_id: sub1Id,
      inspector_id: '99999999-9999-4999-8999-999999999977',
      inspector_name: 'Inspector Elena',
      decision: 'REWORK_REQUIRED' as const,
      comments: 'Joint seal needs re-pouring and fresh photo.',
      rework_reasons: ['Incomplete bitumen seal on east curb'],
      evidence_ids: ['ev-old-1'],
      decided_at: '2026-12-04T13:30:00Z',
    }

    let currentStatus: WorkPackageRead['status'] = 'REWORK_REQUIRED'
    let currentChecklist: WorkPackageEvidenceChecklistResponse = {
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'REWORK_REQUIRED',
      activity_type_id: ACT_CUT_ID,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: sub1Id,
      active_submission_number: 1,
      active_submission_status: 'SUBMITTED',
      supersedes_submission_id: null,
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [
        {
          requirement_id: req1Id,
          code: 'BEFORE_RESTORATION',
          label: 'Before Restoration',
          is_required: true,
          display_order: 1,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [],
        },
      ],
    }

    stubBaselineApis('FIELD_ENGINEER', 'ACTIVE', [reworkPkg])
    vi.spyOn(workPackageApi, 'listWorkPackages').mockImplementation(async () => ({
      items: [{ ...reworkPkg, status: currentStatus }],
      total: 1,
      limit: 50,
      offset: 0,
    }))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation(async () => ({
      ...reworkPkg,
      status: currentStatus,
    }))
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockImplementation(
      async () => currentChecklist,
    )
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: currentStatus,
      latest_decision: reworkDec,
      decisions: [reworkDec],
    })
    const reopenSpy = vi
      .spyOn(workPackageApi, 'reopenWorkPackageForRework')
      .mockImplementationOnce(async () => {
        currentStatus = 'EVIDENCE_PENDING'
        currentChecklist = {
          ...currentChecklist,
          work_package_status: 'EVIDENCE_PENDING',
          active_submission_id: sub2Id,
          active_submission_number: 2,
          active_submission_status: 'DRAFT',
          supersedes_submission_id: sub1Id,
          mandatory_satisfied: 0,
          completeness_percent: 0,
          is_complete: false,
          missing_requirement_ids: [req1Id],
          items: [
            {
              ...currentChecklist.items[0],
              evidence_count: 0,
              is_satisfied: false,
              evidence_items: [],
            },
          ],
        }
        return {
          work_package_id: WP_1_ID,
          previous_status: 'REWORK_REQUIRED',
          status: 'EVIDENCE_PENDING',
          transitioned_at: '2026-12-04T14:00:00Z',
          mutation_status: 'REOPENED_FOR_REWORK',
          previous_submission_id: sub1Id,
          previous_submission_number: 1,
          previous_submission_status: 'SUPERSEDED',
          new_submission_id: sub2Id,
          new_submission_number: 2,
          new_submission_status: 'DRAFT',
          supersedes_submission_id: sub1Id,
          rework_decision_id: reworkDec.id,
          checklist: currentChecklist,
        }
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-FE-REWORK-01')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )

    expect(await screen.findAllByText(/Incomplete bitumen seal on east curb/i)).not.toHaveLength(0)
    await user.click(screen.getByRole('button', { name: /Reopen for Rework/i }))

    const dialog = screen.getByRole('dialog', {
      name: /Confirm Reopen for Rework/i,
      hidden: true,
    })
    const confirmBtn = within(dialog).getByRole('button', {
      name: /Confirm & Create New Submission/i,
    })
    expect(confirmBtn).toBeDisabled()

    await user.click(within(dialog).getByRole('checkbox'))
    expect(confirmBtn).toBeEnabled()
    await user.click(confirmBtn)

    expect(reopenSpy).toHaveBeenCalledTimes(1)
    expect(await screen.findByText(/New Submission #2 created/i)).toBeInTheDocument()
    expect(await screen.findByText(/0\/1 complete \(0%\)/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /submit for inspection/i })).toBeDisabled()

    cleanup()

    for (const nonFeRole of [
      'QUALITY_INSPECTOR',
      'PROJECT_ADMINISTRATOR',
      'CONTRACTOR_SUPERVISOR',
    ] as const) {
      stubBaselineApis(nonFeRole, 'ACTIVE', [{ ...reworkPkg, status: 'REWORK_REQUIRED' }])
      const u = userEvent.setup()
      await signInAtRoute(u, `/projects/${PROJECT_ID}/coordination`)
      await u.click(
        within((await screen.findByText('WP-FE-REWORK-01')).closest('tr')!).getByRole('button', {
          name: /^open /i,
        }),
      )
      await u.click(await screen.findByRole('tab', { name: /evidence/i }))
      expect(await screen.findByText(/REWORK_REQUIRED · CORRECTIONS NEEDED/i)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Reopen for Rework/i })).not.toBeInTheDocument()
      cleanup()
    }
  })

  it('displays chronological submission history and distinguishes SUPERSEDED from active submission for QUALITY_INSPECTOR', async () => {
    const user = userEvent.setup()
    const multiPkg: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-QI-CYCLE2-01',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'UNDER_INSPECTION',
    }
    const sub1Id = 'cccccccc-cccc-4ccc-8ccc-ccccccccccc1'
    const sub2Id = 'cccccccc-cccc-4ccc-8ccc-ccccccccccc2'
    const ev1Id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1'
    const ev2Id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2'
    const req1Id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1'

    const dec1 = {
      id: 'dec-c1',
      work_package_id: WP_1_ID,
      submission_id: sub1Id,
      inspector_id: SAMPLE_USER.id,
      inspector_name: SAMPLE_USER.display_name,
      decision: 'REWORK_REQUIRED' as const,
      comments: 'Joint needed re-pour.',
      rework_reasons: ['Incomplete seal'],
      evidence_ids: [ev1Id],
      decided_at: '2026-12-04T12:00:00Z',
    }

    stubBaselineApis('QUALITY_INSPECTOR', 'ACTIVE', [multiPkg])
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: dec1,
      decisions: [dec1],
    })
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_1_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: sub2Id,
      submissions: [
        {
          submission_id: sub1Id,
          submission_number: 1,
          status: 'SUPERSEDED',
          supersedes_submission_id: null,
          submitted_by: 'fe-1',
          submitted_at: '2026-12-04T11:30:00Z',
          evidence_items: [
            {
              id: ev1Id,
              submission_id: sub1Id,
              work_package_id: WP_1_ID,
              requirement_id: req1Id,
              requirement_code: 'BEFORE_RESTORATION',
              requirement_label: 'Before Restoration',
              is_required: true,
              object_key: 'k1',
              original_filename: 'old_cycle1.jpg',
              content_type: 'image/jpeg',
              size_bytes: 1024,
              sha256: '1'.repeat(64),
              width: 320,
              height: 240,
              uploaded_by: 'fe-1',
              uploaded_at: '2026-12-04T11:25:00Z',
              status: 'STORED',
            },
          ],
          human_decision: dec1,
        },
        {
          submission_id: sub2Id,
          submission_number: 2,
          status: 'SUBMITTED',
          supersedes_submission_id: sub1Id,
          submitted_by: 'fe-1',
          submitted_at: '2026-12-04T14:00:00Z',
          evidence_items: [
            {
              id: ev2Id,
              submission_id: sub2Id,
              work_package_id: WP_1_ID,
              requirement_id: req1Id,
              requirement_code: 'BEFORE_RESTORATION',
              requirement_label: 'Before Restoration',
              is_required: true,
              object_key: 'k2',
              original_filename: 'fresh_cycle2.jpg',
              content_type: 'image/jpeg',
              size_bytes: 2048,
              sha256: '2'.repeat(64),
              width: 320,
              height: 240,
              uploaded_by: 'fe-1',
              uploaded_at: '2026-12-04T13:55:00Z',
              status: 'STORED',
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:http://localhost:5173/mock-cycle')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const dlSpy = vi
      .spyOn(workPackageApi, 'downloadEvidenceContent')
      .mockResolvedValue(new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }))

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-QI-CYCLE2-01')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )

    // Active latest Submission #2 loads by default with fresh photo
    expect(await screen.findAllByText(/fresh_cycle2\.jpg/i)).not.toHaveLength(0)
    expect(screen.getAllByText(/Submission #2 · Submitted/i).length).toBeGreaterThanOrEqual(1)
    expect(dlSpy).toHaveBeenCalledWith(PROJECT_ID, ev2Id)
    expect(screen.getByRole('button', { name: /record inspection decision/i })).toBeInTheDocument()

    // Switch to historical Submission #1 (SUPERSEDED)
    await user.click(screen.getByRole('button', { name: /Submission #1 · SUPERSEDED/i }))
    expect(await screen.findAllByText(/old_cycle1\.jpg/i)).not.toHaveLength(0)
    expect(await screen.findByText(/Viewing earlier submission \(#1 · Superseded\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Read-only historical record/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /record inspection decision/i })).not.toBeInTheDocument()

    // Switch back to active Submission #2 cleanly
    await user.click(screen.getByRole('button', { name: /Switch to active Submission #2/i }))
    expect(await screen.findByRole('button', { name: /record inspection decision/i })).toBeInTheDocument()
    expect(screen.getAllByText(/Submission #2 · Submitted/i).length).toBeGreaterThanOrEqual(1)
  })

  it('renders distinct read-only Inspection Timeline entries, unavailable actor labels, and error states across packages', async () => {
    const user = userEvent.setup()
    const pkg1: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-TL-01',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'ACCEPTED',
    }
    const pkg2: WorkPackageRead = {
      ...WP_2,
      id: WP_2_ID,
      title: 'WP-TL-02',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      status: 'UNDER_INSPECTION',
    }

    stubBaselineApis('QUALITY_INSPECTOR', 'ACTIVE', [pkg1, pkg2])
    vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({
    items: [],
  })
  vi.spyOn(workPackageApi, 'getInspectionTimeline').mockImplementation((_pid, wpId) => {
      if (wpId === WP_2_ID) {
        return Promise.reject(new ApiError(500, 'TIMELINE_ERROR', 'Timeline unavailable.'))
      }
      return Promise.resolve({
        work_package_id: WP_1_ID,
        project_id: PROJECT_ID,
        work_package_status: 'ACCEPTED',
        active_submission_id: 'sub-2',
        total_cycles: 2,
        timeline: [
          {
            entry_id: 'op-1',
            record_kind: 'WORK_PACKAGE_OPERATION',
            stage_code: 'WORK_PACKAGE_STARTED',
            title: 'Work Execution Started',
            description: 'Action WORK_PACKAGE_STARTED · transition READY_TO_START → IN_PROGRESS',
            occurred_at: '2026-12-04T10:00:00Z',
            actor_user_id: null,
            actor_display_name: null,
            actor_role_code: null,
            submission_id: null,
            submission_number: null,
            supersedes_submission_id: null,
            human_decision_id: null,
            evidence_id: null,
            audit_event_id: 'aud-op-1',
            previous_status: 'READY_TO_START',
            new_status: 'IN_PROGRESS',
            reason: null,
            comments: null,
          },
          {
            entry_id: 'sub-1',
            record_kind: 'EVIDENCE_SUBMISSION',
            stage_code: 'INITIAL_SUBMISSION_CREATED',
            title: 'Initial Submission #1 (SUPERSEDED)',
            description: 'Submission #1 recorded with 3 stored evidence item(s)',
            occurred_at: '2026-12-04T11:00:00Z',
            actor_user_id: 'fe-1',
            actor_display_name: 'Sam Engineer',
            actor_role_code: 'FIELD_ENGINEER',
            submission_id: 'sub-1',
            submission_number: 1,
            supersedes_submission_id: null,
            human_decision_id: null,
            evidence_id: null,
            audit_event_id: null,
            previous_status: null,
            new_status: 'SUPERSEDED',
            reason: null,
            comments: null,
          },
          {
            entry_id: 'dec-2',
            record_kind: 'HUMAN_DECISION',
            stage_code: 'FINAL_ACCEPTANCE',
            title: 'Reinspection Decision (Submission #2): ACCEPTED',
            description: 'Quality Inspector recorded ACCEPTED for Submission #2',
            occurred_at: '2026-12-04T13:00:00Z',
            actor_user_id: SAMPLE_USER.id,
            actor_display_name: 'Nadia Patel',
            actor_role_code: 'QUALITY_INSPECTOR',
            submission_id: 'sub-2',
            submission_number: 2,
            supersedes_submission_id: null,
            human_decision_id: 'hd-2',
            evidence_id: null,
            audit_event_id: null,
            previous_status: 'UNDER_INSPECTION',
            new_status: 'ACCEPTED',
            reason: null,
            comments: 'All Cycle 2 defects cleared',
          },
        ],
      })
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    await user.click(
      within((await screen.findByText('WP-TL-01')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )
    await user.click(await screen.findByRole('tab', { name: /history/i }))

    expect(await screen.findByText(/Inspection Timeline \(Read-Only\)/i)).toBeInTheDocument()
    expect(await screen.findByText(/2 cycle\(s\) · 3 event\(s\)/i)).toBeInTheDocument()
    expect(screen.getByText('Operation')).toBeInTheDocument()
    expect(screen.getByText('Evidence submission')).toBeInTheDocument()
    expect(screen.getByText('Human decision')).toBeInTheDocument()
    expect(screen.getByText(/By System \/ Unavailable/i)).toBeInTheDocument()
    expect(screen.getByText(/All Cycle 2 defects cleared/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Audit trail/i })).toHaveAttribute(
      'href',
      `/projects/${PROJECT_ID}/audit`,
    )

    // Switching to second work package resets timeline cleanly and surfaces API failure
    await user.click(screen.getByRole('link', { name: /back to work & schedule/i }))
    await user.click(
      within((await screen.findByText('WP-TL-02')).closest('tr')!).getByRole('button', {
        name: /^open /i,
      }),
    )
    await user.click(await screen.findByRole('tab', { name: /history/i }))
    expect(await screen.findByText(/Unable to load inspection timeline\./i)).toBeInTheDocument()
  })

  it('allows CONTRACTOR_SUPERVISOR to assign a Field Engineer at creation and via row action modal, while locking execution states', async () => {
    const user = userEvent.setup()
    const readyWp: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-READY-ASSIGN',
      status: 'READY_TO_START',
      assigned_engineer_id: null,
      assigned_engineer_name: null,
    }
    const inProgWp: WorkPackageRead = {
      ...WP_2,
      id: WP_2_ID,
      title: 'WP-INPROG-LOCKED',
      status: 'IN_PROGRESS',
      assigned_engineer_id: 'fe-1',
      assigned_engineer_name: 'Arjun FE',
    }
    const doneWp: WorkPackageRead = {
      ...WP_1,
      id: WP_3_ID,
      title: 'WP-ACCEPTED-TERM',
      status: 'ACCEPTED',
      assigned_engineer_id: 'fe-1',
      assigned_engineer_name: 'Arjun FE',
    }
    stubBaselineApis('CONTRACTOR_SUPERVISOR', 'ACTIVE', [readyWp, inProgWp, doneWp])

    const fe1 = {
      user_id: 'fe-1',
      display_name: 'Arjun FE',
      email: 'arjun.fe@example.com',
      contractor_id: WP_1.contractor_id,
      contractor_name: 'Apex Civil Works',
    }
    const fe2 = {
      user_id: 'fe-2',
      display_name: 'Kavya FE',
      email: 'kavya.fe@example.com',
      contractor_id: WP_1.contractor_id,
      contractor_name: 'Apex Civil Works',
    }
    const feOtherCtr = {
      user_id: 'fe-other',
      display_name: 'Other Ctr FE',
      email: 'other.fe@example.com',
      contractor_id: 'other-contractor-id',
      contractor_name: 'Beta Infra',
    }
    vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({
      items: [fe1, fe2, feOtherCtr],
    })

    const submitSpy = vi.spyOn(workPackageApi, 'submitRequest').mockResolvedValue({
      work_package: {
        ...readyWp,
        title: 'WP-NEW-ASSIGNED',
        assigned_engineer_id: fe1.user_id,
        assigned_engineer_name: fe1.display_name,
      },
      reservation: RESERVATION_1,
      conflict_check: { outcome: 'CLEAR', reason_code: null, conflicts: [] },
    })

    const assignSpy = vi.spyOn(workPackageApi, 'assignEngineer').mockResolvedValue({
      work_package: {
        ...readyWp,
        assigned_engineer_id: fe2.user_id,
        assigned_engineer_name: fe2.display_name,
      },
      previous_assigned_engineer_id: null,
      assigned_engineer_id: fe2.user_id,
      mutation_status: 'ASSIGNED',
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    const table = await screen.findByRole('table')
    const readyRow = within(table).getByText('WP-READY-ASSIGN').closest('tr') as HTMLElement
    expect(within(readyRow).getByText('Unassigned engineer')).toBeInTheDocument()

    const inProgRow = within(table).getByText('WP-INPROG-LOCKED').closest('tr') as HTMLElement
    expect(within(inProgRow).getByText('Arjun FE')).toBeInTheDocument()
    expect(within(inProgRow).getByText('Assignment locked')).toBeInTheDocument()
    expect(within(inProgRow).queryByRole('button', { name: /assign engineer/i })).not.toBeInTheDocument()

    const doneRow = within(table).getByText('WP-ACCEPTED-TERM').closest('tr') as HTMLElement
    expect(within(doneRow).queryByRole('button', { name: /assign engineer/i })).not.toBeInTheDocument()

    // Create new work package with FE1 selected inside Request Work drawer
    await user.click(screen.getByRole('button', { name: /request work/i }))
    await user.type(screen.getByLabelText(/work-package title/i), 'WP-NEW-ASSIGNED')
    await user.selectOptions(screen.getByLabelText(/active work zone/i), ZONE_1_ID)
    await user.selectOptions(screen.getByLabelText(/active activity/i), ACT_CABLE_ID)
    await user.selectOptions(screen.getByLabelText(/assigned field engineer \(optional\)/i), fe1.user_id)
    await user.type(screen.getByLabelText(/planned start/i), '2026-12-08T10:00')
    await user.type(screen.getByLabelText(/planned end/i), '2026-12-08T14:00')
    await user.click(screen.getByRole('button', { name: /create work package/i }))

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(PROJECT_ID, {
        title: 'WP-NEW-ASSIGNED',
        description: null,
        work_zone_id: ZONE_1_ID,
        activity_type_id: ACT_CABLE_ID,
        assigned_engineer_id: fe1.user_id,
        planned_start_at: '2026-12-08T04:30:00.000Z',
        planned_end_at: '2026-12-08T08:30:00.000Z',
      })
    })
    await user.click(screen.getByRole('button', { name: /^Close$/i }))

    // Open Assign modal on READY_TO_START package, ensure cross-contractor FE is filtered out
    await user.click(within(readyRow).getByRole('button', { name: /^Assign engineer$/i }))
    const dialog = screen
      .getByRole('heading', { name: /^Assign Field Engineer$/i, hidden: true })
      .closest('dialog') as HTMLElement
    const selectInModal = within(dialog).getByLabelText(/field engineer/i)
    expect(within(selectInModal).getByRole('option', { name: /unassigned/i })).toBeInTheDocument()
    expect(within(selectInModal).queryByRole('option', { name: /other ctr fe/i })).not.toBeInTheDocument()

    await user.selectOptions(selectInModal, fe2.user_id)
    await user.click(within(dialog).getByRole('button', { name: /save assignment/i }))

    await waitFor(() => {
      expect(assignSpy).toHaveBeenCalledWith(PROJECT_ID, WP_1_ID, {
        assigned_engineer_id: fe2.user_id,
        reason: null,
      })
    })
    expect(await screen.findByText(/Assigned Kavya FE to "WP-READY-ASSIGN"\./i)).toBeInTheDocument()
  })

  it('requires non-blank reason and disallows unassignment during REWORK_REQUIRED reassignment', async () => {
    const user = userEvent.setup()
    const reworkWp: WorkPackageRead = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-REWORK-ASSIGN',
      status: 'REWORK_REQUIRED',
      assigned_engineer_id: 'fe-1',
      assigned_engineer_name: 'Arjun FE',
    }
    stubBaselineApis('PROJECT_ADMINISTRATOR', 'ACTIVE', [reworkWp])

    const fe1 = {
      user_id: 'fe-1',
      display_name: 'Arjun FE',
      email: 'arjun.fe@example.com',
      contractor_id: WP_1.contractor_id,
      contractor_name: 'Apex Civil Works',
    }
    const fe2 = {
      user_id: 'fe-2',
      display_name: 'Kavya FE',
      email: 'kavya.fe@example.com',
      contractor_id: WP_1.contractor_id,
      contractor_name: 'Apex Civil Works',
    }
    vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({ items: [fe1, fe2] })
    const assignSpy = vi.spyOn(workPackageApi, 'assignEngineer').mockResolvedValue({
      work_package: {
        ...reworkWp,
        assigned_engineer_id: fe2.user_id,
        assigned_engineer_name: fe2.display_name,
      },
      previous_assigned_engineer_id: fe1.user_id,
      assigned_engineer_id: fe2.user_id,
      mutation_status: 'ASSIGNED',
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    const table = await screen.findByRole('table')
    const row = within(table).getByText('WP-REWORK-ASSIGN').closest('tr') as HTMLElement
    await user.click(within(row).getByRole('button', { name: /^Reassign engineer$/i }))

    const dialog = screen
      .getByRole('heading', { name: /reassign field engineer \(rework\)/i, hidden: true })
      .closest('dialog') as HTMLElement
    const selectInModal = within(dialog).getByLabelText(/field engineer/i)
    expect(within(selectInModal).queryByRole('option', { name: /^Unassigned$/i })).not.toBeInTheDocument()

    await user.selectOptions(selectInModal, fe2.user_id)
    await user.click(within(dialog).getByRole('button', { name: /save assignment/i }))
    expect(
      await within(dialog).findByText(/reassignment reason is required when package is in REWORK_REQUIRED state/i),
    ).toBeInTheDocument()
    expect(assignSpy).not.toHaveBeenCalled()

    await user.type(within(dialog).getByLabelText(/reassignment reason/i), 'Night crew takeover')
    await user.click(within(dialog).getByRole('button', { name: /save assignment/i }))

    await waitFor(() => {
      expect(assignSpy).toHaveBeenCalledWith(PROJECT_ID, WP_1_ID, {
        assigned_engineer_id: fe2.user_id,
        reason: 'Night crew takeover',
      })
    })
  })

  it('sends composite (zone_id, zone_mode=STATIC) on work requests when project operates in STATIC zone mode', async () => {
    const user = userEvent.setup()
    stubBaselineApis('CONTRACTOR_SUPERVISOR', 'ACTIVE', [
      { ...WP_2, assigned_zone_mode: 'STATIC', zone_code: 'WARD-01' },
    ])
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      id: PROJECT_ID,
      name: 'Static Corridor Package',
      description: 'Static corridor',
      status: 'ACTIVE',
      zone_mode: 'STATIC',
      created_by: SAMPLE_USER.id,
      my_role_code: 'CONTRACTOR_SUPERVISOR',
      my_contractor_id: WP_1.contractor_id,
      my_permissions: [
        'activity:read',
        'contractor:read',
        'membership:read',
        'project:read',
        'reservation:create',
        'reservation:read',
        'work_package:create',
        'work_package:read',
        'work_zone:read',
      ],
      active_contractor_count: 1,
      active_member_count: 2,
      created_at: '2026-12-03T10:00:00Z',
      updated_at: '2026-12-03T10:00:00Z',
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      project_zone_mode: 'STATIC',
      resolved_mode: 'STATIC',
      features: [
        {
          ...ZONE_1,
          properties: {
            ...ZONE_1.properties,
            zone_mode: 'STATIC',
            zone_code: 'WARD-01',
            name: 'Static Ward 01',
          },
        },
      ],
    })
    const submitSpy = vi.spyOn(workPackageApi, 'submitRequest').mockResolvedValueOnce({
      work_package: {
        ...WP_2,
        assigned_zone_mode: 'STATIC',
        zone_id: ZONE_1_ID,
        zone_code: 'WARD-01',
        work_zone_name: 'Static Ward 01',
      },
      reservation: {
        ...RESERVATION_1,
        assigned_zone_mode: 'STATIC',
        zone_id: ZONE_1_ID,
        work_zone_name: 'Static Ward 01',
      },
      conflict_check: {
        outcome: 'CLEAR',
        reason_code: null,
        conflicts: [],
      },
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    expect(await screen.findAllByText(/Static Zone Mode/i)).not.toHaveLength(0)

    await user.click(screen.getByRole('button', { name: /request work/i }))
    await user.type(screen.getByLabelText(/work-package title/i), 'WP-STATIC-001')
    await user.selectOptions(screen.getByLabelText(/active work zone/i), ZONE_1_ID)
    await user.selectOptions(screen.getByLabelText(/active activity/i), ACT_CABLE_ID)
    await user.type(screen.getByLabelText(/planned start/i), '2026-12-08T10:00')
    await user.type(screen.getByLabelText(/planned end/i), '2026-12-08T14:00')
    await user.click(screen.getByRole('button', { name: /create work package/i }))

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(PROJECT_ID, {
        title: 'WP-STATIC-001',
        description: null,
        zone_id: ZONE_1_ID,
        zone_mode: 'STATIC',
        activity_type_id: ACT_CABLE_ID,
        planned_start_at: '2026-12-08T04:30:00.000Z',
        planned_end_at: '2026-12-08T08:30:00.000Z',
      })
    })
  })

  it('recovers a REQUESTED work package by reserving an alternative slot without creating duplicates', async () => {
    const user = userEvent.setup()
    const requestedPkg = {
      ...WP_2,
      id: WP_2_ID,
      title: 'WP-RECOVERY-001',
      status: 'REQUESTED' as const,
      contractor_id: WP_1.contractor_id,
      planned_start_at: '2026-12-09T03:30:00Z',
      planned_end_at: '2026-12-09T07:30:00Z',
    }
    const reservedPkg = {
      ...WP_1,
      id: WP_1_ID,
      title: 'WP-ALREADY-READY',
      status: 'READY_TO_START' as const,
    }
    stubBaselineApis('CONTRACTOR_SUPERVISOR', 'ACTIVE', [requestedPkg, reservedPkg])

    const checkSpy = vi.spyOn(workPackageApi, 'checkAvailability').mockResolvedValueOnce({
      outcome: 'CLEAR',
      reason_code: null,
      conflicts: [],
      is_advisory: true,
    })
    const reserveSpy = vi.spyOn(workPackageApi, 'reserveExistingSlot').mockResolvedValueOnce({
      work_package: {
        ...requestedPkg,
        status: 'READY_TO_START',
        planned_start_at: '2026-12-09T08:30:00Z',
        planned_end_at: '2026-12-09T11:30:00Z',
      },
      reservation: {
        ...RESERVATION_1,
        work_package_id: WP_2_ID,
        start_at: '2026-12-09T08:30:00Z',
        end_at: '2026-12-09T11:30:00Z',
      },
      conflict_check: {
        outcome: 'CLEAR',
        reason_code: null,
        conflicts: [],
      },
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/coordination`)

    const requestedRow = (await screen.findByText('WP-RECOVERY-001')).closest('tr')!
    const readyRow = (await screen.findByText('WP-ALREADY-READY')).closest('tr')!
    expect(within(readyRow).queryByRole('button', { name: /reserve slot/i })).not.toBeInTheDocument()

    await user.click(within(requestedRow).getByRole('button', { name: /reserve slot/i }))

    const dialog = screen.getByRole('dialog', { name: /reserve slot for work package/i })
    const startInput = within(dialog).getByLabelText(/planned start/i)
    const endInput = within(dialog).getByLabelText(/planned end/i)
    await user.clear(startInput)
    await user.type(startInput, '2026-12-09T14:00')
    await user.clear(endInput)
    await user.type(endInput, '2026-12-09T17:00')

    await user.click(within(dialog).getByRole('button', { name: /check availability/i }))
    expect(await within(dialog).findByText(/availability preview — clear/i)).toBeInTheDocument()
    expect(checkSpy).toHaveBeenCalledTimes(1)

    await user.click(within(dialog).getByRole('button', { name: /confirm slot reservation/i }))
    await waitFor(() => {
      expect(reserveSpy).toHaveBeenCalledWith(PROJECT_ID, WP_2_ID, {
        work_zone_id: requestedPkg.work_zone_id,
        activity_type_id: requestedPkg.activity_type_id,
        planned_start_at: '2026-12-09T08:30:00.000Z',
        planned_end_at: '2026-12-09T11:30:00.000Z',
      })
    })
  })
})
