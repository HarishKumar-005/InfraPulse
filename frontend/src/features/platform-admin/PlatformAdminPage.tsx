import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  FormattedEmail,
  Input,
  Select,
  Table,
  Textarea,
} from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../services/apiClient'
import { platformApi } from '../../services/platformApi'
import type { EmailDeliveryStatus } from '../../types/platformAdmin'
import { formatAppDateTime } from '../../utils/dateTime'
import { auditActionLabel, humanizeAuditSummary, roleLabelOrSystem } from '../coordination/statusHelpers'
import {
  type AttentionSummaryItem,
  AttentionSummaryStrip,
  DataFreshnessBar,
} from '../dashboard/WorkspaceShell'

type PlatformTab = 'projects' | 'admins' | 'audit'
type OnboardingMode = 'direct' | 'invite'
type PlatformSetupFilter = 'ALL' | 'NEEDS_ADMIN' | 'PENDING_INVITES'

function adminStatusLabel(status: string): string {
  switch (status) {
    case 'ACTIVE':
      return 'Active'
    case 'ARCHIVED':
      return 'Archived'
    case 'REVOKED':
      return 'Revoked'
    case 'PENDING':
      return 'Pending'
    case 'ACCEPTED':
      return 'Accepted'
    case 'EXPIRED':
      return 'Expired'
    default:
      return status
  }
}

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
    return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
  }
  if (status === 'REVOKED' || status === 'EXPIRED' || status === 'ARCHIVED') {
    return 'border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700'
  }
  return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
}

