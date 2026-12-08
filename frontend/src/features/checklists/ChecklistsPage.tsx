import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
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
import { activityApi } from '../../services/activityApi'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import type {
  EvidenceRequirementAdminRead,
  ProjectEvidenceRequirementCreateRequest,
  ProjectEvidenceRequirementUpdateRequest,
} from '../../types/workPackage'
import { formatAppDateTime } from '../../utils/dateTime'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

const CODE_PATTERN = /^[A-Z][A-Z0-9_]{1,63}$/

type ModalMode =
  | { kind: 'create'; overrideGlobal: boolean }
  | { kind: 'edit'; requirement: EvidenceRequirementAdminRead }

function syncDialogOpen(dialog: HTMLDialogElement | null, isOpen: boolean) {
  if (!dialog) {
    return
  }
  if (isOpen) {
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
}

export function ChecklistsPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()

  const [selectedActivityId, setSelectedActivityId] = useState('')
  const [includeInactive, setIncludeInactive] = useState(true)
  const [actionStatus, setActionStatus] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Create / Override / Edit modal state
  const [modalMode, setModalMode] = useState<ModalMode | null>(null)
  const [formCode, setFormCode] = useState('')
  const [formLabel, setFormLabel] = useState('')
  const [formDescription, setFormDescription] = useState('')
  const [formPhotoGuidance, setFormPhotoGuidance] = useState('')
  const [formIsRequired, setFormIsRequired] = useState(true)
  const [formDisplayOrder, setFormDisplayOrder] = useState('10')
  const [codeError, setCodeError] = useState<string | null>(null)
  const [labelError, setLabelError] = useState<string | null>(null)
  const [orderError, setOrderError] = useState<string | null>(null)
  const [modalError, setModalError] = useState<string | null>(null)
  const formDialogRef = useRef<HTMLDialogElement>(null)
  const codeInputRef = useRef<HTMLInputElement>(null)
  const labelInputRef = useRef<HTMLInputElement>(null)

  // Deactivate confirmation dialog state
  const [pendingDeactivate, setPendingDeactivate] =
    useState<EvidenceRequirementAdminRead | null>(null)
  const deactivateDialogRef = useRef<HTMLDialogElement>(null)

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const activitiesQuery = useQuery({
    queryKey: ['project-activities', projectId, true],
    queryFn: () => activityApi.listActivities(projectId, { includeInactive: true }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const activities = useMemo(
    () => activitiesQuery.data?.items ?? [],
    [activitiesQuery.data?.items],
  )

  const resolvedActivityId = useMemo(() => {
    if (selectedActivityId && activities.some((a) => a.id === selectedActivityId)) {
      return selectedActivityId
    }
    const firstActive = activities.find((a) => a.is_active) ?? activities[0]
    return firstActive?.id ?? ''
  }, [activities, selectedActivityId])

  const selectedActivity = useMemo(
    () => activities.find((a) => a.id === resolvedActivityId) ?? null,
    [activities, resolvedActivityId],
  )

  const checklistConfigQuery = useQuery({
    queryKey: [
      'activity-checklist-config',
      projectId,
      resolvedActivityId,
      includeInactive,
    ],
    queryFn: () =>
      workPackageApi.getActivityChecklistConfig(
        projectId,
        resolvedActivityId,
        includeInactive,
      ),
    enabled: isValidProjectUuid && Boolean(resolvedActivityId),
  })

  useEffect(() => {
    syncDialogOpen(formDialogRef.current, modalMode !== null)
  }, [modalMode])

  useEffect(() => {
    syncDialogOpen(deactivateDialogRef.current, pendingDeactivate !== null)
  }, [pendingDeactivate])

  const invalidateChecklistQueries = async () => {
    await Promise.all([
      queryClient.invalidateQueries({
        queryKey: ['activity-checklist-config', projectId],
      }),
      queryClient.invalidateQueries({
        queryKey: ['work-package-checklist', projectId],
      }),
      queryClient.invalidateQueries({ queryKey: ['audit-events', projectId] }),
    ])
  }

  const createMutation = useMutation({
    mutationFn: (payload: ProjectEvidenceRequirementCreateRequest) =>
      workPackageApi.createProjectRequirement(
        projectId,
        resolvedActivityId,
        payload,
      ),
    onSuccess: async (res) => {
      setModalMode(null)
      setModalError(null)
      setActionError(null)
      setActionStatus(
        res.requirement.overrides_global
          ? `Saved project override for "${res.requirement.code}".`
          : `Added project requirement "${res.requirement.code}" (${res.requirement.label}).`,
      )
      queryClient.setQueryData(
        [
          'activity-checklist-config',
          projectId,
          resolvedActivityId,
          includeInactive,
        ],
        res.config,
      )
      await invalidateChecklistQueries()
    },
    onError: (err: unknown) => {
      setActionStatus(null)
      setModalError(
        err instanceof ApiError
          ? err.message
          : 'Unable to save project checklist requirement.',
      )
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({
      requirementId,
      payload,
    }: {
      requirementId: string
      payload: ProjectEvidenceRequirementUpdateRequest
    }) =>
      workPackageApi.updateProjectRequirement(projectId, requirementId, payload),
    onSuccess: async (res) => {
      setModalMode(null)
      setModalError(null)
      setActionError(null)
      const labelByStatus: Record<string, string> = {
        UPDATED: `Updated project requirement "${res.requirement.code}".`,
        REACTIVATED: `Reactivated project requirement "${res.requirement.code}".`,
        DEACTIVATED: `Deactivated project requirement "${res.requirement.code}".`,
        UNCHANGED: `No changes applied to "${res.requirement.code}".`,
      }
      setActionStatus(
        labelByStatus[res.mutation_status] ??
          `Saved "${res.requirement.code}".`,
      )
      queryClient.setQueryData(
        [
          'activity-checklist-config',
          projectId,
          resolvedActivityId,
          includeInactive,
        ],
        res.config,
      )
      await invalidateChecklistQueries()
    },
    onError: (err: unknown) => {
      setActionStatus(null)
      const msg =
        err instanceof ApiError
          ? err.message
          : 'Unable to update project requirement.'
      if (modalMode) {
        setModalError(msg)
      } else {
        setActionError(msg)
      }
    },
  })

  const deactivateMutation = useMutation({
    mutationFn: (requirementId: string) =>
      workPackageApi.deactivateProjectRequirement(projectId, requirementId),
    onSuccess: async (res) => {
      setPendingDeactivate(null)
      setActionError(null)
      setActionStatus(
        `Deactivated project requirement "${res.requirement.code}". Submitted & historical inspections retain their frozen snapshots.`,
      )
      queryClient.setQueryData(
        [
          'activity-checklist-config',
          projectId,
          resolvedActivityId,
          includeInactive,
        ],
        res.config,
      )
      await invalidateChecklistQueries()
    },
    onError: (err: unknown) => {
      setPendingDeactivate(null)
      setActionStatus(null)
      setActionError(
        err instanceof ApiError
          ? err.message
          : 'Unable to deactivate project requirement.',
      )
    },
  })

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="checklist-invalid-heading" className="p-4 lg:p-6">
        <Card className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1
            id="checklist-invalid-heading"
            className="text-[20px] font-semibold text-graphite-900"
          >
            Valid Project UUID Required
          </h1>
          <Link
            to="/projects"
            className="mt-4 inline-flex min-h-11 items-center rounded-control border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900"
          >
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  const resetModalErrors = () => {
    setCodeError(null)
    setLabelError(null)
    setOrderError(null)
    setModalError(null)
  }

  const openAddModal = () => {
    resetModalErrors()
    const nextOrder =
      (checklistConfigQuery.data?.effective_items.reduce(
        (max, item) => Math.max(max, item.display_order),
        0,
      ) ?? 0) + 1
    setFormCode('')
    setFormLabel('')
    setFormDescription('')
    setFormPhotoGuidance('')
    setFormIsRequired(true)
    setFormDisplayOrder(String(nextOrder))
    setModalMode({ kind: 'create', overrideGlobal: false })
  }

  const openOverrideModal = (globalItem: EvidenceRequirementAdminRead) => {
    resetModalErrors()
    setFormCode(globalItem.code)
    setFormLabel(globalItem.label)
    setFormDescription(globalItem.description ?? '')
    setFormPhotoGuidance(globalItem.photo_guidance ?? '')
    setFormIsRequired(globalItem.is_required)
    setFormDisplayOrder(String(globalItem.display_order))
    setModalMode({ kind: 'create', overrideGlobal: true })
  }

  const openEditModal = (item: EvidenceRequirementAdminRead) => {
    resetModalErrors()
    setFormCode(item.code)
    setFormLabel(item.label)
    setFormDescription(item.description ?? '')
    setFormPhotoGuidance(item.photo_guidance ?? '')
    setFormIsRequired(item.is_required)
    setFormDisplayOrder(String(item.display_order))
    setModalMode({ kind: 'edit', requirement: item })
  }

  const handleModalSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!modalMode) {
      return
    }
    resetModalErrors()

    const trimmedLabel = formLabel.trim()
    const parsedOrder = Number.parseInt(formDisplayOrder.trim(), 10)
    const normalizedCode = formCode.trim().toUpperCase()

    if (modalMode.kind === 'create' && !modalMode.overrideGlobal) {
      if (!CODE_PATTERN.test(normalizedCode)) {
        setCodeError(
          'Code must start with an uppercase letter and use 2-64 characters (A-Z, 0-9, _).',
        )
        codeInputRef.current?.focus()
        return
      }
    }

    if (trimmedLabel.length < 3 || trimmedLabel.length > 160) {
      setLabelError('Label must be between 3 and 160 characters.')
      labelInputRef.current?.focus()
      return
    }

    if (!Number.isInteger(parsedOrder) || parsedOrder < 0 || parsedOrder > 9999) {
      setOrderError('Display order must be a whole number from 0 to 9999.')
      return
    }

    const cleanDescription = formDescription.trim() || null
    const cleanGuidance = formPhotoGuidance.trim() || null

    if (modalMode.kind === 'create') {
      createMutation.mutate({
        code: normalizedCode,
        label: trimmedLabel,
        description: cleanDescription,
        photo_guidance: cleanGuidance,
        is_required: formIsRequired,
        display_order: parsedOrder,
        override_global: modalMode.overrideGlobal,
      })
      return
    }

    updateMutation.mutate({
      requirementId: modalMode.requirement.id,
      payload: {
        label: trimmedLabel,
        description: cleanDescription,
        photo_guidance: cleanGuidance,
        is_required: formIsRequired,
        display_order: parsedOrder,
      },
    })
  }

  const project = projectQuery.data
  const isProjectAdmin = project?.my_role_code === 'PROJECT_ADMINISTRATOR'
  const isProjectActive = project?.status === 'ACTIVE'
  const isActivityActive = selectedActivity?.is_active ?? false
  const canMutate = Boolean(isProjectAdmin && isProjectActive && isActivityActive)
  const config = checklistConfigQuery.data

  const isSavingModal = createMutation.isPending || updateMutation.isPending

  return (
    <section
      aria-labelledby="checklists-page-heading"
      className="flex flex-col gap-5 p-4 lg:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line-200 pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-[13px] text-graphite-700">
            <Link
              to={`/projects/${projectId}`}
              className="font-semibold text-survey-blue-700 hover:underline"
            >
              ← Back to project
            </Link>
            <span>/</span>
            <Link
              to={`/projects/${projectId}/coordination`}
              className="font-semibold text-survey-blue-700 hover:underline"
            >
              Coordination &amp; Evidence
            </Link>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2.5">
            <h1
              id="checklists-page-heading"
              className="text-[22px] font-semibold tracking-tight text-graphite-900"
            >
              Activity Evidence Checklists
            </h1>
            {project && (
              <Badge
                className={[
                  'rounded-badge border px-2 py-0.5 tabular-nums-mono text-[12px] font-semibold',
                  project.status === 'ACTIVE'
                    ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                    : 'border-line-300 bg-survey-50 text-graphite-700',
                ].join(' ')}
              >
                {project.status}
              </Badge>
            )}
          </div>
          <p className="mt-1 max-w-3xl text-[14px] text-graphite-700">
            {project
              ? `${project.name} — Review inherited global inspection baselines and manage project-specific photo requirements.`
              : 'Configure activity evidence requirements and inspect inherited global baselines.'}
          </p>
        </div>

        {canMutate && resolvedActivityId && (
          <Button
            type="button"
            variant="primary"
            onClick={openAddModal}
            className="min-h-11 rounded-control bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 hover:opacity-95"
          >
            Add project requirement
          </Button>
        )}
      </div>

      {project && !isProjectAdmin && (
        <Alert
          role="note"
          className="rounded-control border border-line-300 bg-survey-50 p-3 text-[13px] text-graphite-800"
        >
          Read-only view for role{' '}
          <span className="tabular-nums-mono font-semibold">
            {project.my_role_code}
          </span>
          . Only Project Administrators can add, override, edit, or deactivate
          project checklist requirements.
        </Alert>
      )}

      {project && project.status === 'ARCHIVED' && (
        <Alert
          role="note"
          className="rounded-control border border-signal-amber-700 bg-signal-amber-100 p-3 text-[13px] text-graphite-900"
        >
          This project is archived. Evidence checklists are read-only.
        </Alert>
      )}

      {actionStatus && (
        <Alert
          role="status"
          className="rounded-control border border-survey-blue-700 bg-survey-blue-100 p-3 text-[13px] font-medium text-survey-blue-700"
        >
          {actionStatus}
        </Alert>
      )}

      {actionError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] font-medium text-hazard-crimson-700"
        >
          {actionError}
        </Alert>
      )}

      {/* Activity selector bar */}
      <Card className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-[260px] flex-1">
            <label
              htmlFor="checklist-activity-select"
              className="block text-[13px] font-semibold text-graphite-900"
            >
              Activity type
            </label>
            <Select
              id="checklist-activity-select"
              value={resolvedActivityId}
              onChange={(e) => {
                setSelectedActivityId(e.target.value)
                setActionStatus(null)
                setActionError(null)
              }}
              className="mt-1.5 min-h-11 w-full max-w-md rounded-control border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
              disabled={activitiesQuery.isPending || activities.length === 0}
            >
              {activities.map((act) => (
                <option key={act.id} value={act.id}>
                  {act.name} ({act.code}) —{' '}
                  {act.scope === 'GLOBAL' ? 'Global' : 'Project'}
                  {act.is_active ? '' : ' [INACTIVE]'}
                </option>
              ))}
            </Select>
          </div>

          <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-[13px] font-medium text-graphite-900">
            <Input
              type="checkbox"
              checked={includeInactive}
              onChange={(e) => setIncludeInactive(e.target.checked)}
              className="h-4 w-4"
            />
            Show inactive project items
          </label>
        </div>
      </Card>

      {activitiesQuery.isError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
        >
          {activitiesQuery.error instanceof ApiError
            ? activitiesQuery.error.message
            : 'Unable to load project activities.'}
        </Alert>
      )}

      {checklistConfigQuery.isPending && resolvedActivityId && (
        <Alert
          role="status"
          className="rounded-control border border-line-300 bg-drafting-0 p-4 text-[14px] text-graphite-700"
        >
          Loading checklist configuration…
        </Alert>
      )}

      {checklistConfigQuery.isError && (
        <Alert
          role="alert"
          className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-4 text-[13px] text-hazard-crimson-700"
        >
          {checklistConfigQuery.error instanceof ApiError
            ? checklistConfigQuery.error.message
            : 'Unable to load checklist configuration.'}
        </Alert>
      )}

      {config && (
        <>
          {/* Section 1: Effective Checklist Preview */}
          <Card className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-3">
              <div>
                <h2
                  id="effective-checklist-heading"
                  className="text-[16px] font-semibold text-graphite-900"
                >
                  Effective Checklist for {config.activity_name}
                </h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Live checklist evaluated for active{' '}
                  <span className="tabular-nums-mono font-semibold">DRAFT</span>{' '}
                  work packages and reopened rework cycles. Already-submitted or
                  accepted packages stay pinned to their frozen submission
                  snapshot.
                </p>
              </div>
              <Badge className="rounded-badge border border-survey-blue-700 bg-survey-blue-100 px-2 py-0.5 tabular-nums-mono text-[12px] font-semibold text-survey-blue-700">
                {config.effective_items.length} active item
                {config.effective_items.length === 1 ? '' : 's'}
              </Badge>
            </div>

            {config.effective_items.length === 0 ? (
              <Alert
                role="alert"
                className="mt-3 rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[13px] text-hazard-crimson-700"
              >
                No active requirements exist for {config.activity_code}. Work
                package submission fails closed (
                <span className="tabular-nums-mono font-semibold">
                  CHECKLIST_NOT_CONFIGURED
                </span>
                ) until at least one mandatory requirement is active.
              </Alert>
            ) : (
              <div
                tabIndex={0}
                role="region"
                aria-labelledby="effective-checklist-heading"
                className="mt-3 overflow-x-auto"
              >
                <Table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-line-300 bg-survey-50 text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                      <th scope="col" className="px-3 py-2">
                        Order
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Code &amp; Label
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Origin
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Rule
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Description &amp; Photo Guidance
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {config.effective_items.map((item) => (
                      <tr
                        key={item.id}
                        className="border-b border-line-200 align-top last:border-b-0"
                      >
                        <td className="px-3 py-2.5 tabular-nums-mono font-semibold text-graphite-700">
                          {item.display_order}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="font-semibold text-graphite-900">
                            {item.label}
                          </div>
                          <div className="tabular-nums-mono text-[12px] text-graphite-500">
                            {item.code}
                          </div>
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge
                            className={[
                              'inline-block whitespace-nowrap rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold',
                              item.overrides_global
                                ? 'border-signal-amber-700 bg-signal-amber-100 text-signal-amber-700'
                                : item.scope === 'PROJECT'
                                  ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                                  : 'border-line-300 bg-survey-50 text-graphite-700',
                            ].join(' ')}
                          >
                            {item.overrides_global
                              ? 'PROJECT OVERRIDE'
                              : item.scope === 'PROJECT'
                                ? 'PROJECT CUSTOM'
                                : 'GLOBAL BASELINE'}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge className="inline-block whitespace-nowrap rounded-badge border border-line-300 bg-drafting-0 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-800">
                            {item.is_required ? 'MANDATORY' : 'OPTIONAL'}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5 text-[12px] text-graphite-700">
                          {item.description && <p>{item.description}</p>}
                          {item.photo_guidance && (
                            <p className="mt-1 text-graphite-900">
                              <span className="font-semibold">Guidance:</span>{' '}
                              {item.photo_guidance}
                            </p>
                          )}
                          {!item.description && !item.photo_guidance && (
                            <span className="text-graphite-500">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
          </Card>

          {/* Section 2: Inherited Global Baseline (Read-Only) */}
          <Card className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4">
            <div className="border-b border-line-200 pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2
                  id="global-baseline-heading"
                  className="text-[16px] font-semibold text-graphite-900"
                >
                  Inherited Global Baseline (Read-Only)
                </h2>
                <Badge className="whitespace-nowrap rounded-badge border border-line-300 bg-survey-50 px-2 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
                  IMMUTABLE CROSS-PROJECT STANDARD
                </Badge>
              </div>
              <p className="mt-1 text-[13px] text-graphite-700">
                Global baseline requirements are shared across all InfraPulse
                projects and cannot be edited directly. Create a project-scoped
                override if this project needs customized instructions, rule
                strictness, or suppression.
              </p>
            </div>

            {config.inherited_global_items.length === 0 ? (
              <p className="mt-3 text-[13px] text-graphite-600">
                No global baseline requirements are defined for{' '}
                <span className="tabular-nums-mono font-semibold">
                  {config.activity_code}
                </span>
                .
              </p>
            ) : (
              <div
                tabIndex={0}
                role="region"
                aria-labelledby="global-baseline-heading"
                className="mt-3 overflow-x-auto"
              >
                <Table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-line-300 bg-survey-50 text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                      <th scope="col" className="px-3 py-2">
                        Order
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Code &amp; Label
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Rule
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Project Inheritance Status
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {config.inherited_global_items.map((item) => (
                      <tr
                        key={item.id}
                        className="border-b border-line-200 align-top last:border-b-0"
                      >
                        <td className="px-3 py-2.5 tabular-nums-mono font-semibold text-graphite-700">
                          {item.display_order}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="font-semibold text-graphite-900">
                            {item.label}
                          </div>
                          <div className="tabular-nums-mono text-[12px] text-graphite-500">
                            {item.code}
                          </div>
                          {item.photo_guidance && (
                            <p className="mt-1 text-[12px] text-graphite-700">
                              {item.photo_guidance}
                            </p>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge className="inline-block whitespace-nowrap rounded-badge border border-line-300 bg-survey-50 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-800">
                            {item.is_required ? 'MANDATORY' : 'OPTIONAL'}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5">
                          {item.is_overridden_by_project ? (
                            <Badge className="inline-block whitespace-nowrap rounded-badge border border-signal-amber-700 bg-signal-amber-100 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-signal-amber-700">
                              {item.project_override_active
                                ? 'OVERRIDDEN IN PROJECT'
                                : 'SUPPRESSED BY PROJECT'}
                            </Badge>
                          ) : (
                            <Badge className="inline-block whitespace-nowrap rounded-badge border border-survey-blue-700 bg-survey-blue-100 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-survey-blue-700">
                              INHERITED ACTIVE
                            </Badge>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          {canMutate && !item.is_overridden_by_project ? (
                            <Button
                              type="button"
                              variant="outline"
                              onClick={() => openOverrideModal(item)}
                              className="min-h-10 rounded-control border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50"
                            >
                              Override for project
                            </Button>
                          ) : (
                            <span className="text-[12px] text-graphite-500">
                              {item.is_overridden_by_project
                                ? 'Managed below'
                                : 'Read-only'}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
          </Card>

          {/* Section 3: Project-Specific Requirements & Overrides */}
          <Card className="atlas-panel rounded-record border border-line-300 bg-drafting-0 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 pb-3">
              <div>
                <h2
                  id="project-requirements-heading"
                  className="text-[16px] font-semibold text-graphite-900"
                >
                  Project-Specific Requirements &amp; Overrides
                </h2>
                <p className="mt-0.5 text-[13px] text-graphite-700">
                  Changes below apply solely to{' '}
                  <span className="font-semibold text-graphite-900">
                    {project?.name ?? 'this project'}
                  </span>{' '}
                  and are recorded atomically in the project audit trail.
                </p>
              </div>
              <Badge className="rounded-badge border border-line-300 bg-survey-50 px-2 py-0.5 tabular-nums-mono text-[12px] font-semibold text-graphite-700">
                {config.project_items.length} project row
                {config.project_items.length === 1 ? '' : 's'}
              </Badge>
            </div>

            {config.project_items.length === 0 ? (
              <p className="mt-3 text-[13px] text-graphite-600">
                No project-specific checklist additions or overrides have been
                created for this activity yet.
              </p>
            ) : (
              <div
                tabIndex={0}
                role="region"
                aria-labelledby="project-requirements-heading"
                className="mt-3 overflow-x-auto"
              >
                <Table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-line-300 bg-survey-50 text-[12px] font-semibold uppercase tracking-wide text-graphite-700">
                      <th scope="col" className="px-3 py-2">
                        Order
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Code &amp; Label
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Kind / Status
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Updated
                      </th>
                      <th scope="col" className="px-3 py-2">
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {config.project_items.map((item) => (
                      <tr
                        key={item.id}
                        className="border-b border-line-200 align-top last:border-b-0"
                      >
                        <td className="px-3 py-2.5 tabular-nums-mono font-semibold text-graphite-700">
                          {item.display_order}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="font-semibold text-graphite-900">
                            {item.label}
                          </div>
                          <div className="tabular-nums-mono text-[12px] text-graphite-500">
                            {item.code} ·{' '}
                            {item.is_required ? 'MANDATORY' : 'OPTIONAL'}
                          </div>
                          {item.description && (
                            <p className="mt-1 text-[12px] text-graphite-700">
                              {item.description}
                            </p>
                          )}
                          {item.photo_guidance && (
                            <p className="mt-1 text-[12px] text-graphite-900">
                              <span className="font-semibold">Guidance:</span>{' '}
                              {item.photo_guidance}
                            </p>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="flex flex-wrap gap-1.5">
                            <Badge
                              className={[
                                'whitespace-nowrap rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold',
                                item.overrides_global
                                  ? 'border-signal-amber-700 bg-signal-amber-100 text-signal-amber-700'
                                  : 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700',
                              ].join(' ')}
                            >
                              {item.overrides_global
                                ? 'PROJECT OVERRIDE'
                                : 'PROJECT CUSTOM'}
                            </Badge>
                            <Badge
                              className={[
                                'whitespace-nowrap rounded-badge border px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold',
                                item.is_active
                                  ? 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
                                  : 'border-line-300 bg-survey-50 text-graphite-600',
                              ].join(' ')}
                            >
                              {item.is_active ? 'ACTIVE' : 'INACTIVE'}
                            </Badge>
                          </div>
                        </td>
                        <td className="px-3 py-2.5 tabular-nums-mono text-[12px] text-graphite-600">
                          {formatAppDateTime(item.updated_at)}
                        </td>
                        <td className="px-3 py-2.5">
                          {canMutate ? (
                            <div className="flex flex-wrap gap-2">
                              <Button
                                type="button"
                                variant="outline"
                                onClick={() => openEditModal(item)}
                                className="min-h-10 rounded-control border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50"
                              >
                                Edit
                              </Button>
                              {item.is_active ? (
                                <Button
                                  type="button"
                                  variant="danger-outline"
                                  onClick={() => setPendingDeactivate(item)}
                                  disabled={deactivateMutation.isPending}
                                  className="min-h-10 rounded-control border border-hazard-crimson-700 bg-drafting-0 px-3 text-[12px] font-semibold text-hazard-crimson-700 hover:bg-hazard-crimson-100"
                                >
                                  Deactivate
                                </Button>
                              ) : (
                                <Button
                                  type="button"
                                  variant="secondary"
                                  onClick={() =>
                                    updateMutation.mutate({
                                      requirementId: item.id,
                                      payload: { is_active: true },
                                    })
                                  }
                                  disabled={updateMutation.isPending}
                                  className="min-h-10 rounded-control border border-survey-blue-700 bg-survey-blue-100 px-3 text-[12px] font-semibold text-survey-blue-700"
                                >
                                  Reactivate
                                </Button>
                              )}
                            </div>
                          ) : (
                            <span className="text-[12px] text-graphite-500">
                              Read-only
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
          </Card>
        </>
      )}

      {/* Add / Override / Edit Dialog */}
      <Dialog
        ref={formDialogRef}
        aria-labelledby="checklist-form-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          if (!isSavingModal) {
            setModalMode(null)
          }
        }}
        className="w-full max-w-xl rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900 shadow-lg backdrop:bg-graphite-900/40"
      >
        {modalMode && (
          <form onSubmit={handleModalSubmit} className="flex flex-col gap-4" noValidate>
            <div>
              <h2
                id="checklist-form-dialog-title"
                className="text-[18px] font-semibold text-graphite-900"
              >
                {modalMode.kind === 'edit'
                  ? `Edit Project Requirement (${modalMode.requirement.code})`
                  : modalMode.overrideGlobal
                    ? `Override Global Requirement (${formCode})`
                    : 'Add Project Evidence Requirement'}
              </h2>
              <p className="mt-1 text-[13px] text-graphite-700">
                {modalMode.kind === 'create' && modalMode.overrideGlobal
                  ? 'Creates a project-scoped override without modifying the cross-project global baseline.'
                  : `Applies only to ${project?.name ?? 'this project'} for ${config?.activity_name ?? 'this activity'}.`}
              </p>
            </div>

            {modalError && (
              <Alert
                role="alert"
                className="rounded-control border border-hazard-crimson-700 bg-hazard-crimson-100 p-3 text-[12px] text-hazard-crimson-700"
              >
                {modalError}
              </Alert>
            )}

            <div>
              <label
                htmlFor="req-code-input"
                className="block text-[13px] font-semibold text-graphite-900"
              >
                Requirement code
              </label>
              <Input
                ref={codeInputRef}
                id="req-code-input"
                type="text"
                value={formCode}
                onChange={(e) => {
                  setFormCode(e.target.value.toUpperCase())
                  if (codeError) {
                    setCodeError(null)
                  }
                }}
                readOnly={modalMode.kind === 'edit' || modalMode.overrideGlobal}
                disabled={modalMode.kind === 'edit' || modalMode.overrideGlobal}
                placeholder="e.g. UTILITY_CLEARANCE_SIGN"
                aria-invalid={codeError ? 'true' : undefined}
                aria-describedby={codeError ? 'req-code-error' : 'req-code-hint'}
                autoFocus={modalMode.kind === 'create' && !modalMode.overrideGlobal}
                className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 tabular-nums-mono text-[13px] text-graphite-900 disabled:bg-survey-50"
              />
              {codeError ? (
                <p
                  id="req-code-error"
                  className="mt-1 text-[12px] font-medium text-hazard-crimson-700"
                >
                  {codeError}
                </p>
              ) : (
                <p id="req-code-hint" className="mt-1 text-[12px] text-graphite-600">
                  Uppercase letters, digits, and underscores (2-64 chars).
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="req-label-input"
                className="block text-[13px] font-semibold text-graphite-900"
              >
                Display label
              </label>
              <Input
                ref={labelInputRef}
                id="req-label-input"
                type="text"
                value={formLabel}
                onChange={(e) => {
                  setFormLabel(e.target.value)
                  if (labelError) {
                    setLabelError(null)
                  }
                }}
                placeholder="Concise requirement title shown to Field Engineers"
                aria-invalid={labelError ? 'true' : undefined}
                aria-describedby={labelError ? 'req-label-error' : undefined}
                autoFocus={modalMode.kind === 'edit' || (modalMode.kind === 'create' && modalMode.overrideGlobal)}
                className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
              />
              {labelError && (
                <p
                  id="req-label-error"
                  className="mt-1 text-[12px] font-medium text-hazard-crimson-700"
                >
                  {labelError}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="req-description-input"
                className="block text-[13px] font-semibold text-graphite-900"
              >
                Inspection description (optional)
              </label>
              <Textarea
                id="req-description-input"
                rows={2}
                value={formDescription}
                onChange={(e) => setFormDescription(e.target.value)}
                placeholder="What condition or compliance detail must this evidence confirm?"
                className="mt-1 w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[13px] text-graphite-900"
              />
            </div>

            <div>
              <label
                htmlFor="req-guidance-input"
                className="block text-[13px] font-semibold text-graphite-900"
              >
                Field photo guidance (optional)
              </label>
              <Textarea
                id="req-guidance-input"
                rows={2}
                value={formPhotoGuidance}
                onChange={(e) => setFormPhotoGuidance(e.target.value)}
                placeholder="Camera angle, distance, lighting, or reference landmarks for Field Engineers."
                className="mt-1 w-full rounded-control border border-line-300 bg-drafting-0 px-3 py-2 text-[13px] text-graphite-900"
              />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="req-order-input"
                  className="block text-[13px] font-semibold text-graphite-900"
                >
                  Display order
                </label>
                <Input
                  id="req-order-input"
                  type="number"
                  min={0}
                  max={9999}
                  value={formDisplayOrder}
                  onChange={(e) => {
                    setFormDisplayOrder(e.target.value)
                    if (orderError) {
                      setOrderError(null)
                    }
                  }}
                  aria-invalid={orderError ? 'true' : undefined}
                  aria-describedby={orderError ? 'req-order-error' : undefined}
                  className="mt-1 min-h-11 w-full rounded-control border border-line-300 bg-drafting-0 px-3 tabular-nums-mono text-[14px] text-graphite-900"
                />
                {orderError && (
                  <p
                    id="req-order-error"
                    className="mt-1 text-[12px] font-medium text-hazard-crimson-700"
                  >
                    {orderError}
                  </p>
                )}
              </div>

              <div className="flex items-end pb-2">
                <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-[13px] font-semibold text-graphite-900">
                  <Input
                    type="checkbox"
                    checked={formIsRequired}
                    onChange={(e) => setFormIsRequired(e.target.checked)}
                    className="h-4 w-4"
                  />
                  Mandatory before inspection submit
                </label>
              </div>
            </div>

            <div className="flex flex-wrap justify-end gap-2 border-t border-line-200 pt-3">
              <Button
                type="button"
                variant="outline"
                onClick={() => setModalMode(null)}
                disabled={isSavingModal}
                className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-4 text-[13px] font-semibold text-graphite-900"
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={isSavingModal}
                className="min-h-11 rounded-control bg-survey-blue-700 px-4 text-[13px] font-semibold text-drafting-0"
              >
                {isSavingModal
                  ? 'Saving…'
                  : modalMode.kind === 'edit'
                    ? 'Save changes'
                    : modalMode.overrideGlobal
                      ? 'Save override'
                      : 'Create requirement'}
              </Button>
            </div>
          </form>
        )}
      </Dialog>

      {/* Deactivate Confirmation Dialog */}
      <Dialog
        ref={deactivateDialogRef}
        aria-labelledby="deactivate-req-title"
        onCancel={(e) => {
          e.preventDefault()
          if (!deactivateMutation.isPending) {
            setPendingDeactivate(null)
          }
        }}
        className="w-full max-w-md rounded-record border border-line-300 bg-drafting-0 p-5 text-graphite-900 shadow-lg backdrop:bg-graphite-900/40"
      >
        {pendingDeactivate && (
          <div className="flex flex-col gap-3">
            <h2
              id="deactivate-req-title"
              className="text-[18px] font-semibold text-graphite-900"
            >
              Deactivate Requirement &ldquo;{pendingDeactivate.code}&rdquo;?
            </h2>
            <p className="text-[13px] text-graphite-700">
              {pendingDeactivate.overrides_global
                ? 'Deactivating this project override suppresses this requirement from future DRAFT checklists in this project.'
                : 'Deactivating removes this requirement from future DRAFT checklists in this project.'}{' '}
              Already-submitted and accepted work packages retain their frozen
              submission snapshots.
            </p>
            <div className="mt-2 flex flex-wrap justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                autoFocus
                onClick={() => setPendingDeactivate(null)}
                disabled={deactivateMutation.isPending}
                className="min-h-11 rounded-control border border-line-300 bg-drafting-0 px-4 text-[13px] font-semibold text-graphite-900"
              >
                Keep active
              </Button>
              <Button
                type="button"
                variant="danger"
                onClick={() => deactivateMutation.mutate(pendingDeactivate.id)}
                disabled={deactivateMutation.isPending}
                className="min-h-11 rounded-control bg-hazard-crimson-700 px-4 text-[13px] font-semibold text-drafting-0"
              >
                {deactivateMutation.isPending
                  ? 'Deactivating…'
                  : 'Deactivate requirement'}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </section>
  )
}
