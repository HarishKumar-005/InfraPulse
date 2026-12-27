import { ApiError } from '../../services/apiClient'

export type CaptureFailureKind =
  | 'TRANSPORT'
  | 'TIMEOUT'
  | 'AUTH'
  | 'FORBIDDEN'
  | 'RETRYABLE_SERVER'
  | 'CONFIRMED_EXPIRED'
  | 'CONFIRMED_CANCELLED'
  | 'CONFIRMED_REPLAY'
  | 'CONFIRMED_NOT_FOUND'
  | 'CONFIRMED_REJECTED'
  | 'UNKNOWN_OUTCOME'

export interface ClassifiedCaptureFailure {
  kind: CaptureFailureKind
  terminal: boolean
  requiresReceiptCheck: boolean
  statusLabel: string
  message: string
}

const CONFIRMED_TERMINAL_CAPTURE_CODES = new Map<string, string>([
  ['CAPTURE_IMAGE_MISMATCH', 'Photo bytes changed. Discard and recapture.'],
  ['CAPTURE_ZONE_CHANGED', 'The boundary changed. Recapture in the assigned zone.'],
  ['CAPTURE_BINDING_MISMATCH', 'Capture session does not match this requirement. Discard and recapture.'],
  ['CAPTURE_POLICY_CHANGED', 'Project policy changed. Refresh and start a new capture.'],
  ['CAPTURE_CLOCK', 'Check automatic time on your phone and recapture.'],
  ['CAPTURE_TIMING_INVALID', 'Capture timing check failed. Discard and recapture.'],
  ['CAPTURE_CHANNEL_INVALID', 'Capture channel does not match this session. Discard and recapture.'],
  ['CAPTURE_TOO_LARGE', 'Capture metadata exceeds allowed size. Discard and recapture.'],
  ['INVALID_CAPTURE_ENVELOPE', 'Capture metadata could not be validated. Discard and recapture.'],
  ['CAPTURE_DISABLED', 'On-site verification is disabled for this project.'],
  ['CAPTURE_UNAVAILABLE', 'This capture record is unavailable. Discard and recapture.'],
])

export function classifyCaptureError(err: unknown): ClassifiedCaptureFailure {
  if (!(err instanceof ApiError)) {
    return {
      kind: 'TRANSPORT',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Unverified draft · Storage not confirmed',
      message: 'Connection interrupted. Your draft is preserved. Check the receipt before retrying.',
    }
  }
  if (err.status === 0 || err.code === 'NETWORK_ERROR') {
    return {
      kind: 'TRANSPORT',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Unverified draft · Storage not confirmed',
      message: 'Connection interrupted. Your draft is preserved. Check the receipt before retrying.',
    }
  }
  if (err.status === 408) {
    return {
      kind: 'TIMEOUT',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Unverified draft · Request timed out',
      message: 'Request timed out before confirmation. Your draft is preserved. Check the receipt before retrying.',
    }
  }
  if (err.status === 401) {
    return {
      kind: 'AUTH',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Sign-in required · Draft preserved',
      message: 'Your session needs sign-in. Re-authenticate, then check the receipt before retrying.',
    }
  }
  if (err.status === 403 || err.code === 'CAPTURE_ACCESS_CHANGED') {
    return {
      kind: 'FORBIDDEN',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Permission required · Draft preserved',
      message: 'Check your assignment and sign in again.',
    }
  }
  if (err.code === 'CAPTURE_BUSY') {
    return {
      kind: 'RETRYABLE_SERVER',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Unverified draft · Verification in progress',
      message: 'Verification in progress. Check the receipt again shortly.',
    }
  }
  if (err.status === 429) {
    return {
      kind: 'RETRYABLE_SERVER',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Unverified draft · Temporarily throttled',
      message: 'Too many requests. Wait briefly and check the receipt before retrying.',
    }
  }
  if (err.status >= 500) {
    return {
      kind: 'RETRYABLE_SERVER',
      terminal: false,
      requiresReceiptCheck: false,
      statusLabel: 'Unverified draft · Storage not confirmed',
      message:
        err.code === 'INTEGRITY_UNAVAILABLE'
          ? 'Device verification service is temporarily unavailable. Reconnect and retry.'
          : 'Server error before confirmation. Your draft is preserved. Check the receipt before retrying.',
    }
  }
  if (err.code === 'CAPTURE_EXPIRED' || err.status === 410) {
    return {
      kind: 'CONFIRMED_EXPIRED',
      terminal: true,
      requiresReceiptCheck: false,
      statusLabel: 'Session expired',
      message: 'Session expired. Discard this draft and take a new photo.',
    }
  }
  if (err.code === 'CAPTURE_CANCELLED') {
    return {
      kind: 'CONFIRMED_CANCELLED',
      terminal: true,
      requiresReceiptCheck: false,
      statusLabel: 'Session cancelled',
      message: 'Session cancelled. Discard this draft and take a new photo.',
    }
  }
  if (err.code === 'CAPTURE_REPLAY') {
    return {
      kind: 'CONFIRMED_REPLAY',
      terminal: true,
      requiresReceiptCheck: true,
      statusLabel: 'Session already used',
      message: 'This session was already used. Check the receipt.',
    }
  }
  if (err.status === 404 || err.code === 'CAPTURE_NOT_FOUND') {
    return {
      kind: 'CONFIRMED_NOT_FOUND',
      terminal: true,
      requiresReceiptCheck: false,
      statusLabel: 'Session unavailable',
      message: 'Capture session was not found. Discard this draft and take a new photo.',
    }
  }
  if (err.status === 413) {
    return {
      kind: 'CONFIRMED_REJECTED',
      terminal: true,
      requiresReceiptCheck: false,
      statusLabel: 'Rejected',
      message: 'Photo exceeds the project upload limit. Discard and recapture a smaller photo.',
    }
  }
  const knownTerminal = CONFIRMED_TERMINAL_CAPTURE_CODES.get(err.code)
  if (knownTerminal) {
    return {
      kind: 'CONFIRMED_REJECTED',
      terminal: true,
      requiresReceiptCheck: false,
      statusLabel: 'Rejected',
      message: knownTerminal,
    }
  }
  if (err.status === 422) {
    return {
      kind: 'CONFIRMED_REJECTED',
      terminal: true,
      requiresReceiptCheck: false,
      statusLabel: 'Rejected',
      message: err.message,
    }
  }
  // Fail safe for unknown 400/409/4xx responses or unexpected backend codes: preserve draft and require receipt check.
  return {
    kind: 'UNKNOWN_OUTCOME',
    terminal: false,
    requiresReceiptCheck: true,
    statusLabel: 'Unverified draft · Outcome unknown',
    message: 'Unexpected server response. Your draft is preserved. Check the receipt before retrying.',
  }
}
