export type RoleCode =
  | 'PROJECT_ADMINISTRATOR'
  | 'CONTRACTOR_SUPERVISOR'
  | 'FIELD_ENGINEER'
  | 'QUALITY_INSPECTOR'
  | 'FINANCE_APPROVER'

export interface OfficialRoleOption {
  code: RoleCode
  label: string
  requiresContractor: boolean
}

// Project Administrator assignable roles only.
// FINANCE_APPROVER is intentionally excluded here and managed exclusively by PLATFORM_ADMINISTRATOR.
export const OFFICIAL_ROLE_OPTIONS: readonly OfficialRoleOption[] = [
  {
    code: 'PROJECT_ADMINISTRATOR',
    label: 'Project Administrator (PROJECT_ADMINISTRATOR)',
    requiresContractor: false,
  },
  {
    code: 'CONTRACTOR_SUPERVISOR',
    label: 'Contractor Supervisor (CONTRACTOR_SUPERVISOR)',
    requiresContractor: true,
  },
  {
    code: 'FIELD_ENGINEER',
    label: 'Field Engineer (FIELD_ENGINEER)',
    requiresContractor: true,
  },
  {
    code: 'QUALITY_INSPECTOR',
    label: 'Quality Inspector (QUALITY_INSPECTOR)',
    requiresContractor: false,
  },
] as const

export function roleRequiresContractor(roleCode: RoleCode | ''): boolean {
  return roleCode === 'CONTRACTOR_SUPERVISOR' || roleCode === 'FIELD_ENGINEER'
}

export interface MembershipRead {
  id: string
  project_id: string
  user_id: string
  user_display_name: string
  user_email: string
  user_is_active: boolean
  role_code: RoleCode
  role_name: string
  contractor_id: string | null
  contractor_name: string | null
  contractor_status: string | null
  is_active: boolean
  created_at: string
  updated_at: string
  assigned_by_user_id: string | null
  assigned_by_display_name: string | null
  deactivated_at: string | null
  deactivated_by_user_id: string | null
}

export interface MembershipListResponse {
  items: MembershipRead[]
  total: number
  limit: number
  offset: number
}

export interface MembershipAssignRequest {
  user_id?: string
  email?: string
  role_code: RoleCode
  contractor_id?: string | null
}

export interface MembershipUpdateRequest {
  role_code?: RoleCode
  contractor_id?: string | null
  is_active?: boolean
}

export interface AssignableUserSummary {
  id: string
  display_name: string
  email: string
}

export interface AssignableContractorSummary {
  id: string
  name: string
  status: 'ACTIVE' | 'INACTIVE'
}
