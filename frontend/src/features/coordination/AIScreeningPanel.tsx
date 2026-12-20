import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId, useMemo, useState } from 'react'
import { Icon, type IconName } from '../../components/ui/Icon'
import { Alert, Badge, Button } from '../../components/ui/Primitives'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { RoleCode, WorkPackageStatus } from '../../types/domain'
import type {
  AIFindingRead,
  CriterionFindingRead,
  EvidenceItemRead,
  ExplanationRunStatus,
  InspectionCriterionSpecRead,
  ModelAttemptRecordRead,
  VerificationMethod,
  VisualAssessmentOutcome,
} from '../../types/workPackage'
import { formatAppDateTime, humanizeEnumToken, pluralize } from './statusHelpers'

export interface AIScreeningPanelProps {
  projectId: string
  isProjectActive: boolean
  myRoleCode: RoleCode
  evidence: EvidenceItemRead | null
  workPackageId?: string | null
  workPackageStatus?: WorkPackageStatus | null
  requirementCode?: string | null
  requirementLabel?: string | null
  /** Kept for backwards compatibility with callers; disabled view is always compact. */
  compactWhenDisabled?: boolean
}

export interface OutcomeDisplayMeta {
  label: string
  classes: string
  icon: IconName
}

const OUTCOME_DISPLAY_MAP: Record<VisualAssessmentOutcome, OutcomeDisplayMeta> = {
  VISIBLY_SATISFIED: {
    label: 'No visible issue detected',
    classes: 'border-[#2E6F4E]/45 bg-[#EDF6F0] text-[#22543B]',
    icon: 'checkCircle',
  },
  VISIBLE_ISSUE: {
    label: 'Potential issue detected',
    classes: 'border-hazard-crimson-700/50 bg-hazard-crimson-100 text-hazard-crimson-700',
    icon: 'alertTriangle',
  },
  INCONCLUSIVE: {
    label: 'Unable to assess',
    classes: 'border-[#9A6300]/45 bg-[#FFF6E5] text-[#7A4F00]',
    icon: 'clock',
  },
  INSUFFICIENT_EVIDENCE: {
    label: 'Evidence insufficient',
    classes: 'border-[#9A6300]/45 bg-[#FFF6E5] text-[#7A4F00]',
    icon: 'alertTriangle',
  },
  NOT_VISUALLY_VERIFIABLE: {
    label: 'Additional verification required',
    classes: 'border-line-300 bg-survey-50 text-graphite-700',
    icon: 'clipboardCheck',
  },
}

function formatExplanationRunBadge(status: ExplanationRunStatus | undefined): {
  label: string
  classes: string
  icon: IconName
} | null {
  switch (status) {
    case 'COMPLETED':
      return {
        label: 'Explanation completed',
        classes: 'border-[#2E6F4E]/45 bg-[#EDF6F0] text-[#22543B]',
        icon: 'checkCircle',
      }
    case 'PARTIAL':
      return {
        label: 'Explanation partially completed',
        classes: 'border-[#9A6300]/45 bg-[#FFF6E5] text-[#7A4F00]',
        icon: 'clock',
      }
    case 'UNAVAILABLE':
      return {
        label: 'Explanation unavailable',
        classes: 'border-[#9A6300]/45 bg-[#FFF6E5] text-[#7A4F00]',
        icon: 'alertTriangle',
      }
    case 'ALL_MODELS_UNAVAILABLE':
      return {
        label: 'All configured models temporarily unavailable',
        classes: 'border-hazard-crimson-700/50 bg-hazard-crimson-100 text-hazard-crimson-700',
        icon: 'alertTriangle',
      }
    case 'SKIPPED_NO_APPLICABLE_CRITERIA':
      return {
        label: 'Classification completed',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'checkCircle',
      }
    default:
      return null
  }
}

function isDecisionOnlyProvider(providerId: string | null | undefined): boolean {
  return providerId === 'google_gemini' || providerId === 'cloudflare_workers_ai'
}

function humanizeCriterionName(
  criterionId: string,
  spec: InspectionCriterionSpecRead | undefined,
  findingName?: string | null,
): string {
  if (spec?.name?.trim()) {
    return spec.name.trim()
  }
  if (findingName?.trim()) {
    return findingName.trim()
  }
  const parts = criterionId.split('.')
  const tail = parts[parts.length - 1] || criterionId
  return humanizeEnumToken(tail)
}

function humanizeRequiredEvidenceType(raw: string): string {
  switch (raw) {
    case 'DOCUMENT_CERTIFICATE':
      return 'Document or certificate'
    case 'FIELD_MEASUREMENT':
    case 'INSTRUMENT_READING':
      return 'Instrument reading'
    case 'SYSTEM_TELEMETRY':
      return 'Automatic system check'
    case 'PHOTOGRAPH':
      return 'Photograph'
    default:
      return humanizeEnumToken(raw)
  }
}

