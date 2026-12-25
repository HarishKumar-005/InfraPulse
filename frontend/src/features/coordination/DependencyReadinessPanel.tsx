import { Alert, Badge, Button, Dialog, Input, Select } from '../../components/ui/Primitives'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { dependencyApi } from '../../services/dependencyApi'
import type {
  DependencyEdgeNodeRead,
  WorkPackageDependenciesResponse,
  WorkPackageReadinessDetailResponse,
} from '../../types/dependency'
import type { WorkPackageRead } from '../../types/workPackage'
import { startEligibilityLabel, workPackageStatusVisual } from './statusHelpers'

export interface DependencyReadinessPanelProps {
  projectId: string
  selectedWorkPackage: WorkPackageRead | null
  allWorkPackages: WorkPackageRead[]
  canManageDependencies: boolean
  canViewImpactGraph?: boolean
  hidePackageHeader?: boolean
  onSelectWorkPackage: (workPackageId: string) => void
}

export function DependencyReadinessPanel({
  projectId,
  selectedWorkPackage,
  allWorkPackages,
  canManageDependencies,
  canViewImpactGraph = true,
  hidePackageHeader = false,
  onSelectWorkPackage,
}: DependencyReadinessPanelProps) {
  const headingId = useId()
  const dialogTitleId = useId()
  const queryClient = useQueryClient()

  const [candidatePredId, setCandidatePredId] = useState('')
  const [isMandatory, setIsMandatory] = useState(true)
  const [formValidationError, setFormValidationError] = useState<string | null>(null)
  const [mutationApiError, setMutationApiError] = useState<ApiError | null>(null)
  const [mutationGenericError, setMutationGenericError] = useState<string | null>(null)
  const [statusNotice, setStatusNotice] = useState<string | null>(null)
  const [pendingDeleteEdge, setPendingDeleteEdge] =
    useState<DependencyEdgeNodeRead | null>(null)

  const predSelectRef = useRef<HTMLSelectElement>(null)
  const deleteDialogRef = useRef<HTMLDialogElement>(null)

  const selectedWpId = selectedWorkPackage?.id ?? null

  const readinessQuery = useQuery({
    queryKey: ['work-package-readiness', projectId, selectedWpId],
    queryFn: () => dependencyApi.getReadiness(projectId, selectedWpId ?? ''),
    enabled: Boolean(projectId && selectedWpId),
  })

  const dependenciesQuery = useQuery({
    queryKey: ['work-package-dependencies', projectId, selectedWpId],
    queryFn: () => dependencyApi.getDependencies(projectId, selectedWpId ?? ''),
    enabled: Boolean(projectId && selectedWpId),
  })

  const impactGraphQuery = useQuery({
    queryKey: ['work-package-impact-graph', projectId, selectedWpId],
    queryFn: () => dependencyApi.getImpactGraph(projectId, selectedWpId ?? ''),
    enabled: Boolean(projectId && selectedWpId) && canViewImpactGraph,
  })

  useEffect(() => {
    const dialog = deleteDialogRef.current
    if (!dialog) {
      return
    }
    if (pendingDeleteEdge) {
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
  }, [pendingDeleteEdge])

  function invalidateGraphAndReadiness() {
    void queryClient.invalidateQueries({
      queryKey: ['work-package-readiness', projectId],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-dependencies', projectId],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-impact-graph', projectId],
    })
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({
      queryKey: ['work-package', projectId, selectedWpId],
    })
  }

  const addMutation = useMutation({
    mutationFn: (payload: { predecessor_work_package_id: string; is_mandatory: boolean }) => {
      if (!selectedWpId) {
        throw new Error('No work package selected.')
      }
      return dependencyApi.addDependency(projectId, selectedWpId, payload)
    },
    onSuccess: (response) => {
      setMutationApiError(null)
      setMutationGenericError(null)
      setCandidatePredId('')
      setIsMandatory(true)
      setStatusNotice(
        `Added prerequisite '${response.dependency.related_work_package_title}'. Readiness: ${response.readiness.status}.`,
      )
      if (selectedWpId) {
        queryClient.setQueryData<WorkPackageDependenciesResponse>(
          ['work-package-dependencies', projectId, selectedWpId],
          (prev) => (prev ? { ...prev, readiness: response.readiness } : prev),
        )
        queryClient.setQueryData<WorkPackageReadinessDetailResponse>(
          ['work-package-readiness', projectId, selectedWpId],
          (prev) =>
            prev
              ? {
                  ...prev,
                  work_package_status: response.readiness.status,
                  is_ready: response.readiness.is_ready,
                  has_confirmed_reservation: response.readiness.has_confirmed_reservation,
                  predecessor_count: response.readiness.total_predecessors,
                  accepted_predecessor_count: response.readiness.accepted_predecessors,
                  blocking_predecessors: response.readiness.blocking_predecessors,
                  calculated_status: response.readiness.status,
                  is_status_consistent: true,
                  inconsistency_reason: null,
                }
              : prev,
        )
      }
      invalidateGraphAndReadiness()
    },
    onError: (err: unknown) => {
      setStatusNotice(null)
      if (err instanceof ApiError) {
        setMutationApiError(err)
        setMutationGenericError(null)
      } else {
        setMutationApiError(null)
        setMutationGenericError('Unable to add task dependency. Please retry.')
      }
    },
  })

  const removeMutation = useMutation({
    mutationFn: (edge: DependencyEdgeNodeRead) =>
      dependencyApi.removeDependency(
        projectId,
        edge.successor_work_package_id,
        edge.predecessor_work_package_id,
      ),
    onSuccess: (response) => {
      setPendingDeleteEdge(null)
      setMutationApiError(null)
      setMutationGenericError(null)
      setStatusNotice(`Removed dependency edge. Readiness: ${response.readiness.status}.`)
      if (selectedWpId) {
        queryClient.setQueryData<WorkPackageDependenciesResponse>(
          ['work-package-dependencies', projectId, selectedWpId],
          (prev) => (prev ? { ...prev, readiness: response.readiness } : prev),
        )
        queryClient.setQueryData<WorkPackageReadinessDetailResponse>(
          ['work-package-readiness', projectId, selectedWpId],
          (prev) =>
            prev
              ? {
                  ...prev,
                  work_package_status: response.readiness.status,
                  is_ready: response.readiness.is_ready,
                  has_confirmed_reservation: response.readiness.has_confirmed_reservation,
                  predecessor_count: response.readiness.total_predecessors,
                  accepted_predecessor_count: response.readiness.accepted_predecessors,
                  blocking_predecessors: response.readiness.blocking_predecessors,
                  calculated_status: response.readiness.status,
                  is_status_consistent: true,
                  inconsistency_reason: null,
                }
              : prev,
        )
      }
      invalidateGraphAndReadiness()
    },
    onError: (err: unknown) => {
      setPendingDeleteEdge(null)
      setStatusNotice(null)
      if (err instanceof ApiError) {
        setMutationApiError(err)
        setMutationGenericError(null)
      } else {
        setMutationApiError(null)
        setMutationGenericError('Unable to remove task dependency.')
      }
    },
  })

  function handleAddSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (addMutation.isPending) {
      return
    }
    setMutationApiError(null)
    setMutationGenericError(null)
    setStatusNotice(null)
    if (!candidatePredId) {
      setFormValidationError('Select a prerequisite work package.')
      predSelectRef.current?.focus()
      return
    }
    setFormValidationError(null)
    addMutation.mutate({
      predecessor_work_package_id: candidatePredId,
      is_mandatory: isMandatory,
    })
  }

  if (!selectedWorkPackage) {
    return (
      <section
        aria-labelledby={headingId}
        className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4"
      >
        <h2 id={headingId} className="text-[16px] font-semibold text-graphite-900">
          Dependencies &amp; Readiness
        </h2>
        <p className="mt-2 text-[13px] text-graphite-700">
          Select a work package from the coordination ledger to inspect its readiness gate,
          predecessor chain, and transitive dependency impact graph.
        </p>
      </section>
    )
  }

  const candidatePackages = allWorkPackages.filter((pkg) => pkg.id !== selectedWorkPackage.id)

  const readinessDetail = readinessQuery.data
  const depsData = dependenciesQuery.data
  const resolvedReadiness = readinessDetail
    ? {
        status: readinessDetail.work_package_status,
        reservationStatus: readinessDetail.reservation_status,
        isReady: readinessDetail.is_ready,
        hasConfirmedReservation: readinessDetail.has_confirmed_reservation,
        predecessorCount: readinessDetail.predecessor_count,
        acceptedPredecessorCount: readinessDetail.accepted_predecessor_count,
        blockingPredecessors: readinessDetail.blocking_predecessors,
        isConsistent: readinessDetail.is_status_consistent,
        inconsistencyReason: readinessDetail.inconsistency_reason,
      }
    : depsData
      ? {
          status: depsData.readiness.status,
          reservationStatus: depsData.readiness.has_confirmed_reservation ? ('CONFIRMED' as const) : null,
          isReady: depsData.readiness.is_ready,
          hasConfirmedReservation: depsData.readiness.has_confirmed_reservation,
          predecessorCount: depsData.readiness.total_predecessors,
          acceptedPredecessorCount: depsData.readiness.accepted_predecessors,
          blockingPredecessors: depsData.readiness.blocking_predecessors,
          isConsistent: true,
          inconsistencyReason: null,
        }
      : null

  return (
    <section
      aria-labelledby={headingId}
      className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4"
    >
      {hidePackageHeader ? (
        <div className="border-b border-line-200 pb-2.5">
          <h2 id={headingId} className="text-[16px] leading-[24px] font-semibold text-graphite-900">
            Prerequisites &amp; Readiness
          </h2>
          <p className="text-[12.5px] text-graphite-700">
            {canManageDependencies
              ? 'Manage prerequisite packages and review downstream schedule impacts.'
              : 'Review prerequisite work packages and readiness conditions.'}
          </p>
        </div>
      ) : (
        <>
          <div className="section-label"><span>02</span>Readiness & dependencies</div>
          <div className="border-b border-line-200 pb-2.5">
            <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
              Prerequisite Readiness &amp; Sequence
            </p>
            <h2 id={headingId} className="text-[16px] leading-[24px] font-semibold text-graphite-900">
              {selectedWorkPackage.title}
            </h2>
          </div>
        </>
      )}

      {statusNotice && (
        <Alert
          role="status"
          className="mt-3 rounded-control border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[12px] text-survey-blue-700"
        >
          {statusNotice}
        </Alert>
      )}

      {(mutationApiError || mutationGenericError) && (
        <Alert
          role="alert"
          className="mt-3 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
        >
          {mutationApiError ? (
            <>
              <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide">
                HTTP {mutationApiError.status || 'ERROR'} · {mutationApiError.code}
              </p>
              <p className="mt-1 font-medium text-graphite-900">{mutationApiError.message}</p>
            </>
          ) : (
            <p>{mutationGenericError}</p>
          )}
        </Alert>
      )}

      {(readinessQuery.isPending || dependenciesQuery.isPending) && (
        <Alert
          role="status"
          className="mt-3 rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[13px] text-graphite-700"
        >
          Loading work-package readiness and dependency graph...
        </Alert>
      )}

      {(readinessQuery.isError || dependenciesQuery.isError) && (
        <Alert
          role="alert"
          className="mt-3 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Unable to load readiness details</p>
          <p className="mt-1 text-graphite-900">
            {(readinessQuery.error ?? dependenciesQuery.error) instanceof ApiError
              ? ((readinessQuery.error ?? dependenciesQuery.error) as ApiError).message
              : 'Request failed.'}
          </p>
        </Alert>
      )}

      {resolvedReadiness && (
        <div className="mt-3 space-y-4">
          {!resolvedReadiness.isConsistent && resolvedReadiness.inconsistencyReason && (
            <Alert
              role="alert"
              className="rounded-control border border-fault-rust-700 bg-fault-rust-100 p-3 text-[12px] text-fault-rust-700"
            >
              <p className="font-semibold">Readiness State Mismatch Detected</p>
              <p className="mt-0.5 text-graphite-900">{resolvedReadiness.inconsistencyReason}</p>
            </Alert>
          )}

          {/* Readiness summary */}
          <dl className="grid grid-cols-2 gap-2 rounded-control border border-line-200 bg-survey-50 p-3 text-[12px]">
            <div>
              <dt className="font-semibold text-graphite-700">Readiness Status</dt>
              <dd className="mt-1">
                {(() => {
                  const badge = workPackageStatusVisual(resolvedReadiness.status)
                  return (
                    <Badge
                      className={`inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold ${badge.classes}`}
                    >
                      {badge.label}
                    </Badge>
                  )
                })()}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-graphite-700">Reservation Slot</dt>
              <dd className="mt-1 font-semibold text-graphite-900">
                {resolvedReadiness.hasConfirmedReservation ? 'Confirmed' : 'Not confirmed'}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-graphite-700">Start Eligibility</dt>
              <dd className="mt-0.5 font-medium text-graphite-900">
                {startEligibilityLabel(
                  resolvedReadiness.status,
                  resolvedReadiness.isReady,
                  resolvedReadiness.hasConfirmedReservation,
                  resolvedReadiness.blockingPredecessors.length,
                )}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-graphite-700">Prerequisites Completed</dt>
              <dd className="mt-0.5 tabular-nums-mono text-graphite-900">
                {resolvedReadiness.acceptedPredecessorCount} of {resolvedReadiness.predecessorCount}
              </dd>
            </div>
          </dl>

          {resolvedReadiness.blockingPredecessors.length > 0 && (
            <div
              role="region"
              aria-label="Unaccepted blocking prerequisites"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100/60 p-3 text-[12px]"
            >
              <p className="font-semibold text-hazard-crimson-700">
                Unaccepted Prerequisites Blocking Start (
                {resolvedReadiness.blockingPredecessors.length})
              </p>
              <p className="mt-0.5 text-graphite-700">
                This work cannot start until each mandatory prerequisite is accepted by a Quality Inspector.
              </p>
              <ul className="mt-2 space-y-1.5">
                {resolvedReadiness.blockingPredecessors.map((blocker) => {
                  const blockerVisual = workPackageStatusVisual(blocker.status)
                  return (
                    <li
                      key={blocker.work_package_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-badge border border-hazard-crimson-700/40 bg-drafting-0 px-2.5 py-1.5"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-graphite-900">{blocker.title}</p>
                        <p className="text-[12px] text-graphite-700">
                          Waiting for {blocker.title} to be accepted.
                        </p>
                      </div>
                      <Badge className={`rounded-badge border px-1.5 py-0.5 text-[12px] font-semibold ${blockerVisual.classes}`}>
                        {blockerVisual.label}
                      </Badge>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}

          {/* Transitive Dependency Impact Graph (omitted for contractor field engineers without blast-radius scope) */}
          {canViewImpactGraph && (
          <div className="rounded-control border border-line-300 bg-survey-50 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
              <h3 className="text-[13px] font-semibold text-graphite-900">
                Dependency Impact Graph
              </h3>
              {impactGraphQuery.data && (
                <span className="tabular-nums-mono text-[12px] text-graphite-700">
                  Ancestors: {impactGraphQuery.data.summary.ancestor_count} · Descendants:{' '}
                  {impactGraphQuery.data.summary.descendant_count}
                </span>
              )}
            </div>

            {impactGraphQuery.isPending && (
              <p className="mt-2 text-[12px] text-graphite-700">Loading transitive impact graph...</p>
            )}

            {impactGraphQuery.isError && (
              <p className="mt-2 rounded-control border border-line-300 bg-drafting-0 px-2.5 py-2 text-[12px] text-graphite-700">
                {impactGraphQuery.error instanceof ApiError && impactGraphQuery.error.status === 403
                  ? 'Complete dependency impact graph includes packages outside your contractor or assignment scope.'
                  : impactGraphQuery.error instanceof ApiError
                    ? impactGraphQuery.error.message
                    : 'Unable to load impact graph.'}
              </p>
            )}

            {impactGraphQuery.data && (
              <div className="mt-2.5 space-y-2.5 text-[12px]">
                {(['ANCESTOR', 'ROOT', 'DESCENDANT'] as const).map((tier) => {
                  const tierNodes = impactGraphQuery.data.nodes.filter((n) => n.relation === tier)
                  const tierLabel =
                    tier === 'ANCESTOR'
                      ? `Upstream Ancestors (${tierNodes.length})`
                      : tier === 'ROOT'
                        ? 'Selected Work Package'
                        : `Downstream Descendants (${tierNodes.length})`
                  return (
                    <div key={tier}>
                      <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                        {tierLabel}
                      </p>
                      {tierNodes.length === 0 ? (
                        <p className="mt-0.5 text-[12px] text-graphite-500">None</p>
                      ) : (
                        <ul className="mt-1 space-y-1">
                          {tierNodes.map((node) => {
                            const badge = workPackageStatusVisual(node.status)
                            return (
                              <li
                                key={node.work_package_id}
                                className={[
                                  'flex flex-wrap items-center justify-between gap-2 rounded-control border px-2.5 py-1.5',
                                  tier === 'ROOT'
                                    ? 'border-survey-blue-700 bg-survey-blue-100/50'
                                    : 'border-line-200 bg-drafting-0',
                                ].join(' ')}
                              >
                                <Button
                                  type="button"
                                  onClick={() => onSelectWorkPackage(node.work_package_id)}
                                  variant="outline" className="text-left"
                                >
                                  {node.title}
                                </Button>
                                <Badge
                                  className={`rounded-badge border px-1.5 py-0.5 text-[12px] font-semibold ${badge.classes}`}
                                >
                                  {badge.label}
                                </Badge>
                              </li>
                            )
                          })}
                        </ul>
                      )}
                    </div>
                  )
                })}

                {impactGraphQuery.data.edges.length > 0 && (
                  <div className="border-t border-line-200 pt-2">
                    <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                      Directed Links ({impactGraphQuery.data.edges.length})
                    </p>
                    <ul className="mt-1 space-y-1 tabular-nums-mono text-[12px] text-graphite-700">
                      {impactGraphQuery.data.edges.map((edge) => {
                        const predNode = impactGraphQuery.data.nodes.find(
                          (n) => n.work_package_id === edge.predecessor_work_package_id,
                        )
                        const succNode = impactGraphQuery.data.nodes.find(
                          (n) => n.work_package_id === edge.successor_work_package_id,
                        )
                        return (
                          <li key={`${edge.predecessor_work_package_id}->${edge.successor_work_package_id}`}>
                            {predNode?.title ?? edge.predecessor_work_package_id} →{' '}
                            {succNode?.title ?? edge.successor_work_package_id} (
                            {edge.is_mandatory ? 'Mandatory gate' : 'Optional'})
                          </li>
                        )
                      })}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
          )}

          {depsData && (
            <>
              <div aria-label="Dependency direction" className="flex flex-wrap items-center gap-2 rounded-control bg-survey-50 p-3 text-sm">
                <span>{depsData.predecessors.length} prerequisites</span>
                <span aria-hidden="true">→</span>
                <strong className="rounded-control bg-drafting-0 px-3 py-2">{selectedWorkPackage.title}</strong>
                <span aria-hidden="true">→</span>
                <span>{depsData.successors.length} dependent packages</span>
              </div>
              {/* Direct Predecessors list */}
              <div>
                <h3 className="text-[13px] font-semibold text-graphite-900">
                  Direct Predecessors ({depsData.predecessors.length})
                </h3>
                {depsData.predecessors.length === 0 ? (
                  <p className="mt-1 rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700">
                    No prerequisite work packages configured.
                  </p>
                ) : (
                  <ul className="mt-1.5 space-y-2">
                    {depsData.predecessors.map((edge) => {
                      const relBadge = workPackageStatusVisual(edge.related_work_package_status)
                      const isUnacceptedMandatory =
                        edge.is_mandatory && edge.related_work_package_status !== 'ACCEPTED'
                      return (
                        <li
                          key={edge.dependency_id}
                          className="rounded-control border border-line-300 bg-drafting-0 p-2.5 text-[12px]"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <Button
                                type="button"
                                onClick={() => onSelectWorkPackage(edge.related_work_package_id)}
                                variant="outline" className="text-left"
                              >
                                {edge.related_work_package_title}
                              </Button>
                              <p className="mt-1 text-[12px] text-graphite-700">
                                {edge.related_contractor_name}
                              </p>
                            </div>
                            <div className="flex shrink-0 flex-col items-end gap-1">
                              <Badge
                                className={`rounded-badge border px-1.5 py-0.5 text-[12px] font-semibold ${relBadge.classes}`}
                              >
                                {relBadge.label}
                              </Badge>
                              <span className="text-[12px] text-graphite-700">
                                {edge.is_mandatory ? 'Mandatory gate' : 'Optional'}
                                {isUnacceptedMandatory ? ' · Blocking start' : ''}
                              </span>
                            </div>
                          </div>

                          {canManageDependencies && (
                            <div className="mt-2 flex justify-end border-t border-line-200 pt-2">
                              <Button
                                type="button"
                                onClick={() => setPendingDeleteEdge(edge)}
                                disabled={removeMutation.isPending}
                                variant="danger-outline"
                              >
                                Remove prerequisite
                              </Button>
                            </div>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>

              {/* Direct Successors list */}
              <div>
                <h3 className="text-[13px] font-semibold text-graphite-900">
                  Downstream Successors ({depsData.successors.length})
                </h3>
                {depsData.successors.length === 0 ? (
                  <p className="mt-1 rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px] text-graphite-700">
                    No downstream work packages depend on this package.
                  </p>
                ) : (
                  <ul className="mt-1.5 space-y-1.5">
                    {depsData.successors.map((edge) => {
                      const relBadge = workPackageStatusVisual(edge.related_work_package_status)
                      return (
                        <li
                          key={edge.dependency_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[12px]"
                        >
                          <div className="min-w-0">
                            <Button
                              type="button"
                              onClick={() => onSelectWorkPackage(edge.related_work_package_id)}
                              variant="outline" className="text-left"
                            >
                              {edge.related_work_package_title}
                            </Button>
                            <p className="mt-1 text-[12px] text-graphite-700">
                              {edge.related_contractor_name}
                            </p>
                          </div>
                          <Badge
                            className={`rounded-badge border px-1.5 py-0.5 text-[12px] font-semibold ${relBadge.classes}`}
                          >
                            {relBadge.label}
                          </Badge>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            </>
          )}

          {/* Admin-only Add Prerequisite form */}
          {canManageDependencies && (
            <form
              onSubmit={handleAddSubmit}
              noValidate
              aria-label="Add prerequisite dependency"
              className="space-y-3 rounded-control border border-survey-blue-700 bg-survey-50 p-3"
            >
              <h3 className="text-[13px] font-semibold text-graphite-900">
                Add Prerequisite Work Package
              </h3>

              <div>
                <label
                  htmlFor={`${headingId}-pred-select`}
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Prerequisite package <span aria-hidden="true">*</span>
                </label>
                <Select
                  ref={predSelectRef}
                  id={`${headingId}-pred-select`}
                  name="predecessor_work_package_id"
                  value={candidatePredId}
                  onChange={(e) => {
                    setCandidatePredId(e.target.value)
                    if (formValidationError) setFormValidationError(null)
                  }}
                  aria-invalid={formValidationError ? 'true' : 'false'}
                  aria-describedby={formValidationError ? `${headingId}-pred-err` : undefined}
                  className="mt-1 block min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900"
                >
                  <option value="">
                    {candidatePackages.length === 0
                      ? 'No other packages in project'
                      : 'Select predecessor work package'}
                  </option>
                  {candidatePackages.map((pkg) => (
                    <option key={pkg.id} value={pkg.id}>
                      {pkg.title} ({workPackageStatusVisual(pkg.status).label})
                    </option>
                  ))}
                </Select>
                {formValidationError && (
                  <p
                    id={`${headingId}-pred-err`}
                    className="mt-1 text-[12px] text-hazard-crimson-700"
                  >
                    {formValidationError}
                  </p>
                )}
              </div>

              <label
                htmlFor={`${headingId}-mandatory`}
                className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-[12px] font-medium text-graphite-900 lg:min-h-0"
              >
                <Input
                  id={`${headingId}-mandatory`}
                  type="checkbox"
                  checked={isMandatory}
                  onChange={(e) => setIsMandatory(e.target.checked)}
                  className="h-5 w-5 accent-survey-blue-700 lg:h-4 lg:w-4"
                />
                <span>Mandatory acceptance gate before work can start</span>
              </label>

              <Button
                type="submit"
                disabled={addMutation.isPending}
                variant="primary" className="w-full"
              >
                {addMutation.isPending ? 'Adding dependency...' : 'Add prerequisite'}
              </Button>
            </form>
          )}
        </div>
      )}

      {/* Native confirmation modal for destructive removal */}
      <Dialog
        ref={deleteDialogRef}
        aria-labelledby={dialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setPendingDeleteEdge(null)
        }}
        className="m-auto w-full max-w-md rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900"
      >
        {pendingDeleteEdge && (
          <div>
            <h2 id={dialogTitleId} className="text-[20px] leading-[28px] font-semibold text-graphite-900">
              Remove Dependency Prerequisite?
            </h2>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              Removing{' '}
              <strong>{pendingDeleteEdge.related_work_package_title}</strong> as a prerequisite for{' '}
              <strong>{selectedWorkPackage.title}</strong> immediately triggers backend readiness
              recomputation. If no unaccepted mandatory prerequisites remain and a confirmed
              reservation exists, the package will unlock to{' '}
              <span className="font-semibold text-graphite-900">Ready to start</span>.
            </p>
            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => setPendingDeleteEdge(null)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={removeMutation.isPending}
                onClick={() => removeMutation.mutate(pendingDeleteEdge)}
                variant="danger"
              >
                {removeMutation.isPending ? 'Removing...' : 'Confirm remove'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
