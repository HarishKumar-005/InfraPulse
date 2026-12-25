import { apiRequest, apiRequestBlob } from './apiClient'
import { fetchAllPaginated, type PaginatedCollection } from '../utils/pagination'
import type { WorkPackageStatus } from '../types/domain'
import type { PhotoLocationMetadata } from '../types/evidenceCapture'
import type {
  ActivityEvidenceChecklistConfigResponse,
  AIScreeningExecutionResponse,
  AIScreeningHistoryResponse,
  WorkPackageAIScreeningResponse,
  AssignableEngineersListResponse,
  EvidenceGeofenceEvaluationResponse,
  EvidenceRequirementMutationResponse,
  EvidenceUploadResponse,
  HumanDecisionRequest,
  ProjectEvidenceRequirementCreateRequest,
  ProjectEvidenceRequirementUpdateRequest,
  ReopenForReworkRequest,
  ReservationCancelRequest,
  ReservationCancelResponse,
  ReservationCheckRequest,
  ReservationCheckResponse,
  ReservationListResponse,
  ReservationRead,
  ReservationStatus,
  WorkPackageAssignEngineerRequest,
  WorkPackageAssignEngineerResponse,
  WorkPackageCreateRequest,
  WorkPackageReserveSlotRequest,
  WorkPackageEvidenceChecklistResponse,
  WorkPackageInspectionDecisionHistoryResponse,
  WorkPackageInspectionDecisionResponse,
  WorkPackageInspectionSubmissionResponse,
  WorkPackageInspectionTimelineResponse,
  WorkPackageListResponse,
  WorkPackageRead,
  WorkPackageReopenResponse,
  WorkPackageSubmissionHistoryResponse,
  WorkPackageSubmissionResponse,
  WorkPackageTransitionResponse,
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
  checkAvailability(
    projectId: string,
    payload: ReservationCheckRequest,
  ): Promise<ReservationCheckResponse> {
    return apiRequest<ReservationCheckResponse>(
      `/projects/${encodeURIComponent(projectId)}/reservations/check`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  cancelReservation(
    projectId: string,
    reservationId: string,
    payload: ReservationCancelRequest,
  ): Promise<ReservationCancelResponse> {
    return apiRequest<ReservationCancelResponse>(
      `/projects/${encodeURIComponent(projectId)}/reservations/${encodeURIComponent(reservationId)}/cancel`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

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

  reserveExistingSlot(
    projectId: string,
    workPackageId: string,
    payload: WorkPackageReserveSlotRequest,
  ): Promise<WorkPackageSubmissionResponse> {
    return apiRequest<WorkPackageSubmissionResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/reservation`,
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

  listAllWorkPackages(
    projectId: string,
    params: Omit<ListWorkPackagesParams, 'limit' | 'offset'> = {},
  ): Promise<PaginatedCollection<WorkPackageRead>> {
    return fetchAllPaginated(({ limit, offset }) =>
      workPackageApi.listWorkPackages(projectId, {
        ...params,
        limit,
        ...(offset !== undefined ? { offset } : {}),
      }),
    )
  },

  getWorkPackage(projectId: string, workPackageId: string): Promise<WorkPackageRead> {
    return apiRequest<WorkPackageRead>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}`,
      { method: 'GET' },
    )
  },

  listAssignableEngineers(
    projectId: string,
    contractorId?: string,
  ): Promise<AssignableEngineersListResponse> {
    const qs = contractorId ? `?contractor_id=${encodeURIComponent(contractorId)}` : ''
    return apiRequest<AssignableEngineersListResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/assignable-engineers${qs}`,
      { method: 'GET' },
    )
  },

  assignEngineer(
    projectId: string,
    workPackageId: string,
    payload: WorkPackageAssignEngineerRequest,
  ): Promise<WorkPackageAssignEngineerResponse> {
    return apiRequest<WorkPackageAssignEngineerResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/assign`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },

  startWorkPackage(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageTransitionResponse> {
    return apiRequest<WorkPackageTransitionResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/start`,
      { method: 'POST' },
    )
  },

  submitWorkPackageForEvidence(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageTransitionResponse> {
    return apiRequest<WorkPackageTransitionResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/submit-for-evidence`,
      { method: 'POST' },
    )
  },

  getEvidenceChecklist(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageEvidenceChecklistResponse> {
    return apiRequest<WorkPackageEvidenceChecklistResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/evidence/checklist`,
      { method: 'GET' },
    )
  },

  uploadEvidence(
    projectId: string,
    workPackageId: string,
    requirementId: string,
    file: File,
    locationMetadata?: PhotoLocationMetadata | null,
    onUploadProgress?: (fraction: number | null) => void,
  ): Promise<EvidenceUploadResponse> {
    const formData = new FormData()
    formData.append('requirement_id', requirementId)
    formData.append('file', file)
    if (locationMetadata) {
      formData.append('location_metadata', JSON.stringify(locationMetadata))
    }
    return apiRequest<EvidenceUploadResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/evidence`,
      {
        method: 'POST',
        body: formData,
        onUploadProgress,
      },
    )
  },

  downloadEvidenceContent(projectId: string, evidenceId: string): Promise<Blob> {
    return apiRequestBlob(
      `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(evidenceId)}/content`,
      { method: 'GET' },
    )
  },

  getEvidenceGeofence(
    projectId: string,
    evidenceId: string,
  ): Promise<EvidenceGeofenceEvaluationResponse> {
    return apiRequest<EvidenceGeofenceEvaluationResponse>(
      `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(evidenceId)}/geofence`,
      { method: 'GET' },
    )
  },

  reEvaluateEvidenceGeofence(
    projectId: string,
    evidenceId: string,
  ): Promise<EvidenceGeofenceEvaluationResponse> {
    return apiRequest<EvidenceGeofenceEvaluationResponse>(
      `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(evidenceId)}/geofence/re-evaluate`,
      { method: 'POST' },
    )
  },

  getWorkPackageAIScreeningSummary(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageAIScreeningResponse> {
    return apiRequest<WorkPackageAIScreeningResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/ai-screening`,
      { method: 'GET' },
    )
  },

  getEvidenceAIScreeningHistory(
    projectId: string,
    evidenceId: string,
  ): Promise<AIScreeningHistoryResponse> {
    return apiRequest<AIScreeningHistoryResponse>(
      `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(evidenceId)}/ai-screening`,
      { method: 'GET' },
    )
  },

  triggerEvidenceAIScreening(
    projectId: string,
    evidenceId: string,
    options?: { skip_if_already_completed?: boolean; idempotency_key?: string },
  ): Promise<AIScreeningExecutionResponse> {
    return apiRequest<AIScreeningExecutionResponse>(
      `/projects/${encodeURIComponent(projectId)}/evidence/${encodeURIComponent(evidenceId)}/ai-screening`,
      options
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(options),
          }
        : { method: 'POST' },
    )
  },

  submitWorkPackageForInspection(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageInspectionSubmissionResponse> {
    return apiRequest<WorkPackageInspectionSubmissionResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/submit-for-inspection`,
      { method: 'POST' },
    )
  },

  getInspectionDecisions(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageInspectionDecisionHistoryResponse> {
    return apiRequest<WorkPackageInspectionDecisionHistoryResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/inspection-decisions`,
      { method: 'GET' },
    )
  },

  recordInspectionDecision(
    projectId: string,
    workPackageId: string,
    payload: HumanDecisionRequest,
  ): Promise<WorkPackageInspectionDecisionResponse> {
    return apiRequest<WorkPackageInspectionDecisionResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/inspection-decision`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  getSubmissionHistory(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageSubmissionHistoryResponse> {
    return apiRequest<WorkPackageSubmissionHistoryResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/evidence/history`,
      { method: 'GET' },
    )
  },

  getInspectionTimeline(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageInspectionTimelineResponse> {
    return apiRequest<WorkPackageInspectionTimelineResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/inspection-timeline`,
      { method: 'GET' },
    )
  },

  reopenWorkPackageForRework(
    projectId: string,
    workPackageId: string,
    payload: ReopenForReworkRequest = { reviewed_rework_reasons: true },
  ): Promise<WorkPackageReopenResponse> {
    return apiRequest<WorkPackageReopenResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/reopen-for-rework`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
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

  listAllReservations(
    projectId: string,
    params: Omit<ListReservationsParams, 'limit' | 'offset'> = {},
  ): Promise<PaginatedCollection<ReservationRead>> {
    return fetchAllPaginated(({ limit, offset }) =>
      workPackageApi.listReservations(projectId, {
        ...params,
        limit,
        ...(offset !== undefined ? { offset } : {}),
      }),
    )
  },

  getActivityChecklistConfig(
    projectId: string,
    activityTypeId: string,
    includeInactive = true,
  ): Promise<ActivityEvidenceChecklistConfigResponse> {
    const qs = includeInactive ? '?include_inactive=true' : ''
    return apiRequest<ActivityEvidenceChecklistConfigResponse>(
      `/projects/${encodeURIComponent(projectId)}/activities/${encodeURIComponent(activityTypeId)}/evidence-requirements${qs}`,
      { method: 'GET' },
    )
  },

  createProjectRequirement(
    projectId: string,
    activityTypeId: string,
    payload: ProjectEvidenceRequirementCreateRequest,
  ): Promise<EvidenceRequirementMutationResponse> {
    return apiRequest<EvidenceRequirementMutationResponse>(
      `/projects/${encodeURIComponent(projectId)}/activities/${encodeURIComponent(activityTypeId)}/evidence-requirements`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  updateProjectRequirement(
    projectId: string,
    requirementId: string,
    payload: ProjectEvidenceRequirementUpdateRequest,
  ): Promise<EvidenceRequirementMutationResponse> {
    return apiRequest<EvidenceRequirementMutationResponse>(
      `/projects/${encodeURIComponent(projectId)}/evidence-requirements/${encodeURIComponent(requirementId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
    )
  },

  deactivateProjectRequirement(
    projectId: string,
    requirementId: string,
  ): Promise<EvidenceRequirementMutationResponse> {
    return apiRequest<EvidenceRequirementMutationResponse>(
      `/projects/${encodeURIComponent(projectId)}/evidence-requirements/${encodeURIComponent(requirementId)}`,
      { method: 'DELETE' },
    )
  },
}
