import { Badge, Button } from '../../components/ui/Primitives'
import type { LocationProvenance, LocationStatus } from '../../types/evidenceCapture'
import type {
  EvidenceGeofenceCheckRead,
  EvidenceLocationRead,
  GeofenceStatus,
} from '../../types/workPackage'
import { POOR_ACCURACY_THRESHOLD_M } from '../../utils/deviceMedia'
import { formatAppDateTime } from './statusHelpers'

function provenanceText(provenance: LocationProvenance): string {
  switch (provenance) {
    case 'CAPTURE_TIME_DEVICE_FIX':
      return 'Capture-time device fix (in-app camera)'
    case 'SUBMISSION_TIME_DEVICE_FIX':
      return 'Submission-time device fix (existing photo — capture location not established)'
    case 'NONE':
      return 'No device location recorded'
  }
}

function statusBadgeClasses(status: LocationStatus): string {
  if (status === 'ACQUIRED') {
    return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
  }
  if (status === 'POOR_ACCURACY' || status === 'TIMEOUT' || status === 'STALE') {
    return 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
  }
  if (status === 'PERMISSION_DENIED' || status === 'INVALID') {
    return 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
  }
  return 'border-line-300 bg-survey-50 text-graphite-700'
}

function geofenceBadgeClasses(status: GeofenceStatus): string {
  if (status === 'WITHIN_ZONE') {
    return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
  }
  if (
    status === 'BOUNDARY_UNCERTAIN' ||
    status === 'LOW_ACCURACY' ||
    status === 'ZONE_UNAVAILABLE'
  ) {
    return 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
  }
  if (status === 'OUTSIDE_ZONE' || status === 'INVALID_LOCATION' || status === 'CHECK_FAILED') {
    return 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
  }
  return 'border-line-300 bg-survey-50 text-graphite-700'
}

export interface EvidenceLocationSummaryProps {
  location: EvidenceLocationRead | null | undefined
  geofence?: EvidenceGeofenceCheckRead | null
  compact?: boolean
  onReEvaluateGeofence?: () => void
  isReEvaluatingGeofence?: boolean
}

