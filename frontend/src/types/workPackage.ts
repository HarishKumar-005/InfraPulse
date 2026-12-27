import type { WorkPackageReadinessSummary } from './dependency'
import type {
  EvidenceCaptureMethod,
  LocationProvenance,
  LocationStatus,
} from './evidenceCapture'
import type { WorkPackageStatus } from './domain'

export type ReservationStatus = 'CONFIRMED' | 'CANCELLED'

export type ConflictOutcome = 'CLEAR' | 'BLOCKED'

export type ConflictReasonCode =
  | 'ACTIVITY_INCOMPATIBILITY'
  | 'ACTIVITY_RULE_UNCONFIGURED'

export interface WorkPackageCreateRequest {
  title: string
  description?: string | null
  work_zone_id?: string
  zone_id?: string
  zone_mode?: 'DYNAMIC' | 'STATIC'
  activity_type_id: string
  assigned_engineer_id?: string | null
  planned_start_at: string
  planned_end_at: string
}

export interface AssignableEngineerRead {
  user_id: string
  display_name: string
  email: string
  contractor_id: string
  contractor_name: string
}

export interface AssignableEngineersListResponse {
  items: AssignableEngineerRead[]
}

export interface WorkPackageAssignEngineerRequest {
  assigned_engineer_id: string | null
  reason?: string | null
}

export type AssignmentMutationStatus = 'ASSIGNED' | 'UNASSIGNED' | 'UNCHANGED'

export interface WorkPackageRead {
  id: string
  project_id: string
  contractor_id: string
  contractor_name: string
  assigned_zone_mode?: 'DYNAMIC' | 'STATIC'
  zone_id?: string
  work_zone_id: string
  work_zone_name: string
  zone_code?: string | null
  activity_type_id: string
  activity_code: string
  activity_name: string
  assigned_engineer_id: string | null
  assigned_engineer_name?: string | null
  title: string
  description: string | null
  status: WorkPackageStatus
  planned_start_at: string
  planned_end_at: string
  created_by: string
  created_at: string
  updated_at: string
}

export interface WorkPackageAssignEngineerResponse {
  work_package: WorkPackageRead
  previous_assigned_engineer_id: string | null
  assigned_engineer_id: string | null
  mutation_status: AssignmentMutationStatus
}

export interface WorkPackageListResponse {
  items: WorkPackageRead[]
  total: number
  limit: number
  offset: number
}

export interface ReservationRead {
  id: string
  project_id: string
  work_package_id: string
  assigned_zone_mode?: 'DYNAMIC' | 'STATIC'
  zone_id?: string
  work_zone_id: string
  work_zone_name: string
  zone_code?: string | null
  activity_type_id: string
  activity_code: string
  activity_name: string
  start_at: string
  end_at: string
  status: ReservationStatus
  cancellation_reason: string | null
  created_by: string
  created_at: string
  updated_at: string
}

export interface ReservationListResponse {
  items: ReservationRead[]
  total: number
  limit: number
  offset: number
}

export interface ReservationConflictDetail {
  reservation_id: string
  work_package_id: string
  work_package_title: string
  assigned_zone_mode?: 'DYNAMIC' | 'STATIC'
  zone_id?: string
  work_zone_id: string
  work_zone_name: string
  zone_code?: string | null
  activity_type_id: string
  activity_code: string
  activity_name: string
  start_at: string
  end_at: string
  reason_code: ConflictReasonCode
  compatibility_rule: 'INCOMPATIBLE' | null
  message: string
}

export interface ConflictCheckSummary {
  outcome: ConflictOutcome
  reason_code: ConflictReasonCode | null
  conflicts: ReservationConflictDetail[]
}

export interface WorkPackageSubmissionResponse {
  work_package: WorkPackageRead
  reservation: ReservationRead | null
  conflict_check: ConflictCheckSummary
}

export interface WorkPackageReserveSlotRequest {
  work_zone_id?: string
  zone_id?: string
  zone_mode?: 'DYNAMIC' | 'STATIC'
  activity_type_id?: string
  planned_start_at: string
  planned_end_at: string
}

