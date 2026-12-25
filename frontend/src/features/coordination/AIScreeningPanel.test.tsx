import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/apiClient'
import { workPackageApi } from '../../services/workPackageApi'
import { workZoneApi } from '../../services/workZoneApi'
import type {
  AIFindingRead,
  AIScreeningExecutionResponse,
  AIScreeningHistoryResponse,
  EvidenceItemRead,
  InspectionCriterionSpecRead,
  WorkPackageRead,
} from '../../types/workPackage'
import { AIScreeningPanel } from './AIScreeningPanel'
import { EvidenceChecklistPanel } from './EvidenceChecklistPanel'
import { HumanInspectionPanel } from './HumanInspectionPanel'

const PROJECT_ID = 'proj-ai-1'
const WP_ID = 'wp-ai-1'
const EV_ID = 'ev-ai-1'

const SAMPLE_EVIDENCE: EvidenceItemRead = {
  id: EV_ID,
  submission_id: 'sub-1',
  work_package_id: WP_ID,
  requirement_id: 'req-1',
  object_key: 'projects/proj-ai-1/work-packages/wp-ai-1/evidence/ev-ai-1/original.jpg',
  original_filename: 'road-surface.jpg',
  content_type: 'image/jpeg',
  size_bytes: 20480,
  sha256: 'a'.repeat(64),
  width: 1280,
  height: 720,
  uploaded_by: 'fe-user-1',
  uploaded_at: '2026-12-10T10:00:00Z',
  status: 'STORED',
  location: null,
  geofence: null,
}

const SAMPLE_SPECS: InspectionCriterionSpecRead[] = [
  {
    criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
    name: 'Surface Finish & Edge Joints',
    description: 'Check visible asphalt finish and seam transitions.',
    verification_method: 'VISUAL',
    required_evidence_type: 'PHOTOGRAPH',
  },
  {
    criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_THICKNESS_CORE',
    name: 'Compacted Pavement Thickness Core',
    description: 'Verify asphalt thickness via core measurement.',
    verification_method: 'INSTRUMENT_OR_DOCUMENT',
    required_evidence_type: 'DOCUMENT_CERTIFICATE',
  },
  {
    criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.TIMESTAMP_INTEGRITY',
    name: 'Evidence Timestamp & Checksum Match',
    description: 'Deterministic backend timestamp and SHA-256 verification.',
    verification_method: 'DETERMINISTIC',
    required_evidence_type: 'SYSTEM_TELEMETRY',
  },
]

const COMPLETED_FINDING_1: AIFindingRead = {
  id: 'ai-find-1',
  evidence_id: EV_ID,
  evaluation_sequence: 1,
  request_id: 'corr-1',
  status: 'COMPLETED',
  is_advisory: true,
  provider_id: 'test_mock_provider',
  model_name: 'test-mock-clef-v1',
  model_version: null,
  preprocessing_version: 'ai-prep-v1',
  policy_version: '2026-12-v1',
  prompt_version: 'clef-prompt-v1',
  evidence_sha256: 'a'.repeat(64),
  latency_ms: 85,
  usage: { input_tokens: 420, output_tokens: 0, total_tokens: 420, estimated_cost_usd: null },
  criterion_findings: [
    {
      criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
      outcome: 'VISIBLE_ISSUE',
      confidence: 0.78,
      outcome_probabilities: {
        VISIBLY_SATISFIED: 0.12,
        VISIBLE_ISSUE: 0.78,
        INCONCLUSIVE: 0.06,
        INSUFFICIENT_EVIDENCE: 0.04,
      },
      explanation: null,
    },
  ],
  error_code: null,
  error_message: null,
  started_at: '2026-12-10T10:05:00Z',
  completed_at: '2026-12-10T10:05:01Z',
  created_at: '2026-12-10T10:05:00Z',
}

const COMPLETED_FINDING_2: AIFindingRead = {
  ...COMPLETED_FINDING_1,
  id: 'ai-find-2',
  evaluation_sequence: 2,
  request_id: 'corr-2',
  latency_ms: 64,
  criterion_findings: [
    {
      criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
      outcome: 'VISIBLY_SATISFIED',
      confidence: null,
      outcome_probabilities: null,
      explanation: null,
    },
  ],
  started_at: '2026-12-10T10:10:00Z',
  completed_at: '2026-12-10T10:10:01Z',
  created_at: '2026-12-10T10:10:00Z',
}

const FAILED_FINDING: AIFindingRead = {
  ...COMPLETED_FINDING_1,
  id: 'ai-find-fail',
  evaluation_sequence: 3,
  status: 'FAILED',
  latency_ms: null,
  usage: null,
  criterion_findings: [],
  error_code: 'vision_timeout',
  error_message: 'Timed out waiting for provider response.',
}

const PENDING_FINDING: AIFindingRead = {
  ...COMPLETED_FINDING_1,
  id: 'ai-find-pending',
  evaluation_sequence: 1,
  status: 'PENDING',
  latency_ms: null,
  usage: null,
  criterion_findings: [],
  completed_at: null,
}

function makeHistory(overrides: Partial<AIScreeningHistoryResponse> = {}): AIScreeningHistoryResponse {
  return {
    is_advisory: true,
    advisory_notice: 'AI ADVISORY - NON-BINDING.',
    ai_inspection_enabled: true,
    activity_code: 'ROAD_RESTORATION',
    requirement_code: 'COMPLETED_SURFACE',
    criterion_catalog_supported: true,
    criteria_specs: SAMPLE_SPECS,
    evidence_id: EV_ID,
    work_package_id: WP_ID,
    latest_finding: null,
    findings: [],
    ...overrides,
  }
}

