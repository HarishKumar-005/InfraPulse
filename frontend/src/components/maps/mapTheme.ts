/** Leaflet takes concrete colours, not CSS var() expressions. */
export function mapColor(token: string, fallback: string): string {
  if (typeof document === 'undefined' || typeof getComputedStyle === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(`--color-${token}`).trim() || fallback
}
