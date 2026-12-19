import { Link } from 'react-router-dom'
import { Badge, Button } from '../../components/ui/Primitives'
import type {
  ReservationConflictDetail,
  WorkPackageRead,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import {
  conflictReasonPlainLabel,
  formatAppDateTime,
  workPackageStatusVisual,
} from './statusHelpers'
import type { AvailabilityPreviewContext } from './WorkRequestFormPanel'

export interface ConflictResultCardProps {
  submission?: WorkPackageSubmissionResponse | null
  preview?: AvailabilityPreviewContext | null
  availableZoneIds: ReadonlySet<string>
  authorizedPackageIds: ReadonlySet<string>
  onFocusZone?: (zoneId: string) => void
  onInspectPackage: (workPackageId: string) => void
  onReserveRequestedPackage?: (workPackage: WorkPackageRead) => void
  onDismiss: () => void
  compatibilityAdminPath?: string | null
}

export function ConflictResultCard({
  submission = null,
  preview = null,
  availableZoneIds,
  authorizedPackageIds,
  onFocusZone,
  onInspectPackage,
  onReserveRequestedPackage,
  onDismiss,
  compatibilityAdminPath = null,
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
        className="rounded-record border border-survey-blue-700 bg-drafting-0 p-4"
      >
        <div className="flex items-start justify-between gap-2 border-b border-line-200 pb-2.5">
          <div>
            <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-survey-blue-700">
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
          <Button
            type="button"
            onClick={onDismiss}
            variant="secondary"
          >
            Dismiss
          </Button>
        </div>

        {isAdvisory && (
          <p className="mt-2 rounded-control border border-survey-blue-700/40 bg-survey-blue-100/50 px-3 py-2 text-[12px] text-graphite-900">
            Advisory check only — zero records persisted. Another contractor may still reserve this
            zone before you submit. Final conflict checks run atomically on submission.
          </p>
        )}

        <dl className="mt-3 grid grid-cols-1 gap-2 rounded-control border border-line-200 bg-survey-50 p-3 text-[12px]">
          {wp && wpBadge ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Work Package</dt>
                <dd className="font-medium text-graphite-900">{wp.title}</dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Work Package Status</dt>
                <dd>
                  <Badge
                    className={`inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${wpBadge.classes}`}
                  >
                    [{wpBadge.prefix}] {wpBadge.label}
                  </Badge>
                </dd>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <dt className="font-semibold text-graphite-700">Reservation Status</dt>
                <dd>
                  {reservation ? (
                    <Badge className="inline-block rounded-badge border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 text-[12px] font-semibold text-survey-blue-700">
                      [HELD] {reservation.status}
                    </Badge>
                  ) : (
                    <span className="text-graphite-700">None</span>
                  )}
                </dd>
              </div>
              {reservation && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <dt className="font-semibold text-graphite-700">Reserved IST Window</dt>
                    <dd className="tabular-nums-mono text-[12px] text-graphite-900">
                      {formatAppDateTime(reservation.start_at)} – {formatAppDateTime(reservation.end_at)}
                    </dd>
                  </div>
                </>
              )}
              {wp && (
                <details className="pt-1 text-[11.5px] text-graphite-600">
                  <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
                    Technical reference IDs
                  </summary>
                  <div className="mt-1 space-y-0.5 tabular-nums-mono">
                    <div>Work Package ID: {wp.id}</div>
                    {reservation && <div>Reservation ID: {reservation.id}</div>}
                  </div>
                </details>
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
                <dd className="tabular-nums-mono text-[12px] text-graphite-900">
                  {formatAppDateTime(reqStart)} – {formatAppDateTime(reqEnd)}
                </dd>
              </div>
            </>
          )}
        </dl>

        <div className="mt-3 flex flex-wrap gap-2">
          {onFocusZone && availableZoneIds.has(reqZoneId) && (
            <Button
              type="button"
              onClick={() => onFocusZone(reqZoneId)}
              variant="outline"
            >
              Focus Work Zone on Map
            </Button>
          )}
          {wp && (
            <Button
              type="button"
              onClick={() => onInspectPackage(wp.id)}
              variant="secondary"
            >
              Inspect dependencies
            </Button>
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
      className="rounded-record border border-hazard-crimson-700 bg-drafting-0 p-4"
    >
      <div className="-mx-4 -mt-4 mb-3 flex items-start justify-between gap-2 rounded-t-[5px] border-b border-hazard-crimson-700 bg-hazard-crimson-100 px-4 py-3">
        <div>
          <p className="text-[11.5px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {isAdvisory
              ? `Preview conflict · ${conflictReasonPlainLabel(reasonCode)}`
              : `Blocked · ${conflictReasonPlainLabel(reasonCode)}`}
          </p>
          <h2
            id="conflict-card-heading"
            className="text-[16px] leading-[24px] font-semibold text-graphite-900"
          >
            {isAdvisory ? 'RESERVATION CONFLICT (PREVIEW)' : 'RESERVATION CONFLICT'}
          </h2>
        </div>
        <Button
          type="button"
          onClick={onDismiss}
          variant="danger-outline"
        >
          Dismiss
        </Button>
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

      <dl className="mt-3 grid grid-cols-1 gap-1.5 rounded-control border border-line-200 bg-survey-50 p-3 text-[12px]">
        {wp && wpBadge ? (
          <>
            <div className="flex flex-wrap justify-between gap-2">
              <dt className="font-semibold text-graphite-700">Requested Package</dt>
              <dd className="font-medium text-graphite-900">{wp.title}</dd>
            </div>
            <div className="flex flex-wrap justify-between gap-2">
              <dt className="font-semibold text-graphite-700">Work Package Status</dt>
              <dd>
                <Badge
                  className={`inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${wpBadge.classes}`}
                >
                  [{wpBadge.prefix}] {wpBadge.label}
                </Badge>
              </dd>
            </div>
            <div className="flex flex-wrap justify-between gap-2">
              <dt className="font-semibold text-graphite-700">Reservation Status</dt>
              <dd className="font-semibold text-hazard-crimson-700">
                {submission?.reservation
                  ? submission.reservation.status
                  : 'Not reserved (blocked by conflict)'}
              </dd>
            </div>
          </>
        ) : (
          <div className="flex flex-wrap justify-between gap-2">
            <dt className="font-semibold text-graphite-700">Preview Persistence</dt>
            <dd className="font-semibold text-graphite-900">
              Advisory preview only (not saved)
            </dd>
          </div>
        )}
        <div className="flex flex-wrap justify-between gap-2">
          <dt className="font-semibold text-graphite-700">Requested Activity</dt>
          <dd className="text-graphite-900">
            {reqActName || reqActCode}
          </dd>
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <dt className="font-semibold text-graphite-700">Requested IST Window</dt>
          <dd className="tabular-nums-mono text-[12px] text-graphite-900">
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
              className="rounded-control border border-hazard-crimson-700 bg-drafting-0 p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
                <div>
                  <p className="text-[12px] font-semibold text-hazard-crimson-700">
                    {conflictReasonPlainLabel(conflict.reason_code)}
                  </p>
                  <p className="text-[13px] font-semibold text-graphite-900">
                    {conflict.work_package_title}
                  </p>
                </div>
              </div>

              <dl className="mt-2 space-y-1.5 text-[12px]">
                <div>
                  <dt className="font-semibold text-graphite-700">1. Spatial Intersection</dt>
                  <dd className="text-graphite-900">
                    Conflicting {conflict.assigned_zone_mode === 'STATIC' ? 'Static' : 'Work'} Zone{' '}
                    <span className="font-medium">
                      {conflict.zone_code ? `[${conflict.zone_code}] ${conflict.work_zone_name}` : conflict.work_zone_name}
                    </span>{' '}
                    intersects requested zone <span className="font-medium">{reqZoneName}</span>.
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-700">2. Time-Window Overlap (IST)</dt>
                  <dd className="tabular-nums-mono text-[12px] text-graphite-900">
                    Existing: {formatAppDateTime(conflict.start_at)} – {formatAppDateTime(conflict.end_at)}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-700">3. Activity Compatibility</dt>
                  <dd className="text-graphite-900">
                    Pair:{' '}
                    <span className="font-medium">
                      {reqActName || reqActCode} ↔ {conflict.activity_name}
                    </span>{' '}
                    · Rule:{' '}
                    <span className="font-semibold text-hazard-crimson-700">
                      {conflict.compatibility_rule === 'INCOMPATIBLE'
                        ? 'Incompatible (cannot overlap)'
                        : conflict.compatibility_rule ?? 'Not configured'}
                    </span>
                    <p className="mt-0.5 text-graphite-700">{conflict.message}</p>
                  </dd>
                </div>
              </dl>

              <details className="mt-2 text-[11.5px] text-graphite-600">
                <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
                  Technical conflict details
                </summary>
                <div className="mt-1 space-y-0.5 tabular-nums-mono">
                  <div>Conflict code: {conflict.reason_code}</div>
                  <div>Reservation ID: {conflict.reservation_id}</div>
                  <div>Competing Package ID: {conflict.work_package_id}</div>
                  <div>Conflicting Zone ID: {conflict.work_zone_id}</div>
                  <div>Requested Zone ID: {reqZoneId}</div>
                </div>
              </details>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                {onFocusZone &&
                  (hasZoneGeo ? (
                    <Button
                      type="button"
                      onClick={() => onFocusZone(conflict.work_zone_id)}
                      variant="danger"
                    >
                      Focus Work Zone on Map
                    </Button>
                  ) : (
                    <Badge className="rounded-badge border border-line-300 bg-survey-50 px-2 py-1 text-[12px] text-graphite-700">
                      Map geometry unavailable for this zone ID — refer to conflict details above.
                    </Badge>
                  ))}
                {canOpenPkg && (
                  <Button
                    type="button"
                    onClick={() => onInspectPackage(conflict.work_package_id)}
                    variant="secondary"
                  >
                    Open competing package
                  </Button>
                )}
              </div>
            </article>
          )
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700">
        <p>
          {reasonCode === 'ACTIVITY_RULE_UNCONFIGURED'
            ? compatibilityAdminPath
              ? 'Suggested action: adjust the time window or work zone, or configure this activity pair compatibility rule.'
              : 'Suggested action: choose an already-configured time window or work zone, or ask your Project Administrator to configure the compatibility rule for this activity pair.'
            : 'Suggested action: adjust the requested IST time window or select a non-overlapping work zone.'}
          {reasonCode === 'ACTIVITY_RULE_UNCONFIGURED' && compatibilityAdminPath && (
            <>
              {' '}
              <Link
                to={compatibilityAdminPath}
                className="font-semibold text-survey-blue-700 underline"
              >
                Configure compatibility rules
              </Link>
            </>
          )}
        </p>
        {!isAdvisory && wp?.status === 'REQUESTED' && onReserveRequestedPackage && (
          <Button
            type="button"
            variant="primary"
            size="compact"
            onClick={() => onReserveRequestedPackage(wp)}
          >
            Reserve alternative slot
          </Button>
        )}
      </div>
    </section>
  )
}
