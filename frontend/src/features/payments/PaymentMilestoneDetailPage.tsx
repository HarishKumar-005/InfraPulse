import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Dialog, Input, Select, Textarea } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { useToast } from '../../components/ui/ToastProvider'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import {
  financeApproverQueueKey,
  projectPaymentMilestoneDetailKey,
  projectPaymentMilestonesKey,
} from '../../services/queryKeys'
import type {
  MilestoneEvidenceItemRead,
  PaymentMilestoneDetailResponse,
} from '../../types/paymentMilestone'
import type { GeofenceStatus } from '../../types/workPackage'
import {
  auditStatusLabel,
  formatAppDateTime,
  formatExplicitUtc,
  formatGeofencePlainLabel,
  humanInspectionDecisionLabel,
  roleLabelOrSystem,
} from '../coordination/statusHelpers'
import { MilestoneEvidenceModal } from './MilestoneEvidenceModal'
import {
  buildEligibilityChecklist,
  formatBytes,
  formatInrAmount,
  generateIdempotencyKey,
  holdReasonLabel,
  normalizeInrAmountPayload,
  paymentEventLabel,
  validateOptionalInrAmountInput,
} from './paymentHelpers'
import { NonSettlementBanner, PaymentStatusBadge } from './PaymentStatusBadge'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

type DialogMode =
  | 'edit_terms'
  | 'link_wp'
  | 'contractual'
  | 'apply_hold'
  | 'clear_hold'
  | 'request_auth'
  | 'authorize'
  | 'cancel'
  | null

