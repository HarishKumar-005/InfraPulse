import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import {
  financeApproverQueueKey,
  projectPaymentMilestoneDetailKey,
  projectPaymentMilestonesKey,
} from '../../services/queryKeys'
import type { UserPublic } from '../../types/auth'
import type { RoleCode } from '../../types/domain'
import type { PaymentMilestoneDetailResponse } from '../../types/paymentMilestone'
import type { ProjectDetailResponse } from '../../types/project'
import { AuthProvider } from '../auth/AuthContext'

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const MS_ID = '44444444-4444-4444-8444-444444444444'
const CONTRACTOR_ID = '33333333-3333-4333-8333-333333333333'
const WP_ID = '55555555-5555-4555-8555-555555555555'
const EV_ID = '66666666-6666-4666-8666-666666666666'
const SUB_ID = '77777777-7777-4777-8777-777777777777'
const USER_FA = '88888888-8888-4888-8888-888888888888'
const USER_CS = '99999999-9999-4999-8999-999999999999'

const PERMS: Record<RoleCode, string[]> = {
  PROJECT_ADMINISTRATOR: [
    'project:read',
    'project:manage',
    'payment:read',
    'payment:manage',
    'payment:evaluate',
    'payment:cancel',
    'payment:hold',
  ],
  CONTRACTOR_SUPERVISOR: [
    'project:read',
    'payment:read',
    'payment:request_auth',
  ],
  FIELD_ENGINEER: ['project:read'],
  QUALITY_INSPECTOR: ['project:read', 'inspection:decide'],
  FINANCE_APPROVER: [
    'project:read',
    'payment:read',
    'payment:evaluate',
    'payment:authorize',
    'payment:cancel',
    'payment:hold',
  ],
}

function makeDetail(
  overrides: Partial<PaymentMilestoneDetailResponse> = {},
): PaymentMilestoneDetailResponse {
  return {
    milestone: {
      id: MS_ID,
      project_id: PROJECT_ID,
      contractor_id: CONTRACTOR_ID,
      contractor_name: 'Kaveri Infra Ltd',
      milestone_code: 'MS-101',
      title: 'Cable Laying Phase 1',
      description: 'Underground ducting & reinstatement',
      contract_reference: null,
      amount: '75000.00',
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
      contractual_verified_by: '11111111-1111-4111-8111-111111111111',
      contractual_verified_at: '2026-12-21T08:00:00Z',
      contractual_verification_notes: 'BOQ checked',
      last_evaluated_at: '2026-12-21T09:00:00Z',
      requested_by: USER_CS,
      requested_at: '2026-12-21T09:30:00Z',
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
      created_by: '11111111-1111-4111-8111-111111111111',
      created_at: '2026-12-20T08:00:00Z',
      updated_at: '2026-12-21T09:30:00Z',
      ...(overrides.milestone ?? {}),
    },
    contractor: overrides.contractor ?? { id: CONTRACTOR_ID, name: 'Kaveri Infra Ltd' },
    work_packages: overrides.work_packages ?? [
      {
        binding_id: 'bind-1',
        work_package_id: WP_ID,
        title: 'Anna Nagar Trench Cut',
        status: 'ACCEPTED',
        activity_type_code: 'ROAD_CUTTING',
        is_mandatory: true,
        is_active: true,
        accepted_decision_id_snapshot: null,
        accepted_submission_id_snapshot: null,
        human_decision: {
          id: 'dec-1',
          submission_id: SUB_ID,
          decision: 'ACCEPTED',
          inspector_id: 'insp-1',
          inspector_display_name: 'Meera QI',
          comments: 'Looks compliant',
          decided_at: '2026-12-21T07:00:00Z',
        },
        evidence_items: [
          {
            evidence_id: EV_ID,
            submission_id: SUB_ID,
            submission_number: 1,
            submission_status: 'SUBMITTED',
            requirement_id: 'req-1',
            requirement_code: 'TRENCH_COMPLETION',
            requirement_label: 'Trench Completion Photo',
            content_type: 'image/jpeg',
            size_bytes: 20480,
            sha256: 'a'.repeat(64),
            uploaded_at: '2026-12-21T06:00:00Z',
            latest_geofence_status: 'OUTSIDE_ZONE',
          },
        ],
        hold_issues: [],
      },
    ],
    geofence_advisory_summary: overrides.geofence_advisory_summary ?? {
      has_geofence_advisory_warning: true,
      warning_count: 1,
      checked_evidence_count: 1,
      unchecked_evidence_count: 0,
      status_counts: { OUTSIDE_ZONE: 1 },
      warnings: [
        {
          work_package_id: WP_ID,
          evidence_id: EV_ID,
          requirement_code: 'TRENCH_COMPLETION',
          geofence_status: 'OUTSIDE_ZONE',
          reason: 'Reported point 18m outside zone boundary',
        },
      ],
      advisory_only: true,
    },
    eligibility_stale: overrides.eligibility_stale ?? false,
    events: overrides.events ?? [
      {
        id: 'ev-1',
        milestone_id: MS_ID,
        project_id: PROJECT_ID,
        event_type: 'AUTHORIZATION_REQUESTED',
        previous_status: 'ELIGIBLE',
        new_status: 'AUTHORIZATION_REQUESTED',
        actor_user_id: USER_CS,
        actor_display_name: 'Suresh CS',
        actor_role_code: 'CONTRACTOR_SUPERVISOR',
        idempotency_key: 'req-key-1',
        amount_snapshot: '75000.00',
        currency_code_snapshot: 'INR',
        contract_reference_snapshot: null,
        hold_reason_codes: [],
        previous_manual_hold_active: null,
        new_manual_hold_active: null,
        geofence_warning_acknowledged: false,
        geofence_warning_acknowledged_by: null,
        geofence_warning_acknowledged_at: null,
        geofence_advisory_summary: {},
        notes: 'Ready for approval',
        occurred_at: '2026-12-21T09:30:00Z',
        request_id: 'req-http-1',
      },
    ],
  }
}

