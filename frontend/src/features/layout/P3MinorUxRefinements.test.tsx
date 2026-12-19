import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { AuthContext } from '../../hooks/useAuth'
import { ProtectedRoute } from '../../routes/ProtectedRoute'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse, ProjectSummary } from '../../types/project'
import { LoginPage } from '../auth/LoginPage'
import { MyWorkspacePage } from '../dashboard/MyWorkspacePage'
import { PlatformAdminPage } from '../platform-admin/PlatformAdminPage'
import { SpatialAnalysisPage } from '../spatial-analysis/SpatialAnalysisPage'
import { WorkZonesPage } from '../work-zones/WorkZonesPage'

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const ZONE_ID = '22222222-2222-4222-8222-222222222222'

const PLATFORM_USER: UserPublic = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'platform@infrapulse.example.com',
  display_name: 'Root Platform Admin',
  is_active: true,
  is_platform_admin: true,
  platform_roles: ['PLATFORM_ADMINISTRATOR'],
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

const ASSIGNED_ADMIN_ID = 'aaaaaaa1-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const ELIGIBLE_ADMIN_ID = 'aaaaaaa2-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const INACTIVE_USER_ID = 'aaaaaaa3-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const PENDING_INVITE_USER_ID = 'aaaaaaa4-aaaa-4aaa-8aaa-aaaaaaaaaaaa'

const SAMPLE_PROJECT_DETAIL: ProjectDetailResponse = {
  id: PROJECT_ID,
  name: 'Corridor West',
  description: 'Subsurface coordination corridor',
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  created_by: PLATFORM_USER.id,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  my_role_code: 'PROJECT_ADMINISTRATOR',
  my_contractor_id: null,
  my_permissions: [
    'project:read',
    'project:manage',
    'work_zone:read',
    'work_zone:manage',
    'work_package:read',
    'reservation:read',
    'contractor:read',
    'membership:read',
    'audit:read',
  ],
  active_member_count: 2,
  active_contractor_count: 1,
}

