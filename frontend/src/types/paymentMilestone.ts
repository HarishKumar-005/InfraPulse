/** Exact TypeScript mirrors of backend/app/schemas/payment_milestone.py (INR-only, non-custodial). */

export type PaymentMilestoneStatus =
  | 'PENDING'
  | 'HELD'
  | 'ELIGIBLE'
  | 'AUTHORIZATION_REQUESTED'
  | 'AUTHORIZED'
  | 'CANCELLED'

export type PaymentHoldReasonCode =
  | 'PROJECT_ARCHIVED'
  | 'NO_LINKED_WORK_PACKAGES'
  | 'PENDING_HUMAN_ACCEPTANCE'
  | 'REWORK_REQUIRED'
  | 'STALE_OR_NEWER_SUBMISSION'
  | 'EVIDENCE_INCOMPLETE'
  | 'CONTRACTUAL_CONDITION_UNMET'
  | 'MISSING_CONTRACT_AMOUNT'
  | 'MANUAL_COMPLIANCE_HOLD'

export type PaymentAuthorizationEventType =
  | 'MILESTONE_CREATED'
  | 'MILESTONE_UPDATED'
  | 'WORK_PACKAGE_LINKED'
  | 'WORK_PACKAGE_UNLINKED'
  | 'CONTRACTUAL_VERIFIED'
  | 'ELIGIBILITY_EVALUATED'
  | 'PAYMENT_MANUAL_HOLD_APPLIED'
  | 'PAYMENT_MANUAL_HOLD_CLEARED'
  | 'AUTHORIZATION_REQUESTED'
  | 'AUTHORIZATION_BLOCKED_HELD'
  | 'MILESTONE_AUTHORIZED'
  | 'MILESTONE_CANCELLED'

export type PaymentMutationStatus =
  | 'CREATED'
  | 'UPDATED'
  | 'LINKED'
  | 'UNLINKED'
  | 'VERIFIED'
  | 'EVALUATED'
  | 'HOLD_APPLIED'
  | 'HOLD_CLEARED'
  | 'REQUESTED'
  | 'AUTHORIZED'
  | 'CANCELLED'
  | 'UNCHANGED'

export interface CurrencyDisplayMetadata {
  code: 'INR'
  symbol: '₹'
  locale: 'en-IN'
}

export interface PaymentHoldDetailRead {
  code: PaymentHoldReasonCode
  message: string
  work_package_id: string | null
}

export interface GeofenceAdvisoryWarningItem {
  work_package_id: string
  evidence_id: string
  requirement_code: string
  geofence_status: string
  reason: string
}

export interface GeofenceAdvisorySummaryRead {
  has_geofence_advisory_warning: boolean
  warning_count: number
  checked_evidence_count: number
  unchecked_evidence_count: number
  status_counts: Record<string, number>
  warnings: GeofenceAdvisoryWarningItem[]
  advisory_only: boolean
}

export interface PaymentContractorSummaryRead {
  id: string
  name: string
}

export interface MilestoneEvidenceItemRead {
  evidence_id: string
  submission_id: string
  submission_number: number
  submission_status: string
  requirement_id: string
  requirement_code: string
  requirement_label: string
  content_type: string
  size_bytes: number
  sha256: string
  uploaded_at: string
  latest_geofence_status: string | null
}

export interface MilestoneHumanDecisionSummaryRead {
  id: string
  submission_id: string | null
  decision: string
  inspector_id: string
  inspector_display_name: string | null
  comments: string | null
  decided_at: string
}

export interface MilestoneLinkedWorkPackageRead {
  binding_id: string
  work_package_id: string
  title: string
  status: string
  activity_type_code: string
  is_mandatory: boolean
  is_active: boolean
  accepted_decision_id_snapshot: string | null
  accepted_submission_id_snapshot: string | null
  human_decision: MilestoneHumanDecisionSummaryRead | null
  evidence_items: MilestoneEvidenceItemRead[]
  hold_issues: PaymentHoldDetailRead[]
}

