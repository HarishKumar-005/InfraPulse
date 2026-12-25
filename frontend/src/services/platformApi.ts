import type { AuditEventListResponse } from '../types/audit'
import type {
  FinanceApproverListResponse,
  FinanceApproverMutationResponse,
  InvitationAcceptResponse,
  InvitationIssueResponse,
  InvitationPreviewResponse,
  InvitationRevokeResponse,
  PlatformAdminListResponse,
  PlatformAdminMutationResponse,
  PlatformAdminUserListResponse,
  PlatformProjectCreateRequest,
  PlatformProjectCreateResponse,
  PlatformProjectDetailResponse,
  PlatformProjectListResponse,
} from '../types/platformAdmin'
import { apiRequest } from './apiClient'

export const platformApi = {
  listUsers(search?: string, limit = 100): Promise<PlatformAdminUserListResponse> {
    const qs = new URLSearchParams({ limit: String(limit) })
    if (search?.trim()) qs.set('search', search.trim())
    return apiRequest<PlatformAdminUserListResponse>(`/platform-admin/users?${qs.toString()}`)
  },

  listPlatformAdmins(includeInactive = false): Promise<PlatformAdminListResponse> {
    const qs = new URLSearchParams()
    if (includeInactive) qs.set('include_inactive', 'true')
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiRequest<PlatformAdminListResponse>(`/platform-admin/platform-admins${suffix}`)
  },

  grantPlatformAdmin(body: { user_id?: string; email?: string }): Promise<PlatformAdminMutationResponse> {
    return apiRequest<PlatformAdminMutationResponse>('/platform-admin/platform-admins', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  },

  revokePlatformAdmin(userId: string): Promise<PlatformAdminMutationResponse> {
    return apiRequest<PlatformAdminMutationResponse>(`/platform-admin/platform-admins/${userId}`, {
      method: 'DELETE',
    })
  },

  listProjects(params: {
    status?: string
    search?: string
    limit?: number
    offset?: number
  } = {}): Promise<PlatformProjectListResponse> {
    const qs = new URLSearchParams()
    if (params.status) qs.set('status', params.status)
    if (params.search?.trim()) qs.set('search', params.search.trim())
    if (params.limit !== undefined) qs.set('limit', String(params.limit))
    if (params.offset !== undefined) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiRequest<PlatformProjectListResponse>(`/platform-admin/projects${suffix}`)
  },

  createProject(body: PlatformProjectCreateRequest): Promise<PlatformProjectCreateResponse> {
    return apiRequest<PlatformProjectCreateResponse>('/platform-admin/projects', {
      method: 'POST',
      body: JSON.stringify(body),
    })
  },

  getProject(projectId: string): Promise<PlatformProjectDetailResponse> {
    return apiRequest<PlatformProjectDetailResponse>(`/platform-admin/projects/${projectId}`)
  },

  assignProjectAdmin(
    projectId: string,
    body: { user_id?: string; email?: string },
  ): Promise<PlatformProjectDetailResponse> {
    return apiRequest<PlatformProjectDetailResponse>(`/platform-admin/projects/${projectId}/admins`, {
      method: 'POST',
      body: JSON.stringify(body),
    })
  },

  listFinanceApprovers(
    projectId: string,
    includeInactive = true,
  ): Promise<FinanceApproverListResponse> {
    const qs = new URLSearchParams()
    if (!includeInactive) qs.set('include_inactive', 'false')
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiRequest<FinanceApproverListResponse>(
      `/platform-admin/projects/${projectId}/finance-approvers${suffix}`,
    )
  },

  assignFinanceApprover(
    projectId: string,
    body: { user_id: string; reason: string },
  ): Promise<FinanceApproverMutationResponse> {
    return apiRequest<FinanceApproverMutationResponse>(
      `/platform-admin/projects/${projectId}/finance-approvers`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    )
  },

  revokeFinanceApprover(
    projectId: string,
    userId: string,
    body: { reason: string },
  ): Promise<FinanceApproverMutationResponse> {
    return apiRequest<FinanceApproverMutationResponse>(
      `/platform-admin/projects/${projectId}/finance-approvers/${userId}`,
      {
        method: 'DELETE',
        body: JSON.stringify(body),
      },
    )
  },

  issueInvitation(
    projectId: string,
    body: { email: string; expires_in_hours?: number },
  ): Promise<InvitationIssueResponse> {
    return apiRequest<InvitationIssueResponse>(`/platform-admin/projects/${projectId}/invitations`, {
      method: 'POST',
      body: JSON.stringify(body),
    })
  },

  revokeInvitation(projectId: string, invitationId: string): Promise<InvitationRevokeResponse> {
    return apiRequest<InvitationRevokeResponse>(
      `/platform-admin/projects/${projectId}/invitations/${invitationId}/revoke`,
      { method: 'POST' },
    )
  },

  archiveProject(projectId: string): Promise<PlatformProjectDetailResponse> {
    return apiRequest<PlatformProjectDetailResponse>(`/platform-admin/projects/${projectId}/archive`, {
      method: 'POST',
    })
  },

  listAuditEvents(params: {
    scope?: 'ALL' | 'PLATFORM_ONLY' | 'PROJECT'
    projectId?: string
    action?: string
    actorId?: string
    limit?: number
    offset?: number
  } = {}): Promise<AuditEventListResponse> {
    const qs = new URLSearchParams()
    if (params.scope) qs.set('scope', params.scope)
    if (params.projectId) qs.set('project_id', params.projectId)
    if (params.action) qs.set('action', params.action)
    if (params.actorId) qs.set('actor_id', params.actorId)
    if (params.limit !== undefined) qs.set('limit', String(params.limit))
    if (params.offset !== undefined) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiRequest<AuditEventListResponse>(`/platform-admin/audit-events${suffix}`)
  },
}

export const invitationsApi = {
  preview(token: string): Promise<InvitationPreviewResponse> {
    return apiRequest<InvitationPreviewResponse>('/invitations/preview', {
      method: 'POST',
      body: JSON.stringify({ token }),
      skipAuth: true,
    })
  },

  accept(token: string): Promise<InvitationAcceptResponse> {
    return apiRequest<InvitationAcceptResponse>('/invitations/accept', {
      method: 'POST',
      body: JSON.stringify({ token }),
    })
  },

  registerAndAccept(body: {
    token: string
    display_name: string
    password: string
  }): Promise<InvitationAcceptResponse> {
    return apiRequest<InvitationAcceptResponse>('/invitations/register-and-accept', {
      method: 'POST',
      body: JSON.stringify(body),
      skipAuth: true,
    })
  },
}
