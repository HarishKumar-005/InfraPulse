export type EvidenceCaptureMethod = 'IN_APP_CAMERA' | 'EXISTING_PHOTO'

export type LocationProvenance =
  | 'CAPTURE_TIME_DEVICE_FIX'
  | 'SUBMISSION_TIME_DEVICE_FIX'
  | 'NONE'

export type LocationStatus =
  | 'ACQUIRED'
  | 'POOR_ACCURACY'
  | 'PERMISSION_DENIED'
  | 'PERMISSION_UNAVAILABLE'
  | 'TIMEOUT'
  | 'POSITION_UNAVAILABLE'
  | 'UNSUPPORTED'
  | 'INSECURE_CONTEXT'
  | 'SKIPPED'
  | 'INVALID'
  | 'STALE'

export type CameraErrorCode =
  | 'CAMERA_PERMISSION_DENIED'
  | 'NO_CAMERA_DEVICE'
  | 'CAMERA_HARDWARE_ERROR'
  | 'CAMERA_UNSUPPORTED'
  | 'INSECURE_CONTEXT'

export interface PhotoLocationMetadata {
  latitude: number | null
  longitude: number | null
  accuracy_m: number | null
  location_acquired_at: string | null
  photo_captured_at: string | null
  capture_method: EvidenceCaptureMethod
  location_provenance: LocationProvenance
  location_status: LocationStatus
  timestamp_delta_ms: number | null
  status_detail: string | null
}

export interface EvidenceDraftPhoto {
  id: string
  requirementId: string
  file: File
  previewUrl: string
  metadata: PhotoLocationMetadata
  submitted_at: string | null
}

export interface CameraFailure {
  code: CameraErrorCode
  message: string
}

export interface DeviceLocationReading {
  latitude: number | null
  longitude: number | null
  accuracy_m: number | null
  location_acquired_at: string | null
  location_status: LocationStatus
  status_detail: string
}
