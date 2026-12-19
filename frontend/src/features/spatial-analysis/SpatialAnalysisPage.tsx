import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ProjectSubNav } from '../../components/layout/ProjectSubNav'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Input, Select } from '../../components/ui/Primitives'
import { CardListSkeleton } from '../../components/ui/Skeleton'
import { ApiError } from '../../services/apiClient'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
import { zoneStatusVisual } from '../coordination/statusHelpers'
import type {
  GeoJsonZoneGeometry,
  ProximityAnalysisResponse,
  SpatialAnalysisOverlayState,
  SpatialAnalysisResponse,
  SpatialAnalysisToolId,
} from '../../types/workZone'
import {
  type DistanceDisplayUnit,
  SpatialAnalysisResultsPanel,
} from './SpatialAnalysisResultsPanel'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

const MAX_RADIUS_M = 10_000
const NOOP_GEOMETRY_HANDLER = () => {
  // Spatial Analysis Workspace renders non-editable work zones and temporary overlays.
}

type DistanceUnit = 'm' | 'km'

interface ToolSpec {
  id: SpatialAnalysisToolId
  label: string
  shortLabel: string
  description: string
}

const ANALYSIS_TOOLS: readonly ToolSpec[] = [
  {
    id: 'intersection',
    label: 'Intersection & Overlap',
    shortLabel: 'Intersection',
    description: 'Containment, boundary contact, shared area, and overlap percentages.',
  },
  {
    id: 'proximity',
    label: 'Proximity Search',
    shortLabel: 'Proximity',
    description: 'Find nearby work zones within a boundary-to-boundary search radius.',
  },
  {
    id: 'distance',
    label: 'Distance Measurement',
    shortLabel: 'Distance',
    description: 'Measure shortest boundary-to-boundary distance between work zones.',
  },
  {
    id: 'buffer',
    label: 'Buffer Generation',
    shortLabel: 'Buffer',
    description: 'Generate a temporary non-persisted buffer polygon around the selected zone.',
  },
]

function parseRadiusToMetres(rawValue: string, unit: DistanceUnit): { metres: number | null; error: string | null } {
  const num = Number(rawValue.trim())
  if (!rawValue.trim() || !Number.isFinite(num) || num <= 0) {
    return { metres: null, error: 'Enter a positive distance greater than 0.' }
  }
  const metres = unit === 'km' ? num * 1000 : num
  if (metres > MAX_RADIUS_M) {
    return {
      metres: null,
      error: `Distance must not exceed ${MAX_RADIUS_M.toLocaleString('en-IN')} m (10 km).`,
    }
  }
  return { metres, error: null }
}

function parseLimit(rawValue: string): { limit: number | null; error: string | null } {
  const parsed = Number(rawValue.trim())
  if (!rawValue.trim() || !Number.isInteger(parsed) || parsed < 1 || parsed > 500) {
    return { limit: null, error: 'Limit must be a whole number between 1 and 500.' }
  }
  return { limit: parsed, error: null }
}

export function SpatialAnalysisPage() {
  const { projectId = '' } = useParams<{ projectId: string }>()
  return <SpatialAnalysisWorkspace key={projectId} projectId={projectId} />
}

