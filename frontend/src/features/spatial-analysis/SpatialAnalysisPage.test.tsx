import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ToastProvider } from '../../components/ui/ToastProvider'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse } from '../../types/project'
import type {
  ProximityAnalysisResponse,
  SpatialAnalysisOverlayState,
  SpatialAnalysisResponse,
  WorkZoneFeature,
} from '../../types/workZone'
import { AuthProvider } from '../auth/AuthContext'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({
    zones,
    selectedZoneId,
    onSelectZone,
    analysisOverlay,
  }: {
    zones: WorkZoneFeature[]
    selectedZoneId: string | null
    onSelectZone: (id: string) => void
    analysisOverlay?: SpatialAnalysisOverlayState | null
  }) => (
    <div
      data-testid="mock-spatial-map"
      data-selected-zone={selectedZoneId ?? ''}
      data-overlay-tool={analysisOverlay?.tool ?? 'none'}
      data-highlighted-zone={analysisOverlay?.highlightedResultZoneId ?? ''}
      data-buffer-visible={analysisOverlay?.bufferVisible ? 'true' : 'false'}
      data-comparison-count={String(analysisOverlay?.comparisonGeometries.length ?? 0)}
      data-shared-poly-count={String(analysisOverlay?.sharedPolygons.length ?? 0)}
      data-shortest-line-count={String(analysisOverlay?.shortestLines.length ?? 0)}
    >
      {zones.map((z) => (
        <button key={z.id} type="button" onClick={() => onSelectZone(z.id)}>
          Map Zone {z.properties.name}
        </button>
      ))}
    </div>
  ),
}))

const PROJECT_A_ID = '22222222-2222-4222-8222-222222222222'
const PROJECT_B_ID = '33333333-3333-4333-8333-333333333333'
const ZONE_A_ID = '99999999-9999-4999-8999-999999999991'
const ZONE_B_ID = '99999999-9999-4999-8999-999999999992'

const USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'eng@infrapulse.example.com',
  display_name: 'Field GIS Operator',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const PROJECT_A: ProjectDetailResponse = {
  id: PROJECT_A_ID,
  name: 'Chennai Metro Phase II Corridor',
  description: 'Corridor utility coordination',
  status: 'ACTIVE',
  created_by: USER.id,
  my_role_code: 'FIELD_ENGINEER',
  my_contractor_id: '44444444-4444-4444-8444-444444444444',
  my_permissions: ['project:read', 'work_zone:read'],
  active_contractor_count: 2,
  active_member_count: null,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const PROJECT_B: ProjectDetailResponse = {
  ...PROJECT_A,
  id: PROJECT_B_ID,
  name: 'Adyar Stormwater Culvert',
}

const ZONE_A: WorkZoneFeature = {
  type: 'Feature',
  id: ZONE_A_ID,
  geometry: {
    type: 'MultiPolygon',
    coordinates: [[[[80.27, 13.08], [80.272, 13.08], [80.272, 13.082], [80.27, 13.082], [80.27, 13.08]]]],
  },
  properties: {
    id: ZONE_A_ID,
    project_id: PROJECT_A_ID,
    name: 'Zone Alpha — Anna Salai',
    status: 'ACTIVE',
    suspension_reason: null,
    created_by: USER.id,
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-03T10:00:00Z',
  },
}

const ZONE_B: WorkZoneFeature = {
  type: 'Feature',
  id: ZONE_B_ID,
  geometry: {
    type: 'MultiPolygon',
    coordinates: [[[[80.271, 13.08], [80.273, 13.08], [80.273, 13.082], [80.271, 13.082], [80.271, 13.08]]]],
  },
  properties: {
    id: ZONE_B_ID,
    project_id: PROJECT_A_ID,
    name: 'Zone Beta — Mount Road',
    status: 'ACTIVE',
    suspension_reason: null,
    created_by: USER.id,
    created_at: '2026-12-03T10:00:00Z',
    updated_at: '2026-12-03T10:00:00Z',
  },
}

const INTERSECTION_RESPONSE: SpatialAnalysisResponse = {
  selected_zone: {
    id: ZONE_A_ID,
    name: ZONE_A.properties.name,
    status: 'ACTIVE',
    area_m2: 48000,
    area_ha: 4.8,
    geometry: ZONE_A.geometry,
  },
  total_compared: 1,
  returned_count: 1,
  relationship_counts: {
    EQUALS: 0,
    CONTAINS: 0,
    WITHIN: 0,
    PARTIAL_OVERLAP: 1,
    TOUCHES: 0,
    DISJOINT: 0,
  },
  warnings: [],
  advisory_note: 'GIS spatial analysis is advisory only.',
  results: [
    {
      zone_id: ZONE_B_ID,
      zone_name: ZONE_B.properties.name,
      zone_status: 'ACTIVE',
      relationship: 'PARTIAL_OVERLAP',
      area_m2: 48000,
      area_ha: 4.8,
      shared_area_m2: 24000,
      shared_area_ha: 2.4,
      overlap_pct_selected: 50,
      overlap_pct_comparison: 50,
      geometry: ZONE_B.geometry,
      intersection_geojson: {
        type: 'MultiPolygon',
        coordinates: [[[[80.271, 13.08], [80.272, 13.08], [80.272, 13.082], [80.271, 13.082], [80.271, 13.08]]]],
      },
      shared_polygon_geojson: {
        type: 'MultiPolygon',
        coordinates: [[[[80.271, 13.08], [80.272, 13.08], [80.272, 13.082], [80.271, 13.082], [80.271, 13.08]]]],
      },
      shared_boundary_geojson: null,
      touch_points_geojson: null,
    },
  ],
}

const PROXIMITY_RESPONSE: ProximityAnalysisResponse = {
  selected_zone: {
    id: ZONE_B_ID,
    name: ZONE_B.properties.name,
    status: 'ACTIVE',
    area_m2: 48000,
    area_ha: 4.8,
    geometry: ZONE_B.geometry,
  },
  radius_m: 250,
  radius_km: 0.25,
  total_matching: 1,
  returned_count: 1,
  buffer: {
    radius_m: 250,
    radius_km: 0.25,
    area_m2: 195000,
    area_ha: 19.5,
    geometry: ZONE_B.geometry,
    persisted: false,
  },
  warnings: [],
  advisory_note: 'GIS spatial analysis is advisory only.',
  results: [
    {
      zone_id: ZONE_A_ID,
      zone_name: ZONE_A.properties.name,
      zone_status: 'ACTIVE',
      relationship: 'WITHIN_DISTANCE',
      distance_m: 84.5,
      distance_km: 0.0845,
      geometry: ZONE_A.geometry,
      shortest_line_geojson: {
        type: 'LineString',
        coordinates: [[80.271, 13.081], [80.2705, 13.081]],
      },
    },
  ],
}

async function signInAtSpatialWorkspace(
  user: ReturnType<typeof userEvent.setup>,
  initialEntry: string,
) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'in-memory-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: USER,
  })
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[initialEntry]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  )
  await user.type(await screen.findByLabelText(/email address/i), USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
}

function mockBaseApis() {
  vi.spyOn(projectApi, 'list').mockResolvedValue({
    items: [PROJECT_A, PROJECT_B],
    total: 2,
    limit: 50,
    offset: 0,
  })
  vi.spyOn(projectApi, 'get').mockImplementation(async (id) =>
    id === PROJECT_B_ID ? PROJECT_B : PROJECT_A,
  )
  vi.spyOn(workZoneApi, 'list').mockImplementation(async (id) =>
    id === PROJECT_B_ID
      ? { type: 'FeatureCollection', features: [] }
      : { type: 'FeatureCollection', features: [ZONE_A, ZONE_B] },
  )
}

