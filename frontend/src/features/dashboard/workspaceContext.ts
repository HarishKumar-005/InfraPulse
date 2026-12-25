import type { IconName } from '../../components/ui/Icon'
import { APP_TIMEZONE, APP_TIMEZONE_LABEL } from '../../config/timezoneConfig'
import type { RoleCode, WorkPackageStatus } from '../../types/domain'
import type { ProjectSummary } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import { appDateBoundaryToUtcIso } from '../../utils/dateTime'

export const ALL_SAME_ROLE_VALUE = '__ALL__'

export interface WorkspaceDescriptor {
  title: string
  subtitle: string
  roleLabel: string
  icon: IconName
}

export type ResolvedWorkspaceState =
  | {
      kind: 'NO_PROJECTS'
      projects: readonly ProjectSummary[]
      requestedProjectUnavailable: boolean
    }
  | {
      kind: 'PROJECT_WORKSPACE'
      projects: readonly ProjectSummary[]
      scopeMode: 'SINGLE_PROJECT' | 'ALL_SAME_ROLE'
      activeProject: ProjectSummary
      activeProjectsInScope: readonly ProjectSummary[]
      activeRole: RoleCode
      hasDistinctRoles: boolean
      supportsAllProjectsQueue: boolean
      requestedProjectUnavailable: boolean
    }

export function roleLabelPlain(role: RoleCode): string {
  switch (role) {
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
  }
}

export function workspaceDescriptorForRole(role: RoleCode): WorkspaceDescriptor {
  switch (role) {
    case 'FIELD_ENGINEER':
      return {
        title: 'My Tasks',
        subtitle: 'Your assigned work and next actions',
        roleLabel: roleLabelPlain(role),
        icon: 'clipboardCheck',
      }
    case 'QUALITY_INSPECTOR':
      return {
        title: 'Pending Inspections',
        subtitle: 'Review submitted work and record inspection decisions',
        roleLabel: roleLabelPlain(role),
        icon: 'eye',
      }
    case 'CONTRACTOR_SUPERVISOR':
      return {
        title: 'Schedule & Requests',
        subtitle: 'Coordinate your contractor’s upcoming work and zone reservations',
        roleLabel: roleLabelPlain(role),
        icon: 'sliders',
      }
    case 'PROJECT_ADMINISTRATOR':
      return {
        title: 'Project Overview',
        subtitle: 'Operational health, active bottlenecks, and project administration',
        roleLabel: roleLabelPlain(role),
        icon: 'dashboard',
      }
    case 'FINANCE_APPROVER':
      return {
        title: 'Finance Review',
        subtitle:
          'Review pending authorization requests, frozen evidence snapshots, and compliance holds',
        roleLabel: roleLabelPlain(role),
        icon: 'shield',
      }
  }
}

/**
 * Resolves the active user's workspace strictly from verified project memberships
 * and explicit project context — never using a global hardcoded role-priority order.
 */
export function resolveWorkspaceContext(
  projects: readonly ProjectSummary[],
  requestedProjectParam?: string | null,
): ResolvedWorkspaceState {
  const trimmedParam = (requestedProjectParam ?? '').trim()

  if (projects.length === 0) {
    return {
      kind: 'NO_PROJECTS',
      projects,
      requestedProjectUnavailable: Boolean(
        trimmedParam && trimmedParam !== ALL_SAME_ROLE_VALUE,
      ),
    }
  }

  const distinctRoles = Array.from(new Set(projects.map((p) => p.my_role_code)))
  const singleSharedRole = distinctRoles.length === 1 ? distinctRoles[0] : null
  const activeProjects = projects.filter((p) => p.status === 'ACTIVE')

  const supportsAllProjectsQueue =
    Boolean(singleSharedRole) &&
    (singleSharedRole === 'FIELD_ENGINEER' ||
      singleSharedRole === 'QUALITY_INSPECTOR' ||
      singleSharedRole === 'FINANCE_APPROVER') &&
    activeProjects.length > 1

  const defaultProject = activeProjects[0] ?? projects[0]

  if (trimmedParam === ALL_SAME_ROLE_VALUE && supportsAllProjectsQueue && singleSharedRole) {
    return {
      kind: 'PROJECT_WORKSPACE',
      projects,
      scopeMode: 'ALL_SAME_ROLE',
      activeProject: defaultProject,
      activeProjectsInScope: activeProjects,
      activeRole: singleSharedRole,
      hasDistinctRoles: false,
      supportsAllProjectsQueue: true,
      requestedProjectUnavailable: false,
    }
  }

  const matchedProject = trimmedParam
    ? projects.find((p) => p.id === trimmedParam) ?? null
    : null

  const requestedProjectUnavailable = Boolean(
    trimmedParam &&
      trimmedParam !== ALL_SAME_ROLE_VALUE &&
      !matchedProject,
  )

  if (!trimmedParam && supportsAllProjectsQueue && singleSharedRole) {
    return {
      kind: 'PROJECT_WORKSPACE',
      projects,
      scopeMode: 'ALL_SAME_ROLE',
      activeProject: defaultProject,
      activeProjectsInScope: activeProjects,
      activeRole: singleSharedRole,
      hasDistinctRoles: false,
      supportsAllProjectsQueue: true,
      requestedProjectUnavailable: false,
    }
  }

  const resolvedProject = matchedProject ?? defaultProject

  return {
    kind: 'PROJECT_WORKSPACE',
    projects,
    scopeMode: 'SINGLE_PROJECT',
    activeProject: resolvedProject,
    activeProjectsInScope: [resolvedProject],
    activeRole: resolvedProject.my_role_code,
    hasDistinctRoles: distinctRoles.length > 1,
    supportsAllProjectsQueue,
    requestedProjectUnavailable,
  }
}

