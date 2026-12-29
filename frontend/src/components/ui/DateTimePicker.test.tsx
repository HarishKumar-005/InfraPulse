import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'

import { DateTimePicker } from './DateTimePicker'

function Harness({
  initial = '',
  quickDurationFrom,
}: {
  initial?: string
  quickDurationFrom?: string
}) {
  const [value, setValue] = useState(initial)
  return (
    <div>
      <label htmlFor="dt">Planned start</label>
      <DateTimePicker
        id="dt"
        name="planned_start"
        value={value}
        quickDurationFrom={quickDurationFrom}
        onValueChange={setValue}
      />
      <output data-testid="val">{value}</output>
    </div>
  )
}

describe('DateTimePicker', () => {
  it('supports direct typing of YYYY-MM-DDTHH:mm and shows friendly IST label', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const input = screen.getByLabelText('Planned start')
    await user.type(input, '2026-12-08T10:30')
    expect(screen.getByTestId('val')).toHaveTextContent('2026-12-08T10:30')
    expect(screen.getByText(/Tue, 8 Dec 2026 · 10:30 AM IST/i)).toBeInTheDocument()
  })

  it('picks date, hour, minute, and AM/PM from the interactive panel', async () => {
    const user = userEvent.setup()
    render(<Harness initial="2026-12-10T09:00" />)
    await user.click(screen.getByRole('button', { name: /open date and time picker/i }))
    await user.click(screen.getByRole('button', { name: '15' }))
    await user.click(screen.getByRole('button', { name: 'PM' }))
    await user.click(screen.getByRole('button', { name: '04' }))
    await user.click(screen.getByRole('button', { name: ':30' }))
    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(screen.getByTestId('val')).toHaveTextContent('2026-12-15T16:30')
    expect(screen.queryByRole('group', { name: /date and time selector/i })).not.toBeInTheDocument()
  })

  it('applies smart duration chips accurately across midnight and year rollover', async () => {
    const user = userEvent.setup()
    render(<Harness quickDurationFrom="2026-12-31T23:00" />)
    await user.click(screen.getByRole('button', { name: /open date and time picker/i }))
    await user.click(screen.getByRole('button', { name: '+2 hrs' }))
    expect(screen.getByTestId('val')).toHaveTextContent('2027-01-01T01:00')
    await user.click(screen.getByRole('button', { name: '+1 day' }))
    expect(screen.getByTestId('val')).toHaveTextContent('2027-01-01T23:00')
  })

  it('clears value and closes on Escape', async () => {
    const user = userEvent.setup()
    render(<Harness initial="2026-12-10T09:00" />)
    await user.click(screen.getByRole('button', { name: /open date and time picker/i }))
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.getByTestId('val')).toHaveTextContent('')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('group', { name: /date and time selector/i })).not.toBeInTheDocument()
  })
})
