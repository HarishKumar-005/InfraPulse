import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { membershipApi } from '../../services/membershipApi'
import type { UserPublic } from '../../types/auth'
import type { MembershipRead } from '../../types/membership'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const USER_ADMIN: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'pa@infrapulse.example.com',
  display_name: 'Primary Project Admin',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const SAMPLE_MEMBERSHIPS: MembershipRead[] = [
  {
    id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1',
    project_id: PROJECT_ID,
    user_id: USER_ADMIN.id,
    user_display_name: USER_ADMIN.display_name,
    user_email: USER_ADMIN.email,
    user_is_active: true,
    role_code: 'PROJECT_ADMINISTRATOR',
    role_name: 'Project Administrator',
    contractor_id: null,
    contractor_name: null,
    contractor_status: null,
    is_active: true,
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-03T10:00:00Z',
    assigned_by_user_id: null,
    assigned_by_display_name: null,
    deactivated_at: null,
    deactivated_by_user_id: null,
  },
  {
    id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2',
    project_id: PROJECT_ID,
    user_id: '33333333-3333-4333-8333-333333333333',
    user_display_name: 'Site Supervisor',
    user_email: 'sup@infrapulse.example.com',
    user_is_active: true,
    role_code: 'CONTRACTOR_SUPERVISOR',
    role_name: 'Contractor Supervisor',
    contractor_id: '44444444-4444-4444-8444-444444444444',
    contractor_name: 'Apex Civil Works Ltd',
    contractor_status: 'ACTIVE',
    is_active: true,
    created_at: '2026-12-03T11:00:00Z',
    updated_at: '2026-12-03T11:00:00Z',
    assigned_by_user_id: USER_ADMIN.id,
    assigned_by_display_name: USER_ADMIN.display_name,
    deactivated_at: null,
    deactivated_by_user_id: null,
  },
]

function renderMembershipsApp(initialRoute = `/projects/${PROJECT_ID}/members`) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialRoute]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
}

async function signInAndNavigateToMemberships(user: ReturnType<typeof userEvent.setup>) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'in-memory-jwt-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: USER_ADMIN,
  })
  renderMembershipsApp(`/projects/${PROJECT_ID}/members`)
  await user.type(await screen.findByLabelText(/email address/i), USER_ADMIN.email)
  await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
}

