import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId, useMemo, useState } from 'react'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button } from '../../components/ui/Primitives'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { RoleCode, WorkPackageStatus } from '../../types/domain'
import type {
  AIExecutionStatus,
  AIFindingRead,
  CriterionFindingRead,
  EvidenceItemRead,
  InspectionCriterionSpecRead,
  VerificationMethod,
  VisualAssessmentOutcome,
} from '../../types/workPackage'
import { formatAppDateTime } from './statusHelpers'

export interface AIScreeningPanelProps {
  projectId: string
  isProjectActive: boolean
  myRoleCode: RoleCode
  evidence: EvidenceItemRead | null
  workPackageId?: string | null
  workPackageStatus?: WorkPackageStatus | null
  requirementCode?: string | null
  requirementLabel?: string | null
  compactWhenDisabled?: boolean
}

function formatProviderDisplay(
  providerId: string | null | undefined,
  modelName: string | null | undefined,
): string {
  if (!providerId && !modelName) {
    return 'Unconfigured'
  }
  const friendly =
    providerId === 'google_gemini'
      ? 'Google Gemini Decision 2'
      : providerId === 'cloudflare_workers_ai'
        ? 'Cloudflare Workers AI'
        : providerId || 'AI Provider'
  return modelName ? `${friendly} (${modelName})` : friendly
}

function confidenceScaleNote(providerId: string | null | undefined): string {
  if (providerId === 'google_gemini') {
    return 'Gemini selected-option choice probability — model-specific, not comparable to engineering accuracy or other model scales'
  }
  if (providerId === 'cloudflare_workers_ai') {
    return 'Cloudflare Workers AI normalized confidence — model-specific, not comparable to engineering accuracy or other model scales'
  }
  return 'Model-specific score — not calibrated engineering correctness probability'
}

