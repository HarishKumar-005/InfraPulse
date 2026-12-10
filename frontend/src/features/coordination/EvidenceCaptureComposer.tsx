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
  uploadingDraftId: string | null
  disabled: boolean
  onAddDrafts: (requirementId: string, newDrafts: EvidenceDraftPhoto[]) => void
  onReplaceExistingDrafts: (requirementId: string, newDrafts: EvidenceDraftPhoto[]) => void
  onUpdateDraftsLocation: (
    requirementId: string,
    updater: (prev: EvidenceDraftPhoto[]) => EvidenceDraftPhoto[],
  ) => void
  onRemoveDraft: (requirementId: string, draftId: string) => void
  onUploadDraft: (requirementId: string, draft: EvidenceDraftPhoto) => void
}

type CaptureTab = 'existing' | 'camera'

function formatBytes(sizeBytes: number): string {
  if (sizeBytes >= 1024 * 1024) {
    return `${(sizeBytes / (1024 * 1024)).toFixed(2)} MB`
  }
  if (sizeBytes >= 1024) {
    return `${(sizeBytes / 1024).toFixed(1)} KB`
  }
  return `${sizeBytes} B`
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

export function EvidenceCaptureComposer({
  requirementId,
  requirementLabel,
  drafts,
  isUploading,
  uploadingDraftId,
  disabled,
  onAddDrafts,
  onReplaceExistingDrafts,
  onUpdateDraftsLocation,
  onRemoveDraft,
  onUploadDraft,
}: EvidenceCaptureComposerProps) {
  const baseId = useId()
  const fileInputId = `${baseId}-file`
  const fileInputRef = useRef<HTMLInputElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const mountedRef = useRef(true)

  const [activeTab, setActiveTab] = useState<CaptureTab>('existing')
  const [cameraOpen, setCameraOpen] = useState(false)
  const [cameraOpening, setCameraOpening] = useState(false)
  const [cameraStreamActive, setCameraStreamActive] = useState(false)
  const [cameraError, setCameraError] = useState<CameraFailure | null>(null)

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
    setLocationFeedback(null)
    setActiveTab(nextTab)
  }

  async function handleOpenCamera() {
    setCameraError(null)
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
    const created: EvidenceDraftPhoto[] = []
    for (let i = 0; i < fileList.length; i += 1) {
      const file = fileList[i]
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
    onReplaceExistingDrafts(requirementId, created)
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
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
          variant={activeTab === 'existing' ? 'primary' : 'secondary'}
          className="ui-button--compact min-h-11 lg:min-h-9"
          aria-pressed={activeTab === 'existing'}
          disabled={disabled || acquiringLocation}
          onClick={() => handleSwitchTab('existing')}
        >
          Upload Existing Photo
        </Button>
        <Button
          type="button"
          variant={activeTab === 'camera' ? 'primary' : 'secondary'}
          className="ui-button--compact min-h-11 lg:min-h-9"
          aria-pressed={activeTab === 'camera'}
          disabled={disabled || acquiringLocation}
          onClick={() => handleSwitchTab('camera')}
        >
          Take Photo
        </Button>
      </div>

      {/* Mode 1: Upload Existing Photo */}
      {activeTab === 'existing' && (
        <div className="flex flex-col gap-2">
          <label htmlFor={fileInputId} className="text-[12px] font-semibold text-graphite-700">
            Select JPEG or PNG photo for {requirementLabel}
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <Input
              ref={fileInputRef}
              id={fileInputId}
              type="file"
              multiple
              accept="image/jpeg,image/png,.jpg,.jpeg,.png"
              disabled={disabled || isUploading}
              onChange={(e) => handleSelectExistingFiles(e.target.files)}
              className="min-w-0 flex-1 text-[12px] text-graphite-900 file:mr-2 file:min-h-11 file:rounded-control file:border file:border-line-300 file:bg-survey-50 file:px-2.5 file:text-[12px] file:font-semibold file:text-graphite-900 lg:file:min-h-8"
            />
            <Button
              type="button"
              disabled={!firstDraft || disabled || isUploading}
              onClick={() => {
                if (firstDraft) {
                  onUploadDraft(requirementId, firstDraft)
                }
              }}
              variant="primary"
              className="min-h-11 shrink-0 lg:min-h-9"
            >
              {isUploading && uploadingDraftId === firstDraft?.id ? 'Uploading...' : 'Upload'}
            </Button>
          </div>

          {existingDrafts.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-200 bg-survey-50 p-2.5 text-[12px]">
              <p className="min-w-0 flex-1 text-graphite-700">
                Original photo capture time: not established by this workflow.{' '}
                {geoDeniedInSession
                  ? 'Location permission denied for this session; continuing without location.'
                  : 'You may optionally attach your current submission-time device location.'}
              </p>
              <Button
                type="button"
                variant="outline"
                className="min-h-11 shrink-0 lg:min-h-9"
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

      {/* Mode 2: Take Photo (In-App Camera) */}
      {activeTab === 'camera' && (
        <div className="flex flex-col gap-2 rounded-control border border-line-300 bg-survey-50 p-3">
          {!cameraOpen && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[12px] text-graphite-700">
                Opens rear-facing camera when available and captures a fresh GPS reading alongside
                the frame.
              </p>
              <Button
                type="button"
                variant="primary"
                className="min-h-11 lg:min-h-9"
                disabled={disabled || cameraOpening}
                onClick={() => void handleOpenCamera()}
              >
                {cameraOpening ? 'Starting Camera...' : 'Open Camera'}
              </Button>
            </div>
          )}

          {cameraError && (
            <Alert
              role="alert"
              className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-2.5 text-[12px] text-hazard-crimson-700"
            >
              <p className="tabular-nums-mono font-semibold">{cameraError.code}</p>
              <p className="mt-0.5 text-graphite-900">{cameraError.message}</p>
              <Button
                type="button"
                variant="secondary"
                className="mt-2 min-h-11 lg:min-h-9"
                onClick={() => handleSwitchTab('existing')}
              >
                Switch to Upload Existing Photo
              </Button>
            </Alert>
          )}

          {cameraOpen && (
            <div className="flex flex-col gap-2">
              <div className="photo-canvas overflow-hidden rounded-control border border-line-300">
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  aria-label={`Live camera preview for ${requirementLabel}`}
                  className="mx-auto max-h-[260px] w-full object-contain"
                />
              </div>

              {acquiringLocation && (
                <Alert
                  role="status"
                  className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-2 text-[12px] text-survey-blue-700"
                >
                  Requesting fresh device location (high accuracy, timeout 15s)...
                </Alert>
              )}

              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="primary"
                  className="min-h-11 flex-1 lg:min-h-9"
                  disabled={!cameraStreamActive || acquiringLocation || disabled}
                  onClick={() => void handleCaptureWithLocation()}
                >
                  {acquiringLocation ? 'Acquiring Location...' : 'Capture with Location'}
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="min-h-11 lg:min-h-9"
                  disabled={!cameraStreamActive || acquiringLocation || disabled}
                  onClick={() => void handleContinueWithoutLocation()}
                >
                  Continue Without Location
                </Button>
                <Button
                  type="button"
                  variant="quiet"
                  className="min-h-11 lg:min-h-9"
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
            const hasCoords = metadata.latitude !== null && metadata.longitude !== null
            return (
              <li
                key={draft.id}
                className="flex flex-col gap-2 rounded-control border border-line-300 bg-drafting-0 p-2.5 text-[12px]"
              >
                <div className="flex flex-wrap items-start gap-2.5">
                  <img
                    src={draft.previewUrl}
                    alt={`Draft photograph ${idx + 1} for ${requirementLabel}`}
                    className="h-16 w-20 shrink-0 rounded-control border border-line-200 object-cover"
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="truncate font-semibold text-graphite-900">
                        {draft.file.name}
                      </span>
                      <Badge className={`border ${locationBadgeClass(metadata.location_status)}`}>
                        {metadata.location_status}
                      </Badge>
                    </div>
                    <p className="mt-0.5 tabular-nums-mono text-graphite-700">
                      {formatBytes(draft.file.size)} · {metadata.capture_method}
                    </p>
                    <p className="mt-0.5 text-[11.5px] font-medium text-graphite-700">
                      {provenanceLabel(metadata.location_provenance)}
                    </p>
                  </div>
                </div>

                <dl className="grid grid-cols-1 gap-x-3 gap-y-1 rounded-control border border-line-200 bg-survey-50 p-2 sm:grid-cols-2">
                  <div>
                    <dt className="text-[11px] font-semibold text-graphite-500">
                      Coordinates (Self-reported)
                    </dt>
                    <dd className="tabular-nums-mono text-graphite-900">
                      {hasCoords
                        ? `${metadata.latitude?.toFixed(6)}, ${metadata.longitude?.toFixed(6)}`
                        : 'Not recorded'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] font-semibold text-graphite-500">GPS Accuracy</dt>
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
                    <dt className="text-[11px] font-semibold text-graphite-500">
                      Location Acquired (UTC)
                    </dt>
                    <dd className="break-all tabular-nums-mono text-graphite-900">
                      {metadata.location_acquired_at ?? 'Not recorded'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] font-semibold text-graphite-500">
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
                      <dt className="text-[11px] font-semibold text-graphite-500">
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

                {metadata.status_detail && (
                  <p className="text-[11.5px] text-graphite-700">{metadata.status_detail}</p>
                )}

                <p className="rounded-control border border-dashed border-advisory-indigo-700 bg-advisory-indigo-100 px-2 py-1 text-[11px] text-advisory-indigo-700">
                  In-memory draft: browser location is self-reported, not cryptographic proof, and
                  is not saved until upload succeeds. Uploaded photo strips EXIF metadata.
                </p>

                <div className="flex flex-wrap justify-end gap-2">
                  {metadata.capture_method === 'IN_APP_CAMERA' && (
                    <Button
                      type="button"
                      variant="secondary"
                      className="ui-button--compact min-h-11 lg:min-h-8"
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
                    className="ui-button--compact min-h-11 lg:min-h-8"
                    disabled={disabled || isUploading}
                    onClick={() => onRemoveDraft(requirementId, draft.id)}
                  >
                    Remove
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    className="ui-button--compact min-h-11 lg:min-h-8"
                    disabled={disabled || isUploading}
                    onClick={() => onUploadDraft(requirementId, draft)}
                  >
                    {isDraftUploading ? 'Uploading...' : 'Upload draft'}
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