export interface ReservationCheckRequest {
  work_zone_id?: string
  zone_id?: string
  zone_mode?: 'DYNAMIC' | 'STATIC'
  activity_type_id: string
  planned_start_at: string
  planned_end_at: string
}

export interface ReservationCheckResponse {
  outcome: ConflictOutcome
  reason_code: ConflictReasonCode | null
  conflicts: ReservationConflictDetail[]
  is_advisory: boolean
}

export interface ReservationCancelRequest {
  reason: string
}

export interface ReservationCancelResponse {
  reservation_id: string
  reservation_status: ReservationStatus
  work_package_id: string
  work_package_status: WorkPackageStatus
  mutation_status: 'CANCELLED' | 'ALREADY_CANCELLED'
  cancellation_reason: string | null
}

export interface WorkPackageTransitionResponse {
  work_package_id: string
  previous_status: WorkPackageStatus
  status: WorkPackageStatus
  transitioned_at: string
  mutation_status: 'STARTED' | 'SUBMITTED_FOR_EVIDENCE' | 'UNCHANGED'
}

export type EvidenceMediaType = 'image/jpeg' | 'image/png'
export type EvidenceSubmissionStatus = 'DRAFT' | 'SUBMITTED' | 'SUPERSEDED'
export type EvidenceItemStatus = 'STORED' | 'REJECTED' | 'SUPERSEDED'

export interface EvidenceLocationRead {
  id: string
  evidence_id: string
  latitude: number | null
  longitude: number | null
  accuracy_m: number | null
  location_acquired_at: string | null
  photo_captured_at: string | null
  capture_method: EvidenceCaptureMethod
  location_provenance: LocationProvenance
  location_status: LocationStatus
  timestamp_delta_ms: number | null
  status_detail?: string | null
  created_at: string
}

export type GeofenceStatus =
  | 'WITHIN_ZONE'
  | 'OUTSIDE_ZONE'
  | 'BOUNDARY_UNCERTAIN'
  | 'LOW_ACCURACY'
  | 'NOT_CHECKED'
  | 'INVALID_LOCATION'
  | 'ZONE_UNAVAILABLE'
  | 'CHECK_FAILED'

export type GeofenceTriggerSource = 'UPLOAD' | 'RE_EVALUATION'

export interface EvidenceGeofenceCheckRead {
  id: string
  evidence_id: string
  work_zone_id: string | null
  work_zone_name?: string | null
  evaluation_sequence: number
  geofence_status: GeofenceStatus
  location_provenance?: LocationProvenance | null
  reported_accuracy_m?: number | null
  max_accuracy_threshold_m: number
  distance_to_boundary_m?: number | null
  is_point_within_geometry?: boolean | null
  zone_geometry_sha256?: string | null
  trigger_source: GeofenceTriggerSource
  evaluated_by_user_id?: string | null
  evaluated_at: string
  reason: string
  is_advisory: boolean
  is_stale: boolean
  stale_reason?: string | null
}

export interface EvidenceGeofenceEvaluationResponse {
  evidence_id: string
  work_package_id: string
  assigned_work_zone_id: string
  assigned_work_zone_name?: string | null
  latest_check: EvidenceGeofenceCheckRead | null
  history: EvidenceGeofenceCheckRead[]
}

export interface EvidenceItemRead {
  capture?: import('../services/fieldCapture').Assessment | null
  id: string
  submission_id: string
  work_package_id: string
  requirement_id: string
  object_key: string
  original_filename: string
  content_type: EvidenceMediaType
  size_bytes: number
  sha256: string
  width: number
  height: number
  uploaded_by: string
  uploaded_at: string
  status: EvidenceItemStatus
  location?: EvidenceLocationRead | null
  geofence?: EvidenceGeofenceCheckRead | null
}

export type RequirementScope = 'GLOBAL' | 'PROJECT'

export interface EvidenceChecklistItemRead {
  requirement_id: string
  code: string
  label: string
  description?: string | null
  photo_guidance?: string | null
  scope?: RequirementScope
  overrides_global?: boolean
  is_required: boolean
  display_order: number
  evidence_count: number
  is_satisfied: boolean
  evidence_items: EvidenceItemRead[]
}

