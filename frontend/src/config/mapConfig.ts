function parseBoundedNumber(
  raw: string | undefined,
  fallback: number,
  min: number,
  max: number,
): number {
  if (raw === undefined || raw.trim() === '') {
    return fallback
  }
  const parsed = Number(raw)
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
    return fallback
  }
  return parsed
}

export const MAP_TILE_URL =
  (import.meta.env.VITE_MAP_TILE_URL || '').trim() ||
  'https://tile.openstreetmap.org/{z}/{x}/{y}.png'

export const MAP_ATTRIBUTION =
  (import.meta.env.VITE_MAP_ATTRIBUTION || '').trim() ||
  '© OpenStreetMap contributors'

export const DEFAULT_CHENNAI_LAT = 13.0827
export const DEFAULT_CHENNAI_LNG = 80.2707
export const DEFAULT_CHENNAI_ZOOM = 12
export const DEFAULT_MAP_LOCATION_LABEL = 'Chennai, Tamil Nadu, India'

export const MAP_DEFAULT_CENTER: readonly [number, number] = [
  parseBoundedNumber(import.meta.env.VITE_MAP_DEFAULT_LAT, DEFAULT_CHENNAI_LAT, -85, 85),
  parseBoundedNumber(import.meta.env.VITE_MAP_DEFAULT_LNG, DEFAULT_CHENNAI_LNG, -180, 180),
]

export const MAP_DEFAULT_ZOOM = Math.trunc(
  parseBoundedNumber(import.meta.env.VITE_MAP_DEFAULT_ZOOM, DEFAULT_CHENNAI_ZOOM, 1, 18),
)
