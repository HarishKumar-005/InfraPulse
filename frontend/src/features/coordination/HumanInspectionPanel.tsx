import { CycleComparison } from './CycleComparison'
import { EvidenceLocationMap } from '../../components/maps/EvidenceLocationMap'
import { Alert, Badge, Button, Dialog, Input, Textarea } from '../../components/ui/Primitives'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { RoleCode } from '../../types/domain'
import type {
  EvidenceItemRead,
  HumanDecisionOutcome,
  WorkPackageEvidenceAISummaryItem,
  WorkPackageInspectionDecisionResponse,
  WorkPackageRead,
} from '../../types/workPackage'
import { AIScreeningPanel } from './AIScreeningPanel'
import { CaptureSummary } from './CaptureSummary'
import { EvidenceLocationSummary } from './EvidenceLocationSummary'
import {
  auditStatusLabel,
  evidenceSubmissionStatusLabel,
  formatAppDateTime,
  humanInspectionDecisionLabel,
  pluralize,
  roleLabelOrSystem,
  workPackageStatusVisual,
} from './statusHelpers'

interface EvidenceSlide {
  item: EvidenceItemRead
  requirementCode: string
  requirementLabel: string
  requirementDescription?: string | null
  photoGuidance?: string | null
  isRequired: boolean
}

export interface HumanInspectionPanelProps {
  projectId: string
  isProjectActive: boolean
  myRoleCode: RoleCode
  selectedWorkPackage: WorkPackageRead
  hideTimeline?: boolean
  hidePackageHeader?: boolean
  onOpenWorkPackage?: (nextWorkPackageId: string) => void
}

export interface InspectionTimelinePanelProps {
  projectId: string
  workPackageId: string
  workZoneId?: string
  contractorId?: string
}

function readableTimelineKind(recordKind: string): string {
  switch (recordKind) {
    case 'HUMAN_DECISION':
      return 'Human decision'
    case 'EVIDENCE_SUBMISSION':
      return 'Evidence submission'
    case 'WORK_PACKAGE_OPERATION':
      return 'Operation'
    default:
      return 'Audit record'
  }
}

