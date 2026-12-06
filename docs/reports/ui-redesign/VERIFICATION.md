# InfraPulse redesign: implementation and verification

Phase 4 - Week 4. Working tree on main; no commit or push. Status: IMPLEMENTED, VERIFIED WITH LIMITATIONS. Photo-dependent live checks remain pending at the user's explicit request on 2026-12-06.

## Design and implementation
The authoritative [DESIGN.md](../../../DESIGN.md) defines Infrastructure Atlas: ink-blue labelled navigation, limestone canvas, white operational records, IBM Plex typography, numbered workflow sections, restrained semantic colours, and geographic context alongside work records. No invented metrics or decorative dashboards. Research and alternatives are documented there.

All requested presentation areas were updated: shell, login/profile, project list/detail, contractors/memberships, map overview/work zones, coordination/request/conflict/register/dependencies, evidence, human inspection and audit. Reusable native controls live in `frontend/src/components/ui/Primitives.tsx`: Button, Input, Select, Textarea, Dialog, Card, Badge, Alert and Table. Button variants replace 88 repeated static definitions; native props/refs and caller-owned lifecycle remain intact. Icon.tsx provides code-native icons. index.css owns semantic colour, spacing, radii, responsive layout and interaction styles. mapTheme.ts resolves CSS tokens with test fallbacks.

Routes, services, API types, query keys, authentication, permission checks and backend code were not changed. The initial static shell's sample project/date/drawer content was removed. Existing test files were not weakened or modified. AuthContext appears in git status but has no textual diff.

## Fixes discovered during real use
- Leaflet's imperative groups were removed during StrictMode cleanup but their refs retained detached groups. Cleanup resets refs and initial-fit state; a regression test asserts boundaries remain attached after effect replay and disappear on unmount. Live maps now show all three persisted boundaries.
- Cancelled drawing left a misleading captured-polygon notice. Mode reset clears it; verified live.
- Short table headings/statuses split mid-word. Desktop headers and badges now retain readable words; mobile labelled records remain intact.
- Geoman global-edit cleanup was invoked even when never enabled. It is now guarded using globalEditModeEnabled; regression assertion added. Some prior/nonfatal Leaflet listener warnings remained in the browser log; a warning was also observed during the final navigation pass, so a fully warning-free session is NOT claimed.

## Quality gates
| Command/check | Observed result |
|---|---|
| Baseline frontend gates | PASS: 60 tests / 13 files |
| npm run typecheck (after final code edit) | PASS |
| npm run lint (after final code edit) | PASS |
| npm test -- --run (before final cleanup guard) | PASS: 66 tests / 16 files, 46.49s |
| npm test -- --run (after final cleanup guard, browser active) | FAIL: 64 passed, 2 exceeded existing 5000ms timeout; AuthFlow and CoordinationPage execution test; 56.00s |
| Final unchanged-suite rerun | PASS: 66 tests / 16 files, 49.49s; no code/test/config changes between runs |
| npm run build (after final code edit) | PASS: 153 modules, 699ms; CSS79.81kB, JS986.73kB |
| git diff --check | PASS |
| Semantic text contrast | PASS: 14 pairs, minimum4.61:1; contrast-check.json |
| Backend pytest (earlier closeout; backend unchanged) | PASS: 90 tests, 1 warning, 48.01s |
| Backend Ruff | PASS |
| Backend Mypy | PASS: 95 source files |
| Existing seed-demo --dry-run | PASS: existing demo records reused; seeder made no writes |

No timeout, assertion, test or configuration was relaxed. The build retains its existing >500kB chunk warning. Alembic was not run: schema/migrations were untouched. Backend tests use the existing isolated test database fixtures. No backend gate was rerun after frontend-only refinements.

