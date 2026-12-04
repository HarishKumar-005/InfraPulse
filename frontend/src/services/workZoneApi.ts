import { apiRequest } from './apiClient'
import type {
  WorkZoneCreateRequest,
  WorkZoneFeature,
  WorkZoneFeatureCollection,
  WorkZoneStatus,
  WorkZoneStatusTransitionRequest,
  WorkZoneUpdateRequest,
} from '../types/workZone'

export interface ListWorkZonesParams {
  status?: WorkZoneStatus | ''
  bbox?: string
}

export const workZoneApi = {
  list(
    projectId: string,
    params: ListWorkZonesParams = {},
  ): Promise<WorkZoneFeatureCollection> {
    const searchParams = new URLSearchParams()
    if (params.status) {
      searchParams.set('status', params.status)
    }
    if (params.bbox) {
      searchParams.set('bbox', params.bbox)
    }
    const qs = searchParams.toString()
    return apiRequest<WorkZoneFeatureCollection>(
      `/projects/${encodeURIComponent(projectId)}/work-zones${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },

  get(projectId: string, zoneId: string): Promise<WorkZoneFeature> {
    return apiRequest<WorkZoneFeature>(
      `/projects/${encodeURIComponent(projectId)}/work-zones/${encodeURIComponent(zoneId)}`,
      { method: 'GET' },
    )
  },

  create(
    projectId: string,
    payload: WorkZoneCreateRequest,
  ): Promise<WorkZoneFeature> {
    return apiRequest<WorkZoneFeature>(
      `/projects/${encodeURIComponent(projectId)}/work-zones`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  update(
    projectId: string,
    zoneId: string,
    payload: WorkZoneUpdateRequest,
  ): Promise<WorkZoneFeature> {
    return apiRequest<WorkZoneFeature>(
      `/projects/${encodeURIComponent(projectId)}/work-zones/${encodeURIComponent(zoneId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },

  transitionStatus(
    projectId: string,
    zoneId: string,
    payload: WorkZoneStatusTransitionRequest,
  ): Promise<WorkZoneFeature> {
    return apiRequest<WorkZoneFeature>(
      `/projects/${encodeURIComponent(projectId)}/work-zones/${encodeURIComponent(zoneId)}/status`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },
}
