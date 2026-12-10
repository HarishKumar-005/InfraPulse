import { StrictMode } from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { L } from './leafletGlobal'
import { EvidenceLocationMap, type EvidenceMapItem } from './EvidenceLocationMap'
import type { WorkZoneFeature } from '../../types/workZone'

vi.mock('../../config/mapConfig', () => ({
  MAP_TILE_URL: 'https://tiles.example.test/{z}/{x}/{y}.png',
  BASEMAP: {
    url: 'https://tiles.example.test/{z}/{x}/{y}.png',
    attribution: 'Test tiles',
    maxNativeZoom: 18,
  },
  MAP_DEFAULT_CENTER: [13.0827, 80.2707],
  MAP_DEFAULT_ZOOM: 12,
}))

beforeAll(() => {
  Object.defineProperty(L.Browser, 'svg', { value: true, configurable: true })
})

afterEach(() => {
  vi.restoreAllMocks()
})

const MULTI_HOLE_ZONE: WorkZoneFeature = {
  type: 'Feature',
  id: 'wz-multi-hole',
  geometry: {
    type: 'MultiPolygon',
    coordinates: [
      [
        [
          [80.268, 13.08],
          [80.273, 13.08],
          [80.273, 13.085],
          [80.268, 13.085],
          [80.268, 13.08],
        ],
        [
          [80.2695, 13.0815],
          [80.2715, 13.0815],
          [80.2715, 13.0835],
          [80.2695, 13.0835],
          [80.2695, 13.0815],
        ],
      ],
      [
        [
          [80.28, 13.08],
          [80.284, 13.08],
          [80.284, 13.084],
          [80.28, 13.084],
          [80.28, 13.08],
        ],
      ],
    ],
  },
  properties: {
    id: 'wz-multi-hole',
    project_id: 'proj-1',
    name: 'Arterial MultiPolygon Zone',
    status: 'ACTIVE',
    suspension_reason: null,
    created_by: 'admin-1',
    created_at: '2026-12-09T06:00:00Z',
    updated_at: '2026-12-09T06:00:00Z',
  },
}

