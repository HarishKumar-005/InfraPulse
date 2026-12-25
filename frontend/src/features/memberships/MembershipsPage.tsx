import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Alert, Badge, Button, Card, Dialog, FormattedEmail, Input, Select, Table } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { TableSkeleton } from '../../components/ui/Skeleton'
import { useToast } from '../../components/ui/ToastProvider'
import { ApiError } from '../../services/apiClient'
import { membershipApi } from '../../services/membershipApi'
import { projectApi } from '../../services/projectApi'
import {
  OFFICIAL_ROLE_OPTIONS,
  roleRequiresContractor,
  type MembershipRead,
  type RoleCode,
} from '../../types/membership'
import { formatAppDateTime } from '../../utils/dateTime'
import { booleanActiveVisual, roleLabelOrSystem } from '../coordination/statusHelpers'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

interface PendingConfirmation {
  mode: 'deactivate' | 'reactivate'
  membership: MembershipRead
}

export function MembershipsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()
  const { pushToast } = useToast()

  const [includeInactive, setIncludeInactive] = useState(true)
  const [roleFilter, setRoleFilter] = useState<RoleCode | ''>('')
  const [searchTerm, setSearchTerm] = useState('')
  const [actionStatus, setActionStatus] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [assignUserId, setAssignUserId] = useState('')
  const [assignRoleCode, setAssignRoleCode] = useState<RoleCode | ''>('')
  const [assignContractorId, setAssignContractorId] = useState('')
  const [assignUserError, setAssignUserError] = useState<string | null>(null)
  const [assignRoleError, setAssignRoleError] = useState<string | null>(null)
  const [assignContractorError, setAssignContractorError] = useState<string | null>(null)
  const [assignFormError, setAssignFormError] = useState<string | null>(null)

  const assignUserRef = useRef<HTMLSelectElement>(null)
  const assignRoleRef = useRef<HTMLSelectElement>(null)
  const assignContractorRef = useRef<HTMLSelectElement>(null)

  const [editingMembership, setEditingMembership] = useState<MembershipRead | null>(null)
  const [editRoleCode, setEditRoleCode] = useState<RoleCode>('PROJECT_ADMINISTRATOR')
  const [editContractorId, setEditContractorId] = useState('')
  const [editContractorError, setEditContractorError] = useState<string | null>(null)
  const [editFormError, setEditFormError] = useState<string | null>(null)
  const editContractorRef = useRef<HTMLSelectElement>(null)

  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmation | null>(null)
  const confirmDialogRef = useRef<HTMLDialogElement>(null)
  const editDialogRef = useRef<HTMLDialogElement>(null)

  const membershipsQuery = useQuery({
    queryKey: ['project-memberships', projectId, includeInactive, roleFilter],
    queryFn: () =>
      membershipApi.list(projectId, {
        includeInactive,
        roleCode: roleFilter,
        limit: 100,
        offset: 0,
      }),
    enabled: isValidProjectUuid,
  })

  const canManageLookups = isValidProjectUuid && membershipsQuery.isSuccess

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const usersQuery = useQuery({
    queryKey: ['assignable-users', projectId],
    queryFn: () => membershipApi.listAssignableUsers(projectId),
    enabled: canManageLookups,
  })

  const contractorsQuery = useQuery({
    queryKey: ['assignable-contractors', projectId],
    queryFn: () => membershipApi.listAssignableContractors(projectId),
    enabled: canManageLookups,
  })

  useEffect(() => {
    const dialog = confirmDialogRef.current
    if (!dialog) {
      return
    }
    if (pendingConfirm) {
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
  }, [pendingConfirm])

  useEffect(() => {
    const dialog = editDialogRef.current
    if (!dialog) {
      return
    }
    if (editingMembership) {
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
  }, [editingMembership])

  const assignMutation = useMutation({
    mutationFn: () =>
      membershipApi.assign(projectId, {
        user_id: assignUserId,
        role_code: assignRoleCode as RoleCode,
        contractor_id: roleRequiresContractor(assignRoleCode) ? assignContractorId : null,
      }),
    onSuccess: (created) => {
      setAssignUserId('')
      setAssignRoleCode('')
      setAssignContractorId('')
      setAssignUserError(null)
      setAssignRoleError(null)
      setAssignContractorError(null)
      setAssignFormError(null)
      setActionError(null)
      const msg = `Assigned ${created.user_display_name} as ${roleLabelOrSystem(created.role_code)}.`
      setActionStatus(msg)
      pushToast({ tone: 'success', title: 'Membership assigned', description: msg })
      void queryClient.invalidateQueries({ queryKey: ['project-memberships', projectId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to assign project membership.'
      setActionStatus(null)
      setAssignFormError(msg)
    },
  })

  const updateMutation = useMutation({
    mutationFn: (args: {
      membershipId: string
      roleCode?: RoleCode
      contractorId?: string | null
      isActive?: boolean
    }) =>
      membershipApi.update(projectId, args.membershipId, {
        ...(args.roleCode !== undefined ? { role_code: args.roleCode } : {}),
        ...(args.contractorId !== undefined ? { contractor_id: args.contractorId } : {}),
        ...(args.isActive !== undefined ? { is_active: args.isActive } : {}),
      }),
    onSuccess: (updated) => {
      setEditingMembership(null)
      setEditContractorError(null)
      setEditFormError(null)
      setPendingConfirm(null)
      setActionError(null)
      const msg = updated.is_active
        ? `Updated membership for ${updated.user_display_name} (${roleLabelOrSystem(updated.role_code)}).`
        : `Deactivated membership for ${updated.user_display_name}.`
      setActionStatus(msg)
      pushToast({ tone: 'success', title: 'Membership updated', description: msg })
      void queryClient.invalidateQueries({ queryKey: ['project-memberships', projectId] })
    },
    onError: (err: unknown) => {
      setActionStatus(null)
      const msg = err instanceof ApiError ? err.message : 'Unable to update membership.'
      if (editingMembership) {
        setEditFormError(msg)
      } else {
        setActionError(msg)
      }
      setPendingConfirm(null)
    },
  })

  const deactivateMutation = useMutation({
    mutationFn: (membershipId: string) => membershipApi.deactivate(projectId, membershipId),
    onSuccess: (updated) => {
      setPendingConfirm(null)
      setActionError(null)
      const msg = `Deactivated ${roleLabelOrSystem(updated.role_code)} membership for ${updated.user_display_name}.`
      setActionStatus(msg)
      pushToast({ tone: 'warning', title: 'Membership deactivated', description: msg })
      void queryClient.invalidateQueries({ queryKey: ['project-memberships', projectId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to deactivate project membership.'
      setPendingConfirm(null)
      setActionStatus(null)
      setActionError(msg)
    },
  })

  const memberships = useMemo(() => membershipsQuery.data?.items ?? [], [membershipsQuery.data])
  const filteredMemberships = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    if (!q) return memberships
    return memberships.filter(
      (m) =>
        m.user_display_name.toLowerCase().includes(q) ||
        m.user_email.toLowerCase().includes(q) ||
        m.role_code.toLowerCase().includes(q) ||
        (m.contractor_name ?? '').toLowerCase().includes(q),
    )
  }, [memberships, searchTerm])

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="memberships-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700/40 bg-hazard-crimson-100 p-6">
          <p className="text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            Invalid Project Route
          </p>
          <h1 id="memberships-invalid-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            The project identifier in this URL is not a valid UUID.
          </p>
          <Link to="/" className="ui-button ui-button--secondary mt-4">
            Return to workspace
          </Link>
        </Card>
      </section>
    )
  }

  if (membershipsQuery.isPending) {
    return (
      <section aria-label="Loading project memberships" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project memberships...</span>
          <TableSkeleton rows={4} columns={6} />
        </div>
      </section>
    )
  }

  if (membershipsQuery.isError) {
    const err = membershipsQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    const isForbidden = statusCode === 403
    const isNotFound = statusCode === 404

    return (
      <section aria-labelledby="memberships-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {isForbidden
              ? 'HTTP 403 · Forbidden'
              : isNotFound
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Project Memberships'}
          </p>
          <h1 id="memberships-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {isForbidden
              ? 'Project Administrator Access Required'
              : isNotFound
                ? 'Project Not Found'
                : 'Request Failed'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError
              ? err.message
              : 'Unable to retrieve project memberships right now.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Link to="/" className="ui-button ui-button--secondary">
              Return to workspace
            </Link>
            {!isForbidden && !isNotFound && (
              <Button type="button" onClick={() => void membershipsQuery.refetch()} variant="primary">
                Retry
              </Button>
            )}
          </div>
        </Alert>
      </section>
    )
  }

  const assignableUsers = usersQuery.data ?? []
  const assignableContractors = contractorsQuery.data ?? []
  const needsContractorForAssign = roleRequiresContractor(assignRoleCode)
  const needsContractorForEdit = roleRequiresContractor(editRoleCode)

  function handleAssignSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAssignFormError(null)
    setActionStatus(null)

    const userErr = assignUserId ? null : 'Select an existing active user.'
    const roleErr = assignRoleCode ? null : 'Select one of the four official project roles.'
    const contractorErr =
      roleRequiresContractor(assignRoleCode) && !assignContractorId
        ? 'Contractor association is required for contractor-scoped roles.'
        : null

    setAssignUserError(userErr)
    setAssignRoleError(roleErr)
    setAssignContractorError(contractorErr)

    if (userErr) {
      assignUserRef.current?.focus()
      return
    }
    if (roleErr) {
      assignRoleRef.current?.focus()
      return
    }
    if (contractorErr) {
      assignContractorRef.current?.focus()
      return
    }

    assignMutation.mutate()
  }

  function startEditing(item: MembershipRead) {
    setEditingMembership(item)
    setEditRoleCode(item.role_code)
    setEditContractorId(item.contractor_id ?? '')
    setEditContractorError(null)
    setEditFormError(null)
    setActionStatus(null)
    setActionError(null)
  }

  function handleEditSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editingMembership) {
      return
    }
    setEditFormError(null)

    if (roleRequiresContractor(editRoleCode) && !editContractorId) {
      setEditContractorError('Select an active contractor organisation for this role.')
      editContractorRef.current?.focus()
      return
    }
    setEditContractorError(null)

    updateMutation.mutate({
      membershipId: editingMembership.id,
      roleCode: editRoleCode,
      contractorId: roleRequiresContractor(editRoleCode) ? editContractorId : null,
    })
  }

  function handleConfirmLifecycleAction() {
    if (!pendingConfirm) {
      return
    }
    if (pendingConfirm.mode === 'deactivate') {
      deactivateMutation.mutate(pendingConfirm.membership.id)
    } else {
      updateMutation.mutate({
        membershipId: pendingConfirm.membership.id,
        isActive: true,
      })
    }
  }

  const project = projectQuery.data

  return (
    <section
      aria-labelledby="memberships-heading"
      className="atlas-page flex flex-1 flex-col gap-5"
    >
      {project && <ProjectSubNav project={project} activeSection="team" />}

      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-5">
        <div className="min-w-0">
          {!project && (
            <Breadcrumbs
              items={[
                { label: 'Projects', to: '/projects' },
                { label: 'Project', to: `/projects/${projectId}` },
                { label: 'Team Members' },
              ]}
            />
          )}
          <h1 id="memberships-heading" className="text-graphite-900">
            Project Memberships
          </h1>
          <p className="mt-1 text-[13px] text-graphite-600">
            {project
              ? `Assigned users, roles, and contractor scope for ${project.name}.`
              : 'Project roles and contractor scope are enforced server-side.'}
          </p>
        </div>

        <Link to={`/projects/${projectId}`} className="ui-button ui-button--secondary">
          Project Overview
        </Link>
      </header>

      {actionStatus && (
        <Alert
          role="status"
          className="border border-survey-blue-700/40 bg-survey-blue-100 px-4 py-2.5 text-[13px] font-medium text-survey-blue-700"
        >
          {actionStatus}
        </Alert>
      )}

      {actionError && (
        <Alert
          role="alert"
          className="border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-4 py-2.5 text-[13px] font-medium text-hazard-crimson-700"
        >
          {actionError}
        </Alert>
      )}

      <div className="flex flex-col gap-6">
        <Card className="border border-line-200 bg-drafting-0 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-4">
            <div>
              <h2 id="memberships-table-caption" className="text-[18px] font-semibold text-graphite-900">
                Assigned Project Members ({membershipsQuery.data?.total ?? 0})
              </h2>
              <p className="text-[13px] text-graphite-500">
                Permissions and contractor scope are enforced server-side for every action.
              </p>
            </div>

            <div className="flex w-full min-w-0 max-w-full flex-wrap items-center gap-3 sm:w-auto">
              <SearchField
                aria-label="Search members"
                value={searchTerm}
                onChange={setSearchTerm}
                placeholder="Search user or email..."
                clearLabel="Clear member search"
                className="w-full min-w-0 sm:w-[220px]"
                inputClassName="min-h-9 text-[12.5px]"
              />

              <label className="inline-flex min-h-9 items-center gap-2 text-[13px] text-graphite-900">
                <Input
                  type="checkbox"
                  checked={includeInactive}
                  onChange={(e) => setIncludeInactive(e.target.checked)}
                />
                Include inactive
              </label>

              <div className="w-full min-w-0 max-w-full sm:w-auto">
                <label htmlFor="filter-role" className="visually-hidden">
                  Filter by project role
                </label>
                <Select
                  id="filter-role"
                  value={roleFilter}
                  onChange={(e) => setRoleFilter(e.target.value as RoleCode | '')}
                  className="min-h-9 w-full max-w-full min-w-0 text-[13px] sm:w-auto"
                >
                  <option value="">All roles</option>
                  {OFFICIAL_ROLE_OPTIONS.map((role) => (
                    <option key={role.code} value={role.code}>
                      {role.label}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
          </div>

          {filteredMemberships.length === 0 ? (
            <div className="mt-4 rounded-control border border-line-200 bg-survey-50 p-6 text-center text-[14px] text-graphite-700">
              No memberships match the current filter.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="memberships-table-caption"
              className="membership-table-wrapper mt-4 rounded-control border border-line-300"
            >
              <Table className="membership-table text-left text-[13px]">
                <caption className="visually-hidden">
                  Project memberships roster with roles, contractor links, status, and IST timestamps
                </caption>
                <thead>
                  <tr>
                    <th scope="col">User</th>
                    <th scope="col">Email</th>
                    <th scope="col">Project Role</th>
                    <th scope="col">Contractor</th>
                    <th scope="col">Status</th>
                    <th scope="col">Assigned (IST)</th>
                    <th scope="col" className="text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filteredMemberships.map((item) => (
                    <tr key={item.id}>
                      <th scope="row" className="min-w-[140px] font-semibold text-graphite-900">
                        {item.user_display_name}
                      </th>
                      <td
                        data-label="Email"
                        className="tabular-nums-mono text-[12px] text-graphite-600"
                      >
                        <FormattedEmail email={item.user_email} />
                      </td>
                      <td data-label="Project Role">
                        <Badge className="whitespace-nowrap border border-line-200 bg-survey-50 text-graphite-900">
                          {roleLabelOrSystem(item.role_code)}
                        </Badge>
                      </td>
                      <td data-label="Contractor" className="min-w-[120px] text-graphite-700">
                        {item.contractor_name ?? '—'}
                      </td>
                      <td data-label="Status">
                        <Badge className={`whitespace-nowrap border ${booleanActiveVisual(item.is_active).classes}`}>
                          {booleanActiveVisual(item.is_active).label}
                        </Badge>
                      </td>
                      <td data-label="Assigned (IST)" className="whitespace-nowrap tabular-nums-mono text-[12px] text-graphite-500">
                        {formatAppDateTime(item.created_at)}
                      </td>
                      <td data-label="Actions" className="text-right">
                        {item.role_code === 'FINANCE_APPROVER' ? (
                          <span className="text-[12px] text-graphite-500">
                            Platform Admin managed
                          </span>
                        ) : (
                          <div className="inline-flex flex-wrap justify-end gap-2 sm:flex-nowrap">
                            <Button
                              type="button"
                              onClick={() => startEditing(item)}
                              variant="secondary"
                            >
                              Edit role
                            </Button>
                            {item.is_active ? (
                              <Button
                                type="button"
                                onClick={() =>
                                  setPendingConfirm({ mode: 'deactivate', membership: item })
                                }
                                variant="danger-outline"
                              >
                                Deactivate
                              </Button>
                            ) : (
                              <Button
                                type="button"
                                onClick={() =>
                                  setPendingConfirm({ mode: 'reactivate', membership: item })
                                }
                                variant="outline"
                              >
                                Reactivate
                              </Button>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </div>
          )}

          <Dialog
            ref={editDialogRef}
            aria-labelledby="edit-membership-heading"
            onCancel={(e) => {
              e.preventDefault()
              setEditingMembership(null)
            }}
            className="m-auto w-full max-w-lg rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900"
          >
            {editingMembership && (
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-3">
                  <div>
                    <h3 id="edit-membership-heading" className="text-[17px] font-semibold text-graphite-900">
                      Edit Membership — {editingMembership.user_display_name}
                    </h3>
                    <p className="tabular-nums-mono text-[12px] text-graphite-600">
                      {editingMembership.user_email}
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="compact"
                    onClick={() => setEditingMembership(null)}
                    variant="secondary"
                  >
                    Close editor
                  </Button>
                </div>

                {editFormError && (
                  <Alert
                    role="alert"
                    className="mt-3 border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
                  >
                    {editFormError}
                  </Alert>
                )}

                <form
                  onSubmit={handleEditSubmit}
                  noValidate
                  aria-labelledby="edit-membership-heading"
                  className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2"
                >
                  <div>
                    <label
                      htmlFor="edit-role"
                      className="block text-[12px] font-semibold text-graphite-700"
                    >
                      Project role <span aria-hidden="true">*</span>
                    </label>
                    <Select
                      id="edit-role"
                      name="role_code"
                      autoFocus
                      required
                      value={editRoleCode}
                      onChange={(e) => {
                        const nextRole = e.target.value as RoleCode
                        setEditRoleCode(nextRole)
                        setEditContractorError(null)
                        if (!roleRequiresContractor(nextRole)) {
                          setEditContractorId('')
                        }
                      }}
                      className="mt-1 block w-full"
                    >
                      {OFFICIAL_ROLE_OPTIONS.map((role) => (
                        <option key={role.code} value={role.code}>
                          {role.label}
                        </option>
                      ))}
                    </Select>
                  </div>

                  {needsContractorForEdit && (
                    <div>
                      <label
                        htmlFor="edit-contractor"
                        className="block text-[12px] font-semibold text-graphite-700"
                      >
                        Contractor organisation <span aria-hidden="true">*</span>
                      </label>
                      <Select
                        ref={editContractorRef}
                        id="edit-contractor"
                        name="contractor_id"
                        required
                        value={editContractorId}
                        onChange={(e) => {
                          setEditContractorId(e.target.value)
                          if (editContractorError) setEditContractorError(null)
                        }}
                        aria-invalid={editContractorError ? 'true' : 'false'}
                        aria-describedby={editContractorError ? 'edit-contractor-error' : undefined}
                        className="mt-1 block w-full"
                      >
                        <option value="">Select an active contractor...</option>
                        {assignableContractors.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </Select>
                      {editContractorError && (
                        <p
                          id="edit-contractor-error"
                          className="mt-1 text-[12px] text-hazard-crimson-700"
                        >
                          {editContractorError}
                        </p>
                      )}
                    </div>
                  )}

                  <div className="flex flex-wrap justify-end gap-3 border-t border-line-200 pt-3 sm:col-span-2">
                    <Button
                      type="button"
                      onClick={() => setEditingMembership(null)}
                      variant="secondary"
                    >
                      Cancel
                    </Button>
                    <Button type="submit" disabled={updateMutation.isPending} variant="primary">
                      {updateMutation.isPending ? 'Saving changes...' : 'Save membership changes'}
                    </Button>
                  </div>
                </form>
              </div>
            )}
          </Dialog>
        </Card>

        <Card className="border border-line-200 bg-drafting-0 p-5">
          <h2 className="text-[18px] font-semibold text-graphite-900">Assign Membership</h2>
          <p className="mt-1 text-[13px] text-graphite-500">
            Grant a project role to an existing provisioned user. Public self-registration is disabled.
            {' '}Finance Approver memberships are managed exclusively by a Platform Administrator.
          </p>

          {assignFormError && (
            <Alert
              role="alert"
              className="mt-4 border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {assignFormError}
            </Alert>
          )}

          <form onSubmit={handleAssignSubmit} noValidate className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="assign-user"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Existing user <span aria-hidden="true">*</span>
              </label>
              <Select
                ref={assignUserRef}
                id="assign-user"
                name="user_id"
                required
                value={assignUserId}
                onChange={(e) => {
                  setAssignUserId(e.target.value)
                  if (assignUserError) setAssignUserError(null)
                }}
                onBlur={() => {
                  if (assignUserId === '') return
                  setAssignUserError(null)
                }}
                aria-invalid={assignUserError ? 'true' : 'false'}
                aria-describedby={assignUserError ? 'assign-user-error' : undefined}
                className="mt-1 block w-full"
              >
                <option value="" disabled>
                  Select an existing user...
                </option>
                {assignableUsers.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.display_name} ({u.email})
                  </option>
                ))}
              </Select>
              {assignUserError && (
                <p id="assign-user-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                  {assignUserError}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="assign-role"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Project role <span aria-hidden="true">*</span>
              </label>
              <Select
                ref={assignRoleRef}
                id="assign-role"
                name="role_code"
                required
                value={assignRoleCode}
                onChange={(e) => {
                  const next = e.target.value as RoleCode | ''
                  setAssignRoleCode(next)
                  setAssignRoleError(null)
                  setAssignContractorError(null)
                  if (!roleRequiresContractor(next)) {
                    setAssignContractorId('')
                  }
                }}
                aria-invalid={assignRoleError ? 'true' : 'false'}
                aria-describedby={assignRoleError ? 'assign-role-error' : undefined}
                className="mt-1 block w-full"
              >
                <option value="" disabled>
                  Select one of the four official roles...
                </option>
                {OFFICIAL_ROLE_OPTIONS.map((role) => (
                  <option key={role.code} value={role.code}>
                    {role.label}
                  </option>
                ))}
              </Select>
              {assignRoleError && (
                <p id="assign-role-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                  {assignRoleError}
                </p>
              )}
            </div>

            {needsContractorForAssign && (
              <div>
                <label
                  htmlFor="assign-contractor"
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Contractor organisation <span aria-hidden="true">*</span>
                </label>
                {assignableContractors.length === 0 ? (
                  <Alert
                    role="status"
                    className="mt-1.5 rounded-control border border-fault-rust-700 bg-fault-rust-100 p-3 text-[12.5px] text-graphite-900"
                  >
                    <p className="font-semibold text-fault-rust-700">
                      Register a contractor first
                    </p>
                    <p className="mt-0.5 text-graphite-800">
                      Contractor Supervisors and Field Engineers must belong to an active contractor
                      organisation on this project.
                    </p>
                    <Link
                      to={`/projects/${projectId}/contractors`}
                      className="ui-button ui-button--secondary ui-button--compact mt-2 inline-flex"
                    >
                      Register Contractors
                    </Link>
                  </Alert>
                ) : null}
                <Select
                  ref={assignContractorRef}
                  id="assign-contractor"
                  name="contractor_id"
                  required
                  value={assignContractorId}
                  onChange={(e) => {
                    setAssignContractorId(e.target.value)
                    if (assignContractorError) setAssignContractorError(null)
                  }}
                  aria-invalid={assignContractorError ? 'true' : 'false'}
                  aria-describedby={assignContractorError ? 'assign-contractor-error' : undefined}
                  className="mt-1 block w-full"
                >
                  <option value="" disabled>
                    Select an active contractor...
                  </option>
                  {assignableContractors.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
                {assignContractorError && (
                  <p
                    id="assign-contractor-error"
                    className="mt-1 text-[12px] text-hazard-crimson-700"
                  >
                    {assignContractorError}
                  </p>
                )}
              </div>
            )}

            <Button
              type="submit"
              disabled={assignMutation.isPending}
              variant="primary"
              className="w-full"
            >
              {assignMutation.isPending ? 'Assigning membership...' : 'Assign project role'}
            </Button>
          </form>
        </Card>
      </div>

      <Dialog
        ref={confirmDialogRef}
        aria-labelledby="confirm-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingConfirm(null)
        }}
        className="m-auto w-full max-w-md"
      >
        {pendingConfirm && (
          <div>
            <h2 id="confirm-dialog-title" className="text-[20px] leading-[28px] font-semibold text-graphite-900">
              {pendingConfirm.mode === 'deactivate'
                ? 'Deactivate Project Membership?'
                : 'Reactivate Project Membership?'}
            </h2>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              {pendingConfirm.mode === 'deactivate'
                ? `Deactivating ${pendingConfirm.membership.user_display_name} (${roleLabelOrSystem(pendingConfirm.membership.role_code)}) immediately revokes project authorization for this role while preserving historical audit records.`
                : `Reactivating ${pendingConfirm.membership.user_display_name} (${roleLabelOrSystem(pendingConfirm.membership.role_code)}) restores their project access under the configured role and contractor link.`}
            </p>
            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => setPendingConfirm(null)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={deactivateMutation.isPending || updateMutation.isPending}
                onClick={handleConfirmLifecycleAction}
                variant={pendingConfirm.mode === 'deactivate' ? 'danger' : 'primary'}
              >
                {pendingConfirm.mode === 'deactivate'
                  ? deactivateMutation.isPending
                    ? 'Deactivating...'
                    : 'Confirm deactivation'
                  : updateMutation.isPending
                    ? 'Reactivating...'
                    : 'Confirm reactivation'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
