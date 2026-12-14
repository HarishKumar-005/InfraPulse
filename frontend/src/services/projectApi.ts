import { apiRequest } from './apiClient'
import type {
  ProjectDetailResponse,
  ProjectListResponse,
  ProjectStatus,
  ProjectUpdateRequest,
  ProjectZoneMode,
  ZoneModeSwitchRequest,
  ZoneModeSwitchResponse,
  ZoneModeSwitchValidationResponse,
} from '../types/project'

export interface ListProjectsParams {
  status?: ProjectStatus | ''
  limit?: number
  offset?: number
}

export const projectApi = {
  list(params: ListProjectsParams = {}): Promise<ProjectListResponse> {
    const searchParams = new URLSearchParams()
    if (params.status) {
      searchParams.set('status', params.status)
    }
    if (params.limit !== undefined) {
      searchParams.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      searchParams.set('offset', String(params.offset))
    }
    const qs = searchParams.toString()
    return apiRequest<ProjectListResponse>(`/projects${qs ? `?${qs}` : ''}`, {
      method: 'GET',
    })
  },

  get(projectId: string): Promise<ProjectDetailResponse> {
    return apiRequest<ProjectDetailResponse>(
      `/projects/${encodeURIComponent(projectId)}`,
      { method: 'GET' },
    )
  },

  update(
    projectId: string,
    payload: ProjectUpdateRequest,
  ): Promise<ProjectDetailResponse> {
    return apiRequest<ProjectDetailResponse>(
      `/projects/${encodeURIComponent(projectId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },

  archive(projectId: string): Promise<ProjectDetailResponse> {
    return apiRequest<ProjectDetailResponse>(
      `/projects/${encodeURIComponent(projectId)}/archive`,
      { method: 'POST' },
    )
  },

  validateZoneModeSwitch(
    projectId: string,
    targetMode: ProjectZoneMode,
  ): Promise<ZoneModeSwitchValidationResponse> {
    const qs = new URLSearchParams({ target_mode: targetMode }).toString()
    return apiRequest<ZoneModeSwitchValidationResponse>(
      `/projects/${encodeURIComponent(projectId)}/zone-mode/validate?${qs}`,
      { method: 'GET' },
    )
  },

  switchZoneMode(
    projectId: string,
    payload: ZoneModeSwitchRequest,
  ): Promise<ZoneModeSwitchResponse> {
    return apiRequest<ZoneModeSwitchResponse>(
      `/projects/${encodeURIComponent(projectId)}/zone-mode`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },
}
