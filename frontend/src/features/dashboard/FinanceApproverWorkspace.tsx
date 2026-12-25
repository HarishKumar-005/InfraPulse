import { useQueries } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Icon } from '../../components/ui/Icon'
import { Alert, Button, Card } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { ApiError } from '../../services/apiClient'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { financeApproverQueueKey } from '../../services/queryKeys'
import type { PaymentMilestoneRead } from '../../types/paymentMilestone'
import type { ProjectSummary } from '../../types/project'
import { formatAppDateTime } from '../coordination/statusHelpers'
import { formatHoldSummary, formatInrAmount } from '../payments/paymentHelpers'
import { NonSettlementBanner, PaymentStatusBadge } from '../payments/PaymentStatusBadge'
import type { ResolvedWorkspaceState } from './workspaceContext'
import {
  type AttentionSummaryItem,
  AttentionSummaryStrip,
  QueueFilters,
  WorkspaceHeader,
} from './WorkspaceShell'

type FinanceFilter = 'AUTHORIZATION_REQUESTED' | 'HELD' | 'ELIGIBLE' | 'AUTHORIZED' | 'ALL'

interface EnrichedMilestoneItem {
  milestone: PaymentMilestoneRead
  project: ProjectSummary
}

export function FinanceApproverWorkspace({
  workspaceState,
  onSelectProjectContext,
  isPlatformAdmin,
}: {
  workspaceState: Extract<ResolvedWorkspaceState, { kind: 'PROJECT_WORKSPACE' }>
  onSelectProjectContext: (nextValue: string) => void
  isPlatformAdmin?: boolean
}) {
  const [filter, setFilter] = useState<FinanceFilter>('AUTHORIZATION_REQUESTED')
  const [searchTerm, setSearchTerm] = useState('')

  // Strictly scope to projects where the signed-in user holds active FINANCE_APPROVER role.
  const financeProjects = useMemo(() => {
    const scope =
      workspaceState.scopeMode === 'ALL_SAME_ROLE'
        ? workspaceState.activeProjectsInScope
        : [workspaceState.activeProject]
    return scope.filter((p) => p.my_role_code === 'FINANCE_APPROVER')
  }, [workspaceState])

  const milestoneQueries = useQueries({
    queries: financeProjects.map((project) => ({
      queryKey: [...financeApproverQueueKey(), project.id],
      queryFn: () => paymentMilestoneApi.listAll(project.id),
      enabled: Boolean(project.id),
    })),
  })

  const isLoading = milestoneQueries.some((q) => q.isPending)
  const firstErrorQuery = milestoneQueries.find((q) => q.isError) ?? null
  const hasAnySuccess = milestoneQueries.some((q) => q.isSuccess)
  const isRefreshing = milestoneQueries.some((q) => q.isFetching)
  const lastUpdatedAt = milestoneQueries.reduce(
    (max, q) => (q.dataUpdatedAt > max ? q.dataUpdatedAt : max),
    0,
  )

  const allMilestones = useMemo<EnrichedMilestoneItem[]>(() => {
    const merged: EnrichedMilestoneItem[] = []
    financeProjects.forEach((project, idx) => {
      const data = milestoneQueries[idx]?.data
      if (!data) return
      for (const milestone of data.items) {
        merged.push({ milestone, project })
      }
    })
    return merged
  }, [financeProjects, milestoneQueries])

  const counts = useMemo(() => {
    let requested = 0
    let held = 0
    let eligible = 0
    let authorized = 0
    for (const { milestone } of allMilestones) {
      if (milestone.status === 'AUTHORIZATION_REQUESTED') requested += 1
      else if (milestone.status === 'HELD') held += 1
      else if (milestone.status === 'ELIGIBLE') eligible += 1
      else if (milestone.status === 'AUTHORIZED') authorized += 1
    }
    return { requested, held, eligible, authorized }
  }, [allMilestones])

  const filteredItems = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    const rows = allMilestones.filter(({ milestone, project }) => {
      if (filter !== 'ALL' && milestone.status !== filter) return false
      if (!q) return true
      return (
        milestone.milestone_code.toLowerCase().includes(q) ||
        milestone.title.toLowerCase().includes(q) ||
        milestone.contractor_name.toLowerCase().includes(q) ||
        project.name.toLowerCase().includes(q)
      )
    })

    // Prioritize AUTHORIZATION_REQUESTED awaiting review (oldest request first).
    return [...rows].sort((a, b) => {
      const aReq = a.milestone.status === 'AUTHORIZATION_REQUESTED' ? 0 : 1
      const bReq = b.milestone.status === 'AUTHORIZATION_REQUESTED' ? 0 : 1
      if (aReq !== bReq) return aReq - bReq
      const aTime = new Date(a.milestone.requested_at ?? a.milestone.updated_at).getTime()
      const bTime = new Date(b.milestone.requested_at ?? b.milestone.updated_at).getTime()
      return aTime - bTime
    })
  }, [allMilestones, filter, searchTerm])

  const summaryItems: AttentionSummaryItem[] = [
    {
      id: 'requested',
      label: 'Awaiting authorization',
      count: counts.requested,
      tone: counts.requested > 0 ? 'info' : 'neutral',
      icon: 'shield',
      helper: counts.requested > 0 ? 'Oldest request first' : 'Queue clear',
      active: filter === 'AUTHORIZATION_REQUESTED',
      onClick: () => setFilter('AUTHORIZATION_REQUESTED'),
    },
    {
      id: 'held',
      label: 'On hold',
      count: counts.held,
      tone: counts.held > 0 ? 'warning' : 'neutral',
      icon: 'alertTriangle',
      helper: 'Eligibility or compliance holds',
      active: filter === 'HELD',
      onClick: () => setFilter('HELD'),
    },
    {
      id: 'eligible',
      label: 'Eligible (awaiting request)',
      count: counts.eligible,
      tone: counts.eligible > 0 ? 'info' : 'neutral',
      icon: 'checkCircle',
      helper: 'Awaiting contractor request',
      active: filter === 'ELIGIBLE',
      onClick: () => setFilter('ELIGIBLE'),
    },
    {
      id: 'authorized',
      label: 'Authorized (Not Settled)',
      count: counts.authorized,
      tone: counts.authorized > 0 ? 'success' : 'neutral',
      icon: 'checkCircle',
      helper: 'Internal approvals only',
      active: filter === 'AUTHORIZED',
      onClick: () => setFilter('AUTHORIZED'),
    },
  ]

  return (
    <section aria-label="Finance Review workspace" className="atlas-page flex flex-col gap-6">
      <WorkspaceHeader
        workspaceState={workspaceState}
        onSelectProjectContext={onSelectProjectContext}
        isPlatformAdmin={isPlatformAdmin}
        lastUpdatedAt={lastUpdatedAt}
        isRefreshing={isRefreshing}
        onRefresh={() => {
          for (const q of milestoneQueries) {
            void q.refetch()
          }
        }}
        primaryAction={
          workspaceState.scopeMode === 'SINGLE_PROJECT' ? (
            <Link
              to={`/projects/${workspaceState.activeProject.id}/payments`}
              className="ui-button ui-button--primary shrink-0"
            >
              <Icon name="shield" size={16} />
              <span>Open Payments Register</span>
            </Link>
          ) : undefined
        }
      />

      <NonSettlementBanner compact />

      <AttentionSummaryStrip heading="Authorization review summary" items={summaryItems} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <QueueFilters
          label="Filter finance queue"
          filter={filter}
          onSelect={(id) => setFilter(id as FinanceFilter)}
          items={[
            { id: 'AUTHORIZATION_REQUESTED', label: `Awaiting (${counts.requested})` },
            { id: 'HELD', label: `Held (${counts.held})` },
            { id: 'ELIGIBLE', label: `Eligible (${counts.eligible})` },
            { id: 'AUTHORIZED', label: `Authorized (${counts.authorized})` },
            { id: 'ALL', label: `All (${allMilestones.length})` },
          ]}
        />
        <div className="w-full sm:w-64">
          <SearchField
            label="Search milestones"
            placeholder="Project, code, or contractor"
            value={searchTerm}
            onChange={setSearchTerm}
          />
        </div>
      </div>

      {isLoading ? (
        <div role="status">
          <span className="visually-hidden">Loading authorization requests...</span>
          <CardListSkeleton cards={3} />
        </div>
      ) : firstErrorQuery && !hasAnySuccess ? (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-hazard-crimson-700"
        >
          <p className="font-semibold text-graphite-900">Unable to load authorization queue</p>
          <p className="mt-1 text-[13px] text-graphite-800">
            {firstErrorQuery.error instanceof ApiError
              ? firstErrorQuery.error.message
              : 'Could not retrieve assigned project payment milestones.'}
          </p>
          <Button
            type="button"
            variant="secondary"
            className="mt-3"
            onClick={() => {
              for (const q of milestoneQueries) void q.refetch()
            }}
          >
            Retry
          </Button>
        </Alert>
      ) : filteredItems.length === 0 ? (
        <Card className="border border-line-200 bg-drafting-0 p-8 text-center">
          <p className="text-[15px] font-semibold text-graphite-900">
            {filter === 'AUTHORIZATION_REQUESTED'
              ? 'No authorization requests awaiting review'
              : 'No milestones match this view'}
          </p>
          <p className="mx-auto mt-1 max-w-md text-[13px] text-graphite-600">
            {filter === 'AUTHORIZATION_REQUESTED'
              ? 'When a Contractor Supervisor submits an eligible milestone for authorization, it will appear here across your assigned projects.'
              : 'Switch filters or clear your search text to inspect other milestones.'}
          </p>
        </Card>
      ) : (
        <ul className="grid gap-3">
          {filteredItems.map(({ milestone, project }) => (
            <li
              key={`${project.id}-${milestone.id}`}
              className="flex flex-wrap items-center justify-between gap-4 rounded-record border border-line-300 bg-drafting-0 p-4"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="tabular-nums-mono text-[12px] font-semibold text-graphite-600">
                    {milestone.milestone_code}
                  </span>
                  <PaymentStatusBadge status={milestone.status} />
                  <span className="text-[12px] font-medium text-graphite-600">{project.name}</span>
                </div>
                <p className="text-[15px] font-semibold text-graphite-900">{milestone.title}</p>
                <p className="text-[13px] text-graphite-700">
                  {milestone.contractor_name} ·{' '}
                  <span className="tabular-nums-mono font-semibold text-graphite-900">
                    {formatInrAmount(milestone.amount, milestone.currency_code)}
                  </span>{' '}
                  · {formatHoldSummary(milestone)}
                </p>
                <p className="text-[12px] text-graphite-600">
                  {milestone.requested_at
                    ? `Requested ${formatAppDateTime(milestone.requested_at)}`
                    : `Updated ${formatAppDateTime(milestone.updated_at)}`}
                </p>
              </div>
              <Link
                to={`/projects/${project.id}/payments/${milestone.id}`}
                className={`ui-button shrink-0 ${
                  milestone.status === 'AUTHORIZATION_REQUESTED'
                    ? 'ui-button--primary'
                    : 'ui-button--secondary'
                }`}
              >
                <span>
                  {milestone.status === 'AUTHORIZATION_REQUESTED'
                    ? 'Review & authorize'
                    : 'View details'}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
