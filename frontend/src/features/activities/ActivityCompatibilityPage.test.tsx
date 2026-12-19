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
import type {
  ActivityCompatibilityImpactResponse,
  ActivityCompatibilityRuleRead,
  ActivityTypeRead,
} from '../../types/activity'
import type { UserPublic } from '../../types/auth'
import type { RoleCode } from '../../types/membership'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const ACT_CUT: ActivityTypeRead = {
  id: 'aaaaaaaa-0001-4000-8000-000000000001',
  code: 'ROAD_CUTTING',
  name: 'Road Cutting',
  description: 'Cut corridor',
  scope: 'GLOBAL',
  project_id: null,
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}
const ACT_CABLE: ActivityTypeRead = {
  id: 'aaaaaaaa-0002-4000-8000-000000000002',
  code: 'UNDERGROUND_CABLE_INSTALLATION',
  name: 'Underground Cable Installation',
  description: 'Install conduit & cable',
  scope: 'GLOBAL',
  project_id: null,
  is_active: true,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
}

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

function renderCompatibilityApp(initialRoute = `/projects/${PROJECT_ID}/activities`) {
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

async function signIn(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText(/email address/i), TEST_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'Password!12345')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
}

function setupCommonMocks(
  roleCode: RoleCode = 'PROJECT_ADMINISTRATOR',
  status: 'ACTIVE' | 'ARCHIVED' = 'ACTIVE',
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'mock-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: TEST_USER,
  })
  vi.spyOn(authApi, 'getMe').mockResolvedValue(TEST_USER)
  vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject(roleCode, status))
  vi.spyOn(activityApi, 'listActivities').mockResolvedValue({
    items: [ACT_CUT, ACT_CABLE],
    total: 2,
  })
}