function executionStatusBadge(status: AIExecutionStatus): {
  label: string
  classes: string
} {
  switch (status) {
    case 'COMPLETED':
      return {
        label: 'COMPLETED',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'FAILED':
      return {
        label: 'FAILED',
        classes: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'PENDING':
    default:
      return {
        label: 'PENDING',
        classes: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
      }
  }
}

function outcomeBadge(outcome: VisualAssessmentOutcome): {
  label: string
  classes: string
} {
  switch (outcome) {
    case 'VISIBLY_SATISFIED':
      return {
        label: 'VISIBLY_SATISFIED',
        classes: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'VISIBLE_ISSUE':
      return {
        label: 'VISIBLE_ISSUE',
        classes: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'INCONCLUSIVE':
      return {
        label: 'INCONCLUSIVE',
        classes: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
      }
    case 'INSUFFICIENT_EVIDENCE':
      return {
        label: 'INSUFFICIENT_EVIDENCE',
        classes: 'border-dashed border-fault-rust-700 bg-drafting-0 text-graphite-900',
      }
    case 'NOT_VISUALLY_VERIFIABLE':
      return {
        label: 'NOT_VISUALLY_VERIFIABLE',
        classes: 'border-line-300 bg-survey-50 text-graphite-700',
      }
  }
}

function outcomeMeaningHint(outcome: VisualAssessmentOutcome): string {
  switch (outcome) {
    case 'VISIBLY_SATISFIED':
      return 'Required visual condition appears observable and visibly satisfied; hidden/measured properties still require inspector check.'
    case 'VISIBLE_ISSUE':
      return 'Specific visible concern conflicts with the criterion; confirm directly against the original photograph.'
    case 'INCONCLUSIVE':
      return 'Relevant visual context is present, but visual ambiguity prevents reliable screening — inspect original photo closely.'
    case 'INSUFFICIENT_EVIDENCE':
      return 'Detail is missing, obstructed, backfilled/concealed, or cropped out; does not prove underlying construction is defective.'
    case 'NOT_VISUALLY_VERIFIABLE':
      return 'Cannot be verified from photography; requires field instrument readings, documents, or system checks.'
  }
}

function verificationMethodLabel(method: VerificationMethod): string {
  switch (method) {
    case 'VISUAL':
      return 'VISUAL (AI-assistable photo check)'
    case 'INSTRUMENT_OR_DOCUMENT':
      return 'INSTRUMENT_OR_DOCUMENT (Non-visual field reading / certificate)'
    case 'DETERMINISTIC':
      return 'DETERMINISTIC (System rule check)'
  }
}

function summarizeFindings(findings: CriterionFindingRead[]): string {
  if (findings.length === 0) {
    return 'No criterion findings recorded'
  }
  const counts: Partial<Record<VisualAssessmentOutcome, number>> = {}
  for (const item of findings) {
    counts[item.outcome] = (counts[item.outcome] ?? 0) + 1
  }
  return (Object.entries(counts) as [VisualAssessmentOutcome, number][])
    .map(([outcome, count]) => `${count} ${outcome}`)
    .join(' · ')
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
        message:
          'Automated AI screening is currently disabled on the server. Review the original evidence directly and use Human Inspection controls below.',
        isDisabledError: true,
      }
    }
    if (error.status === 401 || error.status === 403) {
      return {
        code: error.code,
        message: 'You are not authorized to run AI visual screening for this evidence.',
        isDisabledError: false,
      }
    }
    if (error.status === 409) {
      return {
        code: error.code,
        message: error.message || 'Evidence state or checksum verification prevented screening.',
        isDisabledError: false,
      }
    }
    if (error.status === 422) {
      return {
        code: error.code,
        message:
          error.message || 'This evidence requirement is not supported for visual AI screening.',
        isDisabledError: false,
      }
    }
    if (error.status === 429) {
      return {
        code: error.code,
        message: 'AI screening provider rate limit reached. Please retry after a short wait.',
        isDisabledError: false,
      }
    }
    if (error.status === 504) {
      return {
        code: error.code,
        message: 'AI screening timed out waiting for the provider. Original evidence is preserved.',
        isDisabledError: false,
      }
    }
    if (error.status === 0 || error.code === 'NETWORK_ERROR') {
      return {
        code: 'NETWORK_ERROR',
        message: 'Unable to reach the InfraPulse API server for AI screening.',
        isDisabledError: false,
      }
    }
    return {
      code: error.code,
      message: error.message || 'AI visual screening did not complete.',
      isDisabledError: false,
    }
  }
  return {
    code: 'AI_SCREENING_FAILED',
    message: 'Unable to complete AI visual screening request.',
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
  requirementCode,
  requirementLabel,
  compactWhenDisabled = false,
}: AIScreeningPanelProps) {
  const headingId = useId()
  const queryClient = useQueryClient()
  const evidenceId = evidence?.id ?? null

  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null)
  const [compactExpanded, setCompactExpanded] = useState(false)
  const [triggerNotice, setTriggerNotice] = useState<string | null>(null)
  const [triggerError, setTriggerError] = useState<{
    code: string
    message: string
    isDisabledError: boolean
  } | null>(null)

  // UI permission mirrors backend Permission.AI_SCREENING_RUN (QUALITY_INSPECTOR & PROJECT_ADMINISTRATOR).
  // Backend remains the authoritative RBAC gate. Finalized (ACCEPTED / CANCELLED) packages do not offer re-screening.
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
            ? 'Attached to in-flight screening execution (no duplicate inference issued).'
            : `Existing Execution #${response.finding.evaluation_sequence ?? '—'} reused cleanly without duplicate inference.`,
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
        // Refresh history even on failure because failed executions persist a FAILED record + audit event.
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
    if (findings.length === 0) {
      return null
    }
    if (selectedFindingId) {
      const matched = findings.find((item) => item.id === selectedFindingId)
      if (matched) {
        return matched
      }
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

  const canPressRunButton =
    Boolean(evidenceId) &&
    canTriggerScreening &&
    !triggerMutation.isPending &&
    !isServerDisabled &&
    !isCatalogUnsupported

  const showRetryLabel = activeFinding?.status === 'FAILED' && latestFinding?.id === activeFinding.id
  const showRescreenLabel =
    latestFinding?.status === 'COMPLETED' && activeFinding?.status !== 'FAILED'
  const isLatestPending = latestFinding?.status === 'PENDING'
  const activeProviderDisplay =
    historyData?.active_provider_id || historyData?.active_model_name
      ? formatProviderDisplay(historyData?.active_provider_id, historyData?.active_model_name)
      : null
  const shouldRenderCompactDisabledBar =
    compactWhenDisabled &&
    Boolean(evidenceId) &&
    historyData?.ai_inspection_enabled === false &&
    !triggerError &&
    !historyQuery.isError

  if (shouldRenderCompactDisabledBar && !compactExpanded) {
    return (
      <aside
        aria-labelledby={headingId}
        className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-dashed border-advisory-indigo-700/60 bg-advisory-indigo-100/70 px-3 py-2 text-[12px] text-graphite-900"
      >
        <div className="flex flex-wrap items-center gap-2">
          <Icon name="activity" size={14} className="text-advisory-indigo-700" />
          <h3
            id={headingId}
            className="text-[12px] font-semibold uppercase tracking-wide text-advisory-indigo-700"
          >
            AI Visual Screening
          </h3>
          <Badge className="rounded-badge border border-advisory-indigo-700/40 bg-drafting-0 px-1.5 py-0.5 text-[11px] font-semibold text-advisory-indigo-700">
            AI ADVISORY — NON-BINDING
          </Badge>
          <span className="text-graphite-700">
            {findings.length > 0
              ? `Disabled on server · ${findings.length} historical advisory ${findings.length === 1 ? 'record' : 'records'} · Human inspection required`
              : 'Disabled on server · Human inspection required'}
          </span>
        </div>
        <Button
          type="button"
          size="compact"
          variant="secondary"
          aria-expanded="false"
          onClick={() => setCompactExpanded(true)}
        >
          Details
        </Button>
      </aside>
    )
  }

  return (
    <aside
      aria-labelledby={headingId}
      className="flex flex-col gap-3 rounded-control border border-dashed border-advisory-indigo-700 bg-advisory-indigo-100 p-4 text-graphite-900"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-advisory-indigo-700/30 pb-2.5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Icon name="activity" size={14} className="text-advisory-indigo-700" />
            <h3
              id={headingId}
              className="text-[13px] font-semibold uppercase tracking-wide text-advisory-indigo-700"
            >
              AI Visual Screening
            </h3>
            <Badge className="rounded-badge border border-advisory-indigo-700 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-advisory-indigo-700">
              AI ADVISORY — NON-BINDING
            </Badge>
          </div>
          {evidence && (
            <p className="mt-1 tabular-nums-mono text-[12px] text-graphite-700">
              Evidence: {evidence.original_filename}
              {requirementCode ? ` · ${requirementCode}` : ''}
              {requirementLabel ? ` (${requirementLabel})` : ''}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {shouldRenderCompactDisabledBar && (
            <Button
              type="button"
              size="compact"
              variant="secondary"
              aria-expanded="true"
              onClick={() => setCompactExpanded(false)}
            >
              Collapse
            </Button>
          )}
          {canTriggerScreening && evidenceId && (
            <Button
              type="button"
              variant="secondary"
              disabled={!canPressRunButton || isLatestPending}
              onClick={() =>
                triggerMutation.mutate({
                  targetEvidenceId: evidenceId,
                  skipIfAlreadyCompleted: !latestFinding,
                })
              }
              className="shrink-0"
            >
              {triggerMutation.isPending || isLatestPending
                ? 'Running AI Screening...'
                : showRetryLabel
                  ? 'Retry AI Screening'
                  : 'Run AI Screening'}
            </Button>
          )}
        </div>
      </div>

      {activeProviderDisplay && (
        <p className="tabular-nums-mono text-[11.5px] text-graphite-700">
          Configured AI provider: <span className="font-semibold text-graphite-900">{activeProviderDisplay}</span>
          {isServerDisabled
            ? ' (server flag disabled)'
            : showRescreenLabel
              ? canTriggerScreening
                ? ' · Screening complete (click Run AI Screening to re-screen)'
                : ' · Screening complete'
              : ''}
        </p>
      )}

      {triggerNotice && (
        <Alert
          role="status"
          className="rounded-control border border-survey-blue-700/40 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-900"
        >
          {triggerNotice}
        </Alert>
      )}

      <p className="rounded-control border border-advisory-indigo-700/30 bg-drafting-0 px-3 py-2 text-[12.5px] font-medium text-graphite-900">
        AI-generated visual findings are advisory only. Final quality acceptance or rejection must be
        determined by an authorized human Quality Inspector.
      </p>

      {!evidenceId && (
        <Alert
          role="status"
          className="rounded-control border border-line-200 bg-drafting-0 p-3 text-[12.5px] text-graphite-700"
        >
          No evidence photograph selected. Select a submitted evidence photo to inspect AI screening
          status and criteria.
        </Alert>
      )}

      {evidenceId && historyQuery.isPending && (
        <Alert
          role="status"
          className="rounded-control border border-line-200 bg-drafting-0 p-3 text-[12.5px] text-graphite-700"
        >
          Loading AI visual screening history...
        </Alert>
      )}

      {evidenceId && historyQuery.isError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12.5px] text-hazard-crimson-700"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold">
            {historyQuery.error instanceof ApiError ? historyQuery.error.code : 'AI_HISTORY_ERROR'}
          </p>
          <p className="mt-0.5 text-graphite-900">
            {historyQuery.error instanceof ApiError
              ? historyQuery.error.status === 403
                ? 'Access to AI screening history is restricted for this evidence scope.'
                : historyQuery.error.message
              : 'Unable to load AI visual screening history.'}
          </p>
          <Button
            type="button"
            variant="danger-outline"
            onClick={() => void historyQuery.refetch()}
            className="mt-2"
          >
            Reload AI History
          </Button>
        </Alert>
      )}

      {triggerError && (
        <Alert
          role={triggerError.isDisabledError ? 'status' : 'alert'}
          className={
            triggerError.isDisabledError
              ? 'rounded-control border border-advisory-indigo-700 bg-drafting-0 p-3 text-[12.5px] text-graphite-900'
              : 'rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12.5px] text-hazard-crimson-700'
          }
        >
          <p className="tabular-nums-mono text-[12px] font-semibold">{triggerError.code}</p>
          <p className="mt-0.5 text-graphite-900">{triggerError.message}</p>
        </Alert>
      )}

      {evidenceId && historyData && (
        <>
          {historyData.ai_inspection_enabled === false && !triggerError?.isDisabledError && (
            <Alert
              role="status"
              className="rounded-control border border-advisory-indigo-700/40 bg-drafting-0 p-2.5 text-[12.5px] text-graphite-900"
            >
              <span className="font-semibold text-advisory-indigo-700">
                AI Screening Disabled on Server:
              </span>{' '}
              Automated visual screening is currently disabled on the server.
              Existing records remain visible and human inspection continues normally.
            </Alert>
          )}

          {historyData.criterion_catalog_supported === false && (
            <Alert
              role="status"
              className="rounded-control border border-fault-rust-700 bg-fault-rust-100 p-2.5 text-[12.5px] text-graphite-900"
            >
              <span className="font-semibold">Unsupported Requirement for Visual AI:</span>{' '}
              Requirement{' '}
              <span className="font-semibold">
                {requirementLabel ?? historyData.requirement_code}
              </span>{' '}
              has no catalog-verified visual inspection criteria and cannot be verified by visual AI.
            </Alert>
          )}

          {historyData.criterion_catalog_supported &&
            visualSpecs.length === 0 &&
            nonVisualSpecs.length > 0 && (
              <Alert
                role="status"
                className="rounded-control border border-line-300 bg-drafting-0 p-2.5 text-[12.5px] text-graphite-900"
              >
                This requirement contains only non-visual criteria and cannot be verified by AI
                image screening.
              </Alert>
            )}

          {!activeFinding ? (
            <Alert
              role="status"
              className="rounded-control border border-line-200 bg-drafting-0 p-3 text-[12.5px] text-graphite-700"
            >
              No AI visual screening executions have been recorded for this evidence item yet.
            </Alert>
          ) : (
            <div className="flex flex-col gap-3 rounded-control border border-line-300 bg-drafting-0 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="tabular-nums-mono text-[12.5px] font-semibold text-graphite-900">
                    Execution #{activeFinding.evaluation_sequence ?? '—'}
                  </span>
                  <Badge
                    className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${executionStatusBadge(activeFinding.status).classes}`}
                  >
                    {executionStatusBadge(activeFinding.status).label}
                  </Badge>
                  <Badge className="rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 text-[11px] font-semibold text-graphite-700">
                    {latestFinding?.id === activeFinding.id
                      ? 'Latest run'
                      : 'Superseded run'}
                  </Badge>
                </div>

                {activeFinding.status === 'COMPLETED' && (
                  <span className="tabular-nums-mono text-[12px] text-graphite-700">
                    {summarizeFindings(activeFinding.criterion_findings)}
                  </span>
                )}
              </div>

              <details className="rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[12px]">
                <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
                  Technical model telemetry (Provider, policy &amp; latency)
                </summary>
                <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-1.5 border-t border-line-200 pt-2 sm:grid-cols-2">
                  {activeFinding.provider_id && (
                    <div>
                      <dt className="inline font-semibold text-graphite-700">Provider: </dt>
                      <dd className="inline tabular-nums-mono text-graphite-900">
                        {activeFinding.provider_id}
                      </dd>
                    </div>
                  )}
                  <div>
                    <dt className="inline font-semibold text-graphite-700">Model: </dt>
                    <dd className="inline tabular-nums-mono text-graphite-900">
                      {activeFinding.model_name}
                      {activeFinding.model_version ? ` (${activeFinding.model_version})` : ''}
                    </dd>
                  </div>
                  {activeFinding.policy_version && (
                    <div>
                      <dt className="inline font-semibold text-graphite-700">Policy Version: </dt>
                      <dd className="inline tabular-nums-mono text-graphite-900">
                        {activeFinding.policy_version}
                      </dd>
                    </div>
                  )}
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
                  {activeFinding.usage && activeFinding.usage.total_tokens !== null && (
                    <div>
                      <dt className="inline font-semibold text-graphite-700">Token Usage: </dt>
                      <dd className="inline tabular-nums-mono text-graphite-900">
                        {activeFinding.usage.total_tokens} total
                      </dd>
                    </div>
                  )}
                </dl>
              </details>

              {activeFinding.status === 'PENDING' && (
                <Alert
                  role="status"
                  className="rounded-control border border-fault-rust-700 bg-fault-rust-100 p-2.5 text-[12.5px] text-graphite-900"
                >
                  <p className="font-semibold">Screening In Progress / Awaiting Completion</p>
                  <p className="mt-0.5 text-graphite-700">
                    No AI findings are available yet. Incomplete or interrupted runs are never
                    treated as defect-free or accepted.
                  </p>
                </Alert>
              )}

              {activeFinding.status === 'FAILED' && (
                <Alert
                  role="alert"
                  className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12.5px] text-hazard-crimson-700"
                >
                  <p className="tabular-nums-mono text-[12px] font-semibold">
                    {activeFinding.error_code ?? 'AI_SCREENING_FAILED'}
                  </p>
                  <p className="mt-0.5 text-graphite-900">
                    {activeFinding.error_message ??
                      'AI visual screening could not be completed. Original evidence and human inspection remain unaffected.'}
                  </p>
                </Alert>
              )}

              {activeFinding.status === 'COMPLETED' && (
                <div>
                  <h4 className="text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                    Visual Criterion Findings ({activeFinding.criterion_findings.length}{' '}
                    {activeFinding.criterion_findings.length === 1
                      ? 'independent check'
                      : 'separate checks — evaluated independently'}
                    )
                  </h4>
                  {activeFinding.criterion_findings.length === 0 ? (
                    <p className="mt-1 text-[12.5px] text-graphite-700">
                      No structured criterion findings were returned for this execution.
                    </p>
                  ) : (
                    <ul className="mt-2 flex flex-col gap-2">
                      {activeFinding.criterion_findings.map((finding) => {
                        const spec = specsById.get(finding.criterion_id)
                        const badge = outcomeBadge(finding.outcome)
                        const method: VerificationMethod = spec?.verification_method ?? 'VISUAL'
                        const probEntries = finding.outcome_probabilities
                          ? (Object.entries(finding.outcome_probabilities) as [
                              VisualAssessmentOutcome,
                              number,
                            ][])
                          : []
                        return (
                          <li
                            key={finding.criterion_id}
                            className="rounded-control border border-line-200 bg-paper-100 p-2.5 text-[12.5px]"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <div>
                                <p className="font-semibold text-graphite-900">
                                  {spec?.name ?? finding.criterion_id}
                                </p>
                                <p className="tabular-nums-mono text-[11px] text-graphite-700">
                                  {finding.criterion_id} · Method: {verificationMethodLabel(method)}
                                </p>
                              </div>
                              <Badge
                                className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${badge.classes}`}
                              >
                                {badge.label}
                              </Badge>
                            </div>

                            {spec?.description ? (
                              <p className="mt-1 text-[12px] text-graphite-700">
                                {spec.description}
                              </p>
                            ) : (
                              <p className="mt-1 text-[11.5px] text-graphite-700">
                                Historical criterion record (policy{' '}
                                {activeFinding.policy_version ?? 'earlier version'}) preserved
                                read-only for audit traceability.
                              </p>
                            )}

                            <p className="mt-1 text-[11.5px] font-medium text-graphite-900">
                              {outcomeMeaningHint(finding.outcome)}
                            </p>

                            {(finding.confidence !== null || probEntries.length > 0) && (
                              <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 tabular-nums-mono text-[11.5px] text-graphite-700">
                                {finding.confidence !== null && (
                                  <span>
                                    Model confidence (non-calibrated):{' '}
                                    {(finding.confidence * 100).toFixed(1)}% ·{' '}
                                    {confidenceScaleNote(activeFinding.provider_id)}
                                  </span>
                                )}
                                {probEntries.length > 0 && (
                                  <span>
                                    Distribution:{' '}
                                    {probEntries
                                      .map(([k, v]) => `${k}=${(v * 100).toFixed(1)}%`)
                                      .join(', ')}
                                  </span>
                                )}
                              </div>
                            )}

                            {finding.explanation && (
                              <p className="mt-1.5 rounded-control border border-line-200 bg-drafting-0 p-2 text-[12px] text-graphite-900">
                                {finding.explanation}
                              </p>
                            )}
                          </li>
                        )
                      })}
                    </ul>
                  )}
                </div>
              )}
            </div>
          )}

          {nonVisualSpecs.length > 0 && (
            <div className="rounded-control border border-line-300 bg-drafting-0 p-3">
              <h4 className="text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                Non-Visual &amp; Deterministic Criteria (Not Assessed by Photo AI)
              </h4>
              <p className="mt-1 text-[12px] text-graphite-700">
                Photographs cannot verify measurements or engineering tests such as concrete
                strength, compaction density, exact trench depth, asphalt thickness, electrical
                continuity, or pipeline pressure. Verify these via instruments, documents, or system
                checks.
              </p>
              <ul className="mt-2 flex flex-col gap-1.5">
                {nonVisualSpecs.map((spec) => (
                  <li
                    key={spec.criterion_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[12px]"
                  >
                    <div>
                      <p className="font-semibold text-graphite-900">{spec.name}</p>
                      <p className="tabular-nums-mono text-[11px] text-graphite-700">
                        {verificationMethodLabel(spec.verification_method)} · Required artifact:{' '}
                        {spec.required_evidence_type}
                      </p>
                    </div>
                    <Badge className="rounded-badge border border-line-300 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
                      NOT_VISUALLY_VERIFIABLE
                    </Badge>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {findings.length > 0 && (
            <div className="rounded-control border border-line-300 bg-drafting-0 p-3">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                  Screening History ({findings.length})
                </h4>
                <span className="text-[11.5px] text-graphite-700">
                  Ordered deterministically (earliest to latest)
                </span>
              </div>
              <ul className="mt-2 flex flex-col gap-1.5">
                {findings.map((entry) => {
                  const isSelected = activeFinding?.id === entry.id
                  const isLatest = latestFinding?.id === entry.id
                  const badge = executionStatusBadge(entry.status)
                  return (
                    <li
                      key={entry.id}
                      className={[
                        'flex flex-wrap items-center justify-between gap-2 rounded-control border px-2.5 py-2 text-[12px]',
                        isSelected
                          ? 'border-advisory-indigo-700 bg-advisory-indigo-100/50'
                          : 'border-line-200 bg-paper-100',
                      ].join(' ')}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="tabular-nums-mono font-semibold text-graphite-900">
                            #{entry.evaluation_sequence ?? '—'}
                          </span>
                          <Badge
                            className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold ${badge.classes}`}
                          >
                            {badge.label}
                          </Badge>
                          <span className="tabular-nums-mono text-[11px] text-graphite-700">
                            {isLatest ? 'Latest' : 'Superseded'}
                          </span>
                          <span className="tabular-nums-mono text-[11px] text-graphite-700">
                            · {formatAppDateTime(entry.completed_at ?? entry.started_at ?? entry.created_at)}
                          </span>
                        </div>
                        <p className="mt-0.5 truncate tabular-nums-mono text-[11px] text-graphite-700">
                          {entry.provider_id ? `${entry.provider_id} · ` : ''}
                          {entry.model_name}
                          {entry.policy_version ? ` · policy ${entry.policy_version}` : ''}
                          {entry.status === 'FAILED' && entry.error_code
                            ? ` · ${entry.error_code}`
                            : entry.status === 'COMPLETED'
                              ? ` · ${summarizeFindings(entry.criterion_findings)}`
                              : ''}
                        </p>
                      </div>

                      <Button
                        type="button"
                        variant="outline"
                        aria-pressed={isSelected}
                        onClick={() => setSelectedFindingId(entry.id)}
                        className="shrink-0"
                      >
                        {isSelected ? `Viewing #${entry.evaluation_sequence ?? '—'}` : `View #${entry.evaluation_sequence ?? '—'}`}
                      </Button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
        </>
      )}
    </aside>
  )
}
