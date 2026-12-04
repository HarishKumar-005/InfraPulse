import type { WorkPackageStatus } from '../../types/domain'
import type { ReservationStatus } from '../../types/workPackage'

export interface BadgeVisual {
  label: string
  prefix: string
  classes: string
}

export function formatUtcIso(isoValue: string): string {
  const parsed = new Date(isoValue)
  if (Number.isNaN(parsed.getTime())) {
    return isoValue
  }
  return `${parsed.toISOString().slice(0, 19).replace('T', ' ')} UTC`
}

export function localDateTimeInputToUtcIso(localValue: string): string | null {
  const trimmed = localValue.trim()
  if (!trimmed) {
    return null
  }
  const parsed = new Date(trimmed)
  if (Number.isNaN(parsed.getTime())) {
    return null
  }
  return parsed.toISOString()
}

export function workPackageStatusVisual(status: WorkPackageStatus): BadgeVisual {
  switch (status) {
    case 'ACCEPTED':
      return {
        label: 'ACCEPTED',
        prefix: 'SIGNED',
        classes: 'border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700',
      }
    case 'BLOCKED':
      return {
        label: 'BLOCKED',
        prefix: 'HALT',
        classes: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'REWORK_REQUIRED':
      return {
        label: 'REWORK_REQUIRED',
        prefix: 'REWORK',
        classes: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'READY_TO_START':
      return {
        label: 'READY_TO_START',
        prefix: 'READY',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'RESERVED':
      return {
        label: 'RESERVED',
        prefix: 'HELD',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'IN_PROGRESS':
    case 'EVIDENCE_PENDING':
    case 'UNDER_INSPECTION':
      return {
        label: status,
        prefix: 'ACTIVE',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'REQUESTED':
      return {
        label: 'REQUESTED',
        prefix: 'PENDING',
        classes: 'border-graphite-500 bg-survey-50 text-graphite-700',
      }
    case 'CANCELLED':
    case 'DRAFT':
    default:
      return {
        label: status,
        prefix: 'INACTIVE',
        classes: 'border-line-300 bg-survey-50 text-graphite-500',
      }
  }
}

export function reservationStatusVisual(status: ReservationStatus): BadgeVisual {
  if (status === 'CONFIRMED') {
    return {
      label: 'CONFIRMED',
      prefix: 'HELD',
      classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
    }
  }
  return {
    label: 'CANCELLED',
    prefix: 'VOID',
    classes: 'border-line-300 bg-survey-50 text-graphite-500',
  }
}
