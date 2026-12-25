import { projectAuditKey } from '../../services/queryKeys'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Input, Select } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { ApiError } from '../../services/apiClient'
import { auditApi } from '../../services/auditApi'
import { membershipApi } from '../../services/membershipApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import {
  appDateBoundaryToUtcIso,
  auditActionLabel,
  auditStatusLabel,
  formatAppDateTime,
  humanizeAuditSummary,
  roleLabelOrSystem,
} from '../coordination/statusHelpers'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

const DEFAULT_PAGE_SIZE = 25

function actionBadgeClasses(action: string): string {
  if (action === 'HUMAN_INSPECTION_ACCEPTED') {
    return 'border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700'
  }
  if (
    action.includes('REWORK') ||
    action.includes('BLOCKED') ||
    action.includes('CANCELLED') ||
    action.includes('DEACTIVATED')
  ) {
    return 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
  }
  return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
}

export function AuditTrailPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)

  const [workPackageFilter, setWorkPackageFilter] = useState('')
  const [actionFilter, setActionFilter] = useState('')
  const [actorFilter, setActorFilter] = useState('')
  const [submissionFilterInput, setSubmissionFilterInput] = useState('')
  const [startDateInput, setStartDateInput] = useState('')
  const [endDateInput, setEndDateInput] = useState('')
  const [offset, setOffset] = useState(0)

  const trimmedSubmission = submissionFilterInput.trim()
  const submissionUuidValid = !trimmedSubmission || UUID_PATTERN.test(trimmedSubmission)
  const dateRangeInvalid =
    Boolean(startDateInput && endDateInput && startDateInput > endDateInput)
  const filterValidationError = !submissionUuidValid
    ? 'Submission ID filter must be a valid UUID.'
    : dateRangeInvalid
      ? 'Start date must be on or before end date.'
      : null

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const canReadAudit = Boolean(
    projectQuery.data?.my_permissions.includes('audit:read'),
  )
  const canReadMemberships = Boolean(
    projectQuery.data?.my_permissions.includes('membership:read'),
  )

  const workPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, 'AUDIT_FILTER_LIST'],
    queryFn: () => workPackageApi.listWorkPackages(projectId, { limit: 200 }),
    enabled: isValidProjectUuid && canReadAudit,
  })

  const membershipsQuery = useQuery({
    queryKey: ['memberships', projectId, 'AUDIT_ACTOR_LIST'],
    queryFn: () =>
      membershipApi.list(projectId, { includeInactive: true, limit: 200 }),
    enabled: isValidProjectUuid && canReadAudit && canReadMemberships,
  })

  const auditQuery = useQuery({
    queryKey: [
      ...projectAuditKey(projectId),
      workPackageFilter,
      actionFilter,
      actorFilter,
      trimmedSubmission,
      startDateInput,
      endDateInput,
      offset,
    ],
    queryFn: () =>
      auditApi.listProjectEvents(projectId, {
        workPackageId: workPackageFilter || undefined,
        action: actionFilter || undefined,
        actorId: actorFilter || undefined,
        submissionId:
          trimmedSubmission && submissionUuidValid ? trimmedSubmission : undefined,
        startDate: startDateInput
          ? (appDateBoundaryToUtcIso(startDateInput, 'start') ?? undefined)
          : undefined,
        endDate: endDateInput
          ? (appDateBoundaryToUtcIso(endDateInput, 'end') ?? undefined)
          : undefined,
        limit: DEFAULT_PAGE_SIZE,
        offset,
      }),
    enabled:
      isValidProjectUuid &&
      projectQuery.isSuccess &&
      canReadAudit &&
      filterValidationError === null,
  })

  const workPackageTitleById = useMemo(() => {
    const map = new Map<string, string>()
    for (const wp of workPackagesQuery.data?.items ?? []) {
      map.set(wp.id, wp.title)
    }
    return map
  }, [workPackagesQuery.data])

  const actorOptions = useMemo(() => {
    const map = new Map<string, string>()
    for (const member of membershipsQuery.data?.items ?? []) {
      map.set(
        member.user_id,
        `${member.user_display_name} (${roleLabelOrSystem(member.role_code)})`,
      )
    }
    for (const ev of auditQuery.data?.items ?? []) {
      if (ev.actor_user_id && !map.has(ev.actor_user_id)) {
        const label = ev.actor_display_name
          ? `${ev.actor_display_name}${
              ev.actor_role_code ? ` (${roleLabelOrSystem(ev.actor_role_code)})` : ''
            }`
          : 'Registered user'
        map.set(ev.actor_user_id, label)
      }
    }
    if (actorFilter && !map.has(actorFilter)) {
      map.set(actorFilter, 'Selected actor')
    }
    return Array.from(map.entries()).map(([id, label]) => ({ id, label }))
  }, [membershipsQuery.data, auditQuery.data, actorFilter])

  function handleResetFilters() {
    setWorkPackageFilter('')
    setActionFilter('')
    setActorFilter('')
    setSubmissionFilterInput('')
    setStartDateInput('')
    setEndDateInput('')
    setOffset(0)
  }

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="audit-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700/40 bg-hazard-crimson-100 p-6">
          <h1 id="audit-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <p className="mt-1 text-[14px] text-graphite-700">
            The requested project identifier is malformed.
          </p>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Back to projects
          </Link>
        </Card>
      </section>
    )
  }

  if (projectQuery.isPending) {
    return (
      <section aria-label="Loading Audit Trail" className="atlas-page">
        <div role="status" aria-live="polite">
          <span className="visually-hidden">Loading project Audit Trail...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError) {
    const err = projectQuery.error
    const isForbidden = err instanceof ApiError && err.status === 403
    return (
      <section aria-labelledby="audit-access-error" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <h1 id="audit-access-error" className="text-[20px] font-semibold text-graphite-900">
            {isForbidden ? 'Audit Trail Restricted' : 'Unable to Load Project'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load project details.'}
          </p>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Alert>
      </section>
    )
  }

  const project = projectQuery.data

  if (!canReadAudit) {
    return (
      <section aria-labelledby="audit-forbidden-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <h1 id="audit-forbidden-heading" className="text-[20px] font-semibold text-graphite-900">
            Audit Trail Restricted (403)
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            Project Audit Trail access is restricted to Project Administrators and Quality
            Inspectors. Your active role is{' '}
            <span className="font-semibold">{roleLabelOrSystem(project.my_role_code)}</span>.
          </p>
          <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary mt-4">
            Back to project
          </Link>
        </Alert>
      </section>
    )
  }

  const items = auditQuery.data?.items ?? []
  const total = auditQuery.data?.total ?? 0
  const availableActions = Array.from(
    new Set([
      ...(auditQuery.data?.available_actions ?? []),
      ...(actionFilter ? [actionFilter] : []),
    ]),
  ).sort()
  const rangeStart = total === 0 ? 0 : offset + 1
  const rangeEnd = Math.min(offset + items.length, total)
  const hasPrev = offset > 0
  const hasNext = offset + items.length < total

  return (
    <section
      aria-labelledby="audit-trail-heading"
      className="atlas-page flex min-h-0 flex-1 flex-col gap-5"
    >
      <ProjectSubNav project={project} activeSection="audit" />

      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div className="min-w-0">
          <h1 id="audit-trail-heading" className="text-graphite-900">
            Audit Log
          </h1>
          <p className="mt-1 text-xs font-semibold tracking-wide text-survey-blue-700">AUDIT HISTORY — APPEND ONLY</p>
          <p className="mt-1 text-[13px] text-graphite-700">
            Append-only history of scheduling, evidence, and inspection actions for{' '}
            {project.name}.
          </p>
        </div>

        <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary">
          Project Overview
        </Link>
      </header>

      <Card
        aria-label="Audit trail filters"
        className="grid grid-cols-1 gap-3.5 border border-line-300 bg-drafting-0 p-5 sm:grid-cols-2 xl:grid-cols-3"
      >
        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-wp" className="text-xs font-bold uppercase tracking-wide text-graphite-700">
            Work Package
          </label>
          <Select
            id="audit-filter-wp"
            value={workPackageFilter}
            onChange={(e) => {
              setWorkPackageFilter(e.target.value)
              setOffset(0)
            }}
            className="text-[13px]"
          >
            <option value="">All work packages</option>
            {(workPackagesQuery.data?.items ?? []).map((wp) => (
              <option key={wp.id} value={wp.id}>
                {wp.title} ({wp.status.toLowerCase().replaceAll('_', ' ')})
              </option>
            ))}
          </Select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-action" className="text-xs font-bold uppercase tracking-wide text-graphite-700">
            Action
          </label>
          <Select
            id="audit-filter-action"
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value)
              setOffset(0)
            }}
            className="text-[13px]"
          >
            <option value="">All actions</option>
            {availableActions.map((act) => (
              <option key={act} value={act}>
                {auditActionLabel(act)}
              </option>
            ))}
          </Select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-actor" className="text-xs font-bold uppercase tracking-wide text-graphite-700">
            Actor
          </label>
          <Select
            id="audit-filter-actor"
            value={actorFilter}
            onChange={(e) => {
              setActorFilter(e.target.value)
              setOffset(0)
            }}
            className="text-[13px]"
          >
            <option value="">All actors</option>
            {actorOptions.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </Select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-submission" className="text-xs font-bold uppercase tracking-wide text-graphite-700">
            Submission ID
          </label>
          <Input
            id="audit-filter-submission"
            type="text"
            value={submissionFilterInput}
            placeholder="Optional submission UUID"
            onChange={(e) => {
              setSubmissionFilterInput(e.target.value)
              setOffset(0)
            }}
            className="text-[13px]"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-start" className="text-xs font-bold uppercase tracking-wide text-graphite-700">
            Start Date (IST)
          </label>
          <Input
            id="audit-filter-start"
            type="date"
            value={startDateInput}
            onChange={(e) => {
              setStartDateInput(e.target.value)
              setOffset(0)
            }}
            className="text-[13px]"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-end" className="text-xs font-bold uppercase tracking-wide text-graphite-700">
            End Date (IST)
          </label>
          <div className="flex gap-2">
            <Input
              id="audit-filter-end"
              type="date"
              value={endDateInput}
              onChange={(e) => {
                setEndDateInput(e.target.value)
                setOffset(0)
              }}
              className="min-w-0 flex-1 text-[13px]"
            />
            <Button
              type="button"
              onClick={handleResetFilters}
              variant="secondary"
              className="shrink-0"
            >
              Reset
            </Button>
          </div>
        </div>
      </Card>

      {filterValidationError && (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-3.5 py-2.5 text-[13px] font-medium text-hazard-crimson-700"
        >
          {filterValidationError}
        </Alert>
      )}

      {auditQuery.isPending && filterValidationError === null && (
        <div role="status" aria-label="Loading chronological audit events">
          <span className="visually-hidden">Loading chronological audit events...</span>
          <CardListSkeleton cards={3} />
        </div>
      )}

      {auditQuery.isError && (
        <Alert
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
        >
          <span>
            {auditQuery.error instanceof ApiError
              ? auditQuery.error.message
              : 'Unable to retrieve project audit events.'}
          </span>
          <Button type="button" onClick={() => void auditQuery.refetch()} variant="danger-outline">
            <Icon name="refresh" size={14} />
            <span>Retry</span>
          </Button>
        </Alert>
      )}

      {!auditQuery.isPending && !auditQuery.isError && filterValidationError === null && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-300 bg-drafting-0 px-4 py-2.5 text-[12.5px] text-graphite-700">
            <span className="tabular-nums-mono">
              Showing {rangeStart}–{rangeEnd} of {total} audit event(s)
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                disabled={!hasPrev}
                onClick={() => setOffset((prev) => Math.max(0, prev - DEFAULT_PAGE_SIZE))}
                variant="secondary"
              >
                Previous
              </Button>
              <Button
                type="button"
                disabled={!hasNext}
                onClick={() => setOffset((prev) => prev + DEFAULT_PAGE_SIZE)}
                variant="secondary"
              >
                Next
              </Button>
            </div>
          </div>

          {items.length === 0 ? (
            <Card className="border border-line-200 bg-drafting-0 p-8 text-center text-[14px] text-graphite-700">
              No audit events matched the selected filters.
            </Card>
          ) : (
            <ol className="audit-ledger flex flex-col gap-3" aria-label="Audit events list">
              {items.map((ev) => {
                const wpTitle = ev.work_package_id
                  ? workPackageTitleById.get(ev.work_package_id)
                  : undefined
                return (
                  <li
                    key={ev.id}
                    className="ui-card border border-line-300 bg-drafting-0 p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge className={`border ${actionBadgeClasses(ev.action)}`}>
                          {auditActionLabel(ev.action)}
                        </Badge>
                        {(ev.previous_status || ev.new_status) && (
                          <Badge className="border border-line-200 bg-survey-50 text-graphite-800">
                            {ev.previous_status ? `${auditStatusLabel(ev.previous_status)} → ` : ''}
                            {ev.new_status ? auditStatusLabel(ev.new_status) : ''}
                          </Badge>
                        )}
                      </div>
                      <span className="tabular-nums text-[12px] text-graphite-600">
                        {formatAppDateTime(ev.occurred_at)}
                      </span>
                    </div>

                    <p className="mt-2.5 text-[14px] font-semibold text-graphite-900">
                      {humanizeAuditSummary(ev.summary)}
                    </p>

                    <div className="mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-[12.5px] text-graphite-700">
                      <div>
                        <span className="font-semibold text-graphite-800">Recorded by: </span>
                        <span>{ev.actor_display_name ?? 'System'}</span>
                        {ev.actor_role_code && (
                          <span className="ml-1 text-graphite-600">
                            ({roleLabelOrSystem(ev.actor_role_code)})
                          </span>
                        )}
                      </div>
                      {ev.work_package_id && (
                        <div>
                          <span className="font-semibold text-graphite-800">Work package: </span>
                          <Link
                            to={`/projects/${projectId}/work-packages/${ev.work_package_id}`}
                            className="font-semibold text-survey-blue-700 hover:underline"
                          >
                            {wpTitle ?? 'Open work package'}
                          </Link>
                        </div>
                      )}
                    </div>

                    {ev.reason && (
                      <p className="mt-2.5 rounded-control border border-line-200 bg-paper-100 px-3 py-2 text-[12.5px] text-graphite-900">
                        <span className="font-semibold">Recorded reason: </span>
                        {ev.reason}
                      </p>
                    )}

                    <TechnicalDetails label="Technical audit details" className="mt-3">
                      <dl className="grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
                        <div>
                          <dt className="text-xs font-semibold text-graphite-600">Action code</dt>
                          <dd className="tabular-nums-mono text-xs text-graphite-900">
                            {ev.action}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs font-semibold text-graphite-600">Target entity</dt>
                          <dd className="break-all tabular-nums-mono text-xs text-graphite-900">
                            {ev.entity_type}
                            {ev.entity_id ? ` · ${ev.entity_id}` : ''}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs font-semibold text-graphite-600">Request ID</dt>
                          <dd className="break-all tabular-nums-mono text-xs text-graphite-700">
                            {ev.request_id ?? 'Unavailable'}
                          </dd>
                        </div>
                        {ev.actor_user_id && (
                          <div>
                            <dt className="text-xs font-semibold text-graphite-600">Actor ID</dt>
                            <dd className="break-all tabular-nums-mono text-xs text-graphite-700">
                              {ev.actor_user_id}
                            </dd>
                          </div>
                        )}
                        {ev.work_package_id && (
                          <div>
                            <dt className="text-xs font-semibold text-graphite-600">Work Package ID</dt>
                            <dd className="break-all tabular-nums-mono text-xs text-graphite-700">
                              {ev.work_package_id}
                            </dd>
                          </div>
                        )}
                        {ev.submission_id && (
                          <div>
                            <dt className="text-xs font-semibold text-graphite-600">Submission ID</dt>
                            <dd className="break-all tabular-nums-mono text-xs text-graphite-700">
                              {ev.submission_id}
                            </dd>
                          </div>
                        )}
                        {ev.human_decision_id && (
                          <div>
                            <dt className="text-xs font-semibold text-graphite-600">Decision ID</dt>
                            <dd className="break-all tabular-nums-mono text-xs text-graphite-700">
                              {ev.human_decision_id}
                            </dd>
                          </div>
                        )}
                      </dl>

                      {Object.keys(ev.details).length > 0 && (
                        <div className="mt-3">
                          <p className="text-xs font-semibold text-graphite-600">
                            Event metadata payload
                          </p>
                          <pre className="mt-1 overflow-x-auto rounded-control border border-line-200 bg-drafting-0 p-2.5 tabular-nums-mono text-xs text-graphite-900">
                            {JSON.stringify(ev.details, null, 2)}
                          </pre>
                        </div>
                      )}
                    </TechnicalDetails>
                  </li>
                )
              })}
            </ol>
          )}

          {total > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-300 bg-drafting-0 px-4 py-2.5 text-[12.5px] text-graphite-700">
              <span className="tabular-nums-mono">
                Showing {rangeStart}–{rangeEnd} of {total} audit event(s)
              </span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  disabled={!hasPrev}
                  onClick={() => setOffset((prev) => Math.max(0, prev - DEFAULT_PAGE_SIZE))}
                  variant="secondary"
                >
                  Previous
                </Button>
                <Button
                  type="button"
                  disabled={!hasNext}
                  onClick={() => setOffset((prev) => prev + DEFAULT_PAGE_SIZE)}
                  variant="secondary"
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  )
}
