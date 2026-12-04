import { apiRequest } from './apiClient'
import type {
  AvailableContractorSummary,
  CreateAndAttachContractorRequest,
  ProjectContractorListResponse,
  ProjectContractorRead,
} from '../types/contractor'

export interface ListProjectContractorsParams {
  includeInactive?: boolean
  limit?: number
  offset?: number
}

export const contractorApi = {
  list(
    projectId: string,
    params: ListProjectContractorsParams = {},
  ): Promise<ProjectContractorListResponse> {
    const searchParams = new URLSearchParams()
    if (params.includeInactive !== undefined) {
      searchParams.set('include_inactive', String(params.includeInactive))
    }
    if (params.limit !== undefined) {
      searchParams.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      searchParams.set('offset', String(params.offset))
    }
    const qs = searchParams.toString()
    return apiRequest<ProjectContractorListResponse>(
      `/projects/${encodeURIComponent(projectId)}/contractors${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },

  listAvailable(projectId: string): Promise<AvailableContractorSummary[]> {
    return apiRequest<AvailableContractorSummary[]>(
      `/projects/${encodeURIComponent(projectId)}/contractors/available`,
      { method: 'GET' },
    )
  },

  attach(projectId: string, contractorId: string): Promise<ProjectContractorRead> {
    return apiRequest<ProjectContractorRead>(
      `/projects/${encodeURIComponent(projectId)}/contractors`,
      {
        method: 'POST',
        body: JSON.stringify({ contractor_id: contractorId }),
      },
    )
  },

  createAndAssociate(
    projectId: string,
    payload: CreateAndAttachContractorRequest,
  ): Promise<ProjectContractorRead> {
    return apiRequest<ProjectContractorRead>(
      `/projects/${encodeURIComponent(projectId)}/contractors/create-and-associate`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  setAssociationActive(
    projectId: string,
    contractorId: string,
    isActive: boolean,
  ): Promise<ProjectContractorRead> {
    return apiRequest<ProjectContractorRead>(
      `/projects/${encodeURIComponent(projectId)}/contractors/${encodeURIComponent(contractorId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify({ is_active: isActive }),
      },
    )
  },

  deactivate(projectId: string, contractorId: string): Promise<ProjectContractorRead> {
    return apiRequest<ProjectContractorRead>(
      `/projects/${encodeURIComponent(projectId)}/contractors/${encodeURIComponent(contractorId)}`,
      {
        method: 'DELETE',
      },
    )
  },
}
