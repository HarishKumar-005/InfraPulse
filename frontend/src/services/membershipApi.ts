import { apiRequest } from './apiClient'
import type {
  AssignableContractorSummary,
  AssignableUserSummary,
  MembershipAssignRequest,
  MembershipListResponse,
  MembershipRead,
  MembershipUpdateRequest,
  RoleCode,
} from '../types/membership'

export interface ListMembershipsParams {
  includeInactive?: boolean
  roleCode?: RoleCode | ''
  limit?: number
  offset?: number
}

export const membershipApi = {
  list(
    projectId: string,
    params: ListMembershipsParams = {},
  ): Promise<MembershipListResponse> {
    const searchParams = new URLSearchParams()
    if (params.includeInactive !== undefined) {
      searchParams.set('include_inactive', String(params.includeInactive))
    }
    if (params.roleCode) {
      searchParams.set('role_code', params.roleCode)
    }
    if (params.limit !== undefined) {
      searchParams.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      searchParams.set('offset', String(params.offset))
    }
    const qs = searchParams.toString()
    const suffix = qs ? `?${qs}` : ''
    return apiRequest<MembershipListResponse>(
      `/projects/${encodeURIComponent(projectId)}/memberships${suffix}`,
      { method: 'GET' },
    )
  },

  listAssignableUsers(projectId: string): Promise<AssignableUserSummary[]> {
    return apiRequest<AssignableUserSummary[]>(
      `/projects/${encodeURIComponent(projectId)}/memberships/assignable-users`,
      { method: 'GET' },
    )
  },

  listAssignableContractors(projectId: string): Promise<AssignableContractorSummary[]> {
    return apiRequest<AssignableContractorSummary[]>(
      `/projects/${encodeURIComponent(projectId)}/memberships/assignable-contractors`,
      { method: 'GET' },
    )
  },

  assign(
    projectId: string,
    payload: MembershipAssignRequest,
  ): Promise<MembershipRead> {
    return apiRequest<MembershipRead>(
      `/projects/${encodeURIComponent(projectId)}/memberships`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  update(
    projectId: string,
    membershipId: string,
    payload: MembershipUpdateRequest,
  ): Promise<MembershipRead> {
    return apiRequest<MembershipRead>(
      `/projects/${encodeURIComponent(projectId)}/memberships/${encodeURIComponent(membershipId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },

  deactivate(projectId: string, membershipId: string): Promise<MembershipRead> {
    return apiRequest<MembershipRead>(
      `/projects/${encodeURIComponent(projectId)}/memberships/${encodeURIComponent(membershipId)}`,
      {
        method: 'DELETE',
      },
    )
  },
}