const SAMPLE_ITEMS: EvidenceMapItem[] = [
  {
    slideIndex: 0,
    requirementCode: 'BEFORE_RESTORATION',
    requirementLabel: 'Before Restoration',
    item: {
      id: 'ev-within',
      submission_id: 'sub-1',
      work_package_id: 'wp-1',
      requirement_id: 'req-1',
      object_key: 'projects/p/wp/ev-within/original.jpg',
      original_filename: 'cam_within.jpg',
      content_type: 'image/jpeg',
      size_bytes: 2048,
      sha256: '1'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: 'fe-1',
      uploaded_at: '2026-12-10T04:00:00Z',
      status: 'STORED',
      location: {
        id: 'loc-1',
        evidence_id: 'ev-within',
        latitude: 13.0806,
        longitude: 80.2705,
        accuracy_m: 12,
        location_acquired_at: '2026-12-10T03:59:55Z',
        photo_captured_at: '2026-12-10T03:59:57Z',
        capture_method: 'IN_APP_CAMERA',
        location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
        location_status: 'ACQUIRED',
        timestamp_delta_ms: 2000,
        created_at: '2026-12-10T04:00:00Z',
      },
      geofence: {
        id: 'gf-1',
        evidence_id: 'ev-within',
        work_zone_id: 'wz-multi-hole',
        work_zone_name: 'Arterial MultiPolygon Zone',
        evaluation_sequence: 1,
        geofence_status: 'WITHIN_ZONE',
        location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
        reported_accuracy_m: 12,
        max_accuracy_threshold_m: 100,
        distance_to_boundary_m: 65.4,
        is_point_within_geometry: true,
        trigger_source: 'UPLOAD',
        evaluated_at: '2026-12-10T04:00:01Z',
        reason: 'Clears boundary by 65.40 m.',
        is_advisory: true,
        is_stale: false,
      },
    },
  },
  {
    slideIndex: 1,
    requirementCode: 'COMPLETED_SURFACE',
    requirementLabel: 'Completed Surface',
    item: {
      id: 'ev-outside',
      submission_id: 'sub-1',
      work_package_id: 'wp-1',
      requirement_id: 'req-2',
      object_key: 'projects/p/wp/ev-outside/original.jpg',
      original_filename: 'existing_outside.jpg',
      content_type: 'image/jpeg',
      size_bytes: 3072,
      sha256: '2'.repeat(64),
      width: 800,
      height: 600,
      uploaded_by: 'fe-1',
      uploaded_at: '2026-12-10T04:05:00Z',
      status: 'STORED',
      location: {
        id: 'loc-2',
        evidence_id: 'ev-outside',
        latitude: 13.076,
        longitude: 80.2705,
        accuracy_m: 150,
        location_acquired_at: '2026-12-10T04:04:55Z',
        photo_captured_at: null,
        capture_method: 'EXISTING_PHOTO',
        location_provenance: 'SUBMISSION_TIME_DEVICE_FIX',
        location_status: 'POOR_ACCURACY',
        timestamp_delta_ms: null,
        created_at: '2026-12-10T04:05:00Z',
      },
      geofence: {
        id: 'gf-2',
        evidence_id: 'ev-outside',
        work_zone_id: 'wz-multi-hole',
        work_zone_name: 'Arterial MultiPolygon Zone',
        evaluation_sequence: 1,
        geofence_status: 'OUTSIDE_ZONE',
        location_provenance: 'SUBMISSION_TIME_DEVICE_FIX',
        reported_accuracy_m: 150,
        max_accuracy_threshold_m: 100,
        distance_to_boundary_m: 440.12,
        is_point_within_geometry: false,
        trigger_source: 'UPLOAD',
        evaluated_at: '2026-12-10T04:05:01Z',
        reason: 'Point lies 440.12 m outside zone.',
        is_advisory: true,
        is_stale: true,
        stale_reason: 'Assigned work-zone geometry has changed since this check ran.',
      },
    },
  },
  {
    slideIndex: 2,
    requirementCode: 'FINAL_WIDE_VIEW',
    requirementLabel: 'Final Wide View',
    item: {
      id: 'ev-noloc',
      submission_id: 'sub-1',
      work_package_id: 'wp-1',
      requirement_id: 'req-3',
      object_key: 'projects/p/wp/ev-noloc/original.jpg',
      original_filename: 'skipped_photo.jpg',
      content_type: 'image/jpeg',
      size_bytes: 1024,
      sha256: '3'.repeat(64),
      width: 640,
      height: 480,
      uploaded_by: 'fe-1',
      uploaded_at: '2026-12-10T04:06:00Z',
      status: 'STORED',
      location: {
        id: 'loc-3',
        evidence_id: 'ev-noloc',
        latitude: null,
        longitude: null,
        accuracy_m: null,
        location_acquired_at: null,
        photo_captured_at: '2026-12-10T04:05:59Z',
        capture_method: 'IN_APP_CAMERA',
        location_provenance: 'NONE',
        location_status: 'SKIPPED',
        timestamp_delta_ms: null,
        created_at: '2026-12-10T04:06:00Z',
      },
      geofence: {
        id: 'gf-3',
        evidence_id: 'ev-noloc',
        work_zone_id: 'wz-multi-hole',
        work_zone_name: 'Arterial MultiPolygon Zone',
        evaluation_sequence: 1,
        geofence_status: 'NOT_CHECKED',
        location_provenance: 'NONE',
        max_accuracy_threshold_m: 100,
        trigger_source: 'UPLOAD',
        evaluated_at: '2026-12-10T04:06:01Z',
        reason: 'Location skipped.',
        is_advisory: true,
        is_stale: false,
      },
    },
  },
]