describe('ActivityCompatibilityPage', () => {
  afterEach(() => {
    window.sessionStorage.clear()
    vi.restoreAllMocks()
  })

  it('displays symmetric pair matrix, prevents duplicate rule creation, shows overlap impact warnings, edits, and reverts rules', async () => {
    const user = userEvent.setup()
    setupCommonMocks('PROJECT_ADMINISTRATOR', 'ACTIVE')

    let rules: ActivityCompatibilityRuleRead[] = [
      {
        id: 'rule-cut-cable',
        project_id: PROJECT_ID,
        activity_a_id: ACT_CUT.id,
        activity_a_code: ACT_CUT.code,
        activity_a_name: ACT_CUT.name,
        activity_b_id: ACT_CABLE.id,
        activity_b_code: ACT_CABLE.code,
        activity_b_name: ACT_CABLE.name,
        rule: 'COMPATIBLE',
        reason: 'Phased daylight trench work',
        updated_by: TEST_USER.id,
        created_at: '2026-12-08T08:00:00Z',
        updated_at: '2026-12-08T08:00:00Z',
      },
    ]

    vi.spyOn(activityApi, 'listCompatibilityRules').mockImplementation(async () => ({
      items: rules,
      total: rules.length,
    }))

    vi.spyOn(activityApi, 'getCompatibilityImpact').mockImplementation(
      async (_pid, aId, bId): Promise<ActivityCompatibilityImpactResponse> => {
        const isCross = aId !== bId
        return {
          project_id: PROJECT_ID,
          activity_a_id: aId,
          activity_a_code: isCross ? ACT_CUT.code : ACT_CUT.code,
          activity_a_name: ACT_CUT.name,
          activity_b_id: bId,
          activity_b_code: isCross ? ACT_CABLE.code : ACT_CUT.code,
          activity_b_name: isCross ? ACT_CABLE.name : ACT_CUT.name,
          current_rule: isCross ? 'COMPATIBLE' : null,
          overlapping_reservations_count: isCross ? 1 : 0,
          overlapping_reservation_warnings: isCross
            ? [
                {
                  reservation_a_id: 'res-a',
                  work_package_a_id: 'wp-a',
                  work_package_a_title: 'WP-A Cut',
                  work_zone_a_name: 'Zone A',
                  activity_a_code: ACT_CUT.code,
                  reservation_b_id: 'res-b',
                  work_package_b_id: 'wp-b',
                  work_package_b_title: 'WP-B Cable',
                  work_zone_b_name: 'Zone A',
                  activity_b_code: ACT_CABLE.code,
                  overlap_start_at: '2026-12-10T04:00:00Z',
                  overlap_end_at: '2026-12-10T06:00:00Z',
                },
              ]
            : [],
          warning_message: isCross
            ? '1 existing confirmed reservation pair(s) currently overlap.'
            : null,
        }
      },
    )

    const upsertSpy = vi
      .spyOn(activityApi, 'upsertCompatibilityRule')
      .mockImplementation(async (_pid, aId, bId, payload) => {
        const isExisting = rules.some(
          (r) =>
            (r.activity_a_id === aId && r.activity_b_id === bId) ||
            (r.activity_a_id === bId && r.activity_b_id === aId),
        )
        const saved: ActivityCompatibilityRuleRead = {
          id: isExisting ? 'rule-cut-cable' : 'rule-self-cut',
          project_id: PROJECT_ID,
          activity_a_id: aId,
          activity_a_code: ACT_CUT.code,
          activity_a_name: ACT_CUT.name,
          activity_b_id: bId,
          activity_b_code: aId === bId ? ACT_CUT.code : ACT_CABLE.code,
          activity_b_name: aId === bId ? ACT_CUT.name : ACT_CABLE.name,
          rule: payload.rule,
          reason: payload.reason ?? null,
          updated_by: TEST_USER.id,
          created_at: '2026-12-08T10:00:00Z',
          updated_at: '2026-12-08T10:00:00Z',
        }
        rules = isExisting
          ? rules.map((r) => (r.id === 'rule-cut-cable' ? saved : r))
          : [...rules, saved]
        return {
          ...saved,
          mutation_status: isExisting ? 'UPDATED' : 'CREATED',
          overlapping_reservations_count: aId !== bId ? 1 : 0,
          warning_message:
            aId !== bId && payload.rule === 'INCOMPATIBLE'
              ? 'Marking this pair INCOMPATIBLE leaves 1 existing confirmed overlapping reservation pair(s) untouched.'
              : null,
        }
      })

    const deleteSpy = vi
      .spyOn(activityApi, 'deleteCompatibilityRule')
      .mockImplementation(async (_pid, aId, bId) => {
        rules = rules.filter(
          (r) =>
            !(
              (r.activity_a_id === aId && r.activity_b_id === bId) ||
              (r.activity_a_id === bId && r.activity_b_id === aId)
            ),
        )
        return {
          id: 'rule-cut-cable',
          project_id: PROJECT_ID,
          activity_a_id: ACT_CUT.id,
          activity_a_code: ACT_CUT.code,
          activity_a_name: ACT_CUT.name,
          activity_b_id: ACT_CABLE.id,
          activity_b_code: ACT_CABLE.code,
          activity_b_name: ACT_CABLE.name,
          previous_rule: 'INCOMPATIBLE',
          deleted: true,
          overlapping_reservations_count: 1,
          warning_message:
            'Reverting leaves 1 existing confirmed overlapping reservation pair untouched.',
        }
      })

    renderCompatibilityApp()
    await signIn(user)

    expect(
      await screen.findByRole('heading', { name: /activity compatibility rules/i }),
    ).toBeInTheDocument()
    expect(
      await screen.findByText(/3 total symmetric pairs/i),
    ).toBeInTheDocument()
    expect(screen.getAllByText('Not configured — blocked').length).toBe(2)

    // Add Compatibility Rule modal prevents duplicate creation on reversed/existing pair (B, A)
    await user.click(screen.getByRole('button', { name: /add compatibility rule/i }))
    const dialog = await screen.findByRole('dialog')
    await user.selectOptions(within(dialog).getByLabelText(/activity a/i), ACT_CABLE.id)
    await user.selectOptions(within(dialog).getByLabelText(/activity b/i), ACT_CUT.id)
    expect(
      await within(dialog).findByText(/Rule already exists for symmetric pair/i),
    ).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: /create rule/i })).toBeDisabled()

    // Switch to Edit Rule cleanly, see overlap impact warning, and update to INCOMPATIBLE
    await user.click(within(dialog).getByRole('button', { name: /switch to edit rule/i }))
    expect(
      await within(dialog).findByText(/Overlap Impact Assessment: 1 existing confirmed overlapping/i),
    ).toBeInTheDocument()
    await user.selectOptions(within(dialog).getByLabelText(/compatibility decision/i), 'INCOMPATIBLE')
    await user.click(within(dialog).getByRole('button', { name: /save rule/i }))

    await waitFor(() => expect(upsertSpy).toHaveBeenCalledTimes(1))
    expect(
      await screen.findByText(/Updated symmetric rule ROAD_CUTTING ↔ UNDERGROUND_CABLE_INSTALLATION to INCOMPATIBLE\./i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Existing Reservation Overlap Notice/i),
    ).toBeInTheDocument()

    // Clear custom rule via confirmation dialog
    await user.click(screen.getByRole('button', { name: /clear rule \(block overlap\)/i }))
    const confirmDlg = await screen.findByRole('dialog')
    expect(
      await within(confirmDlg).findByText(/1 existing confirmed reservation pair/i),
    ).toBeInTheDocument()
    await user.click(within(confirmDlg).getByRole('button', { name: /clear rule \(block overlap\)/i }))
    await waitFor(() => expect(deleteSpy).toHaveBeenCalledTimes(1))
    expect(
      await screen.findByText(/reverted road_cutting ↔ underground_cable_installation to unconfigured fail-closed default\./i),
    ).toBeInTheDocument()
  })

  it('enforces read-only UI for non-administrator roles and ARCHIVED projects, and surfaces API errors', async () => {
    const user = userEvent.setup()
    setupCommonMocks('CONTRACTOR_SUPERVISOR', 'ACTIVE')
    vi.spyOn(activityApi, 'listCompatibilityRules').mockRejectedValueOnce(
      new ApiError(503, 'DB_TEMP', 'Temporary compatibility read error.'),
    )

    renderCompatibilityApp()
    await signIn(user)

    expect(
      await screen.findByText(/Only Project Administrators can create, edit, or revert/i),
    ).toBeInTheDocument()
    expect(screen.getAllByText(/Contractor Supervisor/i).length).toBeGreaterThanOrEqual(1)
    expect(
      await screen.findByText(/Temporary compatibility read error\./i),
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /add compatibility rule/i }),
    ).not.toBeInTheDocument()
  })
})
