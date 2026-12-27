import { apiRequest } from './apiClient'
import type { EvidenceUploadResponse } from '../types/workPackage'
import { captureVideoFrameToJpegFile, requestRearCameraStream, stopMediaStream } from '../utils/deviceMedia'

export type Channel = 'BROWSER_PWA' | 'NATIVE_ANDROID'
export interface Policy {
  android_required: boolean
  attestation: 'OBSERVE' | 'WARN' | 'ENFORCE'
  geofence: 'OBSERVE' | 'WARN' | 'ENFORCE'
  google: boolean
  preferred_m: number
  maximum_m: number
  samples: number
  interval_ms: number
  timeout_ms: number
  age_ms: number
}
export interface Assessment {
  channel: Channel
  assurance: 'BROWSER_ORIGIN' | 'NATIVE_ATTESTED' | 'NATIVE_REVIEW_REQUIRED' | 'REJECTED'
  location_result: string
  device: string
  mock: boolean | null
  age_ms: number | null
  accuracy_mm: number | null
  orientation_available: boolean
  reasons: string[]
  review_required: boolean
}
export interface Scope {
  project_id: string
  work_package_id: string
  requirement_id: string
  user_id: string
}
export interface Ticket {
  session_id: string
  challenge: string
  issued_at: string
  expires_at: string
  max_bytes: number
  policy: Policy
}
export interface Envelope extends Omit<Scope, 'user_id'> {
  v: 1
  session_id: string
  capture_id: string
  challenge: string
  channel: Channel
  image_sha256: string
  start_ms: number
  end_ms: number
  start_elapsed_ms: number | null
  end_elapsed_ms: number | null
  fix: {
    lat_e7: number
    lon_e7: number
    time_ms: number
    elapsed_ms: number | null
    accuracy_mm: number
    precision: 'PRECISE' | 'APPROXIMATE' | 'BROWSER'
    source: 'FUSED' | 'BROWSER'
    samples: number
    mock: boolean | null
  } | null
  orientation: { source: 'ROTATION_VECTOR' | 'BROWSER'; values: number[]; time_ms: number } | null
}

export interface Draft {
  envelope: Envelope
  expires_at: string
  file: File
  google: boolean
}
export interface FieldCaptureProvider {
  channel: Channel
  capture(scope: Scope, ticket: Ticket, preview: HTMLVideoElement, report: (label: string) => void): Promise<Draft>
  shutter?(): void
  cancel(): void
  restore?(scope: Scope): Promise<Draft | null>
  discard?(id: string): Promise<void>
  token?(id: string): Promise<string | null>
}
export const nativeOnly = (p: Policy) => p.android_required || p.attestation === 'ENFORCE'
export const sessionRequired = (p: Policy) => nativeOnly(p) || p.geofence === 'ENFORCE'

export function captureApi(scope: Scope) {
  const base = '/projects/' + encodeURIComponent(scope.project_id) + '/work-packages/' + encodeURIComponent(scope.work_package_id)
  const sessions = base + '/capture-sessions'
  return {
    start: (channel: Channel) => apiRequest<Ticket>(sessions, {
      method: 'POST', body: JSON.stringify({ channel, requirement_id: scope.requirement_id }),
    }),
    receipt: (id: string, cancel = false) =>
      apiRequest<{ status: string; evidence_id: string | null; assessment: Assessment | null }>(
        sessions + '/' + encodeURIComponent(id), { method: cancel ? 'DELETE' : 'GET', cache: 'no-store' },
      ),
    submit: (draft: Draft, token: string | null, onUploadProgress: (value: number | null) => void) => {
      const form = new FormData()
      form.append('file', draft.file, 'capture.jpg')
      form.append('requirement_id', scope.requirement_id)
      form.append('capture_envelope', JSON.stringify(draft.envelope))
      if (token) form.append('integrity_token', token)
      return apiRequest<EvidenceUploadResponse>(base + '/evidence', {
        method: 'POST', body: form, onUploadProgress, signal: AbortSignal.timeout(90000),
      })
    },
  }
}