describe('InfraPulse Phase 1 / Week 1 / Day 5 Project Memberships UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('redirects unauthenticated users accessing /projects/:projectId/members to /login', async () => {
    renderMembershipsApp(`/projects/${PROJECT_ID}/members`)
    expect(
      await screen.findByRole('heading', { name: /sign in to infrapulse/i }),
    ).toBeInTheDocument()
  })

  it('shows loading state, renders membership table, validates four official roles + contractor requirement, assigns, edits, and deactivates', async () => {
    const user = userEvent.setup()

    vi.spyOn(membershipApi, 'list').mockResolvedValue({
      items: SAMPLE_MEMBERSHIPS,
      total: 2,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(membershipApi, 'listAssignableUsers').mockResolvedValue([
      {
        id: '55555555-5555-4555-8555-555555555555',
        display_name: 'Field Engineer One',
        email: 'fe1@infrapulse.example.com',
      },
    ])
    vi.spyOn(membershipApi, 'listAssignableContractors').mockResolvedValue([
      {
        id: '44444444-4444-4444-8444-444444444444',
        name: 'Apex Civil Works Ltd',
        status: 'ACTIVE',
      },
    ])

    const assignSpy = vi.spyOn(membershipApi, 'assign').mockResolvedValue({
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3',
      project_id: PROJECT_ID,
      user_id: '55555555-5555-4555-8555-555555555555',
      user_display_name: 'Field Engineer One',
      user_email: 'fe1@infrapulse.example.com',
      user_is_active: true,
      role_code: 'FIELD_ENGINEER',
      role_name: 'Field Engineer',
      contractor_id: '44444444-4444-4444-8444-444444444444',
      contractor_name: 'Apex Civil Works Ltd',
      contractor_status: 'ACTIVE',
      is_active: true,
      created_at: '2026-12-03T12:00:00Z',
      updated_at: '2026-12-03T12:00:00Z',
      assigned_by_user_id: USER_ADMIN.id,
      assigned_by_display_name: USER_ADMIN.display_name,
      deactivated_at: null,
      deactivated_by_user_id: null,
    })

    const updateSpy = vi.spyOn(membershipApi, 'update').mockResolvedValue({
      ...SAMPLE_MEMBERSHIPS[1],
      role_code: 'QUALITY_INSPECTOR',
      contractor_id: null,
      contractor_name: null,
    })

    const deactivateSpy = vi.spyOn(membershipApi, 'deactivate').mockResolvedValue({
      ...SAMPLE_MEMBERSHIPS[1],
      is_active: false,
      deactivated_at: '2026-12-03T13:00:00Z',
    })

    await signInAndNavigateToMemberships(user)

    expect(
      await screen.findByRole('heading', { name: /project memberships/i }),
    ).toBeInTheDocument()
    expect(screen.getByText('sup@infrapulse.example.com')).toBeInTheDocument()
    expect(screen.getByText('Apex Civil Works Ltd')).toBeInTheDocument()

    // Restrict role dropdown strictly to the four official roles
    const roleSelect = screen.getByLabelText(/^project role/i) as HTMLSelectElement
    const roleValues = Array.from(roleSelect.options)
      .map((o) => o.value)
      .filter(Boolean)
    expect(roleValues).toEqual([
      'PROJECT_ADMINISTRATOR',
      'CONTRACTOR_SUPERVISOR',
      'FIELD_ENGINEER',
      'QUALITY_INSPECTOR',
    ])

    // Wait for assignable users query to populate select options
    await screen.findByRole('option', { name: /field engineer one/i })

    // Selecting FIELD_ENGINEER reveals required Contractor field
    await user.selectOptions(
      screen.getByLabelText(/existing user/i),
      '55555555-5555-4555-8555-555555555555',
    )
    expect(screen.queryByLabelText(/contractor organisation/i)).not.toBeInTheDocument()

    await user.selectOptions(roleSelect, 'FIELD_ENGINEER')
    const contractorSelect = await screen.findByLabelText(/contractor organisation/i)
    await screen.findByRole('option', { name: 'Apex Civil Works Ltd' })
    await user.click(screen.getByRole('button', { name: /assign project role/i }))
    expect(
      screen.getByText(/contractor association is required/i),
    ).toBeInTheDocument()
    expect(assignSpy).not.toHaveBeenCalled()

    await user.selectOptions(contractorSelect, '44444444-4444-4444-8444-444444444444')
    await user.click(screen.getByRole('button', { name: /assign project role/i }))

    await waitFor(() => {
      expect(assignSpy).toHaveBeenCalledWith(PROJECT_ID, {
        user_id: '55555555-5555-4555-8555-555555555555',
        role_code: 'FIELD_ENGINEER',
        contractor_id: '44444444-4444-4444-8444-444444444444',
      })
    })

    // Update membership role
    const editButtons = screen.getAllByRole('button', { name: /edit role/i })
    await user.click(editButtons[1])
    const editForm = screen.getByRole('form', { name: /edit membership/i })
    await user.selectOptions(within(editForm).getByLabelText(/project role/i), 'QUALITY_INSPECTOR')
    await user.click(screen.getByRole('button', { name: /save membership changes/i }))

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2',
        { role_code: 'QUALITY_INSPECTOR', contractor_id: null },
      )
    })

    // Deactivate with explicit confirmation modal
    const deactivateButtons = screen.getAllByRole('button', { name: /^deactivate$/i })
    await user.click(deactivateButtons[1])
    expect(
      screen.getByRole('heading', { name: /deactivate project membership\?/i }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm deactivation/i }))

    await waitFor(() => {
      expect(deactivateSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2',
      )
    })
  })

  it('displays 403 forbidden state without exposing membership forms', async () => {
    const user = userEvent.setup()
    vi.spyOn(membershipApi, 'list').mockRejectedValue(
      new ApiError(
        403,
        'PERMISSION_DENIED',
        "Missing required permission 'membership:read' for this project.",
      ),
    )

    await signInAndNavigateToMemberships(user)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/HTTP 403/i)
    expect(alert).toHaveTextContent(/Project Administrator Access Required/i)
    expect(screen.queryByRole('button', { name: /assign project role/i })).not.toBeInTheDocument()
  })

  it('clears session and redirects to /login on HTTP 401 from memberships API', async () => {
    const user = userEvent.setup()
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'revoked-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: USER_ADMIN,
    })
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'UNAUTHENTICATED',
            message: 'Could not validate credentials.',
            details: [],
            request_id: 'req-401',
          },
        }),
        { status: 401, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    renderMembershipsApp(`/projects/${PROJECT_ID}/members`)
    await user.type(await screen.findByLabelText(/email address/i), USER_ADMIN.email)
    await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(
      await screen.findByRole('heading', { name: /sign in to infrapulse/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(/session expired or was revoked/i)
  })

  it('excludes FINANCE_APPROVER from PA dropdowns and displays existing FINANCE_APPROVER rows read-only', async () => {
    const user = userEvent.setup()
    const financeMembership: MembershipRead = {
      id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa9',
      project_id: PROJECT_ID,
      user_id: '77777777-7777-4777-8777-777777777777',
      user_display_name: 'Finance Reviewer One',
      user_email: 'fin1@infrapulse.example.com',
      user_is_active: true,
      role_code: 'FINANCE_APPROVER',
      role_name: 'Finance Approver',
      contractor_id: null,
      contractor_name: null,
      contractor_status: null,
      is_active: true,
      created_at: '2026-12-25T10:00:00Z',
      updated_at: '2026-12-25T10:00:00Z',
      assigned_by_user_id: '99999999-9999-4999-8999-999999999999',
      assigned_by_display_name: 'Root Platform Admin',
      deactivated_at: null,
      deactivated_by_user_id: null,
    }
    vi.spyOn(membershipApi, 'list').mockResolvedValue({
      items: [...SAMPLE_MEMBERSHIPS, financeMembership],
      total: 3,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(membershipApi, 'listAssignableUsers').mockResolvedValue([])
    vi.spyOn(membershipApi, 'listAssignableContractors').mockResolvedValue([])

    await signInAndNavigateToMemberships(user)

    expect(
      await screen.findByText('Finance Reviewer One'),
    ).toBeInTheDocument()
    const financeRow = screen.getByText('Finance Reviewer One').closest('tr')
    expect(financeRow).not.toBeNull()
    expect(within(financeRow!).getByText('Finance Approver')).toBeInTheDocument()
    expect(within(financeRow!).getByText(/Platform Admin managed/i)).toBeInTheDocument()
    expect(within(financeRow!).queryByRole('button', { name: /edit role/i })).not.toBeInTheDocument()
    expect(within(financeRow!).queryByRole('button', { name: /deactivate/i })).not.toBeInTheDocument()

    // Ensure FINANCE_APPROVER is excluded from PA assign dropdown
    const roleSelect = screen.getByLabelText(/^project role/i) as HTMLSelectElement
    const roleValues = Array.from(roleSelect.options).map((o) => o.value)
    expect(roleValues).not.toContain('FINANCE_APPROVER')
    expect(
      screen.getByText(/Finance Approver memberships are managed exclusively by a Platform Administrator/i),
    ).toBeInTheDocument()
  })
})