describe('Geo-04 EvidenceLocationMap', () => {
  it('renders MultiPolygon with holes, geotagged markers without fabricating missing-GPS markers, accuracy circles, and handles selection + zoom + filters', async () => {
    const user = userEvent.setup()
    const fitSpy = vi.spyOn(L.Map.prototype, 'fitBounds')
    const onSelect = vi.fn()
    const onOpenPreview = vi.fn()
    const onReEvaluate = vi.fn()

    const { container, rerender, unmount } = render(
      <EvidenceLocationMap
        assignedZone={MULTI_HOLE_ZONE}
        evidenceItems={SAMPLE_ITEMS}
        selectedEvidenceId="ev-within"
        onSelectEvidence={onSelect}
        onOpenFullPreview={onOpenPreview}
        onReEvaluateGeofence={onReEvaluate}
      />,
    )

    // 1 casing + 1 MultiPolygon (combining outer ring, hole, and 2nd component) + 2 accuracy circles = 4 SVG paths
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(4),
    )
    const paths = container.querySelectorAll('.leaflet-overlay-pane path')
    expect(paths).toHaveLength(4)
    expect(paths[1]).toHaveAttribute('stroke', '#245D78')
    expect(paths[1]).toHaveAttribute('stroke-width', '3.5')
    // Strictly 2 markers (never fabricates a 3rd marker for ev-noloc without coords)
    const pins = container.querySelectorAll('.evidence-geofence-div-icon')
    expect(pins).toHaveLength(2)
    expect(pins[0].textContent).toContain('✓')
    expect(pins[0].textContent).toContain('#1')
    expect(pins[1].textContent).toContain('✕')
    expect(pins[1].textContent).toContain('#2')

    // Click marker #2 -> calls onSelectEvidence('ev-outside')
    fireEvent.click(pins[1])
    expect(onSelect).toHaveBeenCalledWith('ev-outside')

    // Re-render with ev-outside selected -> shows submission-time disclaimer, stale warning, Re-evaluate, IST timestamps
    rerender(
      <EvidenceLocationMap
        assignedZone={MULTI_HOLE_ZONE}
        evidenceItems={SAMPLE_ITEMS}
        selectedEvidenceId="ev-outside"
        onSelectEvidence={onSelect}
        onOpenFullPreview={onOpenPreview}
        onReEvaluateGeofence={onReEvaluate}
      />,
    )
    expect(
      screen.getByText(/Coordinates represent submission location, NOT original photograph capture location/i),
    ).toBeInTheDocument()
    expect(screen.getByText('440.12 m')).toBeInTheDocument()
    expect(screen.getByText('±150 m')).toBeInTheDocument()
    expect(screen.getByText(/Assigned work-zone geometry has changed since this check ran/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Re-evaluate' }))
    expect(onReEvaluate).toHaveBeenCalledWith('ev-outside')

    await user.click(screen.getByRole('button', { name: 'Inspect photo in viewer' }))
    expect(onOpenPreview).toHaveBeenCalledWith('ev-outside')

    // Toggle GPS accuracy circles off -> paths drop from 4 to 2 (zone casing + MultiPolygon only)
    await user.click(screen.getByLabelText('GPS accuracy circles'))
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(2),
    )
    // Toggle Assigned work zone off -> paths drop to 0
    await user.click(screen.getByLabelText('Assigned work zone'))
    await waitFor(() =>
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(0),
    )
    // Re-enable zone & accuracy circles, filter by WITHIN_ZONE -> only 1 marker + 1 circle remain (2 + 1 = 3 paths)
    await user.click(screen.getByLabelText('Assigned work zone'))
    await user.click(screen.getByLabelText('GPS accuracy circles'))
    await user.selectOptions(screen.getByLabelText('Status filter:'), 'WITHIN_ZONE')
    await waitFor(() =>
      expect(container.querySelectorAll('.evidence-geofence-div-icon')).toHaveLength(1),
    )
    expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(3)

    // Zoom actions invoke fitBounds cleanly
    const fitsBefore = fitSpy.mock.calls.length
    await user.selectOptions(screen.getByLabelText('Status filter:'), 'ALL')
    await user.click(screen.getByRole('button', { name: 'Zoom to zone' }))
    await user.click(screen.getByRole('button', { name: 'Zoom to selected' }))
    await user.click(screen.getByRole('button', { name: 'Reset map view' }))
    expect(fitSpy.mock.calls.length).toBeGreaterThanOrEqual(fitsBefore + 3)

    unmount()
  })

  it('displays zone error retry, unavailable zone fallback, and missing-GPS honesty without crashing', async () => {
    const user = userEvent.setup()
    const onRetry = vi.fn()
    const { container, rerender, unmount } = render(
      <EvidenceLocationMap
        assignedZone={null}
        assignedZoneError="WORK_ZONE_NOT_FOUND: Zone missing."
        onRetryZone={onRetry}
        evidenceItems={[SAMPLE_ITEMS[2]]}
        selectedEvidenceId="ev-noloc"
        onSelectEvidence={vi.fn()}
      />,
    )

    expect(screen.getByText(/WORK_ZONE_NOT_FOUND: Zone missing\./i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry zone' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
    expect(container.querySelectorAll('.evidence-geofence-div-icon')).toHaveLength(0)
    expect(
      screen.getByText(/No evidence photographs in this submission cycle carry usable GPS coordinates/i),
    ).toBeInTheDocument()

    rerender(
      <EvidenceLocationMap
        assignedZone={null}
        assignedZoneLoading={false}
        assignedZoneError={null}
        evidenceItems={[SAMPLE_ITEMS[2]]}
        selectedEvidenceId="ev-noloc"
        onSelectEvidence={vi.fn()}
      />,
    )
    expect(screen.getByText(/ZONE_UNAVAILABLE/i)).toBeInTheDocument()
    unmount()
  })

  it('retains zone SVG paths, accuracy circles, and clickable markers under React StrictMode', async () => {
    const onSelect = vi.fn()
    const { container, unmount } = render(
      <StrictMode>
        <EvidenceLocationMap
          assignedZone={MULTI_HOLE_ZONE}
          evidenceItems={SAMPLE_ITEMS}
          selectedEvidenceId="ev-outside"
          onSelectEvidence={onSelect}
        />
      </StrictMode>,
    )

    await waitFor(() => {
      expect(container.querySelectorAll('.evidence-geofence-div-icon')).toHaveLength(2)
      expect(container.querySelectorAll('.leaflet-overlay-pane path')).toHaveLength(4)
    })

    fireEvent.click(screen.getByTitle('Photo #1: cam_within.jpg'))
    expect(onSelect).toHaveBeenCalledWith('ev-within')
    unmount()
  })

  it('offsets co-located pins, distinguishes capture vs submission borders, and renders all remaining geofence statuses', async () => {
    const user = userEvent.setup()
    const onReEvaluate = vi.fn()
    const extraStatuses = [
      { status: 'BOUNDARY_UNCERTAIN' as const, symbol: '±', provenance: 'CAPTURE_TIME_DEVICE_FIX' as const },
      { status: 'LOW_ACCURACY' as const, symbol: '◌', provenance: 'SUBMISSION_TIME_DEVICE_FIX' as const },
      { status: 'INVALID_LOCATION' as const, symbol: '!', provenance: 'CAPTURE_TIME_DEVICE_FIX' as const },
      { status: 'ZONE_UNAVAILABLE' as const, symbol: '?', provenance: 'CAPTURE_TIME_DEVICE_FIX' as const },
      { status: 'CHECK_FAILED' as const, symbol: '⚠', provenance: 'CAPTURE_TIME_DEVICE_FIX' as const },
    ]
    const coLocatedItems: EvidenceMapItem[] = extraStatuses.map((cfg, idx) => ({
      slideIndex: idx,
      requirementCode: `REQ_${idx}`,
      requirementLabel: `Req ${idx}`,
      item: {
        ...SAMPLE_ITEMS[0].item,
        id: `ev-extra-${idx}`,
        original_filename: `extra-${idx}.jpg`,
        location: {
          ...SAMPLE_ITEMS[0].item.location!,
          id: `loc-extra-${idx}`,
          evidence_id: `ev-extra-${idx}`,
          latitude: 13.0812,
          longitude: 80.2709,
          accuracy_m: cfg.status === 'LOW_ACCURACY' ? 180 : 12,
          capture_method: cfg.provenance === 'SUBMISSION_TIME_DEVICE_FIX' ? 'EXISTING_PHOTO' : 'IN_APP_CAMERA',
          location_provenance: cfg.provenance,
        },
        geofence: {
          ...SAMPLE_ITEMS[0].item.geofence!,
          id: `gf-extra-${idx}`,
          evidence_id: `ev-extra-${idx}`,
          geofence_status: cfg.status,
          is_stale: false,
          stale_reason: null,
          reason: `Reason for ${cfg.status}`,
        },
      },
    }))

    const { container, unmount } = render(
      <EvidenceLocationMap
        assignedZone={MULTI_HOLE_ZONE}
        evidenceItems={coLocatedItems}
        selectedEvidenceId="ev-extra-4"
        onSelectEvidence={vi.fn()}
        onReEvaluateGeofence={onReEvaluate}
      />,
    )

    await waitFor(() =>
      expect(container.querySelectorAll('.evidence-geofence-div-icon')).toHaveLength(5),
    )
    const pins = Array.from(container.querySelectorAll('.evidence-geofence-div-icon'))
    // Co-located pins receive distinct screen positions (marginLeft/marginTop set by Leaflet iconAnchor)
    const anchors = new Set(pins.map((p) => `${(p as HTMLElement).style.marginLeft},${(p as HTMLElement).style.marginTop}`))
    expect(anchors.size).toBe(5)

    // Verify symbols and capture (solid) vs submission (dashed) border styles
    extraStatuses.forEach((cfg, idx) => {
      expect(pins[idx].textContent).toContain(cfg.symbol)
      const pill = pins[idx].querySelector('div') as HTMLElement
      expect(pill.style.border).toContain(cfg.provenance === 'SUBMISSION_TIME_DEVICE_FIX' ? 'dashed' : 'solid')
    })

    // CHECK_FAILED allows Re-evaluate from map card directly
    await user.click(screen.getByRole('button', { name: 'Re-evaluate' }))
    expect(onReEvaluate).toHaveBeenCalledWith('ev-extra-4')
    unmount()
  })
})
