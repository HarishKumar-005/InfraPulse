import { Alert, Badge, Button, Card, Select, Table } from '../../components/ui/Primitives'
import { Icon } from '../../components/ui/Icon'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import type { ProjectStatus } from '../../types/project'
import { formatAppDateTime } from '../../utils/dateTime'

export function ProjectsListPage() {
  const { user } = useAuth()
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | ''>('')

  const projectsQuery = useQuery({
    queryKey: ['projects', statusFilter],
    queryFn: () =>
      projectApi.list({
        status: statusFilter,
        limit: 50,
        offset: 0,
      }),
  })

  return (
    <section
      aria-labelledby="projects-heading"
      className="atlas-page flex flex-1 flex-col"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line-300 pb-4">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Authorised Programme Directory
          </p>
          <h1
            id="projects-heading"
            className="text-[26px] leading-[34px] font-semibold text-graphite-900"
          >
            Projects
          </h1>
          <p className="mt-1 text-[13px] text-graphite-700">
            Showing projects where your account holds an active membership. New projects are
            provisioned by an authorised Platform Administrator.
          </p>
          {user?.is_platform_admin && (
            <p className="mt-2">
              <Link
                to="/platform-admin"
                className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-survey-blue-700 underline underline-offset-2 hover:text-survey-blue-800"
              >
                Open Platform Administration
              </Link>
            </p>
          )}
        </div>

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
            onChange={(e) => setStatusFilter(e.target.value as ProjectStatus | '')}
            className="mt-1 min-h-11 rounded-control border border-line-300 bg-drafting-0 px-3 text-[13px] text-graphite-900 lg:min-h-8"
          >
            <option value="">All statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="ARCHIVED">ARCHIVED</option>
          </Select>
        </div>
      </header>

      {projectsQuery.isPending && (
        <Alert
          role="status"
          className="rounded-control border border-line-300 bg-drafting-0 p-4 text-[14px] text-graphite-700"
        >
          Loading authorised projects...
        </Alert>
      )}

      {projectsQuery.isError && (
        <Alert
          role="alert"
          className="rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4"
        >
          <p className="text-[14px] font-medium text-hazard-crimson-700">
            {projectsQuery.error instanceof ApiError
              ? projectsQuery.error.message
              : 'Unable to load authorised projects.'}
          </p>
          <Button
            type="button"
            onClick={() => void projectsQuery.refetch()}
            variant="primary" className="mt-3"
          >
            Retry
          </Button>
        </Alert>
      )}

      {projectsQuery.isSuccess && projectsQuery.data.items.length === 0 && (
        <Card className="rounded-record border border-line-300 bg-drafting-0 p-6 text-[14px] text-graphite-700">
          <h2 className="text-[16px] font-semibold text-graphite-900">
            No Authorised Projects
          </h2>
          <p className="mt-1">
            You do not currently hold an active project membership matching this filter. Ask a
            Project Administrator to assign your membership.
          </p>
        </Card>
      )}

      {projectsQuery.isSuccess && projectsQuery.data.items.length > 0 && (
        <Card
          tabIndex={0}
          role="region"
          aria-labelledby="projects-table-caption"
          className="membership-table-wrapper rounded-record border border-line-300 bg-drafting-0"
        >
          <Table className="membership-table text-left text-[13px]">
            <caption id="projects-table-caption" className="visually-hidden">
              Projects accessible to the signed-in user
            </caption>
            <thead>
              <tr className="border-b border-line-300 text-[12px] font-semibold text-graphite-700">
                <th scope="col" className="px-4 py-3">Project Name</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="px-4 py-3">My Role</th>
                <th scope="col" className="px-4 py-3">Active Contractors</th>
                <th scope="col" className="px-4 py-3">Updated (IST)</th>
                <th scope="col" className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {projectsQuery.data.items.map((project) => (
                <tr
                  key={project.id}
                  className="border-b border-line-200 last:border-b-0 hover:bg-survey-50"
                >
                  <th scope="row" className="px-4 py-3 font-medium text-graphite-900">
                    <Link
                      to={`/projects/${project.id}`}
                      className="text-survey-blue-700 hover:underline"
                    >
                      {project.name}
                    </Link>
                    {project.description && (
                      <p className="mt-0.5 text-[12px] font-normal text-graphite-700">
                        {project.description}
                      </p>
                    )}
                  </th>
                  <td data-label="Status" className="px-4 py-3">
                    {project.status === 'ACTIVE' ? (
                      <Badge className="inline-block rounded-badge border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 text-[12px] font-semibold text-survey-blue-700">
                        ACTIVE
                      </Badge>
                    ) : (
                      <Badge className="inline-block rounded-badge border border-line-300 bg-survey-50 px-2 py-0.5 text-[12px] font-semibold text-graphite-500">
                        ARCHIVED
                      </Badge>
                    )}
                  </td>
                  <td data-label="My Role" className="px-4 py-3">
                    <Badge className="inline-block rounded-badge border border-line-300 bg-survey-50 px-2 py-0.5 tabular-nums-mono text-[12px] font-medium text-graphite-900">
                      {project.my_role_code}
                    </Badge>
                  </td>
                  <td data-label="Active Contractors" className="px-4 py-3 tabular-nums-mono text-graphite-900">
                    {project.active_contractor_count}
                  </td>
                  <td data-label="Updated (IST)" className="px-4 py-3 tabular-nums-mono text-[12px] text-graphite-700">
                    {formatAppDateTime(project.updated_at)}
                  </td>
                  <td data-label="Actions" className="px-4 py-3 text-right">
                    <Link
                      to={`/projects/${project.id}`}
                      className="ui-button ui-button--outline project-open-link"
                    >
                      Open project
                      <Icon name="arrow" />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
    </section>
  )
}