export interface WorkPackageEvidenceChecklistResponse {
  capture_policy?: import('../services/fieldCapture').Policy | null
  work_package_id: string
  project_id: string
  work_package_status: WorkPackageStatus
  activity_type_id: string
  activity_code: string
  activity_name: string
  active_submission_id: string | null
  active_submission_number: number | null
  active_submission_status: EvidenceSubmissionStatus | null
  supersedes_submission_id?: string | null
  is_snapshot?: boolean
  is_checklist_configured: boolean
  mandatory_total: number
  mandatory_satisfied: number
  completeness_percent: number
  is_complete: boolean
  missing_requirement_ids: string[]
  items: EvidenceChecklistItemRead[]
}

export interface EvidenceUploadResponse {
  evidence: EvidenceItemRead
  checklist: WorkPackageEvidenceChecklistResponse
}

export interface WorkPackageInspectionSubmissionResponse {
  work_package_id: string
  previous_status: WorkPackageStatus
  status: WorkPackageStatus
  transitioned_at: string
  mutation_status: 'SUBMITTED_FOR_INSPECTION' | 'UNCHANGED'
  submission_id: string | null
  submission_number: number | null
  completeness_percent: number
  ai_screening_queued?: boolean
}

export type HumanDecisionOutcome = 'ACCEPTED' | 'REWORK_REQUIRED'

export interface HumanDecisionRequest {
  decision: HumanDecisionOutcome
  comments?: string | null
  rework_reasons?: string[] | null
}

export interface HumanDecisionRead {
  id: string
  work_package_id: string
  submission_id: string | null
  inspector_id: string
  inspector_name: string
  decision: HumanDecisionOutcome
  comments: string | null
  rework_reasons: string[]
  evidence_ids: string[]
  decided_at: string
}

export interface WorkPackageInspectionDecisionResponse {
  work_package_id: string
  previous_status: WorkPackageStatus
  status: WorkPackageStatus
  transitioned_at: string
  mutation_status: 'DECISION_RECORDED' | 'UNCHANGED'
  human_decision: HumanDecisionRead
  downstream_readiness_updated: WorkPackageReadinessSummary[]
}

export interface WorkPackageInspectionDecisionHistoryResponse {
  work_package_id: string
  project_id: string
  work_package_status: WorkPackageStatus
  latest_decision: HumanDecisionRead | null
  decisions: HumanDecisionRead[]
}

export interface ReopenForReworkRequest {
  reviewed_rework_reasons?: boolean
  notes?: string | null
}

export interface WorkPackageReopenResponse {
  work_package_id: string
  previous_status: WorkPackageStatus
  status: WorkPackageStatus
  transitioned_at: string
  mutation_status: 'REOPENED_FOR_REWORK' | 'UNCHANGED'
  previous_submission_id: string
  previous_submission_number: number
  previous_submission_status: EvidenceSubmissionStatus
  new_submission_id: string
  new_submission_number: number
  new_submission_status: EvidenceSubmissionStatus
  supersedes_submission_id: string
  rework_decision_id: string
  checklist: WorkPackageEvidenceChecklistResponse
}

export interface EvidenceCycleItemRead extends EvidenceItemRead {
  requirement_code: string
  requirement_label: string
  is_required: boolean
}

export interface EvidenceSubmissionCycleRead {
  submission_id: string
  submission_number: number
  status: EvidenceSubmissionStatus
  supersedes_submission_id: string | null
  submitted_by: string
  submitted_at: string
  evidence_items: EvidenceCycleItemRead[]
  human_decision: HumanDecisionRead | null
}

export interface WorkPackageSubmissionHistoryResponse {
  work_package_id: string
  project_id: string
  work_package_status: WorkPackageStatus
  active_submission_id: string | null
  submissions: EvidenceSubmissionCycleRead[]
}

export type InspectionTimelineRecordKind =
  | 'WORK_PACKAGE_OPERATION'
  | 'EVIDENCE_SUBMISSION'
  | 'AUDIT_EVENT'
  | 'HUMAN_DECISION'

