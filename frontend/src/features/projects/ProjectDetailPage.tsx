import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { Icon } from '../../components/ui/Icon'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  Input,
  Textarea,
} from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { useToast } from '../../components/ui/ToastProvider'
import { ProjectZoneModeControl } from '../../components/zones/ProjectZoneModeControl'
import { ApiError } from '../../services/apiClient'
import { activityApi } from '../../services/activityApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type { ProjectDetailResponse } from '../../types/project'
import { formatAppDateTime } from '../../utils/dateTime'
import { computeCompatibilityPairSummary } from '../activities/compatibilityUtils'
import {
  computeProjectOverviewMetrics,
  formatZoneModeLabel,
  pluralize,
  roleLabelOrSystem,
  workPackageStatusVisual,
} from '../coordination/statusHelpers'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

interface EditProjectFormProps {
  project: ProjectDetailResponse
  onSaved: (updated: ProjectDetailResponse) => void
  onRequestArchive: () => void
}

function EditProjectForm({
  project,
  onSaved,
  onRequestArchive,
}: EditProjectFormProps) {
  const { pushToast } = useToast()
  const [name, setName] = useState(project.name)
  const [description, setDescription] = useState(project.description ?? '')
  const [nameError, setNameError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const nameRef = useRef<HTMLInputElement>(null)

  const updateMutation = useMutation({
    mutationFn: () =>
      projectApi.update(project.id, {
        name: name.trim(),
        description: description.trim() ? description.trim() : null,
      }),
    onSuccess: (updated) => {
      setNameError(null)
      setFormError(null)
      onSaved(updated)
      pushToast({
        tone: 'success',
        title: 'Project details saved',
        description: `Updated metadata for ${updated.name}.`,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to update project metadata.'
      setFormError(msg)
      pushToast({ tone: 'error', title: 'Update failed', description: msg })
    },
  })

  function validateName(val: string): string | null {
    const trimmed = val.trim()
    if (!trimmed) {
      return 'Project name is required.'
    }
    if (trimmed.length > 200) {
      return 'Project name must be at most 200 characters.'
    }
    return null
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    const err = validateName(name)
    setNameError(err)
    if (err) {
      nameRef.current?.focus()
      return
    }
    updateMutation.mutate()
  }

  return (
    <Card className="border border-line-300 bg-drafting-0 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-200 pb-4">
        <div>
          <h2 id="edit-project-heading" className="text-graphite-900">
            Project Administration
          </h2>
          <p className="mt-0.5 text-[13px] text-graphite-700">
            Update permitted project metadata or initiate safe archival.
          </p>
        </div>

        <Button type="button" onClick={onRequestArchive} variant="danger-outline">
          Archive project
        </Button>
      </div>

      {formError && (
        <Alert
          role="alert"
          className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
        >
          {formError}
        </Alert>
      )}

      <form
        onSubmit={handleSubmit}
        noValidate
        aria-labelledby="edit-project-heading"
        className="mt-4 space-y-4"
      >
        <div>
          <label
            htmlFor="project-name-input"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Project name <span aria-hidden="true">*</span>
          </label>
          <Input
            ref={nameRef}
            id="project-name-input"
            name="name"
            type="text"
            maxLength={200}
            required
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              if (nameError) setNameError(null)
            }}
            onBlur={() => {
              if (name) setNameError(validateName(name))
            }}
            aria-invalid={nameError ? 'true' : 'false'}
            aria-describedby={nameError ? 'project-name-error' : undefined}
            className="mt-1 block w-full"
          />
          {nameError && (
            <p id="project-name-error" className="mt-1 text-[12px] text-hazard-crimson-700">
              {nameError}
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor="project-description-input"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Description
          </label>
          <Textarea
            id="project-description-input"
            name="description"
            rows={3}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="mt-1 block w-full"
          />
        </div>

        <Button type="submit" disabled={updateMutation.isPending} variant="primary">
          {updateMutation.isPending ? 'Saving changes...' : 'Save project details'}
        </Button>
      </form>
    </Card>
  )
}

export function ProjectDetailPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()
  const { pushToast } = useToast()

  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false)
  const archiveDialogRef = useRef<HTMLDialogElement>(null)
  const actionErrorRef = useRef<HTMLDivElement>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const canReadWorkPackages = Boolean(
    projectQuery.data?.my_permissions.includes('work_package:read'),
  )

  const canManageForQueries = Boolean(
    projectQuery.data?.my_permissions.includes('project:manage'),
  )

  const workPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, 'overview'],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess && canReadWorkPackages,
  })

  const reservationsQuery = useQuery({
    queryKey: ['reservations', projectId, 'CONFIRMED'],
    queryFn: () => workPackageApi.listAllReservations(projectId, { status: 'CONFIRMED' }),
    enabled:
      isValidProjectUuid &&
      projectQuery.isSuccess &&
      canManageForQueries &&
      projectQuery.data.status === 'ACTIVE' &&
      (projectQuery.data.my_permissions.includes('work_package:read') ||
        projectQuery.data.my_permissions.includes('reservation:read')),
  })

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId],
    queryFn: () => activityApi.listActivities(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess && canManageForQueries,
    retry: false,
  })

  const compatibilityRulesQuery = useQuery({
    queryKey: ['activity-compatibility', projectId],
    queryFn: () => activityApi.listCompatibilityRules(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess && canManageForQueries,
    retry: false,
  })

  useEffect(() => {
    const dialog = archiveDialogRef.current
    if (!dialog) {
      return
    }
    if (archiveConfirmOpen) {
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
  }, [archiveConfirmOpen])

  const archiveMutation = useMutation({
    mutationFn: () => projectApi.archive(projectId),
    onSuccess: (updated) => {
      setArchiveConfirmOpen(false)
      setActionError(null)
      setStatusMessage(`Archived project '${updated.name}'.`)
      queryClient.setQueryData(['project', projectId], updated)
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
      pushToast({
        tone: 'info',
        title: 'Project archived',
        description: `${updated.name} is now in read-only archival mode.`,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to archive project.'
      setArchiveConfirmOpen(false)
      setStatusMessage(null)
      setActionError(msg)
      window.setTimeout(() => {
        actionErrorRef.current?.focus()
        actionErrorRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
      }, 0)
    },
  })

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="project-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700 bg-hazard-crimson-100 p-6">
          <h1 id="project-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  if (projectQuery.isPending) {
    return (
      <section aria-label="Loading project" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project details...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError) {
    const err = projectQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="project-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Error Loading Project'}
          </p>
          <h1 id="project-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Project Access Denied' : 'Project Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load project.'}
          </p>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Alert>
      </section>
    )
  }

  const project = projectQuery.data
  const canManageProject = project.my_permissions.includes('project:manage')
  const canReadCoordination =
    project.my_permissions.includes('work_package:read') ||
    project.my_permissions.includes('reservation:read')

  const workPackages = workPackagesQuery.isSuccess ? workPackagesQuery.data.items : null
  const metrics = workPackages ? computeProjectOverviewMetrics(workPackages) : null
  const activePackageCount = metrics?.activeFieldWork ?? null
  const blockedPackageCount = metrics?.blocked ?? null
  const awaitingInspectionCount = metrics?.awaitingInspection ?? null
  const reworkPackageCount = metrics?.reworkRequired ?? null
  const acceptedPackageCount = metrics?.accepted ?? null
  const activeDenominatorCount = metrics?.activeDenominator ?? 0
  const cancelledPackageCount = metrics?.cancelled ?? 0
  const completionPct = metrics?.completionPct ?? 0
  const openPackageCount = metrics?.totalOpen ?? null
  const blockingWorkPackages = workPackages
    ? workPackages.filter((wp) => wp.status !== 'ACCEPTED' && wp.status !== 'CANCELLED')
    : []
  const blockingWpIds = new Set(blockingWorkPackages.map((wp) => wp.id))
  const blockingReservations = (reservationsQuery.data?.items ?? []).filter(
    (res) => res.status === 'CONFIRMED' && (!workPackages || blockingWpIds.has(res.work_package_id)),
  )
  const attentionPackages = workPackages
    ? workPackages
        .filter((wp) =>
          ['BLOCKED', 'REWORK_REQUIRED', 'REQUESTED', 'UNDER_INSPECTION'].includes(wp.status),
        )
        .slice(0, 4)
    : []
  const ruleSummary =
    canManageProject && activitiesQuery.data && compatibilityRulesQuery.data
      ? computeCompatibilityPairSummary(
          activitiesQuery.data.items,
          compatibilityRulesQuery.data.items,
        )
      : null
  const unconfiguredRulePairsCount = ruleSummary?.totalUnconfigured ?? 0

  return (
    <section
      aria-labelledby="project-detail-heading"
      className="atlas-page flex flex-1 flex-col gap-5"
    >
      <ProjectSubNav project={project} activeSection="overview" />

      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div className="min-w-0">
          <h1 id="project-detail-heading" className="text-graphite-900">
            {project.name}
          </h1>
          <p className="mt-1 max-w-2xl text-[14px] leading-[22px] text-graphite-700">
            {project.description || 'Operational coordination and field verification overview.'}
          </p>
        </div>
        {canReadCoordination && (
          <Link
            to={`/projects/${project.id}/coordination`}
            className="ui-button ui-button--primary shrink-0"
          >
            <Icon name="sliders" size={16} />
            <span>Open Work &amp; Schedule</span>
          </Link>
        )}
      </header>

      {canReadWorkPackages && workPackagesQuery.isSuccess && workPackages && (
        <section aria-label="Operational summary" className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Link
            to={`/projects/${project.id}/coordination?tab=packages`}
            className="rounded-record border border-line-200 bg-drafting-0 p-4 transition-colors hover:border-survey-blue-700"
          >
            <p className="text-[12px] font-semibold text-graphite-600">Work packages</p>
            <p className="mt-1 text-[24px] font-semibold tabular-nums text-graphite-900">
              {workPackages.length}
            </p>
            <p className="mt-0.5 text-[12px] text-graphite-600">
              {activePackageCount} in active field work
            </p>
          </Link>
          <Link
            to={`/projects/${project.id}/coordination?tab=packages&status=BLOCKED`}
            className="rounded-record border border-line-200 bg-drafting-0 p-4 transition-colors hover:border-survey-blue-700"
          >
            <p className="text-[12px] font-semibold text-graphite-600">Blocked</p>
            <p className="mt-1 text-[24px] font-semibold tabular-nums text-graphite-900">
              {blockedPackageCount}
            </p>
            <p className="mt-0.5 text-[12px] text-graphite-600">Waiting on prerequisite or slot</p>
          </Link>
          <Link
            to={`/projects/${project.id}/coordination?tab=packages&status=UNDER_INSPECTION`}
            className="rounded-record border border-line-200 bg-drafting-0 p-4 transition-colors hover:border-survey-blue-700"
          >
            <p className="text-[12px] font-semibold text-graphite-600">Awaiting inspection</p>
            <p className="mt-1 text-[24px] font-semibold tabular-nums text-graphite-900">
              {awaitingInspectionCount}
            </p>
            <p className="mt-0.5 text-[12px] text-graphite-600">Submitted for Quality Inspector review</p>
          </Link>
          <Link
            to={`/projects/${project.id}/coordination?tab=packages&status=REWORK_REQUIRED`}
            className="rounded-record border border-line-200 bg-drafting-0 p-4 transition-colors hover:border-survey-blue-700"
          >
            <p className="text-[12px] font-semibold text-graphite-600">Corrections required</p>
            <p className="mt-1 text-[24px] font-semibold tabular-nums text-graphite-900">
              {reworkPackageCount}
            </p>
            <p className="mt-0.5 text-[12px] text-graphite-600">Returned for rework</p>
          </Link>
          <Link
            to={`/projects/${project.id}/coordination?tab=packages&status=ACCEPTED`}
            className="rounded-record border border-line-200 bg-drafting-0 p-4 transition-colors hover:border-survey-blue-700"
          >
            <p className="text-[12px] font-semibold text-graphite-600">Accepted work packages</p>
            <p className="mt-1 text-[24px] font-semibold tabular-nums text-approval-pine-700">
              {acceptedPackageCount}
              {activeDenominatorCount > 0 && (
                <span className="ml-1.5 text-[14px] font-medium text-graphite-600">
                  / {activeDenominatorCount} ({completionPct}%)
                </span>
              )}
            </p>
            <div
              role="progressbar"
              aria-label="Project work acceptance progress"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={completionPct}
              className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-paper-100"
            >
              <div
                className={`h-full transition-all ${
                  activeDenominatorCount > 0 && completionPct === 100
                    ? 'bg-approval-pine-700'
                    : 'bg-survey-blue-700'
                }`}
                style={{ width: `${completionPct}%` }}
              />
            </div>
            <p className="mt-1.5 text-[12px] text-graphite-600">
              {workPackages.length === 0
                ? 'No work packages yet'
                : activeDenominatorCount === 0
                  ? `No active work packages (${pluralize(cancelledPackageCount, 'cancelled package')})`
                  : `${acceptedPackageCount} of ${activeDenominatorCount} active accepted${
                      cancelledPackageCount > 0
                        ? ` · excludes ${cancelledPackageCount} cancelled`
                        : ''
                    }`}
            </p>
          </Link>
        </section>
      )}

      {canManageProject &&
        project.status === 'ACTIVE' &&
        workPackagesQuery.isSuccess &&
        workPackages?.length === 0 && (
          <Card className="border border-survey-blue-700/40 bg-survey-blue-100/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-semibold text-graphite-900">
                  Initial Project Setup Sequence
                </h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Set up{' '}
                  <span className="font-semibold text-graphite-900">
                    Contractors → Team Members → Activity Rules → Evidence Checklists → Work Zones
                  </span>{' '}
                  before scheduling work.
                </p>
              </div>
              <Link
                to={
                  project.active_contractor_count === 0
                    ? `/projects/${project.id}/contractors`
                    : (project.active_member_count ?? 0) <= 1
                      ? `/projects/${project.id}/members`
                      : `/projects/${project.id}/work-zones`
                }
                className="ui-button ui-button--primary ui-button--compact shrink-0"
              >
                {project.active_contractor_count === 0
                  ? 'Register Contractors'
                  : (project.active_member_count ?? 0) <= 1
                    ? 'Assign Team Members'
                    : 'Manage Work Zones'}
              </Link>
            </div>
          </Card>
        )}

      {((canReadWorkPackages && workPackagesQuery.isSuccess && attentionPackages.length > 0) ||
        (canManageProject && unconfiguredRulePairsCount > 0)) && (
        <Card className="border border-line-300 bg-drafting-0 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-3">
            <div>
              <h2 className="text-graphite-900">Needs Attention</h2>
              <p className="text-[13px] text-graphite-600">
                Work packages or configuration items requiring action.
              </p>
            </div>
            <Link
              to={`/projects/${project.id}/coordination`}
              className="text-[13px] font-semibold text-survey-blue-700 hover:underline"
            >
              View all in Work &amp; Schedule
            </Link>
          </div>
          <ul className="divide-y divide-line-200">
            {canManageProject && ruleSummary && ruleSummary.totalUnconfigured > 0 && (
              <li className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-3 last:pb-0">
                <div className="min-w-0">
                  <p className="text-[14px] font-semibold text-graphite-900">
                    {ruleSummary.totalUnconfigured} activity compatibility{' '}
                    {ruleSummary.totalUnconfigured === 1 ? 'pair needs' : 'pairs need'} configuration
                  </p>
                  <p className="text-[12px] text-graphite-600">
                    {ruleSummary.crossUnconfigured} cross-activity and {ruleSummary.selfUnconfigured}{' '}
                    same-activity {ruleSummary.totalUnconfigured === 1 ? 'pair lacks' : 'pairs lack'}{' '}
                    a rule (overlapping schedules fail closed until configured).
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge className="border border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700">
                    Unconfigured ({ruleSummary.totalUnconfigured})
                  </Badge>
                  <Link
                    to={`/projects/${project.id}/activities`}
                    className="ui-button ui-button--secondary ui-button--compact"
                  >
                    Configure rules
                  </Link>
                </div>
              </li>
            )}
            {attentionPackages.map((wp) => {
              const statusVisual = workPackageStatusVisual(wp.status)
              return (
                <li
                  key={wp.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-3 last:pb-0"
                >
                  <div className="min-w-0">
                    <Link
                      to={`/projects/${project.id}/work-packages/${wp.id}`}
                      className="text-[14px] font-semibold text-graphite-900 hover:text-survey-blue-700 hover:underline"
                    >
                      {wp.title}
                    </Link>
                    <p className="text-[12px] text-graphite-600">
                      {wp.activity_name} · {wp.work_zone_name} · {wp.contractor_name}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge className={`border ${statusVisual.classes}`}>{statusVisual.label}</Badge>
                    <Link
                      to={`/projects/${project.id}/work-packages/${wp.id}`}
                      className="ui-button ui-button--secondary ui-button--compact"
                    >
                      Open
                    </Link>
                  </div>
                </li>
              )
            })}
          </ul>
        </Card>
      )}

      {statusMessage && (
        <Alert
          role="status"
          className="border border-survey-blue-700 bg-survey-blue-100 px-3.5 py-2.5 text-[13px] text-survey-blue-700"
        >
          {statusMessage}
        </Alert>
      )}

      {actionError && (
        <Alert
          ref={actionErrorRef}
          tabIndex={-1}
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-3.5 py-3 text-[13px] text-hazard-crimson-700"
        >
          <p className="font-semibold">{actionError}</p>
          {(blockingWorkPackages.length > 0 || blockingReservations.length > 0) && (
            <div className="mt-2 space-y-1 text-[12.5px] text-graphite-900">
              {blockingWorkPackages.length > 0 && (
                <p>
                  Open work packages blocking archive ({blockingWorkPackages.length}):{' '}
                  {blockingWorkPackages
                    .slice(0, 4)
                    .map((wp) => `${wp.title} (${workPackageStatusVisual(wp.status).label})`)
                    .join(', ')}
                  {blockingWorkPackages.length > 4
                    ? `, and ${blockingWorkPackages.length - 4} more`
                    : ''}
                  .
                </p>
              )}
              {blockingReservations.length > 0 && (
                <p>
                  Confirmed reservations still active ({blockingReservations.length}).
                </p>
              )}
            </div>
          )}
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="border border-line-300 bg-drafting-0 p-6">
          <h2 className="text-graphite-900">Project Summary</h2>

          <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
            {project.description || 'No project description recorded.'}
          </p>

          <dl className="mt-4 grid grid-cols-1 gap-3 rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Your role</dt>
              <dd className="mt-0.5 font-medium text-graphite-900">
                {roleLabelOrSystem(project.my_role_code)}
              </dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Active contractors</dt>
              <dd className="mt-0.5 tabular-nums text-graphite-900">
                {project.active_contractor_count}
              </dd>
            </div>
            {project.active_member_count !== null && (
              <div>
                <dt className="text-[12px] font-semibold text-graphite-700">Active team members</dt>
                <dd className="mt-0.5 tabular-nums text-graphite-900">
                  {project.active_member_count}
                </dd>
              </div>
            )}
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Zone mode</dt>
              <dd className="mt-0.5 font-medium text-graphite-900">
                {formatZoneModeLabel(project.zone_mode ?? 'DYNAMIC')} zones
              </dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Last updated</dt>
              <dd className="mt-0.5 text-[13px] text-graphite-700">
                {formatAppDateTime(project.updated_at)}
              </dd>
            </div>
          </dl>

          <TechnicalDetails label="Technical project details" className="mt-4">
            <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-[11px] font-semibold text-graphite-600">Project ID</dt>
                <dd className="break-all tabular-nums-mono text-[12px] text-graphite-800">
                  {project.id}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] font-semibold text-graphite-600">Created</dt>
                <dd className="tabular-nums-mono text-[12px] text-graphite-800">
                  {formatAppDateTime(project.created_at)}
                </dd>
              </div>
              {project.my_contractor_id && (
                <div className="sm:col-span-2">
                  <dt className="text-[11px] font-semibold text-graphite-600">
                    Assigned contractor ID
                  </dt>
                  <dd className="break-all tabular-nums-mono text-[12px] text-graphite-800">
                    {project.my_contractor_id}
                  </dd>
                </div>
              )}
            </dl>
          </TechnicalDetails>
        </Card>

        {canManageProject && project.status === 'ACTIVE' && (
          <div className="space-y-4">
            <Card className="border border-line-300 bg-drafting-0 p-6">
              <div className="border-b border-line-200 pb-3">
                <h2 className="text-graphite-900">Zone Management Mode</h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Switch between editable Dynamic Zones and fixed Static Zones. Both datasets and
                  historical assignments remain preserved across switches.
                </p>
              </div>
              <div className="mt-4">
                <ProjectZoneModeControl
                  projectId={project.id}
                  projectName={project.name}
                  currentMode={project.zone_mode ?? 'DYNAMIC'}
                  canManage={canManageProject}
                  isProjectActive={project.status === 'ACTIVE'}
                  onModeSwitched={(res) => {
                    setStatusMessage(
                      `Switched zone management mode from ${res.previous_mode} to ${res.current_mode}.`,
                    )
                  }}
                />
              </div>
            </Card>

            <EditProjectForm
              key={`${project.id}-${project.updated_at}`}
              project={project}
              onSaved={(updated) => {
                queryClient.setQueryData(['project', projectId], updated)
                void queryClient.invalidateQueries({ queryKey: ['projects'] })
                setStatusMessage(`Updated metadata for project '${updated.name}'.`)
              }}
              onRequestArchive={() => setArchiveConfirmOpen(true)}
            />
          </div>
        )}

        {project.status === 'ARCHIVED' && (
          <Card className="border border-line-300 bg-survey-50 p-6">
            <h2 className="text-[16px] font-semibold text-graphite-900">
              Archived Read-Only State
            </h2>
            <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
              This project is archived. Historical memberships, contractor associations, and
              operational audit records remain readable while configuration mutations are locked.
            </p>
          </Card>
        )}
      </div>

      <Dialog
        ref={archiveDialogRef}
        aria-labelledby="archive-project-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setArchiveConfirmOpen(false)
        }}
        className="m-auto w-full max-w-md"
      >
        {archiveConfirmOpen && (
          <div>
            <h2
              id="archive-project-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              Archive Project?
            </h2>
            <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
              Archiving <strong>{project.name}</strong> transitions the project to read-only
              status while preserving all historical memberships, contractor associations, work
              records, and audit events. Archiving succeeds only when no open work packages or
              confirmed reservations remain.
            </p>
            {(blockingWorkPackages.length > 0 ||
              blockingReservations.length > 0 ||
              (openPackageCount !== null && openPackageCount > 0)) && (
              <Alert
                role="status"
                className="mt-3 rounded-control border border-fault-rust-700 bg-fault-rust-100 p-3 text-[12.5px] text-graphite-900"
              >
                <p className="font-semibold text-fault-rust-700">
                  Archival blockers currently active
                </p>
                <p className="mt-1">
                  Resolve open work packages and release confirmed zone reservations before
                  archiving:
                </p>
                {blockingWorkPackages.length > 0 && (
                  <ul className="mt-2 space-y-1 border-t border-fault-rust-700/20 pt-2">
                    {blockingWorkPackages.slice(0, 5).map((wp) => (
                      <li key={wp.id} className="flex flex-wrap items-center justify-between gap-2">
                        <Link
                          to={`/projects/${project.id}/work-packages/${wp.id}`}
                          onClick={() => setArchiveConfirmOpen(false)}
                          className="font-semibold text-survey-blue-700 hover:underline"
                        >
                          {wp.title}
                        </Link>
                        <span className="text-[11.5px] font-medium text-graphite-700">
                          {workPackageStatusVisual(wp.status).label}
                        </span>
                      </li>
                    ))}
                    {blockingWorkPackages.length > 5 && (
                      <li className="text-[11.5px] text-graphite-700">
                        + {blockingWorkPackages.length - 5} more open work package
                        {blockingWorkPackages.length - 5 === 1 ? '' : 's'}
                      </li>
                    )}
                  </ul>
                )}
                {blockingReservations.length > 0 && (
                  <p className="mt-2 border-t border-fault-rust-700/20 pt-1.5 text-[12px] text-graphite-800">
                    Active confirmed reservations: {blockingReservations.length} (
                    {blockingReservations
                      .slice(0, 2)
                      .map((r) => `${r.work_zone_name} · ${formatAppDateTime(r.start_at)}`)
                      .join('; ')}
                    {blockingReservations.length > 2 ? '; ...' : ''})
                  </p>
                )}
              </Alert>
            )}
            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => setArchiveConfirmOpen(false)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={archiveMutation.isPending}
                onClick={() => archiveMutation.mutate()}
                variant="danger"
              >
                {archiveMutation.isPending ? 'Archiving...' : 'Confirm archive'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
