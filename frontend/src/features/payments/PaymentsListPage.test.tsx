import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { authApi } from '../../services/authApi'
import { contractorApi } from '../../services/contractorApi'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { UserPublic } from '../../types/auth'
import type { RoleCode } from '../../types/domain'
import type { PaymentMilestoneRead } from '../../types/paymentMilestone'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'
import { formatInrAmount, validateOptionalInrAmountInput } from './paymentHelpers'
import { ApiError } from '../../services/apiClient'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const USER_ID = '11111111-1111-4111-8111-111111111111'
const CONTRACTOR_ID = '33333333-3333-4333-8333-333333333333'
const MS_1_ID = '44444444-4444-4444-8444-444444444444'
const MS_2_ID = '55555555-5555-4555-8555-555555555555'

const PERMS_BY_ROLE: Record<RoleCode, string[]> = {
  PROJECT_ADMINISTRATOR: [
    'project:read',
    'project:manage',
    'contractor:read',
    'work_package:read',
    'audit:read',
    'payment:read',
    'payment:manage',
    'payment:evaluate',
    'payment:cancel',
    'payment:hold',
  ],
  CONTRACTOR_SUPERVISOR: [
    'project:read',
    'contractor:read',
    'work_package:read',
    'payment:read',
    'payment:request_auth',
  ],
  FIELD_ENGINEER: ['project:read', 'contractor:read', 'work_package:read', 'evidence:read'],
  QUALITY_INSPECTOR: [
    'project:read',
    'contractor:read',
    'work_package:read',
    'evidence:read',
    'inspection:decide',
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

function makeMilestone(overrides: Partial<PaymentMilestoneRead> = {}): PaymentMilestoneRead {
  return {
    id: MS_1_ID,
    project_id: PROJECT_ID,
    contractor_id: CONTRACTOR_ID,
    contractor_name: 'Deccan Civil Works',
    milestone_code: 'MS-001',
    title: 'Road Cutting Batch 1',
    description: 'Initial utility corridor cut',
    contract_reference: 'PO-2026-IND-01',
    amount: '125000.50',
    currency_code: 'INR',
    currency_display: { code: 'INR', symbol: '₹', locale: 'en-IN' },
    amount_configured: true,
    status: 'AUTHORIZED',
    is_internal_authorization_only: true,
    hold_reason_codes: [],
    hold_details: [],
    manual_hold_active: false,
    manual_hold_reason: null,
    manual_hold_by: null,
    manual_hold_at: null,
    contractual_conditions_met: true,
    contractual_verified_by: USER_ID,
    contractual_verified_at: '2026-12-20T09:00:00Z',
    contractual_verification_notes: 'Verified against BOQ',
    last_evaluated_at: '2026-12-20T10:00:00Z',
    requested_by: '66666666-6666-4666-8666-666666666666',
    requested_at: '2026-12-20T10:05:00Z',
    authorized_by: '77777777-7777-4777-8777-777777777777',
    authorized_at: '2026-12-20T11:00:00Z',
    geofence_warning_acknowledged: false,
    geofence_warning_acknowledged_by: null,
    geofence_warning_acknowledged_at: null,
    cancellation_reason: null,
    cancelled_by: null,
    cancelled_at: null,
    active_work_package_count: 2,
    version: 3,
    created_by: USER_ID,
    created_at: '2026-12-19T08:00:00Z',
    updated_at: '2026-12-20T11:00:00Z',
    ...overrides,
  }
}

async function signInAndOpen(role: RoleCode, route: string) {
  const user: UserPublic = {
    id: USER_ID,
    email: `${role.toLowerCase()}@infrapulse.example.com`,
    display_name: `${role} User`,
    is_active: true,
    is_platform_admin: false,
    platform_roles: [],
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
  }
  const project: ProjectDetailResponse = {
    id: PROJECT_ID,
    name: 'Chennai Metro Utility Link',
    description: 'Utility shifting project',
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    created_by: USER_ID,
    my_role_code: role,
    my_contractor_id:
      role === 'CONTRACTOR_SUPERVISOR' || role === 'FIELD_ENGINEER' ? CONTRACTOR_ID : null,
    my_permissions: PERMS_BY_ROLE[role],
    active_contractor_count: 1,
    active_member_count: 5,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
  }

  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-test',
    token_type: 'bearer',
    expires_in: 1800,
    user,
  })
  vi.spyOn(authApi, 'refresh').mockRejectedValue(new Error('no cookie'))
  vi.spyOn(projectApi, 'get').mockResolvedValue(project)
  vi.spyOn(projectApi, 'list').mockResolvedValue({
    items: [project],
    total: 1,
    limit: 50,
    offset: 0,
  })
  vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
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
  vi.spyOn(contractorApi, 'list').mockResolvedValue({
    items: [
      {
        association_id: 'link-1',
        project_id: PROJECT_ID,
        contractor_id: CONTRACTOR_ID,
        contractor_name: 'Deccan Civil Works',
        contractor_status: 'ACTIVE',
        contact_name: null,
        contact_email: null,
        contact_phone: null,
        is_active: true,
        added_by_user_id: USER_ID,
        added_by_display_name: 'Admin',
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
        deactivated_at: null,
        deactivated_by_user_id: null,
      },
    ],
    total: 1,
    limit: 200,
    offset: 0,
  })

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const userEv = userEvent.setup()
  render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[route]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  )
  await userEv.type(await screen.findByLabelText(/email address/i), user.email)
  await userEv.type(screen.getByLabelText(/^password/i), 'TestPass!123')
  await userEv.click(screen.getByRole('button', { name: /sign in/i }))
  return { userEv }
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('PaymentsListPage (PM-F1, PM-F2, PM-F4)', () => {
  it('formats exact INR decimal amounts without float loss and never shows ₹0.00 for nulls', () => {
    expect(formatInrAmount('125000.50', 'INR')).toBe('₹1,25,000.50')
    expect(formatInrAmount('75000.00', 'INR')).toBe('₹75,000.00')
    expect(formatInrAmount('9999999999999999.99', 'INR')).toBe('₹9,99,99,99,99,99,99,999.99')
    expect(formatInrAmount(null, null)).toBe('Not configured')
    expect(formatInrAmount('100.00', 'USD')).toBe('Unsupported currency')
    expect(validateOptionalInrAmountInput('0.00')).toMatch(/greater than zero/i)
    expect(validateOptionalInrAmountInput('125.123')).toMatch(/2 decimal places/i)
    expect(validateOptionalInrAmountInput('125000.50')).toBeNull()
  })

  it.each(['PROJECT_ADMINISTRATOR', 'CONTRACTOR_SUPERVISOR', 'FINANCE_APPROVER'] as const)(
    'PM-F1: shows Payments tab for %s',
    async (role) => {
      vi.spyOn(paymentMilestoneApi, 'list').mockResolvedValue({
        items: [],
        total: 0,
        limit: 50,
        offset: 0,
      })
      await signInAndOpen(role, `/projects/${PROJECT_ID}`)
      const nav = await screen.findByRole('navigation', { name: 'Project sections' })
      expect(within(nav).getByRole('link', { name: 'Payments' })).toBeInTheDocument()
      if (role === 'FINANCE_APPROVER') {
        expect(within(nav).queryByRole('link', { name: 'Team & Standards' })).not.toBeInTheDocument()
      }
    },
  )

  it.each(['FIELD_ENGINEER', 'QUALITY_INSPECTOR'] as const)(
    'PM-F1 & PM-F4: hides Payments tab and blocks direct /payments URL without calling payment API for %s',
    async (role) => {
      const listSpy = vi.spyOn(paymentMilestoneApi, 'list')
      await signInAndOpen(role, `/projects/${PROJECT_ID}/payments`)
      expect(
        await screen.findByRole('heading', { name: /Payment Milestone Access Denied/i }),
      ).toBeInTheDocument()
      const nav = screen.getByRole('navigation', { name: 'Project sections' })
      expect(within(nav).queryByRole('link', { name: 'Payments' })).not.toBeInTheDocument()
      expect(listSpy).not.toHaveBeenCalled()
    },
  )

  it('PM-F2: renders INR en-IN values, Not configured for null, Authorized (Not Settled), and non-settlement banner', async () => {
    vi.spyOn(paymentMilestoneApi, 'list').mockResolvedValue({
      items: [
        makeMilestone(),
        makeMilestone({
          id: MS_2_ID,
          milestone_code: 'MS-002',
          title: 'Trench Restoration Pending Amount',
          amount: null,
          currency_code: null,
          currency_display: null,
          amount_configured: false,
          status: 'HELD',
          hold_reason_codes: ['MISSING_CONTRACT_AMOUNT'],
          active_work_package_count: 1,
        }),
      ],
      total: 2,
      limit: 50,
      offset: 0,
    })

    const { userEv } = await signInAndOpen(
      'PROJECT_ADMINISTRATOR',
      `/projects/${PROJECT_ID}/payments`,
    )

    expect(
      await screen.findByText(/Authorization Workflow Only — Non-Custodial & Non-Settlement/i),
    ).toBeInTheDocument()
    expect(await screen.findByText('₹1,25,000.50')).toBeInTheDocument()
    expect(screen.getByText('Not configured')).toBeInTheDocument()
    expect(screen.queryByText('₹0.00')).not.toBeInTheDocument()
    const table = screen.getByRole('region', { name: /Payment milestones register/i })
    expect(within(table).getByText('Authorized (Not Settled)')).toBeInTheDocument()
    expect(screen.queryByText(/\bPaid\b|\bSettled\b(?!\))/i)).not.toBeInTheDocument()

    // PA sees Create Milestone dialog and validates fixed INR + blank required fields
    const createSpy = vi.spyOn(paymentMilestoneApi, 'create').mockResolvedValue(
      makeMilestone({ milestone_code: 'MS-003', title: 'New Milestone' }),
    )
    await userEv.click(screen.getByRole('button', { name: /Create Milestone/i }))
    const createDialog = screen
      .getByRole('heading', { name: /Create Payment Milestone/i })
      .closest('dialog')!
    expect(within(createDialog).getByText(/INR \(₹\) — Fixed/i)).toBeInTheDocument()
    await userEv.click(within(createDialog).getByRole('button', { name: /^Create Milestone$/i }))
    expect(await within(createDialog).findByText(/Milestone code is required/i)).toBeInTheDocument()
    expect(createSpy).not.toHaveBeenCalled()

    await userEv.type(within(createDialog).getByLabelText(/Milestone code/i), 'MS-003')
    await userEv.type(within(createDialog).getByLabelText(/Milestone title/i), 'New Milestone')
    await userEv.selectOptions(within(createDialog).getByLabelText(/^Contractor/i), CONTRACTOR_ID)
    await userEv.type(within(createDialog).getByLabelText(/Authoritative amount/i), '75000.00')
    await userEv.click(within(createDialog).getByRole('button', { name: /^Create Milestone$/i }))
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        expect.objectContaining({
          milestone_code: 'MS-003',
          amount: '75000.00',
          currency_code: 'INR',
        }),
      )
    })
  })

  it('PM-F1 & PM-F4: blocks direct /payments URL for PLATFORM_ADMINISTRATOR without project payment permission', async () => {
    const user: UserPublic = {
      id: USER_ID,
      email: 'platform@infrapulse.example.com',
      display_name: 'Platform Admin',
      is_active: true,
      is_platform_admin: true,
      platform_roles: ['PLATFORM_ADMINISTRATOR'],
      created_at: '2026-12-01T10:00:00Z',
      updated_at: '2026-12-01T10:00:00Z',
    }
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-pa',
      token_type: 'bearer',
      expires_in: 1800,
      user,
    })
    vi.spyOn(authApi, 'refresh').mockRejectedValue(new Error('no cookie'))
    vi.spyOn(projectApi, 'get').mockRejectedValue(
      new ApiError(403, 'FORBIDDEN', 'Platform administrators have zero project payment access.'),
    )
    const listSpy = vi.spyOn(paymentMilestoneApi, 'list')

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const userEv = userEvent.setup()
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/payments`]}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>,
    )
    await userEv.type(await screen.findByLabelText(/email address/i), user.email)
    await userEv.type(screen.getByLabelText(/^password/i), 'TestPass!123')
    await userEv.click(screen.getByRole('button', { name: /sign in/i }))

    expect(
      await screen.findByRole('heading', { name: /^Access Denied$/i }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Payments' })).not.toBeInTheDocument()
    expect(listSpy).not.toHaveBeenCalled()
  })

  it('PM-F2: surfaces server load error with retry and 422 create validation error', async () => {
    const listSpy = vi
      .spyOn(paymentMilestoneApi, 'list')
      .mockRejectedValueOnce(new ApiError(500, 'INTERNAL_ERROR', 'Database timeout'))
      .mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    const createSpy = vi
      .spyOn(paymentMilestoneApi, 'create')
      .mockRejectedValueOnce(new ApiError(422, 'UNSUPPORTED_CURRENCY', 'Only INR is supported in Phase 1.'))

    const { userEv } = await signInAndOpen(
      'PROJECT_ADMINISTRATOR',
      `/projects/${PROJECT_ID}/payments`,
    )
    expect(await screen.findByText(/Unable to load payment milestones/i)).toBeInTheDocument()
    await userEv.click(screen.getByRole('button', { name: /^Retry$/i }))
    expect(await screen.findByText(/No payment milestones yet/i)).toBeInTheDocument()
    expect(listSpy).toHaveBeenCalledTimes(2)

    await userEv.click(screen.getByRole('button', { name: /Create Milestone/i }))
    const createDialog = screen
      .getByRole('heading', { name: /Create Payment Milestone/i })
      .closest('dialog')!
    await userEv.type(within(createDialog).getByLabelText(/Milestone code/i), 'MS-422')
    await userEv.type(within(createDialog).getByLabelText(/Milestone title/i), 'Bad Currency Test')
    await userEv.selectOptions(within(createDialog).getByLabelText(/^Contractor/i), CONTRACTOR_ID)
    await userEv.click(within(createDialog).getByRole('button', { name: /^Create Milestone$/i }))
    expect(
      await within(createDialog).findByText(/Only INR is supported in Phase 1/i),
    ).toBeInTheDocument()
    expect(createSpy).toHaveBeenCalledTimes(1)
  })
})
