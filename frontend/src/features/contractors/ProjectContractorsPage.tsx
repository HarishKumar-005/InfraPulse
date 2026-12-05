import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../../services/apiClient'
import { contractorApi } from '../../services/contractorApi'
import { projectApi } from '../../services/projectApi'
import type { ProjectContractorRead } from '../../types/contractor'
import { formatAppDateTime } from '../../utils/dateTime'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

interface PendingLinkConfirm {
  mode: 'deactivate' | 'reactivate'
  item: ProjectContractorRead
}

export function ProjectContractorsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()

  const [includeInactive, setIncludeInactive] = useState(true)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Attach existing contractor form
  const [selectedContractorId, setSelectedContractorId] = useState('')
  const [attachFieldError, setAttachFieldError] = useState<string | null>(null)
  const [attachFormError, setAttachFormError] = useState<string | null>(null)
  const attachSelectRef = useRef<HTMLSelectElement>(null)

  // Create & associate new contractor form
  const [newName, setNewName] = useState('')
  const [contactName, setContactName] = useState('')
  const [contactEmail, setContactEmail] = useState('')
  const [contactPhone, setContactPhone] = useState('')
  const [newNameError, setNewNameError] = useState<string | null>(null)
  const [createFormError, setCreateFormError] = useState<string | null>(null)
  const newNameRef = useRef<HTMLInputElement>(null)

  // Confirmation modal
  const [pendingConfirm, setPendingConfirm] = useState<PendingLinkConfirm | null>(null)
  const confirmDialogRef = useRef<HTMLDialogElement>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const rosterQuery = useQuery({
    queryKey: ['project-contractors', projectId, includeInactive],
    queryFn: () =>
      contractorApi.list(projectId, {
        includeInactive,
        limit: 100,
        offset: 0,
      }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const isProjectAdmin = Boolean(
    projectQuery.data?.my_permissions.includes('project:manage'),
  )
  const isProjectWritable = projectQuery.data?.status === 'ACTIVE'

  const availableQuery = useQuery({
    queryKey: ['available-contractors', projectId],
    queryFn: () => contractorApi.listAvailable(projectId),
    enabled: isValidProjectUuid && isProjectAdmin && isProjectWritable,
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

  const attachMutation = useMutation({
    mutationFn: () => contractorApi.attach(projectId, selectedContractorId),
    onSuccess: (attached) => {
      setSelectedContractorId('')
      setAttachFieldError(null)
      setAttachFormError(null)
      setActionError(null)
      setStatusMessage(
        `Associated existing contractor '${attached.contractor_name}' with project.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['project-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['available-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
    onError: (err: unknown) => {
      setStatusMessage(null)
      setAttachFormError(
        err instanceof ApiError ? err.message : 'Unable to attach contractor.',
      )
    },
  })

  const createMutation = useMutation({
    mutationFn: () =>
      contractorApi.createAndAssociate(projectId, {
        name: newName.trim(),
        contact_name: contactName.trim() ? contactName.trim() : null,
        contact_email: contactEmail.trim() ? contactEmail.trim() : null,
        contact_phone: contactPhone.trim() ? contactPhone.trim() : null,
      }),
    onSuccess: (created) => {
      setNewName('')
      setContactName('')
      setContactEmail('')
      setContactPhone('')
      setNewNameError(null)
      setCreateFormError(null)
      setActionError(null)
      setStatusMessage(
        `Created contractor '${created.contractor_name}' and associated it with this project.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['project-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['available-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
    onError: (err: unknown) => {
      setStatusMessage(null)
      setCreateFormError(
        err instanceof ApiError ? err.message : 'Unable to create contractor.',
      )
    },
  })

  const toggleMutation = useMutation({
    mutationFn: (confirm: PendingLinkConfirm) =>
      confirm.mode === 'deactivate'
        ? contractorApi.deactivate(projectId, confirm.item.contractor_id)
        : contractorApi.setAssociationActive(projectId, confirm.item.contractor_id, true),
    onSuccess: (updated) => {
      setPendingConfirm(null)
      setActionError(null)
      setStatusMessage(
        updated.is_active
          ? `Reactivated participation for '${updated.contractor_name}'.`
          : `Deactivated project participation for '${updated.contractor_name}'.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['project-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['available-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
    onError: (err: unknown) => {
      setPendingConfirm(null)
      setStatusMessage(null)
      setActionError(
        err instanceof ApiError
          ? err.message
          : 'Unable to update contractor project participation.',
      )
    },
  })

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="contractors-invalid-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1 id="contractors-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <Link
            to="/projects"
            className="mt-4 inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Return to projects
          </Link>
        </div>
      </section>
    )
  }

  if (projectQuery.isPending || (projectQuery.isSuccess && rosterQuery.isPending)) {
    return (
      <section aria-label="Loading contractor roster" className="p-4 lg:p-6">
        <div
          role="status"
          className="rounded-[4px] border border-line-300 bg-drafting-0 p-4 text-[14px] text-graphite-700"
        >
          Loading project contractor roster...
        </div>
      </section>
    )
  }

  if (projectQuery.isError || rosterQuery.isError) {
    const err = projectQuery.error ?? rosterQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="contractors-error-heading" className="p-4 lg:p-6">
        <div
          role="alert"
          className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Contractor Roster'}
          </p>
          <h1 id="contractors-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Contractor Roster Access Denied' : 'Roster Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load contractor roster.'}
          </p>
          <Link
            to="/projects"
            className="mt-4 inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
          >
            Return to projects
          </Link>
        </div>
      </section>
    )
  }

  if (!projectQuery.data || !rosterQuery.data) {
    return null
  }

  const project = projectQuery.data
  const rosterData = rosterQuery.data
  const roster = rosterData.items
  const availableContractors = availableQuery.data ?? []

  function handleAttachSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setAttachFormError(null)
    if (!selectedContractorId) {
      setAttachFieldError('Select an active global contractor organisation.')
      attachSelectRef.current?.focus()
      return
    }
    setAttachFieldError(null)
    attachMutation.mutate()
  }

  function handleCreateSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreateFormError(null)
    if (!newName.trim()) {
      setNewNameError('Contractor organisation name is required.')
      newNameRef.current?.focus()
      return
    }
    setNewNameError(null)
    createMutation.mutate()
  }

  return (
    <section
      aria-labelledby="contractors-heading"
      className="flex flex-1 flex-col gap-6 overflow-y-auto p-4 lg:p-6"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line-300 pb-4">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Project Contractor Roster · {project.name}
          </p>
          <h1
            id="contractors-heading"
            className="text-[26px] leading-[34px] font-semibold text-graphite-900"
          >
            Contractors
          </h1>
          <p className="mt-1 tabular-nums-mono text-[12px] text-graphite-700">
            YOUR ROLE: {project.my_role_code} · PROJECT STATUS: {project.status}
          </p>
        </div>

        <Link
          to={`/projects/${project.id}`}
          className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[13px] font-semibold text-graphite-900 hover:bg-survey-50"
        >
          Back to project
        </Link>
      </header>

      {(project.my_role_code === 'CONTRACTOR_SUPERVISOR' ||
        project.my_role_code === 'FIELD_ENGINEER') && (
        <div
          role="status"
          className="rounded-[4px] border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
        >
          Contractor-scoped view: showing only your assigned contractor organisation for this
          project.
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          className="rounded-[4px] border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
        >
          {statusMessage}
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
        <div
          className={`rounded-[6px] border border-line-300 bg-drafting-0 p-4 ${
            isProjectAdmin && isProjectWritable ? 'xl:col-span-2' : 'xl:col-span-3'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-3">
            <div>
              <h2
                id="contractors-table-caption"
                className="text-[20px] leading-[28px] font-semibold text-graphite-900"
              >
                Associated Contractors ({rosterData.total})
              </h2>
              <p className="text-[13px] text-graphite-700">
                Global contractor records remain intact when project participation is deactivated.
              </p>
            </div>

            {isProjectAdmin && (
              <label className="inline-flex min-h-11 items-center gap-2 text-[13px] text-graphite-900 lg:min-h-8">
                <input
                  type="checkbox"
                  checked={includeInactive}
                  onChange={(e) => setIncludeInactive(e.target.checked)}
                />
                Include inactive associations
              </label>
            )}
          </div>

          {roster.length === 0 ? (
            <div className="mt-4 rounded-[4px] border border-line-200 bg-survey-50 p-4 text-[14px] text-graphite-700">
              No contractor organisations associated with this project yet.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="contractors-table-caption"
              className="membership-table-wrapper mt-4 rounded-[4px] border border-line-200"
            >
              <table className="membership-table text-left text-[13px]">
                <caption className="visually-hidden">
                  Project contractor organisations with global status, project association status,
                  and contact metadata
                </caption>
                <thead>
                  <tr className="border-b border-line-300 text-[12px] font-semibold text-graphite-700">
                    <th scope="col" className="px-3 py-2.5">Contractor Name</th>
                    <th scope="col" className="px-3 py-2.5">Global Status</th>
                    <th scope="col" className="px-3 py-2.5">Project Link</th>
                    <th scope="col" className="px-3 py-2.5">Contact</th>
                    <th scope="col" className="px-3 py-2.5">Linked (IST)</th>
                    {isProjectAdmin && isProjectWritable && (
                      <th scope="col" className="px-3 py-2.5 text-right">Actions</th>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {roster.map((item) => (
                    <tr
                      key={item.association_id}
                      className="border-b border-line-200 last:border-b-0 hover:bg-survey-50"
                    >
                      <th scope="row" className="px-3 py-2.5 font-medium text-graphite-900">
                        {item.contractor_name}
                      </th>
                      <td data-label="Global Status" className="px-3 py-2.5">
                        <span className="inline-block rounded-[2px] border border-line-300 bg-survey-50 px-2 py-0.5 text-[11px] font-semibold text-graphite-700">
                          {item.contractor_status}
                        </span>
                      </td>
                      <td data-label="Project Link" className="px-3 py-2.5">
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
                      <td data-label="Contact" className="px-3 py-2.5 text-[12px] text-graphite-700">
                        {item.contact_name || item.contact_email || item.contact_phone ? (
                          <div>
                            {item.contact_name && <div>{item.contact_name}</div>}
                            {item.contact_email && (
                              <div className="tabular-nums-mono">{item.contact_email}</div>
                            )}
                            {item.contact_phone && (
                              <div className="tabular-nums-mono">{item.contact_phone}</div>
                            )}
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td data-label="Linked (IST)" className="px-3 py-2.5 tabular-nums-mono text-[12px] text-graphite-700">
                        {formatAppDateTime(item.created_at)}
                      </td>
                      {isProjectAdmin && isProjectWritable && (
                        <td data-label="Actions" className="px-3 py-2.5 text-right">
                          {item.is_active ? (
                            <button
                              type="button"
                              onClick={() => setPendingConfirm({ mode: 'deactivate', item })}
                              className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-drafting-0 px-2.5 text-[12px] font-semibold text-hazard-crimson-700 hover:bg-hazard-crimson-100 lg:min-h-8"
                            >
                              Deactivate link
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setPendingConfirm({ mode: 'reactivate', item })}
                              className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-drafting-0 px-2.5 text-[12px] font-semibold text-survey-blue-700 hover:bg-survey-blue-100 lg:min-h-8"
                            >
                              Reactivate link
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {isProjectAdmin && isProjectWritable && (
          <div className="space-y-6">
            {/* Path A: Attach existing shared global contractor */}
            <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-4">
              <h2 id="attach-contractor-heading" className="text-[16px] font-semibold text-graphite-900">
                Attach Existing Contractor
              </h2>
              <p className="mt-1 text-[13px] text-graphite-700">
                Link a shared active contractor organisation already registered in InfraPulse.
              </p>

              {attachFormError && (
                <div
                  role="alert"
                  className="mt-3 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
                >
                  {attachFormError}
                </div>
              )}

              <form
                onSubmit={handleAttachSubmit}
                noValidate
                aria-labelledby="attach-contractor-heading"
                className="mt-3 space-y-3"
              >
                <div>
                  <label
                    htmlFor="attach-contractor-select"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Existing contractor <span aria-hidden="true">*</span>
                  </label>
                  <select
                    ref={attachSelectRef}
                    id="attach-contractor-select"
                    name="contractor_id"
                    required
                    value={selectedContractorId}
                    onChange={(e) => {
                      setSelectedContractorId(e.target.value)
                      if (attachFieldError) setAttachFieldError(null)
                    }}
                    aria-invalid={attachFieldError ? 'true' : 'false'}
                    aria-describedby={attachFieldError ? 'attach-contractor-error' : undefined}
                    className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                  >
                    <option value="" disabled>
                      Select an available contractor...
                    </option>
                    {availableContractors.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  {attachFieldError && (
                    <p
                      id="attach-contractor-error"
                      className="mt-1 text-[12px] text-hazard-crimson-700"
                    >
                      {attachFieldError}
                    </p>
                  )}
                </div>

                <button
                  type="submit"
                  disabled={attachMutation.isPending}
                  className="inline-flex min-h-11 w-full items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60"
                >
                  {attachMutation.isPending ? 'Attaching...' : 'Attach existing contractor'}
                </button>
              </form>
            </div>

            {/* Path B: Create new canonical contractor and associate */}
            <div className="rounded-[6px] border border-line-300 bg-drafting-0 p-4">
              <h2 id="create-contractor-heading" className="text-[16px] font-semibold text-graphite-900">
                Create &amp; Associate New Contractor
              </h2>
              <p className="mt-1 text-[13px] text-graphite-700">
                Register a new contractor organisation and immediately add it to this project.
              </p>

              {createFormError && (
                <div
                  role="alert"
                  className="mt-3 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
                >
                  {createFormError}
                </div>
              )}

              <form
                onSubmit={handleCreateSubmit}
                noValidate
                aria-labelledby="create-contractor-heading"
                className="mt-3 space-y-3"
              >
                <div>
                  <label
                    htmlFor="new-contractor-name"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Organisation name <span aria-hidden="true">*</span>
                  </label>
                  <input
                    ref={newNameRef}
                    id="new-contractor-name"
                    name="name"
                    type="text"
                    maxLength={200}
                    required
                    value={newName}
                    onChange={(e) => {
                      setNewName(e.target.value)
                      if (newNameError) setNewNameError(null)
                    }}
                    aria-invalid={newNameError ? 'true' : 'false'}
                    aria-describedby={newNameError ? 'new-contractor-name-error' : undefined}
                    className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                  />
                  {newNameError && (
                    <p
                      id="new-contractor-name-error"
                      className="mt-1 text-[12px] text-hazard-crimson-700"
                    >
                      {newNameError}
                    </p>
                  )}
                </div>

                <div>
                  <label
                    htmlFor="new-contractor-contact-name"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Contact person
                  </label>
                  <input
                    id="new-contractor-contact-name"
                    name="contact_name"
                    type="text"
                    maxLength={150}
                    value={contactName}
                    onChange={(e) => setContactName(e.target.value)}
                    className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                  />
                </div>

                <div>
                  <label
                    htmlFor="new-contractor-contact-email"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Contact email
                  </label>
                  <input
                    id="new-contractor-contact-email"
                    name="contact_email"
                    type="email"
                    maxLength={320}
                    value={contactEmail}
                    onChange={(e) => setContactEmail(e.target.value)}
                    className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                  />
                </div>

                <div>
                  <label
                    htmlFor="new-contractor-contact-phone"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Contact phone
                  </label>
                  <input
                    id="new-contractor-contact-phone"
                    name="contact_phone"
                    type="tel"
                    maxLength={40}
                    value={contactPhone}
                    onChange={(e) => setContactPhone(e.target.value)}
                    className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                  />
                </div>

                <button
                  type="submit"
                  disabled={createMutation.isPending}
                  className="inline-flex min-h-11 w-full items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60"
                >
                  {createMutation.isPending
                    ? 'Creating contractor...'
                    : 'Create & associate contractor'}
                </button>
              </form>
            </div>
          </div>
        )}
      </div>

      <dialog
        ref={confirmDialogRef}
        aria-labelledby="contractor-confirm-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingConfirm(null)
        }}
        className="m-auto w-full max-w-md rounded-[6px] border border-line-300 bg-drafting-0 p-5 text-graphite-900"
      >
        {pendingConfirm && (
          <div>
            <h1
              id="contractor-confirm-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              {pendingConfirm.mode === 'deactivate'
                ? 'Deactivate Project Participation?'
                : 'Reactivate Project Participation?'}
            </h1>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              {pendingConfirm.mode === 'deactivate'
                ? `Deactivating '${pendingConfirm.item.contractor_name}' on this project blocks contractor-scoped access and new assignments here while preserving the global contractor master record, other projects' links, and historical work.`
                : `Reactivating '${pendingConfirm.item.contractor_name}' restores this contractor's active project participation.`}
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
                disabled={toggleMutation.isPending}
                onClick={() => toggleMutation.mutate(pendingConfirm)}
                className={
                  pendingConfirm.mode === 'deactivate'
                    ? 'inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60'
                    : 'inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60'
                }
              >
                {pendingConfirm.mode === 'deactivate'
                  ? toggleMutation.isPending
                    ? 'Deactivating...'
                    : 'Confirm deactivation'
                  : toggleMutation.isPending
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
