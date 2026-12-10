import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EvidenceDraftPhoto } from '../../types/evidenceCapture'
import * as deviceMedia from '../../utils/deviceMedia'
import { EvidenceCaptureComposer } from './EvidenceCaptureComposer'

function ComposerHarness({
  onUpload = vi.fn(),
}: {
  onUpload?: (reqId: string, draft: EvidenceDraftPhoto) => void
}) {
  const [drafts, setDrafts] = useState<EvidenceDraftPhoto[]>([])
  return (
    <EvidenceCaptureComposer
      requirementId="req-1"
      requirementLabel="Before Restoration"
      drafts={drafts}
      isUploading={false}
      uploadingDraftId={null}
      disabled={false}
      onAddDrafts={(_reqId, added) => setDrafts((prev) => [...prev, ...added])}
      onReplaceExistingDrafts={(_reqId, replaced) =>
        setDrafts((prev) => [
          ...replaced,
          ...prev.filter((d) => d.metadata.capture_method === 'IN_APP_CAMERA'),
        ])
      }
      onUpdateDraftsLocation={(_reqId, updater) => setDrafts((prev) => updater(prev))}
      onRemoveDraft={(_reqId, id) => setDrafts((prev) => prev.filter((d) => d.id !== id))}
      onUploadDraft={onUpload}
    />
  )
}