export interface PaymentAuthorizationEventRead {
  id: string
  milestone_id: string
  project_id: string
  event_type: PaymentAuthorizationEventType
  previous_status: PaymentMilestoneStatus | null
  new_status: PaymentMilestoneStatus
  actor_user_id: string
  actor_display_name: string | null
  actor_role_code: string
  idempotency_key: string | null
  amount_snapshot: string | null
  currency_code_snapshot: string | null
  contract_reference_snapshot: string | null
  hold_reason_codes: string[]
  previous_manual_hold_active: boolean | null
  new_manual_hold_active: boolean | null
  geofence_warning_acknowledged: boolean
  geofence_warning_acknowledged_by: string | null
  geofence_warning_acknowledged_at: string | null
  geofence_advisory_summary: Record<string, unknown>
  notes: string | null
  occurred_at: string
  request_id: string | null
}

export interface PaymentMilestoneRead {
  id: string
  project_id: string
  contractor_id: string
  contractor_name: string
  milestone_code: string
  title: string
  description: string | null
  contract_reference: string | null
  amount: string | null
  currency_code: string | null
  currency_display: CurrencyDisplayMetadata | null
  amount_configured: boolean
  status: PaymentMilestoneStatus
  is_internal_authorization_only: boolean
  hold_reason_codes: string[]
  hold_details: PaymentHoldDetailRead[]
  manual_hold_active: boolean
  manual_hold_reason: string | null
  manual_hold_by: string | null
  manual_hold_at: string | null
  contractual_conditions_met: boolean
  contractual_verified_by: string | null
  contractual_verified_at: string | null
  contractual_verification_notes: string | null
  last_evaluated_at: string | null
  requested_by: string | null
  requested_at: string | null
  authorized_by: string | null
  authorized_at: string | null
  geofence_warning_acknowledged: boolean
  geofence_warning_acknowledged_by: string | null
  geofence_warning_acknowledged_at: string | null
  cancellation_reason: string | null
  cancelled_by: string | null
  cancelled_at: string | null
  active_work_package_count: number
  version: number
  created_by: string
  created_at: string
  updated_at: string
}

export interface PaymentMilestoneListResponse {
  items: PaymentMilestoneRead[]
  total: number
  limit: number
  offset: number
}

export interface PaymentMilestoneDetailResponse {
  milestone: PaymentMilestoneRead
  contractor: PaymentContractorSummaryRead
  work_packages: MilestoneLinkedWorkPackageRead[]
  geofence_advisory_summary: GeofenceAdvisorySummaryRead
  eligibility_stale: boolean
  events: PaymentAuthorizationEventRead[]
}

export interface PaymentMilestoneEvaluationResponse {
  milestone: PaymentMilestoneRead
  eligible: boolean
  hold_reason_codes: string[]
  hold_details: PaymentHoldDetailRead[]
  geofence_advisory_summary: GeofenceAdvisorySummaryRead
  evaluated_at: string
}

export interface PaymentMilestoneTransitionResponse {
  milestone: PaymentMilestoneRead
  mutation_status: PaymentMutationStatus
  event: PaymentAuthorizationEventRead | null
  geofence_advisory_summary: GeofenceAdvisorySummaryRead | null
}

export interface PaymentMilestoneCreateRequest {
  milestone_code: string
  title: string
  description?: string | null
  contractor_id: string
  work_package_ids?: string[]
  contract_reference?: string | null
  amount?: string | null
  currency_code?: 'INR' | null
}

export interface PaymentMilestoneUpdateRequest {
  version: number
  title?: string | null
  description?: string | null
  contract_reference?: string | null
  amount?: string | null
  currency_code?: 'INR' | null
}

export interface PaymentMilestoneWorkPackageLinkRequest {
  work_package_id: string
  is_mandatory?: true
}

export interface ContractualVerificationRequest {
  contractual_conditions_met: boolean
  notes?: string | null
}

export interface ManualHoldRequest {
  reason: string
}

export interface RequestAuthorizationPayload {
  notes?: string | null
}

export interface AuthorizeMilestonePayload {
  notes?: string | null
  geofence_warning_acknowledged?: boolean
}

export interface CancelMilestoneRequest {
  reason: string
}
