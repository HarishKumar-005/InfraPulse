import { Alert, Button, Input, Select, Textarea } from '../../components/ui/Primitives'
import { useMutation } from '@tanstack/react-query'
import { useId, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { ActivityTypeRead } from '../../types/activity'
import type {
  AssignableEngineerRead,
  ReservationCheckRequest,
  ReservationCheckResponse,
  ReservationRead,
  WorkPackageCreateRequest,
  WorkPackageSubmissionResponse,
} from '../../types/workPackage'
import type { WorkZoneFeature, ZoneMode } from '../../types/workZone'
import { appDateTimeInputToUtcIso, formatAppDateTime } from './statusHelpers'

interface FieldErrors {
  title?: string
  workZoneId?: string
  activityTypeId?: string
  plannedStart?: string
  plannedEnd?: string
}

export interface AvailabilityPreviewContext {
  response: ReservationCheckResponse
  title: string
  workZoneId: string
  workZoneName: string
  activityCode: string
  activityName: string
  plannedStartAt: string
  plannedEndAt: string
}

export interface WorkRequestFormPanelProps {
  projectId: string
  projectZoneMode?: ZoneMode
  activeZones: WorkZoneFeature[]
  activeActivities: ActivityTypeRead[]
  activitiesLoading: boolean
  activitiesError: unknown
  onRetryActivities: () => void
  assignableEngineers?: AssignableEngineerRead[]
  assignableEngineersLoading?: boolean
  assignableEngineersError?: unknown
  onRetryAssignableEngineers?: () => void
  zoneReservations?: readonly ReservationRead[]
  zoneReservationsScopeLabel?: string
  hideHeader?: boolean
  onPreviewed: (preview: AvailabilityPreviewContext) => void
  onSubmitted: (result: WorkPackageSubmissionResponse) => void
}

export function WorkRequestFormPanel({
  projectId,
  projectZoneMode = 'DYNAMIC',
  activeZones,
  activeActivities,
  activitiesLoading,
  activitiesError,
  onRetryActivities,
  assignableEngineers = [],
  assignableEngineersLoading = false,
  assignableEngineersError = null,
  onRetryAssignableEngineers,
  zoneReservations = [],
  zoneReservationsScopeLabel = 'Confirmed bookings in this zone',
  hideHeader = false,
  onPreviewed,
  onSubmitted,
}: WorkRequestFormPanelProps) {
  const formId = useId()
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [workZoneId, setWorkZoneId] = useState('')
  const [activityTypeId, setActivityTypeId] = useState('')
  const [assignedEngineerId, setAssignedEngineerId] = useState('')
  const [plannedStart, setPlannedStart] = useState('')
  const [plannedEnd, setPlannedEnd] = useState('')

  const [touched, setTouched] = useState<Record<keyof FieldErrors, boolean>>({
    title: false,
    workZoneId: false,
    activityTypeId: false,
    plannedStart: false,
    plannedEnd: false,
  })
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [apiError, setApiError] = useState<ApiError | null>(null)
  const [genericError, setGenericError] = useState<string | null>(null)

  const titleRef = useRef<HTMLInputElement>(null)
  const zoneRef = useRef<HTMLSelectElement>(null)
  const activityRef = useRef<HTMLSelectElement>(null)
  const startRef = useRef<HTMLInputElement>(null)
  const endRef = useRef<HTMLInputElement>(null)

  const previewMutation = useMutation({
    mutationFn: (payload: ReservationCheckRequest) =>
      workPackageApi.checkAvailability(projectId, payload),
    onSuccess: (response, payload) => {
      setApiError(null)
      setGenericError(null)
      const requestedZoneId = payload.zone_id ?? payload.work_zone_id ?? ''
      const zoneObj = activeZones.find((z) => z.id === requestedZoneId)
      const actObj = activeActivities.find((a) => a.id === payload.activity_type_id)
      onPreviewed({
        response,
        title: title.trim() || 'Proposed work request',
        workZoneId: requestedZoneId,
        workZoneName: zoneObj?.properties.name ?? requestedZoneId,
        activityCode: actObj?.code ?? payload.activity_type_id,
        activityName: actObj?.name ?? '',
        plannedStartAt: payload.planned_start_at,
        plannedEndAt: payload.planned_end_at,
      })
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError) {
        setApiError(err)
        setGenericError(null)
      } else {
        setApiError(null)
        setGenericError('Unable to check reservation availability. Please retry.')
      }
    },
  })

  const submitMutation = useMutation({
    mutationFn: (payload: WorkPackageCreateRequest) =>
      workPackageApi.submitRequest(projectId, payload),
    onSuccess: (response) => {
      setApiError(null)
      setGenericError(null)
      onSubmitted(response)
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError) {
        setApiError(err)
        setGenericError(null)
      } else {
        setApiError(null)
        setGenericError('Unable to submit work request. Please retry.')
      }
    },
  })

  const isBusy = previewMutation.isPending || submitMutation.isPending

  function validateField(
    field: keyof FieldErrors,
    snapshot?: {
      title?: string
      workZoneId?: string
      activityTypeId?: string
      plannedStart?: string
      plannedEnd?: string
    },
  ): string | undefined {
    const t = (snapshot?.title ?? title).trim()
    const z = snapshot?.workZoneId ?? workZoneId
    const a = snapshot?.activityTypeId ?? activityTypeId
    const s = snapshot?.plannedStart ?? plannedStart
    const e = snapshot?.plannedEnd ?? plannedEnd

    switch (field) {
      case 'title':
        if (!t) return 'Work-package title is required.'
        if (t.length > 200) return 'Work-package title must be at most 200 characters.'
        return undefined
      case 'workZoneId':
        if (!z) return 'Select an active work zone.'
        return undefined
      case 'activityTypeId':
        if (!a) return 'Select an active infrastructure activity.'
        return undefined
      case 'plannedStart': {
        if (!s) return 'Planned start date and time are required.'
        if (!appDateTimeInputToUtcIso(s)) return 'Enter a valid start date and time.'
        return undefined
      }
      case 'plannedEnd': {
        if (!e) return 'Planned end date and time are required.'
        const endIso = appDateTimeInputToUtcIso(e)
        if (!endIso) return 'Enter a valid end date and time.'
        const startIso = appDateTimeInputToUtcIso(s)
        if (startIso && new Date(endIso).getTime() <= new Date(startIso).getTime()) {
          return 'Planned end must be strictly after planned start.'
        }
        return undefined
      }
    }
  }

  function handleBlur(field: keyof FieldErrors) {
    setTouched((prev) => ({ ...prev, [field]: true }))
    const err = validateField(field)
    setFieldErrors((prev) => ({ ...prev, [field]: err }))
  }

  function focusAndCheckSlotValidation(requireTitle: boolean): {
    startUtcIso: string
    endUtcIso: string
  } | null {
    const nextErrors: FieldErrors = {
      title: requireTitle ? validateField('title') : fieldErrors.title,
      workZoneId: validateField('workZoneId'),
      activityTypeId: validateField('activityTypeId'),
      plannedStart: validateField('plannedStart'),
      plannedEnd: validateField('plannedEnd'),
    }
    setTouched((prev) => ({
      title: requireTitle ? true : prev.title,
      workZoneId: true,
      activityTypeId: true,
      plannedStart: true,
      plannedEnd: true,
    }))
    setFieldErrors(nextErrors)

    if (requireTitle && nextErrors.title) {
      titleRef.current?.focus()
      return null
    }
    if (nextErrors.workZoneId) {
      zoneRef.current?.focus()
      return null
    }
    if (nextErrors.activityTypeId) {
      activityRef.current?.focus()
      return null
    }
    if (nextErrors.plannedStart) {
      startRef.current?.focus()
      return null
    }
    if (nextErrors.plannedEnd) {
      endRef.current?.focus()
      return null
    }

    const startUtcIso = appDateTimeInputToUtcIso(plannedStart)
    const endUtcIso = appDateTimeInputToUtcIso(plannedEnd)
    if (!startUtcIso || !endUtcIso) {
      return null
    }
    return { startUtcIso, endUtcIso }
  }

  function handleCheckAvailability() {
    if (isBusy) {
      return
    }
    setApiError(null)
    setGenericError(null)
    const windowIso = focusAndCheckSlotValidation(false)
    if (!windowIso) {
      return
    }
    const zoneTarget =
      projectZoneMode === 'STATIC'
        ? { zone_id: workZoneId, zone_mode: 'STATIC' as const }
        : { work_zone_id: workZoneId }
    previewMutation.mutate({
      ...zoneTarget,
      activity_type_id: activityTypeId,
      planned_start_at: windowIso.startUtcIso,
      planned_end_at: windowIso.endUtcIso,
    })
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isBusy) {
      return
    }
    setApiError(null)
    setGenericError(null)

    const windowIso = focusAndCheckSlotValidation(true)
    if (!windowIso) {
      return
    }

    const zoneTarget =
      projectZoneMode === 'STATIC'
        ? { zone_id: workZoneId, zone_mode: 'STATIC' as const }
        : { work_zone_id: workZoneId }
    submitMutation.mutate({
      title: title.trim(),
      description: description.trim() ? description.trim() : null,
      ...zoneTarget,
      activity_type_id: activityTypeId,
      ...(assignedEngineerId ? { assigned_engineer_id: assignedEngineerId } : {}),
      planned_start_at: windowIso.startUtcIso,
      planned_end_at: windowIso.endUtcIso,
    })
  }

  const startUtcPreview = appDateTimeInputToUtcIso(plannedStart)
  const endUtcPreview = appDateTimeInputToUtcIso(plannedEnd)
  const selectedZoneConfirmedBookings = workZoneId
    ? zoneReservations
        .filter((res) => res.work_zone_id === workZoneId && res.status === 'CONFIRMED')
        .sort((a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime())
        .slice(0, 5)
    : []

  return (
    <section
      aria-labelledby={`${formId}-heading`}
      className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4"
    >
      {hideHeader ? (
        <h2 id={`${formId}-heading`} className="visually-hidden">
          Submit Work Request
        </h2>
      ) : (
        <div className="border-b border-line-200 pb-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              id={`${formId}-heading`}
              className="text-[16px] leading-[24px] font-semibold text-graphite-900"
            >
              Submit Work Request
            </h2>
            <span className="rounded-badge border border-line-300 bg-survey-50 px-2 py-0.5 text-[11px] font-semibold text-graphite-700">
              {projectZoneMode === 'STATIC' ? 'Static grid zones' : 'Dynamic zones'}
            </span>
          </div>
          <p className="mt-0.5 text-[12px] text-graphite-700">
            Check availability first or submit directly for atomic zone and schedule validation.
          </p>
        </div>
      )}

      {activitiesError != null && (
        <Alert
          role="alert"
          className="mt-3 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[12px] text-hazard-crimson-700"
        >
          <p>Unable to load active project activities.</p>
          <Button
            type="button"
            onClick={onRetryActivities}
            variant="danger-outline" className="mt-2"
          >
            Retry activities
          </Button>
        </Alert>
      )}

      {(apiError || genericError) && (
        <Alert
          role="alert"
          className="mt-3 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] text-hazard-crimson-700"
        >
          {apiError ? (
            <>
              <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide">
                HTTP {apiError.status || 'ERROR'} · {apiError.code}
              </p>
              <p className="mt-1 font-medium text-graphite-900">{apiError.message}</p>
              {apiError.details.length > 0 && (
                <ul className="mt-2 list-disc space-y-1 pl-4 text-[12px] text-graphite-900">
                  {apiError.details.map((detail, idx) => (
                    <li key={`${detail.code}-${detail.field ?? idx}`}>
                      {detail.field ? (
                        <span className="tabular-nums-mono font-semibold">{detail.field}: </span>
                      ) : null}
                      {detail.message}
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <p>{genericError}</p>
          )}
        </Alert>
      )}

      <form
        onSubmit={handleSubmit}
        noValidate
        aria-labelledby={`${formId}-heading`}
        className="mt-3 space-y-3"
      >
        <div>
          <label
            htmlFor={`${formId}-title`}
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Work-package title <span aria-hidden="true">*</span>
          </label>
          <Input
            ref={titleRef}
            id={`${formId}-title`}
            name="title"
            type="text"
            maxLength={200}
            required
            placeholder="WP-NQ04-CABLE-002"
            value={title}
            onChange={(e) => {
              const next = e.target.value
              setTitle(next)
              if (touched.title || fieldErrors.title) {
                setFieldErrors((prev) => ({
                  ...prev,
                  title: validateField('title', { title: next }),
                }))
              }
            }}
            onBlur={() => handleBlur('title')}
            aria-invalid={fieldErrors.title ? 'true' : 'false'}
            aria-describedby={fieldErrors.title ? `${formId}-title-err` : undefined}
            className="mt-1 block min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
          />
          {fieldErrors.title && (
            <p id={`${formId}-title-err`} className="mt-1 text-[12px] text-hazard-crimson-700">
              {fieldErrors.title}
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor={`${formId}-description`}
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Description (optional)
          </label>
          <Textarea
            id={`${formId}-description`}
            name="description"
            rows={2}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="mt-1 block w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
          />
        </div>

        <div>
          <label
            htmlFor={`${formId}-zone`}
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Active work zone <span aria-hidden="true">*</span>
          </label>
          <Select
            ref={zoneRef}
            id={`${formId}-zone`}
            name="work_zone_id"
            required
            value={workZoneId}
            onChange={(e) => {
              const next = e.target.value
              setWorkZoneId(next)
              if (touched.workZoneId || fieldErrors.workZoneId) {
                setFieldErrors((prev) => ({
                  ...prev,
                  workZoneId: validateField('workZoneId', { workZoneId: next }),
                }))
              }
            }}
            onBlur={() => handleBlur('workZoneId')}
            aria-invalid={fieldErrors.workZoneId ? 'true' : 'false'}
            aria-describedby={fieldErrors.workZoneId ? `${formId}-zone-err` : undefined}
            className="mt-1 block min-h-11 w-full text-[14px]"
          >
            <option value="">
              {activeZones.length === 0 ? 'No active zones available' : 'Select active work zone'}
            </option>
            {activeZones.map((zone) => (
              <option key={zone.id} value={zone.id}>
                {zone.properties.zone_code
                  ? `[${zone.properties.zone_code}] ${zone.properties.name}`
                  : zone.properties.name}
              </option>
            ))}
          </Select>
          {fieldErrors.workZoneId && (
            <p id={`${formId}-zone-err`} className="mt-1 text-[12px] text-hazard-crimson-700">
              {fieldErrors.workZoneId}
            </p>
          )}
          {selectedZoneConfirmedBookings.length > 0 && (
            <div className="mt-2 rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px]">
              <p className="font-semibold text-graphite-900">{zoneReservationsScopeLabel}</p>
              <ul className="mt-1 space-y-0.5 tabular-nums-mono text-[11.5px] text-graphite-700">
                {selectedZoneConfirmedBookings.map((booking) => (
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
        </div>

        <div>
          <label
            htmlFor={`${formId}-activity`}
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Active activity <span aria-hidden="true">*</span>
          </label>
          <Select
            ref={activityRef}
            id={`${formId}-activity`}
            name="activity_type_id"
            required
            disabled={activitiesLoading}
            value={activityTypeId}
            onChange={(e) => {
              const next = e.target.value
              setActivityTypeId(next)
              if (touched.activityTypeId || fieldErrors.activityTypeId) {
                setFieldErrors((prev) => ({
                  ...prev,
                  activityTypeId: validateField('activityTypeId', { activityTypeId: next }),
                }))
              }
            }}
            onBlur={() => handleBlur('activityTypeId')}
            aria-invalid={fieldErrors.activityTypeId ? 'true' : 'false'}
            aria-describedby={fieldErrors.activityTypeId ? `${formId}-activity-err` : undefined}
            className="mt-1 block min-h-11 w-full text-[14px]"
          >
            <option value="">
              {activitiesLoading ? 'Loading activities...' : 'Select activity type'}
            </option>
            {activeActivities.map((act) => (
              <option key={act.id} value={act.id}>
                {act.code} — {act.name}
              </option>
            ))}
          </Select>
            {fieldErrors.activityTypeId && (
            <p id={`${formId}-activity-err`} className="mt-1 text-[12px] text-hazard-crimson-700">
              {fieldErrors.activityTypeId}
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor={`${formId}-engineer`}
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Assigned Field Engineer (optional)
          </label>
          <Select
            id={`${formId}-engineer`}
            name="assigned_engineer_id"
            value={assignedEngineerId}
            disabled={isBusy || assignableEngineersLoading}
            onChange={(e) => setAssignedEngineerId(e.target.value)}
            aria-describedby={`${formId}-engineer-help`}
            className="mt-1 block min-h-11 w-full text-[14px]"
          >
            <option value="">
              {assignableEngineersLoading
                ? 'Loading active Field Engineers...'
                : 'Unassigned (assign later)'}
            </option>
            {assignableEngineers.map((eng) => (
              <option key={eng.user_id} value={eng.user_id}>
                {eng.display_name} ({eng.email})
              </option>
            ))}
          </Select>
          <p id={`${formId}-engineer-help`} className="mt-1 text-[12px] text-graphite-500">
            {assignableEngineersError != null
              ? 'Unable to load contractor Field Engineers.'
              : assignableEngineers.length === 0 && !assignableEngineersLoading
                ? 'No active Field Engineer accounts found for your contractor.'
                : 'Assign now or leave unassigned until ready for execution.'}
          </p>
          {assignableEngineersError != null && onRetryAssignableEngineers && (
            <Button
              type="button"
              onClick={onRetryAssignableEngineers}
              variant="outline"
              className="mt-1.5"
            >
              Retry engineer list
            </Button>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3">
          <div>
            <label
              htmlFor={`${formId}-start`}
              className="block text-[12px] font-semibold text-graphite-700"
            >
              Planned start (IST — Asia/Kolkata → UTC) <span aria-hidden="true">*</span>
            </label>
            <Input
              ref={startRef}
              id={`${formId}-start`}
              name="planned_start"
              type="datetime-local"
              required
              value={plannedStart}
              onChange={(e) => {
                const next = e.target.value
                setPlannedStart(next)
                if (touched.plannedStart || fieldErrors.plannedStart || touched.plannedEnd) {
                  setFieldErrors((prev) => ({
                    ...prev,
                    plannedStart: validateField('plannedStart', { plannedStart: next }),
                    plannedEnd: touched.plannedEnd
                      ? validateField('plannedEnd', { plannedStart: next })
                      : prev.plannedEnd,
                  }))
                }
              }}
              onBlur={() => handleBlur('plannedStart')}
              aria-invalid={fieldErrors.plannedStart ? 'true' : 'false'}
              aria-describedby={fieldErrors.plannedStart ? `${formId}-start-err` : undefined}
              className="mt-1 block min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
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
              Planned end (IST — Asia/Kolkata → UTC) <span aria-hidden="true">*</span>
            </label>
            <Input
              ref={endRef}
              id={`${formId}-end`}
              name="planned_end"
              type="datetime-local"
              required
              value={plannedEnd}
              onChange={(e) => {
                const next = e.target.value
                setPlannedEnd(next)
                if (touched.plannedEnd || fieldErrors.plannedEnd) {
                  setFieldErrors((prev) => ({
                    ...prev,
                    plannedEnd: validateField('plannedEnd', { plannedEnd: next }),
                  }))
                }
              }}
              onBlur={() => handleBlur('plannedEnd')}
              aria-invalid={fieldErrors.plannedEnd ? 'true' : 'false'}
              aria-describedby={fieldErrors.plannedEnd ? `${formId}-end-err` : undefined}
              className="mt-1 block min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
            />
            {fieldErrors.plannedEnd && (
              <p id={`${formId}-end-err`} className="mt-1 text-[12px] text-hazard-crimson-700">
                {fieldErrors.plannedEnd}
              </p>
            )}
          </div>
        </div>

        {(startUtcPreview || endUtcPreview) && (
          <div className="rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700 tabular-nums-mono">
            Schedule window (IST): {startUtcPreview ? formatAppDateTime(startUtcPreview) : '—'} →{' '}
            {endUtcPreview ? formatAppDateTime(endUtcPreview) : '—'}
          </div>
        )}

        <div className="flex flex-col gap-2 sm:flex-row">
          <Button
            type="button"
            disabled={isBusy}
            onClick={handleCheckAvailability}
            variant="outline"
            className="min-h-12 w-full sm:min-h-11 sm:flex-1"
          >
            {previewMutation.isPending ? 'Checking...' : 'Check availability'}
          </Button>

          <Button
            type="submit"
            disabled={isBusy}
            variant="primary"
            className="min-h-12 w-full sm:min-h-11 sm:flex-1"
          >
            {submitMutation.isPending ? 'Submitting work request...' : 'Create work package'}
          </Button>
        </div>
      </form>
    </section>
  )
}
