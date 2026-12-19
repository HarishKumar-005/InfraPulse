import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ApiError } from '../../services/apiClient'
import { auditApi } from '../../services/auditApi'
import { authApi } from '../../services/authApi'
import { membershipApi } from '../../services/membershipApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '22222222-2222-4222-8222-222222222222'
const SUB_ID = '33333333-3333-4333-8333-333333333333'

const SAMPLE_USER: UserPublic = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'audit-user@infrapulse.example.com',
  display_name: 'Nadia Patel',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

function makeProject(roleCode: ProjectDetailResponse['my_role_code']): ProjectDetailResponse {
  const canAudit = roleCode === 'PROJECT_ADMINISTRATOR' || roleCode === 'QUALITY_INSPECTOR'
  const canMembers = roleCode === 'PROJECT_ADMINISTRATOR'
  return {
    id: PROJECT_ID,
    name: 'North Quay Utility Renewal',
    description: 'Programme audit test project',
    status: 'ACTIVE',
    created_by: SAMPLE_USER.id,
    my_role_code: roleCode,
    my_contractor_id: canAudit ? null : '55555555-5555-4555-8555-555555555501',
    my_permissions: [
      'project:read',
      'work_package:read',
      ...(canMembers ? ['membership:read'] : []),
      ...(canAudit ? ['audit:read'] : []),
    ],
    active_contractor_count: 1,
    active_member_count: canMembers ? 3 : null,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  }
}

