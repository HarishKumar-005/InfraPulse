export interface AuditEventRead {
  id: string
  project_id: string | null
  actor_user_id: string | null
  actor_display_name: string | null
  actor_role_code: string | null
  action: string
  entity_type: string
  entity_id: string | null
  occurred_at: string
  request_id: string | null
  work_package_id: string | null
  submission_id: string | null
  human_decision_id: string | null
  previous_status: string | null
  new_status: string | null
  reason: string | null
  summary: string
  details: Record<string, unknown>
}

export interface AuditEventListResponse {
  items: AuditEventRead[]
  total: number
  limit: number
  offset: number
  available_actions: string[]
}

export interface ListProjectAuditEventsParams {
  workPackageId?: string
  action?: string
  actorId?: string
  submissionId?: string
  startDate?: string
  endDate?: string
  limit?: number
  offset?: number
}
