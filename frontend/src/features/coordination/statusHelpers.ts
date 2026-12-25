import type { IconName } from '../../components/ui/Icon'
import type { RoleCode, WorkPackageStatus } from '../../types/domain'
import type {
  EvidenceCaptureMethod,
  LocationProvenance,
  LocationStatus,
} from '../../types/evidenceCapture'
import type { ProjectStatus } from '../../types/project'
import type { GeofenceStatus, ReservationStatus, WorkPackageRead } from '../../types/workPackage'
import type { WorkZoneStatus, ZoneMode } from '../../types/workZone'

export interface BadgeVisual {
  label: string
  prefix: string
  classes: string
  icon?: IconName
}

export {
  appDateBoundaryToUtcIso,
  appDateTimeInputToUtcIso,
  formatAppDateTime,
  formatExplicitUtc,
} from '../../utils/dateTime'
export { roleLabelPlain } from '../dashboard/workspaceContext'

export function pluralize(count: number, singular: string, plural?: string): string {
  return `${count} ${count === 1 ? singular : (plural ?? `${singular}s`)}`
}

export function humanizeEnumToken(raw?: string | null): string {
  if (!raw) return 'Unavailable'
  return raw
    .trim()
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

export function roleLabelOrSystem(roleCode?: string | null): string {
  switch (roleCode as RoleCode | undefined) {
    case 'FIELD_ENGINEER':
      return 'Field Engineer'
    case 'QUALITY_INSPECTOR':
      return 'Quality Inspector'
    case 'CONTRACTOR_SUPERVISOR':
      return 'Contractor Supervisor'
    case 'PROJECT_ADMINISTRATOR':
      return 'Project Administrator'
    case 'FINANCE_APPROVER':
      return 'Finance Approver'
    default:
      if (!roleCode) return 'System'
      if (roleCode === 'PLATFORM_ADMINISTRATOR') return 'Platform Administrator'
      if (roleCode === 'CLI_OPERATOR') return 'Platform Operator'
      return humanizeEnumToken(roleCode)
  }
}

export function projectStatusVisual(status: ProjectStatus): BadgeVisual {
  if (status === 'ACTIVE') {
    return {
      label: 'Active',
      prefix: 'ACTIVE',
      classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
    }
  }
  return {
    label: 'Archived',
    prefix: 'ARCHIVED',
    classes: 'border-line-300 bg-survey-50 text-graphite-600',
  }
}

export function zoneStatusVisual(status: WorkZoneStatus): BadgeVisual {
  switch (status) {
    case 'ACTIVE':
      return {
        label: 'Active',
        prefix: 'ACTIVE',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'DRAFT':
      return {
        label: 'Draft',
        prefix: 'DRAFT',
        classes: 'border-graphite-500 bg-survey-50 text-graphite-700',
      }
    case 'SUSPENDED':
      return {
        label: 'Suspended',
        prefix: 'HALT',
        classes: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
      }
    case 'ARCHIVED':
    default:
      return {
        label: 'Archived',
        prefix: 'ARCHIVED',
        classes: 'border-line-300 bg-survey-50 text-graphite-600',
      }
  }
}

export function booleanActiveVisual(isActive: boolean): BadgeVisual {
  if (isActive) {
    return {
      label: 'Active',
      prefix: 'ACTIVE',
      classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
    }
  }
  return {
    label: 'Inactive',
    prefix: 'INACTIVE',
    classes: 'border-line-300 bg-survey-50 text-graphite-600',
  }
}

export function auditActionLabel(action: string): string {
  const known: Record<string, string> = {
    AUTH_LOGIN_SUCCEEDED: 'Operator signed in',
    AUTH_LOGOUT: 'Operator signed out',
    AUTH_LOGOUT_SUCCEEDED: 'Operator signed out',
    AUTH_PROFILE_UPDATED: 'Profile updated',
    AUTH_PASSWORD_CHANGED: 'Password changed',
    USER_CREATED: 'User account created',
    USER_CREATED_CLI: 'User account provisioned',
    INVITED_USER_REGISTERED: 'Invited user registered',
    PLATFORM_ADMIN_BOOTSTRAPPED: 'Platform Administrator bootstrapped',
    PLATFORM_ROLE_ASSIGNED: 'Platform Administrator granted',
    PLATFORM_ROLE_DEACTIVATED: 'Platform Administrator revoked',
    PLATFORM_ADMIN_GRANTED: 'Platform Administrator granted',
    PLATFORM_ADMIN_REVOKED: 'Platform Administrator revoked',
    PLATFORM_PROJECT_ARCHIVED: 'Project archived by Platform Admin',
    FINANCE_APPROVER_ASSIGNED: 'Finance Approver assigned',
    FINANCE_APPROVER_REVOKED: 'Finance Approver revoked',
    PROJECT_CREATED: 'Project created',
    PROJECT_UPDATED: 'Project details updated',
    PROJECT_ARCHIVED: 'Project archived',
    PROJECT_ADMIN_BOOTSTRAPPED: 'Initial Project Administrator assigned',
    PROJECT_ADMIN_INVITATION_CREATED: 'Project Admin invitation issued',
    PROJECT_ADMIN_INVITATION_REVOKED: 'Project Admin invitation revoked',
    PROJECT_ADMIN_INVITATION_ACCEPTED: 'Project Admin invitation accepted',
    PROJECT_MEMBERSHIP_ASSIGNED: 'Team member assigned',
    PROJECT_MEMBERSHIP_REACTIVATED: 'Team membership reactivated',
    PROJECT_MEMBERSHIP_ROLE_CHANGED: 'Team member role updated',
    PROJECT_MEMBERSHIP_CONTRACTOR_CHANGED: 'Member contractor updated',
    PROJECT_MEMBERSHIP_DEACTIVATED: 'Team member deactivated',
    MEMBERSHIP_ASSIGNED: 'Team member assigned',
    MEMBERSHIP_UPDATED: 'Team member role updated',
    MEMBERSHIP_DEACTIVATED: 'Team member deactivated',
    PROJECT_ZONE_MODE_SWITCHED: 'Zone management mode updated',
    PROJECT_ZONE_MODE_CHANGED: 'Zone management mode updated',
    CONTRACTOR_CREATED: 'Contractor registered',
    CONTRACTOR_PROFILE_UPDATED: 'Contractor details updated',
    PROJECT_CONTRACTOR_ADDED: 'Contractor linked to project',
    PROJECT_CONTRACTOR_REACTIVATED: 'Contractor participation reactivated',
    PROJECT_CONTRACTOR_DEACTIVATED: 'Contractor participation paused',
    CONTRACTOR_ATTACHED: 'Contractor assigned to project',
    CONTRACTOR_DEACTIVATED: 'Contractor participation paused',
    WORK_ZONE_CREATED: 'Work zone created',
    WORK_ZONE_UPDATED: 'Work zone updated',
    WORK_ZONE_ACTIVATED: 'Work zone activated',
    WORK_ZONE_SUSPENDED: 'Work zone suspended',
    WORK_ZONE_ARCHIVED: 'Work zone archived',
    STATIC_ZONE_CREATED: 'Static zone registered',
    STATIC_ZONE_REGISTERED: 'Static zone registered',
    STATIC_ZONE_ACTIVATED: 'Static zone activated',
    STATIC_ZONE_DEACTIVATED: 'Static zone deactivated',
    ACTIVITY_COMPATIBILITY_CREATED: 'Compatibility rule added',
    ACTIVITY_COMPATIBILITY_UPDATED: 'Compatibility rule updated',
    ACTIVITY_COMPATIBILITY_DELETED: 'Compatibility rule removed',
    TASK_DEPENDENCY_CREATED: 'Prerequisite dependency added',
    TASK_DEPENDENCY_DELETED: 'Prerequisite dependency removed',
    WORK_PACKAGE_REQUESTED: 'Work package requested',
    WORK_PACKAGE_RESERVED: 'Work reservation confirmed',
    WORK_PACKAGE_READY_TO_START: 'Marked ready to start',
    WORK_PACKAGE_STARTED: 'Work started',
    WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE: 'Execution finished (awaiting evidence)',
    WORK_PACKAGE_SUBMITTED_FOR_INSPECTION: 'Submitted for inspection',
    WORK_PACKAGE_REOPENED_FOR_REWORK: 'Reopened for corrections',
    WORK_PACKAGE_ENGINEER_ASSIGNED: 'Field Engineer assigned',
    WORK_PACKAGE_ENGINEER_REASSIGNED: 'Field Engineer reassigned',
    WORK_PACKAGE_ENGINEER_UNASSIGNED: 'Field Engineer unassigned',
    RESERVATION_CONFIRMED: 'Reservation confirmed',
    RESERVATION_BLOCKED: 'Reservation blocked (conflict)',
    RESERVATION_CANCELLED: 'Reservation cancelled',
    EVIDENCE_REQUIREMENT_CREATED: 'Evidence requirement added',
    EVIDENCE_REQUIREMENT_UPDATED: 'Evidence requirement updated',
    EVIDENCE_UPLOADED: 'Evidence photo uploaded',
    EVIDENCE_REMOVED: 'Evidence photo removed',
    EVIDENCE_GEOFENCE_EVALUATED: 'Evidence location checked',
    EVIDENCE_GEOFENCE_EVALUATION_FAILED: 'Evidence location check failed',
    HUMAN_INSPECTION_ACCEPTED: 'Work package accepted',
    HUMAN_INSPECTION_REWORK_REQUIRED: 'Corrections requested',
    DECISION_RECORDED: 'Inspection decision recorded',
    AI_SCREENING_REQUESTED: 'AI screening requested',
    AI_SCREENING_COMPLETED: 'AI screening completed',
    AI_SCREENING_FAILED: 'AI screening unavailable',
  }
  if (known[action]) {
    return known[action]
  }
  return humanizeEnumToken(action)
}

export function auditStatusLabel(status?: string | null): string {
  if (!status) return '—'
  const wpStatuses: Record<string, string> = {
    DRAFT: 'Draft',
    REQUESTED: 'Requested',
    RESERVED: 'Scheduled',
    BLOCKED: 'Blocked',
    READY_TO_START: 'Ready to start',
    IN_PROGRESS: 'In progress',
    EVIDENCE_PENDING: 'Evidence needed',
    UNDER_INSPECTION: 'Awaiting inspection',
    REWORK_REQUIRED: 'Corrections required',
    ACCEPTED: 'Accepted',
    CANCELLED: 'Cancelled',
    ACTIVE: 'Active',
    SUSPENDED: 'Suspended',
    ARCHIVED: 'Archived',
    CONFIRMED: 'Confirmed',
    PENDING: 'Pending',
    COMPLETED: 'Completed',
    FAILED: 'Failed',
    SUBMITTED: 'Submitted',
    SUPERSEDED: 'Superseded',
    REVOKED: 'Revoked',
  }
  return wpStatuses[status] ?? humanizeEnumToken(status)
}

export function evidenceSubmissionStatusLabel(status?: string | null): string {
  switch (status) {
    case 'DRAFT':
      return 'Draft'
    case 'SUBMITTED':
      return 'Submitted'
    case 'UNDER_REVIEW':
      return 'Under review'
    case 'REWORK_REQUIRED':
      return 'Corrections required'
    case 'ACCEPTED':
      return 'Accepted'
    case 'SUPERSEDED':
      return 'Superseded'
    default:
      return status ? humanizeEnumToken(status) : 'Submitted'
  }
}

export function humanInspectionDecisionLabel(decision?: string | null): string {
  if (decision === 'ACCEPTED') return 'Accepted'
  if (decision === 'REWORK_REQUIRED') return 'Corrections required'
  return decision ? humanizeEnumToken(decision) : 'Pending'
}

export function evidenceLocationStatusLabel(status?: LocationStatus | string | null): string {
  switch (status) {
    case 'ACQUIRED':
      return 'Location recorded'
    case 'POOR_ACCURACY':
      return 'Low GPS accuracy'
    case 'PERMISSION_DENIED':
      return 'Location permission denied'
    case 'PERMISSION_UNAVAILABLE':
      return 'Location permission unavailable'
    case 'TIMEOUT':
      return 'Location timed out'
    case 'POSITION_UNAVAILABLE':
      return 'GPS signal unavailable'
    case 'UNSUPPORTED':
      return 'Location unsupported'
    case 'INSECURE_CONTEXT':
      return 'Location requires HTTPS'
    case 'SKIPPED':
      return 'Location skipped'
    case 'INVALID':
      return 'Invalid coordinates'
    case 'STALE':
      return 'Location stale'
    default:
      return status ? humanizeEnumToken(status) : 'Location not provided'
  }
}

export function captureMethodLabel(method?: EvidenceCaptureMethod | string | null): string {
  switch (method) {
    case 'IN_APP_CAMERA':
      return 'In-app camera'
    case 'EXISTING_PHOTO':
      return 'Existing device photo'
    default:
      return method ? humanizeEnumToken(method) : 'Legacy upload'
  }
}

export function locationProvenanceLabel(provenance?: LocationProvenance | string | null): string {
  switch (provenance) {
    case 'CAPTURE_TIME_DEVICE_FIX':
      return 'Capture-time device fix (in-app camera)'
    case 'SUBMISSION_TIME_DEVICE_FIX':
      return 'Submission-time device fix (existing photo — capture location not established)'
    case 'NONE':
      return 'No device location recorded'
    default:
      return provenance ? humanizeEnumToken(provenance) : 'No GPS provenance'
  }
}

export function permissionDeniedMessage(permissionCode: string, actionText?: string): string {
  const friendlyMap: Record<string, string> = {
    'membership:read': 'view project team memberships',
    'membership:manage': 'manage project team memberships',
    'contractor:read': 'view project contractors',
    'contractor:manage': 'manage project contractors',
    'work_zone:read': 'view project work zones',
    'work_zone:manage': 'edit or create project work zones',
    'work_package:read': 'view work packages',
    'reservation:read': 'view zone reservations',
    'audit:read': 'view the project audit trail',
    'project:manage': 'manage project configuration',
  }
  const description = actionText ?? friendlyMap[permissionCode] ?? 'perform this action'
  return `Your current project role does not include permission to ${description}.`
}

export const LOCKED_ASSIGNMENT_STATUSES: ReadonlySet<WorkPackageStatus> = new Set([
  'IN_PROGRESS',
  'EVIDENCE_PENDING',
  'UNDER_INSPECTION',
])

export const TERMINAL_ASSIGNMENT_STATUSES: ReadonlySet<WorkPackageStatus> = new Set([
  'ACCEPTED',
  'CANCELLED',
])

export function workPackageStatusVisual(status: WorkPackageStatus): BadgeVisual {
  switch (status) {
    case 'ACCEPTED':
      return {
        label: 'Accepted',
        prefix: 'SIGNED',
        classes: 'border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700',
        icon: 'checkCircle',
      }
    case 'BLOCKED':
      return {
        label: 'Blocked',
        prefix: 'HALT',
        classes: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
        icon: 'alertTriangle',
      }
    case 'REWORK_REQUIRED':
      return {
        label: 'Corrections required',
        prefix: 'REWORK',
        classes: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
        icon: 'alertTriangle',
      }
    case 'READY_TO_START':
      return {
        label: 'Ready to start',
        prefix: 'READY',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
        icon: 'checkCircle',
      }
    case 'RESERVED':
      return {
        label: 'Scheduled',
        prefix: 'HELD',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
        icon: 'clock',
      }
    case 'IN_PROGRESS':
      return {
        label: 'In progress',
        prefix: 'ACTIVE',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
        icon: 'activity',
      }
    case 'EVIDENCE_PENDING':
      return {
        label: 'Evidence needed',
        prefix: 'ACTIVE',
        classes: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
        icon: 'clock',
      }
    case 'UNDER_INSPECTION':
      return {
        label: 'Awaiting inspection',
        prefix: 'ACTIVE',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
        icon: 'eye',
      }
    case 'REQUESTED':
      return {
        label: 'Requested',
        prefix: 'PENDING',
        classes: 'border-graphite-500 bg-survey-50 text-graphite-700',
        icon: 'clock',
      }
    case 'CANCELLED':
      return {
        label: 'Cancelled',
        prefix: 'VOID',
        classes: 'border-line-300 bg-survey-50 text-graphite-500',
        icon: 'x',
      }
    case 'DRAFT':
    default:
      return {
        label: 'Draft',
        prefix: 'INACTIVE',
        classes: 'border-line-300 bg-survey-50 text-graphite-500',
        icon: 'clock',
      }
  }
}

export function reservationStatusVisual(status: ReservationStatus): BadgeVisual {
  if (status === 'CONFIRMED') {
    return {
      label: 'Confirmed',
      prefix: 'HELD',
      classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
    }
  }
  return {
    label: 'Cancelled',
    prefix: 'VOID',
    classes: 'border-line-300 bg-survey-50 text-graphite-500',
  }
}

export function formatGeofencePlainLabel(status?: GeofenceStatus | null): string {
  switch (status) {
    case 'WITHIN_ZONE':
      return 'Inside assigned zone'
    case 'OUTSIDE_ZONE':
      return 'Outside assigned zone'
    case 'BOUNDARY_UNCERTAIN':
      return 'Near zone boundary'
    case 'LOW_ACCURACY':
      return 'Location accuracy too low'
    case 'INVALID_LOCATION':
      return 'Location not available'
    case 'ZONE_UNAVAILABLE':
      return 'Zone boundary unavailable'
    case 'CHECK_FAILED':
      return 'Location check failed'
    case 'NOT_CHECKED':
    default:
      return 'Not checked'
  }
}

export function formatZoneModeLabel(mode?: ZoneMode | null): string {
  if (mode === 'STATIC') {
    return 'Static'
  }
  if (mode === 'DYNAMIC') {
    return 'Dynamic'
  }
  return ''
}

export function startEligibilityLabel(
  status: WorkPackageStatus,
  isReady: boolean,
  hasConfirmedReservation: boolean,
  blockingCount: number,
): string {
  switch (status) {
    case 'IN_PROGRESS':
      return 'Work in progress'
    case 'EVIDENCE_PENDING':
      return 'Awaiting evidence'
    case 'UNDER_INSPECTION':
      return 'Awaiting inspection'
    case 'ACCEPTED':
      return 'Accepted'
    case 'REWORK_REQUIRED':
      return 'Corrections required'
    case 'CANCELLED':
      return 'Cancelled'
    case 'READY_TO_START':
      return 'Ready to start'
    case 'BLOCKED':
    case 'RESERVED':
    case 'REQUESTED':
    case 'DRAFT':
    default:
      if (isReady) {
        return 'Ready to start'
      }
      if (blockingCount > 0) {
        return `Waiting on ${blockingCount} mandatory prerequisite${blockingCount === 1 ? '' : 's'}`
      }
      if (!hasConfirmedReservation) {
        return 'Requires confirmed zone reservation'
      }
      return 'Waiting for mandatory prerequisites'
  }
}

export interface ProjectOverviewMetrics {
  activeFieldWork: number
  blocked: number
  awaitingInspection: number
  reworkRequired: number
  totalOpen: number
  accepted: number
  cancelled: number
  activeDenominator: number
  completionPct: number
}

export function computeProjectOverviewMetrics(
  workPackages: readonly WorkPackageRead[],
): ProjectOverviewMetrics {
  let activeFieldWork = 0
  let blocked = 0
  let awaitingInspection = 0
  let reworkRequired = 0
  let totalOpen = 0
  let accepted = 0
  let cancelled = 0

  for (const wp of workPackages) {
    if (
      wp.status === 'READY_TO_START' ||
      wp.status === 'IN_PROGRESS' ||
      wp.status === 'EVIDENCE_PENDING'
    ) {
      activeFieldWork += 1
    } else if (wp.status === 'BLOCKED') {
      blocked += 1
    } else if (wp.status === 'UNDER_INSPECTION') {
      awaitingInspection += 1
    } else if (wp.status === 'REWORK_REQUIRED') {
      reworkRequired += 1
    } else if (wp.status === 'ACCEPTED') {
      accepted += 1
    } else if (wp.status === 'CANCELLED') {
      cancelled += 1
    }

    if (wp.status !== 'CANCELLED' && wp.status !== 'DRAFT' && wp.status !== 'ACCEPTED') {
      totalOpen += 1
    }
  }

  const activeDenominator = Math.max(0, workPackages.length - cancelled)
  const completionPct =
    activeDenominator > 0 ? Math.round((accepted / activeDenominator) * 100) : 0

  return {
    activeFieldWork,
    blocked,
    awaitingInspection,
    reworkRequired,
    totalOpen,
    accepted,
    cancelled,
    activeDenominator,
    completionPct,
  }
}

export function conflictReasonPlainLabel(reasonCode?: string | null): string {
  switch (reasonCode) {
    case 'ACTIVITY_INCOMPATIBILITY':
      return 'These activities cannot overlap in the same zone window'
    case 'ACTIVITY_RULE_UNCONFIGURED':
      return 'Compatibility rule is not yet configured for this pair'
    case 'ZONE_OR_TIME_OVERLAP':
    case 'SPATIAL_TEMPORAL_CONFLICT':
      return 'Requested zone and dates overlap an existing booking'
    case 'CONFLICT':
    default:
      return 'Zone and schedule conflict detected'
  }
}

export function humanizeAuditSummary(summary: string): string {
  const tokenMap: Record<string, string> = {
    EVIDENCE_GEOFENCE_EVALUATED: 'evidence location check',
    EVIDENCE_GEOFENCE_EVALUATION_FAILED: 'evidence location check failure',
    WORK_PACKAGE_STARTED: 'work started',
    WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE: 'execution completed (awaiting evidence)',
    WORK_PACKAGE_SUBMITTED_FOR_INSPECTION: 'submission for inspection',
    WORK_PACKAGE_REOPENED_FOR_REWORK: 'reopened for corrections',
    WORK_PACKAGE_REQUESTED: 'work package requested',
    WORK_PACKAGE_RESERVED: 'reservation confirmed',
    WORK_PACKAGE_READY_TO_START: 'package ready to start',
    HUMAN_INSPECTION_ACCEPTED: 'inspection acceptance',
    HUMAN_INSPECTION_REWORK_REQUIRED: 'correction request',
    DECISION_RECORDED: 'inspection decision recorded',
    AUTH_LOGIN_SUCCEEDED: 'operator sign-in',
    AUTH_LOGOUT_SUCCEEDED: 'operator sign-out',
    AUTH_LOGOUT: 'operator sign-out',
    USER_CREATED_CLI: 'user account provisioned',
    CLI_OPERATOR: 'Platform operator',
    PLATFORM_ADMINISTRATOR: 'Platform Administrator',
    PROJECT_ADMINISTRATOR: 'Project Administrator',
    CONTRACTOR_SUPERVISOR: 'Contractor Supervisor',
    FIELD_ENGINEER: 'Field Engineer',
    QUALITY_INSPECTOR: 'Quality Inspector',
    FINANCE_APPROVER: 'Finance Approver',
    INVITATION_ISSUED: 'invitation sent',
    ACTIVE_EXCAVATION_SAFETY: 'active excavation safety',
    TRENCH_MARKOUT: 'trench markout',
    TRENCH_COMPLETION: 'trench completion',
    RESTORATION_FINISH: 'restoration finish',
    BEFORE_RESTORATION: 'before restoration photo',
    COMPLETED_SURFACE: 'completed surface photo',
    OPEN_TRENCH: 'open trench photo',
    INSTALLED_CONDUIT: 'installed conduit photo',
    READY_TO_START: 'Ready to start',
    IN_PROGRESS: 'In progress',
    EVIDENCE_PENDING: 'Evidence needed',
    UNDER_INSPECTION: 'Awaiting inspection',
    REWORK_REQUIRED: 'Corrections required',
    OUTSIDE_ZONE: 'Outside assigned zone',
    WITHIN_ZONE: 'Inside assigned zone',
    SKIPPED: 'Location skipped',
  }
  let output = summary
  for (const [raw, plain] of Object.entries(tokenMap)) {
    output = output.replaceAll(raw, plain)
  }
  output = output.replace(/\s*\([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\)/gi, '')
  output = output.replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi, (uuid) =>
    `#${uuid.slice(0, 8)}`,
  )
  return output
}
