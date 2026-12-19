import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axe from 'axe-core'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { activityApi } from '../../services/activityApi'
import { auditApi } from '../../services/auditApi'
import { authApi } from '../../services/authApi'
import { contractorApi } from '../../services/contractorApi'
import { membershipApi } from '../../services/membershipApi'
import { platformApi } from '../../services/platformApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const USER_ID = '11111111-1111-4111-8111-111111111111'

const PA_USER: UserPublic = {
  id: USER_ID,
  email: 'pa@infrapulse.example.com',
  display_name: 'Primary PA',
  is_active: true,
  is_platform_admin: false,
  platform_roles: [],
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const PA_PROJECT: ProjectDetailResponse = {
  id: PROJECT_ID,
  name: 'OMR Metro Utility Package',
  description: 'Corridor utility coordination',
  status: 'ACTIVE',
  zone_mode: 'DYNAMIC',
  created_by: USER_ID,
  my_role_code: 'PROJECT_ADMINISTRATOR',
  my_contractor_id: null,
  my_permissions: [
    'project:read',
    'project:manage',
    'membership:read',
    'membership:manage',
    'contractor:read',
    'work_zone:read',
    'work_zone:manage',
    'work_package:read',
    'reservation:read',
    'audit:read',
  ],
  active_contractor_count: 1,
  active_member_count: 3,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

async function runAxeStructuralAudit(container: HTMLElement) {
  // jsdom does not paint CSS/Tailwind tokens; live Chromium handles WCAG contrast separately.
  const results = await axe.run(container, {
    rules: {
      'color-contrast': { enabled: false },
    },
  })
  const seriousOrCritical = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious',
  )
  return {
    violations: seriousOrCritical,
    allViolations: results.violations,
  }
}

async function renderSignedInRoute(route: string) {
  const user = userEvent.setup()
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-axe',
    token_type: 'bearer',
    expires_in: 1800,
    user: PA_USER,
  })
  vi.spyOn(projectApi, 'list').mockResolvedValue({
    items: [PA_PROJECT],
    total: 1,
    limit: 50,
    offset: 0,
  })
  vi.spyOn(projectApi, 'get').mockResolvedValue(PA_PROJECT)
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
  vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [] })
  vi.spyOn(activityApi, 'listActivities').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(activityApi, 'listCompatibilityRules').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(contractorApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 })
  vi.spyOn(contractorApi, 'listAvailable').mockResolvedValue([])
  vi.spyOn(membershipApi, 'list').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 })
  vi.spyOn(membershipApi, 'listAssignableUsers').mockResolvedValue([])
  vi.spyOn(membershipApi, 'listAssignableContractors').mockResolvedValue([])
  vi.spyOn(auditApi, 'listProjectEvents').mockResolvedValue({
    items: [],
    total: 0,
    limit: 25,
    offset: 0,
    available_actions: [],
  })

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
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
  await user.type(await screen.findByLabelText(/email address/i), PA_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'Password123456')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
  return { ...view, user }
}

describe('P1 Fourth Automated Accessibility (axe-core)', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('has zero critical/serious axe violations on LoginPage including validation state', async () => {
    const user = userEvent.setup()
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { container } = render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={['/login']}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>,
    )

    expect(await screen.findByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()
    const cleanAudit = await runAxeStructuralAudit(container)
    expect(cleanAudit.violations).toEqual([])

    await user.click(screen.getByRole('button', { name: /^sign in$/i }))
    const errAudit = await runAxeStructuralAudit(container)
    expect(errAudit.violations).toEqual([])
  })

  it.each([
    { path: '/', heading: /Project Overview/i },
    { path: '/projects', heading: /^Projects$/i },
    { path: `/projects/${PROJECT_ID}`, heading: /OMR Metro Utility Package/i },
    { path: `/projects/${PROJECT_ID}/members`, heading: /^Project Memberships$/i },
    { path: `/projects/${PROJECT_ID}/contractors`, heading: /^Contractors$/i },
    { path: `/projects/${PROJECT_ID}/activities`, heading: /Activity Compatibility Rules/i },
    { path: `/projects/${PROJECT_ID}/checklists`, heading: /Activity Evidence Checklists/i },
    { path: `/projects/${PROJECT_ID}/audit`, heading: /^Audit Log$/i },
    { path: '/profile', heading: /Operator Profile/i },
    { path: '/no-such-route', heading: /We couldn’t find that InfraPulse page/i },
  ])('has zero critical/serious axe violations on $path', async ({ path, heading }) => {
    const { container } = await renderSignedInRoute(path)
    await screen.findByRole('heading', { name: heading })
    const audit = await runAxeStructuralAudit(container)
    expect(audit.violations, `Violations on ${path}`).toEqual([])
  })

  it('has zero critical/serious axe violations on PlatformAdminPage including tabs and dialogs', async () => {
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
        this.setAttribute('open', 'true')
      }
    }
    const platUser: UserPublic = {
      ...PA_USER,
      email: 'platformadmin@infrapulse.example.com',
      is_platform_admin: true,
      platform_roles: ['PLATFORM_ADMINISTRATOR'],
    }
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-plat-axe',
      token_type: 'bearer',
      expires_in: 1800,
      user: platUser,
    })
    vi.spyOn(platformApi, 'listUsers').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(platformApi, 'listProjects').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 })

    const user = userEvent.setup()
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { container } = render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/platform-admin']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
    await user.type(await screen.findByLabelText(/email address/i), platUser.email)
    await user.type(screen.getByLabelText(/^password/i), 'Password123456')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))
    await screen.findByRole('heading', { name: 'Platform Administration' })

    const baseAudit = await runAxeStructuralAudit(container)
    expect(baseAudit.violations).toEqual([])

    await user.click(screen.getByRole('button', { name: /create project/i }))
    await screen.findByRole('heading', { name: /create infrastructure project/i })
    const dialogAudit = await runAxeStructuralAudit(container)
    expect(dialogAudit.violations).toEqual([])
  })
})
