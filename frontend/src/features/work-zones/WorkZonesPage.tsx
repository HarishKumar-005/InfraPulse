import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import { Breadcrumbs } from '../../components/ui/Breadcrumbs'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Dialog, Input, Select, Textarea } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { useToast } from '../../components/ui/ToastProvider'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
import type {
  GeoJsonZoneGeometry,
  WorkZoneFeature,
  WorkZoneStatus,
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
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const queryClient = useQueryClient()
  const { pushToast } = useToast()

  const [statusFilter, setStatusFilter] = useState<WorkZoneStatus | ''>('')
  const [zoneSearch, setZoneSearch] = useState('')
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null)
  const [fitRequestKey, setFitRequestKey] = useState(0)
  const [mode, setMode] = useState<'view' | 'draw-new' | 'edit-draft'>('view')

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

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const zonesQuery = useQuery({
    queryKey: ['work-zones', projectId, statusFilter],
    queryFn: () => workZoneApi.list(projectId, { status: statusFilter }),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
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
      pushToast({ tone: 'error', title: 'Work zone save failed', description: msg })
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
      pushToast({ tone: 'error', title: 'Update failed', description: msg })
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
        `Work zone '${updated.properties.name}' transitioned to ${updated.properties.status}.`,
      )
      void queryClient.invalidateQueries({ queryKey: ['work-zones', projectId] })
      pushToast({
        tone: 'success',
        title: `Zone ${updated.properties.status}`,
        description: updated.properties.name,
      })
    },
    onError: (err: unknown) => {
      const msg = err instanceof ApiError ? err.message : 'Unable to transition work-zone status.'
      setPendingTransition(null)
      setStatusNotice(null)
      setActionError(msg)
      pushToast({ tone: 'error', title: 'Status transition failed', description: msg })
    },
  })

  const zones = useMemo(() => zonesQuery.data?.features ?? [], [zonesQuery.data])
  const filteredDirectoryZones = useMemo(() => {
    const q = zoneSearch.trim().toLowerCase()
    if (!q) return zones
    return zones.filter(
      (z) =>
        z.properties.name.toLowerCase().includes(q) ||
        z.properties.status.toLowerCase().includes(q),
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
  const isProjectAdmin = project.my_permissions.includes('work_zone:manage')
  const isProjectWritable = project.status === 'ACTIVE'
  const canManageZones = isProjectAdmin && isProjectWritable
  const hasUnsavedChanges = Boolean(pendingNewGeometry) || editingDirty

  function resetModes() {
    setStatusNotice(null)
    setMode('view')
    setPendingNewGeometry(null)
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
    resetModes()
    setActionError(null)
    setStatusNotice('Draw mode active: draw a polygon on the map or enter GeoJSON below.')
    setMode('draw-new')
  }

  function beginEditDraft(zone: WorkZoneFeature) {
    if (zone.properties.status !== 'DRAFT' || !canManageZones) {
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
    if (!geometryToSave && newGeoJsonText.trim()) {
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
    if (editGeoJsonText.trim() && !editingDirty) {
      try {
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
    <div className="flex min-h-0 flex-1 flex-col bg-survey-50">
      <header className="workspace-heading flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <Breadcrumbs
            items={[
              { label: 'Projects', to: '/projects' },
              { label: project.name, to: `/projects/${project.id}` },
              { label: 'Work Zones' },
            ]}
          />
          <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
            Geospatial Work Zones · {project.name}
          </p>
          <h1 className="mt-0.5 text-graphite-900">Work-Zone Boundary Map</h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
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
              <option value="DRAFT">DRAFT</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="SUSPENDED">SUSPENDED</option>
              <option value="ARCHIVED">ARCHIVED</option>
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

          {canManageZones && mode === 'view' && (
            <Button type="button" onClick={beginDrawNew} variant="primary">
              <Icon name="plus" size={14} />
              <span>Draw new draft zone</span>
            </Button>
          )}

          <Link
            to={
              effectiveSelectedId
                ? `/projects/${project.id}/spatial-analysis?zoneId=${encodeURIComponent(effectiveSelectedId)}`
                : `/projects/${project.id}/spatial-analysis`
            }
            className="ui-button ui-button--secondary"
          >
            <Icon name="search" size={14} />
            <span>Spatial Analysis</span>
          </Link>

          <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary">
            Back to project
          </Link>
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

      <div className="zones-layout">
        <div className="relative flex min-h-[440px] min-w-0 flex-1 flex-col p-4">
          <Card className="flex min-h-[420px] min-w-0 flex-1 flex-col overflow-hidden border border-line-300 bg-drafting-0">
            <WorkZoneMap
              zones={zones}
              selectedZoneId={effectiveSelectedId}
              onSelectZone={handleSelectZone}
              mode={mode}
              pendingNewGeometry={pendingNewGeometry}
              editingZone={mode === 'edit-draft' ? selectedZone : null}
              fitRequestKey={fitRequestKey}
              onDraftGeometryCaptured={(geo) => {
                setPendingNewGeometry(geo)
                setNewGeoJsonText(JSON.stringify(geo))
                setNewGeoJsonError(null)
                setStatusNotice('Polygon captured. Enter a work-zone name and save draft.')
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
          className="zone-inspector flex w-full min-w-0 shrink-0 flex-col gap-4 border-t border-line-200 bg-drafting-0 p-5"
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

          {mode === 'draw-new' && canManageZones && (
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
                  ? `Captured ${pendingNewGeometry.type} geometry ready for PostGIS SRID 4326 validation.`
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
                    rows={4}
                    value={newGeoJsonText}
                    onChange={(e) => {
                      setNewGeoJsonText(e.target.value)
                      if (newGeoJsonError) setNewGeoJsonError(null)
                      try {
                        const parsed = parseGeoJsonGeometryText(e.target.value)
                        setPendingNewGeometry(parsed)
                      } catch {
                        // Validated explicitly on submit
                      }
                    }}
                    className="mt-1 block w-full font-mono text-[12px]"
                  />
                </div>
              </details>

              {newGeoJsonError && (
                <p role="alert" className="text-[12px] text-hazard-crimson-700">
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

          {mode === 'edit-draft' && selectedZone && canManageZones && (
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
                <p role="alert" className="text-[12px] text-hazard-crimson-700">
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

          {/* Zone directory list */}
          <div>
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[13px] font-bold uppercase tracking-wider text-graphite-700">
                Project Work Zones ({zones.length})
              </h2>
            </div>

            {zones.length > 3 && (
              <div className="relative mt-2">
                <Input
                  type="search"
                  aria-label="Filter zone directory"
                  value={zoneSearch}
                  onChange={(e) => setZoneSearch(e.target.value)}
                  placeholder="Search zone name..."
                  className="w-full pl-8 text-[12.5px]"
                />
                <span className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-graphite-500">
                  <Icon name="search" size={13} />
                </span>
              </div>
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
                        <span className="truncate font-semibold">{z.properties.name}</span>
                        <Badge className={`shrink-0 border ${statusBadgeClasses(z.properties.status)}`}>
                          {z.properties.status}
                        </Badge>
                      </Button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          {/* Selected zone detail inspector */}
          {selectedZone && mode === 'view' && (
            <div className="rounded-control border border-line-300 bg-survey-50 p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[12px] font-semibold uppercase tracking-wide text-graphite-500">
                    Selected Work Zone
                  </p>
                  <h3 className="mt-0.5 text-[16px] font-semibold text-graphite-900">
                    {selectedZone.properties.name}
                  </h3>
                </div>
                <Badge className={`border ${statusBadgeClasses(selectedZone.properties.status)}`}>
                  {selectedZone.properties.status}
                </Badge>
              </div>

              <dl className="mt-3 space-y-2 text-[12px]">
                <div>
                  <dt className="font-semibold text-graphite-700">Zone ID</dt>
                  <dd className="break-all tabular-nums-mono text-graphite-900">
                    {selectedZone.id}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-graphite-700">PostGIS Geometry</dt>
                  <dd className="tabular-nums-mono text-graphite-900">
                    {selectedZone.geometry.type} · EPSG:4326
                  </dd>
                </div>
                {selectedZone.properties.suspension_reason && (
                  <div>
                    <dt className="font-semibold text-graphite-700">Suspension Reason</dt>
                    <dd className="text-graphite-900">
                      {selectedZone.properties.suspension_reason}
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="font-semibold text-graphite-700">Updated (IST)</dt>
                  <dd className="tabular-nums-mono text-graphite-500">
                    {formatAppDateTime(selectedZone.properties.updated_at)}
                  </dd>
                </div>
              </dl>

              {selectedZone.properties.status !== 'DRAFT' && (
                <p className="mt-3 rounded-control border border-line-200 bg-drafting-0 px-3 py-2 text-[12px] text-graphite-700">
                  {selectedZone.properties.status === 'ACTIVE'
                    ? 'Active work-zone geometry is immutable. Archive this zone and create a new draft to change boundaries.'
                    : selectedZone.properties.status === 'SUSPENDED'
                      ? 'Suspended work-zone geometry cannot be modified directly.'
                      : 'Archived work zone — terminal read-only record.'}
                </p>
              )}

              {canManageZones && selectedZone.properties.status !== 'ARCHIVED' && (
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
            <h1
              id="wz-transition-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              Transition Work Zone to {pendingTransition.targetStatus}?
            </h1>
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
            <h1
              id="wz-unsaved-dialog-title"
              className="text-[20px] leading-[28px] font-semibold text-graphite-900"
            >
              Discard Unsaved Boundary Changes?
            </h1>
            <p className="mt-2 text-[14px] leading-[20px] text-graphite-700">
              You have unsaved work-zone geometry changes. Discarding restores the last
              persisted PostGIS boundary.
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
