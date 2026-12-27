import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { OnSiteCapture } from './OnSiteCapture'
import { classifyCaptureError } from './captureErrorClassification'
import { EvidenceLocationSummary } from './EvidenceLocationSummary'
import type { Policy } from '../../services/fieldCapture'

const mocks = vi.hoisted(() => ({
  start: vi.fn(), receipt: vi.fn(), submit: vi.fn(), capture: vi.fn(), cancel: vi.fn(),
  restore: vi.fn(), discard: vi.fn(), saved: vi.fn(),
}))
vi.mock('../../services/androidCapture', () => ({
  selectProvider: () => ({ channel: 'NATIVE_ANDROID', ...mocks }),
}))
vi.mock('../../services/fieldCapture', () => ({
  nativeOnly: () => false, captureApi: () => mocks,
}))
const draft = {
  file: new File(['jpeg'], 'demo.jpg'),
  expires_at: new Date(Date.now() + 60000).toISOString(),
  envelope: { capture_id: 'one', session_id: 'session', fix: { precision: 'PRECISE', accuracy_mm: 4000 } },
}
const props = {
  policy: { preferred_m: 15, maximum_m: 25 } as Policy,
  disabled: false,
  saved: mocks.saved,
  user_id: 'user',
  work_package_id: 'wp',
  requirement_id: 'req',
  project_id: 'project',
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:preview')
  URL.revokeObjectURL = vi.fn()
  mocks.restore.mockResolvedValue(null)
  mocks.start.mockResolvedValue({ session_id: 'session' })
  mocks.capture.mockResolvedValue(draft)
  mocks.receipt.mockResolvedValue({ status: 'ISSUED' })
  mocks.discard.mockResolvedValue(undefined)
})
afterEach(() => vi.resetAllMocks())

function open() {
  render(<OnSiteCapture {...props} />)
  fireEvent.click(screen.getByText('Capture on site'))
  fireEvent.click(screen.getByText('Start capture session'))
}

it('shows a permission denial and cancels the unused session', async () => {
  mocks.capture.mockRejectedValue(new Error('Allow camera and location'))
  open()
  expect(await screen.findByRole('alert')).toHaveTextContent('Allow camera')
  expect(mocks.receipt).toHaveBeenCalledWith('session', true)
})

it('restores a draft and checks receipt before uploading again', async () => {
  mocks.restore.mockResolvedValue(draft)
  mocks.receipt.mockResolvedValue({ status: 'REVIEW_REQUIRED', evidence_id: 'record' })
  render(<OnSiteCapture {...props} />)
  fireEvent.click(await screen.findByText('Check receipt'))
  await waitFor(() => expect(mocks.saved).toHaveBeenCalledOnce())
  expect(mocks.discard).toHaveBeenCalledWith('one')
  expect(mocks.submit).not.toHaveBeenCalled()
})

it('shows transfer, verification and network recovery separately', async () => {
  let progress!: (fraction: number) => void
  let fail!: () => void
  mocks.submit.mockImplementation((_d, _t, callback) => new Promise((_resolve, reject) => {
    progress = callback
    fail = reject
  }))
  open()
  fireEvent.click(await screen.findByText('Submit evidence'))
  await screen.findByText('Uploading')
  progress(0.5)
  expect(await screen.findByText('Uploading · 50%')).toBeVisible()
  progress(1)
  expect(await screen.findByText('Verifying')).toBeVisible()
  fail()
  expect(await screen.findByRole('alert')).toHaveTextContent('Check the receipt')
  expect(screen.getByText('Submit evidence')).not.toBeDisabled()
  expect(mocks.discard).not.toHaveBeenCalled()
})

