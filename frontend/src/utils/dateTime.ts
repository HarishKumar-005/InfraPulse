import { APP_TIMEZONE, APP_TIMEZONE_LABEL } from '../config/timezoneConfig'

interface ZonedParts {
  year: number
  month: number
  day: number
  hour: number
  minute: number
  second: number
}

const DATETIME_INPUT_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/
const DATE_INPUT_RE = /^(\d{4})-(\d{2})-(\d{2})$/

function extractZonedParts(date: Date, timeZone: string): ZonedParts {
  const formatter = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  })
  const partMap: Record<string, string> = {}
  for (const part of formatter.formatToParts(date)) {
    if (part.type !== 'literal') {
      partMap[part.type] = part.value
    }
  }
  const year = Number(partMap.year)
  const month = Number(partMap.month)
  const day = Number(partMap.day)
  const hour = Number(partMap.hour) % 24
  const minute = Number(partMap.minute)
  const second = Number(partMap.second)
  return { year, month, day, hour, minute, second }
}

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

function resolveZoneAbbreviation(date: Date, timeZone: string): string {
  if (timeZone === 'Asia/Kolkata') {
    return 'IST'
  }
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    timeZoneName: 'short',
  }).formatToParts(date)
  const tzPart = parts.find((p) => p.type === 'timeZoneName')?.value
  return tzPart || APP_TIMEZONE_LABEL
}

function isValidCalendarDate(year: number, month: number, day: number): boolean {
  if (month < 1 || month > 12 || day < 1 || day > 31) {
    return false
  }
  const check = new Date(Date.UTC(year, month - 1, day))
  return (
    check.getUTCFullYear() === year &&
    check.getUTCMonth() === month - 1 &&
    check.getUTCDate() === day
  )
}

function zonedWallClockToUtcMs(
  partsInput: ZonedParts,
  timeZone: string,
  millis = 0,
): number | null {
  const { year, month, day, hour, minute, second } = partsInput
  if (!isValidCalendarDate(year, month, day)) {
    return null
  }
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59 || second < 0 || second > 59) {
    return null
  }

  const targetWallMs = Date.UTC(year, month - 1, day, hour, minute, second, 0)
  let candidateMs = targetWallMs
  for (let i = 0; i < 3; i += 1) {
    const observed = extractZonedParts(new Date(candidateMs), timeZone)
    const observedWallMs = Date.UTC(
      observed.year,
      observed.month - 1,
      observed.day,
      observed.hour,
      observed.minute,
      observed.second,
      0,
    )
    const diffMs = observedWallMs - targetWallMs
    if (diffMs === 0) {
      break
    }
    candidateMs -= diffMs
  }

  const finalCheck = extractZonedParts(new Date(candidateMs), timeZone)
  if (
    finalCheck.year !== year ||
    finalCheck.month !== month ||
    finalCheck.day !== day ||
    finalCheck.hour !== hour ||
    finalCheck.minute !== minute ||
    finalCheck.second !== second
  ) {
    return null
  }

  return candidateMs + millis
}

/** Format an ISO UTC timestamp into ``YYYY-MM-DD HH:mm:ss IST`` independent of browser TZ. */
export function formatAppDateTime(isoValue: string, timeZone: string = APP_TIMEZONE): string {
  const parsed = new Date(isoValue)
  if (Number.isNaN(parsed.getTime())) {
    return isoValue
  }
  const p = extractZonedParts(parsed, timeZone)
  const tzSuffix = resolveZoneAbbreviation(parsed, timeZone)
  return `${p.year}-${pad2(p.month)}-${pad2(p.day)} ${pad2(p.hour)}:${pad2(p.minute)}:${pad2(p.second)} ${tzSuffix}`
}

/** Format an ISO UTC timestamp into short ``YYYY-MM-DD HH:mm:ss UTC`` label when explicit UTC preview is needed. */
export function formatExplicitUtc(isoValue: string): string {
  const parsed = new Date(isoValue)
  if (Number.isNaN(parsed.getTime())) {
    return isoValue
  }
  return `${parsed.toISOString().slice(0, 19).replace('T', ' ')} UTC`
}

/** Format an ISO UTC timestamp into ``YYYY-MM-DDTHH:mm`` in ``Asia/Kolkata`` for ``datetime-local`` inputs. */
export function utcIsoToAppDateTimeInput(
  isoValue: string,
  timeZone: string = APP_TIMEZONE,
): string {
  const parsed = new Date(isoValue)
  if (Number.isNaN(parsed.getTime())) {
    return ''
  }
  const p = extractZonedParts(parsed, timeZone)
  return `${p.year}-${pad2(p.month)}-${pad2(p.day)}T${pad2(p.hour)}:${pad2(p.minute)}`
}

/** Parse a ``datetime-local`` string (``YYYY-MM-DDTHH:mm``) as ``Asia/Kolkata`` wall time and convert to UTC ISO. */
export function appDateTimeInputToUtcIso(
  localValue: string,
  timeZone: string = APP_TIMEZONE,
): string | null {
  const trimmed = localValue.trim()
  if (!trimmed) {
    return null
  }
  const match = DATETIME_INPUT_RE.exec(trimmed)
  if (!match) {
    return null
  }
  const utcMs = zonedWallClockToUtcMs(
    {
      year: Number(match[1]),
      month: Number(match[2]),
      day: Number(match[3]),
      hour: Number(match[4]),
      minute: Number(match[5]),
      second: match[6] ? Number(match[6]) : 0,
    },
    timeZone,
    0,
  )
  return utcMs === null ? null : new Date(utcMs).toISOString()
}

/** Convert a ``YYYY-MM-DD`` calendar date in ``Asia/Kolkata`` to its exact inclusive UTC day start/end ISO strings. */
export function appDateBoundaryToUtcIso(
  dateValue: string,
  boundary: 'start' | 'end',
  timeZone: string = APP_TIMEZONE,
): string | undefined {
  const trimmed = dateValue.trim()
  if (!trimmed) {
    return undefined
  }
  const match = DATE_INPUT_RE.exec(trimmed)
  if (!match) {
    return undefined
  }
  const utcMs = zonedWallClockToUtcMs(
    {
      year: Number(match[1]),
      month: Number(match[2]),
      day: Number(match[3]),
      hour: boundary === 'start' ? 0 : 23,
      minute: boundary === 'start' ? 0 : 59,
      second: boundary === 'start' ? 0 : 59,
    },
    timeZone,
    boundary === 'start' ? 0 : 999,
  )
  return utcMs === null ? undefined : new Date(utcMs).toISOString()
}
