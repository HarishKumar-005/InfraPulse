import type { UserPublic } from './auth'
import type { RoleCode } from './membership'
import type { ProjectStatus } from './project'

export type PlatformRoleCode = 'PLATFORM_ADMINISTRATOR'
export type PlatformAdminMutationStatus = 'ASSIGNED' | 'DEACTIVATED' | 'UNCHANGED'
export type FinanceApproverMutationStatus = 'ASSIGNED' | 'REACTIVATED' | 'DEACTIVATED'
export type InvitationStatus = 'PENDING' | 'ACCEPTED' | 'REVOKED' | 'EXPIRED'
export type EmailDeliveryStatus = 'NOT_APPLICABLE' | 'SENT' | 'FAILED' | 'NOT_CONFIGURED'

export interface PlatformAdminUserSummary {
  id: string
  email: string
  display_name: string
  is_active: boolean
  is_platform_admin: boolean
  is_finance_approver?: boolean
  created_at: string
}

export interface PlatformAdminUserListResponse {
  items: PlatformAdminUserSummary[]
  total: number
}

export interface PlatformAdminAssignmentRead {
  id: string
  user_id: string
  user_email: string
  user_display_name: string
  user_is_active: boolean
  role_code: PlatformRoleCode
  is_active: boolean
  assigned_by_user_id: string | null
  assigned_at: string
  deactivated_at: string | null
}

export interface PlatformAdminListResponse {
  items: PlatformAdminAssignmentRead[]
  active_count: number
  total: number
}

export interface PlatformAdminMutationResponse {
  assignment: PlatformAdminAssignmentRead
  mutation_status: PlatformAdminMutationStatus
  active_platform_admin_count: number
}

export interface PlatformProjectAdminMemberRead {
  membership_id: string
  user_id: string
  user_email: string
  user_display_name: string
  is_active: boolean
  assigned_at: string
}

export interface PlatformProjectInvitationSummaryRead {
  id: string
  invited_email: string
  role_code: RoleCode
  status: InvitationStatus
  expires_at: string
  created_at: string
  accepted_at: string | null
  revoked_at: string | null
}

export interface PlatformProjectSummary {
  id: string
  name: string
  description: string | null
  status: ProjectStatus
  created_by: string
  active_admin_count: number
  active_contractor_count: number
  active_member_count: number
  pending_invitation_count: number
  created_at: string
  updated_at: string
}

export interface PlatformProjectListResponse {
  items: PlatformProjectSummary[]
  total: number
  limit: number
  offset: number
}

export interface PlatformProjectDetailResponse {
  project: PlatformProjectSummary
  project_admins: PlatformProjectAdminMemberRead[]
  invitations: PlatformProjectInvitationSummaryRead[]
  active_work_package_count: number
  confirmed_reservation_count: number
}

export interface PlatformProjectCreateRequest {
  name: string
  description?: string | null
  initial_admin_user_id?: string | null
  initial_admin_email?: string | null
  send_invitation?: boolean
  assign_creator_as_project_admin?: boolean
}

export interface PlatformProjectCreateResponse {
  project: PlatformProjectDetailResponse
  assignment_mode: 'DIRECT_MEMBERSHIP' | 'INVITATION_ISSUED'
  creator_assigned_as_project_admin?: boolean
  invitation_delivery_status: EmailDeliveryStatus
  invitation_delivery_error: string | null
  one_time_invitation_url: string | null
}

export interface InvitationIssueResponse {
  invitation: PlatformProjectInvitationSummaryRead
  delivery_status: EmailDeliveryStatus
  delivery_error: string | null
  one_time_invitation_url: string | null
}

export interface InvitationRevokeResponse {
  invitation: PlatformProjectInvitationSummaryRead
}

export interface InvitationPreviewResponse {
  valid: boolean
  project_id: string
  project_name: string
  role_code: RoleCode
  invited_email: string
  expires_at: string
}

export interface InvitationAcceptResponse {
  project_id: string
  project_name: string
  role_code: RoleCode
  access_token?: string | null
  token_type?: 'bearer' | null
  expires_in?: number | null
  user?: UserPublic | null
}

export interface FinanceApproverRead {
  membership_id: string
  project_id: string
  user_id: string
  user_email: string
  user_display_name: string
  user_is_active: boolean
  role_code: RoleCode
  is_active: boolean
  assigned_by_user_id: string | null
  assigned_at: string
  deactivated_at: string | null
  deactivated_by_user_id: string | null
}

export interface FinanceApproverListResponse {
  items: FinanceApproverRead[]
  active_count: number
  total: number
}

export interface FinanceApproverMutationResponse {
  assignment: FinanceApproverRead
  mutation_status: FinanceApproverMutationStatus
}
