import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { TechnicalDetails } from '../../components/ui/TechnicalDetails'
import { zoneStatusVisual } from '../coordination/statusHelpers'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Dialog, Input, Select, Textarea } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useToast } from '../../components/ui/ToastProvider'
import { ProjectZoneModeControl } from '../../components/zones/ProjectZoneModeControl'
import { StaticZoneFormPanel } from '../../components/zones/StaticZoneFormPanel'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
import type {
  GeoJsonZoneGeometry,
  StaticZoneRead,
  WorkZoneFeature,
  WorkZoneStatus,
  ZoneMode,
} from '../../types/workZone'
import { formatAppDateTime } from '../../utils/dateTime'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

interface PendingTransition {
  zone: WorkZoneFeature
  targetStatus: 'ACTIVE' | 'SUSPENDED' | 'ARCHIVED'
}

type PendingUnsavedAction =
  | { type: 'select-zone'; zoneId: string }
  | { type: 'cancel-mode' }

function statusBadgeClasses(status: WorkZoneStatus): string {
  switch (status) {
    case 'ACTIVE':
      return 'border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700'
    case 'SUSPENDED':
      return 'border-fault-rust-700 bg-fault-rust-100 text-fault-rust-700'
    case 'ARCHIVED':
      return 'border-line-300 bg-survey-50 text-graphite-500'
    case 'DRAFT':
    default:
      return 'border-graphite-500 bg-survey-50 text-graphite-700'
  }
}

function parseGeoJsonGeometryText(rawText: string): GeoJsonZoneGeometry {
  const parsed: unknown = JSON.parse(rawText)
  if (
    typeof parsed !== 'object' ||
    parsed === null ||
    !('type' in parsed) ||
    !('coordinates' in parsed)
  ) {
    throw new Error('GeoJSON must include "type" and "coordinates".')
  }
  const candidate = parsed as { type: unknown; coordinates: unknown }
  if (candidate.type !== 'Polygon' && candidate.type !== 'MultiPolygon') {
    throw new Error('GeoJSON "type" must be "Polygon" or "MultiPolygon".')
  }
  if (!Array.isArray(candidate.coordinates) || candidate.coordinates.length === 0) {
    throw new Error('GeoJSON "coordinates" must be a non-empty array.')
  }
  return candidate as GeoJsonZoneGeometry
}