describe('Geo-01 EvidenceCaptureComposer', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:mock-${Math.random()}`)
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('captures multiple in-app camera photos with distinct GPS fixes, preserves privacy, and stops streams on capture/switch/unmount', async () => {
    const user = userEvent.setup()
    const stopTrackSpy = vi.fn()
    const fakeStream = {
      getTracks: () => [{ stop: stopTrackSpy }],
    } as unknown as MediaStream

    const camSpy = vi
      .spyOn(deviceMedia, 'requestRearCameraStream')
      .mockResolvedValue(fakeStream)
    vi.spyOn(deviceMedia, 'captureVideoFrameToJpegFile').mockImplementation(async (_v, id) =>
      new File([new Uint8Array([0xff, 0xd8, 0xff])], `capture-${id.slice(0, 6)}.jpg`, {
        type: 'image/jpeg',
      }),
    )
    const geoSpy = vi
      .spyOn(deviceMedia, 'acquireFreshDeviceLocation')
      .mockResolvedValueOnce({
        latitude: 13.081111,
        longitude: 80.271111,
        accuracy_m: 8.5,
        location_acquired_at: '2026-12-09T10:00:00.000Z',
        location_status: 'ACQUIRED',
        status_detail: 'Fresh device fix acquired (±8.5 m).',
      })
      .mockResolvedValueOnce({
        latitude: 13.082222,
        longitude: 80.272222,
        accuracy_m: 150,
        location_acquired_at: '2026-12-09T10:01:00.000Z',
        location_status: 'POOR_ACCURACY',
        status_detail: 'Device reported low precision (±150 m > 100 m threshold).',
      })

    const onUpload = vi.fn()
    const { unmount } = render(<ComposerHarness onUpload={onUpload} />)

    // Camera is never opened automatically before explicit click
    expect(camSpy).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Take Photo' }))
    expect(camSpy).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    expect(camSpy).toHaveBeenCalledTimes(1)
    expect(await screen.findByLabelText(/Live camera preview for Before Restoration/i)).toBeInTheDocument()

    // Photo 1: Capture with Location
    await user.click(screen.getByRole('button', { name: 'Capture with Location' }))
    expect(geoSpy).toHaveBeenCalledTimes(1)
    await waitFor(() => expect(stopTrackSpy).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('13.081111, 80.271111')).toBeInTheDocument()
    expect(screen.getByText(/CAPTURE_TIME_DEVICE_FIX/i)).toBeInTheDocument()

    // Photo 2: Capture with Poor Accuracy reading
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    await user.click(screen.getByRole('button', { name: 'Capture with Location' }))
    await waitFor(() => expect(stopTrackSpy).toHaveBeenCalledTimes(2))

    const draftList = screen.getByRole('list', { name: /Staged evidence drafts/i })
    const items = within(draftList).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('13.081111, 80.271111')
    expect(items[1]).toHaveTextContent('13.082222, 80.272222')
    expect(items[1]).toHaveTextContent('POOR_ACCURACY')
    expect(items[1]).toHaveTextContent('±150 m (Poor accuracy)')

    // Never stores location in client storage
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)

    // Re-open camera then switch workflow tab -> stops active stream immediately
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    await user.click(screen.getByRole('button', { name: 'Upload Existing Photo' }))
    expect(stopTrackSpy).toHaveBeenCalledTimes(3)

    // Open camera again and unmount -> stops active stream on unmount
    await user.click(screen.getByRole('button', { name: 'Take Photo' }))
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    unmount()
    expect(stopTrackSpy).toHaveBeenCalledTimes(4)
  })

  it('handles location denial without re-prompting, offers Continue Without Location, and handles camera denial', async () => {
    const user = userEvent.setup()
    const stopTrackSpy = vi.fn()
    vi.spyOn(deviceMedia, 'requestRearCameraStream')
      .mockResolvedValueOnce({ getTracks: () => [{ stop: stopTrackSpy }] } as unknown as MediaStream)
      .mockRejectedValueOnce({
        code: 'CAMERA_PERMISSION_DENIED',
        message: 'Camera permission was denied.',
      })
    vi.spyOn(deviceMedia, 'captureVideoFrameToJpegFile').mockResolvedValue(
      new File([new Uint8Array([0xff, 0xd8, 0xff])], 'noloc.jpg', { type: 'image/jpeg' }),
    )
    const geoSpy = vi.spyOn(deviceMedia, 'acquireFreshDeviceLocation').mockResolvedValue({
      latitude: null,
      longitude: null,
      accuracy_m: null,
      location_acquired_at: null,
      location_status: 'PERMISSION_DENIED',
      status_detail: 'Location permission was denied.',
    })

    render(<ComposerHarness />)
    await user.click(screen.getByRole('button', { name: 'Take Photo' }))
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    await user.click(screen.getByRole('button', { name: 'Capture with Location' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('PERMISSION_DENIED')
    expect(geoSpy).toHaveBeenCalledTimes(1)

    // Trying Capture with Location again after denial does NOT call geolocation again
    await user.click(screen.getByRole('button', { name: 'Capture with Location' }))
    expect(geoSpy).toHaveBeenCalledTimes(1)

    // Continue Without Location captures the photo cleanly with provenance NONE
    const continueButtons = screen.getAllByRole('button', { name: 'Continue Without Location' })
    await user.click(continueButtons[0])
    expect(await screen.findByText(/NONE · No location attached/i)).toBeInTheDocument()
    expect(screen.getAllByText('Not recorded')).toHaveLength(2)

    // Camera denial error falls back cleanly without crashing
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('CAMERA_PERMISSION_DENIED')
    expect(
      screen.getByRole('button', { name: 'Switch to Upload Existing Photo' }),
    ).toBeInTheDocument()
  })

  it('keeps existing-photo upload capture time unestablished and distinguishes submission-time location', async () => {
    const user = userEvent.setup()
    vi.spyOn(deviceMedia, 'acquireFreshDeviceLocation').mockResolvedValue({
      latitude: 13.050001,
      longitude: 80.240001,
      accuracy_m: 14,
      location_acquired_at: '2026-12-09T11:00:00.000Z',
      location_status: 'ACQUIRED',
      status_detail: 'Fresh device fix acquired (±14 m).',
    })
    const onUpload = vi.fn()
    render(<ComposerHarness onUpload={onUpload} />)

    const fileInput = screen.getByLabelText(/Select JPEG or PNG photo for Before Restoration/i)
    await user.upload(
      fileInput,
      new File([new Uint8Array([0xff, 0xd8, 0xff])], 'gallery.jpg', { type: 'image/jpeg' }),
    )

    expect(screen.getByText(/Original photo capture time: not established by this workflow/i)).toBeInTheDocument()
    expect(screen.getByText('Not established (existing photo)')).toBeInTheDocument()
    expect(screen.getByText(/NONE · No location attached/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Attach Submission-Time Location' }))
    expect(
      await screen.findByText(/SUBMISSION_TIME_DEVICE_FIX · Attached at submission time/i),
    ).toBeInTheDocument()
    expect(screen.getByText('13.050001, 80.240001')).toBeInTheDocument()
    expect(screen.getByText('Not established (existing photo)')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^Upload$/i }))
    expect(onUpload).toHaveBeenCalledTimes(1)
  })

  it('supports Recapture, Remove, Close Camera, and location timeout recovery via Continue Without Location', async () => {
    const user = userEvent.setup()
    const stopSpy = vi.fn()
    vi.spyOn(deviceMedia, 'requestRearCameraStream').mockResolvedValue({
      getTracks: () => [{ stop: stopSpy }],
    } as unknown as MediaStream)
    vi.spyOn(deviceMedia, 'captureVideoFrameToJpegFile').mockResolvedValue(
      new File([new Uint8Array([0xff, 0xd8, 0xff])], 'retry.jpg', { type: 'image/jpeg' }),
    )
    vi.spyOn(deviceMedia, 'acquireFreshDeviceLocation')
      .mockResolvedValueOnce({
        latitude: null,
        longitude: null,
        accuracy_m: null,
        location_acquired_at: null,
        location_status: 'TIMEOUT',
        status_detail: 'Device location request timed out after 15 seconds.',
      })
      .mockResolvedValueOnce({
        latitude: 13.090001,
        longitude: 80.280001,
        accuracy_m: 9.2,
        location_acquired_at: '2026-12-09T11:05:00.000Z',
        location_status: 'ACQUIRED',
        status_detail: 'Fresh device fix acquired (±9.2 m).',
      })

    render(<ComposerHarness />)
    await user.click(screen.getByRole('button', { name: 'Take Photo' }))
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))

    // Close Camera works and stops tracks
    await user.click(screen.getByRole('button', { name: 'Close Camera' }))
    expect(stopSpy).toHaveBeenCalledTimes(1)

    // Timeout during Capture with Location allows Continue Without Location
    await user.click(screen.getByRole('button', { name: 'Open Camera' }))
    await user.click(screen.getByRole('button', { name: 'Capture with Location' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('TIMEOUT')

    await user.click(screen.getAllByRole('button', { name: 'Continue Without Location' })[0])
    expect(await screen.findByText(/NONE · No location attached/i)).toBeInTheDocument()

    // Recapture removes old draft and opens camera for a fresh capture
    await user.click(screen.getByRole('button', { name: 'Recapture' }))
    await user.click(await screen.findByRole('button', { name: 'Capture with Location' }))
    expect(await screen.findByText('13.090001, 80.280001')).toBeInTheDocument()

    // Remove clears the staged draft
    await user.click(screen.getByRole('button', { name: 'Remove' }))
    expect(screen.queryByRole('list', { name: /Staged evidence drafts/i })).not.toBeInTheDocument()
  })
})