const TERMINAL_WP_STATUSES: ReadonlySet<WorkPackageStatus> = new Set(['ACCEPTED', 'CANCELLED'])
const NON_OVERDUE_WP_STATUSES: ReadonlySet<WorkPackageStatus> = new Set([
  'ACCEPTED',
  'CANCELLED',
  'DRAFT',
])

function formatAppDateKey(ms: number): string {
  const formatter = new Intl.DateTimeFormat('en-CA', {
    timeZone: APP_TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
  return formatter.format(new Date(ms))
}

/** Returns true when a work package's planned window overlaps today in Asia/Kolkata. */
export function isScheduledToday(
  plannedStartAt: string,
  plannedEndAt: string,
  nowMs: number = Date.now(),
): boolean {
  const startMs = new Date(plannedStartAt).getTime()
  const endMs = new Date(plannedEndAt).getTime()
  if (Number.isNaN(startMs) || Number.isNaN(endMs)) {
    return false
  }
  const todayKey = formatAppDateKey(nowMs)
  const dayStartIso = appDateBoundaryToUtcIso(todayKey, 'start', APP_TIMEZONE)
  const dayEndIso = appDateBoundaryToUtcIso(todayKey, 'end', APP_TIMEZONE)
  if (!dayStartIso || !dayEndIso) {
    return false
  }
  const dayStartMs = new Date(dayStartIso).getTime()
  const dayEndMs = new Date(dayEndIso).getTime()
  return startMs <= dayEndMs && endMs >= dayStartMs
}

/** Returns true when a non-terminal, non-draft work package has passed its planned end timestamp. */
export function isWorkPackageOverdue(
  wp: Pick<WorkPackageRead, 'status' | 'planned_end_at'>,
  nowMs: number = Date.now(),
): boolean {
  if (NON_OVERDUE_WP_STATUSES.has(wp.status)) {
    return false
  }
  const endMs = new Date(wp.planned_end_at).getTime()
  if (Number.isNaN(endMs)) {
    return false
  }
  return endMs < nowMs
}

/** Returns an honest elapsed waiting duration string from an ISO UTC timestamp. */
export function formatElapsedDuration(isoTimestamp: string, nowMs: number = Date.now()): string {
  const ts = new Date(isoTimestamp).getTime()
  if (Number.isNaN(ts)) {
    return ''
  }
  const diffMs = Math.max(0, nowMs - ts)
  const totalMinutes = Math.floor(diffMs / 60_000)
  if (totalMinutes < 60) {
    return totalMinutes <= 1 ? 'less than 1 min' : `${totalMinutes}m`
  }
  const totalHours = Math.floor(totalMinutes / 60)
  if (totalHours < 24) {
    const remMin = totalMinutes % 60
    return remMin > 0 ? `${totalHours}h ${remMin}m` : `${totalHours}h`
  }
  const days = Math.floor(totalHours / 24)
  const remHours = totalHours % 24
  return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`
}

/** Formats a TanStack Query `dataUpdatedAt` timestamp in Asia/Kolkata (`HH:mm:ss IST`). */
export function formatRefreshedTime(updatedAtMs: number): string | null {
  if (!updatedAtMs || updatedAtMs <= 0) {
    return null
  }
  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone: APP_TIMEZONE,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  })
  return `${formatter.format(new Date(updatedAtMs))} ${APP_TIMEZONE_LABEL}`
}

export type AttentionOwnershipKind = 'action' | 'blocked' | 'waiting' | 'completed'

export interface AttentionOwnershipMeta {
  kind: AttentionOwnershipKind
  label: string
  icon: IconName
}

/**
 * Classifies who currently owns the next step for a work package relative to the signed-in role.
 * Never grants authority; strictly communicates workflow responsibility clearly.
 */
export function getAttentionOwnership(
  wp: Pick<WorkPackageRead, 'status' | 'assigned_engineer_id'>,
  role: RoleCode,
): AttentionOwnershipMeta {
  if (wp.status === 'ACCEPTED') {
    return { kind: 'completed', label: 'Completed', icon: 'checkCircle' }
  }
  if (wp.status === 'CANCELLED') {
    return { kind: 'completed', label: 'Cancelled', icon: 'x' }
  }
  if (wp.status === 'BLOCKED') {
    return { kind: 'blocked', label: 'Blocked by prerequisite', icon: 'lock' }
  }

  switch (role) {
    case 'FIELD_ENGINEER':
      if (
        wp.status === 'REWORK_REQUIRED' ||
        wp.status === 'EVIDENCE_PENDING' ||
        wp.status === 'READY_TO_START' ||
        wp.status === 'IN_PROGRESS'
      ) {
        return { kind: 'action', label: 'Needs your action', icon: 'alertTriangle' }
      }
      if (wp.status === 'UNDER_INSPECTION') {
        return { kind: 'waiting', label: 'Waiting for Quality Inspector', icon: 'clock' }
      }
      return { kind: 'waiting', label: 'Waiting for scheduling', icon: 'clock' }

    case 'QUALITY_INSPECTOR':
      if (wp.status === 'UNDER_INSPECTION') {
        return { kind: 'action', label: 'Needs your review', icon: 'eye' }
      }
      if (wp.status === 'REWORK_REQUIRED') {
        return { kind: 'waiting', label: 'Waiting for resubmission', icon: 'clock' }
      }
      return { kind: 'waiting', label: 'Waiting for field completion', icon: 'clock' }

    case 'CONTRACTOR_SUPERVISOR':
      if (wp.status === 'REQUESTED' || wp.status === 'REWORK_REQUIRED') {
        return { kind: 'action', label: 'Needs your action', icon: 'alertTriangle' }
      }
      if (
        !wp.assigned_engineer_id &&
        (wp.status === 'RESERVED' || wp.status === 'READY_TO_START' || wp.status === 'IN_PROGRESS')
      ) {
        return { kind: 'action', label: 'Needs engineer assignment', icon: 'users' }
      }
      if (wp.status === 'UNDER_INSPECTION') {
        return { kind: 'waiting', label: 'Waiting for Quality Inspector', icon: 'clock' }
      }
      if (TERMINAL_WP_STATUSES.has(wp.status)) {
        return { kind: 'completed', label: 'Completed', icon: 'checkCircle' }
      }
      return { kind: 'waiting', label: 'In field execution', icon: 'activity' }

    case 'PROJECT_ADMINISTRATOR':
      if (wp.status === 'REQUESTED') {
        return { kind: 'waiting', label: 'Waiting for supervisor reservation', icon: 'clock' }
      }
      if (wp.status === 'REWORK_REQUIRED') {
        return { kind: 'waiting', label: 'Waiting for contractor rework', icon: 'clock' }
      }
      if (wp.status === 'UNDER_INSPECTION') {
        return { kind: 'waiting', label: 'Waiting for Quality Inspector', icon: 'clock' }
      }
      return { kind: 'waiting', label: 'In field execution', icon: 'activity' }

    case 'FINANCE_APPROVER':
      return { kind: 'waiting', label: 'Managed by project operations', icon: 'clock' }
  }
}

export function isActiveUnassignedPackage(
  wp: Pick<WorkPackageRead, 'status' | 'assigned_engineer_id'>,
): boolean {
  if (wp.assigned_engineer_id) {
    return false
  }
  return (
    wp.status === 'REQUESTED' ||
    wp.status === 'RESERVED' ||
    wp.status === 'BLOCKED' ||
    wp.status === 'READY_TO_START' ||
    wp.status === 'IN_PROGRESS' ||
    wp.status === 'EVIDENCE_PENDING' ||
    wp.status === 'REWORK_REQUIRED'
  )
}
