import { Link, useLocation } from 'react-router-dom'
import {
  formatZoneModeLabel,
  projectStatusVisual,
  roleLabelOrSystem,
} from '../../features/coordination/statusHelpers'
import type { ProjectDetailResponse } from '../../types/project'
import { Icon } from '../ui/Icon'
import { Badge } from '../ui/Primitives'

export type ProjectNavSection =
  | 'overview'
  | 'coordination'
  | 'zones'
  | 'team'
  | 'audit'

export interface ProjectSubNavProps {
  project: ProjectDetailResponse
  activeSection?: ProjectNavSection
  subtitle?: string
  compact?: boolean
}

function resolveActiveSection(pathname: string, projectId: string): ProjectNavSection {
  const base = `/projects/${projectId}`
  if (pathname.startsWith(`${base}/coordination`) || pathname.startsWith(`${base}/work-packages`)) {
    return 'coordination'
  }
  if (pathname.startsWith(`${base}/work-zones`) || pathname.startsWith(`${base}/spatial-analysis`)) {
    return 'zones'
  }
  if (
    pathname.startsWith(`${base}/contractors`) ||
    pathname.startsWith(`${base}/members`) ||
    pathname.startsWith(`${base}/activities`) ||
    pathname.startsWith(`${base}/checklists`)
  ) {
    return 'team'
  }
  if (pathname.startsWith(`${base}/audit`)) {
    return 'audit'
  }
  return 'overview'
}

