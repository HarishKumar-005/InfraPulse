import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../../app/App'
import { Dialog } from '../../components/ui/Primitives'
import { SearchField } from '../../components/ui/SearchField'
import { AuthProvider } from '../auth/AuthContext'
import { authApi } from '../../services/authApi'
import { dependencyApi } from '../../services/dependencyApi'
import { projectApi } from '../../services/projectApi'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type { ProjectDetailResponse } from '../../types/project'
import type { WorkPackageRead } from '../../types/workPackage'
import type { WorkZoneFeature } from '../../types/workZone'

vi.mock('../../components/maps/WorkZoneMap', () => ({
  WorkZoneMap: ({
    zones,
    onSelectZone,
  }: {
    zones: WorkZoneFeature[]
    onSelectZone?: (zoneId: string) => void
  }) => (
    <div data-testid="p0-mock-zone-map" data-zone-count={zones.length}>
      Mock Map
      {zones.map((z) => (
        <button
          key={z.id}
          type="button"
          onClick={() => onSelectZone?.(z.id)}
        >
          Select Map Zone {z.properties.name}
        </button>
      ))}
    </div>
  ),
}))

vi.mock('../../components/maps/EvidenceLocationMap', () => ({
  EvidenceLocationMap: () => (
    <div aria-label="Inspector evidence location map">Mock Evidence Location Map</div>
  ),
}))

const PROJECT_ID = '11111111-1111-4111-8111-111111111111'
const WP_ID = '77777777-7777-4777-8777-777777777701'
const ZONE_ID = '22222222-2222-4222-8222-222222222201'
const EV_ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1'

