import type {
  ReservationConflictDetail,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import { formatAppDateTime, workPackageStatusVisual } from './statusHelpers'
import type { AvailabilityPreviewContext } from './WorkRequestFormPanel'

export interface ConflictResultCardProps {
  submission?: WorkPackageSubmissionResponse | null
  preview?: AvailabilityPreviewContext | null
  availableZoneIds: ReadonlySet<string>
  authorizedPackageIds: ReadonlySet<string>
  onFocusZone: (zoneId: string) => void
  onInspectPackage: (workPackageId: string) => void
  onDismiss: () => void
}

export function ConflictResultCard({
  submission = null,
  preview = null,
  availableZoneIds,
  authorizedPackageIds,
  onFocusZone,
  onInspectPackage,
  onDismiss,
}: ConflictResultCardProps) {
  if (!submission && !preview) {
    return null
  }

  const isAdvisory = Boolean(preview && !submission)
  const outcome = submission
    ? submission.conflict_check.outcome
    : preview!.response.outcome
  const reasonCode = submission
    ? submission.conflict_check.reason_code
    : preview!.response.reason_code
  const conflicts: ReservationConflictDetail[] = submission
    ? submission.conflict_check.conflicts
    : preview!.response.conflicts

  const reqZoneId = submission ? submission.work_package.work_zone_id : preview!.workZoneId
  const reqZoneName = submission ? submission.work_package.work_zone_name : preview!.workZoneName
  const reqActCode = submission ? submission.work_package.activity_code : preview!.activityCode
  const reqActName = submission ? submission.work_package.activity_name : preview!.activityName
  const reqStart = submission ? submission.work_package.planned_start_at : preview!.plannedStartAt
  const reqEnd = submission ? submission.work_package.planned_end_at : preview!.plannedEndAt

  if (outcome === 'CLEAR') {
    const wp = submission?.work_package
    const reservation = submission?.reservation
    const wpBadge = wp ? workPackageStatusVisual(wp.status) : null

    return (
      <section
        aria-labelledby="submission-outcome-heading"
        className="rounded-[6px] border border-survey-blue-700 bg-drafting-0 p-4"
      >
        <div className="flex items-start justify-between gap-2 border-b border-line-200 pb-2.5">
          <div>
            <p className="tabular-nums-mono text-[11px] font-semibold uppercase tracking-wide text-survey-blue-700">
              {isAdvisory
                ? 'ADVISORY PREVIEW · CLEAR (NOT PERSISTED)'
                : 'OUTCOME: CLEAR · NO CONFLICTS DETECTED'}
            </p>
            <h2
              id="submission-outcome-heading"
              className="text-[16px] leading-[24px] font-semibold text-graphite-900"
            >
              {isAdvisory ? 'Availability Preview — Clear' : 'Reservation Confirmed'}
            </h2>
          </div>
          <button
            type="button"
            onClick={onDismiss}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[12px] font-semibold text-graphite-700 hover:bg-survey-50 lg:min-h-8"
          >
            Dismiss
          </button>
        </div>

        {isAdvisory && (
          <p className="mt-2 rounded-[4px] border border-survey-blue-700/40 bg-survey-blue-100/50 px-3 py-2 text-[12px] text-graphite-900">
            Advisory check only — zero records persisted. Another contractor may still reserve this
            zone before you submit. Final conflict checks run atomically on submission.
          </p>
        )}

        <dl className="mt-3 grid grid-cols-1 gap-2 rounded-[4px] border border-line-200 bg-survey-50 p-3 text-[12px]">
          {wp && wpBadge ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Work Package</dt>
                <dd className="break-all tabular-nums-mono text-graphite-900">
                  {wp.title} ({wp.id})
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Work Package Status</dt>
                <dd>
                  <span
                    className={`inline-block rounded-[2px] border px-2 py-0.5 text-[11px] font-semibold ${wpBadge.classes}`}
                  >
                    [{wpBadge.prefix}] {wpBadge.label}
                  </span>
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Reservation Status</dt>
                <dd>
                  {reservation ? (
                    <span className="inline-block rounded-[2px] border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 text-[11px] font-semibold text-survey-blue-700">
                      [HELD] {reservation.status}
                    </span>
                  ) : (
                    <span className="text-graphite-700">None</span>
                  )}
                </dd>
              </div>
              {reservation && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <dt className="font-semibold text-graphite-700">Reservation ID</dt>
                    <dd className="break-all tabular-nums-mono text-[11px] text-graphite-900">
                      {reservation.id}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <dt className="font-semibold text-graphite-700">Reserved IST Window</dt>
                    <dd className="tabular-nums-mono text-[11px] text-graphite-900">
                      {formatAppDateTime(reservation.start_at)} – {formatAppDateTime(reservation.end_at)}
                    </dd>
                  </div>
                </>
              )}
            </>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Preview Zone</dt>
                <dd className="text-graphite-900">{reqZoneName}</dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Activity</dt>
                <dd className="tabular-nums-mono text-graphite-900">
                  {reqActCode} {reqActName ? `(${reqActName})` : ''}
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Proposed IST Window</dt>
                <dd className="tabular-nums-mono text-[11px] text-graphite-900">
                  {formatAppDateTime(reqStart)} – {formatAppDateTime(reqEnd)}
                </dd>
              </div>
            </>
          )}
        </dl>

        <div className="mt-3 flex flex-wrap gap-2">
          {availableZoneIds.has(reqZoneId) && (
            <button
              type="button"
              onClick={() => onFocusZone(reqZoneId)}
              className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-drafting-0 px-3 text-[12px] font-semibold text-survey-blue-700 hover:bg-survey-blue-100 lg:min-h-8"
            >
              Focus Work Zone on Map
            </button>
          )}
          {wp && (
            <button
              type="button"
              onClick={() => onInspectPackage(wp.id)}
              className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-8"
            >
              Inspect dependencies
            </button>
          )}
        </div>
      </section>
    )
  }

  const wp = submission?.work_package ?? null
  const wpBadge = wp ? workPackageStatusVisual(wp.status) : null

  return (
    <section
      role="region"
      aria-labelledby="conflict-card-heading"
      className="rounded-[6px] border border-hazard-crimson-700 bg-drafting-0 p-4"
    >
      <div className="-mx-4 -mt-4 mb-3 flex items-start justify-between gap-2 rounded-t-[5px] border-b border-hazard-crimson-700 bg-hazard-crimson-100 px-4 py-3">
        <div>
          <p className="tabular-nums-mono text-[11px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {isAdvisory
              ? `ADVISORY PREVIEW · BLOCKED · ${reasonCode ?? 'CONFLICT'}`
              : `BLOCKED · ${reasonCode ?? 'CONFLICT'}`}
          </p>
          <h2
            id="conflict-card-heading"
            className="text-[16px] leading-[24px] font-semibold text-graphite-900"
          >
            {isAdvisory ? 'RESERVATION CONFLICT (PREVIEW)' : 'RESERVATION CONFLICT'}
          </h2>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-drafting-0 px-2.5 text-[12px] font-semibold text-hazard-crimson-700 hover:bg-survey-50 lg:min-h-8"
        >
          Dismiss
        </button>
      </div>

      <p className="text-[13px] text-graphite-900">
        {isAdvisory ? (
          <>
            Advisory preview detected <strong>{conflicts.length}</strong> competing reservation
            {conflicts.length === 1 ? '' : 's'}. No work package or reservation has been persisted.
          </>
        ) : (
          <>
            Work request was saved without a confirmed reservation because{' '}
            <strong>{conflicts.length}</strong> competing reservation
            {conflicts.length === 1 ? '' : 's'} triggered the coordination conflict predicate.
          </>
        )}
      </p>

      <dl className="mt-3 grid grid-cols-1 gap-1.5 rounded-[4px] border border-line-200 bg-survey-50 p-3 text-[12px]">
        {wp && wpBadge ? (
          <>
            <div className="flex flex-wrap justify-between gap-2">
              <dt className="font-semibold text-graphite-700">Requested Package</dt>
              <dd className="break-all tabular-nums-mono text-graphite-900">
                {wp.title} ({wp.id})
              </dd>
            </div>
            <div className="flex flex-wrap justify-between gap-2">
              <dt className="font-semibold text-graphite-700">Work Package Status</dt>
              <dd>
                <span
                  className={`inline-block rounded-[2px] border px-2 py-0.5 text-[11px] font-semibold ${wpBadge.classes}`}
                >
                  [{wpBadge.prefix}] {wpBadge.label}
                </span>
              </dd>
            </div>
            <div className="flex flex-wrap justify-between gap-2">
              <dt className="font-semibold text-graphite-700">Reservation Status</dt>
              <dd className="tabular-nums-mono font-semibold text-hazard-crimson-700">
                {submission?.reservation ? submission.reservation.status : 'NONE (BLOCKED)'}
              </dd>
            </div>
          </>
        ) : (
          <div className="flex flex-wrap justify-between gap-2">
            <dt className="font-semibold text-graphite-700">Preview Persistence</dt>
            <dd className="tabular-nums-mono font-semibold text-graphite-900">NONE (ADVISORY)</dd>
          </div>
        )}
        <div className="flex flex-wrap justify-between gap-2">
          <dt className="font-semibold text-graphite-700">Requested Activity</dt>
          <dd className="tabular-nums-mono text-graphite-900">
            {reqActCode} {reqActName ? `(${reqActName})` : ''}
          </dd>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <dt className="font-semibold text-graphite-700">Requested IST Window</dt>
          <dd className="tabular-nums-mono text-[11px] text-graphite-900">
            {formatAppDateTime(reqStart)} – {formatAppDateTime(reqEnd)}
          </dd>
        </div>
      </dl>

      <div className="mt-3 space-y-3">
        {conflicts.map((conflict) => {
          const hasZoneGeo = availableZoneIds.has(conflict.work_zone_id)
          const canOpenPkg = authorizedPackageIds.has(conflict.work_package_id)

          return (
            <article
              key={conflict.reservation_id}
              className="rounded-[4px] border border-hazard-crimson-700 bg-drafting-0 p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
                <div>
                  <p className="tabular-nums-mono text-[11px] font-semibold text-hazard-crimson-700">
                    {conflict.reason_code}
                  </p>
                  <p className="text-[13px] font-semibold text-graphite-900">
                    {conflict.work_package_title}
                  </p>
                </div>
                <span className="break-all tabular-nums-mono text-[11px] text-graphite-700">
                  RES {conflict.reservation_id}
                </span>
              </div>

              <dl className="mt-2 space-y-1.5 text-[12px]">
                <div>
                  <dt className="font-semibold text-graphite-700">1. Spatial Intersection</dt>
                  <dd className="text-graphite-900">
                    Zone <span className="font-medium">{conflict.work_zone_name}</span> (
                    <span className="break-all tabular-nums-mono text-[11px]">
                      {conflict.work_zone_id}
                    </span>
                    ) intersects requested zone <span className="font-medium">{reqZoneName}</span> (
                    <span className="break-all tabular-nums-mono text-[11px]">{reqZoneId}</span>).
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-700">2. Time-Window Overlap (IST)</dt>
                  <dd className="tabular-nums-mono text-[11px] text-graphite-900">
                    Existing: {formatAppDateTime(conflict.start_at)} – {formatAppDateTime(conflict.end_at)}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-700">3. Activity Compatibility</dt>
                  <dd className="text-graphite-900">
                    Pair:{' '}
                    <span className="tabular-nums-mono font-medium">
                      {reqActCode} ↔ {conflict.activity_code}
                    </span>{' '}
                    · Rule:{' '}
                    <span className="tabular-nums-mono font-semibold text-hazard-crimson-700">
                      {conflict.compatibility_rule ?? 'UNCONFIGURED'}
                    </span>
                    <p className="mt-0.5 text-graphite-700">{conflict.message}</p>
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-700">Competing Work Package ID</dt>
                  <dd className="break-all tabular-nums-mono text-[11px] text-graphite-700">
                    {conflict.work_package_id}
                  </dd>
                </div>
              </dl>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                {hasZoneGeo ? (
                  <button
                    type="button"
                    onClick={() => onFocusZone(conflict.work_zone_id)}
                    className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-700 px-3 text-[12px] font-semibold text-drafting-0 hover:opacity-95 lg:min-h-8"
                  >
                    Focus Work Zone on Map
                  </button>
                ) : (
                  <span className="rounded-[2px] border border-line-300 bg-survey-50 px-2 py-1 text-[11px] text-graphite-700">
                    Map geometry unavailable for this zone ID — refer to conflict details above.
                  </span>
                )}
                {canOpenPkg && (
                  <button
                    type="button"
                    onClick={() => onInspectPackage(conflict.work_package_id)}
                    className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-8"
                  >
                    Open competing package
                  </button>
                )}
              </div>
            </article>
          )
        })}
      </div>

      <p className="mt-3 rounded-[4px] border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700">
        {reasonCode === 'ACTIVITY_RULE_UNCONFIGURED'
          ? 'Suggested action: adjust the time window or work zone, or ask a Project Administrator to configure this activity pair rule.'
          : 'Suggested action: adjust the requested IST time window or select a non-overlapping work zone.'}
      </p>
    </section>
  )
}