export async function sha256(file: Blob) {
  const buffer = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return Array.from(new Uint8Array(buffer), value => value.toString(16).padStart(2, '0')).join('')
}

function locate(timeout: number): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error('Location unavailable. Enable location services.'))
    navigator.geolocation.getCurrentPosition(resolve, err => reject(new Error(
      err.code === 1 ? 'Location denied. Allow precise location for this site.' :
      'No fresh location. Move outdoors and retry.',
    )), { enableHighAccuracy: true, maximumAge: 0, timeout })
  })
}

export class BrowserCapture implements FieldCaptureProvider {
  readonly channel = 'BROWSER_PWA'
  private abort?: () => void
  private release?: () => void
  shutter() { this.release?.() }
  cancel() { this.abort?.() }
  async capture(scope: Scope, t: Ticket, video: HTMLVideoElement, report: (s: string) => void): Promise<Draft> {
    this.cancel()
    if (!window.isSecureContext || !crypto.subtle) throw new Error('Open InfraPulse over HTTPS to use the camera.')
    let orientation: Envelope['orientation'] = null
    const onOrientation = (event: DeviceOrientationEvent) => {
      const values = [event.alpha, event.beta, event.gamma]
      if (values.every(Number.isFinite)) orientation = {
        source: 'BROWSER', time_ms: Date.now(), values: values.map(v => Math.round(Number(v) * 10000)),
      }
    }
    const deadline = Date.parse(t.expires_at)
    let stream: MediaStream | undefined
    let stopped = false
    const ensureActive = () => {
      if (!Number.isFinite(deadline) || Date.now() >= deadline) throw new Error('Session expired. Start a new capture.')
      if (stopped) throw new Error('Cancelled')
    }
    ensureActive()
    const cleanup = () => {
      stopped = true
      window.removeEventListener('deviceorientation', onOrientation)
      if (stream) {
        stopMediaStream(stream)
        if (video.srcObject === stream) video.srcObject = null
        stream = undefined
      }
      if (this.abort === cleanup) {
        this.release?.()
        this.release = undefined
        this.abort = undefined
      }
    }
    this.abort = cleanup
    const timer = window.setTimeout(cleanup, deadline - Date.now())
    try {
      stream = await requestRearCameraStream()
      ensureActive()
      video.srcObject = stream
      await video.play()
      ensureActive()
      report('Ready to capture')
      await new Promise<void>(resolve => { this.release = resolve })
      ensureActive()
      window.addEventListener('deviceorientation', onOrientation)
      report('Waiting for location')
      const { coords, timestamp } = await locate(t.policy.timeout_ms)
      ensureActive()
      const start = Date.now()
      if (start - timestamp > t.policy.age_ms || timestamp > start || !(coords.accuracy > 0))
        throw new Error('Location is stale or invalid. Retry outdoors.')
      report('Capturing · ±' + Math.ceil(coords.accuracy) + ' m')
      const id = crypto.randomUUID()
      const file = await captureVideoFrameToJpegFile(video, id)
      const end = Date.now()
      if (file.size > t.max_bytes) throw new Error('Photo exceeds the project upload limit.')
      const digest = await sha256(file)
      ensureActive()
      return { file, expires_at: t.expires_at, google: false, envelope: {
        v: 1, session_id: t.session_id, challenge: t.challenge, capture_id: id,
        project_id: scope.project_id, requirement_id: scope.requirement_id, work_package_id: scope.work_package_id,
        channel: this.channel, image_sha256: digest, orientation, start_ms: start, end_ms: end,
        start_elapsed_ms: null, end_elapsed_ms: null, fix: {
          lat_e7: Math.round(coords.latitude * 1e7), lon_e7: Math.round(coords.longitude * 1e7),
          accuracy_mm: Math.ceil(coords.accuracy * 1000), time_ms: Math.floor(timestamp), elapsed_ms: null,
          samples: 1, precision: 'BROWSER', source: 'BROWSER', mock: null,
        },
      } }
    } finally {
      window.clearTimeout(timer)
      cleanup()
    }
  }
}
