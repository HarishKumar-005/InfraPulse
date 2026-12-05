export const DEFAULT_APP_TIMEZONE = 'Asia/Kolkata'

function resolveValidTimeZone(raw: string | undefined): string {
  const candidate = (raw ?? '').trim()
  if (!candidate) {
    return DEFAULT_APP_TIMEZONE
  }
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: candidate })
    return candidate
  } catch {
    return DEFAULT_APP_TIMEZONE
  }
}

export const APP_TIMEZONE = resolveValidTimeZone(import.meta.env.VITE_APP_TIMEZONE)

export const APP_TIMEZONE_LABEL = APP_TIMEZONE === 'Asia/Kolkata' ? 'IST' : APP_TIMEZONE