it('preserves draft and keeps Submit evidence enabled on ApiError(status=0)', async () => {
  mocks.receipt
    .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Unable to reach the InfraPulse API server.'))
    .mockResolvedValueOnce({ status: 'ISSUED' })
    .mockResolvedValueOnce({ status: 'ISSUED' })
  mocks.submit.mockResolvedValueOnce({
    evidence: {
      capture: {
        channel: 'NATIVE_ANDROID', assurance: 'NATIVE_REVIEW_REQUIRED', location_result: 'WITHIN_ZONE_CONFIDENT',
        device: 'NOT_EVALUATED', mock: false, age_ms: 1500, accuracy_mm: 8000,
        orientation_available: true, reasons: ['NOT_EVALUATED'], review_required: true,
      },
    },
  })

  open()
  fireEvent.click(await screen.findByText('Submit evidence'))

  expect(await screen.findByRole('status')).toHaveTextContent('Unverified draft · Storage not confirmed')
  expect(screen.getByRole('alert')).toHaveTextContent('Connection interrupted. Your draft is preserved.')
  expect(screen.getByAltText('Review on-site photograph')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Submit evidence' })).not.toBeDisabled()
  expect(mocks.discard).not.toHaveBeenCalled()

  // Repeated receipt check confirms session is still open and retry stays enabled
  fireEvent.click(screen.getByRole('button', { name: 'Check receipt' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Storage not confirmed. Retry with this draft.')
  expect(screen.getByRole('button', { name: 'Submit evidence' })).not.toBeDisabled()
  expect(mocks.submit).not.toHaveBeenCalled()

  // Retry succeeds cleanly with the preserved draft
  fireEvent.click(screen.getByRole('button', { name: 'Submit evidence' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Stored · Review required')
  expect(mocks.submit).toHaveBeenCalledOnce()
  expect(mocks.saved).toHaveBeenCalledOnce()
  expect(mocks.discard).toHaveBeenCalledWith('one')
})

it('recovers without duplicate upload when server accepted request but response was lost', async () => {
  mocks.submit.mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Connection dropped.'))
  open()
  fireEvent.click(await screen.findByText('Submit evidence'))
  expect(await screen.findByRole('status')).toHaveTextContent('Unverified draft · Storage not confirmed')
  expect(mocks.discard).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Submit evidence' })).not.toBeDisabled()

  // Server actually stored the photo before the response dropped
  mocks.receipt.mockResolvedValueOnce({
    status: 'REVIEW_REQUIRED',
    evidence_id: 'stored-123',
    assessment: {
      channel: 'NATIVE_ANDROID', assurance: 'NATIVE_REVIEW_REQUIRED', location_result: 'WITHIN_ZONE_CONFIDENT',
      device: 'NOT_EVALUATED', mock: false, age_ms: 900, accuracy_mm: 5000,
      orientation_available: true, reasons: ['NOT_EVALUATED'], review_required: true,
    },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Check receipt' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Stored · Review required')
  expect(mocks.submit).toHaveBeenCalledOnce()
  expect(mocks.saved).toHaveBeenCalledOnce()
  expect(mocks.discard).toHaveBeenCalledWith('one')
})

it('keeps draft on 401, 403, 408, 429, 5xx, CAPTURE_BUSY and CAPTURE_ACCESS_CHANGED without deleting encrypted draft', async () => {
  const cases = [
    [new ApiError(401, 'UNAUTHORIZED', 'Expired token'), 'AUTH'],
    [new ApiError(403, 'FORBIDDEN', 'Denied'), 'FORBIDDEN'],
    [new ApiError(408, 'REQUEST_TIMEOUT', 'Timed out'), 'TIMEOUT'],
    [new ApiError(409, 'CAPTURE_ACCESS_CHANGED', 'Assignment changed'), 'FORBIDDEN'],
    [new ApiError(409, 'CAPTURE_BUSY', 'Busy'), 'RETRYABLE_SERVER'],
    [new ApiError(429, 'RATE_LIMITED', 'Slow down'), 'RETRYABLE_SERVER'],
    [new ApiError(503, 'INTEGRITY_UNAVAILABLE', 'Unavailable'), 'RETRYABLE_SERVER'],
    [new ApiError(503, 'SERVICE_UNAVAILABLE', 'Down'), 'RETRYABLE_SERVER'],
  ] as const
  for (const [err, expectedKind] of cases) {
    const res = classifyCaptureError(err)
    expect(res.terminal).toBe(false)
    expect(res.kind).toBe(expectedKind)
  }
  mocks.receipt.mockRejectedValueOnce(new ApiError(409, 'CAPTURE_BUSY', 'Busy'))
  open()
  fireEvent.click(await screen.findByText('Submit evidence'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Verification in progress')
  expect(screen.getByRole('button', { name: 'Submit evidence' })).not.toBeDisabled()
  expect(mocks.discard).not.toHaveBeenCalled()
})

it('marks explicit server rejection, 404, 410, 413, 422 and genuine expiry/cancellation as terminal', async () => {
  expect(classifyCaptureError(new ApiError(404, 'CAPTURE_NOT_FOUND', 'Missing')).kind).toBe('CONFIRMED_NOT_FOUND')
  expect(classifyCaptureError(new ApiError(410, 'GONE', 'Expired')).kind).toBe('CONFIRMED_EXPIRED')
  expect(classifyCaptureError(new ApiError(413, 'UPLOAD_TOO_LARGE', 'Too large')).kind).toBe('CONFIRMED_REJECTED')
  expect(classifyCaptureError(new ApiError(422, 'VALIDATION_ERROR', 'Bad input')).terminal).toBe(true)
  expect(classifyCaptureError(new ApiError(409, 'CAPTURE_EXPIRED', 'Expired')).terminal).toBe(true)
  expect(classifyCaptureError(new ApiError(409, 'CAPTURE_CANCELLED', 'Cancelled')).kind).toBe('CONFIRMED_CANCELLED')
  expect(classifyCaptureError(new ApiError(409, 'CAPTURE_REPLAY', 'Used')).terminal).toBe(true)
  expect(classifyCaptureError(new ApiError(400, 'CAPTURE_IMAGE_MISMATCH', 'Mismatch')).terminal).toBe(true)
  expect(classifyCaptureError(new ApiError(409, 'CAPTURE_ZONE_CHANGED', 'Changed')).terminal).toBe(true)

  mocks.receipt.mockResolvedValue({ status: 'EXPIRED' })
  open()
  fireEvent.click(await screen.findByText('Submit evidence'))
  expect(await screen.findByRole('alert')).toHaveTextContent('expired')
  expect(screen.getByText('Submit evidence')).toBeDisabled()
  expect(mocks.submit).not.toHaveBeenCalled()
})

it('renders accurate primary button classes and fixed punctuation copy', async () => {
  render(<OnSiteCapture {...props} />)
  const openBtn = screen.getByRole('button', { name: 'Capture on site' })
  expect(openBtn.className).toContain('ui-button--primary')
  fireEvent.click(openBtn)
  expect(screen.getByText(/until expiry\. Aim for ±15 m\./)).toBeInTheDocument()
  const startBtn = screen.getByRole('button', { name: 'Start capture session' })
  expect(startBtn.className).toContain('ui-button--primary')
  fireEvent.click(startBtn)
  const submitBtn = await screen.findByRole('button', { name: 'Submit evidence' })
  expect(submitBtn.className).toContain('ui-button--primary')
})

it('prevents duplicate concurrent submissions while a submit request is in flight', async () => {
  let resolveSubmit!: (v: unknown) => void
  mocks.submit.mockImplementation(() => new Promise(resolve => { resolveSubmit = resolve }))
  open()
  const submitBtn = await screen.findByRole('button', { name: 'Submit evidence' })
  fireEvent.click(submitBtn)
  fireEvent.click(submitBtn)
  await waitFor(() => expect(mocks.submit).toHaveBeenCalledOnce())
  resolveSubmit({ evidence: { capture: null } })
  await waitFor(() => expect(mocks.saved).toHaveBeenCalledOnce())
})

it('uses native Android wording instead of browser wording when captureChannel is NATIVE_ANDROID', () => {
  render(<EvidenceLocationSummary
    captureChannel="NATIVE_ANDROID"
    location={{
      id: 'loc-1',
      evidence_id: 'ev-1',
      latitude: 12.0,
      longitude: 80.0,
      accuracy_m: 12,
      location_status: 'ACQUIRED',
      location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
      capture_method: 'IN_APP_CAMERA',
      location_acquired_at: '2026-12-27T09:00:00Z',
      photo_captured_at: '2026-12-27T09:00:02Z',
      timestamp_delta_ms: 2000,
      created_at: '2026-12-27T09:00:02Z',
    }}
  />)
  expect(screen.getByText(/Native Android camera/)).toBeInTheDocument()
  expect(screen.getByText(/Device-reported location metadata/)).toBeInTheDocument()
  expect(screen.queryByText(/Browser location is self-reported/)).toBeNull()
})

it('classifies unknown 400, unknown 409 and unexpected 4xx as recoverable UNKNOWN_OUTCOME and requires receipt reconciliation', async () => {
  const unknownCases = [
    new ApiError(400, 'BAD_REQUEST', 'Malformed upstream response'),
    new ApiError(409, 'UNEXPECTED_CONFLICT', 'Unknown conflict'),
    new ApiError(418, 'TEAPOT', 'Unexpected status'),
    new ApiError(423, 'LOCKED', 'Locked'),
  ]
  for (const err of unknownCases) {
    const classified = classifyCaptureError(err)
    expect(classified.kind).toBe('UNKNOWN_OUTCOME')
    expect(classified.terminal).toBe(false)
    expect(classified.requiresReceiptCheck).toBe(true)
  }

  // Confirmed backend capture codes remain terminal
  for (const code of ['CAPTURE_BINDING_MISMATCH', 'CAPTURE_POLICY_CHANGED', 'CAPTURE_CLOCK', 'CAPTURE_TIMING_INVALID', 'CAPTURE_CHANNEL_INVALID', 'INVALID_CAPTURE_ENVELOPE', 'CAPTURE_DISABLED']) {
    const classified = classifyCaptureError(new ApiError(409, code, code))
    expect(classified.terminal).toBe(true)
  }

  // Non-ApiError malformed failure preserves draft without discarding
  expect(classifyCaptureError({ weird: true }).terminal).toBe(false)

  // Live UI transition: unknown 409 gates Submit evidence until Check receipt confirms open session
  mocks.submit.mockRejectedValueOnce(new ApiError(409, 'UNEXPECTED_CONFLICT', 'Unexpected server state'))
  open()
  fireEvent.click(await screen.findByText('Submit evidence'))

  expect(await screen.findByRole('status')).toHaveTextContent('Unverified draft · Outcome unknown')
  expect(screen.getByRole('alert')).toHaveTextContent('Unexpected server response. Your draft is preserved. Check the receipt before retrying.')
  expect(screen.getByAltText('Review on-site photograph')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Submit evidence' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Check receipt' })).not.toBeDisabled()
  expect(mocks.discard).not.toHaveBeenCalled()

  // Reconcile receipt -> server still open -> Submit evidence re-enabled & succeeds without duplicate
  mocks.receipt.mockResolvedValueOnce({ status: 'ISSUED' })
  fireEvent.click(screen.getByRole('button', { name: 'Check receipt' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Storage not confirmed. Retry with this draft.')
  expect(screen.getByRole('button', { name: 'Submit evidence' })).not.toBeDisabled()

  mocks.receipt.mockResolvedValueOnce({ status: 'ISSUED' })
  mocks.submit.mockResolvedValueOnce({ evidence: { capture: null } })
  fireEvent.click(screen.getByRole('button', { name: 'Submit evidence' }))
  await waitFor(() => expect(mocks.saved).toHaveBeenCalledOnce())
  expect(mocks.submit).toHaveBeenCalledTimes(2)
  expect(mocks.discard).toHaveBeenCalledWith('one')
})
