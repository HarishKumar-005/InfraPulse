import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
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

  const [statusFilter, setStatusFilter] = useState<WorkZoneStatus | ''>('')
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null)
  const [fitRequestKey, setFitRequestKey] = useState(0)
  const [mode, setMode] = useState<'view' | 'draw-new' | 'edit-draft'>('view')

  const [statusNotice, setStatusNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Draw-new state
  const [newZoneName, setNewZoneName] = useState('')
  const [newZoneNameError, setNewZoneNameError] = useState<string | null>(null)
  const [pendingNewGeometry, setPendingNewGeometry] = useState<GeoJsonZoneGeometry | null>(null)
  const [newGeoJsonText, setNewGeoJsonText] = useState('')
  const [newGeoJsonError, setNewGeoJsonError] = useState<string | null>(null)
  const newZoneNameRef = useRef<HTMLInputElement>(null)

  // Edit-draft state
  const [editZoneName, setEditZoneName] = useState('')
  const [editZoneNameError, setEditZoneNameError] = useState<string | null>(null)
  const [editedGeometry, setEditedGeometry] = useState<GeoJsonZoneGeometry | null>(null)
  const [editingDirty, setEditingDirty] = useState(false)
  const [editGeoJsonText, setEditGeoJsonText] = useState('')
  const [editGeoJsonError, setEditGeoJsonError] = useState<string | null>(null)
  const editZoneNameRef = useRef<HTMLInputElement>(null)

  // Dialogs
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
    },
    onError: (err: unknown) => {
      setStatusNotice(null)
      setActionError(
        err instanceof ApiError ? err.message : 'Unable to create work zone.',
      )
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
    },
    onError: (err: unknown) => {
      setStatusNotice(null)
      setActionError(
        err instanceof ApiError ? err.message : 'Unable to save draft work zone.',
      )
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
    },
    onError: (err: unknown) => {
      setPendingTransition(null)
      setStatusNotice(null)
      setActionError(
        err instanceof ApiError ? err.message : 'Unable to transition work-zone status.',
      )
    },
  })

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="wz-invalid-heading" className="p-4 lg:p-6">
        <div className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-4">
          <h1 id="wz-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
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

  if (projectQuery.isPending || (projectQuery.isSuccess && zonesQuery.isPending)) {
    return (
      <section aria-label="Loading geospatial work zones" className="p-4 lg:p-6">
        <div
          role="status"
          className="rounded-[4px] border border-line-300 bg-drafting-0 p-4 text-[14px] text-graphite-700"
        >
          Loading project work-zone map...
        </div>
      </section>
    )
  }

  if (projectQuery.isError || zonesQuery.isError) {
    const err = projectQuery.error ?? zonesQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="wz-error-heading" className="p-4 lg:p-6">
        <div
          role="alert"
          className="max-w-2xl rounded-[6px] border border-hazard-crimson-700 bg-hazard-crimson-100 p-5"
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
            <Link
              to="/projects"
              className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
            >
              Return to projects
            </Link>
            {statusCode !== 403 && statusCode !== 404 && (
              <button
                type="button"
                onClick={() => void zonesQuery.refetch()}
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

  if (!projectQuery.data || !zonesQuery.data) {
    return null
  }

  const project = projectQuery.data
  const zones = zonesQuery.data.features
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
      {/* Compact geospatial workspace top bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line-300 bg-paper-100 px-4 py-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
            Geospatial Work Zones · {project.name}
          </p>
          <h1 className="text-[20px] leading-[28px] font-semibold text-graphite-900">
            Work-Zone Boundary Map
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div>
            <label htmlFor="wz-status-filter" className="visually-hidden">
              Filter work zones by status
            </label>
            <select
              id="wz-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as WorkZoneStatus | '')}
              className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-8"
            >
              <option value="">All statuses ({zones.length})</option>
              <option value="DRAFT">DRAFT</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="SUSPENDED">SUSPENDED</option>
              <option value="ARCHIVED">ARCHIVED</option>
            </select>
          </div>

          <button
            type="button"
            onClick={() => setFitRequestKey((k) => k + 1)}
            disabled={zones.length === 0}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 disabled:opacity-50 lg:min-h-8"
          >
            Fit all zones
          </button>

          {canManageZones && mode === 'view' && (
            <button
              type="button"
              onClick={beginDrawNew}
              className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-3 text-[12px] font-semibold text-drafting-0 hover:opacity-95 lg:min-h-8"
            >
              Draw new draft zone
            </button>
          )}

          <Link
            to={`/projects/${project.id}`}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-8"
          >
            Back to project
          </Link>
        </div>
      </header>

      {project.status === 'ARCHIVED' && (
        <div
          role="status"
          className="border-b border-line-300 bg-survey-50 px-4 py-2 text-[13px] text-graphite-700"
        >
          Archived project read-only mode: work zones can be inspected on the map, but creation,
          editing, and lifecycle changes are locked.
        </div>
      )}

      {/* Map canvas + side inspector split */}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <div className="relative flex min-h-[420px] flex-1 flex-col">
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
        </div>

        <aside
          aria-label="Work-zone inspector and controls"
          className="flex w-full shrink-0 flex-col gap-4 overflow-y-auto border-t border-line-300 bg-drafting-0 p-4 lg:w-[420px] lg:border-t-0 lg:border-l"
        >
          {statusNotice && (
            <div
              role="status"
              className="rounded-[4px] border border-survey-blue-700 bg-survey-blue-100 px-3 py-2 text-[13px] text-survey-blue-700"
            >
              {statusNotice}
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

          {mode === 'draw-new' && canManageZones && (
            <form
              onSubmit={handleCreateSubmit}
              noValidate
              aria-labelledby="draw-zone-heading"
              className="space-y-3 rounded-[4px] border border-survey-blue-700 bg-survey-50 p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 id="draw-zone-heading" className="text-[16px] font-semibold text-graphite-900">
                  Create Draft Work Zone
                </h2>
                <button
                  type="button"
                  onClick={handleCancelWorkMode}
                  className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[12px] font-semibold text-graphite-900 lg:min-h-8"
                >
                  Cancel
                </button>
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
                <input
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
                  className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                />
                {newZoneNameError && (
                  <p id="new-wz-name-error" className="mt-1 text-[12px] text-hazard-crimson-700">
                    {newZoneNameError}
                  </p>
                )}
              </div>

              <details className="rounded-[4px] border border-line-300 bg-drafting-0 p-2.5">
                <summary className="cursor-pointer text-[12px] font-semibold text-graphite-700">
                  Keyboard / GeoJSON polygon input fallback
                </summary>
                <div className="mt-2">
                  <label htmlFor="new-wz-geojson" className="block text-[11px] text-graphite-700">
                    GeoJSON Polygon or MultiPolygon (`[lon, lat]` WGS84)
                  </label>
                  <textarea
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
                    className="mt-1 block w-full rounded-[4px] border border-line-300 bg-drafting-0 p-2 font-mono text-[11px] text-graphite-900"
                  />
                </div>
              </details>

              {newGeoJsonError && (
                <p role="alert" className="text-[12px] text-hazard-crimson-700">
                  {newGeoJsonError}
                </p>
              )}

              <button
                type="submit"
                disabled={createMutation.isPending}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60"
              >
                {createMutation.isPending ? 'Saving draft zone...' : 'Save draft zone'}
              </button>
            </form>
          )}

          {mode === 'edit-draft' && selectedZone && canManageZones && (
            <form
              onSubmit={handleEditSubmit}
              noValidate
              aria-labelledby="edit-zone-heading"
              className="space-y-3 rounded-[4px] border border-survey-blue-700 bg-survey-50 p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 id="edit-zone-heading" className="text-[16px] font-semibold text-graphite-900">
                  Edit DRAFT Boundary
                </h2>
                <button
                  type="button"
                  onClick={handleCancelWorkMode}
                  className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[12px] font-semibold text-graphite-900 lg:min-h-8"
                >
                  Cancel edit
                </button>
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
                <input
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
                  className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                />
                {editZoneNameError && (
                  <p className="mt-1 text-[12px] text-hazard-crimson-700">{editZoneNameError}</p>
                )}
              </div>

              <details className="rounded-[4px] border border-line-300 bg-drafting-0 p-2.5">
                <summary className="cursor-pointer text-[12px] font-semibold text-graphite-700">
                  GeoJSON geometry editor
                </summary>
                <textarea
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
                  className="mt-2 block w-full rounded-[4px] border border-line-300 bg-drafting-0 p-2 font-mono text-[11px] text-graphite-900"
                />
              </details>

              {editGeoJsonError && (
                <p role="alert" className="text-[12px] text-hazard-crimson-700">
                  {editGeoJsonError}
                </p>
              )}

              <button
                type="submit"
                disabled={updateMutation.isPending}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60"
              >
                {updateMutation.isPending ? 'Saving changes...' : 'Save geometry'}
              </button>
            </form>
          )}

          {/* Zone directory list */}
          <div>
            <h2 className="text-[14px] font-semibold uppercase tracking-wide text-graphite-700">
              Project Work Zones ({zones.length})
            </h2>
            {zones.length === 0 ? (
              <div className="mt-2 rounded-[4px] border border-line-200 bg-survey-50 p-3 text-[13px] text-graphite-700">
                No persisted work zones match this filter yet.
              </div>
            ) : (
              <ul className="mt-2 space-y-1.5" aria-label="Work-zone directory">
                {zones.map((z) => {
                  const selected = z.id === effectiveSelectedId
                  return (
                    <li key={z.id}>
                      <button
                        type="button"
                        onClick={() => handleSelectZone(z.id)}
                        className={`flex min-h-11 w-full items-center justify-between gap-2 rounded-[4px] border px-3 py-2 text-left text-[13px] ${
                          selected
                            ? 'border-survey-blue-700 bg-survey-blue-100 text-graphite-900'
                            : 'border-line-200 bg-drafting-0 text-graphite-900 hover:bg-survey-50'
                        }`}
                      >
                        <span className="truncate font-medium">{z.properties.name}</span>
                        <span
                          className={`shrink-0 rounded-[2px] border px-2 py-0.5 text-[11px] font-semibold ${statusBadgeClasses(
                            z.properties.status,
                          )}`}
                        >
                          {z.properties.status}
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          {/* Selected zone detail inspector */}
          {selectedZone && mode === 'view' && (
            <div className="rounded-[4px] border border-line-300 bg-survey-50 p-3.5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
                    Selected Work Zone
                  </p>
                  <h3 className="text-[16px] font-semibold text-graphite-900">
                    {selectedZone.properties.name}
                  </h3>
                </div>
                <span
                  className={`rounded-[2px] border px-2 py-0.5 text-[11px] font-semibold ${statusBadgeClasses(
                    selectedZone.properties.status,
                  )}`}
                >
                  {selectedZone.properties.status}
                </span>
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
                  <dd className="tabular-nums-mono text-graphite-700">
                    {formatAppDateTime(selectedZone.properties.updated_at)}
                  </dd>
                </div>
              </dl>

              {selectedZone.properties.status !== 'DRAFT' && (
                <p className="mt-3 rounded-[4px] border border-line-200 bg-drafting-0 px-2.5 py-2 text-[12px] text-graphite-700">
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
                      <button
                        type="button"
                        onClick={() => beginEditDraft(selectedZone)}
                        className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-drafting-0 px-3 text-[12px] font-semibold text-survey-blue-700 hover:bg-survey-blue-100 lg:min-h-8"
                      >
                        Edit draft boundary
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setPendingTransition({ zone: selectedZone, targetStatus: 'ACTIVE' })
                        }
                        className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-3 text-[12px] font-semibold text-drafting-0 lg:min-h-8"
                      >
                        Activate zone
                      </button>
                    </>
                  )}
                  {selectedZone.properties.status === 'ACTIVE' && (
                    <button
                      type="button"
                      onClick={() =>
                        setPendingTransition({ zone: selectedZone, targetStatus: 'SUSPENDED' })
                      }
                      className="inline-flex min-h-11 items-center rounded-[4px] border border-fault-rust-700 bg-drafting-0 px-3 text-[12px] font-semibold text-fault-rust-700 hover:bg-fault-rust-100 lg:min-h-8"
                    >
                      Suspend zone
                    </button>
                  )}
                  {selectedZone.properties.status === 'SUSPENDED' && (
                    <button
                      type="button"
                      onClick={() =>
                        setPendingTransition({ zone: selectedZone, targetStatus: 'ACTIVE' })
                      }
                      className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-3 text-[12px] font-semibold text-drafting-0 lg:min-h-8"
                    >
                      Reactivate zone
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      setPendingTransition({ zone: selectedZone, targetStatus: 'ARCHIVED' })
                    }
                    className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-drafting-0 px-3 text-[12px] font-semibold text-hazard-crimson-700 hover:bg-hazard-crimson-100 lg:min-h-8"
                  >
                    Archive zone
                  </button>
                </div>
              )}
            </div>
          )}
        </aside>
      </div>

      {/* Native <dialog> for lifecycle confirmation */}
      <dialog
        ref={transitionDialogRef}
        aria-labelledby="wz-transition-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingTransition(null)
          setSuspensionReason('')
        }}
        className="m-auto w-full max-w-md rounded-[6px] border border-line-300 bg-drafting-0 p-5 text-graphite-900"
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
                <input
                  id="wz-suspension-reason"
                  type="text"
                  maxLength={1000}
                  value={suspensionReason}
                  onChange={(e) => setSuspensionReason(e.target.value)}
                  className="mt-1 block min-h-11 w-full rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[14px] text-graphite-900"
                />
              </div>
            )}

            <div className="mt-5 flex flex-wrap justify-end gap-3">
              <button
                type="button"
                autoFocus
                onClick={() => {
                  setPendingTransition(null)
                  setSuspensionReason('')
                }}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={transitionMutation.isPending}
                onClick={() => transitionMutation.mutate(pendingTransition)}
                className={`inline-flex min-h-11 items-center rounded-[4px] border px-4 text-[14px] font-semibold text-drafting-0 disabled:opacity-60 ${
                  pendingTransition.targetStatus === 'ARCHIVED'
                    ? 'border-hazard-crimson-700 bg-hazard-crimson-700'
                    : pendingTransition.targetStatus === 'SUSPENDED'
                      ? 'border-fault-rust-700 bg-fault-rust-700'
                      : 'border-survey-blue-700 bg-survey-blue-700'
                }`}
              >
                {transitionMutation.isPending
                  ? 'Updating...'
                  : `Confirm ${pendingTransition.targetStatus}`}
              </button>
            </div>
          </div>
        )}
      </dialog>

      {/* Native <dialog> guarding unsaved geometry edits */}
      <dialog
        ref={unsavedDialogRef}
        aria-labelledby="wz-unsaved-dialog-title"
        onCancel={(e) => {
          e.preventDefault()
          setPendingUnsavedAction(null)
        }}
        className="m-auto w-full max-w-md rounded-[6px] border border-line-300 bg-drafting-0 p-5 text-graphite-900"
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
              <button
                type="button"
                autoFocus
                onClick={() => setPendingUnsavedAction(null)}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-4 text-[14px] font-semibold text-graphite-900 hover:bg-survey-50"
              >
                Keep editing
              </button>
              <button
                type="button"
                onClick={confirmUnsavedDiscard}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-700 px-4 text-[14px] font-semibold text-drafting-0"
              >
                Discard changes
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  )
}
