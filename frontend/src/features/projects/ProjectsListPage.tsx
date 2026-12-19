import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Select, Table } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { TableSkeleton } from '../../components/ui/Skeleton'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import type { ProjectStatus } from '../../types/project'
import { formatAppDateTime } from '../../utils/dateTime'
import { projectStatusVisual, roleLabelOrSystem } from '../coordination/statusHelpers'

export function ProjectsListPage() {
  const { user } = useAuth()
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | ''>('')
  const [searchTerm, setSearchTerm] = useState('')
  const [offset, setOffset] = useState(0)
  const pageSize = 50

  const projectsQuery = useQuery({
    queryKey: ['projects', statusFilter, offset],
    queryFn: () =>
      projectApi.list({
        status: statusFilter,
        limit: pageSize,
        offset,
      }),
  })

  const items = useMemo(() => projectsQuery.data?.items ?? [], [projectsQuery.data])
  const total = projectsQuery.data?.total ?? 0
  const hasPrev = offset > 0
  const hasNext = offset + items.length < total
  const filteredItems = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    if (!q) return items
    return items.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        (p.description ?? '').toLowerCase().includes(q) ||
        p.my_role_code.toLowerCase().includes(q),
    )
  }, [items, searchTerm])

  return (
    <section
      aria-labelledby="projects-heading"
      className="atlas-page flex flex-1 flex-col"
    >
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-6">
        <div className="min-w-0">
          <Breadcrumbs items={[{ label: 'My Workspace', to: '/' }, { label: 'Projects' }]} />
          <h1 id="projects-heading" className="mt-1 text-graphite-900">
            Projects
          </h1>
          <p className="mt-1 max-w-2xl text-[14px] leading-[22px] text-graphite-700">
            Showing projects where your account holds an active membership. Project Administrators
            manage the configuration and operations of assigned projects—project creation is
            controlled by Platform Administration.
          </p>
          {user?.is_platform_admin && (
            <p className="mt-2.5">
              <Link
                to="/platform-admin"
                className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-survey-blue-700 underline underline-offset-2"
              >
                <Icon name="shield" size={14} />
                <span>Open Platform Administration</span>
              </Link>
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <SearchField
            id="project-search-input"
            label="Search projects"
            value={searchTerm}
            onChange={setSearchTerm}
            placeholder="Filter by name or role..."
            clearLabel="Clear project search"
            className="w-full sm:w-[240px]"
            inputClassName="text-[13px]"
          />

          <div>
            <label
              htmlFor="project-status-filter"
              className="block text-[12px] font-semibold text-graphite-700"
            >
              Status filter
            </label>
            <Select
              id="project-status-filter"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as ProjectStatus | '')
                setOffset(0)
              }}
              className="mt-1 min-w-[150px] text-[13px]"
            >
              <option value="">All statuses</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="ARCHIVED">ARCHIVED</option>
            </Select>
          </div>
        </div>
      </header>

      {projectsQuery.isPending && (
        <div role="status" aria-label="Loading authorised projects">
          <span className="visually-hidden">Loading authorised projects...</span>
          <TableSkeleton rows={4} columns={6} />
        </div>
      )}

      {projectsQuery.isError && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
        >
          <p className="text-[14px] font-semibold text-hazard-crimson-700">
            {projectsQuery.error instanceof ApiError
              ? projectsQuery.error.message
              : 'Unable to load authorised projects.'}
          </p>
          <Button
            type="button"
            onClick={() => void projectsQuery.refetch()}
            variant="primary"
            className="mt-3"
          >
            <Icon name="refresh" size={14} />
            <span>Retry</span>
          </Button>
        </Alert>
      )}

      {projectsQuery.isSuccess && items.length === 0 && (
        <Card className="border border-line-300 bg-drafting-0 p-6 text-[14px] text-graphite-700">
          <h2 className="text-[16px] font-semibold text-graphite-900">
            No Authorised Projects
          </h2>
          <p className="mt-1">
            You do not currently hold an active project membership matching this filter. Project
            permissions are scoped to individual project memberships—ask a Project Administrator
            to assign your membership, or contact a Platform Administrator to provision a new
            project.
          </p>
        </Card>
      )}

      {projectsQuery.isSuccess && items.length > 0 && filteredItems.length === 0 && (
        <Card className="border border-line-300 bg-drafting-0 p-6 text-center text-[14px] text-graphite-700">
          No projects match &ldquo;{searchTerm}&rdquo;.{' '}
          <button
            type="button"
            onClick={() => setSearchTerm('')}
            className="font-semibold text-survey-blue-700 underline"
          >
            Clear search
          </button>
        </Card>
      )}

      {projectsQuery.isSuccess && filteredItems.length > 0 && (
        <Card
          tabIndex={0}
          role="region"
          aria-labelledby="projects-table-caption"
          className="membership-table-wrapper border border-line-300 bg-drafting-0"
        >
          <Table className="membership-table text-left text-[14px]">
            <caption id="projects-table-caption" className="visually-hidden">
              Projects accessible to the signed-in user
            </caption>
            <thead>
              <tr>
                <th scope="col">Project Name</th>
                <th scope="col">Status</th>
                <th scope="col">My Role</th>
                <th scope="col" className="whitespace-nowrap">Active Contractors</th>
                <th scope="col" className="whitespace-nowrap">Updated (IST)</th>
                <th scope="col" className="text-right">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredItems.map((project) => (
                <tr key={project.id}>
                  <th scope="row" className="font-medium text-graphite-900">
                    <Link
                      to={`/projects/${project.id}`}
                      className="font-semibold text-survey-blue-700 hover:underline"
                    >
                      {project.name}
                    </Link>
                    {project.description && (
                      <p className="mt-0.5 text-[12px] font-normal text-graphite-700">
                        {project.description}
                      </p>
                    )}
                  </th>
                  <td data-label="Status">
                    <Badge className={`whitespace-nowrap border ${projectStatusVisual(project.status).classes}`}>
                      {projectStatusVisual(project.status).label}
                    </Badge>
                  </td>
                  <td data-label="My Role">
                    <Badge className="whitespace-nowrap border border-line-300 bg-survey-50 text-graphite-900">
                      {roleLabelOrSystem(project.my_role_code)}
                    </Badge>
                  </td>
                  <td data-label="Active Contractors" className="tabular-nums-mono text-graphite-900">
                    {project.active_contractor_count}
                  </td>
                  <td data-label="Updated (IST)" className="whitespace-nowrap tabular-nums-mono text-[12px] text-graphite-700">
                    {formatAppDateTime(project.updated_at)}
                  </td>
                  <td data-label="Actions" className="text-right">
                    <Link
                      to={`/projects/${project.id}`}
                      className="ui-button ui-button--outline project-open-link"
                    >
                      <span>Open project</span>
                      <Icon name="arrow" size={15} />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}

      {projectsQuery.isSuccess && (total > items.length || offset > 0) && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-[12px] text-graphite-700">
          <span>
            Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + items.length, total)} of{' '}
            {total} project(s)
          </span>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={!hasPrev}
              onClick={() => setOffset((prev) => Math.max(0, prev - pageSize))}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={!hasNext}
              onClick={() => setOffset((prev) => prev + pageSize)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </section>
  )
}
