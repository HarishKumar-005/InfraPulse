import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AppRoutes } from './App'

describe('InfraPulse Phase 1 / Week 1 / Day 1 App Shell', () => {
  it('renders survey workspace landmarks, UTC window, and fixture zone context', () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AppRoutes />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(screen.getByRole('navigation', { name: /primary/i })).toBeInTheDocument()
    expect(screen.getByRole('main')).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { name: /work-zone coordination canvas/i }),
    ).toBeInTheDocument()
    expect(screen.getByText(/UTC WINDOW:/i)).toBeInTheDocument()
    expect(screen.getByText('ZONE-NQ04-012')).toBeInTheDocument()
    expect(screen.getByText('PROJECT_ADMINISTRATOR')).toBeInTheDocument()
  })
})