export interface InspectionTimelineEntryRead {
  entry_id: string
  record_kind: InspectionTimelineRecordKind
  stage_code: string
  title: string
  description: string
  occurred_at: string
  actor_user_id: string | null
  actor_display_name: string | null
  actor_role_code: string | null
  submission_id: string | null
  submission_number: number | null
  supersedes_submission_id: string | null
  human_decision_id: string | null
  evidence_id: string | null
  audit_event_id: string | null
  previous_status: string | null
  new_status: string | null
  reason: string | null
  comments: string | null
}

export interface WorkPackageInspectionTimelineResponse {
  work_package_id: string
  project_id: string
  work_package_status: WorkPackageStatus
  active_submission_id: string | null
  total_cycles: number
  timeline: InspectionTimelineEntryRead[]
}

export interface EvidenceRequirementAdminRead {
  id: string
  project_id: string | null
  activity_type_id: string
  scope: RequirementScope
  code: string
  label: string
  description: string | null
  photo_guidance: string | null
  is_required: boolean
  display_order: number
  is_active: boolean
  overrides_global: boolean
  is_overridden_by_project: boolean
  project_override_active: boolean | null
  created_at: string
  updated_at: string
}

export interface ActivityEvidenceChecklistConfigResponse {
  project_id: string
  activity_type_id: string
  activity_code: string
  activity_name: string
  activity_scope: RequirementScope
  inherited_global_items: EvidenceRequirementAdminRead[]
  project_items: EvidenceRequirementAdminRead[]
  effective_items: EvidenceRequirementAdminRead[]
}

export interface ProjectEvidenceRequirementCreateRequest {
  code: string
  label: string
  description?: string | null
  photo_guidance?: string | null
  is_required: boolean
  display_order: number
  override_global?: boolean
}

export interface ProjectEvidenceRequirementUpdateRequest {
  label?: string
  description?: string | null
  photo_guidance?: string | null
  is_required?: boolean
  display_order?: number
  is_active?: boolean
}

export type EvidenceRequirementMutationStatus =
  | 'CREATED'
  | 'UPDATED'
  | 'DEACTIVATED'
  | 'REACTIVATED'
  | 'UNCHANGED'

export interface EvidenceRequirementMutationResponse {
  requirement: EvidenceRequirementAdminRead
  mutation_status: EvidenceRequirementMutationStatus
  config: ActivityEvidenceChecklistConfigResponse
}

export type AIExecutionStatus = 'PENDING' | 'COMPLETED' | 'FAILED'

export type VisualAssessmentOutcome =
  | 'VISIBLY_SATISFIED'
  | 'VISIBLE_ISSUE'
  | 'INCONCLUSIVE'
  | 'INSUFFICIENT_EVIDENCE'
  | 'NOT_VISUALLY_VERIFIABLE'

export type VerificationMethod = 'VISUAL' | 'INSTRUMENT_OR_DOCUMENT' | 'DETERMINISTIC'

export type RequiredEvidenceKind =
  | 'PHOTOGRAPH'
  | 'CALIBRATED_GAUGE_PHOTO'
  | 'FIELD_INSTRUMENT_RECORD'
  | 'DOCUMENT_CERTIFICATE'
  | 'SYSTEM_TELEMETRY'

export interface InspectionCriterionSpecRead {
  criterion_id: string
  name: string
  description: string
  verification_method: VerificationMethod
  required_evidence_type: RequiredEvidenceKind
  inspection_guidance?: string | null
}

export type ClassificationConsistency =
  | 'SUPPORTS_CLASSIFICATION'
  | 'CONTRADICTS_CLASSIFICATION'
  | 'UNABLE_TO_VERIFY'

export type CriterionExplanationStatus =
  | 'COMPLETED'
  | 'SKIPPED_SATISFIED'
  | 'UNAVAILABLE'
  | 'ALL_MODELS_UNAVAILABLE'

export type ExplanationRunStatus =
  | 'DISABLED'
  | 'SKIPPED_NO_APPLICABLE_CRITERIA'
  | 'COMPLETED'
  | 'PARTIAL'
  | 'UNAVAILABLE'
  | 'ALL_MODELS_UNAVAILABLE'

