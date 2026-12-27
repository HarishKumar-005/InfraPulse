import { FieldConnection } from './FieldConnection'
import { Alert, Badge, Button, Dialog, Input, Textarea } from '../../components/ui/Primitives'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { EvidenceDraftPhoto, PhotoLocationMetadata } from '../../types/evidenceCapture'
import type { RoleCode } from '../../types/domain'
import type {
  EvidenceChecklistItemRead,
  EvidenceItemRead,
  HumanDecisionRead,
  WorkPackageEvidenceAISummaryItem,
  WorkPackageRead,
} from '../../types/workPackage'
import { AIScreeningPanel } from './AIScreeningPanel'
import { useOptionalDraftNavigationGuard } from './draftNavigationGuardCore'
import { OnSiteCapture } from './OnSiteCapture'
import { CaptureSummary } from './CaptureSummary'
import { sessionRequired } from '../../services/fieldCapture'
import { EvidenceCaptureComposer } from './EvidenceCaptureComposer'
import { EvidenceLocationSummary } from './EvidenceLocationSummary'
import {
  evidenceLocationStatusLabel,
  formatAppDateTime,
  formatGeofencePlainLabel,
  locationProvenanceLabel,
  pluralize,
  workPackageStatusVisual,
} from './statusHelpers'

