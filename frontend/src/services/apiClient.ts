import type { ApiErrorDetail, ApiErrorEnvelope } from '../types/auth'

export function resolveApiBaseUrl(
  rawBaseUrl: string | undefined = import.meta.env.VITE_API_BASE_URL,
  hostname: string | undefined = typeof window !== 'undefined' ? window.location.hostname : undefined,
): string {
  const configured = (rawBaseUrl?.trim() || '/api/v1').replace(/\/+$/, '')
  const isLocalBrowser =
    !hostname || hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '[::1]'

  // Guard against stale localhost:8000 env overrides when opened via an HTTPS Dev Tunnel.
  if (
    !isLocalBrowser &&
    /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(\/|$)/i.test(configured)
  ) {
    return '/api/v1'
  }
  return configured
}

const API_BASE_URL = resolveApiBaseUrl()

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: ApiErrorDetail[]

  constructor(status: number, code: string, message: string, details: ApiErrorDetail[] = []) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

let tokenGetter: () => string | null = () => null
let unauthorizedHandler: (() => void) | null = null

export function configureApiAuth(
  getToken: () => string | null,
  onUnauthorized: () => void,
): void {
  tokenGetter = getToken
  unauthorizedHandler = onUnauthorized
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean; ignoreUnauthorized?: boolean } = {},
): Promise<T> {
  const { skipAuth = false, ignoreUnauthorized = false, headers, ...rest } = options
  const mergedHeaders = new Headers(headers)

  if (!mergedHeaders.has('Content-Type') && rest.body !== undefined && !(rest.body instanceof FormData)) {
    mergedHeaders.set('Content-Type', 'application/json')
  }

  if (!skipAuth) {
    const token = tokenGetter()
    if (token) {
      mergedHeaders.set('Authorization', `Bearer ${token}`)
    }
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers: mergedHeaders,
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Unable to reach the InfraPulse API server.')
  }

  if (response.status === 401 && !skipAuth && !ignoreUnauthorized) {
    unauthorizedHandler?.()
  }

  const contentType = response.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')
  const payload: unknown = isJson ? await response.json() : null

  if (!response.ok) {
    const envelope = payload as Partial<ApiErrorEnvelope> | null
    const code = envelope?.error?.code || `HTTP_${response.status}`
    const message = envelope?.error?.message || `Request failed with status ${response.status}.`
    const details = Array.isArray(envelope?.error?.details) ? envelope.error.details : []
    throw new ApiError(response.status, code, message, details)
  }

  return payload as T
}

export async function apiRequestBlob(
  path: string,
  options: RequestInit & { skipAuth?: boolean; ignoreUnauthorized?: boolean } = {},
): Promise<Blob> {
  const { skipAuth = false, ignoreUnauthorized = false, headers, ...rest } = options
  const mergedHeaders = new Headers(headers)

  if (!skipAuth) {
    const token = tokenGetter()
    if (token) {
      mergedHeaders.set('Authorization', `Bearer ${token}`)
    }
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers: mergedHeaders,
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', 'Unable to reach the InfraPulse API server.')
  }

  if (response.status === 401 && !skipAuth && !ignoreUnauthorized) {
    unauthorizedHandler?.()
  }

  if (!response.ok) {
    const contentType = response.headers.get('content-type') || ''
    const payload: unknown = contentType.includes('application/json')
      ? await response.json()
      : null
    const envelope = payload as Partial<ApiErrorEnvelope> | null
    const code = envelope?.error?.code || `HTTP_${response.status}`
    const message = envelope?.error?.message || `Request failed with status ${response.status}.`
    const details = Array.isArray(envelope?.error?.details) ? envelope.error.details : []
    throw new ApiError(response.status, code, message, details)
  }

  return await response.blob()
}
