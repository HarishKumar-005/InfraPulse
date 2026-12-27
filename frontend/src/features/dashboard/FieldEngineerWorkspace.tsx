import { FieldConnection } from '../coordination/FieldConnection'
import { ConfirmAction } from '../../components/ui/ConfirmAction'
import { useMutation, useQueries, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Icon } from '../../components/ui/Icon'
import { Alert, Button } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { WorkPackageStatus } from '../../types/domain'
import type { ProjectSummary } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import { formatAppDateTime } from '../coordination/statusHelpers'
import {
  type ResolvedWorkspaceState,
  getAttentionOwnership,
  isScheduledToday,
  isWorkPackageOverdue,
} from './workspaceContext'
import {
  AttentionOwnershipBadge,
  type AttentionSummaryItem,
  AttentionSummaryStrip,
  QueueFilters,
  DueIndicatorBadge,
  WorkPackageStatusBadge,
  WorkspaceHeader,
  WorkZonePreviewDialog,
  type ZonePreviewTarget,
} from './WorkspaceShell'

type TaskFilter =
  | 'ALL'
  | 'NEEDS_ACTION'
  | 'REWORK_REQUIRED'
  | 'EVIDENCE_PENDING'
  | 'TODAY'
  | 'OVERDUE'
  | 'IN_PROGRESS'
  | 'READY'
  | 'BLOCKED'

interface EnrichedEngineerTask {
  wp: WorkPackageRead
  project: ProjectSummary
}

const PRIORITY_RANK: Record<WorkPackageStatus, number> = {
  REWORK_REQUIRED: 0,
  EVIDENCE_PENDING: 1,
  IN_PROGRESS: 2,
  READY_TO_START: 3,
  BLOCKED: 4,
  RESERVED: 5,
  REQUESTED: 6,
  UNDER_INSPECTION: 7,
  ACCEPTED: 8,
  DRAFT: 9,
  CANCELLED: 10,
}

