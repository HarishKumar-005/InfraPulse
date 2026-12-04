import type { ApiErrorEnvelope } from '../types/auth'

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'
).replace(/\/+$/, '')

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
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

  if (!mergedHeaders.has('Content-Type') && rest.body !== undefined) {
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
    throw new ApiError(response.status, code, message)
  }

  return payload as T
}