export function PlatformAdminPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const isPlatformAdmin = Boolean(user?.is_platform_admin)

  const initialTab = (() => {
    const raw = searchParams.get('tab')
    return raw === 'admins' || raw === 'audit' ? raw : 'projects'
  })()
  const initialSetup = (() => {
    const raw = searchParams.get('setup')
    return raw === 'NEEDS_ADMIN' || raw === 'PENDING_INVITES' ? raw : 'ALL'
  })()

  const [activeTab, setActiveTab] = useState<PlatformTab>(initialTab)
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') ?? '')
  const [setupFilter, setSetupFilter] = useState<PlatformSetupFilter>(initialSetup)
  const [searchInput, setSearchInput] = useState(searchParams.get('q') ?? '')
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(
    searchParams.get('projectId'),
  )
  const projectDetailHeadingRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const next = new URLSearchParams()
    if (activeTab !== 'projects') next.set('tab', activeTab)
    if (statusFilter) next.set('status', statusFilter)
    if (setupFilter !== 'ALL') next.set('setup', setupFilter)
    if (searchInput.trim()) next.set('q', searchInput.trim())
    if (selectedProjectId) next.set('projectId', selectedProjectId)
    if (next.toString() !== searchParams.toString()) {
      setSearchParams(next, { replace: true })
    }
  }, [activeTab, statusFilter, setupFilter, searchInput, selectedProjectId, searchParams, setSearchParams])
  const [feedbackBanner, setFeedbackBanner] = useState<{
    tone: 'success' | 'error'
    text: string
    detailText?: string
    action?:
      | { kind: 'link'; label: string; to: string }
      | { kind: 'select_project'; label: string }
  } | null>(null)
  const [deliveryBanner, setDeliveryBanner] = useState<DeliveryBannerState | null>(null)
  const [copiedUrl, setCopiedUrl] = useState(false)

  // Create project modal & confirmation dialog state
  const createDialogRef = useRef<HTMLDialogElement>(null)
  const confirmDialogRef = useRef<HTMLDialogElement>(null)
  const tabRefs = useRef<Record<PlatformTab, HTMLButtonElement | null>>({
    projects: null,
    admins: null,
    audit: null,
  })
  const [confirmAction, setConfirmAction] = useState<
    | { kind: 'archive_project'; projectId: string; projectName: string }
    | { kind: 'revoke_admin'; userId: string; userEmail: string }
    | { kind: 'revoke_invite'; projectId: string; invitationId: string; invitedEmail: string }
    | { kind: 'revoke_finance_approver'; projectId: string; userId: string; userEmail: string }
    | null
  >(null)

  useEffect(() => {
    const dialog = confirmDialogRef.current
    if (!dialog) return
    if (confirmAction) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal()
        else dialog.setAttribute('open', '')
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') dialog.close('')
      else dialog.removeAttribute('open')
    }
  }, [confirmAction])
  const [newProjectName, setNewProjectName] = useState('')
  const [newProjectDesc, setNewProjectDesc] = useState('')
  const [assignSelfAsProjectAdmin, setAssignSelfAsProjectAdmin] = useState(false)
  const [onboardingMode, setOnboardingMode] = useState<OnboardingMode>('direct')
  const [initialAdminUserId, setInitialAdminUserId] = useState('')
  const [initialAdminEmail, setInitialAdminEmail] = useState('')
  const [createError, setCreateError] = useState<string | null>(null)
  const [createAdminFieldError, setCreateAdminFieldError] = useState<string | null>(null)

  // Project detail management forms
  const [assignExistingUserId, setAssignExistingUserId] = useState('')
  const [inviteEmail, setInviteEmail] = useState('')
  const [assignFinanceUserId, setAssignFinanceUserId] = useState('')
  const [assignFinanceReason, setAssignFinanceReason] = useState('')
  const [assignFinanceError, setAssignFinanceError] = useState<string | null>(null)
  const [revokeFinanceReason, setRevokeFinanceReason] = useState('')
  const [revokeFinanceError, setRevokeFinanceError] = useState<string | null>(null)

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

  // Reuse the same query key when unfiltered so TanStack Query deduplicates into a single request.
  const allProjectsSummaryQuery = useQuery({
    queryKey: ['platform-admin', 'projects', '', ''],
    queryFn: () =>
      platformApi.listProjects({
        limit: 100,
        offset: 0,
      }),
    enabled: isPlatformAdmin,
    staleTime: 30_000,
  })

  const usersQuery = useQuery({
    queryKey: ['platform-admin', 'users'],
    queryFn: () => platformApi.listUsers(undefined, 200),
    enabled: isPlatformAdmin,
  })

  const filteredDirectoryProjects = useMemo(() => {
    const items = projectsQuery.data?.items ?? []
    if (setupFilter === 'NEEDS_ADMIN') {
      return items.filter((p) => p.status === 'ACTIVE' && p.active_admin_count === 0)
    }
    if (setupFilter === 'PENDING_INVITES') {
      return items.filter((p) => p.pending_invitation_count > 0)
    }
    return items
  }, [projectsQuery.data?.items, setupFilter])

  const effectiveProjectId = useMemo(() => {
    if (selectedProjectId) return selectedProjectId
    return filteredDirectoryProjects[0]?.id ?? projectsQuery.data?.items[0]?.id ?? null
  }, [filteredDirectoryProjects, projectsQuery.data?.items, selectedProjectId])

  const projectDetailQuery = useQuery({
    queryKey: ['platform-admin', 'project', effectiveProjectId],
    queryFn: () => platformApi.getProject(effectiveProjectId!),
    enabled: isPlatformAdmin && Boolean(effectiveProjectId) && activeTab === 'projects',
  })

  const financeApproversQuery = useQuery({
    queryKey: ['platform-admin', 'finance-approvers', effectiveProjectId],
    queryFn: () => platformApi.listFinanceApprovers(effectiveProjectId!, true),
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
      setAssignSelfAsProjectAdmin(false)
      setOnboardingMode('direct')
      setInitialAdminUserId('')
      setInitialAdminEmail('')
      setCreateError(null)
      setCreateAdminFieldError(null)
      setSelectedProjectId(res.project.project.id)
      invalidatePlatformQueries(res.project.project.id)

      if (res.assignment_mode === 'INVITATION_ISSUED') {
        const invitedRecipient =
          res.project.invitations[0]?.invited_email ?? initialAdminEmail
        setFeedbackBanner({
          tone: 'success',
          text: 'Project created successfully. The initial Project Administrator invitation has been issued.',
          detailText: `${invitedRecipient} must complete invitation onboarding before gaining active access to "${res.project.project.name}".`,
          action: { kind: 'select_project', label: 'View in Project Register' },
        })
        handleDeliveryResult(
          invitedRecipient,
          res.invitation_delivery_status,
          res.invitation_delivery_error,
          res.one_time_invitation_url,
        )
      } else if (res.creator_assigned_as_project_admin) {
        setDeliveryBanner(null)
        setFeedbackBanner({
          tone: 'success',
          text: 'Project created successfully. You are now its Project Administrator.',
          detailText: `"${res.project.project.name}" is active with project-scoped administrator access on your account.`,
          action: {
            kind: 'link',
            label: 'Open Project Workspace',
            to: `/projects/${res.project.project.id}`,
          },
        })
      } else {
        const assignedEmail = res.project.project_admins[0]?.user_email
        setDeliveryBanner(null)
        setFeedbackBanner({
          tone: 'success',
          text: assignedEmail
            ? `Project "${res.project.project.name}" created successfully. ${assignedEmail} is now its active Project Administrator.`
            : `Project "${res.project.project.name}" created successfully with active Project Administrator assigned.`,
          action: { kind: 'select_project', label: 'View in Project Register' },
        })
      }
    },
    onError: (err) => {
      setCreateError(errorMessage(err, 'Failed to create project.'))
    },
  })

  const assignFinanceApproverMutation = useMutation({
    mutationFn: ({
      projectId,
      userId,
      reason,
    }: {
      projectId: string
      userId: string
      reason: string
    }) => platformApi.assignFinanceApprover(projectId, { user_id: userId, reason }),
    onSuccess: (res) => {
      setAssignFinanceUserId('')
      setAssignFinanceReason('')
      setAssignFinanceError(null)
      setFeedbackBanner({
        tone: 'success',
        text: `Assigned Finance Approver ${res.assignment.user_display_name} (${res.assignment.user_email}).`,
      })
      invalidatePlatformQueries(res.assignment.project_id)
    },
    onError: (err) => {
      setAssignFinanceError(errorMessage(err, 'Could not assign Finance Approver.'))
    },
  })

  const revokeFinanceApproverMutation = useMutation({
    mutationFn: ({
      projectId,
      userId,
      reason,
    }: {
      projectId: string
      userId: string
      reason: string
    }) => platformApi.revokeFinanceApprover(projectId, userId, { reason }),
    onSuccess: (res) => {
      setRevokeFinanceReason('')
      setRevokeFinanceError(null)
      setConfirmAction(null)
      setFeedbackBanner({
        tone: 'success',
        text: `Revoked Finance Approver ${res.assignment.user_display_name} (${res.assignment.user_email}).`,
      })
      invalidatePlatformQueries(res.assignment.project_id)
    },
    onError: (err) => {
      setRevokeFinanceError(errorMessage(err, 'Could not revoke Finance Approver.'))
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
    onSettled: () => {
      setConfirmAction(null)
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
    onSettled: () => {
      setConfirmAction(null)
    },
  })

  const grantPlatformAdminMutation = useMutation({
    mutationFn: (userId: string) => platformApi.grantPlatformAdmin({ user_id: userId }),
    onSuccess: (res) => {
      setGrantAdminUserId('')
      setFeedbackBanner({
        tone: 'success',
        text: `Granted Platform Administrator role to ${res.assignment.user_display_name} (${res.assignment.user_email}).`,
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
        text: `Revoked Platform Administrator role from ${res.assignment.user_display_name}.`,
      })
      invalidatePlatformQueries()
    },
    onError: (err) => {
      setFeedbackBanner({
        tone: 'error',
        text: errorMessage(err, 'Could not revoke Platform Administrator role.'),
      })
    },
    onSettled: () => {
      setConfirmAction(null)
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
    setCreateAdminFieldError(null)
    setCreateProjectDefaults()
    const dialog = createDialogRef.current
    if (!dialog) return
    if (typeof dialog.showModal === 'function') dialog.showModal()
    else dialog.setAttribute('open', '')
  }

  function setCreateProjectDefaults() {
    setNewProjectName('')
    setNewProjectDesc('')
    setAssignSelfAsProjectAdmin(false)
    setOnboardingMode('direct')
    setInitialAdminUserId('')
    setInitialAdminEmail('')
  }

  function handleCreateSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (createProjectMutation.isPending) return
    setCreateError(null)
    setCreateAdminFieldError(null)
    const trimmedName = newProjectName.trim()
    if (!trimmedName) {
      setCreateError('Project name is required.')
      return
    }
    if (assignSelfAsProjectAdmin) {
      createProjectMutation.mutate({
        name: trimmedName,
        description: newProjectDesc.trim() || null,
        assign_creator_as_project_admin: true,
        send_invitation: false,
      })
      return
    }
    if (onboardingMode === 'direct') {
      if (!initialAdminUserId) {
        setCreateAdminFieldError('Select an active installation user for initial Project Administrator.')
        return
      }
      createProjectMutation.mutate({
        name: trimmedName,
        description: newProjectDesc.trim() || null,
        initial_admin_user_id: initialAdminUserId,
        send_invitation: false,
        assign_creator_as_project_admin: false,
      })
      return
    }
    const trimmedEmail = initialAdminEmail.trim().toLowerCase()
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setCreateAdminFieldError('Enter a valid email address for the initial Project Administrator invitation.')
      return
    }
    createProjectMutation.mutate({
      name: trimmedName,
      description: newProjectDesc.trim() || null,
      initial_admin_email: trimmedEmail,
      send_invitation: true,
      assign_creator_as_project_admin: false,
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
    (u) => u.is_active && !u.is_platform_admin && !u.is_finance_approver,
  )

  const seenUserIds = new Set<string>()
  const uniqueActiveUsers = (usersQuery.data?.items ?? []).filter((u) => {
    if (!u.is_active || seenUserIds.has(u.id)) return false
    seenUserIds.add(u.id)
    return true
  })

  const eligibleForInitialProjectAdmin = uniqueActiveUsers.filter((u) => u.id !== user?.id)

  const assignedProjectAdminIds = new Set(
    (projectDetailQuery.data?.project_admins ?? []).map((a) => a.user_id),
  )
  const pendingInviteEmails = new Set(
    (projectDetailQuery.data?.invitations ?? [])
      .filter((inv) => inv.status === 'PENDING')
      .map((inv) => inv.invited_email.toLowerCase()),
  )
  const eligibleForProjectAdmin = uniqueActiveUsers.filter(
    (u) => !assignedProjectAdminIds.has(u.id),
  )

  const activeFinanceApproverIds = new Set(
    (financeApproversQuery.data?.items ?? [])
      .filter((fa) => fa.is_active)
      .map((fa) => fa.user_id),
  )
  // Exclude self, active PLATFORM_ADMINISTRATOR users, and users already active as FINANCE_APPROVER here.
  const eligibleForFinanceApprover = uniqueActiveUsers.filter(
    (u) => u.id !== user?.id && !u.is_platform_admin && !activeFinanceApproverIds.has(u.id),
  )

  const summarySource = allProjectsSummaryQuery.data?.items ?? []
  const platformSummaryReady = allProjectsSummaryQuery.isSuccess
  const totalProjectsCount = allProjectsSummaryQuery.data?.total ?? summarySource.length
  const activeProjectsCount = summarySource.filter((p) => p.status === 'ACTIVE').length
  const needsAdminProjects = summarySource.filter(
    (p) => p.status === 'ACTIVE' && p.active_admin_count === 0,
  )
  const pendingInviteProjects = summarySource.filter((p) => p.pending_invitation_count > 0)

  function handleInspectProject(projectId: string) {
    setActiveTab('projects')
    setSelectedProjectId(projectId)
    window.setTimeout(() => {
      projectDetailHeadingRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
      projectDetailHeadingRef.current?.focus?.()
    }, 0)
  }

  const platformSummaryItems: AttentionSummaryItem[] = platformSummaryReady
    ? [
        {
          id: 'plat-total',
          label: 'Total projects',
          count: totalProjectsCount,
          tone: 'info',
          icon: 'projects',
          helper: 'All provisioned projects',
          active: activeTab === 'projects' && statusFilter === '' && setupFilter === 'ALL',
          onClick: () => {
            setActiveTab('projects')
            setStatusFilter('')
            setSetupFilter('ALL')
          },
        },
        {
          id: 'plat-active',
          label: 'Active projects',
          count: activeProjectsCount,
          tone: activeProjectsCount > 0 ? 'info' : 'neutral',
          icon: 'activity',
          helper: 'Operational environments',
          active: activeTab === 'projects' && statusFilter === 'ACTIVE' && setupFilter === 'ALL',
          onClick: () => {
            setActiveTab('projects')
            setStatusFilter('ACTIVE')
            setSetupFilter('ALL')
          },
        },
        {
          id: 'plat-needs-admin',
          label: 'Needs administrator',
          count: needsAdminProjects.length,
          tone: needsAdminProjects.length > 0 ? 'warning' : 'neutral',
          icon: 'alertTriangle',
          helper:
            needsAdminProjects.length > 0
              ? 'Active projects without a PA'
              : 'All active projects staffed',
          active: activeTab === 'projects' && setupFilter === 'NEEDS_ADMIN',
          onClick: () => {
            setActiveTab('projects')
            setStatusFilter('ACTIVE')
            setSetupFilter('NEEDS_ADMIN')
          },
        },
        {
          id: 'plat-pending-invites',
          label: 'Pending invitations',
          count: pendingInviteProjects.length,
          tone: pendingInviteProjects.length > 0 ? 'info' : 'neutral',
          icon: 'clock',
          helper:
            pendingInviteProjects.length > 0
              ? 'Projects awaiting invite acceptance'
              : 'No pending invites',
          active: activeTab === 'projects' && setupFilter === 'PENDING_INVITES',
          onClick: () => {
            setActiveTab('projects')
            setStatusFilter('')
            setSetupFilter('PENDING_INVITES')
          },
        },
      ]
    : []

  const platformAttentionItems = [
    ...needsAdminProjects.map((p) => ({
      id: `need-admin-${p.id}`,
      projectId: p.id,
      title: p.name,
      tone: 'warning' as const,
      badgeLabel: 'No active administrator',
      detail:
        p.pending_invitation_count > 0
          ? `${p.pending_invitation_count} pending invitation${p.pending_invitation_count === 1 ? '' : 's'} — onboarding not yet accepted.`
          : 'No Project Administrator assigned yet. Assign an existing user or send an invitation.',
      actionLabel: p.pending_invitation_count > 0 ? 'Review Invitations' : 'Assign Administrator',
    })),
    ...pendingInviteProjects
      .filter((p) => !(p.status === 'ACTIVE' && p.active_admin_count === 0))
      .map((p) => ({
        id: `pending-inv-${p.id}`,
        projectId: p.id,
        title: p.name,
        tone: 'info' as const,
        badgeLabel: `${p.pending_invitation_count} pending invite${p.pending_invitation_count === 1 ? '' : 's'}`,
        detail: `${p.active_admin_count} active Project Administrator${p.active_admin_count === 1 ? '' : 's'} assigned · Invitation awaiting acceptance.`,
        actionLabel: 'Review Invitations',
      })),
  ]

  return (
    <section aria-labelledby="platform-admin-heading" className="atlas-page platform-view flex flex-1 flex-col gap-5">
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div className="min-w-0">
          <Breadcrumbs items={[{ label: 'Platform Administration' }]} />
          <p className="text-xs font-bold uppercase tracking-wider text-survey-blue-700">
            Installation scope
          </p>
          <h1 id="platform-admin-heading" className="mt-1 text-graphite-900">
            Platform Administration
          </h1>
          <p className="mt-1 max-w-2xl text-[13.5px] text-graphite-700">
            Provision projects, manage administrators and trace installation events.
          </p>
          <div className="mt-2">
            <DataFreshnessBar
              lastUpdatedAt={projectsQuery.dataUpdatedAt}
              isRefreshing={projectsQuery.isFetching || allProjectsSummaryQuery.isFetching}
              label="Refresh platform administration data"
              onRefresh={() => {
                void projectsQuery.refetch()
                void allProjectsSummaryQuery.refetch()
                if (effectiveProjectId && activeTab === 'projects') {
                  void projectDetailQuery.refetch()
                }
              }}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="primary" onClick={openCreateDialog}>
            + Create Project
          </Button>
        </div>
      </header>

      {platformSummaryReady && activeTab === 'projects' && (
        <AttentionSummaryStrip
          heading="Platform operational summary"
          items={platformSummaryItems}
        />
      )}

      <div
        className="flex flex-wrap gap-2 border-b border-line-200 pb-3"
        role="tablist"
        aria-label="Platform Administration Sections"
        onKeyDown={(e) => {
          const order: PlatformTab[] = ['projects', 'admins', 'audit']
          const idx = order.indexOf(activeTab)
          let nextTab: PlatformTab | null = null
          if (e.key === 'ArrowRight') {
            nextTab = order[(idx + 1) % order.length]
          } else if (e.key === 'ArrowLeft') {
            nextTab = order[(idx - 1 + order.length) % order.length]
          } else if (e.key === 'Home') {
            nextTab = 'projects'
          } else if (e.key === 'End') {
            nextTab = 'audit'
          }
          if (nextTab) {
            e.preventDefault()
            setActiveTab(nextTab)
            tabRefs.current[nextTab]?.focus()
          }
        }}
      >
        <Button
          ref={(el) => {
            tabRefs.current.projects = el
          }}
          type="button"
          role="tab"
          id="platform-tab-projects"
          aria-label="Projects &amp; Onboarding"
          aria-controls="platform-panel-projects"
          aria-selected={activeTab === 'projects'}
          tabIndex={activeTab === 'projects' ? 0 : -1}
          variant={activeTab === 'projects' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('projects')}
        >
          <span>Projects<span className="hidden sm:inline"> &amp; Onboarding</span></span>
        </Button>
        <Button
          ref={(el) => {
            tabRefs.current.admins = el
          }}
          type="button"
          role="tab"
          id="platform-tab-admins"
          aria-label="Platform Administrators"
          aria-controls="platform-panel-admins"
          aria-selected={activeTab === 'admins'}
          tabIndex={activeTab === 'admins' ? 0 : -1}
          variant={activeTab === 'admins' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('admins')}
        >
          <span className="hidden sm:inline">Platform Administrators</span>
          <span className="sm:hidden">Admins</span>
        </Button>
        <Button
          ref={(el) => {
            tabRefs.current.audit = el
          }}
          type="button"
          role="tab"
          id="platform-tab-audit"
          aria-label="System Audit Trail"
          aria-controls="platform-panel-audit"
          aria-selected={activeTab === 'audit'}
          tabIndex={activeTab === 'audit' ? 0 : -1}
          variant={activeTab === 'audit' ? 'primary' : 'secondary'}
          onClick={() => setActiveTab('audit')}
        >
          <span><span className="hidden sm:inline">System </span>Audit<span className="hidden sm:inline"> Trail</span></span>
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
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0 flex-1 space-y-0.5">
              <p className="font-semibold">{feedbackBanner.text}</p>
              {feedbackBanner.detailText && (
                <p className="text-[13px]">{feedbackBanner.detailText}</p>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {feedbackBanner.action?.kind === 'link' && (
                <Link
                  to={feedbackBanner.action.to}
                  className="ui-button ui-button--primary ui-button--compact"
                >
                  {feedbackBanner.action.label}
                </Link>
              )}
              {feedbackBanner.action?.kind === 'select_project' && (
                <Button
                  type="button"
                  variant="secondary"
                  size="compact"
                  onClick={() => setActiveTab('projects')}
                >
                  {feedbackBanner.action.label}
                </Button>
              )}
              <Button
                type="button"
                variant="secondary"
                size="compact"
                onClick={() => setFeedbackBanner(null)}
              >
                Dismiss
              </Button>
            </div>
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
        <div
          id="platform-panel-projects"
          role="tabpanel"
          aria-labelledby="platform-tab-projects"
          className="space-y-5"
        >
          {platformAttentionItems.length > 0 && (
            <section
              aria-labelledby="platform-attention-heading"
              className="rounded-record border border-line-300 bg-drafting-0 p-4 sm:p-5"
            >
              <div className="border-b border-line-200 pb-3">
                <h2
                  id="platform-attention-heading"
                  className="text-[16px] font-semibold text-graphite-900"
                >
                  Needs Your Attention ({platformAttentionItems.length})
                </h2>
                <p className="mt-0.5 text-[12.5px] text-graphite-700">
                  Active projects missing a Project Administrator or awaiting invitation onboarding.
                </p>
              </div>
              <ul className="divide-y divide-line-200">
                {platformAttentionItems.map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-col justify-between gap-3 py-3 last:pb-0 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[14.5px] font-semibold text-graphite-900">
                          {item.title}
                        </span>
                        <Badge
                          className={`border ${
                            item.tone === 'warning'
                              ? 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
                              : 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                          }`}
                        >
                          {item.badgeLabel}
                        </Badge>
                      </div>
                      <p className="text-[12.5px] text-graphite-700">{item.detail}</p>
                    </div>
                    <Button
                      type="button"
                      variant={item.tone === 'warning' ? 'primary' : 'secondary'}
                      size="compact"
                      className="min-h-11 w-full shrink-0 sm:min-h-9 sm:w-auto"
                      onClick={() => handleInspectProject(item.projectId)}
                    >
                      {item.actionLabel}
                    </Button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <div className="space-y-4 xl:col-span-7">
              <Card className="border border-line-300 bg-drafting-0 p-5">
                <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
                  <SearchField
                    id="platform-proj-search"
                    label="Search projects"
                    value={searchInput}
                    onChange={setSearchInput}
                    placeholder="Filter by project name..."
                    clearLabel="Clear project search"
                    className="min-w-[200px] flex-1"
                  />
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
                      <option value="ACTIVE">Active</option>
                      <option value="ARCHIVED">Archived</option>
                    </Select>
                  </div>
                  <div>
                    <label htmlFor="platform-proj-setup" className="block text-[12px] font-semibold text-graphite-700">
                      Setup
                    </label>
                    <Select
                      id="platform-proj-setup"
                      value={setupFilter}
                      onChange={(e) => setSetupFilter(e.target.value as PlatformSetupFilter)}
                      className="mt-1"
                    >
                      <option value="ALL">All projects</option>
                      <option value="NEEDS_ADMIN">Needs administrator</option>
                      <option value="PENDING_INVITES">Pending invitations</option>
                    </Select>
                  </div>
                </div>

                {projectsQuery.isLoading ? (
                  <p className="text-[13px] text-graphite-700">Loading installation project directory...</p>
                ) : projectsQuery.isError ? (
                  <Alert className="border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
                    {errorMessage(projectsQuery.error, 'Failed to load installation projects.')}
                  </Alert>
                ) : filteredDirectoryProjects.length === 0 ? (
                  <div className="space-y-2 rounded-control border border-line-200 bg-paper-100 p-4 text-[13px] text-graphite-700">
                    <p>No projects match the current filters.</p>
                    {(statusFilter || setupFilter !== 'ALL' || searchInput) && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="compact"
                        onClick={() => {
                          setStatusFilter('')
                          setSetupFilter('ALL')
                          setSearchInput('')
                        }}
                      >
                        Clear filters
                      </Button>
                    )}
                  </div>
                ) : (
                  <div className="responsive-table-wrapper">
                    <Table className="responsive-data-table">
                      <caption className="visually-hidden">Installation projects directory</caption>
                      <thead>
                        <tr>
                          <th scope="col">Project</th>
                          <th scope="col">Status</th>
                          <th scope="col" className="text-center">Admins</th>
                          <th scope="col" className="text-center" title="Pending invitations">Invites</th>
                          <th scope="col" className="text-center">Members</th>
                          <th scope="col" className="text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredDirectoryProjects.map((proj) => {
                          const isSelected = proj.id === effectiveProjectId
                          return (
                            <tr key={proj.id} className={isSelected ? 'bg-survey-blue-100/50' : ''}>
                              <th scope="row" className="min-w-[160px]">
                                <div className="font-semibold text-graphite-900">{proj.name}</div>
                                {proj.description && (
                                  <div className="text-[12px] font-normal text-graphite-500 line-clamp-1">
                                    {proj.description}
                                  </div>
                                )}
                              </th>
                              <td data-label="Status">
                                <Badge className={`whitespace-nowrap ${statusBadgeTone(proj.status)}`}>
                                  {adminStatusLabel(proj.status)}
                                </Badge>
                              </td>
                              <td data-label="Admins" className="text-center font-mono text-[12px]">
                                {proj.active_admin_count}
                              </td>
                              <td data-label="Pending Invites" className="text-center font-mono text-[12px]">
                                {proj.pending_invitation_count}
                              </td>
                              <td data-label="Members" className="text-center font-mono text-[12px]">
                                {proj.active_member_count}
                              </td>
                              <td data-label="Action" className="whitespace-nowrap text-right">
                                <Button
                                  type="button"
                                  size="compact"
                                  variant={isSelected ? 'primary' : 'secondary'}
                                  onClick={() => handleInspectProject(proj.id)}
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

            <div className="space-y-4 xl:col-span-5">
              <div ref={projectDetailHeadingRef} tabIndex={-1}>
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
                          {adminStatusLabel(projectDetailQuery.data.project.status)}
                        </Badge>
                      </div>
                      {projectDetailQuery.data.project.description && (
                        <p className="mt-1 text-[13px] text-graphite-700">
                          {projectDetailQuery.data.project.description}
                        </p>
                      )}
                      <p className="mt-1 font-mono text-xs text-graphite-500">
                        Active packages: {projectDetailQuery.data.active_work_package_count} · Confirmed reservations:{' '}
                        {projectDetailQuery.data.confirmed_reservation_count}
                      </p>
                    </div>
                    {projectDetailQuery.data.project.status === 'ACTIVE' && (
                      <Button
                        type="button"
                        variant="danger-outline"
                        disabled={archiveProjectMutation.isPending}
                        onClick={() =>
                          setConfirmAction({
                            kind: 'archive_project',
                            projectId: projectDetailQuery.data!.project.id,
                            projectName: projectDetailQuery.data!.project.name,
                          })
                        }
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
                              Project Administrator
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
                            value={
                              eligibleForProjectAdmin.some((u) => u.id === assignExistingUserId)
                                ? assignExistingUserId
                                : ''
                            }
                            disabled={eligibleForProjectAdmin.length === 0}
                            onChange={(e) => setAssignExistingUserId(e.target.value)}
                            className="mt-1 w-full"
                          >
                            <option value="">
                              {eligibleForProjectAdmin.length === 0
                                ? 'No eligible unassigned users'
                                : 'Select user...'}
                            </option>
                            {eligibleForProjectAdmin.map((u) => (
                              <option key={u.id} value={u.id}>
                                {u.display_name} ({u.email})
                                {pendingInviteEmails.has(u.email.toLowerCase())
                                  ? ' — pending invite'
                                  : ''}
                              </option>
                            ))}
                          </Select>
                          {eligibleForProjectAdmin.length === 0 && (
                            <p className="mt-1 text-[12px] text-graphite-600">
                              All active installation users are already assigned as Project
                              Administrators on this project. Send an invitation below to onboard
                              someone new.
                            </p>
                          )}
                        </div>
                        <Button
                          type="submit"
                          variant="secondary"
                          disabled={
                            !eligibleForProjectAdmin.some((u) => u.id === assignExistingUserId) ||
                            assignProjectAdminMutation.isPending
                          }
                        >
                          Assign Administrator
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
                      <div className="responsive-table-wrapper mt-3">
                        <Table className="responsive-data-table">
                          <caption className="visually-hidden">Project administrator invitations</caption>
                          <thead>
                            <tr>
                              <th scope="col">Email</th>
                              <th scope="col">Status</th>
                              <th scope="col">Expires</th>
                              <th scope="col">Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {projectDetailQuery.data.invitations.map((inv) => (
                              <tr key={inv.id}>
                                <th scope="row" className="text-[12px] font-medium text-graphite-900">
                                  <FormattedEmail email={inv.invited_email} />
                                </th>
                                <td data-label="Status">
                                  <Badge className={`whitespace-nowrap ${statusBadgeTone(inv.status)}`}>
                                    {adminStatusLabel(inv.status)}
                                  </Badge>
                                </td>
                                <td data-label="Expires" className="whitespace-nowrap font-mono text-xs">
                                  {formatAppDateTime(inv.expires_at)}
                                </td>
                                <td data-label="Action">
                                  {inv.status === 'PENDING' ? (
                                    <Button
                                      type="button"
                                      variant="danger-outline"
                                      disabled={revokeInviteMutation.isPending}
                                      onClick={() =>
                                        setConfirmAction({
                                          kind: 'revoke_invite',
                                          projectId: projectDetailQuery.data!.project.id,
                                          invitationId: inv.id,
                                          invitedEmail: inv.invited_email,
                                        })
                                      }
                                    >
                                      Revoke
                                    </Button>
                                  ) : (
                                    <span className="text-xs text-graphite-500">—</span>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </Table>
                      </div>
                    )}
                  </div>

                  <div className="border-t border-line-300 pt-4">
                    <h3 className="text-[14px] font-semibold text-graphite-900">
                      Finance Approvers ({financeApproversQuery.data?.active_count ?? 0} active)
                    </h3>
                    <p className="mt-0.5 text-[12px] text-graphite-600">
                      Project-scoped authorization role managed only by Platform Administrators.
                      Active Platform Administrators and self-assignment are excluded.
                    </p>

                    {financeApproversQuery.isLoading ? (
                      <p className="mt-2 text-[12px] text-graphite-600">Loading Finance Approvers...</p>
                    ) : financeApproversQuery.isError ? (
                      <Alert className="mt-2 border-hazard-crimson-700 bg-hazard-crimson-100 text-hazard-crimson-700">
                        {errorMessage(financeApproversQuery.error, 'Could not load Finance Approvers.')}
                      </Alert>
                    ) : (financeApproversQuery.data?.items.length ?? 0) === 0 ? (
                      <p className="mt-2 text-[12px] text-graphite-500">
                        No Finance Approvers assigned on this project yet.
                      </p>
                    ) : (
                      <ul className="mt-2 divide-y divide-line-200 rounded-control border border-line-200">
                        {financeApproversQuery.data?.items.map((fa) => (
                          <li
                            key={fa.membership_id}
                            className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-[13px]"
                          >
                            <div>
                              <div className="font-semibold text-graphite-900">{fa.user_display_name}</div>
                              <div className="text-[12px] text-graphite-500">{fa.user_email}</div>
                            </div>
                            <div className="flex items-center gap-2">
                              <Badge
                                className={`whitespace-nowrap ${statusBadgeTone(fa.is_active ? 'ACTIVE' : 'REVOKED')}`}
                              >
                                {fa.is_active ? 'Active' : 'Revoked'}
                              </Badge>
                              {fa.is_active &&
                                projectDetailQuery.data?.project.status === 'ACTIVE' &&
                                fa.user_id !== user?.id && (
                                  <Button
                                    type="button"
                                    size="compact"
                                    variant="danger-outline"
                                    disabled={revokeFinanceApproverMutation.isPending}
                                    onClick={() => {
                                      setRevokeFinanceReason('')
                                      setRevokeFinanceError(null)
                                      setConfirmAction({
                                        kind: 'revoke_finance_approver',
                                        projectId: projectDetailQuery.data!.project.id,
                                        userId: fa.user_id,
                                        userEmail: fa.user_email,
                                      })
                                    }}
                                  >
                                    Revoke
                                  </Button>
                                )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}

                    {projectDetailQuery.data.project.status === 'ACTIVE' && (
                      <form
                        className="mt-3 space-y-2.5"
                        noValidate
                        onSubmit={(e) => {
                          e.preventDefault()
                          setAssignFinanceError(null)
                          if (!assignFinanceUserId) {
                            setAssignFinanceError('Select an eligible non-admin active user.')
                            return
                          }
                          const trimmedReason = assignFinanceReason.trim()
                          if (!trimmedReason) {
                            setAssignFinanceError('Provide a reason for assigning Finance Approver.')
                            return
                          }
                          assignFinanceApproverMutation.mutate({
                            projectId: projectDetailQuery.data!.project.id,
                            userId: assignFinanceUserId,
                            reason: trimmedReason,
                          })
                        }}
                      >
                        {assignFinanceError && (
                          <Alert
                            role="alert"
                            className="border-hazard-crimson-700 bg-hazard-crimson-100 text-[12.5px] text-hazard-crimson-700"
                          >
                            {assignFinanceError}
                          </Alert>
                        )}
                        <div>
                          <label
                            htmlFor="assign-finance-approver-user"
                            className="block text-[12px] font-semibold text-graphite-700"
                          >
                            Assign Finance Approver
                          </label>
                          <Select
                            id="assign-finance-approver-user"
                            value={
                              eligibleForFinanceApprover.some((u) => u.id === assignFinanceUserId)
                                ? assignFinanceUserId
                                : ''
                            }
                            disabled={eligibleForFinanceApprover.length === 0}
                            onChange={(e) => {
                              setAssignFinanceUserId(e.target.value)
                              if (assignFinanceError) setAssignFinanceError(null)
                            }}
                            className="mt-1 w-full"
                          >
                            <option value="">
                              {eligibleForFinanceApprover.length === 0
                                ? 'No eligible non-admin users available'
                                : 'Select eligible user...'}
                            </option>
                            {eligibleForFinanceApprover.map((u) => (
                              <option key={u.id} value={u.id}>
                                {u.display_name} ({u.email})
                              </option>
                            ))}
                          </Select>
                        </div>
                        <div>
                          <label
                            htmlFor="assign-finance-approver-reason"
                            className="block text-[12px] font-semibold text-graphite-700"
                          >
                            Assignment reason <span aria-hidden="true">*</span>
                          </label>
                          <Textarea
                            id="assign-finance-approver-reason"
                            rows={2}
                            maxLength={1000}
                            value={assignFinanceReason}
                            onChange={(e) => {
                              setAssignFinanceReason(e.target.value)
                              if (assignFinanceError) setAssignFinanceError(null)
                            }}
                            placeholder="Document why this user is assigned Finance Approver..."
                            className="mt-1 w-full"
                          />
                        </div>
                        <Button
                          type="submit"
                          variant="secondary"
                          disabled={assignFinanceApproverMutation.isPending}
                        >
                          {assignFinanceApproverMutation.isPending
                            ? 'Assigning...'
                            : 'Assign Finance Approver'}
                        </Button>
                      </form>
                    )}
                  </div>
                </div>
              ) : null}
                </Card>
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'admins' && (
        <Card
          id="platform-panel-admins"
          role="tabpanel"
          aria-labelledby="platform-tab-admins"
          className="space-y-5 border border-line-300 bg-drafting-0 p-5"
        >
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
                Grant Platform Administrator role to active user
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
            <div className="responsive-table-wrapper">
              <Table className="responsive-data-table">
                <caption className="visually-hidden">Platform administrators roster</caption>
                <thead>
                  <tr>
                    <th scope="col">Operator</th>
                    <th scope="col">Email</th>
                    <th scope="col">Status</th>
                    <th scope="col">Assigned</th>
                    <th scope="col">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {platformAdminsQuery.data?.items.map((item) => {
                    const isLastActive =
                      item.is_active && (platformAdminsQuery.data?.active_count ?? 0) <= 1
                    return (
                      <tr key={item.id}>
                        <th scope="row" className="font-semibold text-graphite-900">
                          {item.user_display_name}
                        </th>
                        <td data-label="Email" className="text-[13px]">
                          <FormattedEmail email={item.user_email} />
                        </td>
                        <td data-label="Status">
                          <Badge
                            className={`whitespace-nowrap ${statusBadgeTone(item.is_active ? 'ACTIVE' : 'REVOKED')}`}
                          >
                            {item.is_active ? 'Active' : 'Revoked'}
                          </Badge>
                        </td>
                        <td data-label="Assigned" className="whitespace-nowrap font-mono text-[12px]">
                          {formatAppDateTime(item.assigned_at)}
                        </td>
                        <td data-label="Action">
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
                              onClick={() =>
                                setConfirmAction({
                                  kind: 'revoke_admin',
                                  userId: item.user_id,
                                  userEmail: item.user_email,
                                })
                              }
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
        <Card
          id="platform-panel-audit"
          role="tabpanel"
          aria-labelledby="platform-tab-audit"
          className="space-y-4 border border-line-300 bg-drafting-0 p-5"
        >
          <div className="platform-audit-filters flex flex-wrap items-end gap-3 border-b border-line-300 pb-4">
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
                    {auditActionLabel(act)}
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
              <div className="responsive-table-wrapper">
                <Table className="responsive-data-table">
                  <caption className="visually-hidden">System audit events</caption>
                  <thead>
                    <tr>
                      <th scope="col">Occurred At (IST)</th>
                      <th scope="col">Actor</th>
                      <th scope="col">Role</th>
                      <th scope="col">Action</th>
                      <th scope="col">Summary</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditQuery.data?.items.map((ev) => (
                      <tr key={ev.id}>
                        <th scope="row" className="font-mono text-xs font-medium whitespace-nowrap">
                          {formatAppDateTime(ev.occurred_at)}
                        </th>
                        <td data-label="Actor" className="text-[12px]">
                          {ev.actor_display_name ||
                            (ev.actor_user_id ? 'Registered user' : 'Automated system')}
                        </td>
                        <td data-label="Role">
                          <Badge className="whitespace-nowrap border border-line-200 bg-survey-50 text-graphite-700">
                            {ev.actor_role_code
                              ? roleLabelOrSystem(ev.actor_role_code)
                              : ev.actor_user_id
                                ? 'Operator action'
                                : 'System'}
                          </Badge>
                        </td>
                        <td data-label="Action" className="whitespace-nowrap text-[12px] font-medium text-graphite-900">
                          {auditActionLabel(ev.action)}
                        </td>
                        <td data-label="Summary" className="text-[12px] text-graphite-700">
                          {humanizeAuditSummary(ev.summary)}
                        </td>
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

      <Dialog
        ref={confirmDialogRef}
        aria-labelledby="platform-confirm-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          if (
            archiveProjectMutation.isPending ||
            revokePlatformAdminMutation.isPending ||
            revokeInviteMutation.isPending ||
            revokeFinanceApproverMutation.isPending
          ) {
            return
          }
          setRevokeFinanceError(null)
          setConfirmAction(null)
        }}
        className="m-auto w-full max-w-md"
      >
        {confirmAction && (
          <div>
            <h2
              id="platform-confirm-dialog-title"
              className="text-[18px] font-semibold text-graphite-900"
            >
              {confirmAction.kind === 'archive_project'
                ? 'Archive Project?'
                : confirmAction.kind === 'revoke_admin'
                  ? 'Revoke Platform Administrator?'
                  : confirmAction.kind === 'revoke_finance_approver'
                    ? 'Revoke Finance Approver?'
                    : 'Revoke Onboarding Invitation?'}
            </h2>
            <p className="mt-2 text-[13.5px] leading-[21px] text-graphite-700">
              {confirmAction.kind === 'archive_project'
                ? `Archiving "${confirmAction.projectName}" puts the project in read-only archival state. Archiving succeeds only when no open work packages or confirmed reservations remain.`
                : confirmAction.kind === 'revoke_admin'
                  ? `Revoking installation governance access removes Platform Administrator rights from ${confirmAction.userEmail}. Existing project memberships remain intact.`
                  : confirmAction.kind === 'revoke_finance_approver'
                    ? `Revoking Finance Approver removes project-scoped payment review authority from ${confirmAction.userEmail} while preserving historical audit records.`
                    : `Revoking the single-use invitation for ${confirmAction.invitedEmail} invalidates its link immediately.`}
            </p>
            {confirmAction.kind === 'revoke_finance_approver' && (
              <div className="mt-3 space-y-2">
                {revokeFinanceError && (
                  <Alert
                    role="alert"
                    className="border-hazard-crimson-700 bg-hazard-crimson-100 text-[12.5px] text-hazard-crimson-700"
                  >
                    {revokeFinanceError}
                  </Alert>
                )}
                <label
                  htmlFor="revoke-finance-approver-reason"
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Revocation reason <span aria-hidden="true">*</span>
                </label>
                <Textarea
                  id="revoke-finance-approver-reason"
                  rows={2}
                  maxLength={1000}
                  value={revokeFinanceReason}
                  onChange={(e) => {
                    setRevokeFinanceReason(e.target.value)
                    if (revokeFinanceError) setRevokeFinanceError(null)
                  }}
                  placeholder="Document why Finance Approver access is being revoked..."
                  className="w-full"
                />
              </div>
            )}
            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                autoFocus
                variant="secondary"
                disabled={
                  archiveProjectMutation.isPending ||
                  revokePlatformAdminMutation.isPending ||
                  revokeInviteMutation.isPending ||
                  revokeFinanceApproverMutation.isPending
                }
                onClick={() => {
                  setRevokeFinanceError(null)
                  setConfirmAction(null)
                }}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="danger"
                disabled={
                  archiveProjectMutation.isPending ||
                  revokePlatformAdminMutation.isPending ||
                  revokeInviteMutation.isPending ||
                  revokeFinanceApproverMutation.isPending
                }
                onClick={() => {
                  if (confirmAction.kind === 'archive_project') {
                    if (archiveProjectMutation.isPending) return
                    archiveProjectMutation.mutate(confirmAction.projectId)
                  } else if (confirmAction.kind === 'revoke_admin') {
                    if (revokePlatformAdminMutation.isPending) return
                    revokePlatformAdminMutation.mutate(confirmAction.userId)
                  } else if (confirmAction.kind === 'revoke_finance_approver') {
                    if (revokeFinanceApproverMutation.isPending) return
                    const trimmed = revokeFinanceReason.trim()
                    if (!trimmed) {
                      setRevokeFinanceError('Provide a reason for revoking Finance Approver.')
                      return
                    }
                    revokeFinanceApproverMutation.mutate({
                      projectId: confirmAction.projectId,
                      userId: confirmAction.userId,
                      reason: trimmed,
                    })
                  } else {
                    if (revokeInviteMutation.isPending) return
                    revokeInviteMutation.mutate({
                      projectId: confirmAction.projectId,
                      invitationId: confirmAction.invitationId,
                    })
                  }
                }}
              >
                {archiveProjectMutation.isPending
                  ? 'Archiving...'
                  : revokePlatformAdminMutation.isPending ||
                      revokeInviteMutation.isPending ||
                      revokeFinanceApproverMutation.isPending
                    ? 'Revoking...'
                    : confirmAction.kind === 'archive_project'
                      ? 'Confirm archive'
                      : 'Confirm revoke'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>

      <Dialog ref={createDialogRef} aria-labelledby="create-project-dialog-title">
        <form onSubmit={handleCreateSubmit} noValidate className="space-y-4 p-2">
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

          <fieldset className="space-y-2.5 rounded-control border border-line-200 bg-survey-50 p-4">
            <legend className="px-1.5 text-[12px] font-semibold text-graphite-900">
              Initial Project Administrator *
            </legend>
            <label
              htmlFor="create-proj-self-assign"
              className="flex items-start gap-2.5 rounded-control border border-line-200 bg-drafting-0 p-3 text-[13px] text-graphite-900"
            >
              <Input
                id="create-proj-self-assign"
                type="checkbox"
                checked={assignSelfAsProjectAdmin}
                onChange={(e) => {
                  const checked = e.target.checked
                  setAssignSelfAsProjectAdmin(checked)
                  setCreateAdminFieldError(null)
                  if (checked) {
                    setOnboardingMode('direct')
                    setInitialAdminUserId('')
                    setInitialAdminEmail('')
                  }
                }}
              />
              <span>
                <span className="font-semibold text-graphite-900">
                  Also assign me as the initial Project Administrator
                </span>
                <span className="mt-0.5 block text-[12px] text-graphite-700">
                  Select this option to give your current account project-scoped administrator access
                  immediately after project creation.
                </span>
              </span>
            </label>

            {assignSelfAsProjectAdmin && (
              <p className="rounded-control border border-survey-blue-700/30 bg-survey-blue-100/60 px-3 py-2 text-[12.5px] text-survey-blue-700">
                Assigning your authenticated account (
                <span className="font-semibold">{user?.display_name ?? user?.email}</span>) as initial
                Project Administrator. Alternative assignment fields are inactive.
              </p>
            )}

            <div className={assignSelfAsProjectAdmin ? 'space-y-2 opacity-60' : 'space-y-2'}>
              <label className="flex items-center gap-2 text-[13px] text-graphite-900">
                <Input
                  type="radio"
                  name="onboardingMode"
                  checked={onboardingMode === 'direct'}
                  disabled={assignSelfAsProjectAdmin}
                  onChange={() => {
                    setOnboardingMode('direct')
                    setCreateAdminFieldError(null)
                  }}
                />
                Assign an existing active installation user immediately
              </label>
              <label className="flex items-center gap-2 text-[13px] text-graphite-900">
                <Input
                  type="radio"
                  name="onboardingMode"
                  checked={onboardingMode === 'invite'}
                  disabled={assignSelfAsProjectAdmin}
                  onChange={() => {
                    setOnboardingMode('invite')
                    setCreateAdminFieldError(null)
                  }}
                />
                Send single-use Project Administrator onboarding invitation by email
              </label>

              {onboardingMode === 'direct' ? (
                <div className="pt-2">
                  <label htmlFor="create-proj-admin-select" className="block text-[12px] font-semibold text-graphite-700">
                    Initial Project Administrator <span aria-hidden="true">*</span>
                  </label>
                  <Select
                    id="create-proj-admin-select"
                    required={!assignSelfAsProjectAdmin}
                    disabled={assignSelfAsProjectAdmin || eligibleForInitialProjectAdmin.length === 0}
                    value={
                      eligibleForInitialProjectAdmin.some((u) => u.id === initialAdminUserId)
                        ? initialAdminUserId
                        : ''
                    }
                    onChange={(e) => {
                      setInitialAdminUserId(e.target.value)
                      if (createAdminFieldError) setCreateAdminFieldError(null)
                    }}
                    aria-invalid={createAdminFieldError ? 'true' : 'false'}
                    aria-describedby={createAdminFieldError ? 'create-proj-admin-error' : undefined}
                    className="mt-1 w-full"
                  >
                    <option value="">
                      {eligibleForInitialProjectAdmin.length === 0
                        ? 'No other active users available'
                        : 'Select project administrator...'}
                    </option>
                    {eligibleForInitialProjectAdmin.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.display_name} ({u.email})
                      </option>
                    ))}
                  </Select>
                  {!assignSelfAsProjectAdmin && eligibleForInitialProjectAdmin.length === 0 && (
                    <p className="mt-1 text-[12px] text-graphite-600">
                      No other active installation users are available. Check &ldquo;Also assign me
                      as the initial Project Administrator&rdquo; above or send an invitation by
                      email.
                    </p>
                  )}
                  {createAdminFieldError && (
                    <p id="create-proj-admin-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                      {createAdminFieldError}
                    </p>
                  )}
                </div>
              ) : (
                <div className="pt-2">
                  <label htmlFor="create-proj-invite-email" className="block text-[12px] font-semibold text-graphite-700">
                    Invited Administrator Email <span aria-hidden="true">*</span>
                  </label>
                  <Input
                    id="create-proj-invite-email"
                    type="email"
                    disabled={assignSelfAsProjectAdmin}
                    value={initialAdminEmail}
                    onChange={(e) => {
                      setInitialAdminEmail(e.target.value)
                      if (createAdminFieldError) setCreateAdminFieldError(null)
                    }}
                    aria-invalid={createAdminFieldError ? 'true' : 'false'}
                    aria-describedby={createAdminFieldError ? 'create-proj-invite-error' : undefined}
                    placeholder="project.lead@contractor-group.com"
                    className="mt-1 w-full"
                  />
                  {createAdminFieldError && (
                    <p id="create-proj-invite-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                      {createAdminFieldError}
                    </p>
                  )}
                </div>
              )}
            </div>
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