export interface ModelAttemptRecordRead {
  task_type: 'classification' | 'explanation'
  provider_id: string
  model_id: string
  attempt_number: number
  started_at: string
  completed_at: string
  success: boolean
  failure_category?: string | null
  retry_delay_seconds?: number | null
  failover_triggered?: boolean
}

export interface AIRoutingMetadataRead {
  classification_provider_id?: string | null
  classification_model_name?: string | null
  classification_prompt_version?: string | null
  classification_attempts?: ModelAttemptRecordRead[]
  explanation_status: ExplanationRunStatus
  explanation_provider_id?: string | null
  explanation_model_name?: string | null
  explanation_prompt_version?: string | null
  explanation_latency_ms?: number | null
  explanation_error_code?: string | null
  explanation_error_message?: string | null
  explanation_attempts?: ModelAttemptRecordRead[]
  usage_budget_snapshot?: Record<string, number> | null
}

export interface CriterionFindingRead {
  criterion_id: string
  outcome: VisualAssessmentOutcome
  confidence: number | null
  outcome_probabilities: Partial<Record<VisualAssessmentOutcome, number>> | null
  explanation: string | null
  criterion_name?: string | null
  visual_observation?: string | null
  reason_flagged?: string | null
  evidence_refs?: string[] | null
  suggested_inspection_focus?: string | null
  uncertainty_or_limitation?: string | null
  classification_consistency?: ClassificationConsistency | null
  explanation_status?: CriterionExplanationStatus | null
  explanation_provider_id?: string | null
  explanation_model_name?: string | null
  explanation_prompt_version?: string | null
  explanation_error_code?: string | null
}

export interface ProviderUsageMetadataRead {
  input_tokens: number | null
  output_tokens: number | null
  total_tokens: number | null
  estimated_cost_usd: number | null
  extra_metrics?: Record<string, number | string> | null
}

export interface AIFindingRead {
  id: string
  evidence_id: string
  evaluation_sequence: number | null
  request_id: string | null
  status: AIExecutionStatus
  is_advisory: true
  provider_id: string | null
  model_name: string
  model_version: string | null
  preprocessing_version: string
  policy_version: string | null
  prompt_version: string | null
  evidence_sha256: string | null
  latency_ms: number | null
  usage: ProviderUsageMetadataRead | null
  routing_metadata?: AIRoutingMetadataRead | null
  criterion_findings: CriterionFindingRead[]
  error_code: string | null
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface AIScreeningExecutionResponse {
  is_advisory: true
  advisory_notice: string
  ai_inspection_enabled: boolean
  ai_explanations_enabled?: boolean
  ai_classifier_fallback_enabled?: boolean
  active_provider_id?: string | null
  active_model_name?: string | null
  activity_code: string
  requirement_code: string
  criterion_catalog_supported: boolean
  criteria_specs: InspectionCriterionSpecRead[]
  evidence_id: string
  work_package_id: string
  execution_reused?: boolean
  finding: AIFindingRead
}

export interface AIScreeningHistoryResponse {
  is_advisory: true
  advisory_notice: string
  ai_inspection_enabled: boolean
  ai_explanations_enabled?: boolean
  ai_classifier_fallback_enabled?: boolean
  active_provider_id?: string | null
  active_model_name?: string | null
  activity_code: string
  requirement_code: string
  criterion_catalog_supported: boolean
  criteria_specs: InspectionCriterionSpecRead[]
  evidence_id: string
  work_package_id: string
  latest_finding: AIFindingRead | null
  findings: AIFindingRead[]
}

export interface WorkPackageEvidenceAISummaryItem {
  evidence_id: string
  submission_id: string
  requirement_id: string
  activity_code: string
  requirement_code: string
  criterion_catalog_supported: boolean
  has_visual_criteria: boolean
  has_non_visual_criteria: boolean
  run_count: number
  latest_finding: AIFindingRead | null
}

export interface WorkPackageAIScreeningResponse {
  is_advisory: true
  advisory_notice: string
  ai_inspection_enabled: boolean
  ai_explanations_enabled?: boolean
  ai_classifier_fallback_enabled?: boolean
  active_provider_id?: string | null
  active_model_name?: string | null
  work_package_id: string
  has_pending_runs: boolean
  items: WorkPackageEvidenceAISummaryItem[]
}