const SAMPLE_PROJECT_SUMMARY: ProjectSummary = {
  id: PROJECT_ID,
  name: 'Corridor West',
  description: 'Subsurface coordination corridor',
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  my_role_code: 'PROJECT_ADMINISTRATOR',
  active_contractor_count: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

function renderWithAuth(
  ui: React.ReactNode,
  {
    user = PLATFORM_USER,
    isAuthenticated = true,
    isInitializing = false,
    initialEntries = ['/'],
  }: {
    user?: UserPublic | null
    isAuthenticated?: boolean
    isInitializing?: boolean
    initialEntries?: string[]
  } = {},
) {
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
          user,
          accessToken: isAuthenticated ? 'tok' : null,
          isAuthenticated,
          isInitializing,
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
          <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
        </ToastProvider>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('P3 Minor UX Refinements (UX-E2E-016)', () => {
  it('P3-A: LoginPage shows collapsible five-role guide and verified recovery note without fake reset links', async () => {
    const user = userEvent.setup()
    renderWithAuth(<LoginPage />, {
      user: null,
      isAuthenticated: false,
      initialEntries: ['/login'],
    })

    // Primary sign-in action remains immediately visible; guide is collapsed by default
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    const summary = screen.getByText('Understanding InfraPulse roles')
    const details = summary.closest('details')
    expect(details).not.toHaveAttribute('open')

    // Verified invitation link exists; no fake password reset link
    expect(screen.getByRole('link', { name: /Accept an invitation/i })).toHaveAttribute(
      'href',
      '/invitations/accept',
    )
    expect(screen.queryByRole('link', { name: /forgot|reset password/i })).not.toBeInTheDocument()

    // Expand disclosure via user click and confirm all 5 roles without raw permission codes
    await user.click(summary)
    expect(details).toHaveAttribute('open')
    expect(within(details!).getByText('Platform Administrator')).toBeInTheDocument()
    expect(within(details!).getByText('Project Administrator')).toBeInTheDocument()
    expect(within(details!).getByText('Contractor Supervisor')).toBeInTheDocument()
    expect(within(details!).getByText('Field Engineer')).toBeInTheDocument()
    expect(within(details!).getByText('Quality Inspector')).toBeInTheDocument()
    expect(details!.textContent).not.toMatch(/membership:read|work_zone:manage|PLATFORM_ADMINISTRATOR/)
    expect(
      screen.getByText(/Contact your Project Administrator or Platform Administrator/i),
    ).toBeInTheDocument()
  })

  it('P3-B: shows neutral resolving state (no card skeleton flash) for zero-membership Platform Admin and handles API errors distinctly', async () => {
    let resolveProjects!: (val: {
      items: ProjectSummary[]
      total: number
      limit: number
      offset: number
      isTruncated: boolean
    }) => void
    const pendingPromise = new Promise<{
      items: ProjectSummary[]
      total: number
      limit: number
      offset: number
      isTruncated: boolean
    }>((res) => {
      resolveProjects = res
    })
    vi.spyOn(projectApi, 'listAll').mockReturnValueOnce(pendingPromise)

    renderWithAuth(
      <Routes>
        <Route path="/" element={<MyWorkspacePage />} />
        <Route path="/platform-admin" element={<div>Platform Admin Landing</div>} />
      </Routes>,
      { user: PLATFORM_USER, initialEntries: ['/'] },
    )

    // Neutral resolution state shown while loading — NOT 3 project-workspace skeleton cards
    expect(screen.getByLabelText('Resolving destination')).toBeInTheDocument()
    expect(screen.queryByLabelText('Loading My Workspace')).not.toBeInTheDocument()
    expect(screen.getByText('Preparing your workspace...')).toBeInTheDocument()

    resolveProjects({ items: [], total: 0, limit: 100, offset: 0, isTruncated: false })
    expect(await screen.findByText('Platform Admin Landing')).toBeInTheDocument()
    cleanup()

    // Platform Admin WITH an active project membership keeps access to their workspace
    vi.spyOn(projectApi, 'listAll').mockResolvedValueOnce({
      items: [SAMPLE_PROJECT_SUMMARY],
      total: 1,
      limit: 100,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT_DETAIL)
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

    renderWithAuth(
      <Routes>
        <Route path="/" element={<MyWorkspacePage />} />
        <Route path="/platform-admin" element={<div>Platform Admin Landing</div>} />
      </Routes>,
      { user: PLATFORM_USER, initialEntries: ['/'] },
    )
    expect(await screen.findByLabelText('Project Overview workspace')).toBeInTheDocument()
    expect(screen.queryByText('Platform Admin Landing')).not.toBeInTheDocument()
    cleanup()

    // Failed membership API never redirects Platform Admin to /platform-admin
    vi.spyOn(projectApi, 'listAll').mockRejectedValueOnce(
      new ApiError(500, 'SERVER_ERROR', 'Temporary outage'),
    )
    renderWithAuth(
      <Routes>
        <Route path="/" element={<MyWorkspacePage />} />
        <Route path="/platform-admin" element={<div>Platform Admin Landing</div>} />
      </Routes>,
      { user: PLATFORM_USER, initialEntries: ['/'] },
    )
    expect(await screen.findByText('Unable to Load Workspace')).toBeInTheDocument()
    expect(screen.queryByText('Platform Admin Landing')).not.toBeInTheDocument()
    cleanup()

    // ProtectedRoute renders neutral restoring indicator while isInitializing
    renderWithAuth(
      <Routes>
        <Route element={<ProtectedRoute />}>
          <Route path="/" element={<div>Protected</div>} />
        </Route>
      </Routes>,
      { user: null, isAuthenticated: false, isInitializing: true, initialEntries: ['/'] },
    )
    expect(screen.getByLabelText('Restoring session')).toBeInTheDocument()
    expect(screen.getByText('Restoring authenticated session...')).toBeInTheDocument()
  })

  it('P3-C: filters already-assigned admins, inactive users, and self from appropriate dropdowns while keeping multi-project admins and empty states', async () => {
    const user = userEvent.setup()
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [
        {
          id: PROJECT_ID,
          name: 'Corridor West',
          description: 'Utility upgrades',
          status: 'ACTIVE',
          created_by: PLATFORM_USER.id,
          active_admin_count: 1,
          active_contractor_count: 0,
          active_member_count: 1,
          pending_invitation_count: 1,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'getProject').mockResolvedValue({
      project: {
        id: PROJECT_ID,
        name: 'Corridor West',
        description: 'Utility upgrades',
        status: 'ACTIVE',
        created_by: PLATFORM_USER.id,
        active_admin_count: 1,
        active_contractor_count: 0,
        active_member_count: 1,
        pending_invitation_count: 1,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
      project_admins: [
        {
          membership_id: 'mem-1',
          user_id: ASSIGNED_ADMIN_ID,
          user_email: 'already.assigned@example.com',
          user_display_name: 'Already Assigned Admin',
          is_active: true,
          assigned_at: '2026-12-01T00:00:00Z',
        },
      ],
      invitations: [
        {
          id: 'inv-1',
          invited_email: 'pending.user@example.com',
          role_code: 'PROJECT_ADMINISTRATOR',
          status: 'PENDING',
          expires_at: '2026-12-31T00:00:00Z',
          created_at: '2026-12-01T00:00:00Z',
          accepted_at: null,
          revoked_at: null,
        },
      ],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({
      items: [
        {
          id: PLATFORM_USER.id,
          email: PLATFORM_USER.email,
          display_name: PLATFORM_USER.display_name,
          is_active: true,
          is_platform_admin: true,
          created_at: '2026-12-01T00:00:00Z',
        },
        {
          id: ASSIGNED_ADMIN_ID,
          email: 'already.assigned@example.com',
          display_name: 'Already Assigned Admin',
          is_active: true,
          is_platform_admin: false,
          created_at: '2026-12-01T00:00:00Z',
        },
        {
          id: ELIGIBLE_ADMIN_ID,
          email: 'eligible.other@example.com',
          display_name: 'Eligible Multi-Project Admin',
          is_active: true,
          is_platform_admin: false,
          created_at: '2026-12-01T00:00:00Z',
        },
        {
          id: INACTIVE_USER_ID,
          email: 'inactive@example.com',
          display_name: 'Inactive User',
          is_active: false,
          is_platform_admin: false,
          created_at: '2026-12-01T00:00:00Z',
        },
        {
          id: PENDING_INVITE_USER_ID,
          email: 'pending.user@example.com',
          display_name: 'Pending Invite User',
          is_active: true,
          is_platform_admin: false,
          created_at: '2026-12-01T00:00:00Z',
        },
      ],
      total: 5,
    })

    renderWithAuth(<PlatformAdminPage />, {
      user: PLATFORM_USER,
      initialEntries: ['/platform-admin'],
    })

    // 1. Existing project admin assignment dropdown excludes already-assigned & inactive, annotates pending invite
    const assignSelect = (await screen.findByLabelText(
      /Assign existing active user/i,
    )) as HTMLSelectElement
    const assignOptions = Array.from(assignSelect.options).map((o) => o.text)
    expect(assignOptions.some((t) => t.includes('Already Assigned Admin'))).toBe(false)
    expect(assignOptions.some((t) => t.includes('Inactive User'))).toBe(false)
    expect(assignOptions.some((t) => t.includes('Eligible Multi-Project Admin'))).toBe(true)
    expect(assignOptions.some((t) => t.includes('Pending Invite User') && t.includes('pending invite'))).toBe(true)

    // 2. Create Project initial PA dropdown excludes self & inactive while keeping multi-project admins
    await user.click(screen.getByRole('button', { name: /\+ Create Project/i }))
    const createSelect = (await screen.findByLabelText(
      /Initial Project Administrator \*/i,
    )) as HTMLSelectElement
    const createOptions = Array.from(createSelect.options).map((o) => o.text)
    expect(createOptions.some((t) => t.includes(PLATFORM_USER.display_name))).toBe(false)
    expect(createOptions.some((t) => t.includes('Inactive User'))).toBe(false)
    expect(createOptions.some((t) => t.includes('Eligible Multi-Project Admin'))).toBe(true)
    expect(createOptions.some((t) => t.includes('Already Assigned Admin'))).toBe(true)
  })

  it('P3-D: removes redundant Work Zones button on SpatialAnalysisPage while preserving ProjectSubNav and contextual WorkZones handoff', async () => {
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT_DETAIL)
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [SAMPLE_PROJECT_SUMMARY],
      total: 1,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          id: ZONE_ID,
          geometry: {
            type: 'MultiPolygon',
            coordinates: [
              [
                [
                  [80.27, 13.08],
                  [80.272, 13.08],
                  [80.272, 13.082],
                  [80.27, 13.082],
                  [80.27, 13.08],
                ],
              ],
            ],
          },
          properties: {
            id: ZONE_ID,
            project_id: PROJECT_ID,
            name: 'West Trench A',
            status: 'ACTIVE',
            suspension_reason: null,
            created_by: PLATFORM_USER.id,
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        },
      ],
    })
    vi.spyOn(workZoneApi, 'listStaticZones').mockResolvedValue({
      project_id: PROJECT_ID,
      project_zone_mode: 'DYNAMIC',
      items: [],
      total: 0,
      active_count: 0,
    })

    renderWithAuth(
      <Routes>
        <Route path="/projects/:projectId/spatial-analysis" element={<SpatialAnalysisPage />} />
        <Route path="/projects/:projectId/work-zones" element={<WorkZonesPage />} />
      </Routes>,
      { initialEntries: [`/projects/${PROJECT_ID}/spatial-analysis`] },
    )

    // Sub-nav keeps the single canonical Zone Registry & Map link; header no longer duplicates it
    expect(await screen.findByRole('link', { name: 'Zone Registry & Map' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /^Work Zones$/i })).not.toBeInTheDocument()
    // Zone dropdown option uses readable status label
    await waitFor(() => {
      expect(screen.getByRole('option', { name: 'West Trench A (Active)' })).toBeInTheDocument()
    })

    // Navigate via sub-nav to Work Zones -> contextual Analyze Selected Zone appears when zone selected
    await userEvent.setup().click(screen.getByRole('link', { name: 'Zone Registry & Map' }))
    const analyzeLink = await screen.findByRole('link', { name: /Analyze Selected Zone/i })
    expect(analyzeLink).toHaveAttribute(
      'href',
      `/projects/${PROJECT_ID}/spatial-analysis?zoneId=${ZONE_ID}`,
    )
  })
})
