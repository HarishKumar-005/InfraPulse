import { apiRequest, apiRequestBlob } from './apiClient'
import { fetchAllPaginated, type PaginatedCollection } from '../utils/pagination'
import type {
  AuthorizeMilestonePayload,
  CancelMilestoneRequest,
  ContractualVerificationRequest,
  ManualHoldRequest,
  PaymentMilestoneCreateRequest,
  PaymentMilestoneDetailResponse,
  PaymentMilestoneEvaluationResponse,
  PaymentMilestoneListResponse,
  PaymentMilestoneRead,
  PaymentMilestoneStatus,
  PaymentMilestoneTransitionResponse,
  PaymentMilestoneUpdateRequest,
  PaymentMilestoneWorkPackageLinkRequest,
  RequestAuthorizationPayload,
} from '../types/paymentMilestone'

export interface ListPaymentMilestonesParams {
  status?: PaymentMilestoneStatus | ''
  contractorId?: string
  limit?: number
  offset?: number
}

function basePath(projectId: string): string {
  return `/projects/${encodeURIComponent(projectId)}/payment-milestones`
}

export const paymentMilestoneApi = {
  list(
    projectId: string,
    params: ListPaymentMilestonesParams = {},
  ): Promise<PaymentMilestoneListResponse> {
    const searchParams = new URLSearchParams()
    if (params.status) {
      searchParams.set('status', params.status)
    }
    if (params.contractorId) {
      searchParams.set('contractor_id', params.contractorId)
    }
    if (params.limit !== undefined) {
      searchParams.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      searchParams.set('offset', String(params.offset))
    }
    const qs = searchParams.toString()
    return apiRequest<PaymentMilestoneListResponse>(`${basePath(projectId)}${qs ? `?${qs}` : ''}`, {
      method: 'GET',
    })
  },

  listAll(
    projectId: string,
    params: Omit<ListPaymentMilestonesParams, 'limit' | 'offset'> = {},
  ): Promise<PaginatedCollection<PaymentMilestoneRead>> {
    return fetchAllPaginated(({ limit, offset }) =>
      paymentMilestoneApi.list(projectId, {
        ...params,
        limit,
        ...(offset !== undefined ? { offset } : {}),
      }),
    )
  },

  getDetail(projectId: string, milestoneId: string): Promise<PaymentMilestoneDetailResponse> {
    return apiRequest<PaymentMilestoneDetailResponse>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}`,
      { method: 'GET' },
    )
  },

  create(
    projectId: string,
    payload: PaymentMilestoneCreateRequest,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(basePath(projectId), {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  update(
    projectId: string,
    milestoneId: string,
    payload: PaymentMilestoneUpdateRequest,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },

  linkWorkPackage(
    projectId: string,
    milestoneId: string,
    payload: PaymentMilestoneWorkPackageLinkRequest,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/work-packages`,
      {
        method: 'POST',
        body: JSON.stringify({ ...payload, is_mandatory: true }),
      },
    )
  },

  unlinkWorkPackage(
    projectId: string,
    milestoneId: string,
    workPackageId: string,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/work-packages/${encodeURIComponent(workPackageId)}`,
      { method: 'DELETE' },
    )
  },

  verifyContractualConditions(
    projectId: string,
    milestoneId: string,
    payload: ContractualVerificationRequest,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/contractual-verification`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  evaluate(
    projectId: string,
    milestoneId: string,
  ): Promise<PaymentMilestoneEvaluationResponse> {
    return apiRequest<PaymentMilestoneEvaluationResponse>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/evaluate`,
      { method: 'POST' },
    )
  },

  applyHold(
    projectId: string,
    milestoneId: string,
    payload: ManualHoldRequest,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/hold`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  clearHold(
    projectId: string,
    milestoneId: string,
    payload: ManualHoldRequest,
  ): Promise<PaymentMilestoneRead> {
    return apiRequest<PaymentMilestoneRead>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/hold/clear`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  requestAuthorization(
    projectId: string,
    milestoneId: string,
    idempotencyKey: string,
    payload: RequestAuthorizationPayload = {},
  ): Promise<PaymentMilestoneTransitionResponse> {
    return apiRequest<PaymentMilestoneTransitionResponse>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/request-authorization`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: JSON.stringify(payload),
      },
    )
  },

  authorize(
    projectId: string,
    milestoneId: string,
    idempotencyKey: string,
    payload: AuthorizeMilestonePayload = {},
  ): Promise<PaymentMilestoneTransitionResponse> {
    return apiRequest<PaymentMilestoneTransitionResponse>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/authorize`,
      {
        method: 'POST',
        headers: { 'Idempotency-Key': idempotencyKey },
        body: JSON.stringify(payload),
      },
    )
  },

  cancel(
    projectId: string,
    milestoneId: string,
    payload: CancelMilestoneRequest,
  ): Promise<PaymentMilestoneTransitionResponse> {
    return apiRequest<PaymentMilestoneTransitionResponse>(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/cancel`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  downloadEvidenceContent(
    projectId: string,
    milestoneId: string,
    evidenceId: string,
  ): Promise<Blob> {
    return apiRequestBlob(
      `${basePath(projectId)}/${encodeURIComponent(milestoneId)}/evidence/${encodeURIComponent(evidenceId)}/content`,
      { method: 'GET' },
    )
  },
}
