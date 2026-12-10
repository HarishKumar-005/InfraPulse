import { Alert, Badge, Button, Dialog, Input, Textarea } from '../../components/ui/Primitives'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import type { EvidenceDraftPhoto, PhotoLocationMetadata } from '../../types/evidenceCapture'
import type { RoleCode } from '../../types/domain'
import type {
  EvidenceChecklistItemRead,
  EvidenceItemRead,
  WorkPackageRead,
} from '../../types/workPackage'
import { EvidenceCaptureComposer } from './EvidenceCaptureComposer'
import { EvidenceLocationSummary } from './EvidenceLocationSummary'
import { formatAppDateTime, workPackageStatusVisual } from './statusHelpers'

export interface EvidenceChecklistPanelProps {
  projectId: string
  isProjectActive: boolean
  myRoleCode: RoleCode
  currentUserId: string | null
  selectedWorkPackage: WorkPackageRead | null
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
}: EvidenceChecklistPanelProps) {
  const headingId = useId()
  const progressId = useId()
  const viewerTitleId = useId()
  const reopenDialogTitleId = useId()
  const reopenAckId = useId()
  const reopenNotesId = useId()
  const queryClient = useQueryClient()

  const [draftsByReq, setDraftsByReq] = useState<Record<string, EvidenceDraftPhoto[]>>({})
  const [uploadingReqId, setUploadingReqId] = useState<string | null>(null)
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
      projectId && selectedWpId && selectedWorkPackage?.status === 'REWORK_REQUIRED',
    ),
  })

  useEffect(() => {
    draftsRef.current = draftsByReq
  }, [draftsByReq])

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
      ),
    onMutate: (args) => {
      setUploadingReqId(args.requirementId)
      setUploadingDraftId(args.draftId)
      setActionNotice(null)
      setActionApiError(null)
      setActionGenericError(null)
    },
    onSuccess: (response, args) => {
      setUploadingReqId(null)
      setUploadingDraftId(null)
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
        ? ` Location metadata saved (${response.evidence.location.location_status}, ${response.evidence.location.location_provenance}).`
        : ''
      const gfNote = response.evidence.geofence
        ? ` Geofence: ${response.evidence.geofence.geofence_status}.`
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
    onError: (err: unknown) => {
      setUploadingReqId(null)
      setUploadingDraftId(null)
      setActionNotice(null)
      if (err instanceof ApiError) {
        setActionApiError(err)
        setActionGenericError(null)
        if (err.status === 409) {
          invalidateAfterEvidenceChange()
        }
      } else {
        setActionApiError(null)
        setActionGenericError('Evidence upload failed. Please verify the image and try again.')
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
          `Geofence re-evaluated (${response.latest_check.geofence_status}). Historical checks preserved.`,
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
          ? `Submission #${response.submission_number ?? 1} locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review.`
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

  const renderRequirementRow = (item: EvidenceChecklistItemRead) => {
    const drafts = draftsByReq[item.requirement_id] ?? []
    const isThisUploading = uploadMutation.isPending && uploadingReqId === item.requirement_id

    return (
      <li
        key={item.requirement_id}
        className="rounded-control border border-line-200 bg-drafting-0 p-3"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[13px] font-semibold text-graphite-900">{item.label}</span>
              <Badge className="rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 tabular-nums-mono text-[12px] font-semibold text-graphite-700">
                {item.is_required ? 'MANDATORY' : 'OPTIONAL'}
              </Badge>
              {item.scope && (
                <Badge
                  className={[
                    'rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold',
                    item.overrides_global
                      ? 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
                      : item.scope === 'PROJECT'
                        ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                        : 'border-line-300 bg-drafting-0 text-graphite-700',
                  ].join(' ')}
                >
                  {item.overrides_global
                    ? 'PROJECT OVERRIDE'
                    : item.scope === 'PROJECT'
                      ? 'PROJECT CUSTOM'
                      : 'GLOBAL BASELINE'}
                </Badge>
              )}
            </div>
            <p className="mt-0.5 tabular-nums-mono text-[12px] text-graphite-500">
              {item.code} · {item.evidence_count} stored photo
              {item.evidence_count === 1 ? '' : 's'}
            </p>
            {item.description && (
              <p className="mt-1 text-[12px] text-graphite-700">{item.description}</p>
            )}
            {item.photo_guidance && (
              <p className="mt-1.5 rounded-control border border-line-200 bg-survey-50 px-2.5 py-1.5 text-[12px] text-graphite-900">
                <span className="font-semibold text-graphite-900">Photo guidance:</span>{' '}
                {item.photo_guidance}
              </p>
            )}
          </div>
          <Badge
            className={[
              'inline-block rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[12px] font-semibold',
              item.is_satisfied
                ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                : 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
            ].join(' ')}
          >
            {item.is_satisfied ? 'UPLOADED' : 'REQUIRED'}
          </Badge>
        </div>

        {item.evidence_items.length > 0 && (
          <ul className="mt-2.5 flex flex-col gap-1.5" aria-label={`Stored photos for ${item.label}`}>
            {item.evidence_items.map((ev) => (
              <li
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-2"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[12px] font-semibold text-graphite-900">
                    {ev.original_filename}
                  </p>
                  <p className="tabular-nums-mono text-[12px] text-graphite-700">
                    {ev.width}×{ev.height}px · {formatBytes(ev.size_bytes)} ·{' '}
                    {formatAppDateTime(ev.uploaded_at)}
                  </p>
                  <p className="truncate tabular-nums-mono text-[12px] text-graphite-500">
                    SHA-256: {ev.sha256.slice(0, 16)}…
                  </p>
                  <EvidenceLocationSummary location={ev.location} geofence={ev.geofence} compact />
                </div>
                <Button
                  type="button"
                  onClick={() => void handleOpenPhotoViewer(ev)}
                  variant="outline" className="shrink-0"
                >
                  View photo
                </Button>
              </li>
            ))}
          </ul>
        )}

        {canUploadForSelected && (
          <EvidenceCaptureComposer
            requirementId={item.requirement_id}
            requirementLabel={item.label}
            drafts={drafts}
            isUploading={isThisUploading}
            uploadingDraftId={uploadingDraftId}
            disabled={uploadMutation.isPending || submitForInspectionMutation.isPending}
            onAddDrafts={handleAddDrafts}
            onReplaceExistingDrafts={handleReplaceExistingDrafts}
            onUpdateDraftsLocation={handleUpdateDraftsLocation}
            onRemoveDraft={handleRemoveDraft}
            onUploadDraft={handleUploadDraft}
          />
        )}
      </li>
    )
  }

  return (
    <section
      aria-labelledby={headingId}
      className="atlas-panel flex flex-col gap-3 rounded-record border border-line-300 bg-drafting-0 p-4"
    >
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
              <p className="tabular-nums-mono text-[12px] font-semibold">CHECKLIST_NOT_CONFIGURED</p>
              <p className="mt-0.5 text-graphite-900">
                No active mandatory evidence requirements are configured for activity{' '}
                {checklist.activity_code}. Inspection submission fails closed until configured.
              </p>
            </Alert>
          ) : (
            <div className="rounded-control border border-line-200 bg-survey-50 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <label htmlFor={progressId} className="text-[12px] font-semibold text-graphite-900">
                    Mandatory Checklist Progress
                  </label>
                  {checklist.is_snapshot && (
                    <Badge className="rounded-badge border border-line-300 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
                      LOCKED SUBMISSION SNAPSHOT
                    </Badge>
                  )}
                </div>
                <span className="tabular-nums-mono text-[12px] font-semibold text-survey-blue-700">
                  {checklist.mandatory_satisfied}/{checklist.mandatory_total} complete (
                  {checklist.completeness_percent}%)
                </span>
              </div>
              <progress
                id={progressId}
                max={100}
                value={checklist.completeness_percent}
                className="mt-2 block w-full accent-survey-blue-700"
              />
              {checklist.active_submission_number !== null && (
                <p className="mt-1.5 tabular-nums-mono text-[12px] text-graphite-700">
                  Submission #{checklist.active_submission_number} ·{' '}
                  {checklist.active_submission_status}
                  {checklist.supersedes_submission_id
                    ? ` · Supersedes ${checklist.supersedes_submission_id.slice(0, 8)}…`
                    : ''}
                </p>
              )}
            </div>
          )}

          {selectedWorkPackage.status === 'EVIDENCE_PENDING' && checklist.supersedes_submission_id && (
            <Alert
              role="status"
              className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-3 text-[12px] text-graphite-900"
            >
              <p className="font-semibold text-survey-blue-700">
                Rework Resubmission Cycle Active (Submission #{checklist.active_submission_number})
              </p>
              <p className="mt-0.5">
                Submission ID:{' '}
                <span className="tabular-nums-mono">{checklist.active_submission_id}</span>.
                Previous evidence from superseded submissions does not carry over; upload fresh
                photographs for every mandatory requirement below.
              </p>
            </Alert>
          )}

          {selectedWorkPackage.status === 'REWORK_REQUIRED' && (
            <div className="flex flex-col gap-2.5 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-graphite-900">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
                  REWORK_REQUIRED · CORRECTIONS NEEDED
                </p>
                {latestDecisionsQuery.data?.latest_decision && (
                  <span className="tabular-nums-mono text-[12px] text-graphite-700">
                    {formatAppDateTime(latestDecisionsQuery.data.latest_decision.decided_at)}
                  </span>
                )}
              </div>

              {latestDecisionsQuery.data?.latest_decision ? (
                <>
                  {latestDecisionsQuery.data.latest_decision.rework_reasons.length > 0 && (
                    <ul className="list-disc pl-4 text-graphite-900">
                      {latestDecisionsQuery.data.latest_decision.rework_reasons.map((r, i) => (
                        <li key={`${i}-${r}`}>{r}</li>
                      ))}
                    </ul>
                  )}
                  {latestDecisionsQuery.data.latest_decision.comments && (
                    <p className="rounded-control border border-line-200 bg-drafting-0 p-2 text-[12px]">
                      <span className="font-semibold">Inspector remarks: </span>
                      {latestDecisionsQuery.data.latest_decision.comments}
                    </p>
                  )}
                </>
              ) : (
                <p>Quality Inspector rejected the submitted evidence and requested rework.</p>
              )}

              {isProjectActive && isAssignedEngineer ? (
                <Button
                  type="button"
                  disabled={reopenMutation.isPending}
                  onClick={() => {
                    setReopenAcknowledged(false)
                    setReopenNotes('')
                    setReopenDialogOpen(true)
                  }}
                  variant="danger" className="w-full"
                >
                  {reopenMutation.isPending ? 'Reopening...' : 'Reopen for Rework'}
                </Button>
              ) : (
                <p className="text-[12px] text-graphite-700">
                  {isProjectActive
                    ? 'Only the assigned Field Engineer may reopen this package for fresh evidence.'
                    : 'Project is ARCHIVED; rework reopening is disabled.'}
                </p>
              )}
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
                : `Read-only evidence status view for ${myRoleCode}.`}
            </p>
          )}

          {checklist.items.length > 0 && (
            <ul className="flex flex-col gap-2" aria-label="Evidence checklist requirements">
              {checklist.items.map(renderRequirementRow)}
            </ul>
          )}

          {canUploadForSelected && (
            <div className="flex flex-col gap-1.5 border-t border-line-200 pt-3">
              <Button
                type="button"
                disabled={
                  !checklist.is_checklist_configured ||
                  !checklist.is_complete ||
                  uploadMutation.isPending ||
                  submitForInspectionMutation.isPending
                }
                onClick={() => submitForInspectionMutation.mutate()}
                variant="primary" className="w-full"
              >
                {submitForInspectionMutation.isPending
                  ? 'Verifying storage & submitting...'
                  : 'Submit for Inspection'}
              </Button>
              {!checklist.is_complete && checklist.is_checklist_configured && (
                <p className="text-[12px] text-graphite-700">
                  Upload at least one valid photo for every mandatory requirement above before
                  submitting for inspection.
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
              <EvidenceLocationSummary
                location={viewerItem.location}
                geofence={viewerItem.geofence}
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
