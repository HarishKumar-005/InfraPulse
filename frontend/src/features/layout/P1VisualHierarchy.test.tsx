import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { authApi } from '../../services/authApi'
import { auditApi } from '../../services/auditApi'
import { membershipApi } from '../../services/membershipApi'
import { platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'

const ADMIN_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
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

function makeProjectDetail(perms: string[], role: ProjectDetailResponse['my_role_code']): ProjectDetailResponse {
  return {
    id: PROJECT_ID,
    name: 'OMR Corridor Utility Package',
    description: 'Utility coordination project',
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    created_by: ADMIN_USER.id,
    my_role_code: role,
    my_contractor_id: null,
    my_permissions: perms,
    active_contractor_count: 2,
    active_member_count: 4,
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-03T10:00:00Z',
  }
}

describe('P1 Fourth Visual Hierarchy, Navigation & Safety Contracts', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders an explicit 404 NotFoundPage on unknown routes instead of silently falling back to workspace', async () => {
    const user = userEvent.setup()
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: ADMIN_USER,
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/nonexistent/invalid-path']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await user.type(await screen.findByLabelText(/email address/i), ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(
      await screen.findByRole('heading', { name: /couldn’t find that infrapulse page/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /go to my workspace/i })).toHaveAttribute('href', '/')
    expect(screen.getByRole('link', { name: /browse projects/i })).toHaveAttribute('href', '/projects')
  })

  it('gates ProjectSubNav destinations strictly by backend project permissions', () => {
    const restrictedProject = makeProjectDetail(
      ['project:read', 'work_package:read', 'work_zone:read'],
      'FIELD_ENGINEER',
    )

    const { rerender } = render(
      <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}`]}>
        <ProjectSubNav project={restrictedProject} />
      </MemoryRouter>,
    )

    const nav = screen.getByRole('navigation', { name: 'Project sections' })
    expect(within(nav).getByRole('link', { name: 'Overview' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Work & Schedule' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Zones & Analysis' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Team & Standards' })).toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Audit' })).not.toBeInTheDocument()

    const auditProject = makeProjectDetail(
      ['project:read', 'work_package:read', 'work_zone:read', 'audit:read'],
      'PROJECT_ADMINISTRATOR',
    )
    rerender(
      <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/audit`]}>
        <ProjectSubNav project={auditProject} />
      </MemoryRouter>,
    )
    expect(within(screen.getByRole('navigation', { name: 'Project sections' })).getByRole('link', { name: 'Audit' })).toBeInTheDocument()
  })

  it('clears previous route location state on explicit Sign out so switching accounts lands cleanly on /', async () => {
    const user = userEvent.setup()
    vi.spyOn(authApi, 'login')
      .mockResolvedValueOnce({
        access_token: 'jwt-pa',
        token_type: 'bearer',
        expires_in: 1800,
        user: ADMIN_USER,
      })
      .mockResolvedValueOnce({
        access_token: 'jwt-platform',
        token_type: 'bearer',
        expires_in: 1800,
        user: PLATFORM_ADMIN_USER,
      })
    vi.spyOn(authApi, 'logout').mockResolvedValue({ message: 'Signed out' })
    vi.spyOn(projectApi, 'get').mockResolvedValue(
      makeProjectDetail(['project:read', 'audit:read', 'work_package:read'], 'PROJECT_ADMINISTRATOR'),
    )
    vi.spyOn(auditApi, 'listProjectEvents').mockResolvedValue({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
      available_actions: [],
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(membershipApi, 'list').mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/audit`]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    // User 1 signs in -> lands on requested /audit route
    await user.type(await screen.findByLabelText(/email address/i), ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))
    expect(await screen.findByRole('heading', { name: 'Audit Log' })).toBeInTheDocument()

    // Explicit sign out -> switching to Platform Admin must NOT bounce back into Project Audit
    await user.click(screen.getByRole('button', { name: /sign out/i }))
    expect(await screen.findByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()

    await user.type(await screen.findByLabelText(/email address/i), PLATFORM_ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Audit Log' })).not.toBeInTheDocument()
      expect(screen.getByRole('heading', { name: /^platform administration$/i })).toBeInTheDocument()
    })
  })

  it('requires explicit dialog confirmation before archiving projects or revoking platform admins and supports keyboard tab arrows', async () => {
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
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-platform',
      token_type: 'bearer',
      expires_in: 1800,
      user: PLATFORM_ADMIN_USER,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({ items: [], total: 0 })
    const proj = {
      id: PROJECT_ID,
      name: 'OMR Metro Corridor',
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
    const archiveSpy = vi.spyOn(platformApi, 'archiveProject').mockResolvedValue({
      project: { ...proj, status: 'ARCHIVED' },
      project_admins: [],
      invitations: [],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    })
    vi.spyOn(platformApi, 'listPlatformAdmins').mockResolvedValue({
      items: [
        {
          id: 'pa-1',
          user_id: PLATFORM_ADMIN_USER.id,
          user_email: PLATFORM_ADMIN_USER.email,
          user_display_name: PLATFORM_ADMIN_USER.display_name,
          user_is_active: true,
          role_code: 'PLATFORM_ADMINISTRATOR',
          is_active: true,
          assigned_by_user_id: null,
          assigned_at: '2026-12-08T10:00:00Z',
          deactivated_at: null,
        },
        {
          id: 'pa-2',
          user_id: ADMIN_USER.id,
          user_email: ADMIN_USER.email,
          user_display_name: ADMIN_USER.display_name,
          user_is_active: true,
          role_code: 'PLATFORM_ADMINISTRATOR',
          is_active: true,
          assigned_by_user_id: PLATFORM_ADMIN_USER.id,
          assigned_at: '2026-12-08T10:00:00Z',
          deactivated_at: null,
        },
      ],
      active_count: 2,
      total: 2,
    })
    const revokeSpy = vi.spyOn(platformApi, 'revokePlatformAdmin').mockResolvedValue({
      assignment: {
        id: 'pa-2',
        user_id: ADMIN_USER.id,
        user_email: ADMIN_USER.email,
        user_display_name: ADMIN_USER.display_name,
        user_is_active: true,
        role_code: 'PLATFORM_ADMINISTRATOR',
        is_active: false,
        assigned_by_user_id: PLATFORM_ADMIN_USER.id,
        assigned_at: '2026-12-08T10:00:00Z',
        deactivated_at: '2026-12-09T10:00:00Z',
      },
      mutation_status: 'DEACTIVATED',
      active_platform_admin_count: 1,
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/platform-admin']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await user.type(await screen.findByLabelText(/^Email/i), PLATFORM_ADMIN_USER.email)
    await user.type(screen.getByLabelText(/^Password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    await user.click(await screen.findByRole('button', { name: 'Archive Project' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('heading', { name: /archive project\?/i })).toBeInTheDocument()
    expect(archiveSpy).not.toHaveBeenCalled()
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(archiveSpy).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Archive Project' }))
    const confirmDialog = await screen.findByRole('dialog')
    await user.click(within(confirmDialog).getByRole('button', { name: 'Confirm archive' }))
    await waitFor(() => expect(archiveSpy).toHaveBeenCalledWith(PROJECT_ID))

    // Keyboard ArrowRight switches tab and moves focus cleanly
    const projectsTab = screen.getByRole('tab', { name: 'Projects & Onboarding' })
    projectsTab.focus()
    await user.keyboard('{ArrowRight}')
    const adminsTab = screen.getByRole('tab', { name: 'Platform Administrators' })
    expect(adminsTab).toHaveAttribute('aria-selected', 'true')
    expect(adminsTab).toHaveFocus()

    const revokeButtons = await screen.findAllByRole('button', { name: 'Revoke' })
    await user.click(revokeButtons[0])
    const revokeDlg = await screen.findByRole('dialog')
    expect(
      within(revokeDlg).getByRole('heading', { name: /revoke platform administrator\?/i }),
    ).toBeInTheDocument()
    expect(revokeSpy).not.toHaveBeenCalled()
    await user.click(within(revokeDlg).getByRole('button', { name: 'Confirm revoke' }))
    await waitFor(() => expect(revokeSpy).toHaveBeenCalledTimes(1))
  })

  it('keeps TechnicalDetails collapsed by default and toggles cleanly', async () => {
    const user = userEvent.setup()
    render(
      <TechnicalDetails label="Technical identifiers">
        <p>ID: 12345</p>
      </TechnicalDetails>,
    )
    const detailsEl = screen.getByText('Technical identifiers').closest('details')
    expect(detailsEl).not.toHaveAttribute('open')
    await user.click(screen.getByText('Technical identifiers'))
    expect(detailsEl).toHaveAttribute('open')
    expect(screen.getByText('ID: 12345')).toBeVisible()
  })
})
