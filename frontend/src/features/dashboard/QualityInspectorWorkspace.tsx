import { useQueries } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Icon } from '../../components/ui/Icon'
import { Alert, Button } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { ProjectSummary } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import { formatAppDateTime } from '../coordination/statusHelpers'
import {
  type ResolvedWorkspaceState,
  formatElapsedDuration,
  getAttentionOwnership,
  isWorkPackageOverdue,
} from './workspaceContext'
import {
  AttentionOwnershipBadge,
  type AttentionSummaryItem,
  AttentionSummaryStrip,
  DueIndicatorBadge,
  WorkPackageStatusBadge,
  WorkspaceHeader,
  WorkZonePreviewDialog,
  type ZonePreviewTarget,
} from './WorkspaceShell'

type InspectorFilter =
  | 'UNDER_INSPECTION'
  | 'OVERDUE_INSPECTION'
  | 'REWORK_REQUIRED'
  | 'ACCEPTED'
  | 'ALL'

interface EnrichedInspectionItem {
  wp: WorkPackageRead
  project: ProjectSummary
}

export function QualityInspectorWorkspace({
  workspaceState,
  onSelectProjectContext,
  isPlatformAdmin,
}: {
  workspaceState: Extract<ResolvedWorkspaceState, { kind: 'PROJECT_WORKSPACE' }>
  onSelectProjectContext: (nextValue: string) => void
  isPlatformAdmin?: boolean
}) {
  const [filter, setFilter] = useState<InspectorFilter>('UNDER_INSPECTION')
  const [searchTerm, setSearchTerm] = useState('')
  const [zonePreview, setZonePreview] = useState<ZonePreviewTarget | null>(null)
  const location = useLocation()
  const returnState = useMemo(
    () => ({
      returnTo: `${location.pathname}${location.search}`,
      returnLabel: 'Back to Pending Inspections',
    }),
    [location.pathname, location.search],
  )

  const projectsInScope = workspaceState.activeProjectsInScope

  const packageQueries = useQueries({
    queries: projectsInScope.map((project) => ({
      queryKey: ['work-packages', project.id, ''],
      queryFn: () => workPackageApi.listAllWorkPackages(project.id),
      enabled: Boolean(project.id),
    })),
  })

  const isLoading = packageQueries.some((q) => q.isPending)
  const firstErrorQuery = packageQueries.find((q) => q.isError) ?? null
  const hasAnySuccess = packageQueries.some((q) => q.isSuccess)

  const allPackages = useMemo<EnrichedInspectionItem[]>(() => {
    const merged: EnrichedInspectionItem[] = []
    projectsInScope.forEach((project, idx) => {
      const data = packageQueries[idx]?.data
      if (!data) {
        return
      }
      for (const wp of data.items) {
        merged.push({ wp, project })
      }
    })
    return merged
  }, [projectsInScope, packageQueries])

  const counts = useMemo(() => {
    let awaiting = 0
    let overdueAwaiting = 0
    let rework = 0
    let accepted = 0
    for (const { wp } of allPackages) {
      if (wp.status === 'UNDER_INSPECTION') {
        awaiting += 1
        if (isWorkPackageOverdue(wp)) overdueAwaiting += 1
      } else if (wp.status === 'REWORK_REQUIRED') {
        rework += 1
      } else if (wp.status === 'ACCEPTED') {
        accepted += 1
      }
    }
    return { awaiting, overdueAwaiting, rework, accepted }
  }, [allPackages])

  const filteredQueue = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    const items = allPackages.filter(({ wp, project }) => {
      if (filter === 'OVERDUE_INSPECTION') {
        if (wp.status !== 'UNDER_INSPECTION' || !isWorkPackageOverdue(wp)) return false
      } else if (filter !== 'ALL' && wp.status !== filter) {
        return false
      }
      if (!q) return true
      return (
        wp.title.toLowerCase().includes(q) ||
        wp.contractor_name.toLowerCase().includes(q) ||
        wp.activity_name.toLowerCase().includes(q) ||
        wp.work_zone_name.toLowerCase().includes(q) ||
        project.name.toLowerCase().includes(q)
      )
    })

    // Oldest submitted / updated pending inspections appear first so nothing is starved.
    return [...items].sort((a, b) => {
      if (a.wp.status === 'UNDER_INSPECTION' && b.wp.status !== 'UNDER_INSPECTION') return -1
      if (b.wp.status === 'UNDER_INSPECTION' && a.wp.status !== 'UNDER_INSPECTION') return 1
      return new Date(a.wp.updated_at).getTime() - new Date(b.wp.updated_at).getTime()
    })
  }, [allPackages, filter, searchTerm])

  const summaryItems: AttentionSummaryItem[] = [
    {
      id: 'awaiting',
      label: 'Awaiting inspection',
      count: counts.awaiting,
      tone: counts.awaiting > 0 ? 'info' : 'neutral',
      icon: 'eye',
      helper: counts.awaiting > 0 ? 'Oldest submissions listed first' : 'Queue clear',
      active: filter === 'UNDER_INSPECTION',
      onClick: () => setFilter('UNDER_INSPECTION'),
    },
    ...(counts.overdueAwaiting > 0
      ? [
          {
            id: 'overdue-awaiting',
            label: 'Past planned end',
            count: counts.overdueAwaiting,
            tone: 'warning' as const,
            icon: 'clock' as const,
            helper: 'Pending review past planned end',
            active: filter === 'OVERDUE_INSPECTION',
            onClick: () => setFilter('OVERDUE_INSPECTION'),
          },
        ]
      : []),
    {
      id: 'rework',
      label: 'Corrections required',
      count: counts.rework,
      tone: counts.rework > 0 ? 'critical' : 'neutral',
      icon: 'alertTriangle',
      helper: 'Awaiting contractor resubmission',
      active: filter === 'REWORK_REQUIRED',
      onClick: () => setFilter('REWORK_REQUIRED'),
    },
    {
      id: 'accepted',
      label: 'Accepted',
      count: counts.accepted,
      tone: counts.accepted > 0 ? 'success' : 'neutral',
      icon: 'checkCircle',
      helper: 'Signed off by Quality Inspection',
      active: filter === 'ACCEPTED',
      onClick: () => setFilter('ACCEPTED'),
    },
  ]

  const lastUpdatedAt = packageQueries.reduce(
    (max, q) => (q.dataUpdatedAt > max ? q.dataUpdatedAt : max),
    0,
  )
  const isRefreshing = packageQueries.some((q) => q.isFetching)

  const isMultiProject = workspaceState.scopeMode === 'ALL_SAME_ROLE'
  const showSingleProjectHubLink =
    workspaceState.scopeMode === 'SINGLE_PROJECT' && workspaceState.activeProject

  return (
    <section
      aria-label="Pending Inspections workspace"
      className="atlas-page flex flex-col gap-6"
    >
      <WorkspaceHeader
        workspaceState={workspaceState}
        onSelectProjectContext={onSelectProjectContext}
        isPlatformAdmin={isPlatformAdmin}
        lastUpdatedAt={lastUpdatedAt}
        isRefreshing={isRefreshing}
        onRefresh={() => {
          packageQueries.forEach((q) => void q.refetch())
        }}
        primaryAction={
          showSingleProjectHubLink ? (
            <Link
              to={`/projects/${workspaceState.activeProject.id}/coordination`}
              className="ui-button ui-button--secondary min-h-11"
            >
              <Icon name="sliders" size={16} />
              <span>Work &amp; Schedule</span>
            </Link>
          ) : undefined
        }
      />

      {isLoading && !hasAnySuccess && (
        <div role="status" aria-label="Loading pending inspections">
          <CardListSkeleton cards={3} />
        </div>
      )}

      {firstErrorQuery && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13.5px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Unable to load inspection queue.</p>
          <p className="mt-1">
            {firstErrorQuery.error instanceof ApiError
              ? firstErrorQuery.error.message
              : 'Network or server error while loading submitted work packages.'}
          </p>
          <Button
            type="button"
            variant="danger-outline"
            size="compact"
            className="mt-3"
            onClick={() => {
              packageQueries.forEach((q) => {
                if (q.isError) void q.refetch()
              })
            }}
          >
            Retry
          </Button>
        </Alert>
      )}

      {!isLoading && !firstErrorQuery && (
        <>
          <AttentionSummaryStrip heading="Inspection workload" items={summaryItems} />
          <div className="flex items-start gap-2 rounded-control border border-dashed border-advisory-indigo-700/60 bg-advisory-indigo-100/70 px-3.5 py-2.5 text-[12.5px] text-graphite-900">
            <Icon name="shield" size={15} className="mt-0.5 shrink-0 text-advisory-indigo-700" />
            <p>
              <span className="font-semibold text-advisory-indigo-700">AI ADVISORY — NON-BINDING:</span>{' '}
              Automated screening status and evidence photos are reviewed inside each inspection workspace.
              Only authorised Quality Inspectors record official acceptance or rework decisions.
            </p>
          </div>
        </>
      )}

      <section aria-labelledby="qi-queue-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 id="qi-queue-heading" className="text-[17px] font-semibold text-graphite-900">
              Inspection Queue
            </h2>
            <p className="text-[13px] text-graphite-700">
              Open a submission to review original evidence photographs and record an official
              human decision.
            </p>
          </div>

          <div className="w-full sm:w-72">
            <SearchField
              label="Filter inspection queue"
              placeholder="Search package, contractor, zone..."
              value={searchTerm}
              onChange={setSearchTerm}
              clearLabel="Clear inspection search"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-2" role="group" aria-label="Inspection queue filters">
          {(
            [
              { id: 'UNDER_INSPECTION', label: `Awaiting inspection (${counts.awaiting})` },
              ...(counts.overdueAwaiting > 0
                ? [{ id: 'OVERDUE_INSPECTION' as const, label: `Past planned end (${counts.overdueAwaiting})` }]
                : []),
              { id: 'REWORK_REQUIRED', label: `Corrections required (${counts.rework})` },
              { id: 'ACCEPTED', label: `Accepted (${counts.accepted})` },
              { id: 'ALL', label: `All packages (${allPackages.length})` },
            ] as const
          ).map((item) => {
            const active = filter === item.id
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={active}
                onClick={() => setFilter(item.id)}
                className={`min-h-11 rounded-control border px-3.5 text-[13px] font-semibold transition-colors ${
                  active
                    ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                    : 'border-line-300 bg-drafting-0 text-graphite-800 hover:bg-survey-50'
                }`}
              >
                {item.label}
              </button>
            )
          })}
        </div>

        {!isLoading && !firstErrorQuery && filteredQueue.length === 0 && (
          <div className="rounded-record border border-line-300 bg-drafting-0 p-6 text-center">
            <p className="text-[15px] font-semibold text-graphite-900">
              {filter === 'UNDER_INSPECTION'
                ? 'No packages currently awaiting inspection'
                : 'No packages match this filter'}
            </p>
            <p className="mt-1 text-[13px] text-graphite-700">
              {filter === 'UNDER_INSPECTION'
                ? 'Submitted work packages appear here as soon as Field Engineers complete their mandatory evidence checklists.'
                : 'Try switching filters or clearing your search query.'}
            </p>
            {filter !== 'ALL' && (
              <Button
                type="button"
                variant="secondary"
                size="compact"
                className="mt-3"
                onClick={() => {
                  setFilter('ALL')
                  setSearchTerm('')
                }}
              >
                View all project packages
              </Button>
            )}
          </div>
        )}

        {filteredQueue.length > 0 && (
          <ul className="divide-y divide-line-200 overflow-hidden rounded-record border border-line-300 bg-drafting-0">
            {filteredQueue.map(({ wp, project }) => {
              const zoneDisplay = wp.zone_code
                ? `[${wp.zone_code}] ${wp.work_zone_name}`
                : wp.work_zone_name
              return (
                <li
                  key={`${project.id}-${wp.id}`}
                  className="flex flex-col justify-between gap-4 p-4 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/projects/${project.id}/work-packages/${wp.id}?tab=inspection`}
                        state={returnState}
                        className="text-[15px] font-semibold text-graphite-900 hover:text-survey-blue-700 hover:underline"
                      >
                        {wp.title}
                      </Link>
                      <WorkPackageStatusBadge status={wp.status} />
                      <AttentionOwnershipBadge
                        ownership={getAttentionOwnership(wp, 'QUALITY_INSPECTOR')}
                      />
                      {wp.status === 'UNDER_INSPECTION' && isWorkPackageOverdue(wp) && (
                        <DueIndicatorBadge overdue />
                      )}
                    </div>

                    <p className="text-[13px] text-graphite-700">
                      {wp.activity_name} · {zoneDisplay} · {wp.contractor_name}
                      {isMultiProject ? ` · ${project.name}` : ''}
                    </p>

                    <p className="text-[12.5px] text-graphite-600 tabular-nums-mono">
                      Updated {formatAppDateTime(wp.updated_at)}
                      {wp.status === 'UNDER_INSPECTION' && formatElapsedDuration(wp.updated_at)
                        ? ` · Waiting ${formatElapsedDuration(wp.updated_at)}`
                        : ''}
                      {wp.assigned_engineer_name
                        ? ` · Engineer: ${wp.assigned_engineer_name}`
                        : ''}
                    </p>
                  </div>

                  <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row sm:items-center sm:shrink-0">
                    <Link
                      to={`/projects/${project.id}/work-packages/${wp.id}?tab=inspection`}
                      state={returnState}
                      className={`ui-button min-h-12 w-full sm:min-h-11 sm:w-auto ${
                        wp.status === 'UNDER_INSPECTION'
                          ? 'ui-button--primary'
                          : 'ui-button--secondary'
                      }`}
                    >
                      {wp.status === 'UNDER_INSPECTION' ? 'Review Inspection' : 'Open Evidence'}
                    </Link>
                    <Button
                      type="button"
                      variant="quiet"
                      onClick={() =>
                        setZonePreview({
                          projectId: project.id,
                          projectName: project.name,
                          workZoneId: wp.work_zone_id,
                          workZoneName: wp.work_zone_name,
                          zoneMode: wp.assigned_zone_mode,
                        })
                      }
                      aria-label={`View zone for ${wp.title}`}
                      className="min-h-11 w-full sm:w-auto"
                    >
                      <Icon name="mapPin" size={15} />
                      <span>View zone</span>
                    </Button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </section>

      <WorkZonePreviewDialog target={zonePreview} onClose={() => setZonePreview(null)} />
    </section>
  )
}
