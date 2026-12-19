import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { UserPublic } from '../../types/auth'
import type { RoleCode } from '../../types/membership'
import type { ProjectDetailResponse } from '../../types/project'
import type {
  ActivityEvidenceChecklistConfigResponse,
  EvidenceRequirementAdminRead,
} from '../../types/workPackage'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const ACT_CUT_ID = 'aaaaaaaa-1111-4111-8111-111111111111'

const TEST_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'pa@infrapulse.example.com',
  display_name: 'Primary Project Admin',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

function makeProject(
  roleCode: RoleCode = 'PROJECT_ADMINISTRATOR',
  status: 'ACTIVE' | 'ARCHIVED' = 'ACTIVE',
): ProjectDetailResponse {
  return {
    id: PROJECT_ID,
    name: 'Chennai Utility Corridor Phase 1',
    description: 'Metro road-cutting and cable reinstatement project',
    status,
    created_by: TEST_USER.id,
    my_role_code: roleCode,
    my_contractor_id: null,
    my_permissions:
      roleCode === 'PROJECT_ADMINISTRATOR'
        ? ['project:read', 'project:manage']
        : ['project:read'],
    active_contractor_count: 2,
    active_member_count: 4,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-08T10:00:00Z',
  }
}

const GLOBAL_REQ_MARKOUT: EvidenceRequirementAdminRead = {
  id: 'bbbbbbbb-0001-4000-8000-000000000001',
  project_id: null,
  activity_type_id: ACT_CUT_ID,
  scope: 'GLOBAL',
  code: 'TRENCH_MARKOUT',
  label: 'Pre-Cut Corridor Markout',
  description: 'Confirms painted trench alignment before cutting.',
  photo_guidance: 'Capture 3-5 m street view showing full cut markout.',
  is_required: true,
  display_order: 1,
  is_active: true,
  overrides_global: false,
  is_overridden_by_project: false,
  project_override_active: null,
  created_at: '2026-12-08T08:00:00Z',
  updated_at: '2026-12-08T08:00:00Z',
}

const BASE_CONFIG: ActivityEvidenceChecklistConfigResponse = {
  project_id: PROJECT_ID,
  activity_type_id: ACT_CUT_ID,
  activity_code: 'ROAD_CUTTING',
  activity_name: 'Road Cutting',
  activity_scope: 'GLOBAL',
  inherited_global_items: [GLOBAL_REQ_MARKOUT],
  project_items: [],
  effective_items: [GLOBAL_REQ_MARKOUT],
}

function renderChecklistsApp(initialRoute = `/projects/${PROJECT_ID}/checklists`) {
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

async function signInAsUser(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText(/email address/i), TEST_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'Password!12345')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
}

function setupCommonMocks(roleCode: RoleCode = 'PROJECT_ADMINISTRATOR', status: 'ACTIVE' | 'ARCHIVED' = 'ACTIVE') {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'mock-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: TEST_USER,
  })
  vi.spyOn(authApi, 'getMe').mockResolvedValue(TEST_USER)
  vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject(roleCode, status))
  vi.spyOn(activityApi, 'listActivities').mockResolvedValue({
    items: [
      {
        id: ACT_CUT_ID,
        code: 'ROAD_CUTTING',
        name: 'Road Cutting',
        description: 'Pavement cutting & trench excavation',
        scope: 'GLOBAL',
        project_id: null,
        is_active: true,
        created_at: '2026-12-01T10:00:00Z',
        updated_at: '2026-12-01T10:00:00Z',
      },
    ],
    total: 1,
  })
}

