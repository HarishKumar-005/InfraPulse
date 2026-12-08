import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  Select,
  Table,
  Textarea,
} from '../../components/ui/Primitives'
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import type {
  ActivityCompatibilityRuleRead,
  ActivityTypeRead,
  CompatibilityRuleValue,
} from '../../types/activity'
import { formatAppDateTime } from '../../utils/dateTime'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

type PairFilter = 'ALL' | 'UNCONFIGURED' | 'INCOMPATIBLE' | 'COMPATIBLE'

type RuleModalMode =
  | { kind: 'create'; presetAId?: string; presetBId?: string }
  | { kind: 'edit'; existingRule: ActivityCompatibilityRuleRead }

interface SymmetricPairRow {
  key: string
  activityAId: string
  activityACode: string
  activityAName: string
  activityAActive: boolean
  activityBId: string
  activityBCode: string
  activityBName: string
  activityBActive: boolean
  isSelfPair: boolean
  configuredRule: ActivityCompatibilityRuleRead | null
}

function canonicalPairKey(idA: string, idB: string): string {
  const a = idA.toLowerCase()
  const b = idB.toLowerCase()
  return a <= b ? `${a}::${b}` : `${b}::${a}`
}

function syncDialogOpen(dialog: HTMLDialogElement | null, isOpen: boolean) {
  if (!dialog) {
    return
  }
  if (isOpen) {
    if (!dialog.open) {
      if (typeof dialog.showModal === 'function') {
        dialog.showModal()
      } else {
        dialog.setAttribute('open', '')
      }
    }
  } else if (dialog.open) {
    if (typeof dialog.close === 'function') {
      dialog.close('')
    } else {
      dialog.removeAttribute('open')
    }
  }
}

