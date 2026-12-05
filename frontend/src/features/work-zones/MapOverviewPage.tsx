import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { WorkZoneMap } from '../../components/maps/WorkZoneMap'
import {
  DEFAULT_CHENNAI_LAT,
  DEFAULT_CHENNAI_LNG,
  DEFAULT_MAP_LOCATION_LABEL,
} from '../../config/mapConfig'
import { APP_TIMEZONE, APP_TIMEZONE_LABEL } from '../../config/timezoneConfig'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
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
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line-300 bg-paper-100 px-4 py-3">
        <div className="min-w-0">
          <h1 className="text-[20px] leading-[28px] font-semibold text-graphite-900">
            Work-Zone Coordination Canvas
          </h1>
          <p className="mt-0.5 text-[12px] text-graphite-700 tabular-nums-mono">
            {DEFAULT_MAP_LOCATION_LABEL} · Default Center {DEFAULT_CHENNAI_LAT},{' '}
            {DEFAULT_CHENNAI_LNG} · {APP_TIMEZONE} ({APP_TIMEZONE_LABEL}) · SRID 4326
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {projects.length > 0 && (
            <div className="flex items-center gap-2">
              <label
                htmlFor="map-overview-project-select"
                className="text-[12px] font-semibold text-graphite-700"
              >
                Project
              </label>
              <select
                id="map-overview-project-select"
                value={activeProjectId}
                onChange={(e) => {
                  setSelectedProjectId(e.target.value)
                  setSelectedZoneId(null)
                }}
                className="min-h-11 rounded-[4px] border border-line-300 bg-drafting-0 px-2.5 text-[13px] text-graphite-900 lg:min-h-8"
              >
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name} ({project.status})
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            disabled={zones.length === 0}
            onClick={() => setFitRequestKey((k) => k + 1)}
            className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 disabled:opacity-50 lg:min-h-8"
          >
            Fit all zones
          </button>

          {activeProject ? (
            <>
              <Link
                to={`/projects/${activeProject.id}/work-zones`}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-3 text-[12px] font-semibold text-drafting-0 hover:opacity-95 lg:min-h-8"
              >
                Manage Work Zones
              </Link>
              <Link
                to={`/projects/${activeProject.id}/coordination`}
                className="inline-flex min-h-11 items-center rounded-[4px] border border-line-300 bg-drafting-0 px-3 text-[12px] font-semibold text-graphite-900 hover:bg-survey-50 lg:min-h-8"
              >
                Coordination
              </Link>
            </>
          ) : (
            <Link
              to="/projects"
              className="inline-flex min-h-11 items-center rounded-[4px] border border-survey-blue-700 bg-survey-blue-700 px-3 text-[12px] font-semibold text-drafting-0 hover:opacity-95 lg:min-h-8"
            >
              Open Projects
            </Link>
          )}
        </div>
      </header>

      {(projectsQuery.isError || zonesQuery.isError) && (
        <div
          role="alert"
          className="mx-4 mt-3 rounded-[4px] border border-hazard-crimson-700 bg-hazard-crimson-100 px-3 py-2 text-[12px] text-hazard-crimson-700"
        >
          Unable to load project work zones right now. The Chennai base map remains interactive below.
        </div>
      )}

      {selectedZone && (
        <div className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[4px] border border-line-300 bg-drafting-0 px-3 py-2 text-[12px]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-graphite-900">{selectedZone.properties.name}</span>
            <span className="rounded-[2px] border border-line-300 bg-survey-50 px-1.5 py-0.5 tabular-nums-mono text-[11px] font-semibold text-graphite-700">
              {selectedZone.properties.status}
            </span>
            <span className="tabular-nums-mono text-[11px] text-graphite-700">
              Updated {formatAppDateTime(selectedZone.properties.updated_at)}
            </span>
          </div>
          {activeProject && (
            <Link
              to={`/projects/${activeProject.id}/work-zones`}
              className="text-[12px] font-semibold text-survey-blue-700 hover:underline"
            >
              Inspect in Work Zones →
            </Link>
          )}
        </div>
      )}

      <div className="relative flex min-h-[460px] min-w-0 flex-1 flex-col p-4">
        <div className="flex min-h-[440px] min-w-0 flex-1 flex-col overflow-hidden rounded-[6px] border border-line-300 bg-drafting-0">
          <WorkZoneMap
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
        </div>
      </div>
    </section>
  )
}
