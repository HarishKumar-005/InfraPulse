import type {
  CameraFailure,
  DeviceLocationReading,
  EvidenceCaptureMethod,
  LocationProvenance,
  PhotoLocationMetadata,
} from '../types/evidenceCapture'

export const GEOLOCATION_TIMEOUT_MS = 15_000
export const MAX_ACCEPTABLE_FIX_AGE_MS = 60_000
export const POOR_ACCURACY_THRESHOLD_M = 100

export function stopMediaStream(stream: MediaStream | null | undefined): void {
  if (!stream) {
    return
  }
  for (const track of stream.getTracks()) {
    try {
      track.stop()
    } catch {
      // Best-effort cleanup when hardware/browser already terminated track.
    }
  }
}

export function isSecureBrowserContext(): boolean {
  if (typeof window === 'undefined') {
    return true
  }
  if (typeof window.isSecureContext === 'boolean') {
    return window.isSecureContext
  }
  const protocol = window.location?.protocol
  const hostname = window.location?.hostname
  return protocol === 'https:' || hostname === 'localhost' || hostname === '127.0.0.1'
}

export function mapCameraError(err: unknown): CameraFailure {
  if (!isSecureBrowserContext()) {
    return {
      code: 'INSECURE_CONTEXT',
      message:
        'Camera capture requires a secure HTTPS (or localhost) context. Use Upload Existing Photo instead.',
    }
  }
  const name =
    err && typeof err === 'object' && 'name' in err
      ? String((err as { name: unknown }).name)
      : ''

  if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError') {
    return {
      code: 'CAMERA_PERMISSION_DENIED',
      message:
        'Camera permission was denied. Enable camera access in browser settings or switch to Upload Existing Photo.',
    }
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError' || name === 'OverconstrainedError') {
    return {
      code: 'NO_CAMERA_DEVICE',
      message:
        'No compatible camera device was found on this device. Switch to Upload Existing Photo.',
    }
  }
  return {
    code: 'CAMERA_HARDWARE_ERROR',
    message:
      'Unable to start camera hardware stream (in use or unavailable). Switch to Upload Existing Photo.',
  }
}

export async function requestRearCameraStream(): Promise<MediaStream> {
  if (!isSecureBrowserContext()) {
    throw {
      code: 'INSECURE_CONTEXT',
      message:
        'Camera capture requires HTTPS or localhost. Browser camera access is unavailable over insecure HTTP.',
    } satisfies CameraFailure
  }
  if (
    typeof navigator === 'undefined' ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== 'function'
  ) {
    throw {
      code: 'CAMERA_UNSUPPORTED',
      message:
        'This browser does not support MediaDevices camera capture. Use Upload Existing Photo instead.',
    } satisfies CameraFailure
  }

  try {
    return await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' } },
      audio: false,
    })
  } catch (err: unknown) {
    const name =
      err && typeof err === 'object' && 'name' in err
        ? String((err as { name: unknown }).name)
        : ''
    // Some desktop/virtual webcams reject facingMode constraints; retry with generic video once.
    if (name === 'OverconstrainedError') {
      try {
        return await navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      } catch (fallbackErr: unknown) {
        throw mapCameraError(fallbackErr)
      }
    }
    throw mapCameraError(err)
  }
}

