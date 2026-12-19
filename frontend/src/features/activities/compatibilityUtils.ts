import type {
  ActivityCompatibilityRuleRead,
  ActivityTypeRead,
} from '../../types/activity'

export function canonicalPairKey(idA: string, idB: string): string {
  const a = idA.toLowerCase()
  const b = idB.toLowerCase()
  return a <= b ? `${a}::${b}` : `${b}::${a}`
}

export interface CompatibilityPairSummary {
  totalPairs: number
  configured: number
  totalUnconfigured: number
  crossUnconfigured: number
  selfUnconfigured: number
}

export function computeCompatibilityPairSummary(
  activities: readonly ActivityTypeRead[],
  rules: readonly ActivityCompatibilityRuleRead[],
): CompatibilityPairSummary {
  const active = activities.filter((a) => a.is_active)
  const configuredKeys = new Set(
    rules.map((r) => canonicalPairKey(r.activity_a_id, r.activity_b_id)),
  )

  let totalPairs = 0
  let configured = 0
  let crossUnconfigured = 0
  let selfUnconfigured = 0

  for (let i = 0; i < active.length; i += 1) {
    for (let j = i; j < active.length; j += 1) {
      totalPairs += 1
      const key = canonicalPairKey(active[i].id, active[j].id)
      if (configuredKeys.has(key)) {
        configured += 1
      } else if (i === j) {
        selfUnconfigured += 1
      } else {
        crossUnconfigured += 1
      }
    }
  }

  return {
    totalPairs,
    configured,
    totalUnconfigured: crossUnconfigured + selfUnconfigured,
    crossUnconfigured,
    selfUnconfigured,
  }
}
