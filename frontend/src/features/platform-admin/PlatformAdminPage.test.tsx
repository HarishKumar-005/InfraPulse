import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { invitationsApi, platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import type { UserPublic } from '../../types/auth'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'

const REGULAR_PA_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'pa@infrapulse.example.com',
  display_name: 'Project Only Admin',
  is_active: true,
  is_platform_admin: false,
  platform_roles: [],
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const PLATFORM_ADMIN_USER: UserPublic = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'platform@infrapulse.example.com',
  display_name: 'Root Platform Admin',
  is_active: true,
  is_platform_admin: true,
  platform_roles: ['PLATFORM_ADMINISTRATOR'],
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

function makeDetail(name = 'OMR Metro Corridor') {
  return {
    project: {
      id: PROJECT_ID,
      name,
      description: 'Corridor utility works',
      status: 'ACTIVE' as const,
      created_by: PLATFORM_ADMIN_USER.id,
      active_admin_count: 0,
      active_contractor_count: 0,
      active_member_count: 0,
      pending_invitation_count: 1,
      created_at: '2026-12-08T10:00:00Z',
      updated_at: '2026-12-08T10:00:00Z',
    },
    project_admins: [],
    invitations: [
      {
        id: '77777777-7777-4777-8777-777777777777',
        invited_email: 'lead.pa@example.com',
        role_code: 'PROJECT_ADMINISTRATOR' as const,
        status: 'PENDING' as const,
        expires_at: '2026-12-11T10:00:00Z',
        created_at: '2026-12-08T10:00:00Z',
        accepted_at: null,
        revoked_at: null,
      },
    ],
    active_work_package_count: 0,
    confirmed_reservation_count: 0,
  }
}

async function renderAuthenticatedApp(user: UserPublic, initialPath: string) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-test-token',
    token_type: 'bearer',
    expires_in: 1800,
    user,
  })
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  const view = render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )

  const userEv = userEvent.setup()
  await userEv.type(await screen.findByLabelText(/^Email/i), user.email)
  await userEv.type(screen.getByLabelText(/^Password/i), 'Password123456')
  await userEv.click(screen.getByRole('button', { name: /sign in/i }))
  return { ...view, userEv }
}

