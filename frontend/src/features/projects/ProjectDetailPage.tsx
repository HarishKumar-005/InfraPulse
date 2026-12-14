import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon, type IconName } from '../../components/ui/Icon'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  Input,
  Textarea,
} from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useToast } from '../../components/ui/ToastProvider'
import { ProjectZoneModeControl } from '../../components/zones/ProjectZoneModeControl'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import type { ProjectDetailResponse } from '../../types/project'
import { formatAppDateTime } from '../../utils/dateTime'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

interface EditProjectFormProps {
  project: ProjectDetailResponse
  onSaved: (updated: ProjectDetailResponse) => void
  onRequestArchive: () => void
}

function EditProjectForm({
  project,
  onSaved,
  onRequestArchive,
}: EditProjectFormProps) {
  const { pushToast } = useToast()
  const [name, setName] = useState(project.name)
  const [description, setDescription] = useState(project.description ?? '')
  const [nameError, setNameError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const nameRef = useRef<HTMLInputElement>(null)

  const updateMutation = useMutation({
    mutationFn: () =>
      projectApi.update(project.id, {
        name: name.trim(),
        description: description.trim() ? description.trim() : null,
      }),
    onSuccess: (updated) => {
      setNameError(null)
      setFormError(null)
      onSaved(updated)
      pushToast({
        tone: 'success',
        title: 'Project details saved',
        description: `Updated metadata for ${updated.name}.`,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to update project metadata.'
      setFormError(msg)
      pushToast({ tone: 'error', title: 'Update failed', description: msg })
    },
  })

  function validateName(val: string): string | null {
    const trimmed = val.trim()
    if (!trimmed) {
      return 'Project name is required.'
    }
    if (trimmed.length > 200) {
      return 'Project name must be at most 200 characters.'
    }
    return null
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    const err = validateName(name)
    setNameError(err)
    if (err) {
      nameRef.current?.focus()
      return
    }
    updateMutation.mutate()
  }

  return (
    <Card className="border border-line-300 bg-drafting-0 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-200 pb-4">
        <div>
          <h2 id="edit-project-heading" className="text-graphite-900">
            Project Administration
          </h2>
          <p className="mt-0.5 text-[13px] text-graphite-700">
            Update permitted project metadata or initiate safe archival.
          </p>
        </div>

        <Button type="button" onClick={onRequestArchive} variant="danger-outline">
          Archive project
        </Button>
      </div>

      {formError && (
        <Alert
          role="alert"
          className="mt-4 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
        >
          {formError}
        </Alert>
      )}

      <form
        onSubmit={handleSubmit}
        noValidate
        aria-labelledby="edit-project-heading"
        className="mt-4 space-y-4"
      >
        <div>
          <label
            htmlFor="project-name-input"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Project name <span aria-hidden="true">*</span>
          </label>
          <Input
            ref={nameRef}
            id="project-name-input"
            name="name"
            type="text"
            maxLength={200}
            required
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              if (nameError) setNameError(null)
            }}
            onBlur={() => {
              if (name) setNameError(validateName(name))
            }}
            aria-invalid={nameError ? 'true' : 'false'}
            aria-describedby={nameError ? 'project-name-error' : undefined}
            className="mt-1 block w-full"
          />
          {nameError && (
            <p id="project-name-error" className="mt-1 text-[12px] text-hazard-crimson-700">
              {nameError}
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor="project-description-input"
            className="block text-[12px] font-semibold text-graphite-700"
          >
            Description
          </label>
          <Textarea
            id="project-description-input"
            name="description"
            rows={3}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="mt-1 block w-full"
          />
        </div>

        <Button type="submit" disabled={updateMutation.isPending} variant="primary">
          {updateMutation.isPending ? 'Saving changes...' : 'Save project details'}
        </Button>
      </form>
    </Card>
  )
}

export function ProjectDetailPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()
  const { pushToast } = useToast()

  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false)
  const archiveDialogRef = useRef<HTMLDialogElement>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  useEffect(() => {
    const dialog = archiveDialogRef.current
    if (!dialog) {
      return
    }
    if (archiveConfirmOpen) {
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
  }, [archiveConfirmOpen])

  const archiveMutation = useMutation({
    mutationFn: () => projectApi.archive(projectId),
    onSuccess: (updated) => {
      setArchiveConfirmOpen(false)
      setActionError(null)
      setStatusMessage(`Archived project '${updated.name}'.`)
      queryClient.setQueryData(['project', projectId], updated)
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
      pushToast({
        tone: 'info',
        title: 'Project archived',
        description: `${updated.name} is now in read-only archival mode.`,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to archive project.'
      setArchiveConfirmOpen(false)
      setStatusMessage(null)
      setActionError(msg)
      pushToast({ tone: 'error', title: 'Archive blocked', description: msg })
    },
  })

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="project-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700 bg-hazard-crimson-100 p-6">
          <h1 id="project-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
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
      <section aria-label="Loading project" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project details...</span>
          <CardListSkeleton cards={3} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError) {
    const err = projectQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="project-error-heading" className="atlas-page">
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
          <h1 id="project-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Project Access Denied' : 'Project Unavailable'}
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
  const canManageProject = project.my_permissions.includes('project:manage')
  const canManageMemberships = project.my_permissions.includes('membership:read')
  const canReadContractors = project.my_permissions.includes('contractor:read')
  const canReadWorkZones = project.my_permissions.includes('work_zone:read')
  const canReadAudit = project.my_permissions.includes('audit:read')
  const canReadCoordination =
    project.my_permissions.includes('work_package:read') ||
    project.my_permissions.includes('reservation:read')

  const tools: Array<{
    to: string
    label: string
    description: string
    icon: IconName
    primary?: boolean
  }> = [
    ...(canReadCoordination
      ? [
          {
            to: `/projects/${project.id}/coordination`,
            label: 'Coordination workspace',
            description: '3D conflicts, dependencies, evidence & inspection',
            icon: 'sliders' as const,
            primary: true,
          },
        ]
      : []),
    ...(canReadWorkZones
      ? [
          {
            to: `/projects/${project.id}/work-zones`,
            label: 'Work zones map',
            description: 'PostGIS boundary polygons & lifecycle state',
            icon: 'map' as const,
          },
          {
            to: `/projects/${project.id}/spatial-analysis`,
            label: 'Spatial analysis',
            description: 'Intersection, proximity, boundary distance & buffer tools',
            icon: 'search' as const,
          },
        ]
      : []),
    ...(canReadContractors
      ? [
          {
            to: `/projects/${project.id}/contractors`,
            label: 'Contractor roster',
            description: 'Manage participating contractors & contacts',
            icon: 'building' as const,
          },
        ]
      : []),
    ...(canManageMemberships
      ? [
          {
            to: `/projects/${project.id}/members`,
            label: 'Manage memberships',
            description: 'Assign official roles & contractor bindings',
            icon: 'users' as const,
          },
        ]
      : []),
    {
      to: `/projects/${project.id}/activities`,
      label: 'Activity compatibility',
      description: 'Configure symmetric activity conflict rules',
      icon: 'layers' as const,
    },
    {
      to: `/projects/${project.id}/checklists`,
      label: 'Activity checklists',
      description: 'Required evidence photo templates & overrides',
      icon: 'clipboardCheck' as const,
    },
    ...(canReadAudit
      ? [
          {
            to: `/projects/${project.id}/audit`,
            label: 'Audit trail',
            description: 'Immutable append-only history ledger',
            icon: 'history' as const,
          },
        ]
      : []),
    {
      to: '/projects',
      label: 'All projects',
      description: 'Return to authorised project directory',
      icon: 'projects' as const,
    },
  ]

  return (
    <section
      aria-labelledby="project-detail-heading"
      className="atlas-page flex flex-1 flex-col"
    >
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-6">
        <div className="min-w-0">
          <Breadcrumbs
            items={[
              { label: 'Work-Zone Map', to: '/' },
              { label: 'Projects', to: '/projects' },
              { label: project.name },
            ]}
          />
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
              Project Overview
            </span>
            {project.status === 'ACTIVE' ? (
              <Badge className="border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
                ACTIVE
              </Badge>
            ) : (
              <Badge className="border border-line-300 bg-survey-50 text-graphite-500">
                ARCHIVED
              </Badge>
            )}
            <Badge className="border border-line-300 bg-drafting-0 tabular-nums-mono text-graphite-700">
              {project.my_role_code}
            </Badge>
            <Badge className="border border-survey-blue-700/40 bg-survey-blue-100 tabular-nums-mono text-survey-blue-700">
              ZONE MODE: {project.zone_mode ?? 'DYNAMIC'}
            </Badge>
          </div>
          <h1 id="project-detail-heading" className="mt-1 text-graphite-900">
            {project.name}
          </h1>
          <p className="mt-1 tabular-nums-mono text-[12px] text-graphite-700">
            PROJECT ID: {project.id}
          </p>
        </div>
      </header>

      <nav className="project-tools" aria-label="Project tools">
        <div>
          {tools.map((tool) => (
            <Link
              key={tool.to}
              to={tool.to}
              className={`flex items-center justify-between gap-3 rounded-record border p-4 transition-colors ${
                tool.primary
                  ? 'border-survey-blue-700 bg-survey-blue-700 text-drafting-0 hover:bg-[#1B4B61]'
                  : 'border-line-300 bg-drafting-0 text-graphite-900 hover:bg-survey-50'
              }`}
            >
              <div className="flex min-w-0 items-start gap-3">
                <span
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-control ${
                    tool.primary
                      ? 'bg-[#1B4B61] text-drafting-0'
                      : 'bg-survey-blue-100 text-survey-blue-700'
                  }`}
                >
                  <Icon name={tool.icon} size={18} />
                </span>
                <div className="min-w-0">
                  <span className="block text-[14px] font-semibold">{tool.label}</span>
                  <span
                    className={`mt-0.5 block text-[12px] leading-[18px] ${
                      tool.primary ? 'text-navigation-muted' : 'text-graphite-700'
                    }`}
                  >
                    {tool.description}
                  </span>
                </div>
              </div>
              <Icon
                name="arrow"
                size={16}
                className={`shrink-0 ${tool.primary ? 'text-drafting-0' : 'text-graphite-500'}`}
              />
            </Link>
          ))}
        </div>
      </nav>

      {statusMessage && (
        <Alert
          role="status"
          className="border border-survey-blue-700 bg-survey-blue-100 px-3.5 py-2.5 text-[13px] text-survey-blue-700"
        >
          {statusMessage}
        </Alert>
      )}

      {actionError && (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-3.5 py-2.5 text-[13px] text-hazard-crimson-700"
        >
          {actionError}
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="border border-line-300 bg-drafting-0 p-6">
          <h2 className="text-graphite-900">Programme Metadata &amp; Scope</h2>

          <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
            {project.description || 'No project description recorded.'}
          </p>

          <dl className="mt-4 grid grid-cols-1 gap-3 rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Your Project Role</dt>
              <dd className="mt-0.5 tabular-nums-mono text-graphite-900">{project.my_role_code}</dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Active Contractors</dt>
              <dd className="mt-0.5 tabular-nums-mono text-graphite-900">
                {project.active_contractor_count}
              </dd>
            </div>
            {project.active_member_count !== null && (
              <div>
                <dt className="text-[12px] font-semibold text-graphite-700">Active Members</dt>
                <dd className="mt-0.5 tabular-nums-mono text-graphite-900">
                  {project.active_member_count}
                </dd>
              </div>
            )}
            {project.my_contractor_id && (
              <div>
                <dt className="text-[12px] font-semibold text-graphite-700">Bound Contractor ID</dt>
                <dd className="mt-0.5 break-all tabular-nums-mono text-[12px] text-graphite-900">
                  {project.my_contractor_id}
                </dd>
              </div>
            )}
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Zone Management Mode</dt>
              <dd className="mt-0.5 tabular-nums-mono text-graphite-900">
                {project.zone_mode ?? 'DYNAMIC'}
              </dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Created (IST)</dt>
              <dd className="mt-0.5 tabular-nums-mono text-[12px] text-graphite-700">
                {formatAppDateTime(project.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-[12px] font-semibold text-graphite-700">Updated (IST)</dt>
              <dd className="mt-0.5 tabular-nums-mono text-[12px] text-graphite-700">
                {formatAppDateTime(project.updated_at)}
              </dd>
            </div>
          </dl>
        </Card>

        {canManageProject && project.status === 'ACTIVE' && (
          <div className="space-y-4">
            <Card className="border border-line-300 bg-drafting-0 p-6">
              <div className="border-b border-line-200 pb-3">
                <h2 className="text-graphite-900">Zone Management Mode</h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Switch between editable Dynamic Zones and fixed Static Zones. Both datasets and
                  historical assignments remain preserved across switches.
                </p>
              </div>
              <div className="mt-4">
                <ProjectZoneModeControl
                  projectId={project.id}
                  projectName={project.name}
                  currentMode={project.zone_mode ?? 'DYNAMIC'}
                  canManage={canManageProject}
                  isProjectActive={project.status === 'ACTIVE'}
                  onModeSwitched={(res) => {
                    setStatusMessage(
                      `Switched zone management mode from ${res.previous_mode} to ${res.current_mode}.`,
                    )
                  }}
                />
              </div>
            </Card>

            <EditProjectForm
              key={`${project.id}-${project.updated_at}`}
              project={project}
              onSaved={(updated) => {
                queryClient.setQueryData(['project', projectId], updated)
                void queryClient.invalidateQueries({ queryKey: ['projects'] })
                setStatusMessage(`Updated metadata for project '${updated.name}'.`)
              }}
              onRequestArchive={() => setArchiveConfirmOpen(true)}
            />
          </div>
        )}

        {project.status === 'ARCHIVED' && (
          <Card className="border border-line-300 bg-survey-50 p-6">
            <h2 className="text-[16px] font-semibold text-graphite-900">
              Archived Read-Only State
            </h2>
            <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
              This project is archived. Historical memberships, contractor associations, and
              operational audit records remain readable while configuration mutations are locked.
            </p>
          </Card>
        )}
      </div>

      <Dialog
        ref={archiveDialogRef}
        aria-labelledby="archive-project-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setArchiveConfirmOpen(false)
        }}
        className="m-auto w-full max-w-md"
      >
        {archiveConfirmOpen && (
          <div>
            <h1
              id="archive-project-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              Archive Project?
            </h1>
            <p className="mt-2 text-[14px] leading-[22px] text-graphite-700">
              Archiving <strong>{project.name}</strong> transitions the project to read-only
              status while preserving all historical memberships, contractor associations, work
              records, and audit events. Archiving succeeds only when no open work packages or
              confirmed reservations remain.
            </p>
            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => setArchiveConfirmOpen(false)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={archiveMutation.isPending}
                onClick={() => archiveMutation.mutate()}
                variant="danger"
              >
                {archiveMutation.isPending ? 'Archiving...' : 'Confirm archive'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
