import type { CircleMarkerOptions, PathOptions } from 'leaflet'
import type { GeofenceStatus } from '../../types/workPackage'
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

export function selectionOutlineStyle(status?: WorkZoneStatus): PathOptions {
  return {
    color: mapColor('navigation', '#172F3D'),
    weight: 8,
    dashArray: status === 'DRAFT' ? '8 5' : undefined,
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
  const readableStatus =
    status === 'DRAFT'
      ? 'Draft'
      : status === 'ACTIVE'
        ? 'Active'
        : status === 'SUSPENDED'
          ? 'Suspended'
          : 'Archived'
  return [
    name,
    readableStatus,
    conflict && 'Conflicting Work Zone',
    blocked && 'Blocked package',
    analysisNote,
  ]
    .filter(Boolean)
    .join(' · ')
}

export function comparisonZoneStyle(highlighted = false): PathOptions {
  return {
    color: '#0F766E',
    dashArray: highlighted ? undefined : '6 4',
    weight: highlighted ? 4 : 2.5,
    opacity: 1,
    fillColor: '#0F766E',
    fillOpacity: highlighted ? 0.16 : 0.06,
    interactive: false,
  }
}

export function nearbyZoneStyle(highlighted = false): PathOptions {
  return {
    color: '#0D9488',
    dashArray: highlighted ? undefined : '4 3',
    weight: highlighted ? 4.5 : 3,
    opacity: 1,
    fillColor: '#0D9488',
    fillOpacity: highlighted ? 0.2 : 0.08,
    interactive: false,
  }
}

export function sharedPolygonStyle(highlighted = false): PathOptions {
  return {
    color: '#C2410C',
    weight: highlighted ? 3 : 2,
    opacity: 1,
    fillColor: '#EA580C',
    fillOpacity: highlighted ? 0.45 : 0.32,
    interactive: false,
  }
}

export function sharedBoundaryStyle(highlighted = false): PathOptions {
  return {
    color: '#C2410C',
    weight: highlighted ? 6 : 4.5,
    dashArray: '8 4',
    opacity: 1,
    fill: false,
    interactive: false,
  }
}

export function touchPointMarkerStyle(highlighted = false): CircleMarkerOptions {
  return {
    radius: highlighted ? 8 : 6.5,
    color: '#C2410C',
    weight: 2.5,
    opacity: 1,
    fillColor: '#FDBA74',
    fillOpacity: 1,
    interactive: false,
  }
}

export function bufferOverlayStyle(): PathOptions {
  return {
    color: '#6D28D9',
    dashArray: '7 5',
    weight: 2.5,
    opacity: 0.95,
    fillColor: '#7C3AED',
    fillOpacity: 0.14,
    interactive: false,
  }
}

export function shortestDistanceLineStyle(highlighted = false): PathOptions {
  return {
    color: mapColor('advisory-indigo-700', '#56538A'),
    dashArray: '5 5',
    weight: highlighted ? 4 : 2.5,
    opacity: 1,
    fill: false,
    interactive: false,
  }
}

export interface GeofenceMapVisual {
  strokeColor: string
  fillColor: string
  symbol: string
  shortLabel: string
  badgeClasses: string
}

export function geofenceStatusVisual(status: GeofenceStatus | undefined): GeofenceMapVisual {
  switch (status) {
    case 'WITHIN_ZONE':
      return {
        strokeColor: mapColor('survey-blue-700', '#245D78'),
        fillColor: '#E8F1F5',
        symbol: '✓',
        shortLabel: 'Within zone',
        badgeClasses: 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
      }
    case 'OUTSIDE_ZONE':
      return {
        strokeColor: mapColor('hazard-crimson-700', '#A12E40'),
        fillColor: '#FBECEE',
        symbol: '✕',
        shortLabel: 'Outside zone',
        badgeClasses: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'BOUNDARY_UNCERTAIN':
      return {
        strokeColor: mapColor('fault-rust-700', '#994619'),
        fillColor: '#FDF0E8',
        symbol: '±',
        shortLabel: 'Boundary uncertain',
        badgeClasses: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
      }
    case 'LOW_ACCURACY':
      return {
        strokeColor: '#B45309',
        fillColor: '#FEF3C7',
        symbol: '◌',
        shortLabel: 'Low accuracy',
        badgeClasses: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
      }
    case 'INVALID_LOCATION':
      return {
        strokeColor: mapColor('hazard-crimson-700', '#A12E40'),
        fillColor: '#FBECEE',
        symbol: '!',
        shortLabel: 'Invalid location',
        badgeClasses: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'ZONE_UNAVAILABLE':
      return {
        strokeColor: '#7C2D12',
        fillColor: '#FFEDD5',
        symbol: '?',
        shortLabel: 'Zone unavailable',
        badgeClasses: 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700',
      }
    case 'CHECK_FAILED':
      return {
        strokeColor: mapColor('hazard-crimson-700', '#A12E40'),
        fillColor: '#FBECEE',
        symbol: '⚠',
        shortLabel: 'Check failed',
        badgeClasses: 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700',
      }
    case 'NOT_CHECKED':
    default:
      return {
        strokeColor: mapColor('graphite-700', '#52616A'),
        fillColor: '#EEF2F5',
        symbol: '—',
        shortLabel: 'Not checked',
        badgeClasses: 'border-line-300 bg-survey-50 text-graphite-700',
      }
  }
}

export function accuracyCircleStyle(
  status: GeofenceStatus | undefined,
  selected = false,
): PathOptions {
  const visual = geofenceStatusVisual(status)
  const isLowPrecision = status === 'LOW_ACCURACY'
  return {
    color: visual.strokeColor,
    fillColor: visual.strokeColor,
    weight: selected ? 2.5 : 1.5,
    dashArray: isLowPrecision ? '2 6' : '5 4',
    opacity: selected ? 0.95 : 0.72,
    fillOpacity: isLowPrecision ? (selected ? 0.09 : 0.04) : selected ? 0.16 : 0.08,
    interactive: false,
  }
}