function SpatialAnalysisWorkspace({ projectId }: { projectId: string }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const isValidProjectUuid = UUID_PATTERN.test(projectId)
  const tabBaseId = useId()

  const requestedZoneId = searchParams.get('zoneId')
  const [activeTool, setActiveTool] = useState<SpatialAnalysisToolId>('intersection')
  const [fitRequestKey, setFitRequestKey] = useState(0)
  const [fitAnalysisKey, setFitAnalysisKey] = useState(0)
  const [highlightedZoneId, setHighlightedZoneId] = useState<string | null>(null)

  // Independent per-tool parameters (never leak incompatible values between tools)
  const [includeDisjoint, setIncludeDisjoint] = useState(false)
  const [intersectionLimitInput, setIntersectionLimitInput] = useState('100')
  const [intersectionLimitError, setIntersectionLimitError] = useState<string | null>(null)

  const [proximityRadiusInput, setProximityRadiusInput] = useState('100')
  const [proximityUnit, setProximityUnit] = useState<DistanceUnit>('m')
  const [proximityIncludeBuffer, setProximityIncludeBuffer] = useState(true)
  const [proximityLimitInput, setProximityLimitInput] = useState('100')
  const [proximityError, setProximityError] = useState<string | null>(null)

  const [distanceTargetZoneId, setDistanceTargetZoneId] = useState<string>('')
  const [distanceDisplayUnit, setDistanceDisplayUnit] = useState<DistanceDisplayUnit>('both')

  const [bufferRadiusInput, setBufferRadiusInput] = useState('100')
  const [bufferUnit, setBufferUnit] = useState<DistanceUnit>('m')
  const [bufferError, setBufferError] = useState<string | null>(null)
  const [bufferVisible, setBufferVisible] = useState(true)
  const [mobilePane, setMobilePane] = useState<'tools' | 'map' | 'results'>('map')

  // Active verified API results
  const [intersectionData, setIntersectionData] = useState<SpatialAnalysisResponse | null>(null)
  const [proximityData, setProximityData] = useState<ProximityAnalysisResponse | null>(null)
  const [distanceData, setDistanceData] = useState<ProximityAnalysisResponse | null>(null)
  const [bufferData, setBufferData] = useState<ProximityAnalysisResponse | null>(null)

  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [analysisError, setAnalysisError] = useState<string | null>(null)

  // Active context ref stays synchronized for async staleness checks
  const activeContextRef = useRef<{
    projectId: string
    zoneId: string | null
    tool: SpatialAnalysisToolId
  }>({
    projectId,
    zoneId: requestedZoneId && UUID_PATTERN.test(requestedZoneId) ? requestedZoneId : null,
    tool: activeTool,
  })
  const requestSeqRef = useRef(0)
  const abortControllerRef = useRef<AbortController | null>(null)

  const projectsQuery = useQuery({
    queryKey: ['projects', 'spatial-analysis-switcher'],
    queryFn: () => projectApi.list({ limit: 50, offset: 0 }),
  })

  const projectQuery = useQuery({
    queryKey: ['project', projectId],
    queryFn: () => projectApi.get(projectId),
    enabled: isValidProjectUuid,
  })

  const zonesQuery = useQuery({
    queryKey: ['work-zones', projectId, 'spatial-analysis'],
    queryFn: () => workZoneApi.list(projectId),
    enabled: isValidProjectUuid && projectQuery.isSuccess,
  })

  const zones = useMemo(() => zonesQuery.data?.features ?? [], [zonesQuery.data])
  const effectiveSelectedZoneId = useMemo(() => {
    if (requestedZoneId && UUID_PATTERN.test(requestedZoneId) && zones.some((z) => z.id === requestedZoneId)) {
      return requestedZoneId
    }
    return zones[0]?.id ?? null
  }, [requestedZoneId, zones])

  const selectedZone = useMemo(
    () => zones.find((z) => z.id === effectiveSelectedZoneId) ?? null,
    [zones, effectiveSelectedZoneId],
  )

  const otherZones = useMemo(
    () => zones.filter((z) => z.id !== effectiveSelectedZoneId),
    [zones, effectiveSelectedZoneId],
  )

  useEffect(() => {
    activeContextRef.current = {
      projectId,
      zoneId: effectiveSelectedZoneId,
      tool: activeTool,
    }
  }, [projectId, effectiveSelectedZoneId, activeTool])

  // Abort any in-flight request on unmount
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
    }
  }, [])

  function clearAllResultsAndOverlays() {
    abortControllerRef.current?.abort()
    abortControllerRef.current = null
    requestSeqRef.current += 1
    setIsAnalyzing(false)
    setAnalysisError(null)
    setHighlightedZoneId(null)
    setIntersectionData(null)
    setProximityData(null)
    setDistanceData(null)
    setBufferData(null)
  }

  function handleSelectZone(nextZoneId: string) {
    if (nextZoneId === effectiveSelectedZoneId) return
    clearAllResultsAndOverlays()
    setDistanceTargetZoneId((prev) => (prev === nextZoneId ? '' : prev))
    setSearchParams(
      (prev) => {
        const updated = new URLSearchParams(prev)
        updated.set('zoneId', nextZoneId)
        return updated
      },
      { replace: true },
    )
  }

  function handleSwitchProject(nextProjectId: string) {
    if (!nextProjectId || nextProjectId === projectId) return
    clearAllResultsAndOverlays()
    setDistanceTargetZoneId('')
    navigate(`/projects/${nextProjectId}/spatial-analysis`)
  }

  function handleSwitchTool(nextTool: SpatialAnalysisToolId) {
    if (nextTool === activeTool) return
    abortControllerRef.current?.abort()
    abortControllerRef.current = null
    requestSeqRef.current += 1
    setIsAnalyzing(false)
    setAnalysisError(null)
    setHighlightedZoneId(null)
    setIntersectionLimitError(null)
    setProximityError(null)
    setBufferError(null)
    setActiveTool(nextTool)
  }

  async function executeTool(toolToRun: SpatialAnalysisToolId) {
    if (!isValidProjectUuid || !effectiveSelectedZoneId) {
      return
    }

    if (toolToRun === 'intersection') {
      const parsed = parseLimit(intersectionLimitInput)
      setIntersectionLimitError(parsed.error)
      if (parsed.limit === null) return
    } else if (toolToRun === 'proximity') {
      const parsedRadius = parseRadiusToMetres(proximityRadiusInput, proximityUnit)
      const parsedLim = parseLimit(proximityLimitInput)
      const err = parsedRadius.error ?? parsedLim.error
      setProximityError(err)
      if (err) return
    } else if (toolToRun === 'buffer') {
      const parsedRadius = parseRadiusToMetres(bufferRadiusInput, bufferUnit)
      setBufferError(parsedRadius.error)
      if (parsedRadius.error) return
    }

    abortControllerRef.current?.abort()
    const controller = new AbortController()
    abortControllerRef.current = controller
    const seq = ++requestSeqRef.current
    const capturedProjectId = projectId
    const capturedZoneId = effectiveSelectedZoneId

    setIsAnalyzing(true)
    setAnalysisError(null)
    setHighlightedZoneId(null)

    const isStillCurrent = () =>
      requestSeqRef.current === seq &&
      activeContextRef.current.projectId === capturedProjectId &&
      activeContextRef.current.zoneId === capturedZoneId &&
      activeContextRef.current.tool === toolToRun

    try {
      if (toolToRun === 'intersection') {
        const parsed = parseLimit(intersectionLimitInput)
        const zoneMode = projectQuery.data?.zone_mode
        const payload = { include_disjoint: includeDisjoint, limit: parsed.limit ?? 100 }
        const res = zoneMode
          ? await workZoneApi.spatialAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
              zoneMode,
            )
          : await workZoneApi.spatialAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
            )
        if (!isStillCurrent()) return
        setIntersectionData(res)
        setFitAnalysisKey((k) => k + 1)
      } else if (toolToRun === 'proximity') {
        const parsedRadius = parseRadiusToMetres(proximityRadiusInput, proximityUnit)
        const parsedLim = parseLimit(proximityLimitInput)
        const zoneMode = projectQuery.data?.zone_mode
        const payload = {
          radius_m: parsedRadius.metres ?? 100,
          include_buffer: proximityIncludeBuffer,
          limit: parsedLim.limit ?? 100,
        }
        const res = zoneMode
          ? await workZoneApi.proximityAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
              zoneMode,
            )
          : await workZoneApi.proximityAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
            )
        if (!isStillCurrent()) return
        setProximityData(res)
        setFitAnalysisKey((k) => k + 1)
      } else if (toolToRun === 'distance') {
        const zoneMode = projectQuery.data?.zone_mode
        const payload = {
          radius_m: MAX_RADIUS_M,
          include_buffer: false,
          limit: 100,
          comparison_zone_id: distanceTargetZoneId || null,
        }
        const res = zoneMode
          ? await workZoneApi.proximityAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
              zoneMode,
            )
          : await workZoneApi.proximityAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
            )
        if (!isStillCurrent()) return
        setDistanceData(res)
        if (res.results.length === 1) {
          setHighlightedZoneId(res.results[0].zone_id)
        }
        setFitAnalysisKey((k) => k + 1)
      } else {
        const parsedRadius = parseRadiusToMetres(bufferRadiusInput, bufferUnit)
        const zoneMode = projectQuery.data?.zone_mode
        const payload = {
          radius_m: parsedRadius.metres ?? 100,
          include_buffer: true,
          limit: 100,
        }
        const res = zoneMode
          ? await workZoneApi.proximityAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
              zoneMode,
            )
          : await workZoneApi.proximityAnalysis(
              capturedProjectId,
              capturedZoneId,
              payload,
              controller.signal,
            )
        if (!isStillCurrent()) return
        setBufferData(res)
        setBufferVisible(true)
        setFitAnalysisKey((k) => k + 1)
      }
    } catch (err: unknown) {
      if (controller.signal.aborted || !isStillCurrent()) {
        return
      }
      const msg =
        err instanceof ApiError
          ? err.message
          : 'Unable to complete spatial analysis request.'
      setAnalysisError(msg)
    } finally {
      if (isStillCurrent()) {
        setIsAnalyzing(false)
      }
    }
  }

  // Build map overlay strictly for the active tool & matching selected zone
  const analysisOverlay = useMemo<SpatialAnalysisOverlayState | null>(() => {
    if (!effectiveSelectedZoneId) return null

    if (activeTool === 'intersection' && intersectionData && intersectionData.selected_zone.id === effectiveSelectedZoneId) {
      return {
        tool: 'intersection',
        selectedZoneId: effectiveSelectedZoneId,
        highlightedResultZoneId: highlightedZoneId,
        comparisonGeometries: intersectionData.results.map((r) => ({
          zoneId: r.zone_id,
          zoneName: r.zone_name,
          geometry: r.geometry,
          highlighted: highlightedZoneId === r.zone_id,
          kind: 'comparison',
        })),
        sharedPolygons: intersectionData.results
          .filter((r) => r.shared_polygon_geojson !== null)
          .map((r) => ({
            zoneId: r.zone_id,
            geometry: r.shared_polygon_geojson!,
            highlighted: highlightedZoneId === r.zone_id,
          })),
        sharedBoundaries: intersectionData.results
          .filter((r) => r.shared_boundary_geojson !== null)
          .map((r) => ({
            zoneId: r.zone_id,
            geometry: r.shared_boundary_geojson!,
            highlighted: highlightedZoneId === r.zone_id,
          })),
        touchPoints: intersectionData.results
          .filter((r) => r.touch_points_geojson !== null)
          .map((r) => ({
            zoneId: r.zone_id,
            geometry: r.touch_points_geojson!,
            highlighted: highlightedZoneId === r.zone_id,
          })),
        bufferGeometry: null,
        bufferVisible: false,
        shortestLines: [],
      }
    }

    if (activeTool === 'proximity' && proximityData && proximityData.selected_zone.id === effectiveSelectedZoneId) {
      return {
        tool: 'proximity',
        selectedZoneId: effectiveSelectedZoneId,
        highlightedResultZoneId: highlightedZoneId,
        comparisonGeometries: proximityData.results.map((r) => ({
          zoneId: r.zone_id,
          zoneName: r.zone_name,
          geometry: r.geometry,
          highlighted: highlightedZoneId === r.zone_id,
          kind: 'nearby',
        })),
        sharedPolygons: [],
        sharedBoundaries: [],
        touchPoints: [],
        bufferGeometry: proximityData.buffer?.geometry ?? null,
        bufferVisible: Boolean(proximityData.buffer),
        shortestLines: proximityData.results
          .filter((r) => r.shortest_line_geojson !== null && highlightedZoneId === r.zone_id)
          .map((r) => ({
            zoneId: r.zone_id,
            geometry: r.shortest_line_geojson!,
            highlighted: true,
          })),
      }
    }

    if (activeTool === 'distance' && distanceData && distanceData.selected_zone.id === effectiveSelectedZoneId) {
      return {
        tool: 'distance',
        selectedZoneId: effectiveSelectedZoneId,
        highlightedResultZoneId: highlightedZoneId,
        comparisonGeometries: distanceData.results.map((r) => ({
          zoneId: r.zone_id,
          zoneName: r.zone_name,
          geometry: r.geometry,
          highlighted: highlightedZoneId === r.zone_id,
          kind: 'nearby',
        })),
        sharedPolygons: [],
        sharedBoundaries: [],
        touchPoints: [],
        bufferGeometry: null,
        bufferVisible: false,
        shortestLines: distanceData.results
          .filter((r) => r.shortest_line_geojson !== null)
          .map((r) => ({
            zoneId: r.zone_id,
            geometry: r.shortest_line_geojson!,
            highlighted: highlightedZoneId === r.zone_id,
          })),
      }
    }

    if (activeTool === 'buffer' && bufferData && bufferData.selected_zone.id === effectiveSelectedZoneId) {
      return {
        tool: 'buffer',
        selectedZoneId: effectiveSelectedZoneId,
        highlightedResultZoneId: highlightedZoneId,
        comparisonGeometries: bufferData.results.map((r) => ({
          zoneId: r.zone_id,
          zoneName: r.zone_name,
          geometry: r.geometry,
          highlighted: highlightedZoneId === r.zone_id,
          kind: 'nearby',
        })),
        sharedPolygons: [],
        sharedBoundaries: [],
        touchPoints: [],
        bufferGeometry: bufferData.buffer?.geometry ?? null,
        bufferVisible,
        shortestLines: [],
      }
    }

    return null
  }, [
    activeTool,
    effectiveSelectedZoneId,
    highlightedZoneId,
    intersectionData,
    proximityData,
    distanceData,
    bufferData,
    bufferVisible,
  ])

  function handleSelectResultZone(zoneId: string) {
    setHighlightedZoneId((prev) => (prev === zoneId ? null : zoneId))
    setFitAnalysisKey((k) => k + 1)
  }

  const handleTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>, idx: number) => {
    let nextIdx: number | null = null
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
      nextIdx = (idx + 1) % ANALYSIS_TOOLS.length
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
      nextIdx = (idx - 1 + ANALYSIS_TOOLS.length) % ANALYSIS_TOOLS.length
    } else if (event.key === 'Home') {
      nextIdx = 0
    } else if (event.key === 'End') {
      nextIdx = ANALYSIS_TOOLS.length - 1
    }
    if (nextIdx !== null) {
      event.preventDefault()
      const nextTool = ANALYSIS_TOOLS[nextIdx]
      handleSwitchTool(nextTool.id)
      const el = document.getElementById(`${tabBaseId}-tab-${nextTool.id}`)
      el?.focus()
    }
  }

  if (!isValidProjectUuid) {
    return (
      <section aria-labelledby="sa-invalid-heading" className="atlas-page">
        <Card className="max-w-2xl border border-hazard-crimson-700 bg-hazard-crimson-100 p-6">
          <h1 id="sa-invalid-heading" className="text-[20px] font-semibold text-graphite-900">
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
      <section aria-label="Loading spatial analysis workspace" className="atlas-page">
        <div role="status">
          <span className="visually-hidden">Loading spatial analysis workspace...</span>
          <CardListSkeleton cards={2} />
        </div>
      </section>
    )
  }

  if (projectQuery.isError || zonesQuery.isError) {
    const err = projectQuery.error ?? zonesQuery.error
    const statusCode = err instanceof ApiError ? err.status : 0
    return (
      <section aria-labelledby="sa-error-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <p className="tabular-nums-mono text-[12px] font-semibold uppercase tracking-wide text-hazard-crimson-700">
            {statusCode === 403
              ? 'HTTP 403 · Forbidden'
              : statusCode === 404
                ? 'HTTP 404 · Not Found'
                : 'Unable to Load Spatial Analysis'}
          </p>
          <h1 id="sa-error-heading" className="mt-1 text-[20px] font-semibold text-graphite-900">
            {statusCode === 403
              ? 'Spatial Analysis Access Denied'
              : 'Spatial Analysis Workspace Unavailable'}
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
  const canReadWorkZones = project.my_permissions.includes('work_zone:read')
  if (!canReadWorkZones) {
    return (
      <section aria-labelledby="sa-forbidden-heading" className="atlas-page">
        <Alert
          role="alert"
          className="max-w-2xl rounded-record border border-hazard-crimson-700 bg-hazard-crimson-100 p-6"
        >
          <h1 id="sa-forbidden-heading" className="text-[20px] font-semibold text-graphite-900">
            Work-Zone Read Permission Required
          </h1>
          <p className="mt-2 text-[14px] text-graphite-700">
            Your project role does not permit viewing work-zone spatial analysis.
          </p>
          <Link to={`/projects/${project.id}`} className="ui-button ui-button--secondary mt-4">
            Back to project
          </Link>
        </Alert>
      </section>
    )
  }

  const projectsList = projectsQuery.data?.items ?? []
  const currentToolSpec = ANALYSIS_TOOLS.find((t) => t.id === activeTool) ?? ANALYSIS_TOOLS[0]
  const hasAnyActiveOverlayOrResult = Boolean(
    intersectionData || proximityData || distanceData || bufferData || highlightedZoneId,
  )

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-survey-50">
      <div className="border-b border-line-200 bg-drafting-0 px-4 py-2 sm:px-6">
        <ProjectSubNav project={project} activeSection="zones" compact />
      </div>

      <header className="workspace-heading flex flex-wrap items-center justify-between gap-3 !py-2.5 !px-4 sm:!px-6">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="!text-[22px] !leading-[28px] text-graphite-900 sm:!text-[24px] sm:!leading-[30px]">
              Spatial Analysis Workspace
            </h1>
            <Badge className="border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
              {currentToolSpec.label}
            </Badge>
          </div>
          <p className="mt-0.5 text-[12.5px] text-graphite-700">
            Selected zone:{' '}
            <strong className="text-graphite-900">
              {selectedZone ? selectedZone.properties.name : 'None'}
            </strong>
          </p>
        </div>

        <div className="flex min-w-0 max-w-full flex-wrap items-end gap-2">
          {projectsList.length > 0 && (
            <div className="min-w-[180px]">
              <label
                htmlFor="sa-project-select"
                className="block text-[11px] font-semibold uppercase tracking-wide text-graphite-700"
              >
                Project
              </label>
              <Select
                id="sa-project-select"
                value={project.id}
                onChange={(e) => handleSwitchProject(e.target.value)}
                className="mt-1 min-h-9 w-full text-[13px]"
              >
                {projectsList.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.status === 'ACTIVE' ? 'Active' : 'Archived'})
                  </option>
                ))}
              </Select>
            </div>
          )}

          <div className="min-w-[180px]">
            <label
              htmlFor="sa-zone-select"
              className="block text-[11px] font-semibold uppercase tracking-wide text-graphite-700"
            >
              Selected Work Zone
            </label>
            <Select
              id="sa-zone-select"
              value={effectiveSelectedZoneId ?? ''}
              disabled={zones.length === 0}
              onChange={(e) => handleSelectZone(e.target.value)}
              className="mt-1 min-h-9 w-full text-[13px]"
            >
              {zones.length === 0 ? (
                <option value="">No work zones available</option>
              ) : (
                zones.map((z) => (
                  <option key={z.id} value={z.id}>
                    {z.properties.name} ({zoneStatusVisual(z.properties.status).label})
                  </option>
                ))
              )}
            </Select>
          </div>

          <Button
            type="button"
            variant="secondary"
            disabled={zones.length === 0}
            onClick={() => setFitRequestKey((k) => k + 1)}
          >
            <Icon name="mapPin" size={14} />
            <span>Fit all zones</span>
          </Button>

          <Button
            type="button"
            variant="secondary"
            disabled={!hasAnyActiveOverlayOrResult}
            onClick={clearAllResultsAndOverlays}
          >
            <Icon name="x" size={14} />
            <span>Clear analysis</span>
          </Button>
        </div>
      </header>

      <div
        role="group"
        aria-label="Mobile spatial workspace view"
        className="flex border-b border-line-200 bg-drafting-0 px-4 py-2 lg:hidden"
      >
        <div className="inline-flex w-full overflow-hidden rounded-control border border-line-300">
          {(['tools', 'map', 'results'] as const).map((pane, idx) => (
            <button
              key={pane}
              type="button"
              aria-pressed={mobilePane === pane}
              onClick={() => setMobilePane(pane)}
              className={`min-h-[40px] flex-1 px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${
                idx > 0 ? 'border-l border-line-300' : ''
              } ${
                mobilePane === pane
                  ? 'bg-survey-blue-700 text-drafting-0'
                  : 'bg-drafting-0 text-graphite-700 hover:bg-survey-50'
              }`}
            >
              {pane === 'tools' ? 'Tools' : pane === 'map' ? 'Map' : 'Results'}
            </button>
          ))}
        </div>
      </div>

      <div className="spatial-workspace-layout">
        {/* Left Panel — Analysis Tools */}
        <aside
          aria-label="Spatial analysis tools"
          className={`spatial-tools-panel flex min-w-0 flex-col gap-4 bg-drafting-0 p-4 ${
            mobilePane === 'tools' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-graphite-500">
              Analysis Tools
            </p>
            <div
              role="tablist"
              aria-label="Spatial analysis operation"
              className="spatial-tool-tablist mt-2"
            >
              {ANALYSIS_TOOLS.map((tool, idx) => {
                const selected = tool.id === activeTool
                return (
                  <button
                    key={tool.id}
                    id={`${tabBaseId}-tab-${tool.id}`}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    tabIndex={selected ? 0 : -1}
                    onClick={() => handleSwitchTool(tool.id)}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    className="spatial-tool-tab"
                  >
                    {tool.shortLabel}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Tool 1: Intersection & Overlap */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-intersection`}
            hidden={activeTool !== 'intersection'}
            className="space-y-3"
          >
            {activeTool === 'intersection' && (
              <form
                noValidate
                onSubmit={(e) => {
                  e.preventDefault()
                  void executeTool('intersection')
                }}
                className="space-y-3"
              >
                <p className="text-[12.5px] leading-[18px] text-graphite-700">
                  {ANALYSIS_TOOLS[0].description}
                </p>

                <label className="map-check-row rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[13px]">
                  <input
                    type="checkbox"
                    className="ui-check"
                    checked={includeDisjoint}
                    onChange={(e) => setIncludeDisjoint(e.target.checked)}
                  />
                  <span className="text-graphite-900">Include disjoint zones</span>
                </label>

                <div>
                  <label
                    htmlFor="sa-intersection-limit"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Maximum results (1–500)
                  </label>
                  <Input
                    id="sa-intersection-limit"
                    type="number"
                    min={1}
                    max={500}
                    step={1}
                    value={intersectionLimitInput}
                    onChange={(e) => {
                      setIntersectionLimitInput(e.target.value)
                      if (intersectionLimitError) setIntersectionLimitError(null)
                    }}
                    onBlur={() => setIntersectionLimitError(parseLimit(intersectionLimitInput).error)}
                    aria-invalid={intersectionLimitError ? 'true' : 'false'}
                    aria-describedby={intersectionLimitError ? 'sa-ix-limit-err' : undefined}
                    className="mt-1 w-full tabular-nums-mono"
                  />
                  {intersectionLimitError && (
                    <p id="sa-ix-limit-err" className="mt-1 text-[12px] text-hazard-crimson-700">
                      {intersectionLimitError}
                    </p>
                  )}
                </div>

                <Button
                  type="submit"
                  variant="primary"
                  disabled={!effectiveSelectedZoneId || isAnalyzing}
                  className="w-full"
                >
                  {isAnalyzing ? 'Analysing...' : 'Run Intersection Analysis'}
                </Button>
              </form>
            )}
          </div>

          {/* Tool 2: Proximity Search */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-proximity`}
            hidden={activeTool !== 'proximity'}
            className="space-y-3"
          >
            {activeTool === 'proximity' && (
              <form
                noValidate
                onSubmit={(e) => {
                  e.preventDefault()
                  void executeTool('proximity')
                }}
                className="space-y-3"
              >
                <p className="text-[12.5px] leading-[18px] text-graphite-700">
                  {ANALYSIS_TOOLS[1].description}
                </p>

                <div className="grid grid-cols-[minmax(0,1fr)_90px] gap-2">
                  <div>
                    <label
                      htmlFor="sa-proximity-radius"
                      className="block text-[12px] font-semibold text-graphite-700"
                    >
                      Search radius
                    </label>
                    <Input
                      id="sa-proximity-radius"
                      type="number"
                      min={0.001}
                      step="any"
                      value={proximityRadiusInput}
                      onChange={(e) => {
                        setProximityRadiusInput(e.target.value)
                        if (proximityError) setProximityError(null)
                      }}
                      onBlur={() =>
                        setProximityError(
                          parseRadiusToMetres(proximityRadiusInput, proximityUnit).error,
                        )
                      }
                      aria-invalid={proximityError ? 'true' : 'false'}
                      aria-describedby="sa-prox-help"
                      className="mt-1 w-full tabular-nums-mono"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="sa-proximity-unit"
                      className="block text-[12px] font-semibold text-graphite-700"
                    >
                      Unit
                    </label>
                    <Select
                      id="sa-proximity-unit"
                      value={proximityUnit}
                      onChange={(e) => {
                        const nextUnit = e.target.value as DistanceUnit
                        setProximityUnit(nextUnit)
                        setProximityError(parseRadiusToMetres(proximityRadiusInput, nextUnit).error)
                      }}
                      className="mt-1 w-full"
                    >
                      <option value="m">Metres (m)</option>
                      <option value="km">Kilometres (km)</option>
                    </Select>
                  </div>
                </div>
                <p id="sa-prox-help" className="text-[11.5px] text-graphite-700">
                  Range: 1 m to 10,000 m (10 km). Default 100 m.
                </p>

                <label className="map-check-row rounded-control border border-line-200 bg-survey-50 px-2.5 py-2 text-[13px]">
                  <input
                    type="checkbox"
                    className="ui-check"
                    checked={proximityIncludeBuffer}
                    onChange={(e) => setProximityIncludeBuffer(e.target.checked)}
                  />
                  <span className="text-graphite-900">Show search buffer on map</span>
                </label>

                <div>
                  <label
                    htmlFor="sa-proximity-limit"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Maximum results (1–500)
                  </label>
                  <Input
                    id="sa-proximity-limit"
                    type="number"
                    min={1}
                    max={500}
                    step={1}
                    value={proximityLimitInput}
                    onChange={(e) => {
                      setProximityLimitInput(e.target.value)
                      if (proximityError) setProximityError(null)
                    }}
                    className="mt-1 w-full tabular-nums-mono"
                  />
                </div>

                {proximityError && (
                  <p role="alert" className="text-[12px] text-hazard-crimson-700">
                    {proximityError}
                  </p>
                )}

                <Button
                  type="submit"
                  variant="primary"
                  disabled={!effectiveSelectedZoneId || isAnalyzing}
                  className="w-full"
                >
                  {isAnalyzing ? 'Searching...' : 'Search Nearby Zones'}
                </Button>
              </form>
            )}
          </div>

          {/* Tool 3: Distance Measurement */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-distance`}
            hidden={activeTool !== 'distance'}
            className="space-y-3"
          >
            {activeTool === 'distance' && (
              <form
                noValidate
                onSubmit={(e) => {
                  e.preventDefault()
                  void executeTool('distance')
                }}
                className="space-y-3"
              >
                <p className="text-[12.5px] leading-[18px] text-graphite-700">
                  {ANALYSIS_TOOLS[2].description}
                </p>

                <div>
                  <label
                    htmlFor="sa-distance-target"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Comparison work zone
                  </label>
                  <Select
                    id="sa-distance-target"
                    value={distanceTargetZoneId}
                    onChange={(e) => setDistanceTargetZoneId(e.target.value)}
                    className="mt-1 w-full"
                  >
                    <option value="">All zones within 10 km (ranked)</option>
                    {otherZones.map((z) => (
                      <option key={z.id} value={z.id}>
                        {z.properties.name} ({z.properties.status})
                      </option>
                    ))}
                  </Select>
                </div>

                <div>
                  <label
                    htmlFor="sa-distance-display-unit"
                    className="block text-[12px] font-semibold text-graphite-700"
                  >
                    Display unit
                  </label>
                  <Select
                    id="sa-distance-display-unit"
                    value={distanceDisplayUnit}
                    onChange={(e) => setDistanceDisplayUnit(e.target.value as DistanceDisplayUnit)}
                    className="mt-1 w-full"
                  >
                    <option value="both">Both (m &amp; km)</option>
                    <option value="m">Metres (m)</option>
                    <option value="km">Kilometres (km)</option>
                  </Select>
                </div>

                <Button
                  type="submit"
                  variant="primary"
                  disabled={!effectiveSelectedZoneId || otherZones.length === 0 || isAnalyzing}
                  className="w-full"
                >
                  {isAnalyzing ? 'Measuring...' : 'Measure Distance'}
                </Button>
              </form>
            )}
          </div>

          {/* Tool 4: Buffer Generation */}
          <div
            role="tabpanel"
            aria-labelledby={`${tabBaseId}-tab-buffer`}
            hidden={activeTool !== 'buffer'}
            className="space-y-3"
          >
            {activeTool === 'buffer' && (
              <form
                noValidate
                onSubmit={(e) => {
                  e.preventDefault()
                  void executeTool('buffer')
                }}
                className="space-y-3"
              >
                <p className="text-[12.5px] leading-[18px] text-graphite-700">
                  {ANALYSIS_TOOLS[3].description}
                </p>

                <div className="grid grid-cols-[minmax(0,1fr)_90px] gap-2">
                  <div>
                    <label
                      htmlFor="sa-buffer-radius"
                      className="block text-[12px] font-semibold text-graphite-700"
                    >
                      Buffer distance
                    </label>
                    <Input
                      id="sa-buffer-radius"
                      type="number"
                      min={0.001}
                      step="any"
                      value={bufferRadiusInput}
                      onChange={(e) => {
                        setBufferRadiusInput(e.target.value)
                        if (bufferError) setBufferError(null)
                      }}
                      onBlur={() =>
                        setBufferError(parseRadiusToMetres(bufferRadiusInput, bufferUnit).error)
                      }
                      aria-invalid={bufferError ? 'true' : 'false'}
                      aria-describedby="sa-buf-help"
                      className="mt-1 w-full tabular-nums-mono"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="sa-buffer-unit"
                      className="block text-[12px] font-semibold text-graphite-700"
                    >
                      Unit
                    </label>
                    <Select
                      id="sa-buffer-unit"
                      value={bufferUnit}
                      onChange={(e) => {
                        const nextUnit = e.target.value as DistanceUnit
                        setBufferUnit(nextUnit)
                        setBufferError(parseRadiusToMetres(bufferRadiusInput, nextUnit).error)
                      }}
                      className="mt-1 w-full"
                    >
                      <option value="m">Metres (m)</option>
                      <option value="km">Kilometres (km)</option>
                    </Select>
                  </div>
                </div>
                <p id="sa-buf-help" className="text-[11.5px] text-graphite-700">
                  Temporary preview buffer (1 m to 10 km). Not saved to the project.
                </p>

                {bufferError && (
                  <p role="alert" className="text-[12px] text-hazard-crimson-700">
                    {bufferError}
                  </p>
                )}

                <Button
                  type="submit"
                  variant="primary"
                  disabled={!effectiveSelectedZoneId || isAnalyzing}
                  className="w-full"
                >
                  {isAnalyzing
                    ? 'Generating...'
                    : bufferData?.buffer
                      ? 'Regenerate Buffer'
                      : 'Generate Buffer'}
                </Button>

                {bufferData?.buffer && (
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      className="flex-1"
                      onClick={() => setBufferVisible((v) => !v)}
                    >
                      <Icon name={bufferVisible ? 'eyeOff' : 'eye'} size={14} />
                      <span>{bufferVisible ? 'Hide buffer' : 'Show buffer'}</span>
                    </Button>
                    <Button
                      type="button"
                      variant="danger-outline"
                      onClick={() => {
                        setBufferData(null)
                        setHighlightedZoneId(null)
                      }}
                    >
                      Clear buffer
                    </Button>
                  </div>
                )}
              </form>
            )}
          </div>
        </aside>

        {/* Center — Interactive GIS Map */}
        <div
          className={`spatial-map-column ${
            mobilePane === 'map' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          <Card className="flex min-h-[440px] min-w-0 flex-1 flex-col overflow-hidden border border-line-300 bg-drafting-0">
            <WorkZoneMap
              key={project.id}
              zones={zones}
              selectedZoneId={effectiveSelectedZoneId}
              onSelectZone={handleSelectZone}
              mode="view"
              pendingNewGeometry={null}
              editingZone={null}
              fitRequestKey={fitRequestKey}
              fitAnalysisKey={fitAnalysisKey}
              analysisOverlay={analysisOverlay}
              controlsPlacement="overlay"
              onDraftGeometryCaptured={NOOP_GEOMETRY_HANDLER as (g: GeoJsonZoneGeometry) => void}
              onEditedGeometryChange={NOOP_GEOMETRY_HANDLER as (g: GeoJsonZoneGeometry) => void}
            />
          </Card>
        </div>

        {/* Right Panel — Results & Details */}
        <div
          className={
            mobilePane === 'results'
              ? 'flex min-h-0 flex-col'
              : 'hidden lg:flex lg:min-h-0 lg:shrink-0'
          }
        >
          <SpatialAnalysisResultsPanel
          activeTool={activeTool}
          selectedZoneId={effectiveSelectedZoneId}
          selectedZoneName={selectedZone?.properties.name ?? null}
          isLoading={isAnalyzing}
          errorMessage={analysisError}
          onRetry={() => void executeTool(activeTool)}
          intersectionData={intersectionData}
          proximityData={proximityData}
          distanceData={distanceData}
          bufferData={bufferData}
          bufferVisible={bufferVisible}
          distanceUnit={distanceDisplayUnit}
          highlightedZoneId={highlightedZoneId}
          onSelectResultZone={handleSelectResultZone}
          onClearHighlight={() => setHighlightedZoneId(null)}
          onClearAnalysis={clearAllResultsAndOverlays}
          />
        </div>
      </div>
    </div>
  )
}
