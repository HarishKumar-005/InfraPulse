import { Alert, Badge, Button, Dialog, Select, Table, Textarea } from '../../components/ui/Primitives'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { RoleCode, WorkPackageStatus } from '../../types/domain'
import type { WorkPackageReadinessDetailResponse } from '../../types/dependency'
import type {
  AssignableEngineerRead,
  ReservationRead,
  ReservationStatus,
  WorkPackageRead,
} from '../../types/workPackage'
import {
  formatAppDateTime,
  reservationStatusVisual,
  workPackageStatusVisual,
} from './statusHelpers'

const WORK_PACKAGE_STATUS_OPTIONS: readonly WorkPackageStatus[] = [
  'DRAFT',
  'REQUESTED',
  'RESERVED',
  'BLOCKED',
  'READY_TO_START',
  'IN_PROGRESS',
  'EVIDENCE_PENDING',
  'UNDER_INSPECTION',
  'REWORK_REQUIRED',
  'ACCEPTED',
  'CANCELLED',
]

const NON_CANCELLABLE_STATUSES: ReadonlySet<WorkPackageStatus> = new Set([
  'IN_PROGRESS',
  'EVIDENCE_PENDING',
  'UNDER_INSPECTION',
  'REWORK_REQUIRED',
  'ACCEPTED',
  'CANCELLED',
])

const LOCKED_ASSIGNMENT_STATUSES: ReadonlySet<WorkPackageStatus> = new Set([
  'IN_PROGRESS',
  'EVIDENCE_PENDING',
  'UNDER_INSPECTION',
])

const TERMINAL_ASSIGNMENT_STATUSES: ReadonlySet<WorkPackageStatus> = new Set([
  'ACCEPTED',
  'CANCELLED',
])

export interface WorkPackagesAndReservationsPanelProps {
  projectId: string
  isProjectActive: boolean
  myRoleCode: RoleCode
  myContractorId: string | null
  currentUserId: string | null
  allPackages: WorkPackageRead[]
  workPackages: WorkPackageRead[]
  workPackagesLoading: boolean
  workPackagesError: unknown
  onRetryWorkPackages: () => void
  wpStatusFilter: WorkPackageStatus | ''
  onWpStatusFilterChange: (next: WorkPackageStatus | '') => void
  reservations: ReservationRead[]
  confirmedReservations: ReservationRead[]
  reservationsLoading: boolean
  reservationsError: unknown
  onRetryReservations: () => void
  resStatusFilter: ReservationStatus | ''
  onResStatusFilterChange: (next: ReservationStatus | '') => void
  selectedWorkPackageId: string | null
  selectedReadiness: WorkPackageReadinessDetailResponse | null
  availableZoneIds: ReadonlySet<string>
  assignableEngineers?: AssignableEngineerRead[]
  assignableEngineersLoading?: boolean
  assignableEngineersError?: unknown
  onRetryAssignableEngineers?: () => void
  onSelectWorkPackage: (workPackageId: string) => void
  onFocusZone: (zoneId: string) => void
}

