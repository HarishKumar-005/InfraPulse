import { useEffect, useId, useRef, useState } from 'react'
import { Alert, Button, Dialog } from '../../components/ui/Primitives'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { ApiError } from '../../services/apiClient'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import type { MilestoneEvidenceItemRead } from '../../types/paymentMilestone'
import { formatAppDateTime, formatGeofencePlainLabel } from '../coordination/statusHelpers'
import type { GeofenceStatus } from '../../types/workPackage'
import { formatBytes } from './paymentHelpers'

interface MilestoneEvidenceModalProps {
  projectId: string
  milestoneId: string
  item: MilestoneEvidenceItemRead | null
  onClose: () => void
}

export function MilestoneEvidenceModal({
  projectId,
  milestoneId,
  item,
  onClose,
}: MilestoneEvidenceModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const headingId = useId()
  const [previewState, setPreviewState] = useState<{
    evidenceId: string
    imageUrl: string | null
    errorMsg: string | null
  } | null>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (item) {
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
  }, [item])

  useEffect(() => {
    if (!item) {
      return
    }
    let cancelled = false
    let objectUrl: string | null = null
    const targetEvidenceId = item.evidence_id

    paymentMilestoneApi
      .downloadEvidenceContent(projectId, milestoneId, targetEvidenceId)
      .then((blob) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setPreviewState({ evidenceId: targetEvidenceId, imageUrl: objectUrl, errorMsg: null })
      })
      .catch((err: unknown) => {
        if (cancelled) return
        let msg = 'Unable to load evidence photograph.'
        if (err instanceof ApiError) {
          if (err.status === 404) {
            msg = 'This evidence item is not available for this milestone.'
          } else if (err.status === 403) {
            msg = 'You do not have permission to view this frozen evidence item.'
          } else if (err.status === 502 || err.status === 503) {
            msg = 'Private evidence storage is temporarily unavailable. Please retry.'
          } else {
            msg = err.message
          }
        }
        setPreviewState({ evidenceId: targetEvidenceId, imageUrl: null, errorMsg: msg })
      })

    return () => {
      cancelled = true
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl)
      }
    }
  }, [projectId, milestoneId, item])

  const activeState = item && previewState?.evidenceId === item.evidence_id ? previewState : null
  const isLoading = Boolean(item && !activeState)
  const imageUrl = activeState?.imageUrl ?? null
  const errorMsg = activeState?.errorMsg ?? null

  return (
    <Dialog
      ref={dialogRef}
      size="xl"
      aria-labelledby={headingId}
      closeOnBackdropClick
      onClose={onClose}
      className="w-full max-w-3xl p-5"
    >
      <div className="flex items-start justify-between gap-3 border-b border-line-200 pb-3">
        <div className="min-w-0">
          <h2 id={headingId} className="truncate text-[17px] font-semibold text-graphite-900">
            {item?.requirement_label ?? 'Frozen Evidence Preview'}
          </h2>
          {item && (
            <p className="mt-0.5 text-[12px] text-graphite-600">
              Submission #{item.submission_number} ({item.submission_status.toLowerCase()}) ·{' '}
              {formatBytes(item.size_bytes)} · Uploaded {formatAppDateTime(item.uploaded_at)}
            </p>
          )}
        </div>
        <Button type="button" variant="secondary" size="compact" onClick={onClose}>
          Close
        </Button>
      </div>

      <div className="mt-4">
        {isLoading && (
          <div
            role="status"
            className="flex min-h-[240px] items-center justify-center rounded-control border border-line-200 bg-survey-50 text-[13px] text-graphite-700"
          >
            Loading frozen evidence photograph...
          </div>
        )}
        {errorMsg && (
          <Alert
            role="alert"
            className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-3 text-[13px] text-hazard-crimson-700"
          >
            {errorMsg}
          </Alert>
        )}
        {imageUrl && item && (
          <figure className="space-y-2">
            <div className="overflow-hidden rounded-control border border-line-200 bg-paper-100">
              <img
                src={imageUrl}
                alt={`${item.requirement_label} frozen evidence snapshot`}
                className="max-h-[60vh] w-full object-contain"
              />
            </div>
            <figcaption className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-graphite-600">
              <span>
                Location check (advisory only):{' '}
                {item.latest_geofence_status
                  ? formatGeofencePlainLabel(item.latest_geofence_status as GeofenceStatus)
                  : 'Not checked'}
              </span>
              <span>Read-only frozen snapshot</span>
            </figcaption>
          </figure>
        )}
      </div>

      {item && (
        <TechnicalDetails label="Technical verification details" className="mt-4">
          <dl className="grid gap-1.5 sm:grid-cols-2">
            <div>
              <dt className="text-[11px] font-semibold text-graphite-600">Requirement code</dt>
              <dd className="tabular-nums-mono text-[11.5px]">{item.requirement_code}</dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold text-graphite-600">Media type</dt>
              <dd className="tabular-nums-mono text-[11.5px]">{item.content_type}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-[11px] font-semibold text-graphite-600">SHA-256 digest</dt>
              <dd className="break-all tabular-nums-mono text-[11px]">{item.sha256}</dd>
            </div>
          </dl>
        </TechnicalDetails>
      )}
    </Dialog>
  )
}
