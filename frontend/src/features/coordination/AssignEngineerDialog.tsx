import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { Button, Dialog, Select, Textarea } from '../../components/ui/Primitives'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { AssignableEngineerRead, WorkPackageRead } from '../../types/workPackage'
import { workPackageStatusVisual } from './statusHelpers'

export interface AssignEngineerDialogProps {
  projectId: string
  workPackage: WorkPackageRead | null
  assignableEngineers: AssignableEngineerRead[]
  assignableEngineersLoading?: boolean
  assignableEngineersError?: unknown
  onRetryAssignableEngineers?: () => void
  onClose: () => void
  onSuccess?: (message: string) => void
  onError?: (err: unknown) => void
}

export function AssignEngineerDialog({
  projectId,
  workPackage,
  assignableEngineers,
  assignableEngineersLoading = false,
  assignableEngineersError = null,
  onRetryAssignableEngineers,
  onClose,
  onSuccess,
  onError,
}: AssignEngineerDialogProps) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) {
      return
    }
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
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      className="m-auto w-full max-w-md rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900"
    >
      {workPackage && (
        <AssignEngineerDialogForm
          key={workPackage.id}
          titleId={titleId}
          projectId={projectId}
          workPackage={workPackage}
          assignableEngineers={assignableEngineers}
          assignableEngineersLoading={assignableEngineersLoading}
          assignableEngineersError={assignableEngineersError}
          onRetryAssignableEngineers={onRetryAssignableEngineers}
          onClose={onClose}
          onSuccess={onSuccess}
          onError={onError}
        />
      )}
    </Dialog>
  )
}

function AssignEngineerDialogForm({
  titleId,
  projectId,
  workPackage,
  assignableEngineers,
  assignableEngineersLoading,
  assignableEngineersError,
  onRetryAssignableEngineers,
  onClose,
  onSuccess,
  onError,
}: {
  titleId: string
  projectId: string
  workPackage: WorkPackageRead
  assignableEngineers: AssignableEngineerRead[]
  assignableEngineersLoading: boolean
  assignableEngineersError: unknown
  onRetryAssignableEngineers?: () => void
  onClose: () => void
  onSuccess?: (message: string) => void
  onError?: (err: unknown) => void
}) {
  const baseId = useId()
  const queryClient = useQueryClient()
  const selectRef = useRef<HTMLSelectElement>(null)
  const reasonRef = useRef<HTMLTextAreaElement>(null)

  const [selectedEngineerId, setSelectedEngineerId] = useState(
    workPackage.assigned_engineer_id ?? '',
  )
  const [assignReason, setAssignReason] = useState('')
  const [engineerError, setEngineerError] = useState<string | null>(null)
  const [reasonError, setReasonError] = useState<string | null>(null)

  function invalidateQueries(wpId: string) {
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package', projectId, wpId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-readiness', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-dependencies', projectId] })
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
      const wp = response.work_package
      const notice =
        response.mutation_status === 'UNCHANGED'
          ? `Engineer assignment for "${wp.title}" is unchanged.`
          : response.mutation_status === 'UNASSIGNED'
            ? `Cleared Field Engineer assignment for "${wp.title}".`
            : `Assigned ${wp.assigned_engineer_name ?? wp.assigned_engineer_id ?? 'Field Engineer'} to "${wp.title}".`
      invalidateQueries(wp.id)
      onClose()
      onSuccess?.(notice)
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError) {
        invalidateQueries(workPackage.id)
      }
      onClose()
      onError?.(err)
    },
  })

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (assignMutation.isPending) {
      return
    }
    const isRework = workPackage.status === 'REWORK_REQUIRED'
    const normalizedEngineerId = selectedEngineerId.trim() || null
    const cleanedReason = assignReason.trim() || null

    if (isRework && !normalizedEngineerId) {
      setEngineerError(
        'Select an active Field Engineer. Unassignment is not permitted during rework.',
      )
      selectRef.current?.focus()
      return
    }
    setEngineerError(null)

    if (isRework && !cleanedReason) {
      setReasonError('Reassignment reason is required when package is in REWORK_REQUIRED state.')
      reasonRef.current?.focus()
      return
    }
    setReasonError(null)

    assignMutation.mutate({
      workPackageId: workPackage.id,
      engineerId: normalizedEngineerId,
      reason: cleanedReason,
    })
  }

  const isReworkState = workPackage.status === 'REWORK_REQUIRED'
  const eligibleEngineers = assignableEngineers.filter(
    (eng) => eng.contractor_id === workPackage.contractor_id,
  )
  const statusLabel = workPackageStatusVisual(workPackage.status).label
  const headingText = isReworkState
    ? 'Reassign Field Engineer (Rework)'
    : workPackage.assigned_engineer_id
      ? 'Change Assigned Field Engineer'
      : 'Assign Field Engineer'

  return (
    <form onSubmit={handleSubmit} noValidate>
              <h2
                id={titleId}
                className="text-[20px] leading-[28px] font-semibold text-graphite-900"
              >
                {headingText}
              </h2>
              <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
                Package <strong>{workPackage.title}</strong> ({workPackage.contractor_name}) ·
                Status <span className="font-semibold text-graphite-900">{statusLabel}</span>.
              </p>

              <div className="mt-4">
                <label
                  htmlFor={`${baseId}-assign-engineer-select`}
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Field Engineer {isReworkState && <span aria-hidden="true">*</span>}
                </label>
                <Select
                  ref={selectRef}
                  id={`${baseId}-assign-engineer-select`}
                  name="assigned_engineer_id"
                  autoFocus
                  required={isReworkState}
                  disabled={assignableEngineersLoading || assignMutation.isPending}
                  value={selectedEngineerId}
                  onChange={(e) => {
                    setSelectedEngineerId(e.target.value)
                    if (engineerError) {
                      setEngineerError(null)
                    }
                  }}
                  aria-invalid={engineerError ? 'true' : 'false'}
                  aria-describedby={
                    engineerError ? `${baseId}-assign-engineer-err` : `${baseId}-assign-engineer-help`
                  }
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
                        ? `No active Field Engineer members found for ${workPackage.contractor_name}.`
                        : isReworkState
                          ? 'Unassignment is prohibited once execution starts; choose an active engineer for rework.'
                          : 'Only active Field Engineers belonging to this contractor are eligible.'}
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
                {engineerError && (
                  <p
                    id={`${baseId}-assign-engineer-err`}
                    className="mt-1 text-[12px] text-hazard-crimson-700"
                  >
                    {engineerError}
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
                  ref={reasonRef}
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
                    if (reasonError && e.target.value.trim()) {
                      setReasonError(null)
                    }
                  }}
                  aria-invalid={reasonError ? 'true' : 'false'}
                  aria-describedby={reasonError ? `${baseId}-assign-reason-err` : undefined}
                  className="mt-1 block w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[14px] text-graphite-900"
                />
                {reasonError && (
                  <p
                    id={`${baseId}-assign-reason-err`}
                    className="mt-1 text-[12px] text-hazard-crimson-700"
                  >
                    {reasonError}
                  </p>
                )}
              </div>

      <div className="mt-5 flex flex-wrap justify-end gap-3">
        <Button type="button" onClick={onClose} variant="secondary">
          Cancel
        </Button>
        <Button type="submit" disabled={assignMutation.isPending} variant="primary">
          {assignMutation.isPending ? 'Saving...' : 'Save assignment'}
        </Button>
      </div>
    </form>
  )
}
