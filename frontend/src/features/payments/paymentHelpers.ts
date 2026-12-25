import type { BadgeVisual } from '../coordination/statusHelpers'
import type {
  PaymentAuthorizationEventType,
  PaymentHoldReasonCode,
  PaymentMilestoneRead,
  PaymentMilestoneStatus,
} from '../../types/paymentMilestone'

const DECIMAL_AMOUNT_RE = /^\d+(\.\d{1,2})?$/

const INR_FORMATTER = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

/**
 * Formats an exact decimal string (NUMERIC(18,2)) as Indian Rupees (₹, en-IN)
 * without converting the full value through IEEE-754 floating point.
 * Returns `"Not configured"` for null/undefined/empty values — never `₹0.00`.
 */
export function formatInrAmount(amount: string | null | undefined, currencyCode?: string | null): string {
  if (amount === null || amount === undefined) {
    return 'Not configured'
  }
  const trimmed = amount.trim()
  if (!trimmed) {
    return 'Not configured'
  }
  if (currencyCode !== undefined && currencyCode !== null && currencyCode !== 'INR') {
    return 'Unsupported currency'
  }
  if (!DECIMAL_AMOUNT_RE.test(trimmed)) {
    return 'Invalid amount'
  }
  const [rawInt, rawFrac = ''] = trimmed.split('.')
  const intPart = rawInt.replace(/^0+(?=\d)/, '') || '0'
  const fracPart = (rawFrac + '00').slice(0, 2)
  const parts = INR_FORMATTER.formatToParts(BigInt(intPart))
  return parts
    .map((part) => (part.type === 'fraction' ? fracPart : part.value))
    .join('')
}

/** Validates an optional INR amount string strictly without float arithmetic. */
export function validateOptionalInrAmountInput(raw: string): string | null {
  const trimmed = raw.trim()
  if (!trimmed) {
    return null
  }
  if (!/^\d+(\.\d{1,2})?$/.test(trimmed)) {
    return 'Enter a positive INR amount with up to 2 decimal places (digits and optional decimal point only).'
  }
  const [rawInt, rawFrac = ''] = trimmed.split('.')
  const intVal = BigInt(rawInt || '0')
  const fracVal = BigInt((rawFrac + '00').slice(0, 2))
  if (intVal === 0n && fracVal === 0n) {
    return 'Amount must be greater than zero.'
  }
  if (intVal >= 10000000000000000n) {
    return 'Amount exceeds maximum supported limit.'
  }
  return null
}

export function normalizeInrAmountPayload(raw: string): string | null {
  const trimmed = raw.trim()
  if (!trimmed) {
    return null
  }
  const [rawInt, rawFrac = ''] = trimmed.split('.')
  const intPart = rawInt.replace(/^0+(?=\d)/, '') || '0'
  const fracPart = (rawFrac + '00').slice(0, 2)
  return `${intPart}.${fracPart}`
}

