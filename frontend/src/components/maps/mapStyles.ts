import type { PathOptions } from 'leaflet'
import type { WorkZoneStatus } from '../../types/workZone'
import { mapColor } from './mapTheme'

export const ZONE_STATES: readonly WorkZoneStatus[] = ['DRAFT', 'ACTIVE', 'SUSPENDED', 'ARCHIVED']

/** Lifecycle never depends on reservation or package conditions. */
export function zoneStyle(status: WorkZoneStatus, selected = false): PathOptions {
  const styles = {
    DRAFT: { color: mapColor('graphite-700', '#52616A'), dashArray: '8 5', fillOpacity: 0.1 },
    ACTIVE: { color: mapColor('survey-blue-700', '#245D78'), dashArray: undefined, fillOpacity: 0.14 },
    SUSPENDED: { color: mapColor('fault-rust-700', '#994619'), dashArray: '6 3 1 3', fillOpacity: 0.12 },
    ARCHIVED: { color: mapColor('graphite-500', '#5D6C74'), dashArray: '2 4', fillOpacity: 0.04 },
  }
  const style = styles[status]
  return { ...style, fillColor: style.color, weight: selected ? 5 : status === 'ARCHIVED' ? 2 : 3, opacity: 1 }
}

export function warningStyle(conflict: boolean): PathOptions {
  return {
    color: conflict ? mapColor('hazard-crimson-700', '#A12E40') : mapColor('graphite-700', '#52616A'),
    weight: 8, dashArray: conflict ? '2 4' : '6 3 1 3', opacity: 1,
    fillOpacity: 0.28, interactive: false,
  }
}

export function zoneDescription(name: string, status: WorkZoneStatus, conflict: boolean, blocked: boolean) {
  return [name, status, conflict && 'Conflicting Work Zone', blocked && 'Blocked package'].filter(Boolean).join(' · ')
}