export interface EvidenceChecklistPanelProps {
  projectId: string
  isProjectActive: boolean
  myRoleCode: RoleCode
  currentUserId: string | null
  selectedWorkPackage: WorkPackageRead | null
  hidePackageHeader?: boolean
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

export function EvidenceChecklistPanel({
  projectId,
  isProjectActive,
  myRoleCode,
  currentUserId,
  selectedWorkPackage,
  hidePackageHeader = false,
}: EvidenceChecklistPanelProps) {
  const headingId = useId()
  const progressLabelId = useId()
  const viewerTitleId = useId()
  const reopenDialogTitleId = useId()
  const reopenAckId = useId()
  const reopenNotesId = useId()
  const guardInstanceId = useId()
  const queryClient = useQueryClient()
  const draftGuard = useOptionalDraftNavigationGuard()

  const [draftsByReq, setDraftsByReq] = useState<Record<string, EvidenceDraftPhoto[]>>({})
  const [expandedReqIds, setExpandedReqIds] = useState<Record<string, boolean>>({})
  const [failedDraftErrors, setFailedDraftErrors] = useState<Record<string, string>>({})
  const [uploadingReqId, setUploadingReqId] = useState<string | null>(null)
  const [transfer, setTransfer] = useState<number | null>(null)
  const [uploadingDraftId, setUploadingDraftId] = useState<string | null>(null)
  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const [actionApiError, setActionApiError] = useState<ApiError | null>(null)
  const [actionGenericError, setActionGenericError] = useState<string | null>(null)

  const [reopenDialogOpen, setReopenDialogOpen] = useState(false)
  const [reopenAcknowledged, setReopenAcknowledged] = useState(false)
  const [reopenNotes, setReopenNotes] = useState('')

  const [viewerItem, setViewerItem] = useState<EvidenceItemRead | null>(null)
  const [viewerBlobUrl, setViewerBlobUrl] = useState<string | null>(null)
  const [viewerLoading, setViewerLoading] = useState(false)
  const [viewerError, setViewerError] = useState<string | null>(null)
  const [openAIScreeningEvId, setOpenAIScreeningEvId] = useState<string | null>(null)

  const draftsRef = useRef<Record<string, EvidenceDraftPhoto[]>>({})
  const viewerDialogRef = useRef<HTMLDialogElement>(null)
  const reopenDialogRef = useRef<HTMLDialogElement>(null)
  const viewerRequestTokenRef = useRef(0)
  const isMountedRef = useRef(true)

  const selectedWpId = selectedWorkPackage?.id ?? null

  const checklistQuery = useQuery({
    queryKey: ['work-package-evidence-checklist', projectId, selectedWpId],
    queryFn: () => workPackageApi.getEvidenceChecklist(projectId, selectedWpId ?? ''),
    enabled: Boolean(projectId && selectedWpId),
  })

  const latestDecisionsQuery = useQuery({
    queryKey: ['work-package-human-decisions', projectId, selectedWpId],
    queryFn: () => workPackageApi.getInspectionDecisions(projectId, selectedWpId ?? ''),
    enabled: Boolean(
      projectId &&
        selectedWpId &&
        (selectedWorkPackage?.status === 'REWORK_REQUIRED' ||
          selectedWorkPackage?.status === 'EVIDENCE_PENDING' ||
          selectedWorkPackage?.status === 'UNDER_INSPECTION'),
    ),
    retry: false,
  })

  const shouldLoadSubmissionHistory = Boolean(
    projectId &&
      selectedWpId &&
      (selectedWorkPackage?.status === 'REWORK_REQUIRED' ||
        Boolean(checklistQuery.data?.supersedes_submission_id)),
  )
  const submissionHistoryQuery = useQuery({
    queryKey: ['work-package-submission-history', projectId, selectedWpId],
    queryFn: () => workPackageApi.getSubmissionHistory(projectId, selectedWpId ?? ''),
    enabled: shouldLoadSubmissionHistory,
    retry: false,
  })

  const aiSummaryQuery = useQuery({
    queryKey: ['work-package-ai-screening', projectId, selectedWpId],
    queryFn: () => workPackageApi.getWorkPackageAIScreeningSummary(projectId, selectedWpId ?? ''),
    enabled: Boolean(projectId && selectedWpId),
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

  useEffect(() => {
    draftsRef.current = draftsByReq
  }, [draftsByReq])

  const totalDraftCount = Object.values(draftsByReq).reduce((sum, list) => sum + list.length, 0)
  const hasUnsavedDrafts = totalDraftCount > 0

  const clearAllDrafts = useCallback(() => {
    for (const list of Object.values(draftsRef.current)) {
      for (const d of list) {
        URL.revokeObjectURL(d.previewUrl)
      }
    }
    draftsRef.current = {}
    setDraftsByReq({})
    setFailedDraftErrors({})
    setActionApiError(null)
    setActionGenericError(null)
  }, [])

  useEffect(() => {
    if (!draftGuard) {
      return
    }
    const key = `evidence-panel-${guardInstanceId}`
    if (hasUnsavedDrafts) {
      draftGuard.setDraftEntry(key, {
        count: totalDraftCount,
        onDiscard: clearAllDrafts,
      })
    } else {
      draftGuard.setDraftEntry(key, null)
    }
    return () => {
      draftGuard.setDraftEntry(key, null)
    }
  }, [draftGuard, guardInstanceId, hasUnsavedDrafts, totalDraftCount, clearAllDrafts])

  useEffect(() => {
    if (!hasUnsavedDrafts) {
      return
    }
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => {
      window.removeEventListener('beforeunload', handleBeforeUnload)
    }
  }, [hasUnsavedDrafts])

  const checklistForMemo = checklistQuery.data ?? null
  const activeReworkDecision: HumanDecisionRead | null = useMemo(() => {
    const decisionData = latestDecisionsQuery.data
    if (!decisionData || !selectedWorkPackage) return null
    if (
      selectedWorkPackage.status === 'REWORK_REQUIRED' &&
      decisionData.latest_decision?.decision === 'REWORK_REQUIRED'
    ) {
      return decisionData.latest_decision
    }
    const isActiveResubmissionCycle =
      (selectedWorkPackage.status === 'EVIDENCE_PENDING' ||
        selectedWorkPackage.status === 'UNDER_INSPECTION') &&
      Boolean(checklistForMemo?.supersedes_submission_id)
    if (!isActiveResubmissionCycle) {
      return null
    }
    const orderedDecisions = [...(decisionData.decisions ?? [])].sort(
      (a, b) => Date.parse(b.decided_at) - Date.parse(a.decided_at),
    )
    const supersedeId = checklistForMemo?.supersedes_submission_id
    if (supersedeId) {
      const matching = orderedDecisions.find(
        (d) => d.decision === 'REWORK_REQUIRED' && d.submission_id === supersedeId,
      )
      if (matching) return matching
    }
    const latestRework = orderedDecisions.find((d) => d.decision === 'REWORK_REQUIRED')
    return (
      latestRework ??
      (decisionData.latest_decision?.decision === 'REWORK_REQUIRED'
        ? decisionData.latest_decision
        : null)
    )
  }, [latestDecisionsQuery.data, selectedWorkPackage, checklistForMemo?.supersedes_submission_id])

  const priorReworkSubmission = useMemo(() => {
    if (!activeReworkDecision?.submission_id) {
      return null
    }
    return (
      submissionHistoryQuery.data?.submissions.find(
        (sub) => sub.submission_id === activeReworkDecision.submission_id,
      ) ?? null
    )
  }, [activeReworkDecision, submissionHistoryQuery.data?.submissions])

  const referencedReworkItems = useMemo(() => {
    if (!activeReworkDecision?.evidence_ids?.length || !priorReworkSubmission) {
      return []
    }
    const idSet = new Set(activeReworkDecision.evidence_ids)
    return priorReworkSubmission.evidence_items.filter((item) => idSet.has(item.id))
  }, [activeReworkDecision, priorReworkSubmission])

  useEffect(() => {
    isMountedRef.current = true
    return () => {
      isMountedRef.current = false
      if (viewerBlobUrl) {
        URL.revokeObjectURL(viewerBlobUrl)
      }
    }
  }, [viewerBlobUrl])

  useEffect(() => {
    return () => {
      for (const list of Object.values(draftsRef.current)) {
        for (const d of list) {
          URL.revokeObjectURL(d.previewUrl)
        }
      }
    }
  }, [])

  useEffect(() => {
    const dialog = reopenDialogRef.current
    if (!dialog) {
      return
    }
    if (reopenDialogOpen) {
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
  }, [reopenDialogOpen])

  useEffect(() => {
    const dialog = viewerDialogRef.current
    if (!dialog) {
      return
    }
    if (viewerItem) {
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
  }, [viewerItem])

  // Safari fallback for closedby="any" light dismiss per Modern Web Guidance
  useEffect(() => {
    const dialog = viewerDialogRef.current
    if (!dialog || 'closedBy' in HTMLDialogElement.prototype) {
      return
    }
    let pressedOutside = false
    const isOutside = (e: PointerEvent) => {
      const rect = dialog.getBoundingClientRect()
      return (
        e.clientX < rect.left ||
        e.clientX > rect.right ||
        e.clientY < rect.top ||
        e.clientY > rect.bottom
      )
    }
    const handlePointerDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e)
    }
    const handlePointerUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) {
        closeViewerModal()
      }
      pressedOutside = false
    }
    dialog.addEventListener('pointerdown', handlePointerDown)
    dialog.addEventListener('pointerup', handlePointerUp)
    return () => {
      dialog.removeEventListener('pointerdown', handlePointerDown)
      dialog.removeEventListener('pointerup', handlePointerUp)
    }
  }, [viewerItem])

  function closeViewerModal() {
    viewerRequestTokenRef.current += 1
    setViewerItem(null)
    setViewerLoading(false)
    setViewerError(null)
    setViewerBlobUrl((prev) => {
      if (prev) {
        URL.revokeObjectURL(prev)
      }
      return null
    })
  }

  async function handleOpenPhotoViewer(item: EvidenceItemRead) {
    const requestToken = viewerRequestTokenRef.current + 1
    viewerRequestTokenRef.current = requestToken
    setViewerItem(item)
    setViewerLoading(true)
    setViewerError(null)
    setViewerBlobUrl((prev) => {
      if (prev) {
        URL.revokeObjectURL(prev)
      }
      return null
    })

    try {
      const blob = await workPackageApi.downloadEvidenceContent(projectId, item.id)
      const objectUrl = URL.createObjectURL(blob)
      if (!isMountedRef.current || viewerRequestTokenRef.current !== requestToken) {
        URL.revokeObjectURL(objectUrl)
        return
      }
      setViewerBlobUrl(objectUrl)
      setViewerLoading(false)
    } catch (err: unknown) {
      if (!isMountedRef.current || viewerRequestTokenRef.current !== requestToken) {
        return
      }
      setViewerLoading(false)
      if (err instanceof ApiError) {
        setViewerError(`${err.code}: ${err.message}`)
      } else {
        setViewerError('Unable to load authenticated evidence photo.')
      }
    }
  }

  function invalidateAfterEvidenceChange() {
    void queryClient.invalidateQueries({
      queryKey: ['work-package-evidence-checklist', projectId, selectedWpId],
    })
    void queryClient.invalidateQueries({ queryKey: ['work-packages', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package', projectId, selectedWpId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-readiness', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-dependencies', projectId] })
    void queryClient.invalidateQueries({ queryKey: ['work-package-human-decisions', projectId] })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-ai-screening', projectId, selectedWpId],
    })
    void queryClient.invalidateQueries({
      queryKey: ['evidence-ai-screening', projectId],
    })
    void queryClient.invalidateQueries({ queryKey: ['work-package-evidence-history', projectId] })
    void queryClient.invalidateQueries({
      queryKey: ['work-package-inspection-timeline', projectId],
    })
    void queryClient.invalidateQueries({ queryKey: ['project-audit-events', projectId] })
  }

  const reopenMutation = useMutation({
    mutationFn: () =>
      workPackageApi.reopenWorkPackageForRework(projectId, selectedWpId ?? '', {
        reviewed_rework_reasons: reopenAcknowledged,
        notes: reopenNotes.trim() || null,
      }),
    onMutate: () => {
      setActionNotice(null)
      setActionApiError(null)
      setActionGenericError(null)
    },
    onSuccess: (response) => {
      setReopenDialogOpen(false)
      setReopenAcknowledged(false)
      setReopenNotes('')
      setActionNotice(
        `Reopened for rework. New Submission #${response.new_submission_number} created (ID: ${response.new_submission_id}), superseding Submission #${response.previous_submission_number}. Upload fresh photos below.`,
      )
      queryClient.setQueryData(
        ['work-package-evidence-checklist', projectId, selectedWpId],
        response.checklist,
      )
      invalidateAfterEvidenceChange()
    },
    onError: (err: unknown) => {
      setReopenDialogOpen(false)
      setActionNotice(null)
      if (err instanceof ApiError) {
        setActionApiError(err)
        setActionGenericError(null)
        if (err.status === 409) {
          invalidateAfterEvidenceChange()
        }
      } else {
        setActionApiError(null)
        setActionGenericError('Unable to reopen work package for rework.')
      }
    },
  })

  const uploadMutation = useMutation({
    mutationFn: (args: {
      requirementId: string
      draftId: string
      file: File
      locationMetadata: PhotoLocationMetadata
    }) =>
      workPackageApi.uploadEvidence(
        projectId,
        selectedWpId ?? '',
        args.requirementId,
        args.file,
        args.locationMetadata,
        setTransfer,
      ),
    onMutate: (args) => {
      setTransfer(null)
      setUploadingReqId(args.requirementId)
      setUploadingDraftId(args.draftId)
      setFailedDraftErrors((prev) => {
        if (!(args.draftId in prev)) return prev
        const next = { ...prev }
        delete next[args.draftId]
        return next
      })
      setActionNotice(null)
      setActionApiError(null)
      setActionGenericError(null)
    },
    onSuccess: (response, args) => {
      setUploadingReqId(null)
      setUploadingDraftId(null)
      setFailedDraftErrors((prev) => {
        if (!(args.draftId in prev)) return prev
        const next = { ...prev }
        delete next[args.draftId]
        return next
      })
      setDraftsByReq((prev) => {
        const list = prev[args.requirementId] ?? []
        const removed = list.find((d) => d.id === args.draftId)
        if (removed) {
          URL.revokeObjectURL(removed.previewUrl)
        }
        return {
          ...prev,
          [args.requirementId]: list.filter((d) => d.id !== args.draftId),
        }
      })
      const locNote = response.evidence.location
        ? ` Location: ${evidenceLocationStatusLabel(response.evidence.location.location_status)} (${locationProvenanceLabel(response.evidence.location.location_provenance)}).`
        : ''
      const gfNote = response.evidence.geofence
        ? ` Zone check: ${formatGeofencePlainLabel(response.evidence.geofence.geofence_status)}.`
        : ''
      setActionNotice(
        `Stored ${response.evidence.original_filename} (${response.evidence.width}×${response.evidence.height} px, ${formatBytes(response.evidence.size_bytes)}) in private storage.${locNote}${gfNote}`,
      )
      queryClient.setQueryData(
        ['work-package-evidence-checklist', projectId, selectedWpId],
        response.checklist,
      )
      invalidateAfterEvidenceChange()
    },
    onError: (err: unknown, args) => {
      setUploadingReqId(null)
      setUploadingDraftId(null)
      setActionNotice(null)
      if (err instanceof ApiError) {
        setFailedDraftErrors((prev) => ({
          ...prev,
          [args.draftId]: err.status === 0 || (err.status >= 500 && err.code !== 'STORAGE_TEMP_UNAVAILABLE')
            ? 'Outcome unknown. Check the refreshed checklist for this photo before retrying.'
            : err.message + ' Retry below when ready.',
        }))
        setActionApiError(err)
        setActionGenericError(null)
        if (err.status === 409 || err.status === 0 || err.status >= 500) {
          invalidateAfterEvidenceChange()
        }
      } else {
        invalidateAfterEvidenceChange()
        const msg = 'Outcome unknown. Your draft is preserved. Check for this photo before retrying.'
        setFailedDraftErrors((prev) => ({ ...prev, [args.draftId]: msg }))
        setActionApiError(null)
        setActionGenericError(msg)
      }
    },
  })

  function handleAddDrafts(requirementId: string, newDrafts: EvidenceDraftPhoto[]) {
    setDraftsByReq((prev) => ({
      ...prev,
      [requirementId]: [...(prev[requirementId] ?? []), ...newDrafts],
    }))
  }

  function handleReplaceExistingDrafts(requirementId: string, newDrafts: EvidenceDraftPhoto[]) {
    setDraftsByReq((prev) => {
      const current = prev[requirementId] ?? []
      const keptCameraDrafts: EvidenceDraftPhoto[] = []
      for (const item of current) {
        if (item.metadata.capture_method === 'IN_APP_CAMERA') {
          keptCameraDrafts.push(item)
        } else {
          URL.revokeObjectURL(item.previewUrl)
        }
      }
      return {
        ...prev,
        [requirementId]: [...newDrafts, ...keptCameraDrafts],
      }
    })
  }

  function handleUpdateDraftsLocation(
    requirementId: string,
    updater: (prev: EvidenceDraftPhoto[]) => EvidenceDraftPhoto[],
  ) {
    setDraftsByReq((prev) => ({
      ...prev,
      [requirementId]: updater(prev[requirementId] ?? []),
    }))
  }

  function handleRemoveDraft(requirementId: string, draftId: string) {
    setFailedDraftErrors((prev) => {
      if (!(draftId in prev)) return prev
      const next = { ...prev }
      delete next[draftId]
      if (Object.keys(next).length === 0) {
        setActionApiError(null)
        setActionGenericError(null)
      }
      return next
    })
    setDraftsByReq((prev) => {
      const list = prev[requirementId] ?? []
      const target = list.find((d) => d.id === draftId)
      if (target) {
        URL.revokeObjectURL(target.previewUrl)
      }
      return {
        ...prev,
        [requirementId]: list.filter((d) => d.id !== draftId),
      }
    })
  }

  function handleUploadDraft(requirementId: string, draft: EvidenceDraftPhoto) {
    if (uploadMutation.isPending) {
      return
    }
    uploadMutation.mutate({
      requirementId,
      draftId: draft.id,
      file: draft.file,
      locationMetadata: draft.metadata,
    })
  }

  const canReEvaluateGeofence =
    isProjectActive &&
    (myRoleCode === 'QUALITY_INSPECTOR' || myRoleCode === 'PROJECT_ADMINISTRATOR')

  const reEvaluateGeofenceMutation = useMutation({
    mutationFn: (evidenceId: string) =>
      workPackageApi.reEvaluateEvidenceGeofence(projectId, evidenceId),
    onMutate: () => {
      setActionApiError(null)
      setActionGenericError(null)
    },
    onSuccess: (response) => {
      if (response.latest_check && viewerItem && viewerItem.id === response.evidence_id) {
        setViewerItem({ ...viewerItem, geofence: response.latest_check })
      }
      if (response.latest_check) {
        setActionNotice(
          `Zone check updated: ${formatGeofencePlainLabel(response.latest_check.geofence_status)}. Historical checks preserved.`,
        )
      }
      invalidateAfterEvidenceChange()
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError) {
        setActionApiError(err)
        setActionGenericError(null)
      } else {
        setActionApiError(null)
        setActionGenericError('Unable to re-evaluate geofence status.')
      }
    },
  })

  const submitForInspectionMutation = useMutation({
    mutationFn: () => workPackageApi.submitWorkPackageForInspection(projectId, selectedWpId ?? ''),
    onMutate: () => {
      setActionNotice(null)
      setActionApiError(null)
      setActionGenericError(null)
    },
    onSuccess: (response) => {
      setActionNotice(
        response.mutation_status === 'SUBMITTED_FOR_INSPECTION'
          ? `Submission #${response.submission_number ?? 1} locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review.${response.ai_screening_queued ? ' Advisory AI screening queued in background.' : ''}`
          : `Work package remains UNDER_INSPECTION (submission #${response.submission_number ?? 1}).`,
      )
      invalidateAfterEvidenceChange()
    },
    onError: (err: unknown) => {
      setActionNotice(null)
      if (err instanceof ApiError) {
        setActionApiError(err)
        setActionGenericError(null)
        if (err.status === 409) {
          invalidateAfterEvidenceChange()
        }
      } else {
        setActionApiError(null)
        setActionGenericError('Unable to submit work package for inspection.')
      }
    },
  })

  if (!selectedWorkPackage) {
    return (
      <section
        aria-labelledby={headingId}
        className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4"
      >
        <h2 id={headingId} className="text-[16px] font-semibold text-graphite-900">
          Evidence &amp; Inspection Checklist
        </h2>
        <p className="mt-1 text-[13px] text-graphite-700">
          Select a work package in the table to view required completion photographs, SHA-256
          checksums, and inspection submission status.
        </p>
      </section>
    )
  }

  const checklist = checklistQuery.data
  const statusBadge = workPackageStatusVisual(selectedWorkPackage.status)
  const isAssignedEngineer =
    myRoleCode === 'FIELD_ENGINEER' &&
    currentUserId !== null &&
    selectedWorkPackage.assigned_engineer_id === currentUserId
  const canUploadForSelected =
    isProjectActive && isAssignedEngineer && selectedWorkPackage.status === 'EVIDENCE_PENDING'
  const firstIncompleteReqId =
    checklist?.items.find((item) => item.is_required && !item.is_satisfied)?.requirement_id ??
    checklist?.items.find((item) => !item.is_satisfied)?.requirement_id ??
    null

  const priorSubmissionNumber =
    priorReworkSubmission?.submission_number ??
    (checklist?.supersedes_submission_id &&
    checklist.active_submission_number !== null &&
    checklist.active_submission_number > 1
      ? checklist.active_submission_number - 1
      : null)

  const renderRequirementRow = (item: EvidenceChecklistItemRead) => {
    const drafts = draftsByReq[item.requirement_id] ?? []
    const isThisUploading = uploadMutation.isPending && uploadingReqId === item.requirement_id
    const isExplicitlyExpanded = expandedReqIds[item.requirement_id]
    const isComposerOpen =
      isExplicitlyExpanded !== undefined
        ? isExplicitlyExpanded
        : drafts.length > 0 || item.requirement_id === firstIncompleteReqId

    return (
      <li
        key={item.requirement_id}
        className="rounded-control border border-line-200 bg-drafting-0 p-3"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[14px] font-semibold text-graphite-900">{item.label}</span>
              <Badge className="rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 text-xs font-semibold text-graphite-700">
                {item.is_required ? 'Mandatory' : 'Optional'}
              </Badge>
              <Badge className="hidden rounded-badge border border-line-200 bg-paper-100 px-1.5 py-0.5 tabular-nums-mono text-xs font-semibold text-graphite-600 sm:inline-block">
                {item.overrides_global
                  ? 'PROJECT OVERRIDE'
                  : item.scope === 'PROJECT'
                    ? 'PROJECT REQUIREMENT'
                    : 'GLOBAL BASELINE'}
              </Badge>
            </div>
            <p className="mt-0.5 text-xs text-graphite-600 sm:mt-1 sm:text-[12px]">
              {item.evidence_count} uploaded photo{item.evidence_count === 1 ? '' : 's'}
              {item.overrides_global
                ? ' · Project rule override'
                : item.scope === 'PROJECT'
                  ? ' · Project requirement'
                  : ''}
            </p>
          </div>
          <Badge
            className={[
              'inline-block shrink-0 rounded-badge border px-2 py-0.5 text-[12px] font-semibold',
              item.is_satisfied
                ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                : 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
            ].join(' ')}
          >
            {item.is_satisfied ? 'Uploaded' : 'Required'}
          </Badge>
        </div>

        {canUploadForSelected && (
          isComposerOpen ? (
            <div>
              {item.requirement_id !== firstIncompleteReqId && drafts.length === 0 && (
                <div className="mt-1.5 flex justify-end">
                  <Button
                    type="button"
                    size="compact"
                    variant="quiet"
                    aria-expanded="true"
                    onClick={() =>
                      setExpandedReqIds((prev) => ({
                        ...prev,
                        [item.requirement_id]: false,
                      }))
                    }
                  >
                    Hide capture options
                  </Button>
                </div>
              )}
              {checklist?.capture_policy && currentUserId && (
                <OnSiteCapture key={selectedWorkPackage.id + item.requirement_id + currentUserId}
                  policy={checklist.capture_policy} project_id={projectId}
                  work_package_id={selectedWorkPackage.id} requirement_id={item.requirement_id}
                  user_id={currentUserId} saved={invalidateAfterEvidenceChange}
                  disabled={uploadMutation.isPending || submitForInspectionMutation.isPending} />
              )}
              {(!checklist?.capture_policy || !sessionRequired(checklist.capture_policy)) && <EvidenceCaptureComposer
                requirementId={item.requirement_id}
                requirementLabel={item.label}
                drafts={drafts}
                transfer={transfer}
                isUploading={isThisUploading}
                uploadingDraftId={uploadingDraftId}
                uploadErrorByDraftId={failedDraftErrors}
                disabled={uploadMutation.isPending || submitForInspectionMutation.isPending}
                onAddDrafts={handleAddDrafts}
                onReplaceExistingDrafts={handleReplaceExistingDrafts}
                onUpdateDraftsLocation={handleUpdateDraftsLocation}
                onRemoveDraft={handleRemoveDraft}
                onUploadDraft={handleUploadDraft}
              />}
            </div>
          ) : (
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-line-200 pt-2">
              <Button
                type="button"
                variant={item.is_satisfied ? 'secondary' : 'outline'}
                aria-expanded="false"
                className="min-h-11 w-full sm:w-auto"
                disabled={uploadMutation.isPending || submitForInspectionMutation.isPending}
                onClick={() =>
                  setExpandedReqIds((prev) => ({
                    ...prev,
                    [item.requirement_id]: true,
                  }))
                }
              >
                {item.is_satisfied ? 'Add another photo' : 'Capture / Upload photo'}
              </Button>
            </div>
          )
        )}

        {(item.description || item.photo_guidance) && (
          <div className="mt-2 space-y-1">
            {item.description && (
              <p className="text-[12px] text-graphite-700">{item.description}</p>
            )}
            {item.photo_guidance && (
              <p className="rounded-control border border-line-200 bg-survey-50 px-2.5 py-1.5 text-xs text-graphite-900">
                <span className="font-semibold text-graphite-900">Photo guide:</span>{' '}
                {item.photo_guidance}
              </p>
            )}
          </div>
        )}

        {item.evidence_items.length > 0 && (
          <ul className="mt-2.5 flex flex-col gap-1.5" aria-label={`Stored photos for ${item.label}`}>
            {item.evidence_items.map((ev) => {
              const aiSummary = aiSummaryByEvidenceId.get(ev.id)
              const latestAi = aiSummary?.latest_finding ?? null
              const isAiOpen = openAIScreeningEvId === ev.id
              let aiPillLabel = 'Screening pending'
              let aiPillClasses = 'border-line-300 bg-drafting-0 text-graphite-700'
              if (aiSummary && (!aiSummary.criterion_catalog_supported || !aiSummary.has_visual_criteria)) {
                aiPillLabel = 'Additional verification required'
                aiPillClasses = 'border-line-300 bg-survey-50 text-graphite-700'
              } else if (aiSummaryQuery.data && !aiSummaryQuery.data.ai_inspection_enabled) {
                aiPillLabel = 'AI screening unavailable'
                aiPillClasses = 'border-line-300 bg-survey-50 text-graphite-700'
              } else if (latestAi?.status === 'PENDING') {
                aiPillLabel = 'Screening in progress'
                aiPillClasses = 'border-line-300 bg-survey-50 text-graphite-700'
              } else if (latestAi?.status === 'FAILED') {
                aiPillLabel = 'Screening incomplete'
                aiPillClasses =
                  'border-hazard-crimson-700/50 bg-hazard-crimson-100 text-hazard-crimson-700'
              } else if (latestAi?.status === 'COMPLETED') {
                const issueCount = latestAi.criterion_findings.filter(
                  (f) => f.outcome === 'VISIBLE_ISSUE',
                ).length
                const inconclusiveCount = latestAi.criterion_findings.filter(
                  (f) => f.outcome === 'INCONCLUSIVE' || f.outcome === 'INSUFFICIENT_EVIDENCE',
                ).length
                if (issueCount > 0) {
                  aiPillLabel = `${pluralize(issueCount, 'potential issue')} detected`
                  aiPillClasses =
                    'border-hazard-crimson-700/50 bg-hazard-crimson-100 text-hazard-crimson-700'
                } else if (inconclusiveCount > 0) {
                  aiPillLabel = `${pluralize(inconclusiveCount, 'check')} unable to assess`
                  aiPillClasses = 'border-[#9A6300]/45 bg-[#FFF6E5] text-[#7A4F00]'
                } else {
                  aiPillLabel = 'No visible issue detected'
                  aiPillClasses = 'border-[#2E6F4E]/45 bg-[#EDF6F0] text-[#22543B]'
                }
              }

              return (
                <li
                  key={ev.id}
                  className="flex flex-col gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-2"
                >
                  <div className="flex flex-col gap-2.5 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0 flex-1 space-y-1">
                      <p className="truncate text-[12.5px] font-semibold text-graphite-900">
                        {ev.original_filename}
                      </p>
                      <p className="text-[12px] text-graphite-700">
                        Uploaded {formatAppDateTime(ev.uploaded_at)}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5">
                        {aiSummaryQuery.data && (
                          <Badge
                            className={`rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-xs font-semibold ${aiPillClasses}`}
                          >
                            {aiPillLabel}
                          </Badge>
                        )}
                      </div>
                      <CaptureSummary item={ev} />
                      <EvidenceLocationSummary
                        location={ev.location}
                        geofence={ev.geofence}
                        captureChannel={ev.capture?.channel}
                        compact
                      />
                      <details className="mt-1 text-xs text-graphite-500">
                        <summary className="cursor-pointer font-medium hover:text-graphite-900">
                          Technical details
                        </summary>
                        <p className="mt-0.5 tabular-nums-mono">
                          {ev.width}×{ev.height}px · {formatBytes(ev.size_bytes)} · SHA-256:{' '}
                          {ev.sha256.slice(0, 16)}…
                        </p>
                      </details>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 sm:shrink-0 sm:justify-end">
                      <Button
                        type="button"
                        onClick={() => void handleOpenPhotoViewer(ev)}
                        variant="outline"
                        className="min-h-11 shrink-0"
                      >
                        View photo
                      </Button>
                      <Button
                        type="button"
                        variant={isAiOpen ? 'secondary' : 'outline'}
                        aria-expanded={isAiOpen}
                        onClick={() =>
                          setOpenAIScreeningEvId((curr) => (curr === ev.id ? null : ev.id))
                        }
                        className="min-h-11 shrink-0"
                      >
                        {isAiOpen ? 'Hide AI screening' : 'AI screening'}
                      </Button>
                    </div>
                  </div>
                  {isAiOpen && (
                    <AIScreeningPanel
                      key={`ev-tab-ai-${ev.id}`}
                      projectId={projectId}
                      isProjectActive={isProjectActive}
                      myRoleCode={myRoleCode}
                      evidence={ev}
                      workPackageId={selectedWpId}
                      workPackageStatus={selectedWorkPackage.status}
                      requirementCode={item.code}
                      requirementLabel={item.label}
                    />
                  )}
                </li>
              )
            })}
          </ul>
        )}

      </li>
    )
  }

  return (
    <section
      aria-labelledby={headingId}
      className="atlas-panel flex flex-col gap-2.5 rounded-record border border-line-300 bg-drafting-0 p-3 sm:gap-3 sm:p-4"
    >
      {hidePackageHeader ? (
        <div className="hidden flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-2 sm:flex">
          <div>
            <h2 id={headingId} className="text-[16px] font-semibold text-graphite-900">
              Evidence Requirements
            </h2>
            <p className="text-[12.5px] text-graphite-700">
              {canUploadForSelected
                ? 'Capture or upload completion photographs for each required item.'
                : 'Submitted completion photographs and requirement coverage.'}
            </p>
          </div>
        </div>
      ) : (
        <>
          <div className="section-label"><span>03</span>Evidence & submission</div>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                Completion Evidence &amp; QA Hand-off
              </p>
              <h2 id={headingId} className="text-[16px] font-semibold text-graphite-900">
                {selectedWorkPackage.title}
              </h2>
              <p className="mt-0.5 tabular-nums-mono text-[12px] text-graphite-500">
                {selectedWorkPackage.activity_code} · {selectedWorkPackage.contractor_name}
              </p>
            </div>
            <Badge
              className={`inline-block rounded-badge border px-2 py-0.5 tabular-nums-mono text-[12px] font-semibold ${statusBadge.classes}`}
            >
              {statusBadge.prefix}: {statusBadge.label}
            </Badge>
          </div>
        </>
      )}

      {actionNotice && (
        <Alert
          role="status"
          className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-3 text-[12px] text-graphite-900"
        >
          {actionNotice}
        </Alert>
      )}

      {(actionApiError || actionGenericError) && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
        >
          {actionApiError ? (
            <>
              <p className="tabular-nums-mono text-[12px] font-semibold">{actionApiError.code}</p>
              <p className="mt-0.5 font-medium text-graphite-900">{actionApiError.message}</p>
              {actionApiError.details.length > 0 && (
                <ul className="mt-1 list-disc pl-4 text-[12px] text-graphite-700">
                  {actionApiError.details.map((d, idx) => (
                    <li key={`${d.field ?? 'detail'}-${idx}`}>{d.message}</li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <p>{actionGenericError}</p>
          )}
        </Alert>
      )}

      {checklistQuery.isPending && (
        <Alert
          role="status"
          className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12px] text-graphite-700"
        >
          Loading evidence checklist...
        </Alert>
      )}

      {checklistQuery.isError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
        >
          <p className="font-semibold">Unable to load evidence checklist</p>
          <p className="mt-1 text-graphite-900">
            {checklistQuery.error instanceof ApiError
              ? checklistQuery.error.message
              : 'Unexpected error while loading evidence requirements.'}
          </p>
          <Button
            type="button"
            onClick={() => void checklistQuery.refetch()}
            variant="danger-outline" className="mt-2"
          >
            Retry checklist
          </Button>
        </Alert>
      )}

      {checklist && (
        <>
          {!checklist.is_checklist_configured ? (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
            >
              <p className="text-[12.5px] font-semibold">
                Evidence requirements have not been configured
              </p>
              <p className="mt-0.5 text-graphite-900">
                No active mandatory photo requirements are set for{' '}
                {checklist.activity_name || checklist.activity_code || 'this activity'}. Submission
                for inspection remains blocked until requirements are configured.
              </p>
              <details className="mt-1.5 text-xs text-graphite-700">
                <summary className="cursor-pointer font-medium hover:text-graphite-900">
                  Technical details
                </summary>
                <p className="mt-0.5 tabular-nums-mono">Status code: CHECKLIST_NOT_CONFIGURED</p>
              </details>
            </Alert>
          ) : (
            <div className="rounded-control border border-line-200 bg-survey-50 p-2.5 sm:p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span id={progressLabelId} className="text-[12px] font-semibold text-graphite-900">
                    Mandatory Checklist Progress
                  </span>
                  {checklist.is_snapshot && (
                    <Badge className="rounded-badge border border-line-300 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-xs font-semibold text-graphite-700">
                      LOCKED SUBMISSION SNAPSHOT
                    </Badge>
                  )}
                </div>
                <span className="tabular-nums-mono text-[12px] font-semibold text-survey-blue-700">
                  {checklist.mandatory_satisfied}/{checklist.mandatory_total} complete (
                  {checklist.completeness_percent}%)
                </span>
              </div>
              <div
                role="progressbar"
                aria-labelledby={progressLabelId}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={checklist.completeness_percent}
                className="mt-2 h-2 w-full overflow-hidden rounded-full bg-line-200"
              >
                <div
                  className="h-full rounded-full bg-survey-blue-700 transition-[width] duration-200"
                  style={{ width: `${Math.min(100, Math.max(0, checklist.completeness_percent))}%` }}
                />
              </div>
              {checklist.active_submission_number !== null && (
                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[12px] text-graphite-700">
                  <p className="tabular-nums-mono">
                    Submission #{checklist.active_submission_number}
                    {priorSubmissionNumber
                      ? ` (resubmission replacing Submission #${priorSubmissionNumber})`
                      : ''}{' '}
                    · {checklist.active_submission_status}
                  </p>
                  <details className="text-xs text-graphite-600">
                    <summary className="cursor-pointer font-medium hover:text-graphite-900">
                      Technical details
                    </summary>
                    <p className="mt-0.5 tabular-nums-mono">
                      Submission ID: {checklist.active_submission_id ?? 'None'}
                      {checklist.supersedes_submission_id
                        ? ` · Supersedes: ${checklist.supersedes_submission_id}`
                        : ''}
                    </p>
                  </details>
                </div>
              )}
            </div>
          )}

          {selectedWorkPackage.status === 'EVIDENCE_PENDING' &&
            checklist.supersedes_submission_id &&
            !activeReworkDecision && (
              <Alert
                role="status"
                className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-2.5 text-[12px] text-graphite-900 sm:p-3"
              >
                <p className="font-semibold text-survey-blue-700">
                  Rework Resubmission Cycle Active (Submission #{checklist.active_submission_number})
                </p>
                <p className="mt-0.5">
                  {priorSubmissionNumber
                    ? `Replacing Submission #${priorSubmissionNumber}. `
                    : ''}
                  Previous evidence from superseded submissions does not carry over; upload fresh
                  photographs for every mandatory requirement below.
                </p>
              </Alert>
            )}

          {(selectedWorkPackage.status === 'REWORK_REQUIRED' || activeReworkDecision) && (
            <div className="flex flex-col gap-2 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-graphite-900">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
                  {selectedWorkPackage.status === 'REWORK_REQUIRED'
                    ? `REWORK_REQUIRED · CORRECTIONS NEEDED${priorSubmissionNumber ? ` · Submission #${priorSubmissionNumber}` : ''}`
                    : `Corrections requested for Submission #${priorSubmissionNumber ?? 1}${
                        checklist.active_submission_number
                          ? ` — Upload fresh evidence for Submission #${checklist.active_submission_number}`
                          : ''
                      }`}
                </p>
                {activeReworkDecision && (
                  <span className="tabular-nums-mono text-xs text-graphite-700">
                    {activeReworkDecision.inspector_name} ·{' '}
                    {formatAppDateTime(activeReworkDecision.decided_at)}
                  </span>
                )}
              </div>

              {activeReworkDecision ? (
                <>
                  {activeReworkDecision.rework_reasons.length > 0 && (
                    <ul className="list-disc pl-4 text-graphite-900">
                      {activeReworkDecision.rework_reasons.map((r, i) => (
                        <li key={`${i}-${r}`}>{r}</li>
                      ))}
                    </ul>
                  )}
                  {activeReworkDecision.comments && (
                    <p className="rounded-control border border-line-200 bg-drafting-0 p-2 text-[12px]">
                      <span className="font-semibold">Inspector remarks: </span>
                      {activeReworkDecision.comments}
                    </p>
                  )}
                  {referencedReworkItems.length > 0 ? (
                    <p className="text-xs text-graphite-700">
                      <span className="font-semibold text-graphite-900">
                        Reviewed photos in Submission #{priorSubmissionNumber ?? 1}:{' '}
                      </span>
                      {referencedReworkItems
                        .map((ev) => `${ev.requirement_label} (${ev.original_filename})`)
                        .join(', ')}
                    </p>
                  ) : (
                    <p className="text-xs text-graphite-700">
                      Scope: Package-level inspection feedback across submitted evidence.
                    </p>
                  )}
                </>
              ) : (
                <p>Quality Inspector rejected the submitted evidence and requested rework.</p>
              )}

              {selectedWorkPackage.status === 'REWORK_REQUIRED' &&
                (isProjectActive && isAssignedEngineer ? (
                  <Button
                    type="button"
                    disabled={reopenMutation.isPending}
                    onClick={() => {
                      setReopenAcknowledged(false)
                      setReopenNotes('')
                      setReopenDialogOpen(true)
                    }}
                    variant="danger"
                    className="min-h-11 w-full"
                  >
                    {reopenMutation.isPending ? 'Reopening...' : 'Reopen for Rework'}
                  </Button>
                ) : (
                  <p className="text-[12px] text-graphite-700">
                    {isProjectActive
                      ? 'Only the assigned Field Engineer may reopen this package for fresh evidence.'
                      : 'Project is ARCHIVED; rework reopening is disabled.'}
                  </p>
                ))}
            </div>
          )}

          {selectedWorkPackage.status === 'UNDER_INSPECTION' && (
            <Alert
              role="status"
              className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-3 text-[12px] text-graphite-900"
            >
              Submitted for Quality Inspector review. Photos remain read-only during inspection;
              no automated QA approval has occurred.
            </Alert>
          )}

          {myRoleCode === 'FIELD_ENGINEER' &&
            selectedWorkPackage.status === 'EVIDENCE_PENDING' &&
            !isAssignedEngineer && (
              <div className="rounded-control border border-line-200 bg-survey-50 p-3 text-[12px] text-graphite-700">
                Upload controls are restricted to the assigned Field Engineer for this work
                package.
              </div>
            )}

          {myRoleCode !== 'FIELD_ENGINEER' && (
            <p className="text-[12px] text-graphite-700">
              {myRoleCode === 'QUALITY_INSPECTOR'
                ? 'Quality Inspector read-only evidence inspection view.'
                : 'Read-only evidence overview for this role.'}
            </p>
          )}

          {canUploadForSelected && <FieldConnection />}
          {hasUnsavedDrafts && canUploadForSelected && (
            <Alert
              role="status"
              className="rounded-control border border-fault-rust-700 bg-fault-rust-100 px-3 py-2 text-[12px] text-graphite-900"
            >
              You have unuploaded in-memory photo drafts. Upload them before reloading or leaving this page.
            </Alert>
          )}

          {checklist.items.length > 0 && (
            <ul
              className={`flex flex-col gap-2.5 ${
                canUploadForSelected && checklist.is_complete && checklist.is_checklist_configured
                  ? 'pb-20 sm:pb-4'
                  : 'pb-2'
              }`}
              aria-label="Evidence checklist requirements"
            >
              {checklist.items.map(renderRequirementRow)}
            </ul>
          )}

          {canUploadForSelected && (
            <div
              role="region"
              aria-label="Evidence submission bar"
              className={
                checklist.is_complete && checklist.is_checklist_configured
                  ? 'sticky bottom-0 z-20 -mx-4 mt-2 flex flex-col gap-2 border-t border-line-300 bg-drafting-0/95 px-4 pt-2.5 shadow-[0_-6px_18px_rgb(23_47_61/8%)] sm:static sm:mx-0 sm:rounded-control sm:border sm:bg-survey-50 sm:p-3.5 sm:shadow-none'
                  : 'mt-2 flex flex-col gap-2 rounded-control border border-line-200 bg-survey-50 p-3'
              }
              style={{ paddingBottom: 'max(0.75rem, env(safe-area-inset-bottom, 0px))' }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] sm:text-[12.5px]">
                <span className="font-semibold text-graphite-900">
                  {checklist.is_checklist_configured
                    ? checklist.is_complete
                      ? 'Evidence requirements complete'
                      : 'Mandatory evidence incomplete'
                    : 'Evidence checklist not configured'}
                </span>
                <span className="tabular-nums-mono font-semibold text-survey-blue-700">
                  {checklist.mandatory_satisfied} of {checklist.mandatory_total} mandatory
                </span>
              </div>
              <Button
                type="button"
                disabled={
                  !checklist.is_checklist_configured ||
                  !checklist.is_complete ||
                  uploadMutation.isPending ||
                  submitForInspectionMutation.isPending
                }
                onClick={() => {
                  if (!submitForInspectionMutation.isPending) {
                    submitForInspectionMutation.mutate()
                  }
                }}
                variant={checklist.is_complete && checklist.is_checklist_configured ? 'primary' : 'secondary'}
                className="min-h-11 w-full sm:min-h-12"
              >
                {submitForInspectionMutation.isPending
                  ? 'Verifying storage & submitting...'
                  : 'Submit for Inspection'}
              </Button>
              {!checklist.is_complete && checklist.is_checklist_configured && (
                <p className="text-[12px] text-graphite-700">
                  Upload at least one valid photo for every mandatory requirement above before submitting.
                </p>
              )}
            </div>
          )}
        </>
      )}

      <Dialog
        ref={viewerDialogRef}
        {...({ closedby: 'any' } as Record<string, string>)}
        aria-labelledby={viewerTitleId}
        onCancel={(e) => {
          e.preventDefault()
          closeViewerModal()
        }}
        className="m-auto w-[calc(100vw-2rem)] max-w-2xl p-0 text-graphite-900"
      >
        {viewerItem && (
          <div className="flex flex-col gap-3 p-4">
            <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-3">
              <div className="min-w-0">
                <h2 id={viewerTitleId} className="truncate text-[16px] font-semibold text-graphite-900">
                  {viewerItem.original_filename}
                </h2>
                <p className="mt-0.5 tabular-nums-mono text-[12px] text-graphite-700">
                  {viewerItem.content_type} · {viewerItem.width}×{viewerItem.height}px ·{' '}
                  {formatBytes(viewerItem.size_bytes)}
                </p>
              </div>
              <Button
                type="button"
                autoFocus
                onClick={closeViewerModal}
                variant="secondary" className="shrink-0"
              >
                Close
              </Button>
            </div>

            {viewerLoading && (
              <Alert
                role="status"
                className="rounded-control border border-line-200 bg-survey-50 p-6 text-center text-[13px] text-graphite-700"
              >
                Downloading authenticated evidence bytes and verifying SHA-256 checksum...
              </Alert>
            )}

            {viewerError && (
              <Alert
                role="alert"
                className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
              >
                {viewerError}
              </Alert>
            )}

            {viewerBlobUrl && !viewerLoading && !viewerError && (
              <div className="photo-canvas overflow-hidden rounded-control border border-line-200 p-2">
                <img
                  src={viewerBlobUrl}
                  alt={`Evidence photograph ${viewerItem.original_filename}`}
                  className="mx-auto max-h-[60dvh] w-auto object-contain"
                />
              </div>
            )}

            <div className="rounded-control border border-line-200 bg-survey-50 p-2.5 tabular-nums-mono text-[12px] text-graphite-700">
              <p className="break-all">SHA-256: {viewerItem.sha256}</p>
              <p className="mt-0.5">Uploaded: {formatAppDateTime(viewerItem.uploaded_at)}</p>
              <CaptureSummary item={viewerItem} />
              <EvidenceLocationSummary
                location={viewerItem.location}
                geofence={viewerItem.geofence}
                captureChannel={viewerItem.capture?.channel}
                onReEvaluateGeofence={
                  canReEvaluateGeofence
                    ? () => reEvaluateGeofenceMutation.mutate(viewerItem.id)
                    : undefined
                }
                isReEvaluatingGeofence={reEvaluateGeofenceMutation.isPending}
              />
            </div>
          </div>
        )}
      </Dialog>

      {/* Rework Reopen Confirmation Modal */}
      <Dialog
        ref={reopenDialogRef}
        aria-labelledby={reopenDialogTitleId}
        onCancel={(e) => {
          e.preventDefault()
          if (!reopenMutation.isPending) {
            setReopenDialogOpen(false)
          }
        }}
        className="m-auto w-[calc(100vw-2rem)] max-w-md border-hazard-crimson-700 p-4 text-graphite-900"
      >
        <h2 id={reopenDialogTitleId} className="text-[16px] font-semibold text-graphite-900">
          Confirm Reopen for Rework
        </h2>
        <p className="mt-2 text-[13px] text-graphite-700">
          Reopening <span className="font-semibold text-graphite-900">{selectedWorkPackage.title}</span>{' '}
          will mark the rejected evidence cycle as{' '}
          <span className="tabular-nums-mono font-semibold">SUPERSEDED</span>, preserve its stored
          photographs and inspection decision in history, and create a fresh submission cycle requiring
          new uploads.
        </p>

        <label
          htmlFor={reopenAckId}
          className="mt-3 flex min-h-11 cursor-pointer items-start gap-2 rounded-control border border-line-300 bg-survey-50 p-2.5 text-[12px] text-graphite-900"
        >
          <Input
            id={reopenAckId}
            type="checkbox"
            checked={reopenAcknowledged}
            disabled={reopenMutation.isPending}
            onChange={(e) => setReopenAcknowledged(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-survey-blue-700"
          />
          <span>
            I have reviewed the Quality Inspector&apos;s rework reasons and corrective defects.
          </span>
        </label>

        <div className="mt-3 flex flex-col gap-1">
          <label htmlFor={reopenNotesId} className="text-[12px] font-semibold text-graphite-700">
            Corrective Action Note (Optional)
          </label>
          <Textarea
            id={reopenNotesId}
            rows={2}
            value={reopenNotes}
            disabled={reopenMutation.isPending}
            onChange={(e) => setReopenNotes(e.target.value)}
            placeholder="Note corrective work completed before uploading fresh evidence..."
            className="w-full rounded-control border border-line-300 bg-drafting-0 p-2 text-[13px] text-graphite-900"
          />
        </div>

        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button
            type="button"
            autoFocus
            disabled={reopenMutation.isPending}
            onClick={() => setReopenDialogOpen(false)}
            variant="secondary"
          >
            Cancel
          </Button>
          <Button
            type="button"
            disabled={!reopenAcknowledged || reopenMutation.isPending}
            onClick={() => reopenMutation.mutate()}
            variant="danger"
          >
            {reopenMutation.isPending ? 'Creating New Submission...' : 'Confirm & Create New Submission'}
          </Button>
        </div>
      </Dialog>
    </section>
  )
}
