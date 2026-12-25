import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { authApi } from '../../services/authApi'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectSummary } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const USER_FA: UserPublic = {
  id: '88888888-8888-4888-8888-888888888888',
  email: 'fa@infrapulse.example.com',
  display_name: 'Priya FA',
  is_active: true,
  is_platform_admin: false,
  platform_roles: [],
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}

const PROJ_A: ProjectSummary = {
  id: '11111111-1111-4111-8111-111111111111',
  name: 'Corridor Alpha',
  description: null,
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  my_role_code: 'FINANCE_APPROVER',
  active_contractor_count: 1,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}

const PROJ_B: ProjectSummary = {
  ...PROJ_A,
  id: '22222222-2222-4222-8222-222222222222',
  name: 'Corridor Beta',
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FinanceApproverWorkspace (PM-F6)', () => {
  it('aggregates AUTHORIZATION_REQUESTED milestones across assigned FA projects and formats INR', async () => {
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-fa',
      token_type: 'bearer',
      expires_in: 1800,
      user: USER_FA,
    })
    vi.spyOn(authApi, 'refresh').mockRejectedValue(new Error('no cookie'))
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [PROJ_A, PROJ_B],
      total: 2,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(paymentMilestoneApi, 'list').mockImplementation(async (pid) => {
      if (pid === PROJ_A.id) {
        return {
          items: [
            {
              id: 'ms-a',
              project_id: PROJ_A.id,
              contractor_id: 'c-1',
              contractor_name: 'Alpha Builders',
              milestone_code: 'MS-A1',
              title: 'Alpha Trench Complete',
              description: null,
              contract_reference: null,
              amount: '125000.50',
              currency_code: 'INR',
              currency_display: { code: 'INR', symbol: '₹', locale: 'en-IN' },
              amount_configured: true,
              status: 'AUTHORIZATION_REQUESTED',
              is_internal_authorization_only: true,
              hold_reason_codes: [],
              hold_details: [],
              manual_hold_active: false,
              manual_hold_reason: null,
              manual_hold_by: null,
              manual_hold_at: null,
              contractual_conditions_met: true,
              contractual_verified_by: 'pa-1',
              contractual_verified_at: '2026-12-20T09:00:00Z',
              contractual_verification_notes: null,
              last_evaluated_at: '2026-12-20T09:00:00Z',
              requested_by: 'cs-1',
              requested_at: '2026-12-20T10:00:00Z',
              authorized_by: null,
              authorized_at: null,
              geofence_warning_acknowledged: false,
              geofence_warning_acknowledged_by: null,
              geofence_warning_acknowledged_at: null,
              cancellation_reason: null,
              cancelled_by: null,
              cancelled_at: null,
              active_work_package_count: 1,
              version: 2,
              created_by: 'pa-1',
              created_at: '2026-12-19T08:00:00Z',
              updated_at: '2026-12-20T10:00:00Z',
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        }
      }
      return { items: [], total: 0, limit: 50, offset: 0 }
    })

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const userEv = userEvent.setup()
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={['/']}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>,
    )

    await userEv.type(await screen.findByLabelText(/email address/i), USER_FA.email)
    await userEv.type(screen.getByLabelText(/^password/i), 'Pass!1234')
    await userEv.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByText('Alpha Trench Complete')).toBeInTheDocument()
    expect(screen.getByText('₹1,25,000.50')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Review & authorize/i })).toHaveAttribute(
      'href',
      `/projects/${PROJ_A.id}/payments/ms-a`,
    )
  })

  it('never renders Finance Review workspace for Quality Inspector', async () => {
    const qiUser: UserPublic = {
      ...USER_FA,
      email: 'qi@infrapulse.example.com',
      display_name: 'QI User',
    }
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-qi',
      token_type: 'bearer',
      expires_in: 1800,
      user: qiUser,
    })
    vi.spyOn(authApi, 'refresh').mockRejectedValue(new Error('no cookie'))
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [{ ...PROJ_A, my_role_code: 'QUALITY_INSPECTOR' }],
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
    const paySpy = vi.spyOn(paymentMilestoneApi, 'list')

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const userEv = userEvent.setup()
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={['/']}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>,
    )

    await userEv.type(await screen.findByLabelText(/email address/i), qiUser.email)
    await userEv.type(screen.getByLabelText(/^password/i), 'Pass!1234')
    await userEv.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByRole('heading', { name: /Pending Inspections/i })).toBeInTheDocument()
    expect(screen.queryByText(/Authorization review summary/i)).not.toBeInTheDocument()
    expect(paySpy).not.toHaveBeenCalled()
  })
})
