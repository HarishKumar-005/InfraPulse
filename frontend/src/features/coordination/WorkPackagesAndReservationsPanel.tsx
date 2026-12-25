import { ConfirmAction } from '../../components/ui/ConfirmAction'
import { Alert, Badge, Button, Dialog, Select, Table, Textarea } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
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
import type { WorkZoneFeature } from '../../types/workZone'
import { isWorkPackageOverdue } from '../dashboard/workspaceContext'
import { AssignEngineerDialog } from './AssignEngineerDialog'
import { ReserveExistingSlotDialog } from './ReserveExistingSlotDialog'
import {
  formatAppDateTime,
  formatZoneModeLabel,
  LOCKED_ASSIGNMENT_STATUSES,
  reservationStatusVisual,
  TERMINAL_ASSIGNMENT_STATUSES,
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

export interface WorkPackagesAndReservationsPanelProps {
  projectId: string
  projectZoneMode?: 'DYNAMIC' | 'STATIC'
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
  activeTab?: 'packages' | 'reservations'
  onActiveTabChange?: (tab: 'packages' | 'reservations') => void
  wpSearchTerm?: string
  onWpSearchTermChange?: (next: string) => void
  resSearchTerm?: string
  onResSearchTermChange?: (next: string) => void
  dueFilter?: '' | 'overdue'
  onDueFilterChange?: (next: '' | 'overdue') => void
  selectedWorkPackageId: string | null
  selectedReadiness: WorkPackageReadinessDetailResponse | null
  availableZoneIds: ReadonlySet<string>
  zones?: readonly WorkZoneFeature[]
  selectedMapZoneId?: string | null
  zoneFilterId?: string
  onZoneFilterChange?: (zoneId: string) => void
  assignableEngineers?: AssignableEngineerRead[]
  assignableEngineersLoading?: boolean
  assignableEngineersError?: unknown
  onRetryAssignableEngineers?: () => void
  onSelectWorkPackage: (workPackageId: string) => void
  onFocusZone: (zoneId: string) => void
}

export function WorkPackagesAndReservationsPanel({
  projectId,
  projectZoneMode = 'DYNAMIC',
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
  activeTab: controlledActiveTab,
  onActiveTabChange,
  wpSearchTerm: controlledWpSearchTerm,
  onWpSearchTermChange,
  resSearchTerm: controlledResSearchTerm,
  onResSearchTermChange,
  dueFilter: controlledDueFilter,
  onDueFilterChange,
  selectedWorkPackageId,
  selectedReadiness,
  availableZoneIds,
  zones = [],
  selectedMapZoneId = null,
  zoneFilterId = '',
  onZoneFilterChange,
  assignableEngineers = [],
  assignableEngineersLoading = false,
  assignableEngineersError = null,
  onRetryAssignableEngineers,
  onSelectWorkPackage,
  onFocusZone,
}: WorkPackagesAndReservationsPanelProps) {
  const baseId = useId()
  const cancelDialogTitleId = useId()
  const queryClient = useQueryClient()

  const [localActiveTab, setLocalActiveTab] = useState<'packages' | 'reservations'>('packages')
  const [localWpSearchTerm, setLocalWpSearchTerm] = useState('')
  const [localResSearchTerm, setLocalResSearchTerm] = useState('')
  const [localDueFilter, setLocalDueFilter] = useState<'' | 'overdue'>('')
  const activeTab = controlledActiveTab ?? localActiveTab
  const setActiveTab = onActiveTabChange ?? setLocalActiveTab
  const wpSearchTerm = controlledWpSearchTerm ?? localWpSearchTerm
  const setWpSearchTerm = onWpSearchTermChange ?? setLocalWpSearchTerm
  const resSearchTerm = controlledResSearchTerm ?? localResSearchTerm
  const setResSearchTerm = onResSearchTermChange ?? setLocalResSearchTerm
  const dueFilter = controlledDueFilter ?? localDueFilter
  const setDueFilter = onDueFilterChange ?? setLocalDueFilter
  const [pendingCancelRes, setPendingCancelRes] = useState<ReservationRead | null>(null)
  const [cancelReason, setCancelReason] = useState('')
  const [cancelReasonError, setCancelReasonError] = useState<string | null>(null)
  const [cancelNotice, setCancelNotice] = useState<string | null>(null)
  const [cancelError, setCancelError] = useState<ApiError | null>(null)
  const [cancelGenericError, setCancelGenericError] = useState<string | null>(null)
  const [pendingAssignWp, setPendingAssignWp] = useState<WorkPackageRead | null>(null)
  const [pendingReserveWp, setPendingReserveWp] = useState<WorkPackageRead | null>(null)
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
    onError: (err: unknown) => {
      setExecutionNotice(null)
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
    setAssignError(null)
    setAssignGenericError(null)
    setPendingAssignWp(wp)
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
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-3">
        <div>
          <h2 id={`${baseId}-heading`} className="text-[18px] leading-[26px] font-semibold text-graphite-900">
            Work &amp; Reservations Register
          </h2>
          <p className="text-[12.5px] text-graphite-700">
            Select a work package to open its operational workspace.
          </p>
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

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <SearchField
                aria-label="Search work packages"
                value={wpSearchTerm}
                onChange={setWpSearchTerm}
                placeholder="Search package, zone, contractor..."
                clearLabel="Clear work-package search"
                className="w-full sm:w-[250px]"
                inputClassName="min-h-9 text-[12.5px]"
              />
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
                  className="min-h-11 text-[13px] lg:min-h-8"
                >
                  <option value="">All statuses</option>
                  {WORK_PACKAGE_STATUS_OPTIONS.map((statusOption) => (
                    <option key={statusOption} value={statusOption}>
                      {workPackageStatusVisual(statusOption).label}
                    </option>
                  ))}
                </Select>
              </div>
              {dueFilter === 'overdue' && (
                <Button
                  type="button"
                  size="compact"
                  variant="secondary"
                  onClick={() => setDueFilter('')}
                >
                  Filter: Past planned end · Clear
                </Button>
              )}
              {zones.length > 0 && onZoneFilterChange && (
                <div className="flex items-center gap-2">
                  <label
                    htmlFor={`${baseId}-wp-zone-filter`}
                    className="text-[12px] font-semibold text-graphite-700"
                  >
                    Zone
                  </label>
                  <Select
                    id={`${baseId}-wp-zone-filter`}
                    value={zoneFilterId}
                    onChange={(e) => onZoneFilterChange(e.target.value)}
                    className="min-h-11 max-w-[220px] text-[13px] lg:min-h-8"
                  >
                    <option value="">All zones</option>
                    {zones.map((z) => (
                      <option key={z.id} value={z.id}>
                        {z.properties.zone_code
                          ? `[${z.properties.zone_code}] ${z.properties.name}`
                          : z.properties.name}
                      </option>
                    ))}
                  </Select>
                </div>
              )}
            </div>

            {onZoneFilterChange &&
              selectedMapZoneId &&
              (() => {
                const mapZone = zones.find((z) => z.id === selectedMapZoneId)
                if (!mapZone) return null
                if (zoneFilterId === selectedMapZoneId) {
                  return (
                    <Button
                      type="button"
                      size="compact"
                      variant="secondary"
                      onClick={() => onZoneFilterChange('')}
                    >
                      Showing {mapZone.properties.name} · Clear zone filter
                    </Button>
                  )
                }
                return (
                  <Button
                    type="button"
                    size="compact"
                    variant="outline"
                    onClick={() => onZoneFilterChange(selectedMapZoneId)}
                  >
                    Filter to map zone: {mapZone.properties.name}
                  </Button>
                )
              })()}
          </div>

          {(() => {
            const normalizedSearch = wpSearchTerm.trim().toLowerCase()
            const visibleWorkPackages = workPackages.filter((wp) => {
              if (dueFilter === 'overdue' && !isWorkPackageOverdue(wp)) {
                return false
              }
              if (zoneFilterId && wp.work_zone_id !== zoneFilterId) {
                return false
              }
              if (!normalizedSearch) {
                return true
              }
              const haystack = [
                wp.title,
                wp.contractor_name,
                wp.work_zone_name,
                wp.zone_code ?? '',
                wp.activity_name,
                wp.activity_code,
                wp.assigned_engineer_name ?? '',
              ]
                .join(' ')
                .toLowerCase()
              return haystack.includes(normalizedSearch)
            })

            if (!workPackagesLoading && !workPackagesError && visibleWorkPackages.length === 0) {
              return (
                <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
                  {normalizedSearch || zoneFilterId || dueFilter === 'overdue'
                    ? 'No work packages match the active search, schedule, or zone filter.'
                    : wpStatusFilter
                      ? `No authorised work packages found with status "${workPackageStatusVisual(wpStatusFilter).label}".`
                      : 'No authorised work packages have been submitted for this project yet.'}
                </div>
              )
            }

            if (workPackagesLoading || workPackagesError || visibleWorkPackages.length === 0) {
              return null
            }

            return (
              <div
                tabIndex={0}
                role="region"
                aria-labelledby={`${baseId}-wp-table-caption`}
                className="responsive-table-wrapper rounded-control border border-line-300"
              >
                <Table className="responsive-data-table text-left text-[13px]">
                  <caption id={`${baseId}-wp-table-caption`} className="visually-hidden">
                    Authorised project work packages, activity, zone, contractor, schedule, status, and actions
                  </caption>
                  <thead className="border-b border-line-300 text-[12px] font-semibold text-graphite-700">
                    <tr>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Package
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Activity
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Zone
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Contractor
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Schedule (IST)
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
                    {visibleWorkPackages.map((wp) => {
                      const isSelected = wp.id === selectedWorkPackageId
                      const isMapZoneHighlighted =
                        Boolean(selectedMapZoneId && !zoneFilterId && wp.work_zone_id === selectedMapZoneId)
                      const statusBadge = workPackageStatusVisual(wp.status)
                      const matchingRes = confirmedReservationByWp.get(wp.id)
                      const readinessForRow =
                        isSelected && selectedReadiness?.work_package_id === wp.id
                          ? selectedReadiness
                          : null

                      return (
                        <tr
                          key={wp.id}
                          aria-selected={isSelected || isMapZoneHighlighted}
                          className={
                            isSelected || isMapZoneHighlighted ? 'bg-survey-blue-100/40' : 'bg-drafting-0'
                          }
                        >
                          <th scope="row" className="px-3 py-2.5 align-top font-semibold text-graphite-900">
                            {wp.title}
                          </th>
                          <td data-label="Activity" className="px-3 py-2.5 align-top text-graphite-900">
                            {wp.activity_name}
                          </td>
                          <td data-label="Zone" className="px-3 py-2.5 align-top text-graphite-700">
                            <div className="font-medium text-graphite-900">
                              {wp.zone_code ? `[${wp.zone_code}] ${wp.work_zone_name}` : wp.work_zone_name}
                            </div>
                            {wp.assigned_zone_mode === 'STATIC' && (
                              <span className="mt-0.5 inline-block text-xs font-medium text-graphite-500">
                                {formatZoneModeLabel(wp.assigned_zone_mode)} zone
                              </span>
                            )}
                          </td>
                          <td data-label="Contractor" className="px-3 py-2.5 align-top">
                            <div className="font-medium text-graphite-900">{wp.contractor_name}</div>
                            <div className="mt-0.5 text-[12px] text-graphite-700">
                              {wp.assigned_engineer_id ? (
                                <span>{wp.assigned_engineer_name ?? wp.assigned_engineer_id}</span>
                              ) : (
                                <span className="font-medium text-hazard-crimson-700">Unassigned engineer</span>
                              )}
                            </div>
                          </td>
                          <td data-label="Schedule (IST)" className="px-3 py-2.5 align-top">
                            <div className="tabular-nums-mono text-[12px] text-graphite-700">
                              <div className="whitespace-nowrap">{formatAppDateTime(wp.planned_start_at)}</div>
                              <div className="whitespace-nowrap">→ {formatAppDateTime(wp.planned_end_at)}</div>
                            </div>
                          </td>
                          <td data-label="Status" className="px-3 py-2.5 align-top">
                            <div className="flex flex-col items-start gap-1">
                              <Badge
                                className={`inline-block whitespace-nowrap rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${statusBadge.classes}`}
                              >
                                {statusBadge.label}
                              </Badge>
                              {matchingRes && (
                                <span className="text-xs font-medium text-survey-blue-700">
                                  Slot reserved
                                </span>
                              )}
                              {readinessForRow && readinessForRow.blocking_predecessors.length > 0 && (
                                <span className="text-xs font-medium text-hazard-crimson-700">
                                  Waiting for{' '}
                                  {readinessForRow.blocking_predecessors
                                    .map((item) => item.title)
                                    .join(', ')}
                                </span>
                              )}
                            </div>
                          </td>
                          <td data-label="Actions" className="px-3 py-2.5 align-top">
                            <div className="flex flex-wrap items-center gap-1.5">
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
                                      size="compact"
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
                                  <ConfirmAction record={wp.title}
                                    type="button"
                                    size="compact"
                                    disabled={executionMutation.isPending}
                                    onConfirm={() =>
                                      executionMutation.mutate({
                                        workPackageId: wp.id,
                                        action: 'submit-for-evidence',
                                      })
                                    }
                                    variant="outline"
                                  >
                                    {isThisPending ? 'Submitting...' : 'Mark Work Completed'}
                                  </ConfirmAction>
                                )
                              })()}
                              {(() => {
                                const assignState = getAssignmentUiState(wp)
                                if (assignState === 'editable') {
                                  return (
                                    <Button
                                      type="button"
                                      size="compact"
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
                                    <span className="inline-flex items-center px-1.5 py-1 text-xs font-medium text-graphite-500">
                                      Assignment locked
                                    </span>
                                  )
                                }
                                return null
                              })()}
                              {isProjectActive &&
                                myRoleCode === 'CONTRACTOR_SUPERVISOR' &&
                                wp.status === 'REQUESTED' &&
                                (!myContractorId || wp.contractor_id === myContractorId) && (
                                  <Button
                                    type="button"
                                    size="compact"
                                    variant="primary"
                                    onClick={() => setPendingReserveWp(wp)}
                                  >
                                    Reserve Slot
                                  </Button>
                                )}
                              <Button
                                type="button"
                                onClick={() => onSelectWorkPackage(wp.id)}
                                variant="outline"
                                size="compact"
                                aria-label={`Open ${wp.title}`}
                              >
                                Open
                              </Button>
                              {availableZoneIds.has(wp.work_zone_id) && (
                                <Button
                                  type="button"
                                  size="compact"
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
            )
          })()}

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

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <SearchField
                aria-label="Search reservations"
                value={resSearchTerm}
                onChange={setResSearchTerm}
                placeholder="Search package, zone, activity..."
                clearLabel="Clear reservation search"
                className="w-full sm:w-[250px]"
                inputClassName="min-h-9 text-[12.5px]"
              />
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
                  className="min-h-11 text-[13px] lg:min-h-8"
                >
                  <option value="">All statuses</option>
                  <option value="CONFIRMED">Confirmed</option>
                  <option value="CANCELLED">Cancelled</option>
                </Select>
              </div>
            </div>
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

          {(() => {
            const normalizedResSearch = resSearchTerm.trim().toLowerCase()
            const visibleReservations = reservations.filter((res) => {
              if (zoneFilterId && res.work_zone_id !== zoneFilterId) {
                return false
              }
              if (!normalizedResSearch) {
                return true
              }
              const linkedWp = packageById.get(res.work_package_id)
              const haystack = [
                linkedWp?.title ?? '',
                linkedWp?.contractor_name ?? '',
                res.work_zone_name,
                res.activity_name,
                res.activity_code,
              ]
                .join(' ')
                .toLowerCase()
              return haystack.includes(normalizedResSearch)
            })

            if (!reservationsLoading && !reservationsError && visibleReservations.length === 0) {
              return (
                <div className="rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
                  {normalizedResSearch || zoneFilterId
                    ? 'No reservations match the active search or zone filter.'
                    : resStatusFilter
                      ? `No reservations found with status "${reservationStatusVisual(resStatusFilter).label}".`
                      : 'No reservations recorded for this project yet.'}
                </div>
              )
            }

            if (reservationsLoading || reservationsError || visibleReservations.length === 0) {
              return null
            }

            return (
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
                        Package
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Zone &amp; Activity
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Contractor
                      </th>
                      <th scope="col" className="border-b border-line-300 px-3 py-2">
                        Time Window (IST)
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
                    {visibleReservations.map((res) => {
                      const badge = reservationStatusVisual(res.status)
                      const canCancel = isReservationCancellable(res)
                      const linkedWp = packageById.get(res.work_package_id)

                      return (
                        <tr key={res.id} className="bg-drafting-0">
                          <th scope="row" className="px-3 py-2.5 align-top font-semibold text-graphite-900">
                            {linkedWp ? (
                              <button
                                type="button"
                                onClick={() => onSelectWorkPackage(linkedWp.id)}
                                className="cursor-pointer text-left font-semibold text-survey-blue-700 hover:underline focus-visible:outline-2 focus-visible:outline-survey-blue-700"
                              >
                                {linkedWp.title}
                              </button>
                            ) : (
                              <span>Scheduled work package</span>
                            )}
                          </th>
                          <td data-label="Zone & Activity" className="px-3 py-2.5 align-top">
                            <div className="font-medium text-graphite-900">{res.work_zone_name}</div>
                            <div className="text-[12px] text-graphite-700">{res.activity_name}</div>
                          </td>
                          <td data-label="Contractor" className="px-3 py-2.5 align-top text-graphite-900">
                            {linkedWp?.contractor_name ?? '—'}
                          </td>
                          <td data-label="Time Window (IST)" className="px-3 py-2.5 align-top">
                            <div className="tabular-nums-mono text-[12px] text-graphite-700">
                              <div className="whitespace-nowrap">{formatAppDateTime(res.start_at)}</div>
                              <div className="whitespace-nowrap">→ {formatAppDateTime(res.end_at)}</div>
                            </div>
                            {res.cancellation_reason && (
                              <p className="mt-0.5 text-[12px] text-graphite-700">
                                Cancellation reason: {res.cancellation_reason}
                              </p>
                            )}
                          </td>
                          <td data-label="Status" className="px-3 py-2.5 align-top">
                            <div className="flex flex-col items-start gap-1">
                              <Badge
                                className={`inline-block whitespace-nowrap rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${badge.classes}`}
                              >
                                {badge.label}
                              </Badge>
                              <span className="text-xs text-graphite-500">
                                {res.status === 'CONFIRMED'
                                  ? 'Exclusive zone window'
                                  : 'Slot released'}
                              </span>
                            </div>
                          </td>
                          <td data-label="Actions" className="px-3 py-2.5 align-top">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {linkedWp && (
                                <Button
                                  type="button"
                                  size="compact"
                                  variant="outline"
                                  onClick={() => onSelectWorkPackage(linkedWp.id)}
                                  aria-label={`Open ${linkedWp.title}`}
                                >
                                  Open
                                </Button>
                              )}
                              {availableZoneIds.has(res.work_zone_id) && (
                                <Button
                                  type="button"
                                  size="compact"
                                  onClick={() => onFocusZone(res.work_zone_id)}
                                  variant="secondary"
                                >
                                  Focus zone
                                </Button>
                              )}
                              {canCancel && (
                                <Button
                                  type="button"
                                  size="compact"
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
            )
          })()}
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
            <h2 id={cancelDialogTitleId} className="text-[20px] leading-[28px] font-semibold text-graphite-900">
              Cancel Confirmed Reservation?
            </h2>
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

      <AssignEngineerDialog
        projectId={projectId}
        workPackage={pendingAssignWp}
        assignableEngineers={assignableEngineers}
        assignableEngineersLoading={assignableEngineersLoading}
        assignableEngineersError={assignableEngineersError}
        onRetryAssignableEngineers={onRetryAssignableEngineers}
        onClose={() => setPendingAssignWp(null)}
        onSuccess={(message) => {
          setAssignError(null)
          setAssignGenericError(null)
          setAssignNotice(message)
        }}
        onError={(err) => {
          setAssignNotice(null)
          if (err instanceof ApiError) {
            setAssignError(err)
            setAssignGenericError(null)
          } else {
            setAssignError(null)
            setAssignGenericError('Unable to update Field Engineer assignment. Please retry.')
          }
        }}
      />

      <ReserveExistingSlotDialog
        projectId={projectId}
        projectZoneMode={projectZoneMode}
        workPackage={pendingReserveWp}
        zoneReservations={confirmedReservations}
        availableZoneIds={availableZoneIds}
        authorizedPackageIds={new Set(allPackages.map((pkg) => pkg.id))}
        onClose={() => setPendingReserveWp(null)}
        onFocusZone={onFocusZone}
        onInspectPackage={onSelectWorkPackage}
        onReserved={(res) => {
          setExecutionError(null)
          setExecutionGenericError(null)
          setExecutionNotice(
            `Reservation confirmed for "${res.work_package.title}" (${res.reservation?.start_at ? formatAppDateTime(res.reservation.start_at) : 'scheduled window'}).`,
          )
        }}
      />
    </section>
  )
}
