import { TileLayer } from 'react-leaflet'
import { BASEMAP } from '../../config/mapConfig'

export function BasemapLayer({ onFailure }: { onFailure: () => void }) {
  return <TileLayer url={BASEMAP.url} attribution={BASEMAP.attribution}
    maxNativeZoom={BASEMAP.maxNativeZoom} maxZoom={22}
    updateWhenIdle updateWhenZooming={false} keepBuffer={1}
    referrerPolicy="strict-origin-when-cross-origin"
    eventHandlers={{ tileerror: onFailure }} />
}
