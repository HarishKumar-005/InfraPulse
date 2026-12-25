import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Alert, Button, Dialog, Input, Select, Textarea } from '../../components/ui/Primitives'
import { useToast } from '../../components/ui/ToastProvider'
import { ApiError } from '../../services/apiClient'
import { contractorApi } from '../../services/contractorApi'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import {
  financeApproverQueueKey,
  projectPaymentMilestonesKey,
} from '../../services/queryKeys'
import { workPackageApi } from '../../services/workPackageApi'
import type { PaymentMilestoneRead } from '../../types/paymentMilestone'
import { workPackageStatusVisual } from '../coordination/statusHelpers'
import {
  normalizeInrAmountPayload,
  validateOptionalInrAmountInput,
} from './paymentHelpers'

interface CreatePaymentMilestoneDialogProps {
  projectId: string
  open: boolean
  onClose: () => void
  onCreated?: (milestone: PaymentMilestoneRead) => void
}

export function CreatePaymentMilestoneDialog({
  projectId,
  open,
  onClose,
  onCreated,
}: CreatePaymentMilestoneDialogProps) {
  const queryClient = useQueryClient()
  const { pushToast } = useToast()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const headingId = useId()
  const codeInputId = useId()
  const titleInputId = useId()
  const descInputId = useId()
  const contractorSelectId = useId()
  const contractRefId = useId()
  const amountInputId = useId()

  const [milestoneCode, setMilestoneCode] = useState('')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [contractorId, setContractorId] = useState('')
  const [selectedWpIds, setSelectedWpIds] = useState<string[]>([])
  const [contractReference, setContractReference] = useState('')
  const [amountInput, setAmountInput] = useState('')
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)

  const contractorsQuery = useQuery({
    queryKey: ['project-contractors', projectId, 'PAYMENT_CREATE'],
    queryFn: () => contractorApi.list(projectId, { includeInactive: false, limit: 200 }),
    enabled: open && Boolean(projectId),
  })

  const workPackagesQuery = useQuery({
    queryKey: ['work-packages', projectId, 'PAYMENT_CREATE'],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled: open && Boolean(projectId),
  })

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open) {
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
  }, [open])

  const contractors = useMemo(
    () => (contractorsQuery.data?.items ?? []).filter((c) => c.is_active),
    [contractorsQuery.data],
  )

  const contractorWorkPackages = useMemo(() => {
    if (!contractorId) return []
    return (workPackagesQuery.data?.items ?? []).filter(
      (wp) => wp.contractor_id === contractorId && wp.status !== 'CANCELLED',
    )
  }, [workPackagesQuery.data, contractorId])

  function resetForm() {
    setMilestoneCode('')
    setTitle('')
    setDescription('')
    setContractorId('')
    setSelectedWpIds([])
    setContractReference('')
    setAmountInput('')
    setFieldErrors({})
    setFormError(null)
  }

  function handleDismiss() {
    if (createMutation.isPending) return
    resetForm()
    onClose()
  }

  const createMutation = useMutation({
    mutationFn: () => {
      const normalizedAmount = normalizeInrAmountPayload(amountInput)
      return paymentMilestoneApi.create(projectId, {
        milestone_code: milestoneCode.trim(),
        title: title.trim(),
        description: description.trim() || null,
        contractor_id: contractorId,
        work_package_ids: selectedWpIds,
        contract_reference: contractReference.trim() || null,
        amount: normalizedAmount,
        currency_code: normalizedAmount ? 'INR' : null,
      })
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: projectPaymentMilestonesKey(projectId) })
      void queryClient.invalidateQueries({ queryKey: financeApproverQueueKey() })
      pushToast({
        tone: 'success',
        title: 'Payment milestone created',
        description: `${created.milestone_code} created in ${created.status} status.`,
      })
      resetForm()
      onClose()
      onCreated?.(created)
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof ApiError ? err.message : 'Unable to create payment milestone right now.'
      setFormError(msg)
    },
  })

  function toggleWorkPackage(wpId: string) {
    setSelectedWpIds((prev) =>
      prev.includes(wpId) ? prev.filter((id) => id !== wpId) : [...prev, wpId],
    )
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    const nextErrors: Record<string, string> = {}

    if (!milestoneCode.trim()) {
      nextErrors.milestone_code = 'Milestone code is required.'
    } else if (milestoneCode.trim().length > 64) {
      nextErrors.milestone_code = 'Milestone code must be at most 64 characters.'
    }
    if (!title.trim()) {
      nextErrors.title = 'Milestone title is required.'
    } else if (title.trim().length > 200) {
      nextErrors.title = 'Milestone title must be at most 200 characters.'
    }
    if (!contractorId) {
      nextErrors.contractor_id = 'Select an active project contractor.'
    }
    const amtErr = validateOptionalInrAmountInput(amountInput)
    if (amtErr) {
      nextErrors.amount = amtErr
    }
    if (contractReference.trim().length > 120) {
      nextErrors.contract_reference = 'Contract reference must be at most 120 characters.'
    }

    setFieldErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      return
    }
    createMutation.mutate()
  }

  return (
    <Dialog
      ref={dialogRef}
      size="lg"
      aria-labelledby={headingId}
      onCancel={(e) => {
        if (createMutation.isPending) {
          e.preventDefault()
          return
        }
        resetForm()
        onClose()
      }}
      className="w-full max-w-2xl p-6"
    >
      <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-3">
        <div>
          <h2 id={headingId} className="text-[18px] font-semibold text-graphite-900">
            Create Payment Milestone
          </h2>
          <p className="mt-0.5 text-[12.5px] text-graphite-700">
            Configure a non-custodial internal authorization milestone in Indian Rupees (INR / ₹).
          </p>
        </div>
        <Button
          type="button"
          variant="quiet"
          size="compact"
          onClick={handleDismiss}
          aria-label="Close create milestone dialog"
        >
          Close
        </Button>
      </div>

      {formError && (
        <Alert
          role="alert"
          className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
        >
          {formError}
        </Alert>
      )}

      <form onSubmit={handleSubmit} noValidate className="mt-4 space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={codeInputId} className="block text-[12px] font-semibold text-graphite-700">
              Milestone code <span aria-hidden="true">*</span>
            </label>
            <Input
              id={codeInputId}
              autoFocus
              maxLength={64}
              placeholder="e.g., MS-NQ-01"
              value={milestoneCode}
              onChange={(e) => {
                setMilestoneCode(e.target.value)
                if (fieldErrors.milestone_code) {
                  setFieldErrors((p) => ({ ...p, milestone_code: '' }))
                }
              }}
              aria-invalid={fieldErrors.milestone_code ? 'true' : 'false'}
              className="mt-1 w-full"
            />
            {fieldErrors.milestone_code && (
              <p className="mt-1 text-[12px] text-hazard-crimson-700">{fieldErrors.milestone_code}</p>
            )}
          </div>

          <div>
            <label htmlFor={contractorSelectId} className="block text-[12px] font-semibold text-graphite-700">
              Contractor <span aria-hidden="true">*</span>
            </label>
            <Select
              id={contractorSelectId}
              value={contractorId}
              onChange={(e) => {
                setContractorId(e.target.value)
                setSelectedWpIds([])
                if (fieldErrors.contractor_id) {
                  setFieldErrors((p) => ({ ...p, contractor_id: '' }))
                }
              }}
              aria-invalid={fieldErrors.contractor_id ? 'true' : 'false'}
              className="mt-1 w-full"
            >
              <option value="">
                {contractorsQuery.isPending ? 'Loading contractors...' : 'Select contractor'}
              </option>
              {contractors.map((c) => (
                <option key={c.contractor_id} value={c.contractor_id}>
                  {c.contractor_name}
                </option>
              ))}
            </Select>
            {fieldErrors.contractor_id && (
              <p className="mt-1 text-[12px] text-hazard-crimson-700">{fieldErrors.contractor_id}</p>
            )}
          </div>
        </div>

        <div>
          <label htmlFor={titleInputId} className="block text-[12px] font-semibold text-graphite-700">
            Milestone title <span aria-hidden="true">*</span>
          </label>
          <Input
            id={titleInputId}
            maxLength={200}
            placeholder="e.g., Road cutting & reinstatement completion"
            value={title}
            onChange={(e) => {
              setTitle(e.target.value)
              if (fieldErrors.title) {
                setFieldErrors((p) => ({ ...p, title: '' }))
              }
            }}
            aria-invalid={fieldErrors.title ? 'true' : 'false'}
            className="mt-1 w-full"
          />
          {fieldErrors.title && (
            <p className="mt-1 text-[12px] text-hazard-crimson-700">{fieldErrors.title}</p>
          )}
        </div>

        <div>
          <label htmlFor={descInputId} className="block text-[12px] font-semibold text-graphite-700">
            Description (optional)
          </label>
          <Textarea
            id={descInputId}
            rows={2}
            maxLength={4000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="mt-1 w-full"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label htmlFor={amountInputId} className="block text-[12px] font-semibold text-graphite-700">
              Authoritative amount (optional, INR)
            </label>
            <Input
              id={amountInputId}
              inputMode="decimal"
              placeholder="Leave blank if contract value is pending"
              value={amountInput}
              onChange={(e) => {
                setAmountInput(e.target.value)
                if (fieldErrors.amount) {
                  setFieldErrors((p) => ({ ...p, amount: '' }))
                }
              }}
              aria-invalid={fieldErrors.amount ? 'true' : 'false'}
              className="mt-1 w-full tabular-nums-mono"
            />
            {fieldErrors.amount ? (
              <p className="mt-1 text-[12px] text-hazard-crimson-700">{fieldErrors.amount}</p>
            ) : (
              <p className="mt-1 text-[11.5px] text-graphite-600">
                Leave blank until an authoritative contract value exists. A positive INR amount is
                required before the milestone can become eligible.
              </p>
            )}
          </div>

          <div>
            <span className="block text-[12px] font-semibold text-graphite-700">Currency</span>
            <div className="mt-1 flex min-h-[40px] items-center rounded-control border border-line-200 bg-survey-50 px-3 text-[13px] font-semibold text-graphite-800">
              INR (₹) — Fixed
            </div>
          </div>
        </div>

        <div>
          <label htmlFor={contractRefId} className="block text-[12px] font-semibold text-graphite-700">
            Contract / PO reference (optional)
          </label>
          <Input
            id={contractRefId}
            maxLength={120}
            placeholder="e.g., PO-2026-IND-042"
            value={contractReference}
            onChange={(e) => setContractReference(e.target.value)}
            className="mt-1 w-full"
          />
          {fieldErrors.contract_reference && (
            <p className="mt-1 text-[12px] text-hazard-crimson-700">
              {fieldErrors.contract_reference}
            </p>
          )}
        </div>

        <fieldset className="rounded-control border border-line-200 bg-survey-50/70 p-3">
          <legend className="px-1 text-[12px] font-semibold text-graphite-800">
            Mandatory linked work packages (optional at creation)
          </legend>
          {!contractorId ? (
            <p className="text-[12px] text-graphite-600">
              Select a contractor first to choose matching work packages.
            </p>
          ) : workPackagesQuery.isPending ? (
            <p className="text-[12px] text-graphite-600">Loading contractor work packages...</p>
          ) : workPackagesQuery.isError ? (
            <p className="text-[12px] text-hazard-crimson-700">
              Unable to load work packages. You can create the milestone and link packages later.
            </p>
          ) : contractorWorkPackages.length === 0 ? (
            <p className="text-[12px] text-graphite-600">
              No active work packages found for this contractor.
            </p>
          ) : (
            <ul className="mt-1 max-h-44 space-y-1.5 overflow-y-auto pr-1">
              {contractorWorkPackages.map((wp) => {
                const checked = selectedWpIds.includes(wp.id)
                const st = workPackageStatusVisual(wp.status)
                return (
                  <li key={wp.id}>
                    <label className="flex cursor-pointer items-center justify-between gap-2 rounded-control border border-line-200 bg-drafting-0 px-2.5 py-2 text-[12.5px] hover:bg-survey-50">
                      <span className="flex min-w-0 items-center gap-2">
                        <Input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleWorkPackage(wp.id)}
                        />
                        <span className="truncate font-medium text-graphite-900">{wp.title}</span>
                      </span>
                      <span className="shrink-0 text-[11.5px] text-graphite-600">{st.label}</span>
                    </label>
                  </li>
                )
              })}
            </ul>
          )}
        </fieldset>

        <div className="flex flex-wrap justify-end gap-2 border-t border-line-200 pt-4">
          <Button
            type="button"
            variant="secondary"
            disabled={createMutation.isPending}
            onClick={handleDismiss}
          >
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={createMutation.isPending}>
            {createMutation.isPending ? 'Creating...' : 'Create Milestone'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
