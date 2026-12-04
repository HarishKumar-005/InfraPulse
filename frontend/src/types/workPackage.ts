import type { WorkPackageStatus } from './domain'

export type ReservationStatus = 'CONFIRMED' | 'CANCELLED'

export type ConflictOutcome = 'CLEAR' | 'BLOCKED'

export type ConflictReasonCode =
  | 'ACTIVITY_INCOMPATIBILITY'
  | 'ACTIVITY_RULE_UNCONFIGURED'

export interface WorkPackageCreateRequest {
  title: string
  description?: string | null
  work_zone_id: string
  activity_type_id: string
  planned_start_at: string
  planned_end_at: string
}

export interface WorkPackageRead {
  id: string
  project_id: string
  contractor_id: string
  contractor_name: string
  work_zone_id: string
  work_zone_name: string
  activity_type_id: string
  activity_code: string
  activity_name: string
  assigned_engineer_id: string | null
  title: string
  description: string | null
  status: WorkPackageStatus
  planned_start_at: string
  planned_end_at: string
  created_by: string
  created_at: string
  updated_at: string
}

export interface WorkPackageListResponse {
  items: WorkPackageRead[]
  total: number
  limit: number
  offset: number
}

export interface ReservationRead {
  id: string
  project_id: string
  work_package_id: string
  work_zone_id: string
  work_zone_name: string
  activity_type_id: string
  activity_code: string
  activity_name: string
  start_at: string
  end_at: string
  status: ReservationStatus
  cancellation_reason: string | null
  created_by: string
  created_at: string
  updated_at: string
}

export interface ReservationListResponse {
  items: ReservationRead[]
  total: number
  limit: number
  offset: number
}

export interface ReservationConflictDetail {
  reservation_id: string
  work_package_id: string
  work_package_title: string
  work_zone_id: string
  work_zone_name: string
  activity_type_id: string
  activity_code: string
  activity_name: string
  start_at: string
  end_at: string
  reason_code: ConflictReasonCode
  compatibility_rule: 'INCOMPATIBLE' | null
  message: string
}

export interface ConflictCheckSummary {
  outcome: ConflictOutcome
  reason_code: ConflictReasonCode | null
  conflicts: ReservationConflictDetail[]
}

export interface WorkPackageSubmissionResponse {
  work_package: WorkPackageRead
  reservation: ReservationRead | null
  conflict_check: ConflictCheckSummary
}
