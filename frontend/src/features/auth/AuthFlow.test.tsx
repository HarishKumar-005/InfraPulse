import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { projectApi } from '../../services/projectApi'
import type { UserPublic } from '../../types/auth'
import { AuthProvider } from './AuthContext'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: () => <div data-testid="mock-overview-map">Chennai WorkZoneMap</div>,
}))

const SAMPLE_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'operator@infrapulse.example.com',
  display_name: 'Survey Operator',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

function renderWithAuth(initialRoute = '/') {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialRoute]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
}

describe('InfraPulse Frontend Authentication Flow', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    sessionStorage.clear()
  })

  it('validates login inputs, supports password visibility toggle, and shows invalid credentials error', async () => {
    const user = userEvent.setup()
    const loginSpy = vi
      .spyOn(authApi, 'login')
      .mockRejectedValue(new ApiError(401, 'INVALID_CREDENTIALS', 'Invalid email or password.'))

    renderWithAuth('/login')

    await user.click(screen.getByRole('button', { name: /^sign in$/i }))
    expect(screen.getByText(/email address is required/i)).toBeInTheDocument()

    const emailInput = screen.getByLabelText(/email address/i)
    await user.type(emailInput, 'not-an-email')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))
    expect(screen.getByText(/enter a valid email address/i)).toBeInTheDocument()

    await user.clear(emailInput)
    await user.type(emailInput, 'operator@infrapulse.example.com')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))
    expect(screen.getByText(/password is required/i)).toBeInTheDocument()

    const passwordInput = screen.getByLabelText(/^password/i)
    expect(passwordInput).toHaveAttribute('type', 'password')
    const toggleBtn = screen.getByRole('button', { name: /show password/i })
    await user.click(toggleBtn)
    expect(passwordInput).toHaveAttribute('type', 'text')
    expect(toggleBtn).toHaveAttribute('aria-pressed', 'true')

    await user.type(passwordInput, 'WrongPassword123')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(loginSpy).toHaveBeenCalledTimes(1)
    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid email or password/i)
  })

  it('shows loading state, logs in in-memory without localStorage, updates profile, validates password change, and logs out', async () => {
    const user = userEvent.setup()

    let resolveLogin!: (value: {
      access_token: string
      token_type: 'bearer'
      expires_in: number
      user: UserPublic
    }) => void
    vi.spyOn(authApi, 'login').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveLogin = resolve
        }),
    )
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(authApi, 'updateProfile').mockResolvedValue({
      ...SAMPLE_USER,
      display_name: 'Updated Operator',
    })
    const changePwSpy = vi.spyOn(authApi, 'changePassword').mockResolvedValue({
      message: 'Password updated successfully.',
    })
    const logoutSpy = vi.spyOn(authApi, 'logout').mockResolvedValue({
      message: 'Logged out successfully.',
    })

    renderWithAuth('/login')

    await user.type(screen.getByLabelText(/email address/i), 'operator@infrapulse.example.com')
    await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(screen.getByRole('button', { name: /signing in/i })).toBeDisabled()

    resolveLogin({
      access_token: 'in-memory-jwt-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: SAMPLE_USER,
    })

    expect(
      await screen.findByRole('heading', { name: /no active project assignments yet/i }),
    ).toBeInTheDocument()
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)

    // Navigate to profile and update display name
    await user.click(screen.getByRole('link', { name: /survey operator/i }))
    expect(screen.getByRole('heading', { name: /operator profile/i })).toBeInTheDocument()

    const nameInput = screen.getByLabelText(/display name/i)
    await user.clear(nameInput)
    await user.type(nameInput, 'Updated Operator')
    await user.click(screen.getByRole('button', { name: /save profile/i }))

    expect(await screen.findByRole('status')).toHaveTextContent(/profile display name updated/i)
    expect(screen.getByRole('link', { name: /updated operator/i })).toBeInTheDocument()

    // Password change validation: short password & mismatch
    await user.type(screen.getByLabelText(/^current password/i), 'ValidPassphrase!2026')
    await user.type(screen.getByLabelText(/^new password/i), 'short')
    await user.type(screen.getByLabelText(/confirm new password/i), 'short')
    await user.click(screen.getByRole('button', { name: /update password/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/12 and 128 characters/i)

    await user.clear(screen.getByLabelText(/^new password/i))
    await user.type(screen.getByLabelText(/^new password/i), 'NewStrongPassphrase!2026')
    await user.clear(screen.getByLabelText(/confirm new password/i))
    await user.type(screen.getByLabelText(/confirm new password/i), 'DifferentPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /update password/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/do not match/i)

    // Valid password change revokes session and redirects to login
    await user.clear(screen.getByLabelText(/confirm new password/i))
    await user.type(screen.getByLabelText(/confirm new password/i), 'NewStrongPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /update password/i }))

    await waitFor(() => {
      expect(changePwSpy).toHaveBeenCalledTimes(1)
      expect(logoutSpy).toHaveBeenCalledTimes(1)
      expect(screen.getByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()
    })
  })

  it('clears authenticated state on explicit sign out and redirects to login', async () => {
    const user = userEvent.setup()
    vi.spyOn(authApi, 'refresh').mockRejectedValue(
      new ApiError(401, 'AUTH_REFRESH_MISSING', 'Session refresh cookie is missing.'),
    )
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'in-memory-jwt-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: SAMPLE_USER,
    })
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    })
    const logoutSpy = vi.spyOn(authApi, 'logout').mockResolvedValue({
      message: 'Logged out successfully.',
    })

    renderWithAuth('/')
    expect(await screen.findByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()

    await user.type(screen.getByLabelText(/email address/i), 'operator@infrapulse.example.com')
    await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(
      await screen.findByRole('heading', { name: /no active project assignments yet/i }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /sign out/i }))
    await waitFor(() => {
      expect(logoutSpy).toHaveBeenCalledTimes(1)
      expect(screen.getByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()
    })
  })

  it('restores authenticated session via refresh cookie on protected route reload without flashing login', async () => {
    let resolveRefresh!: (value: {
      access_token: string
      token_type: 'bearer'
      expires_in: number
      user: UserPublic
    }) => void
    const refreshSpy = vi.spyOn(authApi, 'refresh').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRefresh = resolve
        }),
    )
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    })

    renderWithAuth('/projects')

    // Shows loading skeleton while session restoration is in progress (never flashes /login)
    expect(screen.getByRole('status', { name: /restoring session/i })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /sign in to infrapulse/i })).not.toBeInTheDocument()

    resolveRefresh({
      access_token: 'restored-jwt-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: SAMPLE_USER,
    })

    expect(
      await screen.findByRole('heading', { name: /authorised projects/i }),
    ).toBeInTheDocument()
    expect(refreshSpy).toHaveBeenCalledTimes(1)
    expect(localStorage.length).toBe(0)
  })

  it('preserves deep link across unauthenticated redirect and coalesces concurrent 401 refresh retries', async () => {
    const user = userEvent.setup()
    let failInitialRefresh = true
    const refreshSpy = vi.spyOn(authApi, 'refresh').mockImplementation(async () => {
      if (failInitialRefresh) {
        throw new ApiError(401, 'AUTH_REFRESH_MISSING', 'Missing session')
      }
      return {
        access_token: 'rotated-jwt-token',
        token_type: 'bearer',
        expires_in: 1800,
        user: SAMPLE_USER,
      }
    })
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'initial-jwt-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: SAMPLE_USER,
    })
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    })

    renderWithAuth('/projects?filter=active')
    expect(await screen.findByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()

    await user.type(screen.getByLabelText(/email address/i), 'operator@infrapulse.example.com')
    await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(
      await screen.findByRole('heading', { name: /authorised projects/i }),
    ).toBeInTheDocument()

    // Simulate expired access token hitting 401 across two concurrent API calls
    failInitialRefresh = false
    const callsBefore = refreshSpy.mock.calls.length
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => {
      const headers = new Headers(init?.headers)
      if (headers.get('Authorization') === 'Bearer initial-jwt-token') {
        return new Response(JSON.stringify({ error: { code: 'TOKEN_EXPIRED', message: 'Expired' } }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    })

    const { apiRequest } = await import('../../services/apiClient')
    const [r1, r2] = await Promise.all([
      apiRequest<{ ok: boolean }>('/projects'),
      apiRequest<{ ok: boolean }>('/auth/me'),
    ])
    expect(r1.ok).toBe(true)
    expect(r2.ok).toBe(true)
    expect(refreshSpy.mock.calls.length - callsBefore).toBe(1)
    expect(fetchSpy).toHaveBeenCalled()
  })
})
