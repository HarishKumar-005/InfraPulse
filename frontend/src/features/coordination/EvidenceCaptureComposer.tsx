import { useEffect, useId, useRef, useState } from 'react'
import { Alert, Badge, Button, Input } from '../../components/ui/Primitives'
import type {
  CameraFailure,
  DeviceLocationReading,
  EvidenceDraftPhoto,
  LocationStatus,
} from '../../types/evidenceCapture'
import {
  POOR_ACCURACY_THRESHOLD_M,
  acquireFreshDeviceLocation,
  buildPhotoLocationMetadata,
  captureVideoFrameToJpegFile,
  createStablePhotoId,
  requestRearCameraStream,
  stopMediaStream,
} from '../../utils/deviceMedia'

export interface EvidenceCaptureComposerProps {
  requirementId: string
  requirementLabel: string
  drafts: EvidenceDraftPhoto[]
  isUploading: boolean
  transfer?: number | null
  uploadingDraftId: string | null
  uploadErrorByDraftId?: Record<string, string>
  disabled: boolean
  onAddDrafts: (requirementId: string, newDrafts: EvidenceDraftPhoto[]) => void
  onReplaceExistingDrafts: (requirementId: string, newDrafts: EvidenceDraftPhoto[]) => void
  onUpdateDraftsLocation: (
    requirementId: string,
    updater: (prev: EvidenceDraftPhoto[]) => EvidenceDraftPhoto[],
  ) => void
  onRemoveDraft: (requirementId: string, draftId: string) => void
  onUploadDraft: (requirementId: string, draft: EvidenceDraftPhoto) => void
  preferCameraFirst?: boolean
}

type CaptureTab = 'existing' | 'camera'

