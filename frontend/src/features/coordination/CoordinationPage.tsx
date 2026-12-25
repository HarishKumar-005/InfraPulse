import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Dialog } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useAuth } from '../../hooks/useAuth'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { WorkPackageStatus, WorkZoneStatus } from '../../types/domain'
import type {
  ReservationStatus,
  WorkPackageRead,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import { ConflictResultCard } from './ConflictResultCard'
import { ReserveExistingSlotDialog } from './ReserveExistingSlotDialog'
import { WorkPackagesAndReservationsPanel } from './WorkPackagesAndReservationsPanel'
import {
  type AvailabilityPreviewContext,
  WorkRequestFormPanel,
} from './WorkRequestFormPanel'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

const VALID_WP_STATUSES: ReadonlySet<string> = new Set<WorkPackageStatus>([
  'DRAFT',
  'REQUESTED',
  'RESERVED',
  'BLOCKED',
  'READY_TO_START',
  'IN_PROGRESS',
  'EVIDENCE_PENDING',
  'UNDER_INSPECTION',
  'REWORK_REQUIRED',
  'ACCEPTED',
  'CANCELLED',
])

export function CoordinationPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const { user } = useAuth()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()
  const requestDialogTitleId = useId()
  const requestDialogRef = useRef<HTMLDialogElement>(null)

  const initialTab = searchParams.get('tab') === 'reservations' ? 'reservations' : 'packages'
  const rawStatus = searchParams.get('status') ?? ''
  const initialWpStatus = VALID_WP_STATUSES.has(rawStatus) ? (rawStatus as WorkPackageStatus) : ''
  const rawResStatus = searchParams.get('resStatus') ?? ''
  const initialResStatus =
    rawResStatus === 'CONFIRMED' || rawResStatus === 'CANCELLED'
      ? (rawResStatus as ReservationStatus)
      : ''
  const initialZoneId = searchParams.get('zoneId') ?? ''
  const initialDue = searchParams.get('due') === 'overdue' ? 'overdue' : ''
  const initialQuery = searchParams.get('q') ?? ''

  const [registerTab, setRegisterTab] = useState<'packages' | 'reservations'>(initialTab)
  const [wpStatusFilter, setWpStatusFilter] = useState<WorkPackageStatus | ''>(initialWpStatus)
  const [resStatusFilter, setResStatusFilter] = useState<ReservationStatus | ''>(initialResStatus)
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(initialZoneId || null)
  const [zoneFilterId, setZoneFilterId] = useState(initialZoneId)
  const [dueFilter, setDueFilter] = useState<'' | 'overdue'>(initialDue)
  const [wpSearchTerm, setWpSearchTerm] = useState(initialTab === 'packages' ? initialQuery : '')
  const [resSearchTerm, setResSearchTerm] = useState(
    initialTab === 'reservations' ? initialQuery : '',
  )
  const [fitRequestKey, setFitRequestKey] = useState(0)
  const [focusZoneId, setFocusZoneId] = useState<string | null>(initialZoneId || null)
  const [focusZoneRequestKey, setFocusZoneRequestKey] = useState(initialZoneId ? 1 : 0)

  useEffect(() => {
    const next = new URLSearchParams()
    if (registerTab !== 'packages') next.set('tab', registerTab)
    if (wpStatusFilter) next.set('status', wpStatusFilter)
    if (resStatusFilter) next.set('resStatus', resStatusFilter)
    if (zoneFilterId) next.set('zoneId', zoneFilterId)
    if (dueFilter === 'overdue') next.set('due', 'overdue')
    const activeQ = (registerTab === 'packages' ? wpSearchTerm : resSearchTerm).trim()
    if (activeQ) next.set('q', activeQ)
    if (next.toString() !== searchParams.toString()) {
      setSearchParams(next, { replace: true })
    }
  }, [
    registerTab,
    wpStatusFilter,
    resStatusFilter,
    zoneFilterId,
    dueFilter,
    wpSearchTerm,
    resSearchTerm,
    searchParams,
    setSearchParams,
  ])
  const [mapVisible, setMapVisible] = useState(() => Boolean(initialZoneId) || !window.matchMedia?.('(max-width: 767px)').matches)
  const [mapExpanded, setMapExpanded] = useState(false)
  const [requestDrawerOpen, setRequestDrawerOpen] = useState(false)
  const [latestPreview, setLatestPreview] =
    useState<AvailabilityPreviewContext | null>(null)
  const [latestSubmission, setLatestSubmission] =
    useState<WorkPackageSubmissionResponse | null>(null)
  const [reserveRecoveryTarget, setReserveRecoveryTarget] = useState<WorkPackageRead | null>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const zonesQuery = useQuery({
    queryKey: ['work-zones', projectId, ''],
    queryFn: () => workZoneApi.list(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const workPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, wpStatusFilter],
    queryFn: () =>
      workPackageApi.listAllWorkPackages(projectId, { status: wpStatusFilter }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const allWorkPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, 'ALL_UNFILTERED'],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess && wpStatusFilter !== '',
  })

  const reservationsQuery = useQuery({
    queryKey: ['reservations', projectId, resStatusFilter],
    queryFn: () =>
      workPackageApi.listAllReservations(projectId, { status: resStatusFilter }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const confirmedReservationsQuery = useQuery({
    queryKey: ['reservations', projectId, 'CONFIRMED_FOR_BADGES'],
    queryFn: () =>
      workPackageApi.listAllReservations(projectId, { status: 'CONFIRMED' }),
    enabled:
      isValidProjectUuid && projectQuery.isSuccess && resStatusFilter === 'CANCELLED',
  })

  const canSubmitWorkRequestRole =
    projectQuery.isSuccess &&
    projectQuery.data.status === 'ACTIVE' &&
    projectQuery.data.my_role_code === 'CONTRACTOR_SUPERVISOR'

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId],
    queryFn: () => activityApi.listActivities(projectId),
    enabled: isValidProjectUuid && canSubmitWorkRequestRole,
  })

  const canQueryAssignableEngineers =
    projectQuery.isSuccess &&
    (projectQuery.data.my_role_code === 'PROJECT_ADMINISTRATOR' ||
      projectQuery.data.my_role_code === 'CONTRACTOR_SUPERVISOR')

  const assignableEngineersQuery = useQuery({
    queryKey: ['assignable-engineers', projectId],
    queryFn: () => workPackageApi.listAssignableEngineers(projectId),
    enabled: isValidProjectUuid && canQueryAssignableEngineers,
  })

  useEffect(() => {
    const dialog = requestDialogRef.current
    if (!dialog) {
      return
    }
    if (requestDrawerOpen) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') {
          dialog.showModal()
        } else {
          dialog.setAttribute('open', '')
        }
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close('')
      } else {
        dialog.removeAttribute('open')
      }
    }
  }, [requestDrawerOpen])

  const filteredPackages = useMemo(
    () => workPackagesQuery.data?.items ?? [],
    [workPackagesQuery.data],
  )
  const allPackages = useMemo(
    () =>
      wpStatusFilter === '' ? filteredPackages : allWorkPackagesQuery.data?.items ?? filteredPackages,
    [wpStatusFilter, filteredPackages, allWorkPackagesQuery.data],
  )

  const zones = useMemo(() => zonesQuery.data?.features ?? [], [zonesQuery.data])
  const availableZoneIds = useMemo(() => new Set(zones.map((z) => z.id)), [zones])

  // Conflict & blocked overlay IDs derive strictly from real zones returned by the Work Zones API.
  const conflictZoneIds = useMemo(() => {
    const ids = new Set<string>()
    for (const z of zones) {
      if (z.properties.conflict_status === 'CONFLICT_DETECTED') {
        ids.add(z.id)
      }
    }
    const activeConflicts = latestSubmission
      ? latestSubmission.conflict_check.outcome === 'BLOCKED'
        ? latestSubmission.conflict_check.conflicts
        : []
      : latestPreview?.response.outcome === 'BLOCKED'
        ? latestPreview.response.conflicts
        : []
    if (activeConflicts.length > 0) {
      const reqZoneId = latestSubmission
        ? latestSubmission.work_package.work_zone_id
        : latestPreview?.workZoneId
      if (reqZoneId && availableZoneIds.has(reqZoneId)) {
        ids.add(reqZoneId)
      }
      for (const c of activeConflicts) {
        if (availableZoneIds.has(c.work_zone_id)) {
          ids.add(c.work_zone_id)
        }
      }
    }
    return [...ids]
  }, [zones, latestSubmission, latestPreview, availableZoneIds])

  const blockedZoneIds = useMemo(
    () =>
      allPackages
        .filter((wp) => wp.status === 'BLOCKED' && availableZoneIds.has(wp.work_zone_id))
        .map((wp) => wp.work_zone_id),
    [allPackages, availableZoneIds],
  )

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="coord-invalid-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1 id="coord-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <Link
            to="/projects"
            className="mt-4 inline-flex min-h-11 items-center rounded-control border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Return to projects
          </Link>
        </div>
      </section>
    )
  }

  if (projectQuery.isPending) {
    return (
      <section aria-label="Loading coordination workspace" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading coordination workspace...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError) {
    const err = projectQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="coord-error-heading" className="p-4 lg:p-6">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Coordination Workspace'}
          </p>
          <h1 id="coord-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Coordination Access Denied' : 'Project Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load project details.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link
              to="/projects"
              className="inline-flex min-h-11 items-center rounded-control border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
            >
              Return to projects
            </Link>
            {statusCode !== 403 && statusCode !== 404 && (
              <Button
                type="button"
                onClick={() => void projectQuery.refetch()}
                variant="primary"
              >
                Retry
              </Button>
            )}
          </div>
        </Alert>
      </section>
    )
  }

  const project = projectQuery.data
  const activeZones = zones.filter((z) => z.properties.status === ('ACTIVE' as WorkZoneStatus))
  const activeActivities = (activitiesQuery.data?.items ?? []).filter((a) => a.is_active)

  const isProjectActive = project.status === 'ACTIVE'
  const canSubmitWorkRequest =
    isProjectActive && project.my_role_code === 'CONTRACTOR_SUPERVISOR'

  const confirmedReservations =
    resStatusFilter === 'CANCELLED'
      ? confirmedReservationsQuery.data?.items ?? []
      : reservationsQuery.data?.items ?? []

  const authorizedPackageIds = new Set(allPackages.map((wp) => wp.id))
  const effectiveSelectedZoneId =
    selectedZoneId && availableZoneIds.has(selectedZoneId)
      ? selectedZoneId
      : zones[0]?.id ?? null

  function handleFocusZone(zoneId: string) {
    if (!availableZoneIds.has(zoneId)) {
      return
    }
    setMapVisible(true)
    requestAnimationFrame(() => document.getElementById('coordination-map')?.scrollIntoView?.({ block: 'nearest' }))
    setSelectedZoneId(zoneId)
    setFocusZoneId(zoneId)
    setFocusZoneRequestKey((k) => k + 1)
  }

  function handleZoneFilterChange(nextZoneId: string) {
    setZoneFilterId(nextZoneId)
    if (nextZoneId && availableZoneIds.has(nextZoneId)) {
      setSelectedZoneId(nextZoneId)
      setFocusZoneId(nextZoneId)
      setFocusZoneRequestKey((k) => k + 1)
    }
  }

  function handleOpenWorkPackage(workPackageId: string) {
    void navigate(`/projects/${projectId}/work-packages/${workPackageId}`, {
      state: {
        returnTo: `${location.pathname}${location.search}`,
        returnLabel: 'Back to Work & Schedule',
      },
    })
  }

  function handlePreviewed(preview: AvailabilityPreviewContext) {
    setLatestSubmission(null)
    setLatestPreview(preview)
    if (availableZoneIds.has(preview.workZoneId)) {
      setSelectedZoneId(preview.workZoneId)
      setFocusZoneId(preview.workZoneId)
      setFocusZoneRequestKey((k) => k + 1)
    }
  }

  function handleSubmitted(result: WorkPackageSubmissionResponse) {
    setLatestPreview(null)
    setLatestSubmission(result)
    if (availableZoneIds.has(result.work_package.work_zone_id)) {
      setSelectedZoneId(result.work_package.work_zone_id)
      setFocusZoneId(result.work_package.work_zone_id)
      setFocusZoneRequestKey((k) => k + 1)
    }
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['reservations', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
  }

  return (
    <div className="atlas-page flex flex-col gap-5">
      <ProjectSubNav project={project} activeSection="coordination" subtitle="Work & Schedule" />

      {/* Coordination Hub Header */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-4">
        <div>
          <h1 className="text-graphite-900">Work &amp; Schedule</h1>
          <p className="mt-1 text-[13.5px] text-graphite-700">
            Coordinate corridor zones, scheduled reservations, and field work packages for{' '}
            {project.name}.
          </p>
          {!isProjectActive && (
            <Badge className="mt-2 rounded-badge border border-fault-rust-700 bg-fault-rust-100 px-2 py-0.5 text-xs font-semibold text-fault-rust-700">
              Archived project read-only mode
            </Badge>
          )}
        </div>

        {canSubmitWorkRequest ? (
          <Button
            type="button"
            variant="primary"
            onClick={() => setRequestDrawerOpen(true)}
          >
            <Icon name="plus" size={15} />
            Request Work
          </Button>
        ) : (
          project.my_role_code === 'PROJECT_ADMINISTRATOR' &&
          isProjectActive && (
            <p className="max-w-sm rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700">
              Project Administrators configure work zones, compatibility rules, and dependencies.
              Work requests are submitted by a{' '}
              <span className="font-semibold text-graphite-900">Contractor Supervisor</span>.
            </p>
          )
        )}
      </header>

      <div className={mapVisible && !mapExpanded ? 'shift-pair' : 'flex flex-col gap-4'}>
        {/* Expandable / Collapsible Corridor Map */}
        <Card id="coordination-map" className="atlas-panel border border-line-300 bg-drafting-0 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[16px] font-semibold text-graphite-900">
                Corridor Zone Map ({zones.length})
              </h2>
              <p className="text-[12.5px] text-graphite-700">
                Click any zone polygon to highlight or filter scheduled packages.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {mapVisible && (
                <>
                  <Button
                    type="button"
                    size="compact"
                    variant="secondary"
                    onClick={() => setMapExpanded((prev) => !prev)}
                  >
                    {mapExpanded ? 'Compact map' : 'Expand map'}
                  </Button>
                  <Button
                    type="button"
                    size="compact"
                    variant="secondary"
                    onClick={() => {
                      setFocusZoneId(null)
                      setFitRequestKey((k) => k + 1)
                    }}
                  >
                    Reset view
                  </Button>
                </>
              )}
              <Button
                type="button"
                size="compact"
                variant="outline"
                aria-expanded={mapVisible}
                onClick={() => setMapVisible((prev) => !prev)}
              >
                {mapVisible ? 'Collapse map' : 'Show map'}
              </Button>
            </div>
          </div>

          {mapVisible && (
            <div className="mt-3">
              {zonesQuery.isError ? (
                <Alert
                  role="alert"
                  className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
                >
                  <p className="font-semibold">Unable to load work zones</p>
                  <Button
                    type="button"
                    onClick={() => void zonesQuery.refetch()}
                    variant="danger-outline"
                    className="mt-2"
                  >
                    Retry zones
                  </Button>
                </Alert>
              ) : (
                <div className="flex flex-col rounded-control border border-line-200">
                  <WorkZoneMap
                    zones={zones}
                    selectedZoneId={effectiveSelectedZoneId}
                    onSelectZone={(id) => setSelectedZoneId(id)}
                    mode="view"
                    pendingNewGeometry={null}
                    editingZone={null}
                    focusZoneId={focusZoneId}
                    focusZoneRequestKey={focusZoneRequestKey}
                    fitRequestKey={fitRequestKey}
                    conflictZoneIds={conflictZoneIds}
                    blockedZoneIds={blockedZoneIds}
                    onDraftGeometryCaptured={() => {}}
                    onEditedGeometryChange={() => {}}
                    showCoordinationLegend
                    controlsPlacement="overlay"
                    canvasClassName={
                      mapExpanded
                        ? 'h-[540px] min-h-[540px]'
                        : 'h-[360px] min-h-[360px] sm:h-[420px] sm:min-h-[420px]'
                    }
                  />
                </div>
              )}
            </div>
          )}
        </Card>

        {/* Work Register (Work Packages | Reservations) */}
        <WorkPackagesAndReservationsPanel
          projectId={projectId}
          projectZoneMode={project.zone_mode}
          isProjectActive={isProjectActive}
          myRoleCode={project.my_role_code}
          myContractorId={project.my_contractor_id}
          currentUserId={user?.id ?? null}
          allPackages={allPackages}
          workPackages={filteredPackages}
          workPackagesLoading={workPackagesQuery.isPending}
          workPackagesError={workPackagesQuery.error}
          onRetryWorkPackages={() => void workPackagesQuery.refetch()}
          wpStatusFilter={wpStatusFilter}
          onWpStatusFilterChange={setWpStatusFilter}
          reservations={reservationsQuery.data?.items ?? []}
          confirmedReservations={confirmedReservations}
          reservationsLoading={reservationsQuery.isPending}
          reservationsError={reservationsQuery.error}
          onRetryReservations={() => void reservationsQuery.refetch()}
          resStatusFilter={resStatusFilter}
          onResStatusFilterChange={setResStatusFilter}
          activeTab={registerTab}
          onActiveTabChange={setRegisterTab}
          wpSearchTerm={wpSearchTerm}
          onWpSearchTermChange={setWpSearchTerm}
          resSearchTerm={resSearchTerm}
          onResSearchTermChange={setResSearchTerm}
          dueFilter={dueFilter}
          onDueFilterChange={setDueFilter}
          selectedWorkPackageId={null}
          selectedReadiness={null}
          availableZoneIds={availableZoneIds}
          zones={zones}
          selectedMapZoneId={selectedZoneId}
          zoneFilterId={zoneFilterId}
          onZoneFilterChange={handleZoneFilterChange}
          assignableEngineers={assignableEngineersQuery.data?.items ?? []}
          assignableEngineersLoading={assignableEngineersQuery.isPending}
          assignableEngineersError={assignableEngineersQuery.error}
          onRetryAssignableEngineers={() => void assignableEngineersQuery.refetch()}
          onSelectWorkPackage={handleOpenWorkPackage}
          onFocusZone={handleFocusZone}
        />
      </div>

      {/* On-Demand Work Request Drawer / Modal (strictly for active CONTRACTOR_SUPERVISOR) */}
      <Dialog
        ref={requestDialogRef}
        aria-labelledby={requestDialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setRequestDrawerOpen(false)
        }}
        className="m-auto w-full max-w-4xl"
      >
        {requestDrawerOpen && canSubmitWorkRequest && (
          <div className="flex flex-col gap-4">
            <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-3">
              <div>
                <h2 id={requestDialogTitleId} className="text-[18px] font-semibold text-graphite-900">
                  Request Work Slot
                </h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Reserve an exclusive spatial-temporal window in {project.name} ({project.zone_mode}{' '}
                  mode).
                </p>
              </div>
              <Button
                type="button"
                variant="secondary"
                size="compact"
                onClick={() => setRequestDrawerOpen(false)}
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
                projectZoneMode={project.zone_mode}
                activeZones={activeZones}
                activeActivities={activeActivities}
                activitiesLoading={activitiesQuery.isPending}
                activitiesError={activitiesQuery.error}
                onRetryActivities={() => void activitiesQuery.refetch()}
                assignableEngineers={assignableEngineersQuery.data?.items ?? []}
                assignableEngineersLoading={assignableEngineersQuery.isPending}
                assignableEngineersError={assignableEngineersQuery.error}
                onRetryAssignableEngineers={() => void assignableEngineersQuery.refetch()}
                zoneReservations={reservationsQuery.data?.items ?? []}
                zoneReservationsScopeLabel="Confirmed bookings in this zone"
                hideHeader
                onPreviewed={handlePreviewed}
                onSubmitted={handleSubmitted}
              />

              {(latestPreview || latestSubmission) && (
                <ConflictResultCard
                  submission={latestSubmission}
                  preview={latestPreview}
                  availableZoneIds={availableZoneIds}
                  authorizedPackageIds={authorizedPackageIds}
                  onFocusZone={(zoneId) => {
                    handleFocusZone(zoneId)
                    setRequestDrawerOpen(false)
                  }}
                  onInspectPackage={(wpId) => {
                    setRequestDrawerOpen(false)
                    handleOpenWorkPackage(wpId)
                  }}
                  onReserveRequestedPackage={
                    canSubmitWorkRequest
                      ? (wp) => {
                          setRequestDrawerOpen(false)
                          setReserveRecoveryTarget(wp)
                        }
                      : undefined
                  }
                  onDismiss={() => {
                    setLatestPreview(null)
                    setLatestSubmission(null)
                  }}
                  compatibilityAdminPath={
                    project.my_permissions.includes('project:manage')
                      ? `/projects/${projectId}/activities`
                      : null
                  }
                />
              )}
            </div>
          </div>
        )}
      </Dialog>

      <ReserveExistingSlotDialog
        projectId={projectId}
        projectZoneMode={project.zone_mode}
        workPackage={reserveRecoveryTarget}
        zoneReservations={confirmedReservations}
        availableZoneIds={availableZoneIds}
        authorizedPackageIds={authorizedPackageIds}
        onClose={() => setReserveRecoveryTarget(null)}
        onFocusZone={handleFocusZone}
        onInspectPackage={handleOpenWorkPackage}
        onReserved={(res) => {
          setLatestSubmission(res)
          setLatestPreview(null)
        }}
      />
    </div>
  )
}
