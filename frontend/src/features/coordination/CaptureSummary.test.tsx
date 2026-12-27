import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { CaptureSummary } from './CaptureSummary'

it('shows device uncertainty separately from inspector acceptance', () => {
  render(<CaptureSummary result={{
    channel: 'NATIVE_ANDROID', assurance: 'NATIVE_REVIEW_REQUIRED', mock: null, accuracy_mm: 8000,
    age_ms: 320, orientation_available: false, review_required: true, reasons: ['BOUNDARY_UNCERTAIN'],
    location_result: 'BOUNDARY_UNCERTAIN', device: 'NOT_EVALUATED',
  }} />)
  expect(screen.getByText(/Review required · boundary uncertain/)).toBeInTheDocument()
  expect(screen.getByText(/Device integrity not evaluated/)).toBeInTheDocument()
  expect(screen.getByText(/Mock signal unavailable/)).toBeInTheDocument()
  expect(screen.getByText(/±8.0 m/)).toBeInTheDocument()
  expect(screen.queryByRole('button')).toBeNull()
})