export function FieldEngineerWorkspace({
  workspaceState,
  onSelectProjectContext,
  isPlatformAdmin,
}: {
  workspaceState: Extract<ResolvedWorkspaceState, { kind: 'PROJECT_WORKSPACE' }>
  onSelectProjectContext: (nextValue: string) => void
  isPlatformAdmin?: boolean
}) {
  const queryClient = useQueryClient()
  const location = useLocation()
  const returnState = useMemo(
    () => ({ returnTo: `${location.pathname}${location.search}`, returnLabel: 'Back to My Tasks' }),
    [location.pathname, location.search],
  )

  const [filter, setFilter] = useState<TaskFilter>('ALL')
  const [searchTerm, setSearchTerm] = useState('')
  const [pendingActionWpId, setPendingActionWpId] = useState<string | null>(null)
  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [zonePreview, setZonePreview] = useState<ZonePreviewTarget | null>(null)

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

  const tasks = useMemo<EnrichedEngineerTask[]>(() => {
    const merged: EnrichedEngineerTask[] = []
    projectsInScope.forEach((project, idx) => {
      const data = packageQueries[idx]?.data
      if (!data) {
        return
      }
      for (const wp of data.items) {
        merged.push({ wp, project })
      }
    })
    return merged.sort((a, b) => {
      const rankDiff = (PRIORITY_RANK[a.wp.status] ?? 99) - (PRIORITY_RANK[b.wp.status] ?? 99)
      if (rankDiff !== 0) {
        return rankDiff
      }
      return new Date(a.wp.planned_start_at).getTime() - new Date(b.wp.planned_start_at).getTime()
    })
  }, [projectsInScope, packageQueries])

  const reworkTasks = useMemo(
    () => tasks.filter(({ wp }) => wp.status === 'REWORK_REQUIRED'),
    [tasks],
  )

  const reworkDecisionQueries = useQueries({
    queries: reworkTasks.map(({ project, wp }) => ({
      queryKey: ['work-package-human-decisions', project.id, wp.id],
      queryFn: () => workPackageApi.getInspectionDecisions(project.id, wp.id),
      enabled: Boolean(project.id && wp.id),
      retry: false,
    })),
  })

  const reworkFeedbackByWpId = useMemo(() => {
    const map = new Map<
      string,
      {
        state: 'loading' | 'error' | 'loaded'
        summary?: string
        remarks?: string | null
        inspector?: string
        decidedAt?: string
        refetch?: () => void
      }
    >()
    reworkTasks.forEach(({ wp }, idx) => {
      const q = reworkDecisionQueries[idx]
      if (!q) return
      if (q.isPending) {
        map.set(wp.id, { state: 'loading' })
        return
      }
      if (q.isError) {
        map.set(wp.id, { state: 'error', refetch: () => void q.refetch() })
        return
      }
      const ordered = [...(q.data?.decisions ?? [])].sort(
        (a, b) => Date.parse(b.decided_at) - Date.parse(a.decided_at),
      )
      const latest =
        q.data?.latest_decision?.decision === 'REWORK_REQUIRED'
          ? q.data.latest_decision
          : ordered.find((d) => d.decision === 'REWORK_REQUIRED')
      if (!latest) {
        return
      }
      const reasonsText =
        latest.rework_reasons.length > 0 ? latest.rework_reasons.join('; ') : null
      const summary = reasonsText ?? latest.comments ?? 'Quality inspection requested corrections.'
      map.set(wp.id, {
        state: 'loaded',
        summary,
        remarks: reasonsText && latest.comments ? latest.comments : null,
        inspector: latest.inspector_name,
        decidedAt: latest.decided_at,
      })
    })
    return map
  }, [reworkTasks, reworkDecisionQueries])

  const counts = useMemo(() => {
    let rework = 0
    let evidenceNeeded = 0
    let inProgress = 0
    let ready = 0
    let blocked = 0
    let today = 0
    let overdue = 0
    for (const { wp } of tasks) {
      if (wp.status === 'REWORK_REQUIRED') rework += 1
      else if (wp.status === 'EVIDENCE_PENDING') evidenceNeeded += 1
      else if (wp.status === 'IN_PROGRESS') inProgress += 1
      else if (wp.status === 'READY_TO_START') ready += 1
      else if (wp.status === 'BLOCKED') blocked += 1
      if (
        wp.status !== 'ACCEPTED' &&
        wp.status !== 'CANCELLED' &&
        isScheduledToday(wp.planned_start_at, wp.planned_end_at)
      ) {
        today += 1
      }
      if (isWorkPackageOverdue(wp)) {
        overdue += 1
      }
    }
    return {
      rework,
      evidenceNeeded,
      needsAction: rework + evidenceNeeded,
      inProgress,
      ready,
      blocked,
      today,
      overdue,
    }
  }, [tasks])

  const filteredTasks = useMemo(() => {
    const query = searchTerm.trim().toLowerCase()
    return tasks.filter(({ wp, project }) => {
      if (filter === 'NEEDS_ACTION') {
        if (wp.status !== 'REWORK_REQUIRED' && wp.status !== 'EVIDENCE_PENDING') return false
      } else if (filter === 'REWORK_REQUIRED') {
        if (wp.status !== 'REWORK_REQUIRED') return false
      } else if (filter === 'EVIDENCE_PENDING') {
        if (wp.status !== 'EVIDENCE_PENDING') return false
      } else if (filter === 'TODAY') {
        if (
          wp.status === 'ACCEPTED' ||
          wp.status === 'CANCELLED' ||
          !isScheduledToday(wp.planned_start_at, wp.planned_end_at)
        ) {
          return false
        }
      } else if (filter === 'OVERDUE') {
        if (!isWorkPackageOverdue(wp)) return false
      } else if (filter === 'IN_PROGRESS') {
        if (wp.status !== 'IN_PROGRESS') return false
      } else if (filter === 'READY') {
        if (wp.status !== 'READY_TO_START') return false
      } else if (filter === 'BLOCKED') {
        if (wp.status !== 'BLOCKED') return false
      }
      if (!query) return true
      return (
        wp.title.toLowerCase().includes(query) ||
        wp.activity_name.toLowerCase().includes(query) ||
        wp.work_zone_name.toLowerCase().includes(query) ||
        (wp.zone_code ?? '').toLowerCase().includes(query) ||
        project.name.toLowerCase().includes(query)
      )
    })
  }, [tasks, filter, searchTerm])

  const transitionMutation = useMutation({
    mutationFn: async ({
      projectId,
      workPackageId,
      action,
    }: {
      projectId: string
      workPackageId: string
      action: 'start' | 'complete'
    }) => {
      if (action === 'start') {
        return workPackageApi.startWorkPackage(projectId, workPackageId)
      }
      return workPackageApi.submitWorkPackageForEvidence(projectId, workPackageId)
    },
    onMutate: (vars) => {
      setPendingActionWpId(vars.workPackageId)
      setActionNotice(null)
      setActionError(null)
    },
    onSuccess: (res, vars) => {
      const msg =
        vars.action === 'start'
          ? 'Work started. Execution is now in progress.'
          : 'Work marked completed. Upload required completion photos to submit for inspection.'
      setActionNotice(msg)
      void queryClient.invalidateQueries({ queryKey: ['work-packages', vars.projectId] })
      void queryClient.invalidateQueries({
        queryKey: ['work-package', vars.projectId, res.work_package_id],
      })
    },
    onError: (err, vars) => {
      const msg =
        err instanceof ApiError ? err.message : 'Unable to update task state. Please retry.'
      setActionError(msg)
      void queryClient.invalidateQueries({ queryKey: ['work-packages', vars.projectId] })
    },
    onSettled: () => {
      setPendingActionWpId(null)
    },
  })

  const attentionItems: AttentionSummaryItem[] = [
    ...(counts.rework > 0
      ? [
          {
            id: 'rework',
            label: 'Corrections required',
            count: counts.rework,
            tone: 'critical' as const,
            icon: 'alertTriangle' as const,
            helper: 'Returned from inspection',
            active: filter === 'REWORK_REQUIRED',
            onClick: () => setFilter((f) => (f === 'REWORK_REQUIRED' ? 'ALL' : 'REWORK_REQUIRED')),
          },
        ]
      : []),
    {
      id: 'evidence',
      label: 'Evidence needed',
      count: counts.evidenceNeeded,
      tone: counts.evidenceNeeded > 0 ? 'warning' : 'neutral',
      icon: 'clock',
      helper: counts.evidenceNeeded > 0 ? 'Ready for photo submission' : 'No pending uploads',
      active: filter === 'EVIDENCE_PENDING',
      onClick: () => setFilter((f) => (f === 'EVIDENCE_PENDING' ? 'ALL' : 'EVIDENCE_PENDING')),
    },
    {
      id: 'in-progress',
      label: 'In progress',
      count: counts.inProgress,
      tone: counts.inProgress > 0 ? 'info' : 'neutral',
      icon: 'activity',
      helper: 'Active execution',
      active: filter === 'IN_PROGRESS',
      onClick: () => setFilter((f) => (f === 'IN_PROGRESS' ? 'ALL' : 'IN_PROGRESS')),
    },
    {
      id: 'ready',
      label: 'Ready to start',
      count: counts.ready,
      tone: counts.ready > 0 ? 'info' : 'neutral',
      icon: 'checkCircle',
      helper: 'Cleared to begin work',
      active: filter === 'READY',
      onClick: () => setFilter((f) => (f === 'READY' ? 'ALL' : 'READY')),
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
    <section aria-label="My Tasks workspace" className="atlas-page flex flex-col gap-6">
      <FieldConnection />
      <WorkspaceHeader
        workspaceState={workspaceState}
        onSelectProjectContext={onSelectProjectContext}
        isPlatformAdmin={isPlatformAdmin}
        lastUpdatedAt={lastUpdatedAt}
        isRefreshing={isRefreshing}
        onRefresh={() => {
          packageQueries.forEach((q) => void q.refetch())
          reworkDecisionQueries.forEach((q) => void q.refetch())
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
        <div role="status" aria-label="Loading assigned tasks">
          <CardListSkeleton cards={3} />
        </div>
      )}

      {firstErrorQuery && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13.5px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Unable to load some assigned work packages.</p>
          <p className="mt-1">
            {firstErrorQuery.error instanceof ApiError
              ? firstErrorQuery.error.message
              : 'Network or server error while loading your task queue.'}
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

      {actionNotice && (
        <Alert
          role="status"
          className="rounded-record border border-survey-blue-700 bg-survey-blue-100 px-4 py-3 text-[13.5px] text-survey-blue-700"
        >
          {actionNotice}
        </Alert>
      )}

      {actionError && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 px-4 py-3 text-[13.5px] text-hazard-crimson-700"
        >
          {actionError}
        </Alert>
      )}

      <section aria-labelledby="fe-tasks-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 id="fe-tasks-heading" className="text-[17px] font-semibold text-graphite-900">
              My Assigned Work
            </h2>
            <p className="text-[13px] text-graphite-700">
              Work packages assigned to you, ordered by what needs action first.
            </p>
          </div>

          <div className="w-full sm:w-72">
            <SearchField
              label="Filter assigned tasks"
              placeholder="Search task, activity, zone..."
              value={searchTerm}
              onChange={setSearchTerm}
              clearLabel="Clear task search"
            />
          </div>
        </div>

        <QueueFilters<TaskFilter> label="Task status filters" filter={filter} onSelect={setFilter}
          items={[
              { id: 'ALL', label: `All (${tasks.length})` },
              { id: 'NEEDS_ACTION', label: `Needs action (${counts.needsAction})` },
              ...(counts.today > 0 || filter === 'TODAY'
                ? [{ id: 'TODAY' as const, label: `Scheduled today (${counts.today})` }]
                : []),
              ...(counts.overdue > 0 || filter === 'OVERDUE'
                ? [{ id: 'OVERDUE' as const, label: `Past planned end (${counts.overdue})` }]
                : []),
              { id: 'EVIDENCE_PENDING', label: 'Evidence needed (' + counts.evidenceNeeded + ')' },
              { id: 'REWORK_REQUIRED', label: 'Corrections (' + counts.rework + ')' },
              { id: 'IN_PROGRESS', label: `In progress (${counts.inProgress})` },
              { id: 'READY', label: `Ready to start (${counts.ready})` },
              ...(counts.blocked > 0 || filter === 'BLOCKED'
                ? [{ id: 'BLOCKED' as const, label: `Blocked (${counts.blocked})` }]
                : []),
            ]} />

        {!isLoading && !firstErrorQuery && filteredTasks.length === 0 && (
          <div className="rounded-record border border-line-300 bg-drafting-0 p-6 text-center">
            <p className="text-[15px] font-semibold text-graphite-900">
              {tasks.length === 0
                ? 'No work packages assigned to you yet'
                : 'No tasks match your active filter'}
            </p>
            <p className="mt-1 text-[13px] text-graphite-700">
              {tasks.length === 0
                ? 'Assigned tasks appear here once your Contractor Supervisor allocates you to an activity.'
                : 'Clear or switch your task filter to review all assigned work.'}
            </p>
            {tasks.length > 0 && (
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
                Show all tasks
              </Button>
            )}
          </div>
        )}

        {filteredTasks.length > 0 && (
          <ul className="divide-y divide-line-200 overflow-hidden rounded-record border border-line-300 bg-drafting-0">
            {filteredTasks.map(({ wp, project }) => {
              const canMutateProject = project.status === 'ACTIVE'
              const isBusy = pendingActionWpId === wp.id && transitionMutation.isPending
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
                        to={`/projects/${project.id}/work-packages/${wp.id}${
                          wp.status === 'EVIDENCE_PENDING' || wp.status === 'REWORK_REQUIRED'
                            ? '?tab=evidence'
                            : wp.status === 'BLOCKED'
                              ? '?tab=planning'
                              : ''
                        }`}
                        state={returnState}
                        className="text-[15px] font-semibold text-graphite-900 hover:text-survey-blue-700 hover:underline"
                      >
                        {wp.title}
                      </Link>
                      <WorkPackageStatusBadge status={wp.status} />
                      <AttentionOwnershipBadge ownership={getAttentionOwnership(wp, 'FIELD_ENGINEER')} />
                      <DueIndicatorBadge
                        overdue={isWorkPackageOverdue(wp)}
                        today={
                          wp.status !== 'ACCEPTED' &&
                          wp.status !== 'CANCELLED' &&
                          isScheduledToday(wp.planned_start_at, wp.planned_end_at)
                        }
                      />
                    </div>

                    <p className="text-[13px] text-graphite-700">
                      {wp.activity_name} · {zoneDisplay}
                      {isMultiProject ? ` · ${project.name}` : ''}
                    </p>

                    <p className="text-[12.5px] text-graphite-600 tabular-nums-mono">
                      {formatAppDateTime(wp.planned_start_at)} → {formatAppDateTime(wp.planned_end_at)}
                    </p>

                    {wp.status === 'REWORK_REQUIRED' && (() => {
                      const feedback = reworkFeedbackByWpId.get(wp.id)
                      if (feedback?.state === 'loading') {
                        return (
                          <p role="status" className="text-[12.5px] text-graphite-700">
                            Loading latest inspector correction reason...
                          </p>
                        )
                      }
                      if (feedback?.state === 'error') {
                        return (
                          <div role="alert" className="flex flex-wrap items-center gap-2 rounded-control border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-2.5 py-1.5 text-[12.5px] text-hazard-crimson-700">
                            <span>Unable to load latest correction reason.</span>
                            <Button type="button" size="compact" variant="danger-outline" onClick={feedback.refetch}>
                              Retry reason
                            </Button>
                          </div>
                        )
                      }
                      if (!feedback || feedback.state !== 'loaded') {
                        return (
                          <p className="text-[12.5px] font-medium text-hazard-crimson-700">
                            Quality inspection requested corrections. Review findings and submit updated evidence.
                          </p>
                        )
                      }
                      return (
                        <div className="rounded-control border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-2.5 py-1.5 text-[12.5px] text-graphite-900">
                          <p className="font-medium text-hazard-crimson-700">
                            Inspector correction ({feedback.inspector}
                            {feedback.decidedAt ? ` · ${formatAppDateTime(feedback.decidedAt)}` : ''}):{' '}
                            {feedback.summary}
                          </p>
                          {feedback.remarks && (
                            <p className="mt-0.5 text-[12px] text-graphite-800">
                              Remarks: {feedback.remarks}
                            </p>
                          )}
                        </div>
                      )
                    })()}
                    {wp.status === 'EVIDENCE_PENDING' && (
                      <p className="text-[12.5px] font-medium text-fault-rust-700">
                        Execution completed. Upload required completion photos to submit for inspection.
                      </p>
                    )}
                    {wp.status === 'BLOCKED' && (
                      <p className="text-[12.5px] font-medium text-hazard-crimson-700">
                        Waiting on a mandatory prerequisite work package to be accepted before start.
                      </p>
                    )}
                  </div>

                  <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:shrink-0">
                    {wp.status === 'REWORK_REQUIRED' && (
                      <Link
                        to={`/projects/${project.id}/work-packages/${wp.id}?tab=evidence`}
                        state={returnState}
                        className="ui-button ui-button--danger min-h-12 w-full sm:min-h-11 sm:w-auto"
                      >
                        Review Corrections
                      </Link>
                    )}

                    {wp.status === 'EVIDENCE_PENDING' && (
                      <Link
                        to={`/projects/${project.id}/work-packages/${wp.id}?tab=evidence`}
                        state={returnState}
                        className="ui-button ui-button--primary min-h-12 w-full sm:min-h-11 sm:w-auto"
                      >
                        Upload Evidence
                      </Link>
                    )}

                    {wp.status === 'READY_TO_START' &&
                      (canMutateProject ? (
                        <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
                          <Button
                            type="button"
                            variant="primary"
                            disabled={isBusy}
                            onClick={() =>
                              transitionMutation.mutate({
                                projectId: project.id,
                                workPackageId: wp.id,
                                action: 'start',
                              })
                            }
                            className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                          >
                            {isBusy ? 'Starting...' : 'Start Work'}
                          </Button>
                          <Link
                            to={`/projects/${project.id}/work-packages/${wp.id}?tab=overview`}
                            state={returnState}
                            className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                          >
                            Open
                          </Link>
                        </div>
                      ) : (
                        <Link
                          to={`/projects/${project.id}/work-packages/${wp.id}?tab=overview`}
                          state={returnState}
                          className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                        >
                          Open
                        </Link>
                      ))}

                    {wp.status === 'IN_PROGRESS' &&
                      (canMutateProject ? (
                        <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
                          <ConfirmAction record={wp.title}
                            type="button"
                            variant="primary"
                            disabled={isBusy}
                            onConfirm={() =>
                              transitionMutation.mutate({
                                projectId: project.id,
                                workPackageId: wp.id,
                                action: 'complete',
                              })
                            }
                            className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                          >
                            {isBusy ? 'Submitting...' : 'Mark Work Completed'}
                          </ConfirmAction>
                          <Link
                            to={`/projects/${project.id}/work-packages/${wp.id}?tab=overview`}
                            state={returnState}
                            className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                          >
                            Open
                          </Link>
                        </div>
                      ) : (
                        <Link
                          to={`/projects/${project.id}/work-packages/${wp.id}?tab=overview`}
                          state={returnState}
                          className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                        >
                          Open
                        </Link>
                      ))}

                    {wp.status === 'BLOCKED' && (
                      <Link
                        to={`/projects/${project.id}/work-packages/${wp.id}?tab=planning`}
                        state={returnState}
                        className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                      >
                        View Blocker
                      </Link>
                    )}

                    {wp.status !== 'REWORK_REQUIRED' &&
                      wp.status !== 'EVIDENCE_PENDING' &&
                      wp.status !== 'READY_TO_START' &&
                      wp.status !== 'IN_PROGRESS' &&
                      wp.status !== 'BLOCKED' && (
                        <Link
                          to={`/projects/${project.id}/work-packages/${wp.id}${
                            wp.status === 'ACCEPTED' ? '?tab=history' : '?tab=overview'
                          }`}
                          state={returnState}
                          className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                        >
                          Open
                        </Link>
                      )}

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

      {!isLoading && !firstErrorQuery && (
        <AttentionSummaryStrip heading="Needs your attention" items={attentionItems} />
      )}

      <WorkZonePreviewDialog target={zonePreview} onClose={() => setZonePreview(null)} />
    </section>
  )
}
