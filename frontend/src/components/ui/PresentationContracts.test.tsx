import { createRef } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Button, Dialog, Input } from './Primitives'
import { ScreeningAdvisory } from './ScreeningAdvisory'
import { reservationStatusVisual, workPackageStatusVisual } from '../../features/coordination/statusHelpers'
import type { WorkPackageStatus } from '../../types/domain'

describe('Redesign presentation contracts', () => {
  it('forwards field and dialog refs to native elements and keeps disabled actions inert', () => {
    const inputRef = createRef<HTMLInputElement>()
    const dialogRef = createRef<HTMLDialogElement>()
    const action = vi.fn()
    render(<><label htmlFor="field">Work name</label><Input id="field" ref={inputRef} />
      <Button disabled onClick={action}>Save work</Button>
      <Dialog ref={dialogRef} aria-label="Confirm work" /></>)
    inputRef.current?.focus()
    expect(screen.getByLabelText('Work name')).toHaveFocus()
    expect(dialogRef.current).toBeInstanceOf(HTMLDialogElement)
    fireEvent.click(screen.getByRole('button', { name: 'Save work' }))
    expect(action).not.toHaveBeenCalled()
  })

  it('reserves approval styling for human ACCEPTED, including reservation states', () => {
    const otherStates: WorkPackageStatus[] = ['DRAFT', 'REQUESTED', 'RESERVED', 'BLOCKED', 'READY_TO_START', 'IN_PROGRESS', 'EVIDENCE_PENDING', 'UNDER_INSPECTION', 'REWORK_REQUIRED', 'CANCELLED']
    expect(workPackageStatusVisual('ACCEPTED').classes).toContain('approval-pine')
    for (const status of otherStates) expect(workPackageStatusVisual(status).classes).not.toContain('approval-pine')
    for (const status of ['CONFIRMED', 'CANCELLED'] as const) expect(reservationStatusVisual(status).classes).not.toContain('approval-pine')
  })

  it('states unavailable screening explicitly without approval or clean-result semantics', () => {
    render(<ScreeningAdvisory />)
    const advisory = screen.getByRole('complementary', { name: 'AI screening availability' })
    expect(advisory).toHaveTextContent('AI ADVISORY — NON-BINDING')
    expect(advisory).toHaveTextContent('Screening unavailable.')
    expect(advisory).toHaveTextContent('No AI result has been produced here.')
    expect(advisory).not.toHaveTextContent(/no defect detected|no pothole detected|inspection passed/i)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
