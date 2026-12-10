import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  GEOLOCATION_TIMEOUT_MS,
  acquireFreshDeviceLocation,
  buildPhotoLocationMetadata,
  captureVideoFrameToJpegFile,
  requestRearCameraStream,
  stopMediaStream,
} from './deviceMedia'

function setNavigatorProp<K extends keyof Navigator>(key: K, value: unknown) {
  Object.defineProperty(navigator, key, {
    value,
    configurable: true,
    writable: true,
  })
}

function setSecureContext(secure: boolean) {
  Object.defineProperty(window, 'isSecureContext', {
    value: secure,
    configurable: true,
    writable: true,
  })
}

describe('deviceMedia Geo-01 camera and location utilities', () => {
  const origMediaDevices = navigator.mediaDevices
  const origGeolocation = navigator.geolocation
  const origPermissions = navigator.permissions
  const origSecure = window.isSecureContext

  afterEach(() => {
    vi.restoreAllMocks()
    setNavigatorProp('mediaDevices', origMediaDevices)
    setNavigatorProp('geolocation', origGeolocation)
    setNavigatorProp('permissions', origPermissions)
    setSecureContext(origSecure)
  })

  it('requests rear-facing camera on user action and cleans up all media tracks', async () => {
    setSecureContext(true)
    const stopA = vi.fn()
    const stopB = vi.fn()
    const fakeStream = {
      getTracks: () => [{ stop: stopA }, { stop: stopB }],
    } as unknown as MediaStream
    const getUserMedia = vi.fn().mockResolvedValue(fakeStream)
    setNavigatorProp('mediaDevices', { getUserMedia })

    const stream = await requestRearCameraStream()
    expect(stream).toBe(fakeStream)
    expect(getUserMedia).toHaveBeenCalledWith({
      video: { facingMode: { ideal: 'environment' } },
      audio: false,
    })

    stopMediaStream(stream)
    expect(stopA).toHaveBeenCalledTimes(1)
    expect(stopB).toHaveBeenCalledTimes(1)
  })

  it('maps camera permission denial, missing hardware, unsupported API, and insecure HTTP context', async () => {
    setSecureContext(false)
    await expect(requestRearCameraStream()).rejects.toMatchObject({ code: 'INSECURE_CONTEXT' })

    setSecureContext(true)
    setNavigatorProp('mediaDevices', undefined)
    await expect(requestRearCameraStream()).rejects.toMatchObject({ code: 'CAMERA_UNSUPPORTED' })

    const deniedErr = new DOMException('Denied', 'NotAllowedError')
    setNavigatorProp('mediaDevices', { getUserMedia: vi.fn().mockRejectedValue(deniedErr) })
    await expect(requestRearCameraStream()).rejects.toMatchObject({
      code: 'CAMERA_PERMISSION_DENIED',
    })

    const notFoundErr = new DOMException('Missing', 'NotFoundError')
    setNavigatorProp('mediaDevices', { getUserMedia: vi.fn().mockRejectedValue(notFoundErr) })
    await expect(requestRearCameraStream()).rejects.toMatchObject({ code: 'NO_CAMERA_DEVICE' })

    const hwErr = new DOMException('Busy', 'NotReadableError')
    setNavigatorProp('mediaDevices', { getUserMedia: vi.fn().mockRejectedValue(hwErr) })
    await expect(requestRearCameraStream()).rejects.toMatchObject({ code: 'CAMERA_HARDWARE_ERROR' })
  })

  it('captures a video frame to a JPEG File via canvas', async () => {
    const drawImage = vi.fn()
    const origCreateElement = document.createElement.bind(document)
    vi.spyOn(document, 'createElement').mockImplementation((tagName: string) => {
      if (tagName === 'canvas') {
        return {
          width: 0,
          height: 0,
          getContext: () => ({ drawImage }),
          toBlob: (cb: BlobCallback) =>
            cb(new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xd9])], { type: 'image/jpeg' })),
        } as unknown as HTMLCanvasElement
      }
      return origCreateElement(tagName)
    })

    const fakeVideo = { videoWidth: 1280, videoHeight: 720 } as unknown as HTMLVideoElement
    const file = await captureVideoFrameToJpegFile(fakeVideo, 'abc12345-6789')
    expect(drawImage).toHaveBeenCalledWith(fakeVideo, 0, 0, 1280, 720)
    expect(file.type).toBe('image/jpeg')
    expect(file.name).toBe('camera-capture-abc12345-678.jpg')
    expect(file.size).toBe(4)
  })

  it('acquires fresh device location with strict options and detects poor accuracy, stale, and invalid readings', async () => {
    setSecureContext(true)
    setNavigatorProp('permissions', {
      query: vi.fn().mockResolvedValue({ state: 'granted' }),
    })

    const now = Date.now()
    const getCurrentPosition = vi
      .fn()
      // 1. Valid fresh fix
      .mockImplementationOnce((ok: PositionCallback) => {
        ok({
          coords: { latitude: 13.0827123, longitude: 80.2707456, accuracy: 12.34 },
          timestamp: now,
        } as GeolocationPosition)
      })
      // 2. Poor accuracy (>100m)
      .mockImplementationOnce((ok: PositionCallback) => {
        ok({
          coords: { latitude: 13.0827, longitude: 80.2707, accuracy: 245.5 },
          timestamp: now,
        } as GeolocationPosition)
      })
      // 3. Stale fix (>60s old)
      .mockImplementationOnce((ok: PositionCallback) => {
        ok({
          coords: { latitude: 13.0827, longitude: 80.2707, accuracy: 10 },
          timestamp: now - 120_000,
        } as GeolocationPosition)
      })
      // 4. Invalid NaN coordinates
      .mockImplementationOnce((ok: PositionCallback) => {
        ok({
          coords: { latitude: Number.NaN, longitude: 80.2707, accuracy: 10 },
          timestamp: now,
        } as GeolocationPosition)
      })

    setNavigatorProp('geolocation', { getCurrentPosition })

    const fresh = await acquireFreshDeviceLocation()
    expect(getCurrentPosition).toHaveBeenCalledWith(
      expect.any(Function),
      expect.any(Function),
      { enableHighAccuracy: true, maximumAge: 0, timeout: GEOLOCATION_TIMEOUT_MS },
    )
    expect(fresh.location_status).toBe('ACQUIRED')
    expect(fresh.latitude).toBe(13.082712)
    expect(fresh.longitude).toBe(80.270746)
    expect(fresh.accuracy_m).toBe(12.3)
    expect(fresh.location_acquired_at).toMatch(/^\d{4}-\d{2}-\d{2}T.*Z$/)

    const poor = await acquireFreshDeviceLocation()
    expect(poor.location_status).toBe('POOR_ACCURACY')
    expect(poor.accuracy_m).toBe(245.5)

    const stale = await acquireFreshDeviceLocation()
    expect(stale.location_status).toBe('STALE')
    expect(stale.latitude).toBeNull()

    const invalid = await acquireFreshDeviceLocation()
    expect(invalid.location_status).toBe('INVALID')
    expect(invalid.latitude).toBeNull()
  })

  it('handles geolocation permission denial without prompting, timeout, and position unavailable', async () => {
    setSecureContext(true)
    const getCurrentPosition = vi.fn()
    setNavigatorProp('geolocation', { getCurrentPosition })
    setNavigatorProp('permissions', {
      query: vi.fn().mockResolvedValue({ state: 'denied' }),
    })

    const preDenied = await acquireFreshDeviceLocation()
    expect(preDenied.location_status).toBe('PERMISSION_DENIED')
    expect(getCurrentPosition).not.toHaveBeenCalled()

    setNavigatorProp('permissions', {
      query: vi.fn().mockResolvedValue({ state: 'prompt' }),
    })
    getCurrentPosition
      .mockImplementationOnce((_ok: PositionCallback, err: PositionErrorCallback) => {
        err({ code: 3, message: 'Timeout' } as GeolocationPositionError)
      })
      .mockImplementationOnce((_ok: PositionCallback, err: PositionErrorCallback) => {
        err({ code: 2, message: 'Unavailable' } as GeolocationPositionError)
      })

    const timedOut = await acquireFreshDeviceLocation()
    expect(timedOut.location_status).toBe('TIMEOUT')
    expect(timedOut.latitude).toBeNull()

    const unavailable = await acquireFreshDeviceLocation()
    expect(unavailable.location_status).toBe('POSITION_UNAVAILABLE')
    expect(unavailable.latitude).toBeNull()
  })

  it('builds distinct provenance metadata for camera capture, existing upload, and skipped location', () => {
    const reading = {
      latitude: 13.0827,
      longitude: 80.2707,
      accuracy_m: 15,
      location_acquired_at: '2026-12-09T10:00:00.000Z',
      location_status: 'ACQUIRED' as const,
      status_detail: 'OK',
    }

    const cameraMeta = buildPhotoLocationMetadata({
      captureMethod: 'IN_APP_CAMERA',
      reading,
      photoCapturedAtIso: '2026-12-09T10:00:00.250Z',
    })
    expect(cameraMeta.location_provenance).toBe('CAPTURE_TIME_DEVICE_FIX')
    expect(cameraMeta.photo_captured_at).toBe('2026-12-09T10:00:00.250Z')
    expect(cameraMeta.timestamp_delta_ms).toBe(250)

    const galleryMeta = buildPhotoLocationMetadata({
      captureMethod: 'EXISTING_PHOTO',
      reading,
      photoCapturedAtIso: null,
    })
    expect(galleryMeta.location_provenance).toBe('SUBMISSION_TIME_DEVICE_FIX')
    expect(galleryMeta.photo_captured_at).toBeNull()
    expect(galleryMeta.timestamp_delta_ms).toBeNull()

    const skippedMeta = buildPhotoLocationMetadata({
      captureMethod: 'IN_APP_CAMERA',
      reading: null,
      photoCapturedAtIso: '2026-12-09T10:00:01.000Z',
    })
    expect(skippedMeta.location_provenance).toBe('NONE')
    expect(skippedMeta.location_status).toBe('SKIPPED')
    expect(skippedMeta.latitude).toBeNull()
    expect(skippedMeta.longitude).toBeNull()
  })
})