## Four-role live checks
| Role | Actual checks and outcome |
|---|---|
| Project Administrator | PASS: real project/contractor/membership records; membership role filter and editor open/close; zone selection, fit, polygon capture and native discard confirmation; active boundaries immutable; dependency blocker and administrator dependency controls; reservation tab and status filters; read-only evidence; audit filtering. No administrative changes committed. |
| Contractor Supervisor | PASS: two Alpha Civil packages, three project reservations; create-request form; compatible ROAD_CUTTING preview clear; ROAD_RESTORATION in the same zone/time produced ACTIVITY_INCOMPATIBILITY against Trench Excavation. All three conflict reasons, requested/existing IST windows, package identifiers and non-binding persistence label rendered. Focus Work Zone on Map invoked; conflict path stroke #A12E40 and dash 2 4 confirmed. No preview records persisted. No admin/dependency mutation or evidence-upload controls. |
| Field Engineer | PASS: two scoped packages; Start Work changed seeded Surface Reinstatement from READY_TO_START to IN_PROGRESS; Mark Work Completed changed it to EVIDENCE_PENDING. Three required photo inputs appeared. Upload buttons disabled without files; Submit for Inspection disabled at0/3. No supervisor/admin controls. |
| Quality Inspector | PASS: all three packages, read-only zone boundaries and evidence; no planning/execution/membership controls. No Record decision action before a valid inspection submission. Audit access showed30 events, including the two engineer transitions; filtering by WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE returned one event. Photo/decision/rework checks pending. |

### Actual development-data changes
The existing demo Surface Reinstatement package `1bb88bde-c239-4e80-99c0-085a8e542ccb` is now EVIDENCE_PENDING. Start and completion transitions were made through the authorised Field Engineer UI; two append-only audit entries were created. They were not rolled back or deleted. Other seeded package states remain Trench Excavation READY_TO_START and Fiber Conduit BLOCKED. No new projects, users, contractors, zones, reservations or evidence were created by verification.

## Responsive and visual evidence
Desktop1440x1000, tablet768x1024 and mobile390x844 were inspected for administrator map/coordination and login; inspector evidence was additionally inspected at768 and390. Measured document widths were at most viewport width (1440,753,375); map retained at least420px height. Mobile table data-labels and actions survived container-query conversion. Inspector mobile evidence measured375px at viewport390. Supervisor/engineer checks ran at the browser's actual1163px viewport, not1440; screenshot names do not claim otherwise.

Screenshots use actual API-backed records. Representative comparisons:
- [Before map](before-map-desktop.jpg) / [after work-zone map](after-work-zones-desktop.jpg)
- [Before coordination](before-coordination-desktop.jpg) / [after coordination](after-coordination-desktop.jpg)
- [Tablet map](after-work-zones-tablet.jpg) / [mobile map](after-work-zones-mobile.jpg)
- [Mobile project](after-project-mobile.jpg), [project directory](after-projects-desktop.jpg), [contractors](after-contractors-desktop.jpg), [mobile memberships](after-memberships-mobile.jpg)
- [Supervisor conflict](after-supervisor-conflict.jpg), [engineer evidence gate](after-engineer-evidence-pending.jpg)
- [Inspector tablet evidence](after-inspector-evidence-tablet.jpg) / [mobile evidence](after-inspector-evidence-mobile.jpg)
- [Audit desktop](after-audit-desktop.jpg) / [mobile audit](after-audit-mobile.jpg)

The screenshots cover representative surfaces, not every page in every viewport. Some early captures show intermediate states subsequently refined. No claim of exhaustive accessibility compliance or complete network-request inspection is made. No console error entries were returned in the inspected logs; nonfatal Leaflet warning noted above. The native date-time fill automation required a keyboard commit; correctly rendered IST13:30-21:30 converted to UTC08:00-16:00 before preview.

## Remaining limitations / NOT RUN
- Per user instruction, real photo upload/retrieval/viewer, submission, human ACCEPTED/REWORK_REQUIRED and resubmission checks remain pending. No suitable demo photographs were supplied; none were fabricated.
- AI inference is deferred in the actual product (README and placeholder vision implementation). UI explicitly identifies unavailable screening as advisory/non-binding. No successful or failed inference was fabricated; live inference/overlay verification NOT RUN.
- Geometry capture/discard and persisted-zone reload through navigation were verified; creating a new persisted draft and editing/saving it were NOT RUN. All current zones are active and immutable.
- Residual Leaflet warning and intermittent test timeouts warrant follow-up. Large JS bundle warning remains. Separate authenticated tabs can show cached ledger status until refetch; query behavior was deliberately preserved.
- Photo-dependent acceptance remains open; this is not full release sign-off.

