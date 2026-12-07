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

const OSM_ATTRIBUTION = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
export interface BasemapEnvironment {
  VITE_MAP_PROVIDER?: string
  VITE_CARTO_BASEMAP_API_KEY?: string
  VITE_MAP_TILE_URL?: string
  VITE_MAP_ATTRIBUTION?: string
}

export function resolveBasemap(env: BasemapEnvironment) {
  // A browser key is visible to clients. Enforce restrictions in CARTO's dashboard,
  // not in a client-side hostname check. Never append it to a custom provider URL.
  if (env.VITE_MAP_PROVIDER === 'custom') {
    const url = env.VITE_MAP_TILE_URL?.trim() || ''
    const attribution = env.VITE_MAP_ATTRIBUTION?.trim() || ''
    return { url: attribution ? url : '', attribution, maxNativeZoom: 18 }
  }
  const key = env.VITE_CARTO_BASEMAP_API_KEY?.trim()
  return {
    url: key ? `https://basemaps.cartocdn.com/rastertiles/light_all/{z}/{x}/{y}{r}.png?key=${encodeURIComponent(key)}` : '',
    attribution: `${OSM_ATTRIBUTION}, © <a href="https://carto.com/attribution/">CARTO</a>`,
    // CARTO's raster integration uses native z18. Higher map zooms must
    // overzoom these tiles, not request missing z19/z20 imagery.
    maxNativeZoom: 18,
  }
}

export const BASEMAP = resolveBasemap({
  VITE_MAP_PROVIDER: import.meta.env.VITE_MAP_PROVIDER,
  VITE_CARTO_BASEMAP_API_KEY: import.meta.env.VITE_CARTO_BASEMAP_API_KEY,
  VITE_MAP_TILE_URL: import.meta.env.VITE_MAP_TILE_URL,
  VITE_MAP_ATTRIBUTION: import.meta.env.VITE_MAP_ATTRIBUTION,
})
export const MAP_TILE_URL = BASEMAP.url
export const MAP_ATTRIBUTION = BASEMAP.attribution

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
