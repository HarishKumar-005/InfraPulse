import { apiRequest } from './apiClient'
import type {
  AuditEventListResponse,
  ListProjectAuditEventsParams,
} from '../types/audit'

export const auditApi = {
  listProjectEvents(
    projectId: string,
    params: ListProjectAuditEventsParams = {},
  ): Promise<AuditEventListResponse> {
    const searchParams = new URLSearchParams()
    if (params.workPackageId) {
      searchParams.set('work_package_id', params.workPackageId)
    }
    if (params.action) {
      searchParams.set('action', params.action)
    }
    if (params.actorId) {
      searchParams.set('actor_id', params.actorId)
    }
    if (params.submissionId) {
      searchParams.set('submission_id', params.submissionId)
    }
    if (params.startDate) {
      searchParams.set('start_date', params.startDate)
    }
    if (params.endDate) {
      searchParams.set('end_date', params.endDate)
    }
    if (params.limit !== undefined) {
      searchParams.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      searchParams.set('offset', String(params.offset))
    }
    const qs = searchParams.toString()
    return apiRequest<AuditEventListResponse>(
      `/projects/${encodeURIComponent(projectId)}/audit-events${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },
}
