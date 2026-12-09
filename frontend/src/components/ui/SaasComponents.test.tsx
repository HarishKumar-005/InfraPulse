import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Breadcrumbs } from './Breadcrumbs'
import { Button } from './Primitives'
import { TableSkeleton } from './Skeleton'
import { ToastProvider, useToast } from './ToastProvider'

function ToastHarness() {
  const { pushToast } = useToast()
  return (
    <button
      type="button"
      onClick={() =>
        pushToast({
          tone: 'success',
          title: 'Zone activated',
          description: 'Zone A is now ACTIVE.',
        })
      }
    >
      Trigger toast
    </button>
  )
}

describe('Infrastructure Atlas UI components', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders and dismisses toast notifications using survey-blue (never approval green) for ordinary success', async () => {
    const user = userEvent.setup()
    render(
      <ToastProvider>
        <ToastHarness />
      </ToastProvider>,
    )

    await user.click(screen.getByRole('button', { name: 'Trigger toast' }))
    const titleEl = screen.getByText('Zone activated')
    expect(titleEl).toBeInTheDocument()
    expect(screen.getByText('Zone A is now ACTIVE.')).toBeInTheDocument()
    expect(titleEl.closest('.ui-toast')).toHaveClass('border-l-survey-blue-700')
    expect(titleEl.closest('.ui-toast')).not.toHaveClass('border-l-approval-pine-700')

    await user.click(screen.getByRole('button', { name: 'Dismiss notification' }))
    expect(screen.queryByText('Zone activated')).not.toBeInTheDocument()
  })

  it('renders breadcrumbs, quiet button variant, and accessible loading skeletons', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { container } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <Breadcrumbs
            items={[
              { label: 'Projects', to: '/projects' },
              { label: 'Metro Corridor' },
            ]}
          />
          <Button variant="quiet">Reset filter</Button>
          <TableSkeleton rows={2} columns={3} />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(screen.getByRole('link', { name: 'Projects' })).toHaveAttribute('href', '/projects')
    expect(screen.getByText('Metro Corridor')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('button', { name: 'Reset filter' })).toHaveClass('ui-button--quiet')
    expect(container.querySelector('[aria-hidden="true"]')).toBeInTheDocument()
  })
})
