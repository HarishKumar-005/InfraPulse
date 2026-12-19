import { useEffect } from 'react'
import { useMap } from 'react-leaflet'
import type { Map as LeafletMap } from 'leaflet'
import { L } from './leafletGlobal'

export function MapFurniture({ onMapReady }: { onMapReady?: (map: LeafletMap) => void }) {
  const map = useMap()
  useEffect(() => {
    onMapReady?.(map)
    const scale = L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(map)
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      map.invalidateSize({ pan: false, debounceMoveend: true })
    })
    observer?.observe(map.getContainer())
    return () => { observer?.disconnect(); scale.remove() }
  }, [map, onMapReady])
  return null
}
