import type { WorkZoneFeature, ZoneConflictStatus } from '../../types/workZone'

export type OperationalStatusFilter = 'ACTIVE' | 'INACTIVE'

export type ConflictStatusFilter = ZoneConflictStatus

export interface ZoneFilterState {
  operationalStatuses: OperationalStatusFilter[]
  conflictStatuses: ConflictStatusFilter[]
}

export const EMPTY_ZONE_FILTERS: ZoneFilterState = {
  operationalStatuses: [],
  conflictStatuses: [],
}

export type MapLayerId = 'workZones' | 'conflictOverlays' | 'blockedOverlays' | 'basemap'

export type LayerVisibilityState = Record<MapLayerId, boolean>

export const DEFAULT_LAYER_VISIBILITY: LayerVisibilityState = {
  workZones: true,
  conflictOverlays: true,
  blockedOverlays: true,
  basemap: true,
}

export interface UnavailableGeoLayerInfo {
  id: 'roads' | 'utilities' | 'infrastructureAssets' | 'restrictedAreas'
  label: string
  reason: string
}

export const UNAVAILABLE_GEO_LAYERS: readonly UnavailableGeoLayerInfo[] = [
  {
    id: 'roads',
    label: 'Roads',
    reason: 'No road vector dataset in backend schema (street context via CARTO basemap only).',
  },
  {
    id: 'utilities',
    label: 'Utilities',
    reason: 'No utility network spatial dataset in backend schema.',
  },
  {
    id: 'infrastructureAssets',
    label: 'Infrastructure Assets',
    reason: 'No infrastructure asset spatial dataset in backend schema.',
  },
  {
    id: 'restrictedAreas',
    label: 'Restricted Areas',
    reason: 'No restricted area polygon dataset in backend schema.',
  },
]

/** Canonical operational status check: only ACTIVE work zones are active. */
export function isZoneActive(zone: WorkZoneFeature): boolean {
  return zone.properties.status === 'ACTIVE'
}

/**
 * Resolve authoritative conflict status without ever classifying an unanalysed zone as conflict-free.
 * Live preview/submission conflict IDs take precedence over persisted read status when active.
 */
export function resolveZoneConflictStatus(
  zone: WorkZoneFeature,
  extraConflictZoneIds?: ReadonlySet<string>,
): ZoneConflictStatus {
  if (extraConflictZoneIds?.has(zone.id)) {
    return 'CONFLICT_DETECTED'
  }
  return zone.properties.conflict_status ?? 'NOT_ANALYSED'
}

/**
 * Filter work zones using OR logic within each category and AND logic across categories.
 * Empty category selections impose no constraint on that category.
 */
export function filterWorkZones(
  zones: readonly WorkZoneFeature[],
  filters: ZoneFilterState,
  extraConflictZoneIds?: ReadonlySet<string>,
): WorkZoneFeature[] {
  const hasOperational = filters.operationalStatuses.length > 0
  const hasConflict = filters.conflictStatuses.length > 0
  if (!hasOperational && !hasConflict) {
    return [...zones]
  }

  return zones.filter((zone) => {
    if (hasOperational) {
      const operationalCategory: OperationalStatusFilter = isZoneActive(zone)
        ? 'ACTIVE'
        : 'INACTIVE'
      if (!filters.operationalStatuses.includes(operationalCategory)) {
        return false
      }
    }
    if (hasConflict) {
      const conflictStatus = resolveZoneConflictStatus(zone, extraConflictZoneIds)
      if (!filters.conflictStatuses.includes(conflictStatus)) {
        return false
      }
    }
    return true
  })
}

export interface ZoneFilterCounts {
  total: number
  active: number
  inactive: number
  conflictDetected: number
  noDetectedConflict: number
  notAnalysed: number
}

export function countZonesByFilterOption(
  zones: readonly WorkZoneFeature[],
  extraConflictZoneIds?: ReadonlySet<string>,
): ZoneFilterCounts {
  let active = 0
  let inactive = 0
  let conflictDetected = 0
  let noDetectedConflict = 0
  let notAnalysed = 0

  for (const zone of zones) {
    if (isZoneActive(zone)) {
      active += 1
    } else {
      inactive += 1
    }
    const status = resolveZoneConflictStatus(zone, extraConflictZoneIds)
    if (status === 'CONFLICT_DETECTED') {
      conflictDetected += 1
    } else if (status === 'NO_DETECTED_CONFLICT') {
      noDetectedConflict += 1
    } else {
      notAnalysed += 1
    }
  }

  return {
    total: zones.length,
    active,
    inactive,
    conflictDetected,
    noDetectedConflict,
    notAnalysed,
  }
}

export function hasActiveZoneFilters(filters: ZoneFilterState): boolean {
  return filters.operationalStatuses.length > 0 || filters.conflictStatuses.length > 0
}
