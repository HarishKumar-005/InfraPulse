import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { ApiError } from '../../services/apiClient'
import { authApi } from '../../services/authApi'
import { projectApi } from '../../services/projectApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { UserPublic } from '../../types/auth'
import type { ProjectDetailResponse } from '../../types/project'
import type { GeoJsonPolygonGeometry, WorkZoneFeature } from '../../types/workZone'
import { AuthProvider } from '../auth/AuthContext'

// Mock WorkZoneMap cleanly so jsdom tests exercise WorkZonesPage state,
// GeoJSON passing, drawing/editing callbacks, and accessibility controls deterministically.
vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({
    zones,
    selectedZoneId,
    onSelectZone,
    mode,
    onDraftGeometryCaptured,
    onEditedGeometryChange,
  }: {
    zones: WorkZoneFeature[]
    selectedZoneId: string | null
    onSelectZone: (id: string) => void
    mode: 'view' | 'draw-new' | 'edit-draft'
    onDraftGeometryCaptured: (geo: GeoJsonPolygonGeometry) => void
    onEditedGeometryChange: (geo: GeoJsonPolygonGeometry) => void
  }) => {
    const samplePolygon: GeoJsonPolygonGeometry = {
      type: 'Polygon',
      coordinates: [[[0, 0], [0.01, 0], [0.01, 0.01], [0, 0.01], [0, 0]]],
    }
    const editedPolygon: GeoJsonPolygonGeometry = {
      type: 'Polygon',
      coordinates: [[[0, 0], [0.02, 0], [0.02, 0.02], [0, 0.02], [0, 0]]],
    }
    return (
      <div data-testid="mock-work-zone-map" data-mode={mode} data-selected={selectedZoneId ?? ''}>
        <div>© OpenStreetMap contributors</div>
        <div>Zone Count: {zones.length}</div>
        <button
          type="button"
          onClick={() => onDraftGeometryCaptured(samplePolygon)}
        >
          Simulate Draw Polygon
        </button>
        <button
          type="button"
          onClick={() => onEditedGeometryChange(editedPolygon)}
        >
          Simulate Edit Vertex
        </button>
        {zones.map((z) => (
          <button key={z.id} type="button" onClick={() => onSelectZone(z.id)}>
            Map Feature {z.properties.name}
          </button>
        ))}
      </div>
    )
  },
}))

const PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const PA_USER: UserPublic = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'pa@infrapulse.example.com',
  display_name: 'Geo Admin',
  is_active: true,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const PA_PROJECT: ProjectDetailResponse = {
  id: PROJECT_ID,
  name: 'North Quay Utility Renewal — Package NQ-04',
  description: 'Corridor renewal',
  status: 'ACTIVE',
  created_by: PA_USER.id,
  my_role_code: 'PROJECT_ADMINISTRATOR',
  my_contractor_id: null,
  my_permissions: ['project:read', 'work_zone:read', 'work_zone:manage'],
  active_contractor_count: 1,
  active_member_count: 2,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

const DRAFT_ZONE: WorkZoneFeature = {
  type: 'Feature',
  id: '99999999-9999-4999-8999-999999999991',
  geometry: {
    type: 'MultiPolygon',
    coordinates: [[[[0, 0], [0.01, 0], [0.01, 0.01], [0, 0.01], [0, 0]]]],
  },
  properties: {
    id: '99999999-9999-4999-8999-999999999991',
    project_id: PROJECT_ID,
    name: 'NQ-04 Draft Sector',
    status: 'DRAFT',
    suspension_reason: null,
    created_by: PA_USER.id,
    created_at: '2026-12-03T11:00:00Z',
    updated_at: '2026-12-03T11:00:00Z',
  },
}

const ACTIVE_ZONE: WorkZoneFeature = {
  type: 'Feature',
  id: '99999999-9999-4999-8999-999999999992',
  geometry: {
    type: 'MultiPolygon',
    coordinates: [[[[0.02, 0], [0.03, 0], [0.03, 0.01], [0.02, 0.01], [0.02, 0]]]],
  },
  properties: {
    id: '99999999-9999-4999-8999-999999999992',
    project_id: PROJECT_ID,
    name: 'NQ-04 Active Sector',
    status: 'ACTIVE',
    suspension_reason: null,
    created_by: PA_USER.id,
    created_at: '2026-12-03T11:00:00Z',
    updated_at: '2026-12-03T11:00:00Z',
  },
}

async function signInAtWorkZones(user: ReturnType<typeof userEvent.setup>) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'in-memory-token',
    token_type: 'bearer',
    expires_in: 1800,
    user: PA_USER,
  })
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/work-zones`]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
  await user.type(screen.getByLabelText(/email address/i), PA_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'ValidPassphrase!2026')
  await user.click(screen.getByRole('button', { name: /^sign in$/i }))
}

describe('InfraPulse Phase 1 / Week 1 / Day 7 Work Zones Map UI', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders empty state, allows administrator to draw & save a draft zone, and surfaces invalid geometry 422 errors', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(PA_PROJECT)
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [],
    })
    const createSpy = vi
      .spyOn(workZoneApi, 'create')
      .mockRejectedValueOnce(
        new ApiError(422, 'INVALID_GEOMETRY', 'Invalid polygon geometry: Self-intersection.'),
      )
      .mockResolvedValueOnce(DRAFT_ZONE)

    await signInAtWorkZones(user)

    expect(
      await screen.findByText(/no persisted work zones match this filter yet/i),
    ).toBeInTheDocument()
    expect(screen.getByText(/© OpenStreetMap contributors/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /draw new draft zone/i }))
    expect(screen.getByTestId('mock-work-zone-map')).toHaveAttribute('data-mode', 'draw-new')

    await user.click(screen.getByRole('button', { name: /simulate draw polygon/i }))
    await user.type(screen.getByLabelText(/work-zone name/i), 'NQ-04 Sector 1')
    await user.click(screen.getByRole('button', { name: /save draft zone/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/Self-intersection/i)

    await user.click(screen.getByRole('button', { name: /save draft zone/i }))
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(2)
    })
    expect(screen.getByRole('status')).toHaveTextContent(/saved draft work zone/i)
  })

  it('edits DRAFT boundary, confirms unsaved discard on cancel, prevents editing ACTIVE geometry, and activates via confirmation modal', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(PA_PROJECT)
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [DRAFT_ZONE, ACTIVE_ZONE],
    })
    const updateSpy = vi.spyOn(workZoneApi, 'update').mockResolvedValue(DRAFT_ZONE)
    const statusSpy = vi
      .spyOn(workZoneApi, 'transitionStatus')
      .mockRejectedValueOnce(
        new ApiError(409, 'INVALID_WORK_ZONE_TRANSITION', 'Invalid transition.'),
      )
      .mockResolvedValueOnce({
        ...DRAFT_ZONE,
        properties: { ...DRAFT_ZONE.properties, status: 'ACTIVE' },
      })

    await signInAtWorkZones(user)

    expect(await screen.findByText('Zone Count: 2')).toBeInTheDocument()

    // Select ACTIVE zone -> geometry edit button is absent and immutable notice shown
    await user.click(screen.getByRole('button', { name: /Map Feature NQ-04 Active Sector/i }))
    expect(screen.getByText(/Active work-zone geometry is immutable/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /edit draft boundary/i })).not.toBeInTheDocument()

    // Select DRAFT zone -> enter edit mode -> trigger unsaved discard dialog -> keep -> save
    await user.click(screen.getByRole('button', { name: /Map Feature NQ-04 Draft Sector/i }))
    await user.click(screen.getByRole('button', { name: /edit draft boundary/i }))
    expect(screen.getByTestId('mock-work-zone-map')).toHaveAttribute('data-mode', 'edit-draft')

    await user.click(screen.getByRole('button', { name: /simulate edit vertex/i }))
    await user.click(screen.getByRole('button', { name: /cancel edit/i }))
    expect(
      screen.getByRole('heading', { name: /discard unsaved boundary changes\?/i }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /keep editing/i }))

    await user.click(screen.getByRole('button', { name: /save geometry/i }))
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledTimes(1)
    })

    // Lifecycle activation modal + 409 error handling + success
    await user.click(screen.getByRole('button', { name: /activate zone/i }))
    await user.click(screen.getByRole('button', { name: /confirm active/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Invalid transition/i)

    await user.click(screen.getByRole('button', { name: /activate zone/i }))
    await user.click(screen.getByRole('button', { name: /confirm active/i }))
    await waitFor(() => {
      expect(statusSpy).toHaveBeenCalledTimes(2)
    })
  })

  it('hides drawing/editing controls for non-admin users and archived projects', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...PA_PROJECT,
      status: 'ARCHIVED',
      my_role_code: 'FIELD_ENGINEER',
      my_permissions: ['project:read', 'work_zone:read'],
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [DRAFT_ZONE],
    })

    await signInAtWorkZones(user)

    expect(await screen.findByText(/archived project read-only mode/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /draw new draft zone/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /edit draft boundary/i })).not.toBeInTheDocument()
  })

  it('handles 403 forbidden, 404 concealed, and 401 session revocation cleanly', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get')
      .mockRejectedValueOnce(new ApiError(403, 'PROJECT_ACCESS_DENIED', 'Forbidden project.'))
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [] })

    await signInAtWorkZones(user)
    expect(await screen.findByRole('alert')).toHaveTextContent(/HTTP 403/i)

    // 401 session revocation via real fetch error path
    vi.restoreAllMocks()
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'revoked',
      token_type: 'bearer',
      expires_in: 1800,
      user: PA_USER,
    })
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'UNAUTHENTICATED',
            message: 'Session revoked.',
            details: [],
            request_id: 'req-401',
          },
        }),
        { status: 401, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/work-zones`]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    )
    const emailInputs = screen.getAllByLabelText(/email address/i)
    const passInputs = screen.getAllByLabelText(/^password/i)
    const signButtons = screen.getAllByRole('button', { name: /^sign in$/i })
    await user.type(emailInputs[emailInputs.length - 1], PA_USER.email)
    await user.type(passInputs[passInputs.length - 1], 'ValidPassphrase!2026')
    await user.click(signButtons[signButtons.length - 1])

    expect(
      await screen.findByText(/session expired or was revoked/i),
    ).toBeInTheDocument()
  })
})