describe('GIS-05 Unified Spatial Analysis Workspace', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('preserves project and zone context, runs GIS-03 intersection, highlights results, and switches zones', async () => {
    mockBaseApis()
    const saSpy = vi
      .spyOn(workZoneApi, 'spatialAnalysis')
      .mockResolvedValue(INTERSECTION_RESPONSE)

    const user = userEvent.setup()
    await signInAtSpatialWorkspace(
      user,
      `/projects/${PROJECT_A_ID}/spatial-analysis?zoneId=${ZONE_A_ID}`,
    )

    expect(
      await screen.findByRole('heading', { name: 'Spatial Analysis Workspace' }),
    ).toBeInTheDocument()
    const map = screen.getByTestId('mock-spatial-map')
    expect(map).toHaveAttribute('data-selected-zone', ZONE_A_ID)

    await user.click(screen.getByRole('button', { name: 'Run Intersection Analysis' }))
    await waitFor(() => expect(saSpy).toHaveBeenCalledTimes(1))
    expect(saSpy).toHaveBeenCalledWith(
      PROJECT_A_ID,
      ZONE_A_ID,
      { include_disjoint: false, limit: 100 },
      expect.any(AbortSignal),
    )

    expect(await screen.findByText('PARTIAL OVERLAP')).toBeInTheDocument()
    expect(screen.getByText(/24,000 m²/i)).toBeInTheDocument()
    expect(map).toHaveAttribute('data-overlay-tool', 'intersection')
    expect(map).toHaveAttribute('data-shared-poly-count', '1')

    // Click result item -> highlights on map
    const resultsList = screen.getByRole('list', { name: 'Intersection and overlap results' })
    await user.click(within(resultsList).getByRole('button', { name: /Zone Beta — Mount Road/i }))
    expect(map).toHaveAttribute('data-highlighted-zone', ZONE_B_ID)

    // Clear highlight
    await user.click(screen.getByRole('button', { name: 'Clear highlight' }))
    expect(map).toHaveAttribute('data-highlighted-zone', '')

    // Switch selected zone via map click -> clears old overlay cleanly
    await user.click(screen.getByRole('button', { name: /Map Zone Zone Beta — Mount Road/i }))
    expect(map).toHaveAttribute('data-selected-zone', ZONE_B_ID)
    expect(map).toHaveAttribute('data-overlay-tool', 'none')
  })

  it('switches cleanly across all 4 tools, validates units, toggles/clears buffer, and discards stale async responses', async () => {
    mockBaseApis()

    // Deferred intersection response that resolves AFTER user switches to Proximity
    let resolveLateIntersection!: (val: SpatialAnalysisResponse) => void
    const lateIntersection = new Promise<SpatialAnalysisResponse>((resolve) => {
      resolveLateIntersection = resolve
    })
    vi.spyOn(workZoneApi, 'spatialAnalysis').mockReturnValueOnce(lateIntersection)

    const proxSpy = vi
      .spyOn(workZoneApi, 'proximityAnalysis')
      .mockResolvedValue(PROXIMITY_RESPONSE)

    const user = userEvent.setup()
    await signInAtSpatialWorkspace(
      user,
      `/projects/${PROJECT_A_ID}/spatial-analysis?zoneId=${ZONE_B_ID}`,
    )
    await screen.findByRole('heading', { name: 'Spatial Analysis Workspace' })

    // Trigger intersection, then immediately switch to Proximity before it resolves
    await user.click(screen.getByRole('button', { name: 'Run Intersection Analysis' }))
    await user.click(screen.getByRole('tab', { name: 'Proximity' }))

    // Late response resolves while Proximity is active -> must be ignored
    resolveLateIntersection(INTERSECTION_RESPONSE)
    await waitFor(() => {
      expect(screen.queryByText('PARTIAL OVERLAP')).not.toBeInTheDocument()
    })

    // Validation on Proximity radius (> 10 km)
    const radiusInput = screen.getByLabelText('Search radius')
    await user.clear(radiusInput)
    await user.type(radiusInput, '15000')
    await user.click(screen.getByRole('button', { name: 'Search Nearby Zones' }))
    expect(screen.getByRole('alert')).toHaveTextContent(/must not exceed 10,000 m/i)
    expect(proxSpy).not.toHaveBeenCalled()

    // Valid km search (0.25 km = 250 m)
    await user.clear(radiusInput)
    await user.type(radiusInput, '0.25')
    await user.selectOptions(screen.getByLabelText('Unit'), 'km')
    await user.click(screen.getByRole('button', { name: 'Search Nearby Zones' }))
    await waitFor(() => expect(proxSpy).toHaveBeenCalledTimes(1))
    expect(proxSpy).toHaveBeenCalledWith(
      PROJECT_A_ID,
      ZONE_B_ID,
      { radius_m: 250, include_buffer: true, limit: 100 },
      expect.any(AbortSignal),
    )
    expect(await screen.findByText('WITHIN DISTANCE')).toBeInTheDocument()
    expect(screen.getAllByText(/84\.5 m/i).length).toBeGreaterThanOrEqual(1)

    // Switch to Distance tool
    await user.click(screen.getByRole('tab', { name: 'Distance' }))
    await user.selectOptions(screen.getByLabelText('Comparison work zone'), ZONE_A_ID)
    await user.click(screen.getByRole('button', { name: 'Measure Distance' }))
    await waitFor(() => expect(proxSpy).toHaveBeenCalledTimes(2))
    expect(proxSpy).toHaveBeenLastCalledWith(
      PROJECT_A_ID,
      ZONE_B_ID,
      { radius_m: 10000, include_buffer: false, limit: 100, comparison_zone_id: ZONE_A_ID },
      expect.any(AbortSignal),
    )
    expect(screen.getByTestId('mock-spatial-map')).toHaveAttribute('data-shortest-line-count', '1')

    // Switch to Buffer tool -> generate, hide, show, clear
    await user.click(screen.getByRole('tab', { name: 'Buffer' }))
    await user.click(screen.getByRole('button', { name: 'Generate Buffer' }))
    await waitFor(() => expect(proxSpy).toHaveBeenCalledTimes(3))
    expect(await screen.findByText('Temporary (not persisted)')).toBeInTheDocument()
    expect(screen.getByTestId('mock-spatial-map')).toHaveAttribute('data-buffer-visible', 'true')

    await user.click(screen.getByRole('button', { name: 'Hide buffer' }))
    expect(screen.getByTestId('mock-spatial-map')).toHaveAttribute('data-buffer-visible', 'false')

    await user.click(screen.getByRole('button', { name: 'Clear buffer' }))
    expect(screen.getByTestId('mock-spatial-map')).toHaveAttribute('data-overlay-tool', 'none')
  })

  it('handles API errors with Retry and recovers cleanly', async () => {
    mockBaseApis()
    const saSpy = vi
      .spyOn(workZoneApi, 'spatialAnalysis')
      .mockRejectedValueOnce(new ApiError(500, 'SERVER_ERROR', 'PostGIS worker busy'))
      .mockResolvedValueOnce({
        ...INTERSECTION_RESPONSE,
        total_compared: 0,
        returned_count: 0,
        results: [],
      })

    const user = userEvent.setup()
    await signInAtSpatialWorkspace(user, `/projects/${PROJECT_A_ID}/spatial-analysis`)
    await screen.findByRole('heading', { name: 'Spatial Analysis Workspace' })

    await user.click(screen.getByRole('button', { name: 'Run Intersection Analysis' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('PostGIS worker busy')

    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(saSpy).toHaveBeenCalledTimes(2))
    expect(
      await screen.findByText(/No intersecting or overlapping work zones found/i),
    ).toBeInTheDocument()
  })

  it('switches projects cleanly and resets active overlays and selected zone', async () => {
    mockBaseApis()
    vi.spyOn(workZoneApi, 'spatialAnalysis').mockResolvedValue(INTERSECTION_RESPONSE)

    const user = userEvent.setup()
    await signInAtSpatialWorkspace(
      user,
      `/projects/${PROJECT_A_ID}/spatial-analysis?zoneId=${ZONE_A_ID}`,
    )
    await screen.findByRole('heading', { name: 'Spatial Analysis Workspace' })

    await user.click(screen.getByRole('button', { name: 'Run Intersection Analysis' }))
    expect(await screen.findByText('PARTIAL OVERLAP')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Project'), PROJECT_B_ID)
    await waitFor(() => {
      expect(
        screen.getByLabelText('Project workspace navigation'),
      ).toHaveTextContent(PROJECT_B.name)
    })
    expect(screen.queryByText('PARTIAL OVERLAP')).not.toBeInTheDocument()
    expect(screen.getByTestId('mock-spatial-map')).toHaveAttribute('data-overlay-tool', 'none')
  })
})
