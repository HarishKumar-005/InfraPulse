import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../../services/apiClient'
import { auditApi } from '../../services/auditApi'
import { membershipApi } from '../../services/membershipApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { appDateBoundaryToUtcIso, formatAppDateTime } from '../coordination/statusHelpers'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

const DEFAULT_PAGE_SIZE = 25

function actionBadgeClasses(action: string): string {
  if (action.includes('ACCEPTED')) {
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
      'project-audit-events',
      projectId,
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
      map.set(member.user_id, `${member.user_display_name} (${member.role_code})`)
    }
    for (const ev of auditQuery.data?.items ?? []) {
      if (ev.actor_user_id && !map.has(ev.actor_user_id)) {
        const label = ev.actor_display_name
          ? `${ev.actor_display_name}${ev.actor_role_code ? ` (${ev.actor_role_code})` : ''}`
          : ev.actor_user_id
        map.set(ev.actor_user_id, label)
      }
    }
    if (actorFilter && !map.has(actorFilter)) {
      map.set(actorFilter, actorFilter)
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
      <section aria-labelledby="audit-invalid-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1 id="audit-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <p className="mt-1 text-[14px] text-graphite-700">
            The requested project identifier is malformed.
          </p>
          <Link
            to="/projects"
            className="mt-3 inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Back to projects
          </Link>
        </div>
      </section>
    )
  }

  if (projectQuery.isPending) {
    return (
      <div className="p-4 lg:p-6" role="status" aria-live="polite">
        <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-6 text-[14px] text-graphite-700">
          Loading project Audit Trail...
        </div>
      </div>
    )
  }

  if (projectQuery.isError) {
    const err = projectQuery.error
    const isForbidden = err instanceof ApiError && err.status === 403
    return (
      <section aria-labelledby="audit-access-error" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-5">
          <h1 id="audit-access-error" className="text-[20px] font-semibold text-graphite-900">
            {isForbidden ? 'Audit Trail Restricted' : 'Unable to Load Project'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load project details.'}
          </p>
          <Link
            to="/projects"
            className="mt-4 inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Return to projects
          </Link>
        </div>
      </section>
    )
  }

  const project = projectQuery.data

  if (!canReadAudit) {
    return (
      <section aria-labelledby="audit-forbidden-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-5">
          <h1 id="audit-forbidden-heading" className="text-[20px] font-semibold text-graphite-900">
            Audit Trail Restricted (403)
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            Project Audit Trail access requires{' '}
            <span className="tabular-nums-mono font-semibold">audit:read</span> permission (
            <span className="tabular-nums-mono font-semibold">PROJECT_ADMINISTRATOR</span> or{' '}
            <span className="tabular-nums-mono font-semibold">QUALITY_INSPECTOR</span>). Your active
            role is <span className="tabular-nums-mono font-semibold">{project.my_role_code}</span>.
          </p>
          <Link
            to={`/projects/${project.id}`}
            className="mt-4 inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Back to project
          </Link>
        </div>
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
      className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto bg-survey-50 p-4 lg:p-6"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 rounded-[6px] border border-line-300 bg-paper-100 p-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-[2px] border border-graphite-900 bg-drafting-0 px-2 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-900">
              AUDIT HISTORY — APPEND ONLY
            </span>
            <span className="rounded-[2px] border border-line-300 bg-drafting-0 px-2 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
              ROLE: {project.my_role_code}
            </span>
          </div>
          <h1
            id="audit-trail-heading"
            className="mt-1.5 text-[22px] leading-[30px] font-semibold text-graphite-900"
          >
            Audit Trail — {project.name}
          </h1>
          <p className="mt-0.5 text-[13px] text-graphite-700">
            Immutable operational history across reservations, dependencies, evidence uploads, rework
            cycles, and human inspection decisions.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/projects/${project.id}/coordination`}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-3 text-[13px] font-semibold text-drafting-0 hover:opacity-95 lg:min-h-9"
          >
            Coordination workspace
          </Link>
          <Link
            to={`/projects/${project.id}`}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[13px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-9"
          >
            Back to project
          </Link>
        </div>
      </header>

      {/* Filter Bar */}
      <div
        aria-label="Audit trail filters"
        className="grid grid-cols-1 gap-3 rounded-[6px] border border-line-300 bg-drafting-0 p-4 sm:grid-cols-2 lg:grid-cols-6"
      >
        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-wp" className="text-[11px] font-semibold uppercase tracking-wide text-graphite-700">
            Work Package
          </label>
          <select
            id="audit-filter-wp"
            value={workPackageFilter}
            onChange={(e) => {
              setWorkPackageFilter(e.target.value)
              setOffset(0)
            }}
            className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-9"
          >
            <option value="">All work packages</option>
            {(workPackagesQuery.data?.items ?? []).map((wp) => (
              <option key={wp.id} value={wp.id}>
                {wp.title} ({wp.status})
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-action" className="text-[11px] font-semibold uppercase tracking-wide text-graphite-700">
            Action
          </label>
          <select
            id="audit-filter-action"
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value)
              setOffset(0)
            }}
            className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-9"
          >
            <option value="">All actions</option>
            {availableActions.map((act) => (
              <option key={act} value={act}>
                {act}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-actor" className="text-[11px] font-semibold uppercase tracking-wide text-graphite-700">
            Actor
          </label>
          <select
            id="audit-filter-actor"
            value={actorFilter}
            onChange={(e) => {
              setActorFilter(e.target.value)
              setOffset(0)
            }}
            className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-9"
          >
            <option value="">All actors</option>
            {actorOptions.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-submission" className="text-[11px] font-semibold uppercase tracking-wide text-graphite-700">
            Submission ID
          </label>
          <input
            id="audit-filter-submission"
            type="text"
            value={submissionFilterInput}
            placeholder="Optional submission UUID"
            onChange={(e) => {
              setSubmissionFilterInput(e.target.value)
              setOffset(0)
            }}
            className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-9"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-start" className="text-[11px] font-semibold uppercase tracking-wide text-graphite-700">
            Start Date (IST)
          </label>
          <input
            id="audit-filter-start"
            type="date"
            value={startDateInput}
            onChange={(e) => {
              setStartDateInput(e.target.value)
              setOffset(0)
            }}
            className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-9"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-filter-end" className="text-[11px] font-semibold uppercase tracking-wide text-graphite-700">
            End Date (IST)
          </label>
          <div className="flex gap-2">
            <input
              id="audit-filter-end"
              type="date"
              value={endDateInput}
              onChange={(e) => {
                setEndDateInput(e.target.value)
                setOffset(0)
              }}
              className="min-h-11 min-w-0 flex-1 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-9"
            />
            <button
              type="button"
              onClick={handleResetFilters}
              className="inline-flex min-h-11 shrink-0 items-center rounded-[4px] border border-line-300 bg-paper-100 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-9"
            >
              Reset
            </button>
          </div>
        </div>
      </div>

      {filterValidationError && (
        <div
          role="alert"
          className="rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
        >
          {filterValidationError}
        </div>
      )}

      {auditQuery.isPending && filterValidationError === null && (
        <div
          role="status"
          className="rounded-[6px] border border-line-300 bg-drafting-0 p-6 text-center text-[14px] text-graphite-700"
        >
          Loading chronological audit events...
        </div>
      )}

      {auditQuery.isError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
        >
          <span>
            {auditQuery.error instanceof ApiError
              ? auditQuery.error.message
              : 'Unable to retrieve project audit events.'}
          </span>
          <button
            type="button"
            onClick={() => void auditQuery.refetch()}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-drafting-0 px-3 text-[12px] font-semibold text-hazard-crimson-700 lg:min-h-9"
          >
            Retry
          </button>
        </div>
      )}

      {!auditQuery.isPending && !auditQuery.isError && filterValidationError === null && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-700">
            <span className="tabular-nums-mono">
              Showing {rangeStart}–{rangeEnd} of {total} audit event(s)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!hasPrev}
                onClick={() => setOffset((prev) => Math.max(0, prev - DEFAULT_PAGE_SIZE))}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 disabled:opacity-50 lg:min-h-8"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={!hasNext}
                onClick={() => setOffset((prev) => prev + DEFAULT_PAGE_SIZE)}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 disabled:opacity-50 lg:min-h-8"
              >
                Next
              </button>
            </div>
          </div>

          {items.length === 0 ? (
            <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-6 text-center text-[14px] text-graphite-700">
              No audit events matched the selected filters.
            </div>
          ) : (
            <ol className="flex flex-col gap-2.5" aria-label="Audit events list">
              {items.map((ev) => {
                const wpTitle = ev.work_package_id
                  ? workPackageTitleById.get(ev.work_package_id)
                  : undefined
                return (
                  <li
                    key={ev.id}
                    className="rounded-[6px] border border-line-300 bg-drafting-0 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-block rounded-[2px] border px-2 py-0.5 tabular-nums-mono text-[11px] font-semibold ${actionBadgeClasses(ev.action)}`}
                        >
                          {ev.action}
                        </span>
                        {(ev.previous_status || ev.new_status) && (
                          <span className="rounded-[2px] border border-line-300 bg-survey-50 px-2 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-900">
                            {ev.previous_status ? `${ev.previous_status} → ` : ''}
                            {ev.new_status ?? ''}
                          </span>
                        )}
                      </div>
                      <span className="tabular-nums-mono text-[11px] text-graphite-700">
                        {formatAppDateTime(ev.occurred_at)}
                      </span>
                    </div>

                    <p className="mt-2 text-[14px] font-semibold text-graphite-900">
                      {ev.summary}
                    </p>

                    <div className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1 rounded-[4px] border border-line-200 bg-survey-50 p-2.5 text-[12px] sm:grid-cols-2 lg:grid-cols-3">
                      <div>
                        <span className="font-semibold text-graphite-700">Actor: </span>
                        <span className="text-graphite-900">
                          {ev.actor_display_name ?? 'System / Unavailable'}
                        </span>
                        {ev.actor_role_code && (
                          <span className="ml-1 tabular-nums-mono text-[11px] text-graphite-700">
                            ({ev.actor_role_code})
                          </span>
                        )}
                        {ev.actor_user_id && (
                          <span className="ml-1 break-all tabular-nums-mono text-[10px] text-graphite-500">
                            · {ev.actor_user_id}
                          </span>
                        )}
                      </div>
                      <div>
                        <span className="font-semibold text-graphite-700">Target: </span>
                        <span className="tabular-nums-mono text-[11px] text-graphite-900">
                          {ev.entity_type}
                          {ev.entity_id ? ` · ${ev.entity_id}` : ''}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-graphite-700">Request ID: </span>
                        <span className="tabular-nums-mono text-[11px] text-graphite-700">
                          {ev.request_id ?? 'Unavailable'}
                        </span>
                      </div>
                      {ev.work_package_id && (
                        <div>
                          <span className="font-semibold text-graphite-700">Work Package: </span>
                          <span className="text-graphite-900">
                            {wpTitle ? `${wpTitle} · ` : ''}
                            <span className="tabular-nums-mono text-[11px]">{ev.work_package_id}</span>
                          </span>
                        </div>
                      )}
                      {ev.submission_id && (
                        <div>
                          <span className="font-semibold text-graphite-700">Submission ID: </span>
                          <span className="break-all tabular-nums-mono text-[11px] text-graphite-900">
                            {ev.submission_id}
                          </span>
                        </div>
                      )}
                      {ev.human_decision_id && (
                        <div>
                          <span className="font-semibold text-graphite-700">Decision ID: </span>
                          <span className="break-all tabular-nums-mono text-[11px] text-graphite-900">
                            {ev.human_decision_id}
                          </span>
                        </div>
                      )}
                    </div>

                    {ev.reason && (
                      <p className="mt-2 rounded-[4px] border border-line-200 bg-paper-100 px-2.5 py-1.5 text-[12px] text-graphite-900">
                        <span className="font-semibold">Recorded reason: </span>
                        {ev.reason}
                      </p>
                    )}

                    {Object.keys(ev.details).length > 0 && (
                      <details className="mt-2 text-[12px] text-graphite-700">
                        <summary className="inline-flex min-h-11 cursor-pointer items-center font-semibold text-survey-blue-700 lg:min-h-0">
                          Sanitized event metadata
                        </summary>
                        <pre className="mt-1 overflow-x-auto rounded-[4px] border border-line-200 bg-paper-100 p-2 tabular-nums-mono text-[11px] text-graphite-900">
                          {JSON.stringify(ev.details, null, 2)}
                        </pre>
                      </details>
                    )}
                  </li>
                )
              })}
            </ol>
          )}
        </>
      )}
    </section>
  )
}
