import { apiRequest } from './apiClient'
import type {
  ProximityAnalysisRequest,
  ProximityAnalysisResponse,
  SpatialAnalysisRequest,
  SpatialAnalysisResponse,
  StaticZoneCreateRequest,
  StaticZoneListResponse,
  StaticZoneRead,
  WorkZoneCreateRequest,
  WorkZoneFeature,
  WorkZoneFeatureCollection,
  WorkZoneStatus,
  WorkZoneStatusTransitionRequest,
  WorkZoneUpdateRequest,
  ZoneMode,
} from '../types/workZone'

export interface ListWorkZonesParams {
  status?: WorkZoneStatus | ''
  bbox?: string
  mode?: ZoneMode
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
    if (params.mode) {
      searchParams.set('mode', params.mode)
    }
    const qs = searchParams.toString()
    return apiRequest<WorkZoneFeatureCollection>(
      `/projects/${encodeURIComponent(projectId)}/work-zones${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },

  get(projectId: string, zoneId: string, mode?: ZoneMode): Promise<WorkZoneFeature> {
    const qs = mode ? `?${new URLSearchParams({ mode }).toString()}` : ''
    return apiRequest<WorkZoneFeature>(
      `/projects/${encodeURIComponent(projectId)}/work-zones/${encodeURIComponent(zoneId)}${qs}`,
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

  spatialAnalysis(
    projectId: string,
    zoneId: string,
    payload: SpatialAnalysisRequest = {},
    signal?: AbortSignal,
    mode?: ZoneMode,
  ): Promise<SpatialAnalysisResponse> {
    const qs = mode ? `?${new URLSearchParams({ mode }).toString()}` : ''
    return apiRequest<SpatialAnalysisResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-zones/${encodeURIComponent(zoneId)}/spatial-analysis${qs}`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
        signal,
      },
    )
  },

  proximityAnalysis(
    projectId: string,
    zoneId: string,
    payload: ProximityAnalysisRequest = {},
    signal?: AbortSignal,
    mode?: ZoneMode,
  ): Promise<ProximityAnalysisResponse> {
    const qs = mode ? `?${new URLSearchParams({ mode }).toString()}` : ''
    return apiRequest<ProximityAnalysisResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-zones/${encodeURIComponent(zoneId)}/proximity-analysis${qs}`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
        signal,
      },
    )
  },

  listStaticZones(
    projectId: string,
    activeOnly?: boolean,
  ): Promise<StaticZoneListResponse> {
    const qs =
      activeOnly === undefined
        ? ''
        : `?${new URLSearchParams({ active_only: String(activeOnly) }).toString()}`
    return apiRequest<StaticZoneListResponse>(
      `/projects/${encodeURIComponent(projectId)}/static-zones${qs}`,
      { method: 'GET' },
    )
  },

  registerStaticZone(
    projectId: string,
    payload: StaticZoneCreateRequest,
  ): Promise<StaticZoneRead> {
    return apiRequest<StaticZoneRead>(
      `/projects/${encodeURIComponent(projectId)}/static-zones`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  setStaticZoneActivation(
    projectId: string,
    staticZoneId: string,
    isActive: boolean,
  ): Promise<StaticZoneRead> {
    return apiRequest<StaticZoneRead>(
      `/projects/${encodeURIComponent(projectId)}/static-zones/${encodeURIComponent(staticZoneId)}/activation`,
      {
        method: 'PATCH',
        body: JSON.stringify({ is_active: isActive }),
      },
    )
  },
}
