import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Dialog } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { WorkPackageStatus, WorkZoneStatus } from '../../types/domain'
import type {
  ReservationRead,
  WorkPackageRead,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import { ConflictResultCard } from '../coordination/ConflictResultCard'
import {
  formatAppDateTime,
  reservationStatusVisual,
} from '../coordination/statusHelpers'
import {
  type AvailabilityPreviewContext,
  WorkRequestFormPanel,
} from '../coordination/WorkRequestFormPanel'
import {
  type ResolvedWorkspaceState,
  getAttentionOwnership,
  isActiveUnassignedPackage,
  isWorkPackageOverdue,
} from './workspaceContext'
import {
  AttentionOwnershipBadge,
  type AttentionSummaryItem,
  AttentionSummaryStrip,
  DueIndicatorBadge,
  WorkPackageStatusBadge,
  WorkspaceHeader,
} from './WorkspaceShell'

type SupervisorTab = 'packages' | 'reservations'
type SupervisorPkgFilter =
  | 'ALL'
  | 'REWORK'
  | 'UNASSIGNED'
  | 'NEEDS_COORDINATION'
  | 'OVERDUE'
  | 'ACTIVE'

const ATTENTION_PRIORITY: Record<WorkPackageStatus, number> = {
  REWORK_REQUIRED: 0,
  BLOCKED: 1,
  REQUESTED: 2,
  READY_TO_START: 3,
  IN_PROGRESS: 4,
  EVIDENCE_PENDING: 5,
  UNDER_INSPECTION: 6,
  RESERVED: 7,
  ACCEPTED: 8,
  DRAFT: 9,
  CANCELLED: 10,
}

export function ContractorSupervisorWorkspace({
  workspaceState,
  onSelectProjectContext,
  isPlatformAdmin,
}: {
  workspaceState: Extract<ResolvedWorkspaceState, { kind: 'PROJECT_WORKSPACE' }>
  onSelectProjectContext: (nextValue: string) => void
  isPlatformAdmin?: boolean
}) {
  const project = workspaceState.activeProject
  const projectId = project.id
  const isProjectActive = project.status === 'ACTIVE'
  const navigate = useNavigate()
  const location = useLocation()
  const currentReturnTo = `${location.pathname}${location.search}`
  const returnState = useMemo(
    () => ({ returnTo: currentReturnTo, returnLabel: 'Back to Schedule & Requests' }),
    [currentReturnTo],
  )
  const queryClient = useQueryClient()
  const requestDialogTitleId = useId()
  const requestDialogRef = useRef<HTMLDialogElement>(null)

  const [activeTab, setActiveTab] = useState<SupervisorTab>('packages')
  const [pkgFilter, setPkgFilter] = useState<SupervisorPkgFilter>('ALL')
  const [searchTerm, setSearchTerm] = useState('')
  const [requestDrawerOpen, setRequestDrawerOpen] = useState(false)
  const [latestPreview, setLatestPreview] = useState<AvailabilityPreviewContext | null>(null)
  const [latestSubmission, setLatestSubmission] =
    useState<WorkPackageSubmissionResponse | null>(null)

  const projectDetailQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: Boolean(projectId),
  })

  // Backend strictly scopes /work-packages by the supervisor's contractor membership.
  const workPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, ''],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled: Boolean(projectId),
  })

  const reservationsQuery = useQuery({
    queryKey: ['reservations', projectId, ''],
    queryFn: () => workPackageApi.listAllReservations(projectId),
    enabled: Boolean(projectId),
  })

  // Fetch zone/activity/engineer options only when Request Work drawer is opened.
  const zonesQuery = useQuery({
    queryKey: ['work-zones', projectId, ''],
    queryFn: () => workZoneApi.list(projectId),
    enabled: Boolean(projectId && isProjectActive && requestDrawerOpen),
  })

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId],
    queryFn: () => activityApi.listActivities(projectId),
    enabled: Boolean(projectId && isProjectActive && requestDrawerOpen),
  })

  const engineersQuery = useQuery({
    queryKey: ['assignable-engineers', projectId],
    queryFn: () => workPackageApi.listAssignableEngineers(projectId),
    enabled: Boolean(projectId && isProjectActive && requestDrawerOpen),
  })

  useEffect(() => {
    const dialog = requestDialogRef.current
    if (!dialog) return
    if (requestDrawerOpen) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal()
        else dialog.setAttribute('open', '')
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') dialog.close('')
      else dialog.removeAttribute('open')
    }
  }, [requestDrawerOpen])

  const contractorPackages = useMemo<WorkPackageRead[]>(
    () => workPackagesQuery.data?.items ?? [],
    [workPackagesQuery.data],
  )

  const packageById = useMemo(() => {
    const map = new Map<string, WorkPackageRead>()
    for (const wp of contractorPackages) {
      map.set(wp.id, wp)
    }
    return map
  }, [contractorPackages])

  // Strict contractor isolation: retain only reservations belonging to the supervisor's own contractor packages.
  const contractorReservations = useMemo<ReservationRead[]>(() => {
    const allRes = reservationsQuery.data?.items ?? []
    return allRes
      .filter((r) => packageById.has(r.work_package_id))
      .sort((a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime())
  }, [reservationsQuery.data, packageById])

  const sortedPackages = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    return [...contractorPackages]
      .filter((wp) => {
        if (pkgFilter === 'REWORK' && wp.status !== 'REWORK_REQUIRED') return false
        if (pkgFilter === 'UNASSIGNED' && !isActiveUnassignedPackage(wp)) return false
        if (
          pkgFilter === 'NEEDS_COORDINATION' &&
          wp.status !== 'BLOCKED' &&
          wp.status !== 'REQUESTED'
        ) {
          return false
        }
        if (pkgFilter === 'OVERDUE' && !isWorkPackageOverdue(wp)) return false
        if (
          pkgFilter === 'ACTIVE' &&
          wp.status !== 'READY_TO_START' &&
          wp.status !== 'RESERVED' &&
          wp.status !== 'IN_PROGRESS' &&
          wp.status !== 'EVIDENCE_PENDING' &&
          wp.status !== 'UNDER_INSPECTION'
        ) {
          return false
        }
        if (!q) return true
        return (
          wp.title.toLowerCase().includes(q) ||
          wp.activity_name.toLowerCase().includes(q) ||
          wp.work_zone_name.toLowerCase().includes(q) ||
          (wp.assigned_engineer_name ?? '').toLowerCase().includes(q)
        )
      })
      .sort((a, b) => {
        const diff = (ATTENTION_PRIORITY[a.status] ?? 99) - (ATTENTION_PRIORITY[b.status] ?? 99)
        if (diff !== 0) return diff
        return new Date(a.planned_start_at).getTime() - new Date(b.planned_start_at).getTime()
      })
  }, [contractorPackages, pkgFilter, searchTerm])

  const filteredReservations = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    return contractorReservations.filter((res) => {
      if (!q) return true
      const linked = packageById.get(res.work_package_id)
      return (
        (linked?.title ?? '').toLowerCase().includes(q) ||
        res.work_zone_name.toLowerCase().includes(q) ||
        res.activity_name.toLowerCase().includes(q)
      )
    })
  }, [contractorReservations, packageById, searchTerm])

  const metrics = useMemo(() => {
    let rework = 0
    let blockedOrRequested = 0
    let activeCount = 0
    let unassigned = 0
    let overdue = 0
    for (const wp of contractorPackages) {
      if (wp.status === 'REWORK_REQUIRED') rework += 1
      else if (wp.status === 'BLOCKED' || wp.status === 'REQUESTED') blockedOrRequested += 1
      if (
        wp.status === 'READY_TO_START' ||
        wp.status === 'RESERVED' ||
        wp.status === 'IN_PROGRESS' ||
        wp.status === 'EVIDENCE_PENDING' ||
        wp.status === 'UNDER_INSPECTION'
      ) {
        activeCount += 1
      }
      if (isActiveUnassignedPackage(wp)) unassigned += 1
      if (isWorkPackageOverdue(wp)) overdue += 1
    }
    const confirmedReservations = contractorReservations.filter(
      (r) => r.status === 'CONFIRMED',
    ).length
    return { rework, blockedOrRequested, activeCount, unassigned, overdue, confirmedReservations }
  }, [contractorPackages, contractorReservations])

  const [expanded, setExpanded] = useState(false)
  const supervisorAttentionItems = useMemo(() => {
    const items: Array<{
      id: string
      wp: WorkPackageRead
      reason: string
      ctaLabel: string
      to: string
      tone: 'critical' | 'warning'
    }> = []
    for (const wp of contractorPackages) {
      if (wp.status === 'REWORK_REQUIRED') {
        items.push({
          id: `sup-rework-${wp.id}`,
          wp,
          reason: 'Returned for corrections by Quality Inspector.',
          ctaLabel: 'Review Corrections',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=evidence`,
          tone: 'critical',
        })
      } else if (wp.status === 'REQUESTED') {
        items.push({
          id: `sup-req-${wp.id}`,
          wp,
          reason: 'No confirmed zone reservation yet — review slot availability.',
          ctaLabel: 'Review Request & Slot',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=planning`,
          tone: 'warning',
        })
      } else if (isActiveUnassignedPackage(wp)) {
        items.push({
          id: `sup-unassigned-${wp.id}`,
          wp,
          reason: 'No Field Engineer assigned to this active work package.',
          ctaLabel: 'Assign Field Engineer',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=planning`,
          tone: 'warning',
        })
      } else if (wp.status === 'BLOCKED') {
        items.push({
          id: `sup-blocked-${wp.id}`,
          wp,
          reason: 'Blocked waiting for a mandatory prerequisite to be accepted.',
          ctaLabel: 'Inspect Prerequisite',
          to: `/projects/${projectId}/work-packages/${wp.id}?tab=planning`,
          tone: 'warning',
        })
      }
    }
    return items
  }, [contractorPackages, projectId])

  const zones = zonesQuery.data?.features ?? []
  const activeZones = zones.filter((z) => z.properties.status === ('ACTIVE' as WorkZoneStatus))
  const activeActivities = (activitiesQuery.data?.items ?? []).filter((a) => a.is_active)
  const effectiveZoneMode = projectDetailQuery.data?.zone_mode ?? project.zone_mode ?? 'DYNAMIC'

  const summaryItems: AttentionSummaryItem[] = [
    metrics.rework > 0
      ? {
          id: 'cs-rework',
          label: 'Corrections required',
          count: metrics.rework,
          tone: 'critical',
          icon: 'alertTriangle',
          helper: 'Rework needed on contractor work',
          active: activeTab === 'packages' && pkgFilter === 'REWORK',
          onClick: () => {
            const switchingTab = activeTab !== 'packages'
            setActiveTab('packages')
            setPkgFilter((prev) => (!switchingTab && prev === 'REWORK' ? 'ALL' : 'REWORK'))
          },
        }
      : {
          id: 'cs-unassigned',
          label: 'Unassigned field work',
          count: metrics.unassigned,
          tone: metrics.unassigned > 0 ? 'warning' : 'neutral',
          icon: 'users',
          helper: metrics.unassigned > 0 ? 'Assign an engineer to proceed' : 'All active work assigned',
          active: activeTab === 'packages' && pkgFilter === 'UNASSIGNED',
          onClick: () => {
            const switchingTab = activeTab !== 'packages'
            setActiveTab('packages')
            setPkgFilter((prev) => (!switchingTab && prev === 'UNASSIGNED' ? 'ALL' : 'UNASSIGNED'))
          },
        },
    {
      id: 'cs-blocked-req',
      label: 'Needs coordination',
      count: metrics.blockedOrRequested,
      tone: metrics.blockedOrRequested > 0 ? 'warning' : 'neutral',
      icon: 'clock',
      helper: 'Blocked or pending request slot',
      active: activeTab === 'packages' && pkgFilter === 'NEEDS_COORDINATION',
      onClick: () => {
        const switchingTab = activeTab !== 'packages'
        setActiveTab('packages')
        setPkgFilter((prev) =>
          !switchingTab && prev === 'NEEDS_COORDINATION' ? 'ALL' : 'NEEDS_COORDINATION',
        )
      },
    },
    {
      id: 'cs-reservations',
      label: 'Confirmed reservations',
      count: metrics.confirmedReservations,
      tone: metrics.confirmedReservations > 0 ? 'info' : 'neutral',
      icon: 'layers',
      helper: 'Reserved zone time windows',
      active: activeTab === 'reservations',
      onClick: () => setActiveTab('reservations'),
    },
    {
      id: 'cs-active',
      label: 'Active contractor work',
      count: metrics.activeCount,
      tone: metrics.activeCount > 0 ? 'info' : 'neutral',
      icon: 'activity',
      helper: 'Ready, in progress, or under review',
      active: activeTab === 'packages' && pkgFilter === 'ACTIVE',
      onClick: () => {
        const switchingTab = activeTab !== 'packages'
        setActiveTab('packages')
        setPkgFilter((prev) => (!switchingTab && prev === 'ACTIVE' ? 'ALL' : 'ACTIVE'))
      },
    },
  ]

  const isLoading = workPackagesQuery.isPending || reservationsQuery.isPending
  const loadError = workPackagesQuery.error ?? reservationsQuery.error

  function handleRequestSubmitted(result: WorkPackageSubmissionResponse) {
    setLatestPreview(null)
    setLatestSubmission(result)
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['reservations', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
  }

  return (
    <section
      aria-label="Schedule and Requests workspace"
      className="atlas-page flex flex-col gap-6"
    >
      <WorkspaceHeader
        workspaceState={workspaceState}
        onSelectProjectContext={onSelectProjectContext}
        isPlatformAdmin={isPlatformAdmin}
        lastUpdatedAt={Math.max(workPackagesQuery.dataUpdatedAt, reservationsQuery.dataUpdatedAt)}
        isRefreshing={workPackagesQuery.isFetching || reservationsQuery.isFetching}
        onRefresh={() => {
          void workPackagesQuery.refetch()
          void reservationsQuery.refetch()
        }}
        primaryAction={
          <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row sm:flex-wrap sm:items-center">
            <Link
              to={`/projects/${projectId}/coordination`}
              className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
            >
              <Icon name="sliders" size={16} />
              <span>Work &amp; Schedule</span>
            </Link>
            {isProjectActive && (
              <Button
                type="button"
                variant="primary"
                onClick={() => {
                  setLatestPreview(null)
                  setLatestSubmission(null)
                  setRequestDrawerOpen(true)
                }}
                className="min-h-12 w-full sm:min-h-11 sm:w-auto"
              >
                <Icon name="plus" size={16} />
                <span>Request Work</span>
              </Button>
            )}
          </div>
        }
      />

      {isLoading && (
        <div role="status" aria-label="Loading schedule and requests">
          <CardListSkeleton cards={3} />
        </div>
      )}

      {loadError && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13.5px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Unable to load contractor schedule and reservations.</p>
          <p className="mt-1">
            {loadError instanceof ApiError
              ? loadError.message
              : 'Network or server error while loading your contractor schedule.'}
          </p>
          <Button
            type="button"
            variant="danger-outline"
            size="compact"
            className="mt-3"
            onClick={() => {
              void workPackagesQuery.refetch()
              void reservationsQuery.refetch()
            }}
          >
            Retry
          </Button>
        </Alert>
      )}

      {!isLoading && !loadError && (
        <>
          <AttentionSummaryStrip heading="Schedule summary" items={summaryItems} />

          {supervisorAttentionItems.length > 0 && (
            <section
              aria-labelledby="cs-attention-heading"
              className="rounded-record border border-line-300 bg-drafting-0 p-4 sm:p-5"
            >
              <div className="border-b border-line-200 pb-2.5">
                <h2 id="cs-attention-heading" className="text-[16px] font-semibold text-graphite-900">
                  Needs Your Attention ({supervisorAttentionItems.length})
                </h2>
                <p className="mt-0.5 text-[12.5px] text-graphite-700">
                  Highest-priority items belonging to your contractor requiring assignment, reservation review, or rework.
                </p>
              </div>
              {supervisorAttentionItems.length > 5 && (
                <button className="min-h-11 text-sm font-semibold text-survey-blue-700"
                  aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
                  {expanded ? 'Show top 5' : 'Showing 5 of ' + supervisorAttentionItems.length + ' · View all'}
                </button>
              )}
              <ul className="divide-y divide-line-200">
                {(expanded ? supervisorAttentionItems : supervisorAttentionItems.slice(0, 5)).map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-col justify-between gap-3 py-3 last:pb-0 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[14.5px] font-semibold text-graphite-900">
                          {item.wp.title}
                        </span>
                        <WorkPackageStatusBadge status={item.wp.status} />
                        <AttentionOwnershipBadge
                          ownership={getAttentionOwnership(item.wp, 'CONTRACTOR_SUPERVISOR')}
                        />
                        {isWorkPackageOverdue(item.wp) && <DueIndicatorBadge overdue />}
                      </div>
                      <p className="text-[12.5px] text-graphite-700">
                        {item.reason} · {item.wp.work_zone_name}
                      </p>
                    </div>
                    <Link
                      to={item.to}
                      state={returnState}
                      className={`ui-button ui-button--compact min-h-11 w-full shrink-0 sm:min-h-9 sm:w-auto ${
                        item.tone === 'critical' ? 'ui-button--danger' : 'ui-button--secondary'
                      }`}
                    >
                      {item.ctaLabel}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}

      <section aria-labelledby="cs-list-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Supervisor queue views">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'packages'}
              onClick={() => setActiveTab('packages')}
              className={`min-h-11 rounded-control border px-4 text-[13.5px] font-semibold transition-colors ${
                activeTab === 'packages'
                  ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                  : 'border-line-300 bg-drafting-0 text-graphite-800 hover:bg-survey-50'
              }`}
            >
              Contractor Packages ({contractorPackages.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'reservations'}
              onClick={() => setActiveTab('reservations')}
              className={`min-h-11 rounded-control border px-4 text-[13.5px] font-semibold transition-colors ${
                activeTab === 'reservations'
                  ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                  : 'border-line-300 bg-drafting-0 text-graphite-800 hover:bg-survey-50'
              }`}
            >
              Reservations ({contractorReservations.length})
            </button>
          </div>

          <div className="w-full sm:w-72">
            <SearchField
              label={
                activeTab === 'packages'
                  ? 'Search contractor work packages'
                  : 'Search contractor reservations'
              }
              placeholder="Search package, zone, engineer..."
              value={searchTerm}
              onChange={setSearchTerm}
              clearLabel="Clear schedule search"
            />
          </div>
        </div>

        <h2 id="cs-list-heading" className="visually-hidden">
          {activeTab === 'packages' ? 'Contractor Work Packages' : 'Contractor Reservations'}
        </h2>

        {!isLoading && !loadError && activeTab === 'packages' && (
          <>
            <div className="flex flex-wrap gap-2" role="group" aria-label="Contractor package filters">
              {(
                [
                  { id: 'ALL', label: `All (${contractorPackages.length})` },
                  ...(metrics.unassigned > 0
                    ? [{ id: 'UNASSIGNED' as const, label: `Unassigned (${metrics.unassigned})` }]
                    : []),
                  ...(metrics.rework > 0
                    ? [{ id: 'REWORK' as const, label: `Corrections required (${metrics.rework})` }]
                    : []),
                  ...(metrics.blockedOrRequested > 0
                    ? [{ id: 'NEEDS_COORDINATION' as const, label: `Needs coordination (${metrics.blockedOrRequested})` }]
                    : []),
                  ...(metrics.overdue > 0
                    ? [{ id: 'OVERDUE' as const, label: `Past planned end (${metrics.overdue})` }]
                    : []),
                  { id: 'ACTIVE', label: `Active (${metrics.activeCount})` },
                ] as const
              ).map((item) => {
                const active = pkgFilter === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setPkgFilter(item.id)}
                    className={`min-h-11 rounded-control border px-3 text-[12.5px] font-semibold transition-colors ${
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

            {sortedPackages.length === 0 ? (
              <div className="rounded-record border border-line-300 bg-drafting-0 p-6 text-center">
                <p className="text-[15px] font-semibold text-graphite-900">
                  {contractorPackages.length === 0
                    ? 'No work packages requested yet'
                    : 'No packages match your active filter'}
                </p>
                <p className="mt-1 text-[13px] text-graphite-700">
                  {contractorPackages.length === 0
                    ? 'Submit a work request to check zone availability and reserve a schedule window.'
                    : 'Clear your filter or search query to view all contractor packages.'}
                </p>
                {contractorPackages.length > 0 && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="compact"
                    className="mt-3"
                    onClick={() => {
                      setPkgFilter('ALL')
                      setSearchTerm('')
                    }}
                  >
                    Show all contractor packages
                  </Button>
                )}
              </div>
            ) : (
              <ul className="divide-y divide-line-200 overflow-hidden rounded-record border border-line-300 bg-drafting-0">
                {sortedPackages.map((wp) => {
                  const zoneDisplay = wp.zone_code
                    ? `[${wp.zone_code}] ${wp.work_zone_name}`
                    : wp.work_zone_name
                  const unassigned = isActiveUnassignedPackage(wp)
                  const overdue = isWorkPackageOverdue(wp)
                  const actionLabel =
                    wp.status === 'REWORK_REQUIRED'
                      ? 'Review Corrections'
                      : wp.status === 'REQUESTED'
                        ? 'Review Slot'
                        : unassigned
                          ? 'Assign Engineer'
                          : 'Open Workspace'
                  const targetTab = wp.status === 'REWORK_REQUIRED' ? 'evidence' : 'planning'
                  return (
                    <li
                      key={wp.id}
                      className="flex flex-col justify-between gap-4 p-4 sm:flex-row sm:items-center"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link
                            to={`/projects/${projectId}/work-packages/${wp.id}?tab=${targetTab}`}
                            state={returnState}
                            className="text-[15px] font-semibold text-graphite-900 hover:text-survey-blue-700 hover:underline"
                          >
                            {wp.title}
                          </Link>
                          <WorkPackageStatusBadge status={wp.status} />
                          <AttentionOwnershipBadge
                            ownership={getAttentionOwnership(wp, 'CONTRACTOR_SUPERVISOR')}
                          />
                          {overdue && <DueIndicatorBadge overdue />}
                        </div>
                        <p className="text-[13px] text-graphite-700">
                          {wp.activity_name} · {zoneDisplay} ·{' '}
                          {wp.assigned_engineer_name ?? 'Unassigned engineer'}
                        </p>
                        <p className="text-[12.5px] text-graphite-600 tabular-nums-mono">
                          {formatAppDateTime(wp.planned_start_at)} →{' '}
                          {formatAppDateTime(wp.planned_end_at)}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
                        <Link
                          to={`/projects/${projectId}/work-packages/${wp.id}?tab=${targetTab}`}
                          state={returnState}
                          className="ui-button ui-button--secondary min-h-11"
                        >
                          {actionLabel}
                        </Link>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </>
        )}

        {!isLoading && !loadError && activeTab === 'reservations' && (
          <>
            {filteredReservations.length === 0 ? (
              <div className="rounded-record border border-line-300 bg-drafting-0 p-6 text-center">
                <p className="text-[15px] font-semibold text-graphite-900">
                  No reservations in your contractor schedule
                </p>
                <p className="mt-1 text-[13px] text-graphite-700">
                  Confirmed zone reservations appear here once a work request clears conflict checks.
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-line-200 overflow-hidden rounded-record border border-line-300 bg-drafting-0">
                {filteredReservations.map((res) => {
                  const linkedWp = packageById.get(res.work_package_id)
                  const visual = reservationStatusVisual(res.status)
                  return (
                    <li
                      key={res.id}
                      className="flex flex-col justify-between gap-4 p-4 sm:flex-row sm:items-center"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <Link
                            to={`/projects/${projectId}/work-packages/${res.work_package_id}?tab=planning`}
                            state={returnState}
                            className="text-[15px] font-semibold text-graphite-900 hover:text-survey-blue-700 hover:underline"
                          >
                            {linkedWp?.title ?? res.activity_name}
                          </Link>
                          <Badge
                            className={`rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${visual.classes}`}
                          >
                            {visual.label}
                          </Badge>
                        </div>
                        <p className="text-[13px] text-graphite-700">
                          {res.activity_name} · {res.work_zone_name}
                        </p>
                        <p className="text-[12.5px] text-graphite-600 tabular-nums-mono">
                          {formatAppDateTime(res.start_at)} → {formatAppDateTime(res.end_at)}
                        </p>
                      </div>

                      <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:shrink-0">
                        <Link
                          to={`/projects/${projectId}/coordination?tab=reservations&zoneId=${encodeURIComponent(res.work_zone_id)}`}
                          className="ui-button ui-button--secondary min-h-11 w-full sm:w-auto"
                        >
                          Open Zone Schedule
                        </Link>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </>
        )}
      </section>

      <Dialog
        ref={requestDialogRef}
        aria-labelledby={requestDialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setRequestDrawerOpen(false)
        }}
        className="m-auto w-full max-w-4xl"
      >
        {requestDrawerOpen && isProjectActive && (
          <div className="flex flex-col gap-4">
            <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-3">
              <div>
                <h2 id={requestDialogTitleId} className="text-[18px] font-semibold text-graphite-900">
                  Request Work Slot
                </h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Check availability and reserve a spatial-temporal work window in {project.name} (
                  {effectiveZoneMode} mode).
                </p>
              </div>
              <Button
                type="button"
                variant="secondary"
                size="compact"
                onClick={() => setRequestDrawerOpen(false)}
                className="min-h-11 sm:min-h-9"
              >
                Close
              </Button>
            </div>

            <div
              className={
                latestPreview || latestSubmission
                  ? 'grid grid-cols-1 gap-4 lg:grid-cols-2'
                  : 'grid grid-cols-1 gap-4'
              }
            >
              <WorkRequestFormPanel
                projectId={projectId}
                projectZoneMode={effectiveZoneMode}
                activeZones={activeZones}
                activeActivities={activeActivities}
                activitiesLoading={activitiesQuery.isPending}
                activitiesError={activitiesQuery.error}
                onRetryActivities={() => void activitiesQuery.refetch()}
                assignableEngineers={engineersQuery.data?.items ?? []}
                assignableEngineersLoading={engineersQuery.isPending}
                assignableEngineersError={engineersQuery.error}
                onRetryAssignableEngineers={() => void engineersQuery.refetch()}
                zoneReservations={contractorReservations}
                zoneReservationsScopeLabel="Your contractor's confirmed bookings in this zone"
                hideHeader
                onPreviewed={(preview) => {
                  setLatestSubmission(null)
                  setLatestPreview(preview)
                }}
                onSubmitted={handleRequestSubmitted}
              />

              {(latestPreview || latestSubmission) && (
                <ConflictResultCard
                  submission={latestSubmission}
                  preview={latestPreview}
                  availableZoneIds={new Set(zones.map((z) => z.id))}
                  authorizedPackageIds={new Set(contractorPackages.map((wp) => wp.id))}
                  onInspectPackage={(wpId) => {
                    setRequestDrawerOpen(false)
                    void navigate(`/projects/${projectId}/work-packages/${wpId}`, {
                      state: { returnTo: '/', returnLabel: 'Back to Schedule & Requests' },
                    })
                  }}
                  onDismiss={() => {
                    setLatestPreview(null)
                    setLatestSubmission(null)
                  }}
                  compatibilityAdminPath={`/projects/${projectId}/activities`}
                />
              )}
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
