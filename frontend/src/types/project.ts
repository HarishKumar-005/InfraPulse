import type { RoleCode } from './membership'

export type ProjectStatus = 'ACTIVE' | 'ARCHIVED'

export interface ProjectSummary {
  id: string
  name: string
  description: string | null
  status: ProjectStatus
  my_role_code: RoleCode
  active_contractor_count: number
  created_at: string
  updated_at: string
}

export interface ProjectListResponse {
  items: ProjectSummary[]
  total: number
  limit: number
  offset: number
}

export interface ProjectDetailResponse {
  id: string
  name: string
  description: string | null
  status: ProjectStatus
  created_by: string
  my_role_code: RoleCode
  my_contractor_id: string | null
  my_permissions: string[]
  active_contractor_count: number
  active_member_count: number | null
  created_at: string
  updated_at: string
}

export interface ProjectUpdateRequest {
  name?: string
  description?: string | null
}