export function WorkZonesPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  const [searchParams] = useSearchParams()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()
  const { pushToast } = useToast()

  const rawStatusParam = searchParams.get('status') ?? ''
  const initialStatusFilter: WorkZoneStatus | '' =
    rawStatusParam === 'DRAFT' ||
    rawStatusParam === 'ACTIVE' ||
    rawStatusParam === 'SUSPENDED' ||
    rawStatusParam === 'ARCHIVED'
      ? rawStatusParam
      : ''
  const initialZoneIdParam = searchParams.get('zoneId')

  const [statusFilter, setStatusFilter] = useState<WorkZoneStatus | ''>(initialStatusFilter)
  const [zoneSearch, setZoneSearch] = useState('')
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(initialZoneIdParam)
  const [fitRequestKey, setFitRequestKey] = useState(0)
  const [mode, setMode] = useState<'view' | 'draw-new' | 'edit-draft'>('view')
  const [viewModeOverride, setViewModeOverride] = useState<ZoneMode | null>(null)
  const [showRegisterStaticForm, setShowRegisterStaticForm] = useState(false)
  const [isDrawingStaticZone, setIsDrawingStaticZone] = useState(false)
  const [staticDrawnGeoJson, setStaticDrawnGeoJson] = useState<string | null>(null)

  const [statusNotice, setStatusNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [newZoneName, setNewZoneName] = useState('')
  const [newZoneNameError, setNewZoneNameError] = useState<string | null>(null)
  const [pendingNewGeometry, setPendingNewGeometry] = useState<GeoJsonZoneGeometry | null>(null)
  const [newGeoJsonText, setNewGeoJsonText] = useState('')
  const [newGeoJsonError, setNewGeoJsonError] = useState<string | null>(null)
  const newZoneNameRef = useRef<HTMLInputElement>(null)

  const [editZoneName, setEditZoneName] = useState('')
  const [editZoneNameError, setEditZoneNameError] = useState<string | null>(null)
  const [editedGeometry, setEditedGeometry] = useState<GeoJsonZoneGeometry | null>(null)
  const [editingDirty, setEditingDirty] = useState(false)
  const [editGeoJsonText, setEditGeoJsonText] = useState('')
  const [editGeoJsonError, setEditGeoJsonError] = useState<string | null>(null)
  const editZoneNameRef = useRef<HTMLInputElement>(null)

  const [pendingTransition, setPendingTransition] = useState<PendingTransition | null>(null)
  const [suspensionReason, setSuspensionReason] = useState('')
  const [pendingUnsavedAction, setPendingUnsavedAction] =
    useState<PendingUnsavedAction | null>(null)
  const transitionDialogRef = useRef<HTMLDialogElement>(null)
  const unsavedDialogRef = useRef<HTMLDialogElement>(null)

  const hasUnsavedChanges = Boolean(pendingNewGeometry || newGeoJsonText.trim() || newZoneName.trim()) || editingDirty
  const guardBoundary = hasUnsavedChanges || showRegisterStaticForm
  useEffect(() => {
    if (!guardBoundary) return
    function beforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault()
      event.returnValue = true
    }
    function checkLink(event: MouseEvent) {
      if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      const link = event.target instanceof Element ? event.target.closest('a[href]') : null
      if (!(link instanceof HTMLAnchorElement) || link.target || link.hasAttribute('download') ||
          link.getAttribute('href')?.startsWith('#') || link.href === window.location.href) return
      if (!window.confirm('Discard unsaved boundary changes and leave?')) {
        event.preventDefault()
        event.stopPropagation()
      }
    }
    window.addEventListener('beforeunload', beforeUnload)
    document.addEventListener('click', checkLink, true)
    return () => {
      window.removeEventListener('beforeunload', beforeUnload)
      document.removeEventListener('click', checkLink, true)
    }
  }, [guardBoundary])

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const projectActiveZoneMode: ZoneMode = projectQuery.data?.zone_mode ?? 'DYNAMIC'
  const inspectedZoneMode: ZoneMode = viewModeOverride ?? projectActiveZoneMode
  const isViewingInactiveMode =
    viewModeOverride !== null && viewModeOverride !== projectActiveZoneMode

  const zonesQuery = useQuery({
    queryKey: ['work-zones', projectId, statusFilter, viewModeOverride ?? 'ACTIVE_DEFAULT'],
    queryFn: () =>
      workZoneApi.list(projectId, {
        status: statusFilter,
        ...(viewModeOverride ? { mode: viewModeOverride } : {}),
      }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const staticZonesQuery = useQuery({
    queryKey: ['static-zones', projectId],
    queryFn: () => workZoneApi.listStaticZones(projectId),
    enabled:
      isValidProjectUuid &&
      projectQuery.isSuccess &&
      (projectActiveZoneMode === 'STATIC' || inspectedZoneMode === 'STATIC'),
  })

  const toggleStaticActivationMutation = useMutation({
    mutationFn: (args: { staticZoneId: string; isActive: boolean }) =>
      workZoneApi.setStaticZoneActivation(projectId, args.staticZoneId, args.isActive),
    onSuccess: (updated: StaticZoneRead) => {
      setActionError(null)
      setStatusNotice(
        `Static zone '${updated.zone_code} · ${updated.name}' is now ${updated.is_active ? 'ACTIVE' : 'INACTIVE'}.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['static-zones', projectId] })
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      pushToast({
        tone: 'success',
        title: `Static zone ${updated.is_active ? 'activated' : 'deactivated'}`,
        description: `${updated.zone_code} · ${updated.name}`,
      })
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof ApiError ? err.message : 'Unable to update static zone activation.'
      setActionError(msg)
      pushToast({ tone: 'error', title: 'Static zone update failed', description: msg })
    },
  })

  useEffect(() => {
    const dialog = transitionDialogRef.current
    if (!dialog) return
    if (pendingTransition) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal()
        else dialog.setAttribute('open', '')
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') dialog.close('')
      else dialog.removeAttribute('open')
    }
  }, [pendingTransition])

  useEffect(() => {
    const dialog = unsavedDialogRef.current
    if (!dialog) return
    if (pendingUnsavedAction) {
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal()
        else dialog.setAttribute('open', '')
      }
    } else if (dialog.open) {
      if (typeof dialog.close === 'function') dialog.close('')
      else dialog.removeAttribute('open')
    }
  }, [pendingUnsavedAction])

  const createMutation = useMutation({
    mutationFn: (payload: { name: string; geometry: GeoJsonZoneGeometry }) =>
      workZoneApi.create(projectId, payload),
    onSuccess: (created) => {
      setMode('view')
      setNewZoneName('')
      setNewZoneNameError(null)
      setPendingNewGeometry(null)
      setNewGeoJsonText('')
      setNewGeoJsonError(null)
      setActionError(null)
      setSelectedZoneId(created.id)
      setFitRequestKey((k) => k + 1)
      setStatusNotice(`Saved draft work zone '${created.properties.name}'.`)
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      pushToast({
        tone: 'success',
        title: 'Draft work zone saved',
        description: created.properties.name,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to create work zone.'
      setStatusNotice(null)
      setActionError(msg)
    },
  })

  const updateMutation = useMutation({
    mutationFn: (args: {
      zoneId: string
      name?: string
      geometry?: GeoJsonZoneGeometry
    }) =>
      workZoneApi.update(projectId, args.zoneId, {
        ...(args.name !== undefined ? { name: args.name } : {}),
        ...(args.geometry !== undefined ? { geometry: args.geometry } : {}),
      }),
    onSuccess: (updated) => {
      setMode('view')
      setEditedGeometry(null)
      setEditingDirty(false)
      setEditGeoJsonError(null)
      setActionError(null)
      setSelectedZoneId(updated.id)
      setStatusNotice(`Saved draft changes for '${updated.properties.name}'.`)
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      pushToast({
        tone: 'success',
        title: 'Draft boundary updated',
        description: updated.properties.name,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to save draft work zone.'
      setStatusNotice(null)
      setActionError(msg)
    },
  })

  const transitionMutation = useMutation({
    mutationFn: (req: PendingTransition) =>
      workZoneApi.transitionStatus(projectId, req.zone.id, {
        status: req.targetStatus,
        ...(req.targetStatus === 'SUSPENDED' && suspensionReason.trim()
          ? { suspension_reason: suspensionReason.trim() }
          : {}),
      }),
    onSuccess: (updated) => {
      setPendingTransition(null)
      setSuspensionReason('')
      setMode('view')
      setEditedGeometry(null)
      setEditingDirty(false)
      setActionError(null)
      setStatusNotice(
        `Work zone '${updated.properties.name}' transitioned to ${updated.properties.status.toLowerCase()}.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      pushToast({
        tone: 'success',
        title: `Zone ${updated.properties.status.toLowerCase()}`,
        description: updated.properties.name,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to transition work-zone status.'
      setPendingTransition(null)
      setStatusNotice(null)
      setActionError(msg)
    },
  })

  const zones = useMemo(() => zonesQuery.data?.features ?? [], [zonesQuery.data])
  const staticZoneMetadataById = useMemo(() => {
    const map = new Map<string, StaticZoneRead>()
    for (const item of staticZonesQuery.data?.items ?? []) {
      map.set(item.id, item)
    }
    return map
  }, [staticZonesQuery.data])
  const filteredDirectoryZones = useMemo(() => {
    const q = zoneSearch.trim().toLowerCase()
    if (!q) return zones
    return zones.filter(
      (z) =>
        z.properties.name.toLowerCase().includes(q) ||
        z.properties.status.toLowerCase().includes(q) ||
        (z.properties.zone_code?.toLowerCase().includes(q) ?? false) ||
        (z.properties.pincode?.toLowerCase().includes(q) ?? false),
    )
  }, [zones, zoneSearch])

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="wz-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700/40 bg-hazard-crimson-100 p-6">
          <h1 id="wz-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
            Valid Project UUID Required
          </h1>
          <Link to="/projects" className="ui-button ui-button--secondary mt-4">
            Return to projects
          </Link>
        </Card>
      </section>
    )
  }

  if (projectQuery.isPending || (projectQuery.isSuccess && zonesQuery.isPending)) {
    return (
      <section aria-label="Loading geospatial work zones" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading project work-zone map...</span>
          <CardListSkeleton cards={2} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError || zonesQuery.isError) {
    const err = projectQuery.error ?? zonesQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="wz-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Work Zones'}
          </p>
          <h1 id="wz-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403 ? 'Work-Zone Access Denied' : 'Work Zones Unavailable'}
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            {err instanceof ApiError ? err.message : 'Unable to load project work zones.'}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to="/projects" className="ui-button ui-button--secondary">
              Return to projects
            </Link>
            {statusCode !== 403 && statusCode !== 404 && (
              <Button type="button" onClick={() => void zonesQuery.refetch()} variant="primary">
                Retry
              </Button>
            )}
          </div>
        </Alert>
      </section>
    )
  }

  if (!projectQuery.data || !zonesQuery.data) {
    return null
  }

  const project = projectQuery.data
  const effectiveSelectedId =
    selectedZoneId && zones.some((z) => z.id === selectedZoneId)
      ? selectedZoneId
      : zones[0]?.id ?? null
  const selectedZone = zones.find((z) => z.id === effectiveSelectedId) ?? null
  const selectedStaticMeta =
    selectedZone && inspectedZoneMode === 'STATIC'
      ? staticZoneMetadataById.get(selectedZone.id) ?? null
      : null
  const isProjectAdmin = project.my_permissions.includes('work_zone:manage')
  const canSwitchMode = project.my_permissions.includes('project:manage')
  const isProjectWritable = project.status === 'ACTIVE'
  const canManageZones = isProjectAdmin && isProjectWritable
  const canDrawOrEditDynamic =
    canManageZones && projectActiveZoneMode === 'DYNAMIC' && inspectedZoneMode === 'DYNAMIC'
  const canDrawNewStaticHelper =
    canManageZones && showRegisterStaticForm && inspectedZoneMode === 'STATIC' && isDrawingStaticZone
  const effectiveMapMode: 'view' | 'draw-new' | 'edit-draft' = canDrawOrEditDynamic
    ? mode
    : canDrawNewStaticHelper
      ? 'draw-new'
      : 'view'

  function resetModes() {
    setStatusNotice(null)
    setMode('view')
    setPendingNewGeometry(null)
    setIsDrawingStaticZone(false)
    setStaticDrawnGeoJson(null)
    setNewZoneName('')
    setNewZoneNameError(null)
    setNewGeoJsonText('')
    setNewGeoJsonError(null)
    setEditedGeometry(null)
    setEditingDirty(false)
    setEditZoneNameError(null)
    setEditGeoJsonError(null)
  }

  function handleSelectZone(zoneId: string) {
    if (zoneId === effectiveSelectedId && mode === 'view') {
      return
    }
    if (hasUnsavedChanges) {
      setPendingUnsavedAction({ type: 'select-zone', zoneId })
      return
    }
    resetModes()
    setSelectedZoneId(zoneId)
    setActionError(null)
  }

  function handleCancelWorkMode() {
    if (hasUnsavedChanges) {
      setPendingUnsavedAction({ type: 'cancel-mode' })
      return
    }
    resetModes()
  }

  function confirmUnsavedDiscard() {
    const action = pendingUnsavedAction
    setPendingUnsavedAction(null)
    resetModes()
    if (action?.type === 'select-zone') {
      setSelectedZoneId(action.zoneId)
    }
  }

  function beginDrawNew() {
    if (!canDrawOrEditDynamic) return
    resetModes()
    setActionError(null)
    setStatusNotice('Draw mode active: draw a polygon on the map or enter GeoJSON below.')
    setMode('draw-new')
  }

  function beginEditDraft(zone: WorkZoneFeature) {
    if (zone.properties.status !== 'DRAFT' || !canDrawOrEditDynamic) {
      return
    }
    resetModes()
    setSelectedZoneId(zone.id)
    setEditZoneName(zone.properties.name)
    setEditedGeometry(zone.geometry)
    setEditGeoJsonText(JSON.stringify(zone.geometry))
    setActionError(null)
    setStatusNotice(null)
    setMode('edit-draft')
  }

  function handleCreateSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setActionError(null)
    const cleanedName = newZoneName.trim()
    if (!cleanedName) {
      setNewZoneNameError('Work-zone name is required.')
      newZoneNameRef.current?.focus()
      return
    }
    setNewZoneNameError(null)

    let geometryToSave = pendingNewGeometry
    if (newGeoJsonText.trim()) {
      try {
        geometryToSave = parseGeoJsonGeometryText(newGeoJsonText.trim())
        setNewGeoJsonError(null)
      } catch (err) {
        setNewGeoJsonError(err instanceof Error ? err.message : 'Invalid GeoJSON.')
        return
      }
    }
    if (!geometryToSave) {
      setNewGeoJsonError('Draw a polygon on the map or enter valid GeoJSON geometry.')
      return
    }

    createMutation.mutate({ name: cleanedName, geometry: geometryToSave })
  }

  function handleEditSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedZone) return
    setActionError(null)

    const cleanedName = editZoneName.trim()
    if (!cleanedName) {
      setEditZoneNameError('Work-zone name is required.')
      editZoneNameRef.current?.focus()
      return
    }
    setEditZoneNameError(null)

    let geometryToSave = editedGeometry ?? selectedZone.geometry
    if (editingDirty) {
      try {
        if (!editGeoJsonText.trim()) throw new Error('Enter the boundary GeoJSON or discard the edit.')
        geometryToSave = parseGeoJsonGeometryText(editGeoJsonText.trim())
        setEditGeoJsonError(null)
      } catch (err) {
        setEditGeoJsonError(err instanceof Error ? err.message : 'Invalid GeoJSON.')
        return
      }
    }

    updateMutation.mutate({
      zoneId: selectedZone.id,
      name: cleanedName,
      geometry: geometryToSave,
    })
  }

  return (
    <div data-boundary-dirty={guardBoundary} className="flex min-h-0 flex-1 flex-col bg-survey-50">
      <div className="border-b border-line-200 bg-drafting-0 px-4 py-2 sm:px-6">
        <ProjectSubNav project={project} activeSection="zones" compact />
      </div>

      <header className="workspace-heading flex flex-wrap items-center justify-between gap-2.5 !py-2.5 !px-4 sm:!px-6">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <h1 className="!text-[22px] !leading-[28px] text-graphite-900 sm:!text-[24px] sm:!leading-[30px]">
            Work-Zone Boundary Map
          </h1>
          <div className="flex flex-wrap items-center gap-2 rounded-control border border-line-200 bg-survey-50 px-2.5 py-1">
            <span className="text-xs font-semibold text-graphite-700">
              Live project setting
            </span>
            <ProjectZoneModeControl
              projectId={project.id}
              projectName={project.name}
              currentMode={projectActiveZoneMode}
              canManage={canSwitchMode && !guardBoundary}
              isProjectActive={isProjectWritable}
              compact
              onModeSwitched={(res) => {
                resetModes()
                setShowRegisterStaticForm(false)
                setViewModeOverride(null)
                setSelectedZoneId(null)
                setFitRequestKey((k) => k + 1)
                setStatusNotice(
                  `Project zone mode switched from ${res.previous_mode} to ${res.current_mode}.`,
                )
              }}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[12px] font-medium text-graphite-600">
              <span className="sr-only">Zone mode view:</span>View catalog
            </span>
            <div
              role="group"
              aria-label="Inspect zone source" title="Browse a catalog without changing the live project mode"
              className="inline-flex overflow-hidden rounded-control border border-line-300 bg-drafting-0"
            >
              <button
                type="button"
                onClick={() => {
                  if (guardBoundary && !window.confirm('Discard boundary changes and switch catalogs?')) return
                  resetModes()
                  setShowRegisterStaticForm(false)
                  setViewModeOverride(null)
                  setSelectedZoneId(null)
                  setFitRequestKey((k) => k + 1)
                }}
                className={`px-2.5 py-1.5 text-[12px] font-semibold ${
                  !isViewingInactiveMode
                    ? 'bg-survey-blue-700 text-drafting-0'
                    : 'bg-drafting-0 text-graphite-800 hover:bg-survey-50'
                }`}
              >
                Active ({projectActiveZoneMode === 'STATIC' ? 'Static' : 'Dynamic'})
              </button>
              <button
                type="button"
                onClick={() => {
                  if (guardBoundary && !window.confirm('Discard boundary changes and switch catalogs?')) return
                  resetModes()
                  setShowRegisterStaticForm(false)
                  setViewModeOverride(projectActiveZoneMode === 'DYNAMIC' ? 'STATIC' : 'DYNAMIC')
                  setSelectedZoneId(null)
                  setFitRequestKey((k) => k + 1)
                }}
                className={`border-l border-line-300 px-2.5 py-1.5 text-[12px] font-semibold ${
                  isViewingInactiveMode
                    ? 'bg-survey-blue-700 text-drafting-0'
                    : 'bg-drafting-0 text-graphite-800 hover:bg-survey-50'
                }`}
              >
                {projectActiveZoneMode === 'DYNAMIC'
                  ? canManageZones
                    ? 'Static Zones (Pre-configure)'
                    : 'Inspect Static Zones (Read-Only)'
                  : 'Inspect Dynamic Zones (Read-Only)'}
              </button>
            </div>
          </div>

          <div>
            <label htmlFor="wz-status-filter" className="visually-hidden">
              Filter work zones by status
            </label>
            <Select
              id="wz-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as WorkZoneStatus | '')}
              className="min-h-9 text-[13px]"
            >
              <option value="">All statuses ({zones.length})</option>
              {inspectedZoneMode === 'DYNAMIC' && <option value="DRAFT">Draft</option>}
              <option value="ACTIVE">Active</option>
              <option value="SUSPENDED">
                {inspectedZoneMode === 'STATIC' ? 'Inactive' : 'Suspended'}
              </option>
              {inspectedZoneMode === 'DYNAMIC' && <option value="ARCHIVED">Archived</option>}
            </Select>
          </div>

          <Button
            type="button"
            onClick={() => setFitRequestKey((k) => k + 1)}
            disabled={zones.length === 0}
            variant="secondary"
          >
            <Icon name="mapPin" size={14} />
            <span>Fit all zones</span>
          </Button>

          {canDrawOrEditDynamic && mode === 'view' && (
            <Button type="button" onClick={beginDrawNew} variant="primary">
              <Icon name="plus" size={14} />
              <span>Draw new draft zone</span>
            </Button>
          )}

          {canManageZones && inspectedZoneMode === 'STATIC' && !showRegisterStaticForm && (
            <Button
              type="button"
              onClick={() => {
                setActionError(null)
                setShowRegisterStaticForm(true)
              }}
              variant="primary"
            >
              <Icon name="plus" size={14} />
              <span>Register static zone</span>
            </Button>
          )}

          {effectiveSelectedId && (
            <Link
              to={`/projects/${project.id}/spatial-analysis?zoneId=${encodeURIComponent(effectiveSelectedId)}`}
              className="ui-button ui-button--secondary"
            >
              <Icon name="search" size={14} />
              <span>Analyze Selected Zone</span>
            </Link>
          )}
        </div>
      </header>

      {project.status === 'ARCHIVED' && (
        <Alert
          role="status"
          className="border-b border-line-200 bg-survey-50 px-6 py-2.5 text-[13px] text-graphite-700"
        >
          Archived project read-only mode: work zones can be inspected on the map, but creation,
          editing, and lifecycle changes are locked.
        </Alert>
      )}

      {isViewingInactiveMode && (
        <Alert
          role="status"
          className="border-b border-survey-blue-700/30 bg-survey-blue-100 px-6 py-2.5 text-[13px] text-survey-blue-700"
        >
          {inspectedZoneMode === 'STATIC'
            ? canManageZones
              ? 'Pre-configuring Static Zones while project remains in DYNAMIC mode. Registered static boundaries stay locked and will activate for scheduling once the project switches to STATIC mode.'
              : 'Read-only inspection of inactive Static Zone definitions. Work requests can only target active DYNAMIC zones while project mode is DYNAMIC.'
            : 'Read-only inspection of preserved Dynamic Zones while project operates in STATIC mode. Dynamic polygons remain intact and are not writable in STATIC mode.'}
        </Alert>
      )}

      {!isViewingInactiveMode && projectActiveZoneMode === 'STATIC' && (
        <Alert
          role="status"
          className="border-b border-line-200 bg-paper-100 px-6 py-2.5 text-[13px] text-graphite-800"
        >
          Project is operating in <strong>STATIC</strong> zone mode. Polygon boundaries are locked;
          only operational activation, vendor allocations, execution, and inspections change
          dynamically.
        </Alert>
      )}

      <div className="zones-layout">
        <div className="relative flex min-h-[440px] min-w-0 flex-1 flex-col p-3 sm:p-4 lg:min-h-[540px]">
          <Card className="flex min-h-[420px] min-w-0 flex-1 flex-col overflow-hidden border border-line-300 bg-drafting-0 lg:min-h-[520px]">
            <WorkZoneMap
              zones={zones}
              selectedZoneId={effectiveSelectedId}
              onSelectZone={handleSelectZone}
              mode={effectiveMapMode}
              pendingNewGeometry={canDrawOrEditDynamic || canDrawNewStaticHelper ? pendingNewGeometry : null}
              editingZone={effectiveMapMode === 'edit-draft' ? selectedZone : null}
              focusZoneId={initialZoneIdParam}
              focusZoneRequestKey={initialZoneIdParam ? 1 : 0}
              fitRequestKey={fitRequestKey}
              onDraftGeometryCaptured={(geo) => {
                setPendingNewGeometry(geo)
                if (showRegisterStaticForm && inspectedZoneMode === 'STATIC') {
                  setStaticDrawnGeoJson(JSON.stringify(geo))
                  setIsDrawingStaticZone(false)
                  setStatusNotice(
                    'Static zone boundary captured on map. Review details and submit to register.',
                  )
                } else {
                  setNewGeoJsonText(JSON.stringify(geo))
                  setNewGeoJsonError(null)
                  setStatusNotice('Polygon captured. Enter a work-zone name and save draft.')
                }
              }}
              onEditedGeometryChange={(geo) => {
                setEditedGeometry(geo)
                setEditingDirty(true)
                setEditGeoJsonText(JSON.stringify(geo))
                setEditGeoJsonError(null)
              }}
            />
          </Card>
        </div>

        <aside
          aria-label="Work-zone inspector and controls"
          className="zone-inspector flex w-full min-w-0 shrink-0 flex-col gap-4 border-t border-line-200 bg-drafting-0 p-4 sm:p-5 lg:w-[348px] xl:w-[380px]"
        >
          {statusNotice && (
            <Alert
              role="status"
              className="border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
            >
              {statusNotice}
            </Alert>
          )}

          {actionError && (
            <Alert
              role="alert"
              className="border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[13px] text-hazard-crimson-700"
            >
              {actionError}
            </Alert>
          )}

          {mode === 'draw-new' && canDrawOrEditDynamic && (
            <form
              onSubmit={handleCreateSubmit}
              noValidate
              aria-labelledby="draw-zone-heading"
              className="space-y-3 rounded-control border border-survey-blue-700 bg-survey-50 p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 id="draw-zone-heading" className="text-[15px] font-semibold text-graphite-900">
                  Create Draft Work Zone
                </h2>
                <Button type="button" onClick={handleCancelWorkMode} variant="secondary">
                  Cancel
                </Button>
              </div>

              <p className="text-[12px] text-graphite-700">
                {pendingNewGeometry
                  ? `Captured ${pendingNewGeometry.type} geometry ready for boundary validation.`
                  : 'Click vertices on the map and double-click to finish polygon drawing.'}
              </p>

              <div>
                <label
                  htmlFor="new-work-zone-name"
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Work-zone name <span aria-hidden="true">*</span>
                </label>
                <Input
                  ref={newZoneNameRef}
                  id="new-work-zone-name"
                  name="name"
                  type="text"
                  maxLength={200}
                  required
                  value={newZoneName}
                  onChange={(e) => {
                    setNewZoneName(e.target.value)
                    if (newZoneNameError) setNewZoneNameError(null)
                  }}
                  aria-invalid={newZoneNameError ? 'true' : 'false'}
                  aria-describedby={newZoneNameError ? 'new-wz-name-error' : undefined}
                  className="mt-1 block w-full"
                />
                {newZoneNameError && (
                  <p id="new-wz-name-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                    {newZoneNameError}
                  </p>
                )}
              </div>

              <details className="rounded-control border border-line-300 bg-drafting-0 p-2.5">
                <summary className="cursor-pointer text-[12px] font-semibold text-graphite-700">
                  Keyboard / GeoJSON polygon input fallback
                </summary>
                <div className="mt-2">
                  <label htmlFor="new-wz-geojson" className="block text-[12px] text-graphite-700">
                    GeoJSON Polygon or MultiPolygon (`[lon, lat]` WGS84)
                  </label>
                  <Textarea
                    id="new-wz-geojson"
                    aria-invalid={Boolean(newGeoJsonError)}
                    aria-describedby={newGeoJsonError ? "new-geometry-error" : undefined}
                    rows={4}
                    value={newGeoJsonText}
                    onChange={(e) => {
                      setNewGeoJsonText(e.target.value)
                      if (newGeoJsonError) setNewGeoJsonError(null)
                      try {
                        const parsed = parseGeoJsonGeometryText(e.target.value)
                        setPendingNewGeometry(parsed)
                      } catch {
                        setPendingNewGeometry(null)
                      }
                    }}
                    className="mt-1 block w-full font-mono text-[12px]"
                  />
                </div>
              </details>

              {newGeoJsonError && (
                <p id="new-geometry-error" role="alert" className="text-[12px] text-hazard-crimson-700">
                  {newGeoJsonError}
                </p>
              )}

              <Button
                type="submit"
                disabled={createMutation.isPending}
                variant="primary"
                className="w-full"
              >
                {createMutation.isPending ? 'Saving draft zone...' : 'Save draft zone'}
              </Button>
            </form>
          )}

          {mode === 'edit-draft' && selectedZone && canDrawOrEditDynamic && (
            <form
              onSubmit={handleEditSubmit}
              noValidate
              aria-labelledby="edit-zone-heading"
              className="space-y-3 rounded-control border border-survey-blue-700 bg-survey-50 p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 id="edit-zone-heading" className="text-[15px] font-semibold text-graphite-900">
                  Edit DRAFT Boundary
                </h2>
                <Button type="button" onClick={handleCancelWorkMode} variant="secondary">
                  Cancel edit
                </Button>
              </div>

              <p className="text-[12px] text-graphite-700">
                Drag polygon vertices on the map to adjust this DRAFT boundary, or edit GeoJSON
                below.
              </p>

              <div>
                <label
                  htmlFor="edit-work-zone-name"
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Work-zone name <span aria-hidden="true">*</span>
                </label>
                <Input
                  ref={editZoneNameRef}
                  id="edit-work-zone-name"
                  name="name"
                  type="text"
                  maxLength={200}
                  required
                  value={editZoneName}
                  onChange={(e) => {
                    setEditZoneName(e.target.value)
                    setEditingDirty(true)
                    if (editZoneNameError) setEditZoneNameError(null)
                  }}
                  aria-invalid={editZoneNameError ? 'true' : 'false'}
                  className="mt-1 block w-full"
                />
                {editZoneNameError && (
                  <p className="mt-1 text-[12px] text-hazard-crimson-700">{editZoneNameError}</p>
                )}
              </div>

              <details className="rounded-control border border-line-300 bg-drafting-0 p-2.5">
                <summary className="cursor-pointer text-[12px] font-semibold text-graphite-700">
                  GeoJSON geometry editor
                </summary>
                <Textarea
                  aria-label="Edit GeoJSON geometry"
                    aria-invalid={Boolean(editGeoJsonError)}
                    aria-describedby={editGeoJsonError ? "edit-geometry-error" : undefined}
                  rows={4}
                  value={editGeoJsonText}
                  onChange={(e) => {
                    setEditGeoJsonText(e.target.value)
                    setEditingDirty(true)
                    if (editGeoJsonError) setEditGeoJsonError(null)
                    try {
                      const parsed = parseGeoJsonGeometryText(e.target.value)
                      setEditedGeometry(parsed)
                    } catch {
                      // Validated cleanly on submit
                    }
                  }}
                  className="mt-2 block w-full font-mono text-[12px]"
                />
              </details>

              {editGeoJsonError && (
                <p id="edit-geometry-error" role="alert" className="text-[12px] text-hazard-crimson-700">
                  {editGeoJsonError}
                </p>
              )}

              <Button
                type="submit"
                disabled={updateMutation.isPending}
                variant="primary"
                className="w-full"
              >
                {updateMutation.isPending ? 'Saving changes...' : 'Save geometry'}
              </Button>
            </form>
          )}

          {showRegisterStaticForm && canManageZones && inspectedZoneMode === 'STATIC' && (
            <StaticZoneFormPanel
              projectId={project.id}
              drawnGeoJsonText={staticDrawnGeoJson}
              isDrawingOnMap={isDrawingStaticZone}
              onToggleMapDraw={() => {
                setActionError(null)
                setIsDrawingStaticZone((prev) => {
                  const next = !prev
                  if (next) {
                    setPendingNewGeometry(null)
                    setStatusNotice(
                      'Map draw active for new Static Zone. Click points to outline boundary.',
                    )
                  }
                  return next
                })
              }}
              onRegistered={(created) => {
                setShowRegisterStaticForm(false)
                setIsDrawingStaticZone(false)
                setStaticDrawnGeoJson(null)
                setPendingNewGeometry(null)
                setSelectedZoneId(created.id)
                setFitRequestKey((k) => k + 1)
                setStatusNotice(
                  `Registered immutable static zone '${created.zone_code} · ${created.name}'.`,
                )
              }}
              onCancel={() => {
                setShowRegisterStaticForm(false)
                setIsDrawingStaticZone(false)
                setStaticDrawnGeoJson(null)
                setPendingNewGeometry(null)
              }}
            />
          )}

          {/* Zone directory list */}
          <div>
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[13px] font-bold uppercase tracking-wider text-graphite-700">
                {inspectedZoneMode === 'STATIC' ? 'Static Zones' : 'Project Work Zones'} ({zones.length})
              </h2>
            </div>

            {zones.length > 3 && (
              <SearchField
                aria-label="Filter zone directory"
                value={zoneSearch}
                onChange={setZoneSearch}
                placeholder="Search zone name..."
                clearLabel="Clear zone search"
                className="mt-2 w-full"
                inputClassName="text-[12.5px]"
              />
            )}

            {zones.length === 0 ? (
              <div className="mt-2 rounded-control border border-line-200 bg-survey-50 p-4 text-[13px] text-graphite-700">
                No persisted work zones match this filter yet.
              </div>
            ) : (
              <ul className="mt-2.5 max-h-[300px] space-y-1.5 overflow-y-auto pr-1" aria-label="Work-zone directory">
                {filteredDirectoryZones.map((z) => {
                  const selected = z.id === effectiveSelectedId
                  return (
                    <li key={z.id}>
                      <Button
                        type="button"
                        onClick={() => handleSelectZone(z.id)}
                        className={`flex min-h-10 w-full items-center justify-between gap-2 rounded-control border px-3 py-2 text-left text-[13px] ${
                          selected
                            ? 'border-survey-blue-700 bg-survey-blue-100 text-graphite-900'
                            : 'border-line-200 bg-drafting-0 text-graphite-900 hover:bg-survey-50'
                        }`}
                      >
                        <span className="truncate font-semibold">
                          {z.properties.zone_code ? `${z.properties.zone_code} · ` : ''}
                          {z.properties.name}
                        </span>
                        <Badge className={`shrink-0 whitespace-nowrap break-normal border ${statusBadgeClasses(z.properties.status)}`}>
                          {z.properties.zone_mode === 'STATIC'
                            ? z.properties.status === 'ACTIVE'
                              ? 'Active'
                              : 'Inactive'
                            : zoneStatusVisual(z.properties.status).label}
                        </Badge>
                      </Button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          {/* Selected zone detail inspector */}
          {selectedZone && effectiveMapMode === 'view' && (
            <div className="rounded-control border border-line-300 bg-survey-50 p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <p className="text-[12px] font-semibold text-graphite-600">
                    {selectedZone.properties.zone_mode === 'STATIC'
                      ? 'Selected Static Zone (Fixed Boundary)'
                      : 'Selected Work Zone'}
                  </p>
                  <h3 className="mt-0.5 break-words text-[16px] font-semibold text-graphite-900">
                    {selectedZone.properties.name}
                  </h3>
                </div>
                <Badge className={`shrink-0 whitespace-nowrap break-normal border ${statusBadgeClasses(selectedZone.properties.status)}`}>
                  {selectedZone.properties.zone_mode === 'STATIC'
                    ? selectedZone.properties.status === 'ACTIVE'
                      ? 'Active'
                      : 'Inactive'
                    : zoneStatusVisual(selectedZone.properties.status).label}
                </Badge>
              </div>

              {selectedZone.properties.is_demo_placeholder && (
                <Alert
                  role="status"
                  className="mt-3 border border-survey-blue-700/40 bg-survey-blue-100 px-3 py-2 text-[12px] text-survey-blue-700"
                >
                  Demonstration Placeholder Grid — Not an official municipal or pincode boundary.
                </Alert>
              )}

              <dl className="mt-3 space-y-2 text-[12px]">
                {selectedZone.properties.zone_code && (
                  <div>
                    <dt className="font-semibold text-graphite-700">Zone code</dt>
                    <dd className="tabular-nums-mono text-graphite-900">
                      {selectedZone.properties.zone_code}
                    </dd>
                  </div>
                )}
                {selectedZone.properties.pincode && (
                  <div>
                    <dt className="font-semibold text-graphite-700">Pincode</dt>
                    <dd className="tabular-nums-mono text-graphite-900">
                      {selectedZone.properties.pincode}
                    </dd>
                  </div>
                )}
                {selectedZone.properties.locality_name && (
                  <div>
                    <dt className="font-semibold text-graphite-700">Locality / Corridor</dt>
                    <dd className="text-graphite-900">{selectedZone.properties.locality_name}</dd>
                  </div>
                )}
                {selectedZone.properties.suspension_reason &&
                  selectedZone.properties.zone_mode !== 'STATIC' && (
                    <div>
                      <dt className="font-semibold text-graphite-700">Suspension reason</dt>
                      <dd className="text-graphite-900">
                        {selectedZone.properties.suspension_reason}
                      </dd>
                    </div>
                  )}
                <div>
                  <dt className="font-semibold text-graphite-700">Last updated</dt>
                  <dd className="text-graphite-600">
                    {formatAppDateTime(selectedZone.properties.updated_at)}
                  </dd>
                </div>
              </dl>

              <TechnicalDetails label="Technical zone details" className="mt-3">
                <dl className="space-y-2">
                  <div>
                    <dt className="font-semibold text-graphite-600">Zone ID</dt>
                    <dd className="break-all tabular-nums-mono text-xs text-graphite-800">
                      {selectedZone.id}
                    </dd>
                  </div>
                  {selectedZone.properties.boundary_source && (
                    <div>
                      <dt className="font-semibold text-graphite-600">Boundary source</dt>
                      <dd className="tabular-nums-mono text-xs text-graphite-800">
                        {selectedZone.properties.boundary_source}
                      </dd>
                    </div>
                  )}
                  {selectedStaticMeta && (
                    <div>
                      <dt className="font-semibold text-graphite-600">Canonical geometry SHA-256</dt>
                      <dd className="break-all tabular-nums-mono text-xs text-graphite-800">
                        {selectedStaticMeta.geometry_sha256}
                      </dd>
                    </div>
                  )}
                  <div>
                    <dt className="font-semibold text-graphite-600">PostGIS geometry</dt>
                    <dd className="tabular-nums-mono text-xs text-graphite-800">
                      {selectedZone.geometry.type} · EPSG:4326
                    </dd>
                  </div>
                </dl>
              </TechnicalDetails>

              {selectedZone.properties.zone_mode === 'STATIC' ? (
                <>
                  <p className="mt-3 rounded-control border border-line-200 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-700">
                    Static polygon boundaries are immutable after registration. Administrators may
                    only toggle operational active/inactive status.
                  </p>
                  {canManageZones && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button
                        type="button"
                        disabled={toggleStaticActivationMutation.isPending}
                        onClick={() =>
                          toggleStaticActivationMutation.mutate({
                            staticZoneId: selectedZone.id,
                            isActive: selectedZone.properties.status !== 'ACTIVE',
                          })
                        }
                        variant={selectedZone.properties.status === 'ACTIVE' ? 'secondary' : 'primary'}
                      >
                        {toggleStaticActivationMutation.isPending
                          ? 'Updating...'
                          : selectedZone.properties.status === 'ACTIVE'
                            ? 'Deactivate static zone'
                            : 'Activate static zone'}
                      </Button>
                    </div>
                  )}
                </>
              ) : (
                <>
                  {selectedZone.properties.status !== 'DRAFT' && (
                    <p className="mt-3 rounded-control border border-line-200 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-700">
                      {selectedZone.properties.status === 'ACTIVE'
                        ? 'Active work-zone geometry is immutable. Archive this zone and create a new draft to change boundaries.'
                        : selectedZone.properties.status === 'SUSPENDED'
                          ? 'Suspended work-zone geometry cannot be modified directly.'
                          : 'Archived work zone — terminal read-only record.'}
                    </p>
                  )}

                  {canDrawOrEditDynamic && selectedZone.properties.status !== 'ARCHIVED' && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {selectedZone.properties.status === 'DRAFT' && (
                        <>
                          <Button
                            type="button"
                            onClick={() => beginEditDraft(selectedZone)}
                            variant="outline"
                          >
                            Edit draft boundary
                          </Button>
                          <Button
                            type="button"
                            onClick={() =>
                              setPendingTransition({ zone: selectedZone, targetStatus: 'ACTIVE' })
                            }
                            variant="primary"
                          >
                            Activate zone
                          </Button>
                        </>
                      )}
                      {selectedZone.properties.status === 'ACTIVE' && (
                        <Button
                          type="button"
                          onClick={() =>
                            setPendingTransition({ zone: selectedZone, targetStatus: 'SUSPENDED' })
                          }
                          variant="secondary"
                          className="text-fault-rust-700"
                        >
                          Suspend zone
                        </Button>
                      )}
                      {selectedZone.properties.status === 'SUSPENDED' && (
                        <Button
                          type="button"
                          onClick={() =>
                            setPendingTransition({ zone: selectedZone, targetStatus: 'ACTIVE' })
                          }
                          variant="primary"
                        >
                          Reactivate zone
                        </Button>
                      )}
                      <Button
                        type="button"
                        onClick={() =>
                          setPendingTransition({ zone: selectedZone, targetStatus: 'ARCHIVED' })
                        }
                        variant="danger-outline"
                      >
                        Archive zone
                      </Button>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </aside>
      </div>

      <Dialog
        ref={transitionDialogRef}
        aria-labelledby="wz-transition-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingTransition(null)
          setSuspensionReason('')
        }}
        className="m-auto w-full max-w-md"
      >
        {pendingTransition && (
          <div>
            <h2
              id="wz-transition-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              Transition Work Zone to {pendingTransition.targetStatus}?
            </h2>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              {pendingTransition.targetStatus === 'ACTIVE'
                ? `Activating '${pendingTransition.zone.properties.name}' freezes its geometry and makes it available for project work scheduling.`
                : pendingTransition.targetStatus === 'SUSPENDED'
                  ? `Suspending '${pendingTransition.zone.properties.name}' pauses new reservation eligibility.`
                  : `Archiving '${pendingTransition.zone.properties.name}' is permanent and terminal while preserving historical work records.`}
            </p>

            {pendingTransition.targetStatus === 'SUSPENDED' && (
              <div className="mt-3">
                <label
                  htmlFor="wz-suspension-reason"
                  className="block text-[12px] font-semibold text-graphite-700"
                >
                  Suspension reason (optional)
                </label>
                <Input
                  id="wz-suspension-reason"
                  type="text"
                  maxLength={1000}
                  value={suspensionReason}
                  onChange={(e) => setSuspensionReason(e.target.value)}
                  className="mt-1 block w-full"
                />
              </div>
            )}

            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => {
                  setPendingTransition(null)
                  setSuspensionReason('')
                }}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                type="button"
                disabled={transitionMutation.isPending}
                onClick={() => transitionMutation.mutate(pendingTransition)}
                variant={
                  pendingTransition.targetStatus === 'ARCHIVED' ? 'danger' : 'primary'
                }
                className={
                  pendingTransition.targetStatus === 'SUSPENDED'
                    ? 'border-fault-rust-700 bg-fault-rust-700 text-drafting-0'
                    : ''
                }
              >
                {transitionMutation.isPending
                  ? 'Updating...'
                  : `Confirm ${pendingTransition.targetStatus}`}
              </Button>
            </div>
          </div>
        )}
      </Dialog>

      <Dialog
        ref={unsavedDialogRef}
        aria-labelledby="wz-unsaved-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingUnsavedAction(null)
        }}
        className="m-auto w-full max-w-md"
      >
        {pendingUnsavedAction && (
          <div>
            <h2
              id="wz-unsaved-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              Discard Unsaved Boundary Changes?
            </h2>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              You have unsaved work-zone boundary changes. Discarding restores the last saved
              zone geometry.
            </p>
            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <Button
                type="button"
                autoFocus
                onClick={() => setPendingUnsavedAction(null)}
                variant="secondary"
              >
                Keep editing
              </Button>
              <Button type="button" onClick={confirmUnsavedDiscard} variant="danger">
                Discard changes
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  )
}