describe('PlatformAdminPage & AcceptInvitationPage', () => {
  beforeEach(() => {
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
    vi.spyOn(platformApi, 'listFinanceApprovers').mockResolvedValue({
      items: [],
      active_count: 0,
      total: 0,
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    window.history.replaceState(null, '', '/')
  })

  it('hides Platform Admin nav for project-only users and denies /platform-admin without calling APIs', async () => {
    const listProjectsSpy = vi.spyOn(platformApi, 'listProjects')
    vi.spyOn(projectApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })

    await renderAuthenticatedApp(REGULAR_PA_USER, '/projects')
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Projects' })).toBeInTheDocument()
    })
    expect(screen.queryByRole('link', { name: 'Platform Admin' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Open Platform Administration/i })).not.toBeInTheDocument()

    // Direct navigation to /platform-admin is blocked cleanly
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-test-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: REGULAR_PA_USER,
    })
    render(
      <QueryClientProvider client={qc2}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/platform-admin']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
    const userEv2 = userEvent.setup()
    const emailInputs2 = await screen.findAllByLabelText(/^Email/i)
    await userEv2.type(emailInputs2[0], REGULAR_PA_USER.email)
    await userEv2.type(screen.getAllByLabelText(/^Password/i)[0], 'Password123456')
    await userEv2.click(screen.getAllByRole('button', { name: /sign in/i })[0])

    await waitFor(() => {
      expect(screen.getByText(/Platform Administrator Access Required/i)).toBeInTheDocument()
    })
    expect(listProjectsSpy).not.toHaveBeenCalled()
  })

  it('creates project with invitation fallback link, protects last Platform Admin, and displays audit', async () => {
    const detail = makeDetail()
    vi.spyOn(projectApi, 'listAll').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({
      items: [
        {
          id: PLATFORM_ADMIN_USER.id,
          email: PLATFORM_ADMIN_USER.email,
          display_name: PLATFORM_ADMIN_USER.display_name,
          is_active: true,
          is_platform_admin: true,
          created_at: '2026-12-03T10:00:00Z',
        },
        {
          id: REGULAR_PA_USER.id,
          email: REGULAR_PA_USER.email,
          display_name: REGULAR_PA_USER.display_name,
          is_active: true,
          is_platform_admin: false,
          created_at: '2026-12-03T10:00:00Z',
        },
      ],
      total: 2,
    })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [detail.project],
      total: 1,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'getProject').mockResolvedValue(detail)
    vi.spyOn(platformApi, 'createProject').mockResolvedValue({
      project: detail,
      assignment_mode: 'INVITATION_ISSUED',
      invitation_delivery_status: 'NOT_CONFIGURED',
      invitation_delivery_error: 'SMTP delivery is not configured on this installation.',
      one_time_invitation_url: 'http://localhost:5173/invitations/accept#token=fallback-tok-1234',
    })
    vi.spyOn(platformApi, 'listPlatformAdmins').mockResolvedValue({
      items: [
        {
          id: 'aaaa1111-1111-4111-8111-111111111111',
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
      ],
      active_count: 1,
      total: 1,
    })
    vi.spyOn(platformApi, 'listAuditEvents').mockResolvedValue({
      items: [
        {
          id: 'ev-1',
          project_id: null,
          actor_user_id: PLATFORM_ADMIN_USER.id,
          actor_display_name: PLATFORM_ADMIN_USER.display_name,
          actor_role_code: 'CLI_OPERATOR',
          action: 'PLATFORM_ADMIN_BOOTSTRAPPED',
          entity_type: 'user_platform_role',
          entity_id: 'role-1',
          occurred_at: '2026-12-08T10:00:00Z',
          request_id: 'req-1',
          work_package_id: null,
          submission_id: null,
          human_decision_id: null,
          previous_status: null,
          new_status: null,
          reason: null,
          summary: 'Bootstrapped initial Platform Administrator',
          details: {},
        },
      ],
      total: 1,
      limit: 25,
      offset: 0,
      available_actions: ['PLATFORM_ADMIN_BOOTSTRAPPED'],
    })

    const { userEv } = await renderAuthenticatedApp(PLATFORM_ADMIN_USER, '/platform-admin')
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Platform Administration' })).toBeInTheDocument()
    })
    expect(screen.getByRole('link', { name: 'Platform Admin' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Work-Zone Map' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Projects' })).not.toBeInTheDocument()

    // Open Create Project modal: Initial Project Administrator must NOT auto-select first user (UX-004)
    await userEv.click(screen.getByRole('button', { name: /\+ Create Project/i }))
    await userEv.type(screen.getByLabelText(/Project Name/i), 'OMR Metro Corridor')
    const initialAdminSelect = screen.getByLabelText(/^Initial Project Administrator/i)
    expect(initialAdminSelect).toHaveValue('')
    await userEv.click(screen.getByRole('button', { name: 'Create Project' }))
    expect(
      await screen.findByText(/Select an active installation user for initial Project Administrator\./i),
    ).toBeInTheDocument()

    await userEv.click(
      screen.getByLabelText(/Send single-use Project Administrator onboarding invitation/i),
    )
    await userEv.type(screen.getByLabelText(/Invited Administrator Email/i), 'lead.pa@example.com')
    await userEv.click(screen.getByRole('button', { name: 'Create Project' }))

    await waitFor(() => {
      expect(screen.getByText(/One-Time Fallback Invitation Link/i)).toBeInTheDocument()
    })
    expect(
      screen.getByDisplayValue('http://localhost:5173/invitations/accept#token=fallback-tok-1234'),
    ).toBeInTheDocument()

    // Check Platform Administrators tab protects last active admin
    await userEv.click(screen.getByRole('tab', { name: 'Platform Administrators' }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Last Admin Protected' })).toBeDisabled()
    })

    // Check System Audit Trail tab
    await userEv.click(screen.getByRole('tab', { name: 'System Audit Trail' }))
    await waitFor(() => {
      expect(
        screen.getByRole('cell', { name: /Platform administrator bootstrapped/i }),
      ).toBeInTheDocument()
    })
  })

  it('extracts #token= fragment safely, previews, and completes invitation-only registration', async () => {
    window.history.replaceState(null, '', '/invitations/accept#token=secure-invite-token-999999')
    const previewSpy = vi.spyOn(invitationsApi, 'preview').mockResolvedValue({
      valid: true,
      project_id: PROJECT_ID,
      project_name: 'Phase 4 Extension',
      role_code: 'PROJECT_ADMINISTRATOR',
      invited_email: 'onboarded@example.com',
      expires_at: '2026-12-11T10:00:00Z',
    })
    const regSpy = vi.spyOn(invitationsApi, 'registerAndAccept').mockResolvedValue({
      project_id: PROJECT_ID,
      project_name: 'Phase 4 Extension',
      role_code: 'PROJECT_ADMINISTRATOR',
      access_token: 'new-pa-jwt',
      token_type: 'bearer',
      expires_in: 1800,
      user: {
        id: '33333333-3333-4333-8333-333333333333',
        email: 'onboarded@example.com',
        display_name: 'Onboarded PA',
        is_active: true,
        is_platform_admin: false,
        platform_roles: [],
        created_at: '2026-12-08T10:00:00Z',
        updated_at: '2026-12-08T10:00:00Z',
      },
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/invitations/accept']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText(/Project: Phase 4 Extension/i)).toBeInTheDocument()
    })
    expect(previewSpy).toHaveBeenCalledWith('secure-invite-token-999999')
    expect(window.location.hash).toBe('')
    expect(screen.getByLabelText(/Invited Email \(Fixed\)/i)).toBeDisabled()
    expect(screen.getByLabelText(/Invited Email \(Fixed\)/i)).toHaveValue('onboarded@example.com')

    const userEv = userEvent.setup()
    await userEv.type(screen.getByLabelText(/Full Name \/ Display Name/i), 'Onboarded PA')
    await userEv.type(screen.getByLabelText(/^Password \(minimum 12 characters\)/i), 'StrongPass!12345')
    await userEv.type(screen.getByLabelText(/^Confirm Password/i), 'StrongPass!12345')
    await userEv.click(
      screen.getByRole('button', { name: /Create Account & Accept Project Admin Role/i }),
    )

    await waitFor(() => {
      expect(screen.getByText(/Invitation accepted\./i)).toBeInTheDocument()
    })
    expect(regSpy).toHaveBeenCalledWith({
      token: 'secure-invite-token-999999',
      display_name: 'Onboarded PA',
      password: 'StrongPass!12345',
    })
  })

  it('shows non-disclosing error message for invalid or expired invitation tokens', async () => {
    window.history.replaceState(null, '', '/invitations/accept#token=expired-or-revoked-token-111')
    vi.spyOn(invitationsApi, 'preview').mockRejectedValue(
      new ApiError(
        400,
        'INVITATION_UNAVAILABLE',
        'This invitation could not be verified or completed with the supplied details.',
      ),
    )

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/invitations/accept']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await waitFor(() => {
      expect(
        screen.getByText(
          'This invitation could not be verified or completed with the supplied details.',
        ),
      ).toBeInTheDocument()
    })
  })

  it('supports optional creator self-assignment during project creation, disables conflicting fields, and offers direct workspace navigation', async () => {
    const selfAssignedDetail = {
      project: {
        id: PROJECT_ID,
        name: 'East West Trunk Corridor',
        description: 'Self-administered corridor',
        status: 'ACTIVE' as const,
        created_by: PLATFORM_ADMIN_USER.id,
        active_admin_count: 1,
        active_contractor_count: 0,
        active_member_count: 1,
        pending_invitation_count: 0,
        created_at: '2026-12-17T10:00:00Z',
        updated_at: '2026-12-17T10:00:00Z',
      },
      project_admins: [
        {
          membership_id: '55555555-5555-4555-8555-555555555555',
          user_id: PLATFORM_ADMIN_USER.id,
          user_email: PLATFORM_ADMIN_USER.email,
          user_display_name: PLATFORM_ADMIN_USER.display_name,
          is_active: true,
          assigned_at: '2026-12-17T10:00:00Z',
        },
      ],
      invitations: [],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    }

    vi.spyOn(projectApi, 'listAll').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({
      items: [
        {
          id: REGULAR_PA_USER.id,
          email: REGULAR_PA_USER.email,
          display_name: REGULAR_PA_USER.display_name,
          is_active: true,
          is_platform_admin: false,
          created_at: '2026-12-03T10:00:00Z',
        },
      ],
      total: 1,
    })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'getProject').mockResolvedValue(selfAssignedDetail)
    const createSpy = vi.spyOn(platformApi, 'createProject').mockResolvedValue({
      project: selfAssignedDetail,
      assignment_mode: 'DIRECT_MEMBERSHIP',
      creator_assigned_as_project_admin: true,
      invitation_delivery_status: 'NOT_APPLICABLE',
      invitation_delivery_error: null,
      one_time_invitation_url: null,
    })

    const { userEv } = await renderAuthenticatedApp(PLATFORM_ADMIN_USER, '/platform-admin')
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Platform Administration' })).toBeInTheDocument()
    })

    await userEv.click(screen.getByRole('button', { name: /\+ Create Project/i }))
    await userEv.type(screen.getByLabelText(/Project Name/i), 'East West Trunk Corridor')

    const selfAssignCheckbox = screen.getByLabelText(
      /Also assign me as the initial Project Administrator/i,
    )
    expect(selfAssignCheckbox).not.toBeChecked()

    await userEv.click(selfAssignCheckbox)
    expect(selfAssignCheckbox).toBeChecked()
    expect(screen.getByLabelText(/^Initial Project Administrator/i)).toBeDisabled()
    expect(
      screen.getByLabelText(/Send single-use Project Administrator onboarding invitation/i),
    ).toBeDisabled()

    await userEv.click(screen.getByRole('button', { name: 'Create Project' }))

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalled()
    })
    expect(createSpy.mock.calls[0][0]).toEqual({
      name: 'East West Trunk Corridor',
      description: null,
      assign_creator_as_project_admin: true,
      send_invitation: false,
    })
    expect(
      await screen.findByText(/Project created successfully\. You are now its Project Administrator\./i),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open Project Workspace' })).toHaveAttribute(
      'href',
      `/projects/${PROJECT_ID}`,
    )
  })

  it('preserves form inputs on create-project API error, handles delegated direct assignment cleanly, and keeps Projects page free of Create Project for regular Project Admins', async () => {
    const delegatedDetail = {
      project: {
        id: PROJECT_ID,
        name: 'Central Bypass Works',
        description: 'Delegated corridor',
        status: 'ACTIVE' as const,
        created_by: PLATFORM_ADMIN_USER.id,
        active_admin_count: 1,
        active_contractor_count: 0,
        active_member_count: 1,
        pending_invitation_count: 0,
        created_at: '2026-12-17T10:00:00Z',
        updated_at: '2026-12-17T10:00:00Z',
      },
      project_admins: [
        {
          membership_id: '66666666-6666-4666-8666-666666666666',
          user_id: REGULAR_PA_USER.id,
          user_email: REGULAR_PA_USER.email,
          user_display_name: REGULAR_PA_USER.display_name,
          is_active: true,
          assigned_at: '2026-12-17T10:00:00Z',
        },
      ],
      invitations: [],
      active_work_package_count: 0,
      confirmed_reservation_count: 0,
    }

    vi.spyOn(projectApi, 'listAll').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      isTruncated: false,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({
      items: [
        {
          id: REGULAR_PA_USER.id,
          email: REGULAR_PA_USER.email,
          display_name: REGULAR_PA_USER.display_name,
          is_active: true,
          is_platform_admin: false,
          created_at: '2026-12-03T10:00:00Z',
        },
      ],
      total: 1,
    })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'getProject').mockResolvedValue(delegatedDetail)
    const createSpy = vi
      .spyOn(platformApi, 'createProject')
      .mockRejectedValueOnce(new ApiError(403, 'PERMISSION_DENIED', 'Missing platform permission to create projects.'))
      .mockResolvedValueOnce({
        project: delegatedDetail,
        assignment_mode: 'DIRECT_MEMBERSHIP',
        creator_assigned_as_project_admin: false,
        invitation_delivery_status: 'NOT_APPLICABLE',
        invitation_delivery_error: null,
        one_time_invitation_url: null,
      })

    const { userEv, unmount } = await renderAuthenticatedApp(PLATFORM_ADMIN_USER, '/platform-admin')
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Platform Administration' })).toBeInTheDocument()
    })

    await userEv.click(screen.getByRole('button', { name: /\+ Create Project/i }))
    await userEv.type(screen.getByLabelText(/Project Name/i), 'Central Bypass Works')
    await userEv.selectOptions(screen.getByLabelText(/^Initial Project Administrator/i), REGULAR_PA_USER.id)
    await userEv.click(screen.getByRole('button', { name: 'Create Project' }))

    expect(await screen.findByText('Missing platform permission to create projects.')).toBeInTheDocument()
    // Form state remains preserved after failed creation
    expect(screen.getByLabelText(/Project Name/i)).toHaveValue('Central Bypass Works')

    await userEv.click(screen.getByRole('button', { name: 'Create Project' }))
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(2)
    })
    expect(createSpy.mock.calls[1][0]).toEqual({
      name: 'Central Bypass Works',
      description: null,
      initial_admin_user_id: REGULAR_PA_USER.id,
      send_invitation: false,
      assign_creator_as_project_admin: false,
    })
    expect(
      await screen.findByText(
        new RegExp(`Project "Central Bypass Works" created successfully\\. ${REGULAR_PA_USER.email}`, 'i'),
      ),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open Project Workspace' })).not.toBeInTheDocument()
    unmount()

    // Regular Project Administrator on /projects sees role-scope clarification and never Create Project
    vi.spyOn(projectApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
    await renderAuthenticatedApp(REGULAR_PA_USER, '/projects')
    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument()
    expect(
      screen.getByText(/project creation is controlled by Platform Administration\./i),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Create Project/i })).not.toBeInTheDocument()
  })

  it('manages project Finance Approvers with reason validation, self/admin exclusion, multiple approvers, and 409 errors', async () => {
    const detail = makeDetail()
    const OTHER_PLAT_ID = '88888888-8888-4888-8888-888888888888'
    const FA_1_ID = '55555555-5555-4555-8555-555555555551'
    const FA_2_ID = '55555555-5555-4555-8555-555555555552'

    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({
      items: [detail.project],
      total: 1,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(platformApi, 'getProject').mockResolvedValue(detail)
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({
      items: [
        {
          id: PLATFORM_ADMIN_USER.id,
          email: PLATFORM_ADMIN_USER.email,
          display_name: PLATFORM_ADMIN_USER.display_name,
          is_active: true,
          is_platform_admin: true,
          is_finance_approver: false,
          created_at: '2026-12-03T10:00:00Z',
        },
        {
          id: OTHER_PLAT_ID,
          email: 'other.plat@example.com',
          display_name: 'Other Platform Admin',
          is_active: true,
          is_platform_admin: true,
          is_finance_approver: false,
          created_at: '2026-12-03T10:00:00Z',
        },
        {
          id: FA_1_ID,
          email: 'fin1@example.com',
          display_name: 'Finance One',
          is_active: true,
          is_platform_admin: false,
          is_finance_approver: true,
          created_at: '2026-12-03T10:00:00Z',
        },
        {
          id: FA_2_ID,
          email: 'fin2@example.com',
          display_name: 'Finance Two',
          is_active: true,
          is_platform_admin: false,
          is_finance_approver: false,
          created_at: '2026-12-03T10:00:00Z',
        },
      ],
      total: 4,
    })
    vi.spyOn(platformApi, 'listFinanceApprovers').mockResolvedValue({
      items: [
        {
          membership_id: 'fa-m-1',
          project_id: PROJECT_ID,
          user_id: FA_1_ID,
          user_email: 'fin1@example.com',
          user_display_name: 'Finance One',
          user_is_active: true,
          role_code: 'FINANCE_APPROVER',
          is_active: true,
          assigned_by_user_id: PLATFORM_ADMIN_USER.id,
          assigned_at: '2026-12-25T10:00:00Z',
          deactivated_at: null,
          deactivated_by_user_id: null,
        },
      ],
      active_count: 1,
      total: 1,
    })
    const assignFaSpy = vi
      .spyOn(platformApi, 'assignFinanceApprover')
      .mockRejectedValueOnce(
        new ApiError(
          409,
          'ACTIVE_CONFLICTING_PROJECT_ROLE',
          'User already holds an active role on this project.',
        ),
      )
      .mockResolvedValueOnce({
        assignment: {
          membership_id: 'fa-m-2',
          project_id: PROJECT_ID,
          user_id: FA_2_ID,
          user_email: 'fin2@example.com',
          user_display_name: 'Finance Two',
          user_is_active: true,
          role_code: 'FINANCE_APPROVER',
          is_active: true,
          assigned_by_user_id: PLATFORM_ADMIN_USER.id,
          assigned_at: '2026-12-25T10:05:00Z',
          deactivated_at: null,
          deactivated_by_user_id: null,
        },
        mutation_status: 'ASSIGNED',
      })
    const revokeFaSpy = vi.spyOn(platformApi, 'revokeFinanceApprover').mockResolvedValue({
      assignment: {
        membership_id: 'fa-m-1',
        project_id: PROJECT_ID,
        user_id: FA_1_ID,
        user_email: 'fin1@example.com',
        user_display_name: 'Finance One',
        user_is_active: true,
        role_code: 'FINANCE_APPROVER',
        is_active: false,
        assigned_by_user_id: PLATFORM_ADMIN_USER.id,
        assigned_at: '2026-12-25T10:00:00Z',
        deactivated_at: '2026-12-25T10:10:00Z',
        deactivated_by_user_id: PLATFORM_ADMIN_USER.id,
      },
      mutation_status: 'DEACTIVATED',
    })

    const { userEv } = await renderAuthenticatedApp(PLATFORM_ADMIN_USER, '/platform-admin')
    expect(await screen.findByText(/Finance Approvers \(1 active\)/i)).toBeInTheDocument()

    // Dropdown excludes self, other active Platform Admin, and already-active Finance One
    const select = screen.getByLabelText(/^Assign Finance Approver$/i) as HTMLSelectElement
    const options = Array.from(select.options)
      .map((o) => o.value)
      .filter(Boolean)
    expect(options).toEqual([FA_2_ID])

    // Blank reason rejected client-side
    await userEv.selectOptions(select, FA_2_ID)
    await userEv.click(screen.getByRole('button', { name: /^Assign Finance Approver$/i }))
    expect(
      await screen.findByText(/Provide a reason for assigning Finance Approver/i),
    ).toBeInTheDocument()
    expect(assignFaSpy).not.toHaveBeenCalled()

    // Valid reason surfaces 409 error cleanly, then succeeds on retry (multiple approvers allowed)
    await userEv.type(
      screen.getByLabelText(/Assignment reason/i),
      'Backup reviewer for prototype',
    )
    await userEv.click(screen.getByRole('button', { name: /^Assign Finance Approver$/i }))
    expect(
      await screen.findByText(/User already holds an active role on this project/i),
    ).toBeInTheDocument()

    await userEv.click(screen.getByRole('button', { name: /^Assign Finance Approver$/i }))
    await waitFor(() => {
      expect(assignFaSpy).toHaveBeenLastCalledWith(PROJECT_ID, {
        user_id: FA_2_ID,
        reason: 'Backup reviewer for prototype',
      })
    })
    expect(await screen.findByText(/Assigned Finance Approver Finance Two/i)).toBeInTheDocument()

    // Revoke requires mandatory non-blank reason
    const finOneRow = screen.getByText('Finance One').closest('li')
    expect(finOneRow).not.toBeNull()
    await userEv.click(within(finOneRow as HTMLElement).getByRole('button', { name: /^Revoke$/i }))
    expect(screen.getByRole('heading', { name: /Revoke Finance Approver\?/i })).toBeInTheDocument()
    await userEv.click(screen.getByRole('button', { name: /Confirm revoke/i }))
    expect(
      await screen.findByText(/Provide a reason for revoking Finance Approver/i),
    ).toBeInTheDocument()
    expect(revokeFaSpy).not.toHaveBeenCalled()

    await userEv.type(screen.getByLabelText(/Revocation reason/i), 'Role rotation completed')
    await userEv.click(screen.getByRole('button', { name: /Confirm revoke/i }))
    await waitFor(() => {
      expect(revokeFaSpy).toHaveBeenCalledWith(PROJECT_ID, FA_1_ID, {
        reason: 'Role rotation completed',
      })
    })
    expect(await screen.findByText(/Revoked Finance Approver Finance One/i)).toBeInTheDocument()
  })
})