const SAMPLE_USER = {
  id: '99999999-9999-4999-8999-999999999901',
  email: 'p0.user@infrapulse.example.com',
  display_name: 'P0 Operator',
  is_active: true,
  platform_roles: [] as [],
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

function makeProject(roleCode: ProjectDetailResponse['my_role_code']): ProjectDetailResponse {
  return {
    id: PROJECT_ID,
    name: 'Metro Line 4 Corridor',
    description: 'P0 structural verification project',
    status: 'ACTIVE',
    zone_mode: 'DYNAMIC',
    created_by: SAMPLE_USER.id,
    my_role_code: roleCode,
    my_contractor_id:
      roleCode === 'CONTRACTOR_SUPERVISOR' || roleCode === 'FIELD_ENGINEER'
        ? '55555555-5555-4555-8555-555555555501'
        : null,
    my_permissions: [],
    active_contractor_count: 1,
    active_member_count: 3,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  }
}

const SAMPLE_WP: WorkPackageRead = {
  id: WP_ID,
  project_id: PROJECT_ID,
  contractor_id: '55555555-5555-4555-8555-555555555501',
  contractor_name: 'Apex Civil Works',
  work_zone_id: ZONE_ID,
  work_zone_name: 'North Junction Corridor',
  zone_code: 'NJ-01',
  assigned_zone_mode: 'DYNAMIC',
  activity_type_id: '33333333-3333-4333-8333-333333333301',
  activity_code: 'ROAD_RESTORATION',
  activity_name: 'Road Restoration',
  assigned_engineer_id: SAMPLE_USER.id,
  assigned_engineer_name: 'Arjun FE',
  title: 'Surface Reinstatement — East Junction',
  description: 'Restore wearing course after duct inspection.',
  status: 'UNDER_INSPECTION',
  planned_start_at: '2026-12-07T03:30:00Z',
  planned_end_at: '2026-12-07T07:30:00Z',
  created_by: SAMPLE_USER.id,
  created_at: '2026-12-03T10:00:00Z',
  updated_at: '2026-12-03T10:00:00Z',
}

async function signInRoute(user: ReturnType<typeof userEvent.setup>, route: string) {
  vi.spyOn(authApi, 'login').mockResolvedValue({
    access_token: 'p0-jwt-token',
    token_type: 'bearer',
    expires_in: 3600,
    user: SAMPLE_USER,
  })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={[route]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  )
  await user.type(await screen.findByLabelText(/email address/i), SAMPLE_USER.email)
  await user.type(screen.getByLabelText(/^password/i), 'InfraPulse#2026')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
}

function SearchHarness() {
  const [query, setQuery] = useState('')
  return (
    <SearchField
      label="Filter packages"
      value={query}
      onChange={setQuery}
      placeholder="Search package, zone..."
      clearLabel="Clear search query"
    />
  )
}

describe('InfraPulse P0 Structural UX Repair Contracts', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('provides accessible SearchField padding, clear button focus restoration, and Escape clearing', async () => {
    const user = userEvent.setup()
    render(<SearchHarness />)

    const input = screen.getByRole('searchbox', { name: 'Filter packages' })
    expect(input).toHaveClass('ui-field')
    expect(input).toHaveClass('pl-9')
    expect(screen.queryByRole('button', { name: 'Clear search query' })).not.toBeInTheDocument()

    await user.type(input, 'Junction')
    expect(input).toHaveValue('Junction')
    const clearBtn = screen.getByRole('button', { name: 'Clear search query' })
    await user.click(clearBtn)
    expect(input).toHaveValue('')
    expect(input).toHaveFocus()

    await user.type(input, 'Culvert')
    await user.keyboard('{Escape}')
    expect(input).toHaveValue('')
  })

  it('applies size classes alongside ui-dialog and supports safe backdrop click opt-in', async () => {
    const user = userEvent.setup()
    const onCloseDefault = vi.fn()
    const onCloseBackdrop = vi.fn()

    render(
      <>
        <Dialog open size="md" aria-label="Confirm Guard" onClose={onCloseDefault}>
          <p>Guarded Modal</p>
        </Dialog>
        <Dialog
          open
          size="xl"
          closeOnBackdropClick
          aria-label="Long Form Modal"
          onClose={onCloseBackdrop}
        >
          <p>Closable Modal</p>
        </Dialog>
      </>,
    )

    const guardDialog = screen.getByRole('dialog', { name: 'Confirm Guard' }) as HTMLDialogElement
    const backdropDialog = screen.getByRole('dialog', {
      name: 'Long Form Modal',
    }) as HTMLDialogElement
    guardDialog.close = onCloseDefault
    backdropDialog.close = onCloseBackdrop

    expect(guardDialog).toHaveClass('ui-dialog', 'max-w-lg')
    expect(backdropDialog).toHaveClass('ui-dialog', 'max-w-3xl')

    await user.click(guardDialog)
    expect(onCloseDefault).not.toHaveBeenCalled()

    await user.click(backdropDialog)
    expect(onCloseBackdrop).toHaveBeenCalledTimes(1)
  })

  it('prevents background 403 impact-graph and unrelated queries on Coordination Hub and supports Work Register search', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('FIELD_ENGINEER'))
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [],
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [
        SAMPLE_WP,
        {
          ...SAMPLE_WP,
          id: '77777777-7777-4777-8777-777777777702',
          title: 'Culvert Conduit Bore',
          contractor_name: 'Metro Contractors',
        },
      ],
      total: 2,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listReservations').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    })

    const impactSpy = vi.spyOn(dependencyApi, 'getImpactGraph')
    const depsSpy = vi.spyOn(dependencyApi, 'getDependencies')
    const checklistSpy = vi.spyOn(workPackageApi, 'getEvidenceChecklist')
    const timelineSpy = vi.spyOn(workPackageApi, 'getInspectionTimeline')

    await signInRoute(user, `/projects/${PROJECT_ID}/coordination`)

    expect(await screen.findByText('Surface Reinstatement — East Junction')).toBeInTheDocument()
    expect(screen.getByText('Culvert Conduit Bore')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /request work/i })).not.toBeInTheDocument()
    expect(
      screen.queryByText(/Work requests can only be submitted by CONTRACTOR_SUPERVISOR/i),
    ).not.toBeInTheDocument()

    // Search filter narrows the table without additional network calls
    await user.type(screen.getByRole('searchbox', { name: 'Search work packages' }), 'Culvert')
    expect(screen.queryByText('Surface Reinstatement — East Junction')).not.toBeInTheDocument()
    expect(screen.getByText('Culvert Conduit Bore')).toBeInTheDocument()

    expect(impactSpy).not.toHaveBeenCalled()
    expect(depsSpy).not.toHaveBeenCalled()
    expect(checklistSpy).not.toHaveBeenCalled()
    expect(timelineSpy).not.toHaveBeenCalled()
  })

  it('deep-links WorkPackageWorkspacePage inspection with compact disabled AI bar, lazy Zone Map toggle, and role-safe Prerequisites', async () => {
    const user = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('QUALITY_INSPECTOR'))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockResolvedValue(SAMPLE_WP)
    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: WP_ID,
      work_package_status: 'UNDER_INSPECTION',
      reservation_status: 'CONFIRMED',
      is_ready: true,
      has_confirmed_reservation: true,
      predecessor_count: 0,
      accepted_predecessor_count: 0,
      blocking_predecessors: [],
      calculated_status: 'UNDER_INSPECTION',
      is_status_consistent: true,
      inconsistency_reason: null,
    })
    vi.spyOn(workPackageApi, 'getSubmissionHistory').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      submissions: [
        {
          submission_id: 'sub-1',
          submission_number: 1,
          status: 'SUBMITTED',
          supersedes_submission_id: null,
          submitted_by: SAMPLE_USER.id,
          submitted_at: '2026-12-07T08:00:00Z',
          evidence_items: [
            {
              id: EV_ID,
              submission_id: 'sub-1',
              work_package_id: WP_ID,
              requirement_id: 'req-1',
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
              object_key: 'projects/p/ev.jpg',
              original_filename: 'surface-final.jpg',
              content_type: 'image/jpeg',
              size_bytes: 12000,
              sha256: 'b'.repeat(64),
              width: 1280,
              height: 720,
              uploaded_by: SAMPLE_USER.id,
              uploaded_at: '2026-12-07T07:55:00Z',
              status: 'STORED',
              location: null,
              geofence: null,
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: SAMPLE_WP.activity_type_id,
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      active_submission_id: 'sub-1',
      active_submission_number: 1,
      active_submission_status: 'SUBMITTED',
      is_snapshot: true,
      is_checklist_configured: true,
      mandatory_total: 1,
      mandatory_satisfied: 1,
      completeness_percent: 100,
      is_complete: true,
      missing_requirement_ids: [],
      items: [],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )
    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue({
      is_advisory: true,
      advisory_notice: 'AI ADVISORY - NON-BINDING.',
      ai_inspection_enabled: false,
      activity_code: 'ROAD_RESTORATION',
      requirement_code: 'COMPLETED_SURFACE',
      criterion_catalog_supported: true,
      criteria_specs: [],
      evidence_id: EV_ID,
      work_package_id: WP_ID,
      latest_finding: null,
      findings: [],
    })
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:http://localhost:5173/p0-preview')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const zoneGetSpy = vi.spyOn(workZoneApi, 'get').mockResolvedValue({
      type: 'Feature',
      id: ZONE_ID,
      geometry: {
        type: 'MultiPolygon',
        coordinates: [
          [
            [
              [80.24, 13.08],
              [80.25, 13.08],
              [80.25, 13.09],
              [80.24, 13.09],
              [80.24, 13.08],
            ],
          ],
        ],
      },
      properties: {
        id: ZONE_ID,
        project_id: PROJECT_ID,
        name: 'North Junction Corridor',
        status: 'ACTIVE',
        suspension_reason: null,
        created_by: SAMPLE_USER.id,
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
      },
    })
    const timelineSpy = vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })

    await signInRoute(user, `/projects/${PROJECT_ID}/work-packages/${WP_ID}?tab=inspection`)

    // Decision controls are immediately rendered alongside compact AI bar without developer backticks
    expect(await screen.findByText('HUMAN INSPECTION DECISION')).toBeInTheDocument()
    expect(await screen.findByText(/Disabled on server · Human inspection required/i)).toBeInTheDocument()
    expect(screen.queryByText(/`AI_INSPECTION_ENABLED=false`/)).not.toBeInTheDocument()

    // Zone map stays unmounted and workZoneApi.get isn't fired until toggled to Zone Map
    expect(screen.queryByLabelText('Inspector evidence location map')).not.toBeInTheDocument()
    expect(zoneGetSpy).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Zone Map' }))
    await waitFor(() => expect(zoneGetSpy).toHaveBeenCalledWith(PROJECT_ID, ZONE_ID, 'DYNAMIC'))
    expect(await screen.findByLabelText('Inspector evidence location map')).toBeInTheDocument()

    // Expand compact AI bar on demand
    await user.click(screen.getByRole('button', { name: 'Details' }))
    expect(await screen.findByText(/AI Screening Disabled on Server:/i)).toBeInTheDocument()
    expect(screen.queryByText(/`AI_INSPECTION_ENABLED=false`/)).not.toBeInTheDocument()

    // Inspection timeline only fetches once History tab is explicitly clicked
    expect(timelineSpy).not.toHaveBeenCalled()
    await user.click(screen.getByRole('tab', { name: 'History' }))
    await waitFor(() => expect(timelineSpy).toHaveBeenCalledWith(PROJECT_ID, WP_ID))
  })

  it('syncs map zone selection with the Coordination Hub register filter and clears cleanly', async () => {
    const user = userEvent.setup()
    const zone2Id = '22222222-2222-4222-8222-222222222202'
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('PROJECT_ADMINISTRATOR'))
    vi.spyOn(workZoneApi, 'list').mockResolvedValue({
      type: 'FeatureCollection',
      features: [
        {
          type: 'Feature',
          id: ZONE_ID,
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.24, 13.08], [80.25, 13.08], [80.25, 13.09], [80.24, 13.09], [80.24, 13.08]]]],
          },
          properties: {
            id: ZONE_ID,
            project_id: PROJECT_ID,
            name: 'North Junction Corridor',
            status: 'ACTIVE',
            suspension_reason: null,
            created_by: SAMPLE_USER.id,
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        },
        {
          type: 'Feature',
          id: zone2Id,
          geometry: {
            type: 'MultiPolygon',
            coordinates: [[[[80.26, 13.08], [80.27, 13.08], [80.27, 13.09], [80.26, 13.09], [80.26, 13.08]]]],
          },
          properties: {
            id: zone2Id,
            project_id: PROJECT_ID,
            name: 'South Ward Drain',
            status: 'ACTIVE',
            suspension_reason: null,
            created_by: SAMPLE_USER.id,
            created_at: '2026-12-01T00:00:00Z',
            updated_at: '2026-12-01T00:00:00Z',
          },
        },
      ],
    })
    vi.spyOn(workPackageApi, 'listAssignableEngineers').mockResolvedValue({ items: [] })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [
        SAMPLE_WP,
        {
          ...SAMPLE_WP,
          id: '77777777-7777-4777-8777-777777777702',
          title: 'South Drain Excavation',
          work_zone_id: zone2Id,
          work_zone_name: 'South Ward Drain',
          zone_code: 'SW-02',
        },
      ],
      total: 2,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(workPackageApi, 'listReservations').mockResolvedValue({
      items: [],
      total: 0,
      limit: 200,
      offset: 0,
    })

    await signInRoute(user, `/projects/${PROJECT_ID}/coordination`)

    expect(await screen.findByText('Surface Reinstatement — East Junction')).toBeInTheDocument()
    expect(screen.getByText('South Drain Excavation')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Select Map Zone South Ward Drain' }))
    const filterMapBtn = await screen.findByRole('button', {
      name: 'Filter to map zone: South Ward Drain',
    })
    await user.click(filterMapBtn)

    expect(screen.queryByText('Surface Reinstatement — East Junction')).not.toBeInTheDocument()
    expect(screen.getByText('South Drain Excavation')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Showing South Ward Drain · Clear zone filter' }))
    expect(screen.getByText('Surface Reinstatement — East Junction')).toBeInTheDocument()
    expect(screen.getByText('South Drain Excavation')).toBeInTheDocument()
  })

  it('enforces role-aware workspace defaults, prerequisites URL alias, canonical header, zero FE impact-graph 403s, tab retention, and History audit disclosure', async () => {
    const user = userEvent.setup()

    // 1. CONTRACTOR_SUPERVISOR opens REQUESTED package -> Planning default, single h1 header
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('CONTRACTOR_SUPERVISOR'))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockResolvedValue({
      ...SAMPLE_WP,
      status: 'REQUESTED',
    })
    vi.spyOn(dependencyApi, 'getDependencies').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      readiness: {
        work_package_id: WP_ID,
        status: 'REQUESTED',
        is_ready: false,
        has_confirmed_reservation: false,
        total_predecessors: 0,
        accepted_predecessors: 0,
        blocking_predecessors: [],
      },
      predecessors: [],
      successors: [],
    })
    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: WP_ID,
      work_package_status: 'REQUESTED',
      reservation_status: null,
      is_ready: false,
      has_confirmed_reservation: false,
      predecessor_count: 0,
      accepted_predecessor_count: 0,
      blocking_predecessors: [],
      calculated_status: 'REQUESTED',
      is_status_consistent: true,
      inconsistency_reason: null,
    })
    const csImpactSpy = vi.spyOn(dependencyApi, 'getImpactGraph').mockResolvedValue({
      root_work_package_id: WP_ID,
      nodes: [],
      edges: [],
      summary: { ancestor_count: 0, descendant_count: 0 },
    })

    await signInRoute(user, `/projects/${PROJECT_ID}/work-packages/${WP_ID}`)
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Surface Reinstatement — East Junction' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Planning' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.queryByText(/02 PREREQUISITES/i)).not.toBeInTheDocument()
    expect(csImpactSpy).toHaveBeenCalledWith(PROJECT_ID, WP_ID)

    cleanup()
    vi.restoreAllMocks()

    // 2. PROJECT_ADMINISTRATOR defaults to Overview and deep-linking ?tab=prerequisites maps to Planning
    const userPa = userEvent.setup()
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('PROJECT_ADMINISTRATOR'))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockResolvedValue({
      ...SAMPLE_WP,
      status: 'READY_TO_START',
    })
    vi.spyOn(dependencyApi, 'getDependencies').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      readiness: {
        work_package_id: WP_ID,
        status: 'READY_TO_START',
        is_ready: true,
        has_confirmed_reservation: true,
        total_predecessors: 0,
        accepted_predecessors: 0,
        blocking_predecessors: [],
      },
      predecessors: [],
      successors: [],
    })
    vi.spyOn(dependencyApi, 'getReadiness').mockResolvedValue({
      work_package_id: WP_ID,
      work_package_status: 'READY_TO_START',
      reservation_status: 'CONFIRMED',
      is_ready: true,
      has_confirmed_reservation: true,
      predecessor_count: 0,
      accepted_predecessor_count: 0,
      blocking_predecessors: [],
      calculated_status: 'READY_TO_START',
      is_status_consistent: true,
      inconsistency_reason: null,
    })
    vi.spyOn(workPackageApi, 'listWorkPackages').mockResolvedValue({
      items: [SAMPLE_WP],
      total: 1,
      limit: 200,
      offset: 0,
    })
    vi.spyOn(dependencyApi, 'getImpactGraph').mockResolvedValue({
      root_work_package_id: WP_ID,
      nodes: [],
      edges: [],
      summary: { ancestor_count: 0, descendant_count: 0 },
    })

    await signInRoute(userPa, `/projects/${PROJECT_ID}/work-packages/${WP_ID}?tab=prerequisites`)
    expect(await screen.findByRole('tab', { name: 'Planning' })).toHaveAttribute('aria-selected', 'true')

    cleanup()
    vi.restoreAllMocks()

    // 3. FIELD_ENGINEER on READY_TO_START -> stays on explicit Overview tab after Start Work, never fetches impact-graph on Planning, and expands Technical audit details in History
    const userFe = userEvent.setup()
    let currentStatus: WorkPackageRead['status'] = 'READY_TO_START'
    vi.spyOn(projectApi, 'get').mockResolvedValue(makeProject('FIELD_ENGINEER'))
    vi.spyOn(workPackageApi, 'getWorkPackage').mockImplementation(async () => ({
      ...SAMPLE_WP,
      status: currentStatus,
    }))
    vi.spyOn(workPackageApi, 'startWorkPackage').mockImplementation(async () => {
      currentStatus = 'IN_PROGRESS'
      return {
        work_package_id: WP_ID,
        previous_status: 'READY_TO_START',
        status: 'IN_PROGRESS',
        transitioned_at: '2026-12-07T04:00:00Z',
        mutation_status: 'STARTED',
      }
    })
    vi.spyOn(dependencyApi, 'getDependencies').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      readiness: {
        work_package_id: WP_ID,
        status: 'READY_TO_START',
        is_ready: true,
        has_confirmed_reservation: true,
        total_predecessors: 0,
        accepted_predecessors: 0,
        blocking_predecessors: [],
      },
      predecessors: [],
      successors: [],
    })
    vi.spyOn(dependencyApi, 'getReadiness').mockImplementation(async () => ({
      work_package_id: WP_ID,
      work_package_status: currentStatus,
      reservation_status: 'CONFIRMED',
      is_ready: true,
      has_confirmed_reservation: true,
      predecessor_count: 0,
      accepted_predecessor_count: 0,
      blocking_predecessors: [],
      calculated_status: currentStatus,
      is_status_consistent: true,
      inconsistency_reason: null,
    }))
    const feImpactSpy = vi.spyOn(dependencyApi, 'getImpactGraph')
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'IN_PROGRESS',
      active_submission_id: null,
      total_cycles: 0,
      timeline: [
        {
          entry_id: 'op-fe-1',
          record_kind: 'WORK_PACKAGE_OPERATION',
          stage_code: 'WORK_PACKAGE_STARTED',
          title: 'Work Execution Started',
          description: 'Action WORK_PACKAGE_STARTED · transition READY_TO_START → IN_PROGRESS',
          occurred_at: '2026-12-07T04:00:00Z',
          actor_user_id: SAMPLE_USER.id,
          actor_display_name: 'Arjun FE',
          actor_role_code: 'FIELD_ENGINEER',
          submission_id: null,
          submission_number: null,
          supersedes_submission_id: null,
          human_decision_id: null,
          evidence_id: null,
          audit_event_id: 'aud-fe-1',
          previous_status: 'READY_TO_START',
          new_status: 'IN_PROGRESS',
          reason: null,
          comments: null,
        },
      ],
    })

    await signInRoute(userFe, `/projects/${PROJECT_ID}/work-packages/${WP_ID}`)
    expect(await screen.findByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')

    await userFe.click(screen.getByRole('button', { name: /Start Work/i }))
    await waitFor(() => expect(screen.getByText('In progress')).toBeInTheDocument())
    expect(screen.getByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')

    await userFe.click(screen.getByRole('tab', { name: 'Planning' }))
    expect(await screen.findByText(/Start Eligibility/i)).toBeInTheDocument()
    expect(feImpactSpy).not.toHaveBeenCalled()

    await userFe.click(screen.getByRole('tab', { name: 'History' }))
    expect(await screen.findByText('Work Execution Started')).toBeInTheDocument()
    const detailsSummary = screen.getByText('Technical audit details')
    const detailsEl = detailsSummary.closest('details') as HTMLDetailsElement
    expect(detailsEl.open).toBe(false)
    await userFe.click(detailsSummary)
    expect(detailsEl.open).toBe(true)
    expect(screen.getByText(/WORK_PACKAGE_STARTED · entry=op-fe-1/i)).toBeInTheDocument()
  })
})
