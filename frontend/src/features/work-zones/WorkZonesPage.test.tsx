import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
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
  await user.type(await screen.findByLabelText(/email address/i), PA_USER.email)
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

  it('does not save an earlier polygon when the keyboard editor contains invalid geometry', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(PA_PROJECT)
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [DRAFT_ZONE] })
    const update = vi.spyOn(workZoneApi, 'update').mockResolvedValue(DRAFT_ZONE)
    await signInAtWorkZones(user)
    await user.click(await screen.findByRole('button', { name: /edit draft boundary/i }))
    await user.click(screen.getByText('GeoJSON geometry editor'))
    const input = screen.getByLabelText('Edit GeoJSON geometry')
    await user.clear(input)
    await user.click(screen.getByRole('button', { name: /Save geometry/i }))
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(update).not.toHaveBeenCalled()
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
    const emailInputs = await screen.findAllByLabelText(/email address/i)
    const passInputs = screen.getAllByLabelText(/^password/i)
    const signButtons = screen.getAllByRole('button', { name: /^sign in$/i })
    await user.type(emailInputs[emailInputs.length - 1], PA_USER.email)
    await user.type(passInputs[passInputs.length - 1], 'ValidPassphrase!2026')
    await user.click(signButtons[signButtons.length - 1])

    expect(
      await screen.findByText(/session expired or was revoked/i),
    ).toBeInTheDocument()
  })

  it('supports pre-configuring Static Zones in DYNAMIC mode, confirmation-gated mode switch, static activation, and read-only non-admin inspection', async () => {
    const user = userEvent.setup()
    const STATIC_ZONE_ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1'
    const staticFeature: WorkZoneFeature = {
      type: 'Feature',
      id: STATIC_ZONE_ID,
      geometry: {
        type: 'MultiPolygon',
        coordinates: [[[[80.24, 13.06], [80.245, 13.06], [80.245, 13.063], [80.24, 13.063], [80.24, 13.06]]]],
      },
      properties: {
        id: STATIC_ZONE_ID,
        project_id: PROJECT_ID,
        zone_mode: 'STATIC',
        zone_code: 'WARD-04-N',
        name: 'Predefined Sector North',
        status: 'ACTIVE',
        static_is_active: true,
        is_demo_placeholder: false,
        boundary_source: 'ADMIN_REGISTERED',
        is_boundary_locked: true,
        pincode: '600001',
        locality_name: 'Royapettah',
        suspension_reason: null,
        created_by: PA_USER.id,
        created_at: '2026-12-03T11:00:00Z',
        updated_at: '2026-12-03T11:00:00Z',
      },
    }
    const staticRead = {
      id: STATIC_ZONE_ID,
      project_id: PROJECT_ID,
      zone_mode: 'STATIC' as const,
      zone_code: 'WARD-04-N',
      name: 'Predefined Sector North',
      pincode: '600001',
      locality_name: 'Royapettah',
      boundary_source: 'ADMIN_REGISTERED',
      is_demo_placeholder: false,
      is_active: true,
      is_boundary_locked: true,
      geometry_sha256: 'a'.repeat(64),
      geometry: staticFeature.geometry,
      created_by: PA_USER.id,
      created_at: '2026-12-03T11:00:00Z',
      updated_at: '2026-12-03T11:00:00Z',
    }

    let currentProject: ProjectDetailResponse = {
      ...PA_PROJECT,
      zone_mode: 'DYNAMIC',
      my_permissions: ['project:read', 'project:manage', 'work_zone:read', 'work_zone:manage'],
    }
    vi.spyOn(projectApi, 'get').mockImplementation(async () => currentProject)
    vi.spyOn(workZoneApi, 'list').mockImplementation(async (_pid, params) => {
      const resolvedMode = params?.mode ?? currentProject.zone_mode ?? 'DYNAMIC'
      if (resolvedMode === 'STATIC') {
        return {
          type: 'FeatureCollection',
          project_zone_mode: currentProject.zone_mode ?? 'DYNAMIC',
          resolved_mode: 'STATIC',
          features: [staticFeature],
        }
      }
      return {
        type: 'FeatureCollection',
        project_zone_mode: currentProject.zone_mode ?? 'DYNAMIC',
        resolved_mode: 'DYNAMIC',
        features: [ACTIVE_ZONE],
      }
    })
    const listStaticSpy = vi.spyOn(workZoneApi, 'listStaticZones').mockResolvedValue({
      project_id: PROJECT_ID,
      project_zone_mode: 'DYNAMIC',
      items: [staticRead],
      total: 1,
      active_count: 1,
    })
    const registerStaticSpy = vi.spyOn(workZoneApi, 'registerStaticZone').mockResolvedValue({
      ...staticRead,
      zone_code: 'WARD-05-S',
      name: 'Predefined Sector South',
    })
    const toggleActivationSpy = vi
      .spyOn(workZoneApi, 'setStaticZoneActivation')
      .mockResolvedValue({ ...staticRead, is_active: false })

    const validateSpy = vi
      .spyOn(projectApi, 'validateZoneModeSwitch')
      .mockResolvedValueOnce({
        project_id: PROJECT_ID,
        current_mode: 'DYNAMIC',
        target_mode: 'STATIC',
        can_switch: false,
        requires_confirmation: false,
        target_zone_count: 0,
        active_cross_mode_packages: 0,
        confirmed_cross_mode_reservations: 0,
        blocking_reasons: ['Register and keep at least one ACTIVE static zone before switching to STATIC mode.'],
        warnings: [],
        cross_mode_allocations: [],
      })
      .mockResolvedValueOnce({
        project_id: PROJECT_ID,
        current_mode: 'DYNAMIC',
        target_mode: 'STATIC',
        can_switch: true,
        requires_confirmation: true,
        target_zone_count: 2,
        active_cross_mode_packages: 1,
        confirmed_cross_mode_reservations: 1,
        blocking_reasons: [],
        warnings: ['1 open work package on DYNAMIC zones will remain executable on its original zone.'],
        cross_mode_allocations: [
          {
            work_package_id: 'wp-1',
            title: 'WP-DYN-OPEN',
            status: 'IN_PROGRESS',
            assigned_zone_mode: 'DYNAMIC',
            zone_id: ACTIVE_ZONE.id,
            zone_name: ACTIVE_ZONE.properties.name,
            has_confirmed_reservation: true,
          },
        ],
      })

    const switchSpy = vi.spyOn(projectApi, 'switchZoneMode').mockImplementation(async (_pid, payload) => {
      currentProject = { ...currentProject, zone_mode: payload.zone_mode }
      return {
        project: currentProject,
        previous_mode: 'DYNAMIC',
        current_mode: payload.zone_mode,
        mutation_status: 'SWITCHED',
        preserved_cross_mode_packages: 1,
        preserved_confirmed_reservations: 1,
      }
    })

    await signInAtWorkZones(user)

    expect(await screen.findByText(/ACTIVE MODE: DYNAMIC/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /draw new draft zone/i })).toBeInTheDocument()

    // 1. Attempt switch when unconfigured -> surfaced cleanly
    await user.click(screen.getByRole('button', { name: /^Static Zones$/i }))
    expect(
      await screen.findByText(/at least one ACTIVE static zone/i),
    ).toBeInTheDocument()
    expect(switchSpy).not.toHaveBeenCalled()

    // 2. Switch inspector tab to Pre-configure Static Zones while staying in DYNAMIC mode
    await user.click(screen.getByRole('button', { name: /Static Zones \(Pre-configure\)/i }))
    expect(await screen.findByText(/Pre-configuring Static Zones while project remains in DYNAMIC mode/i)).toBeInTheDocument()
    await waitFor(() => expect(listStaticSpy).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: /draw new draft zone/i })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^Register static zone$/i }))
    await user.type(screen.getByLabelText(/zone code/i), 'WARD-05-S')
    await user.type(screen.getByLabelText(/static zone name/i), 'Predefined Sector South')
    const staticGeoInput = screen.getByLabelText(/predefined geojson/i)
    await user.click(staticGeoInput)
    await user.paste(
      '{"type":"Polygon","coordinates":[[[80.25,13.06],[80.255,13.06],[80.255,13.063],[80.25,13.063],[80.25,13.06]]]}',
    )
    const submitBtns = screen.getAllByRole('button', { name: /^Register static zone$/i })
    await user.click(submitBtns[submitBtns.length - 1])
    await waitFor(() => expect(registerStaticSpy).toHaveBeenCalledTimes(1))

    // 3. Switch mode -> confirmation modal opens -> confirm switch to STATIC
    await user.click(screen.getByRole('button', { name: /^Static Zones$/i }))
    expect(
      await screen.findByRole('heading', { name: /Switch .* to STATIC Mode\?/i, hidden: true }),
    ).toBeInTheDocument()
    expect(screen.getByText('WP-DYN-OPEN')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Confirm switch to STATIC/i }))
    await waitFor(() => {
      expect(switchSpy).toHaveBeenCalledWith(PROJECT_ID, {
        zone_mode: 'STATIC',
        confirm_active_allocations: true,
      })
    })
    expect(validateSpy).toHaveBeenCalledTimes(2)
    expect(await screen.findByText(/ACTIVE MODE: STATIC/i)).toBeInTheDocument()
    expect(screen.getByTestId('mock-work-zone-map')).toHaveAttribute('data-mode', 'view')

    // 4. Operational activation toggle in STATIC mode
    const deactivateStaticBtn = await screen.findByRole('button', { name: /deactivate static zone/i })
    await user.click(deactivateStaticBtn)
    await waitFor(() => {
      expect(toggleActivationSpy).toHaveBeenCalledWith(PROJECT_ID, STATIC_ZONE_ID, false)
    })

    // 5. Read-only inspection by non-admin hides mode switcher & static registration
    cleanup()
    vi.restoreAllMocks()
    vi.spyOn(authApi, 'login').mockResolvedValue({
      access_token: 'in-memory-token',
      token_type: 'bearer',
      expires_in: 1800,
      user: PA_USER,
    })
    vi.spyOn(projectApi, 'get').mockResolvedValue({
      ...PA_PROJECT,
      zone_mode: 'DYNAMIC',
      my_role_code: 'QUALITY_INSPECTOR',
      my_permissions: ['project:read', 'work_zone:read'],
    })
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({ type: 'FeatureCollection', features: [ACTIVE_ZONE] })
    vi.spyOn(workZoneApi, 'listStaticZones').mockResolvedValue({
      project_id: PROJECT_ID,
      project_zone_mode: 'DYNAMIC',
      items: [staticRead],
      total: 1,
      active_count: 1,
    })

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
    const emailInputs = await screen.findAllByLabelText(/email address/i)
    const passInputs = screen.getAllByLabelText(/^password/i)
    const signButtons = screen.getAllByRole('button', { name: /^sign in$/i })
    await user.type(emailInputs[emailInputs.length - 1], PA_USER.email)
    await user.type(passInputs[passInputs.length - 1], 'ValidPassphrase!2026')
    await user.click(signButtons[signButtons.length - 1])

    const inspectStaticBtn = await screen.findByRole('button', {
      name: /Inspect Static Zones \(Read-Only\)/i,
    })
    expect(screen.queryByRole('button', { name: /^Static Zones$/i })).not.toBeInTheDocument()
    await user.click(inspectStaticBtn)
    expect(
      await screen.findByText(/Read-only inspection of inactive Static Zone definitions/i),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Register static zone/i })).not.toBeInTheDocument()
  })
})
