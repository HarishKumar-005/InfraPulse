import { describe, expect, it } from 'vitest'
import type { WorkZoneFeature, WorkZoneStatus, ZoneConflictStatus } from '../../types/workZone'
import {
  EMPTY_ZONE_FILTERS,
  UNAVAILABLE_GEO_LAYERS,
  countZonesByFilterOption,
  filterWorkZones,
  hasActiveZoneFilters,
  isZoneActive,
  resolveZoneConflictStatus,
} from './mapFilters'

function makeZone(
  id: string,
  status: WorkZoneStatus,
  conflictStatus?: ZoneConflictStatus,
): WorkZoneFeature {
  return {
    type: 'Feature',
    id,
    geometry: {
      type: 'MultiPolygon',
      coordinates: [[[[80.27, 13.08], [80.28, 13.08], [80.28, 13.09], [80.27, 13.08]]]],
    },
    properties: {
      id,
      project_id: 'project-1',
      name: `Zone ${id}`,
      status,
      suspension_reason: status === 'SUSPENDED' ? 'Safety barrier check' : null,
      ...(conflictStatus !== undefined ? { conflict_status: conflictStatus } : {}),
      created_by: 'user-1',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    },
  }
}

describe('mapFilters domain invariants', () => {
  const activeClear = makeZone('z1', 'ACTIVE', 'NO_DETECTED_CONFLICT')
  const activeConflict = makeZone('z2', 'ACTIVE', 'CONFLICT_DETECTED')
  const activeNotAnalysed = makeZone('z3', 'ACTIVE', 'NOT_ANALYSED')
  const draftUnset = makeZone('z4', 'DRAFT')
  const suspendedConflict = makeZone('z5', 'SUSPENDED', 'CONFLICT_DETECTED')
  const archivedClear = makeZone('z6', 'ARCHIVED', 'NO_DETECTED_CONFLICT')
  const allZones = [
    activeClear,
    activeConflict,
    activeNotAnalysed,
    draftUnset,
    suspendedConflict,
    archivedClear,
  ]

  it('uses canonical ACTIVE vs non-ACTIVE operational status definitions', () => {
    expect(isZoneActive(activeClear)).toBe(true)
    expect(isZoneActive(draftUnset)).toBe(false)
    expect(isZoneActive(suspendedConflict)).toBe(false)
    expect(isZoneActive(archivedClear)).toBe(false)
  })

  it('never classifies unanalysed or omitted conflict_status zones as conflict-free', () => {
    expect(resolveZoneConflictStatus(draftUnset)).toBe('NOT_ANALYSED')
    expect(resolveZoneConflictStatus(activeNotAnalysed)).toBe('NOT_ANALYSED')
    expect(resolveZoneConflictStatus(activeNotAnalysed, new Set(['z3']))).toBe('CONFLICT_DETECTED')
  })

  it('applies OR logic within a category and AND logic across operational and conflict categories', () => {
    expect(hasActiveZoneFilters(EMPTY_ZONE_FILTERS)).toBe(false)
    expect(filterWorkZones(allZones, EMPTY_ZONE_FILTERS)).toHaveLength(6)

    // Active Zones AND Conflict Detected => only z2
    const activeAndConflict = filterWorkZones(allZones, {
      operationalStatuses: ['ACTIVE'],
      conflictStatuses: ['CONFLICT_DETECTED'],
    })
    expect(activeAndConflict.map((z) => z.id)).toEqual(['z2'])

    // Active Zones AND (Conflict Detected OR Not Analysed) => z2, z3
    const activeAndConflictOrNotAnalysed = filterWorkZones(allZones, {
      operationalStatuses: ['ACTIVE'],
      conflictStatuses: ['CONFLICT_DETECTED', 'NOT_ANALYSED'],
    })
    expect(activeAndConflictOrNotAnalysed.map((z) => z.id)).toEqual(['z2', 'z3'])

    // Inactive Zones => DRAFT, SUSPENDED, ARCHIVED (z4, z5, z6)
    const inactiveOnly = filterWorkZones(allZones, {
      operationalStatuses: ['INACTIVE'],
      conflictStatuses: [],
    })
    expect(inactiveOnly.map((z) => z.id)).toEqual(['z4', 'z5', 'z6'])

    // (Active OR Inactive) AND No Detected Conflict => z1, z6
    const allOpsNoConflict = filterWorkZones(allZones, {
      operationalStatuses: ['ACTIVE', 'INACTIVE'],
      conflictStatuses: ['NO_DETECTED_CONFLICT'],
    })
    expect(allOpsNoConflict.map((z) => z.id)).toEqual(['z1', 'z6'])
  })

  it('computes exact filter counts and marks missing GIS datasets honestly as unavailable', () => {
    const counts = countZonesByFilterOption(allZones)
    expect(counts).toEqual({
      total: 6,
      active: 3,
      inactive: 3,
      conflictDetected: 2,
      noDetectedConflict: 2,
      notAnalysed: 2,
    })

    expect(UNAVAILABLE_GEO_LAYERS.map((l) => l.label)).toEqual([
      'Roads',
      'Utilities',
      'Infrastructure Assets',
      'Restricted Areas',
    ])
  })
})