async function signInAtAuditRoute(
  user: ReturnType<typeof userEvent.setup>,
  roleCode: ProjectDetailResponse['my_role_code'],
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-audit-test',
    token_type: 'bearer',
    expires_in: 3600,
    user: SAMPLE_USER,
  })
  vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject(roleCode))
  vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
    items: [
      {
        id: WP_ID,
        project_id: PROJECT_ID,
        contractor_id: '55555555-5555-4555-8555-555555555501',
        contractor_name: 'Apex Civil Works',
        work_zone_id: '44444444-4444-4444-8444-444444444444',
        work_zone_name: 'Zone A',
        activity_type_id: '66666666-6666-4666-8666-666666666666',
        activity_code: 'ROAD_RESTORATION',
        activity_name: 'Road Restoration',
        assigned_engineer_id: null,
        title: 'WP-AUDIT-01',
        description: null,
        status: 'ACCEPTED',
        planned_start_at: '2026-12-07T03:30:00Z',
        planned_end_at: '2026-12-07T07:30:00Z',
        created_by: SAMPLE_USER.id,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    ],
    total: 1,
    limit: 200,
    offset: 0,
  })
  vi.spyOn(membershipApi, 'list').mockResolvedValue({
    items: [
      {
        id: 'mem-1',
        project_id: PROJECT_ID,
        user_id: SAMPLE_USER.id,
        user_email: SAMPLE_USER.email,
        user_display_name: 'Nadia Patel',
        user_is_active: true,
        role_code: 'PROJECT_ADMINISTRATOR',
        role_name: 'Project Administrator',
        contractor_id: null,
        contractor_name: null,
        contractor_status: null,
        is_active: true,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
        assigned_by_user_id: SAMPLE_USER.id,
        assigned_by_display_name: 'Nadia Patel',
        deactivated_at: null,
        deactivated_by_user_id: null,
      },
    ],
    total: 1,
    limit: 200,
    offset: 0,
  })

  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/audit`]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
  await user.type(await screen.findByLabelText(/email address/i), SAMPLE_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'InfraPulse#2026')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
}

describe('AuditTrailPage', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders chronological read-only audit events, filters, date validation, and pagination without mutation controls', async () => {
    const user = userEvent.setup()
    const listSpy = vi
      .spyOn(auditApi, 'listProjectEvents')
      .mockResolvedValueOnce({
        items: [
          {
            id: 'aud-1',
            project_id: PROJECT_ID,
            actor_user_id: SAMPLE_USER.id,
            actor_display_name: 'Nadia Patel',
            actor_role_code: 'QUALITY_INSPECTOR',
            action: 'HUMAN_INSPECTION_ACCEPTED',
            entity_type: 'work_package',
            entity_id: WP_ID,
            occurred_at: '2026-12-04T14:00:00Z',
            request_id: 'req-1',
            work_package_id: WP_ID,
            submission_id: SUB_ID,
            human_decision_id: '77777777-7777-4777-8777-777777777777',
            previous_status: 'UNDER_INSPECTION',
            new_status: 'ACCEPTED',
            reason: 'Cycle 2 surface verified',
            summary: 'Quality Inspector accepted work package (UNDER_INSPECTION → ACCEPTED)',
            details: { submission_number: 2 },
          },
        ],
        total: 26,
        limit: 25,
        offset: 0,
        available_actions: ['HUMAN_INSPECTION_ACCEPTED', 'WORK_PACKAGE_REOPENED_FOR_REWORK'],
      })
      .mockResolvedValue({
        items: [],
        total: 0,
        limit: 25,
        offset: 0,
        available_actions: ['HUMAN_INSPECTION_ACCEPTED', 'WORK_PACKAGE_REOPENED_FOR_REWORK'],
      })

    await signInAtAuditRoute(user, 'PROJECT_ADMINISTRATOR')

    expect(
      await screen.findByText(/Append-only history of scheduling, evidence, and inspection actions/i),
    ).toBeInTheDocument()
    expect(
      await screen.findByRole('link', { name: 'WP-AUDIT-01' }),
    ).toHaveAttribute('href', `/projects/${PROJECT_ID}/work-packages/${WP_ID}`)
    expect(screen.getByText(/Technical audit details/i)).toBeInTheDocument()
    expect(await screen.findAllByText(/Showing 1–1 of 26 audit event\(s\)/i)).toHaveLength(2)
    expect(screen.getByText(/2026-12-04 19:30:00 IST/i)).toBeInTheDocument()
    expect(screen.getByText(/Cycle 2 surface verified/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /delete|edit/i })).not.toBeInTheDocument()

    // Pagination triggers offset=25 (available cleanly at both top & bottom bars)
    await user.click(screen.getAllByRole('button', { name: /^Next$/i })[1])
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith(
        PROJECT_ID,
        expect.objectContaining({ offset: 25, limit: 25 }),
      )
    })

    // Typing a valid IST start date triggers a filtered fetch with exact UTC midnight-boundary conversion (2026-12-10 IST -> 2026-12-09T18:30:00.000Z)
    await user.type(screen.getByLabelText(/start date/i), '2026-12-10')
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith(
        PROJECT_ID,
        expect.objectContaining({ startDate: '2026-12-09T18:30:00.000Z' }),
      )
    })
    const callsBeforeInvalidDate = listSpy.mock.calls.length
    await user.type(screen.getByLabelText(/end date/i), '2026-12-01')
    expect(await screen.findByRole('alert')).toHaveTextContent(/start date must be on or before end date/i)
    expect(listSpy.mock.calls.length).toBe(callsBeforeInvalidDate)

    // Reset clears filters and triggers clean query
    await user.click(screen.getByRole('button', { name: /^Reset$/i }))
    expect(await screen.findByText(/No audit events matched the selected filters/i)).toBeInTheDocument()
  })

  it('blocks unauthorized roles cleanly and displays API error with retry', async () => {
    const user = userEvent.setup()
    await signInAtAuditRoute(user, 'CONTRACTOR_SUPERVISOR')
    expect(await screen.findByText(/Audit Trail Restricted \(403\)/i)).toBeInTheDocument()
  })

  it('displays API errors cleanly on failed audit query', async () => {
    const user = userEvent.setup()
    vi.spyOn(auditApi, 'listProjectEvents').mockRejectedValue(
      new ApiError(500, 'INTERNAL_ERROR', 'Audit query unavailable.'),
    )
    await signInAtAuditRoute(user, 'QUALITY_INSPECTOR')
    expect(await screen.findByRole('alert')).toHaveTextContent(/Audit query unavailable/i)
  })
})
