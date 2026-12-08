export type ActivityScope = 'GLOBAL' | 'PROJECT'

export type CompatibilityRuleValue = 'COMPATIBLE' | 'INCOMPATIBLE'

export type CompatibilityMutationStatus = 'CREATED' | 'UPDATED' | 'UNCHANGED'

export interface ActivityTypeRead {
  id: string
  code: string
  name: string
  description: string | null
  scope: ActivityScope
  project_id: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface ProjectActivitiesListResponse {
  items: ActivityTypeRead[]
  total: number
}

export interface ActivityCompatibilityRuleRead {
  id: string
  project_id: string
  activity_a_id: string
  activity_a_code: string
  activity_a_name: string
  activity_b_id: string
  activity_b_code: string
  activity_b_name: string
  rule: CompatibilityRuleValue
  reason: string | null
  updated_by: string
  created_at: string
  updated_at: string
}

export interface ActivityCompatibilityListResponse {
  items: ActivityCompatibilityRuleRead[]
  total: number
}

export interface ActivityCompatibilityUpsertRequest {
  rule: CompatibilityRuleValue
  reason?: string | null
}

export interface OverlappingReservationPairWarning {
  reservation_a_id: string
  work_package_a_id: string
  work_package_a_title: string
  work_zone_a_name: string
  activity_a_code: string
  reservation_b_id: string
  work_package_b_id: string
  work_package_b_title: string
  work_zone_b_name: string
  activity_b_code: string
  overlap_start_at: string
  overlap_end_at: string
}

export interface ActivityCompatibilityUpsertResponse
  extends ActivityCompatibilityRuleRead {
  mutation_status: CompatibilityMutationStatus
  overlapping_reservations_count?: number
  overlapping_reservation_warnings?: OverlappingReservationPairWarning[]
  warning_message?: string | null
}

export interface ActivityCompatibilityDeleteResponse {
  id: string
  project_id: string
  activity_a_id: string
  activity_a_code: string
  activity_a_name: string
  activity_b_id: string
  activity_b_code: string
  activity_b_name: string
  previous_rule: CompatibilityRuleValue
  deleted: boolean
  overlapping_reservations_count?: number
  overlapping_reservation_warnings?: OverlappingReservationPairWarning[]
  warning_message?: string | null
}

export interface ActivityCompatibilityImpactResponse {
  project_id: string
  activity_a_id: string
  activity_a_code: string
  activity_a_name: string
  activity_b_id: string
  activity_b_code: string
  activity_b_name: string
  current_rule: CompatibilityRuleValue | null
  overlapping_reservations_count: number
  overlapping_reservation_warnings: OverlappingReservationPairWarning[]
  warning_message: string | null
}
