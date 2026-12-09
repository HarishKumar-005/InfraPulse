import type { PathOptions } from 'leaflet'
import type { WorkZoneStatus, ZoneConflictStatus } from '../../types/workZone'
import { mapColor } from './mapTheme'

export const ZONE_STATES: readonly WorkZoneStatus[] = ['DRAFT', 'ACTIVE', 'SUSPENDED', 'ARCHIVED']

/** Lifecycle never depends on reservation or package conditions. */
export function zoneStyle(status: WorkZoneStatus, selected = false): PathOptions {
  const styles: Record<
    WorkZoneStatus,
    { color: string; dashArray: string | undefined; fillOpacity: number; selectedFillOpacity: number }
  > = {
    DRAFT: {
      color: mapColor('graphite-700', '#52616A'),
      dashArray: '8 5',
      fillOpacity: 0.16,
      selectedFillOpacity: 0.28,
    },
    ACTIVE: {
      color: mapColor('survey-blue-700', '#245D78'),
      dashArray: undefined,
      fillOpacity: 0.22,
      selectedFillOpacity: 0.36,
    },
    SUSPENDED: {
      color: mapColor('fault-rust-700', '#994619'),
      dashArray: '6 3 1 3',
      fillOpacity: 0.18,
      selectedFillOpacity: 0.32,
    },
    ARCHIVED: {
      color: mapColor('graphite-500', '#5D6C74'),
      dashArray: '2 4',
      fillOpacity: 0.14,
      selectedFillOpacity: 0.26,
    },
  }
  const style = styles[status]
  return {
    color: style.color,
    dashArray: style.dashArray,
    fillColor: style.color,
    fillOpacity: selected ? style.selectedFillOpacity : style.fillOpacity,
    weight: selected ? 5 : status === 'ARCHIVED' ? 2 : 3,
    opacity: 1,
  }
}

export function selectionOutlineStyle(): PathOptions {
  return {
    color: mapColor('navigation', '#172F3D'),
    weight: 8,
    opacity: 0.9,
    fill: false,
    interactive: false,
  }
}

export function warningStyle(conflict: boolean): PathOptions {
  return {
    color: conflict
      ? mapColor('hazard-crimson-700', '#A12E40')
      : mapColor('graphite-700', '#52616A'),
    weight: 8,
    dashArray: conflict ? '2 4' : '6 3 1 3',
    opacity: 1,
    fillOpacity: 0.28,
    interactive: false,
  }
}

export function conflictStatusLabel(status: ZoneConflictStatus): string {
  switch (status) {
    case 'CONFLICT_DETECTED':
      return 'Conflicting Work Zone'
    case 'NO_DETECTED_CONFLICT':
      return 'No detected conflict'
    case 'NOT_ANALYSED':
    default:
      return 'Not analysed'
  }
}

export function zoneDescription(
  name: string,
  status: WorkZoneStatus,
  conflict: boolean,
  blocked: boolean,
  conflictStatus?: ZoneConflictStatus,
) {
  const analysisNote =
    !conflict && conflictStatus === 'NO_DETECTED_CONFLICT'
      ? 'No detected conflict'
      : !conflict && conflictStatus === 'NOT_ANALYSED'
        ? 'Not analysed'
        : null
  return [
    name,
    status,
    conflict && 'Conflicting Work Zone',
    blocked && 'Blocked package',
    analysisNote,
  ]
    .filter(Boolean)
    .join(' · ')
}