export function ActivityCompatibilityPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()

  const [pairFilter, setPairFilter] = useState<PairFilter>('ALL')
  const [actionStatus, setActionStatus] = useState<string | null>(null)
  const [actionWarning, setActionWarning] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Modal state for Create / Edit
  const [modalMode, setModalMode] = useState<RuleModalMode | null>(null)
  const [formActivityAId, setFormActivityAId] = useState('')
  const [formActivityBId, setFormActivityBId] = useState('')
  const [formRule, setFormRule] = useState<CompatibilityRuleValue>('INCOMPATIBLE')
  const [formReason, setFormReason] = useState('')
  const [modalError, setModalError] = useState<string | null>(null)
  const ruleDialogRef = useRef<HTMLDialogElement>(null)

  // Confirmation modal state for Revert / Delete
  const [pendingRevert, setPendingRevert] =
    useState<ActivityCompatibilityRuleRead | null>(null)
  const revertDialogRef = useRef<HTMLDialogElement>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId, true],
    queryFn: () => activityApi.listActivities(projectId, { includeInactive: true }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const rulesQuery = useQuery({
    queryKey: ['activity-compatibility', projectId],
    queryFn: () => activityApi.listCompatibilityRules(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  useEffect(() => {
    syncDialogOpen(ruleDialogRef.current, modalMode !== null)
  }, [modalMode])

  useEffect(() => {
    syncDialogOpen(revertDialogRef.current, pendingRevert !== null)
  }, [pendingRevert])

  const allActivities = useMemo(
    () => activitiesQuery.data?.items ?? [],
    [activitiesQuery.data?.items],
  )
  const activeActivities = useMemo(
    () => allActivities.filter((a) => a.is_active),
    [allActivities],
  )
  const activityById = useMemo(
    () => new Map<string, ActivityTypeRead>(allActivities.map((a) => [a.id, a])),
    [allActivities],
  )

  const configuredRules = useMemo(
    () => rulesQuery.data?.items ?? [],
    [rulesQuery.data?.items],
  )
  const configuredByKey = useMemo(() => {
    const map = new Map<string, ActivityCompatibilityRuleRead>()
    for (const r of configuredRules) {
      map.set(canonicalPairKey(r.activity_a_id, r.activity_b_id), r)
    }
    return map
  }, [configuredRules])

  const symmetricPairs = useMemo(() => {
    const rows: SymmetricPairRow[] = []
    const seenKeys = new Set<string>()
    const sortedActive = [...activeActivities].sort((a, b) =>
      a.code.localeCompare(b.code),
    )

    for (let i = 0; i < sortedActive.length; i += 1) {
      for (let j = i; j < sortedActive.length; j += 1) {
        const a = sortedActive[i]
        const b = sortedActive[j]
        const key = canonicalPairKey(a.id, b.id)
        seenKeys.add(key)
        rows.push({
          key,
          activityAId: a.id,
          activityACode: a.code,
          activityAName: a.name,
          activityAActive: a.is_active,
          activityBId: b.id,
          activityBCode: b.code,
          activityBName: b.name,
          activityBActive: b.is_active,
          isSelfPair: a.id === b.id,
          configuredRule: configuredByKey.get(key) ?? null,
        })
      }
    }

    // Surface any legacy/inactive-activity configured rules so admins can still view/revert them.
    for (const rule of configuredRules) {
      const key = canonicalPairKey(rule.activity_a_id, rule.activity_b_id)
      if (!seenKeys.has(key)) {
        seenKeys.add(key)
        const actA = activityById.get(rule.activity_a_id)
        const actB = activityById.get(rule.activity_b_id)
        rows.push({
          key,
          activityAId: rule.activity_a_id,
          activityACode: rule.activity_a_code,
          activityAName: rule.activity_a_name,
          activityAActive: actA?.is_active ?? false,
          activityBId: rule.activity_b_id,
          activityBCode: rule.activity_b_code,
          activityBName: rule.activity_b_name,
          activityBActive: actB?.is_active ?? false,
          isSelfPair: rule.activity_a_id === rule.activity_b_id,
          configuredRule: rule,
        })
      }
    }

    return rows
  }, [activeActivities, activityById, configuredByKey, configuredRules])

  const filteredPairs = useMemo(() => {
    if (pairFilter === 'ALL') {
      return symmetricPairs
    }
    if (pairFilter === 'UNCONFIGURED') {
      return symmetricPairs.filter((r) => r.configuredRule === null)
    }
    if (pairFilter === 'INCOMPATIBLE') {
      return symmetricPairs.filter(
        (r) => r.configuredRule?.rule === 'INCOMPATIBLE',
      )
    }
    return symmetricPairs.filter((r) => r.configuredRule?.rule === 'COMPATIBLE')
  }, [pairFilter, symmetricPairs])

  const counts = useMemo(() => {
    let compatible = 0
    let incompatible = 0
    let unconfigured = 0
    for (const p of symmetricPairs) {
      if (!p.configuredRule) {
        unconfigured += 1
      } else if (p.configuredRule.rule === 'COMPATIBLE') {
        compatible += 1
      } else {
        incompatible += 1
      }
    }
    return {
      total: symmetricPairs.length,
      compatible,
      incompatible,
      unconfigured,
    }
  }, [symmetricPairs])

  const impactTargetAId = modalMode
    ? modalMode.kind === 'edit'
      ? modalMode.existingRule.activity_a_id
      : formActivityAId
    : (pendingRevert?.activity_a_id ?? '')
  const impactTargetBId = modalMode
    ? modalMode.kind === 'edit'
      ? modalMode.existingRule.activity_b_id
      : formActivityBId
    : (pendingRevert?.activity_b_id ?? '')

  const impactQuery = useQuery({
    queryKey: [
      'activity-compatibility-impact',
      projectId,
      impactTargetAId,
      impactTargetBId,
    ],
    queryFn: () =>
      activityApi.getCompatibilityImpact(
        projectId,
        impactTargetAId,
        impactTargetBId,
      ),
    enabled:
      isValidProjectUuid &&
      Boolean(modalMode || pendingRevert) &&
      Boolean(impactTargetAId) &&
      Boolean(impactTargetBId),
  })

  const invalidateRules = async () => {
    await Promise.all([
      queryClient.invalidateQueries({
        queryKey: ['activity-compatibility', projectId],
      }),
      queryClient.invalidateQueries({
        queryKey: ['activity-compatibility-impact', projectId],
      }),
      queryClient.invalidateQueries({ queryKey: ['audit-events', projectId] }),
    ])
  }

  const upsertMutation = useMutation({
    mutationFn: ({
      activityAId,
      activityBId,
      rule,
      reason,
    }: {
      activityAId: string
      activityBId: string
      rule: CompatibilityRuleValue
      reason: string | null
    }) =>
      activityApi.upsertCompatibilityRule(projectId, activityAId, activityBId, {
        rule,
        reason,
      }),
    onSuccess: async (res) => {
      setModalMode(null)
      setModalError(null)
      setActionError(null)
      const pairLabel = `${res.activity_a_code} ↔ ${res.activity_b_code}`
      if (res.mutation_status === 'CREATED') {
        setActionStatus(`Configured symmetric rule ${pairLabel}: ${res.rule}.`)
      } else if (res.mutation_status === 'UPDATED') {
        setActionStatus(`Updated symmetric rule ${pairLabel} to ${res.rule}.`)
      } else {
        setActionStatus(`No changes applied to ${pairLabel} (${res.rule}).`)
      }
      setActionWarning(res.warning_message ?? null)
      await invalidateRules()
    },
    onError: (err: unknown) => {
      setActionStatus(null)
      setModalError(
        err instanceof ApiError
          ? err.message
          : 'Unable to save activity compatibility rule.',
      )
    },
  })

  const deleteMutation = useMutation({
    mutationFn: ({
      activityAId,
      activityBId,
    }: {
      activityAId: string
      activityBId: string
    }) =>
      activityApi.deleteCompatibilityRule(projectId, activityAId, activityBId),
    onSuccess: async (res) => {
      setPendingRevert(null)
      setActionError(null)
      setActionStatus(
        `Reverted ${res.activity_a_code} ↔ ${res.activity_b_code} to unconfigured fail-closed default.`,
      )
      setActionWarning(res.warning_message ?? null)
      await invalidateRules()
    },
    onError: (err: unknown) => {
      setPendingRevert(null)
      setActionStatus(null)
      setActionError(
        err instanceof ApiError
          ? err.message
          : 'Unable to revert activity compatibility rule.',
      )
    },
  })

  const createModeDuplicateRule = useMemo(() => {
    if (modalMode?.kind !== 'create' || !formActivityAId || !formActivityBId) {
      return null
    }
    return configuredByKey.get(canonicalPairKey(formActivityAId, formActivityBId)) ?? null
  }, [configuredByKey, formActivityAId, formActivityBId, modalMode])

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="compat-invalid-heading" className="p-4 lg:p-6">
        <Card className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1
            id="compat-invalid-heading"
            className="text-[20px] font-semibold text-graphite-900"
          >
            Valid Project UUID Required
          </h1>
          <Link
            to="/projects"
            className="mt-4 inline-flex min-h-11 items-center rounded-control border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  const openCreateModal = (presetAId?: string, presetBId?: string) => {
    setModalError(null)
    const fallbackA = presetAId ?? activeActivities[0]?.id ?? ''
    const fallbackB = presetBId ?? activeActivities[1]?.id ?? fallbackA
    setFormActivityAId(fallbackA)
    setFormActivityBId(fallbackB)
    setFormRule('INCOMPATIBLE')
    setFormReason('')
    setModalMode({ kind: 'create', presetAId, presetBId })
  }

  const openEditModal = (ruleRow: ActivityCompatibilityRuleRead) => {
    setModalError(null)
    setFormActivityAId(ruleRow.activity_a_id)
    setFormActivityBId(ruleRow.activity_b_id)
    setFormRule(ruleRow.rule)
    setFormReason(ruleRow.reason ?? '')
    setModalMode({ kind: 'edit', existingRule: ruleRow })
  }

  const handleModalSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!modalMode) {
      return
    }
    setModalError(null)

    if (!formActivityAId || !formActivityBId) {
      setModalError('Select both Activity A and Activity B.')
      return
    }
    if (modalMode.kind === 'create' && createModeDuplicateRule !== null) {
      setModalError(
        `A rule already exists for symmetric pair ${createModeDuplicateRule.activity_a_code} ↔ ${createModeDuplicateRule.activity_b_code}. Switch to Edit Rule to modify it.`,
      )
      return
    }

    const aId =
      modalMode.kind === 'edit'
        ? modalMode.existingRule.activity_a_id
        : formActivityAId
    const bId =
      modalMode.kind === 'edit'
        ? modalMode.existingRule.activity_b_id
        : formActivityBId

    upsertMutation.mutate({
      activityAId: aId,
      activityBId: bId,
      rule: formRule,
      reason: formReason.trim() || null,
    })
  }

  const project = projectQuery.data
  const isProjectAdmin = project?.my_role_code === 'PROJECT_ADMINISTRATOR'
  const isProjectActive = project?.status === 'ACTIVE'
  const canMutate = Boolean(isProjectAdmin && isProjectActive)

  return (
    <section
      aria-labelledby="compatibility-page-heading"
      className="flex flex-col gap-5 p-4 lg:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-[13px] text-graphite-700">
            <Link
              to={`/projects/${projectId}`}
              className="font-semibold text-survey-blue-700 hover:underline"
            >
              ← Back to project
            </Link>
            <span>/</span>
            <Link
              to={`/projects/${projectId}/coordination`}
              className="font-semibold text-survey-blue-700 hover:underline"
            >
              Coordination &amp; Conflicts
            </Link>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2.5">
            <h1
              id="compatibility-page-heading"
              className="text-[22px] font-semibold tracking-tight text-graphite-900"
            >
              Activity Compatibility Rules
            </h1>
            {project && (
              <Badge
                className={[
                  'whitespace-nowrap rounded-badge border px-2 py-0.5 tabular-nums-mono text-[12px] font-semibold',
                  project.status === 'ACTIVE'
                    ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                    : 'border-line-300 bg-survey-50 text-graphite-700',
                ].join(' ')}
              >
                {project.status}
              </Badge>
            )}
          </div>
          <p className="mt-1 max-w-3xl text-[14px] text-graphite-700">
            {project
              ? `${project.name} — Configure symmetric activity pair compatibility used by the 3D spatial × time × activity reservation conflict engine.`
              : 'Configure symmetric activity pair rules for project reservation checks.'}
          </p>
        </div>

        {canMutate && activeActivities.length > 0 && (
          <Button
            type="button"
            variant="primary"
            onClick={() => openCreateModal()}
            className="min-h-11 rounded-control bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 hover:opacity-95"
          >
            Add compatibility rule
          </Button>
        )}
      </div>

      {project && !isProjectAdmin && (
        <Alert
          role="note"
          className="rounded-control border border-line-300 bg-survey-50 p-3 text-[13px] text-graphite-800"
        >
          Read-only view for role{' '}
          <span className="tabular-nums-mono font-semibold">
            {project.my_role_code}
          </span>
          . Only Project Administrators can create, edit, or revert activity
          compatibility rules.
        </Alert>
      )}

      {project && project.status === 'ARCHIVED' && (
        <Alert
          role="note"
          className="rounded-control border border-signal-amber-700 bg-signal-amber-100 p-3 text-[13px] text-graphite-900"
        >
          This project is archived. Activity compatibility rules are read-only.
        </Alert>
      )}

      {actionStatus && (
        <Alert
          role="status"
          className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-3 text-[13px] font-medium text-survey-blue-700"
        >
          {actionStatus}
        </Alert>
      )}

      {actionWarning && (
        <Alert
          role="status"
          className="rounded-control border border-signal-amber-700 bg-signal-amber-100 p-3 text-[13px] text-graphite-900"
        >
          <p className="font-semibold">Existing Reservation Overlap Notice</p>
          <p className="mt-0.5">{actionWarning}</p>
        </Alert>
      )}

      {actionError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] font-medium text-hazard-crimson-700"
        >
          {actionError}
        </Alert>
      )}

      {/* Domain Policy & Symmetry Explanation Card */}
      <Card className="atlas-panel rounded-record border border-line-300 bg-survey-50 p-4">
        <h2 className="text-[15px] font-semibold text-graphite-900">
          Symmetric Rule Policy &amp; Fail-Closed Reservation Semantics
        </h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-[13px] text-graphite-800">
          <li>
            <strong>Symmetric relationships:</strong> Each rule applies identically
            in both directions (<span className="tabular-nums-mono">A ↔ B</span>{' '}
            equals <span className="tabular-nums-mono">B ↔ A</span>); duplicate
            reverse-pair entries are prevented by canonical UUID ordering.
          </li>
          <li>
            <strong>Default inherited behavior (Fail-Closed):</strong> Any pair
            without an explicit project rule evaluates as{' '}
            <span className="tabular-nums-mono font-semibold">
              ACTIVITY_RULE_UNCONFIGURED
            </span>{' '}
            and blocks new spatially intersecting + time-overlapping
            reservations.
          </li>
          <li>
            <strong>3D conflict condition:</strong> A conflict occurs only when
            spatial footprints intersect, half-open UTC time intervals overlap,
            and the activity pair is <span className="font-semibold">INCOMPATIBLE</span>{' '}
            (or unconfigured).
          </li>
          <li>
            <strong>Existing reservations preserved:</strong> Changing or
            reverting a rule does not cancel or alter existing confirmed
            reservations or work packages; overlapping pairs trigger an explicit
            impact warning for manual review.
          </li>
        </ul>
      </Card>

      {/* Filter & Summary Bar */}
      <Card className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="whitespace-nowrap rounded-badge border border-line-300 bg-survey-50 px-2.5 py-1 tabular-nums-mono text-[12px] font-semibold text-graphite-800">
              {counts.total} total symmetric pairs
            </Badge>
            <Badge className="whitespace-nowrap rounded-badge border border-survey-blue-700 bg-survey-blue-100 px-2.5 py-1 tabular-nums-mono text-[12px] font-semibold text-survey-blue-700">
              {counts.compatible} COMPATIBLE
            </Badge>
            <Badge className="whitespace-nowrap rounded-badge border border-hazard-crimson-700 bg-hazard-crimson-100 px-2.5 py-1 tabular-nums-mono text-[12px] font-semibold text-hazard-crimson-700">
              {counts.incompatible} INCOMPATIBLE
            </Badge>
            <Badge className="whitespace-nowrap rounded-badge border border-signal-amber-700 bg-signal-amber-100 px-2.5 py-1 tabular-nums-mono text-[12px] font-semibold text-signal-amber-700">
              {counts.unconfigured} UNCONFIGURED
            </Badge>
          </div>

          <div className="min-w-[220px]">
            <label
              htmlFor="compat-filter-select"
              className="mr-2 text-[13px] font-semibold text-graphite-900"
            >
              Filter pairs
            </label>
            <Select
              id="compat-filter-select"
              value={pairFilter}
              onChange={(e) => setPairFilter(e.target.value as PairFilter)}
              className="mt-1 min-h-11 rounded-control border border-line-300 bg-drafting-0 px-3 text-[13px] text-graphite-900"
            >
              <option value="ALL">All symmetric pairs ({counts.total})</option>
              <option value="UNCONFIGURED">
                Unconfigured / Fail-Closed ({counts.unconfigured})
              </option>
              <option value="INCOMPATIBLE">
                Incompatible ({counts.incompatible})
              </option>
              <option value="COMPATIBLE">
                Compatible ({counts.compatible})
              </option>
            </Select>
          </div>
        </div>
      </Card>

      {(activitiesQuery.isPending || rulesQuery.isPending) && (
        <Alert
          role="status"
          className="rounded-control border border-line-300 bg-drafting-0 p-4 text-[14px] text-graphite-700"
        >
          Loading project activities and compatibility matrix…
        </Alert>
      )}

      {(activitiesQuery.isError || rulesQuery.isError) && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
        >
          {activitiesQuery.error instanceof ApiError
            ? activitiesQuery.error.message
            : rulesQuery.error instanceof ApiError
              ? rulesQuery.error.message
              : 'Unable to load activity compatibility rules.'}
        </Alert>
      )}

      {activitiesQuery.isSuccess && rulesQuery.isSuccess && (
        <Card className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4">
          <div className="border-b border-line-200 pb-3">
            <h2
              id="compat-table-heading"
              className="text-[16px] font-semibold text-graphite-900"
            >
              Effective Symmetric Activity Pair Matrix
            </h2>
            <p className="mt-0.5 text-[13px] text-graphite-700">
              Every unordered pair (including same-activity concurrency) is
              listed once symmetrically.
            </p>
          </div>

          {filteredPairs.length === 0 ? (
            <p className="mt-3 text-[13px] text-graphite-600">
              No activity pairs match the selected filter.
            </p>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="compat-table-heading"
              className="mt-3 overflow-x-auto"
            >
              <Table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-line-300 bg-survey-50 text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                    <th scope="col" className="px-3 py-2">
                      Symmetric Pair (A ↔ B)
                    </th>
                    <th scope="col" className="px-3 py-2">
                      Effective Rule
                    </th>
                    <th scope="col" className="px-3 py-2">
                      Source &amp; Rationale
                    </th>
                    <th scope="col" className="px-3 py-2">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPairs.map((pair) => {
                    const rule = pair.configuredRule
                    const bothActive = pair.activityAActive && pair.activityBActive
                    return (
                      <tr
                        key={pair.key}
                        className="border-b border-line-200 align-top last:border-b-0"
                      >
                        <td className="px-3 py-2.5">
                          <div className="font-semibold text-graphite-900">
                            {pair.activityAName} ↔ {pair.activityBName}
                          </div>
                          <div className="tabular-nums-mono text-[12px] text-graphite-600">
                            {pair.activityACode} ↔ {pair.activityBCode}
                            {pair.isSelfPair ? ' · Same-activity pair' : ''}
                            {!bothActive ? ' · Contains inactive activity' : ''}
                          </div>
                        </td>
                        <td className="px-3 py-2.5">
                          {rule === null ? (
                            <Badge className="inline-block whitespace-nowrap rounded-badge border border-signal-amber-700 bg-signal-amber-100 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-signal-amber-700">
                              UNCONFIGURED (FAIL CLOSED)
                            </Badge>
                          ) : rule.rule === 'INCOMPATIBLE' ? (
                            <Badge className="inline-block whitespace-nowrap rounded-badge border border-hazard-crimson-700 bg-hazard-crimson-100 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-hazard-crimson-700">
                              INCOMPATIBLE
                            </Badge>
                          ) : (
                            <Badge className="inline-block whitespace-nowrap rounded-badge border border-survey-blue-700 bg-survey-blue-100 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-survey-blue-700">
                              COMPATIBLE
                            </Badge>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-[12px] text-graphite-700">
                          {rule === null ? (
                            <div>
                              <Badge className="inline-block whitespace-nowrap rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
                                INHERITED DEFAULT
                              </Badge>
                              <p className="mt-1">
                                No project rule set; simultaneous spatial &amp;
                                time overlap blocks new reservations until
                                configured.
                              </p>
                            </div>
                          ) : (
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <Badge className="inline-block whitespace-nowrap rounded-badge border border-survey-blue-700 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-survey-blue-700">
                                  PROJECT RULE
                                </Badge>
                                <span className="tabular-nums-mono text-graphite-500">
                                  Updated {formatAppDateTime(rule.updated_at)}
                                </span>
                              </div>
                              {rule.reason ? (
                                <p className="mt-1 text-graphite-900">
                                  {rule.reason}
                                </p>
                              ) : (
                                <p className="mt-1 text-graphite-500">
                                  No rationale note provided.
                                </p>
                              )}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          {canMutate ? (
                            rule === null ? (
                              bothActive ? (
                                <Button
                                  type="button"
                                  variant="outline"
                                  onClick={() =>
                                    openCreateModal(
                                      pair.activityAId,
                                      pair.activityBId,
                                    )
                                  }
                                  className="min-h-10 whitespace-nowrap rounded-control border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50"
                                >
                                  Configure rule
                                </Button>
                              ) : (
                                <span className="text-[12px] text-graphite-500">
                                  Inactive activity
                                </span>
                              )
                            ) : (
                              <div className="flex flex-wrap gap-2">
                                {bothActive && (
                                  <Button
                                    type="button"
                                    variant="outline"
                                    onClick={() => openEditModal(rule)}
                                    className="min-h-10 whitespace-nowrap rounded-control border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50"
                                  >
                                    Edit rule
                                  </Button>
                                )}
                                <Button
                                  type="button"
                                  variant="danger-outline"
                                  onClick={() => setPendingRevert(rule)}
                                  disabled={deleteMutation.isPending}
                                  className="min-h-10 whitespace-nowrap rounded-control border border-hazard-crimson-700 bg-drafting-0 px-3 text-[12px] font-semibold text-hazard-crimson-700 hover:bg-hazard-crimson-100"
                                >
                                  Revert to default
                                </Button>
                              </div>
                            )
                          ) : (
                            <span className="text-[12px] text-graphite-500">
                              Read-only
                            </span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </Table>
            </div>
          )}
        </Card>
      )}

      {/* Create / Edit Rule Dialog */}
      <Dialog
        ref={ruleDialogRef}
        aria-labelledby="compat-rule-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          if (!upsertMutation.isPending) {
            setModalMode(null)
          }
        }}
        className="w-full max-w-xl rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900 shadow-lg backdrop:bg-graphite-900/40"
      >
        {modalMode && (
          <form onSubmit={handleModalSubmit} className="flex flex-col gap-4" noValidate>
            <div>
              <h2
                id="compat-rule-dialog-title"
                className="text-[18px] font-semibold text-graphite-900"
              >
                {modalMode.kind === 'edit'
                  ? `Edit Compatibility Rule (${modalMode.existingRule.activity_a_code} ↔ ${modalMode.existingRule.activity_b_code})`
                  : 'Configure Activity Compatibility Rule'}
              </h2>
              <p className="mt-1 text-[13px] text-graphite-700">
                Symmetric rule stored canonically for {project?.name ?? 'this project'}.
                Applies equally in both directions (<span className="tabular-nums-mono">A ↔ B</span>{' '}
                and <span className="tabular-nums-mono">B ↔ A</span>).
              </p>
            </div>

            {modalError && (
              <Alert
                role="alert"
                className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
              >
                {modalError}
              </Alert>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="compat-activity-a-select"
                  className="block text-[13px] font-semibold text-graphite-900"
                >
                  Activity A
                </label>
                <Select
                  id="compat-activity-a-select"
                  value={formActivityAId}
                  onChange={(e) => {
                    setFormActivityAId(e.target.value)
                    setModalError(null)
                  }}
                  disabled={modalMode.kind === 'edit'}
                  className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[13px] text-graphite-900 disabled:bg-survey-50"
                >
                  {activeActivities.map((act) => (
                    <option key={act.id} value={act.id}>
                      {act.name} ({act.code})
                    </option>
                  ))}
                </Select>
              </div>

              <div>
                <label
                  htmlFor="compat-activity-b-select"
                  className="block text-[13px] font-semibold text-graphite-900"
                >
                  Activity B
                </label>
                <Select
                  id="compat-activity-b-select"
                  value={formActivityBId}
                  onChange={(e) => {
                    setFormActivityBId(e.target.value)
                    setModalError(null)
                  }}
                  disabled={modalMode.kind === 'edit'}
                  className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[13px] text-graphite-900 disabled:bg-survey-50"
                >
                  {activeActivities.map((act) => (
                    <option key={act.id} value={act.id}>
                      {act.name} ({act.code})
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            {modalMode.kind === 'create' && createModeDuplicateRule && (
              <Alert
                role="alert"
                className="rounded-control border border-signal-amber-700 bg-signal-amber-100 p-3 text-[12px] text-graphite-900"
              >
                <p className="font-semibold">
                  Rule already exists for symmetric pair{' '}
                  {createModeDuplicateRule.activity_a_code} ↔{' '}
                  {createModeDuplicateRule.activity_b_code} (
                  {createModeDuplicateRule.rule}).
                </p>
                <p className="mt-1">
                  Duplicate entries for normal or reversed pairs are prevented.
                </p>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => openEditModal(createModeDuplicateRule)}
                  className="mt-2 min-h-10 rounded-control border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900"
                >
                  Switch to Edit Rule
                </Button>
              </Alert>
            )}

            <div>
              <label
                htmlFor="compat-rule-select"
                className="block text-[13px] font-semibold text-graphite-900"
              >
                Compatibility decision
              </label>
              <Select
                id="compat-rule-select"
                value={formRule}
                onChange={(e) =>
                  setFormRule(e.target.value as CompatibilityRuleValue)
                }
                autoFocus={modalMode.kind === 'edit'}
                className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
              >
                <option value="INCOMPATIBLE">
                  INCOMPATIBLE — Block overlapping reservations in shared work zones
                </option>
                <option value="COMPATIBLE">
                  COMPATIBLE — Allow concurrent reservations even when geometry &amp; time overlap
                </option>
              </Select>
            </div>

            <div>
              <label
                htmlFor="compat-reason-input"
                className="block text-[13px] font-semibold text-graphite-900"
              >
                Engineering / coordination rationale (optional, audited)
              </label>
              <Textarea
                id="compat-reason-input"
                rows={3}
                value={formReason}
                onChange={(e) => setFormReason(e.target.value)}
                placeholder="Explain safety, trench sequencing, or concurrent-access rationale shown during conflict diagnostics."
                className="mt-1 w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[13px] text-graphite-900"
              />
            </div>

            {impactQuery.data && impactQuery.data.overlapping_reservations_count > 0 && (
              <Alert
                role="status"
                className="rounded-control border border-signal-amber-700 bg-signal-amber-100 p-3 text-[12px] text-graphite-900"
              >
                <p className="font-semibold">
                  Overlap Impact Assessment:{' '}
                  {impactQuery.data.overlapping_reservations_count} existing
                  confirmed overlapping reservation pair(s)
                </p>
                <p className="mt-1">
                  {formRule === 'INCOMPATIBLE'
                    ? 'Saving INCOMPATIBLE will NOT modify or cancel those existing reservations, but future overlapping reservations will be blocked.'
                    : 'Existing confirmed overlapping reservations remain unaffected.'}
                </p>
                <ul className="mt-1.5 list-disc space-y-0.5 pl-4">
                  {impactQuery.data.overlapping_reservation_warnings
                    .slice(0, 3)
                    .map((w) => (
                      <li key={`${w.reservation_a_id}-${w.reservation_b_id}`}>
                        {w.work_package_a_title} ({w.work_zone_a_name}) ↔{' '}
                        {w.work_package_b_title} ({w.work_zone_b_name}) · Overlap{' '}
                        {formatAppDateTime(w.overlap_start_at)} –{' '}
                        {formatAppDateTime(w.overlap_end_at)}
                      </li>
                    ))}
                </ul>
              </Alert>
            )}

            <div className="flex flex-wrap justify-end gap-2 border-t border-line-200 pt-3">
              <Button
                type="button"
                variant="outline"
                onClick={() => setModalMode(null)}
                disabled={upsertMutation.isPending}
                className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-4 text-[13px] font-semibold text-graphite-900"
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={
                  upsertMutation.isPending ||
                  (modalMode.kind === 'create' && createModeDuplicateRule !== null)
                }
                className="min-h-11 rounded-control bg-survey-blue-700 px-4 text-[13px] font-semibold text-drafting-0"
              >
                {upsertMutation.isPending
                  ? 'Saving…'
                  : modalMode.kind === 'edit'
                    ? 'Save rule'
                    : 'Create rule'}
              </Button>
            </div>
          </form>
        )}
      </Dialog>

      {/* Revert to Default Confirmation Dialog */}
      <Dialog
        ref={revertDialogRef}
        aria-labelledby="compat-revert-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          if (!deleteMutation.isPending) {
            setPendingRevert(null)
          }
        }}
        className="w-full max-w-md rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900 shadow-lg backdrop:bg-graphite-900/40"
      >
        {pendingRevert && (
          <div className="flex flex-col gap-3">
            <h2
              id="compat-revert-dialog-title"
              className="text-[18px] font-semibold text-graphite-900"
            >
              Revert Rule {pendingRevert.activity_a_code} ↔{' '}
              {pendingRevert.activity_b_code} to Default?
            </h2>
            <p className="text-[13px] text-graphite-700">
              Removing this project-specific rule (currently{' '}
              <span className="tabular-nums-mono font-semibold">
                {pendingRevert.rule}
              </span>
              ) restores default fail-closed behavior (
              <span className="tabular-nums-mono font-semibold">
                ACTIVITY_RULE_UNCONFIGURED
              </span>
              ): new overlapping spatial/time reservations for this pair will be
              blocked until reconfigured.
            </p>
            {impactQuery.data && impactQuery.data.overlapping_reservations_count > 0 && (
              <Alert
                role="status"
                className="rounded-control border border-signal-amber-700 bg-signal-amber-100 p-3 text-[12px] text-graphite-900"
              >
                <strong>Warning:</strong>{' '}
                {impactQuery.data.overlapping_reservations_count} existing
                confirmed reservation pair(s) currently overlap. Existing
                reservations will remain intact and will NOT be automatically
                cancelled.
              </Alert>
            )}
            <div className="mt-2 flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                autoFocus
                onClick={() => setPendingRevert(null)}
                disabled={deleteMutation.isPending}
                className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-4 text-[13px] font-semibold text-graphite-900"
              >
                Keep rule
              </Button>
              <Button
                type="button"
                variant="danger"
                onClick={() =>
                  deleteMutation.mutate({
                    activityAId: pendingRevert.activity_a_id,
                    activityBId: pendingRevert.activity_b_id,
                  })
                }
                disabled={deleteMutation.isPending}
                className="min-h-11 rounded-control bg-hazard-crimson-700 px-4 text-[13px] font-semibold text-drafting-0"
              >
                {deleteMutation.isPending
                  ? 'Reverting…'
                  : 'Revert to default'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
