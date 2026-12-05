import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../../services/apiClient'
import { membershipApi } from '../../services/membershipApi'
import {
  OFFICIAL_ROLE_OPTIONS,
  roleRequiresContractor,
  type MembershipRead,
  type RoleCode,
} from '../../types/membership'
import { formatAppDateTime } from '../../utils/dateTime'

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

  const [includeInactive, setIncludeInactive] = useState(true)
  const [roleFilter, setRoleFilter] = useState<RoleCode | ''>('')
  const [actionStatus, setActionStatus] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Assign form state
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

  // Edit membership state
  const [editingMembership, setEditingMembership] = useState<MembershipRead | null>(null)
  const [editRoleCode, setEditRoleCode] = useState<RoleCode>('PROJECT_ADMINISTRATOR')
  const [editContractorId, setEditContractorId] = useState('')
  const [editContractorError, setEditContractorError] = useState<string | null>(null)
  const [editFormError, setEditFormError] = useState<string | null>(null)
  const editContractorRef = useRef<HTMLSelectElement>(null)

  // Native confirmation dialog state
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmation | null>(null)
  const confirmDialogRef = useRef<HTMLDialogElement>(null)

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
      setActionStatus(
        `Assigned ${created.user_display_name} as ${created.role_code}.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['project-memberships', projectId] })
    },
    onError: (err: unknown) => {
      setActionStatus(null)
      setAssignFormError(
        err instanceof ApiError ? err.message : 'Unable to assign project membership.',
      )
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
      setActionStatus(
        updated.is_active
          ? `Updated membership for ${updated.user_display_name} (${updated.role_code}).`
          : `Deactivated membership for ${updated.user_display_name}.`,
      )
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
      setActionStatus(
        `Deactivated ${updated.role_code} membership for ${updated.user_display_name}.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['project-memberships', projectId] })
    },
    onError: (err: unknown) => {
      setPendingConfirm(null)
      setActionStatus(null)
      setActionError(
        err instanceof ApiError ? err.message : 'Unable to deactivate project membership.',
      )
    },
  })

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="memberships-invalid-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <p className="text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            Invalid Project Route
          </p>
          <h1
            id="memberships-invalid-heading"
            className="mt-1 text-[20px] font-semibold text-graphite-900"
          >
            Valid Project UUID Required
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            The project identifier in this URL is not a valid UUID.
          </p>
          <Link
            to="/"
            className="mt-4 inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
          >
            Return to workspace
          </Link>
        </div>
      </section>
    )
  }

  if (membershipsQuery.isPending) {
    return (
      <section aria-label="Loading project memberships" className="p-4 lg:p-6">
        <div
          role="status"
          className="rounded-[4px] border border-line-300 bg-drafting-0 p-4 text-[14px] text-graphite-700"
        >
          Loading project memberships...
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
      <section aria-labelledby="memberships-error-heading" className="p-4 lg:p-6">
        <div
          role="alert"
          className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {isForbidden
              ? 'HTTP 403 · Forbidden'
              : isNotFound
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Project Memberships'}
          </p>
          <h1
            id="memberships-error-heading"
            className="mt-1 text-[20px] font-semibold text-graphite-900"
          >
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
            <Link
              to="/"
              className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
            >
              Return to workspace
            </Link>
            {!isForbidden && !isNotFound && (
              <button
                type="button"
                onClick={() => void membershipsQuery.refetch()}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0"
              >
                Retry
              </button>
            )}
          </div>
        </div>
      </section>
    )
  }

  const memberships = membershipsQuery.data?.items ?? []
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

  return (
    <section
      aria-labelledby="memberships-heading"
      className="flex flex-1 flex-col gap-6 overflow-y-auto p-4 lg:p-6"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line-300 pb-4">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Project Access Control · RBAC Administration
          </p>
          <h1
            id="memberships-heading"
            className="text-[26px] leading-[34px] font-semibold text-graphite-900"
          >
            Project Memberships
          </h1>
          <p className="mt-1 tabular-nums-mono text-[12px] text-graphite-700">
            PROJECT ID: {projectId}
          </p>
        </div>

        <Link
          to="/"
          className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
        >
          Back to workspace
        </Link>
      </header>

      {actionStatus && (
        <div
          role="status"
          className="rounded-[4px] border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
        >
          {actionStatus}
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          className="rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
        >
          {actionError}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        {/* Membership roster table (2/3 width on wide desktop) */}
        <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-4 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-3">
            <div>
              <h2
                id="memberships-table-caption"
                className="text-[20px] leading-[28px] font-semibold text-graphite-900"
              >
                Assigned Project Members ({membershipsQuery.data?.total ?? 0})
              </h2>
              <p className="text-[13px] text-graphite-700">
                Permissions and contractor scope are enforced server-side in PostgreSQL.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex min-h-11 items-center gap-2 text-[13px] text-graphite-900 lg:min-h-8">
                <input
                  type="checkbox"
                  checked={includeInactive}
                  onChange={(e) => setIncludeInactive(e.target.checked)}
                />
                Include inactive
              </label>

              <div>
                <label htmlFor="filter-role" className="visually-hidden">
                  Filter by project role
                </label>
                <select
                  id="filter-role"
                  value={roleFilter}
                  onChange={(e) => setRoleFilter(e.target.value as RoleCode | '')}
                  className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-8"
                >
                  <option value="">All roles</option>
                  {OFFICIAL_ROLE_OPTIONS.map((role) => (
                    <option key={role.code} value={role.code}>
                      {role.code}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {memberships.length === 0 ? (
            <div className="mt-4 rounded-[4px] border border-line-200 bg-survey-50 p-4 text-[14px] text-graphite-700">
              No memberships match the current filter.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="memberships-table-caption"
              className="membership-table-wrapper mt-4 rounded-[4px] border border-line-200"
            >
              <table className="membership-table text-left text-[13px]">
                <caption className="visually-hidden">
                  Project memberships roster with roles, contractor links, status, and IST timestamps
                </caption>
                <thead>
                  <tr className="border-b border-line-300 text-[12px] font-semibold text-graphite-700">
                    <th scope="col" className="px-3 py-2.5">User</th>
                    <th scope="col" className="px-3 py-2.5">Email</th>
                    <th scope="col" className="px-3 py-2.5">Project Role</th>
                    <th scope="col" className="px-3 py-2.5">Contractor</th>
                    <th scope="col" className="px-3 py-2.5">Status</th>
                    <th scope="col" className="px-3 py-2.5">Assigned (IST)</th>
                    <th scope="col" className="px-3 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {memberships.map((item) => (
                    <tr
                      key={item.id}
                      className="border-b border-line-200 last:border-b-0 hover:bg-survey-50"
                    >
                      <th scope="row" className="px-3 py-2.5 font-medium text-graphite-900">
                        {item.user_display_name}
                      </th>
                      <td data-label="Email" className="px-3 py-2.5 tabular-nums-mono text-[12px] text-graphite-700">
                        {item.user_email}
                      </td>
                      <td data-label="Project Role" className="px-3 py-2.5">
                        <span className="inline-block rounded-[2px] border border-line-300 bg-survey-50 px-2 py-0.5 tabular-nums-mono text-[11px] font-medium text-graphite-900">
                          {item.role_code}
                        </span>
                      </td>
                      <td data-label="Contractor" className="px-3 py-2.5 text-graphite-700">
                        {item.contractor_name ?? '—'}
                      </td>
                      <td data-label="Status" className="px-3 py-2.5">
                        {item.is_active ? (
                          <span className="inline-block rounded-[2px] border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 text-[11px] font-semibold text-survey-blue-700">
                            ACTIVE
                          </span>
                        ) : (
                          <span className="inline-block rounded-[2px] border border-line-300 bg-survey-50 px-2 py-0.5 text-[11px] font-semibold text-graphite-500">
                            INACTIVE
                          </span>
                        )}
                      </td>
                      <td data-label="Assigned (IST)" className="px-3 py-2.5 tabular-nums-mono text-[12px] text-graphite-700">
                        {formatAppDateTime(item.created_at)}
                      </td>
                      <td data-label="Actions" className="px-3 py-2.5 text-right">
                        <div className="inline-flex flex-wrap justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => startEditing(item)}
                            className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-8"
                          >
                            Edit role
                          </button>
                          {item.is_active ? (
                            <button
                              type="button"
                              onClick={() =>
                                setPendingConfirm({ mode: 'deactivate', membership: item })
                              }
                              className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-drafting-0 px-2.5 text-[12px] font-semibold text-hazard-crimson-700 hover:bg-hazard-crimson-100 lg:min-h-8"
                            >
                              Deactivate
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() =>
                                setPendingConfirm({ mode: 'reactivate', membership: item })
                              }
                              className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-drafting-0 px-2.5 text-[12px] font-semibold text-survey-blue-700 hover:bg-survey-blue-100 lg:min-h-8"
                            >
                              Reactivate
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {editingMembership && (
            <div className="mt-5 rounded-[4px] border border-survey-blue-700 bg-survey-50 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 id="edit-membership-heading" className="text-[16px] font-semibold text-graphite-900">
                    Edit Membership — {editingMembership.user_display_name}
                  </h3>
                  <p className="tabular-nums-mono text-[12px] text-graphite-700">
                    {editingMembership.user_email}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setEditingMembership(null)}
                  className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 lg:min-h-8"
                >
                  Close editor
                </button>
              </div>

              {editFormError && (
                <div
                  role="alert"
                  className="mt-3 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
                >
                  {editFormError}
                </div>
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
                  <select
                    id="edit-role"
                    name="role_code"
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
                    className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                  >
                    {OFFICIAL_ROLE_OPTIONS.map((role) => (
                      <option key={role.code} value={role.code}>
                        {role.label}
                      </option>
                    ))}
                  </select>
                </div>

                {needsContractorForEdit && (
                  <div>
                    <label
                      htmlFor="edit-contractor"
                      className="block text-[12px] font-semibold text-graphite-700"
                    >
                      Contractor organisation <span aria-hidden="true">*</span>
                    </label>
                    <select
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
                      className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                    >
                      <option value="">Select an active contractor...</option>
                      {assignableContractors.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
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

                <div className="flex flex-wrap gap-3 sm:col-span-2">
                  <button
                    type="submit"
                    disabled={updateMutation.isPending}
                    className="inline-flex min-h-11 items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60"
                  >
                    {updateMutation.isPending ? 'Saving changes...' : 'Save membership changes'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingMembership(null)}
                    className="inline-flex min-h-11 items-center justify-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>

        {/* Assign membership panel */}
        <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-4">
          <h2 className="text-[20px] leading-[28px] font-semibold text-graphite-900">
            Assign Membership
          </h2>
          <p className="mt-1 text-[13px] text-graphite-700">
            Grant a project role to an existing provisioned user. Public self-registration is disabled.
          </p>

          {assignFormError && (
            <div
              role="alert"
              className="mt-4 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {assignFormError}
            </div>
          )}

          <form onSubmit={handleAssignSubmit} noValidate className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="assign-user"
                className="block text-[12px] font-semibold text-graphite-700"
              >
                Existing user <span aria-hidden="true">*</span>
              </label>
              <select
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
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
              >
                <option value="" disabled>
                  Select an existing user...
                </option>
                {assignableUsers.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.display_name} ({u.email})
                  </option>
                ))}
              </select>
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
              <select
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
                className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
              >
                <option value="" disabled>
                  Select one of the four official roles...
                </option>
                {OFFICIAL_ROLE_OPTIONS.map((role) => (
                  <option key={role.code} value={role.code}>
                    {role.label}
                  </option>
                ))}
              </select>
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
                <select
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
                  className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                >
                  <option value="" disabled>
                    Select an active contractor...
                  </option>
                  {assignableContractors.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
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

            <button
              type="submit"
              disabled={assignMutation.isPending}
              className="inline-flex min-h-11 w-full items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 py-2 text-[14px] font-semibold text-drafting-0 hover:opacity-95 disabled:opacity-60"
            >
              {assignMutation.isPending ? 'Assigning membership...' : 'Assign project role'}
            </button>
          </form>
        </div>
      </div>

      {/* Native <dialog> confirmation modal for membership lifecycle changes */}
      <dialog
        ref={confirmDialogRef}
        aria-labelledby="confirm-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingConfirm(null)
        }}
        className="m-auto w-full max-w-md rounded-[6px] border border-line-300 bg-drafting-0 p-5 text-graphite-900"
      >
        {pendingConfirm && (
          <div>
            <h1 id="confirm-dialog-title" className="text-[20px] leading-[28px] font-semibold text-graphite-900">
              {pendingConfirm.mode === 'deactivate'
                ? 'Deactivate Project Membership?'
                : 'Reactivate Project Membership?'}
            </h1>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              {pendingConfirm.mode === 'deactivate'
                ? `Deactivating ${pendingConfirm.membership.user_display_name} (${pendingConfirm.membership.role_code}) immediately revokes project authorization for this role while preserving historical audit records.`
                : `Reactivating ${pendingConfirm.membership.user_display_name} (${pendingConfirm.membership.role_code}) restores their project access under the configured role and contractor link.`}
            </p>
            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <button
                type="button"
                autoFocus
                onClick={() => setPendingConfirm(null)}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deactivateMutation.isPending || updateMutation.isPending}
                onClick={handleConfirmLifecycleAction}
                className={
                  pendingConfirm.mode === 'deactivate'
                    ? 'inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60'
                    : 'inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60'
                }
              >
                {pendingConfirm.mode === 'deactivate'
                  ? deactivateMutation.isPending
                    ? 'Deactivating...'
                    : 'Confirm deactivation'
                  : updateMutation.isPending
                    ? 'Reactivating...'
                    : 'Confirm reactivation'}
              </button>
            </div>
          </div>
        )}
      </dialog>
    </section>
  )
}