export function PaymentMilestoneDetailPage() {
  const { projectId = '', milestoneId = '' } = useParams<{
    projectId: string
    milestoneId: string
  }>()
  const isValidIds = UUID_PATTERN.test(projectId) && UUID_PATTERN.test(milestoneId)

  const queryClient = useQueryClient()
  const { user } = useAuth()
  const { pushToast } = useToast()

  const [activeDialog, setActiveDialog] = useState<DialogMode>(null)
  const [previewEvidence, setPreviewEvidence] = useState<MilestoneEvidenceItemRead | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Form states for dialogs
  const [reasonText, setReasonText] = useState('')
  const [notesText, setNotesText] = useState('')
  const [contractualMet, setContractualMet] = useState(true)
  const [geofenceAckChecked, setGeofenceAckChecked] = useState(false)
  const [editTitle, setEditTitle] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editAmount, setEditAmount] = useState('')
  const [editContractRef, setEditContractRef] = useState('')
  const [linkWpId, setLinkWpId] = useState('')
  const [dialogError, setDialogError] = useState<string | null>(null)

  // Stable Idempotency-Key per logical open action dialog (reused across accidental retries)
  const requestIdemKeyRef = useRef<string>('')
  const authorizeIdemKeyRef = useRef<string>('')

  const actionDialogRef = useRef<HTMLDialogElement>(null)
  const dialogHeadingId = useId()

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidIds,
  })

  const permissions = useMemo(
    () => new Set(projectQuery.data?.my_permissions ?? []),
    [projectQuery.data?.my_permissions],
  )
  const canReadPayments = permissions.has('payment:read')
  const canManagePayments = permissions.has('payment:manage')
  const canEvaluate = permissions.has('payment:evaluate')
  const canHold = permissions.has('payment:hold')
  const canRequestAuth = permissions.has('payment:request_auth')
  const canAuthorize = permissions.has('payment:authorize')
  const canCancel = permissions.has('payment:cancel')

  const detailQuery = useQuery({
    queryKey: projectPaymentMilestoneDetailKey(projectId, milestoneId),
    queryFn: () => paymentMilestoneApi.getDetail(projectId, milestoneId),
    enabled: isValidIds && projectQuery.isSuccess && canReadPayments,
  })

  const linkableWpsQuery = useQuery({
    queryKey: ['work-packages', projectId, 'PAYMENT_LINK'],
    queryFn: () => workPackageApi.listAllWorkPackages(projectId),
    enabled: isValidIds && activeDialog === 'link_wp' && canManagePayments,
  })

  useEffect(() => {
    const dialog = actionDialogRef.current
    if (!dialog) return
    if (activeDialog) {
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
  }, [activeDialog])

  function invalidatePaymentCaches() {
    void queryClient.invalidateQueries({ queryKey: projectPaymentMilestonesKey(projectId) })
    void queryClient.invalidateQueries({
      queryKey: projectPaymentMilestoneDetailKey(projectId, milestoneId),
    })
    void queryClient.invalidateQueries({ queryKey: financeApproverQueueKey() })
  }

  function handleMutationError(err: unknown, fallback: string, inDialog: boolean) {
    const msg = err instanceof ApiError ? err.message : fallback
    if (err instanceof ApiError && err.code === 'MILESTONE_PLACED_ON_HOLD') {
      invalidatePaymentCaches()
    }
    if (inDialog) {
      setDialogError(msg)
    } else {
      setActionError(msg)
    }
    pushToast({ tone: 'error', title: 'Action could not be completed', description: msg })
  }

  function openDialog(mode: Exclude<DialogMode, null>, detail: PaymentMilestoneDetailResponse) {
    setDialogError(null)
    setActionError(null)
    setReasonText('')
    setNotesText('')
    setGeofenceAckChecked(false)
    if (mode === 'edit_terms') {
      setEditTitle(detail.milestone.title)
      setEditDescription(detail.milestone.description ?? '')
      setEditAmount(detail.milestone.amount ?? '')
      setEditContractRef(detail.milestone.contract_reference ?? '')
    } else if (mode === 'contractual') {
      setContractualMet(true)
      setNotesText(detail.milestone.contractual_verification_notes ?? '')
    } else if (mode === 'request_auth') {
      requestIdemKeyRef.current = generateIdempotencyKey('req')
    } else if (mode === 'authorize') {
      authorizeIdemKeyRef.current = generateIdempotencyKey('auth')
    } else if (mode === 'link_wp') {
      setLinkWpId('')
    }
    setActiveDialog(mode)
  }

  function closeDialog() {
    if (isAnyMutationPending) return
    setActiveDialog(null)
    setDialogError(null)
  }

  const evaluateMutation = useMutation({
    mutationFn: () => paymentMilestoneApi.evaluate(projectId, milestoneId),
    onSuccess: (res) => {
      setActionError(null)
      invalidatePaymentCaches()
      pushToast({
        tone: res.eligible ? 'success' : 'warning',
        title: res.eligible ? 'Milestone is eligible' : 'Eligibility holds remain',
        description: res.eligible
          ? 'All deterministic eligibility rules passed.'
          : `${res.hold_reason_codes.length} hold condition(s) active.`,
      })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to evaluate eligibility.', false),
  })

  const updateTermsMutation = useMutation({
    mutationFn: (version: number) => {
      const normalizedAmount = normalizeInrAmountPayload(editAmount)
      return paymentMilestoneApi.update(projectId, milestoneId, {
        version,
        title: editTitle.trim(),
        description: editDescription.trim() || null,
        contract_reference: editContractRef.trim() || null,
        amount: normalizedAmount,
        currency_code: normalizedAmount ? 'INR' : null,
      })
    },
    onSuccess: () => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({ tone: 'success', title: 'Milestone updated' })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to update milestone.', true),
  })

  const contractualMutation = useMutation({
    mutationFn: () =>
      paymentMilestoneApi.verifyContractualConditions(projectId, milestoneId, {
        contractual_conditions_met: contractualMet,
        notes: notesText.trim() || null,
      }),
    onSuccess: () => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({
        tone: 'success',
        title: contractualMet
          ? 'Contractual verification recorded'
          : 'Contractual attestation cleared',
      })
    },
    onError: (err: unknown) =>
      handleMutationError(err, 'Unable to save contractual verification.', true),
  })

  const applyHoldMutation = useMutation({
    mutationFn: () =>
      paymentMilestoneApi.applyHold(projectId, milestoneId, { reason: reasonText.trim() }),
    onSuccess: () => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({
        tone: 'warning',
        title: 'Manual compliance hold applied',
        description: 'Milestone moved to Held status.',
      })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to apply manual hold.', true),
  })

  const clearHoldMutation = useMutation({
    mutationFn: () =>
      paymentMilestoneApi.clearHold(projectId, milestoneId, { reason: reasonText.trim() }),
    onSuccess: (updated) => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({
        tone: updated.status === 'ELIGIBLE' ? 'success' : 'info',
        title: 'Manual compliance hold cleared',
        description:
          updated.status === 'ELIGIBLE'
            ? 'All eligibility checks passed.'
            : 'Other eligibility requirements remain unmet; milestone stays Held.',
      })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to clear manual hold.', true),
  })

  const requestAuthMutation = useMutation({
    mutationFn: () =>
      paymentMilestoneApi.requestAuthorization(
        projectId,
        milestoneId,
        requestIdemKeyRef.current || generateIdempotencyKey('req'),
        { notes: notesText.trim() || null },
      ),
    onSuccess: (res) => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({
        tone: 'success',
        title:
          res.mutation_status === 'UNCHANGED'
            ? 'Authorization request already recorded'
            : 'Authorization requested',
        description: 'Finance Approver can now review evidence and decide.',
      })
    },
    onError: (err: unknown) =>
      handleMutationError(err, 'Unable to request authorization.', true),
  })

  const authorizeMutation = useMutation({
    mutationFn: (hasGeofenceWarnings: boolean) =>
      paymentMilestoneApi.authorize(
        projectId,
        milestoneId,
        authorizeIdemKeyRef.current || generateIdempotencyKey('auth'),
        {
          notes: notesText.trim() || null,
          geofence_warning_acknowledged: hasGeofenceWarnings ? geofenceAckChecked : false,
        },
      ),
    onSuccess: (res) => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({
        tone: 'success',
        title: 'AUTHORIZED — Not Settled',
        description:
          res.mutation_status === 'UNCHANGED'
            ? 'This authorization was already recorded.'
            : 'Internal authorization saved. No funds have been transferred.',
      })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to authorize milestone.', true),
  })

  const cancelMutation = useMutation({
    mutationFn: () =>
      paymentMilestoneApi.cancel(projectId, milestoneId, { reason: reasonText.trim() }),
    onSuccess: () => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({
        tone: 'info',
        title: 'Milestone cancelled',
        description: 'Active work package bindings were released and history preserved.',
      })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to cancel milestone.', true),
  })

  const linkWpMutation = useMutation({
    mutationFn: () =>
      paymentMilestoneApi.linkWorkPackage(projectId, milestoneId, {
        work_package_id: linkWpId,
        is_mandatory: true,
      }),
    onSuccess: () => {
      invalidatePaymentCaches()
      setActiveDialog(null)
      pushToast({ tone: 'success', title: 'Work package linked' })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to link work package.', true),
  })

  const unlinkWpMutation = useMutation({
    mutationFn: (workPackageId: string) =>
      paymentMilestoneApi.unlinkWorkPackage(projectId, milestoneId, workPackageId),
    onSuccess: () => {
      invalidatePaymentCaches()
      pushToast({
        tone: 'info',
        title: 'Work package unlinked',
        description: 'Historical association preserved as inactive.',
      })
    },
    onError: (err: unknown) => handleMutationError(err, 'Unable to unlink work package.', false),
  })

  const isAnyMutationPending =
    updateTermsMutation.isPending ||
    linkWpMutation.isPending ||
    unlinkWpMutation.isPending ||
    contractualMutation.isPending ||
    applyHoldMutation.isPending ||
    clearHoldMutation.isPending ||
    requestAuthMutation.isPending ||
    authorizeMutation.isPending ||
    cancelMutation.isPending

  if (!isValidIds) {
    return (
      <section aria-labelledby="pm-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700 bg-hazard-crimson-100 p-6">
          <h1 id="pm-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Milestone Identifier Required
          </h1>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  if (projectQuery.isPending) {
    return (
      <section aria-label="Loading payment milestone" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project context...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError) {
    const statusCode = projectQuery.error instanceof ApiError ? projectQuery.error.status : 0
    return (
      <section aria-labelledby="pm-project-error" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403 ? 'HTTP 403 · Forbidden' : 'Unavailable'}
          </p>
          <h1 id="pm-project-error" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Access Denied' : 'Project Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {projectQuery.error instanceof ApiError
              ? projectQuery.error.message
              : 'Unable to load project.'}
          </p>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Alert>
      </section>
    )
  }

  const project = projectQuery.data

  if (!canReadPayments) {
    return (
      <section aria-labelledby="pm-denied-heading" className="atlas-page flex flex-col gap-5">
        <ProjectSubNav project={project} subtitle="Payment Milestone" />
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            HTTP 403 · Restricted Access
          </p>
          <h1 id="pm-denied-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            Payment Milestone Access Denied
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            Your project role does not permit viewing payment milestones or authorization details.
          </p>
          <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary mt-4">
            Return to project overview
          </Link>
        </Alert>
      </section>
    )
  }

  if (detailQuery.isPending) {
    return (
      <section aria-label="Loading milestone details" className="atlas-page flex flex-col gap-5">
        <ProjectSubNav project={project} activeSection="payments" subtitle="Payment Milestone" />
        <div role="status">
          <span className="visually-hidden">Loading milestone details...</span>
          <CardListSkeleton cards={4} />
        </div>
      </section>
    )
  }

  if (detailQuery.isError) {
    const err = detailQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="pm-detail-error" className="atlas-page flex flex-col gap-5">
        <ProjectSubNav project={project} activeSection="payments" subtitle="Payment Milestone" />
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Error Loading Milestone'}
          </p>
          <h1 id="pm-detail-error" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403
              ? 'Milestone Access Denied'
              : statusCode === 404
                ? 'Milestone Not Found'
                : 'Unable to Load Milestone'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to retrieve milestone details.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link
              to={`/projects/${project.id}/payments`}
              className="ui-button ui-button--secondary"
            >
              Back to Payments
            </Link>
            <Button type="button" variant="secondary" onClick={() => void detailQuery.refetch()}>
              Retry
            </Button>
          </div>
        </Alert>
      </section>
    )
  }

  const detail = detailQuery.data
  const ms = detail.milestone
  const isArchived = project.status === 'ARCHIVED'
  const isTerminal = ms.status === 'AUTHORIZED' || ms.status === 'CANCELLED'
  const isLocked = isTerminal || ms.status === 'AUTHORIZATION_REQUESTED'
  const hasGeofenceWarnings = detail.geofence_advisory_summary.has_geofence_advisory_warning
  const isOwningContractor =
    project.my_contractor_id !== null && project.my_contractor_id === ms.contractor_id
  const wpTitleById = new Map(detail.work_packages.map((w) => [w.work_package_id, w.title]))
  const checklist = buildEligibilityChecklist(
    ms,
    project.status,
    ms.active_work_package_count > 0,
  )

  const canShowEditTerms = canManagePayments && !isArchived && !isLocked
  const canShowContractual = canManagePayments && !isArchived && !isLocked
  const canShowEvaluate = canEvaluate && !isArchived && !isTerminal
  const canShowApplyHold = canHold && !isArchived && !isTerminal && !ms.manual_hold_active
  const canShowClearHold = canHold && !isArchived && !isTerminal && ms.manual_hold_active
  const canShowRequestAuth =
    canRequestAuth && isOwningContractor && !isArchived && ms.status === 'ELIGIBLE'
  const canShowAuthorize =
    canAuthorize &&
    !isArchived &&
    ms.status === 'AUTHORIZATION_REQUESTED' &&
    ms.requested_by !== user?.id
  const canShowCancel = canCancel && !isArchived && !isTerminal

  const holdEvents = detail.events.filter(
    (e) =>
      e.event_type === 'PAYMENT_MANUAL_HOLD_APPLIED' ||
      e.event_type === 'PAYMENT_MANUAL_HOLD_CLEARED',
  )

  function handleDialogSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setDialogError(null)
    if (!activeDialog) return

    if (activeDialog === 'edit_terms') {
      if (!editTitle.trim()) {
        setDialogError('Milestone title is required.')
        return
      }
      const amtErr = validateOptionalInrAmountInput(editAmount)
      if (amtErr) {
        setDialogError(amtErr)
        return
      }
      updateTermsMutation.mutate(ms.version)
      return
    }
    if (activeDialog === 'link_wp') {
      if (!linkWpId) {
        setDialogError('Select a work package belonging to this contractor.')
        return
      }
      linkWpMutation.mutate()
      return
    }
    if (activeDialog === 'contractual') {
      contractualMutation.mutate()
      return
    }
    if (activeDialog === 'apply_hold') {
      if (!reasonText.trim()) {
        setDialogError('Provide a non-blank reason for applying the manual compliance hold.')
        return
      }
      applyHoldMutation.mutate()
      return
    }
    if (activeDialog === 'clear_hold') {
      if (!reasonText.trim()) {
        setDialogError('Provide a non-blank reason for clearing the manual compliance hold.')
        return
      }
      clearHoldMutation.mutate()
      return
    }
    if (activeDialog === 'cancel') {
      if (!reasonText.trim()) {
        setDialogError('Provide a non-blank reason for cancelling this milestone.')
        return
      }
      cancelMutation.mutate()
      return
    }
    if (activeDialog === 'request_auth') {
      requestAuthMutation.mutate()
      return
    }
    if (activeDialog === 'authorize') {
      if (hasGeofenceWarnings && !geofenceAckChecked) {
        setDialogError(
          'Explicitly acknowledge the advisory geofence warning(s) before authorizing.',
        )
        return
      }
      authorizeMutation.mutate(hasGeofenceWarnings)
    }
  }

  return (
    <section aria-labelledby="pm-detail-heading" className="atlas-page flex flex-1 flex-col gap-5">
      <ProjectSubNav project={project} activeSection="payments" subtitle={ms.milestone_code} />

      {/* A. Canonical milestone header */}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="tabular-nums-mono rounded-control border border-line-300 bg-survey-50 px-2 py-0.5 text-[12px] font-semibold text-graphite-800">
              {ms.milestone_code}
            </span>
            <PaymentStatusBadge status={ms.status} />
            {detail.eligibility_stale && (
              <Badge className="border border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
                Prerequisites changed — re-evaluate
              </Badge>
            )}
          </div>
          <h1 id="pm-detail-heading" className="text-graphite-900">
            {ms.title}
          </h1>
          {ms.description && (
            <p className="max-w-3xl text-[13.5px] leading-[21px] text-graphite-700">
              {ms.description}
            </p>
          )}
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-graphite-700">
            <span>
              Contractor: <strong className="text-graphite-900">{detail.contractor.name}</strong>
            </span>
            <span>
              Amount:{' '}
              <strong className="tabular-nums-mono text-graphite-900">
                {formatInrAmount(ms.amount, ms.currency_code)}
              </strong>
            </span>
            {ms.contract_reference && (
              <span>
                Contract ref:{' '}
                <strong className="tabular-nums-mono text-graphite-900">
                  {ms.contract_reference}
                </strong>
              </span>
            )}
          </div>
          <p className="text-[12px] text-graphite-600">
            Created {formatAppDateTime(ms.created_at)} · Updated {formatAppDateTime(ms.updated_at)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/projects/${project.id}/payments`}
            className="ui-button ui-button--secondary"
          >
            Back to register
          </Link>
          {canShowEditTerms && (
            <Button type="button" variant="secondary" onClick={() => openDialog('edit_terms', detail)}>
              Edit terms
            </Button>
          )}
          {canShowEvaluate && (
            <Button
              type="button"
              variant="secondary"
              disabled={evaluateMutation.isPending}
              onClick={() => evaluateMutation.mutate()}
            >
              <Icon name="refresh" size={14} />
              <span>{evaluateMutation.isPending ? 'Evaluating...' : 'Re-evaluate Eligibility'}</span>
            </Button>
          )}
          {canShowRequestAuth && (
            <Button type="button" variant="primary" onClick={() => openDialog('request_auth', detail)}>
              Request Authorization
            </Button>
          )}
          {canShowAuthorize && (
            <Button type="button" variant="primary" onClick={() => openDialog('authorize', detail)}>
              Authorize Milestone
            </Button>
          )}
          {canShowCancel && (
            <Button
              type="button"
              variant="danger-outline"
              onClick={() => openDialog('cancel', detail)}
            >
              Cancel Milestone
            </Button>
          )}
        </div>
      </header>

      <NonSettlementBanner compact />

      {ms.status === 'AUTHORIZED' && (
        <Alert
          role="status"
          className="border border-approval-pine-700 bg-approval-pine-100 px-4 py-3 text-[13px] text-approval-pine-700"
        >
          <p className="font-semibold">AUTHORIZED — Not Settled</p>
          <p className="mt-0.5 text-graphite-800">
            Internal authorization was recorded{' '}
            {ms.authorized_at ? `on ${formatAppDateTime(ms.authorized_at)}` : ''}. This does not
            indicate that bank transfer, escrow release, or settlement has occurred.
          </p>
        </Alert>
      )}

      {actionError && (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-4 py-3 text-[13px] text-hazard-crimson-700"
        >
          {actionError}
        </Alert>
      )}

      {/* B. Eligibility and hold checklist */}
      <Card className="border border-line-300 bg-drafting-0 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-3">
          <div>
            <h2 className="text-graphite-900">Eligibility &amp; Hold Checklist</h2>
            <p className="text-[12.5px] text-graphite-600">
              Deterministic rules evaluated on the server. AI findings are never used to approve or
              hold payments.
            </p>
          </div>
          <span className="text-[12px] font-semibold text-graphite-700">
            {ms.hold_reason_codes.length === 0
              ? 'All checks satisfied'
              : `${ms.hold_reason_codes.length} active hold${ms.hold_reason_codes.length === 1 ? '' : 's'}`}
          </span>
        </div>

        <ul className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {checklist.map((item) => (
            <li
              key={item.id}
              className={`rounded-control border p-3 ${
                item.passed
                  ? 'border-approval-pine-700/40 bg-approval-pine-100/40'
                  : 'border-fault-rust-700/50 bg-fault-rust-100/50'
              }`}
            >
              <div className="flex items-center gap-2 text-[13px] font-semibold text-graphite-900">
                <Icon
                  name={item.passed ? 'checkCircle' : 'alertTriangle'}
                  size={15}
                  className={item.passed ? 'text-approval-pine-700' : 'text-fault-rust-700'}
                />
                <span>{item.label}</span>
              </div>
              <p className="mt-1 text-[12px] leading-[17px] text-graphite-700">{item.detail}</p>
            </li>
          ))}
        </ul>

        {ms.hold_details.length > 0 && (
          <div className="mt-4 rounded-control border border-fault-rust-700/50 bg-fault-rust-100/40 p-3">
            <h3 className="text-[13px] font-semibold text-graphite-900">
              Specific blockers requiring attention
            </h3>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[12.5px] text-graphite-800">
              {ms.hold_details.map((d, idx) => {
                const wpLabel = d.work_package_id ? wpTitleById.get(d.work_package_id) : null
                return (
                  <li key={`${d.code}-${d.work_package_id ?? 'none'}-${idx}`}>
                    <strong className="font-semibold">{holdReasonLabel(d.code)}:</strong>{' '}
                    {d.message}
                    {wpLabel ? ` (${wpLabel})` : ''}
                  </li>
                )
              })}
            </ul>
          </div>
        )}
      </Card>

      {/* Advisory Geofence Summary */}
      {hasGeofenceWarnings && (
        <Alert
          role="status"
          className="border border-fault-rust-700 bg-fault-rust-100/60 px-4 py-3 text-[13px] text-graphite-900"
        >
          <p className="font-semibold text-fault-rust-700">
            Advisory geofence warning{detail.geofence_advisory_summary.warning_count === 1 ? '' : 's'} ({detail.geofence_advisory_summary.warning_count})
          </p>
          <p className="mt-0.5 text-graphite-800">
            Browser GPS telemetry is advisory only and does not automatically block eligibility.
            Finance Approver must explicitly acknowledge these warnings before authorizing.
          </p>
          <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[12px] text-graphite-800">
            {detail.geofence_advisory_summary.warnings.map((w) => (
              <li key={`${w.evidence_id}-${w.geofence_status}`}>
                {w.requirement_code}: {formatGeofencePlainLabel(w.geofence_status as GeofenceStatus)}
                {w.reason ? ` — ${w.reason}` : ''}
              </li>
            ))}
          </ul>
          {ms.geofence_warning_acknowledged && (
            <p className="mt-2 text-[12px] font-semibold text-approval-pine-700">
              Acknowledged by authorized reviewer{' '}
              {ms.geofence_warning_acknowledged_at
                ? `on ${formatAppDateTime(ms.geofence_warning_acknowledged_at)}`
                : ''}
              .
            </p>
          )}
        </Alert>
      )}

      {/* E & F. Contractual Verification + Manual Compliance Hold */}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card className="border border-line-300 bg-drafting-0 p-5">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-200 pb-3">
            <div>
              <h2 className="text-graphite-900">Contractual Verification</h2>
              <p className="text-[12.5px] text-graphite-600">
                Explicit Project Administrator attestation of off-platform contract terms.
              </p>
            </div>
            {canShowContractual && (
              <Button
                type="button"
                variant="secondary"
                size="compact"
                onClick={() => openDialog('contractual', detail)}
              >
                {ms.contractual_conditions_met ? 'Update attestation' : 'Record verification'}
              </Button>
            )}
          </div>
          <div className="mt-3 space-y-1.5 text-[13px] text-graphite-800">
            <p>
              Status:{' '}
              <strong className="font-semibold">
                {ms.contractual_conditions_met ? 'Verified' : 'Not yet verified'}
              </strong>
            </p>
            {ms.contractual_verified_at && (
              <p className="text-[12.5px] text-graphite-600">
                Recorded {formatAppDateTime(ms.contractual_verified_at)}
              </p>
            )}
            {ms.contractual_verification_notes && (
              <p className="rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12.5px] text-graphite-800">
                {ms.contractual_verification_notes}
              </p>
            )}
          </div>
        </Card>

        <Card className="border border-line-300 bg-drafting-0 p-5">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-200 pb-3">
            <div>
              <h2 className="text-graphite-900">Manual Compliance Hold</h2>
              <p className="text-[12.5px] text-graphite-600">
                Clearing a hold re-evaluates all rules and does not automatically grant eligibility.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {canShowApplyHold && (
                <Button
                  type="button"
                  variant="danger-outline"
                  size="compact"
                  onClick={() => openDialog('apply_hold', detail)}
                >
                  Apply Hold
                </Button>
              )}
              {canShowClearHold && (
                <Button
                  type="button"
                  variant="secondary"
                  size="compact"
                  onClick={() => openDialog('clear_hold', detail)}
                >
                  Clear Hold
                </Button>
              )}
            </div>
          </div>

          <div className="mt-3 space-y-2 text-[13px]">
            {ms.manual_hold_active ? (
              <div className="rounded-control border border-fault-rust-700 bg-fault-rust-100/50 p-3">
                <p className="font-semibold text-fault-rust-700">Active compliance hold</p>
                <p className="mt-1 text-graphite-900">{ms.manual_hold_reason}</p>
                {ms.manual_hold_at && (
                  <p className="mt-1 text-[12px] text-graphite-700">
                    Applied {formatAppDateTime(ms.manual_hold_at)}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-graphite-700">No active manual compliance hold.</p>
            )}

            {holdEvents.length > 0 && (
              <div className="pt-1">
                <p className="text-[12px] font-semibold text-graphite-700">Hold history</p>
                <ul className="mt-1 space-y-1 text-[12px] text-graphite-700">
                  {holdEvents.map((ev) => (
                    <li key={ev.id} className="rounded-control bg-survey-50 px-2.5 py-1.5">
                      <span className="font-semibold text-graphite-900">
                        {paymentEventLabel(ev.event_type)}
                      </span>{' '}
                      by {ev.actor_display_name ?? roleLabelOrSystem(ev.actor_role_code)} ·{' '}
                      {formatAppDateTime(ev.occurred_at)}
                      {ev.notes ? ` — “${ev.notes}”` : ''}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Card>
      </div>

      {/* C & D. Linked Work Packages + Frozen Evidence */}
      <Card className="border border-line-300 bg-drafting-0 p-5">
        <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-200 pb-3">
          <div>
            <h2 className="text-graphite-900">
              Linked Work Packages ({detail.work_packages.filter((w) => w.is_active).length} active)
            </h2>
            <p className="text-[12.5px] text-graphite-600">
              Human inspection sign-off and frozen evidence snapshots scoped strictly to this
              milestone.
            </p>
          </div>
          {canShowEditTerms && (
            <Button
              type="button"
              variant="secondary"
              size="compact"
              onClick={() => openDialog('link_wp', detail)}
            >
              Link Work Package
            </Button>
          )}
        </div>

        {detail.work_packages.length === 0 ? (
          <p className="mt-4 text-[13px] text-graphite-600">
            No work packages have been linked to this milestone yet.
          </p>
        ) : (
          <ul className="mt-4 space-y-4">
            {detail.work_packages.map((wp) => (
              <li
                key={wp.binding_id}
                className="rounded-control border border-line-200 bg-survey-50/40 p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/projects/${project.id}/work-packages/${wp.work_package_id}`}
                        className="text-[15px] font-semibold text-survey-blue-700 hover:underline"
                      >
                        {wp.title}
                      </Link>
                      <Badge className="border border-line-300 bg-drafting-0 text-graphite-700">
                        {auditStatusLabel(wp.status)}
                      </Badge>
                      <Badge className="border border-line-200 bg-paper-100 text-graphite-700">
                        {wp.is_active ? 'Mandatory · Active' : 'Historical (Released)'}
                      </Badge>
                    </div>
                    <p className="text-[12.5px] text-graphite-700">
                      Activity: {wp.activity_type_code.replaceAll('_', ' ')}
                    </p>
                  </div>
                  {canShowEditTerms && wp.is_active && (
                    <Button
                      type="button"
                      variant="danger-outline"
                      size="compact"
                      disabled={unlinkWpMutation.isPending}
                      onClick={() => unlinkWpMutation.mutate(wp.work_package_id)}
                    >
                      Unlink
                    </Button>
                  )}
                </div>

                {/* Human QA Decision */}
                <div className="mt-3 rounded-control border border-line-200 bg-drafting-0 px-3 py-2 text-[12.5px]">
                  {wp.human_decision ? (
                    <div className="space-y-0.5">
                      <p className="font-semibold text-graphite-900">
                        Quality Inspector decision:{' '}
                        {humanInspectionDecisionLabel(wp.human_decision.decision)}
                      </p>
                      <p className="text-graphite-700">
                        Reviewer: {wp.human_decision.inspector_display_name ?? 'Quality Inspector'}{' '}
                        · {formatAppDateTime(wp.human_decision.decided_at)}
                      </p>
                      {wp.human_decision.comments && (
                        <p className="text-graphite-600">{wp.human_decision.comments}</p>
                      )}
                    </div>
                  ) : (
                    <p className="text-graphite-600">No Quality Inspector decision recorded yet.</p>
                  )}
                </div>

                {wp.hold_issues.length > 0 && (
                  <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[12px] text-fault-rust-700">
                    {wp.hold_issues.map((issue, idx) => (
                      <li key={`${issue.code}-${idx}`}>{issue.message}</li>
                    ))}
                  </ul>
                )}

                {/* Frozen Evidence */}
                <div className="mt-3">
                  <p className="text-[12px] font-semibold text-graphite-800">
                    Frozen evidence snapshots ({wp.evidence_items.length})
                  </p>
                  {wp.evidence_items.length === 0 ? (
                    <p className="mt-1 text-[12px] text-graphite-600">
                      No submitted frozen evidence items available.
                    </p>
                  ) : (
                    <ul className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {wp.evidence_items.map((ev) => (
                        <li
                          key={ev.evidence_id}
                          className="flex items-center justify-between gap-2 rounded-control border border-line-200 bg-drafting-0 px-3 py-2 text-[12px]"
                        >
                          <div className="min-w-0">
                            <p className="truncate font-semibold text-graphite-900">
                              {ev.requirement_label}
                            </p>
                            <p className="text-graphite-600">
                              #{ev.submission_number} · {formatBytes(ev.size_bytes)} ·{' '}
                              {ev.latest_geofence_status
                                ? formatGeofencePlainLabel(
                                    ev.latest_geofence_status as GeofenceStatus,
                                  )
                                : 'No GPS check'}
                            </p>
                          </div>
                          <Button
                            type="button"
                            variant="secondary"
                            size="compact"
                            onClick={() => setPreviewEvidence(ev)}
                          >
                            Preview
                          </Button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* J. Event History Timeline */}
      <Card className="border border-line-300 bg-drafting-0 p-5">
        <div className="border-b border-line-200 pb-3">
          <h2 className="text-graphite-900">Authorization &amp; Hold Timeline</h2>
          <p className="text-[12.5px] text-graphite-600">
            Append-only chronological record of milestone evaluations, holds, cancellations, and
            approvals.
          </p>
        </div>

        {detail.events.length === 0 ? (
          <p className="mt-3 text-[13px] text-graphite-600">No events recorded yet.</p>
        ) : (
          <ol className="mt-3 space-y-3">
            {detail.events.map((ev) => (
              <li
                key={ev.id}
                className="rounded-control border border-line-200 bg-survey-50/50 p-3 text-[13px]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-graphite-900">
                    {paymentEventLabel(ev.event_type)}
                  </span>
                  <span className="tabular-nums-mono text-[12px] text-graphite-600">
                    {formatAppDateTime(ev.occurred_at)}
                  </span>
                </div>
                <p className="mt-1 text-[12.5px] text-graphite-700">
                  {ev.actor_display_name ?? roleLabelOrSystem(ev.actor_role_code)} (
                  {roleLabelOrSystem(ev.actor_role_code)}) ·{' '}
                  {ev.previous_status ? `${auditStatusLabel(ev.previous_status)} → ` : ''}
                  {auditStatusLabel(ev.new_status)}
                </p>
                {ev.notes && <p className="mt-1 text-[12.5px] text-graphite-800">{ev.notes}</p>}
                {ev.geofence_warning_acknowledged && (
                  <p className="mt-1 text-[12px] font-semibold text-fault-rust-700">
                    Advisory geofence warnings explicitly acknowledged
                  </p>
                )}
                <TechnicalDetails label="Technical event details" className="mt-2">
                  <dl className="grid gap-1 sm:grid-cols-2">
                    <div>
                      <dt className="text-[11px] font-semibold text-graphite-600">UTC timestamp</dt>
                      <dd className="tabular-nums-mono text-[11px]">
                        {formatExplicitUtc(ev.occurred_at)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[11px] font-semibold text-graphite-600">
                        Amount snapshot
                      </dt>
                      <dd className="tabular-nums-mono text-[11px]">
                        {formatInrAmount(ev.amount_snapshot, ev.currency_code_snapshot)}
                      </dd>
                    </div>
                    {ev.idempotency_key && (
                      <div className="sm:col-span-2">
                        <dt className="text-[11px] font-semibold text-graphite-600">
                          Idempotency key
                        </dt>
                        <dd className="break-all tabular-nums-mono text-[11px]">
                          {ev.idempotency_key}
                        </dd>
                      </div>
                    )}
                    {ev.request_id && (
                      <div className="sm:col-span-2">
                        <dt className="text-[11px] font-semibold text-graphite-600">Request ID</dt>
                        <dd className="break-all tabular-nums-mono text-[11px]">{ev.request_id}</dd>
                      </div>
                    )}
                  </dl>
                </TechnicalDetails>
              </li>
            ))}
          </ol>
        )}
      </Card>

      {/* Progressive disclosure for milestone technical identifiers */}
      <TechnicalDetails label="Technical milestone details">
        <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <dt className="text-[11px] font-semibold text-graphite-600">Milestone ID</dt>
            <dd className="break-all tabular-nums-mono text-[11px]">{ms.id}</dd>
          </div>
          <div>
            <dt className="text-[11px] font-semibold text-graphite-600">Concurrency version</dt>
            <dd className="tabular-nums-mono text-[11px]">{ms.version}</dd>
          </div>
          <div>
            <dt className="text-[11px] font-semibold text-graphite-600">Last updated (UTC)</dt>
            <dd className="tabular-nums-mono text-[11px]">{formatExplicitUtc(ms.updated_at)}</dd>
          </div>
        </dl>
      </TechnicalDetails>

      {/* Action Modal Dialog */}
      <Dialog
        ref={actionDialogRef}
        size="md"
        aria-labelledby={dialogHeadingId}
        onCancel={(e) => {
          if (isAnyMutationPending) {
            e.preventDefault()
            return
          }
          setActiveDialog(null)
        }}
        className="w-full max-w-lg p-6"
      >
        <h2 id={dialogHeadingId} className="text-[18px] font-semibold text-graphite-900">
          {activeDialog === 'edit_terms' && 'Edit Milestone Terms'}
          {activeDialog === 'link_wp' && 'Link Mandatory Work Package'}
          {activeDialog === 'contractual' && 'Contractual Verification'}
          {activeDialog === 'apply_hold' && 'Apply Manual Compliance Hold'}
          {activeDialog === 'clear_hold' && 'Clear Manual Compliance Hold'}
          {activeDialog === 'request_auth' && 'Request Authorization'}
          {activeDialog === 'authorize' && 'Authorize Milestone (Not Settled)'}
          {activeDialog === 'cancel' && 'Cancel Payment Milestone'}
        </h2>

        {dialogError && (
          <Alert
            role="alert"
            className="mt-3 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
          >
            {dialogError}
          </Alert>
        )}

        <form onSubmit={handleDialogSubmit} noValidate className="mt-4 space-y-4">
          {activeDialog === 'edit_terms' && (
            <>
              <div>
                <label htmlFor="edit-pm-title" className="block text-[12px] font-semibold text-graphite-700">
                  Title
                </label>
                <Input
                  id="edit-pm-title"
                  autoFocus
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="mt-1 w-full"
                />
              </div>
              <div>
                <label htmlFor="edit-pm-amount" className="block text-[12px] font-semibold text-graphite-700">
                  Authoritative amount (INR, optional)
                </label>
                <Input
                  id="edit-pm-amount"
                  inputMode="decimal"
                  value={editAmount}
                  onChange={(e) => setEditAmount(e.target.value)}
                  placeholder="Leave blank if pending"
                  className="mt-1 w-full tabular-nums-mono"
                />
                <p className="mt-1 text-[11.5px] text-graphite-600">
                  Currency is fixed to INR (₹). Terms lock once authorization is requested.
                </p>
              </div>
              <div>
                <label htmlFor="edit-pm-ref" className="block text-[12px] font-semibold text-graphite-700">
                  Contract reference (optional)
                </label>
                <Input
                  id="edit-pm-ref"
                  value={editContractRef}
                  onChange={(e) => setEditContractRef(e.target.value)}
                  className="mt-1 w-full"
                />
              </div>
              <div>
                <label htmlFor="edit-pm-desc" className="block text-[12px] font-semibold text-graphite-700">
                  Description (optional)
                </label>
                <Textarea
                  id="edit-pm-desc"
                  rows={2}
                  value={editDescription}
                  onChange={(e) => setEditDescription(e.target.value)}
                  className="mt-1 w-full"
                />
              </div>
            </>
          )}

          {activeDialog === 'link_wp' && (
            <div>
              <label htmlFor="link-wp-select" className="block text-[12px] font-semibold text-graphite-700">
                Work package (mandatory)
              </label>
              <Select
                id="link-wp-select"
                autoFocus
                value={linkWpId}
                onChange={(e) => setLinkWpId(e.target.value)}
                className="mt-1 w-full"
              >
                <option value="">
                  {linkableWpsQuery.isPending ? 'Loading work packages...' : 'Select work package'}
                </option>
                {(linkableWpsQuery.data?.items ?? [])
                  .filter(
                    (item) =>
                      item.contractor_id === ms.contractor_id &&
                      item.status !== 'CANCELLED' &&
                      !detail.work_packages.some(
                        (bound) => bound.is_active && bound.work_package_id === item.id,
                      ),
                  )
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title} ({auditStatusLabel(item.status)})
                    </option>
                  ))}
              </Select>
              <p className="mt-1 text-[11.5px] text-graphite-600">
                All linked work packages are mandatory in Payment Phase 1 and must belong to{' '}
                {detail.contractor.name}.
              </p>
            </div>
          )}

          {activeDialog === 'contractual' && (
            <>
              <label className="flex items-start gap-2 text-[13px] text-graphite-900">
                <Input
                  type="checkbox"
                  checked={contractualMet}
                  onChange={(e) => setContractualMet(e.target.checked)}
                />
                <span>
                  I confirm that required off-platform contractual conditions for this milestone
                  have been verified.
                </span>
              </label>
              <div>
                <label htmlFor="contractual-notes" className="block text-[12px] font-semibold text-graphite-700">
                  Verification notes
                </label>
                <Textarea
                  id="contractual-notes"
                  rows={3}
                  value={notesText}
                  onChange={(e) => setNotesText(e.target.value)}
                  placeholder="e.g., PO terms and site compliance sheet verified."
                  className="mt-1 w-full"
                />
              </div>
            </>
          )}

          {(activeDialog === 'apply_hold' ||
            activeDialog === 'clear_hold' ||
            activeDialog === 'cancel') && (
            <>
              <p className="text-[13px] text-graphite-700">
                {activeDialog === 'apply_hold' &&
                  'Applying a hold moves the milestone to Held and blocks authorization until cleared.'}
                {activeDialog === 'clear_hold' &&
                  'Clearing this hold re-evaluates all eligibility rules. The milestone will remain Held if any other requirement fails.'}
                {activeDialog === 'cancel' &&
                  'Cancelling releases active work package bindings while preserving full audit history.'}
              </p>
              <div>
                <label htmlFor="reason-input" className="block text-[12px] font-semibold text-graphite-700">
                  Mandatory reason <span aria-hidden="true">*</span>
                </label>
                <Textarea
                  id="reason-input"
                  autoFocus
                  rows={3}
                  maxLength={1000}
                  value={reasonText}
                  onChange={(e) => setReasonText(e.target.value)}
                  className="mt-1 w-full"
                />
              </div>
            </>
          )}

          {activeDialog === 'request_auth' && (
            <>
              <p className="text-[13px] text-graphite-700">
                Submitting this request locks milestone terms and sends{' '}
                <strong className="tabular-nums-mono">
                  {formatInrAmount(ms.amount, ms.currency_code)}
                </strong>{' '}
                for Finance Approver review.
              </p>
              <div>
                <label htmlFor="req-notes" className="block text-[12px] font-semibold text-graphite-700">
                  Submission notes (optional)
                </label>
                <Textarea
                  id="req-notes"
                  rows={2}
                  value={notesText}
                  onChange={(e) => setNotesText(e.target.value)}
                  className="mt-1 w-full"
                />
              </div>
            </>
          )}

          {activeDialog === 'authorize' && (
            <>
              <Alert className="border border-survey-blue-700/40 bg-survey-blue-100/70 px-3 py-2.5 text-[12.5px] text-graphite-900">
                This records an <strong>internal authorization only</strong> for{' '}
                <strong className="tabular-nums-mono">
                  {formatInrAmount(ms.amount, ms.currency_code)}
                </strong>
                . It does <strong>not</strong> transfer money, release escrow, or settle payment.
              </Alert>

              {hasGeofenceWarnings && (
                <label className="flex items-start gap-2 rounded-control border border-fault-rust-700 bg-fault-rust-100/50 p-3 text-[12.5px] text-graphite-900">
                  <Input
                    type="checkbox"
                    checked={geofenceAckChecked}
                    onChange={(e) => setGeofenceAckChecked(e.target.checked)}
                  />
                  <span>
                    I explicitly acknowledge the{' '}
                    <strong>{detail.geofence_advisory_summary.warning_count}</strong> advisory
                    geofence warning(s) on the linked evidence snapshots and confirm authorization
                    proceeds based on human Quality Inspector acceptance.
                  </span>
                </label>
              )}

              <div>
                <label htmlFor="auth-notes" className="block text-[12px] font-semibold text-graphite-700">
                  Authorization notes (optional)
                </label>
                <Textarea
                  id="auth-notes"
                  rows={2}
                  value={notesText}
                  onChange={(e) => setNotesText(e.target.value)}
                  className="mt-1 w-full"
                />
              </div>
            </>
          )}

          <div className="flex flex-wrap justify-end gap-2 border-t border-line-200 pt-3">
            <Button
              type="button"
              variant="secondary"
              disabled={isAnyMutationPending}
              onClick={closeDialog}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant={
                activeDialog === 'cancel' || activeDialog === 'apply_hold'
                  ? 'danger'
                  : 'primary'
              }
              disabled={
                isAnyMutationPending ||
                (activeDialog === 'authorize' && hasGeofenceWarnings && !geofenceAckChecked)
              }
            >
              {isAnyMutationPending
                ? 'Submitting...'
                : activeDialog === 'edit_terms'
                  ? 'Save changes'
                  : activeDialog === 'link_wp'
                    ? 'Link package'
                    : activeDialog === 'contractual'
                    ? 'Save verification'
                    : activeDialog === 'apply_hold'
                      ? 'Confirm hold'
                      : activeDialog === 'clear_hold'
                        ? 'Confirm clear'
                        : activeDialog === 'request_auth'
                          ? 'Submit request'
                          : activeDialog === 'authorize'
                            ? 'Confirm authorization'
                            : 'Confirm cancel'}
            </Button>
          </div>
        </form>
      </Dialog>

      <MilestoneEvidenceModal
        projectId={project.id}
        milestoneId={ms.id}
        item={previewEvidence}
        onClose={() => setPreviewEvidence(null)}
      />
    </section>
  )
}
