import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { Icon } from '../../components/ui/Icon'
import { Alert, Button, Card, Select } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { ApiError } from '../../services/apiClient'
import { paymentMilestoneApi } from '../../services/paymentMilestoneApi'
import { projectApi } from '../../services/projectApi'
import { projectPaymentMilestonesKey } from '../../services/queryKeys'
import type { PaymentMilestoneStatus } from '../../types/paymentMilestone'
import { formatAppDateTime } from '../coordination/statusHelpers'
import { CreatePaymentMilestoneDialog } from './CreatePaymentMilestoneDialog'
import {
  PAYMENT_STATUS_OPTIONS,
  formatHoldSummary,
  formatInrAmount,
} from './paymentHelpers'
import { NonSettlementBanner, PaymentStatusBadge } from './PaymentStatusBadge'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

export function PaymentsListPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)

  const [statusFilter, setStatusFilter] = useState<PaymentMilestoneStatus | ''>('')
  const [searchTerm, setSearchTerm] = useState('')
  const [createOpen, setCreateOpen] = useState(false)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const permissions = useMemo(
    () => new Set(projectQuery.data?.my_permissions ?? []),
    [projectQuery.data?.my_permissions],
  )
  const canReadPayments = permissions.has('payment:read')
  const canManagePayments = permissions.has('payment:manage')

  const milestonesQuery = useQuery({
    queryKey: [...projectPaymentMilestonesKey(projectId), statusFilter],
    queryFn: () =>
      paymentMilestoneApi.listAll(projectId, {
        status: statusFilter || undefined,
      }),
    enabled: isValidProjectUuid && projectQuery.isSuccess && canReadPayments,
  })

  const filteredItems = useMemo(() => {
    const items = milestonesQuery.data?.items ?? []
    const q = searchTerm.trim().toLowerCase()
    if (!q) return items
    return items.filter(
      (ms) =>
        ms.milestone_code.toLowerCase().includes(q) ||
        ms.title.toLowerCase().includes(q) ||
        ms.contractor_name.toLowerCase().includes(q),
    )
  }, [milestonesQuery.data, searchTerm])

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="payments-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700 bg-hazard-crimson-100 p-6">
          <h1 id="payments-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project Identifier Required
          </h1>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  if (projectQuery.isPending) {
    return (
      <section aria-label="Loading payment milestones" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project payment access...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError) {
    const err = projectQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="payments-project-error" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Error Loading Project'}
          </p>
          <h1 id="payments-project-error" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Access Denied' : 'Project Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load project.'}
          </p>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Alert>
      </section>
    )
  }

  const project = projectQuery.data

  if (!canReadPayments) {
    return (
      <section aria-labelledby="payments-denied-heading" className="atlas-page flex flex-col gap-5">
        <ProjectSubNav project={project} subtitle="Payments" />
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            HTTP 403 · Restricted Access
          </p>
          <h1 id="payments-denied-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            Payment Milestone Access Denied
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            Your current project role does not include permission to view payment milestones or
            financial authorization records. Technical quality inspection and field execution remain
            separate from financial approvals.
          </p>
          <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary mt-4">
            Return to project overview
          </Link>
        </Alert>
      </section>
    )
  }

  const isArchived = project.status === 'ARCHIVED'

  return (
    <section aria-labelledby="payments-heading" className="atlas-page flex flex-1 flex-col gap-5">
      <ProjectSubNav project={project} activeSection="payments" subtitle="Payments" />

      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div className="min-w-0">
          <h1 id="payments-heading" className="text-graphite-900">
            Payment Milestones
          </h1>
          <p className="mt-1 max-w-2xl text-[14px] leading-[22px] text-graphite-700">
            Track milestone eligibility checks, holds, and internal authorizations in Indian Rupees
            (INR).
          </p>
        </div>
        {canManagePayments && !isArchived && (
          <Button type="button" variant="primary" onClick={() => setCreateOpen(true)}>
            <Icon name="plus" size={16} />
            <span>Create Milestone</span>
          </Button>
        )}
      </header>

      <NonSettlementBanner />

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="w-full sm:w-72">
          <SearchField
            label="Search milestones"
            placeholder="Code, title, or contractor"
            value={searchTerm}
            onChange={setSearchTerm}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="payment-status-filter" className="text-[12px] font-semibold text-graphite-700">
            Status
          </label>
          <Select
            id="payment-status-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as PaymentMilestoneStatus | '')}
            className="min-w-[190px]"
          >
            {PAYMENT_STATUS_OPTIONS.map((opt) => (
              <option key={opt.label} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </Select>
          <Button
            type="button"
            variant="secondary"
            disabled={milestonesQuery.isFetching}
            onClick={() => void milestonesQuery.refetch()}
          >
            <Icon name="refresh" size={14} />
            <span>Refresh</span>
          </Button>
        </div>
      </div>

      {milestonesQuery.isPending ? (
        <div role="status">
          <span className="visually-hidden">Loading payment milestones...</span>
          <CardListSkeleton cards={3} />
        </div>
      ) : milestonesQuery.isError ? (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-hazard-crimson-700"
        >
          <p className="font-semibold text-graphite-900">Unable to load payment milestones</p>
          <p className="mt-1 text-[13px] text-graphite-800">
            {milestonesQuery.error instanceof ApiError
              ? milestonesQuery.error.message
              : 'An unexpected error occurred while retrieving milestones.'}
          </p>
          <Button
            type="button"
            variant="secondary"
            className="mt-3"
            onClick={() => void milestonesQuery.refetch()}
          >
            Retry
          </Button>
        </Alert>
      ) : filteredItems.length === 0 ? (
        <Card className="border border-line-200 bg-drafting-0 p-8 text-center">
          <p className="text-[15px] font-semibold text-graphite-900">
            {(milestonesQuery.data?.items.length ?? 0) === 0
              ? 'No payment milestones yet'
              : 'No milestones match your filters'}
          </p>
          <p className="mx-auto mt-1 max-w-md text-[13px] text-graphite-600">
            {(milestonesQuery.data?.items.length ?? 0) === 0
              ? canManagePayments
                ? 'Create a payment milestone and bind mandatory work packages to begin eligibility tracking.'
                : 'Milestones assigned to your scope will appear here once configured by the Project Administrator.'
              : 'Adjust the status filter or clear your search text to see all accessible milestones.'}
          </p>
          {(statusFilter || searchTerm) && (
            <Button
              type="button"
              variant="secondary"
              className="mt-4"
              onClick={() => {
                setStatusFilter('')
                setSearchTerm('')
              }}
            >
              Clear filters
            </Button>
          )}
        </Card>
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-labelledby="payments-table-caption"
          className="payment-table-wrapper rounded-record border border-line-300 bg-drafting-0"
        >
          <table className="payment-table w-full text-left text-[13px]">
            <caption id="payments-table-caption" className="visually-hidden">
              Payment milestones register for {project.name}
            </caption>
            <thead className="border-b border-line-200 bg-survey-50 text-[12px] font-semibold text-graphite-700">
              <tr>
                <th scope="col" className="px-4 py-3">Milestone Code</th>
                <th scope="col" className="px-4 py-3">Title</th>
                <th scope="col" className="px-4 py-3">Contractor</th>
                <th scope="col" className="px-4 py-3 text-right">Amount (INR)</th>
                <th scope="col" className="px-4 py-3 text-center">Work Packages</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="px-4 py-3">Hold Summary</th>
                <th scope="col" className="px-4 py-3">Updated</th>
                <th scope="col" className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-200">
              {filteredItems.map((ms) => (
                <tr key={ms.id} className="hover:bg-survey-50/70">
                  <th
                    scope="row"
                    className="whitespace-nowrap px-4 py-3 font-semibold text-graphite-900"
                  >
                    <Link
                      to={`/projects/${project.id}/payments/${ms.id}`}
                      className="text-survey-blue-700 hover:underline"
                    >
                      {ms.milestone_code}
                    </Link>
                  </th>
                  <td data-label="Title" className="px-4 py-3 text-graphite-900">
                    {ms.title}
                  </td>
                  <td data-label="Contractor" className="px-4 py-3 text-graphite-700">
                    {ms.contractor_name}
                  </td>
                  <td
                    data-label="Amount (INR)"
                    className="whitespace-nowrap px-4 py-3 text-right tabular-nums-mono font-semibold text-graphite-900"
                  >
                    {formatInrAmount(ms.amount, ms.currency_code)}
                  </td>
                  <td
                    data-label="Work Packages"
                    className="px-4 py-3 text-center tabular-nums-mono text-graphite-700"
                  >
                    {ms.active_work_package_count}
                  </td>
                  <td data-label="Status" className="px-4 py-3">
                    <PaymentStatusBadge status={ms.status} />
                  </td>
                  <td data-label="Hold Summary" className="px-4 py-3 text-graphite-700">
                    {formatHoldSummary(ms)}
                  </td>
                  <td
                    data-label="Updated"
                    className="whitespace-nowrap px-4 py-3 text-[12px] text-graphite-600"
                  >
                    {formatAppDateTime(ms.updated_at)}
                  </td>
                  <td data-label="Action" className="whitespace-nowrap px-4 py-3 text-right">
                    <Link
                      to={`/projects/${project.id}/payments/${ms.id}`}
                      className="ui-button ui-button--secondary ui-button--compact"
                    >
                      View details
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canManagePayments && (
        <CreatePaymentMilestoneDialog
          projectId={project.id}
          open={createOpen}
          onClose={() => setCreateOpen(false)}
        />
      )}
    </section>
  )
}
