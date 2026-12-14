import { Alert, Badge, Button, Card } from '../../components/ui/Primitives'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon } from '../../components/ui/Icon'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import { useAuth } from '../../hooks/useAuth'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { dependencyApi } from '../../services/dependencyApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { WorkPackageStatus, WorkZoneStatus } from '../../types/domain'
import type {
  ReservationStatus,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import { ConflictResultCard } from './ConflictResultCard'
import { DependencyReadinessPanel } from './DependencyReadinessPanel'
import { EvidenceChecklistPanel } from './EvidenceChecklistPanel'
import { HumanInspectionPanel } from './HumanInspectionPanel'
import { formatAppDateTime } from './statusHelpers'
import { WorkPackagesAndReservationsPanel } from './WorkPackagesAndReservationsPanel'
import {
  type AvailabilityPreviewContext,
  WorkRequestFormPanel,
} from './WorkRequestFormPanel'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

export function CoordinationPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const { user } = useAuth()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()

  const [wpStatusFilter, setWpStatusFilter] = useState<WorkPackageStatus | ''>('')
  const [resStatusFilter, setResStatusFilter] = useState<ReservationStatus | ''>('')
  const [selectedWorkPackageId, setSelectedWorkPackageId] = useState<string | null>(null)
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null)
  const [fitRequestKey, setFitRequestKey] = useState(0)
  const [focusZoneId, setFocusZoneId] = useState<string | null>(null)
  const [focusZoneRequestKey, setFocusZoneRequestKey] = useState(0)
  const [latestPreview, setLatestPreview] =
    useState<AvailabilityPreviewContext | null>(null)
  const [latestSubmission, setLatestSubmission] =
    useState<WorkPackageSubmissionResponse | null>(null)
  const [mobilePanelOpen, setMobilePanelOpen] = useState(true)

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
      workPackageApi.listWorkPackages(projectId, { status: wpStatusFilter, limit: 200 }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const allWorkPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, 'ALL_UNFILTERED'],
    queryFn: () => workPackageApi.listWorkPackages(projectId, { limit: 200 }),
    enabled: isValidProjectUuid && projectQuery.isSuccess && wpStatusFilter !== '',
  })

  const reservationsQuery = useQuery({
    queryKey: ['reservations', projectId, resStatusFilter],
    queryFn: () =>
      workPackageApi.listReservations(projectId, { status: resStatusFilter, limit: 200 }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const confirmedReservationsQuery = useQuery({
    queryKey: ['reservations', projectId, 'CONFIRMED_FOR_BADGES'],
    queryFn: () =>
      workPackageApi.listReservations(projectId, { status: 'CONFIRMED', limit: 200 }),
    enabled:
      isValidProjectUuid && projectQuery.isSuccess && resStatusFilter === 'CANCELLED',
  })

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId],
    queryFn: () => activityApi.listActivities(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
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

  const filteredPackages = useMemo(
    () => workPackagesQuery.data?.items ?? [],
    [workPackagesQuery.data],
  )
  const allPackages = useMemo(
    () =>
      wpStatusFilter === '' ? filteredPackages : allWorkPackagesQuery.data?.items ?? filteredPackages,
    [wpStatusFilter, filteredPackages, allWorkPackagesQuery.data],
  )

  const effectiveSelectedWpId =
    selectedWorkPackageId && allPackages.some((wp) => wp.id === selectedWorkPackageId)
      ? selectedWorkPackageId
      : filteredPackages[0]?.id ?? allPackages[0]?.id ?? null

  const selectedWpDetailQuery = useQuery({
    queryKey: ['work-package', projectId, effectiveSelectedWpId],
    queryFn: () => workPackageApi.getWorkPackage(projectId, effectiveSelectedWpId ?? ''),
    enabled: isValidProjectUuid && projectQuery.isSuccess && Boolean(effectiveSelectedWpId),
  })

  const selectedReadinessQuery = useQuery({
    queryKey: ['work-package-readiness', projectId, effectiveSelectedWpId],
    queryFn: () => dependencyApi.getReadiness(projectId, effectiveSelectedWpId ?? ''),
    enabled: isValidProjectUuid && projectQuery.isSuccess && Boolean(effectiveSelectedWpId),
  })

  const zones = useMemo(() => zonesQuery.data?.features ?? [], [zonesQuery.data])
  const availableZoneIds = useMemo(() => new Set(zones.map((z) => z.id)), [zones])

  // Conflict & blocked overlay IDs derive strictly from real zones returned by the Work Zones API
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

  const selectedWorkPackage =
    selectedWpDetailQuery.data ??
    allPackages.find((wp) => wp.id === effectiveSelectedWpId) ??
    null

  const isProjectActive = project.status === 'ACTIVE'
  const canSubmitWorkRequest =
    isProjectActive && project.my_role_code === 'CONTRACTOR_SUPERVISOR'
  const canManageDependencies =
    isProjectActive && project.my_role_code === 'PROJECT_ADMINISTRATOR'

  const confirmedReservations =
    resStatusFilter === 'CANCELLED'
      ? confirmedReservationsQuery.data?.items ?? []
      : reservationsQuery.data?.items ?? []

  const authorizedPackageIds = new Set(allPackages.map((wp) => wp.id))

  const effectiveSelectedZoneId =
    selectedZoneId && availableZoneIds.has(selectedZoneId)
      ? selectedZoneId
      : selectedWorkPackage && availableZoneIds.has(selectedWorkPackage.work_zone_id)
        ? selectedWorkPackage.work_zone_id
        : zones[0]?.id ?? null

  function handleFocusZone(zoneId: string) {
    if (!availableZoneIds.has(zoneId)) {
      return
    }
    setSelectedZoneId(zoneId)
    setFocusZoneId(zoneId)
    setFocusZoneRequestKey((k) => k + 1)
  }

  function handleInspectPackage(workPackageId: string) {
    setSelectedWorkPackageId(workPackageId)
    const pkg = allPackages.find((item) => item.id === workPackageId)
    if (pkg && availableZoneIds.has(pkg.work_zone_id)) {
      setSelectedZoneId(pkg.work_zone_id)
      setFocusZoneId(pkg.work_zone_id)
      setFocusZoneRequestKey((k) => k + 1)
    }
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
    setSelectedWorkPackageId(result.work_package.id)
    if (availableZoneIds.has(result.work_package.work_zone_id)) {
      setSelectedZoneId(result.work_package.work_zone_id)
      setFocusZoneId(result.work_package.work_zone_id)
      setFocusZoneRequestKey((k) => k + 1)
    }
    void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['reservations', projectId] })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-dependencies', projectId, result.work_package.id],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-readiness', projectId, result.work_package.id],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-impact-graph', projectId, result.work_package.id],
    })
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-survey-50">
      {/* Compact coordination workspace top bar */}
      <header className="workspace-heading flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <Breadcrumbs
            items={[
              { label: 'Projects', to: '/projects' },
              { label: project.name, to: `/projects/${project.id}` },
              { label: 'Coordination' },
            ]}
          />
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Coordination Workspace · {project.name}
          </p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2">
            <h1 className="text-graphite-900">
              Reservations, Conflicts &amp; Dependencies
            </h1>
            <Badge className="tabular-nums-mono border border-line-300 bg-drafting-0 text-graphite-700">
              ROLE: {project.my_role_code}
            </Badge>
            <Badge className="tabular-nums-mono border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
              ZONE MODE: {project.zone_mode ?? 'DYNAMIC'}
            </Badge>
          </div>
          {selectedWorkPackage && (
            <p className="mt-1 tabular-nums-mono text-[12px] text-graphite-700">
              ACTIVE WINDOW (IST): {formatAppDateTime(selectedWorkPackage.planned_start_at)} →{' '}
              {formatAppDateTime(selectedWorkPackage.planned_end_at)}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            onClick={() => setFitRequestKey((k) => k + 1)}
            disabled={zones.length === 0}
            variant="secondary"
          >
            <Icon name="mapPin" size={14} />
            <span>Fit all zones</span>
          </Button>

          <Button
            type="button"
            onClick={() => setMobilePanelOpen((prev) => !prev)}
            aria-expanded={mobilePanelOpen}
            variant="outline"
            className="min-[1400px]:hidden"
          >
            {mobilePanelOpen ? 'Collapse Controls' : 'Open Controls'}
          </Button>

          {project.my_permissions.includes('audit:read') && (
            <Link
              to={`/projects/${project.id}/audit`}
              className="ui-button ui-button--secondary"
            >
              <Icon name="history" size={14} />
              <span>Audit trail</span>
            </Link>
          )}

          {project.my_permissions.includes('work_zone:read') && (
            <Link
              to={`/projects/${project.id}/work-zones`}
              className="ui-button ui-button--secondary"
            >
              <Icon name="map" size={14} />
              <span>Work zones map</span>
            </Link>
          )}

          <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary">
            Back to project
          </Link>
        </div>
      </header>

      {project.status === 'ARCHIVED' && (
        <Alert
          role="status"
          className="border-b border-line-300 bg-survey-50 px-4 py-2 text-[13px] text-graphite-700"
        >
          Archived project read-only mode: work packages, reservations, and task dependencies can
          be inspected, while new work requests, cancellations, and dependency changes are locked.
        </Alert>
      )}

      {/* Map + table main column and right inspector drawer */}
      <div className="coordination-layout">
        <div className="flex min-w-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
          {zonesQuery.isError && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] text-hazard-crimson-700"
            >
              <p className="font-semibold">Unable to load work-zone map geometry</p>
              <Button
                type="button"
                onClick={() => void zonesQuery.refetch()}
                variant="danger-outline" className="mt-2"
              >
                Retry map zones
              </Button>
            </Alert>
          )}

          <Card className="overflow-hidden border border-line-300 bg-drafting-0">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 bg-paper-100 px-3 py-2 text-[12px]">
              <span className="font-semibold text-graphite-900">
                Geospatial Context ({zones.length} {project.zone_mode === 'STATIC' ? 'static' : 'work'} zone{zones.length === 1 ? '' : 's'})
              </span>
              <span className="tabular-nums-mono text-[12px] text-graphite-700">
                SRID 4326 · {project.zone_mode ?? 'DYNAMIC'} Zone Boundaries
              </span>
            </div>

            {zonesQuery.isPending ? (
              <Alert
                role="status"
                className="flex min-h-[340px] items-center justify-center bg-survey-50 text-[13px] text-graphite-700"
              >
                Loading map boundaries...
              </Alert>
            ) : (
              <div className="min-h-[360px] lg:min-h-[420px]">
                <WorkZoneMap
                  zones={zones}
                  selectedZoneId={effectiveSelectedZoneId}
                  onSelectZone={(zoneId) => {
                    setSelectedZoneId(zoneId)
                    const matchingWp = allPackages.find((wp) => wp.work_zone_id === zoneId)
                    if (matchingWp) {
                      setSelectedWorkPackageId(matchingWp.id)
                    }
                  }}
                  mode="view"
                  pendingNewGeometry={null}
                  editingZone={null}
                  fitRequestKey={fitRequestKey}
                  onDraftGeometryCaptured={() => {}}
                  onEditedGeometryChange={() => {}}
                  conflictZoneIds={conflictZoneIds}
                  blockedZoneIds={blockedZoneIds}
                  focusZoneId={focusZoneId}
                  focusZoneRequestKey={focusZoneRequestKey}
                  showCoordinationLegend
                />
              </div>
            )}
          </Card>

          <WorkPackagesAndReservationsPanel
            projectId={project.id}
            isProjectActive={isProjectActive}
            myRoleCode={project.my_role_code}
            myContractorId={project.my_contractor_id}
            currentUserId={user?.id ?? null}
            allPackages={allPackages}
            workPackages={filteredPackages}
            workPackagesLoading={workPackagesQuery.isPending}
            workPackagesError={workPackagesQuery.isError ? workPackagesQuery.error : null}
            onRetryWorkPackages={() => void workPackagesQuery.refetch()}
            wpStatusFilter={wpStatusFilter}
            onWpStatusFilterChange={setWpStatusFilter}
            reservations={reservationsQuery.data?.items ?? []}
            confirmedReservations={confirmedReservations}
            reservationsLoading={reservationsQuery.isPending}
            reservationsError={reservationsQuery.isError ? reservationsQuery.error : null}
            onRetryReservations={() => void reservationsQuery.refetch()}
            resStatusFilter={resStatusFilter}
            onResStatusFilterChange={setResStatusFilter}
            selectedWorkPackageId={effectiveSelectedWpId}
            selectedReadiness={selectedReadinessQuery.data ?? null}
            availableZoneIds={availableZoneIds}
            assignableEngineers={assignableEngineersQuery.data?.items ?? []}
            assignableEngineersLoading={assignableEngineersQuery.isPending}
            assignableEngineersError={
              assignableEngineersQuery.isError ? assignableEngineersQuery.error : null
            }
            onRetryAssignableEngineers={() => void assignableEngineersQuery.refetch()}
            onSelectWorkPackage={handleInspectPackage}
            onFocusZone={handleFocusZone}
          />

          {selectedWorkPackage &&
            (selectedWorkPackage.status === 'UNDER_INSPECTION' ||
              selectedWorkPackage.status === 'ACCEPTED' ||
              selectedWorkPackage.status === 'REWORK_REQUIRED') && (
              <HumanInspectionPanel
                key={`insp-${selectedWorkPackage.id}`}
                projectId={project.id}
                isProjectActive={isProjectActive}
                myRoleCode={project.my_role_code}
                selectedWorkPackage={selectedWorkPackage}
              />
            )}
        </div>

        <aside
          aria-label="Coordination controls and diagnostics"
          className={[
            'workbench w-full min-w-0 flex-col gap-4 border-t border-line-300 min-[1400px]:flex min-[1400px]:border-t-0 min-[1400px]:border-l',
            mobilePanelOpen ? 'flex' : 'hidden',
          ].join(' ')}
        >
          <div className="workbench-context">
            <p>PACKAGE WORKBENCH</p>
            <strong>{selectedWorkPackage?.title ?? 'Select a work package'}</strong>
            <nav className="workflow-links" aria-label="Package sections">
              <a href="#package-planning">01 Plan</a><a href="#package-readiness">02 Readiness</a><a href="#package-evidence">03 Evidence</a>
            </nav>
          </div>
          {(latestSubmission || latestPreview) && (
            <ConflictResultCard
              submission={latestSubmission}
              preview={latestPreview}
              availableZoneIds={availableZoneIds}
              authorizedPackageIds={authorizedPackageIds}
              onFocusZone={handleFocusZone}
              onInspectPackage={handleInspectPackage}
              compatibilityAdminPath={
                canManageDependencies ? `/projects/${project.id}/activities` : null
              }
              onDismiss={() => {
                setLatestSubmission(null)
                setLatestPreview(null)
              }}
            />
          )}

          <div id="package-planning">
            {canSubmitWorkRequest ? (
              <WorkRequestFormPanel
                projectId={project.id}
                projectZoneMode={project.zone_mode ?? 'DYNAMIC'}
                activeZones={activeZones}
                activeActivities={activeActivities}
                activitiesLoading={activitiesQuery.isPending}
                activitiesError={activitiesQuery.isError ? activitiesQuery.error : null}
                onRetryActivities={() => void activitiesQuery.refetch()}
                assignableEngineers={assignableEngineersQuery.data?.items ?? []}
                assignableEngineersLoading={assignableEngineersQuery.isPending}
                assignableEngineersError={
                  assignableEngineersQuery.isError ? assignableEngineersQuery.error : null
                }
                onRetryAssignableEngineers={() => void assignableEngineersQuery.refetch()}
                onPreviewed={handlePreviewed}
                onSubmitted={handleSubmitted}
              />
            ) : (
              <Card className="rounded-record border border-line-300 bg-drafting-0 p-4 text-[13px] text-graphite-700">
                <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                  Work Request Submission
                </p>
                <p className="mt-1">
                  {project.status === 'ARCHIVED'
                    ? 'Work-request submission is locked because this project is ARCHIVED.'
                    : `Work requests can only be submitted by CONTRACTOR_SUPERVISOR users. Your active role is ${project.my_role_code}.`}
                </p>
              </Card>
            )}

          </div>
          <div id="package-readiness">
            <DependencyReadinessPanel
              key={effectiveSelectedWpId ?? 'none'}
              projectId={project.id}
              selectedWorkPackage={selectedWorkPackage}
              allWorkPackages={allPackages}
              canManageDependencies={canManageDependencies}
              onSelectWorkPackage={handleInspectPackage}
            />

          </div>
          <div id="package-evidence">
            <EvidenceChecklistPanel
              key={`ev-${effectiveSelectedWpId ?? 'none'}`}
              projectId={project.id}
              isProjectActive={isProjectActive}
              myRoleCode={project.my_role_code}
              currentUserId={user?.id ?? null}
              selectedWorkPackage={selectedWorkPackage}
            />
          </div>
        </aside>
      </div>
    </div>
  )
}
