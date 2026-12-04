import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AuthProvider } from '../features/auth/AuthContext'
import { AppRoutes } from './App'

describe('InfraPulse Phase 1 / Week 1 / Day 4 Routing & Auth Guard', () => {
  it('redirects unauthenticated visitors from protected routes to the login page', () => {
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

    expect(
      screen.getByRole('heading', { name: /sign in to infrapulse/i }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /register|sign up/i })).not.toBeInTheDocument()
  })
})
