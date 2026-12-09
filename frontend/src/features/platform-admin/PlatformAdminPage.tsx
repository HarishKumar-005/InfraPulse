import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  Input,
  Select,
  Table,
  Textarea,
} from '../../components/ui/Primitives'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { platformApi } from '../../services/platformApi'
import type { EmailDeliveryStatus } from '../../types/platformAdmin'
import { formatAppDateTime } from '../../utils/dateTime'

type PlatformTab = 'projects' | 'admins' | 'audit'
type OnboardingMode = 'direct' | 'invite'

interface DeliveryBannerState {
  status: EmailDeliveryStatus
  message: string
  fallbackUrl: string | null
  recipientEmail: string
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback
}

function statusBadgeTone(status: string): string {
  if (status === 'ACCEPTED') {
    return 'border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700'
  }
  if (status === 'REVOKED' || status === 'EXPIRED' || status === 'ARCHIVED') {
    return 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
  }
  return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
}

export function PlatformAdminPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isPlatformAdmin = Boolean(user?.is_platform_admin)

  const [activeTab, setActiveTab] = useState<PlatformTab>('projects')
  const [statusFilter, setStatusFilter] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null)
  const [feedbackBanner, setFeedbackBanner] = useState<{
    tone: 'success' | 'error'
    text: string
  } | null>(null)
  const [deliveryBanner, setDeliveryBanner] = useState<DeliveryBannerState | null>(null)
  const [copiedUrl, setCopiedUrl] = useState(false)

  // Create project modal state
  const createDialogRef = useRef<HTMLDialogElement>(null)
  const [newProjectName, setNewProjectName] = useState('')
  const [newProjectDesc, setNewProjectDesc] = useState('')
  const [onboardingMode, setOnboardingMode] = useState<OnboardingMode>('direct')
  const [initialAdminUserId, setInitialAdminUserId] = useState('')
  const [initialAdminEmail, setInitialAdminEmail] = useState('')
  const [createError, setCreateError] = useState<string | null>(null)

  // Project detail management forms
  const [assignExistingUserId, setAssignExistingUserId] = useState('')
  const [inviteEmail, setInviteEmail] = useState('')

  // Platform admins tab state
  const [includeInactiveAdmins, setIncludeInactiveAdmins] = useState(false)
  const [grantAdminUserId, setGrantAdminUserId] = useState('')

  // System audit tab state
  const [auditScope, setAuditScope] = useState<'ALL' | 'PLATFORM_ONLY' | 'PROJECT'>('ALL')
  const [auditProjectId, setAuditProjectId] = useState('')
  const [auditAction, setAuditAction] = useState('')
  const [auditOffset, setAuditOffset] = useState(0)

  const projectsQuery = useQuery({
    queryKey: ['platform-admin', 'projects', statusFilter, searchInput],
    queryFn: () =>
      platformApi.listProjects({
        status: statusFilter || undefined,
        search: searchInput || undefined,
        limit: 100,
        offset: 0,
      }),
    enabled: isPlatformAdmin,
  })

  const usersQuery = useQuery({
    queryKey: ['platform-admin', 'users'],
    queryFn: () => platformApi.listUsers(undefined, 200),
    enabled: isPlatformAdmin,
  })

  const effectiveProjectId = useMemo(() => {
    if (selectedProjectId) return selectedProjectId
    return projectsQuery.data?.items[0]?.id ?? null
  }, [projectsQuery.data?.items, selectedProjectId])

  const projectDetailQuery = useQuery({
    queryKey: ['platform-admin', 'project', effectiveProjectId],
    queryFn: () => platformApi.getProject(effectiveProjectId!),
    enabled: isPlatformAdmin && Boolean(effectiveProjectId) && activeTab === 'projects',
  })

  const platformAdminsQuery = useQuery({
    queryKey: ['platform-admin', 'platform-admins', includeInactiveAdmins],
    queryFn: () => platformApi.listPlatformAdmins(includeInactiveAdmins),
    enabled: isPlatformAdmin && activeTab === 'admins',
  })

  const auditQuery = useQuery({
    queryKey: ['platform-admin', 'audit', auditScope, auditProjectId, auditAction, auditOffset],
    queryFn: () =>
      platformApi.listAuditEvents({
        scope: auditScope,
        projectId: auditScope === 'PROJECT' && auditProjectId ? auditProjectId : undefined,
        action: auditAction || undefined,
        limit: 25,
        offset: auditOffset,
      }),
    enabled: isPlatformAdmin && activeTab === 'audit',
  })

  function invalidatePlatformQueries(projectId?: string) {
    void queryClient.invalidateQueries({ queryKey: ['platform-admin'] })
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
    if (projectId) {
      void queryClient.invalidateQueries({ queryKey: ['platform-admin', 'project', projectId] })
    }
  }

  function handleDeliveryResult(
    recipientEmail: string,
    status: EmailDeliveryStatus,
    deliveryError: string | null,
    oneTimeUrl: string | null,
  ) {
    setCopiedUrl(false)
    if (status === 'SENT') {
      setDeliveryBanner({
        status,
        recipientEmail,
        message: `Invitation email delivered via configured SMTP server to ${recipientEmail}.`,
        fallbackUrl: null,
      })
      return
    }
    setDeliveryBanner({
      status,
      recipientEmail,
      message:
        deliveryError ||
        'Email delivery could not be completed. Share the single-use invitation link below once through a secure channel.',
      fallbackUrl: oneTimeUrl,
    })
  }

  const createProjectMutation = useMutation({
    mutationFn: platformApi.createProject,
    onSuccess: (res) => {
      createDialogRef.current?.close()
      setNewProjectName('')
      setNewProjectDesc('')
      setInitialAdminUserId('')
      setInitialAdminEmail('')
      setCreateError(null)
      setSelectedProjectId(res.project.project.id)
      invalidatePlatformQueries(res.project.project.id)

      if (res.assignment_mode === 'INVITATION_ISSUED') {
        setFeedbackBanner({
          tone: 'success',
          text: `Created project "${res.project.project.name}" and issued initial Project Administrator invitation.`,
        })
        handleDeliveryResult(
          res.project.invitations[0]?.invited_email ?? initialAdminEmail,
          res.invitation_delivery_status,
          res.invitation_delivery_error,
          res.one_time_invitation_url,
        )
      } else {
        setDeliveryBanner(null)
        setFeedbackBanner({
          tone: 'success',
          text: `Created project "${res.project.project.name}" with active Project Administrator assigned.`,
        })
      }
    },
    onError: (err) => {
      setCreateError(errorMessage(err, 'Failed to create project.'))
    },
  })

  const assignProjectAdminMutation = useMutation({
    mutationFn: ({ projectId, userId }: { projectId: string; userId: string }) =>
      platformApi.assignProjectAdmin(projectId, { user_id: userId }),
    onSuccess: (detail) => {
      setAssignExistingUserId('')
      setFeedbackBanner({
        tone: 'success',
        text: `Assigned Project Administrator on "${detail.project.name}".`,
      })
      invalidatePlatformQueries(detail.project.id)
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not assign Project Administrator.'),
      })
    },
  })

  const issueInviteMutation = useMutation({
    mutationFn: ({ projectId, email }: { projectId: string; email: string }) =>
      platformApi.issueInvitation(projectId, { email }),
    onSuccess: (res) => {
      setInviteEmail('')
      setFeedbackBanner({
        tone: 'success',
        text: `Issued Project Administrator invitation for ${res.invitation.invited_email}.`,
      })
      handleDeliveryResult(
        res.invitation.invited_email,
        res.delivery_status,
        res.delivery_error,
        res.one_time_invitation_url,
      )
      invalidatePlatformQueries(effectiveProjectId ?? undefined)
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not issue invitation.'),
      })
    },
  })

  const revokeInviteMutation = useMutation({
    mutationFn: ({ projectId, invitationId }: { projectId: string; invitationId: string }) =>
      platformApi.revokeInvitation(projectId, invitationId),
    onSuccess: (res) => {
      setFeedbackBanner({
        tone: 'success',
        text: `Revoked pending invitation for ${res.invitation.invited_email}.`,
      })
      invalidatePlatformQueries(effectiveProjectId ?? undefined)
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not revoke invitation.'),
      })
    },
  })

  const archiveProjectMutation = useMutation({
    mutationFn: (projectId: string) => platformApi.archiveProject(projectId),
    onSuccess: (detail) => {
      setFeedbackBanner({
        tone: 'success',
        text: `Archived project "${detail.project.name}".`,
      })
      invalidatePlatformQueries(detail.project.id)
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not archive project.'),
      })
    },
  })

  const grantPlatformAdminMutation = useMutation({
    mutationFn: (userId: string) => platformApi.grantPlatformAdmin({ user_id: userId }),
    onSuccess: (res) => {
      setGrantAdminUserId('')
      setFeedbackBanner({
        tone: 'success',
        text: `Granted PLATFORM_ADMINISTRATOR to ${res.assignment.user_display_name} (${res.assignment.user_email}).`,
      })
      invalidatePlatformQueries()
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not grant Platform Administrator role.'),
      })
    },
  })

  const revokePlatformAdminMutation = useMutation({
    mutationFn: (userId: string) => platformApi.revokePlatformAdmin(userId),
    onSuccess: (res) => {
      setFeedbackBanner({
        tone: 'success',
        text: `Revoked PLATFORM_ADMINISTRATOR from ${res.assignment.user_display_name}.`,
      })
      invalidatePlatformQueries()
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not revoke Platform Administrator role.'),
      })
    },
  })

  if (!isPlatformAdmin) {
    return (
      <section aria-labelledby="platform-denied-heading" className="atlas-page">
        <Card className="max-w-xl p-6">
          <h1 id="platform-denied-heading" className="text-[20px] font-semibold text-graphite-900">
            Platform Administrator Access Required
          </h1>
          <Alert className="mt-3 border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
            Your account does not hold the system-level <code>PLATFORM_ADMINISTRATOR</code> privilege.
            Project roles alone do not grant installation governance access.
          </Alert>
          <div className="mt-4">
            <Link to="/projects" className="text-[13px] font-semibold text-survey-blue-700 underline">
              Return to authorised Projects
            </Link>
          </div>
        </Card>
      </section>
    )
  }

  function openCreateDialog() {
    setCreateError(null)
    setCreateProjectDefaults()
    createDialogRef.current?.showModal()
  }

  function setCreateProjectDefaults() {
    setNewProjectName('')
    setNewProjectDesc('')
    setOnboardingMode('direct')
    const firstActive = usersQuery.data?.items[0]
    setInitialAdminUserId(firstActive?.id ?? '')
    setInitialAdminEmail('')
  }

  function handleCreateSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreateError(null)
    const trimmedName = newProjectName.trim()
    if (!trimmedName) {
      setCreateError('Project name is required.')
      return
    }
    if (onboardingMode === 'direct') {
      if (!initialAdminUserId) {
        setCreateError('Select an active installation user for initial Project Administrator.')
        return
      }
      createProjectMutation.mutate({
        name: trimmedName,
        description: newProjectDesc.trim() || null,
        initial_admin_user_id: initialAdminUserId,
        send_invitation: false,
      })
      return
    }
    const trimmedEmail = initialAdminEmail.trim().toLowerCase()
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setCreateError('Enter a valid email address for the initial Project Administrator invitation.')
      return
    }
    createProjectMutation.mutate({
      name: trimmedName,
      description: newProjectDesc.trim() || null,
      initial_admin_email: trimmedEmail,
      send_invitation: true,
    })
  }

  async function handleCopyFallbackUrl(url: string) {
    try {
      await navigator.clipboard.writeText(url)
      setCopiedUrl(true)
    } catch {
      setCopiedUrl(false)
    }
  }

  const eligibleForPlatformAdmin = (usersQuery.data?.items ?? []).filter(
    (u) => u.is_active && !u.is_platform_admin,
  )

  return (
    <section aria-labelledby="platform-admin-heading" className="atlas-page flex flex-1 flex-col gap-5">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wider text-survey-blue-700">
            System-Level Administration
          </p>
          <h1 id="platform-admin-heading" className="mt-1 text-graphite-900">
            Platform Administration
          </h1>
          <p className="mt-1 max-w-2xl text-[13.5px] text-graphite-700">
            Manage installation-wide projects, initial Project Administrator onboarding, Platform
            Administrator privileges, and immutable system audit history.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="primary" onClick={openCreateDialog}>
            + Create Project
          </Button>
        </div>
      </header>

      <div className="flex flex-wrap gap-2 border-b border-line-200 pb-3" role="tablist" aria-label="Platform Administration Sections">
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === 'projects'}
          variant={activeTab === 'projects' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('projects')}
        >
          Projects &amp; Onboarding
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === 'admins'}
          variant={activeTab === 'admins' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('admins')}
        >
          Platform Administrators
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === 'audit'}
          variant={activeTab === 'audit' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('audit')}
        >
          System Audit Trail
        </Button>
      </div>

      {feedbackBanner && (
        <Alert
          className={`border p-3.5 ${
            feedbackBanner.tone === 'error'
              ? 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
              : 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
          }`}
        >
          <div className="flex items-center justify-between gap-3">
            <span className="font-medium">{feedbackBanner.text}</span>
            <Button type="button" variant="secondary" onClick={() => setFeedbackBanner(null)}>
              Dismiss
            </Button>
          </div>
        </Alert>
      )}

      {deliveryBanner && (
        <Alert
          className={`border p-4 ${
            deliveryBanner.status === 'SENT'
              ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
              : 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
          }`}
        >
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="text-[13px]">
                {deliveryBanner.status === 'SENT'
                  ? 'Invitation Email Delivered'
                  : 'One-Time Fallback Invitation Link'}
              </strong>
              <Button type="button" variant="secondary" onClick={() => setDeliveryBanner(null)}>
                Close Notice
              </Button>
            </div>
            <p className="text-[13px]">{deliveryBanner.message}</p>
            {deliveryBanner.fallbackUrl && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <Input
                  readOnly
                  aria-label="One-time fallback invitation URL"
                  value={deliveryBanner.fallbackUrl}
                  className="min-w-[260px] flex-1 font-mono text-[12px]"
                />
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => void handleCopyFallbackUrl(deliveryBanner.fallbackUrl!)}
                >
                  {copiedUrl ? 'Copied' : 'Copy link'}
                </Button>
              </div>
            )}
          </div>
        </Alert>
      )}

      {activeTab === 'projects' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <Card className="border border-line-300 bg-drafting-0 p-5">
              <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                <div className="min-w-[200px] flex-1">
                  <label htmlFor="platform-proj-search" className="block text-[12px] font-semibold text-graphite-700">
                    Search projects
                  </label>
                  <Input
                    id="platform-proj-search"
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    placeholder="Filter by project name..."
                    className="mt-1 w-full"
                  />
                </div>
                <div>
                  <label htmlFor="platform-proj-status" className="block text-[12px] font-semibold text-graphite-700">
                    Status
                  </label>
                  <Select
                    id="platform-proj-status"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="mt-1"
                  >
                    <option value="">All statuses</option>
                    <option value="ACTIVE">ACTIVE</option>
                    <option value="ARCHIVED">ARCHIVED</option>
                  </Select>
                </div>
              </div>

              {projectsQuery.isLoading ? (
                <p className="text-[13px] text-graphite-700">Loading installation project directory...</p>
              ) : projectsQuery.isError ? (
                <Alert className="border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
                  {errorMessage(projectsQuery.error, 'Failed to load installation projects.')}
                </Alert>
              ) : (projectsQuery.data?.items.length ?? 0) === 0 ? (
                <p className="text-[13px] text-graphite-700">
                  No projects match the current filters.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <thead>
                      <tr>
                        <th>Project</th>
                        <th>Status</th>
                        <th>Admins</th>
                        <th>Pending Invites</th>
                        <th>Members</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {projectsQuery.data?.items.map((proj) => {
                        const isSelected = proj.id === effectiveProjectId
                        return (
                          <tr key={proj.id} className={isSelected ? 'bg-survey-blue-100/50' : ''}>
                            <td>
                              <div className="font-semibold text-graphite-900">{proj.name}</div>
                              {proj.description && (
                                <div className="text-[12px] text-graphite-500 line-clamp-1">
                                  {proj.description}
                                </div>
                              )}
                            </td>
                            <td>
                              <Badge className={`whitespace-nowrap ${statusBadgeTone(proj.status)}`}>
                                {proj.status}
                              </Badge>
                            </td>
                            <td className="font-mono text-[12px]">{proj.active_admin_count}</td>
                            <td className="font-mono text-[12px]">{proj.pending_invitation_count}</td>
                            <td className="font-mono text-[12px]">{proj.active_member_count}</td>
                            <td>
                              <Button
                                type="button"
                                variant={isSelected ? 'primary' : 'secondary'}
                                onClick={() => setSelectedProjectId(proj.id)}
                              >
                                {isSelected ? 'Inspecting' : 'Manage'}
                              </Button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </Table>
                </div>
              )}
            </Card>
          </div>

          <div className="space-y-4 lg:col-span-5">
            <Card className="border border-line-300 bg-drafting-0 p-5">
              {!effectiveProjectId ? (
                <p className="text-[13px] text-graphite-700">
                  Select a project from the directory to manage Project Administrators and invitations.
                </p>
              ) : projectDetailQuery.isLoading ? (
                <p className="text-[13px] text-graphite-700">Loading project onboarding state...</p>
              ) : projectDetailQuery.isError ? (
                <Alert className="border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
                  {errorMessage(projectDetailQuery.error, 'Could not load project detail.')}
                </Alert>
              ) : projectDetailQuery.data ? (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line-300 pb-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-[18px] font-semibold text-graphite-900">
                          {projectDetailQuery.data.project.name}
                        </h2>
                        <Badge className={`whitespace-nowrap ${statusBadgeTone(projectDetailQuery.data.project.status)}`}>
                          {projectDetailQuery.data.project.status}
                        </Badge>
                      </div>
                      {projectDetailQuery.data.project.description && (
                        <p className="mt-1 text-[13px] text-graphite-700">
                          {projectDetailQuery.data.project.description}
                        </p>
                      )}
                      <p className="mt-1 font-mono text-[11px] text-graphite-500">
                        Active packages: {projectDetailQuery.data.active_work_package_count} · Confirmed reservations:{' '}
                        {projectDetailQuery.data.confirmed_reservation_count}
                      </p>
                    </div>
                    {projectDetailQuery.data.project.status === 'ACTIVE' && (
                      <Button
                        type="button"
                        variant="danger-outline"
                        disabled={archiveProjectMutation.isPending}
                        onClick={() => archiveProjectMutation.mutate(projectDetailQuery.data!.project.id)}
                      >
                        Archive Project
                      </Button>
                    )}
                  </div>

                  <div>
                    <h3 className="text-[14px] font-semibold text-graphite-900">
                      Project Administrators ({projectDetailQuery.data.project_admins.length})
                    </h3>
                    {projectDetailQuery.data.project_admins.length === 0 ? (
                      <p className="mt-2 text-[12px] text-graphite-500">
                        No active Project Administrator assigned yet (onboarding pending).
                      </p>
                    ) : (
                      <ul className="mt-2 divide-y divide-line-200 rounded-control border border-line-200">
                        {projectDetailQuery.data.project_admins.map((admin) => (
                          <li key={admin.membership_id} className="flex items-center justify-between gap-2 px-3 py-2 text-[13px]">
                            <div>
                              <div className="font-semibold text-graphite-900">{admin.user_display_name}</div>
                              <div className="text-[12px] text-graphite-500">{admin.user_email}</div>
                            </div>
                            <Badge className="whitespace-nowrap border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
                              PROJECT_ADMINISTRATOR
                            </Badge>
                          </li>
                        ))}
                      </ul>
                    )}

                    {projectDetailQuery.data.project.status === 'ACTIVE' && (
                      <form
                        className="mt-3 flex flex-wrap items-end gap-2"
                        onSubmit={(e) => {
                          e.preventDefault()
                          if (!assignExistingUserId) return
                          assignProjectAdminMutation.mutate({
                            projectId: projectDetailQuery.data!.project.id,
                            userId: assignExistingUserId,
                          })
                        }}
                      >
                        <div className="min-w-[180px] flex-1">
                          <label htmlFor="assign-existing-pa" className="block text-[12px] font-semibold text-graphite-700">
                            Assign existing active user
                          </label>
                          <Select
                            id="assign-existing-pa"
                            value={assignExistingUserId}
                            onChange={(e) => setAssignExistingUserId(e.target.value)}
                            className="mt-1 w-full"
                          >
                            <option value="">Select user...</option>
                            {usersQuery.data?.items.map((u) => (
                              <option key={u.id} value={u.id}>
                                {u.display_name} ({u.email})
                              </option>
                            ))}
                          </Select>
                        </div>
                        <Button
                          type="submit"
                          variant="secondary"
                          disabled={!assignExistingUserId || assignProjectAdminMutation.isPending}
                        >
                          Assign PA
                        </Button>
                      </form>
                    )}
                  </div>

                  <div className="border-t border-line-300 pt-4">
                    <h3 className="text-[14px] font-semibold text-graphite-900">
                      Project Admin Invitations ({projectDetailQuery.data.invitations.length})
                    </h3>
                    {projectDetailQuery.data.project.status === 'ACTIVE' && (
                      <form
                        className="mt-2 flex flex-wrap items-end gap-2"
                        onSubmit={(e) => {
                          e.preventDefault()
                          const cleaned = inviteEmail.trim().toLowerCase()
                          if (!cleaned) return
                          issueInviteMutation.mutate({
                            projectId: projectDetailQuery.data!.project.id,
                            email: cleaned,
                          })
                        }}
                      >
                        <div className="min-w-[180px] flex-1">
                          <label htmlFor="invite-pa-email" className="block text-[12px] font-semibold text-graphite-700">
                            Invite administrator by email
                          </label>
                          <Input
                            id="invite-pa-email"
                            type="email"
                            value={inviteEmail}
                            onChange={(e) => setInviteEmail(e.target.value)}
                            placeholder="admin.lead@example.com"
                            className="mt-1 w-full"
                          />
                        </div>
                        <Button
                          type="submit"
                          variant="primary"
                          disabled={!inviteEmail.trim() || issueInviteMutation.isPending}
                        >
                          Send Invitation
                        </Button>
                      </form>
                    )}

                    {projectDetailQuery.data.invitations.length > 0 && (
                      <div className="mt-3 overflow-x-auto">
                        <Table>
                          <thead>
                            <tr>
                              <th>Email</th>
                              <th>Status</th>
                              <th>Expires</th>
                              <th>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {projectDetailQuery.data.invitations.map((inv) => (
                              <tr key={inv.id}>
                                <td className="text-[12px]">{inv.invited_email}</td>
                                <td>
                                  <Badge className={`whitespace-nowrap ${statusBadgeTone(inv.status)}`}>
                                    {inv.status}
                                  </Badge>
                                </td>
                                <td className="font-mono text-[11px]">
                                  {formatAppDateTime(inv.expires_at)}
                                </td>
                                <td>
                                  {inv.status === 'PENDING' ? (
                                    <Button
                                      type="button"
                                      variant="danger-outline"
                                      disabled={revokeInviteMutation.isPending}
                                      onClick={() =>
                                        revokeInviteMutation.mutate({
                                          projectId: projectDetailQuery.data!.project.id,
                                          invitationId: inv.id,
                                        })
                                      }
                                    >
                                      Revoke
                                    </Button>
                                  ) : (
                                    <span className="text-[11px] text-graphite-500">—</span>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </Table>
                      </div>
                    )}
                  </div>
                </div>
              ) : null}
            </Card>
          </div>
        </div>
      )}

      {activeTab === 'admins' && (
        <Card className="space-y-5 border border-line-300 bg-drafting-0 p-5">
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-line-300 pb-4">
            <div>
              <h2 className="text-[18px] font-semibold text-graphite-900">
                Platform Administrator Governance
              </h2>
              <p className="text-[13px] text-graphite-700">
                System-level privilege for creating projects, onboarding initial Project Administrators,
                and managing platform admins. At least one active Platform Administrator must remain.
              </p>
            </div>
            <label className="flex items-center gap-2 text-[13px] text-graphite-700">
              <Input
                type="checkbox"
                checked={includeInactiveAdmins}
                onChange={(e) => setIncludeInactiveAdmins(e.target.checked)}
              />
              Show revoked assignments
            </label>
          </div>

          <form
            className="flex flex-wrap items-end gap-3 rounded-control border border-line-200 bg-survey-50 p-3.5"
            onSubmit={(e) => {
              e.preventDefault()
              if (!grantAdminUserId) return
              grantPlatformAdminMutation.mutate(grantAdminUserId)
            }}
          >
            <div className="min-w-[240px] flex-1">
              <label htmlFor="grant-platform-admin-select" className="block text-[12px] font-semibold text-graphite-700">
                Grant PLATFORM_ADMINISTRATOR to active user
              </label>
              <Select
                id="grant-platform-admin-select"
                value={grantAdminUserId}
                onChange={(e) => setGrantAdminUserId(e.target.value)}
                className="mt-1 w-full"
              >
                <option value="">Select eligible user...</option>
                {eligibleForPlatformAdmin.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.display_name} ({u.email})
                  </option>
                ))}
              </Select>
            </div>
            <Button
              type="submit"
              variant="primary"
              disabled={!grantAdminUserId || grantPlatformAdminMutation.isPending}
            >
              Grant Platform Admin
            </Button>
          </form>

          {platformAdminsQuery.isLoading ? (
            <p className="text-[13px] text-graphite-700">Loading Platform Administrator roster...</p>
          ) : platformAdminsQuery.isError ? (
            <Alert className="border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
              {errorMessage(platformAdminsQuery.error, 'Could not load Platform Administrators.')}
            </Alert>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <thead>
                  <tr>
                    <th>Operator</th>
                    <th>Email</th>
                    <th>Status</th>
                    <th>Assigned</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {platformAdminsQuery.data?.items.map((item) => {
                    const isLastActive =
                      item.is_active && (platformAdminsQuery.data?.active_count ?? 0) <= 1
                    return (
                      <tr key={item.id}>
                        <td className="font-semibold text-graphite-900">{item.user_display_name}</td>
                        <td className="text-[13px]">{item.user_email}</td>
                        <td>
                          <Badge
                            className={`whitespace-nowrap ${statusBadgeTone(item.is_active ? 'ACTIVE' : 'REVOKED')}`}
                          >
                            {item.is_active ? 'ACTIVE' : 'REVOKED'}
                          </Badge>
                        </td>
                        <td className="font-mono text-[12px]">{formatAppDateTime(item.assigned_at)}</td>
                        <td>
                          {item.is_active ? (
                            <Button
                              type="button"
                              variant="danger-outline"
                              disabled={isLastActive || revokePlatformAdminMutation.isPending}
                              title={
                                isLastActive
                                  ? 'At least one active Platform Administrator is required.'
                                  : undefined
                              }
                              onClick={() => revokePlatformAdminMutation.mutate(item.user_id)}
                            >
                              {isLastActive ? 'Last Admin Protected' : 'Revoke'}
                            </Button>
                          ) : (
                            <span className="text-[12px] text-graphite-500">Revoked</span>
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

      {activeTab === 'audit' && (
        <Card className="space-y-4 border border-line-300 bg-drafting-0 p-5">
          <div className="flex flex-wrap items-end gap-3 border-b border-line-300 pb-4">
            <div>
              <label htmlFor="platform-audit-scope" className="block text-[12px] font-semibold text-graphite-700">
                Audit Scope
              </label>
              <Select
                id="platform-audit-scope"
                value={auditScope}
                onChange={(e) => {
                  setAuditScope(e.target.value as 'ALL' | 'PLATFORM_ONLY' | 'PROJECT')
                  setAuditOffset(0)
                }}
                className="mt-1"
              >
                <option value="ALL">All installation events</option>
                <option value="PLATFORM_ONLY">Platform governance only</option>
                <option value="PROJECT">Specific project</option>
              </Select>
            </div>

            {auditScope === 'PROJECT' && (
              <div>
                <label htmlFor="platform-audit-project" className="block text-[12px] font-semibold text-graphite-700">
                  Project
                </label>
                <Select
                  id="platform-audit-project"
                  value={auditProjectId}
                  onChange={(e) => {
                    setAuditProjectId(e.target.value)
                    setAuditOffset(0)
                  }}
                  className="mt-1"
                >
                  <option value="">All projects</option>
                  {projectsQuery.data?.items.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </div>
            )}

            <div>
              <label htmlFor="platform-audit-action" className="block text-[12px] font-semibold text-graphite-700">
                Action filter
              </label>
              <Select
                id="platform-audit-action"
                value={auditAction}
                onChange={(e) => {
                  setAuditAction(e.target.value)
                  setAuditOffset(0)
                }}
                className="mt-1"
              >
                <option value="">All actions</option>
                {auditQuery.data?.available_actions.map((act) => (
                  <option key={act} value={act}>
                    {act}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          {auditQuery.isLoading ? (
            <p className="text-[13px] text-graphite-700">Loading system audit events...</p>
          ) : auditQuery.isError ? (
            <Alert className="border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
              {errorMessage(auditQuery.error, 'Could not load system audit events.')}
            </Alert>
          ) : (
            <>
              <div className="overflow-x-auto">
                <Table>
                  <thead>
                    <tr>
                      <th>Occurred At (IST)</th>
                      <th>Actor</th>
                      <th>Role</th>
                      <th>Action</th>
                      <th>Summary</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditQuery.data?.items.map((ev) => (
                      <tr key={ev.id}>
                        <td className="font-mono text-[11px] whitespace-nowrap">
                          {formatAppDateTime(ev.occurred_at)}
                        </td>
                        <td className="text-[12px]">{ev.actor_display_name || ev.actor_user_id || 'System'}</td>
                        <td>
                          <Badge className="whitespace-nowrap border border-line-200 bg-survey-50 text-graphite-700">
                            {ev.actor_role_code || 'SYSTEM'}
                          </Badge>
                        </td>
                        <td className="font-mono text-[11px]">{ev.action}</td>
                        <td className="text-[12px] text-graphite-700">{ev.summary}</td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
              <div className="flex items-center justify-between pt-2 text-[12px] text-graphite-700">
                <span>
                  Showing {auditQuery.data?.items.length ?? 0} of {auditQuery.data?.total ?? 0} events
                </span>
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={auditOffset === 0}
                    onClick={() => setAuditOffset((prev) => Math.max(0, prev - 25))}
                  >
                    Previous
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={(auditQuery.data?.total ?? 0) <= auditOffset + 25}
                    onClick={() => setAuditOffset((prev) => prev + 25)}
                  >
                    Next
                  </Button>
                </div>
              </div>
            </>
          )}
        </Card>
      )}

      <Dialog ref={createDialogRef} aria-labelledby="create-project-dialog-title">
        <form onSubmit={handleCreateSubmit} className="space-y-4 p-2">
          <div className="flex items-start justify-between gap-3 border-b border-line-300 pb-3">
            <div>
              <h2 id="create-project-dialog-title" className="text-[18px] font-semibold text-graphite-900">
                Create Infrastructure Project
              </h2>
              <p className="text-[12px] text-graphite-500">
                Atomically provisions the project with its mandatory initial Project Administrator.
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => createDialogRef.current?.close()}
            >
              Close
            </Button>
          </div>

          {createError && (
            <Alert className="border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
              {createError}
            </Alert>
          )}

          <div>
            <label htmlFor="create-proj-name" className="block text-[12px] font-semibold text-graphite-700">
              Project Name <span aria-hidden="true">*</span>
            </label>
            <Input
              id="create-proj-name"
              required
              maxLength={200}
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              placeholder="e.g., OMR Metro Utility Corridor"
              className="mt-1 w-full"
            />
          </div>

          <div>
            <label htmlFor="create-proj-desc" className="block text-[12px] font-semibold text-graphite-700">
              Description
            </label>
            <Textarea
              id="create-proj-desc"
              rows={3}
              maxLength={2000}
              value={newProjectDesc}
              onChange={(e) => setNewProjectDesc(e.target.value)}
              placeholder="Optional scope notes for contractors and inspectors"
              className="mt-1 w-full"
            />
          </div>

          <fieldset className="space-y-2 rounded-control border border-line-200 bg-survey-50 p-4">
            <legend className="px-1.5 text-[12px] font-semibold text-graphite-900">
              Initial Project Administrator Onboarding *
            </legend>
            <label className="flex items-center gap-2 text-[13px] text-graphite-900">
              <Input
                type="radio"
                name="onboardingMode"
                checked={onboardingMode === 'direct'}
                onChange={() => setOnboardingMode('direct')}
              />
              Assign an existing active installation user immediately
            </label>
            <label className="flex items-center gap-2 text-[13px] text-graphite-900">
              <Input
                type="radio"
                name="onboardingMode"
                checked={onboardingMode === 'invite'}
                onChange={() => setOnboardingMode('invite')}
              />
              Send single-use Project Administrator onboarding invitation by email
            </label>

            {onboardingMode === 'direct' ? (
              <div className="pt-2">
                <label htmlFor="create-proj-admin-select" className="block text-[12px] font-semibold text-graphite-700">
                  Initial Project Administrator
                </label>
                <Select
                  id="create-proj-admin-select"
                  value={initialAdminUserId}
                  onChange={(e) => setInitialAdminUserId(e.target.value)}
                  className="mt-1 w-full"
                >
                  <option value="">Select user...</option>
                  {usersQuery.data?.items.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.display_name} ({u.email})
                    </option>
                  ))}
                </Select>
              </div>
            ) : (
              <div className="pt-2">
                <label htmlFor="create-proj-invite-email" className="block text-[12px] font-semibold text-graphite-700">
                  Invited Administrator Email
                </label>
                <Input
                  id="create-proj-invite-email"
                  type="email"
                  value={initialAdminEmail}
                  onChange={(e) => setInitialAdminEmail(e.target.value)}
                  placeholder="project.lead@contractor-group.com"
                  className="mt-1 w-full"
                />
              </div>
            )}
          </fieldset>

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => createDialogRef.current?.close()}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={createProjectMutation.isPending}
            >
              {createProjectMutation.isPending ? 'Provisioning...' : 'Create Project'}
            </Button>
          </div>
        </form>
      </Dialog>
    </section>
  )
}
