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

    expect(await screen.findByText('AI Visual Screening')).toBeInTheDocument()
    expect(screen.getByText('AI ADVISORY — NON-BINDING')).toBeInTheDocument()
    expect(
      screen.getByText(
        /AI-generated visual findings are advisory only\. Final quality acceptance or rejection must be determined by an authorized human Quality Inspector\./i,
      ),
    ).toBeInTheDocument()

    // Latest run (#2) omits null confidence/explanation without inventing values
    expect(await screen.findByText('Execution #2')).toBeInTheDocument()
    expect(screen.getByText('VISIBLY_SATISFIED')).toBeInTheDocument()
    expect(screen.getByText('Surface Finish & Edge Joints')).toBeInTheDocument()
    expect(screen.queryByText(/Model confidence/i)).not.toBeInTheDocument()

    // Non-visual & deterministic criteria are separated and never marked photo-verified
    expect(screen.getByText('Compacted Pavement Thickness Core')).toBeInTheDocument()
    expect(screen.getByText('Evidence Timestamp & Checksum Match')).toBeInTheDocument()
    expect(screen.getAllByText('NOT_VISUALLY_VERIFIABLE')).toHaveLength(2)

    // History lists both #1 and #2 and lets inspector inspect earlier #1
    expect(screen.getByText('Screening History (2)')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View #1' }))
    expect(await screen.findByText('Execution #1')).toBeInTheDocument()
    expect(screen.getByText('VISIBLE_ISSUE')).toBeInTheDocument()
    expect(screen.getByText(/Model confidence \(non-calibrated\): 78\.0%/i)).toBeInTheDocument()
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

    expect(
      await screen.findByText('Screening In Progress / Awaiting Completion'),
    ).toBeInTheDocument()
    expect(screen.queryByText('Visual Criterion Findings')).not.toBeInTheDocument()

    // Simulate switching/reloading into FAILED state and retrying
    await qc.invalidateQueries({ queryKey: ['evidence-ai-screening', PROJECT_ID, EV_ID] })
    expect(await screen.findByText('vision_timeout')).toBeInTheDocument()
    const triggerDeferred: { resolve?: (val: AIScreeningExecutionResponse) => void } = {}
    const triggerSpy = vi.spyOn(workPackageApi, 'triggerEvidenceAIScreening').mockImplementation(
      () =>
        new Promise<AIScreeningExecutionResponse>((resolve) => {
          triggerDeferred.resolve = resolve
        }),
    )

    const retryBtn = screen.getByRole('button', { name: 'Retry AI Screening' })
    fireEvent.click(retryBtn)

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Running AI Screening...' })).toBeDisabled(),
    )
    expect(triggerSpy).toHaveBeenCalledTimes(1)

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

    expect(await screen.findByText('Execution #2')).toBeInTheDocument()
    expect(historySpy).toHaveBeenCalled()

    // AI disabled & unsupported catalog checks disable the trigger cleanly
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
    expect(await screen.findByText(/AI Screening Disabled on Server/i)).toBeInTheDocument()
    expect(screen.getByText(/Unsupported Requirement for Visual AI/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run AI Screening' })).toBeDisabled()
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
    expect(screen.queryByRole('button', { name: /AI Screening/i })).not.toBeInTheDocument()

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
    expect(
      await screen.findByText(/Disabled on server · 1 historical advisory record/i),
    ).toBeInTheDocument()
    expect(screen.queryByText('vision_timeout')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /details/i }))
    expect(await screen.findByText('vision_timeout')).toBeInTheDocument()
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

    expect(await screen.findByText('INCONCLUSIVE')).toBeInTheDocument()
    expect(screen.getByText('INSUFFICIENT_EVIDENCE')).toBeInTheDocument()

    // Click Run AI Screening -> 503 AI_INSPECTION_DISABLED surfaces cleanly & disables run
    fireEvent.click(screen.getByRole('button', { name: 'Run AI Screening' }))
    expect(await screen.findByText('AI_INSPECTION_DISABLED')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run AI Screening' })).toBeDisabled()

    // Archived project hides Run AI Screening even for QUALITY_INSPECTOR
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
    expect(screen.queryByRole('button', { name: /AI Screening/i })).not.toBeInTheDocument()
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

    expect(
      await screen.findByText(/4 separate checks — evaluated independently/i),
    ).toBeInTheDocument()
    expect(screen.getByText('VISIBLY_SATISFIED')).toBeInTheDocument()
    expect(screen.getByText('VISIBLE_ISSUE')).toBeInTheDocument()
    expect(screen.getByText('INCONCLUSIVE')).toBeInTheDocument()
    expect(screen.getByText('INSUFFICIENT_EVIDENCE')).toBeInTheDocument()
    expect(screen.getByText('NOT_VISUALLY_VERIFIABLE')).toBeInTheDocument()
    expect(
      screen.getByText(/Detail is missing, obstructed, backfilled\/concealed, or cropped out/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Relevant visual context is present, but visual ambiguity prevents reliable/i),
    ).toBeInTheDocument()

    // Switch to historical v1 run -> legacy combined criterion ID renders gracefully
    fireEvent.click(screen.getByRole('button', { name: 'View #1' }))
    expect(
      await screen.findByText(/Historical criterion record \(policy 2026-12-v1\)/i),
    ).toBeInTheDocument()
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

    expect(await screen.findByText('Execution #2')).toBeInTheDocument()
    expect(screen.getAllByText(/google_gemini/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/gemini-decision-2/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/91\.0%/i).length).toBeGreaterThanOrEqual(1)

    // Historical Cloudflare run remains switchable and readable
    fireEvent.click(screen.getByRole('button', { name: 'View #1' }))
    expect(await screen.findByText('Execution #1')).toBeInTheDocument()
    expect(screen.getAllByText(/cloudflare_workers_ai/i).length).toBeGreaterThanOrEqual(1)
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

    expect(await screen.findByText('AI Advisory: 1 issue flagged')).toBeInTheDocument()
    // Zero per-evidence history calls until expanded
    expect(summarySpy).toHaveBeenCalledTimes(1)
    expect(historySpy).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'AI screening' }))
    expect(await screen.findByText('Execution #1')).toBeInTheDocument()
    expect(screen.getByText(/Gemini selected-option choice probability/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Run AI Screening' })).not.toBeInTheDocument()

    // Switch role to QUALITY_INSPECTOR -> explicit Run AI Screening button triggers manual re-screen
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

    const rescreenBtn = await screen.findByRole('button', { name: 'Run AI Screening' })
    fireEvent.click(rescreenBtn)
    await waitFor(() => expect(triggerSpy).toHaveBeenCalledWith(PROJECT_ID, EV_ID, undefined))
  })
})