function formatProviderDisplay(
  providerId: string | null | undefined,
  modelName: string | null | undefined,
): string {
  if (!providerId && !modelName) {
    return 'Not configured'
  }
  const friendly =
    providerId === 'google_gemini'
      ? modelName?.includes('decision')
        ? 'Google Gemini Decision 2'
        : 'Google Gemini'
      : providerId === 'cloudflare_workers_ai'
        ? 'Cloudflare Workers AI'
        : providerId || 'AI Provider'
  return modelName ? `${friendly} (${modelName})` : friendly
}

function confidenceScaleNote(providerId: string | null | undefined): string {
  if (providerId === 'google_gemini') {
    return 'Provider choice probability (uncalibrated — not engineering accuracy)'
  }
  if (providerId === 'cloudflare_workers_ai') {
    return 'Provider normalized score (uncalibrated — not engineering accuracy)'
  }
  return 'Model-specific score (uncalibrated — not engineering accuracy)'
}

function verificationMethodLabel(method: VerificationMethod): string {
  switch (method) {
    case 'VISUAL':
      return 'Photograph check'
    case 'INSTRUMENT_OR_DOCUMENT':
      return 'Document or field reading'
    case 'DETERMINISTIC':
      return 'System verification'
  }
}

function summarizeCompletedFindings(findings: CriterionFindingRead[]): {
  label: string
  classes: string
  icon: IconName
} {
  if (findings.length === 0) {
    return {
      label: 'No visual findings returned',
      classes: 'border-line-300 bg-survey-50 text-graphite-700',
      icon: 'clock',
    }
  }
  const issueCount = findings.filter((f) => f.outcome === 'VISIBLE_ISSUE').length
  const inconclusiveCount = findings.filter(
    (f) => f.outcome === 'INCONCLUSIVE' || f.outcome === 'INSUFFICIENT_EVIDENCE',
  ).length
  const cleanCount = findings.filter((f) => f.outcome === 'VISIBLY_SATISFIED').length

  if (issueCount > 0) {
    return {
      label: `${pluralize(issueCount, 'potential issue')} detected`,
      classes: 'border-hazard-crimson-700/50 bg-hazard-crimson-100 text-hazard-crimson-700',
      icon: 'alertTriangle',
    }
  }
  if (inconclusiveCount > 0) {
    return {
      label: `${pluralize(inconclusiveCount, 'check')} unable to assess`,
      classes: 'border-[#9A6300]/45 bg-[#FFF6E5] text-[#7A4F00]',
      icon: 'clock',
    }
  }
  if (cleanCount > 0) {
    return {
      label: 'No visible issue detected',
      classes: 'border-[#2E6F4E]/45 bg-[#EDF6F0] text-[#22543B]',
      icon: 'checkCircle',
    }
  }
  return {
    label: 'Screening complete',
    classes: 'border-line-300 bg-survey-50 text-graphite-700',
    icon: 'checkCircle',
  }
}

function sanitizeTriggerError(error: unknown): {
  code: string
  message: string
  isDisabledError: boolean
} {
  if (error instanceof ApiError) {
    if (error.code === 'AI_INSPECTION_DISABLED') {
      return {
        code: error.code,
        message: 'AI screening unavailable for this project.',
        isDisabledError: true,
      }
    }
    if (error.status === 401 || error.status === 403) {
      return {
        code: error.code,
        message: 'You do not have permission to start AI screening for this photo.',
        isDisabledError: false,
      }
    }
    if (error.status === 409) {
      return {
        code: error.code,
        message: error.message || 'This photo could not be screened in its current state.',
        isDisabledError: false,
      }
    }
    if (error.status === 422) {
      return {
        code: error.code,
        message: 'This checklist item cannot be checked from photographs.',
        isDisabledError: false,
      }
    }
    if (error.status === 429) {
      return {
        code: error.code,
        message: 'AI screening is temporarily busy. Please try again shortly.',
        isDisabledError: false,
      }
    }
    if (error.status === 504) {
      return {
        code: error.code,
        message: 'AI screening timed out. Review the original photo directly or retry later.',
        isDisabledError: false,
      }
    }
    if (error.status === 0 || error.code === 'NETWORK_ERROR') {
      return {
        code: 'NETWORK_ERROR',
        message: 'Unable to reach the server for AI screening.',
        isDisabledError: false,
      }
    }
    return {
      code: error.code,
      message: error.message || 'AI screening could not be completed.',
      isDisabledError: false,
    }
  }
  return {
    code: 'AI_SCREENING_FAILED',
    message: 'Unable to start AI screening.',
    isDisabledError: false,
  }
}

