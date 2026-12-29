import { forwardRef, useMemo, useRef, useState } from 'react'

import {
  appDateTimeInputToUtcIso,
  utcIsoToAppDateTimeInput,
} from '../../utils/dateTime'
import { Icon } from './Icon'

const LOCAL_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/
const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']
const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
]
const SHORT_MONTHS = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
]
const SHORT_WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const QUICK_MINUTES = [0, 15, 30, 45]
const HOURS_12 = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]

interface ParsedLocalDateTime {
  year: number
  month: number // 1..12
  day: number // 1..31
  hour: number // 0..23
  minute: number // 0..59
}

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

function parseLocal(value: string): ParsedLocalDateTime | null {
  const m = LOCAL_RE.exec(value.trim())
  if (!m) return null
  const year = Number(m[1])
  const month = Number(m[2])
  const day = Number(m[3])
  const hour = Number(m[4])
  const minute = Number(m[5])
  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59) {
    return null
  }
  const check = new Date(Date.UTC(year, month - 1, day))
  if (
    check.getUTCFullYear() !== year ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    return null
  }
  return { year, month, day, hour, minute }
}

function formatLocal(parts: ParsedLocalDateTime): string {
  return `${parts.year}-${pad2(parts.month)}-${pad2(parts.day)}T${pad2(parts.hour)}:${pad2(parts.minute)}`
}

function formatFriendly(value: string): string | null {
  const p = parseLocal(value)
  if (!p) return null
  const weekday = SHORT_WEEKDAYS[new Date(Date.UTC(p.year, p.month - 1, p.day)).getUTCDay()]
  const period = p.hour >= 12 ? 'PM' : 'AM'
  const hour12 = p.hour % 12 === 0 ? 12 : p.hour % 12
  return `${weekday}, ${p.day} ${SHORT_MONTHS[p.month - 1]} ${p.year} · ${pad2(hour12)}:${pad2(p.minute)} ${period} IST`
}

function todayLocalParts(): ParsedLocalDateTime {
  const nowStr = utcIsoToAppDateTimeInput(new Date().toISOString())
  return (
    parseLocal(nowStr) ?? {
      year: new Date().getFullYear(),
      month: new Date().getMonth() + 1,
      day: new Date().getDate(),
      hour: 9,
      minute: 0,
    }
  )
}

function shiftDate(base: ParsedLocalDateTime, days: number): ParsedLocalDateTime {
  const d = new Date(Date.UTC(base.year, base.month - 1, base.day + days))
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    hour: base.hour,
    minute: base.minute,
  }
}

function addMinutesToLocal(baseValue: string, minutes: number): string | null {
  const iso = appDateTimeInputToUtcIso(baseValue)
  if (!iso) return null
  const nextIso = new Date(new Date(iso).getTime() + minutes * 60_000).toISOString()
  return utcIsoToAppDateTimeInput(nextIso)
}

function roundUpToNextQuarterHour(parts: ParsedLocalDateTime): ParsedLocalDateTime {
  const nextQuarter = Math.ceil(parts.minute / 15) * 15
  if (nextQuarter < 60) return { ...parts, minute: nextQuarter }
  const bumped = addMinutesToLocal(formatLocal(parts), 60 - parts.minute)
  return (bumped ? parseLocal(bumped) : null) ?? { ...parts, minute: 0 }
}

function buildMonthGrid(year: number, month: number): Array<{
  year: number
  month: number
  day: number
  inCurrentMonth: boolean
}> {
  const firstDow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay()
  const leadDays = (firstDow + 6) % 7 // Monday = 0
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate()
  const prevMonthDays = new Date(Date.UTC(year, month - 1, 0)).getUTCDate()

  const cells: Array<{ year: number; month: number; day: number; inCurrentMonth: boolean }> = []
  for (let i = leadDays - 1; i >= 0; i--) {
    const prevDate = new Date(Date.UTC(year, month - 2, prevMonthDays - i))
    cells.push({
      year: prevDate.getUTCFullYear(),
      month: prevDate.getUTCMonth() + 1,
      day: prevDate.getUTCDate(),
      inCurrentMonth: false,
    })
  }
  for (let d = 1; d <= daysInMonth; d++) {
    cells.push({ year, month, day: d, inCurrentMonth: true })
  }
  let nextDay = 1
  while (cells.length < 42) {
    const nextDate = new Date(Date.UTC(year, month, nextDay++))
    cells.push({
      year: nextDate.getUTCFullYear(),
      month: nextDate.getUTCMonth() + 1,
      day: nextDate.getUTCDate(),
      inCurrentMonth: false,
    })
  }
  return cells
}

