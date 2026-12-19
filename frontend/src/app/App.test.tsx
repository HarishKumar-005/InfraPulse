import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { authApi } from '../services/authApi'
import { ApiError } from '../services/apiClient'
import { projectApi } from '../services/projectApi'
import { workZoneApi } from '../services/workZoneApi'
import { AuthProvider } from '../features/auth/AuthContext'
import type { WorkZoneFeature } from '../types/workZone'
import { AppRoutes } from './App'

vi.mock('../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({
    zones,
  }: {
    zones: WorkZoneFeature[]
  }) => (
    <div data-testid="mock-overview-map" data-zone-count={zones.length}>
      Chennai Live WorkZoneMap ({zones.length} zone(s))
    </div>
  ),
}))

describe('InfraPulse Phase 1 / Week 1 / Day 4 Routing & Auth Guard', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('redirects unauthenticated visitors from protected routes to the login page after refresh check', async () => {
    vi.spyOn(authApi, 'refresh').mockRejectedValue(
      new ApiError(401, 'AUTH_REFRESH_MISSING', 'Session refresh cookie is missing.'),
    )
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })

    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    expect(screen.getByRole('status', { name: /restoring session/i })).toBeInTheDocument()
    expect(
      await screen.findByRole('heading', { name: /sign in to infrapulse/i }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /register|sign up/i })).not.toBeInTheDocument()
  })

  it('renders the role-aware My Workspace on / and preserves /work-zone-map overview canvas', async () => {
    const user = userEvent.setup()
    vi.spyOn(authApi, 'refresh').mockRejectedValue(
      new ApiError(401, 'AUTH_REFRESH_MISSING', 'Session refresh cookie is missing.'),
    )
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'jwt-map-overview',
      token_type: 'bearer',
      expires_in: 3600,
      user: {
        id: '99999999-9999-4999-8999-999999999999',
        email: 'admin@infrapulse.example.com',
        display_name: 'Demo Project Administrator',
        is_active: true,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    })
    vi.spyOn(projectApi, 'list').mockResolvedValue({
      items: [
        {
          id: '11111111-1111-4111-8111-111111111111',
          name: 'Metro Corridor Phase 1 (Demo)',
          description: 'Chennai corridor',
          status: 'ACTIVE',
          my_role_code: 'PROJECT_ADMINISTRATOR',
          active_contractor_count: 2,
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [
        {
          id: '22222222-2222-4222-8222-222222222222',
          type: 'Feature',
          geometry: {
            type: 'MultiPolygon',
            coordinates: [
              [
                [
                  [80.24, 13.06],
                  [80.244, 13.06],
                  [80.244, 13.063],
                  [80.24, 13.063],
                  [80.24, 13.06],
                ],
              ],
            ],
          },
          properties: {
            id: '22222222-2222-4222-8222-222222222222',
            project_id: '11111111-1111-4111-8111-111111111111',
            name: 'Zone A — North Arterial Corridor',
            status: 'ACTIVE',
            suspension_reason: null,
            created_by: '99999999-9999-4999-8999-999999999999',
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        },
      ],
    })

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <MemoryRouter initialEntries={['/']}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )

    await user.type(await screen.findByLabelText(/email address/i), 'admin@infrapulse.example.com')
    await user.type(screen.getByLabelText(/^password/i), 'AdminPassword!123')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    expect(
      await screen.findByRole('heading', { level: 1, name: /project overview/i }),
    ).toBeInTheDocument()

    // Navigate to preserved Work-Zone Map destination
    await user.click(screen.getByRole('link', { name: /work-zone map/i }))
    expect(await screen.findByText(/Chennai, Tamil Nadu, India · Asia\/Kolkata \(IST\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Center 13\.0827, 80\.2707/i)).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByTestId('mock-overview-map')).toHaveAttribute('data-zone-count', '1')
    })
    expect(screen.getByRole('link', { name: /Manage Work Zones/i })).toHaveAttribute(
      'href',
      '/projects/11111111-1111-4111-8111-111111111111/work-zones',
    )
  })
})
