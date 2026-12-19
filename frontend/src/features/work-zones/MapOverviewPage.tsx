import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import { Icon } from '../../components/ui/Icon'
import { Alert, Badge, Button, Card, Select } from '../../components/ui/Primitives'
import {
  DEFAULT_CHENNAI_LAT,
  DEFAULT_CHENNAI_LNG,
  DEFAULT_MAP_LOCATION_LABEL,
} from '../../config/mapConfig'
import { APP_TIMEZONE, APP_TIMEZONE_LABEL } from '../../config/timezoneConfig'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
import { formatZoneModeLabel, roleLabelOrSystem } from '../coordination/statusHelpers'
import { formatAppDateTime } from '../../utils/dateTime'

const NOOP_GEOMETRY_HANDLER = () => {
  // Read-only overview map; polygon creation/editing happens in /projects/:projectId/work-zones.
}

export function MapOverviewPage() {
  const [selectedProjectId, setSelectedProjectId] = useState<string>('')
  const [selectedZoneId, setSelectedZoneId] = useState<string | null>(null)
  const [fitRequestKey, setFitRequestKey] = useState(0)

  const projectsQuery = useQuery({
    queryKey: ['projects', 'map-overview'],
    queryFn: () => projectApi.list({ limit: 50, offset: 0 }),
  })

  const projects = projectsQuery.data?.items ?? []
  const activeProjectId =
    selectedProjectId && projects.some((p) => p.id === selectedProjectId)
      ? selectedProjectId
      : (projects.find((p) => p.status === 'ACTIVE')?.id ?? projects[0]?.id ?? '')
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? null

  const zonesQuery = useQuery({
    queryKey: ['work-zones', activeProjectId, 'overview'],
    queryFn: () => workZoneApi.list(activeProjectId),
    enabled: Boolean(activeProjectId),
  })

  const zones = zonesQuery.data?.features ?? []
  const selectedZone = zones.find((z) => z.id === selectedZoneId) ?? null

  return (
    <section
      aria-label="Geospatial map canvas"
      className="flex min-h-[540px] min-w-0 flex-1 flex-col bg-survey-50"
    >
      <header className="workspace-heading flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-graphite-900">Work-Zone Coordination Canvas</h1>
          <p className="mt-1 text-[13px] leading-[20px] text-graphite-700">
            {DEFAULT_MAP_LOCATION_LABEL} · {APP_TIMEZONE} ({APP_TIMEZONE_LABEL})
          </p>
        </div>

        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          {activeProject && (
            <Badge className="border border-survey-blue-700 bg-survey-blue-100 text-survey-blue-700">
              {formatZoneModeLabel(activeProject.zone_mode)} mode
            </Badge>
          )}
          {projects.length > 0 && (
            <div className="flex min-w-0 max-w-full items-center gap-2">
              <label
                htmlFor="map-overview-project-select"
                className="text-[12px] font-semibold text-graphite-700"
              >
                Project
              </label>
              <Select
                id="map-overview-project-select"
                value={activeProjectId}
                onChange={(e) => {
                  setSelectedProjectId(e.target.value)
                  setSelectedZoneId(null)
                }}
                className="min-w-[200px] max-w-full flex-1 text-[13px]"
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name} ({project.status})
                  </option>
                ))}
              </Select>
            </div>
          )}

          <Button
            type="button"
            disabled={zones.length === 0}
            onClick={() => setFitRequestKey((k) => k + 1)}
            variant="secondary"
          >
            <Icon name="mapPin" size={14} />
            <span>Fit all zones</span>
          </Button>

          {activeProject ? (
            <>
              <Link
                to={`/projects/${activeProject.id}/work-zones`}
                className="ui-button ui-button--primary"
              >
                <Icon name="map" size={14} />
                <span>
                  {activeProject.my_role_code === 'PROJECT_ADMINISTRATOR'
                    ? 'Manage Work Zones'
                    : 'View Work Zones'}
                </span>
              </Link>
              <Link
                to={
                  selectedZoneId
                    ? `/projects/${activeProject.id}/spatial-analysis?zoneId=${encodeURIComponent(selectedZoneId)}`
                    : `/projects/${activeProject.id}/spatial-analysis`
                }
                className="ui-button ui-button--secondary"
              >
                <Icon name="search" size={14} />
                <span>Spatial Analysis</span>
              </Link>
              <Link
                to={`/projects/${activeProject.id}/coordination`}
                className="ui-button ui-button--secondary"
              >
                <Icon name="sliders" size={14} />
                <span>Coordination</span>
              </Link>
            </>
          ) : (
            <Link to="/projects" className="ui-button ui-button--primary">
              <Icon name="projects" size={14} />
              <span>Open Projects</span>
            </Link>
          )}
        </div>
      </header>

      {(projectsQuery.isError || zonesQuery.isError) && (
        <Alert
          role="alert"
          className="mx-4 mt-4 flex flex-wrap items-center justify-between gap-3 border border-hazard-crimson-700 bg-hazard-crimson-100 px-3.5 py-2.5 text-[13px] text-hazard-crimson-700"
        >
          <span>Unable to load project work zones right now. Map navigation remains available below.</span>
          <Button
            type="button"
            variant="danger-outline"
            size="compact"
            onClick={() => {
              if (projectsQuery.isError) void projectsQuery.refetch()
              if (zonesQuery.isError) void zonesQuery.refetch()
            }}
          >
            Retry
          </Button>
        </Alert>
      )}

      {selectedZone && (
        <div className="mx-4 mt-4 flex flex-wrap items-center justify-between gap-2 rounded-control border border-line-300 bg-drafting-0 px-3.5 py-2.5 text-[13px]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-graphite-900">{selectedZone.properties.name}</span>
            <Badge className="border border-line-300 bg-survey-50 tabular-nums-mono text-graphite-700">
              {selectedZone.properties.status}
            </Badge>
            <span className="tabular-nums-mono text-[12px] text-graphite-700">
              Updated {formatAppDateTime(selectedZone.properties.updated_at)}
            </span>
          </div>
          {activeProject && (
            <div className="flex flex-wrap items-center gap-3">
              <Link
                to={`/projects/${activeProject.id}/spatial-analysis?zoneId=${encodeURIComponent(selectedZone.id)}`}
                className="text-[12px] font-semibold text-survey-blue-700 hover:underline"
              >
                Analyse in Spatial Workspace →
              </Link>
              <Link
                to={`/projects/${activeProject.id}/work-zones`}
                className="text-[12px] font-semibold text-survey-blue-700 hover:underline"
              >
                Inspect in Work Zones →
              </Link>
            </div>
          )}
        </div>
      )}

      <div className="relative flex min-h-[460px] min-w-0 flex-1 flex-col p-4">
        <Card className="flex min-h-[440px] min-w-0 flex-1 flex-col overflow-hidden border border-line-300 bg-drafting-0">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-200 bg-survey-50 px-4 py-2.5 text-[12px]">
            <span className="font-semibold text-graphite-900">
              {activeProject
                ? `${activeProject.name} · ${zones.length} work zone${zones.length === 1 ? '' : 's'}`
                : 'No authorised active project selected'}
            </span>
            <div className="flex flex-wrap items-center gap-3 text-[12px] text-graphite-700">
              <span>{activeProject ? roleLabelOrSystem(activeProject.my_role_code) : ''}</span>
              <details className="relative">
                <summary className="cursor-pointer font-medium text-graphite-600 hover:text-graphite-900">
                  Coordinate details
                </summary>
                <span className="mt-1 block tabular-nums-mono text-[11px] text-graphite-600">
                  Center {DEFAULT_CHENNAI_LAT}, {DEFAULT_CHENNAI_LNG} · World Geodetic System (WGS84 / SRID 4326)
                </span>
              </details>
            </div>
          </div>
          <WorkZoneMap
            key={activeProjectId}
            zones={zones}
            selectedZoneId={selectedZoneId}
            onSelectZone={setSelectedZoneId}
            mode="view"
            pendingNewGeometry={null}
            editingZone={null}
            fitRequestKey={fitRequestKey}
            onDraftGeometryCaptured={NOOP_GEOMETRY_HANDLER}
            onEditedGeometryChange={NOOP_GEOMETRY_HANDLER}
          />
        </Card>
      </div>
    </section>
  )
}