## Complete changed-file manifest
### Modified tracked files
- `DESIGN.md`
- `frontend/src/components/layout/AppShell.tsx`
- `frontend/src/components/maps/WorkZoneMap.tsx`
- `frontend/src/features/audit/AuditTrailPage.tsx`
- `frontend/src/features/auth/LoginPage.tsx`
- `frontend/src/features/auth/ProfilePage.tsx`
- `frontend/src/features/contractors/ProjectContractorsPage.tsx`
- `frontend/src/features/coordination/ConflictResultCard.tsx`
- `frontend/src/features/coordination/CoordinationPage.tsx`
- `frontend/src/features/coordination/DependencyReadinessPanel.tsx`
- `frontend/src/features/coordination/EvidenceChecklistPanel.tsx`
- `frontend/src/features/coordination/HumanInspectionPanel.tsx`
- `frontend/src/features/coordination/WorkPackagesAndReservationsPanel.tsx`
- `frontend/src/features/coordination/WorkRequestFormPanel.tsx`
- `frontend/src/features/memberships/MembershipsPage.tsx`
- `frontend/src/features/projects/ProjectDetailPage.tsx`
- `frontend/src/features/projects/ProjectsListPage.tsx`
- `frontend/src/features/work-zones/MapOverviewPage.tsx`
- `frontend/src/features/work-zones/WorkZonesPage.tsx`
- `frontend/src/index.css`

### Added files
- `docs/reports/ui-redesign/VERIFICATION.md`
- `docs/reports/ui-redesign/after-audit-desktop.jpg`
- `docs/reports/ui-redesign/after-audit-mobile.jpg`
- `docs/reports/ui-redesign/after-contractors-desktop.jpg`
- `docs/reports/ui-redesign/after-contractors-mobile.jpg`
- `docs/reports/ui-redesign/after-coordination-desktop.jpg`
- `docs/reports/ui-redesign/after-coordination-mobile.jpg`
- `docs/reports/ui-redesign/after-coordination-tablet.jpg`
- `docs/reports/ui-redesign/after-engineer-evidence-pending.jpg`
- `docs/reports/ui-redesign/after-inspector-evidence-mobile.jpg`
- `docs/reports/ui-redesign/after-inspector-evidence-tablet.jpg`
- `docs/reports/ui-redesign/after-inspector-execution-audit.jpg`
- `docs/reports/ui-redesign/after-login-desktop.jpg`
- `docs/reports/ui-redesign/after-login-mobile.jpg`
- `docs/reports/ui-redesign/after-login-tablet.jpg`
- `docs/reports/ui-redesign/after-memberships-mobile.jpg`
- `docs/reports/ui-redesign/after-profile-desktop.jpg`
- `docs/reports/ui-redesign/after-project-mobile.jpg`
- `docs/reports/ui-redesign/after-projects-desktop.jpg`
- `docs/reports/ui-redesign/after-supervisor-conflict.jpg`
- `docs/reports/ui-redesign/after-work-zones-desktop.jpg`
- `docs/reports/ui-redesign/after-work-zones-mobile.jpg`
- `docs/reports/ui-redesign/after-work-zones-tablet.jpg`
- `docs/reports/ui-redesign/before-coordination-desktop.jpg`
- `docs/reports/ui-redesign/before-map-desktop.jpg`
- `docs/reports/ui-redesign/contrast-check.json`
- `frontend/src/components/maps/WorkZoneMap.test.tsx`
- `frontend/src/components/maps/mapTheme.test.ts`
- `frontend/src/components/maps/mapTheme.ts`
- `frontend/src/components/ui/Icon.tsx`
- `frontend/src/components/ui/PresentationContracts.test.tsx`
- `frontend/src/components/ui/Primitives.tsx`
- `frontend/src/components/ui/ScreeningAdvisory.tsx`