export function WorkPackagesAndReservationsPanel({
  projectId,
  isProjectActive,
  myRoleCode,
  myContractorId,
  currentUserId,
  allPackages,
  workPackages,
  workPackagesLoading,
  workPackagesError,
  onRetryWorkPackages,
  wpStatusFilter,
  onWpStatusFilterChange,
  reservations,
  confirmedReservations,
  reservationsLoading,
  reservationsError,
  onRetryReservations,
  resStatusFilter,
  onResStatusFilterChange,
  selectedWorkPackageId,
  selectedReadiness,
  availableZoneIds,
  assignableEngineers = [],
  assignableEngineersLoading = false,
  assignableEngineersError = null,
  onRetryAssignableEngineers,
  onSelectWorkPackage,
  onFocusZone,
}: WorkPackagesAndReservationsPanelProps) {
  const baseId = useId()
  const cancelDialogTitleId = useId()
  const assignDialogTitleId = useId()
  const queryClient = useQueryClient()

  const [activeTab, setActiveTab] = useState<'packages' | 'reservations'>('packages')
  const [pendingCancelRes, setPendingCancelRes] = useState<ReservationRead | null>(null)
  const [cancelReason, setCancelReason] = useState('')
  const [cancelReasonError, setCancelReasonError] = useState<string | null>(null)
  const [cancelNotice, setCancelNotice] = useState<string | null>(null)
  const [cancelError, setCancelError] = useState<ApiError | null>(null)
  const [cancelGenericError, setCancelGenericError] = useState<string | null>(null)
  const [pendingAssignWp, setPendingAssignWp] = useState<WorkPackageRead | null>(null)
  const [selectedEngineerId, setSelectedEngineerId] = useState('')
  const [assignReason, setAssignReason] = useState('')
  const [assignEngineerError, setAssignEngineerError] = useState<string | null>(null)
  const [assignReasonError, setAssignReasonError] = useState<string | null>(null)
  const [assignNotice, setAssignNotice] = useState<string | null>(null)
  const [assignError, setAssignError] = useState<ApiError | null>(null)
  const [assignGenericError, setAssignGenericError] = useState<string | null>(null)
  const [activeTransition, setActiveTransition] = useState<{
    workPackageId: string
    action: 'start' | 'submit-for-evidence'
  } | null>(null)
  const [executionNotice, setExecutionNotice] = useState<string | null>(null)
  const [executionError, setExecutionError] = useState<ApiError | null>(null)
  const [executionGenericError, setExecutionGenericError] = useState<string | null>(null)

  const cancelDialogRef = useRef<HTMLDialogElement>(null)
  const reasonRef = useRef<HTMLTextAreaElement>(null)
  const assignDialogRef = useRef<HTMLDialogElement>(null)
  const assignEngineerSelectRef = useRef<HTMLSelectElement>(null)
  const assignReasonRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const dialog = cancelDialogRef.current
    if (!dialog) {
      return
    }
    if (pendingCancelRes) {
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
  }, [pendingCancelRes])

  useEffect(() => {
    const dialog = assignDialogRef.current
    if (!dialog) {
      return
    }
    if (pendingAssignWp) {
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
  }, [pendingAssignWp])

  function invalidateCoordinationQueries() {
    void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['reservations', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-dependencies', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-readiness', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-impact-graph', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-evidence-checklist', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-inspection-timeline', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['audit-events', projectId] })
  }

  const assignMutation = useMutation({
    mutationFn: (args: { workPackageId: string; engineerId: string | null; reason: string | null }) =>
      workPackageApi.assignEngineer(projectId, args.workPackageId, {
        assigned_engineer_id: args.engineerId,
        reason: args.reason,
      }),
    onSuccess: (response) => {
      setPendingAssignWp(null)
      setAssignReason('')
      setAssignEngineerError(null)
      setAssignReasonError(null)
      setAssignError(null)
      setAssignGenericError(null)
      const wp = response.work_package
      if (response.mutation_status === 'UNCHANGED') {
        setAssignNotice(`Engineer assignment for "${wp.title}" is unchanged.`)
      } else if (response.mutation_status === 'UNASSIGNED') {
        setAssignNotice(`Cleared Field Engineer assignment for "${wp.title}".`)
      } else {
        setAssignNotice(
          `Assigned ${wp.assigned_engineer_name ?? wp.assigned_engineer_id ?? 'Field Engineer'} to "${wp.title}".`,
        )
      }
      invalidateCoordinationQueries()
    },
    onError: (err: unknown) => {
      setPendingAssignWp(null)
      setAssignNotice(null)
      if (err instanceof ApiError) {
        setAssignError(err)
        setAssignGenericError(null)
        invalidateCoordinationQueries()
      } else {
        setAssignError(null)
        setAssignGenericError('Unable to update Field Engineer assignment. Please retry.')
      }
    },
  })

  const cancelMutation = useMutation({
    mutationFn: (args: { reservationId: string; reason: string }) =>
      workPackageApi.cancelReservation(projectId, args.reservationId, { reason: args.reason }),
    onSuccess: (response) => {
      setPendingCancelRes(null)
      setCancelReason('')
      setCancelReasonError(null)
      setCancelError(null)
      setCancelGenericError(null)
      setCancelNotice(
        `Reservation ${response.reservation_status} (${response.mutation_status}). Work package ${response.work_package_id} is now ${response.work_package_status}.`,
      )
      invalidateCoordinationQueries()
    },
    onError: (err: unknown) => {
      setPendingCancelRes(null)
      setCancelNotice(null)
      if (err instanceof ApiError) {
        setCancelError(err)
        setCancelGenericError(null)
      } else {
        setCancelError(null)
        setCancelGenericError('Unable to cancel reservation. Please retry.')
      }
    },
  })

  const executionMutation = useMutation({
    mutationFn: (args: { workPackageId: string; action: 'start' | 'submit-for-evidence' }) =>
      args.action === 'start'
        ? workPackageApi.startWorkPackage(projectId, args.workPackageId)
        : workPackageApi.submitWorkPackageForEvidence(projectId, args.workPackageId),
    onMutate: (args) => {
      setActiveTransition(args)
      setExecutionNotice(null)
      setExecutionError(null)
      setExecutionGenericError(null)
    },
    onSuccess: (response) => {
      setExecutionError(null)
      setExecutionGenericError(null)
      const pendingSuffix =
        response.status === 'EVIDENCE_PENDING'
          ? ' Required completion evidence is now pending.'
          : ''
      setExecutionNotice(
        `Work package ${response.work_package_id} transitioned from ${response.previous_status} to ${response.status} (${response.mutation_status}) at ${formatAppDateTime(response.transitioned_at)}.${pendingSuffix}`,
      )
      invalidateCoordinationQueries()
    },
    onError: (err: unknown, args) => {
      setExecutionNotice(null)
      onSelectWorkPackage(args.workPackageId)
      if (err instanceof ApiError) {
        setExecutionError(err)
        setExecutionGenericError(null)
        invalidateCoordinationQueries()
      } else {
        setExecutionError(null)
        setExecutionGenericError('Unable to update work-package execution state. Please retry.')
      }
    },
    onSettled: () => {
      setActiveTransition(null)
    },
  })

  function getEligibleExecutionAction(wp: WorkPackageRead): 'start' | 'submit-for-evidence' | null {
    if (
      !isProjectActive ||
      myRoleCode !== 'FIELD_ENGINEER' ||
      !myContractorId ||
      !currentUserId ||
      wp.contractor_id !== myContractorId ||
      wp.assigned_engineer_id !== currentUserId
    ) {
      return null
    }
    if (wp.status === 'READY_TO_START') {
      return 'start'
    }
    if (wp.status === 'IN_PROGRESS') {
      return 'submit-for-evidence'
    }
    return null
  }

  const packageById = new Map<string, WorkPackageRead>()
  for (const pkg of allPackages) {
    packageById.set(pkg.id, pkg)
  }

  const confirmedReservationByWp = new Map<string, ReservationRead>()
  for (const res of confirmedReservations) {
    if (res.status === 'CONFIRMED' && !confirmedReservationByWp.has(res.work_package_id)) {
      confirmedReservationByWp.set(res.work_package_id, res)
    }
  }

  function isPackageRoleAuthorizedForAssignment(wp: WorkPackageRead): boolean {
    if (!isProjectActive) {
      return false
    }
    if (myRoleCode === 'PROJECT_ADMINISTRATOR') {
      return true
    }
    return myRoleCode === 'CONTRACTOR_SUPERVISOR' && Boolean(myContractorId) && wp.contractor_id === myContractorId
  }

  function getAssignmentUiState(wp: WorkPackageRead): 'editable' | 'locked' | 'terminal' | 'unauthorized' {
    if (!isPackageRoleAuthorizedForAssignment(wp)) {
      return 'unauthorized'
    }
    if (TERMINAL_ASSIGNMENT_STATUSES.has(wp.status)) {
      return 'terminal'
    }
    if (LOCKED_ASSIGNMENT_STATUSES.has(wp.status)) {
      return 'locked'
    }
    return 'editable'
  }

  function openAssignDialog(wp: WorkPackageRead) {
    setSelectedEngineerId(wp.assigned_engineer_id ?? '')
    setAssignReason('')
    setAssignEngineerError(null)
    setAssignReasonError(null)
    setAssignError(null)
    setAssignGenericError(null)
    setPendingAssignWp(wp)
  }

  function handleConfirmAssign(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!pendingAssignWp || assignMutation.isPending) {
      return
    }
    const isRework = pendingAssignWp.status === 'REWORK_REQUIRED'
    const normalizedEngineerId = selectedEngineerId.trim() || null
    const cleanedReason = assignReason.trim() || null

    if (isRework && !normalizedEngineerId) {
      setAssignEngineerError('Select an active Field Engineer. Unassignment is not permitted in REWORK_REQUIRED.')
      assignEngineerSelectRef.current?.focus()
      return
    }
    setAssignEngineerError(null)

    if (isRework && !cleanedReason) {
      setAssignReasonError('Reassignment reason is required when package is in REWORK_REQUIRED state.')
      assignReasonRef.current?.focus()
      return
    }
    setAssignReasonError(null)

    assignMutation.mutate({
      workPackageId: pendingAssignWp.id,
      engineerId: normalizedEngineerId,
      reason: cleanedReason,
    })
  }

  function isReservationCancellable(res: ReservationRead): boolean {
    if (!isProjectActive || res.status !== 'CONFIRMED') {
      return false
    }
    const linkedWp = packageById.get(res.work_package_id)
    if (linkedWp && NON_CANCELLABLE_STATUSES.has(linkedWp.status)) {
      return false
    }
    if (myRoleCode === 'PROJECT_ADMINISTRATOR') {
      return true
    }
    if (myRoleCode === 'CONTRACTOR_SUPERVISOR' && myContractorId) {
      return linkedWp?.contractor_id === myContractorId
    }
    return false
  }

  function handleConfirmCancel(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!pendingCancelRes || cancelMutation.isPending) {
      return
    }
    const cleaned = cancelReason.trim()
    if (!cleaned) {
      setCancelReasonError('Cancellation reason is required.')
      reasonRef.current?.focus()
      return
    }
    setCancelReasonError(null)
    cancelMutation.mutate({
      reservationId: pendingCancelRes.id,
      reason: cleaned,
    })
  }

  return (
    <section
      aria-labelledby={`${baseId}-heading`}
      className="atlas-panel flex min-w-0 flex-col rounded-record border border-line-300 bg-drafting-0 p-4"
    >
      <div className="section-label"><span>01</span>Work register</div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-3">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Coordination Ledger
          </p>
          <h2 id={`${baseId}-heading`} className="text-[18px] leading-[26px] font-semibold text-graphite-900">
            Work Packages &amp; Reservations
          </h2>
        </div>

        <div
          role="tablist"
          aria-label="Coordination ledger view"
          className="inline-flex rounded-control border border-line-300 bg-survey-50 p-1"
        >
          <Button
            type="button"
            role="tab"
            id={`${baseId}-tab-packages`}
            aria-selected={activeTab === 'packages'}
            aria-controls={`${baseId}-panel-packages`}
            onClick={() => setActiveTab('packages')}
            className={[
              'min-h-11 rounded-badge px-3 text-[12px] font-semibold lg:min-h-8',
              activeTab === 'packages'
                ? 'bg-drafting-0 text-survey-blue-700'
                : 'text-graphite-700 hover:text-graphite-900',
            ].join(' ')}
          >
            Work Packages ({workPackages.length})
          </Button>
          <Button
            type="button"
            role="tab"
            id={`${baseId}-tab-reservations`}
            aria-selected={activeTab === 'reservations'}
            aria-controls={`${baseId}-panel-reservations`}
            onClick={() => setActiveTab('reservations')}
            className={[
              'min-h-11 rounded-badge px-3 text-[12px] font-semibold lg:min-h-8',
              activeTab === 'reservations'
                ? 'bg-drafting-0 text-survey-blue-700'
                : 'text-graphite-700 hover:text-graphite-900',
            ].join(' ')}
          >
            Reservations ({reservations.length})
          </Button>
        </div>
      </div>

      {activeTab === 'packages' && (
        <div
          id={`${baseId}-panel-packages`}
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-packages`}
          className="mt-3 min-w-0 space-y-3"
        >
          {assignNotice && (
            <Alert
              role="status"
              className="rounded-control border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[12px] text-survey-blue-700"
            >
              {assignNotice}
            </Alert>
          )}

          {(assignError || assignGenericError) && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
            >
              {assignError ? (
                <>
                  <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide">
                    HTTP {assignError.status || 'ERROR'} · {assignError.code}
                  </p>
                  <p className="mt-1 font-medium text-graphite-900">{assignError.message}</p>
                </>
              ) : (
                <p>{assignGenericError}</p>
              )}
            </Alert>
          )}

          {executionNotice && (
            <Alert
              role="status"
              className="rounded-control border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[12px] text-survey-blue-700"
            >
              {executionNotice}
            </Alert>
          )}

          {(executionError || executionGenericError) && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
            >
              {executionError ? (
                <>
                  <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide">
                    HTTP {executionError.status || 'ERROR'} · {executionError.code}
                  </p>
                  <p className="mt-1 font-medium text-graphite-900">{executionError.message}</p>
                  {executionError.details.length > 0 && (
                    <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[12px] text-graphite-900">
                      {executionError.details.map((item, idx) => {
                        const label = item.title ?? item.message ?? `Prerequisite ${idx + 1}`
                        const st = item.status ? ` [${item.status}]` : ''
                        return (
                          <li key={`${label}-${idx}`}>
                            {label}
                            {st}
                          </li>
                        )
                      })}
                    </ul>
                  )}
                </>
              ) : (
                <p>{executionGenericError}</p>
              )}
            </Alert>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <label
                htmlFor={`${baseId}-wp-status-filter`}
                className="text-[12px] font-semibold text-graphite-700"
              >
                Work-package status
              </label>
              <Select
                id={`${baseId}-wp-status-filter`}
                value={wpStatusFilter}
                onChange={(e) => onWpStatusFilterChange(e.target.value as WorkPackageStatus | '')}
                className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-8"
              >
                <option value="">All statuses</option>
                {WORK_PACKAGE_STATUS_OPTIONS.map((statusOption) => (
                  <option key={statusOption} value={statusOption}>
                    {statusOption}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          {workPackagesLoading && (
            <Alert
              role="status"
              className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700"
            >
              Loading work packages...
            </Alert>
          )}

          {workPackagesError != null && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
            >
              <p className="font-semibold">Unable to load work packages</p>
              <p className="mt-1 text-graphite-900">
                {workPackagesError instanceof ApiError
                  ? workPackagesError.message
                  : 'Unexpected error while loading work packages.'}
              </p>
              <Button
                type="button"
                onClick={onRetryWorkPackages}
                variant="danger-outline" className="mt-3"
              >
                Retry work packages
              </Button>
            </Alert>
          )}

          {!workPackagesLoading && !workPackagesError && workPackages.length === 0 && (
            <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
              {wpStatusFilter
                ? `No authorised work packages found with status '${wpStatusFilter}'.`
                : 'No authorised work packages have been submitted for this project yet.'}
            </div>
          )}

          {!workPackagesLoading && !workPackagesError && workPackages.length > 0 && (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={`${baseId}-wp-table-caption`}
              className="responsive-table-wrapper rounded-control border border-line-300"
            >
              <Table className="responsive-data-table text-left text-[13px]">
                <caption id={`${baseId}-wp-table-caption`} className="visually-hidden">
                  Authorised project work packages, lifecycle status, reservation state, and IST schedule
                </caption>
                <thead className="border-b border-line-300 text-[12px] font-semibold text-graphite-700">
                  <tr>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Work Package
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Contractor &amp; Zone
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Activity &amp; IST Window
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Status &amp; Readiness
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-200">
                  {workPackages.map((wp) => {
                    const isSelected = wp.id === selectedWorkPackageId
                    const statusBadge = workPackageStatusVisual(wp.status)
                    const matchingRes = confirmedReservationByWp.get(wp.id)
                    const resBadge = matchingRes ? reservationStatusVisual(matchingRes.status) : null
                    const readinessForRow =
                      isSelected && selectedReadiness?.work_package_id === wp.id
                        ? selectedReadiness
                        : null

                    return (
                      <tr
                        key={wp.id}
                        aria-selected={isSelected}
                        className={isSelected ? 'bg-survey-blue-100/50' : 'bg-drafting-0'}
                      >
                        <th scope="row" className="px-3 py-2.5 align-top font-semibold text-graphite-900">
                          <div>{wp.title}</div>
                          <div className="mt-0.5 tabular-nums-mono text-[12px] font-normal text-graphite-500">
                            {wp.id}
                          </div>
                        </th>
                        <td data-label="Contractor & Zone" className="px-3 py-2.5 align-top">
                          <div className="font-medium text-graphite-900">{wp.contractor_name}</div>
                          <div className="flex flex-wrap items-center gap-1.5 text-[12px] text-graphite-700">
                            <span>
                              {wp.zone_code ? `[${wp.zone_code}] ${wp.work_zone_name}` : wp.work_zone_name}
                            </span>
                            {wp.assigned_zone_mode && (
                              <span className="tabular-nums-mono rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 text-[10px] font-semibold text-graphite-700">
                                {wp.assigned_zone_mode}
                              </span>
                            )}
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[12px]">
                            <span className="font-semibold text-graphite-500">Engineer:</span>
                            {wp.assigned_engineer_id ? (
                              <span className="font-medium text-graphite-900">
                                {wp.assigned_engineer_name ?? wp.assigned_engineer_id}
                              </span>
                            ) : (
                              <span className="font-medium text-hazard-crimson-700">Unassigned</span>
                            )}
                          </div>
                        </td>
                        <td data-label="Activity & IST Window" className="px-3 py-2.5 align-top">
                          <div className="tabular-nums-mono text-[12px] font-medium text-graphite-900">
                            {wp.activity_code}
                          </div>
                          <div className="text-[12px] text-graphite-700">{wp.activity_name}</div>
                          <div className="mt-0.5 tabular-nums-mono text-[12px] text-graphite-700">
                            {formatAppDateTime(wp.planned_start_at)} → {formatAppDateTime(wp.planned_end_at)}
                          </div>
                        </td>
                        <td data-label="Status & Readiness" className="px-3 py-2.5 align-top">
                          <div className="flex flex-col items-start gap-1">
                            <Badge
                              className={`inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${statusBadge.classes}`}
                            >
                              [{statusBadge.prefix}] {statusBadge.label}
                            </Badge>
                            {resBadge && (
                              <Badge
                                className={`inline-block rounded-badge border px-1.5 py-0.5 text-[12px] font-semibold ${resBadge.classes}`}
                              >
                                RES: {resBadge.label}
                              </Badge>
                            )}
                            {readinessForRow && (
                              <>
                                <span className="tabular-nums-mono text-[12px] text-graphite-700">
                                  Prerequisites: {readinessForRow.accepted_predecessor_count}/
                                  {readinessForRow.predecessor_count} accepted
                                  {readinessForRow.blocking_predecessors.length > 0
                                    ? ` (${readinessForRow.blocking_predecessors.length} blocking)`
                                    : ''}
                                </span>
                                {readinessForRow.blocking_predecessors.length > 0 && (
                                  <span className="text-[12px] font-medium text-hazard-crimson-700">
                                    Blocked by:{' '}
                                    {readinessForRow.blocking_predecessors
                                      .map((item) => `${item.title} (${item.status})`)
                                      .join(', ')}
                                  </span>
                                )}
                              </>
                            )}
                          </div>
                        </td>
                        <td data-label="Actions" className="px-3 py-2.5 align-top">
                          <div className="flex flex-wrap gap-1.5">
                            {(() => {
                              const action = getEligibleExecutionAction(wp)
                              if (!action) {
                                return null
                              }
                              const isThisPending =
                                executionMutation.isPending &&
                                activeTransition?.workPackageId === wp.id &&
                                activeTransition.action === action
                              if (action === 'start') {
                                return (
                                  <Button
                                    type="button"
                                    disabled={executionMutation.isPending}
                                    onClick={() =>
                                      executionMutation.mutate({
                                        workPackageId: wp.id,
                                        action: 'start',
                                      })
                                    }
                                    variant="primary"
                                  >
                                    {isThisPending ? 'Starting...' : 'Start Work'}
                                  </Button>
                                )
                              }
                              return (
                                <Button
                                  type="button"
                                  disabled={executionMutation.isPending}
                                  onClick={() =>
                                    executionMutation.mutate({
                                      workPackageId: wp.id,
                                      action: 'submit-for-evidence',
                                    })
                                  }
                                  variant="outline"
                                >
                                  {isThisPending ? 'Submitting...' : 'Mark Work Completed'}
                                </Button>
                              )
                            })()}
                            {(() => {
                              const assignState = getAssignmentUiState(wp)
                              if (assignState === 'editable') {
                                return (
                                  <Button
                                    type="button"
                                    disabled={assignMutation.isPending}
                                    onClick={() => openAssignDialog(wp)}
                                    variant="secondary"
                                  >
                                    {wp.status === 'REWORK_REQUIRED' || wp.assigned_engineer_id
                                      ? 'Reassign engineer'
                                      : 'Assign engineer'}
                                  </Button>
                                )
                              }
                              if (assignState === 'locked') {
                                return (
                                  <Badge className="inline-flex items-center rounded-badge border border-line-300 bg-survey-50 px-2 py-1 text-[12px] font-medium text-graphite-700">
                                    Assignment locked
                                  </Badge>
                                )
                              }
                              return null
                            })()}
                            <Button
                              type="button"
                              aria-pressed={isSelected}
                              onClick={() => onSelectWorkPackage(wp.id)}
                              className={[
                                'inline-flex min-h-11 items-center rounded-control border px-2.5 text-[12px] font-semibold lg:min-h-8',
                                isSelected
                                  ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                                  : 'border-line-300 bg-drafting-0 text-graphite-900 hover:bg-survey-50',
                              ].join(' ')}
                            >
                              {isSelected ? 'Selected' : 'Inspect'}
                            </Button>
                            {availableZoneIds.has(wp.work_zone_id) && (
                              <Button
                                type="button"
                                onClick={() => onFocusZone(wp.work_zone_id)}
                                variant="secondary"
                              >
                                Focus zone
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </Table>
            </div>
          )}
        </div>
      )}

      {activeTab === 'reservations' && (
        <div
          id={`${baseId}-panel-reservations`}
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-reservations`}
          className="mt-3 min-w-0 space-y-3"
        >
          {cancelNotice && (
            <Alert
              role="status"
              className="rounded-control border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[12px] text-survey-blue-700"
            >
              {cancelNotice}
            </Alert>
          )}

          {(cancelError || cancelGenericError) && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
            >
              {cancelError ? (
                <>
                  <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide">
                    HTTP {cancelError.status || 'ERROR'} · {cancelError.code}
                  </p>
                  <p className="mt-1 font-medium text-graphite-900">{cancelError.message}</p>
                </>
              ) : (
                <p>{cancelGenericError}</p>
              )}
            </Alert>
          )}

          <div className="flex items-center gap-2">
            <label
              htmlFor={`${baseId}-res-status-filter`}
              className="text-[12px] font-semibold text-graphite-700"
            >
              Reservation status
            </label>
            <Select
              id={`${baseId}-res-status-filter`}
              value={resStatusFilter}
              onChange={(e) => onResStatusFilterChange(e.target.value as ReservationStatus | '')}
              className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-8"
            >
              <option value="">All statuses</option>
              <option value="CONFIRMED">CONFIRMED</option>
              <option value="CANCELLED">CANCELLED</option>
            </Select>
          </div>

          {reservationsLoading && (
            <Alert
              role="status"
              className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700"
            >
              Loading reservations...
            </Alert>
          )}

          {reservationsError != null && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
            >
              <p className="font-semibold">Unable to load reservations</p>
              <p className="mt-1 text-graphite-900">
                {reservationsError instanceof ApiError
                  ? reservationsError.message
                  : 'Unexpected error while loading reservations.'}
              </p>
              <Button
                type="button"
                onClick={onRetryReservations}
                variant="danger-outline" className="mt-3"
              >
                Retry reservations
              </Button>
            </Alert>
          )}

          {!reservationsLoading && !reservationsError && reservations.length === 0 && (
            <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
              {resStatusFilter
                ? `No reservations found with status '${resStatusFilter}'.`
                : 'No reservations recorded for this project yet.'}
            </div>
          )}

          {!reservationsLoading && !reservationsError && reservations.length > 0 && (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby={`${baseId}-res-table-caption`}
              className="responsive-table-wrapper rounded-control border border-line-300"
            >
              <Table className="responsive-data-table text-left text-[13px]">
                <caption id={`${baseId}-res-table-caption`} className="visually-hidden">
                  Project work-zone reservations, IST time windows, and status
                </caption>
                <thead className="border-b border-line-300 text-[12px] font-semibold text-graphite-700">
                  <tr>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Reservation &amp; Work Package
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Zone &amp; Activity
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Reserved IST Window
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Status
                    </th>
                    <th scope="col" className="border-b border-line-300 px-3 py-2">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-200">
                  {reservations.map((res) => {
                    const badge = reservationStatusVisual(res.status)
                    const canCancel = isReservationCancellable(res)

                    return (
                      <tr key={res.id} className="bg-drafting-0">
                        <th scope="row" className="px-3 py-2.5 align-top font-semibold text-graphite-900">
                          <div className="tabular-nums-mono text-[12px]">RES {res.id}</div>
                          <div className="mt-0.5 tabular-nums-mono text-[12px] font-normal text-graphite-500">
                            WP {res.work_package_id}
                          </div>
                        </th>
                        <td data-label="Zone & Activity" className="px-3 py-2.5 align-top">
                          <div className="flex flex-wrap items-center gap-1.5 font-medium text-graphite-900">
                            <span>{res.work_zone_name}</span>
                            {res.assigned_zone_mode && (
                              <span className="tabular-nums-mono rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 text-[10px] font-semibold text-graphite-700">
                                {res.assigned_zone_mode}
                              </span>
                            )}
                          </div>
                          <div className="tabular-nums-mono text-[12px] text-graphite-700">
                            {res.activity_code} — {res.activity_name}
                          </div>
                        </td>
                        <td data-label="Reserved IST Window" className="px-3 py-2.5 align-top">
                          <div className="tabular-nums-mono text-[12px] text-graphite-900">
                            {formatAppDateTime(res.start_at)} → {formatAppDateTime(res.end_at)}
                          </div>
                          {res.cancellation_reason && (
                            <p className="mt-0.5 text-[12px] text-graphite-700">
                              Reason: {res.cancellation_reason}
                            </p>
                          )}
                        </td>
                        <td data-label="Status" className="px-3 py-2.5 align-top">
                          <Badge
                            className={`inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${badge.classes}`}
                          >
                            [{badge.prefix}] {badge.label}
                          </Badge>
                        </td>
                        <td data-label="Actions" className="px-3 py-2.5 align-top">
                          <div className="flex flex-wrap gap-1.5">
                            {availableZoneIds.has(res.work_zone_id) && (
                              <Button
                                type="button"
                                onClick={() => onFocusZone(res.work_zone_id)}
                                variant="secondary"
                              >
                                Focus zone
                              </Button>
                            )}
                            {canCancel && (
                              <Button
                                type="button"
                                onClick={() => {
                                  setCancelReason('')
                                  setCancelReasonError(null)
                                  setPendingCancelRes(res)
                                }}
                                variant="danger-outline"
                              >
                                Cancel reservation
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </Table>
            </div>
          )}
        </div>
      )}

      {/* Native confirmation modal for explicit reservation cancellation */}
      <Dialog
        ref={cancelDialogRef}
        aria-labelledby={cancelDialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setPendingCancelRes(null)
        }}
        className="m-auto w-full max-w-md rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900"
      >
        {pendingCancelRes && (
          <form onSubmit={handleConfirmCancel} noValidate>
            <h1 id={cancelDialogTitleId} className="text-[20px] leading-[28px] font-semibold text-graphite-900">
              Cancel Confirmed Reservation?
            </h1>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              Cancelling reservation{' '}
              <span className="tabular-nums-mono font-semibold">{pendingCancelRes.id}</span> for{' '}
              <strong>{pendingCancelRes.work_zone_name}</strong> releases this spatial-temporal
              slot and transitions the linked work package to{' '}
              <span className="tabular-nums-mono font-semibold">CANCELLED</span>. History is
              preserved in audit logs.
            </p>

            <div className="mt-4">
              <label
                htmlFor={`${baseId}-cancel-reason`}
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Cancellation reason <span aria-hidden="true">*</span>
              </label>
              <Textarea
                ref={reasonRef}
                id={`${baseId}-cancel-reason`}
                name="cancellation_reason"
                rows={3}
                maxLength={500}
                required
                placeholder="Explain why this work reservation is being cancelled"
                value={cancelReason}
                onChange={(e) => {
                  setCancelReason(e.target.value)
                  if (cancelReasonError && e.target.value.trim()) {
                    setCancelReasonError(null)
                  }
                }}
                aria-invalid={cancelReasonError ? 'true' : 'false'}
                aria-describedby={cancelReasonError ? `${baseId}-cancel-reason-err` : undefined}
                className="mt-1 block w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
              />
              {cancelReasonError && (
                <p
                  id={`${baseId}-cancel-reason-err`}
                  className="mt-1 text-[12px] text-hazard-crimson-700"
                >
                  {cancelReasonError}
                </p>
              )}
            </div>

            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => setPendingCancelRes(null)}
                variant="secondary"
              >
                Keep reservation
              </Button>
              <Button
                type="submit"
                disabled={cancelMutation.isPending}
                variant="danger"
              >
                {cancelMutation.isPending ? 'Cancelling...' : 'Confirm cancel'}
              </Button>
            </div>
          </form>
        )}
      </Dialog>

      {/* Native modal dialog for Field Engineer assignment and rework reassignment */}
      <Dialog
        ref={assignDialogRef}
        aria-labelledby={assignDialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setPendingAssignWp(null)
        }}
        className="m-auto w-full max-w-md rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900"
      >
        {pendingAssignWp && (() => {
          const isReworkState = pendingAssignWp.status === 'REWORK_REQUIRED'
          const eligibleEngineers = assignableEngineers.filter(
            (eng) => eng.contractor_id === pendingAssignWp.contractor_id,
          )
          const headingText = isReworkState
            ? 'Reassign Field Engineer (Rework)'
            : pendingAssignWp.assigned_engineer_id
              ? 'Change Assigned Field Engineer'
              : 'Assign Field Engineer'
          return (
            <form onSubmit={handleConfirmAssign} noValidate>
              <h1 id={assignDialogTitleId} className="text-[20px] leading-[28px] font-semibold text-graphite-900">
                {headingText}
              </h1>
              <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
                Package <strong>{pendingAssignWp.title}</strong> ({pendingAssignWp.contractor_name}) ·
                Status <span className="tabular-nums-mono font-semibold">{pendingAssignWp.status}</span>.
              </p>

              <div className="mt-4">
                <label
                  htmlFor={`${baseId}-assign-engineer-select`}
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Field Engineer {isReworkState && <span aria-hidden="true">*</span>}
                </label>
                <Select
                  ref={assignEngineerSelectRef}
                  id={`${baseId}-assign-engineer-select`}
                  name="assigned_engineer_id"
                  autoFocus
                  required={isReworkState}
                  disabled={assignableEngineersLoading || assignMutation.isPending}
                  value={selectedEngineerId}
                  onChange={(e) => {
                    setSelectedEngineerId(e.target.value)
                    if (assignEngineerError) {
                      setAssignEngineerError(null)
                    }
                  }}
                  aria-invalid={assignEngineerError ? 'true' : 'false'}
                  aria-describedby={assignEngineerError ? `${baseId}-assign-engineer-err` : `${baseId}-assign-engineer-help`}
                  className="mt-1 block min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                >
                  {!isReworkState && <option value="">Unassigned</option>}
                  {isReworkState && !selectedEngineerId && (
                    <option value="">Select eligible Field Engineer</option>
                  )}
                  {eligibleEngineers.map((eng) => (
                    <option key={eng.user_id} value={eng.user_id}>
                      {eng.display_name} ({eng.email})
                    </option>
                  ))}
                </Select>
                <p id={`${baseId}-assign-engineer-help`} className="mt-1 text-[12px] text-graphite-500">
                  {assignableEngineersLoading
                    ? 'Loading eligible Field Engineers...'
                    : assignableEngineersError != null
                      ? 'Unable to load assignable engineers list.'
                      : eligibleEngineers.length === 0
                        ? `No active FIELD_ENGINEER members found for ${pendingAssignWp.contractor_name}.`
                        : isReworkState
                          ? 'Unassignment is prohibited once execution starts; choose an active engineer for rework.'
                          : 'Only active FIELD_ENGINEER members matching this contractor are eligible.'}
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
                {assignEngineerError && (
                  <p
                    id={`${baseId}-assign-engineer-err`}
                    className="mt-1 text-[12px] text-hazard-crimson-700"
                  >
                    {assignEngineerError}
                  </p>
                )}
              </div>

              <div className="mt-4">
                <label
                  htmlFor={`${baseId}-assign-reason`}
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  {isReworkState ? (
                    <>
                      Reassignment reason <span aria-hidden="true">*</span>
                    </>
                  ) : (
                    'Assignment note (optional)'
                  )}
                </label>
                <Textarea
                  ref={assignReasonRef}
                  id={`${baseId}-assign-reason`}
                  name="assignment_reason"
                  rows={3}
                  maxLength={500}
                  required={isReworkState}
                  placeholder={
                    isReworkState
                      ? 'Mandatory reason for reassigning Field Engineer during rework'
                      : 'Optional note recorded in project audit history'
                  }
                  value={assignReason}
                  onChange={(e) => {
                    setAssignReason(e.target.value)
                    if (assignReasonError && e.target.value.trim()) {
                      setAssignReasonError(null)
                    }
                  }}
                  aria-invalid={assignReasonError ? 'true' : 'false'}
                  aria-describedby={assignReasonError ? `${baseId}-assign-reason-err` : undefined}
                  className="mt-1 block w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
                />
                {assignReasonError && (
                  <p
                    id={`${baseId}-assign-reason-err`}
                    className="mt-1 text-[12px] text-hazard-crimson-700"
                  >
                    {assignReasonError}
                  </p>
                )}
              </div>

              <div className="mt-5 flex flex-wrap justify-end gap-3">
                <Button
                  type="button"
                  onClick={() => setPendingAssignWp(null)}
                  variant="secondary"
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  disabled={assignMutation.isPending}
                  variant="primary"
                >
                  {assignMutation.isPending ? 'Saving...' : 'Save assignment'}
                </Button>
              </div>
            </form>
          )
        })()}
      </Dialog>
    </section>
  )
}