export function generateIdempotencyKey(prefix: string): string {
  const cleanPrefix = prefix.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 24) || 'pay'
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${cleanPrefix}-${crypto.randomUUID()}`.slice(0, 128)
  }
  return `${cleanPrefix}-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`.slice(0, 128)
}

export function paymentStatusVisual(status: PaymentMilestoneStatus): BadgeVisual {
  switch (status) {
    case 'AUTHORIZED':
      return {
        label: 'Authorized (Not Settled)',
        prefix: 'AUTH',
        classes: 'border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700',
        icon: 'checkCircle',
      }
    case 'AUTHORIZATION_REQUESTED':
      return {
        label: 'Authorization Requested',
        prefix: 'REVIEW',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
        icon: 'clock',
      }
    case 'ELIGIBLE':
      return {
        label: 'Eligible',
        prefix: 'READY',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
        icon: 'checkCircle',
      }
    case 'HELD':
      return {
        label: 'Held',
        prefix: 'HOLD',
        classes: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
        icon: 'alertTriangle',
      }
    case 'CANCELLED':
      return {
        label: 'Cancelled',
        prefix: 'VOID',
        classes: 'border-line-300 bg-survey-50 text-graphite-600',
        icon: 'x',
      }
    case 'PENDING':
    default:
      return {
        label: 'Pending',
        prefix: 'PENDING',
        classes: 'border-graphite-500 bg-survey-50 text-graphite-700',
        icon: 'clock',
      }
  }
}

export function holdReasonLabel(code: PaymentHoldReasonCode | string): string {
  switch (code) {
    case 'PROJECT_ARCHIVED':
      return 'Project is archived (read-only)'
    case 'NO_LINKED_WORK_PACKAGES':
      return 'No mandatory work packages linked'
    case 'PENDING_HUMAN_ACCEPTANCE':
      return 'Waiting for Quality Inspector acceptance'
    case 'REWORK_REQUIRED':
      return 'Work package requires corrections or was cancelled'
    case 'STALE_OR_NEWER_SUBMISSION':
      return 'Accepted decision is missing a current frozen submitted snapshot'
    case 'EVIDENCE_INCOMPLETE':
      return 'Mandatory evidence checklist snapshot is incomplete'
    case 'CONTRACTUAL_CONDITION_UNMET':
      return 'Contractual conditions not yet verified by Project Administrator'
    case 'MISSING_CONTRACT_AMOUNT':
      return 'Authoritative INR amount not configured'
    case 'MANUAL_COMPLIANCE_HOLD':
      return 'Active manual compliance hold'
    default:
      return code.replaceAll('_', ' ')
  }
}

export function paymentEventLabel(eventType: PaymentAuthorizationEventType | string): string {
  switch (eventType) {
    case 'MILESTONE_CREATED':
      return 'Milestone created'
    case 'MILESTONE_UPDATED':
      return 'Milestone updated'
    case 'WORK_PACKAGE_LINKED':
      return 'Work package linked'
    case 'WORK_PACKAGE_UNLINKED':
      return 'Work package unlinked'
    case 'CONTRACTUAL_VERIFIED':
      return 'Contractual verification recorded'
    case 'ELIGIBILITY_EVALUATED':
      return 'Eligibility evaluated'
    case 'PAYMENT_MANUAL_HOLD_APPLIED':
      return 'Manual compliance hold applied'
    case 'PAYMENT_MANUAL_HOLD_CLEARED':
      return 'Manual compliance hold cleared'
    case 'AUTHORIZATION_REQUESTED':
      return 'Authorization requested'
    case 'AUTHORIZATION_BLOCKED_HELD':
      return 'Authorization blocked — placed on hold'
    case 'MILESTONE_AUTHORIZED':
      return 'Authorized internally (Not Settled)'
    case 'MILESTONE_CANCELLED':
      return 'Milestone cancelled'
    default:
      return eventType.replaceAll('_', ' ')
  }
}

export interface EligibilityChecklistRow {
  id: string
  label: string
  passed: boolean
  detail: string
}

export function buildEligibilityChecklist(
  milestone: PaymentMilestoneRead,
  projectStatus: string,
  hasActiveWorkPackages: boolean,
): EligibilityChecklistRow[] {
  const holdSet = new Set(milestone.hold_reason_codes)
  return [
    {
      id: 'project-active',
      label: 'Project active',
      passed: projectStatus === 'ACTIVE' && !holdSet.has('PROJECT_ARCHIVED'),
      detail:
        projectStatus === 'ACTIVE'
          ? 'Project is active and open for authorization workflow.'
          : 'Project is archived and read-only.',
    },
    {
      id: 'mandatory-wps',
      label: 'Mandatory work packages linked',
      passed: hasActiveWorkPackages && !holdSet.has('NO_LINKED_WORK_PACKAGES'),
      detail: hasActiveWorkPackages
        ? `${milestone.active_work_package_count} active mandatory work package${milestone.active_work_package_count === 1 ? '' : 's'} linked.`
        : 'Link at least one mandatory work package before eligibility.',
    },
    {
      id: 'qa-acceptance',
      label: 'Human Quality Inspector acceptance',
      passed: !holdSet.has('PENDING_HUMAN_ACCEPTANCE') && !holdSet.has('REWORK_REQUIRED'),
      detail: holdSet.has('REWORK_REQUIRED')
        ? 'One or more linked work packages require rework or were cancelled.'
        : holdSet.has('PENDING_HUMAN_ACCEPTANCE')
          ? 'All linked work packages require human Quality Inspector acceptance.'
          : 'All linked work packages hold human acceptance (AI never substitutes).',
    },
    {
      id: 'frozen-evidence',
      label: 'Complete frozen evidence',
      passed: !holdSet.has('EVIDENCE_INCOMPLETE'),
      detail: holdSet.has('EVIDENCE_INCOMPLETE')
        ? 'One or more mandatory checklist items are missing from the frozen snapshot.'
        : 'Mandatory evidence items are present in the frozen submission snapshot.',
    },
    {
      id: 'no-newer-submission',
      label: 'No newer unaccepted submission',
      passed: !holdSet.has('STALE_OR_NEWER_SUBMISSION'),
      detail: holdSet.has('STALE_OR_NEWER_SUBMISSION')
        ? 'A newer or unaccepted submission exists after the accepted snapshot.'
        : 'Accepted decisions reference the latest submitted evidence cycles.',
    },
    {
      id: 'contractual-verification',
      label: 'Contractual verification',
      passed: milestone.contractual_conditions_met && !holdSet.has('CONTRACTUAL_CONDITION_UNMET'),
      detail: milestone.contractual_conditions_met
        ? 'Project Administrator attested off-platform contractual conditions.'
        : 'Awaiting Project Administrator contractual verification.',
    },
    {
      id: 'positive-amount',
      label: 'Positive authoritative amount',
      passed: milestone.amount !== null && !holdSet.has('MISSING_CONTRACT_AMOUNT'),
      detail:
        milestone.amount !== null
          ? `Configured amount: ${formatInrAmount(milestone.amount, milestone.currency_code)}.`
          : 'Authoritative contract amount has not been configured yet.',
    },
    {
      id: 'inr-currency',
      label: 'INR currency',
      passed: milestone.currency_code === 'INR',
      detail:
        milestone.currency_code === 'INR'
          ? 'Indian Rupees (INR / ₹) verified.'
          : 'Currency must be configured as INR.',
    },
    {
      id: 'no-manual-hold',
      label: 'No active manual compliance hold',
      passed: !milestone.manual_hold_active && !holdSet.has('MANUAL_COMPLIANCE_HOLD'),
      detail: milestone.manual_hold_active
        ? milestone.manual_hold_reason || 'A manual compliance hold is currently active.'
        : 'No manual compliance hold active.',
    },
  ]
}

export function formatHoldSummary(milestone: PaymentMilestoneRead): string {
  if (milestone.hold_reason_codes.length === 0) {
    return 'No active holds'
  }
  const first = holdReasonLabel(milestone.hold_reason_codes[0])
  if (milestone.hold_reason_codes.length === 1) {
    return first
  }
  return `${first} (+${milestone.hold_reason_codes.length - 1} more)`
}

export const PAYMENT_STATUS_OPTIONS: ReadonlyArray<{
  value: PaymentMilestoneStatus | ''
  label: string
}> = [
  { value: '', label: 'All statuses' },
  { value: 'PENDING', label: 'Pending' },
  { value: 'HELD', label: 'Held' },
  { value: 'ELIGIBLE', label: 'Eligible' },
  { value: 'AUTHORIZATION_REQUESTED', label: 'Authorization Requested' },
  { value: 'AUTHORIZED', label: 'Authorized (Not Settled)' },
  { value: 'CANCELLED', label: 'Cancelled' },
]

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
