import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

// Expose Leaflet globally before importing plugins (e.g. @geoman-io/leaflet-geoman-free)
// that expect window.L / globalThis.L during ESM module initialization.
;(globalThis as typeof globalThis & { L?: typeof L }).L = L

export { L }
