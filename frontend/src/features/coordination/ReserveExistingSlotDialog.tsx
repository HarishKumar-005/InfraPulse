import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Alert, Badge, Button, Dialog, Input } from '../../components/ui/Primitives'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type {
  ReservationCheckResponse,
  ReservationRead,
  WorkPackageRead,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import { appDateTimeInputToUtcIso, utcIsoToAppDateTimeInput } from '../../utils/dateTime'
import { ConflictResultCard } from './ConflictResultCard'
import { formatAppDateTime, workPackageStatusVisual } from './statusHelpers'
import type { AvailabilityPreviewContext } from './WorkRequestFormPanel'

export interface ReserveExistingSlotDialogProps {
  projectId: string
  projectZoneMode?: 'DYNAMIC' | 'STATIC'
  workPackage: WorkPackageRead | null
  zoneReservations?: ReservationRead[]
  availableZoneIds?: ReadonlySet<string>
  authorizedPackageIds?: ReadonlySet<string>
  onClose: () => void
  onFocusZone?: (zoneId: string) => void
  onInspectPackage?: (workPackageId: string) => void
  onReserved?: (response: WorkPackageSubmissionResponse) => void
}

function ReserveExistingSlotFormBody({
  titleId,
  projectId,
  projectZoneMode,
  workPackage,
  zoneReservations,
  availableZoneIds,
  authorizedPackageIds,
  onClose,
  onFocusZone,
  onInspectPackage,
  onReserved,
}: {
  titleId: string
  projectId: string
  projectZoneMode?: 'DYNAMIC' | 'STATIC'
  workPackage: WorkPackageRead
  zoneReservations: ReservationRead[]
  availableZoneIds: ReadonlySet<string>
  authorizedPackageIds: ReadonlySet<string>
  onClose: () => void
  onFocusZone?: (zoneId: string) => void
  onInspectPackage?: (workPackageId: string) => void
  onReserved?: (response: WorkPackageSubmissionResponse) => void
}) {
  const formId = useId()
  const queryClient = useQueryClient()
  const startRef = useRef<HTMLInputElement>(null)
  const endRef = useRef<HTMLInputElement>(null)

  const [plannedStart, setPlannedStart] = useState(() =>
    utcIsoToAppDateTimeInput(workPackage.planned_start_at),
  )
  const [plannedEnd, setPlannedEnd] = useState(() =>
    utcIsoToAppDateTimeInput(workPackage.planned_end_at),
  )
  const [fieldErrors, setFieldErrors] = useState<{ plannedStart?: string; plannedEnd?: string }>({})
  const [apiError, setApiError] = useState<ApiError | null>(null)
  const [genericError, setGenericError] = useState<string | null>(null)
  const [latestPreview, setLatestPreview] = useState<AvailabilityPreviewContext | null>(null)
  const [blockedSubmission, setBlockedSubmission] =
    useState<WorkPackageSubmissionResponse | null>(null)

  const resolvedZoneMode: 'DYNAMIC' | 'STATIC' =
    workPackage.assigned_zone_mode ?? projectZoneMode ?? 'DYNAMIC'
  const resolvedZoneId = workPackage.zone_id ?? workPackage.work_zone_id
  const statusBadge = workPackageStatusVisual(workPackage.status)

  const existingZoneBookings = useMemo(
    () =>
      zoneReservations
        .filter((r) => r.status === 'CONFIRMED' && (r.zone_id ?? r.work_zone_id) === resolvedZoneId)
        .sort((a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime())
        .slice(0, 5),
    [resolvedZoneId, zoneReservations],
  )

  function invalidateProjectCaches() {
    void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['reservations', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package', projectId, workPackage.id] })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-readiness', projectId, workPackage.id],
    })
    void queryClient.invalidateQueries({ queryKey: ['work-package-dependencies', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-impact-graph', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-inspection-timeline', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['audit-events', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['projects', 'my-workspace'] })
  }

  const previewMutation = useMutation({
    mutationFn: (vars: { startUtcIso: string; endUtcIso: string }) => {
      const zoneTarget =
        resolvedZoneMode === 'STATIC'
          ? { zone_id: resolvedZoneId, zone_mode: 'STATIC' as const }
          : { work_zone_id: resolvedZoneId }
      return workPackageApi.checkAvailability(projectId, {
        ...zoneTarget,
        activity_type_id: workPackage.activity_type_id,
        planned_start_at: vars.startUtcIso,
        planned_end_at: vars.endUtcIso,
      })
    },
    onSuccess: (response: ReservationCheckResponse, vars) => {
      setApiError(null)
      setGenericError(null)
      setBlockedSubmission(null)
      setLatestPreview({
        title: workPackage.title,
        workZoneId: resolvedZoneId,
        workZoneName: workPackage.work_zone_name,
        activityCode: workPackage.activity_code,
        activityName: workPackage.activity_name,
        plannedStartAt: vars.startUtcIso,
        plannedEndAt: vars.endUtcIso,
        response,
      })
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setApiError(err)
        setGenericError(null)
      } else {
        setApiError(null)
        setGenericError('Unable to check slot availability right now.')
      }
    },
  })

  const reserveMutation = useMutation({
    mutationFn: (vars: { startUtcIso: string; endUtcIso: string }) => {
      const zoneTarget =
        resolvedZoneMode === 'STATIC'
          ? { zone_id: resolvedZoneId, zone_mode: 'STATIC' as const }
          : { work_zone_id: resolvedZoneId }
      return workPackageApi.reserveExistingSlot(projectId, workPackage.id, {
        ...zoneTarget,
        activity_type_id: workPackage.activity_type_id,
        planned_start_at: vars.startUtcIso,
        planned_end_at: vars.endUtcIso,
      })
    },
    onSuccess: (response) => {
      setApiError(null)
      setGenericError(null)
      setLatestPreview(null)
      invalidateProjectCaches()
      if (response.conflict_check.outcome === 'BLOCKED') {
        setBlockedSubmission(response)
        return
      }
      setBlockedSubmission(null)
      onReserved?.(response)
      onClose()
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setApiError(err)
        setGenericError(null)
      } else {
        setApiError(null)
        setGenericError('Unable to reserve schedule slot right now.')
      }
    },
  })

  const isBusy = previewMutation.isPending || reserveMutation.isPending

  function validateWindow(): { startUtcIso: string; endUtcIso: string } | null {
    const startUtcIso = appDateTimeInputToUtcIso(plannedStart)
    const endUtcIso = appDateTimeInputToUtcIso(plannedEnd)
    const nextErrors: { plannedStart?: string; plannedEnd?: string } = {}
    if (!plannedStart) {
      nextErrors.plannedStart = 'Planned start date and time are required.'
    } else if (!startUtcIso) {
      nextErrors.plannedStart = 'Enter a valid start date and time.'
    }
    if (!plannedEnd) {
      nextErrors.plannedEnd = 'Planned end date and time are required.'
    } else if (!endUtcIso) {
      nextErrors.plannedEnd = 'Enter a valid end date and time.'
    } else if (startUtcIso && new Date(endUtcIso).getTime() <= new Date(startUtcIso).getTime()) {
      nextErrors.plannedEnd = 'Planned end must be strictly after planned start.'
    }

    setFieldErrors(nextErrors)
    if (nextErrors.plannedStart) {
      startRef.current?.focus()
      return null
    }
    if (nextErrors.plannedEnd) {
      endRef.current?.focus()
      return null
    }
    if (!startUtcIso || !endUtcIso) {
      return null
    }
    return { startUtcIso, endUtcIso }
  }

  function handleCheckAvailability() {
    if (isBusy) return
    setApiError(null)
    setGenericError(null)
    const windowIso = validateWindow()
    if (!windowIso) return
    previewMutation.mutate(windowIso)
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isBusy) return
    setApiError(null)
    setGenericError(null)
    const windowIso = validateWindow()
    if (!windowIso) return
    reserveMutation.mutate(windowIso)
  }

  return (
    <div className="space-y-4">
      <div className="border-b border-line-200 pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id={titleId} className="text-[18px] font-semibold text-graphite-900">
            Reserve Slot for Work Package
          </h2>
          <Badge className={`rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${statusBadge.classes}`}>
            {statusBadge.label}
          </Badge>
        </div>
        <p className="mt-1 text-[13px] text-graphite-700">
          Choose a non-conflicting schedule window to confirm this existing request without creating a duplicate work package.
        </p>
      </div>

      <dl className="grid grid-cols-1 gap-2 rounded-control border border-line-200 bg-survey-50 p-3 text-[12.5px] sm:grid-cols-2">
        <div>
          <dt className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
            Work Package
          </dt>
          <dd className="mt-0.5 font-semibold text-graphite-900">{workPackage.title}</dd>
        </div>
        <div>
          <dt className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
            Contractor
          </dt>
          <dd className="mt-0.5 font-medium text-graphite-900">{workPackage.contractor_name}</dd>
        </div>
        <div>
          <dt className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
            Assigned Zone
          </dt>
          <dd className="mt-0.5 font-medium text-graphite-900">
            {workPackage.zone_code
              ? `[${workPackage.zone_code}] ${workPackage.work_zone_name}`
              : workPackage.work_zone_name}
          </dd>
        </div>
        <div>
          <dt className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
            Activity
          </dt>
          <dd className="mt-0.5 font-medium text-graphite-900">{workPackage.activity_name}</dd>
        </div>
      </dl>

      {existingZoneBookings.length > 0 && (
        <div className="rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px]">
          <p className="font-semibold text-graphite-900">Existing confirmed zone bookings (IST)</p>
          <ul className="mt-1 space-y-0.5 tabular-nums-mono text-[11.5px] text-graphite-700">
            {existingZoneBookings.map((booking) => (
              <li key={booking.id}>
                {formatAppDateTime(booking.start_at)} → {formatAppDateTime(booking.end_at)} ·{' '}
                <span className="font-sans font-medium text-graphite-900">
                  {booking.activity_name}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {(apiError || genericError) && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] text-hazard-crimson-700"
        >
          <p className="font-semibold text-graphite-900">
            {apiError ? apiError.message : genericError}
          </p>
        </Alert>
      )}

      {(blockedSubmission || latestPreview) && (
        <ConflictResultCard
          submission={blockedSubmission}
          preview={latestPreview}
          availableZoneIds={availableZoneIds}
          authorizedPackageIds={authorizedPackageIds}
          onFocusZone={onFocusZone}
          onInspectPackage={(targetWpId) => {
            onClose()
            onInspectPackage?.(targetWpId)
          }}
          onDismiss={() => {
            setBlockedSubmission(null)
            setLatestPreview(null)
          }}
        />
      )}

      <form onSubmit={handleSubmit} noValidate aria-labelledby={titleId} className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor={`${formId}-start`}
              className="block text-[12px] font-semibold text-graphite-700"
            >
              Planned start (IST) <span aria-hidden="true">*</span>
            </label>
            <Input
              ref={startRef}
              id={`${formId}-start`}
              name="planned_start_at"
              type="datetime-local"
              value={plannedStart}
              onChange={(e) => {
                setPlannedStart(e.target.value)
                setFieldErrors((prev) => ({ ...prev, plannedStart: undefined }))
              }}
              aria-invalid={fieldErrors.plannedStart ? 'true' : 'false'}
              aria-describedby={fieldErrors.plannedStart ? `${formId}-start-err` : undefined}
              className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[13.5px] text-graphite-900"
            />
            {fieldErrors.plannedStart && (
              <p id={`${formId}-start-err`} className="mt-1 text-[12px] text-hazard-crimson-700">
                {fieldErrors.plannedStart}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor={`${formId}-end`}
              className="block text-[12px] font-semibold text-graphite-700"
            >
              Planned end (IST) <span aria-hidden="true">*</span>
            </label>
            <Input
              ref={endRef}
              id={`${formId}-end`}
              name="planned_end_at"
              type="datetime-local"
              value={plannedEnd}
              onChange={(e) => {
                setPlannedEnd(e.target.value)
                setFieldErrors((prev) => ({ ...prev, plannedEnd: undefined }))
              }}
              aria-invalid={fieldErrors.plannedEnd ? 'true' : 'false'}
              aria-describedby={fieldErrors.plannedEnd ? `${formId}-end-err` : undefined}
              className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[13.5px] text-graphite-900"
            />
            {fieldErrors.plannedEnd && (
              <p id={`${formId}-end-err`} className="mt-1 text-[12px] text-hazard-crimson-700">
                {fieldErrors.plannedEnd}
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line-200 pt-3">
          <Button type="button" variant="secondary" disabled={isBusy} onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={isBusy}
            onClick={handleCheckAvailability}
          >
            {previewMutation.isPending ? 'Checking...' : 'Check availability'}
          </Button>
          <Button type="submit" variant="primary" disabled={isBusy}>
            {reserveMutation.isPending ? 'Reserving slot...' : 'Confirm Slot Reservation'}
          </Button>
        </div>
      </form>
    </div>
  )
}

export function ReserveExistingSlotDialog({
  projectId,
  projectZoneMode,
  workPackage,
  zoneReservations = [],
  availableZoneIds = new Set<string>(),
  authorizedPackageIds = new Set<string>(),
  onClose,
  onFocusZone,
  onInspectPackage,
  onReserved,
}: ReserveExistingSlotDialogProps) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (workPackage) {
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
  }, [workPackage])

  return (
    <Dialog
      ref={dialogRef}
      aria-labelledby={workPackage ? titleId : undefined}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      className="max-h-[90vh] w-[calc(100%-2rem)] max-w-2xl overflow-y-auto rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900 shadow-lg"
    >
      {workPackage ? (
        <ReserveExistingSlotFormBody
          key={workPackage.id}
          titleId={titleId}
          projectId={projectId}
          projectZoneMode={projectZoneMode}
          workPackage={workPackage}
          zoneReservations={zoneReservations}
          availableZoneIds={availableZoneIds}
          authorizedPackageIds={authorizedPackageIds}
          onClose={onClose}
          onFocusZone={onFocusZone}
          onInspectPackage={onInspectPackage}
          onReserved={onReserved}
        />
      ) : null}
    </Dialog>
  )
}