export async function captureVideoFrameToJpegFile(
  video: HTMLVideoElement,
  fileId: string,
): Promise<File> {
  const width = video.videoWidth || 1280
  const height = video.videoHeight || 720
  if (width <= 0 || height <= 0) {
    throw {
      code: 'CAMERA_HARDWARE_ERROR',
      message: 'Camera video frame is not ready yet. Wait a moment and try capturing again.',
    } satisfies CameraFailure
  }

  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (!ctx) {
    throw {
      code: 'CAMERA_HARDWARE_ERROR',
      message: 'Unable to initialize 2D canvas context for photograph capture.',
    } satisfies CameraFailure
  }
  ctx.drawImage(video, 0, 0, width, height)

  const blob = await new Promise<Blob | null>((resolve) => {
    canvas.toBlob((result) => resolve(result), 'image/jpeg', 0.92)
  })
  if (!blob || blob.size === 0) {
    throw {
      code: 'CAMERA_HARDWARE_ERROR',
      message: 'Failed to encode captured camera frame as a JPEG image.',
    } satisfies CameraFailure
  }

  const safeShortId = fileId.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 12) || 'photo'
  return new File([blob], `camera-capture-${safeShortId}.jpg`, {
    type: 'image/jpeg',
    lastModified: Date.now(),
  })
}

async function queryGeolocationPermissionState(): Promise<PermissionState | 'unavailable'> {
  if (typeof navigator === 'undefined' || !navigator.permissions?.query) {
    return 'unavailable'
  }
  try {
    const status = await navigator.permissions.query({
      name: 'geolocation' as PermissionName,
    })
    return status.state
  } catch {
    return 'unavailable'
  }
}

export async function acquireFreshDeviceLocation(): Promise<DeviceLocationReading> {
  if (!isSecureBrowserContext()) {
    return {
      latitude: null,
      longitude: null,
      accuracy_m: null,
      location_acquired_at: null,
      location_status: 'INSECURE_CONTEXT',
      status_detail:
        'Device geolocation requires a secure HTTPS (or localhost) context. You can continue without location.',
    }
  }
  if (
    typeof navigator === 'undefined' ||
    !navigator.geolocation ||
    typeof navigator.geolocation.getCurrentPosition !== 'function'
  ) {
    return {
      latitude: null,
      longitude: null,
      accuracy_m: null,
      location_acquired_at: null,
      location_status: 'UNSUPPORTED',
      status_detail:
        'Device geolocation is not supported by this browser. You can continue without location.',
    }
  }

  const permissionState = await queryGeolocationPermissionState()
  if (permissionState === 'denied') {
    return {
      latitude: null,
      longitude: null,
      accuracy_m: null,
      location_acquired_at: null,
      location_status: 'PERMISSION_DENIED',
      status_detail:
        'Location permission is denied in browser settings. Not re-prompting; continue without location or enable permission manually.',
    }
  }

  return new Promise<DeviceLocationReading>((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const nowMs = Date.now()
        const coords = position?.coords
        const lat = coords?.latitude
        const lon = coords?.longitude
        const acc = coords?.accuracy
        const rawTs = typeof position?.timestamp === 'number' ? position.timestamp : nowMs

        if (
          typeof lat !== 'number' ||
          typeof lon !== 'number' ||
          !Number.isFinite(lat) ||
          !Number.isFinite(lon) ||
          lat < -90 ||
          lat > 90 ||
          lon < -180 ||
          lon > 180 ||
          typeof acc !== 'number' ||
          !Number.isFinite(acc) ||
          acc <= 0
        ) {
          resolve({
            latitude: null,
            longitude: null,
            accuracy_m: null,
            location_acquired_at: null,
            location_status: 'INVALID',
            status_detail:
              'Browser returned invalid or incomplete GPS coordinates. Continue without location or retry.',
          })
          return
        }

        if (!Number.isFinite(rawTs) || nowMs - rawTs > MAX_ACCEPTABLE_FIX_AGE_MS || rawTs - nowMs > 60_000) {
          resolve({
            latitude: null,
            longitude: null,
            accuracy_m: null,
            location_acquired_at: null,
            location_status: 'STALE',
            status_detail:
              'Returned device location timestamp was stale or outside valid bounds and was discarded.',
          })
          return
        }

        const acquiredIso = new Date(rawTs).toISOString()
        const roundedAcc = Math.round(acc * 10) / 10
        const isPoorAccuracy = roundedAcc > POOR_ACCURACY_THRESHOLD_M
        resolve({
          latitude: Number(lat.toFixed(6)),
          longitude: Number(lon.toFixed(6)),
          accuracy_m: roundedAcc,
          location_acquired_at: acquiredIso,
          location_status: isPoorAccuracy ? 'POOR_ACCURACY' : 'ACQUIRED',
          status_detail: isPoorAccuracy
            ? `Device reported low precision (±${roundedAcc} m > ${POOR_ACCURACY_THRESHOLD_M} m threshold). Reading is self-reported and unverified.`
            : `Fresh device fix acquired (±${roundedAcc} m). Self-reported reading; not verified against work zone.`,
        })
      },
      (geoErr) => {
        const code = geoErr?.code
        if (code === 1) {
          resolve({
            latitude: null,
            longitude: null,
            accuracy_m: null,
            location_acquired_at: null,
            location_status: 'PERMISSION_DENIED',
            status_detail:
              'Location permission was denied. You can continue without location.',
          })
          return
        }
        if (code === 3) {
          resolve({
            latitude: null,
            longitude: null,
            accuracy_m: null,
            location_acquired_at: null,
            location_status: 'TIMEOUT',
            status_detail:
              'Device location request timed out after 15 seconds. Retry or continue without location.',
          })
          return
        }
        if (code === 2) {
          resolve({
            latitude: null,
            longitude: null,
            accuracy_m: null,
            location_acquired_at: null,
            location_status: 'POSITION_UNAVAILABLE',
            status_detail:
              'Device position is currently unavailable (no GPS/network fix). Continue without location.',
          })
          return
        }
        resolve({
          latitude: null,
          longitude: null,
          accuracy_m: null,
          location_acquired_at: null,
          location_status: 'PERMISSION_UNAVAILABLE',
          status_detail:
            'Location permission state is unavailable. Continue without location.',
        })
      },
      {
        enableHighAccuracy: true,
        maximumAge: 0,
        timeout: GEOLOCATION_TIMEOUT_MS,
      },
    )
  })
}

