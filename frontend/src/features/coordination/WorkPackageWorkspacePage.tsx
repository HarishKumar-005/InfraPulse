import { ConfirmAction } from '../../components/ui/ConfirmAction'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { dependencyApi } from '../../services/dependencyApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { RoleCode, WorkPackageStatus } from '../../types/domain'
import type { WorkPackageRead } from '../../types/workPackage'
import { AssignEngineerDialog } from './AssignEngineerDialog'
import { ReserveExistingSlotDialog } from './ReserveExistingSlotDialog'
import { DependencyReadinessPanel } from './DependencyReadinessPanel'
import { DraftNavigationGuardProvider } from './DraftNavigationGuardContext'
import { useOptionalDraftNavigationGuard } from './draftNavigationGuardCore'
import { EvidenceChecklistPanel } from './EvidenceChecklistPanel'
import { HumanInspectionPanel, InspectionTimelinePanel } from './HumanInspectionPanel'
import {
  formatAppDateTime,
  formatZoneModeLabel,
  LOCKED_ASSIGNMENT_STATUSES,
  TERMINAL_ASSIGNMENT_STATUSES,
  workPackageStatusVisual,
} from './statusHelpers'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

export type WorkPackageWorkspaceTab =
  | 'overview'
  | 'planning'
  | 'evidence'
  | 'inspection'
  | 'history'

const WORKSPACE_TABS: ReadonlyArray<{ id: WorkPackageWorkspaceTab; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'planning', label: 'Planning' },
  { id: 'evidence', label: 'Evidence' },
  { id: 'inspection', label: 'Inspection' },
  { id: 'history', label: 'History' },
]

const phases = ['Planning', 'Field work', 'Photo evidence', 'Quality review', 'Disposition'] as const

function PackageLifecycle({ status }: { status: WorkPackageStatus }) {
  if (status === 'CANCELLED') return <p className="mt-3 font-semibold">Workflow closed by cancellation</p>
  const stepByState = {
    DRAFT: 0, REQUESTED: 0, RESERVED: 0, BLOCKED: 0, READY_TO_START: 1,
    IN_PROGRESS: 1, EVIDENCE_PENDING: 2, UNDER_INSPECTION: 3, REWORK_REQUIRED: 4, ACCEPTED: 4,
  } as const
  const current = stepByState[status]
  return (
    <ol aria-label="Work package lifecycle" className="package-lifecycle">
      {phases.map((phase, index) => (
        <li key={phase} aria-current={current === index ? 'step' : undefined}>
          {index === 4 && status === 'REWORK_REQUIRED' ? 'Return for correction' : phase}
        </li>
      ))}
    </ol>
  )
}

function resolveTabParam(value: string | null): WorkPackageWorkspaceTab | null {
  if (value === 'prerequisites') {
    return 'planning'
  }
  return WORKSPACE_TABS.some((tab) => tab.id === value) ? (value as WorkPackageWorkspaceTab) : null
}

function getDefaultWorkspaceTab(
  roleCode: RoleCode,
  status: WorkPackageStatus,
): WorkPackageWorkspaceTab {
  if (
    roleCode === 'QUALITY_INSPECTOR' &&
    (status === 'UNDER_INSPECTION' || status === 'ACCEPTED' || status === 'REWORK_REQUIRED')
  ) {
    return 'inspection'
  }
  if (
    roleCode === 'FIELD_ENGINEER' &&
    (status === 'IN_PROGRESS' || status === 'EVIDENCE_PENDING' || status === 'REWORK_REQUIRED')
  ) {
    return 'evidence'
  }
  if (roleCode === 'CONTRACTOR_SUPERVISOR') {
    return 'planning'
  }
  if (status === 'BLOCKED' && roleCode === 'PROJECT_ADMINISTRATOR') {
    return 'planning'
  }
  return 'overview'
}

export function WorkPackageWorkspacePage() {
  const existingGuard = useOptionalDraftNavigationGuard()
  if (existingGuard) {
    return <WorkPackageWorkspaceInner />
  }
  return (
    <DraftNavigationGuardProvider>
      <WorkPackageWorkspaceInner />
    </DraftNavigationGuardProvider>
  )
}