function detectMobileCameraDefault(): CaptureTab {
  if (typeof window === 'undefined') {
    return 'existing'
  }
  const isNarrow = window.innerWidth < 1024
  const isCoarsePointer =
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(pointer: coarse)').matches
  return isNarrow || isCoarsePointer ? 'camera' : 'existing'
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

const ALLOWED_EVIDENCE_MIME_TYPES = new Set(['image/jpeg', 'image/jpg', 'image/png'])
const ALLOWED_EVIDENCE_EXT_PATTERN = /\.(jpe?g|png)$/i

function isAllowedEvidenceFile(file: File): boolean {
  const mime = (file.type || '').trim().toLowerCase()
  if (mime) {
    return ALLOWED_EVIDENCE_MIME_TYPES.has(mime)
  }
  return ALLOWED_EVIDENCE_EXT_PATTERN.test(file.name)
}

function locationBadgeClass(status: LocationStatus): string {
  switch (status) {
    case 'ACQUIRED':
      return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
    case 'POOR_ACCURACY':
    case 'TIMEOUT':
    case 'POSITION_UNAVAILABLE':
    case 'STALE':
      return 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
    case 'PERMISSION_DENIED':
    case 'PERMISSION_UNAVAILABLE':
    case 'INSECURE_CONTEXT':
    case 'UNSUPPORTED':
    case 'INVALID':
      return 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
    case 'SKIPPED':
    default:
      return 'border-line-300 bg-survey-50 text-graphite-700'
  }
}

function provenanceLabel(provenance: EvidenceDraftPhoto['metadata']['location_provenance']): string {
  switch (provenance) {
    case 'CAPTURE_TIME_DEVICE_FIX':
      return 'CAPTURE_TIME_DEVICE_FIX · Captured with photo'
    case 'SUBMISSION_TIME_DEVICE_FIX':
      return 'SUBMISSION_TIME_DEVICE_FIX · Attached at submission time'
    case 'NONE':
    default:
      return 'NONE · No location attached'
  }
}

function locationPlainSummary(status: LocationStatus): { label: string; hint: string } {
  switch (status) {
    case 'ACQUIRED':
      return {
        label: 'Location attached',
        hint: 'Self-reported browser reading; verified against zone boundary after upload.',
      }
    case 'POOR_ACCURACY':
      return {
        label: 'Low GPS accuracy',
        hint: 'Signal weak; boundary check may mark accuracy as low.',
      }
    case 'PERMISSION_DENIED':
    case 'PERMISSION_UNAVAILABLE':
      return {
        label: 'Location denied',
        hint: 'Continuing without device coordinates.',
      }
    case 'TIMEOUT':
    case 'POSITION_UNAVAILABLE':
    case 'INSECURE_CONTEXT':
    case 'UNSUPPORTED':
    case 'INVALID':
    case 'STALE':
      return {
        label: 'Location unavailable',
        hint: 'Continuing without fresh coordinates.',
      }
    case 'SKIPPED':
    default:
      return {
        label: 'No location attached',
        hint: 'Optional for this workflow.',
      }
  }
}

export function EvidenceCaptureComposer({
  requirementId,
  requirementLabel,
  drafts,
  isUploading,
  transfer = null,
  uploadingDraftId,
  uploadErrorByDraftId = {},
  disabled,
  onAddDrafts,
  onReplaceExistingDrafts,
  onUpdateDraftsLocation,
  onRemoveDraft,
  onUploadDraft,
  preferCameraFirst,
}: EvidenceCaptureComposerProps) {
  const baseId = useId()
  const fileInputId = `${baseId}-file`
  const nativeCameraInputId = `${baseId}-native-camera`
  const fileInputRef = useRef<HTMLInputElement>(null)
  const nativeCameraInputRef = useRef<HTMLInputElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const mountedRef = useRef(true)

  const [activeTab, setActiveTab] = useState<CaptureTab>(() =>
    preferCameraFirst === true
      ? 'camera'
      : preferCameraFirst === false
        ? 'existing'
        : detectMobileCameraDefault(),
  )
  const [cameraOpen, setCameraOpen] = useState(false)
  const [cameraOpening, setCameraOpening] = useState(false)
  const [cameraStreamActive, setCameraStreamActive] = useState(false)
  const [cameraError, setCameraError] = useState<CameraFailure | null>(null)
  const [fileSelectionError, setFileSelectionError] = useState<string | null>(null)

  const [acquiringLocation, setAcquiringLocation] = useState(false)
  const [locationFeedback, setLocationFeedback] = useState<DeviceLocationReading | null>(null)
  const [geoDeniedInSession, setGeoDeniedInSession] = useState(false)

  function releaseCameraStream() {
    if (streamRef.current) {
      stopMediaStream(streamRef.current)
      streamRef.current = null
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null
    }
    setCameraStreamActive(false)
  }

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      if (streamRef.current) {
        stopMediaStream(streamRef.current)
        streamRef.current = null
      }
    }
  }, [])

  // Bind MediaStream to <video> whenever camera preview opens
  useEffect(() => {
    const videoEl = videoRef.current
    if (cameraOpen && cameraStreamActive && videoEl && streamRef.current) {
      videoEl.srcObject = streamRef.current
      if (typeof videoEl.play === 'function') {
        try {
          const playResult = videoEl.play() as Promise<void> | undefined
          if (playResult && typeof playResult.catch === 'function') {
            void playResult.catch(() => {
              // Autoplay may be a no-op in headless/test environments.
            })
          }
        } catch {
          // Ignore jsdom unimplemented HTMLMediaElement.play().
        }
      }
    }
  }, [cameraOpen, cameraStreamActive])

  function handleSwitchTab(nextTab: CaptureTab) {
    if (nextTab === activeTab) {
      return
    }
    if (activeTab === 'camera') {
      releaseCameraStream()
      setCameraOpen(false)
      setCameraOpening(false)
    }
    setCameraError(null)
    setFileSelectionError(null)
    setLocationFeedback(null)
    setActiveTab(nextTab)
  }

  async function handleOpenCamera() {
    setCameraError(null)
    setFileSelectionError(null)
    setLocationFeedback(null)
    setCameraOpen(true)
    setCameraOpening(true)
    try {
      const stream = await requestRearCameraStream()
      if (!mountedRef.current) {
        stopMediaStream(stream)
        return
      }
      releaseCameraStream()
      streamRef.current = stream
      setCameraStreamActive(true)
    } catch (err: unknown) {
      releaseCameraStream()
      setCameraOpen(false)
      const failure: CameraFailure =
        err && typeof err === 'object' && 'code' in err && 'message' in err
          ? (err as CameraFailure)
          : {
              code: 'CAMERA_HARDWARE_ERROR',
              message: 'Unable to open device camera.',
            }
      setCameraError(failure)
    } finally {
      if (mountedRef.current) {
        setCameraOpening(false)
      }
    }
  }

  function handleCloseCamera() {
    releaseCameraStream()
    setCameraOpen(false)
    setCameraOpening(false)
    setLocationFeedback(null)
  }

  async function captureCameraFrame(reading: DeviceLocationReading | null) {
    const videoEl = videoRef.current
    if (!videoEl || !cameraStreamActive) {
      setCameraError({
        code: 'CAMERA_HARDWARE_ERROR',
        message: 'Camera stream is not active. Open the camera before capturing.',
      })
      return
    }

    const photoId = createStablePhotoId()
    try {
      const capturedFile = await captureVideoFrameToJpegFile(videoEl, photoId)
      const photoCapturedAtIso = new Date().toISOString()
      const previewUrl = URL.createObjectURL(capturedFile)
      const metadata = buildPhotoLocationMetadata({
        captureMethod: 'IN_APP_CAMERA',
        reading,
        photoCapturedAtIso,
      })

      const draft: EvidenceDraftPhoto = {
        id: photoId,
        requirementId,
        file: capturedFile,
        previewUrl,
        metadata,
        submitted_at: null,
      }
      onAddDrafts(requirementId, [draft])
      handleCloseCamera()
    } catch (err: unknown) {
      releaseCameraStream()
      setCameraOpen(false)
      const failure: CameraFailure =
        err && typeof err === 'object' && 'code' in err && 'message' in err
          ? (err as CameraFailure)
          : {
              code: 'CAMERA_HARDWARE_ERROR',
              message: 'Failed to capture photograph from camera stream.',
            }
      setCameraError(failure)
    }
  }

  async function handleCaptureWithLocation() {
    setCameraError(null)
    setLocationFeedback(null)

    if (geoDeniedInSession) {
      setLocationFeedback({
        latitude: null,
        longitude: null,
        accuracy_m: null,
        location_acquired_at: null,
        location_status: 'PERMISSION_DENIED',
        status_detail:
          'Location permission was denied earlier in this session. Use Continue Without Location or enable permission in browser settings.',
      })
      return
    }

    setAcquiringLocation(true)
    try {
      const reading = await acquireFreshDeviceLocation()
      if (!mountedRef.current) {
        return
      }
      if (reading.location_status === 'PERMISSION_DENIED') {
        setGeoDeniedInSession(true)
      }
      if (reading.latitude === null || reading.longitude === null) {
        setLocationFeedback(reading)
        return
      }
      await captureCameraFrame(reading)
    } finally {
      if (mountedRef.current) {
        setAcquiringLocation(false)
      }
    }
  }

  async function handleContinueWithoutLocation() {
    setLocationFeedback(null)
    await captureCameraFrame(null)
  }

  function handleSelectExistingFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) {
      return
    }
    setLocationFeedback(null)
    setFileSelectionError(null)
    const created: EvidenceDraftPhoto[] = []
    const rejectedNames: string[] = []
    for (let i = 0; i < fileList.length; i += 1) {
      const file = fileList[i]
      if (!isAllowedEvidenceFile(file)) {
        rejectedNames.push(file.name)
        continue
      }
      const photoId = createStablePhotoId()
      created.push({
        id: photoId,
        requirementId,
        file,
        previewUrl: URL.createObjectURL(file),
        metadata: buildPhotoLocationMetadata({
          captureMethod: 'EXISTING_PHOTO',
          reading: null,
          photoCapturedAtIso: null,
        }),
        submitted_at: null,
      })
    }
    if (rejectedNames.length > 0) {
      setFileSelectionError(
        `Unsupported file${rejectedNames.length === 1 ? '' : 's'} (${rejectedNames.join(', ')}). Only JPEG (.jpg, .jpeg) and PNG (.png) photographs are accepted.`,
      )
    }
    if (created.length > 0) {
      onReplaceExistingDrafts(requirementId, created)
    }
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
    if (nativeCameraInputRef.current) {
      nativeCameraInputRef.current.value = ''
    }
  }

  async function handleAttachSubmissionLocation() {
    if (drafts.length === 0) {
      return
    }
    if (geoDeniedInSession) {
      setLocationFeedback({
        latitude: null,
        longitude: null,
        accuracy_m: null,
        location_acquired_at: null,
        location_status: 'PERMISSION_DENIED',
        status_detail:
          'Location permission was denied earlier in this session. Continuing without submission-time location.',
      })
      return
    }

    setAcquiringLocation(true)
    setLocationFeedback(null)
    try {
      const reading = await acquireFreshDeviceLocation()
      if (!mountedRef.current) {
        return
      }
      if (reading.location_status === 'PERMISSION_DENIED') {
        setGeoDeniedInSession(true)
      }
      setLocationFeedback(reading)

      onUpdateDraftsLocation(requirementId, (prev) =>
        prev.map((draft) => {
          if (draft.metadata.capture_method !== 'EXISTING_PHOTO') {
            return draft
          }
          return {
            ...draft,
            metadata: buildPhotoLocationMetadata({
              captureMethod: 'EXISTING_PHOTO',
              reading,
              photoCapturedAtIso: null,
            }),
          }
        }),
      )
    } finally {
      if (mountedRef.current) {
        setAcquiringLocation(false)
      }
    }
  }

  const existingDrafts = drafts.filter((d) => d.metadata.capture_method === 'EXISTING_PHOTO')
  const firstDraft = drafts[0] ?? null

  return (
    <div className="mt-2.5 flex flex-col gap-2.5 border-t border-line-200 pt-2.5">
      {/* Workflow Mode Selector */}
      <div
        role="group"
        aria-label={`Evidence capture workflow for ${requirementLabel}`}
        className="flex flex-wrap gap-2"
      >
        <Button
          type="button"
          variant={activeTab === 'camera' ? 'primary' : 'secondary'}
          className="ui-button--compact min-h-11 flex-1 sm:flex-none lg:min-h-9"
          aria-pressed={activeTab === 'camera'}
          disabled={disabled || acquiringLocation}
          onClick={() => handleSwitchTab('camera')}
        >
          Take Photo
        </Button>
        <Button
          type="button"
          variant={activeTab === 'existing' ? 'primary' : 'secondary'}
          className="ui-button--compact min-h-11 flex-1 sm:flex-none lg:min-h-9"
          aria-pressed={activeTab === 'existing'}
          disabled={disabled || acquiringLocation}
          onClick={() => handleSwitchTab('existing')}
        >
          Upload Existing Photo
        </Button>
      </div>

      {fileSelectionError && (
        <Alert
          role="alert"
          className="flex flex-wrap items-start justify-between gap-2 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12px] text-hazard-crimson-700"
        >
          <span className="min-w-0 flex-1 text-graphite-900">{fileSelectionError}</span>
          <Button
            type="button"
            size="compact"
            variant="secondary"
            onClick={() => setFileSelectionError(null)}
          >
            Dismiss
          </Button>
        </Alert>
      )}

      {/* Mode 1: Upload Existing Photo (Gallery / File Picker) */}
      {activeTab === 'existing' && (
        <div className="flex flex-col gap-2.5">
          <label htmlFor={fileInputId} className="text-[12.5px] font-semibold text-graphite-700">
            Select JPEG or PNG photo for {requirementLabel}
          </label>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <Input
              ref={fileInputRef}
              id={fileInputId}
              type="file"
              multiple
              accept="image/jpeg,image/png,.jpg,.jpeg,.png"
              disabled={disabled || isUploading}
              onChange={(e) => handleSelectExistingFiles(e.target.files)}
              className="min-h-11 min-w-0 flex-1 text-[13px] text-graphite-900 file:mr-2 file:min-h-9 file:rounded-control file:border file:border-line-300 file:bg-survey-50 file:px-3 file:text-[12.5px] file:font-semibold file:text-graphite-900"
            />
            <Button
              type="button"
              disabled={!firstDraft || disabled || isUploading}
              onClick={() => {
                if (firstDraft && !disabled && !isUploading) {
                  onUploadDraft(requirementId, firstDraft)
                }
              }}
              variant="primary"
              className="min-h-12 w-full shrink-0 sm:min-h-11 sm:w-auto"
            >
              {isUploading && uploadingDraftId === firstDraft?.id ? 'Uploading...' : 'Upload'}
            </Button>
          </div>

          {existingDrafts.length > 0 && (
            <div className="flex flex-col justify-between gap-2 rounded-control border border-line-200 bg-survey-50 p-2.5 text-[12px] sm:flex-row sm:items-center">
              <p className="min-w-0 flex-1 text-graphite-700">
                Original photo capture time: not established by this workflow.{' '}
                {geoDeniedInSession
                  ? 'Location permission denied for this session; continuing without location.'
                  : 'You may optionally attach your current submission-time device location.'}
              </p>
              <Button
                type="button"
                variant="outline"
                className="min-h-11 w-full shrink-0 sm:w-auto"
                disabled={disabled || acquiringLocation || geoDeniedInSession}
                onClick={() => void handleAttachSubmissionLocation()}
              >
                {acquiringLocation
                  ? 'Acquiring Location...'
                  : 'Attach Submission-Time Location'}
              </Button>
            </div>
          )}
        </div>
      )}

      {/* Mode 2: Take Photo (In-App Rear Camera + Native Camera Fallback) */}
      {activeTab === 'camera' && (
        <div className="flex flex-col gap-2.5 rounded-control border border-line-300 bg-survey-50 p-3">
          <input
            ref={nativeCameraInputRef}
            id={nativeCameraInputId}
            type="file"
            accept="image/jpeg,image/png,.jpg,.jpeg,.png"
            capture="environment"
            disabled={disabled || isUploading}
            onChange={(e) => handleSelectExistingFiles(e.target.files)}
            className="visually-hidden"
            aria-label={`Capture photo with device camera app for ${requirementLabel}`}
          />
          {!cameraOpen && (
            <div className="flex flex-col justify-between gap-2.5 sm:flex-row sm:items-center">
              <p className="text-[12.5px] text-graphite-700">
                Opens rear-facing camera when supported and attaches a self-reported device GPS
                reading alongside the frame.
              </p>
              <div className="flex flex-col gap-2 sm:flex-row sm:shrink-0">
                <Button
                  type="button"
                  variant="primary"
                  className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                  disabled={disabled || cameraOpening}
                  onClick={() => void handleOpenCamera()}
                >
                  {cameraOpening ? 'Starting Camera...' : 'Open Camera'}
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 w-full sm:w-auto"
                  disabled={disabled || isUploading}
                  onClick={() => nativeCameraInputRef.current?.click()}
                >
                  Use Device Camera App
                </Button>
              </div>
            </div>
          )}

          {cameraError && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12.5px] text-hazard-crimson-700"
            >
              <p className="font-semibold text-graphite-900">Camera unavailable ({cameraError.code})</p>
              <p className="mt-0.5 text-graphite-800">{cameraError.message}</p>
              <div className="mt-2.5 flex flex-col gap-2 sm:flex-row">
                <Button
                  type="button"
                  variant="primary"
                  className="min-h-11 w-full sm:w-auto"
                  disabled={disabled || isUploading}
                  onClick={() => nativeCameraInputRef.current?.click()}
                >
                  Use Device Camera App
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 w-full sm:w-auto"
                  onClick={() => handleSwitchTab('existing')}
                >
                  Switch to Upload Existing Photo
                </Button>
              </div>
            </Alert>
          )}

          {cameraOpen && (
            <div className="flex flex-col gap-2.5">
              <div className="photo-canvas overflow-hidden rounded-control border border-line-300">
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  aria-label={`Live camera preview for ${requirementLabel}`}
                  className="mx-auto max-h-[280px] w-full object-contain"
                />
              </div>

              {acquiringLocation && (
                <Alert
                  role="status"
                  className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-2.5 text-[12px] text-survey-blue-700"
                >
                  Requesting fresh device location (high accuracy, timeout 15s)...
                </Alert>
              )}

              <div className="flex flex-col gap-2 sm:flex-row">
                <Button
                  type="button"
                  variant="primary"
                  className="min-h-12 w-full sm:min-h-11 sm:flex-1"
                  disabled={!cameraStreamActive || acquiringLocation || disabled}
                  onClick={() => void handleCaptureWithLocation()}
                >
                  {acquiringLocation ? 'Acquiring Location...' : 'Capture with Location'}
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 w-full sm:w-auto"
                  disabled={!cameraStreamActive || acquiringLocation || disabled}
                  onClick={() => void handleContinueWithoutLocation()}
                >
                  Continue Without Location
                </Button>
                <Button
                  type="button"
                  variant="quiet"
                  className="min-h-11 w-full sm:w-auto"
                  disabled={acquiringLocation}
                  onClick={handleCloseCamera}
                >
                  Close Camera
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Location Acquisition Status / Error Banner */}
      {locationFeedback && locationFeedback.latitude === null && (
        <Alert
          role="alert"
          className="rounded-control border border-fault-rust-700 bg-fault-rust-100 p-2.5 text-[12px] text-fault-rust-700"
        >
          <p className="tabular-nums-mono font-semibold">{locationFeedback.location_status}</p>
          <p className="mt-0.5 text-graphite-900">{locationFeedback.status_detail}</p>
          {activeTab === 'camera' && cameraOpen && cameraStreamActive && (
            <Button
              type="button"
              variant="secondary"
              className="mt-2 min-h-11 lg:min-h-9"
              onClick={() => void handleContinueWithoutLocation()}
            >
              Continue Without Location
            </Button>
          )}
        </Alert>
      )}

      {/* Staged Per-Photo Draft Queue with Independent Location Metadata */}
      {drafts.length > 0 && (
        <ul
          className="flex flex-col gap-2"
          aria-label={`Staged evidence drafts for ${requirementLabel}`}
        >
          {drafts.map((draft, idx) => {
            const { metadata } = draft
            const isDraftUploading = isUploading && uploadingDraftId === draft.id
            const draftError = uploadErrorByDraftId[draft.id]
            const hasCoords = metadata.latitude !== null && metadata.longitude !== null
            const locPlain = locationPlainSummary(metadata.location_status)
            return (
              <li
                key={draft.id}
                className="flex flex-col gap-2.5 rounded-control border border-line-300 bg-drafting-0 p-3 text-[12px]"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
                  <img
                    src={draft.previewUrl}
                    alt={`Draft photograph ${idx + 1} for ${requirementLabel}`}
                    className="h-44 w-full shrink-0 rounded-control border border-line-200 object-cover sm:h-28 sm:w-40"
                  />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="truncate text-[13px] font-semibold text-graphite-900">
                        {draft.file.name}
                      </span>
                      <Badge
                        className={`border ${
                          draftError
                            ? 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
                            : isDraftUploading
                              ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                              : locationBadgeClass(metadata.location_status)
                        }`}
                      >
                        {draftError
                          ? draftError.startsWith('Outcome unknown') ? 'Check receipt' : 'Upload failed'
                          : isDraftUploading
                            ? 'Uploading...'
                            : locPlain.label}
                      </Badge>
                    </div>
                    <p className="text-[12px] text-graphite-700">
                      Photo selected ({formatBytes(draft.file.size)}) ·{' '}
                      {metadata.capture_method === 'IN_APP_CAMERA'
                        ? 'In-app camera'
                        : 'Gallery selection'}
                    </p>
                    <p className="text-[12px] text-graphite-700">{locPlain.hint}</p>
                  </div>
                </div>

                {isDraftUploading && (
                  <div className="space-y-1 rounded-control bg-survey-blue-100 p-3">
                    <progress aria-label="Photo transfer" className="block w-full accent-survey-blue-700"
                      max={1} value={transfer ?? undefined} />
                    <p className="text-sm font-semibold">
                      {transfer == null ? 'Transferring photo' : transfer >= 1
                        ? 'Transferred · awaiting server confirmation'
                        : Math.floor(transfer * 100) + '% transferred'}
                    </p>
                    <p className="text-sm">Keep this page open until storage is confirmed.</p>
                  </div>
                )}
                {draftError && (
                  <Alert
                    role="alert"
                    className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12px] text-hazard-crimson-700"
                  >
                    <p className="font-semibold text-graphite-900">{draftError.startsWith('Outcome unknown') ? 'Storage not confirmed' : 'Upload could not be saved'}</p>
                    <p className="mt-0.5 text-graphite-800">{draftError}</p>
                  </Alert>
                )}

                <details className="rounded-control border border-line-200 bg-survey-50 px-2.5 py-1.5 text-xs">
                  <summary className="cursor-pointer font-semibold text-graphite-700 hover:text-graphite-900">
                    Technical location &amp; capture details (self-reported)
                  </summary>
                  <p className="mt-1.5 text-xs font-medium text-graphite-700">
                    {provenanceLabel(metadata.location_provenance)}
                  </p>
                  <dl className="mt-1.5 grid grid-cols-1 gap-x-3 gap-y-1 border-t border-line-200 pt-1.5 sm:grid-cols-2">
                    <div>
                      <dt className="text-xs font-semibold text-graphite-500">
                        Location Status
                      </dt>
                      <dd className="tabular-nums-mono text-graphite-900">
                        {metadata.location_status}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold text-graphite-500">
                        Coordinates (Self-reported)
                      </dt>
                      <dd className="tabular-nums-mono text-graphite-900">
                        {hasCoords
                          ? `${metadata.latitude?.toFixed(6)}, ${metadata.longitude?.toFixed(6)}`
                          : 'Not recorded'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold text-graphite-500">GPS Accuracy</dt>
                      <dd
                        className={`tabular-nums-mono ${
                          metadata.location_status === 'POOR_ACCURACY'
                            ? 'font-semibold text-fault-rust-700'
                            : 'text-graphite-900'
                        }`}
                      >
                        {metadata.accuracy_m !== null
                          ? `±${metadata.accuracy_m} m${
                              metadata.accuracy_m > POOR_ACCURACY_THRESHOLD_M
                                ? ' (Poor accuracy)'
                                : ''
                            }`
                          : 'N/A'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold text-graphite-500">
                        Location Acquired (UTC)
                      </dt>
                      <dd className="break-all tabular-nums-mono text-graphite-900">
                        {metadata.location_acquired_at ?? 'Not recorded'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-semibold text-graphite-500">
                        Photo Captured (UTC)
                      </dt>
                      <dd className="break-all tabular-nums-mono text-graphite-900">
                        {metadata.capture_method === 'EXISTING_PHOTO'
                          ? 'Not established (existing photo)'
                          : (metadata.photo_captured_at ?? 'Not recorded')}
                      </dd>
                    </div>
                    {metadata.timestamp_delta_ms !== null && (
                      <div className="sm:col-span-2">
                        <dt className="text-xs font-semibold text-graphite-500">
                          Location-to-Capture Delta
                        </dt>
                        <dd className="tabular-nums-mono text-graphite-900">
                          {metadata.timestamp_delta_ms >= 0
                            ? `+${metadata.timestamp_delta_ms} ms`
                            : `${metadata.timestamp_delta_ms} ms`}
                        </dd>
                      </div>
                    )}
                  </dl>
                  <p className="mt-1.5 text-xs text-graphite-700">
                    In-memory draft: browser location is self-reported, not saved until upload succeeds, and verified against the zone boundary after upload. Uploaded photos strip EXIF metadata.
                  </p>
                </details>

                {metadata.status_detail && (
                  <p className="text-xs text-graphite-700">{metadata.status_detail}</p>
                )}

                <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
                  <Button
                    type="button"
                    variant={draftError ? 'danger' : 'primary'}
                    className="min-h-12 w-full sm:min-h-11 sm:w-auto"
                    disabled={disabled || isUploading}
                    onClick={() => {
                      if (!disabled && !isUploading) {
                        onUploadDraft(requirementId, draft)
                      }
                    }}
                  >
                    {isDraftUploading
                      ? 'Uploading...'
                      : draftError
                        ? 'Retry upload'
                        : 'Upload draft'}
                  </Button>
                  {metadata.capture_method === 'IN_APP_CAMERA' && (
                    <Button
                      type="button"
                      variant="secondary"
                      className="min-h-11 w-full sm:w-auto"
                      disabled={disabled || isUploading}
                      onClick={() => {
                        onRemoveDraft(requirementId, draft.id)
                        setActiveTab('camera')
                        void handleOpenCamera()
                      }}
                    >
                      Recapture
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="danger-outline"
                    className="min-h-11 w-full sm:w-auto"
                    disabled={disabled || isUploading}
                    onClick={() => {
                      setFileSelectionError(null)
                      onRemoveDraft(requirementId, draft.id)
                    }}
                  >
                    Remove
                  </Button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
