import type { RoleCode } from './membership'

export type ProjectStatus = 'ACTIVE' | 'ARCHIVED'
export type ProjectZoneMode = 'DYNAMIC' | 'STATIC'

export interface ProjectSummary {
  id: string
  name: string
  description: string | null
  status: ProjectStatus
  zone_mode?: ProjectZoneMode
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
  zone_mode?: ProjectZoneMode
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

export interface CrossModeAllocationSummary {
  work_package_id: string
  title: string
  status: string
  assigned_zone_mode: ProjectZoneMode
  zone_id: string
  zone_name: string
  has_confirmed_reservation: boolean
}

export interface ZoneModeSwitchValidationResponse {
  project_id: string
  current_mode: ProjectZoneMode
  target_mode: ProjectZoneMode
  can_switch: boolean
  requires_confirmation: boolean
  target_zone_count: number
  active_cross_mode_packages: number
  confirmed_cross_mode_reservations: number
  blocking_reasons: string[]
  warnings: string[]
  cross_mode_allocations: CrossModeAllocationSummary[]
}

export interface ZoneModeSwitchRequest {
  zone_mode: ProjectZoneMode
  confirm_active_allocations?: boolean
}

export interface ZoneModeSwitchResponse {
  project: ProjectDetailResponse
  previous_mode: ProjectZoneMode
  current_mode: ProjectZoneMode
  mutation_status: 'SWITCHED' | 'UNCHANGED'
  preserved_cross_mode_packages: number
  preserved_confirmed_reservations: number
}
