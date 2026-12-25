import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { Icon } from '../../components/ui/Icon'
import { Alert, Button } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { ContractorSupervisorWorkspace } from './ContractorSupervisorWorkspace'
import { FieldEngineerWorkspace } from './FieldEngineerWorkspace'
import { FinanceApproverWorkspace } from './FinanceApproverWorkspace'
import { ProjectAdministratorWorkspace } from './ProjectAdministratorWorkspace'
import { QualityInspectorWorkspace } from './QualityInspectorWorkspace'
import { resolveWorkspaceContext } from './workspaceContext'

export function MyWorkspacePage() {
  const { user } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedProjectId = searchParams.get('projectId')

  const projectsQuery = useQuery({
    queryKey: ['projects', 'my-workspace'],
    queryFn: () => projectApi.listAll(),
  })

  const projects = useMemo(
    () => projectsQuery.data?.items ?? [],
    [projectsQuery.data],
  )

  const workspaceState = useMemo(
    () => resolveWorkspaceContext(projects, requestedProjectId),
    [projects, requestedProjectId],
  )

  function handleSelectProjectContext(nextValue: string) {
    if (!nextValue) {
      setSearchParams({}, { replace: true })
      return
    }
    setSearchParams({ projectId: nextValue }, { replace: true })
  }

  const isPlatformAdmin = Boolean(user?.is_platform_admin)

  if (projectsQuery.isPending) {
    if (isPlatformAdmin) {
      return (
        <section aria-label="Resolving destination" className="atlas-page">
          <div
            role="status"
            className="flex min-h-[40vh] flex-col items-center justify-center gap-2 text-center text-[13.5px] text-graphite-700"
          >
            <span className="h-5 w-5 animate-spin rounded-full border-2 border-line-300 border-t-survey-blue-700" aria-hidden="true" />
            <span>Preparing your workspace...</span>
          </div>
        </section>
      )
    }
    return (
      <section aria-label="Loading My Workspace" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading your workspace...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectsQuery.isError) {
    const err = projectsQuery.error
    return (
      <section aria-labelledby="workspace-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-5 text-hazard-crimson-700"
        >
          <h1 id="workspace-error-heading" className="text-[20px] font-semibold text-graphite-900">
            Unable to Load Workspace
          </h1>
          <p className="mt-2 text-[14px] text-graphite-800">
            {err instanceof ApiError
              ? err.message
              : 'Unable to retrieve your accessible projects right now.'}
          </p>
          <Button
            type="button"
            variant="primary"
            className="mt-4 min-h-11"
            onClick={() => void projectsQuery.refetch()}
          >
            Retry
          </Button>
        </Alert>
      </section>
    )
  }

  if (workspaceState.kind === 'NO_PROJECTS') {
    if (isPlatformAdmin) {
      return <Navigate to="/platform-admin" replace />
    }

    return (
      <section aria-labelledby="no-projects-heading" className="atlas-page flex flex-col gap-6">
        <header className="border-b border-line-200 pb-5">
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-600">
            My Workspace
          </p>
          <h1 id="no-projects-heading" className="mt-1 text-graphite-900">
            No Active Project Assignments Yet
          </h1>
          <p className="mt-1.5 max-w-2xl text-[14px] text-graphite-700">
            Project access and operational roles are assigned per project by your Project
            Administrator. Once you have an active project membership, your role-specific tasks
            appear here automatically.
          </p>
        </header>

        <div className="max-w-2xl rounded-record border border-line-300 bg-drafting-0 p-6">
          <div className="flex flex-wrap gap-3">
            <Link to="/projects" className="ui-button ui-button--primary min-h-11">
              <Icon name="projects" size={16} />
              <span>View Projects Directory</span>
            </Link>
            <Link to="/profile" className="ui-button ui-button--secondary min-h-11">
              <Icon name="profile" size={16} />
              <span>Operator Profile</span>
            </Link>
          </div>
        </div>
      </section>
    )
  }

  switch (workspaceState.activeRole) {
    case 'FIELD_ENGINEER':
      return (
        <FieldEngineerWorkspace
          workspaceState={workspaceState}
          onSelectProjectContext={handleSelectProjectContext}
          isPlatformAdmin={isPlatformAdmin}
        />
      )
    case 'QUALITY_INSPECTOR':
      return (
        <QualityInspectorWorkspace
          workspaceState={workspaceState}
          onSelectProjectContext={handleSelectProjectContext}
          isPlatformAdmin={isPlatformAdmin}
        />
      )
    case 'CONTRACTOR_SUPERVISOR':
      return (
        <ContractorSupervisorWorkspace
          workspaceState={workspaceState}
          onSelectProjectContext={handleSelectProjectContext}
          isPlatformAdmin={isPlatformAdmin}
        />
      )
    case 'PROJECT_ADMINISTRATOR':
      return (
        <ProjectAdministratorWorkspace
          workspaceState={workspaceState}
          onSelectProjectContext={handleSelectProjectContext}
          isPlatformAdmin={isPlatformAdmin}
        />
      )
    case 'FINANCE_APPROVER':
      return (
        <FinanceApproverWorkspace
          workspaceState={workspaceState}
          onSelectProjectContext={handleSelectProjectContext}
          isPlatformAdmin={isPlatformAdmin}
        />
      )
  }
}
