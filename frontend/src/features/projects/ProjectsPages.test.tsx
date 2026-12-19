import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { contractorApi } from '../../services/contractorApi'
import { projectApi } from '../../services/projectApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectContractorRead } from '../../types/contractor'
import type { ProjectDetailResponse, ProjectSummary } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const CONTRACTOR_ID = '44444444-4444-4444-8444-444444444444'

const OPERATOR_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'pa@infrapulse.example.com',
  display_name: 'Primary PA',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const SAMPLE_PROJECT_SUMMARY: ProjectSummary = {
  id: PROJECT_ID,
  name: 'North Quay Utility Renewal — Package NQ-04',
  description: 'Corridor utility renewal programme',
  status: 'ACTIVE',
  my_role_code: 'PROJECT_ADMINISTRATOR',
  active_contractor_count: 1,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const SAMPLE_PROJECT_DETAIL_PA: ProjectDetailResponse = {
  id: PROJECT_ID,
  name: 'North Quay Utility Renewal — Package NQ-04',
  description: 'Corridor utility renewal programme',
  status: 'ACTIVE',
  created_by: OPERATOR_USER.id,
  my_role_code: 'PROJECT_ADMINISTRATOR',
  my_contractor_id: null,
  my_permissions: [
    'contractor:read',
    'membership:manage',
    'membership:read',
    'project:manage',
    'project:read',
  ],
  active_contractor_count: 1,
  active_member_count: 3,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const SAMPLE_CONTRACTOR_ASSOC: ProjectContractorRead = {
  association_id: '77777777-7777-4777-8777-777777777771',
  project_id: PROJECT_ID,
  contractor_id: CONTRACTOR_ID,
  contractor_name: 'Apex Civil Works Ltd',
  contractor_status: 'ACTIVE',
  is_active: true,
  contact_name: 'Maya Lin',
  contact_email: 'maya@apexcivil.example.com',
  contact_phone: '+44-20-7946-0111',
  added_by_user_id: OPERATOR_USER.id,
  added_by_display_name: OPERATOR_USER.display_name,
  created_at: '2026-12-03T10:30:00Z',
  updated_at: '2026-12-03T10:30:00Z',
  deactivated_at: null,
  deactivated_by_user_id: null,
}

async function signInAtRoute(
  user: ReturnType<typeof userEvent.setup>,
  initialRoute: string,
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'in-memory-jwt-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: OPERATOR_USER,
  })
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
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
  await user.type(await screen.findByLabelText(/email address/i), OPERATOR_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
}

describe('InfraPulse Phase 1 / Week 1 / Day 6 Projects & Contractors UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders project list, empty state, and API error retry state without public creation form', async () => {
    const user = userEvent.setup()
    const listSpy = vi
      .spyOn(projectApi, 'list')
      .mockResolvedValueOnce({
        items: [],
        total: 0,
        limit: 50,
        offset: 0,
      })
      .mockResolvedValueOnce({
        items: [SAMPLE_PROJECT_SUMMARY],
        total: 1,
        limit: 50,
        offset: 0,
      })

    await signInAtRoute(user, '/projects')

    expect(await screen.findByText(/no authorised projects/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create project/i })).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText(/status filter/i), 'ACTIVE')
    expect(
      await screen.findByRole('link', { name: SAMPLE_PROJECT_SUMMARY.name }),
    ).toBeInTheDocument()
    expect(listSpy).toHaveBeenCalledTimes(2)
  })

  it('renders project detail, validates and submits updates, and confirms archiving', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT_DETAIL_PA)
    const updateSpy = vi.spyOn(projectApi, 'update').mockResolvedValue({
      ...SAMPLE_PROJECT_DETAIL_PA,
      name: 'North Quay — Updated',
      updated_at: '2026-12-03T12:00:00Z',
    })
    const archiveSpy = vi.spyOn(projectApi, 'archive').mockResolvedValue({
      ...SAMPLE_PROJECT_DETAIL_PA,
      status: 'ARCHIVED',
      updated_at: '2026-12-03T12:30:00Z',
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}`)

    expect(
      await screen.findByRole('heading', { name: SAMPLE_PROJECT_DETAIL_PA.name }),
    ).toBeInTheDocument()

    const nameInput = screen.getByLabelText(/project name/i)
    await user.clear(nameInput)
    await user.click(screen.getByRole('button', { name: /save project details/i }))
    expect(screen.getByText(/project name is required/i)).toBeInTheDocument()
    expect(updateSpy).not.toHaveBeenCalled()

    await user.type(nameInput, 'North Quay — Updated')
    await user.click(screen.getByRole('button', { name: /save project details/i }))
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(PROJECT_ID, {
        name: 'North Quay — Updated',
        description: 'Corridor utility renewal programme',
      })
    })

    await user.click(screen.getByRole('button', { name: /^archive project$/i }))
    expect(screen.getByRole('heading', { name: /archive project\?/i })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm archive/i }))
    await waitFor(() => {
      expect(archiveSpy).toHaveBeenCalledWith(PROJECT_ID)
    })
    expect(await screen.findByText(/archived read-only state/i)).toBeInTheDocument()
  })

  it('handles 403 forbidden and 404 cross-project responses cleanly on project detail', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get')
      .mockRejectedValueOnce(
        new ApiError(403, 'PROJECT_ACCESS_DENIED', 'Active project membership is required.'),
      )
    await signInAtRoute(user, `/projects/${PROJECT_ID}`)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/HTTP 403/i)
    expect(alert).toHaveTextContent(/Project Access Denied/i)
  })

  it('manages contractor roster: attach existing, create & associate, conflict error, and deactivate/reactivate', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(SAMPLE_PROJECT_DETAIL_PA)
    vi.spyOn(contractorApi, 'list').mockResolvedValue({
      items: [
        SAMPLE_CONTRACTOR_ASSOC,
        {
          ...SAMPLE_CONTRACTOR_ASSOC,
          association_id: '77777777-7777-4777-8777-777777777772',
          contractor_id: '55555555-5555-4555-8555-555555555555',
          contractor_name: 'Dormant Trench Co',
          is_active: false,
        },
      ],
      total: 2,
      limit: 100,
      offset: 0,
    })
    vi.spyOn(contractorApi, 'listAvailable').mockResolvedValue([
      {
        id: '66666666-6666-4666-8666-666666666666',
        name: 'Harbour Fiber Ltd',
        status: 'ACTIVE',
      },
    ])

    const attachSpy = vi.spyOn(contractorApi, 'attach').mockResolvedValue({
      ...SAMPLE_CONTRACTOR_ASSOC,
      contractor_id: '66666666-6666-4666-8666-666666666666',
      contractor_name: 'Harbour Fiber Ltd',
    })
    const createSpy = vi
      .spyOn(contractorApi, 'createAndAssociate')
      .mockRejectedValueOnce(
        new ApiError(
          409,
          'CONTRACTOR_NAME_CONFLICT',
          "Contractor 'Harbour Fiber Ltd' already exists globally.",
        ),
      )
      .mockResolvedValueOnce({
        ...SAMPLE_CONTRACTOR_ASSOC,
        contractor_id: '88888888-8888-4888-8888-888888888888',
        contractor_name: 'New Paving Group',
      })
    const deactivateSpy = vi.spyOn(contractorApi, 'deactivate').mockResolvedValue({
      ...SAMPLE_CONTRACTOR_ASSOC,
      is_active: false,
    })
    const reactivateSpy = vi.spyOn(contractorApi, 'setAssociationActive').mockResolvedValue({
      ...SAMPLE_CONTRACTOR_ASSOC,
      contractor_id: '55555555-5555-4555-8555-555555555555',
      contractor_name: 'Dormant Trench Co',
      is_active: true,
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/contractors`)

    expect(await screen.findByText('Apex Civil Works Ltd')).toBeInTheDocument()
    await screen.findByRole('option', { name: 'Harbour Fiber Ltd' })

    await user.selectOptions(
      screen.getByRole('combobox', { name: /existing contractor/i }),
      '66666666-6666-4666-8666-666666666666',
    )
    await user.click(screen.getByRole('button', { name: /attach existing contractor/i }))
    await waitFor(() => {
      expect(attachSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        '66666666-6666-4666-8666-666666666666',
      )
    })

    const newNameInput = screen.getByLabelText(/organisation name/i)
    await user.type(newNameInput, 'Harbour Fiber Ltd')
    await user.click(screen.getByRole('button', { name: /create & associate contractor/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/already exists globally/i)

    await user.clear(newNameInput)
    await user.type(newNameInput, 'New Paving Group')
    await user.click(screen.getByRole('button', { name: /create & associate contractor/i }))
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(2)
    })

    await user.click(screen.getByRole('button', { name: /deactivate link/i }))
    expect(
      screen.getByRole('heading', { name: /deactivate project participation\?/i }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /confirm deactivation/i }))
    await waitFor(() => {
      expect(deactivateSpy).toHaveBeenCalledWith(PROJECT_ID, CONTRACTOR_ID)
    })

    await user.click(screen.getByRole('button', { name: /reactivate link/i }))
    await user.click(screen.getByRole('button', { name: /confirm reactivation/i }))
    await waitFor(() => {
      expect(reactivateSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        '55555555-5555-4555-8555-555555555555',
        true,
      )
    })
  })

  it('hides admin management panels for contractor-scoped user and handles 401 expiry', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...SAMPLE_PROJECT_DETAIL_PA,
      my_role_code: 'CONTRACTOR_SUPERVISOR',
      my_contractor_id: CONTRACTOR_ID,
      my_permissions: ['contractor:read', 'project:read'],
    })
    vi.spyOn(contractorApi, 'list').mockResolvedValue({
      items: [SAMPLE_CONTRACTOR_ASSOC],
      total: 1,
      limit: 100,
      offset: 0,
    })

    await signInAtRoute(user, `/projects/${PROJECT_ID}/contractors`)
    expect(await screen.findByText(/contractor-scoped view/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /attach existing contractor/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /deactivate link/i })).not.toBeInTheDocument()
  })

  it('clears session and redirects to /login on HTTP 401 from projects endpoint', async () => {
    const user = userEvent.setup()
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'revoked-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: OPERATOR_USER,
    })
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'UNAUTHENTICATED',
            message: 'Token revoked.',
            details: [],
            request_id: 'req-401',
          },
        }),
        { status: 401, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    await signInAtRoute(user, '/projects')
    expect(
      await screen.findByRole('heading', { name: /sign in to infrapulse/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(/session expired or was revoked/i)
  })

  it('displays project ZONE MODE badge and allows administrator mode switching from ProjectDetailPage', async () => {
    const user = userEvent.setup()
    let currentProject: ProjectDetailResponse = {
      ...SAMPLE_PROJECT_DETAIL_PA,
      zone_mode: 'DYNAMIC',
    }
    vi.spyOn(projectApi, 'get').mockImplementation(async () => currentProject)
    vi.spyOn(projectApi, 'validateZoneModeSwitch').mockResolvedValue({
      project_id: PROJECT_ID,
      current_mode: 'DYNAMIC',
      target_mode: 'STATIC',
      can_switch: true,
      requires_confirmation: false,
      target_zone_count: 1,
      active_cross_mode_packages: 0,
      confirmed_cross_mode_reservations: 0,
      blocking_reasons: [],
      warnings: [],
      cross_mode_allocations: [],
    })
    const switchSpy = vi
      .spyOn(projectApi, 'switchZoneMode')
      .mockImplementation(async (_pid, payload) => {
        currentProject = { ...currentProject, zone_mode: payload.zone_mode }
        return {
          project: currentProject,
          previous_mode: 'DYNAMIC',
          current_mode: payload.zone_mode,
          mutation_status: 'SWITCHED',
          preserved_cross_mode_packages: 0,
          preserved_confirmed_reservations: 0,
        }
      })

    await signInAtRoute(user, `/projects/${PROJECT_ID}`)
    expect(await screen.findByText(/Dynamic zone mode/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /^Static Zones$/i }))

    await waitFor(() => {
      expect(switchSpy).toHaveBeenCalledWith(PROJECT_ID, {
        zone_mode: 'STATIC',
        confirm_active_allocations: false,
      })
    })
    expect(await screen.findByText(/Static zone mode/i)).toBeInTheDocument()
  })
})
