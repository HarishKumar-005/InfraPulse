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
      await screen.findByRole('heading', { name: /work-zone coordination canvas/i }),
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
    expect(screen.getByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()

    await user.type(screen.getByLabelText(/email address/i), 'operator@infrapulse.example.com')
    await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(
      await screen.findByRole('heading', { name: /work-zone coordination canvas/i }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /sign out/i }))
    await waitFor(() => {
      expect(logoutSpy).toHaveBeenCalledTimes(1)
      expect(screen.getByRole('heading', { name: /sign in to infrapulse/i })).toBeInTheDocument()
    })
  })
})