describe('AIScreeningPanel & Inspector UI separation', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders completed visual findings, non-visual criteria distinction, history switching, and omits absent fields', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        latest_finding: COMPLETED_FINDING_2,
        findings: [COMPLETED_FINDING_1, COMPLETED_FINDING_2],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
          requirementLabel="Completed Surface"
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Surface Finish & Edge Joints')).toBeInTheDocument()
    expect(screen.getByText('AI Visual Screening')).toBeInTheDocument()
    expect(screen.getByText('Advisory only')).toBeInTheDocument()
    expect(
      screen.getByText(
        /AI findings are advisory\. Verify the original evidence before making an inspection decision\./i,
      ),
    ).toBeInTheDocument()

    // Default plain-language view hides raw IDs, scores, and execution metadata
    expect(screen.getAllByText(/No visible issue detected/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText(/Execution ID:/i)).not.toBeVisible()
    expect(screen.queryByText(/Model confidence/i)).not.toBeInTheDocument()

    // Non-visual & deterministic criteria are separated and clearly labelled Not checked
    expect(screen.getByText('Additional Verification Required')).toBeInTheDocument()
    expect(screen.getByText('Not checked by photo AI')).toBeInTheDocument()
    expect(screen.getByText('Compacted Pavement Thickness Core')).toBeInTheDocument()
    expect(screen.getByText('Evidence Timestamp & Checksum Match')).toBeInTheDocument()
    expect(screen.getAllByText('Not checked')).toHaveLength(2)

    // Progressive disclosure: expand Technical details for scores, raw IDs, and screening history
    fireEvent.click(screen.getByText('Technical details'))
    expect(screen.getByText('Screening history (2)')).toBeInTheDocument()
    expect(screen.getAllByText('#2 · COMPLETED').length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText(/Provider score:/i)).not.toBeInTheDocument()

    // Switch to earlier run #1 -> plain-language summary updates and raw score is inside Technical details
    fireEvent.click(screen.getByRole('button', { name: 'View #1' }))
    expect(await screen.findByText(/Viewing earlier screening run \(#1\)/i)).toBeInTheDocument()
    expect(screen.getAllByText('Potential issue detected').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Provider score: 78\.0%/i)).toBeInTheDocument()
    expect(screen.getByText(/Distribution:/i)).toBeInTheDocument()
  })

  it('handles PENDING, FAILED + Retry, and disabled AI feature flag without fabricating findings', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const historySpy = vi
      .spyOn(workPackageApi, 'getEvidenceAIScreeningHistory')
      .mockResolvedValueOnce(
        makeHistory({
          latest_finding: PENDING_FINDING,
          findings: [PENDING_FINDING],
        }),
      )
      .mockResolvedValueOnce(
        makeHistory({
          latest_finding: FAILED_FINDING,
          findings: [FAILED_FINDING],
        }),
      )
      .mockResolvedValueOnce(
        makeHistory({
          latest_finding: COMPLETED_FINDING_2,
          findings: [FAILED_FINDING, COMPLETED_FINDING_2],
        }),
      )

    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Screening in progress')).toBeInTheDocument()
    expect(
      screen.getByText(/Incomplete runs are never treated as clear/i),
    ).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'AI screening findings' })).not.toBeInTheDocument()

    // Simulate switching/reloading into FAILED state and retrying
    await qc.invalidateQueries({ queryKey: ['evidence-ai-screening', PROJECT_ID, EV_ID] })
    expect(await screen.findByText('Screening incomplete')).toBeInTheDocument()
    expect(
      screen.getByText('Timed out waiting for provider response.'),
    ).toBeInTheDocument()
    // Error code lives inside collapsed Technical details, not default view
    expect(screen.queryByText('vision_timeout')).not.toBeVisible()
    fireEvent.click(screen.getByText('Technical details'))
    expect(screen.getByText('vision_timeout')).toBeVisible()

    const triggerDeferred: { resolve?: (val: AIScreeningExecutionResponse) => void } = {}
    const triggerSpy = vi.spyOn(workPackageApi, 'triggerEvidenceAIScreening').mockImplementation(
      () =>
        new Promise<AIScreeningExecutionResponse>((resolve) => {
          triggerDeferred.resolve = resolve
        }),
    )

    const retryBtn = screen.getByRole('button', { name: 'Retry screening' })
    fireEvent.click(retryBtn)

    await waitFor(() =>
      expect(screen.getByText('Screening in progress')).toBeInTheDocument(),
    )
    expect(triggerSpy).toHaveBeenCalledTimes(1)
    expect(triggerSpy).toHaveBeenCalledWith(PROJECT_ID, EV_ID, undefined)

    triggerDeferred.resolve?.({
      is_advisory: true,
      advisory_notice: 'AI ADVISORY',
      ai_inspection_enabled: true,
      activity_code: 'ROAD_RESTORATION',
      requirement_code: 'COMPLETED_SURFACE',
      criterion_catalog_supported: true,
      criteria_specs: SAMPLE_SPECS,
      evidence_id: EV_ID,
      work_package_id: WP_ID,
      finding: COMPLETED_FINDING_2,
    })

    expect((await screen.findAllByText('#2 · COMPLETED')).length).toBeGreaterThanOrEqual(1)
    expect(historySpy).toHaveBeenCalled()

    // AI disabled hides trigger cleanly without error alarm or spinner
    historySpy.mockResolvedValueOnce(
      makeHistory({
        ai_inspection_enabled: false,
        criterion_catalog_supported: false,
      }),
    )
    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={{ ...SAMPLE_EVIDENCE, id: 'ev-disabled' }}
        />
      </QueryClientProvider>,
    )
    expect(
      await screen.findByText('AI screening unavailable for this project'),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Continue reviewing the original photograph directly/i),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Start screening|Retry screening|Re-screen photo/i })).not.toBeInTheDocument()
  })

  it('hides Run AI Screening for contractor roles & archived projects, and leaves human inspection independent on failure', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_inspection_enabled: false,
        latest_finding: FAILED_FINDING,
        findings: [FAILED_FINDING],
      }),
    )

    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="FIELD_ENGINEER"
          evidence={SAMPLE_EVIDENCE}
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('AI Visual Screening')).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /Start screening|Retry screening|Re-screen photo/i }),
    ).not.toBeInTheDocument()

    // Full HumanInspectionPanel remains operational even when AI screening failed/disabled
    const wpInspect: WorkPackageRead = {
      id: WP_ID,
      project_id: PROJECT_ID,
      contractor_id: 'ctr-1',
      contractor_name: 'Contractor A',
      work_zone_id: 'wz-1',
      work_zone_name: 'Zone A',
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      assigned_engineer_id: 'fe-1',
      title: 'Restore Road Surface',
      description: null,
      status: 'UNDER_INSPECTION',
      planned_start_at: '2026-12-10T08:00:00Z',
      planned_end_at: '2026-12-10T18:00:00Z',
      created_by: 'pa-1',
      created_at: '2026-12-09T08:00:00Z',
      updated_at: '2026-12-10T08:00:00Z',
    }
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: 'act-1',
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
      items: [
        {
          requirement_id: 'req-1',
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          description: null,
          photo_guidance: null,
          scope: 'GLOBAL',
          overrides_global: false,
          is_required: true,
          display_order: 1,
          is_satisfied: true,
          evidence_count: 1,
          evidence_items: [SAMPLE_EVIDENCE],
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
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
          submitted_by: 'fe-1',
          submitted_at: '2026-12-10T10:00:00Z',
          evidence_items: [
            {
              ...SAMPLE_EVIDENCE,
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )
    vi.spyOn(workZoneApi, 'get').mockRejectedValue(new ApiError(404, 'NOT_FOUND', 'No zone'))

    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={wpInspect}
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('HUMAN INSPECTION DECISION')).toBeInTheDocument()
    expect(screen.getByText('AI Visual Screening')).toBeInTheDocument()
    expect(await screen.findByText('Location & Geofence Verification')).toBeInTheDocument()
    expect(screen.getByText('Separate from AI')).toBeInTheDocument()
    expect(screen.getByText('Location not provided')).toBeInTheDocument()
    expect(
      await screen.findByText('AI screening unavailable for this project'),
    ).toBeInTheDocument()
    // Historical diagnostic code stays tucked inside collapsed Technical details
    expect(screen.queryByText('vision_timeout')).not.toBeVisible()
    fireEvent.click(screen.getByText('Technical details'))
    expect(await screen.findByText('vision_timeout')).toBeVisible()
    const decideBtn = screen.getByRole('button', { name: /Record Inspection Decision/i })
    expect(decideBtn).toBeDisabled()
    fireEvent.click(screen.getByRole('radio', { name: /Accept completed work/i }))
    expect(decideBtn).toBeEnabled()
  })

  it('renders INCONCLUSIVE, INSUFFICIENT_EVIDENCE, 503 disabled error, 403 error, and hides Run on ARCHIVED project', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const findingInconclusive: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-inc',
      evaluation_sequence: 1,
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
          outcome: 'INCONCLUSIVE',
          confidence: 0.41,
          outcome_probabilities: null,
          explanation: null,
        },
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.EXTRA_CHECK',
          outcome: 'INSUFFICIENT_EVIDENCE',
          confidence: null,
          outcome_probabilities: null,
          explanation: null,
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_inspection_enabled: true,
        latest_finding: findingInconclusive,
        findings: [findingInconclusive],
      }),
    )
    vi.spyOn(workPackageApi, 'triggerEvidenceAIScreening').mockRejectedValueOnce(
      new ApiError(
        503,
        'AI_INSPECTION_DISABLED',
        'Advisory AI visual inspection screening is currently disabled.',
      ),
    )

    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="PROJECT_ADMINISTRATOR"
          evidence={SAMPLE_EVIDENCE}
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Unable to determine')).toBeInTheDocument()
    expect(screen.getByText('Insufficient visual evidence')).toBeInTheDocument()

    // Completed screening hides prominent trigger; quiet Re-screen lives inside Technical details
    expect(screen.queryByRole('button', { name: 'Run AI Screening' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByText('Technical details'))
    // Click Re-screen photo -> 503 AI_INSPECTION_DISABLED surfaces cleanly & removes trigger
    fireEvent.click(screen.getByRole('button', { name: 'Re-screen photo' }))
    expect(
      await screen.findByText('AI screening unavailable for this project'),
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /Start screening|Retry screening|Re-screen photo/i }),
    ).not.toBeInTheDocument()

    // Archived project hides screening trigger even for QUALITY_INSPECTOR
    rerender(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive={false}
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
        />
      </QueryClientProvider>,
    )
    expect(
      screen.queryByRole('button', { name: /Start screening|Retry screening|Re-screen photo/i }),
    ).not.toBeInTheDocument()
  })

  it('replaces the evidence preview <img> element when switching slides without retaining stale bitmaps', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const secondEvidence: EvidenceItemRead = {
      ...SAMPLE_EVIDENCE,
      id: 'ev-ai-2',
      original_filename: 'road-pothole-second.png',
      sha256: 'b'.repeat(64),
    }
    const wpInspect: WorkPackageRead = {
      id: WP_ID,
      project_id: PROJECT_ID,
      contractor_id: 'ctr-1',
      contractor_name: 'Contractor A',
      work_zone_id: 'wz-1',
      work_zone_name: 'Zone A',
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      assigned_engineer_id: 'fe-1',
      title: 'Overlay Section B',
      description: null,
      status: 'UNDER_INSPECTION',
      planned_start_at: '2026-12-10T08:00:00Z',
      planned_end_at: '2026-12-10T18:00:00Z',
      created_by: 'pa-1',
      created_at: '2026-12-09T08:00:00Z',
      updated_at: '2026-12-10T08:00:00Z',
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({ ai_inspection_enabled: false }),
    )
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: 'act-1',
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
      items: [
        {
          requirement_id: 'req-1',
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          description: null,
          photo_guidance: null,
          scope: 'GLOBAL',
          overrides_global: false,
          is_required: true,
          display_order: 1,
          is_satisfied: true,
          evidence_count: 2,
          evidence_items: [SAMPLE_EVIDENCE, secondEvidence],
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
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
          submitted_by: 'fe-1',
          submitted_at: '2026-12-10T10:00:00Z',
          evidence_items: [
            {
              ...SAMPLE_EVIDENCE,
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
            },
            {
              ...secondEvidence,
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })
    vi.spyOn(workZoneApi, 'get').mockRejectedValue(new ApiError(404, 'NOT_FOUND', 'No zone'))

    let urlCounter = 0
    vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:mock-evidence-${++urlCounter}`)
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})

    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockImplementation(
      async (_pid: string, evidenceId: string) => {
        if (evidenceId === 'ev-ai-2') {
          await new Promise((resolve) => setTimeout(resolve, 25))
        }
        return new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' })
      },
    )

    render(
      <QueryClientProvider client={qc}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={wpInspect}
        />
      </QueryClientProvider>,
    )

    const firstImg = await screen.findByAltText('Completed Surface: road-surface.jpg')
    expect(firstImg).toHaveAttribute('src', 'blob:mock-evidence-1')

    fireEvent.click(screen.getByRole('button', { name: 'Next photo' }))

    // Immediately upon switching slides, the previous <img> node is unmounted (not kept stale)
    await waitFor(() => {
      expect(screen.queryByAltText('Completed Surface: road-surface.jpg')).not.toBeInTheDocument()
    })

    const secondImg = await screen.findByAltText('Completed Surface: road-pothole-second.png')
    expect(secondImg).not.toBe(firstImg)
    expect(secondImg).toHaveAttribute('src', 'blob:mock-evidence-2')
  })

  it('renders separate multi-criterion outcomes, distinct meaning hints across all 5 outcomes, and legacy v1 findings', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const v2MultiSpecs: InspectionCriterionSpecRead[] = [
      {
        criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES',
        name: 'Visible Perimeter Barriers & Cones',
        description: 'Temporary safety barricades or cones separate walkways and traffic.',
        verification_method: 'VISUAL',
        required_evidence_type: 'PHOTOGRAPH',
      },
      {
        criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING',
        name: 'Visible Trench Wall Shoring or Benching',
        description: 'Trench box shields or shoring panels installed inside open cut.',
        verification_method: 'VISUAL',
        required_evidence_type: 'PHOTOGRAPH',
      },
      {
        criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK',
        name: 'Visible Excavated Spoil Edge Placement',
        description: 'Spoil kept away from unsupported rim.',
        verification_method: 'VISUAL',
        required_evidence_type: 'PHOTOGRAPH',
      },
      {
        criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE',
        name: 'Visible Excavation Hazard Signage or Caution Tape',
        description: 'Hazard signage or tape displayed along active zone.',
        verification_method: 'VISUAL',
        required_evidence_type: 'PHOTOGRAPH',
      },
      {
        criterion_id: 'ROAD_CUTTING.TRENCH_COMPLETION.EXACT_DEPTH_MEASUREMENT',
        name: 'Exact Subsurface Trench Depth Compliance',
        description: 'Physical depth gauge measurement.',
        verification_method: 'INSTRUMENT_OR_DOCUMENT',
        required_evidence_type: 'FIELD_INSTRUMENT_RECORD',
      },
    ]

    const multiFindingV2: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-v2-multi',
      evaluation_sequence: 2,
      policy_version: '2026-12-v2',
      criterion_findings: [
        {
          criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES',
          outcome: 'VISIBLY_SATISFIED',
          confidence: 0.72,
          outcome_probabilities: null,
          explanation: null,
        },
        {
          criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.69,
          outcome_probabilities: null,
          explanation: null,
        },
        {
          criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK',
          outcome: 'INCONCLUSIVE',
          confidence: 0.35,
          outcome_probabilities: null,
          explanation: null,
        },
        {
          criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE',
          outcome: 'INSUFFICIENT_EVIDENCE',
          confidence: 0.41,
          outcome_probabilities: null,
          explanation: null,
        },
      ],
    }

    const legacyFindingV1: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-v1-legacy',
      evaluation_sequence: 1,
      policy_version: '2026-12-v1',
      criterion_findings: [
        {
          criterion_id: 'ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.44,
          outcome_probabilities: null,
          explanation: null,
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_inspection_enabled: false,
        activity_code: 'ROAD_CUTTING',
        requirement_code: 'ACTIVE_EXCAVATION_SAFETY',
        criteria_specs: v2MultiSpecs,
        latest_finding: multiFindingV2,
        findings: [legacyFindingV1, multiFindingV2],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="ACTIVE_EXCAVATION_SAFETY"
        />
      </QueryClientProvider>,
    )

    expect((await screen.findAllByText(/No visible issue detected/i)).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/Potential issue/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Unable to determine')).toBeInTheDocument()
    expect(screen.getByText('Insufficient visual evidence')).toBeInTheDocument()
    expect(screen.getByText('Not checked')).toBeInTheDocument()
    expect(screen.getAllByText('No detailed explanation returned')).toHaveLength(3)
    expect(
      screen.queryByText(/obscured, cropped, or not visible in this photograph/i),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByText(/photo is ambiguous for this check/i),
    ).not.toBeInTheDocument()

    // Switch to historical v1 run inside Technical details -> legacy combined criterion ID humanizes gracefully
    fireEvent.click(screen.getByText('Technical details'))
    fireEvent.click(screen.getByRole('button', { name: 'View #1' }))
    expect(
      await screen.findByText('Barriers And Shoring'),
    ).toBeInTheDocument()
    expect(screen.getByText(/2026-12-v1/i)).toBeVisible()
  })

  it('displays normalized Gemini Decision 2 findings alongside historical Cloudflare Clef runs without provider-specific UI code', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const cloudflareRun: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-cf-run-1',
      evaluation_sequence: 1,
      provider_id: 'cloudflare_workers_ai',
      model_name: '@cf/cloudflare/clef-flash',
      policy_version: '2026-12-v2',
      latency_ms: 740,
      usage: { input_tokens: 1490, output_tokens: 0, total_tokens: 1490, estimated_cost_usd: null },
    }
    const geminiRun: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-gem-run-2',
      evaluation_sequence: 2,
      provider_id: 'google_gemini',
      model_name: 'gemini-decision-2',
      policy_version: '2026-12-v2',
      prompt_version: 'gemini-decision-prompt-v2',
      latency_ms: 480,
      usage: { input_tokens: 640, output_tokens: 0, total_tokens: 640, estimated_cost_usd: null },
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
          outcome: 'VISIBLY_SATISFIED',
          confidence: 0.91,
          outcome_probabilities: {
            VISIBLY_SATISFIED: 0.91,
            VISIBLE_ISSUE: 0.05,
            INCONCLUSIVE: 0.02,
            INSUFFICIENT_EVIDENCE: 0.02,
          },
          explanation: null,
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_inspection_enabled: false,
        latest_finding: geminiRun,
        findings: [cloudflareRun, geminiRun],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Surface Finish & Edge Joints')).toBeInTheDocument()
    expect(screen.getAllByText('No visible issue detected').length).toBeGreaterThanOrEqual(1)
    // Provider ID, model name, and uncalibrated score are hidden in default view
    for (const el of screen.queryAllByText(/google_gemini/i)) {
      expect(el).not.toBeVisible()
    }
    for (const el of screen.queryAllByText(/91\.0%/i)) {
      expect(el).not.toBeVisible()
    }
    // Expanding Technical details exposes normalized provider metadata and historical Cloudflare run
    fireEvent.click(screen.getByText('Technical details'))
    expect(screen.getByText(/Google Gemini Decision 2 \(gemini-decision-2\)/i)).toBeVisible()
    expect(screen.getAllByText(/91\.0%/i).length).toBeGreaterThanOrEqual(1)

    // Historical Cloudflare run remains switchable and readable
    fireEvent.click(screen.getByRole('button', { name: 'View #1' }))
    expect(await screen.findByText(/Cloudflare Workers AI \(@cf\/cloudflare\/clef-flash\)/i)).toBeVisible()
  })

  it('integrates AI screening status badges and inline panel inside EvidenceChecklistPanel with strict RBAC and Re-screen semantics', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wp: WorkPackageRead = {
      id: WP_ID,
      project_id: PROJECT_ID,
      contractor_id: 'ctr-1',
      contractor_name: 'Contractor A',
      work_zone_id: 'wz-1',
      work_zone_name: 'Zone A',
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      assigned_engineer_id: 'fe-user-1',
      title: 'Restore Road Surface',
      description: null,
      status: 'UNDER_INSPECTION',
      planned_start_at: '2026-12-10T08:00:00Z',
      planned_end_at: '2026-12-10T18:00:00Z',
      created_by: 'pa-1',
      created_at: '2026-12-09T10:00:00Z',
      updated_at: '2026-12-10T10:00:00Z',
    }

    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: 'act-1',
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
      items: [
        {
          requirement_id: 'req-1',
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          description: 'Surface photograph',
          photo_guidance: 'Full width photo',
          scope: 'GLOBAL',
          overrides_global: false,
          is_required: true,
          display_order: 1,
          evidence_count: 1,
          is_satisfied: true,
          evidence_items: [SAMPLE_EVIDENCE],
        },
      ],
    })

    const summarySpy = vi
      .spyOn(workPackageApi, 'getWorkPackageAIScreeningSummary')
      .mockResolvedValue({
        is_advisory: true,
        advisory_notice: 'AI ADVISORY - NON-BINDING.',
        ai_inspection_enabled: true,
        active_provider_id: 'google_gemini',
        active_model_name: 'gemini-decision-2',
        work_package_id: WP_ID,
        has_pending_runs: false,
        items: [
          {
            evidence_id: EV_ID,
            submission_id: 'sub-1',
            requirement_id: 'req-1',
            activity_code: 'ROAD_RESTORATION',
            requirement_code: 'COMPLETED_SURFACE',
            criterion_catalog_supported: true,
            has_visual_criteria: true,
            has_non_visual_criteria: true,
            run_count: 1,
            latest_finding: {
              ...COMPLETED_FINDING_1,
              provider_id: 'google_gemini',
              model_name: 'gemini-decision-2',
            },
          },
        ],
      })

    const historySpy = vi
      .spyOn(workPackageApi, 'getEvidenceAIScreeningHistory')
      .mockResolvedValue(
        makeHistory({
          active_provider_id: 'google_gemini',
          active_model_name: 'gemini-decision-2',
          latest_finding: {
            ...COMPLETED_FINDING_1,
            provider_id: 'google_gemini',
            model_name: 'gemini-decision-2',
          },
          findings: [
            {
              ...COMPLETED_FINDING_1,
              provider_id: 'google_gemini',
              model_name: 'gemini-decision-2',
            },
          ],
        }),
      )

    const triggerSpy = vi
      .spyOn(workPackageApi, 'triggerEvidenceAIScreening')
      .mockResolvedValue({
        is_advisory: true,
        advisory_notice: 'AI ADVISORY - NON-BINDING.',
        ai_inspection_enabled: true,
        active_provider_id: 'google_gemini',
        active_model_name: 'gemini-decision-2',
        activity_code: 'ROAD_RESTORATION',
        requirement_code: 'COMPLETED_SURFACE',
        criterion_catalog_supported: true,
        criteria_specs: SAMPLE_SPECS,
        evidence_id: EV_ID,
        work_package_id: WP_ID,
        execution_reused: false,
        finding: COMPLETED_FINDING_2,
      })

    // First mount as FIELD_ENGINEER: sees AI Advisory badge & read-only details, no trigger button
    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <EvidenceChecklistPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="FIELD_ENGINEER"
          currentUserId="fe-user-1"
          selectedWorkPackage={wp}
          hidePackageHeader
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('1 potential issue detected')).toBeInTheDocument()
    // Zero per-evidence history calls until expanded
    expect(summarySpy).toHaveBeenCalledTimes(1)
    expect(historySpy).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'AI screening' }))
    expect(await screen.findByText('Surface Finish & Edge Joints')).toBeInTheDocument()
    expect(screen.getByText('AI Visual Screening')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Start screening|Retry screening|Re-screen photo/i })).not.toBeInTheDocument()

    // Expand AI Screening's Technical details (last summary) to verify provider-specific score note
    const techSummaries = screen.getAllByText('Technical details')
    fireEvent.click(techSummaries[techSummaries.length - 1])
    expect(screen.getByText(/Provider choice probability \(uncalibrated/i)).toBeVisible()

    // Switch role to QUALITY_INSPECTOR -> quiet Re-screen photo inside Technical details triggers manual re-screen
    rerender(
      <QueryClientProvider client={qc}>
        <EvidenceChecklistPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          currentUserId="qi-user-1"
          selectedWorkPackage={wp}
          hidePackageHeader
        />
      </QueryClientProvider>,
    )

    const rescreenBtn = await screen.findByRole('button', { name: 'Re-screen photo' })
    fireEvent.click(rescreenBtn)
    await waitFor(() => expect(triggerSpy).toHaveBeenCalledWith(PROJECT_ID, EV_ID, undefined))
  })

  it('never fabricates generic fallback explanations when provider returns null, and shows honest missing-explanation state with separate criterion guide', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const geminiNullFinding: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      provider_id: 'google_gemini',
      model_name: 'gemini-decision-2',
      prompt_version: 'gemini-decision-prompt-v3',
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.87,
          outcome_probabilities: {
            VISIBLY_SATISFIED: 0.05,
            VISIBLE_ISSUE: 0.87,
            INCONCLUSIVE: 0.04,
            INSUFFICIENT_EVIDENCE: 0.04,
          },
          explanation: null,
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        criteria_specs: [
          {
            ...SAMPLE_SPECS[0],
            inspection_guidance: 'Inspect tie-in joints only when clearly visible in frame.',
          },
          SAMPLE_SPECS[1],
          SAMPLE_SPECS[2],
        ],
        latest_finding: geminiNullFinding,
        findings: [geminiNullFinding],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
          requirementLabel="Completed Surface"
        />
      </QueryClientProvider>,
    )

    expect(
      await screen.findByText(/Outcome only — no photo-specific observation returned\./i),
    ).toBeInTheDocument()
    expect(
      screen.queryByText(/A possible visible concern was flagged/i),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByText(/No visible concern was spotted/i),
    ).not.toBeInTheDocument()
    // Criterion guide lives inside collapsed progressive-disclosure Details
    expect(screen.queryByText(/Criterion guide:/i)).not.toBeVisible()
    fireEvent.click(screen.getByText('Details'))
    expect(screen.getByText(/Criterion guide:/i)).toBeVisible()
    expect(
      screen.getByText(/Inspect tie-in joints only when clearly visible in frame\./i),
    ).toBeVisible()
    // Prompt version stays inside Technical details
    expect(screen.queryByText('gemini-decision-prompt-v3')).not.toBeVisible()
    fireEvent.click(screen.getByText('Technical details'))
    expect(screen.getByText('gemini-decision-prompt-v3')).toBeVisible()
  })

  it('renders distinct structured observations, reasons, suggested checks, limitations, and INCONCLUSIVE as Unable to assess', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const richFinding: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-rich',
      provider_id: 'custom_structured_provider',
      model_name: 'structured-vision-v1',
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY',
          criterion_name: 'Visible Surface Absence of Potholes & Cracks',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.91,
          outcome_probabilities: null,
          explanation: 'Surface void visible near the left wheel track.',
          visual_observation: 'Circular asphalt cavity along the lower-left edge of the patch.',
          reason_flagged: 'Visible cavity conflicts with an intact wearing course.',
          evidence_refs: ['img-1'],
          suggested_inspection_focus: 'Measure depression depth and inspect edge raveling.',
          uncertainty_or_limitation: 'Cannot assess subsurface compaction from a photo.',
        },
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS',
          criterion_name: 'Visible Edge Flushness & Joint Sealing',
          outcome: 'INCONCLUSIVE',
          confidence: 0.45,
          outcome_probabilities: null,
          explanation: null,
          visual_observation: 'Heavy shadow obscures the eastern curb tie-in seam.',
          reason_flagged: null,
          evidence_refs: ['img-1'],
          suggested_inspection_focus: 'Capture a well-lit close-up of the tie-in seam.',
          uncertainty_or_limitation: 'Lighting shadow limits reliable visual assessment.',
        },
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION',
          criterion_name: 'Visible Completed Surface Coverage',
          outcome: 'INSUFFICIENT_EVIDENCE',
          confidence: 0.62,
          outcome_probabilities: null,
          explanation: null,
          visual_observation: null,
          reason_flagged: null,
          evidence_refs: null,
          suggested_inspection_focus: null,
          uncertainty_or_limitation: null,
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        latest_finding: richFinding,
        findings: [richFinding],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
          requirementLabel="Completed Surface"
        />
      </QueryClientProvider>,
    )

    expect(
      await screen.findByText('Visible Surface Absence of Potholes & Cracks'),
    ).toBeInTheDocument()
    // Default scannable view shows concise observation + suggested check directly
    expect(
      screen.getByText('Circular asphalt cavity along the lower-left edge of the patch.'),
    ).toBeVisible()
    expect(
      screen.getByText('Measure depression depth and inspect edge raveling.'),
    ).toBeVisible()
    expect(
      screen.getByText('Heavy shadow obscures the eastern curb tie-in seam.'),
    ).toBeVisible()
    expect(screen.getByText('Unable to determine')).toBeInTheDocument()
    expect(screen.getByText('Insufficient visual evidence')).toBeInTheDocument()
    // The 3rd finding had no narrative fields -> explicit missing-explanation text (not fabricated)
    expect(screen.getByText('No detailed explanation returned')).toBeInTheDocument()
    // Supporting detail (reason, additional interpretation, limitation) sits inside collapsed Details
    const firstDetailsToggle = screen.getAllByText('Details')[0]
    expect(
      screen.queryByText('Visible cavity conflicts with an intact wearing course.'),
    ).not.toBeVisible()
    fireEvent.click(firstDetailsToggle)
    expect(
      screen.getByText('Visible cavity conflicts with an intact wearing course.'),
    ).toBeVisible()
    expect(
      screen.getByText('Surface void visible near the left wheel track.'),
    ).toBeVisible()
    expect(
      screen.getByText('Cannot assess subsurface compaction from a photo.'),
    ).toBeVisible()
  })

  it('displays AI-03 disagreement warning, explanation status badges, and fallback attempts inside Technical details', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const ai03Finding: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-03',
      provider_id: 'google_gemini',
      model_name: 'gemini-decision-2',
      prompt_version: 'gemini-decision-prompt-v3',
      routing_metadata: {
        classification_provider_id: 'google_gemini',
        classification_model_name: 'gemini-decision-2',
        classification_prompt_version: 'gemini-decision-prompt-v3',
        classification_attempts: [
          {
            task_type: 'classification',
            provider_id: 'cloudflare_workers_ai',
            model_id: '@cf/cloudflare/clef-flash',
            attempt_number: 1,
            started_at: '2026-12-20T10:00:00Z',
            completed_at: '2026-12-20T10:00:01Z',
            success: false,
            failure_category: 'QUOTA_RPM_LIMITED',
            failover_triggered: true,
          },
          {
            task_type: 'classification',
            provider_id: 'google_gemini',
            model_id: 'gemini-decision-2',
            attempt_number: 2,
            started_at: '2026-12-20T10:00:01Z',
            completed_at: '2026-12-20T10:00:02Z',
            success: true,
          },
        ],
        explanation_status: 'COMPLETED',
        explanation_provider_id: 'google_gemini',
        explanation_model_name: 'gemini-3.1-flash-lite',
        explanation_prompt_version: 'gemini-explanation-prompt-v1',
        explanation_latency_ms: 420,
        explanation_attempts: [
          {
            task_type: 'explanation',
            provider_id: 'google_gemini',
            model_id: 'gemini-3.5-flash-lite',
            attempt_number: 1,
            started_at: '2026-12-20T10:00:02Z',
            completed_at: '2026-12-20T10:00:03Z',
            success: false,
            failure_category: 'QUOTA_RPD_EXHAUSTED',
            failover_triggered: true,
          },
          {
            task_type: 'explanation',
            provider_id: 'google_gemini',
            model_id: 'gemini-3.1-flash-lite',
            attempt_number: 2,
            started_at: '2026-12-20T10:00:03Z',
            completed_at: '2026-12-20T10:00:04Z',
            success: true,
          },
        ],
      },
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
          criterion_name: 'Surface Finish & Edge Joints',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.78,
          outcome_probabilities: null,
          explanation: null,
          visual_observation: 'Asphalt seam appears continuous across visible lane width.',
          reason_flagged: 'Classifier returned VISIBLE_ISSUE, but seam looks intact.',
          suggested_inspection_focus: 'Confirm full edge tie-in against original site photo.',
          uncertainty_or_limitation: 'Lighting prevents checking micro-cracking.',
          evidence_refs: ['img-1'],
          classification_consistency: 'CONTRADICTS_CLASSIFICATION',
          explanation_status: 'COMPLETED',
          explanation_provider_id: 'google_gemini',
          explanation_model_name: 'gemini-3.1-flash-lite',
          explanation_prompt_version: 'gemini-explanation-prompt-v1',
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_explanations_enabled: true,
        latest_finding: ai03Finding,
        findings: [ai03Finding],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
          requirementLabel="Completed Surface"
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Explanation completed')).toBeInTheDocument()
    expect(screen.getAllByText(/Potential issue/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Disagreement:/i)).toBeInTheDocument()
    expect(
      screen.getByText('Asphalt seam appears continuous across visible lane width.'),
    ).toBeVisible()
    // Full consistency & caveat sit inside collapsed Details
    expect(
      screen.queryByText(/This AI visual interpretation conflicts with the VISIBLE_ISSUE classification/i),
    ).not.toBeVisible()
    fireEvent.click(screen.getByText('Details'))
    expect(
      screen.getByText(/This AI visual interpretation conflicts with the VISIBLE_ISSUE classification/i),
    ).toBeVisible()
    expect(
      screen.getByText(
        /AI-generated visual interpretation — not confirmation of actual site conditions or the classifier's internal reasoning\./i,
      ),
    ).toBeVisible()
    expect(screen.queryByText('QUOTA_RPD_EXHAUSTED')).not.toBeVisible()

    fireEvent.click(screen.getByText('Technical details'))
    expect(screen.getByText('Model chain attempts (4)')).toBeVisible()
    expect(screen.getByText('QUOTA_RPM_LIMITED')).toBeVisible()
    expect(screen.getByText('QUOTA_RPD_EXHAUSTED')).toBeVisible()
    expect(screen.getAllByText(/gemini-3\.1-flash-lite/i).length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText(/Google Gemini \(gemini-3\.1-flash-lite\)/i)).toBeVisible()
  })

  it('shows All configured models temporarily unavailable without hiding classifier outcome', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const failedExpFinding: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-exp-down',
      routing_metadata: {
        explanation_status: 'ALL_MODELS_UNAVAILABLE',
        explanation_error_code: 'QUOTA_RPD_EXHAUSTED',
        explanation_error_message: 'Daily quota exhausted across configured models.',
        explanation_attempts: [],
      },
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.78,
          outcome_probabilities: null,
          explanation: null,
          explanation_status: 'ALL_MODELS_UNAVAILABLE',
          explanation_error_code: 'QUOTA_RPD_EXHAUSTED',
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_explanations_enabled: true,
        latest_finding: failedExpFinding,
        findings: [failedExpFinding],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
        />
      </QueryClientProvider>,
    )

    expect(
      await screen.findByText('All configured models temporarily unavailable'),
    ).toBeInTheDocument()
    expect(screen.getAllByText('Potential issue detected').length).toBeGreaterThanOrEqual(1)
    expect(
      screen.getByText(
        'Explanation unavailable — all configured models temporarily unavailable',
      ),
    ).toBeInTheDocument()
  })

  it('frames persisted live smoke-test finding bf5b7aff as AI visual interpretation and hides technical details by default', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const liveEvidence: EvidenceItemRead = {
      ...SAMPLE_EVIDENCE,
      id: '46b6d8b6-c291-48f1-9cb4-a463f19ac010',
      work_package_id: '690d31fb-852c-48ef-84a9-913900dc12dd',
      original_filename: '07_trench_missing_protection.png',
      content_type: 'image/png',
    }
    const persistedLiveFinding: AIFindingRead = {
      id: 'bf5b7aff-af6b-466d-b2c4-d65f3a75af07',
      evidence_id: '46b6d8b6-c291-48f1-9cb4-a463f19ac010',
      evaluation_sequence: 2,
      request_id: 'smoke-req-2',
      status: 'COMPLETED',
      is_advisory: true,
      provider_id: 'google_gemini',
      model_name: 'gemini-decision-2',
      model_version: null,
      preprocessing_version: 'ai-prep-v1',
      policy_version: '2026-12-v2',
      prompt_version: 'gemini-decision-prompt-v3',
      evidence_sha256: 'c'.repeat(64),
      latency_ms: 1615,
      usage: { input_tokens: 1811, output_tokens: 0, total_tokens: 1811, estimated_cost_usd: null },
      routing_metadata: {
        classification_provider_id: 'google_gemini',
        classification_model_name: 'gemini-decision-2',
        classification_prompt_version: 'gemini-decision-prompt-v3',
        classification_attempts: [
          {
            task_type: 'classification',
            provider_id: 'google_gemini',
            model_id: 'gemini-decision-2',
            attempt_number: 1,
            started_at: '2026-12-20T14:00:00Z',
            completed_at: '2026-12-20T14:00:02Z',
            success: true,
          },
        ],
        explanation_status: 'COMPLETED',
        explanation_provider_id: 'google_gemini',
        explanation_model_name: 'gemini-3.5-flash-lite',
        explanation_prompt_version: 'gemini-explanation-prompt-v1',
        explanation_latency_ms: 3584,
        explanation_attempts: [
          {
            task_type: 'explanation',
            provider_id: 'google_gemini',
            model_id: 'gemini-3.5-flash-lite',
            attempt_number: 1,
            started_at: '2026-12-20T14:00:02Z',
            completed_at: '2026-12-20T14:00:05Z',
            success: true,
          },
        ],
      },
      criterion_findings: [
        {
          criterion_id:
            'UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY',
          criterion_name: 'Warning Tape Visibility & Continuity',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.883477833195941,
          outcome_probabilities: null,
          explanation: null,
          visual_observation:
            'An open excavation trench runs alongside a paved sidewalk and a roadway, with excavated soil piled high beside it. A pipe or conduit is visible running along the bottom of portions of the open trench, but no warning tape is visible above or along the conduit alignment in img-1.',
          reason_flagged:
            'The classifier returned VISIBLE_ISSUE because warning tape is not visible above the exposed conduit alignment in the open trench.',
          evidence_refs: ['img-1'],
          suggested_inspection_focus:
            'Verify on site whether warning tape is present in unexcavated sections or needs to be laid directly above the conduit run prior to final backfilling.',
          uncertainty_or_limitation:
            'The angle and lighting only show parts of the open trench floor, and tape might be obscured or not yet installed.',
          classification_consistency: 'SUPPORTS_CLASSIFICATION',
          explanation_status: 'COMPLETED',
          explanation_provider_id: 'google_gemini',
          explanation_model_name: 'gemini-3.5-flash-lite',
          explanation_prompt_version: 'gemini-explanation-prompt-v1',
        },
      ],
      error_code: null,
      error_message: null,
      started_at: '2026-12-20T14:00:00Z',
      completed_at: '2026-12-20T14:00:05Z',
      created_at: '2026-12-20T14:00:00Z',
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        activity_code: 'UNDERGROUND_CABLE_INSTALLATION',
        requirement_code: 'WARNING_TAPE_LAYER',
        evidence_id: liveEvidence.id,
        work_package_id: liveEvidence.work_package_id,
        ai_explanations_enabled: true,
        criteria_specs: [
          {
            criterion_id:
              'UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY',
            name: 'Warning Tape Visibility & Continuity',
            description: 'Visible continuous warning tape above conduit before backfilling.',
            verification_method: 'VISUAL',
            required_evidence_type: 'PHOTOGRAPH',
          },
        ],
        latest_finding: persistedLiveFinding,
        findings: [persistedLiveFinding],
      }),
    )

    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId="d85161ca-1cb1-4c88-a729-3d62dfe021a2"
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={liveEvidence}
          requirementCode="WARNING_TAPE_LAYER"
          requirementLabel="Warning Tape Layer"
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Warning Tape Visibility & Continuity')).toBeInTheDocument()
    expect(screen.getAllByText(/Potential issue/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Explanation completed')).toBeInTheDocument()
    // Compact default view shows observation & suggested check directly; detail fields tucked under Details
    expect(screen.getByText(/Suggested check:/i)).toBeVisible()
    expect(screen.queryByText(/Why this may matter:/i)).not.toBeVisible()
    expect(screen.queryByText(/Uncertainty \/ limitation:/i)).not.toBeVisible()
    fireEvent.click(screen.getByText('Details'))
    expect(screen.getByText(/Why this may matter:/i)).toBeVisible()
    expect(screen.getByText(/Uncertainty \/ limitation:/i)).toBeVisible()
    expect(
      screen.getByText(
        /Consistent with the VISIBLE_ISSUE classification\. Consistency is not independent verification\./i,
      ),
    ).toBeVisible()
    expect(
      screen.getByText(
        /AI-generated visual interpretation — not confirmation of actual site conditions or the classifier's internal reasoning\./i,
      ),
    ).toBeVisible()

    // Scores, models, and prompt version remain inside collapsed Technical details
    const techDetailsEl = screen.getByText('Technical details').closest('details')
    expect(techDetailsEl).not.toHaveAttribute('open')
    expect(screen.queryByText(/Provider score: 88\.3%/i)).not.toBeVisible()
    expect(screen.queryByText('Model chain attempts (2)')).not.toBeVisible()

    fireEvent.click(screen.getByText('Technical details'))
    expect(techDetailsEl).toHaveAttribute('open')
    expect(screen.getByText(/Provider score: 88\.3%/i)).toBeVisible()
    expect(screen.getByText(/Google Gemini Decision 2 \(gemini-decision-2\)/i)).toBeVisible()
    expect(screen.getByText(/Google Gemini \(gemini-3\.5-flash-lite\)/i)).toBeVisible()
    expect(
      screen.getAllByText(/gemini-explanation-prompt-v1/i).some((el) => el.closest('details')?.open),
    ).toBe(true)
    expect(screen.getByText('Model chain attempts (2)')).toBeVisible()

    // Non-inspector roles never see screening trigger buttons
    rerender(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId="d85161ca-1cb1-4c88-a729-3d62dfe021a2"
          isProjectActive
          myRoleCode="FIELD_ENGINEER"
          evidence={liveEvidence}
          requirementCode="WARNING_TAPE_LAYER"
          requirementLabel="Warning Tape Layer"
        />
      </QueryClientProvider>,
    )
    expect(
      screen.queryByRole('button', { name: /Start screening|Retry screening|Re-screen photo/i }),
    ).not.toBeInTheDocument()
  })

  it('shows compact criterion summary and renders SKIPPED_SATISFIED cleanly without failure boilerplate', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const mixedFinding: AIFindingRead = {
      ...COMPLETED_FINDING_1,
      id: 'ai-find-mixed-summary',
      criterion_findings: [
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SAW_CUT_EDGES',
          criterion_name: 'Visible Pre-Restoration Saw-Cut & Tie-In Edges',
          outcome: 'VISIBLE_ISSUE',
          confidence: 0.84,
          outcome_probabilities: null,
          explanation: null,
          visual_observation:
            'Irregular asphalt edges appear around the damaged area; clean saw-cut boundaries are not evident.',
          suggested_inspection_focus: 'Verify repair boundaries and tie-in preparation on site.',
          explanation_status: 'COMPLETED',
        },
        {
          criterion_id: 'ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS',
          criterion_name: 'Surface Finish & Edge Joints',
          outcome: 'VISIBLY_SATISFIED',
          confidence: 0.92,
          outcome_probabilities: null,
          explanation: null,
          explanation_status: 'SKIPPED_SATISFIED',
        },
      ],
    }

    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_explanations_enabled: true,
        latest_finding: mixedFinding,
        findings: [mixedFinding],
      }),
    )

    render(
      <QueryClientProvider client={qc}>
        <AIScreeningPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          evidence={SAMPLE_EVIDENCE}
          requirementCode="COMPLETED_SURFACE"
        />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('1 potential issue · 2 criteria checked')).toBeInTheDocument()
    expect(screen.getByText('No visible issue detected.')).toBeVisible()
    // Must not show misleading failure or skipped-explanation warnings
    expect(screen.queryByText(/Explanation unavailable/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/No generative explanation was requested/i)).not.toBeInTheDocument()
  })

  it('keeps AI visual screening strictly separate from Location & Geofence Verification (OUTSIDE_ZONE never verified)', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const outsideEvidence: EvidenceItemRead = {
      ...SAMPLE_EVIDENCE,
      location: {
        id: 'loc-outside-1',
        evidence_id: EV_ID,
        capture_method: 'IN_APP_CAMERA',
        location_status: 'ACQUIRED',
        location_provenance: 'CAPTURE_TIME_DEVICE_FIX',
        latitude: 13.095,
        longitude: 80.285,
        accuracy_m: 12.0,
        location_acquired_at: '2026-12-10T10:00:00Z',
        photo_captured_at: '2026-12-10T10:00:00Z',
        timestamp_delta_ms: 0,
        created_at: '2026-12-10T10:00:00Z',
      },
      geofence: {
        id: 'gf-outside-1',
        evidence_id: EV_ID,
        work_zone_id: 'wz-1',
        work_zone_name: 'Corridor Alpha',
        evaluation_sequence: 1,
        geofence_status: 'OUTSIDE_ZONE',
        reason: 'Reported coordinates are outside the assigned work-zone boundary.',
        distance_to_boundary_m: 142.35,
        max_accuracy_threshold_m: 100.0,
        is_advisory: true,
        is_stale: false,
        stale_reason: null,
        trigger_source: 'UPLOAD',
        evaluated_at: '2026-12-10T10:00:01Z',
      },
    }
    const wpInspect: WorkPackageRead = {
      id: WP_ID,
      project_id: PROJECT_ID,
      contractor_id: 'ctr-1',
      contractor_name: 'Contractor A',
      work_zone_id: 'wz-1',
      work_zone_name: 'Corridor Alpha',
      activity_type_id: 'act-1',
      activity_code: 'ROAD_RESTORATION',
      activity_name: 'Road Restoration',
      assigned_engineer_id: 'fe-1',
      title: 'Restore Road Surface',
      description: null,
      status: 'UNDER_INSPECTION',
      planned_start_at: '2026-12-10T08:00:00Z',
      planned_end_at: '2026-12-10T18:00:00Z',
      created_by: 'pa-1',
      created_at: '2026-12-09T08:00:00Z',
      updated_at: '2026-12-10T08:00:00Z',
    }
    vi.spyOn(workPackageApi, 'getEvidenceAIScreeningHistory').mockResolvedValue(
      makeHistory({
        ai_inspection_enabled: true,
        latest_finding: COMPLETED_FINDING_2,
        findings: [COMPLETED_FINDING_2],
      }),
    )
    vi.spyOn(workPackageApi, 'getEvidenceChecklist').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      activity_type_id: 'act-1',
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
      items: [
        {
          requirement_id: 'req-1',
          code: 'COMPLETED_SURFACE',
          label: 'Completed Surface',
          description: null,
          photo_guidance: null,
          scope: 'GLOBAL',
          overrides_global: false,
          is_required: true,
          display_order: 1,
          is_satisfied: true,
          evidence_count: 1,
          evidence_items: [outsideEvidence],
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionDecisions').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      latest_decision: null,
      decisions: [],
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
          submitted_by: 'fe-1',
          submitted_at: '2026-12-10T10:00:00Z',
          evidence_items: [
            {
              ...outsideEvidence,
              requirement_code: 'COMPLETED_SURFACE',
              requirement_label: 'Completed Surface',
              is_required: true,
            },
          ],
          human_decision: null,
        },
      ],
    })
    vi.spyOn(workPackageApi, 'getInspectionTimeline').mockResolvedValue({
      work_package_id: WP_ID,
      project_id: PROJECT_ID,
      work_package_status: 'UNDER_INSPECTION',
      active_submission_id: 'sub-1',
      total_cycles: 1,
      timeline: [],
    })
    vi.spyOn(workPackageApi, 'downloadEvidenceContent').mockResolvedValue(
      new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' }),
    )
    vi.spyOn(workZoneApi, 'get').mockRejectedValue(new ApiError(404, 'NOT_FOUND', 'No zone'))

    render(
      <QueryClientProvider client={qc}>
        <HumanInspectionPanel
          projectId={PROJECT_ID}
          isProjectActive
          myRoleCode="QUALITY_INSPECTOR"
          selectedWorkPackage={wpInspect}
        />
      </QueryClientProvider>,
    )

    // AI visual check shows No visible issues detected, while separate location section clearly shows Outside assigned zone
    expect(await screen.findByText('No visible issues detected · 1 criterion checked')).toBeInTheDocument()
    const locSection = screen.getByLabelText('Location and geofence verification')
    expect(locSection).toHaveTextContent('Location & Geofence Verification')
    expect(locSection).toHaveTextContent('Separate from AI')
    expect(locSection).toHaveTextContent('Outside assigned zone')
    expect(locSection).toHaveTextContent('142.35 m')
    expect(locSection).not.toHaveTextContent('Within assigned zone')
  })
})
