import { apiRequest } from './apiClient'
import type { WorkPackageStatus } from '../types/domain'
import type {
  ReservationListResponse,
  ReservationStatus,
  WorkPackageCreateRequest,
  WorkPackageListResponse,
  WorkPackageRead,
  WorkPackageSubmissionResponse,
} from '../types/workPackage'

export interface ListWorkPackagesParams {
  status?: WorkPackageStatus | ''
  limit?: number
  offset?: number
}

export interface ListReservationsParams {
  status?: ReservationStatus | ''
  workPackageId?: string
  limit?: number
  offset?: number
}

export const workPackageApi = {
  submitRequest(
    projectId: string,
    payload: WorkPackageCreateRequest,
  ): Promise<WorkPackageSubmissionResponse> {
    return apiRequest<WorkPackageSubmissionResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  listWorkPackages(
    projectId: string,
    params: ListWorkPackagesParams = {},
  ): Promise<WorkPackageListResponse> {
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
    return apiRequest<WorkPackageListResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },

  getWorkPackage(projectId: string, workPackageId: string): Promise<WorkPackageRead> {
    return apiRequest<WorkPackageRead>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}`,
      { method: 'GET' },
    )
  },

  listReservations(
    projectId: string,
    params: ListReservationsParams = {},
  ): Promise<ReservationListResponse> {
    const searchParams = new URLSearchParams()
    if (params.status) {
      searchParams.set('status', params.status)
    }
    if (params.workPackageId) {
      searchParams.set('work_package_id', params.workPackageId)
    }
    if (params.limit !== undefined) {
      searchParams.set('limit', String(params.limit))
    }
    if (params.offset !== undefined) {
      searchParams.set('offset', String(params.offset))
    }
    const qs = searchParams.toString()
    return apiRequest<ReservationListResponse>(
      `/projects/${encodeURIComponent(projectId)}/reservations${qs ? `?${qs}` : ''}`,
      { method: 'GET' },
    )
  },
}
