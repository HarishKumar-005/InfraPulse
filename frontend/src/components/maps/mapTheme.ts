const fallbacks = {
  'graphite-700': '#52616A',
  'survey-blue-700': '#245D78',
  'fault-rust-700': '#994619',
  'graphite-500': '#5D6C74',
  'navigation': '#172F3D',
  'hazard-crimson-700': '#A12E40',
  'map-comparison': '#0F766E',
  'map-nearby': '#90500C',
  'map-overlap': '#C2410C',
  'map-overlap-fill': '#EA580C',
  'warning-100': '#FFF4D6',
  'map-buffer': '#005D83',
  'advisory-indigo-700': '#56538A',
  'survey-blue-100': '#E7F0F5',
  'hazard-crimson-100': '#FBECEF',
  'fault-rust-100': '#FFF0E5',
  'warning-700': '#754900',
  'survey-50': '#EAEDEB',
  'drafting-0': '#FFFFFF',
}

/** Leaflet takes concrete colours, not CSS var() expressions. */
export function mapColor(token: keyof typeof fallbacks): string
export function mapColor(token: string, fallback: string): string
export function mapColor(token: string, fallback = fallbacks[token as keyof typeof fallbacks]): string {
  if (typeof document === 'undefined' || typeof getComputedStyle === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(`--color-${token}`).trim() || fallback
}