async function openDetail(role: RoleCode, userId: string = USER_FA) {
  const user: UserPublic = {
    id: userId,
    email: `${role.toLowerCase()}@example.com`,
    display_name: `${role} Reviewer`,
    is_active: true,
    is_platform_admin: false,
    platform_roles: [],
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
  }
  const project: ProjectDetailResponse = {
    id: PROJECT_ID,
    name: 'South Corridor Works',
    description: 'Utility works',
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    created_by: userId,
    my_role_code: role,
    my_contractor_id: role === 'CONTRACTOR_SUPERVISOR' ? CONTRACTOR_ID : null,
    my_permissions: PERMS[role],
    active_contractor_count: 1,
    active_member_count: 4,
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
  }
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'jwt-detail',
    token_type: 'bearer',
    expires_in: 1800,
    user,
  })
  vi.spyOn(authApi, 'refresh').mockRejectedValue(new Error('no cookie'))
  vi.spyOn(projectApi, 'get').mockResolvedValue(project)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const userEv = userEvent.setup()
  render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/payments/${MS_ID}`]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  )
  await userEv.type(await screen.findByLabelText(/email address/i), user.email)
  await userEv.type(screen.getByLabelText(/^password/i), 'Pass!1234')
  await userEv.click(screen.getByRole('button', { name: /sign in/i }))
  return { userEv }
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('PaymentMilestoneDetailPage (PM-F3, PM-F4, PM-F5)', () => {
  it('PM-F3 & PM-F5: requires explicit geofence acknowledgement, sends Idempotency-Key, and handles AUTHORIZED', async () => {
    const detail = makeDetail()
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(detail)
    vi.spyOn(paymentMilestoneApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob(['jpeg-bytes'], { type: 'image/jpeg' }),
    )
    const authSpy = vi.spyOn(paymentMilestoneApi, 'authorize').mockResolvedValue({
      milestone: { ...detail.milestone, status: 'AUTHORIZED', geofence_warning_acknowledged: true },
      mutation_status: 'AUTHORIZED',
      event: null,
      geofence_advisory_summary: detail.geofence_advisory_summary,
    })

    const { userEv } = await openDetail('FINANCE_APPROVER', USER_FA)

    expect(await screen.findByText('Cable Laying Phase 1')).toBeInTheDocument()
    expect(screen.getAllByText('₹75,000.00')).toHaveLength(2)
    expect(screen.getByText(/Advisory geofence warning \(1\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Reviewer: Meera QI/i)).toBeInTheDocument()

    // Open Authorize modal: Confirm button disabled until Q4.1 checkbox checked
    await userEv.click(screen.getByRole('button', { name: /Authorize Milestone/i }))
    const authDialog = screen.getByRole('button', { name: /Confirm authorization/i }).closest('dialog')!
    const confirmBtn = within(authDialog).getByRole('button', { name: /Confirm authorization/i })
    expect(confirmBtn).toBeDisabled()
    expect(authDialog).toHaveTextContent(/does not transfer money/i)

    await userEv.click(screen.getByRole('checkbox', { name: /explicitly acknowledge/i }))
    expect(confirmBtn).toBeEnabled()
    await userEv.click(confirmBtn)

    await waitFor(() => {
      expect(authSpy).toHaveBeenCalledTimes(1)
    })
    const [pid, mid, idemKey, payload] = authSpy.mock.calls[0]
    expect(pid).toBe(PROJECT_ID)
    expect(mid).toBe(MS_ID)
    expect(idemKey).toMatch(/^auth-/)
    expect(payload).toEqual({ notes: null, geofence_warning_acknowledged: true })
  })

  it('PM-F5: preserves stable Idempotency-Key across retry and surfaces 409 MILESTONE_PLACED_ON_HOLD / IDEMPOTENCY_KEY_CONFLICT', async () => {
    const eligibleDetail = makeDetail({
      milestone: { ...makeDetail().milestone, status: 'ELIGIBLE', requested_by: null },
      geofence_advisory_summary: {
        has_geofence_advisory_warning: false,
        warning_count: 0,
        checked_evidence_count: 1,
        unchecked_evidence_count: 0,
        status_counts: { WITHIN_ZONE: 1 },
        warnings: [],
        advisory_only: true,
      },
    })
    const getDetailSpy = vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(eligibleDetail)
    const reqSpy = vi
      .spyOn(paymentMilestoneApi, 'requestAuthorization')
      .mockRejectedValueOnce(new ApiError(409, 'MILESTONE_PLACED_ON_HOLD', 'Revalidation failed; placed on HELD.'))
      .mockRejectedValueOnce(new ApiError(409, 'IDEMPOTENCY_KEY_CONFLICT', 'Key reused with different payload.'))

    const { userEv } = await openDetail('CONTRACTOR_SUPERVISOR', USER_CS)
    expect(await screen.findByRole('button', { name: /Request Authorization/i })).toBeInTheDocument()
    // CS cannot evaluate, apply hold, authorize, or cancel
    expect(screen.queryByRole('button', { name: /Re-evaluate Eligibility/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Apply Hold/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Cancel Milestone/i })).not.toBeInTheDocument()

    await userEv.click(screen.getByRole('button', { name: /Request Authorization/i }))
    const reqDialog = screen.getByRole('button', { name: /Submit request/i }).closest('dialog')!
    await userEv.click(within(reqDialog).getByRole('button', { name: /Submit request/i }))
    expect(await within(reqDialog).findByText(/Revalidation failed; placed on HELD/i)).toBeInTheDocument()
    await waitFor(() => expect(getDetailSpy).toHaveBeenCalledTimes(2))

    await userEv.click(within(reqDialog).getByRole('button', { name: /Submit request/i }))
    expect(await within(reqDialog).findByText(/Key reused with different payload/i)).toBeInTheDocument()
    expect(reqSpy.mock.calls[0][2]).toBe(reqSpy.mock.calls[1][2])
  })

  it('validates mandatory blank reasons on manual hold apply/clear and cancellation', async () => {
    const detail = makeDetail({
      milestone: { ...makeDetail().milestone, status: 'HELD', manual_hold_active: false },
    })
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(detail)
    const holdSpy = vi.spyOn(paymentMilestoneApi, 'applyHold')

    const { userEv } = await openDetail('FINANCE_APPROVER', USER_FA)
    await userEv.click(await screen.findByRole('button', { name: /Apply Hold/i }))
    const dialog = screen.getByRole('button', { name: /Confirm hold/i }).closest('dialog')!
    await userEv.click(within(dialog).getByRole('button', { name: /Confirm hold/i }))
    expect(await within(dialog).findByText(/Provide a non-blank reason/i)).toBeInTheDocument()
    expect(holdSpy).not.toHaveBeenCalled()
  })

  it('PM-F3: clears manual hold without auto-promoting when other blockers remain, and handles cancel + 409', async () => {
    const heldDetail = makeDetail({
      milestone: {
        ...makeDetail().milestone,
        status: 'HELD',
        amount: null,
        currency_code: null,
        currency_display: null,
        amount_configured: false,
        manual_hold_active: true,
        manual_hold_reason: 'Pending audit docs',
        hold_reason_codes: ['MANUAL_COMPLIANCE_HOLD', 'MISSING_CONTRACT_AMOUNT'],
      },
    })
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(heldDetail)
    const clearSpy = vi.spyOn(paymentMilestoneApi, 'clearHold').mockResolvedValue({
      ...heldDetail.milestone,
      manual_hold_active: false,
      manual_hold_reason: null,
      status: 'HELD',
      hold_reason_codes: ['MISSING_CONTRACT_AMOUNT'],
    })
    const cancelSpy = vi
      .spyOn(paymentMilestoneApi, 'cancel')
      .mockRejectedValueOnce(new ApiError(409, 'INVALID_STATE', 'Milestone already authorized.'))

    const { userEv } = await openDetail('FINANCE_APPROVER', USER_FA)
    expect((await screen.findAllByText('Pending audit docs')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('Not configured').length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText('₹0.00')).not.toBeInTheDocument()

    await userEv.click(screen.getByRole('button', { name: /Clear Hold/i }))
    const clearDialog = screen.getByRole('button', { name: /Confirm clear/i }).closest('dialog')!
    await userEv.click(within(clearDialog).getByRole('button', { name: /Confirm clear/i }))
    expect(await within(clearDialog).findByText(/Provide a non-blank reason/i)).toBeInTheDocument()
    expect(clearSpy).not.toHaveBeenCalled()

    await userEv.type(within(clearDialog).getByLabelText(/Mandatory reason/i), 'Docs verified')
    await userEv.click(within(clearDialog).getByRole('button', { name: /Confirm clear/i }))
    await waitFor(() => {
      expect(clearSpy).toHaveBeenCalledWith(PROJECT_ID, MS_ID, { reason: 'Docs verified' })
    })
    expect(await screen.findByText(/Other eligibility requirements remain unmet/i)).toBeInTheDocument()

    await userEv.click(screen.getByRole('button', { name: /Cancel Milestone/i }))
    const cancelDialog = screen.getByRole('button', { name: /Confirm cancel/i }).closest('dialog')!
    await userEv.click(within(cancelDialog).getByRole('button', { name: /Confirm cancel/i }))
    expect(await within(cancelDialog).findByText(/Provide a non-blank reason/i)).toBeInTheDocument()
    await userEv.type(within(cancelDialog).getByLabelText(/Mandatory reason/i), 'Superseded')
    await userEv.click(within(cancelDialog).getByRole('button', { name: /Confirm cancel/i }))
    expect(await within(cancelDialog).findByText(/Milestone already authorized/i)).toBeInTheDocument()
    expect(cancelSpy).toHaveBeenCalledWith(PROJECT_ID, MS_ID, { reason: 'Superseded' })
  })

  it('PM-F3 & PM-F4: supports PA edit terms, contractual verification, WP link/unlink, and cache invalidation', async () => {
    const editableDetail = makeDetail({
      milestone: {
        ...makeDetail().milestone,
        status: 'HELD',
        amount: null,
        currency_code: null,
        currency_display: null,
        amount_configured: false,
        contractual_conditions_met: false,
        requested_by: null,
        hold_reason_codes: ['MISSING_CONTRACT_AMOUNT', 'CONTRACTUAL_CONDITION_UNMET'],
      },
    })
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(editableDetail)
    vi.spyOn(workPackageApi, 'listAllWorkPackages').mockResolvedValue({
      items: [
        {
          id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
          project_id: PROJECT_ID,
          contractor_id: CONTRACTOR_ID,
          contractor_name: 'Kaveri Infra Ltd',
          assigned_zone_mode: 'DYNAMIC',
          work_zone_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
          work_zone_name: 'Zone A',
          activity_type_id: 'act-1',
          activity_code: 'ROAD_CUTTING',
          activity_name: 'Road Cutting',
          title: 'Second Trench Cut',
          description: null,
          status: 'ACCEPTED',
          assigned_engineer_id: null,
          assigned_engineer_name: null,
          planned_start_at: '2026-12-20T08:00:00Z',
          planned_end_at: '2026-12-21T08:00:00Z',
          created_by: USER_FA,
          created_at: '2026-12-20T08:00:00Z',
          updated_at: '2026-12-20T08:00:00Z',
        },
      ],
      total: 1,
      limit: 200,
      offset: 0,
      isTruncated: false,
    })
    const updateSpy = vi
      .spyOn(paymentMilestoneApi, 'update')
      .mockResolvedValue({ ...editableDetail.milestone, amount: '75000.00', currency_code: 'INR' })
    const verifySpy = vi
      .spyOn(paymentMilestoneApi, 'verifyContractualConditions')
      .mockResolvedValue({ ...editableDetail.milestone, contractual_conditions_met: true })
    const linkSpy = vi
      .spyOn(paymentMilestoneApi, 'linkWorkPackage')
      .mockResolvedValue({ ...editableDetail.milestone, active_work_package_count: 2 })
    const unlinkSpy = vi
      .spyOn(paymentMilestoneApi, 'unlinkWorkPackage')
      .mockResolvedValue({ ...editableDetail.milestone, active_work_package_count: 1 })

    const user: UserPublic = {
      id: USER_FA,
      email: 'pa@example.com',
      display_name: 'Priya PA',
      is_active: true,
      is_platform_admin: false,
      platform_roles: [],
      created_at: '2026-12-01T10:00:00Z',
      updated_at: '2026-12-01T10:00:00Z',
    }
    const project: ProjectDetailResponse = {
      id: PROJECT_ID,
      name: 'South Corridor Works',
      description: 'Utility works',
      status: 'ACTIVE',
      zone_mode: 'DYNAMIC',
      created_by: USER_FA,
      my_role_code: 'PROJECT_ADMINISTRATOR',
      my_contractor_id: null,
      my_permissions: PERMS.PROJECT_ADMINISTRATOR,
      active_contractor_count: 1,
      active_member_count: 4,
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
    vi.spyOn(projectApi, 'get').mockResolvedValue(project)
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const invSpy = vi.spyOn(queryClient, 'invalidateQueries')
    const userEv = userEvent.setup()

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/payments/${MS_ID}`]}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>,
    )
    await userEv.type(await screen.findByLabelText(/email address/i), user.email)
    await userEv.type(screen.getByLabelText(/^password/i), 'Pass!1234')
    await userEv.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByRole('button', { name: /Edit terms/i })).toBeInTheDocument()
    // PA never sees Request Authorization or Authorize Milestone
    expect(screen.queryByRole('button', { name: /Request Authorization/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Authorize Milestone/i })).not.toBeInTheDocument()

    await userEv.click(screen.getByRole('button', { name: /Edit terms/i }))
    const editDialog = screen.getByRole('button', { name: /Save changes/i }).closest('dialog')!
    await userEv.type(within(editDialog).getByLabelText(/Authoritative amount/i), '75000.00')
    await userEv.click(within(editDialog).getByRole('button', { name: /Save changes/i }))
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        PROJECT_ID,
        MS_ID,
        expect.objectContaining({ amount: '75000.00', currency_code: 'INR', contract_reference: null }),
      )
    })
    expect(invSpy).toHaveBeenCalledWith({ queryKey: projectPaymentMilestonesKey(PROJECT_ID) })
    expect(invSpy).toHaveBeenCalledWith({ queryKey: projectPaymentMilestoneDetailKey(PROJECT_ID, MS_ID) })
    expect(invSpy).toHaveBeenCalledWith({ queryKey: financeApproverQueueKey() })

    await userEv.click(screen.getByRole('button', { name: /Record verification/i }))
    const verDialog = screen.getByRole('button', { name: /Save verification/i }).closest('dialog')!
    const verNotes = within(verDialog).getByLabelText(/Verification notes/i)
    await userEv.clear(verNotes)
    await userEv.type(verNotes, 'BOQ signed off')
    await userEv.click(within(verDialog).getByRole('button', { name: /Save verification/i }))
    await waitFor(() => {
      expect(verifySpy).toHaveBeenCalledWith(PROJECT_ID, MS_ID, {
        contractual_conditions_met: true,
        notes: 'BOQ signed off',
      })
    })

    await userEv.click(screen.getByRole('button', { name: /Link Work Package/i }))
    const linkDialog = screen.getByRole('button', { name: /Link package/i }).closest('dialog')!
    await within(linkDialog).findByRole('option', { name: /Second Trench Cut/i })
    await userEv.selectOptions(
      within(linkDialog).getByLabelText(/Work package \(mandatory\)/i),
      'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    )
    await userEv.click(within(linkDialog).getByRole('button', { name: /Link package/i }))
    await waitFor(() => {
      expect(linkSpy).toHaveBeenCalledWith(PROJECT_ID, MS_ID, {
        work_package_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        is_mandatory: true,
      })
    })

    await userEv.click(screen.getByRole('button', { name: /^Unlink$/i }))
    await waitFor(() => expect(unlinkSpy).toHaveBeenCalledWith(PROJECT_ID, MS_ID, WP_ID))
  })

  it('PM-F3: opens frozen evidence preview modal and handles 404 error cleanly', async () => {
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(makeDetail())
    const dlSpy = vi
      .spyOn(paymentMilestoneApi, 'downloadEvidenceContent')
      .mockResolvedValueOnce(new Blob(['jpeg-bytes'], { type: 'image/jpeg' }))
      .mockRejectedValueOnce(new ApiError(404, 'NOT_FOUND', 'Evidence not linked'))

    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-evidence')
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)

    const { userEv } = await openDetail('FINANCE_APPROVER', USER_FA)
    await userEv.click(await screen.findByRole('button', { name: /^Preview$/i }))
    expect(
      await screen.findByAltText(/Trench Completion Photo frozen evidence snapshot/i),
    ).toBeInTheDocument()
    expect(dlSpy).toHaveBeenCalledTimes(1)
    expect(createUrlSpy).toHaveBeenCalled()

    await userEv.click(screen.getByRole('button', { name: /^Close$/i }))
    await waitFor(() => expect(revokeUrlSpy).toHaveBeenCalledWith('blob:mock-evidence'))

    await userEv.click(screen.getByRole('button', { name: /^Preview$/i }))
    expect(
      await screen.findByText(/This evidence item is not available for this milestone/i),
    ).toBeInTheDocument()
  })

  it.each(['FIELD_ENGINEER', 'QUALITY_INSPECTOR'] as const)(
    'PM-F4: blocks direct /payments/:milestoneId URL for %s without calling getDetail',
    async (role) => {
      const detailSpy = vi.spyOn(paymentMilestoneApi, 'getDetail')
      await openDetail(role, USER_FA)
      expect(
        await screen.findByRole('heading', { name: /Payment Milestone Access Denied/i }),
      ).toBeInTheDocument()
      expect(detailSpy).not.toHaveBeenCalled()
    },
  )

  it('PM-F5: disables authorize confirm button while request is pending (double-submit guard)', async () => {
    const detail = makeDetail()
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(detail)
    const deferred: {
      resolve: (value: Awaited<ReturnType<typeof paymentMilestoneApi.authorize>>) => void
    } = {
      resolve: () => undefined,
    }
    const authSpy = vi.spyOn(paymentMilestoneApi, 'authorize').mockImplementation(
      () =>
        new Promise((resolve) => {
          deferred.resolve = resolve
        }),
    )

    const { userEv } = await openDetail('FINANCE_APPROVER', USER_FA)
    await userEv.click(await screen.findByRole('button', { name: /Authorize Milestone/i }))
    await userEv.click(screen.getByRole('checkbox', { name: /explicitly acknowledge/i }))
    const confirmBtn = screen.getByRole('button', { name: /Confirm authorization/i })
    await userEv.click(confirmBtn)
    await waitFor(() => expect(authSpy).toHaveBeenCalledTimes(1))
    expect(screen.getByRole('button', { name: /Submitting\.\.\./i })).toBeDisabled()
    deferred.resolve({
      milestone: { ...detail.milestone, status: 'AUTHORIZED' },
      mutation_status: 'AUTHORIZED',
      event: null,
      geofence_advisory_summary: detail.geofence_advisory_summary,
    })
    expect(await screen.findByText(/AUTHORIZED — Not Settled/i)).toBeInTheDocument()
  })

  it('renders multiple hold_details with identical code and work_package_id without duplicate React keys', async () => {
    const consoleErrSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const detail = makeDetail({
      milestone: {
        ...makeDetail().milestone,
        status: 'HELD',
        hold_reason_codes: ['PENDING_HUMAN_ACCEPTANCE'],
        hold_details: [
          {
            code: 'PENDING_HUMAN_ACCEPTANCE',
            work_package_id: WP_ID,
            message: 'First blocker detail for same work package.',
          },
          {
            code: 'PENDING_HUMAN_ACCEPTANCE',
            work_package_id: WP_ID,
            message: 'Second blocker detail for same work package.',
          },
        ],
      },
    })
    vi.spyOn(paymentMilestoneApi, 'getDetail').mockResolvedValue(detail)

    await openDetail('PROJECT_ADMINISTRATOR', USER_FA)
    expect(await screen.findByText(/First blocker detail for same work package/i)).toBeInTheDocument()
    expect(screen.getByText(/Second blocker detail for same work package/i)).toBeInTheDocument()

    const dupKeyErrors = consoleErrSpy.mock.calls.filter((args) =>
      args.some((arg) => typeof arg === 'string' && arg.includes('same key')),
    )
    expect(dupKeyErrors).toHaveLength(0)
  })
})