export function buildPhotoLocationMetadata(args: {
  captureMethod: EvidenceCaptureMethod
  reading: DeviceLocationReading | null
  photoCapturedAtIso: string | null
}): PhotoLocationMetadata {
  const { captureMethod, reading, photoCapturedAtIso } = args

  if (!reading) {
    return {
      latitude: null,
      longitude: null,
      accuracy_m: null,
      location_acquired_at: null,
      photo_captured_at: photoCapturedAtIso,
      capture_method: captureMethod,
      location_provenance: 'NONE',
      location_status: 'SKIPPED',
      timestamp_delta_ms: null,
      status_detail: 'Captured without device location.',
    }
  }

  const hasCoords = reading.latitude !== null && reading.longitude !== null
  const provenance: LocationProvenance = !hasCoords
    ? 'NONE'
    : captureMethod === 'IN_APP_CAMERA'
      ? 'CAPTURE_TIME_DEVICE_FIX'
      : 'SUBMISSION_TIME_DEVICE_FIX'

  let deltaMs: number | null = null
  if (hasCoords && reading.location_acquired_at && photoCapturedAtIso) {
    const acquiredMs = Date.parse(reading.location_acquired_at)
    const capturedMs = Date.parse(photoCapturedAtIso)
    if (Number.isFinite(acquiredMs) && Number.isFinite(capturedMs)) {
      deltaMs = capturedMs - acquiredMs
    }
  }

  return {
    latitude: reading.latitude,
    longitude: reading.longitude,
    accuracy_m: reading.accuracy_m,
    location_acquired_at: reading.location_acquired_at,
    photo_captured_at: photoCapturedAtIso,
    capture_method: captureMethod,
    location_provenance: provenance,
    location_status: reading.location_status,
    timestamp_delta_ms: deltaMs,
    status_detail: reading.status_detail,
  }
}

export function createStablePhotoId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `photo-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}
