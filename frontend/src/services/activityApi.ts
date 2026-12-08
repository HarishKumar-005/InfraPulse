import { apiRequest } from './apiClient'
import type {
  ActivityCompatibilityDeleteResponse,
  ActivityCompatibilityImpactResponse,
  ActivityCompatibilityListResponse,
  ActivityCompatibilityUpsertRequest,
  ActivityCompatibilityUpsertResponse,
  ProjectActivitiesListResponse,
} from '../types/activity'

export interface ListActivitiesParams {
  includeInactive?: boolean
}

export const activityApi = {
  listActivities(
    projectId: string,
    params: ListActivitiesParams = {},
  ): Promise<ProjectActivitiesListResponse> {
    const searchParams = new URLSearchParams()
    if (params.includeInactive) {
      searchParams.set('include_inactive', 'true')
    }
    const qs = searchParams.toString()
    return apiRequest<ProjectActivitiesListResponse>(
      `/projects/${encodeURIComponent(projectId)}/activities${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },

  listCompatibilityRules(
    projectId: string,
  ): Promise<ActivityCompatibilityListResponse> {
    return apiRequest<ActivityCompatibilityListResponse>(
      `/projects/${encodeURIComponent(projectId)}/activity-compatibility`,
      { method: 'GET' },
    )
  },

  upsertCompatibilityRule(
    projectId: string,
    activityAId: string,
    activityBId: string,
    payload: ActivityCompatibilityUpsertRequest,
  ): Promise<ActivityCompatibilityUpsertResponse> {
    return apiRequest<ActivityCompatibilityUpsertResponse>(
      `/projects/${encodeURIComponent(projectId)}/activity-compatibility/${encodeURIComponent(activityAId)}/${encodeURIComponent(activityBId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      },
    )
  },

  deleteCompatibilityRule(
    projectId: string,
    activityAId: string,
    activityBId: string,
  ): Promise<ActivityCompatibilityDeleteResponse> {
    return apiRequest<ActivityCompatibilityDeleteResponse>(
      `/projects/${encodeURIComponent(projectId)}/activity-compatibility/${encodeURIComponent(activityAId)}/${encodeURIComponent(activityBId)}`,
      { method: 'DELETE' },
    )
  },

  getCompatibilityImpact(
    projectId: string,
    activityAId: string,
    activityBId: string,
  ): Promise<ActivityCompatibilityImpactResponse> {
    return apiRequest<ActivityCompatibilityImpactResponse>(
      `/projects/${encodeURIComponent(projectId)}/activity-compatibility/${encodeURIComponent(activityAId)}/${encodeURIComponent(activityBId)}/impact`,
      { method: 'GET' },
    )
  },
}