export function EvidenceLocationSummary({
  location,
  geofence = null,
  compact = false,
  onReEvaluateGeofence,
  isReEvaluatingGeofence = false,
}: EvidenceLocationSummaryProps) {
  if (!location && !geofence) {
    if (compact) {
      return null
    }
    return (
      <p className="mt-1 text-[11.5px] text-graphite-500">
        Location metadata: Not provided (legacy upload).
      </p>
    )
  }

  const hasCoords =
    location !== null &&
    location !== undefined &&
    location.latitude !== null &&
    location.longitude !== null

  if (compact) {
    return (
      <div className="mt-1 flex flex-col gap-1">
        {location && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-graphite-700">
            <Badge
              className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${statusBadgeClasses(location.location_status)}`}
            >
              {location.location_status}
            </Badge>
            <span className="font-medium text-graphite-900">
              {provenanceText(location.location_provenance)}
            </span>
            {hasCoords && (
              <span className="tabular-nums-mono">
                · {location.latitude?.toFixed(6)}, {location.longitude?.toFixed(6)}
                {location.accuracy_m !== null ? ` (±${location.accuracy_m} m)` : ''}
              </span>
            )}
            <span className="tabular-nums-mono text-survey-blue-700">· Saved</span>
          </div>
        )}
        {geofence && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-graphite-700">
            <Badge
              className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${geofenceBadgeClasses(geofence.geofence_status)}`}
            >
              Geofence: {geofence.geofence_status}
            </Badge>
            {geofence.distance_to_boundary_m !== null &&
              geofence.distance_to_boundary_m !== undefined && (
                <span className="tabular-nums-mono">
                  Boundary distance: {geofence.distance_to_boundary_m.toFixed(1)} m
                </span>
              )}
            {geofence.is_stale && (
              <Badge className="rounded-badge border border-fault-rust-700 bg-fault-rust-100 px-1.5 py-0.5 tabular-nums-mono text-[10.5px] font-semibold text-fault-rust-700">
                STALE ZONE GEOMETRY
              </Badge>
            )}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="mt-2 flex flex-col gap-2">
      {location ? (
        <div className="rounded-control border border-line-200 bg-drafting-0 p-2 text-[12px]">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="font-semibold text-graphite-900">
              Persisted Location Metadata (Self-reported)
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge
                className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${statusBadgeClasses(location.location_status)}`}
              >
                {location.location_status}
              </Badge>
              <Badge className="rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
                Location metadata saved
              </Badge>
            </div>
          </div>

          <p className="mt-1 text-[11.5px] text-graphite-700">
            {provenanceText(location.location_provenance)} · {location.capture_method}
          </p>

          <dl className="mt-1.5 grid grid-cols-1 gap-x-3 gap-y-1 rounded-control border border-line-200 bg-survey-50 p-2 sm:grid-cols-2">
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">
                Coordinates (Self-reported)
              </dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {hasCoords
                  ? `${location.latitude?.toFixed(6)}, ${location.longitude?.toFixed(6)}`
                  : 'Not recorded'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">GPS Accuracy</dt>
              <dd
                className={`tabular-nums-mono ${
                  location.location_status === 'POOR_ACCURACY'
                    ? 'font-semibold text-fault-rust-700'
                    : 'text-graphite-900'
                }`}
              >
                {location.accuracy_m !== null
                  ? `±${location.accuracy_m} m${
                      location.accuracy_m > POOR_ACCURACY_THRESHOLD_M ? ' (Poor accuracy)' : ''
                    }`
                  : 'N/A'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Location Acquired</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {location.location_acquired_at
                  ? formatAppDateTime(location.location_acquired_at)
                  : 'Not recorded'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Photo Captured</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {location.capture_method === 'EXISTING_PHOTO'
                  ? 'Not established (existing photo)'
                  : location.photo_captured_at
                    ? formatAppDateTime(location.photo_captured_at)
                    : 'Not recorded'}
              </dd>
            </div>
            {location.timestamp_delta_ms !== null && (
              <div className="sm:col-span-2">
                <dt className="text-[11px] font-semibold text-graphite-500">
                  Location-to-Capture Delta
                </dt>
                <dd className="tabular-nums-mono text-graphite-900">
                  {location.timestamp_delta_ms >= 0
                    ? `+${location.timestamp_delta_ms} ms`
                    : `${location.timestamp_delta_ms} ms`}
                </dd>
              </div>
            )}
          </dl>

          <p className="mt-1.5 text-[11px] text-advisory-indigo-700">
            Browser location is self-reported metadata stored separately from EXIF-stripped image
            bytes; not cryptographic proof of physical presence.
          </p>
        </div>
      ) : (
        <p className="mt-1 text-[11.5px] text-graphite-500">
          Location metadata: Not provided (legacy upload).
        </p>
      )}

      {geofence && (
        <div className="rounded-control border border-line-200 bg-drafting-0 p-2 text-[12px]">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="font-semibold text-graphite-900">
              PostGIS Geofence Verification (Advisory)
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge
                className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${geofenceBadgeClasses(geofence.geofence_status)}`}
              >
                {geofence.geofence_status}
              </Badge>
              {geofence.is_stale && (
                <Badge className="rounded-badge border border-fault-rust-700 bg-fault-rust-100 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-fault-rust-700">
                  STALE
                </Badge>
              )}
            </div>
          </div>

          <p className="mt-1 text-[11.5px] text-graphite-900">{geofence.reason}</p>

          <dl className="mt-1.5 grid grid-cols-1 gap-x-3 gap-y-1 rounded-control border border-line-200 bg-survey-50 p-2 sm:grid-cols-3">
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Assigned Zone</dt>
              <dd className="truncate text-graphite-900">
                {geofence.work_zone_name ?? geofence.work_zone_id ?? 'Unavailable'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Boundary Distance</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {geofence.distance_to_boundary_m !== null &&
                geofence.distance_to_boundary_m !== undefined
                  ? `${geofence.distance_to_boundary_m.toFixed(2)} m`
                  : 'N/A'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-500">Evaluated At</dt>
              <dd className="tabular-nums-mono text-graphite-900">
                {formatAppDateTime(geofence.evaluated_at)}
              </dd>
            </div>
          </dl>

          {(geofence.is_stale || geofence.geofence_status === 'CHECK_FAILED') && (
            <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 rounded-control border border-fault-rust-700 bg-fault-rust-100 px-2 py-1.5 text-[11.5px] text-fault-rust-700">
              <span>
                {geofence.stale_reason ??
                  'Geofence verification previously failed. Retry against the assigned work zone.'}
              </span>
              {onReEvaluateGeofence && (
                <Button
                  type="button"
                  variant="secondary"
                  className="ui-button--compact min-h-9"
                  disabled={isReEvaluatingGeofence}
                  onClick={onReEvaluateGeofence}
                >
                  {isReEvaluatingGeofence
                    ? 'Re-evaluating...'
                    : geofence.geofence_status === 'CHECK_FAILED' && !geofence.is_stale
                      ? 'Retry geofence'
                      : 'Re-evaluate'}
                </Button>
              )}
            </div>
          )}

          <p className="mt-1.5 text-[11px] text-advisory-indigo-700">
            Advisory spatial check against the assigned work-zone polygon (max reliability
            threshold ±{geofence.max_accuracy_threshold_m} m). Does not decide QA acceptance or
            prove physical presence.
          </p>
        </div>
      )}
    </div>
  )
}