function WorkPackageWorkspaceInner() {
  const { projectId = '', workPackageId = '' } = useParams<{
    projectId: string
    workPackageId: string
  }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const { user } = useAuth()
  const draftGuard = useOptionalDraftNavigationGuard()
  const tabBaseId = useId()
  const tabRefs = useRef<Record<WorkPackageWorkspaceTab, HTMLButtonElement | null>>({
    overview: null,
    planning: null,
    evidence: null,
    inspection: null,
    history: null,
  })

  const isValidUuids = UUID_PATTERN.test(projectId) && UUID_PATTERN.test(workPackageId)
  const [execNotice, setExecNotice] = useState<string | null>(null)
  const [execError, setExecError] = useState<ApiError | null>(null)
  const [execGenericError, setExecGenericError] = useState<string | null>(null)
  const [assignTarget, setAssignTarget] = useState<WorkPackageRead | null>(null)
  const [reserveTarget, setReserveTarget] = useState<WorkPackageRead | null>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidUuids,
  })

  const workPackageQuery = useQuery({
    queryKey: ['work-package', projectId, workPackageId],
    queryFn: () => workPackageApi.getWorkPackage(projectId, workPackageId),
    enabled: isValidUuids && projectQuery.isSuccess,
  })

  const readinessQuery = useQuery({
    queryKey: ['work-package-readiness', projectId, workPackageId],
    queryFn: () => dependencyApi.getReadiness(projectId, workPackageId),
    enabled: isValidUuids && projectQuery.isSuccess && workPackageQuery.isSuccess,
  })

  const confirmedReservationsQuery = useQuery({
    queryKey: ['reservations', projectId, 'CONFIRMED'],
    queryFn: () => workPackageApi.listAllReservations(projectId, { status: 'CONFIRMED' }),
    enabled: isValidUuids && projectQuery.isSuccess && reserveTarget !== null,
  })

  const rawTabParam = searchParams.get('tab')
  const requestedTab = resolveTabParam(rawTabParam)
  const project = projectQuery.data
  const workPackage = workPackageQuery.data

  useEffect(() => {
    if (!project || !workPackage) {
      return
    }
    if (!requestedTab || rawTabParam === 'prerequisites') {
      const nextTab = requestedTab ?? getDefaultWorkspaceTab(project.my_role_code, workPackage.status)
      setSearchParams({ tab: nextTab }, { replace: true, state: location.state })
    }
  }, [project, workPackage, requestedTab, rawTabParam, setSearchParams, location.state])

  const activeTab: WorkPackageWorkspaceTab = useMemo(() => {
    if (requestedTab) {
      return requestedTab
    }
    if (project && workPackage) {
      return getDefaultWorkspaceTab(project.my_role_code, workPackage.status)
    }
    return 'overview'
  }, [requestedTab, project, workPackage])

  // Fetch rework reasons during REWORK_REQUIRED and active resubmission cycles so context stays clear.
  const reworkDecisionQuery = useQuery({
    queryKey: ['work-package-human-decisions', projectId, workPackageId],
    queryFn: () => workPackageApi.getInspectionDecisions(projectId, workPackageId),
    enabled:
      isValidUuids &&
      projectQuery.isSuccess &&
      (workPackage?.status === 'REWORK_REQUIRED' ||
        workPackage?.status === 'EVIDENCE_PENDING' ||
        workPackage?.status === 'UNDER_INSPECTION'),
    retry: false,
  })

  const latestRework = useMemo(() => {
    if (!reworkDecisionQuery.data || !workPackage) return null
    if (workPackage.status !== 'REWORK_REQUIRED') return null
    if (reworkDecisionQuery.data.latest_decision?.decision === 'REWORK_REQUIRED') {
      return reworkDecisionQuery.data.latest_decision
    }
    const ordered = [...(reworkDecisionQuery.data.decisions ?? [])].sort(
      (a, b) => Date.parse(b.decided_at) - Date.parse(a.decided_at),
    )
    return ordered.find((d) => d.decision === 'REWORK_REQUIRED') ?? null
  }, [reworkDecisionQuery.data, workPackage])

  // Fetch overview checklist summary only when Overview is active and evidence phase has begun.
  const overviewChecklistQuery = useQuery({
    queryKey: ['work-package-evidence-checklist', projectId, workPackageId],
    queryFn: () => workPackageApi.getEvidenceChecklist(projectId, workPackageId),
    enabled:
      isValidUuids &&
      projectQuery.isSuccess &&
      workPackageQuery.isSuccess &&
      activeTab === 'overview' &&
      (workPackage?.status === 'EVIDENCE_PENDING' ||
        workPackage?.status === 'UNDER_INSPECTION' ||
        workPackage?.status === 'REWORK_REQUIRED' ||
        workPackage?.status === 'ACCEPTED'),
  })

  // Only load the project-wide work-package list when an administrator opens Planning to add prerequisites.
  const allWorkPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, 'ALL_UNFILTERED'],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled:
      isValidUuids &&
      projectQuery.isSuccess &&
      workPackageQuery.isSuccess &&
      activeTab === 'planning' &&
      project?.my_role_code === 'PROJECT_ADMINISTRATOR',
  })

  const canQueryAssignableEngineers =
    projectQuery.isSuccess &&
    project?.status === 'ACTIVE' &&
    (project?.my_role_code === 'PROJECT_ADMINISTRATOR' ||
      project?.my_role_code === 'CONTRACTOR_SUPERVISOR')

  const assignableEngineersQuery = useQuery({
    queryKey: ['assignable-engineers', projectId],
    queryFn: () => workPackageApi.listAssignableEngineers(projectId),
    enabled: isValidUuids && canQueryAssignableEngineers,
  })

  const executionMutation = useMutation({
    mutationFn: async (action: 'start' | 'submit-for-evidence') => {
      if (action === 'start') {
        return workPackageApi.startWorkPackage(projectId, workPackageId)
      }
      return workPackageApi.submitWorkPackageForEvidence(projectId, workPackageId)
    },
    onMutate: () => {
      setExecNotice(null)
      setExecError(null)
      setExecGenericError(null)
    },
    onSuccess: (res, action) => {
      setExecNotice(
        action === 'start'
          ? 'Work started. Execution is now in progress.'
          : 'Work marked completed. Upload required completion photos under Evidence.',
      )
      void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['work-package', projectId, res.work_package_id] })
      void queryClient.invalidateQueries({
        queryKey: ['work-package-readiness', projectId, res.work_package_id],
      })
      void queryClient.invalidateQueries({
        queryKey: ['work-package-evidence-checklist', projectId, res.work_package_id],
      })
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setExecError(err)
      } else {
        setExecGenericError('Unable to update work-package execution state.')
      }
      void queryClient.invalidateQueries({ queryKey: ['work-package', projectId, workPackageId] })
      void queryClient.invalidateQueries({
        queryKey: ['work-package-readiness', projectId, workPackageId],
      })
    },
  })

  function handleSelectTab(nextTab: WorkPackageWorkspaceTab) {
    if (nextTab === activeTab) {
      return
    }
    const applyTab = () =>
      setSearchParams({ tab: nextTab }, { replace: true, state: location.state })
    if (draftGuard) {
      draftGuard.confirmNavigation(applyTab)
      return
    }
    applyTab()
  }

  if (!isValidUuids) {
    return (
      <section aria-labelledby="wp-invalid-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1 id="wp-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project and Work-Package UUID Required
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

  if (projectQuery.isPending || (projectQuery.isSuccess && workPackageQuery.isPending)) {
    return (
      <section aria-label="Loading work-package workspace" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading work-package workspace...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError || workPackageQuery.isError || !project || !workPackage) {
    const err = projectQuery.error ?? workPackageQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="wp-error-heading" className="p-4 lg:p-6">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Work Package'}
          </p>
          <h1 id="wp-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Work-Package Access Denied' : 'Work Package Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load work-package details.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link
              to={`/projects/${projectId}/coordination`}
              className="inline-flex min-h-11 items-center rounded-control border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
            >
              Back to Work &amp; Schedule
            </Link>
            {statusCode !== 403 && statusCode !== 404 && (
              <Button
                type="button"
                onClick={() => {
                  void projectQuery.refetch()
                  void workPackageQuery.refetch()
                }}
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

  const isProjectActive = project.status === 'ACTIVE'
  const isAssignedEngineer =
    isProjectActive &&
    project.my_role_code === 'FIELD_ENGINEER' &&
    Boolean(user?.id && workPackage.assigned_engineer_id === user.id)
  const canManageAssignmentRole =
    isProjectActive &&
    (project.my_role_code === 'PROJECT_ADMINISTRATOR' ||
      (project.my_role_code === 'CONTRACTOR_SUPERVISOR' &&
        Boolean(project.my_contractor_id) &&
        workPackage.contractor_id === project.my_contractor_id))
  const assignmentUiState = !canManageAssignmentRole
    ? 'hidden'
    : TERMINAL_ASSIGNMENT_STATUSES.has(workPackage.status)
      ? 'terminal'
      : LOCKED_ASSIGNMENT_STATUSES.has(workPackage.status)
        ? 'locked'
        : 'editable'
  const canManageDependencies =
    isProjectActive && project.my_role_code === 'PROJECT_ADMINISTRATOR'
  const canViewImpactGraph = project.my_role_code !== 'FIELD_ENGINEER'
  const canReserveRequestedSlot =
    isProjectActive &&
    project.my_role_code === 'CONTRACTOR_SUPERVISOR' &&
    workPackage.status === 'REQUESTED' &&
    (!project.my_contractor_id || workPackage.contractor_id === project.my_contractor_id)
  const statusBadge = workPackageStatusVisual(workPackage.status)
  const readiness = readinessQuery.isError ? null : readinessQuery.data ?? null
  const zoneModeLabel = formatZoneModeLabel(workPackage.assigned_zone_mode ?? project.zone_mode)

  const navOrigin = (location.state as { returnTo?: unknown; returnLabel?: unknown } | null) ?? null
  const backPath =
    typeof navOrigin?.returnTo === 'string' && navOrigin.returnTo.startsWith('/')
      ? navOrigin.returnTo
      : `/projects/${projectId}/coordination`
  const backLabel =
    typeof navOrigin?.returnLabel === 'string' && navOrigin.returnLabel.trim().length > 0
      ? navOrigin.returnLabel.trim()
      : 'Back to Work & Schedule'

  return (
    <div className="atlas-page flex flex-col gap-2.5 px-3 py-3 sm:gap-5 sm:px-8 sm:py-6">
      {/* Canonical Single Work-Package Header */}
      <header className="workspace-heading rounded-record border border-line-300 !p-3 sm:!px-6 sm:!py-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="hidden sm:block">
            <Breadcrumbs
              items={[
                { label: 'Projects', to: '/projects' },
                { label: project.name, to: `/projects/${projectId}` },
                { label: 'Work & Schedule', to: `/projects/${projectId}/coordination` },
                { label: workPackage.title },
              ]}
            />
          </div>
          <Link
            to={backPath}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-control border border-line-300 bg-drafting-0 px-3 text-[12.5px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-9"
          >
            <Icon name="chevronLeft" size={14} />
            {backLabel}
          </Link>
        </div>

        <div className="mt-2 flex flex-wrap items-start justify-between gap-2 sm:mt-3 sm:gap-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
              <Badge
                className={`inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${statusBadge.classes}`}
              >
                {statusBadge.label}
              </Badge>
              {!isProjectActive && (
                <Badge className="rounded-badge border border-line-300 bg-paper-100 px-2 py-0.5 text-xs font-semibold text-graphite-700">
                  Archived project read-only mode
                </Badge>
              )}
            </div>
            <h1 className="mt-1 !text-[20px] !leading-[26px] text-graphite-900 sm:!text-[30px] sm:!leading-[38px]">
              {workPackage.title}
            </h1>
            <p className="mt-0.5 text-[12.5px] text-graphite-700 sm:mt-1 sm:text-[13px]">
              {workPackage.activity_name} ·{' '}
              {workPackage.zone_code
                ? `[${workPackage.zone_code}] ${workPackage.work_zone_name}`
                : workPackage.work_zone_name}
              {zoneModeLabel ? <span className="hidden sm:inline"> · {zoneModeLabel}</span> : null}
            </p>
            <p
              className={`mt-0.5 text-[12px] text-graphite-700 sm:text-[13px] ${
                activeTab === 'evidence' ? 'hidden sm:block' : ''
              }`}
            >
              {workPackage.contractor_name} ·{' '}
              {workPackage.assigned_engineer_name ?? 'Unassigned engineer'}
              <span className="hidden sm:inline">
                {' '}·{' '}
                <span className="tabular-nums-mono text-[12.5px]">
                  {formatAppDateTime(workPackage.planned_start_at)} →{' '}
                  {formatAppDateTime(workPackage.planned_end_at)}
                </span>
              </span>
            </p>
          </div>

          <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row sm:flex-wrap sm:items-center">
            {canReserveRequestedSlot && (
              <Button
                type="button"
                variant="primary"
                onClick={() => {
                  setExecNotice(null)
                  setExecError(null)
                  setExecGenericError(null)
                  setReserveTarget(workPackage)
                }}
                className="min-h-12 w-full sm:min-h-11 sm:w-auto"
              >
                Reserve Slot
              </Button>
            )}
            {isAssignedEngineer && workPackage.status === 'READY_TO_START' && (
              <Button
                type="button"
                variant="primary"
                disabled={executionMutation.isPending}
                onClick={() => executionMutation.mutate('start')}
                className="min-h-12 w-full sm:min-h-11 sm:w-auto"
              >
                {executionMutation.isPending ? 'Starting...' : 'Start Work'}
              </Button>
            )}
            {isAssignedEngineer && workPackage.status === 'IN_PROGRESS' && (
              <ConfirmAction record={workPackage.title}
                type="button"
                variant="primary"
                disabled={executionMutation.isPending}
                onConfirm={() => executionMutation.mutate('submit-for-evidence')}
                className="min-h-12 w-full sm:min-h-11 sm:w-auto"
              >
                {executionMutation.isPending ? 'Submitting...' : 'Mark Work Completed'}
              </ConfirmAction>
            )}
            {isAssignedEngineer &&
              (workPackage.status === 'EVIDENCE_PENDING' ||
                workPackage.status === 'REWORK_REQUIRED') &&
              activeTab !== 'evidence' && (
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => handleSelectTab('evidence')}
                  className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                >
                  Open Evidence Workspace
                </Button>
              )}
            {isProjectActive &&
              project.my_role_code === 'QUALITY_INSPECTOR' &&
              workPackage.status === 'UNDER_INSPECTION' &&
              activeTab !== 'inspection' && (
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => handleSelectTab('inspection')}
                  className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                >
                  Review Submission
                </Button>
              )}
            {workPackage.status === 'BLOCKED' &&
              (project.my_role_code === 'PROJECT_ADMINISTRATOR' ||
                project.my_role_code === 'CONTRACTOR_SUPERVISOR') &&
              activeTab !== 'planning' && (
                <Button
                  type="button"
                  variant="primary"
                  onClick={() => handleSelectTab('planning')}
                  className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                >
                  Review Planning
                </Button>
              )}
            {assignmentUiState === 'editable' && (
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  setExecNotice(null)
                  setExecError(null)
                  setExecGenericError(null)
                  setAssignTarget(workPackage)
                }}
                className="min-h-11 w-full sm:w-auto"
              >
                {workPackage.status === 'REWORK_REQUIRED' || workPackage.assigned_engineer_id
                  ? 'Reassign engineer'
                  : 'Assign engineer'}
              </Button>
            )}
            {workPackage.status === 'ACCEPTED' && activeTab !== 'history' && (
              <Button
                type="button"
                variant="secondary"
                onClick={() => handleSelectTab('history')}
                className="min-h-12 w-full sm:min-h-11 sm:w-auto"
              >
                View Completion &amp; History
              </Button>
            )}
          </div>
        </div>

        {workPackage.status === 'BLOCKED' && readiness && readiness.blocking_predecessors.length > 0 && (
          <Alert
            role="status"
            className="mt-2.5 rounded-control border border-fault-rust-700 bg-fault-rust-100 p-2.5 text-[12.5px] text-graphite-900"
          >
            <strong>Blocked:</strong> Waiting for{' '}
            {readiness.blocking_predecessors.map((b) => b.title).join(', ')} to be accepted before
            work can start.
          </Alert>
        )}

        {workPackage.status === 'REWORK_REQUIRED' && activeTab !== 'evidence' && (
          reworkDecisionQuery.isPending ? (
            <Alert
              role="status"
              className="mt-2.5 rounded-control border border-line-200 bg-survey-50 p-2.5 text-[12.5px] text-graphite-700"
            >
              Loading latest inspector correction reason...
            </Alert>
          ) : reworkDecisionQuery.isError ? (
            <Alert
              role="alert"
              className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12.5px] text-hazard-crimson-700"
            >
              <span>Unable to load latest correction reason.</span>
              <Button
                type="button"
                size="compact"
                variant="danger-outline"
                onClick={() => void reworkDecisionQuery.refetch()}
              >
                Retry reason
              </Button>
            </Alert>
          ) : latestRework ? (
            <Alert
              role="status"
              className="mt-2.5 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12.5px] text-graphite-900"
            >
              <span className="font-semibold text-hazard-crimson-700">
                Corrections required ({latestRework.inspector_name}):
              </span>{' '}
              {latestRework.rework_reasons.length > 0
                ? latestRework.rework_reasons.join('; ')
                : latestRework.comments ?? 'Inspector requested corrections.'}
              {latestRework.rework_reasons.length > 0 && latestRework.comments && (
                <p className="mt-0.5 text-[12px] text-graphite-800">
                  Remarks: {latestRework.comments}
                </p>
              )}
            </Alert>
          ) : null
        )}

        {/* Task-oriented workspace navigation tabs (WAI-ARIA roving tabindex + wrapping layout without clipping) */}
        <div
          role="tablist"
          aria-label="Work package sections"
          className="mt-2.5 flex flex-wrap gap-1.5 border-t border-line-200 pt-2 sm:mt-3 sm:pt-2.5"
          onKeyDown={(e) => {
            const idx = WORKSPACE_TABS.findIndex((t) => t.id === activeTab)
            let next: WorkPackageWorkspaceTab | null = null
            if (e.key === 'ArrowRight') {
              next = WORKSPACE_TABS[(idx + 1) % WORKSPACE_TABS.length].id
            } else if (e.key === 'ArrowLeft') {
              next = WORKSPACE_TABS[(idx - 1 + WORKSPACE_TABS.length) % WORKSPACE_TABS.length].id
            } else if (e.key === 'Home') {
              next = WORKSPACE_TABS[0].id
            } else if (e.key === 'End') {
              next = WORKSPACE_TABS[WORKSPACE_TABS.length - 1].id
            }
            if (next) {
              e.preventDefault()
              handleSelectTab(next)
              const el = tabRefs.current[next]
              el?.focus()
              el?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
            }
          }}
        >
          {WORKSPACE_TABS.map((tab) => {
            const isSelected = activeTab === tab.id
            return (
              <Button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[tab.id] = el
                }}
                type="button"
                role="tab"
                id={`${tabBaseId}-tab-${tab.id}`}
                aria-selected={isSelected}
                aria-controls={`${tabBaseId}-panel-${tab.id}`}
                tabIndex={isSelected ? 0 : -1}
                onClick={(e) => {
                  handleSelectTab(tab.id)
                  e.currentTarget.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
                }}
                className={[
                  'min-h-11 flex-1 basis-[calc(33.333%-0.25rem)] whitespace-nowrap rounded-control border px-2.5 text-[12.5px] font-semibold sm:flex-none sm:basis-auto sm:px-3.5 sm:text-[13px] lg:min-h-10',
                  isSelected
                    ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                    : 'border-line-300 bg-drafting-0 text-graphite-800 hover:bg-survey-50',
                ].join(' ')}
              >
                {tab.label}
              </Button>
            )
          })}
        </div>
      </header>

      {execNotice && (
        <Alert
          role="status"
          className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-3 text-[13px] text-survey-blue-700"
        >
          {execNotice}
        </Alert>
      )}

      {(execError || execGenericError) && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] text-hazard-crimson-700"
        >
          {execError ? execError.message : execGenericError}
        </Alert>
      )}

      {/* TAB 1 — OVERVIEW */}
      {activeTab === 'overview' && (
        <div
          role="tabpanel"
          id={`${tabBaseId}-panel-overview`}
          aria-labelledby={`${tabBaseId}-tab-overview`}
          className="grid grid-cols-1 gap-4 lg:grid-cols-2"
        >
          <Card className="atlas-panel border border-line-300 bg-drafting-0 p-5">
            <h2 className="text-[16px] font-semibold text-graphite-900">Scope &amp; Progress</h2>
            <PackageLifecycle status={workPackage.status} />
            <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
              {workPackage.description || 'No additional scope notes recorded for this work package.'}
            </p>
            {overviewChecklistQuery.data && (
              <p className="mt-3 text-[13px] text-graphite-700">
                <strong className="text-graphite-900">Evidence progress:</strong>{' '}
                {overviewChecklistQuery.data.mandatory_satisfied} of{' '}
                {overviewChecklistQuery.data.mandatory_total} mandatory photos uploaded (
                {overviewChecklistQuery.data.completeness_percent}%)
              </p>
            )}
            <p className="mt-3 text-[12.5px] text-graphite-600">
              Use the tabs above to review planning readiness, evidence uploads, inspection review,
              or the audit timeline.
            </p>
          </Card>

          <Card className="atlas-panel border border-line-300 bg-drafting-0 p-5">
            <h2 className="text-[16px] font-semibold text-graphite-900">
              Readiness &amp; Coordination
            </h2>

            {readinessQuery.isPending ? (
              <p className="mt-2 text-[13px] text-graphite-700">Checking schedule readiness...</p>
            ) : readiness ? (
              <div className="mt-3 space-y-2 text-[13px] text-graphite-700">
                <p>
                  <strong className="text-graphite-900">Confirmed zone reservation:</strong>{' '}
                  {readiness.has_confirmed_reservation ? 'Yes' : 'No'}
                </p>
                {!readiness.has_confirmed_reservation && workPackage.status === 'REQUESTED' && (
                  <Alert
                    role="status"
                    className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12.5px] text-graphite-900"
                  >
                    <p>
                      This request was saved without a confirmed zone reservation because its earlier
                      schedule conflicted. Choose a clear time slot to reserve this package.
                    </p>
                    {canReserveRequestedSlot && (
                      <Button
                        type="button"
                        variant="primary"
                        size="compact"
                        className="mt-2"
                        onClick={() => {
                          setExecNotice(null)
                          setExecError(null)
                          setExecGenericError(null)
                          setReserveTarget(workPackage)
                        }}
                      >
                        Reserve Slot
                      </Button>
                    )}
                  </Alert>
                )}
                <p>
                  <strong className="text-graphite-900">Mandatory prerequisites accepted:</strong>{' '}
                  {readiness.accepted_predecessor_count} of {readiness.predecessor_count}
                </p>
                {readiness.blocking_predecessors.length > 0 && (
                  <Alert
                    role="status"
                    className="rounded-control border border-fault-rust-700 bg-fault-rust-100 p-3 text-[12.5px] text-graphite-900"
                  >
                    Waiting for {readiness.blocking_predecessors.map((item) => item.title).join(', ')}{' '}
                    to be accepted.
                  </Alert>
                )}
              </div>
            ) : (
              <p className="mt-2 text-[13px] text-graphite-700">
                Readiness summary unavailable.
              </p>
            )}
          </Card>
        </div>
      )}

      {/* TAB 2 — PLANNING */}
      {activeTab === 'planning' && (
        <div
          role="tabpanel"
          id={`${tabBaseId}-panel-planning`}
          aria-labelledby={`${tabBaseId}-tab-planning`}
          className="space-y-4"
        >
          <Card className="atlas-panel border border-line-300 bg-drafting-0 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[16px] font-semibold text-graphite-900">
                Schedule, Zone &amp; Activity Context
              </h2>
              {canReserveRequestedSlot && (
                <Button
                  type="button"
                  variant="primary"
                  size="compact"
                  onClick={() => {
                    setExecNotice(null)
                    setExecError(null)
                    setExecGenericError(null)
                    setReserveTarget(workPackage)
                  }}
                >
                  Reserve Slot
                </Button>
              )}
            </div>
            <dl className="mt-3 grid grid-cols-1 gap-3 text-[13px] sm:grid-cols-3">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-graphite-500">
                  Activity
                </dt>
                <dd className="mt-0.5 font-medium text-graphite-900">
                  {workPackage.activity_name}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-graphite-500">
                  Assigned Zone
                </dt>
                <dd className="mt-0.5 font-medium text-graphite-900">
                  {workPackage.zone_code
                    ? `[${workPackage.zone_code}] ${workPackage.work_zone_name}`
                    : workPackage.work_zone_name}{' '}
                  ({zoneModeLabel || project.zone_mode})
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-graphite-500">
                  Execution Window (IST)
                </dt>
                <dd className="mt-0.5 tabular-nums-mono text-[12.5px] font-medium text-graphite-900">
                  {formatAppDateTime(workPackage.planned_start_at)} →{' '}
                  {formatAppDateTime(workPackage.planned_end_at)}
                </dd>
              </div>
            </dl>
            {workPackage.description && (
              <p className="mt-3 border-t border-line-200 pt-2.5 text-[13px] text-graphite-700">
                <strong className="text-graphite-900">Scope:</strong> {workPackage.description}
              </p>
            )}
          </Card>

          <DependencyReadinessPanel
            projectId={projectId}
            selectedWorkPackage={workPackage}
            allWorkPackages={allWorkPackagesQuery.data?.items ?? [workPackage]}
            canManageDependencies={canManageDependencies}
            canViewImpactGraph={canViewImpactGraph}
            hidePackageHeader
            onSelectWorkPackage={(targetWpId) => {
              void navigate(`/projects/${projectId}/work-packages/${targetWpId}?tab=planning`, {
                state: location.state,
              })
            }}
          />
        </div>
      )}

      {/* TAB 3 — EVIDENCE */}
      {activeTab === 'evidence' && (
        <div
          role="tabpanel"
          id={`${tabBaseId}-panel-evidence`}
          aria-labelledby={`${tabBaseId}-tab-evidence`}
        >
          <EvidenceChecklistPanel
            projectId={projectId}
            isProjectActive={isProjectActive}
            myRoleCode={project.my_role_code}
            currentUserId={user?.id ?? null}
            selectedWorkPackage={workPackage}
            hidePackageHeader
          />
        </div>
      )}

      {/* TAB 4 — INSPECTION */}
      {activeTab === 'inspection' && (
        <div
          role="tabpanel"
          id={`${tabBaseId}-panel-inspection`}
          aria-labelledby={`${tabBaseId}-tab-inspection`}
        >
          <HumanInspectionPanel
            key={workPackage.id}
            projectId={projectId}
            isProjectActive={isProjectActive}
            myRoleCode={project.my_role_code}
            selectedWorkPackage={workPackage}
            hideTimeline
            hidePackageHeader
            onOpenWorkPackage={(targetWpId) => {
              void navigate(`/projects/${projectId}/work-packages/${targetWpId}?tab=inspection`, {
                state: location.state,
              })
            }}
          />
        </div>
      )}

      {/* TAB 5 — HISTORY */}
      {activeTab === 'history' && (
        <div
          role="tabpanel"
          id={`${tabBaseId}-panel-history`}
          aria-labelledby={`${tabBaseId}-tab-history`}
        >
          <Card className="atlas-panel border border-line-300 bg-drafting-0 p-5">
            {(project.my_role_code === 'PROJECT_ADMINISTRATOR' ||
              project.my_role_code === 'QUALITY_INSPECTOR') && (
              <div className="mb-3 flex justify-end border-b border-line-200 pb-2">
                <Link
                  to={`/projects/${projectId}/audit`}
                  className="text-[12.5px] font-semibold text-survey-blue-700 hover:underline"
                >
                  Audit trail →
                </Link>
              </div>
            )}
            <InspectionTimelinePanel
              projectId={projectId}
              workPackageId={workPackage.id}
              workZoneId={workPackage.work_zone_id}
              contractorId={workPackage.contractor_id}
            />
          </Card>
        </div>
      )}

      <AssignEngineerDialog
        projectId={projectId}
        workPackage={assignTarget}
        assignableEngineers={assignableEngineersQuery.data?.items ?? []}
        assignableEngineersLoading={assignableEngineersQuery.isPending}
        assignableEngineersError={assignableEngineersQuery.error}
        onRetryAssignableEngineers={() => void assignableEngineersQuery.refetch()}
        onClose={() => setAssignTarget(null)}
        onSuccess={(message) => setExecNotice(message)}
        onError={(err) => {
          if (err instanceof ApiError) {
            setExecError(err)
            setExecGenericError(null)
          } else {
            setExecError(null)
            setExecGenericError('Unable to update Field Engineer assignment. Please retry.')
          }
        }}
      />

      <ReserveExistingSlotDialog
        projectId={projectId}
        projectZoneMode={project.zone_mode}
        workPackage={reserveTarget}
        zoneReservations={confirmedReservationsQuery.data?.items ?? []}
        authorizedPackageIds={new Set((allWorkPackagesQuery.data?.items ?? [workPackage]).map((pkg) => pkg.id))}
        onClose={() => setReserveTarget(null)}
        onInspectPackage={(targetWpId) => {
          void navigate(`/projects/${projectId}/work-packages/${targetWpId}?tab=overview`, {
            state: location.state,
          })
        }}
        onReserved={(res) => {
          const nextStatusLabel =
            res.work_package.status === 'READY_TO_START'
              ? 'Ready to Start'
              : res.work_package.status === 'BLOCKED'
                ? 'Blocked by prerequisite'
                : 'Reserved'
          setExecError(null)
          setExecGenericError(null)
          setExecNotice(
            `Reservation confirmed for "${res.work_package.title}". Current status: ${nextStatusLabel}.`,
          )
        }}
      />
    </div>
  )
}
