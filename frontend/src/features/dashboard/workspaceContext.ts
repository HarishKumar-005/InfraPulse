import type { IconName } from '../../components/ui/Icon'
import type { RoleCode } from '../../types/domain'
import type { ProjectSummary } from '../../types/project'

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
    (singleSharedRole === 'FIELD_ENGINEER' || singleSharedRole === 'QUALITY_INSPECTOR') &&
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