export function AIScreeningPanel({
  projectId,
  isProjectActive,
  myRoleCode,
  evidence,
  workPackageId = null,
  workPackageStatus = null,
  requirementLabel,
}: AIScreeningPanelProps) {
  const aiHeadingId = useId()
  const additionalHeadingId = useId()
  const queryClient = useQueryClient()
  const evidenceId = evidence?.id ?? null

  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null)
  const [triggerNotice, setTriggerNotice] = useState<string | null>(null)
  const [triggerError, setTriggerError] = useState<{
    code: string
    message: string
    isDisabledError: boolean
  } | null>(null)

  const isTerminalPackage =
    workPackageStatus === 'ACCEPTED' || workPackageStatus === 'CANCELLED'
  const canTriggerScreening =
    isProjectActive &&
    !isTerminalPackage &&
    (myRoleCode === 'QUALITY_INSPECTOR' || myRoleCode === 'PROJECT_ADMINISTRATOR')

  const historyQuery = useQuery({
    queryKey: ['evidence-ai-screening', projectId, evidenceId],
    queryFn: () => workPackageApi.getEvidenceAIScreeningHistory(projectId, evidenceId ?? ''),
    enabled: Boolean(projectId && evidenceId),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.latest_finding?.status === 'PENDING' ? 2500 : false,
  })

  const triggerMutation = useMutation({
    mutationFn: ({
      targetEvidenceId,
      skipIfAlreadyCompleted,
    }: {
      targetEvidenceId: string
      skipIfAlreadyCompleted: boolean
    }) =>
      workPackageApi.triggerEvidenceAIScreening(
        projectId,
        targetEvidenceId,
        skipIfAlreadyCompleted ? { skip_if_already_completed: true } : undefined,
      ),
    onMutate: () => {
      setTriggerError(null)
      setTriggerNotice(null)
    },
    onSuccess: (response) => {
      setSelectedFindingId(response.finding.id)
      if (response.execution_reused) {
        setTriggerNotice(
          response.finding.status === 'PENDING'
            ? 'Screening is already in progress for this photo.'
            : 'Showing the existing completed screening result.',
        )
      }
      void queryClient.invalidateQueries({
        queryKey: ['evidence-ai-screening', projectId, response.evidence_id],
      })
      void queryClient.invalidateQueries({
        queryKey: ['work-package-ai-screening', projectId, workPackageId ?? response.work_package_id],
      })
      void queryClient.invalidateQueries({
        queryKey: ['project-audit-events', projectId],
      })
    },
    onError: (err: unknown) => {
      setTriggerNotice(null)
      setTriggerError(sanitizeTriggerError(err))
      if (evidenceId) {
        void queryClient.invalidateQueries({
          queryKey: ['evidence-ai-screening', projectId, evidenceId],
        })
        if (workPackageId) {
          void queryClient.invalidateQueries({
            queryKey: ['work-package-ai-screening', projectId, workPackageId],
          })
        }
        void queryClient.invalidateQueries({
          queryKey: ['project-audit-events', projectId],
        })
      }
    },
  })

  const historyData = historyQuery.data ?? null
  const findings: AIFindingRead[] = useMemo(
    () => historyData?.findings ?? [],
    [historyData?.findings],
  )
  const latestFinding: AIFindingRead | null = historyData?.latest_finding ?? null
  const activeFinding: AIFindingRead | null = useMemo(() => {
    if (findings.length === 0) return null
    if (selectedFindingId) {
      const matched = findings.find((item) => item.id === selectedFindingId)
      if (matched) return matched
    }
    return latestFinding ?? findings[findings.length - 1] ?? null
  }, [findings, selectedFindingId, latestFinding])

  const specsById = useMemo(() => {
    const map = new Map<string, InspectionCriterionSpecRead>()
    for (const spec of historyData?.criteria_specs ?? []) {
      map.set(spec.criterion_id, spec)
    }
    return map
  }, [historyData?.criteria_specs])

  const nonVisualSpecs = useMemo(
    () =>
      (historyData?.criteria_specs ?? []).filter(
        (spec) => spec.verification_method !== 'VISUAL',
      ),
    [historyData?.criteria_specs],
  )

  const visualSpecs = useMemo(
    () =>
      (historyData?.criteria_specs ?? []).filter(
        (spec) => spec.verification_method === 'VISUAL',
      ),
    [historyData?.criteria_specs],
  )

  const isServerDisabled =
    historyData?.ai_inspection_enabled === false || Boolean(triggerError?.isDisabledError)
  const isCatalogUnsupported = historyData?.criterion_catalog_supported === false
  const isLatestPending = latestFinding?.status === 'PENDING'
  const isViewingFailedLatest =
    activeFinding?.status === 'FAILED' && latestFinding?.id === activeFinding.id
  const isCompletedLatest = latestFinding?.status === 'COMPLETED'
  const hasNoVisualChecks =
    Boolean(historyData?.criterion_catalog_supported) &&
    visualSpecs.length === 0 &&
    nonVisualSpecs.length > 0

  const canPressActionButton =
    Boolean(evidenceId) &&
    canTriggerScreening &&
    !triggerMutation.isPending &&
    !isServerDisabled &&
    !isCatalogUnsupported &&
    !isLatestPending &&
    !hasNoVisualChecks

  // Compact top-level screening status (neutral grey for pending/disabled/unavailable)
  const statusSummary = useMemo((): {
    label: string
    classes: string
    icon: IconName
    note?: string
  } => {
    if (!evidenceId) {
      return {
        label: 'No photo selected',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'clock',
      }
    }
    if (historyQuery.isPending) {
      return {
        label: 'Checking screening status…',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'clock',
      }
    }
    if (historyQuery.isError) {
      return {
        label: 'Screening status unavailable',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'alertTriangle',
      }
    }
    if (isServerDisabled) {
      return {
        label: 'AI screening unavailable for this project',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'eyeOff',
        note: 'Continue reviewing the original photograph directly.',
      }
    }
    if (isCatalogUnsupported || hasNoVisualChecks) {
      return {
        label: 'No automated photo checks for this item',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'clipboardCheck',
        note: 'Verify this requirement manually.',
      }
    }
    if (activeFinding?.status === 'PENDING' || triggerMutation.isPending) {
      return {
        label: 'Screening in progress',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
        icon: 'clock',
        note: 'Results update automatically when ready. Incomplete runs are never treated as clear.',
      }
    }
    if (activeFinding?.status === 'FAILED') {
      return {
        label: 'Screening incomplete',
        classes: 'border-hazard-crimson-700/50 bg-hazard-crimson-100 text-hazard-crimson-700',
        icon: 'alertTriangle',
        note:
          activeFinding.error_message ??
          'Automated screening did not complete. The original photo remains ready for manual review.',
      }
    }
    if (activeFinding?.status === 'COMPLETED') {
      const summary = summarizeCompletedFindings(activeFinding.criterion_findings)
      return {
        label: summary.label,
        classes: summary.classes,
        icon: summary.icon,
      }
    }
    return {
      label: 'Awaiting screening',
      classes: 'border-line-300 bg-survey-50 text-graphite-700',
      icon: 'clock',
      note: 'Screening runs automatically after submission when enabled.',
    }
  }, [
    evidenceId,
    historyQuery.isPending,
    historyQuery.isError,
    isServerDisabled,
    isCatalogUnsupported,
    hasNoVisualChecks,
    activeFinding,
    triggerMutation.isPending,
  ])

  const hasTechnicalDetails =
    Boolean(activeFinding) ||
    findings.length > 0 ||
    Boolean(historyData?.active_provider_id) ||
    Boolean(historyData?.active_model_name)

  const routingMeta = activeFinding?.routing_metadata ?? null
  const explanationRunBadge =
    activeFinding?.status === 'COMPLETED'
      ? formatExplanationRunBadge(routingMeta?.explanation_status)
      : null
  const allAttempts: ModelAttemptRecordRead[] = [
    ...(routingMeta?.classification_attempts ?? []),
    ...(routingMeta?.explanation_attempts ?? []),
  ]

  return (
    <div className="flex flex-col gap-3">
      {/* Section 2 & 3: AI Screening Status + Plain-Language Findings */}
      <section
        aria-labelledby={aiHeadingId}
        className="flex flex-col gap-2.5 rounded-control border border-line-300 bg-drafting-0 p-3.5 text-graphite-900"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
          <div className="flex items-center gap-2">
            <Icon name="activity" size={14} className="text-graphite-700" />
            <h3 id={aiHeadingId} className="text-[13px] font-semibold text-graphite-900">
              AI Screening
            </h3>
          </div>
          <span className="text-[11.5px] font-medium text-graphite-500">
            Advisory only — inspector verifies
          </span>
        </div>

        {/* Status badge row (colour + icon + text) */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge
              className={`inline-flex items-center gap-1.5 rounded-badge border px-2 py-1 text-[12px] font-semibold ${statusSummary.classes}`}
            >
              <Icon name={statusSummary.icon} size={13} />
              <span>{statusSummary.label}</span>
            </Badge>
            {explanationRunBadge && (
              <Badge
                className={`inline-flex items-center gap-1 rounded-badge border px-2 py-1 text-[11.5px] font-semibold ${explanationRunBadge.classes}`}
              >
                <Icon name={explanationRunBadge.icon} size={12} />
                <span>{explanationRunBadge.label}</span>
              </Badge>
            )}
          </div>

          {/* Show direct Retry only when failed, or Run Screening when not yet run & authorized.
              When completed, manual re-screen is tucked quietly inside Technical details. */}
          {canTriggerScreening && evidenceId && isViewingFailedLatest && (
            <Button
              type="button"
              size="compact"
              variant="secondary"
              disabled={!canPressActionButton}
              onClick={() =>
                triggerMutation.mutate({
                  targetEvidenceId: evidenceId,
                  skipIfAlreadyCompleted: false,
                })
              }
            >
              Retry screening
            </Button>
          )}
          {canTriggerScreening &&
            evidenceId &&
            !activeFinding &&
            !isServerDisabled &&
            !isCatalogUnsupported &&
            !hasNoVisualChecks &&
            !historyQuery.isPending &&
            !historyQuery.isError && (
              <Button
                type="button"
                size="compact"
                variant="secondary"
                disabled={!canPressActionButton}
                onClick={() =>
                  triggerMutation.mutate({
                    targetEvidenceId: evidenceId,
                    skipIfAlreadyCompleted: true,
                  })
                }
              >
                {triggerMutation.isPending ? 'Starting…' : 'Start screening'}
              </Button>
            )}
        </div>

        {statusSummary.note && (
          <p className="text-[12px] leading-[18px] text-graphite-700">{statusSummary.note}</p>
        )}

        {activeFinding && latestFinding && latestFinding.id !== activeFinding.id && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-1.5 text-[12px] text-graphite-700">
            <span>Viewing earlier screening run (#{activeFinding.evaluation_sequence ?? '—'}).</span>
            <Button
              type="button"
              size="compact"
              variant="quiet"
              onClick={() => setSelectedFindingId(latestFinding.id)}
            >
              Return to latest
            </Button>
          </div>
        )}

        {triggerNotice && (
          <Alert
            role="status"
            className="rounded-control border border-line-300 bg-survey-50 px-2.5 py-1.5 text-[12px] text-graphite-900"
          >
            {triggerNotice}
          </Alert>
        )}

        {evidenceId && historyQuery.isError && (
          <Alert
            role="alert"
            className="rounded-control border border-line-300 bg-survey-50 px-2.5 py-2 text-[12px] text-graphite-700"
          >
            <p>
              {historyQuery.error instanceof ApiError && historyQuery.error.status === 403
                ? 'Screening details are restricted for this evidence item.'
                : 'Unable to load screening details right now. Human review is unaffected.'}
            </p>
            <Button
              type="button"
              size="compact"
              variant="secondary"
              onClick={() => void historyQuery.refetch()}
              className="mt-2"
            >
              Reload
            </Button>
          </Alert>
        )}

        {triggerError && !triggerError.isDisabledError && (
          <Alert
            role="alert"
            className="rounded-control border border-hazard-crimson-700/60 bg-hazard-crimson-100 px-2.5 py-2 text-[12px] text-hazard-crimson-700"
          >
            {triggerError.message}
          </Alert>
        )}

        {/* Section 3: Evidence-specific visual findings (never fabricates explanations) */}
        {activeFinding?.status === 'COMPLETED' && activeFinding.criterion_findings.length > 0 && (
          <ul className="flex flex-col gap-2 pt-0.5" aria-label="AI screening findings">
            {activeFinding.criterion_findings.map((finding) => {
              const spec = specsById.get(finding.criterion_id)
              const meta = OUTCOME_DISPLAY_MAP[finding.outcome]
              const displayName = humanizeCriterionName(
                finding.criterion_id,
                spec,
                finding.criterion_name,
              )
              const visualObservation = finding.visual_observation?.trim() || null
              const reasonFlagged = finding.reason_flagged?.trim() || null
              const explanation = finding.explanation?.trim() || null
              const suggestedCheck = finding.suggested_inspection_focus?.trim() || null
              const limitation = finding.uncertainty_or_limitation?.trim() || null
              const evidenceRefs =
                finding.evidence_refs && finding.evidence_refs.length > 0
                  ? finding.evidence_refs
                  : null
              const hasNarrative = Boolean(visualObservation || reasonFlagged || explanation)
              const criterionGuide = spec?.inspection_guidance?.trim() || null
              const showSeparateExplanation =
                Boolean(explanation) &&
                explanation !== visualObservation &&
                explanation !== reasonFlagged

              return (
                <li
                  key={finding.criterion_id}
                  className="flex flex-col gap-1.5 rounded-control border border-line-200 bg-paper-100/70 px-3 py-2.5 text-[12.5px]"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className="font-semibold text-graphite-900">{displayName}</p>
                    <Badge
                      className={`inline-flex shrink-0 items-center gap-1 rounded-badge border px-1.5 py-0.5 text-[11px] font-semibold ${meta.classes}`}
                    >
                      <Icon name={meta.icon} size={11} />
                      <span>{meta.label}</span>
                    </Badge>
                  </div>

                  {finding.classification_consistency === 'CONTRADICTS_CLASSIFICATION' && (
                    <div
                      role="note"
                      className="flex items-start gap-1.5 rounded-control border border-[#9A6300]/50 bg-[#FFF6E5] px-2.5 py-1.5 text-[11.5px] text-[#7A4F00]"
                    >
                      <Icon name="alertTriangle" size={13} className="mt-0.5 shrink-0" />
                      <span>
                        <strong className="font-semibold">
                          Classifier / explanation disagreement:
                        </strong>{' '}
                        This AI visual interpretation conflicts with the {finding.outcome}{' '}
                        classification. Both results are preserved — review the original photograph
                        directly.
                      </span>
                    </div>
                  )}

                  {finding.classification_consistency === 'SUPPORTS_CLASSIFICATION' && (
                    <p className="text-[11.5px] text-graphite-700">
                      <span className="font-semibold text-graphite-900">
                        Consistency assessment:
                      </span>{' '}
                      This visual interpretation is consistent with the {finding.outcome}{' '}
                      classification. Consistency is not independent verification.
                    </p>
                  )}

                  {finding.classification_consistency === 'UNABLE_TO_VERIFY' && (
                    <p className="text-[11.5px] font-medium text-[#7A4F00]">
                      <span className="font-semibold">Consistency assessment:</span> Unable to
                      verify this classification from the photograph directly.
                    </p>
                  )}

                  {hasNarrative ? (
                    <>
                      <dl className="flex flex-col gap-1 text-[12px] leading-[17px] text-graphite-700">
                        {visualObservation && (
                          <div>
                            <dt className="inline font-semibold text-graphite-900">
                              AI visual interpretation:{' '}
                            </dt>
                            <dd className="inline">{visualObservation}</dd>
                          </div>
                        )}
                        {reasonFlagged && (
                          <div>
                            <dt className="inline font-semibold text-graphite-900">
                              Why this may matter (interpretation):{' '}
                            </dt>
                            <dd className="inline">{reasonFlagged}</dd>
                          </div>
                        )}
                        {showSeparateExplanation && (
                          <div>
                            <dt className="inline font-semibold text-graphite-900">
                              Additional interpretation:{' '}
                            </dt>
                            <dd className="inline">{explanation}</dd>
                          </div>
                        )}
                      </dl>
                      <p className="text-[11px] font-medium text-graphite-500">
                        <span className="font-semibold text-graphite-700">Important:</span> This is
                        an AI-generated interpretation, not confirmation of actual site conditions
                        or the classifier&apos;s internal reasoning.
                      </p>
                    </>
                  ) : (
                    <div className="flex flex-col gap-0.5 text-[12px] leading-[17px] text-graphite-700">
                      <p className="font-medium text-graphite-900">
                        {finding.explanation_status === 'ALL_MODELS_UNAVAILABLE'
                          ? 'Explanation unavailable — all configured models temporarily unavailable'
                          : finding.explanation_status === 'UNAVAILABLE'
                            ? 'Explanation unavailable'
                            : 'No detailed explanation returned'}
                      </p>
                      {finding.explanation_status === 'SKIPPED_SATISFIED' ? (
                        <p className="text-[11.5px] text-graphite-500">
                          No generative explanation was requested for a satisfied classification.
                          Confirm directly against the original photo.
                        </p>
                      ) : isDecisionOnlyProvider(activeFinding.provider_id) &&
                        !finding.explanation_status ? (
                        <p className="text-[11.5px] text-graphite-500">
                          This classification model outputs a screening outcome only and does not
                          generate photo-specific observations. Inspect the original photo directly.
                        </p>
                      ) : null}
                    </div>
                  )}

                  {suggestedCheck && (
                    <p className="text-[12px] leading-[17px] text-graphite-900">
                      <span className="font-semibold">Suggested inspection focus:</span>{' '}
                      {suggestedCheck}
                    </p>
                  )}

                  {limitation && (
                    <p className="text-[11.5px] leading-[16px] text-[#7A4F00]">
                      <span className="font-semibold">Uncertainty / limitation:</span> {limitation}
                    </p>
                  )}

                  {criterionGuide && (
                    <p className="rounded-control border border-line-200 bg-survey-50 px-2 py-1 text-[11.5px] leading-[16px] text-graphite-700">
                      <span className="font-semibold text-graphite-900">Criterion guide:</span>{' '}
                      {criterionGuide}
                    </p>
                  )}

                  <p className="text-[11px] text-graphite-500">
                    {evidence ? `Photo: ${evidence.original_filename}` : ''}
                    {evidence && requirementLabel ? ` (${requirementLabel})` : ''}
                    {evidenceRefs ? ` · Ref: ${evidenceRefs.join(', ')}` : ''}
                    {evidence || evidenceRefs ? ' · ' : ''}
                    Verify directly as Quality Inspector
                  </p>
                </li>
              )
            })}
          </ul>
        )}

        {/* Progressive disclosure: single collapsed Technical details section */}
        {hasTechnicalDetails && (
          <details className="rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px]">
            <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
              Technical details
            </summary>
            <div className="mt-2.5 flex flex-col gap-3 border-t border-line-200 pt-2.5 text-[11.5px] text-graphite-700">
              <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-2">
                {(activeFinding?.provider_id || activeFinding?.model_name || historyData?.active_provider_id) && (
                  <div className="sm:col-span-2">
                    <dt className="inline font-semibold text-graphite-700">Provider / Model: </dt>
                    <dd className="inline tabular-nums-mono text-graphite-900">
                      {formatProviderDisplay(
                        activeFinding?.provider_id ?? historyData?.active_provider_id,
                        activeFinding?.model_name ?? historyData?.active_model_name,
                      )}
                      {activeFinding?.model_version ? ` · v${activeFinding.model_version}` : ''}
                    </dd>
                  </div>
                )}
                {activeFinding && (
                  <>
                    <div>
                      <dt className="inline font-semibold text-graphite-700">Execution ID: </dt>
                      <dd className="inline break-all tabular-nums-mono text-graphite-900">
                        {activeFinding.id}
                      </dd>
                    </div>
                    <div>
                      <dt className="inline font-semibold text-graphite-700">Run status: </dt>
                      <dd className="inline tabular-nums-mono text-graphite-900">
                        #{activeFinding.evaluation_sequence ?? '—'} · {activeFinding.status}
                      </dd>
                    </div>
                    <div>
                      <dt className="inline font-semibold text-graphite-700">Timestamp: </dt>
                      <dd className="inline tabular-nums-mono text-graphite-900">
                        {formatAppDateTime(
                          activeFinding.completed_at ??
                            activeFinding.started_at ??
                            activeFinding.created_at,
                        )}
                      </dd>
                    </div>
                    {activeFinding.latency_ms !== null && (
                      <div>
                        <dt className="inline font-semibold text-graphite-700">Latency: </dt>
                        <dd className="inline tabular-nums-mono text-graphite-900">
                          {activeFinding.latency_ms} ms
                        </dd>
                      </div>
                    )}
                    {activeFinding.policy_version && (
                      <div>
                        <dt className="inline font-semibold text-graphite-700">Policy version: </dt>
                        <dd className="inline tabular-nums-mono text-graphite-900">
                          {activeFinding.policy_version}
                        </dd>
                      </div>
                    )}
                    {activeFinding.prompt_version && (
                      <div>
                        <dt className="inline font-semibold text-graphite-700">Prompt version: </dt>
                        <dd className="inline tabular-nums-mono text-graphite-900">
                          {activeFinding.prompt_version}
                        </dd>
                      </div>
                    )}
                    {activeFinding.usage?.total_tokens != null && (
                      <div>
                        <dt className="inline font-semibold text-graphite-700">Tokens: </dt>
                        <dd className="inline tabular-nums-mono text-graphite-900">
                          {activeFinding.usage.total_tokens} total
                        </dd>
                      </div>
                    )}
                    {routingMeta?.explanation_model_name && (
                      <div className="sm:col-span-2">
                        <dt className="inline font-semibold text-graphite-700">
                          Explanation model:{' '}
                        </dt>
                        <dd className="inline tabular-nums-mono text-graphite-900">
                          {formatProviderDisplay(
                            routingMeta.explanation_provider_id,
                            routingMeta.explanation_model_name,
                          )}
                          {routingMeta.explanation_prompt_version
                            ? ` · ${routingMeta.explanation_prompt_version}`
                            : ''}
                          {routingMeta.explanation_latency_ms != null
                            ? ` · ${routingMeta.explanation_latency_ms} ms`
                            : ''}
                        </dd>
                      </div>
                    )}
                    {routingMeta?.explanation_error_code && (
                      <div className="sm:col-span-2">
                        <dt className="inline font-semibold text-[#7A4F00]">
                          Explanation error:{' '}
                        </dt>
                        <dd className="inline tabular-nums-mono text-[#7A4F00]">
                          {routingMeta.explanation_error_code}
                          {routingMeta.explanation_error_message
                            ? ` — ${routingMeta.explanation_error_message}`
                            : ''}
                        </dd>
                      </div>
                    )}
                    {activeFinding.status === 'FAILED' && activeFinding.error_code && (
                      <div className="sm:col-span-2">
                        <dt className="inline font-semibold text-hazard-crimson-700">
                          Error code:{' '}
                        </dt>
                        <dd className="inline tabular-nums-mono text-hazard-crimson-700">
                          {activeFinding.error_code}
                        </dd>
                      </div>
                    )}
                  </>
                )}
              </dl>

              {/* Fallback attempt history (AI-03 routing audit trail) */}
              {allAttempts.length > 0 && (
                <div className="border-t border-line-200 pt-2">
                  <p className="font-semibold text-graphite-900">
                    Model chain attempts ({allAttempts.length})
                  </p>
                  <ul className="mt-1.5 flex flex-col gap-1">
                    {allAttempts.map((att, idx) => (
                      <li
                        key={`${att.task_type}-${att.model_id}-${att.attempt_number}-${idx}`}
                        className="rounded-control border border-line-200 bg-drafting-0 px-2 py-1 tabular-nums-mono text-[11px]"
                      >
                        <span className="font-semibold text-graphite-900">
                          [{att.task_type}] #{att.attempt_number} · {att.provider_id}/{att.model_id}
                        </span>{' '}
                        <span
                          className={
                            att.success ? 'text-[#22543B]' : 'text-hazard-crimson-700'
                          }
                        >
                          {att.success ? 'SUCCESS' : att.failure_category || 'FAILED'}
                        </span>
                        {att.failover_triggered ? (
                          <span className="text-graphite-500"> · failover</span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Criterion identifiers & uncalibrated provider scores live ONLY here */}
              {activeFinding?.status === 'COMPLETED' && activeFinding.criterion_findings.length > 0 && (
                <div className="border-t border-line-200 pt-2">
                  <p className="font-semibold text-graphite-900">
                    Criterion identifiers &amp; provider-reported scores
                  </p>
                  <p className="mt-0.5 text-[11px] text-graphite-500">
                    {confidenceScaleNote(activeFinding.provider_id)}
                  </p>
                  <ul className="mt-1.5 flex flex-col gap-1.5">
                    {activeFinding.criterion_findings.map((finding) => {
                      const probEntries = finding.outcome_probabilities
                        ? (Object.entries(finding.outcome_probabilities) as [
                            VisualAssessmentOutcome,
                            number,
                          ][])
                        : []
                      return (
                        <li
                          key={finding.criterion_id}
                          className="rounded-control border border-line-200 bg-drafting-0 px-2 py-1.5 tabular-nums-mono text-[11px]"
                        >
                          <p className="break-all font-semibold text-graphite-900">
                            {finding.criterion_id}
                          </p>
                          <p className="text-graphite-700">
                            Raw outcome: {finding.outcome}
                            {finding.confidence !== null
                              ? ` · Provider score: ${(finding.confidence * 100).toFixed(1)}%`
                              : ''}
                          </p>
                          {probEntries.length > 0 && (
                            <p className="text-graphite-500">
                              Distribution:{' '}
                              {probEntries
                                .map(([k, v]) => `${k}=${(v * 100).toFixed(1)}%`)
                                .join(', ')}
                            </p>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )}

              {/* Screening run history */}
              {findings.length > 0 && (
                <div className="border-t border-line-200 pt-2">
                  <p className="font-semibold text-graphite-900">
                    Screening history ({findings.length})
                  </p>
                  <ul className="mt-1.5 flex flex-col gap-1.5">
                    {findings.map((entry) => {
                      const isSelected = activeFinding?.id === entry.id
                      const isLatest = latestFinding?.id === entry.id
                      return (
                        <li
                          key={entry.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-drafting-0 px-2 py-1.5"
                        >
                          <div className="min-w-0 tabular-nums-mono text-[11px]">
                            <span className="font-semibold text-graphite-900">
                              #{entry.evaluation_sequence ?? '—'} · {entry.status}
                            </span>{' '}
                            <span className="text-graphite-500">
                              ({isLatest ? 'Latest' : 'Earlier'}) ·{' '}
                              {formatAppDateTime(
                                entry.completed_at ?? entry.started_at ?? entry.created_at,
                              )}
                            </span>
                            {entry.model_name && (
                              <span className="block truncate text-graphite-500">
                                {entry.provider_id ? `${entry.provider_id} · ` : ''}
                                {entry.model_name}
                                {entry.status === 'FAILED' && entry.error_code
                                  ? ` · ${entry.error_code}`
                                  : ''}
                              </span>
                            )}
                          </div>
                          <Button
                            type="button"
                            size="compact"
                            variant="outline"
                            aria-pressed={isSelected}
                            onClick={() => setSelectedFindingId(entry.id)}
                          >
                            {isSelected
                              ? `Viewing #${entry.evaluation_sequence ?? '—'}`
                              : `View #${entry.evaluation_sequence ?? '—'}`}
                          </Button>
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )}

              {/* Quiet secondary re-screen action after completion (authorized QI/PA only) */}
              {canTriggerScreening &&
                evidenceId &&
                isCompletedLatest &&
                !isServerDisabled &&
                !isCatalogUnsupported &&
                !hasNoVisualChecks && (
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-200 pt-2">
                    <span className="text-[11px] text-graphite-500">
                      Screening already completed for this photo.
                    </span>
                    <Button
                      type="button"
                      size="compact"
                      variant="secondary"
                      disabled={!canPressActionButton}
                      onClick={() =>
                        triggerMutation.mutate({
                          targetEvidenceId: evidenceId,
                          skipIfAlreadyCompleted: false,
                        })
                      }
                    >
                      Re-screen photo
                    </Button>
                  </div>
                )}
            </div>
          </details>
        )}
      </section>

      {/* Section 4: Separate Non-Visual Evidence Requirements */}
      {nonVisualSpecs.length > 0 && (
        <section
          aria-labelledby={additionalHeadingId}
          className="flex flex-col gap-2 rounded-control border border-line-300 bg-drafting-0 p-3.5 text-graphite-900"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
            <h3 id={additionalHeadingId} className="text-[13px] font-semibold text-graphite-900">
              Additional verification required
            </h3>
            <span className="text-[11.5px] font-medium text-graphite-500">
              Not checked by photo AI
            </span>
          </div>
          <p className="text-[12px] leading-[17px] text-graphite-700">
            These checks cannot be verified from photographs alone and require separate documents,
            measurements, or system records.
          </p>
          <ul className="flex flex-col gap-1.5">
            {nonVisualSpecs.map((spec) => (
              <li
                key={spec.criterion_id}
                className="flex flex-wrap items-start justify-between gap-2 rounded-control border border-line-200 bg-paper-100/70 px-3 py-2 text-[12px]"
              >
                <div className="min-w-0">
                  <p className="font-semibold text-graphite-900">{spec.name}</p>
                  <p className="text-[11.5px] text-graphite-700">
                    {verificationMethodLabel(spec.verification_method)} · Required:{' '}
                    {humanizeRequiredEvidenceType(spec.required_evidence_type)}
                  </p>
                </div>
                <Badge className="inline-flex shrink-0 items-center gap-1 rounded-badge border border-line-300 bg-drafting-0 px-1.5 py-0.5 text-[11px] font-semibold text-graphite-700">
                  <Icon name="clipboardCheck" size={11} />
                  <span>Manual check</span>
                </Badge>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}
