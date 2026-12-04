import type { WorkPackageStatus } from './domain'
import type { ReservationStatus } from './workPackage'

export interface TaskDependencyCreateRequest {
  predecessor_work_package_id: string
  is_mandatory?: boolean
}

export interface DependencyEdgeNodeRead {
  dependency_id: string
  predecessor_work_package_id: string
  successor_work_package_id: string
  is_mandatory: boolean
  created_by: string
  created_at: string
  related_work_package_id: string
  related_work_package_title: string
  related_work_package_status: WorkPackageStatus
  related_contractor_id: string
  related_contractor_name: string
}

export interface BlockingPredecessorItem {
  work_package_id: string
  title: string
  status: WorkPackageStatus
}

export interface WorkPackageReadinessSummary {
  work_package_id: string
  status: WorkPackageStatus
  is_ready: boolean
  has_confirmed_reservation: boolean
  total_predecessors: number
  accepted_predecessors: number
  blocking_predecessors: BlockingPredecessorItem[]
}

export interface WorkPackageDependenciesResponse {
  work_package_id: string
  project_id: string
  readiness: WorkPackageReadinessSummary
  predecessors: DependencyEdgeNodeRead[]
  successors: DependencyEdgeNodeRead[]
}

export interface TaskDependencyMutationResponse {
  dependency: DependencyEdgeNodeRead
  readiness: WorkPackageReadinessSummary
}

export interface TaskDependencyDeleteResponse {
  dependency_id: string
  project_id: string
  predecessor_work_package_id: string
  successor_work_package_id: string
  deleted: boolean
  readiness: WorkPackageReadinessSummary
}

export interface WorkPackageReadinessDetailResponse {
  work_package_id: string
  work_package_status: WorkPackageStatus
  reservation_status: ReservationStatus | null
  is_ready: boolean
  has_confirmed_reservation: boolean
  predecessor_count: number
  accepted_predecessor_count: number
  blocking_predecessors: BlockingPredecessorItem[]
  calculated_status: WorkPackageStatus
  is_status_consistent: boolean
  inconsistency_reason: string | null
}

export interface ImpactGraphNodeRead {
  work_package_id: string
  title: string
  status: WorkPackageStatus
  relation: 'ROOT' | 'ANCESTOR' | 'DESCENDANT'
  contractor_id: string
  contractor_name: string
  work_zone_id: string
  planned_start_at: string
  planned_end_at: string
}

export interface ImpactGraphEdgeRead {
  predecessor_work_package_id: string
  successor_work_package_id: string
  is_mandatory: boolean
}

export interface ImpactGraphSummary {
  ancestor_count: number
  descendant_count: number
}

export interface WorkPackageImpactGraphResponse {
  root_work_package_id: string
  nodes: ImpactGraphNodeRead[]
  edges: ImpactGraphEdgeRead[]
  summary: ImpactGraphSummary
}