export function ProjectSubNav({ project, activeSection, subtitle, compact = false }: ProjectSubNavProps) {
  const location = useLocation()
  const perms = new Set(project.my_permissions)
  const resolvedSection = activeSection ?? resolveActiveSection(location.pathname, project.id)

  const canWork = perms.has('work_package:read') || perms.has('reservation:read')
  const canZones = perms.has('work_zone:read')
  const canContractors = perms.has('contractor:read')
  const canMembers = perms.has('membership:read')
  const canAudit = perms.has('audit:read')

  const zonesDestination = `/projects/${project.id}/work-zones`
  const teamDestination = canContractors
    ? `/projects/${project.id}/contractors`
    : canMembers
      ? `/projects/${project.id}/members`
      : `/projects/${project.id}/activities`

  const tabs: Array<{
    key: ProjectNavSection
    label: string
    to: string
    visible: boolean
  }> = [
    {
      key: 'overview',
      label: 'Overview',
      to: `/projects/${project.id}`,
      visible: true,
    },
    {
      key: 'coordination',
      label: 'Work & Schedule',
      to: `/projects/${project.id}/coordination`,
      visible: canWork,
    },
    {
      key: 'zones',
      label: 'Zones & Analysis',
      to: zonesDestination,
      visible: canZones,
    },
    {
      key: 'team',
      label: 'Team & Standards',
      to: teamDestination,
      visible: perms.has('project:read') || canMembers || canContractors,
    },
    {
      key: 'audit',
      label: 'Audit',
      to: `/projects/${project.id}/audit`,
      visible: canAudit,
    },
  ]

  const isZonesSection = resolvedSection === 'zones'
  const isTeamSection = resolvedSection === 'team'
  const statusVisual = projectStatusVisual(project.status)
  const zoneModeLabel = formatZoneModeLabel(project.zone_mode)
  const isWorkZonesRoute = location.pathname.startsWith(`/projects/${project.id}/work-zones`)
  const isSpatialRoute = location.pathname.startsWith(`/projects/${project.id}/spatial-analysis`)
  const isContractorsRoute = location.pathname.startsWith(`/projects/${project.id}/contractors`)
  const isMembersRoute = location.pathname.startsWith(`/projects/${project.id}/members`)
  const isActivitiesRoute = location.pathname.startsWith(`/projects/${project.id}/activities`)
  const isChecklistsRoute = location.pathname.startsWith(`/projects/${project.id}/checklists`)

  return (
    <section
      aria-label="Project workspace navigation"
      className={
        compact
          ? 'mb-0 rounded-record border border-line-200 bg-drafting-0 px-3 py-2 sm:px-4'
          : 'mb-6 rounded-record border border-line-200 bg-drafting-0 px-4 py-3.5 sm:px-5'
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Link
            to="/projects"
            className="inline-flex min-h-[32px] items-center gap-1 rounded-control px-1.5 text-[12px] font-medium text-graphite-600 hover:bg-survey-50 hover:text-survey-blue-700"
          >
            <Icon name="chevronLeft" size={14} />
            <span>Projects</span>
          </Link>
          <span className="text-graphite-300" aria-hidden="true">
            /
          </span>
          <Link
            to={`/projects/${project.id}`}
            className="min-w-0 truncate text-[14px] font-semibold text-graphite-900 hover:text-survey-blue-700"
          >
            {project.name}
          </Link>
          {subtitle && (
            <span className="text-[12px] text-graphite-500">· {subtitle}</span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge className={`border ${statusVisual.classes}`}>
            {statusVisual.label}
          </Badge>
          {zoneModeLabel && (
            <Badge className="border border-line-300 bg-survey-50 text-graphite-700">
              {zoneModeLabel} zone mode
            </Badge>
          )}
          <Badge className="border border-line-200 bg-paper-100 text-graphite-700">
            {roleLabelOrSystem(project.my_role_code)}
          </Badge>
        </div>
      </div>

      <nav
        aria-label="Project sections"
        className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-line-200 pt-2.5"
      >
        {tabs
          .filter((tab) => tab.visible)
          .map((tab) => {
            const active = resolvedSection === tab.key
            return (
              <Link
                key={tab.key}
                to={tab.to}
                aria-current={active ? 'page' : undefined}
                className={`inline-flex min-h-11 shrink-0 items-center whitespace-nowrap rounded-control px-3 py-1.5 text-[13px] font-semibold transition-colors lg:min-h-[40px] ${
                  active
                    ? 'bg-survey-blue-700 text-drafting-0'
                    : 'text-graphite-700 hover:bg-survey-50 hover:text-graphite-900'
                }`}
              >
                {tab.label}
              </Link>
            )
          })}
      </nav>

      {isZonesSection && (
        <nav
          aria-label="Zones and spatial sub-views"
          className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-line-200 pt-2.5 text-[12px]"
        >
          {canZones && (
            <Link
              to={`/projects/${project.id}/work-zones`}
              aria-current={isWorkZonesRoute ? 'page' : undefined}
              className={`inline-flex min-h-11 items-center rounded-control border px-3 py-1 font-semibold transition-colors lg:min-h-[34px] ${
                isWorkZonesRoute
                  ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                  : 'border-line-200 bg-drafting-0 text-graphite-700 hover:bg-survey-50'
              }`}
            >
              Zone Registry &amp; Map
            </Link>
          )}
          {canZones && (
            <Link
              to={`/projects/${project.id}/spatial-analysis`}
              aria-current={isSpatialRoute ? 'page' : undefined}
              className={`inline-flex min-h-11 items-center rounded-control border px-3 py-1 font-semibold transition-colors lg:min-h-[34px] ${
                isSpatialRoute
                  ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                  : 'border-line-200 bg-drafting-0 text-graphite-700 hover:bg-survey-50'
              }`}
            >
              Spatial Analysis
            </Link>
          )}
        </nav>
      )}

      {isTeamSection && (
        <nav
          aria-label="Team and standards sub-views"
          className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-line-200 pt-2.5 text-[12px]"
        >
          {canContractors && (
            <Link
              to={`/projects/${project.id}/contractors`}
              aria-current={isContractorsRoute ? 'page' : undefined}
              className={`inline-flex min-h-11 items-center rounded-control border px-3 py-1 font-semibold transition-colors lg:min-h-[34px] ${
                isContractorsRoute
                  ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                  : 'border-line-200 bg-drafting-0 text-graphite-700 hover:bg-survey-50'
              }`}
            >
              Contractors
            </Link>
          )}
          {canMembers && (
            <Link
              to={`/projects/${project.id}/members`}
              aria-current={isMembersRoute ? 'page' : undefined}
              className={`inline-flex min-h-11 items-center rounded-control border px-3 py-1 font-semibold transition-colors lg:min-h-[34px] ${
                isMembersRoute
                  ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                  : 'border-line-200 bg-drafting-0 text-graphite-700 hover:bg-survey-50'
              }`}
            >
              Team Members
            </Link>
          )}
          <Link
            to={`/projects/${project.id}/activities`}
            aria-current={isActivitiesRoute ? 'page' : undefined}
            className={`inline-flex min-h-11 items-center rounded-control border px-3 py-1 font-semibold transition-colors lg:min-h-[34px] ${
              isActivitiesRoute
                ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                : 'border-line-200 bg-drafting-0 text-graphite-700 hover:bg-survey-50'
            }`}
          >
            Activity Rules
          </Link>
          <Link
            to={`/projects/${project.id}/checklists`}
            aria-current={isChecklistsRoute ? 'page' : undefined}
            className={`inline-flex min-h-11 items-center rounded-control border px-3 py-1 font-semibold transition-colors lg:min-h-[34px] ${
              isChecklistsRoute
                ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                : 'border-line-200 bg-drafting-0 text-graphite-700 hover:bg-survey-50'
              }`}
          >
            Evidence Checklists
          </Link>
        </nav>
      )}
    </section>
  )
}
