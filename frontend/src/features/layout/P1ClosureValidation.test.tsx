import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { activityApi } from '../../services/activityApi'
import { authApi } from '../../services/authApi'
import { platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse, ProjectSummary } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const ZONE_ID = '33333333-3333-4333-8333-333333333333'
const CTR_ID = '44444444-4444-4444-8444-444444444444'
const USER_ID = '11111111-1111-4111-8111-111111111111'

const ADMIN_USER: UserPublic = {
  id: USER_ID,
  email: 'pa@infrapulse.example.com',
  display_name: 'Primary PA',
  is_active: true,
  is_platform_admin: false,
  platform_roles: [],
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const PLATFORM_ADMIN_USER: UserPublic = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'platformadmin@infrapulse.example.com',
  display_name: 'Platform Admin',
  is_active: true,
  is_platform_admin: true,
  platform_roles: ['PLATFORM_ADMINISTRATOR'],
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

function makeProjectSummary(
  id: string,
  name: string,
  role: ProjectSummary['my_role_code'] = 'PROJECT_ADMINISTRATOR',
): ProjectSummary {
  return {
    id,
    name,
    description: `${name} corridor`,
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    my_role_code: role,
    active_contractor_count: 2,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  }
}

function makeProjectDetail(
  perms: string[],
  role: ProjectDetailResponse['my_role_code'],
): ProjectDetailResponse {
  return {
    ...makeProjectSummary(PROJECT_ID, 'OMR Utility Corridor', role),
    created_by: USER_ID,
    my_contractor_id: null,
    my_permissions: perms,
    active_member_count: 4,
  }
}

function makeWp(idx: number, status: WorkPackageRead['status']): WorkPackageRead {
  return {
    id: `77777777-7777-4777-8777-${String(idx).padStart(12, '0')}`,
    project_id: PROJECT_ID,
    contractor_id: CTR_ID,
    contractor_name: 'Alpha Civil Works',
    work_zone_id: ZONE_ID,
    work_zone_name: 'Zone A',
    zone_code: 'ZA-01',
    assigned_zone_mode: 'DYNAMIC',
    activity_type_id: '55555555-5555-4555-8555-555555555555',
    activity_code: 'ROAD_CUTTING',
    activity_name: 'Road Cutting',
    assigned_engineer_id: USER_ID,
    assigned_engineer_name: 'Demo Field Engineer',
    title: `Package ${idx}`,
    description: 'Corridor task',
    status,
    planned_start_at: '2026-12-07T03:30:00Z',
    planned_end_at: '2026-12-07T07:30:00Z',
    created_by: USER_ID,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-05T10:00:00Z',
  }
}

describe('P1 Fourth Closure Validation Contracts', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('enforces least-privilege Zones & Analysis tab visibility in ProjectSubNav', () => {
    const { rerender } = render(
      <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}`]}>
        <ProjectSubNav
          project={makeProjectDetail(['project:read'], 'FIELD_ENGINEER')}
          activeSection="overview"
        />
      </MemoryRouter>,
    )

    expect(screen.queryByRole('link', { name: 'Zones & Analysis' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Work & Schedule' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Audit' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Team & Standards' })).toHaveAttribute(
      'href',
      `/projects/${PROJECT_ID}/activities`,
    )

    rerender(
      <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/work-zones`]}>
        <ProjectSubNav
          project={makeProjectDetail(['project:read', 'work_zone:read'], 'FIELD_ENGINEER')}
          activeSection="zones"
        />
      </MemoryRouter>,
    )

    expect(screen.getByRole('link', { name: 'Zones & Analysis' })).toHaveAttribute(
      'href',
      `/projects/${PROJECT_ID}/work-zones`,
    )
    expect(screen.getByRole('link', { name: 'Spatial Analysis' })).toHaveAttribute(
      'href',
      `/projects/${PROJECT_ID}/spatial-analysis`,
    )
  })

  it('aggregates complete >200 work packages for Project Administrator and Quality Inspector metrics', async () => {
    const user = userEvent.setup()
    // 250 packages: 0..199 ACCEPTED, 200..229 UNDER_INSPECTION (30), 230..244 BLOCKED (15), 245..249 REWORK_REQUIRED (5)
    const allPackages: WorkPackageRead[] = Array.from({ length: 250 }, (_, idx) => {
      if (idx < 200) return makeWp(idx, 'ACCEPTED')
      if (idx < 230) return makeWp(idx, 'UNDER_INSPECTION')
      if (idx < 245) return makeWp(idx, 'BLOCKED')
      return makeWp(idx, 'REWORK_REQUIRED')
    })

    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-pa-250',
      token_type: 'bearer',
      expires_in: 1800,
      user: ADMIN_USER,
    })
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [makeProjectSummary(PROJECT_ID, 'OMR Utility Corridor', 'PROJECT_ADMINISTRATOR')],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue(
      makeProjectDetail(
        ['project:read', 'project:manage', 'work_package:read', 'work_zone:read'],
        'PROJECT_ADMINISTRATOR',
      ),
    )
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [] })
    vi.spyOn(activityApi, 'listActivities').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({ items: [], total: 0 })

    const listWpSpy = vi
      .spyOn(workPackageApi, 'listWorkPackages')
      .mockImplementation(async (_pid, params) => {
        const limit = params?.limit ?? 50
        const offset = params?.offset ?? 0
        return {
          items: allPackages.slice(offset, offset + limit),
          total: allPackages.length,
          limit,
          offset,
        }
      })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await user.type(await screen.findByLabelText(/email address/i), ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(await screen.findByRole('heading', { name: 'Project Overview' })).toBeInTheDocument()
    // Items 200..249 live on page 2 (offset=200); metrics MUST reflect all 250 items rather than 0!
    await waitFor(() => {
      const strip = screen.getByRole('region', { name: 'Operational summary' })
      expect(within(strip).getByText('250')).toBeInTheDocument()
      expect(within(strip).getByText('30')).toBeInTheDocument()
      expect(within(strip).getByText('15')).toBeInTheDocument()
      expect(within(strip).getByText('5')).toBeInTheDocument()
    })
    expect(listWpSpy).toHaveBeenCalledWith(PROJECT_ID, { limit: 200 })
    expect(listWpSpy).toHaveBeenCalledWith(PROJECT_ID, { limit: 200, offset: 200 })
  })

  it('supports >50 project pagination controls on ProjectsListPage', async () => {
    const user = userEvent.setup()
    const projects = Array.from({ length: 55 }, (_, idx) =>
      makeProjectSummary(`22222222-2222-4222-8222-${String(idx).padStart(12, '0')}`, `Corridor ${idx + 1}`),
    )

    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-proj-pages',
      token_type: 'bearer',
      expires_in: 1800,
      user: ADMIN_USER,
    })
    const listSpy = vi
      .spyOn(projectApi, 'list')
      .mockImplementation(async (params) => {
        const limit = params?.limit ?? 50
        const offset = params?.offset ?? 0
        return {
          items: projects.slice(offset, offset + limit),
          total: projects.length,
          limit,
          offset,
        }
      })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/projects']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await user.type(await screen.findByLabelText(/email address/i), ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(await screen.findByText('Showing 1–50 of 55 project(s)')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    const nextBtn = screen.getByRole('button', { name: 'Next' })
    expect(nextBtn).toBeEnabled()

    await user.click(nextBtn)
    expect(await screen.findByText('Showing 51–55 of 55 project(s)')).toBeInTheDocument()
    expect(screen.getByText('Corridor 55')).toBeInTheDocument()
    expect(listSpy).toHaveBeenCalledWith({ status: '', limit: 50, offset: 50 })
  })

  it('prevents double-submission on PlatformAdminPage destructive confirmation dialog', async () => {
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

    const user = userEvent.setup()
    let resolveArchive!: (value: Awaited<ReturnType<typeof platformApi.archiveProject>>) => void
    const pendingArchive = new Promise<Awaited<ReturnType<typeof platformApi.archiveProject>>>(
      (resolve) => {
        resolveArchive = resolve
      },
    )

    const proj = {
      id: PROJECT_ID,
      name: 'Corridor Slow Archive',
      description: null,
      status: 'ACTIVE' as const,
      created_by: PLATFORM_ADMIN_USER.id,
      active_admin_count: 1,
      active_contractor_count: 0,
      active_member_count: 1,
      pending_invitation_count: 0,
      created_at: '2026-12-08T10:00:00Z',
      updated_at: '2026-12-08T10:00:00Z',
    }

    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-platform-double',
      token_type: 'bearer',
      expires_in: 1800,
      user: PLATFORM_ADMIN_USER,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [proj],
      total: 1,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'getProject').mockResolvedValue({
      project: proj,
      project_admins: [],
      invitations: [],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    })
    const archiveSpy = vi
      .spyOn(platformApi, 'archiveProject')
      .mockReturnValue(pendingArchive)

    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/platform-admin']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await user.type(await screen.findByLabelText(/email address/i), PLATFORM_ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    await user.click(await screen.findByRole('button', { name: 'Archive Project' }))
    const dlg = await screen.findByRole('dialog')
    const confirmBtn = within(dlg).getByRole('button', { name: 'Confirm archive' })
    const cancelBtn = within(dlg).getByRole('button', { name: 'Cancel' })

    await user.click(confirmBtn)
    await waitFor(() => expect(archiveSpy).toHaveBeenCalledTimes(1))
    expect(within(dlg).getByRole('button', { name: 'Archiving...' })).toBeDisabled()
    expect(cancelBtn).toBeDisabled()

    // Second click while pending is ignored
    await user.click(within(dlg).getByRole('button', { name: 'Archiving...' }))
    expect(archiveSpy).toHaveBeenCalledTimes(1)

    resolveArchive({
      project: { ...proj, status: 'ARCHIVED' },
      project_admins: [],
      invitations: [],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    })

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
})