describe('ChecklistsPage', () => {
  afterEach(() => {
    window.sessionStorage.clear()
    vi.restoreAllMocks()
  })

  it('displays inherited global baseline, creates a custom requirement, overrides baseline, edits, deactivates, and reactivates', async () => {
    const user = userEvent.setup()
    setupCommonMocks('PROJECT_ADMINISTRATOR', 'ACTIVE')

    const customReq: EvidenceRequirementAdminRead = {
      id: 'cccccccc-0001-4000-8000-000000000001',
      project_id: PROJECT_ID,
      activity_type_id: ACT_CUT_ID,
      scope: 'PROJECT',
      code: 'TRAFFIC_SIGNAGE',
      label: 'Traffic Cone & Diversion Signage',
      description: 'Mandatory diversion verification for arterial corridor.',
      photo_guidance: 'Show signboard and reflective cones across full lane width.',
      is_required: true,
      display_order: 2,
      is_active: true,
      overrides_global: false,
      is_overridden_by_project: false,
      project_override_active: null,
      created_at: '2026-12-08T10:00:00Z',
      updated_at: '2026-12-08T10:00:00Z',
    }
    const overrideReq: EvidenceRequirementAdminRead = {
      ...GLOBAL_REQ_MARKOUT,
      id: 'cccccccc-0002-4000-8000-000000000002',
      project_id: PROJECT_ID,
      scope: 'PROJECT',
      label: 'Laser-Aligned Corridor Markout',
      overrides_global: true,
      updated_at: '2026-12-08T10:05:00Z',
    }

    let currentConfig: ActivityEvidenceChecklistConfigResponse = structuredClone(BASE_CONFIG)
    vi.spyOn(workPackageApi, 'getActivityChecklistConfig').mockImplementation(
      async () => currentConfig,
    )

    const createSpy = vi
      .spyOn(workPackageApi, 'createProjectRequirement')
      .mockRejectedValueOnce(
        new ApiError(
          409,
          'DUPLICATE_REQUIREMENT_CODE',
          "Requirement code 'TRAFFIC_SIGNAGE' already exists.",
        ),
      )
      .mockImplementationOnce(async (_pid, _aid, payload) => {
        const added = payload.override_global ? overrideReq : customReq
        currentConfig = {
          ...currentConfig,
          inherited_global_items: payload.override_global
            ? [
                {
                  ...GLOBAL_REQ_MARKOUT,
                  is_overridden_by_project: true,
                  project_override_active: true,
                },
              ]
            : currentConfig.inherited_global_items,
          project_items: [...currentConfig.project_items, added],
          effective_items: payload.override_global
            ? [added, ...currentConfig.effective_items.filter((i) => i.code !== added.code)]
            : [...currentConfig.effective_items, added],
        }
        return {
          requirement: added,
          mutation_status: 'CREATED',
          config: currentConfig,
        }
      })
      .mockImplementationOnce(async () => {
        currentConfig = {
          ...currentConfig,
          inherited_global_items: [
            {
              ...GLOBAL_REQ_MARKOUT,
              is_overridden_by_project: true,
              project_override_active: true,
            },
          ],
          project_items: [...currentConfig.project_items, overrideReq],
          effective_items: [overrideReq, customReq],
        }
        return {
          requirement: overrideReq,
          mutation_status: 'CREATED',
          config: currentConfig,
        }
      })

    const updateSpy = vi
      .spyOn(workPackageApi, 'updateProjectRequirement')
      .mockImplementation(async (_pid, reqId, payload) => {
        const updated = {
          ...(currentConfig.project_items.find((i) => i.id === reqId) ?? customReq),
          ...payload,
          updated_at: '2026-12-08T10:15:00Z',
        }
        currentConfig = {
          ...currentConfig,
          project_items: currentConfig.project_items.map((i) => (i.id === reqId ? updated : i)),
          effective_items: currentConfig.effective_items.map((i) =>
            i.id === reqId ? updated : i,
          ),
        }
        return {
          requirement: updated,
          mutation_status: payload.is_active ? 'REACTIVATED' : 'UPDATED',
          config: currentConfig,
        }
      })

    const deactivateSpy = vi
      .spyOn(workPackageApi, 'deactivateProjectRequirement')
      .mockImplementation(async (_pid, reqId) => {
        const deactivated = {
          ...(currentConfig.project_items.find((i) => i.id === reqId) ?? customReq),
          is_active: false,
        }
        currentConfig = {
          ...currentConfig,
          project_items: currentConfig.project_items.map((i) =>
            i.id === reqId ? deactivated : i,
          ),
          effective_items: currentConfig.effective_items.filter((i) => i.id !== reqId),
        }
        return {
          requirement: deactivated,
          mutation_status: 'DEACTIVATED',
          config: currentConfig,
        }
      })

    renderChecklistsApp()
    await signInAsUser(user)

    expect(
      await screen.findByRole('heading', { name: /activity evidence checklists/i }),
    ).toBeInTheDocument()
    expect(
      await screen.findByRole('heading', { name: /checklist requirements for road cutting/i }),
    ).toBeInTheDocument()
    expect(screen.getAllByText('TRENCH_MARKOUT').length).toBeGreaterThanOrEqual(1)

    await user.click(screen.getByRole('button', { name: /inherited standards/i }))
    expect(screen.getByText('TRENCH_MARKOUT')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /all requirements/i }))

    // Add custom requirement -> first attempt surfaces server error cleanly
    await user.click(screen.getByRole('button', { name: /add project requirement/i }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText(/requirement code/i), 'traffic_signage')
    await user.type(
      within(dialog).getByLabelText(/display label/i),
      'Traffic Cone & Diversion Signage',
    )
    await user.click(within(dialog).getByRole('button', { name: /create requirement/i }))
    expect(
      await within(dialog).findByText(/Requirement code 'TRAFFIC_SIGNAGE' already exists\./i),
    ).toBeInTheDocument()

    // Retry submit succeeds and updates Project-Specific table
    await user.click(within(dialog).getByRole('button', { name: /create requirement/i }))
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(2))
    expect(
      await screen.findByText(/Added project requirement "TRAFFIC_SIGNAGE"/i),
    ).toBeInTheDocument()

    // Override inherited global baseline row
    await user.click(screen.getByRole('button', { name: /override for project/i }))
    const ovrDialog = await screen.findByRole('dialog')
    const ovrLabelInput = within(ovrDialog).getByLabelText(/display label/i)
    await user.clear(ovrLabelInput)
    await user.type(ovrLabelInput, 'Laser-Aligned Corridor Markout')
    await user.click(within(ovrDialog).getByRole('button', { name: /save override/i }))
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(3))
    expect(
      await screen.findByText(/Saved project override for "TRENCH_MARKOUT"\./i),
    ).toBeInTheDocument()

    // Deactivate TRAFFIC_SIGNAGE row via confirmation dialog
    const trafficRow = screen.getByText('TRAFFIC_SIGNAGE').closest('tr')!
    await user.click(within(trafficRow).getByRole('button', { name: /^Deactivate$/i }))
    const confirmDlg = await screen.findByRole('dialog')
    await user.click(within(confirmDlg).getByRole('button', { name: /deactivate requirement/i }))
    await waitFor(() => expect(deactivateSpy).toHaveBeenCalledTimes(1))
    expect(
      await screen.findByText(/Deactivated project requirement "TRAFFIC_SIGNAGE"\./i),
    ).toBeInTheDocument()

    // Reactivate via button
    await user.click(screen.getByRole('button', { name: /reactivate/i }))
    await waitFor(() =>
      expect(updateSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        customReq.id,
        expect.objectContaining({ is_active: true }),
      ),
    )
  })

  it('renders read-only mode without mutation buttons for non-administrator roles', async () => {
    const user = userEvent.setup()
    setupCommonMocks('CONTRACTOR_SUPERVISOR', 'ACTIVE')
    vi.spyOn(workPackageApi, 'getActivityChecklistConfig').mockResolvedValue(BASE_CONFIG)

    renderChecklistsApp()
    await signInAsUser(user)

    expect(
      await screen.findByText(/Only Project Administrators can add, override, edit, or deactivate/i),
    ).toBeInTheDocument()
    expect(screen.getAllByText(/Contractor Supervisor/i).length).toBeGreaterThanOrEqual(1)
    expect(
      screen.queryByRole('button', { name: /add project requirement/i }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /override for project/i }),
    ).not.toBeInTheDocument()
  })

  it('locks checklist edits when project status is ARCHIVED', async () => {
    const user = userEvent.setup()
    setupCommonMocks('PROJECT_ADMINISTRATOR', 'ARCHIVED')
    vi.spyOn(workPackageApi, 'getActivityChecklistConfig').mockResolvedValue(BASE_CONFIG)

    renderChecklistsApp()
    await signInAsUser(user)

    expect(
      await screen.findByText(/This project is archived\. Evidence checklists are read-only\./i),
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /add project requirement/i }),
    ).not.toBeInTheDocument()
  })
})
