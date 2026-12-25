import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axe from 'axe-core'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { authApi } from '../../services/authApi'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { projectApi } from '../../services/projectApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const MS_ID = '44444444-4444-4444-8444-444444444444'
const FA_ID = '88888888-8888-4888-8888-888888888888'

const FA_USER: UserPublic = {
  id: FA_ID,
  email: 'fa-axe@infrapulse.example.com',
  display_name: 'Axe FA',
  is_active: true,
  is_platform_admin: false,
  platform_roles: [],
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}

const FA_PROJECT: ProjectDetailResponse = {
  id: PROJECT_ID,
  name: 'OMR Corridor',
  description: 'Finance review project',
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  created_by: FA_ID,
  my_role_code: 'FINANCE_APPROVER',
  my_contractor_id: null,
  my_permissions: [
    'project:read',
    'payment:read',
    'payment:evaluate',
    'payment:authorize',
    'payment:cancel',
    'payment:hold',
  ],
  active_contractor_count: 1,
  active_member_count: 4,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}

const SAMPLE_MS = {
  id: MS_ID,
  project_id: PROJECT_ID,
  contractor_id: '33333333-3333-4333-8333-333333333333',
  contractor_name: 'Deccan Infra',
  milestone_code: 'MS-AXE-01',
  title: 'Utility Duct Restoration',
  description: null,
  contract_reference: 'PO-AXE-1',
  amount: '150000.00',
  currency_code: 'INR',
  currency_display: { code: 'INR' as const, symbol: '₹' as const, locale: 'en-IN' as const },
  amount_configured: true,
  status: 'AUTHORIZATION_REQUESTED' as const,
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
  contractual_verification_notes: 'Verified',
  last_evaluated_at: '2026-12-20T09:30:00Z',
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
}

async function assertNoSeriousAxeViolations(container: HTMLElement) {
  const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
  const bad = results.violations.filter((v) => v.impact === 'critical' || v.impact === 'serious')
  expect(bad, JSON.stringify(bad, null, 2)).toEqual([])
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('Payment Phase 1 Accessibility (PM-F7)', () => {
  it('has zero critical/serious axe violations across Payments list, detail, and Finance workspace', async () => {
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-axe',
      token_type: 'bearer',
      expires_in: 1800,
      user: FA_USER,
    })
    vi.spyOn(authApi, 'refresh').mockRejectedValue(new Error('no cookie'))
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [FA_PROJECT],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue(FA_PROJECT)
    vi.spyOn(paymentMilestoneApi, 'list').mockResolvedValue({
      items: [SAMPLE_MS],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue({
      milestone: SAMPLE_MS,
      contractor: { id: SAMPLE_MS.contractor_id, name: SAMPLE_MS.contractor_name },
      work_packages: [],
      geofence_advisory_summary: {
        has_geofence_advisory_warning: false,
        warning_count: 0,
        checked_evidence_count: 0,
        unchecked_evidence_count: 0,
        status_counts: {},
        warnings: [],
        advisory_only: true,
      },
      eligibility_stale: false,
      events: [],
    })

    for (const route of [
      `/projects/${PROJECT_ID}/payments`,
      `/projects/${PROJECT_ID}/payments/${MS_ID}`,
      '/',
    ]) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const userEv = userEvent.setup()
      const view = render(
        <QueryClientProvider client={qc}>
          <ToastProvider>
            <AuthProvider>
              <MemoryRouter initialEntries={[route]}>
                <AppRoutes />
              </MemoryRouter>
            </AuthProvider>
          </ToastProvider>
        </QueryClientProvider>,
      )
      await userEv.type(await screen.findByLabelText(/email address/i), FA_USER.email)
      await userEv.type(screen.getByLabelText(/^password/i), 'Pass!1234')
      await userEv.click(screen.getByRole('button', { name: /sign in/i }))
      await screen.findByText(/Utility Duct Restoration/i)
      await assertNoSeriousAxeViolations(view.container)
      cleanup()
    }
  })
})