export interface DateTimePickerProps {
  id: string
  name: string
  value: string
  onValueChange: (nextValue: string) => void
  onBlur?: () => void
  required?: boolean
  disabled?: boolean
  invalid?: boolean
  describedBy?: string
  placeholder?: string
  /** When set to a valid `YYYY-MM-DDTHH:mm` start value, displays quick duration chips (+1 hr, +2 hrs, etc.). */
  quickDurationFrom?: string
  className?: string
}

export const DateTimePicker = forwardRef<HTMLInputElement, DateTimePickerProps>(
  function DateTimePicker(
    {
      id,
      name,
      value,
      onValueChange,
      onBlur,
      required,
      disabled,
      invalid,
      describedBy,
      placeholder = 'YYYY-MM-DDTHH:mm',
      quickDurationFrom,
      className = '',
    },
    ref,
  ) {
    const panelRef = useRef<HTMLDivElement>(null)
    const [open, setOpen] = useState(false)
    const [viewYear, setViewYear] = useState(() => (parseLocal(value) ?? todayLocalParts()).year)
    const [viewMonth, setViewMonth] = useState(() => (parseLocal(value) ?? todayLocalParts()).month)

    const today = useMemo(() => todayLocalParts(), [])
    const selected = useMemo(() => parseLocal(value), [value])
    const friendly = useMemo(() => formatFriendly(value), [value])
    const validDurationBase = useMemo(
      () => (quickDurationFrom && parseLocal(quickDurationFrom) ? quickDurationFrom : null),
      [quickDurationFrom],
    )
    const grid = useMemo(() => buildMonthGrid(viewYear, viewMonth), [viewYear, viewMonth])

    const activeTime = selected ?? roundUpToNextQuarterHour(today)
    const isPm = activeTime.hour >= 12
    const activeHour12 = activeTime.hour % 12 === 0 ? 12 : activeTime.hour % 12

    const openPanel = () => {
      if (disabled) return
      const anchor =
        parseLocal(value) ??
        (validDurationBase ? parseLocal(validDurationBase) : null) ??
        todayLocalParts()
      setViewYear(anchor.year)
      setViewMonth(anchor.month)
      setOpen(true)
      window.requestAnimationFrame(() => {
        panelRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
      })
    }

    const commitParts = (next: ParsedLocalDateTime) => {
      setViewYear(next.year)
      setViewMonth(next.month)
      onValueChange(formatLocal(next))
    }

    const handleDayClick = (year: number, month: number, day: number) => {
      const base = selected ?? roundUpToNextQuarterHour(todayLocalParts())
      commitParts({ year, month, day, hour: base.hour, minute: base.minute })
    }

    const handleHour12 = (hour12: number) => {
      const base = selected ?? roundUpToNextQuarterHour(todayLocalParts())
      const nextHour = isPm ? (hour12 % 12) + 12 : hour12 % 12
      commitParts({ ...base, hour: nextHour })
    }

    const handleMinute = (minute: number) => {
      const base = selected ?? roundUpToNextQuarterHour(todayLocalParts())
      commitParts({ ...base, minute })
    }

    const handlePeriod = (pm: boolean) => {
      const base = selected ?? roundUpToNextQuarterHour(todayLocalParts())
      const currentlyPm = base.hour >= 12
      if (currentlyPm === pm) return
      commitParts({ ...base, hour: pm ? base.hour + 12 : base.hour - 12 })
    }

    const handleQuickDay = (offsetDays: number) => {
      const now = roundUpToNextQuarterHour(todayLocalParts())
      const base = selected
        ? { ...shiftDate(todayLocalParts(), offsetDays), hour: selected.hour, minute: selected.minute }
        : shiftDate(now, offsetDays)
      commitParts(base)
    }

    const handleDurationChip = (minutes: number) => {
      if (!validDurationBase) return
      const next = addMinutesToLocal(validDurationBase, minutes)
      if (!next) return
      const parsed = parseLocal(next)
      if (parsed) {
        setViewYear(parsed.year)
        setViewMonth(parsed.month)
      }
      onValueChange(next)
    }

    const shiftMonth = (delta: number) => {
      const next = new Date(Date.UTC(viewYear, viewMonth - 1 + delta, 1))
      setViewYear(next.getUTCFullYear())
      setViewMonth(next.getUTCMonth() + 1)
    }

    const isSameDay = (
      a: { year: number; month: number; day: number } | null,
      b: { year: number; month: number; day: number },
    ) => Boolean(a && a.year === b.year && a.month === b.month && a.day === b.day)

    return (
      <div
        className={`relative ${className}`}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && open) {
            e.stopPropagation()
            setOpen(false)
          }
        }}
      >
        <div
          className={`mt-1 flex min-h-11 w-full items-center overflow-hidden rounded-control border bg-drafting-0 transition-colors ${
            invalid
              ? 'border-hazard-crimson-700'
              : open
                ? 'border-survey-blue-700 ring-2 ring-survey-blue-700/15'
                : 'border-line-300 focus-within:border-survey-blue-700'
          }`}
        >
          <input
            ref={ref}
            id={id}
            name={name}
            type="text"
            inputMode="text"
            autoComplete="off"
            spellCheck={false}
            required={required}
            disabled={disabled}
            value={value}
            placeholder={placeholder}
            aria-invalid={invalid ? 'true' : 'false'}
            aria-describedby={describedBy}
            onChange={(e) => onValueChange(e.target.value)}
            onBlur={() => {
              onBlur?.()
            }}
            className="min-w-0 flex-1 bg-transparent px-3 py-2 font-mono text-[13.5px] text-graphite-900 placeholder:font-sans placeholder:text-graphite-500 focus:outline-none disabled:cursor-not-allowed disabled:bg-survey-50 disabled:text-graphite-500"
          />
          <button
            type="button"
            disabled={disabled}
            aria-expanded={open}
            aria-label={open ? 'Hide date and time picker' : 'Open date and time picker'}
            onClick={() => (open ? setOpen(false) : openPanel())}
            className="flex min-h-11 shrink-0 items-center gap-1.5 border-l border-line-200 bg-survey-blue-100/70 px-3 text-[12.5px] font-semibold text-survey-blue-800 transition-colors hover:bg-survey-blue-100 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon name="calendar" size={16} />
            <span>{open ? 'Hide' : 'Pick'}</span>
          </button>
        </div>

        {friendly && (
          <p className="mt-1 text-[12px] font-medium text-survey-blue-800">{friendly}</p>
        )}

        {open && (
          <div
            ref={panelRef}
            role="group"
            aria-label="Date and time selector"
            className="mt-2 rounded-record border border-line-300 bg-drafting-0 p-3 shadow-md"
          >
            {/* Quick Day & Smart Duration Presets */}
            <div className="flex flex-wrap items-center gap-1.5 border-b border-line-200 pb-2.5">
              {validDurationBase ? (
                <>
                  <span className="mr-1 text-[11px] font-semibold uppercase tracking-wide text-graphite-600">
                    Duration:
                  </span>
                  {[
                    { label: '+1 hr', mins: 60 },
                    { label: '+2 hrs', mins: 120 },
                    { label: '+4 hrs', mins: 240 },
                    { label: '+1 day', mins: 1440 },
                  ].map((preset) => (
                    <button
                      key={preset.label}
                      type="button"
                      onClick={() => handleDurationChip(preset.mins)}
                      className="rounded-control border border-survey-blue-700/30 bg-survey-blue-100/60 px-2.5 py-1 text-[12px] font-semibold text-survey-blue-800 transition-colors hover:bg-survey-blue-700 hover:text-drafting-0"
                    >
                      {preset.label}
                    </button>
                  ))}
                </>
              ) : (
                <>
                  <span className="mr-1 text-[11px] font-semibold uppercase tracking-wide text-graphite-600">
                    Quick:
                  </span>
                  {[
                    { label: 'Today', days: 0 },
                    { label: 'Tomorrow', days: 1 },
                    { label: '+2 days', days: 2 },
                  ].map((preset) => (
                    <button
                      key={preset.label}
                      type="button"
                      onClick={() => handleQuickDay(preset.days)}
                      className="rounded-control border border-line-300 bg-survey-50 px-2.5 py-1 text-[12px] font-semibold text-graphite-800 transition-colors hover:border-survey-blue-700 hover:bg-survey-blue-100 hover:text-survey-blue-800"
                    >
                      {preset.label}
                    </button>
                  ))}
                </>
              )}
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-[1.15fr_1fr]">
              {/* Calendar Grid */}
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <button
                    type="button"
                    aria-label="Previous month"
                    onClick={() => shiftMonth(-1)}
                    className="flex h-8 w-8 items-center justify-center rounded-control border border-line-200 text-graphite-700 hover:bg-survey-50"
                  >
                    <Icon name="chevronLeft" size={16} />
                  </button>
                  <span className="text-[13px] font-semibold text-graphite-900">
                    {MONTH_NAMES[viewMonth - 1]} {viewYear}
                  </span>
                  <button
                    type="button"
                    aria-label="Next month"
                    onClick={() => shiftMonth(1)}
                    className="flex h-8 w-8 items-center justify-center rounded-control border border-line-200 text-graphite-700 hover:bg-survey-50"
                  >
                    <Icon name="chevronRight" size={16} />
                  </button>
                </div>

                <div className="grid grid-cols-7 gap-0.5 text-center text-[11px] font-semibold text-graphite-500">
                  {WEEKDAYS.map((day) => (
                    <span key={day} className="py-1">
                      {day}
                    </span>
                  ))}
                </div>
                <div className="grid grid-cols-7 gap-0.5">
                  {grid.map((cell) => {
                    const isSelected = isSameDay(selected, cell)
                    const isToday = isSameDay(today, cell)
                    return (
                      <button
                        key={`${cell.year}-${cell.month}-${cell.day}`}
                        type="button"
                        onClick={() => handleDayClick(cell.year, cell.month, cell.day)}
                        className={`flex h-8 w-full items-center justify-center rounded-control text-[12.5px] font-medium transition-colors ${
                          isSelected
                            ? 'bg-survey-blue-700 font-semibold text-drafting-0'
                            : isToday
                              ? 'border border-survey-blue-700 bg-survey-blue-100/50 text-survey-blue-800 hover:bg-survey-blue-100'
                              : cell.inCurrentMonth
                                ? 'text-graphite-900 hover:bg-survey-50'
                                : 'text-graphite-500/60 hover:bg-survey-50'
                        }`}
                      >
                        {cell.day}
                      </button>
                    )
                  })}
                </div>
              </div>

              {/* 12-Hour Time Picker */}
              <div className="flex flex-col justify-between gap-3 border-t border-line-200 pt-3 sm:border-l sm:border-t-0 sm:pl-3 sm:pt-0">
                <div className="space-y-3">
                  {/* AM / PM toggle */}
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1 text-[11.5px] font-semibold uppercase tracking-wide text-graphite-600">
                      <Icon name="clock" size={14} />
                      Time (IST)
                    </span>
                    <div className="inline-flex overflow-hidden rounded-control border border-line-300 bg-survey-50 p-0.5">
                      {[
                        { label: 'AM', pm: false },
                        { label: 'PM', pm: true },
                      ].map((opt) => (
                        <button
                          key={opt.label}
                          type="button"
                          onClick={() => handlePeriod(opt.pm)}
                          className={`rounded-[4px] px-2.5 py-0.5 text-[12px] font-semibold transition-colors ${
                            isPm === opt.pm
                              ? 'bg-survey-blue-700 text-drafting-0'
                              : 'text-graphite-700 hover:text-graphite-900'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Hour Grid */}
                  <div>
                    <p className="mb-1 text-[11px] font-medium text-graphite-600">Hour</p>
                    <div className="grid grid-cols-4 gap-1">
                      {HOURS_12.map((hr) => {
                        const active = selected !== null && activeHour12 === hr
                        return (
                          <button
                            key={hr}
                            type="button"
                            onClick={() => handleHour12(hr)}
                            className={`rounded-control border py-1 text-[12.5px] font-semibold tabular-nums transition-colors ${
                              active
                                ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                                : 'border-line-200 bg-drafting-0 text-graphite-800 hover:border-survey-blue-700 hover:bg-survey-blue-100/50'
                            }`}
                          >
                            {pad2(hr)}
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  {/* Minute Quick Chips + Exact Select */}
                  <div>
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <span className="text-[11px] font-medium text-graphite-600">Minute</span>
                      <select
                        aria-label="Exact minute"
                        value={activeTime.minute}
                        onChange={(e) => handleMinute(Number(e.target.value))}
                        className="rounded-control border border-line-300 bg-drafting-0 px-1.5 py-0.5 font-mono text-[11.5px] text-graphite-800"
                      >
                        {Array.from({ length: 60 }, (_, m) => (
                          <option key={m} value={m}>
                            :{pad2(m)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="grid grid-cols-4 gap-1">
                      {QUICK_MINUTES.map((m) => {
                        const active = selected !== null && activeTime.minute === m
                        return (
                          <button
                            key={m}
                            type="button"
                            onClick={() => handleMinute(m)}
                            className={`rounded-control border py-1 font-mono text-[12px] font-semibold transition-colors ${
                              active
                                ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0'
                                : 'border-line-200 bg-drafting-0 text-graphite-800 hover:border-survey-blue-700 hover:bg-survey-blue-100/50'
                            }`}
                          >
                            :{pad2(m)}
                          </button>
                        )
                      })}
                    </div>
                  </div>
                </div>

                {/* Footer Actions */}
                <div className="flex items-center justify-between gap-2 border-t border-line-200 pt-2">
                  <button
                    type="button"
                    onClick={() => {
                      onValueChange('')
                      onBlur?.()
                    }}
                    className="rounded-control px-2.5 py-1 text-[12px] font-semibold text-graphite-600 hover:bg-survey-50 hover:text-graphite-900"
                  >
                    Clear
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (!selected) {
                        commitParts(roundUpToNextQuarterHour(todayLocalParts()))
                      }
                      setOpen(false)
                      onBlur?.()
                    }}
                    className="rounded-control bg-survey-blue-700 px-3.5 py-1.5 text-[12px] font-semibold text-drafting-0 transition-colors hover:bg-survey-blue-800"
                  >
                    Done
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    )
  },
)
