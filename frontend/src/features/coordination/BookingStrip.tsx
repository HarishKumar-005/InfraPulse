import type { ReservationRead } from '../../types/workPackage'
import { formatAppDateTime } from './statusHelpers'

export function BookingStrip({ bookings, label }: { bookings: readonly ReservationRead[]; label: string }) {
  if (!bookings.length) return null
  const first = Date.parse(bookings[0].start_at)
  const last = bookings.reduce((end, item) => Math.max(end, Date.parse(item.end_at)), first)
  const scale = 100 / (last - first)
  return (
    <section className="my-2 rounded-control border border-line-300 bg-drafting-0 p-3 text-sm">
      <h3 className="font-semibold">{label}</h3>
      <p className="my-1 text-graphite-700">Visible bookings only. Check availability before reserving.</p>
      <ul tabIndex={0} aria-label="Confirmed intervals" className="max-h-48 divide-y divide-line-200 overflow-auto">
        {bookings.map(item => (
          <li key={item.id} className="py-2">
            <strong>{item.activity_name}</strong>
            <p className="tabular-nums">{formatAppDateTime(item.start_at)} → {formatAppDateTime(item.end_at)}</p>
            {Number.isFinite(scale) && <div className="mt-1 h-2 rounded-control bg-survey-50" aria-hidden="true">
              <div className="h-full min-w-px rounded-control bg-survey-blue-700" style={{
                marginLeft: (Date.parse(item.start_at) - first) * scale + '%',
                width: (Date.parse(item.end_at) - Date.parse(item.start_at)) * scale + '%',
              }} />
            </div>}
          </li>
        ))}
      </ul>
    </section>
  )
}