export function InspectionTimelinePanel({
  projectId,
  workPackageId,
  workZoneId,
  contractorId,
}: InspectionTimelinePanelProps) {
  const timelineQuery = useQuery({
    queryKey: ['work-package-inspection-timeline', projectId, workPackageId],
    queryFn: () => workPackageApi.getInspectionTimeline(projectId, workPackageId),
    enabled: Boolean(projectId && workPackageId),
  })

  return (
    <div role="region" aria-label="Chronological inspection timeline">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
          Inspection Timeline (Read-Only)
        </p>
        {timelineQuery.data && (
          <span className="tabular-nums-mono text-[12px] text-graphite-700">
            {timelineQuery.data.total_cycles} cycle(s) ·{' '}
            {timelineQuery.data.timeline.length} event(s)
          </span>
        )}
      </div>

      {timelineQuery.isPending && (
        <p role="status" className="mt-1.5 text-[12px] text-graphite-700">
          Loading chronological inspection timeline...
        </p>
      )}

      {timelineQuery.isError && (
        <Alert
          role="alert"
          className="mt-1.5 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2 text-[12px] text-hazard-crimson-700"
        >
          Unable to load inspection timeline.
        </Alert>
      )}

      {!timelineQuery.isPending &&
        !timelineQuery.isError &&
        (timelineQuery.data?.timeline.length ?? 0) === 0 && (
          <p className="mt-1.5 text-[12px] text-graphite-700">
            No persisted inspection timeline events recorded yet.
          </p>
        )}

      {!timelineQuery.isPending &&
        !timelineQuery.isError &&
        timelineQuery.data &&
        timelineQuery.data.timeline.length > 0 && (
          <ol className="mt-2 flex flex-col gap-1.5">
            {timelineQuery.data.timeline.map((entry) => {
              const kindBadge =
                entry.record_kind === 'HUMAN_DECISION'
                  ? entry.new_status === 'ACCEPTED'
                    ? 'border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700'
                    : 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
                  : entry.record_kind === 'EVIDENCE_SUBMISSION'
                    ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                    : 'border-line-300 bg-drafting-0 text-graphite-700'
              const kindLabel = readableTimelineKind(entry.record_kind)
              return (
                <li
                  key={entry.entry_id}
                  className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12.5px] text-graphite-900"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge
                        className={`inline-block rounded-badge border px-1.5 py-0.5 text-xs font-semibold ${kindBadge}`}
                      >
                        {kindLabel}
                      </Badge>
                      {entry.submission_number !== null && (
                        <Badge className="rounded-badge border border-line-300 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-xs font-semibold text-graphite-700">
                          Cycle #{entry.submission_number}
                        </Badge>
                      )}
                    </div>
                    <time dateTime={entry.occurred_at} className="tabular-nums-mono text-[12px] text-graphite-700">
                      {formatAppDateTime(entry.occurred_at)}
                    </time>
                  </div>
                  <p className="mt-1.5 text-[13px] font-semibold text-graphite-900">
                    {entry.title}
                  </p>
                  <p className="mt-0.5 text-graphite-700">{entry.description}</p>
                  <p className="mt-1 text-[12px] text-graphite-700">
                    By {entry.actor_display_name ?? 'System / Unavailable'}
                    {entry.actor_role_code ? ` · ${roleLabelOrSystem(entry.actor_role_code)}` : ''}
                  </p>
                  {entry.reason && (
                    <p className="mt-1 text-[12px] font-medium text-hazard-crimson-700">
                      Correction reason: {entry.reason}
                    </p>
                  )}
                  {entry.comments && (
                    <p className="mt-0.5 text-[12px] text-graphite-700">Notes: {entry.comments}</p>
                  )}
                </li>
              )
            })}
          </ol>
        )}

      {!timelineQuery.isPending && !timelineQuery.isError && timelineQuery.data && (
        <details className="mt-3 rounded-control border border-line-200 bg-paper-100 px-3 py-2 text-[12px] text-graphite-700">
          <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
            Technical audit details
          </summary>
          <div className="mt-2 space-y-1.5 border-t border-line-200 pt-2 tabular-nums-mono text-xs">
            <p>
              Package ID: {workPackageId}
              {workZoneId ? ` · Zone ID: ${workZoneId}` : ''}
              {contractorId ? ` · Contractor ID: ${contractorId}` : ''}
            </p>
            {timelineQuery.data.active_submission_id && (
              <p>Active submission ID: {timelineQuery.data.active_submission_id}</p>
            )}
            {timelineQuery.data.timeline.length > 0 && (
              <ul className="space-y-0.5 text-graphite-600">
                {timelineQuery.data.timeline.map((entry) => (
                  <li key={`tech-${entry.entry_id}`}>
                    {entry.stage_code} · entry={entry.entry_id}
                    {entry.submission_id ? ` · sub=${entry.submission_id}` : ''}
                    {entry.audit_event_id ? ` · audit=${entry.audit_event_id}` : ''}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </details>
      )}
    </div>
  )
}

function formatBytes(sizeBytes: number): string {
  if (sizeBytes >= 1024 * 1024) {
    return `${(sizeBytes / (1024 * 1024)).toFixed(2)} MB`
  }
  if (sizeBytes >= 1024) {
    return `${(sizeBytes / 1024).toFixed(1)} KB`
  }
  return `${sizeBytes} B`
}

export function HumanInspectionPanel({
  projectId,
  isProjectActive,
  myRoleCode,
  selectedWorkPackage,
  hideTimeline = false,
  hidePackageHeader = false,
  onOpenWorkPackage,
}: HumanInspectionPanelProps) {
  const headingId = useId()
  const outcomeLegendId = useId()
  const reasonInputId = useId()
  const remarksInputId = useId()
  const confirmDialogTitleId = useId()
  const fullViewTitleId = useId()
  const queryClient = useQueryClient()

  const wpId = selectedWorkPackage.id
  const [activeSlideIndex, setActiveSlideIndex] = useState(0)
  const [selectedCycleId, setSelectedCycleId] = useState<string | null>(null)
  const [viewerMode, setViewerMode] = useState<'photo' | 'map'>('photo')
  const [fullViewOpen, setFullViewOpen] = useState(false)

  const [selectedOutcome, setSelectedOutcome] = useState<HumanDecisionOutcome | null>(null)
  const outcomeGroupRef = useRef<HTMLFieldSetElement>(null)
  const [reworkReasonText, setReworkReasonText] = useState('')
  const [inspectionComments, setInspectionComments] = useState('')
  const [clientValidationError, setClientValidationError] = useState<string | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)

  const [decisionSuccess, setDecisionSuccess] =
    useState<WorkPackageInspectionDecisionResponse | null>(null)
  const [decisionApiError, setDecisionApiError] = useState<ApiError | null>(null)
  const [decisionGenericError, setDecisionGenericError] = useState<string | null>(null)

  const confirmDialogRef = useRef<HTMLDialogElement>(null)
  const fullViewDialogRef = useRef<HTMLDialogElement>(null)

  const checklistQuery = useQuery({
    queryKey: ['work-package-evidence-checklist', projectId, wpId],
    queryFn: () => workPackageApi.getEvidenceChecklist(projectId, wpId),
    enabled: Boolean(projectId && wpId),
  })

  const decisionsQuery = useQuery({
    queryKey: ['work-package-human-decisions', projectId, wpId],
    queryFn: () => workPackageApi.getInspectionDecisions(projectId, wpId),
    enabled: Boolean(projectId && wpId),
  })

  const historyQuery = useQuery({
    queryKey: ['work-package-evidence-history', projectId, wpId],
    queryFn: () => workPackageApi.getSubmissionHistory(projectId, wpId),
    enabled: Boolean(projectId && wpId),
  })

  const aiSummaryQuery = useQuery({
    queryKey: ['work-package-ai-screening', projectId, wpId],
    queryFn: () => workPackageApi.getWorkPackageAIScreeningSummary(projectId, wpId),
    enabled: Boolean(projectId && wpId),
    retry: false,
    refetchInterval: (query) => (query.state.data?.has_pending_runs ? 2500 : false),
  })

  const aiSummaryByEvidenceId = useMemo(() => {
    const map = new Map<string, WorkPackageEvidenceAISummaryItem>()
    for (const item of aiSummaryQuery.data?.items ?? []) {
      map.set(item.evidence_id, item)
    }
    return map
  }, [aiSummaryQuery.data?.items])

  const assignedWorkZoneQuery = useQuery({
    queryKey: [
      'work-zone',
      projectId,
      selectedWorkPackage.work_zone_id,
      selectedWorkPackage.assigned_zone_mode ?? null,
    ],
    queryFn: () =>
      selectedWorkPackage.assigned_zone_mode
        ? workZoneApi.get(
            projectId,
            selectedWorkPackage.work_zone_id,
            selectedWorkPackage.assigned_zone_mode,
          )
        : workZoneApi.get(projectId, selectedWorkPackage.work_zone_id),
    enabled: Boolean(projectId && selectedWorkPackage.work_zone_id) && viewerMode === 'map',
  })

  const cycles = useMemo(() => historyQuery.data?.submissions ?? [], [historyQuery.data])
  const selectedCycle = useMemo(() => {
    if (cycles.length === 0) {
      return null
    }
    if (selectedCycleId) {
      const matched = cycles.find((c) => c.submission_id === selectedCycleId)
      if (matched) {
        return matched
      }
    }
    return cycles[cycles.length - 1]
  }, [cycles, selectedCycleId])

  const slides: EvidenceSlide[] = useMemo(() => {
    const reqById = new Map(
      (checklistQuery.data?.items ?? []).map((row) => [row.requirement_id, row]),
    )
    if (selectedCycle) {
      return selectedCycle.evidence_items.map((item) => {
        const req = reqById.get(item.requirement_id)
        return {
          item,
          requirementCode: item.requirement_code,
          requirementLabel: item.requirement_label,
          requirementDescription: req?.description ?? null,
          photoGuidance: req?.photo_guidance ?? null,
          isRequired: item.is_required,
        }
      })
    }
    const checklist = checklistQuery.data
    if (!checklist) {
      return []
    }
    const collected: EvidenceSlide[] = []
    for (const row of checklist.items) {
      for (const item of row.evidence_items) {
        collected.push({
          item,
          requirementCode: row.code,
          requirementLabel: row.label,
          requirementDescription: row.description ?? null,
          photoGuidance: row.photo_guidance ?? null,
          isRequired: row.is_required,
        })
      }
    }
    return collected
  }, [selectedCycle, checklistQuery.data])

  const nextPendingQueueQuery = useQuery({
    queryKey: ['work-packages', projectId, 'NEXT_PENDING_INSPECTION', wpId],
    queryFn: () => workPackageApi.listWorkPackages(projectId, { status: 'UNDER_INSPECTION', limit: 10 }),
    enabled: Boolean(
      projectId && decisionSuccess && myRoleCode === 'QUALITY_INSPECTOR' && onOpenWorkPackage,
    ),
  })
  const nextPendingPackage = useMemo(
    () => (nextPendingQueueQuery.data?.items ?? []).find((pkg) => pkg.id !== wpId) ?? null,
    [nextPendingQueueQuery.data, wpId],
  )

  const boundedIndex =
    slides.length === 0 ? 0 : Math.min(Math.max(activeSlideIndex, 0), slides.length - 1)
  const activeSlide = slides[boundedIndex] ?? null
  const activeEvidenceId = activeSlide?.item.id ?? null

  const mapEvidenceItems = useMemo(
    () =>
      slides.map((slide, idx) => ({
        item: slide.item,
        requirementCode: slide.requirementCode,
        requirementLabel: slide.requirementLabel,
        slideIndex: idx,
      })),
    [slides],
  )

  const photoQuery = useQuery({
    queryKey: ['evidence-content-blob', projectId, activeEvidenceId],
    queryFn: () => workPackageApi.downloadEvidenceContent(projectId, activeEvidenceId ?? ''),
    enabled: Boolean(projectId && activeEvidenceId),
    gcTime: 0,
  })

  const previewBlobUrl = useMemo(
    () => (photoQuery.data ? URL.createObjectURL(photoQuery.data) : null),
    [photoQuery.data],
  )
  const previewLoading = Boolean(activeEvidenceId && photoQuery.isPending)
  const previewError = photoQuery.isError
    ? photoQuery.error instanceof ApiError
      ? `${photoQuery.error.code}: ${photoQuery.error.message}`
      : 'Unable to load authenticated evidence image.'
    : null

  useEffect(() => {
    return () => {
      if (previewBlobUrl) {
        URL.revokeObjectURL(previewBlobUrl)
      }
    }
  }, [previewBlobUrl])

  useEffect(() => {
    const dialog = confirmDialogRef.current
    if (!dialog) {
      return
    }
    if (confirmOpen) {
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
  }, [confirmOpen])

  useEffect(() => {
    const dialog = fullViewDialogRef.current
    if (!dialog) {
      return
    }
    if (fullViewOpen && activeSlide) {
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
  }, [fullViewOpen, activeSlide])

  function invalidateInspectionQueries() {
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package', projectId, wpId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-readiness', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-dependencies', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-impact-graph', projectId] })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-evidence-checklist', projectId, wpId],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-human-decisions', projectId, wpId],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-evidence-history', projectId, wpId],
    })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-inspection-timeline', projectId, wpId],
    })
    void queryClient.invalidateQueries({ queryKey: ['project-audit-events', projectId] })
  }

  function buildDecisionPayload(): {
    payload: {
      decision: HumanDecisionOutcome
      comments: string | null
      rework_reasons: string[] | null
    } | null
    error: string | null
  } {
    if (selectedOutcome === null) {
      return {
        payload: null,
        error: 'Select Accept completed work or Request corrections before recording an inspection decision.',
      }
    }
    const trimmedComments = inspectionComments.trim() || null
    if (selectedOutcome === 'ACCEPTED') {
      return {
        payload: {
          decision: 'ACCEPTED',
          comments: trimmedComments,
          rework_reasons: null,
        },
        error: null,
      }
    }
    const reasons = reworkReasonText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => line.length > 0)
    const combinedLen =
      reasons.reduce((acc, item) => acc + item.length, 0) + (trimmedComments?.length ?? 0)
    if (reasons.length === 0 && trimmedComments === null) {
      return {
        payload: { decision: 'REWORK_REQUIRED', comments: null, rework_reasons: [] },
        error: 'Enter a clear rework reason or defect explanation before recording REWORK_REQUIRED.',
      }
    }
    if (combinedLen < 5) {
      return {
        payload: { decision: 'REWORK_REQUIRED', comments: trimmedComments, rework_reasons: reasons },
        error: 'Rework reason must be at least 5 characters explaining the defect found.',
      }
    }
    return {
      payload: {
        decision: 'REWORK_REQUIRED',
        comments: trimmedComments,
        rework_reasons: reasons.length > 0 ? reasons : null,
      },
      error: null,
    }
  }

  const decisionMutation = useMutation({
    mutationFn: () => {
      const { payload } = buildDecisionPayload()
      if (!payload) {
        return Promise.reject(
          new Error(
            'Select Accept completed work or Request corrections before recording an inspection decision.',
          ),
        )
      }
      return workPackageApi.recordInspectionDecision(projectId, wpId, payload)
    },
    onMutate: () => {
      setClientValidationError(null)
      setDecisionApiError(null)
      setDecisionGenericError(null)
    },
    onSuccess: (response) => {
      setConfirmOpen(false)
      setDecisionSuccess(response)
      invalidateInspectionQueries()
    },
    onError: (err: unknown) => {
      setConfirmOpen(false)
      setDecisionSuccess(null)
      if (err instanceof ApiError) {
        setDecisionApiError(err)
        setDecisionGenericError(null)
        if (err.status === 409) {
          invalidateInspectionQueries()
        }
      } else {
        setDecisionApiError(null)
        setDecisionGenericError('Unable to record human inspection decision. Please retry.')
      }
    },
  })

  const canReEvaluateGeofence =
    isProjectActive &&
    (myRoleCode === 'QUALITY_INSPECTOR' || myRoleCode === 'PROJECT_ADMINISTRATOR')

  const reEvaluateGeofenceMutation = useMutation({
    mutationFn: (evidenceId: string) =>
      workPackageApi.reEvaluateEvidenceGeofence(projectId, evidenceId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ['work-package-evidence-checklist', projectId, wpId],
      })
      void queryClient.invalidateQueries({
        queryKey: ['work-package-evidence-history', projectId, wpId],
      })
      void queryClient.invalidateQueries({
        queryKey: ['project-audit-events', projectId],
      })
    },
  })

  const statusBadge = workPackageStatusVisual(selectedWorkPackage.status)
  const previous = cycles.find(c => c.submission_id === selectedCycle?.supersedes_submission_id)
  const latestCycle = cycles.length > 0 ? cycles[cycles.length - 1] : null
  const isViewingHistoricalCycle =
    Boolean(selectedCycle && latestCycle && selectedCycle.submission_id !== latestCycle.submission_id)
  const fallbackDecision =
    !historyQuery.isPending && !historyQuery.isError && cycles.length === 0
      ? (decisionsQuery.data?.latest_decision ?? null)
      : null
  const latestDecision = selectedCycle
    ? decisionSuccess?.human_decision &&
      decisionSuccess.human_decision.submission_id === selectedCycle.submission_id
      ? decisionSuccess.human_decision
      : selectedCycle.human_decision
    : (decisionSuccess?.human_decision ?? fallbackDecision)
  const checklist = checklistQuery.data
  const isInspectorEditable =
    isProjectActive &&
    myRoleCode === 'QUALITY_INSPECTOR' &&
    selectedWorkPackage.status === 'UNDER_INSPECTION' &&
    !isViewingHistoricalCycle

  function handleOpenConfirm() {
    setDecisionSuccess(null)
    setDecisionApiError(null)
    setDecisionGenericError(null)
    const { error } = buildDecisionPayload()
    if (error) {
      setClientValidationError(error)
      return
    }
    setClientValidationError(null)
    setConfirmOpen(true)
  }

  const draftPreview = buildDecisionPayload().payload

  return (
    <section
      aria-labelledby={headingId}
      className="atlas-panel flex flex-col gap-3 rounded-record border border-line-300 bg-drafting-0 p-4"
    >
      {hidePackageHeader ? (
        <h2 id={headingId} className="visually-hidden">
          Quality Inspection — {selectedWorkPackage.title}
        </h2>
      ) : (
        <>
          <div className="section-label"><span>04</span>Quality inspection</div>
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-200 pb-3">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                Evidence Review &amp; Quality Sign-Off Split-Pane
              </p>
              <h2 id={headingId} className="text-[18px] font-semibold text-graphite-900">
                {selectedWorkPackage.title}
              </h2>
              <p className="mt-0.5 text-[12px] text-graphite-700">
                {selectedWorkPackage.activity_name} · {selectedWorkPackage.contractor_name} ·{' '}
                {formatAppDateTime(selectedWorkPackage.planned_start_at)}
              </p>
              <TechnicalDetails label="Technical work-package ID" className="mt-1.5">
                <p className="tabular-nums-mono text-xs text-graphite-700">
                  Work Package ID: {selectedWorkPackage.id} · Activity Code:{' '}
                  {selectedWorkPackage.activity_code}
                </p>
              </TechnicalDetails>
            </div>
            <Badge
              className={`inline-block rounded-badge border px-2 py-0.5 tabular-nums-mono text-[12px] font-semibold ${statusBadge.classes}`}
            >
              {statusBadge.prefix}: {statusBadge.label}
            </Badge>
          </div>
        </>
      )}

      {historyQuery.isError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12px] text-hazard-crimson-700"
        >
          Unable to load submission cycle history. Historical cycles may be temporarily unavailable.
        </Alert>
      )}

      {/* Chronological Submission Cycle Selector (multi-cycle rework lineage) */}
      {cycles.length > 0 && (
        <div
          aria-label="Submission cycles"
          className="flex flex-wrap items-center gap-2 rounded-control border border-line-200 bg-paper-100 p-2.5"
        >
          <span className="text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
            Submission History:
          </span>
          {cycles.map((cycle) => {
            const isSelectedCycle = selectedCycle?.submission_id === cycle.submission_id
            const decisionTag = cycle.human_decision
              ? ` · ${humanInspectionDecisionLabel(cycle.human_decision.decision)}`
              : ''
            return (
              <Button
                key={cycle.submission_id}
                type="button"
                aria-pressed={isSelectedCycle}
                onClick={() => {
                  setSelectedCycleId(cycle.submission_id)
                  setActiveSlideIndex(0)
                }}
                className={[
                  'inline-flex min-h-11 items-center rounded-control border px-2.5 text-[12px] font-semibold lg:min-h-8',
                  isSelectedCycle
                    ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                    : cycle.status === 'SUPERSEDED'
                      ? 'border-line-300 bg-survey-50 text-graphite-700 hover:bg-drafting-0'
                      : 'border-line-300 bg-drafting-0 text-graphite-900 hover:bg-survey-50',
                ].join(' ')}
              >
                Submission #{cycle.submission_number} ·{' '}
                {evidenceSubmissionStatusLabel(cycle.status)}
                {decisionTag}
              </Button>
            )
          })}
        </div>
      )}

      {/* Responsive Split-Pane: Left = Original Evidence Canvas, Right = Human Inspection Ledger */}
      <div className="inspection-layout">
        {/* A. Original Evidence Canvas + Map Toggle */}
        <div
          role="region"
          aria-label="Submitted evidence viewer"
          className="flex min-w-0 flex-col gap-3 rounded-control border border-line-300 bg-survey-50 p-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-[13px] font-semibold text-graphite-900">
                Evidence Review
              </h3>
              <p className="text-[12px] text-graphite-700">
                Submitted photographs and location validation
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {slides.length > 0 && (
                <span className="tabular-nums-mono text-[12px] font-semibold text-graphite-900">
                  Photo {boundedIndex + 1} of {slides.length}
                </span>
              )}
              <div
                role="group"
                aria-label="Evidence display mode"
                className="inline-flex rounded-control border border-line-300 bg-drafting-0 p-0.5"
              >
                <Button
                  type="button"
                  size="compact"
                  aria-pressed={viewerMode === 'photo'}
                  onClick={() => setViewerMode('photo')}
                  variant={viewerMode === 'photo' ? 'primary' : 'quiet'}
                  className="border-0"
                >
                  Evidence Photo
                </Button>
                <Button
                  type="button"
                  size="compact"
                  aria-pressed={viewerMode === 'map'}
                  onClick={() => setViewerMode('map')}
                  variant={viewerMode === 'map' ? 'primary' : 'quiet'}
                  className="border-0"
                >
                  Zone Map
                </Button>
              </div>
            </div>
          </div>

          {checklistQuery.isPending && (
            <Alert
              role="status"
              className="rounded-control border border-line-200 bg-drafting-0 p-6 text-center text-[13px] text-graphite-700"
            >
              Loading submitted evidence photographs...
            </Alert>
          )}

          {checklistQuery.isError && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
            >
              Unable to load submitted evidence checklist.
            </Alert>
          )}

          {!checklistQuery.isPending && !checklistQuery.isError && slides.length === 0 && (
            <div className="rounded-control border border-line-200 bg-drafting-0 p-6 text-center text-[13px] text-graphite-700">
              No stored evidence photographs found for this submission cycle.
            </div>
          )}

          {viewerMode === 'photo' && activeSlide && (
            <>
              <div className="rounded-control border border-line-300 bg-drafting-0 p-2.5">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
                  <div>
                    <p className="text-[13px] font-semibold text-graphite-900">
                      {activeSlide.requirementLabel}
                    </p>
                    <p className="text-[12px] text-graphite-700">
                      Submission #
                      {selectedCycle?.submission_number ?? checklist?.active_submission_number ?? 1}{' '}
                      (
                      {evidenceSubmissionStatusLabel(
                        selectedCycle?.status ?? checklist?.active_submission_status ?? 'SUBMITTED',
                      )}
                      )
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="compact"
                    disabled={!previewBlobUrl || previewLoading}
                    onClick={() => setFullViewOpen(true)}
                    variant="outline"
                    className="min-h-11 sm:min-h-9"
                  >
                    Open full-size original
                  </Button>
                </div>

                {previewLoading && (
                  <Alert
                    role="status"
                    className="flex min-h-[260px] items-center justify-center rounded-control bg-paper-100 p-4 text-[13px] text-graphite-700"
                  >
                    Fetching authenticated image and verifying SHA-256 checksum...
                  </Alert>
                )}

                {previewError && (
                  <Alert
                    role="alert"
                    className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
                  >
                    {previewError}
                  </Alert>
                )}

                {previous && selectedCycle && !isViewingHistoricalCycle && previewBlobUrl && !previewError && (
                  <CycleComparison key={activeSlide.item.id} previous={previous} projectId={projectId}
                    current={selectedCycle} currentUrl={previewBlobUrl} currentLabel={activeSlide.requirementLabel} />
                )}
                {previewBlobUrl && !previewLoading && !previewError && (
                  <div className="photo-canvas flex min-h-[220px] items-center justify-center overflow-hidden rounded-control border border-line-200 p-2 sm:min-h-[260px]">
                    <img
                      key={activeSlide.item.id}
                      src={previewBlobUrl}
                      alt={`${activeSlide.requirementLabel}: ${activeSlide.item.original_filename}`}
                      className="max-h-[340px] w-full object-contain sm:max-h-[440px] sm:w-auto"
                    />
                  </div>
                )}

                <div className="mt-2.5 rounded-control border border-line-200 bg-survey-50 px-3 py-2 text-[12px]">
                  <span className="block truncate font-semibold text-graphite-900">
                    {activeSlide.item.original_filename}
                  </span>
                </div>

                {(activeSlide.requirementDescription || activeSlide.photoGuidance) && (
                  <div className="mt-2 rounded-control border border-survey-blue-700/25 bg-survey-50 p-2.5 text-[12px] text-graphite-900">
                    <p className="font-semibold text-graphite-900">
                      Checklist Requirement · {activeSlide.isRequired ? 'Mandatory' : 'Optional'}
                    </p>
                    {activeSlide.requirementDescription && (
                      <p className="mt-1 text-graphite-700">{activeSlide.requirementDescription}</p>
                    )}
                    {activeSlide.photoGuidance && (
                      <p className="mt-1 text-graphite-900">
                        <span className="font-semibold text-survey-blue-700">Photo guide: </span>
                        {activeSlide.photoGuidance}
                      </p>
                    )}
                  </div>
                )}

                <details className="mt-2 rounded-control border border-line-200 bg-paper-100 px-3 py-2 text-[12px]">
                  <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
                    Technical details (Dimensions, SHA-256 &amp; Uploader)
                  </summary>
                  <div className="mt-2 grid grid-cols-1 gap-1 border-t border-line-200 pt-2 tabular-nums-mono text-[12px] text-graphite-700 sm:grid-cols-2">
                    <p>
                      {activeSlide.item.content_type} · {activeSlide.item.width}×
                      {activeSlide.item.height}px · {formatBytes(activeSlide.item.size_bytes)}
                    </p>
                    <p>Uploaded: {formatAppDateTime(activeSlide.item.uploaded_at)}</p>
                    <p className="truncate">Uploader: {activeSlide.item.uploaded_by}</p>
                    <p className="truncate sm:col-span-2">
                      SHA-256: {activeSlide.item.sha256}
                    </p>
                  </div>
                </details>
              </div>

              {/* Navigation between multiple photographs */}
              <div className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
                <div className="flex w-full items-center gap-2 sm:w-auto">
                  <Button
                    type="button"
                    disabled={boundedIndex <= 0}
                    onClick={() => setActiveSlideIndex((i) => Math.max(0, i - 1))}
                    variant="secondary"
                    className="min-h-11 flex-1 sm:flex-initial"
                  >
                    Previous photo
                  </Button>
                  <Button
                    type="button"
                    disabled={boundedIndex >= slides.length - 1}
                    onClick={() =>
                      setActiveSlideIndex((i) => Math.min(slides.length - 1, i + 1))
                    }
                    variant="secondary"
                    className="min-h-11 flex-1 sm:flex-initial"
                  >
                    Next photo
                  </Button>
                </div>

                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Evidence items">
                  {slides.map((slide, idx) => {
                    const isCurrent = idx === boundedIndex
                    const slideAi = aiSummaryByEvidenceId.get(slide.item.id)?.latest_finding
                    const issueHits =
                      slideAi?.status === 'COMPLETED'
                        ? slideAi.criterion_findings.filter((f) => f.outcome === 'VISIBLE_ISSUE')
                            .length
                        : 0
                    const photoStatusHint =
                      slideAi?.status === 'PENDING'
                        ? ' · Checking…'
                        : slideAi?.status === 'FAILED'
                          ? ' · Incomplete'
                          : issueHits > 0
                            ? ` · ${pluralize(issueHits, 'potential issue')}`
                            : ''
                    return (
                      <Button
                        key={slide.item.id}
                        type="button"
                        aria-pressed={isCurrent}
                        title={slide.requirementLabel}
                        onClick={() => setActiveSlideIndex(idx)}
                        className={[
                          'inline-flex min-h-11 items-center rounded-control border px-2.5 text-[12px] font-semibold lg:min-h-8',
                          isCurrent
                            ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                            : 'border-line-300 bg-drafting-0 text-graphite-900 hover:bg-survey-50',
                        ].join(' ')}
                      >
                        {idx + 1}. {slide.requirementLabel}
                        {photoStatusHint}
                      </Button>
                    )
                  })}
                </div>
              </div>
            </>
          )}

          {reEvaluateGeofenceMutation.isError && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[12.5px] text-hazard-crimson-700"
            >
              {reEvaluateGeofenceMutation.error instanceof ApiError
                ? `${reEvaluateGeofenceMutation.error.code}: ${reEvaluateGeofenceMutation.error.message}`
                : 'Unable to re-evaluate geofence status.'}
            </Alert>
          )}

          {viewerMode === 'map' && !checklistQuery.isPending && !checklistQuery.isError && (
            <EvidenceLocationMap
              assignedZone={assignedWorkZoneQuery.data ?? null}
              assignedZoneLoading={assignedWorkZoneQuery.isPending}
              assignedZoneError={
                assignedWorkZoneQuery.isError
                  ? assignedWorkZoneQuery.error instanceof ApiError
                    ? `${assignedWorkZoneQuery.error.code}: ${assignedWorkZoneQuery.error.message}`
                    : 'Unable to load assigned work-zone geometry.'
                  : null
              }
              onRetryZone={() => void assignedWorkZoneQuery.refetch()}
              evidenceItems={mapEvidenceItems}
              selectedEvidenceId={activeEvidenceId}
              onSelectEvidence={(evidenceId) => {
                const idx = slides.findIndex((slide) => slide.item.id === evidenceId)
                if (idx >= 0) {
                  setActiveSlideIndex(idx)
                }
              }}
              onOpenFullPreview={(evidenceId) => {
                const idx = slides.findIndex((slide) => slide.item.id === evidenceId)
                if (idx >= 0) {
                  setActiveSlideIndex(idx)
                }
                setViewerMode('photo')
                setFullViewOpen(true)
              }}
            />
          )}
        </div>

        {/* B. Right Sticky Column: 1. Summary -> 2. AI Status -> 3. Plain Findings -> 4. Additional Verification -> 5. Human Decision */}
        <div className="inspection-decision-column flex flex-col gap-3">
          {/* 1. Submission & evidence completeness summary */}
          {isViewingHistoricalCycle && selectedCycle ? (
            <div className="rounded-control border border-line-300 bg-drafting-0 px-3.5 py-2.5 text-[12px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-graphite-900">
                  Submission #{selectedCycle.submission_number} ·{' '}
                  {evidenceSubmissionStatusLabel(selectedCycle.status)}
                </span>
                <span className="tabular-nums-mono font-semibold text-graphite-700">
                  {pluralize(selectedCycle.evidence_items.length, 'photo')} submitted
                </span>
              </div>
              <p className="mt-0.5 text-[12px] text-graphite-700">
                Read-only historical record
                {checklist ? ` (Active: Submission #${checklist.active_submission_number ?? 1})` : ''}
              </p>
            </div>
          ) : (
            checklist && (
              <div className="rounded-control border border-line-300 bg-drafting-0 px-3.5 py-2.5 text-[12px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-graphite-900">
                    Submission #{selectedCycle?.submission_number ?? checklist.active_submission_number ?? 1} ·{' '}
                    {evidenceSubmissionStatusLabel(
                      selectedCycle?.status ?? checklist.active_submission_status ?? 'SUBMITTED',
                    )}
                  </span>
                  <span className="tabular-nums-mono font-semibold text-survey-blue-700">
                    {checklist.mandatory_satisfied} of {checklist.mandatory_total} required photos ({checklist.completeness_percent}%)
                  </span>
                </div>
                <div
                  className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-survey-50"
                  role="progressbar"
                  aria-label="Required evidence submitted"
                  aria-valuenow={checklist.completeness_percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <div
                    className="h-full bg-survey-blue-700"
                    style={{ width: `${Math.min(100, Math.max(0, checklist.completeness_percent))}%` }}
                  />
                </div>
              </div>
            )
          )}

          {/* 2–4. AI screening status, plain-language findings, and Additional verification required */}
          <AIScreeningPanel
            key={activeEvidenceId ?? 'no-evidence'}
            projectId={projectId}
            isProjectActive={isProjectActive}
            myRoleCode={myRoleCode}
            evidence={activeSlide?.item ?? null}
            workPackageId={wpId}
            workPackageStatus={selectedWorkPackage.status}
            requirementCode={activeSlide?.requirementCode ?? null}
            requirementLabel={activeSlide?.requirementLabel ?? null}
            compactWhenDisabled
          />

          {activeSlide && (
            <section aria-label="Location and geofence verification"
              data-geofence-status={activeSlide.item.geofence?.geofence_status ?? 'NOT_CHECKED'}
              className="rounded-record border border-line-300 bg-drafting-0 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">Location &amp; Geofence Verification</h3>
                <span className="text-sm text-graphite-700">Separate from AI</span>
              </div>
              <CaptureSummary item={activeSlide.item} />
              {!activeSlide.item.location && !activeSlide.item.geofence
                ? <p className="mt-2 text-sm text-graphite-700">Location not provided</p>
                : <EvidenceLocationSummary
                    location={activeSlide.item.location}
                    geofence={activeSlide.item.geofence}
                    captureChannel={activeSlide.item.capture?.channel}
                  />}
              {canReEvaluateGeofence && (activeSlide.item.geofence ||
                (activeSlide.item.location?.latitude != null && activeSlide.item.location.longitude != null)) && (
                <Button type="button" variant="secondary" className="mt-3"
                  disabled={reEvaluateGeofenceMutation.isPending}
                  onClick={() => reEvaluateGeofenceMutation.mutate(activeSlide.item.id)}>
                  {reEvaluateGeofenceMutation.isPending ? 'Re-evaluating…' : 'Re-evaluate'}
                </Button>
              )}
            </section>
          )}

          {/* 5. Human Inspection Decision */}
          <div
            role="region"
            aria-label="Human inspection decision ledger"
            className="flex flex-col gap-3 rounded-control border border-graphite-900/80 bg-drafting-0 p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2">
              <h3 className="text-[13px] font-semibold uppercase tracking-wide text-graphite-900">
                HUMAN INSPECTION DECISION
              </h3>
              <Badge className="rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 text-xs font-semibold text-graphite-700">
                Quality Inspector only
              </Badge>
            </div>

            {decisionSuccess && (
              <Alert
                role="status"
                className={[
                  'rounded-control border p-3 text-[12px]',
                  decisionSuccess.status === 'ACCEPTED'
                    ? 'border-approval-pine-700 bg-approval-pine-100 text-graphite-900'
                    : 'border-hazard-crimson-700 bg-hazard-crimson-100 text-graphite-900',
                ].join(' ')}
              >
                <p className="font-semibold">
                  Decision saved: {auditStatusLabel(decisionSuccess.status)} at{' '}
                  {formatAppDateTime(decisionSuccess.transitioned_at)}.
                </p>
                {decisionSuccess.downstream_readiness_updated.length > 0 && (
                  <p className="mt-1 text-[12px] text-graphite-700">
                    {pluralize(
                      decisionSuccess.downstream_readiness_updated.length,
                      'dependent work package',
                    )}{' '}
                    updated (
                    {decisionSuccess.downstream_readiness_updated
                      .map((item) => auditStatusLabel(item.status))
                      .join(', ')}
                    ).
                  </p>
                )}
                {nextPendingPackage && onOpenWorkPackage && (
                  <div className="mt-2.5">
                    <Button
                      type="button"
                      size="compact"
                      variant="primary"
                      onClick={() => onOpenWorkPackage(nextPendingPackage.id)}
                    >
                      Next pending inspection: {nextPendingPackage.title}
                    </Button>
                  </div>
                )}
              </Alert>
            )}

            {(decisionApiError || decisionGenericError || clientValidationError) && (
              <Alert
                role="alert"
                className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
              >
                {clientValidationError ? (
                  <p className="font-medium text-graphite-900">{clientValidationError}</p>
                ) : decisionApiError ? (
                  <p className="font-medium text-graphite-900">{decisionApiError.message}</p>
                ) : (
                  <p>{decisionGenericError}</p>
                )}
              </Alert>
            )}

            {/* Persisted Human Decision Ledger Readout */}
            {decisionsQuery.isPending && (
              <Alert
                role="status"
                className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12px] text-graphite-700"
              >
                Loading recorded inspection decision…
              </Alert>
            )}

            {decisionsQuery.isError && (
              <Alert
                role="alert"
                className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
              >
                Unable to load inspection decision history.
              </Alert>
            )}

            {latestDecision && (
              <div
                role="region"
                aria-label="Recorded human inspection decision"
                className={[
                  'rounded-control border p-3',
                  latestDecision.decision === 'ACCEPTED'
                    ? 'border-approval-pine-700 bg-approval-pine-100'
                    : 'border-hazard-crimson-700 bg-hazard-crimson-100',
                ].join(' ')}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge
                    className={[
                      'inline-block rounded-badge border px-2 py-0.5 text-[12px] font-semibold',
                      latestDecision.decision === 'ACCEPTED'
                        ? 'border-approval-pine-700 bg-drafting-0 text-approval-pine-700'
                        : 'border-hazard-crimson-700 bg-drafting-0 text-hazard-crimson-700',
                    ].join(' ')}
                  >
                    {latestDecision.decision === 'ACCEPTED'
                      ? 'Accepted'
                      : 'Corrections required'}
                  </Badge>
                  <span className="tabular-nums-mono text-[12px] text-graphite-700">
                    {formatAppDateTime(latestDecision.decided_at)}
                  </span>
                </div>

                <p className="mt-2 text-[12px] font-semibold text-graphite-900">
                  Inspector: {latestDecision.inspector_name}
                </p>
                <TechnicalDetails label="Decision reference" className="mt-1">
                  <p className="break-all tabular-nums-mono text-xs text-graphite-700">
                    Inspector ID: {latestDecision.inspector_id} · Evidence items:{' '}
                    {latestDecision.evidence_ids.length}
                  </p>
                </TechnicalDetails>

                {latestDecision.rework_reasons.length > 0 && (
                  <div className="mt-2">
                    <p className="text-[12px] font-semibold text-hazard-crimson-700">
                      Corrections requested
                    </p>
                    <ul className="mt-1 list-disc pl-4 text-[12px] text-graphite-900">
                      {latestDecision.rework_reasons.map((reason, idx) => (
                        <li key={`${idx}-${reason}`}>{reason}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {latestDecision.comments && (
                  <div className="mt-2 rounded-control border border-line-200 bg-drafting-0 p-2 text-[12px] text-graphite-900">
                    <span className="font-semibold">Remarks: </span>
                    {latestDecision.comments}
                  </div>
                )}
              </div>
            )}

            {/* Actionable Decision Form — STRICTLY for active QUALITY_INSPECTOR on UNDER_INSPECTION */}
            {isViewingHistoricalCycle && latestCycle && selectedCycle && (
              <div className="rounded-control border border-line-300 bg-paper-100 p-3 text-[12px] text-graphite-900">
                <p className="font-semibold">
                  Viewing earlier submission (#{selectedCycle.submission_number} ·{' '}
                  {evidenceSubmissionStatusLabel(selectedCycle.status)})
                </p>
                {selectedWorkPackage.status === 'UNDER_INSPECTION' && myRoleCode === 'QUALITY_INSPECTOR' && (
                  <Button
                    type="button"
                    onClick={() => {
                      setSelectedCycleId(latestCycle.submission_id)
                      setActiveSlideIndex(0)
                    }}
                    variant="outline"
                    className="mt-2"
                  >
                    Switch to active Submission #{latestCycle.submission_number}
                  </Button>
                )}
              </div>
            )}

            {isInspectorEditable ? (
              <div className="flex flex-col gap-3 border-t border-line-200 pt-3">
                <fieldset ref={outcomeGroupRef} className="flex flex-col gap-2">
                  <legend id={outcomeLegendId} className="text-[12.5px] font-semibold text-graphite-900">
                    Choose decision (required)
                  </legend>

                  <label className="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-control border border-line-300 bg-drafting-0 p-2.5 text-[13px] text-graphite-900 hover:bg-survey-50 has-[:checked]:border-survey-blue-700 has-[:checked]:bg-survey-blue-100/50">
                    <Input
                      type="radio"
                      name={`inspection-outcome-${wpId}`}
                      value="ACCEPTED"
                      checked={selectedOutcome === 'ACCEPTED'}
                      disabled={decisionMutation.isPending}
                      onChange={() => {
                        setSelectedOutcome('ACCEPTED')
                        setClientValidationError(null)
                      }}
                      className="mt-1 h-4 w-4 accent-survey-blue-700"
                    />
                    <span>
                      <span className="block font-semibold text-graphite-900">
                        Accept completed work
                      </span>
                      <span className="block text-[12px] text-graphite-700">
                        Final sign-off. Locks the record and unlocks dependent work packages.
                      </span>
                    </span>
                  </label>

                  <label className="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-control border border-line-300 bg-drafting-0 p-2.5 text-[13px] text-graphite-900 hover:bg-survey-50 has-[:checked]:border-hazard-crimson-700 has-[:checked]:bg-hazard-crimson-100/50">
                    <Input
                      type="radio"
                      name={`inspection-outcome-${wpId}`}
                      value="REWORK_REQUIRED"
                      checked={selectedOutcome === 'REWORK_REQUIRED'}
                      disabled={decisionMutation.isPending}
                      onChange={() => {
                        setSelectedOutcome('REWORK_REQUIRED')
                        setClientValidationError(null)
                      }}
                      className="mt-1 h-4 w-4 accent-hazard-crimson-700"
                    />
                    <span>
                      <span className="block font-semibold text-graphite-900">
                        Request corrections
                      </span>
                      <span className="block text-[12px] text-graphite-700">
                        Returns work for rework and requires fresh submitted evidence.
                      </span>
                    </span>
                  </label>
                </fieldset>

                {selectedOutcome === null && (
                  <p className="text-[12px] text-graphite-500">
                    Select an outcome above after reviewing the evidence and additional requirements.
                  </p>
                )}

                {selectedOutcome === 'REWORK_REQUIRED' && (
                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor={reasonInputId}
                      className="text-[12px] font-semibold text-hazard-crimson-700"
                    >
                      Rework Reason / Defect Findings (Required)
                    </label>
                    <Textarea
                      id={reasonInputId}
                      rows={3}
                      value={reworkReasonText}
                      disabled={decisionMutation.isPending}
                      placeholder="Describe specific defects or corrective actions required (one item per line)..."
                      onChange={(e) => {
                        setReworkReasonText(e.target.value)
                        if (clientValidationError) {
                          setClientValidationError(null)
                        }
                      }}
                      className="w-full rounded-control border border-line-300 bg-drafting-0 p-2 text-[13px] text-graphite-900"
                    />
                  </div>
                )}

                <div className="flex flex-col gap-1">
                  <label
                    htmlFor={remarksInputId}
                    className="text-[12px] font-semibold text-graphite-700"
                  >
                    Inspection Remarks {selectedOutcome === 'REWORK_REQUIRED' ? '(Optional additional note)' : '(Optional)'}
                  </label>
                  <Textarea
                    id={remarksInputId}
                    rows={2}
                    value={inspectionComments}
                    disabled={decisionMutation.isPending}
                    placeholder="Optional inspector notes for the permanent record..."
                    onChange={(e) => setInspectionComments(e.target.value)}
                    className="w-full rounded-control border border-line-300 bg-drafting-0 p-2 text-[13px] text-graphite-900"
                  />
                </div>

                <Button
                  type="button"
                  disabled={decisionMutation.isPending || selectedOutcome === null}
                  onClick={handleOpenConfirm}
                  className={[
                    'inline-flex min-h-12 w-full items-center justify-center rounded-control border px-4 text-[13.5px] font-semibold disabled:cursor-not-allowed disabled:opacity-50 lg:min-h-10',
                    selectedOutcome === null
                      ? 'border-line-300 bg-survey-50 text-graphite-700'
                      : selectedOutcome === 'ACCEPTED'
                        ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0 hover:bg-survey-blue-700/90'
                        : 'border-hazard-crimson-700 bg-hazard-crimson-700 text-drafting-0 hover:bg-hazard-crimson-700/90',
                  ].join(' ')}
                >
                  {decisionMutation.isPending
                    ? 'Recording decision...'
                    : 'Record inspection decision'}
                </Button>
              </div>
            ) : (
              <div className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12px] text-graphite-700">
                {selectedWorkPackage.status === 'UNDER_INSPECTION'
                  ? !isProjectActive
                    ? 'This project is archived; inspection decisions are locked.'
                    : isViewingHistoricalCycle
                      ? 'Decisions can only be recorded on the active submission cycle.'
                      : `Only a Quality Inspector can record inspection decisions. Your current role is ${roleLabelOrSystem(myRoleCode)}.`
                  : `No inspection decision is pending while this work package is ${auditStatusLabel(selectedWorkPackage.status).toLowerCase()}.`}
              </div>
            )}

            {decisionsQuery.data && decisionsQuery.data.decisions.length > 1 && (
              <div className="border-t border-line-200 pt-3">
                <p className="text-[12px] font-semibold text-graphite-700">
                  Decision history ({decisionsQuery.data.decisions.length})
                </p>
                <ul className="mt-1.5 flex flex-col gap-1.5">
                  {[...decisionsQuery.data.decisions].reverse().map((dec, idx) => (
                    <li
                      key={dec.id}
                      className="rounded-control border border-line-200 bg-survey-50 px-2.5 py-1.5 text-[12px] text-graphite-900"
                    >
                      <span className="font-semibold">
                        #{idx + 1} · {humanInspectionDecisionLabel(dec.decision)}
                      </span>{' '}
                      by {dec.inspector_name} ·{' '}
                      <span className="tabular-nums-mono text-graphite-700">
                        {formatAppDateTime(dec.decided_at)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {!hideTimeline && (
              <div className="border-t border-line-200 pt-3">
                <InspectionTimelinePanel projectId={projectId} workPackageId={wpId} />
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Confirmation Dialog — requires explicit operator confirmation */}
      <Dialog
        ref={confirmDialogRef}
        aria-labelledby={confirmDialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          if (!decisionMutation.isPending) {
            setConfirmOpen(false)
          }
        }}
        className="m-auto w-[calc(100vw-2rem)] max-w-md border-graphite-900 p-4 text-graphite-900"
      >
        <h2 id={confirmDialogTitleId} className="text-[16px] font-semibold text-graphite-900">
          Confirm Quality Inspection Decision
        </h2>
        <p className="mt-2 text-[13px] text-graphite-700">
          Work package <span className="font-semibold text-graphite-900">{selectedWorkPackage.title}</span>{' '}
          will be recorded as{' '}
          <span
            className={
              selectedOutcome === 'ACCEPTED'
                ? 'font-semibold text-survey-blue-700'
                : 'font-semibold text-hazard-crimson-700'
            }
          >
            {selectedOutcome === 'ACCEPTED'
              ? 'Accept completed work (Accepted)'
              : 'Request corrections (Corrections required)'}
          </span>
          .
        </p>
        <p className="mt-1.5 text-[12px] text-graphite-700">
          {selectedOutcome === 'ACCEPTED'
            ? 'Accepting this package marks contractor work accepted, locks the audit record, and updates downstream predecessor readiness.'
            : 'Requesting corrections flags defects against this submission and preserves downstream dependency blocks until rework is resolved.'}
        </p>

        {draftPreview?.rework_reasons && draftPreview.rework_reasons.length > 0 && (
          <div className="mt-2.5 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12px] text-graphite-900">
            <p className="font-semibold text-hazard-crimson-700">Recorded Rework Reasons:</p>
            <ul className="mt-1 list-disc pl-4">
              {draftPreview.rework_reasons.map((r, i) => (
                <li key={`${i}-${r}`}>{r}</li>
              ))}
            </ul>
          </div>
        )}

        {draftPreview?.comments && (
          <div className="mt-2 rounded-control border border-line-200 bg-survey-50 p-2 text-[12px] text-graphite-900">
            <span className="font-semibold">Remarks: </span>
            {draftPreview.comments}
          </div>
        )}

        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button
            type="button"
            autoFocus
            disabled={decisionMutation.isPending}
            onClick={() => setConfirmOpen(false)}
            variant="secondary"
          >
            Cancel
          </Button>
          <Button
            type="button"
            disabled={decisionMutation.isPending}
            onClick={() => decisionMutation.mutate()}
            className={[
              'inline-flex min-h-11 items-center rounded-control border px-4 text-[13px] font-semibold text-drafting-0 disabled:opacity-50 lg:min-h-9',
              selectedOutcome === 'ACCEPTED'
                ? 'border-survey-blue-700 bg-survey-blue-700 hover:bg-survey-blue-700/90'
                : 'border-hazard-crimson-700 bg-hazard-crimson-700 hover:bg-hazard-crimson-700/90',
            ].join(' ')}
          >
            {decisionMutation.isPending ? 'Submitting...' : 'Confirm Decision'}
          </Button>
        </div>
      </Dialog>

      {/* Independent Full-Size Original Evidence Lightbox */}
      <Dialog
        ref={fullViewDialogRef}
        aria-labelledby={fullViewTitleId}
        onCancel={(e) => {
          e.preventDefault()
          setFullViewOpen(false)
        }}
        className="m-auto w-[calc(100vw-2rem)] max-w-3xl p-4 text-graphite-900"
      >
        {activeSlide && (
          <div className="flex flex-col gap-3">
            <div className="flex items-start justify-between gap-2 border-b border-line-200 pb-2">
              <div className="min-w-0">
                <h2 id={fullViewTitleId} className="truncate text-[16px] font-semibold text-graphite-900">
                  Original Photograph — {activeSlide.item.original_filename}
                </h2>
                <p className="text-[12px] text-graphite-700">
                  {activeSlide.requirementLabel} · {activeSlide.item.width}×
                  {activeSlide.item.height}px
                </p>
                <TechnicalDetails label="Technical file integrity details" className="mt-1">
                  <p className="break-all tabular-nums-mono text-xs text-graphite-700">
                    Code: {activeSlide.requirementCode} · SHA-256: {activeSlide.item.sha256}
                  </p>
                </TechnicalDetails>
              </div>
              <Button
                type="button"
                autoFocus
                onClick={() => setFullViewOpen(false)}
                variant="secondary" className="shrink-0"
              >
                Close
              </Button>
            </div>
            {previewLoading ? (
              <div className="rounded-control border border-line-200 bg-paper-100 p-4 text-[13px] text-graphite-700">
                Loading full-size original photograph...
              </div>
            ) : previewError ? (
              <Alert
                role="alert"
                className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
              >
                {previewError}
              </Alert>
            ) : previewBlobUrl ? (
              <div className="overflow-auto rounded-control border border-line-200 bg-paper-100 p-2">
                <img
                  key={activeSlide.item.id}
                  src={previewBlobUrl}
                  alt={`Full-size original ${activeSlide.item.original_filename}`}
                  className="mx-auto max-h-[75dvh] w-auto object-contain"
                />
              </div>
            ) : null}
          </div>
        )}
      </Dialog>
    </section>
  )
}
