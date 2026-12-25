import { AcceptanceMeter } from '../../components/ui/AcceptanceMeter'
import { membershipApi } from '../../services/membershipApi'
import { useQueries, useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Icon, type IconName } from '../../components/ui/Icon'
import { Alert, Badge, Button } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import { computeCompatibilityPairSummary } from '../activities/compatibilityUtils'
import {
  computeProjectOverviewMetrics,
  formatAppDateTime,
} from '../coordination/statusHelpers'
import {
  type AttentionOwnershipMeta,
  type ResolvedWorkspaceState,
  isWorkPackageOverdue,
} from './workspaceContext'
import {
  AttentionOwnershipBadge,
  type AttentionSummaryItem,
  AttentionSummaryStrip,
  DueIndicatorBadge,
  type SemanticTone,
  WorkPackageStatusBadge,
  WorkspaceHeader,
} from './WorkspaceShell'

interface ExceptionItem {
  id: string
  tone: SemanticTone
  icon: IconName
  title: string
  detail: string
  actionLabel: string
  to: string
  statusBadge?: React.ReactNode
  ownership?: AttentionOwnershipMeta
  overdue?: boolean
  returnState?: { returnTo: string; returnLabel: string }
}

export function ProjectAdministratorWorkspace({
  workspaceState,
  onSelectProjectContext,
  isPlatformAdmin,
}: {
  workspaceState: Extract<ResolvedWorkspaceState, { kind: 'PROJECT_WORKSPACE' }>
  onSelectProjectContext: (nextValue: string) => void
  isPlatformAdmin?: boolean
}) {
  const projectSummary = workspaceState.activeProject
  const projectId = projectSummary.id
  const location = useLocation()
  const currentReturnTo = `${location.pathname}${location.search}`

  const projectDetailQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: Boolean(projectId),
  })

  const workPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, ''],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled: Boolean(projectId),
  })

  const zonesQuery = useQuery({
    queryKey: ['work-zones', projectId, ''],
    queryFn: () => workZoneApi.list(projectId),
    enabled: Boolean(projectId),
  })

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId],
    queryFn: () => activityApi.listActivities(projectId),
    enabled: Boolean(projectId),
  })

  const compatibilityQuery = useQuery({
    queryKey: ['activity-compatibility', projectId],
    queryFn: () => activityApi.listCompatibilityRules(projectId),
    enabled: Boolean(projectId),
  })

  const activeActivities = useMemo(
    () => (activitiesQuery.data?.items ?? []).filter((a) => a.is_active),
    [activitiesQuery.data?.items],
  )

  const checklistConfigQueries = useQueries({
    queries: activeActivities.map((act) => ({
      queryKey: ['activity-checklist-config', projectId, act.id, false],
      queryFn: () => workPackageApi.getActivityChecklistConfig(projectId, act.id, false),
      enabled: Boolean(projectId && act.id),
      retry: false,
    })),
  })

  const workPackages = useMemo(
    () => workPackagesQuery.data?.items ?? [],
    [workPackagesQuery.data],
  )
  const zones = useMemo(() => zonesQuery.data?.features ?? [], [zonesQuery.data])

  const ruleSummary = useMemo(() => {
    if (!activitiesQuery.data || !compatibilityQuery.data) {
      return null
    }
    return computeCompatibilityPairSummary(
      activitiesQuery.data.items,
      compatibilityQuery.data.items,
    )
  }, [activitiesQuery.data, compatibilityQuery.data])

  const metrics = useMemo(() => computeProjectOverviewMetrics(workPackages), [workPackages])
  const zoneReadiness = useMemo(() => {
    let active = 0
    let draft = 0
    let suspended = 0
    let conflicts = 0
    for (const z of zones) {
      if (z.properties.status === 'ACTIVE') active += 1
      else if (z.properties.status === 'DRAFT') draft += 1
      else if (z.properties.status === 'SUSPENDED') suspended += 1
      if (z.properties.conflict_status === 'CONFLICT_DETECTED') conflicts += 1
    }
    return { active, draft, suspended, conflicts }
  }, [zones])
  const overduePackages = useMemo(
    () => workPackages.filter((wp) => isWorkPackageOverdue(wp)),
    [workPackages],
  )

  const staffing = useQuery({
    queryKey: ['project-memberships', projectId, 'coverage'],
    enabled: Boolean(projectDetailQuery.data?.my_permissions.includes('membership:read')),
    queryFn: async () => {
      const page = await membershipApi.list(projectId, { limit: 100 })
      if (page.items.length < page.total) return null
      const active = page.items.filter(m => m.is_active && m.user_is_active)
      const staffed = new Set(active.filter(m => m.contractor_id && m.contractor_status === 'ACTIVE'
        && m.role_code === 'CONTRACTOR_SUPERVISOR'
        && active.some(e => e.contractor_id === m.contractor_id && e.role_code === 'FIELD_ENGINEER'))
        .map(m => m.contractor_id))
      return { count: staffed.size, inspector: active.some(m => m.role_code === 'QUALITY_INSPECTOR') }
    },
  })

  const setupSteps = useMemo(() => {
    const projectDetail = projectDetailQuery.data
    if (!projectDetail) return []

    const activeContractors = projectDetail.active_contractor_count
    const staffed = Boolean(activeContractors && staffing.data?.inspector && staffing.data.count === activeContractors)
    const activeZonesCount = zones.filter((z) => z.properties.status === 'ACTIVE').length

    const checklistLoadedCount = checklistConfigQueries.filter((q) => q.isSuccess && q.data).length
    const checklistConfiguredActivities = checklistConfigQueries.filter(
      (q) => q.data?.effective_items.some((req) => req.is_active && req.is_required),
    ).length
    const checklistsDone =
      activeActivities.length > 0 &&
      checklistLoadedCount === activeActivities.length &&
      checklistConfiguredActivities === activeActivities.length

    return [
      {
        id: 'contractors',
        step: 1,
        label: 'Register Contractors',
        detail:
          activeContractors > 0
            ? `${activeContractors} active contractor${activeContractors === 1 ? '' : 's'} linked`
            : 'Add at least one contractor organisation before assigning supervisors or field engineers.',
        to: `/projects/${projectId}/contractors`,
        ctaLabel: activeContractors > 0 ? 'Manage Contractors' : 'Register Contractors',
        done: activeContractors > 0,
      },
      {
        id: 'members',
        step: 2,
        label: 'Assign Team Members',
        detail: !staffing.data ? 'Coverage unknown · review active team members'
          : staffing.data.count + ' of ' + activeContractors + ' contractors have a supervisor and engineer · ' +
            (staffing.data.inspector ? 'Inspector assigned' : 'Inspector needed'),
        to: `/projects/${projectId}/members`,
        ctaLabel: staffed ? 'Manage Team Members' : 'Assign Team Members',
        done: staffed,
      },
      {
        id: 'activities',
        step: 3,
        label: 'Configure Activity Rules',
        detail:
          ruleSummary === null
            ? 'Review symmetric compatibility rules for project activities.'
            : ruleSummary.totalUnconfigured === 0
              ? `All ${ruleSummary.totalPairs} compatibility pairs configured`
              : `${ruleSummary.totalUnconfigured} compatibility pair${ruleSummary.totalUnconfigured === 1 ? '' : 's'} unconfigured (${ruleSummary.crossUnconfigured} cross-activity, ${ruleSummary.selfUnconfigured} same-activity).`,
        to: `/projects/${projectId}/activities`,
        ctaLabel: ruleSummary?.totalUnconfigured === 0 ? 'Review Activity Rules' : 'Configure Activity Rules',
        done: ruleSummary !== null && ruleSummary.totalUnconfigured === 0,
      },
      {
        id: 'checklists',
        step: 4,
        label: 'Configure Evidence Checklists',
        detail: checklistsDone
          ? `Mandatory photo requirements active across ${activeActivities.length} activities`
          : 'Verify or customize mandatory photo requirements per activity before inspection.',
        to: `/projects/${projectId}/checklists`,
        ctaLabel: checklistsDone ? 'Review Checklists' : 'Configure Checklists',
        done: checklistsDone,
      },
      {
        id: 'zones',
        step: 5,
        label: 'Draw & Activate Work Zones',
        detail:
          activeZonesCount > 0
            ? `${activeZonesCount} active work zone${activeZonesCount === 1 ? '' : 's'} ready for scheduling`
            : 'Draw and activate at least one corridor polygon so work can be requested.',
        to: `/projects/${projectId}/work-zones`,
        ctaLabel: activeZonesCount > 0 ? 'Manage Work Zones' : 'Draw Work Zones',
        done: activeZonesCount > 0,
      },
    ]
  }, [
    projectDetailQuery.data,
    staffing.data,
    zones,
    checklistConfigQueries,
    activeActivities.length,
    projectId,
    ruleSummary,
  ])
  const completedSetupSteps = setupSteps.filter((s) => s.done).length
  const nextSetupStep = setupSteps.find((s) => !s.done) ?? null

  const attentionExceptions = useMemo<ExceptionItem[]>(() => {
    const items: ExceptionItem[] = []
    const returnState = { returnTo: currentReturnTo, returnLabel: 'Back to Project Overview' }

    if (ruleSummary && ruleSummary.totalUnconfigured > 0) {
      items.push({
        id: 'activity-rules-missing',
        tone: 'warning',
        icon: 'layers',
        title: `${ruleSummary.totalUnconfigured} activity compatibility ${
          ruleSummary.totalUnconfigured === 1 ? 'pair needs' : 'pairs need'
        } configuration`,
        detail: `${ruleSummary.crossUnconfigured} cross-activity and ${ruleSummary.selfUnconfigured} same-activity ${
          ruleSummary.totalUnconfigured === 1 ? 'pair lacks' : 'pairs lack'
        } a rule. Overlapping schedules for unconfigured pairs are automatically blocked until configured.`,
        actionLabel: 'Configure Activity Rules',
        to: `/projects/${projectId}/activities`,
        ownership: { kind: 'action', label: 'Needs your action', icon: 'alertTriangle' },
      })
    }

    for (const z of zones) {
      if (z.properties.conflict_status === 'CONFLICT_DETECTED') {
        items.push({
          id: `zone-conflict-${z.id}`,
          tone: 'critical',
          icon: 'mapPin',
          title: z.properties.name,
          detail: 'Work zone has an active reservation conflict marker requiring coordination review.',
          actionLabel: 'Focus Zone Conflict',
          to: `/projects/${projectId}/coordination?tab=reservations&zoneId=${encodeURIComponent(z.id)}`,
          ownership: { kind: 'action', label: 'Needs your action', icon: 'alertTriangle' },
        })
      }
    }

    for (const wp of workPackages) {
      const overdue = isWorkPackageOverdue(wp)
      if (wp.status === 'BLOCKED') {
        items.push({
          id: `blocked-${wp.id}`,
          tone: 'warning',
          icon: 'lock',
          title: wp.title,
          detail: `${wp.contractor_name} · ${wp.work_zone_name} · Waiting on mandatory prerequisite`,
          actionLabel: 'Resolve Dependency',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=planning`,
          statusBadge: <WorkPackageStatusBadge status={wp.status} />,
          ownership: { kind: 'blocked', label: 'Blocked by prerequisite', icon: 'lock' },
          overdue,
          returnState,
        })
      } else if (wp.status === 'REWORK_REQUIRED') {
        items.push({
          id: `rework-${wp.id}`,
          tone: 'critical',
          icon: 'alertTriangle',
          title: wp.title,
          detail: `${wp.contractor_name} · ${wp.work_zone_name} · Returned for rework by Quality Inspector`,
          actionLabel: 'Open Rework Package',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=overview`,
          statusBadge: <WorkPackageStatusBadge status={wp.status} />,
          ownership: { kind: 'waiting', label: 'Waiting for contractor rework', icon: 'clock' },
          overdue,
          returnState,
        })
      } else if (wp.status === 'REQUESTED') {
        items.push({
          id: `requested-${wp.id}`,
          tone: 'warning',
          icon: 'clock',
          title: wp.title,
          detail: `${wp.contractor_name} · ${wp.work_zone_name} · Unreserved request (${formatAppDateTime(wp.planned_start_at)})`,
          actionLabel: 'Review Schedule Request',
          to: `/projects/${projectId}/coordination?tab=packages&status=REQUESTED&zoneId=${encodeURIComponent(wp.work_zone_id)}`,
          statusBadge: <WorkPackageStatusBadge status={wp.status} />,
          ownership: { kind: 'waiting', label: 'Waiting for supervisor reservation', icon: 'clock' },
          overdue,
          returnState,
        })
      } else if (overdue) {
        items.push({
          id: `overdue-${wp.id}`,
          tone: 'warning',
          icon: 'clock',
          title: wp.title,
          detail: `${wp.contractor_name} · ${wp.work_zone_name} · Planned end ${formatAppDateTime(wp.planned_end_at)}`,
          actionLabel: wp.status === 'UNDER_INSPECTION' ? 'Check Inspection Status' : 'Open Overdue Package',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=${wp.status === 'UNDER_INSPECTION' ? 'inspection' : 'overview'}`,
          statusBadge: <WorkPackageStatusBadge status={wp.status} />,
          ownership:
            wp.status === 'UNDER_INSPECTION'
              ? { kind: 'waiting', label: 'Waiting for Quality Inspector', icon: 'clock' }
              : { kind: 'action', label: 'Overdue · Review progress', icon: 'alertTriangle' },
          overdue: true,
          returnState,
        })
      }
    }

    return items
  }, [workPackages, zones, ruleSummary, projectId, currentReturnTo])

  const metricsReady = !workPackagesQuery.isPending && !workPackagesQuery.isError
  const coordinationPath = `/projects/${projectId}/coordination`
  const summaryItems: AttentionSummaryItem[] = metricsReady
    ? [
        {
          id: 'pa-total',
          label: 'Work packages',
          count: workPackages.length,
          tone: 'info',
          icon: 'layers',
          helper: `${metrics.activeFieldWork} in active field work`,
          to: `${coordinationPath}?tab=packages`,
        },
        {
          id: 'pa-blocked',
          label: 'Blocked',
          count: metrics.blocked,
          tone: metrics.blocked > 0 ? 'warning' : 'neutral',
          icon: 'alertTriangle',
          helper: metrics.blocked > 0 ? 'Waiting on prerequisite or slot' : 'No blocked work',
          to: `${coordinationPath}?tab=packages&status=BLOCKED`,
        },
        {
          id: 'pa-inspect',
          label: 'Awaiting inspection',
          count: metrics.awaitingInspection,
          tone: metrics.awaitingInspection > 0 ? 'info' : 'neutral',
          icon: 'eye',
          helper: 'Submitted for Quality Inspector review',
          to: `${coordinationPath}?tab=packages&status=UNDER_INSPECTION`,
        },
        {
          id: 'pa-rework',
          label: 'Corrections required',
          count: metrics.reworkRequired,
          tone: metrics.reworkRequired > 0 ? 'critical' : 'neutral',
          icon: 'alertTriangle',
          helper: metrics.reworkRequired > 0 ? 'Returned for rework' : 'No active rework',
          to: `${coordinationPath}?tab=packages&status=REWORK_REQUIRED`,
        },
      ]
    : []

  const permissions = projectDetailQuery.data?.my_permissions ?? []
  const canReadCoordination =
    permissions.includes('work_package:read') || permissions.includes('reservation:read')
  const canReadWorkZones = permissions.includes('work_zone:read')
  const canReadContractors = permissions.includes('contractor:read')
  const canReadMemberships = permissions.includes('membership:read')
  const canReadAudit = permissions.includes('audit:read')

  const shortcuts: Array<{ to: string; label: string; icon: IconName }> = [
    ...(canReadCoordination
      ? [{ to: `/projects/${projectId}/coordination`, label: 'Work & Schedule', icon: 'sliders' as const }]
      : []),
    ...(canReadWorkZones
      ? [
          { to: `/projects/${projectId}/work-zones`, label: 'Zone Registry & Map', icon: 'map' as const },
          {
            to: `/projects/${projectId}/spatial-analysis`,
            label: 'Spatial Analysis',
            icon: 'search' as const,
          },
        ]
      : []),
    ...(canReadContractors
      ? [{ to: `/projects/${projectId}/contractors`, label: 'Contractors', icon: 'building' as const }]
      : []),
    ...(canReadMemberships
      ? [{ to: `/projects/${projectId}/members`, label: 'Team Members', icon: 'users' as const }]
      : []),
    { to: `/projects/${projectId}/activities`, label: 'Activity Rules', icon: 'layers' as const },
    { to: `/projects/${projectId}/checklists`, label: 'Evidence Checklists', icon: 'clipboardCheck' as const },
    ...(canReadAudit
      ? [{ to: `/projects/${projectId}/audit`, label: 'Audit Trail', icon: 'history' as const }]
      : []),
    { to: `/projects/${projectId}`, label: 'Overview & Settings', icon: 'dashboard' as const },
  ]

  const primaryError = workPackagesQuery.error ?? zonesQuery.error
  const shouldHighlightGuidedSetup =
    projectDetailQuery.isSuccess &&
    workPackagesQuery.isSuccess &&
    workPackages.length === 0 &&
    nextSetupStep !== null

  const headerPrimaryAction = shouldHighlightGuidedSetup && nextSetupStep ? (
    <Link
      to={nextSetupStep.to}
      className="ui-button ui-button--primary min-h-11 w-full sm:w-auto"
    >
      <Icon name="arrow" size={16} />
      <span>{nextSetupStep.ctaLabel}</span>
    </Link>
  ) : canReadCoordination ? (
    <Link
      to={`/projects/${projectId}/coordination`}
      className="ui-button ui-button--primary min-h-11 w-full sm:w-auto"
    >
      <Icon name="sliders" size={16} />
      <span>Open Work &amp; Schedule</span>
    </Link>
  ) : undefined

  return (
    <section
      aria-label="Project Overview workspace"
      className="atlas-page flex flex-col gap-6"
    >
      <WorkspaceHeader
        workspaceState={workspaceState}
        onSelectProjectContext={onSelectProjectContext}
        isPlatformAdmin={isPlatformAdmin}
        primaryAction={headerPrimaryAction}
        lastUpdatedAt={Math.max(workPackagesQuery.dataUpdatedAt, zonesQuery.dataUpdatedAt)}
        isRefreshing={
          workPackagesQuery.isFetching ||
          zonesQuery.isFetching ||
          activitiesQuery.isFetching ||
          compatibilityQuery.isFetching
        }
        onRefresh={() => {
          if (canReadMemberships) void staffing.refetch()
          void projectDetailQuery.refetch()
          void workPackagesQuery.refetch()
          void zonesQuery.refetch()
          void activitiesQuery.refetch()
          void compatibilityQuery.refetch()
        }}
      />

      {setupSteps.length > 0 && shouldHighlightGuidedSetup && (
        <section
          aria-labelledby="pa-setup-guide-heading"
          className="rounded-record border border-survey-blue-700/40 bg-drafting-0 p-5"
        >
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-200 pb-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-survey-blue-700">
                Project Setup Guide · {completedSetupSteps} of {setupSteps.length} complete
              </p>
              <h2 id="pa-setup-guide-heading" className="mt-0.5 text-[17px] font-semibold text-graphite-900">
                Prepare this project before scheduling work
              </h2>
              <p className="mt-0.5 text-[13px] text-graphite-700">
                Follow the operational sequence below: register contractors first, assign team
                members, verify compatibility rules and checklists, then activate work zones.
              </p>
            </div>
            {nextSetupStep && (
              <Link
                to={nextSetupStep.to}
                className="ui-button ui-button--primary ui-button--compact shrink-0"
              >
                Next: {nextSetupStep.ctaLabel}
              </Link>
            )}
          </div>

          <ol className="mt-3 divide-y divide-line-200">
            {setupSteps.map((step) => {
              const isNext = nextSetupStep?.id === step.id
              return (
                <li
                  key={step.id}
                  className="flex flex-col justify-between gap-2.5 py-2.5 first:pt-1 last:pb-0 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="tabular-nums-mono text-[12px] font-semibold text-graphite-600">
                        Step {step.step}
                      </span>
                      <span className="text-[14px] font-semibold text-graphite-900">
                        {step.label}
                      </span>
                      <Badge
                        className={`rounded-badge border px-1.5 py-0.5 text-xs font-semibold ${
                          step.done
                            ? 'border-line-300 bg-survey-50 text-graphite-700'
                            : isNext
                              ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                              : 'border-line-300 bg-paper-100 text-graphite-700'
                        }`}
                      >
                        {step.done ? 'Complete' : isNext ? 'Recommended next' : 'Pending'}
                      </Badge>
                    </div>
                    <p className="mt-0.5 text-[12.5px] text-graphite-700">{step.detail}</p>
                  </div>
                  <Link
                    to={step.to}
                    className={`ui-button ui-button--compact shrink-0 ${
                      isNext ? 'ui-button--primary' : 'ui-button--secondary'
                    }`}
                  >
                    {step.ctaLabel}
                  </Link>
                </li>
              )
            })}
          </ol>
        </section>
      )}

      {workPackagesQuery.isPending && (
        <div role="status" aria-label="Loading project operational health">
          <CardListSkeleton cards={3} />
        </div>
      )}

      {primaryError && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13.5px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Unable to load project operational status.</p>
          <p className="mt-1">
            {primaryError instanceof ApiError
              ? primaryError.message
              : 'Network or server error while loading project metrics.'}
          </p>
          <Button
            type="button"
            variant="danger-outline"
            size="compact"
            className="mt-3"
            onClick={() => {
              void workPackagesQuery.refetch()
              void zonesQuery.refetch()
            }}
          >
            Retry
          </Button>
        </Alert>
      )}

      <div className="shift-overview">
        <section aria-labelledby="pa-attention-heading" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 id="pa-attention-heading" className="text-[17px] font-semibold text-graphite-900">
                Needs Your Attention
              </h2>
              <p className="text-[13px] text-graphite-700">
                Project-level exceptions grouped by responsibility — unconfigured rules, zone conflicts, blocked prerequisites, overdue work, and open requests.
              </p>
            </div>
            {zonesQuery.data && (
              <p className="text-[12.5px] font-medium text-graphite-700">
                Open packages: {metrics.totalOpen} · Zones: {zones.length}
              </p>
            )}
          </div>

          {!workPackagesQuery.isPending && !primaryError && attentionExceptions.length === 0 && (
            <div className="rounded-record border border-line-300 bg-drafting-0 p-6">
              <p className="text-[15px] font-semibold text-graphite-900">
                No active project exceptions
              </p>
              <p className="mt-1 text-[13px] text-graphite-700">
                No packages are currently blocked, overdue, or in rework, and all active activity
                compatibility pairs are configured.
              </p>
            </div>
          )}

          {attentionExceptions.length > 0 && (
            <ul className="divide-y divide-line-200 overflow-hidden rounded-record border border-line-300 bg-drafting-0">
              {attentionExceptions.map((ex) => (
                <li
                  key={ex.id}
                  className="flex flex-col justify-between gap-3 p-4 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Icon
                        name={ex.icon}
                        size={16}
                        className={
                          ex.tone === 'critical' ? 'text-hazard-crimson-700' : 'text-fault-rust-700'
                        }
                      />
                      <span className="text-[14.5px] font-semibold text-graphite-900">{ex.title}</span>
                      {ex.statusBadge}
                      {ex.ownership && <AttentionOwnershipBadge ownership={ex.ownership} />}
                      {ex.overdue && <DueIndicatorBadge overdue />}
                    </div>
                    <p className="text-[13px] text-graphite-700">{ex.detail}</p>
                  </div>

                  <Link
                    to={ex.to}
                    state={ex.returnState}
                    className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto sm:shrink-0"
                  >
                    {ex.actionLabel}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        {metricsReady && (
          <>
            <AttentionSummaryStrip heading="Operational summary" items={summaryItems} />

            <section
              aria-label="Project completion progress"
              className="rounded-record border border-line-200 bg-drafting-0 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-[14px] font-semibold text-graphite-900">
                    Accepted work packages
                  </h2>
                  <p className="text-[12.5px] text-graphite-600">
                    {workPackages.length === 0
                      ? 'No work packages yet'
                      : metrics.activeDenominator === 0
                        ? `No active work packages (${metrics.cancelled} cancelled)`
                        : `${metrics.accepted} of ${metrics.activeDenominator} active work package${
                            metrics.activeDenominator === 1 ? '' : 's'
                          } accepted${
                            metrics.cancelled > 0
                              ? ` (excludes ${metrics.cancelled} cancelled)`
                              : ''
                          }`}
                  </p>
                </div>
                <span className="tabular-nums text-[15px] font-semibold text-survey-blue-700">
                  {metrics.activeDenominator > 0 ? `${metrics.completionPct}%` : '—'}
                </span>
              </div>
              <AcceptanceMeter percent={metrics.completionPct} total={metrics.activeDenominator} />
              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line-200 pt-2.5 text-[12.5px] text-graphite-700">
                {projectDetailQuery.data && (
                  <span>
                    Active contractors:{' '}
                    <strong className="font-semibold text-graphite-900">
                      {projectDetailQuery.data.active_contractor_count}
                    </strong>
                  </span>
                )}
                {zonesQuery.data && (
                  <Link
                    to={`/projects/${projectId}/work-zones`}
                    className="hover:text-survey-blue-700 hover:underline"
                  >
                    Zones:{' '}
                    <strong className="font-semibold text-graphite-900">
                      {zoneReadiness.active} active
                    </strong>
                    {zoneReadiness.draft > 0 ? ` · ${zoneReadiness.draft} draft` : ''}
                    {zoneReadiness.suspended > 0 ? ` · ${zoneReadiness.suspended} suspended` : ''}
                    {zoneReadiness.conflicts > 0 ? (
                      <span className="font-semibold text-hazard-crimson-700">
                        {' '}· {zoneReadiness.conflicts} conflict{zoneReadiness.conflicts === 1 ? '' : 's'}
                      </span>
                    ) : null}
                  </Link>
                )}
                {overduePackages.length > 0 && (
                  <Link
                    to={`${coordinationPath}?tab=packages&due=overdue`}
                    className="font-semibold text-hazard-crimson-700 hover:underline"
                  >
                    Past planned end: {overduePackages.length}
                  </Link>
                )}
              </div>
            </section>
          </>
        )}

        {setupSteps.length > 0 && !shouldHighlightGuidedSetup && completedSetupSteps < setupSteps.length && (
          <details className="rounded-record border border-line-200 bg-drafting-0 px-4 py-3 sm:px-5">
            <summary className="cursor-pointer text-[14px] font-semibold text-graphite-900 hover:text-survey-blue-700">
              Project Setup Guide · {completedSetupSteps} of {setupSteps.length} complete
            </summary>
            <ol className="mt-3 divide-y divide-line-200 border-t border-line-200 pt-2">
              {setupSteps.map((step) => {
                const isNext = nextSetupStep?.id === step.id
                return (
                  <li
                    key={step.id}
                    className="flex flex-col justify-between gap-2.5 py-2.5 last:pb-0 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="tabular-nums-mono text-[12px] font-semibold text-graphite-600">
                          Step {step.step}
                        </span>
                        <span className="text-[14px] font-semibold text-graphite-900">
                          {step.label}
                        </span>
                        <Badge
                          className={`rounded-badge border px-1.5 py-0.5 text-xs font-semibold ${
                            step.done
                              ? 'border-line-300 bg-survey-50 text-graphite-700'
                              : isNext
                                ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                                : 'border-line-300 bg-paper-100 text-graphite-700'
                          }`}
                        >
                          {step.done ? 'Complete' : isNext ? 'Recommended next' : 'Pending'}
                        </Badge>
                      </div>
                      <p className="mt-0.5 text-[12.5px] text-graphite-700">{step.detail}</p>
                    </div>
                    <Link
                      to={step.to}
                      className={`ui-button ui-button--compact shrink-0 ${
                        isNext ? 'ui-button--primary' : 'ui-button--secondary'
                      }`}
                    >
                      {step.ctaLabel}
                    </Link>
                  </li>
                )
              })}
            </ol>
          </details>
        )}
      </div>

      <nav aria-label="Project shortcuts" className="space-y-3">
        <h2 className="text-[17px] font-semibold text-graphite-900">Project Administration</h2>
        <div className="grid grid-cols-1 gap-2.5 sm:flex sm:flex-wrap">
          {shortcuts.map((sc) => (
            <Link
              key={sc.to}
              to={sc.to}
              className="ui-button ui-button--secondary min-h-11 w-full justify-start sm:w-auto sm:justify-center"
            >
              <Icon name={sc.icon} size={15} />
              <span>{sc.label}</span>
            </Link>
          ))}
        </div>
      </nav>
    </section>
  )
}
