import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Dialog, Input, Select, Table } from '../../components/ui/Primitives'
import { TableSkeleton } from '../../components/ui/Skeleton'
import { useToast } from '../../components/ui/ToastProvider'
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
  const { pushToast } = useToast()

  const [includeInactive, setIncludeInactive] = useState(true)
  const [searchTerm, setSearchTerm] = useState('')
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [selectedContractorId, setSelectedContractorId] = useState('')
  const [attachFieldError, setAttachFieldError] = useState<string | null>(null)
  const [attachFormError, setAttachFormError] = useState<string | null>(null)
  const attachSelectRef = useRef<HTMLSelectElement>(null)

  const [newName, setNewName] = useState('')
  const [contactName, setContactName] = useState('')
  const [contactEmail, setContactEmail] = useState('')
  const [contactPhone, setContactPhone] = useState('')
  const [newNameError, setNewNameError] = useState<string | null>(null)
  const [createFormError, setCreateFormError] = useState<string | null>(null)
  const newNameRef = useRef<HTMLInputElement>(null)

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
      const msg = `Associated existing contractor '${attached.contractor_name}' with project.`
      setStatusMessage(msg)
      pushToast({ tone: 'success', title: 'Contractor linked', description: msg })
      void queryClient.invalidateQueries({ queryKey: ['project-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['available-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to attach contractor.'
      setStatusMessage(null)
      setAttachFormError(msg)
      pushToast({ tone: 'error', title: 'Attachment failed', description: msg })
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
      const msg = `Created contractor '${created.contractor_name}' and associated it with this project.`
      setStatusMessage(msg)
      pushToast({ tone: 'success', title: 'Contractor created', description: msg })
      void queryClient.invalidateQueries({ queryKey: ['project-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['available-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to create contractor.'
      setStatusMessage(null)
      setCreateFormError(msg)
      pushToast({ tone: 'error', title: 'Creation failed', description: msg })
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
      const msg = updated.is_active
        ? `Reactivated participation for '${updated.contractor_name}'.`
        : `Deactivated project participation for '${updated.contractor_name}'.`
      setStatusMessage(msg)
      pushToast({
        tone: updated.is_active ? 'success' : 'warning',
        title: updated.is_active ? 'Contractor reactivated' : 'Contractor deactivated',
        description: msg,
      })
      void queryClient.invalidateQueries({ queryKey: ['project-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['available-contractors', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof ApiError
          ? err.message
          : 'Unable to update contractor project participation.'
      setPendingConfirm(null)
      setStatusMessage(null)
      setActionError(msg)
      pushToast({ tone: 'error', title: 'Update failed', description: msg })
    },
  })

  const rosterItems = useMemo(() => rosterQuery.data?.items ?? [], [rosterQuery.data])
  const filteredRoster = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    if (!q) return rosterItems
    return rosterItems.filter(
      (item) =>
        item.contractor_name.toLowerCase().includes(q) ||
        (item.contact_name ?? '').toLowerCase().includes(q) ||
        (item.contact_email ?? '').toLowerCase().includes(q),
    )
  }, [rosterItems, searchTerm])

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="contractors-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700 bg-hazard-crimson-100 p-6">
          <h1 id="contractors-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  if (projectQuery.isPending || (projectQuery.isSuccess && rosterQuery.isPending)) {
    return (
      <section aria-label="Loading contractor roster" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project contractor roster...</span>
          <TableSkeleton rows={4} columns={5} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError || rosterQuery.isError) {
    const err = projectQuery.error ?? rosterQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="contractors-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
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
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Alert>
      </section>
    )
  }

  if (!projectQuery.data || !rosterQuery.data) {
    return null
  }

  const project = projectQuery.data
  const rosterData = rosterQuery.data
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
      className="atlas-page flex flex-1 flex-col"
    >
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-6">
        <div className="min-w-0">
          <Breadcrumbs
            items={[
              { label: 'Projects', to: '/projects' },
              { label: project.name, to: `/projects/${project.id}` },
              { label: 'Contractors' },
            ]}
          />
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Project Contractor Roster · {project.name}
          </p>
          <h1 id="contractors-heading" className="mt-1 text-graphite-900">
            Contractors
          </h1>
          <p className="mt-1 tabular-nums-mono text-[12px] text-graphite-700">
            YOUR ROLE: {project.my_role_code} · PROJECT STATUS: {project.status}
          </p>
        </div>

        <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary">
          Back to project
        </Link>
      </header>

      {(project.my_role_code === 'CONTRACTOR_SUPERVISOR' ||
        project.my_role_code === 'FIELD_ENGINEER') && (
        <Alert
          role="status"
          className="border border-survey-blue-700/40 bg-survey-blue-100 px-4 py-2.5 text-[13px] font-medium text-survey-blue-700"
        >
          Contractor-scoped view: showing only your assigned contractor organisation for this
          project.
        </Alert>
      )}

      {statusMessage && (
        <Alert
          role="status"
          className="border border-survey-blue-700/40 bg-survey-blue-100 px-4 py-2.5 text-[13px] font-medium text-survey-blue-700"
        >
          {statusMessage}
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

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <Card
          className={`border border-line-300 bg-drafting-0 p-5 ${
            isProjectAdmin && isProjectWritable ? 'xl:col-span-2' : 'xl:col-span-3'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-200 pb-4">
            <div>
              <h2 id="contractors-table-caption" className="text-[18px] font-semibold text-graphite-900">
                Associated Contractors ({rosterData.total})
              </h2>
              <p className="text-[13px] text-graphite-500">
                Global contractor records remain intact when project participation is deactivated.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {rosterItems.length > 0 && (
                <div className="relative">
                  <Input
                    type="search"
                    aria-label="Search contractors"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder="Search contractor..."
                    className="min-h-9 w-[180px] pl-8 text-[12.5px]"
                  />
                  <span className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-graphite-500">
                    <Icon name="search" size={13} />
                  </span>
                </div>
              )}

              {isProjectAdmin && (
                <label className="inline-flex min-h-9 items-center gap-2 text-[13px] text-graphite-900">
                  <Input
                    type="checkbox"
                    checked={includeInactive}
                    onChange={(e) => setIncludeInactive(e.target.checked)}
                  />
                  Include inactive associations
                </label>
              )}
            </div>
          </div>

          {filteredRoster.length === 0 ? (
            <div className="mt-4 rounded-control border border-line-200 bg-survey-50 p-6 text-center text-[14px] text-graphite-700">
              {rosterItems.length === 0
                ? 'No contractor organisations associated with this project yet.'
                : 'No contractors match your search query.'}
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="contractors-table-caption"
              className="membership-table-wrapper mt-4 rounded-control border border-line-300"
            >
              <Table className="membership-table text-left text-[13px]">
                <caption className="visually-hidden">
                  Project contractor organisations with global status, project association status,
                  and contact metadata
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Contractor Name</th>
                    <th scope="col">Global Status</th>
                    <th scope="col">Project Link</th>
                    <th scope="col">Contact</th>
                    <th scope="col">Linked (IST)</th>
                    {isProjectAdmin && isProjectWritable && (
                      <th scope="col" className="text-right">
                        Actions
                      </th>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {filteredRoster.map((item) => (
                    <tr key={item.association_id}>
                      <th scope="row" className="font-semibold text-graphite-900">
                        {item.contractor_name}
                      </th>
                      <td data-label="Global Status">
                        <Badge className="border border-line-300 bg-survey-50 text-graphite-700">
                          {item.contractor_status}
                        </Badge>
                      </td>
                      <td data-label="Project Link">
                        {item.is_active ? (
                          <Badge className="border border-survey-blue-700/30 bg-survey-blue-100 text-survey-blue-700">
                            ACTIVE
                          </Badge>
                        ) : (
                          <Badge className="border border-line-300 bg-survey-50 text-graphite-500">
                            INACTIVE
                          </Badge>
                        )}
                      </td>
                      <td data-label="Contact" className="text-[12px] text-graphite-700">
                        {item.contact_name || item.contact_email || item.contact_phone ? (
                          <div>
                            {item.contact_name && <div className="font-medium">{item.contact_name}</div>}
                            {item.contact_email && (
                              <div className="tabular-nums-mono text-graphite-500">
                                {item.contact_email}
                              </div>
                            )}
                            {item.contact_phone && (
                              <div className="tabular-nums-mono text-graphite-500">
                                {item.contact_phone}
                              </div>
                            )}
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td data-label="Linked (IST)" className="tabular-nums-mono text-[12px] text-graphite-500">
                        {formatAppDateTime(item.created_at)}
                      </td>
                      {isProjectAdmin && isProjectWritable && (
                        <td data-label="Actions" className="text-right">
                          {item.is_active ? (
                            <Button
                              type="button"
                              onClick={() => setPendingConfirm({ mode: 'deactivate', item })}
                              variant="danger-outline"
                            >
                              Deactivate link
                            </Button>
                          ) : (
                            <Button
                              type="button"
                              onClick={() => setPendingConfirm({ mode: 'reactivate', item })}
                              variant="outline"
                            >
                              Reactivate link
                            </Button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </Card>

        {isProjectAdmin && isProjectWritable && (
          <div className="space-y-6">
            <Card className="border border-line-200 bg-drafting-0 p-5">
              <h2 id="attach-contractor-heading" className="text-[16px] font-semibold text-graphite-900">
                Attach Existing Contractor
              </h2>
              <p className="mt-1 text-[13px] text-graphite-500">
                Link a shared active contractor organisation already registered in InfraPulse.
              </p>

              {attachFormError && (
                <Alert
                  role="alert"
                  className="mt-3 border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
                >
                  {attachFormError}
                </Alert>
              )}

              <form
                onSubmit={handleAttachSubmit}
                noValidate
                aria-labelledby="attach-contractor-heading"
                className="mt-4 space-y-3"
              >
                <div>
                  <label
                    htmlFor="attach-contractor-select"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Existing contractor <span aria-hidden="true">*</span>
                  </label>
                  <Select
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
                    className="mt-1 block w-full"
                  >
                    <option value="" disabled>
                      Select an available contractor...
                    </option>
                    {availableContractors.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </Select>
                  {attachFieldError && (
                    <p
                      id="attach-contractor-error"
                      className="mt-1 text-[12px] text-hazard-crimson-700"
                    >
                      {attachFieldError}
                    </p>
                  )}
                </div>

                <Button
                  type="submit"
                  disabled={attachMutation.isPending}
                  variant="primary"
                  className="w-full"
                >
                  {attachMutation.isPending ? 'Attaching...' : 'Attach existing contractor'}
                </Button>
              </form>
            </Card>

            <Card className="border border-line-200 bg-drafting-0 p-5">
              <h2 id="create-contractor-heading" className="text-[16px] font-semibold text-graphite-900">
                Create &amp; Associate New Contractor
              </h2>
              <p className="mt-1 text-[13px] text-graphite-500">
                Register a new contractor organisation and immediately add it to this project.
              </p>

              {createFormError && (
                <Alert
                  role="alert"
                  className="mt-3 border border-hazard-crimson-700/40 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
                >
                  {createFormError}
                </Alert>
              )}

              <form
                onSubmit={handleCreateSubmit}
                noValidate
                aria-labelledby="create-contractor-heading"
                className="mt-4 space-y-3"
              >
                <div>
                  <label
                    htmlFor="new-contractor-name"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Organisation name <span aria-hidden="true">*</span>
                  </label>
                  <Input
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
                    className="mt-1 block w-full"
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
                  <Input
                    id="new-contractor-contact-name"
                    name="contact_name"
                    type="text"
                    maxLength={150}
                    value={contactName}
                    onChange={(e) => setContactName(e.target.value)}
                    className="mt-1 block w-full"
                  />
                </div>

                <div>
                  <label
                    htmlFor="new-contractor-contact-email"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Contact email
                  </label>
                  <Input
                    id="new-contractor-contact-email"
                    name="contact_email"
                    type="email"
                    maxLength={320}
                    value={contactEmail}
                    onChange={(e) => setContactEmail(e.target.value)}
                    className="mt-1 block w-full"
                  />
                </div>

                <div>
                  <label
                    htmlFor="new-contractor-contact-phone"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Contact phone
                  </label>
                  <Input
                    id="new-contractor-contact-phone"
                    name="contact_phone"
                    type="tel"
                    maxLength={40}
                    value={contactPhone}
                    onChange={(e) => setContactPhone(e.target.value)}
                    className="mt-1 block w-full"
                  />
                </div>

                <Button
                  type="submit"
                  disabled={createMutation.isPending}
                  variant="primary"
                  className="w-full"
                >
                  {createMutation.isPending
                    ? 'Creating contractor...'
                    : 'Create & associate contractor'}
                </Button>
              </form>
            </Card>
          </div>
        )}
      </div>

      <Dialog
        ref={confirmDialogRef}
        aria-labelledby="contractor-confirm-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingConfirm(null)
        }}
        className="m-auto w-full max-w-md"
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
                disabled={toggleMutation.isPending}
                onClick={() => toggleMutation.mutate(pendingConfirm)}
                variant={pendingConfirm.mode === 'deactivate' ? 'danger' : 'primary'}
              >
                {pendingConfirm.mode === 'deactivate'
                  ? toggleMutation.isPending
                    ? 'Deactivating...'
                    : 'Confirm deactivation'
                  : toggleMutation.isPending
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
