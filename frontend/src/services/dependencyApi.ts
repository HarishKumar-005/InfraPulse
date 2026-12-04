import { apiRequest } from './apiClient'
import type {
  TaskDependencyCreateRequest,
  TaskDependencyDeleteResponse,
  TaskDependencyMutationResponse,
  WorkPackageDependenciesResponse,
  WorkPackageImpactGraphResponse,
  WorkPackageReadinessDetailResponse,
} from '../types/dependency'

export const dependencyApi = {
  getReadiness(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageReadinessDetailResponse> {
    return apiRequest<WorkPackageReadinessDetailResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/readiness`,
      { method: 'GET' },
    )
  },

  getImpactGraph(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageImpactGraphResponse> {
    return apiRequest<WorkPackageImpactGraphResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/impact-graph`,
      { method: 'GET' },
    )
  },

  getDependencies(
    projectId: string,
    workPackageId: string,
  ): Promise<WorkPackageDependenciesResponse> {
    return apiRequest<WorkPackageDependenciesResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(workPackageId)}/dependencies`,
      { method: 'GET' },
    )
  },

  addDependency(
    projectId: string,
    successorId: string,
    payload: TaskDependencyCreateRequest,
  ): Promise<TaskDependencyMutationResponse> {
    return apiRequest<TaskDependencyMutationResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(successorId)}/dependencies`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    )
  },

  removeDependency(
    projectId: string,
    successorId: string,
    predecessorId: string,
  ): Promise<TaskDependencyDeleteResponse> {
    return apiRequest<TaskDependencyDeleteResponse>(
      `/projects/${encodeURIComponent(projectId)}/work-packages/${encodeURIComponent(successorId)}/dependencies/${encodeURIComponent(predecessorId)}`,
      { method: 'DELETE' },
    )
  },
}
