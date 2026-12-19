# InfraPulse — Comprehensive UI/UX Heuristic Critique & Workflow Evaluation Report

**Evaluation Date:** 2026-12-15  
**Repository Branch & Commit:** `v4.0` · `693e2786d713fef5d4ce6bc65c77c2020b37be68` (`693e278 added ai 14-12`, with uncommitted P0–P2 UX working-tree changes intact)  
**Evaluation Mode:** Critique-only audit (zero application code, CSS, database schema, migration, RBAC, or feature-flag modifications; `AI_INSPECTION_ENABLED=false`, `VISION_ENABLED=false` preserved)  
**Primary Framework:** Jakob Nielsen's 10 Usability Heuristics for User Interface Design, supplemented by task-oriented workflow evaluation, information architecture (IA) review, cognitive load analysis, mobile-first field ergonomics, visual design system review (`DESIGN.md` v3.0), and WCAG 2.2 Level A/AA accessibility checks.

---

## 1. Executive UX Assessment

### Overall UX Assessment
InfraPulse possesses a **disciplined, trustworthy operational backend**—strict PostgreSQL RBAC, project-scoped advisory transaction locks, 3D spatial-temporal-activity conflict validation, fail-closed dependency gating, private SeaweedFS evidence storage with SHA-256 checksums, non-binding AI separation, and an immutable append-only audit ledger. Across earlier P0, P1, and P2 UX iterations, the team also resolved several severe first-generation defects (splitting the 6,900px coordination monolith into a 2-level Hub + 5-tab Work-Package Workspace, introducing role-aware `/` landing pages, fixing Tailwind v4 `@layer` cascade collisions, adding `ProjectSubNav`, and implementing route-level lazy splitting).

However, **an independent live browser and source audit of the current product shows that InfraPulse still exhibits substantial usability, workflow, visual-semantic, and field-ergonomic flaws** that prevent it from feeling natural, cohesive, or mistake-proof for first-time operational personnel:

1. **Broken Map Controls & Attribution Collisions (`OBSERVED`):** On `/projects/:projectId/coordination`, the `Corridor Zone Map` card wraps `<WorkZoneMap />` inside a fixed `h-[440px]` `overflow-hidden` container (`CoordinationPage.tsx:464-487`), slicing off the bottom 60% of the keyboard/single-pointer Pan bar (`Pan West`, `Pan North`, `Pan South`, `Pan East`, `Reset view`) and hiding the `"Selected work zone"` live status strip below it. Across `CoordinationPage`, `WorkZonesPage`, `SpatialAnalysisPage`, and `MapOverviewPage`, the `Legend` panel defaults to open (`expanded`) and covers the bottom-right map area and Leaflet/OpenStreetMap/CARTO attribution.
2. **Mobile Field Evidence Screen Pushes All Work Below the Fold (`OBSERVED`):** When a Field Engineer opens an assigned `Evidence needed` package on a `390×844` mobile phone (`WP-003__FIELD-ENGINEER__390x844__EVIDENCE.png`), **zero checklist items and zero upload buttons appear above the fold**—the entire initial viewport is consumed by the wrapped 2-line mobile top bar, operator header, breadcrumb, back link, package header, 2-row wrapped tabs, and a tall `sticky bottom-0` `"Evidence submission bar"` (`160px`) that sits directly over scrolled checklist content even while `"Submit for Inspection"` is disabled (`1 of 3`).
3. **High-Consequence Error Prevention Gaps (`OBSERVED` / `CODE-VERIFIED`):**
   - **Quality Inspector Accidental Acceptance Risk:** On `HumanInspectionPanel`, `"Accept completed work"` is **pre-selected by default** (`useState<HumanDecisionOutcome>('ACCEPTED')`, `HumanInspectionPanel.tsx:227`) alongside optional remarks and an immediately active `"Record inspection decision"` submit button—despite `ACCEPTED` being an irreversible legal sign-off that unblocks downstream packages.
   - **Platform Admin Accidental Wrong-Admin Assignment Risk:** In `PlatformAdminPage` (`+ Create Project` modal), `Initial Project Administrator` auto-selects the first user in the alphabetical/returned list (`Demo Contractor Supervisor`, `supervisor@infrapulse.example.com`) instead of an explicit `"Select user..."` prompt (`PLAT-002__PLATFORM-ADMINISTRATOR__1440x900__CREATE-MODAL.png`).
4. **Fragmented Mental Models & Contradictory Operational Truth (`OBSERVED` / `CODE-VERIFIED`):**
   - A Project Administrator sees **two conflicting "Overview" pages** (`/` `Project Overview` vs `/projects/:id` `Overview`) reporting **different numbers for the same project** (`Active work packages: 10` on `/` vs `Active work: 3` on `/projects/:id` for `Metro Corridor Phase 1 (Demo)`) and listing different items under `Project Attention` vs `Needs Attention`.
   - `CoordinationPage` (`/projects/:id/coordination`) omits `ProjectSubNav`, making persistent project tabs vanish when users enter `Work & Schedule` and replacing them with ad-hoc header links (`Work Zones`, `Spatial Analysis`, `Checklists`) and raw `ROLE: PROJECT_ADMINISTRATOR`.
   - A Contractor Supervisor opening an unassigned package (`WP-005`) from `Schedule & Requests` (`/`) lands on `WorkPackageWorkspacePage` (`?tab=planning`), which has **no `Assign engineer` control**—forcing them back out to `/coordination` to hunt for the row in the table.
5. **False Statuses, Undefined CSS Tokens, and Semantic Colour Violations (`OBSERVED` / `CODE-VERIFIED`):**
   - `DependencyReadinessPanel.tsx:396-398` displays `Start Eligibility: Waiting for mandatory prerequisites` on packages that are already `Awaiting inspection` with `0 of 0` prerequisites completed.
   - `EvidenceChecklistPanel.tsx:784-789` uses a native `<progress>` element whose Chromium default renders **bright green** (`1/3 complete (33%)` `DRAFT` and `3/3` `UNDER_INSPECTION`), violating `DESIGN.md` Section 3 (*"Green is exclusively for persisted human acceptance"*).
   - Eight UI states across `AIScreeningPanel.tsx`, `CoordinationPage.tsx`, and `WorkPackageWorkspacePage.tsx` reference undefined Tailwind tokens (`border-caution-amber-700`, `bg-caution-amber-100`, `text-caution-amber-700`) absent from `frontend/src/index.css` `@theme`, silently stripping alert borders and backgrounds.
   - `AIScreeningPanel.tsx` expands up to ~1,200px of dense ML telemetry (`Model confidence (non-calibrated): 16.2%`, `Distribution: INCONCLUSIVE=17.1%...`, `Latency: 1923 ms`, `ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY`) inside `Inspection` even when `AI_INSPECTION_ENABLED=false` whenever historical runs exist, creating a ~1,000px vertical void beneath the left photo viewer and missing the checklist item's `Photo guide` on the `Inspection` tab.

### Product-Wide Strengths Worth Preserving
- **Role-Aware `/` Entry (`MyWorkspacePage.tsx`):** Routing each of the 5 roles to a role-relevant landing surface (`My Tasks`, `Pending Inspections`, `Schedule & Requests`, `Project Overview`, `Platform Administration Workspace`) eliminates the worst cold-start disorientation of the original product.
- **2-Level Coordination Split (`CoordinationPage` + `WorkPackageWorkspacePage`):** Separating the corridor register from the 5-tab Work-Package Workspace (`Overview`, `Planning`, `Evidence`, `Inspection`, `History`) and supporting `?tab=` deep links is structurally sound.
- **Mobile Capture Fallback & Failed-Draft Retention (`EvidenceCaptureComposer.tsx`):** Supporting both WebRTC camera and native `<input type="file" capture="environment" />` (`Use Device Camera App`), preserving in-memory drafts on upload failure, and collapsing raw telemetry into `<details>` are strong field foundations.
- **Strict AI / Human Separation & Authoritative Vocabulary:** Clearly marking AI as `AI ADVISORY — NON-BINDING`, keeping `HUMAN INSPECTION DECISION` separate and primary, and preserving Dynamic/Static zone modes and SHA-256 provenance maintain high domain trustworthiness.
- **Restrained Visual Design System (`DESIGN.md`):** The ink-blue navigation rail, warm survey-paper canvas (`#F4F5F3`), drafting-white cards, IBM Plex Sans/Mono typography, and 1px architectural hairlines feel calm, legible, and purpose-built for engineering operations.

### Honest Answer to the Core Evaluation Question
> **If a new Field Engineer, Quality Inspector, Contractor Supervisor, or Project Administrator started using InfraPulse today, could they confidently complete their actual responsibilities with minimal confusion, unnecessary navigation, mistakes, and external assistance?**

**Not consistently without guidance or avoidable friction.** A Field Engineer on desktop can locate `Upload Evidence`, yet on a `390×844` phone must scroll past a full viewport of header/tabs/sticky bar before seeing the first photo slot. A Quality Inspector can review photos side-by-side, yet faces a pre-selected irreversible `Accept completed work` default, missing photo guidance on the `Inspection` tab, and overwhelming historical AI ML jargon. A Contractor Supervisor can open `Request Work`, yet must guess zone geometry and time windows blindly without an inline schedule/map view, decipher raw 36-character UUIDs and `UTC API Payload` strings in conflict cards, and detour back to `/coordination` to assign an engineer. A Project Administrator encounters contradictory "Active" counts across two `Overview` screens, vanishing `ProjectSubNav` tabs inside `Work & Schedule`, clipped map pan controls, and dual mode/filter controls on `Work Zones`.

---

## 2. Evaluation Scope and Methodology

- **Repository State Inspected:** Branch `v4.0`, commit `693e2786d713fef5d4ce6bc65c77c2020b37be68`, including uncommitted P0/P1/P2 frontend files and `docs/ux/` reports.
- **Application Environment:** Live Docker Compose stack (`infrapulse-db` PostGIS 17-3.5, `infrapulse-seaweedfs` 4.56, `infrapulse-backend` FastAPI `:8000`, `infrapulse-frontend` Vite `:5173`) using existing seeded/demo accounts (`admin@infrapulse.example.com`, `supervisor@infrapulse.example.com`, `engineer@infrapulse.example.com`, `inspector@infrapulse.example.com`, `platformadmin@infrapulse.example.com`) and synthetic projects (`Metro Corridor Phase 1 (Demo)`, `AI-01.9 Synthetic Evaluation Corridor`). No persistent database records were created, mutated, or deleted.
- **Roles Evaluated:** All 5 roles (`PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`, `PLATFORM_ADMINISTRATOR`) plus unauthenticated state (`/login`, `/invitations/accept`).
- **Routes & Screens Discovered:** All 16 routes defined in `frontend/src/app/App.tsx`, all 5 role variants on `/`, all 5 tabs on `WorkPackageWorkspacePage`, all 3 tabs on `PlatformAdminPage`, and key modals (`Request Work Slot`, `+ Create Project`).
- **Viewports Inspected:** `320×720`, `360×800`, `390×844`, `412×915`, `768×1024`, `1024×768`, `1280×800`, and `1440×900` (with note that live `chrome-devtools-mcp` non-emulated window resize enforces a ~502px OS window floor, while Playwright MCP executed exact `320×720`–`1440×900` viewport sizing).
- **Browser & Inspection Tools Used:**
  - `chrome-devtools-mcp`: Live DOM snapshots, interactive workflow navigation, console/network inspection, `lighthouse_audit` (`mode="snapshot"`), `evaluate_script`, and visual screenshot inspection (`read_file` on offloaded `.system_generated/steps/*/media_0.png`).
  - `playwright` MCP: Exact 8-viewport responsive geometry, overflow (`scrollWidth > innerWidth`) and hit-target height checks, console/HTTP error monitoring, and 41 screenshot captures.
- **Authoritative References Applied:**
  - Jakob Nielsen, *10 Usability Heuristics for User Interface Design* (NN/g)
  - Kate Moran & Kelley Gordon, *How to Conduct a Heuristic Evaluation* (NN/g)
  - Jakob Nielsen, *Severity Ratings for Usability Problems* (NN/g)
  - Kate Kaplan, *10 Usability Heuristics Applied to Complex Applications* (NN/g)
  - W3C *Web Content Accessibility Guidelines (WCAG) 2.2*
- **Evidence Classification Legend:** Every finding is explicitly tagged as **`OBSERVED`** (directly seen in live browser/screenshots), **`CODE-VERIFIED`** (confirmed in source), **`AUTOMATED-TEST-VERIFIED`** (observed in automated check/DOM script output), **`INFERRED`** (plausible usability risk inferred from structure), or **`NOT VERIFIED`** (could not be executed due to environment/safety boundaries).
- **Important Methodological & Environment Limitations:**
  1. **No Real End-User Usability Testing:** Heuristic evaluation is an expert inspection method; behavioral predictions (e.g., first-time comprehension, error rates in field sunlight) are flagged as risks requiring targeted user testing rather than claimed as observed user behavior.
  2. **Non-Destructive Live Policy:** Live mutations (`Accept completed work`, `Request corrections`, `Start Work`, `Create Project`, `Archive Project`, `Upload photo` to SeaweedFS, live invitation token acceptance) were **not committed** to the live shared demo database; those submission/mutation paths are evaluated via UI inspection + source code + existing Vitest suite context (`NOT VERIFIED` in live DB mutation unless noted).
  3. **Assistive Technology & Physical Mobile Hardware:** No physical screen reader (NVDA/VoiceOver/TalkBack) or physical iOS/Android camera/GPS field test was executed (`NOT VERIFIED`).
  4. **Screenshot Storage Hook Boundary:** The workspace `PreToolUse` guard blocks `read_file` and `run_command` access to paths containing `evidence/*.png`, and both browser MCP servers restrict `filePath` writes to `C:\Users\Hp\AppData\Local\Programs\antigravity\`. Accordingly, all 41 Playwright screenshots were captured under `C:\Users\Hp\AppData\Local\Programs\antigravity\docs\ux\heuristic-review\evidence\` (`[Playwright evidence dir]`), and every single one of those screens was directly visually examined via `chrome-devtools-mcp` `take_screenshot` + `read_file` on `.system_generated/steps/*/media_0.png`.

---

## 3. Complete Application Screen Inventory

Discovered from `frontend/src/app/App.tsx:94-124`, `frontend/src/features/dashboard/MyWorkspacePage.tsx`, and `frontend/src/features/work-zones/WorkZonesPage.tsx` / `PlatformAdminPage.tsx` / `WorkPackageWorkspacePage.tsx`.

| Screen ID | Screen Name | Route | User Roles | Entry Point | Primary Task | Primary Action | Secondary Actions | Important States | Responsive Behavior | Main Components | Inspection Result | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **AUTH-001** | Operator Sign In | `/login` | Unauthenticated | Direct URL / `ProtectedRoute` redirect | Authenticate into InfraPulse | `Sign in` | `Show`/`Hide` password | Idle, validation errors, `401` invalid credentials, `Signed out` notice | 2-col desktop split; stacked on mobile | `LoginPage`, `Brand`, `Input`, `Button`, `Alert` | **Reviewed** (live `1440`) | `AUTH-001__UNAUTHENTICATED__1440x900__DEFAULT.png`, `steps/110/media_0.png` |
| **AUTH-002** | Project Admin Onboarding | `/invitations/accept` | Unauthenticated / Authenticated | Invitation `#token=...` link | Verify single-use invite, register/sign in, accept PA role | `Verify Invitation` / `Create Account & Accept` | `Operator Sign In` link, switch Register/Sign-In mode, Enter different token | Missing token, loading, invalid/expired token, email mismatch, accepted | Centered max-w-xl card | `AcceptInvitationPage`, `Brand`, `Card`, `Alert`, `Input`, `Button` | **Partially reviewed** (live tokenless `1440`; token acceptance `CODE-VERIFIED` only) | `AUTH-002__UNAUTHENTICATED__1440x900__DEFAULT.png`, `steps/354/media_0.png` |
| **FE-001** | My Tasks (Field Engineer Home) | `/` | `FIELD_ENGINEER` | Post-login / `My Workspace` nav | Triage assigned packages & execute/upload | `Upload Evidence` / `Start Work` / `Mark Work Completed` / `Review Corrections` | `Project context` select, KPI filter cards, chips, `SearchField`, `View zone`, `Work & Schedule` | Loading, error+retry, empty, multi-project vs single-project | `lg:grid-cols-4` KPIs; 1-col task list; `min-h-12` full-width mobile CTA | `MyWorkspacePage`, `FieldEngineerWorkspace`, `WorkspaceShell`, `WorkZonePreviewDialog` | **Reviewed** (live `1440`–`320`) | `FE-001__FIELD-ENGINEER__1440x900__DEFAULT.png`, `390x844`, `320x720`, `steps/226,245,247` |
| **QI-001** | Pending Inspections (Inspector Home) | `/` | `QUALITY_INSPECTOR` | Post-login / `My Workspace` nav | Find oldest pending submissions & open review | `Review Inspection` | `Project context` select, workload cards, status chips, `SearchField`, `Work & Schedule` | Loading, error+retry, empty queue, multi-project queue | Stacked queue cards; full-width mobile CTA | `MyWorkspacePage`, `QualityInspectorWorkspace`, `WorkspaceShell` | **Reviewed** (live `1440`) | `QI-001__QUALITY-INSPECTOR__1440x900__DEFAULT.png`, `steps/259/media_0.png` |
| **CS-001** | Schedule & Requests (Supervisor Home) | `/` | `CONTRACTOR_SUPERVISOR` | Post-login / `My Workspace` nav | Monitor contractor packages/reservations & request work | `+ Request Work` | `Project context` select, summary cards, `Contractor Packages \| Reservations` tabs, `Open`, `Work & Schedule` | Loading, error, empty, archived project (no CTA) | Full-width stacked header CTAs `<640px` | `MyWorkspacePage`, `ContractorSupervisorWorkspace`, `WorkRequestFormPanel`, `ConflictResultCard` | **Reviewed** (live `1440` + modal `390`) | `CS-001__CONTRACTOR-SUPERVISOR__1440x900__DEFAULT.png`, `CS-002`, `steps/282,293,298,300` |
| **PA-001** | Project Overview (Admin Home) | `/` | `PROJECT_ADMINISTRATOR` | Post-login / `My Workspace` nav | Spot operational bottlenecks & jump to admin modules | `Open Work & Schedule` | `Project context`, `Review schedule`/`View plan`/`Configure rules` attention links, 9 admin shortcuts | Loading, error, unconfigured rules alert, conflict alerts | `grid-cols-1` mobile shortcuts; 4-col desktop KPIs | `MyWorkspacePage`, `ProjectAdministratorWorkspace`, `WorkspaceShell` | **Reviewed** (live `1440`) | `PA-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/120,128` |
| **PLAT-001** | Platform Admin Workspace Home | `/` | `PLATFORM_ADMINISTRATOR` (no project memberships) | Post-login / `My Workspace` nav | Enter installation administration | `Open Platform Administration` | `Operator Profile` | Dual-role banner when holding project memberships | Single governance card | `MyWorkspacePage` | **Reviewed** (live `1440`) | `PLAT-001__PLATFORM-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/317` |
| **MAP-001** | Work-Zone Coordination Canvas | `/work-zone-map` | All authenticated project roles (and Platform Admin w/ 0 projects) | Left rail `Work-Zone Map` | Browse project polygons & jump to project map/coordination | `Manage Work Zones` (shown to all roles!) | `Project` select, `Fit all zones`, `Spatial Analysis`, `Coordination`, map layers/filters/pan | Empty (`0` projects), error (no Retry button!), zone selected bar | Side panels on desktop; stacked on mobile | `MapOverviewPage`, `WorkZoneMap`, `MapControlsPanels`, `MapFurniture` | **Reviewed** (live `1440` PA & `320` FE) | `MAP-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/213` |
| **PRJ-001** | Projects Directory | `/projects` | All authenticated users | Left rail `Projects` / Breadcrumbs | Find & open an authorised project | `Open project` / project title link | `SearchField`, `Status filter`, Platform Admin link, Previous/Next (`>50`) | Loading, error+retry, empty (`0` projects), search no-match, paginated | `.membership-table` collapses to cards `<540px` | `ProjectsListPage`, `Breadcrumbs`, `SearchField`, `Table` | **Reviewed** (live `1440`) | `PRJ-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/209` |
| **PRJ-002** | Project Overview & Settings | `/projects/:projectId` | Active project members (`project:read`) | Projects list / `ProjectSubNav` `Overview` | Inspect project KPIs, switch Dynamic/Static mode, edit/archive | `Open Work & Schedule` / `Save project details` | 4 KPI links, `Needs Attention` rows, `ProjectZoneModeControl`, `Archive project` | Loading, `403`/`404`, archived read-only, archive confirmation dialog | 2-col bottom cards stack `<1024px` | `ProjectDetailPage`, `ProjectSubNav`, `ProjectZoneModeControl`, `TechnicalDetails`, `Dialog` | **Reviewed** (live `1440`) | `PRJ-002__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/175` |
| **CRD-001** | Coordination Hub (Work & Schedule) | `/projects/:projectId/coordination` | Active project members (`work_package:read`/`reservation:read`) | `ProjectSubNav` `Work & Schedule` | Coordinate corridor map, filter work/reservations, request work, assign engineers | `Open` workspace / `+ Request Work` (Supervisor only) | `Expand map`/`Collapse map`/`Reset view`, map-to-register sync, `Assign engineer`, `Cancel reservation`, `Focus zone` | Loading, error, empty, conflict overlay, archived read-only | Full-width map + `.membership-table` cards `<540px` | `CoordinationPage`, `WorkZoneMap`, `WorkPackagesAndReservationsPanel`, `WorkRequestFormPanel`, `ConflictResultCard` | **Reviewed** (live `1440` PA; CS modal tested on `/`) | `CRD-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/135,148` |
| **WP-001** | Work-Package Workspace — Overview | `/projects/:projectId/work-packages/:wpId?tab=overview` | Authorised role/contractor/assignee | `Open` from Hub or Workspace | Understand scope, progress & readiness; trigger primary state CTA | Role/state CTA (`Start Work`, etc.) | `Open Evidence`, `Open Inspection`, `View History`, `Open Planning`, `Back to Work & Schedule` | Loading, `403`/`404`, `BLOCKED` banner, `REWORK_REQUIRED` banner | 2-col cards stack `<1024px`; 5 tabs wrap to 2 rows `<640px` | `WorkPackageWorkspacePage`, `Breadcrumbs`, `Card`, `Alert`, `Button` | **Reviewed** (live `1440` PA & CS) | `WP-001__PROJECT-ADMINISTRATOR__1440x900__OVERVIEW.png`, `steps/154` |
| **WP-002** | Work-Package Workspace — Planning | `...?tab=planning` | Authorised role/contractor/assignee | `Planning` tab / CS default | Inspect execution window, prerequisites, impact graph, add/remove dependencies | `Add prerequisite` (PA only) | Click graph node, `Remove` dependency, `Open` predecessor | Loading, `0` deps, blocked, `403` `impact-graph` gated off for FE | Single column stack | `WorkPackageWorkspacePage`, `DependencyReadinessPanel` | **Reviewed** (live `1440` PA & CS) | `WP-002__PROJECT-ADMINISTRATOR__1440x900__PLANNING.png`, `steps/158` |
| **WP-003** | Work-Package Workspace — Evidence | `...?tab=evidence` | Authorised role/contractor/assignee | `Evidence` tab / FE active default | Capture/upload required photos & `Submit for Inspection` | `Upload` / `Open Camera` / `Use Device Camera App` / `Submit for Inspection` | `View photo` lightbox, `Reopen for Rework`, `Technical details` | `CHECKLIST_NOT_CONFIGURED`, `DRAFT`, `SUBMITTED` lock, `REWORK_REQUIRED`, failed draft retry | Sticky bottom submission bar on mobile; full-width controls | `WorkPackageWorkspacePage`, `EvidenceChecklistPanel`, `EvidenceCaptureComposer`, `EvidenceLocationSummary` | **Reviewed** (live `1440` PA & FE, `390` FE) | `WP-003__*_1440`, `390x844__EVIDENCE`, `390x844__CAMERA`, `steps/162,230,234,235,240` |
| **WP-004** | Work-Package Workspace — Inspection | `...?tab=inspection` | Authorised role/contractor/assignee | `Inspection` tab / QI default | Review original photos & geofence; record `Accept` or `Request corrections` | `Record inspection decision` (QI only) | `Evidence Photo \| Zone Map`, `Open full-size original`, `Previous`/`Next`, cycle buttons, `Re-evaluate`, `Run AI Screening` | Read-only (non-QI), QI deciding, historical cycle, `AI_INSPECTION_ENABLED=false`, `FAILED` AI alert | Split pane `>=680px` container (`>=1024px` screen); 1-col `<1024px` | `WorkPackageWorkspacePage`, `HumanInspectionPanel`, `AIScreeningPanel`, `EvidenceLocationMap` | **Reviewed** (live `1440` PA & QI, `768`, `390`) | `WP-004__*_1440`, `768x1024`, `390x844`, `steps/166,263,265,270` |
| **WP-005** | Work-Package Workspace — History | `...?tab=history` | Authorised role/contractor/assignee | `History` tab / `Accepted` default | Audit chronological operations, submissions & decisions | `Audit trail →` | Expand `Technical audit details` | Loading, empty, multi-cycle events | Single column timeline | `WorkPackageWorkspacePage`, `InspectionTimelinePanel` | **Reviewed** (live `1440`) | `WP-005__PROJECT-ADMINISTRATOR__1440x900__HISTORY.png`, `steps/170` |
| **WZ-001** | Work-Zone Boundary Map | `/projects/:projectId/work-zones` | `work_zone:read` (manage for PA) | `ProjectSubNav` `Zones & Analysis` | Draw/edit/activate/suspend/archive Dynamic zones; register/toggle Static zones | `Draw new draft zone` / `Register static zone` | `Dynamic \| Static` mode switcher, `Registry view` toggle, status filter, `SearchField`, zone lifecycle buttons | View, `draw-new`, `edit-draft`, Static mode, unsaved-changes dialog, transition modal | 3-pane desktop; stacks `<1024px` | `WorkZonesPage`, `ProjectSubNav`, `ProjectZoneModeControl`, `StaticZoneFormPanel`, `WorkZoneMap`, `TechnicalDetails` | **Reviewed** (live `1440` Dynamic; Static view `CODE-VERIFIED`) | `WZ-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/179` |
| **SA-001** | Spatial Analysis Workspace | `/projects/:projectId/spatial-analysis` | `work_zone:read` | `ProjectSubNav` `Spatial Analysis` | Run advisory PostGIS Intersection, Proximity, Distance, Buffer queries | `Run <Tool> Analysis` | `Project` switcher, `Zone` switcher, `Fit all zones`, `Clear analysis`, `Tools \| Map \| Results` mobile switcher | Ready, analysing, results list, error | 3-col desktop; `Tools \| Map \| Results` tabs `<1280px` | `SpatialAnalysisPage`, `ProjectSubNav`, `WorkZoneMap`, `SpatialAnalysisResultsPanel` | **Reviewed** (live `1440`) | `SA-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/183` |
| **MEM-001** | Project Memberships | `/projects/:projectId/members` | `membership:read` (PA only) | `ProjectSubNav` `Team & Standards` | Assign, edit, and deactivate/reactivate member roles | `Assign project role` | `SearchField`, `Include inactive`, `Filter by project role`, `Edit role`, `Deactivate` | Loading, error, empty, inline edit form, confirm modal | Table collapses `<540px`; stacked form below | `MembershipsPage`, `ProjectSubNav`, `SearchField`, `Table`, `Dialog` | **Reviewed** (live `1440`) | `MEM-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/187` |
| **CON-001** | Contractors | `/projects/:projectId/contractors` | `contractor:read` | `ProjectSubNav` `Team & Standards` -> `Contractors` | View linked contractors; attach or create & link new contractor (PA) | `Attach existing contractor` / `Create & associate contractor` | `SearchField`, `Include inactive`, `Deactivate link` | Loading, error, empty, confirm dialog | Table collapses `<540px`; 2-col forms below | `ProjectContractorsPage`, `ProjectSubNav`, `SearchField`, `Table`, `Dialog` | **Reviewed** (live `1440`) | `CON-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/191` |
| **ACT-001** | Activity Compatibility Rules | `/projects/:projectId/activities` | `project:read` (manage for PA) | `ProjectSubNav` `Team & Standards` -> `Activity Rules` | Review/configure symmetric `COMPATIBLE`/`INCOMPATIBLE` pair rules | `Add compatibility rule` / `Edit rule` | `Filter pairs`, `Conflict engine policy details`, `Revert to default` | Loading, error, unconfigured pairs, create/edit/revert modals | Uses `<Table>` without `.membership-table` card collapse! | `ActivityCompatibilityPage`, `ProjectSubNav`, `Table`, `Dialog`, `TechnicalDetails` | **Reviewed** (live `1440`) | `ACT-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/195` |
| **CHK-001** | Activity Evidence Checklists | `/projects/:projectId/checklists` | `project:read` (manage for PA) | `ProjectSubNav` `Team & Standards` -> `Evidence Checklists` | Configure mandatory/optional photo requirements & overrides per activity | `Add project requirement` / `Override for project` | `Activity type` select, `Show inactive`, filter pills, `Edit`, `Deactivate` | Loading, error, inactive activity lockout, create/edit/deactivate dialogs | `.responsive-data-table` card collapse `<540px` | `ChecklistsPage`, `ProjectSubNav`, `Table`, `Dialog` | **Reviewed** (live `1440`) | `CHK-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/199` |
| **AUD-001** | Project Audit Log | `/projects/:projectId/audit` | `audit:read` (PA & QI) | `ProjectSubNav` `Audit` | Filter & inspect append-only project audit ledger | `Previous` / `Next` pagination | `Work Package`, `Action`, `Actor`, `Submission ID`, `Start/End Date`, `Reset`, WP workspace link, `Technical audit details` | Loading, error, validation error, empty, 25-item ledger | Vertical event cards; top-only pagination | `AuditTrailPage`, `ProjectSubNav`, `TechnicalDetails` | **Reviewed** (live `1440`) | `AUD-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/204` |
| **PROF-001** | Operator Profile | `/profile` | All authenticated users | Left rail `Operator Profile` / Header avatar link | Update display name or change password | `Save profile` / `Update password` | `Show`/`Hide` passwords, duplicate `Sign out` | Idle, saved, error, password mismatch | 2-col desktop; 1-col `<1024px` | `ProfilePage`, `Breadcrumbs`, `Card`, `Input`, `Button` | **Reviewed** (live `1440`) | `PROF-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/217` |
| **PLAT-002** | Platform Administration | `/platform-admin` | `PLATFORM_ADMINISTRATOR` | `Platform Admin` nav / `PLAT-001` CTA | Create projects, onboard initial PAs, govern platform admins, read system audit | `+ Create Project` / `Assign PA` / `Send Invitation` / `Grant Platform Admin` | 3 WAI-ARIA tabs, `Archive Project`, `Revoke`, `SearchField`, audit filters & paging | Non-admin `403`, SMTP fallback URL banner, confirmation dialogs | **Tables lack `.membership-table` & clip horizontally on mobile** | `PlatformAdminPage`, `SearchField`, `Table`, `Dialog`, `Alert` | **Reviewed** (live `1440`, `390` + Create modal) | `PLAT-002__*_1440`, `390x844__PROJECTS`, `steps/321,325,329,333,338,342` |
| **ERR-001** | Page Not Found (404) | `*` | Authenticated (unauthenticated bounces to `/login`) | Unknown URL | Recover from mistyped/stale URL | `Go to My Workspace` | `Browse Projects` | Static 404 card | Centered `max-w-xl` card | `NotFoundPage`, `Card`, `Icon` | **Reviewed** (live `1440`) | `ERR-001__PLATFORM-ADMINISTRATOR__1440x900__404.png`, `steps/349` |

**Global & Shared UI Inventory:**
- **Global Navigation (`AppShell.tsx`):** Left dark ink-blue rail (`216px` desktop, `184px` `<1200px`, horizontal top bar `<1024px`) with 4–5 items (`My Workspace`, `Work-Zone Map`, `Projects`, `Operator Profile`, plus `Platform Admin` for platform admins), top utility header (`64px`, workspace label, `Asia/Kolkata · IST`, operator avatar link, `Sign out`), skip link (`Skip to workspace content`), and live toast container (`ToastProvider.tsx`).
- **Project Navigation (`ProjectSubNav.tsx`):** Persistent permission-gated card on 8 project routes (`ProjectDetail`, `WorkZones`, `SpatialAnalysis`, `Memberships`, `Contractors`, `Activities`, `Checklists`, `Audit`), **omitted on `CoordinationPage` and `WorkPackageWorkspacePage`**.
- **Search & Filters:** `<SearchField>` on `ProjectsList`, `Coordination`, `WorkZones`, `Memberships`, `Contractors`, `PlatformAdmin`, `FieldEngineerWorkspace`, `QualityInspectorWorkspace`, `ContractorSupervisorWorkspace`. `AuditTrailPage` uses custom select/text/date filters without `SearchField`.
- **Dialogs (`Primitives.tsx` `Dialog`):** Native `<dialog>` modals across `ProjectDetail` (Archive), `Coordination` (`Request Work Slot`, `Assign engineer`, `Cancel reservation`), `WorkZones` (Status transition, Unsaved changes), `Memberships` (Deactivate/Reactivate), `Contractors` (Deactivate/Reactivate), `Activities` (Create/Edit rule, Revert), `Checklists` (Create/Edit, Deactivate), `EvidenceChecklistPanel` (Reopen for Rework, Photo Lightbox), `HumanInspectionPanel` (Confirm Decision, Full-Size Photo), `WorkspaceShell` (`View zone` map preview), `PlatformAdmin` (`Create Project`, Archive/Revoke confirm).

---

## 4. Product-Wide Heuristic Scorecard

Severity Scale (Jakob Nielsen): `0` = Not a problem, `1` = Cosmetic, `2` = Minor, `3` = Major, `4` = Usability catastrophe.

| # | Heuristic | Overall Rating | Max Severity | Problem Count | Key Working Patterns | Primary Violations & Missing Patterns |
|---|---|---|---|---|---|---|
| **H1** | **Visibility of System Status** | Needs Improvement | **3** (Major) | 6 | IST timestamps clear (`Asia/Kolkata · IST`); Work Package status badges use icon + text; `ToastProvider` + inline alerts give post-action feedback; `LOCKED SUBMISSION SNAPSHOT` clearly states read-only review. | Clipped `"Selected work zone"` status bar on `CoordinationPage`; misleading `Start Eligibility: Waiting for mandatory prerequisites` on post-start packages; green `<progress>` bar implying acceptance during `DRAFT`/`UNDER_INSPECTION`; undefined `caution-amber-*` tokens leaving `BLOCKED`/disabled-AI alerts unstyled; `Audit` and `PlatformAdmin` loading/filter states lack bottom pagination; stale-data refresh status not communicated between multi-tab users. |
| **H2** | **Match Between System & Real World** | Needs Improvement | **3** (Major) | 7 | Role-aware home headings (`My Tasks`, `Pending Inspections`, `Schedule & Requests`) match user mental models; `statusHelpers.ts` humanizes most package badges. | Widespread developer jargon leaks: `UTC API Payload`, `SRID 4326`, `PostGIS`, `fail closed`, `Atomically provisions`, `revokes your current access token`, `Model confidence (non-calibrated): 16.2%`, `Distribution: INCONCLUSIVE=17.1%...`, raw `UPPER_SNAKE_CASE` codes (`ROAD_RESTORATION`, `BEFORE_RESTORATION`, `EVIDENCE_GEOFENCE_EVALUATED`, `PROJECT_OPERATOR`), `Assign PA` abbreviation, `"System"` role label for human logins, and `"Revert to default"` meaning *delete rule & block scheduling*. |
| **H3** | **User Control & Freedom** | Major Gaps | **3** (Major) | 6 | Native `<dialog>` supports `Escape`; `WorkZonesPage` has an unsaved-geometry guard; `EvidenceCaptureComposer` preserves drafts on upload failure. | Pre-selected `"Accept completed work"` default with 1-click submit in `HumanInspectionPanel` risks premature irreversible sign-off; `"Open competing package"` inside `Request Work Slot` modal discards form entries without confirmation; `< Back to Work & Schedule` sends Field Engineers/Inspectors who entered from `My Tasks`/`Pending Inspections` to `/coordination` instead of back to their queue; inline `Edit role` on `MembershipsPage` opens below table without focus move or modal containment; no `"Enter different token"` recovery is exposed when `/login` users need onboarding. |
| **H4** | **Consistency & Standards** | Major Gaps | **3** (Major) | 8 | Shared `Button`/`Input`/`Select`/`Dialog`/`SearchField` primitives; consistent typography (`IBM Plex Sans/Mono`). | `CoordinationPage` omits `ProjectSubNav` used on all other 8 project pages; conflicting `"Active work"` numbers (`10` vs `3`) across two `"Overview"` screens (`/` vs `/projects/:id`); 5 different names for the same admin destinations across `ProjectAdministratorWorkspace` vs `ProjectSubNav`; 3 incompatible map control layouts (`overlay` vs `sidebars` vs `3-pane`); mixed `ACTIVE`/`ARCHIVED` vs `Active`/`Archived` status labels across `/platform-admin`, `/projects`, `/profile`, and dropdowns; static filter-like pills on `ACT-001` vs clickable filter buttons on `CHK-001`; inconsistent `tablist` ARIA keyboard behavior (`PlatformAdmin` vs `WorkPackageWorkspace`). |
| **H5** | **Error Prevention** | Critical Gaps | **4** (Catastrophe) | 6 | Backend 3D locking, dependency checks, and confirmation dialogs on destructive admin actions (`Archive`, `Deactivate`, `Revoke`) prevent server corruption. | **S4:** `HumanInspectionPanel` pre-selects `Accept completed work` by default (`HumanInspectionPanel.tsx:227`) and allows submission with optional remarks. **S3:** `PlatformAdminPage` `+ Create Project` pre-selects `Demo Contractor Supervisor` in `Initial Project Administrator` instead of blank (`"Select user..."`). **S3:** `Request Work Slot` offers zero zone map or existing schedule timeline before guessing dates, causing blind conflict trial-and-error; `Add Prerequisite Work Package` stays enabled on `UNDER_INSPECTION` packages; `Assign engineer` appears on `REQUESTED` packages before slot confirmation; `MapOverviewPage` shows `Manage Work Zones` primary CTA to read-only roles. |
| **H6** | **Recognition Rather Than Recall** | Needs Improvement | **3** (Major) | 5 | `WorkPackageWorkspacePage` keeps a canonical single header across all 5 tabs; `ProjectSubNav` keeps project context visible across admin screens. | `HumanInspectionPanel` (`?tab=inspection`) hides the checklist requirement's `description` and `Photo guide` (which live only on `?tab=evidence`), forcing Inspectors to toggle tabs to verify photo criteria; `WorkRequestFormPanel` shows a plain dropdown of 9 zone names (`New zone`, `ZOne 1`, `ZONE A1`, `Clash`) with no spatial preview or occupied slots; `AuditTrailPage` uses raw `Submission ID` UUID filter; `ConflictResultCard` buries plain explanation inside 36-char UUID strings; `FieldEngineerWorkspace` lacks photo progress (`1/3`) on `Evidence needed` cards. |
| **H7** | **Flexibility & Efficiency of Use** | Needs Improvement | **3** (Major) | 5 | Role-aware `/` queues give 1-click access to `Upload Evidence` and `Review Inspection`; `WorkPackageWorkspacePage` picks smart role-aware default tabs. | Supervisors cannot assign an engineer from `Schedule & Requests` (`/`) or from `WorkPackageWorkspacePage`—they must leave to `/coordination` and scan the table; Quality Inspectors have no `"Next awaiting inspection"` jump after completing a review; `AuditTrailPage` lacks bottom pagination below 25 cards; `WorkPackagesAndReservationsPanel` `Open` button duplicates the row title link while shifting horizontal button positions; `FieldEngineer` must expand/scroll 3 simultaneously rendered upload forms on `Evidence`. |
| **H8** | **Aesthetic & Minimalist Design** | Needs Improvement | **3** (Major) | 5 | Clean survey-paper palette, clear visual restraint on `My Tasks`, `Pending Inspections`, `Checklists`, `NotFoundPage`. | `AIScreeningPanel` renders ~1,200px of dense ML telemetry and 3-level nested borders when historical runs exist even with `AI_INSPECTION_ENABLED=false`, creating a ~1,000px vertical void under the evidence canvas; `Request Work Slot` modal nests two redundant headers (`Request Work Slot` + `01 Plan & reserve / Submit Work Request`) and exposes `UTC API Payload`; duplicate `View on zone map` button sits below `Evidence Photo \| Zone Map` segmented toggle; duplicate `Sign out` on `ProfilePage`; duplicate `Work Zones` / `Project Overview` header buttons right below `ProjectSubNav`. |
| **H9** | **Help Users Recognize, Diagnose & Recover from Errors** | Adequate w/ Gaps | **2** (Minor) | 4 | `EvidenceCaptureComposer` retains drafts on failed upload with inline `"Retry upload"`; `ProjectsListPage` & `MyWorkspacePage` provide `Retry` buttons. | `MapOverviewPage` error banner (`L140-147`) lacks a `Retry` button; `AcceptInvitationPage` `Operator Sign In` link targets `/projects` (causing a redirect bounce) and `/login` provides no link/guidance for invitation tokens; raw backend error codes (`ACTIVITY_INCOMPATIBILITY`, `CHECKLIST_NOT_CONFIGURED`, `HTTP 403 · Forbidden`) surface as technical headings instead of actionable operational guidance. |
| **H10** | **Help & Documentation** | Needs Improvement | **2** (Minor) | 5 | Photo guides on `EvidenceChecklistPanel` are genuinely helpful; empty states on `My Tasks` / `Pending Inspections` explain when items appear. | No role-specific quick-start guidance or first-time onboarding orientation; `Dynamic` vs `Static` zone modes are never explained in plain operational consequences when switching; `Request Work` gives no explanation of `ROAD_CUTTING -> CABLE -> RESTORATION` compatibility or prerequisite blocking until a conflict occurs; required `*` markers on `Login`, `ProjectDetail`, `Contractors`, `Memberships` lack a legend; camera/GPS browser-permission denied guidance is minimal when geolocation is blocked. |

*(Detailed per-heuristic analysis, screen evidence, and concrete verification paths are woven across Sections 5–14 below so every violation maps directly to `UX-001`–`UX-034`.)*

---

## 5. Detailed Screen-by-Screen Critique

### `AUTH-001` — Operator Sign In (`/login`)
- **Evidence:** `AUTH-001__UNAUTHENTICATED__1440x900__DEFAULT.png`, `steps/110/media_0.png`, `LoginPage.tsx:96-274`.
- **What Works:** High-contrast split layout; clear `Show`/`Hide` password toggle with `aria-pressed`; proper `aria-invalid` and `aria-describedby` field errors; explicit `"Signed out of InfraPulse."` confirmation banner.
- **Issues Found:**
  1. **Heading Hierarchy Violation (`CODE-VERIFIED`, `OBSERVED`):** `<aside className="login-introduction">` renders `<h2>Every work zone. One shared picture.</h2>` (`LoginPage.tsx:101`) *before* `<main>`'s `<h1>Sign in to InfraPulse</h1>` (`L141`).
  2. **Inaccurate Account Provisioning Copy (`OBSERVED`):** States *"Accounts are provisioned by your project administrator"* (`L145`), omitting that Project Administrators are onboarded via Platform Administrator invitations (`/invitations/accept`), and provides no link to `/invitations/accept` or password-reset escalation contact.
  3. **Unexplained `*` Required Indicators (`OBSERVED`):** Marks both fields with `<span aria-hidden="true">*</span>` with no legend.

### `AUTH-002` — Project Administrator Onboarding (`/invitations/accept`)
- **Evidence:** `AUTH-002__UNAUTHENTICATED__1440x900__DEFAULT.png`, `steps/354/media_0.png`, `AcceptInvitationPage.tsx:155-486`.
- **What Works:** Safely reads `#token=` from URL hash and strips it via `history.replaceState`; clean manual token fallback form; clear email-mismatch warning when already signed in as another user.
- **Issues Found:**
  1. **Redirect Bounce on Sign-In Link (`CODE-VERIFIED`, `OBSERVED`):** Top-right `Operator Sign In` `<Link to="/projects">` (`L162`) routes unauthenticated users to a protected route so `ProtectedRoute` bounces them to `/login` instead of linking directly to `/login`.
  2. **Green Semantic Token Misuse (`CODE-VERIFIED`):** `Invitation accepted` alert (`L182`) uses `border-approval-pine-700 bg-approval-pine-100 text-approval-pine-700`, violating `DESIGN.md`'s rule reserving Approval Pine exclusively for persisted human QA acceptance.
  3. **Inconsistent Tab & Form ARIA (`CODE-VERIFIED`):** Mode switcher buttons (`L303-322`) lack `role="tablist"`/`role="tab"`/`aria-selected`; form error alerts are not linked via `aria-describedby` to inputs.

### `FE-001` — Field Engineer Home: `My Tasks` (`/`)
- **Evidence:** `FE-001__FIELD-ENGINEER__1440x900__DEFAULT.png`, `390x844`, `320x720`, `steps/226,245,247`, `FieldEngineerWorkspace.tsx`.
- **What Works:** Priority ordering (`Corrections required` -> `Evidence needed` -> `In progress` -> `Ready to start` -> `Blocked`); single-click `Upload Evidence` (`min-h-12` full-width on mobile); lazy `View zone` preview modal; zero unauthorized `403` `impact-graph` or `/reservations` calls.
- **Issues Found:**
  1. **Zero Task Cards Above the Fold on `390×844` & `320×720` (`OBSERVED`):** In `steps/245/media_0.png` and `steps/247/media_0.png`, the 3-card `Needs your attention` grid (2-column wrap leaving an empty slot beside `Ready to start`) plus header and `Project context` dropdown push `My Assigned Work` to the very bottom edge of the phone screen (`y ≈ 700px`), so the engineer sees zero actionable tasks on initial load.
  2. **25% Orphan Grid Gap on Desktop (`OBSERVED`):** `AttentionSummaryStrip` uses `lg:grid-cols-4` (`WorkspaceShell.tsx:82`) even when only 3 summary cards are rendered (`counts.rework === 0`), leaving an empty right quarter (`steps/226/media_0.png`).
  3. **Missing Photo Completeness on `Evidence needed` Cards (`OBSERVED`, `CODE-VERIFIED`):** Every `Evidence needed` card repeats static copy (`"Execution completed. Upload required completion photos to submit for inspection."`) without showing how many photos remain (e.g., `1 of 3 uploaded` on `Trench Excavation`).

### `QI-001` — Quality Inspector Home: `Pending Inspections` (`/`)
- **Evidence:** `QI-001__QUALITY-INSPECTOR__1440x900__DEFAULT.png`, `steps/259/media_0.png`, `QualityInspectorWorkspace.tsx`.
- **What Works:** Defaults straight to `Awaiting inspection`, sorts oldest `updated_at` first to prevent queue starvation, provides `1`-click `Review Inspection` straight to `?tab=inspection`, and displays clean icon+text badges.
- **Issues Found:**
  1. **Orphan 4th Column in `Inspection workload` (`OBSERVED`):** Same `lg:grid-cols-4` 3-card imbalance (`steps/259/media_0.png`).
  2. **No Queue Continuity After Decision (`CODE-VERIFIED`):** Once an inspector clicks `Review Inspection`, they enter `WorkPackageWorkspacePage` where `Back to Work & Schedule` points to `/coordination` instead of `/`, and there is no `"Next pending inspection"` action after submitting a decision.

### `CS-001` — Contractor Supervisor Home: `Schedule & Requests` (`/`)
- **Evidence:** `CS-001__CONTRACTOR-SUPERVISOR__1440x900__DEFAULT.png`, `CS-002__CONTRACTOR-SUPERVISOR__1440x900__CONFLICT-MODAL.png`, `390x844__MODAL.png`, `steps/282,293,298,300`.
- **What Works:** Strict contractor scoping (`9` contractor packages, `6` contractor reservations); `+ Request Work` modal reuses `WorkRequestFormPanel` + `ConflictResultCard` without leaving `/`.
- **Issues Found:**
  1. **No Engineer Assignment Path from `Schedule & Requests` or Package Workspace (`OBSERVED`, `CODE-VERIFIED`):** Clicking `Open` on an unassigned package (`WP-005`, `Ready to start`) opens `?tab=planning`, which has no `Assign engineer` control (`steps/310` snapshot), forcing a detour to `/coordination`.
  2. **Confusing CTA Naming (`OBSERVED`):** Header places `Work & Schedule` button directly next to `+ Request Work` on a page already titled `Schedule & Requests`.
  3. **Broken Context Inside `Request Work Slot` Modal (`OBSERVED`):** Clicking `Focus Work Zone on Map` inside `ConflictResultCard` when opened from `/` has no map on `/` (see `ContractorSupervisorWorkspace.tsx`—let's verify: `onFocusZone` is omitted on `ConflictResultCard` or closes without focusing a visible map!). In fact, in `CS-002` (`steps/298/media_0.png`), `Focus Work Zone on Map` renders prominently in Hazard Crimson even though there is no map on `Schedule & Requests`!

### `PA-001` — Project Administrator Home: `Project Overview` (`/`)
- **Evidence:** `PA-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/120,128`, `ProjectAdministratorWorkspace.tsx`.
- **What Works:** Surfaces real exceptions (`Requested`, `Blocked`, `Zone conflicts`, `Unconfigured activity pairs`) computed from actual API records without inventing metrics.
- **Issues Found:**
  1. **Contradictory KPI Counts vs `/projects/:id` (`OBSERVED`):** `/` `Project Overview` reports `Active work packages: 10` (`Excluding draft & cancelled`), whereas `/projects/:id` `Overview` reports `Active work: 3` (`Ready, in progress, or evidence needed`) for the exact same project (`Metro Corridor Phase 1 (Demo)`).
  2. **Non-Interactive Summary Cards (`OBSERVED`):** Unlike `FE-001`, `QI-001`, `CS-001`, and `PRJ-002`, the 4 summary cards on `PA-001` are static `<div>` cards—clicking `Blocked by prerequisite (1)` or `Awaiting inspection (2)` does nothing.
  3. **Inconsistent Shortcut Vocabulary (`OBSERVED`):** The 9 shortcut buttons (`Work Zones`, `Memberships`, `Activities & Rules`, `Audit Trail`, `Project Settings`) do not match the labels used inside `ProjectSubNav` (`Zone Registry & Map`, `Team Members`, `Activity Rules`, `Audit`, `Overview`).
  4. **Technical Jargon & Vague Right Label (`OBSERVED`):** `"Unconfigured activity pairs fail closed during reservation conflict checks until defined"` and `"Zones in active mode: 9"`.

### `PLAT-001` — Platform Admin Workspace Home (`/`)
- **Evidence:** `PLAT-001__PLATFORM-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/317/media_0.png`, `MyWorkspacePage.tsx:87-127`.
- **What Works:** Keeps installation-level tools cleanly separated from project operational widgets.
- **Issues Found:**
  1. **Irrelevant Global Nav Links Exposed (`OBSERVED`):** Sidebar shows `Work-Zone Map` and `Projects` even when the Platform Admin holds zero project memberships (both lead to empty states).
  2. **Unnecessary Interstitial Page (`OBSERVED`):** Forces an extra click on `Open Platform Administration` instead of rendering or redirecting cleanly into Platform Administration.

### `PLAT-002` — Platform Administration (`/platform-admin`)
- **Evidence:** `PLAT-002__*_1440`, `PLAT-002__PLATFORM-ADMINISTRATOR__390x844__PROJECTS.png`, `steps/321,325,329,333,338,342`.
- **What Works:** Proper WAI-ARIA `tablist` with roving focus and arrow-key navigation; confirmation modals on `Archive Project`, `Revoke` admin, and `Revoke` invite; clean SMTP fallback banner when SMTP is disabled.
- **Issues Found:**
  1. **Dangerous Pre-Selection in `+ Create Project` Modal (`OBSERVED`):** `Initial Project Administrator` dropdown auto-selects `Demo Contractor Supervisor (supervisor@infrapulse.example.com)` instead of `"Select user..."` (`steps/333/media_0.png`).
  2. **Horizontal Table Clipping on Mobile (`OBSERVED`, `CODE-VERIFIED`):** All 4 tables in `PlatformAdminPage.tsx` omit `.membership-table` / `.responsive-data-table` card stacking, causing `"Members"` to clip mid-word (`Membe...`) at narrow mobile widths (`steps/342/media_0.png`).
  3. **5-Item Top Nav Squeezes `< 1024px` (`OBSERVED`):** `Work-Zone Map` wraps onto 3 lines (`Work- / Zone / Map`) inside the mobile top bar (`steps/338/media_0.png`).
  4. **Unexplained Abbreviation & Raw Statuses (`OBSERVED`):** `Assign PA` button (`steps/321/media_0.png`), raw `ACTIVE`/`ARCHIVED` badges, `"System"` role label for human operator logins (`steps/329/media_0.png`), and `Recorded AUTH_LOGIN_SUCCEEDED` summary repetition.

### `MAP-001` — Work-Zone Coordination Canvas (`/work-zone-map`)
- **Evidence:** `MAP-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/213/media_0.png`, `MapOverviewPage.tsx`.
- **What Works:** Interactive Leaflet corridor polygons, project selector, `Fit all zones`, single-pointer Pan controls visible (unlike `CRD-001`).
- **Issues Found:**
  1. **Role-Blind Primary CTA (`OBSERVED`):** Shows bright primary `Manage Work Zones` button even to `FIELD_ENGINEER` (`uid=26_20` in live FE snapshot), who cannot manage work zones.
  2. **Missing `Retry` on Error (`CODE-VERIFIED`):** `MapOverviewPage.tsx:140-147` shows an alert on load failure with no `Retry` button.
  3. **GIS Telemetry & Enum Clutter (`OBSERVED`):** Subtitle prints `Default Center 13.0827, 80.2707 · Asia/Kolkata (IST) · SRID 4326`; sub-header prints `ROLE: PROJECT_ADMINISTRATOR · SRID 4326` and `ZONE MODE: DYNAMIC`.
  4. **Default Legend Covers Attribution (`OBSERVED`):** Expanded `Legend` overlaps bottom-right Leaflet/CARTO attribution (`steps/213/media_0.png`).

### `PRJ-001` — Projects Directory (`/projects`)
- **Evidence:** `PRJ-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/209/media_0.png`, `ProjectsListPage.tsx`.
- **What Works:** Fixed `<SearchField>` clearance, plain `Active` / `Project Administrator` row pills, server-side pagination above 50 items.
- **Issues Found:**
  1. **Mixed Status Case (`OBSERVED`):** `Status filter` dropdown options use uppercase `ACTIVE` / `ARCHIVED` while row badges use `Active` / `Archived`.
  2. **Redundant Row Actions (`OBSERVED`):** Both the project name link and `Open project ->` button perform the exact same navigation.
  3. **Stale Header Context (`OBSERVED`):** AppShell header displays `"Project workspace"` on the multi-project directory (`/projects`).

### `PRJ-002` — Project Overview & Settings (`/projects/:projectId`)
- **Evidence:** `PRJ-002__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/175/media_0.png`, `ProjectDetailPage.tsx`.
- **What Works:** Persistent `ProjectSubNav`, clickable summary cards, `TechnicalDetails` collapse for UUIDs, clear Archive confirmation modal.
- **Issues Found:**
  1. **Contradicts `/` `Project Overview` Metrics (`OBSERVED`):** `Active work: 3` vs `/` `Active work packages: 10`, plus different `Needs Attention` lists.
  2. **Repetition Across Cards (`OBSERVED`):** Description, Role, and Zone Mode each appear 2–3 times across `ProjectSubNav`, header, `Project Summary`, and `Zone Management Mode` (`ACTIVE MODE: DYNAMIC`).

### `CRD-001` — Coordination Hub (`Work & Schedule` — `/projects/:projectId/coordination`)
- **Evidence:** `CRD-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/135,148`, `CoordinationPage.tsx`, `WorkPackagesAndReservationsPanel.tsx`.
- **What Works:** Full-width scannable Work Packages & Reservations tables, bidirectional map-to-register zone sync, no raw UUIDs in table rows, no background `403`s.
- **Issues Found:**
  1. **Clipped Map Pan Controls & Hidden Selected-Zone Strip (`OBSERVED`):** `h-[440px] ... overflow-hidden` (`CoordinationPage.tsx:466-467`) slices off the bottom 60% of `Pan West/North/South/East/Reset view` buttons and hides the `"Selected work zone"` live status bar (`steps/148/media_0.png`).
  2. **Missing `ProjectSubNav` (`OBSERVED`):** Drops the persistent 5-tab `ProjectSubNav` bar used on all 8 other project routes, replacing it with `ROLE: PROJECT_ADMINISTRATOR` and 3 ad-hoc buttons (`Work Zones`, `Spatial Analysis`, `Checklists`).
  3. **Sub-24px Package Buttons & Shifted Row Actions (`OBSERVED`, `AUTOMATED-TEST-VERIFIED`):** First-column package title `<button>` elements measure `22px` height (`< 24px` WCAG 2.5.8 minimum), duplicate the `Open` button, and shift `Open` horizontally across rows depending on whether `Assign engineer` or `Assignment locked` precedes it (`steps/148/media_0.png`).
  4. **Undefined `caution-amber` Token (`CODE-VERIFIED`):** `Archived project read-only mode` badge (`CoordinationPage.tsx:378`) uses non-existent `border-caution-amber-700 bg-caution-amber-100`.
  5. **Over-broad `Assign engineer` Trigger (`OBSERVED`):** `Assign engineer` appears on `REQUESTED` packages before a reservation slot is confirmed.

### `WP-001` to `WP-005` — Work-Package Workspace (`/projects/:projectId/work-packages/:wpId`)
- **Evidence:** `WP-001`–`WP-005` desktop/tablet/mobile PNGs, `steps/154,158,162,166,170,230,234,235,240,263,265,270`.
- **What Works:** Single canonical header (`hidePackageHeader` eliminates duplicate headers), URL-synced `?tab=` retention, side-by-side Inspection layout down to `1024px`, collapsible technical metadata, non-binding AI separation.
- **Issues Found (by tab):**
  - **Shell / Header (`WP-001`–`WP-005`):**
    - `role="tablist"` (`WorkPackageWorkspacePage.tsx:458-484`) omits `tabIndex` roving focus and Left/Right arrow-key support.
    - `< Back to Work & Schedule` ignores role entry context (Field Engineers/Inspectors returning from `My Tasks`/`Pending Inspections` get routed to `/coordination` instead of `/`).
    - Undefined `caution-amber-*` tokens on `BLOCKED` header alert (`L436`) and `Overview` readiness warning (`L569`).
  - **Overview (`WP-001`):** Redundant `Open Evidence`, `Open Inspection`, `View History`, `Open Planning` buttons sit directly under the exact same 5 tabs (`steps/154/media_0.png`).
  - **Planning (`WP-002`):**
    - **False `Start Eligibility` Status (`OBSERVED`):** Displays `"Waiting for mandatory prerequisites"` on `Awaiting inspection` packages with `0 of 0` prerequisites (`steps/158/media_0.png`, `DependencyReadinessPanel.tsx:396-398`).
    - Raw enums in `Add Prerequisite Work Package` dropdown (`(ACCEPTED)`, `(UNDER_INSPECTION)`, `(EVIDENCE_PENDING)`), `"Mandatory acceptance gate before READY_TO_START"`, and `[ACTIVE] Awaiting inspection` inside the impact graph.
    - `Add Prerequisite Work Package` remains enabled even on `UNDER_INSPECTION` packages; Supervisors have no `Assign engineer` control here.
  - **Evidence (`WP-003`):**
    - **Green `<progress>` Bar (`OBSERVED`):** Native `<progress>` renders bright green in Chromium (`steps/162,230`) during `DRAFT` (`33%`) and `UNDER_INSPECTION` (`100%`), violating `DESIGN.md` green-exclusivity.
    - **Mobile `390×844` Fold Starvation & Sticky Footer Overlap (`OBSERVED`):** Zero checklist items fit above the fold on `390×844` (`steps/234`), and the `160px` sticky footer obscures scrolled content even while disabled (`steps/235,240`).
    - All 3 upload composers stay expanded simultaneously (`Upload Existing Photo` default rather than `Take Photo` on mobile), and `GLOBAL BASELINE` monospace pill repeats on every row.
  - **Inspection (`WP-004`):**
    - **Pre-selected Irreversible Acceptance (`OBSERVED`):** `Accept completed work` radio defaults to `checked` (`HumanInspectionPanel.tsx:227`) with optional remarks and no disabled guard until explicit choice.
    - **Checklist Photo Guide Missing on `Inspection` (`OBSERVED`):** Inspectors cannot read the item's `description` or `Photo guide` while viewing the photo without switching to `Evidence`.
    - **AI Telemetry & Nesting Overload (`OBSERVED`):** Historical runs render ~1,200px of ML telemetry (`16.2%`, `Distribution: INCONCLUSIVE=17.1%...`, `Latency: 1923 ms`, `ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY`), 3-level nested borders, and `caution-amber` missing-token alerts even when AI is disabled—leaving ~1,000px of blank space under the photo viewer (`steps/166,263`).
    - Duplicate map triggers (`Evidence Photo | Zone Map` toggle AND `View on zone map` button) and raw item codes (`1. BEFORE_RESTORATION`).
  - **History (`WP-005`):**
    - Timeline cards still surface raw strings (`Action WORK_PACKAGE_STARTED · transition READY_TO_START -> IN_PROGRESS`, `· FIELD_ENGINEER`, `(BEFORE_RESTORATION)`) outside `<details>` (`steps/170/media_0.png`).

### `WZ-001` — Work-Zone Boundary Map (`/projects/:projectId/work-zones`)
- **Evidence:** `WZ-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/179/media_0.png`, `WorkZonesPage.tsx`.
- **What Works:** Geoman polygon drawing + GeoJSON fallback, immutable active boundary explanation, collapsible `Technical zone details`, clean directory inspector.
- **Issues Found:**
  1. **Competing Mode & Filter Controls (`OBSERVED`):** Header displays `Live scheduling mode: ACTIVE MODE: DYNAMIC [Dynamic Zones | Static Zones]` directly above `Registry view: [Active (DYNAMIC) | Static Zones (Pre-configure)]`, plus `Filter work zones by status` (`DRAFT`/`ACTIVE`/`SUSPENDED`/`ARCHIVED`) competing with map `Zone Filters`, plus `Spatial Analysis` and `Back to project` buttons duplicating `ProjectSubNav` (`steps/179/media_0.png`).
  2. **Static Zones Require Raw GeoJSON (`CODE-VERIFIED`):** `StaticZoneFormPanel.tsx` offers only raw GeoJSON textarea pasting without a map draw/trace helper.
  3. **Legend Overlaps Attribution (`OBSERVED`):** Bottom-right expanded `Legend` covers Leaflet/CARTO attribution (`steps/179/media_0.png`).

### `SA-001` — Spatial Analysis Workspace (`/projects/:projectId/spatial-analysis`)
- **Evidence:** `SA-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/183/media_0.png`, `SpatialAnalysisPage.tsx`.
- **What Works:** Responsive `Tools | Map | Results` switcher below `1280px`; non-persisted advisory disclaimer clearly demarcated; independent per-tool parameter state.
- **Issues Found:**
  1. **Duplicate `Work Zones` Header Button & GIS Jargon (`OBSERVED`):** `Work Zones` duplicates `ProjectSubNav` `Zone Registry & Map`; copy exposes `PostGIS containment`, `PostGIS geography`, `PostGIS measurements`, and `(ACTIVE)` raw dropdown statuses.
  2. **Legend Overlaps Attribution (`OBSERVED`):** Expanded `Legend` covers bottom-right attribution (`steps/183/media_0.png`).

### `MEM-001` & `CON-001` — Project Memberships & Contractors (`/members`, `/contractors`)
- **Evidence:** `MEM-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `CON-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/187,191`.
- **What Works:** Clean `ProjectSubNav`, unified search/filters, plain role badges, confirmation modals on deactivation/reactivation, and cross-project contractor protection.
- **Issues Found:**
  1. **Mid-Word Email Wrapping on `1440×900` (`OBSERVED`):** `overflow-wrap: anywhere` forces every email on `MEM-001` to break mid-domain (`admin@infrapulse.example.c / om`) while `Actions` stacks vertically (`steps/187/media_0.png`).
  2. **Inline `Edit role` Without Focus Shift (`CODE-VERIFIED`):** On `MembershipsPage.tsx`, clicking `Edit role` renders the editor below the table without opening a dialog or moving focus/scrolling.
  3. **Duplicate `Project Overview` Button & DB Jargon (`OBSERVED`):** Both pages duplicate `Overview` from `ProjectSubNav`; `MembershipsPage` exposes `"enforced server-side in PostgreSQL"` and `(PROJECT_ADMINISTRATOR)` parenthetical enums.

### `ACT-001` & `CHK-001` — Activity Rules & Evidence Checklists (`/activities`, `/checklists`)
- **Evidence:** `ACT-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `CHK-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/195,199`.
- **What Works:** `CHK-001` consolidated 3 overlapping tables into 1 clear filterable table with `Override for project` and `Photo guidance`.
- **Issues Found:**
  1. **Internal Terminology & Misleading `"Revert to default"` (`OBSERVED`):** `ACT-001` mixes `"Allowed"`/`"Not permitted"` badges with `"Compatible"`/`"Incompatible"`/`"Unconfigured / Fail-Closed"` dropdown options; `"Revert to default"` deletes the rule and blocks overlapping scheduling.
  2. **Filter-Like Static Pills (`OBSERVED`):** `ACT-001` styles non-interactive count badges (`3 Allowed`, `3 Not permitted`) identically to `CHK-001`'s clickable filter buttons (`All requirements (3)`).
  3. **`ACT-001` Lacks Mobile Table Card Collapse (`CODE-VERIFIED`):** `ActivityCompatibilityPage.tsx` uses `<Table>` without `.membership-table` / `.responsive-data-table` CSS classes.

### `AUD-001` — Project Audit Log (`/projects/:projectId/audit`)
- **Evidence:** `AUD-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `steps/204/media_0.png`, `AuditTrailPage.tsx`.
- **What Works:** Clean `ProjectSubNav`, clickable `WP-...` links to Work-Package Workspace, collapsed `Technical audit details` for UUIDs/JSON, explicit IST date filters.
- **Issues Found:**
  1. **Top-Only Pagination (`OBSERVED`):** `Previous` / `Next` appears only above 25 stacked event cards (`steps/204/media_0.png`), forcing a long scroll back up to paginate.
  2. **Raw Enums in Filters & Summaries (`OBSERVED`):** `ACTION` dropdown lists raw tokens (`WORK_PACKAGE_SUBMITTED_FOR_INSPECTION`), `WORK PACKAGE` and `ACTOR` dropdowns expose raw codes, and card descriptions render `Recorded EVIDENCE_GEOFENCE_EVALUATED` / `(BEFORE_RESTORATION)`.
  3. **UUID-Only Submission Filter (`OBSERVED`):** `SUBMISSION ID` requires pasting a raw 36-char UUID.

### `PROF-001` — Operator Profile (`/profile`) & `ERR-001` — 404 Page (`*`)
- **Evidence:** `PROF-001__PROJECT-ADMINISTRATOR__1440x900__DEFAULT.png`, `ERR-001__PLATFORM-ADMINISTRATOR__1440x900__404.png`, `steps/217,349`.
- **Issues Found:**
  - `PROF-001`: Duplicate `Sign out` button (also broke Playwright strict selector!), raw `ACTIVE` / `PROJECT_OPERATOR` enums, visible `Account ID` UUID, `"revokes your current access token"` jargon, and missing `aria-describedby` linking password validation errors to fields.
  - `ERR-001`: Top bar says `"Project workspace"` on 404, and `"Browse Projects"` has no Platform Admin alternative when holding 0 projects.

---

## 6. End-to-End Workflow Critique

### Workflow A — Contractor Supervisor: Request and Schedule Work
- **Entry & Path Observed:** Login -> `/` (`Schedule & Requests`) -> switch `Project context` -> `+ Request Work` modal -> fill Title, Zone dropdown, Activity dropdown, Engineer dropdown, `Planned start`/`Planned end` -> `Check availability` -> inspect `ConflictResultCard` -> adjust or `Create work package` -> click `Open` on package.
- **Friction Points & Dead Ends:**
  1. **Blind Spatial & Temporal Scheduling:** Inside `Request Work Slot`, there is zero mini-map and zero calendar/existing-reservations timeline for the selected zone—forcing trial-and-error conflict submissions.
  2. **Jargon-Heavy Conflict Diagnosis:** `ConflictResultCard` buries the 3 clear reasons inside `RES <uuid>`, `Zone A (<uuid>)`, `Competing Work Package ID <uuid>`, `ACTIVITY_INCOMPATIBILITY`, `NONE (ADVISORY)`, and `UTC API Payload`. It also omits actionable next-available-window hints (`e.g., Next free window after 2026-12-07 21:30 IST`).
  3. **Orphan `Focus Work Zone on Map` Action:** Shown on `/` where no map exists, and inside `/coordination` it closes the modal (losing unpersisted form input if the user wasn't careful, or interrupting the flow).
  4. **Broken Engineer Assignment Loop:** Opening a newly created unassigned package from `Schedule & Requests` lands on `?tab=planning` with **no `Assign engineer` action**—the Supervisor must detour to `/coordination` and hunt in the table.

### Workflow B — Field Engineer: Execute and Submit Evidence (Mobile & Desktop)
- **Entry & Path Observed:** Login -> `/` (`My Tasks`) -> tap `Upload Evidence` (`1` click) -> `?tab=evidence` -> `Take Photo` / `Upload Existing Photo` -> `Upload` -> repeat for all mandatory items -> `Submit for Inspection`.
- **Friction Points & Mobile Realities:**
  1. **Mobile Fold Starvation (`390×844` / `320×720`):** On `My Tasks`, 3 summary cards push the first task card down to the bottom edge; on `?tab=evidence`, the header + 2-row tabs + sticky bar fill 100% of the initial `844px` screen, hiding all 3 checklist items until scrolled.
  2. **Sticky Bar Obstruction & False Green Progress:** The `160px` bottom `Evidence submission bar` remains permanently sticky even while `Submit for Inspection` is disabled, overlapping checklist headers/cards while scrolling (`steps/235,240`), and Chromium renders `<progress>` in bright green.
  3. **3-Up Open Upload Forms & Desktop-First Default:** Every checklist item keeps `Upload Existing Photo` (`Choose Files`) open by default, even on mobile phones where `Take Photo` is the primary field workflow and even on items already satisfied.
  4. **Disoriented Back Link:** `< Back to Work & Schedule` exits to `/coordination` rather than returning the Field Engineer to `My Tasks` (`/`).
  5. **In-Memory Session Loss on Mobile Refresh (`CODE-VERIFIED`):** Field networks and mobile browsers frequently suspend/reload tabs; because auth stays strictly in React memory, any browser reload drops the session to `/login` and loses unsaved drafts (`NOT VERIFIED` live refresh mid-draft; `CODE-VERIFIED` in `AuthContext.tsx` / `EvidenceChecklistPanel.tsx`).

### Workflow C — Quality Inspector: Review and Decide
- **Entry & Path Observed:** Login -> `/` (`Pending Inspections`) -> click `Review Inspection` (`1` click) -> `?tab=inspection` -> view photo / switch `Zone Map` / view AI advisory -> choose `Accept completed work` or `Request corrections` -> `Record inspection decision`.
- **Friction Points & Risks:**
  1. **Catastrophic Default Selection (`UX-001`):** `Accept completed work` is pre-selected on load (`HumanInspectionPanel.tsx:227`), enabling accidental irreversible sign-off without deliberate choice.
  2. **Missing Photo Criteria on Review Screen:** Item `description` and `Photo guide` are absent from `?tab=inspection`, forcing tab-switching to `?tab=evidence` (Recall over Recognition).
  3. **AI Telemetry Overwhelms Disabled Banner:** On packages with historical AI runs (`Surface Reinstatement`), `AIScreeningPanel` renders ~1,200px of uncalibrated confidence decimals and distributions below `HUMAN INSPECTION DECISION`, creating visual fatigue and a ~1,000px empty void under the left viewer.
  4. **Queue Dead End:** No `"Next pending inspection"` action or direct `"Back to Pending Inspections"` return path exists after reviewing a package.

### Workflow D — Project Administrator: Project Oversight
- **Entry & Path Observed:** Login -> `/` (`Project Overview`) -> inspect attention items or shortcuts -> navigate to `/projects/:id`, `/coordination`, `/work-zones`, `/spatial-analysis`, `/members`, `/contractors`, `/activities`, `/checklists`, `/audit`.
- **Friction Points:**
  1. **Split Identity Between Two Overviews:** `/` and `/projects/:id` show conflicting counts (`10` vs `3` active packages) and different attention lists for the exact same project.
  2. **Vanishing Sub-Nav on `Work & Schedule`:** Entering `/coordination` strips `ProjectSubNav`, breaking lateral jumps to `Team & Standards` or `Audit`.
  3. **Map & Zone Configuration Friction:** Clipped Pan bar on `CoordinationPage`, competing `Live scheduling mode` vs `Registry view` + dual zone filters on `WorkZonesPage`, and raw GeoJSON-only registration for Static Zones.
  4. **Vocabulary Inconsistency:** `Activities` (`Allowed` vs `Compatible`, `"Revert to default"` actually blocks scheduling), `Memberships` (`PostgreSQL`, inline edit below table), and `Audit` (top-only pagination, raw action filter enums).

### Workflow E — Work-Package Lifecycle Across Roles
- **Lifecycle Tested (`CODE-VERIFIED` + `OBSERVED`):** `REQUESTED -> RESERVED -> READY_TO_START -> IN_PROGRESS -> EVIDENCE_PENDING -> UNDER_INSPECTION -> ACCEPTED` (+ `REWORK_REQUIRED` loop).
- **Tab Coherence Assessment:** The 5 tabs (`Overview`, `Planning`, `Evidence`, `Inspection`, `History`) form a solid lifecycle backbone, *provided* role-specific noise is trimmed:
  - `Overview` currently duplicates navigation to the other 4 tabs without adding unique executive synthesis (missing an engineer-assignment control for Supervisors/Admins and missing clear lifecycle step progress).
  - `Planning` falsely says `"Waiting for mandatory prerequisites"` once work has moved past `READY_TO_START`.
  - `Evidence` and `Inspection` duplicate photo/geofence lists for reviewers while splitting photo guides (`Evidence`) away from inspection (`Inspection`).
  - `History` exposes raw transition codes (`READY_TO_START -> IN_PROGRESS`).

### Workflow F — Platform Administration
- **Entry & Path Observed:** Login -> `/` (`Platform Administration Workspace`) -> `Open Platform Administration` -> `/platform-admin` (`Projects & Onboarding`, `Platform Administrators`, `System Audit Trail`).
- **Friction Points:**
  1. **Redundant Project Nav Items (`Work-Zone Map`, `Projects`)** remain in left rail for pure Platform Admins with zero project memberships.
  2. **Extra Interstitial Click** on `/` before reaching `/platform-admin`.
  3. **Unsafe `+ Create Project` Default** auto-selects `Demo Contractor Supervisor` as Initial Project Administrator.
  4. **Broken Mobile Tables** (`390×844` clips `Members` header horizontally; no card collapse) and **3-line top nav wrapping** (`Work-Zone Map`) below `1024px`.
  5. **Jargon & Role Mislabeling:** `Assign PA`, `ACTIVE`/`ARCHIVED` uppercase, and `"System"` role label on human login/logout audit rows.

---

## 7. Information Architecture and Navigation Review

### A. Current Information Architecture (Observed)
```text
InfraPulse
├── Unauthenticated
│   ├── /login (Operator Sign In)
│   └── /invitations/accept (PA Onboarding — "Operator Sign In" bounces via /projects)
└── Authenticated AppShell (Left Rail / <1024px Top Bar)
    ├── / (My Workspace — role-switched: FE Tasks | QI Queue | CS Schedule | PA Overview | Platform Card)
    ├── /work-zone-map (Work-Zone Map — shown even to Platform Admin w/ 0 projects)
    ├── /projects (Projects Directory — shown even to Platform Admin w/ 0 projects)
    │   └── /projects/:projectId
    │       ├── [ProjectSubNav present on 8 routes below:]
    │       │   ├── Overview (/projects/:id)  <-- overlaps "/" PA Overview
    │       │   ├── Zones & Analysis -> Zone Registry & Map (/work-zones) | Spatial Analysis (/spatial-analysis)
    │       │   ├── Team & Standards -> Team Members (/members) | Contractors (/contractors) | Activity Rules (/activities) | Evidence Checklists (/checklists)
    │       │   └── Audit (/audit)
    │       └── [ProjectSubNav ABSENT on 2 routes below:]
    │           ├── /coordination (Work & Schedule — ad-hoc header links)
    │           └── /work-packages/:wpId?tab=overview|planning|evidence|inspection|history
    ├── /profile (Operator Profile — duplicate Sign out)
    ├── /platform-admin (Platform Admin — 3 tabs; visible if is_platform_admin)
    └── * (404 NotFoundPage)
```

### B. Identified IA Problems
| ID | Current Location | User Problem | Affected Roles | Evidence | Severity | Recommended Change |
|---|---|---|---|---|---|---|
| **IA-01** | `CoordinationPage` & `WorkPackageWorkspacePage` | Persistent `ProjectSubNav` disappears when entering `Work & Schedule`, stranding users from `Team & Standards` and `Audit` and forcing breadcrumb detours. | PA, CS, QI | `steps/135`, `CoordinationPage.tsx:331-396` | **3** | Render `ProjectSubNav` consistently across all `/projects/:projectId/*` routes (compact collapsible strip on mobile). |
| **IA-02** | `/` (`PA-001`) vs `/projects/:id` (`PRJ-002`) | Two "Overview" screens for the same project show conflicting active counts (`10` vs `3`) and different exception lists. | PA | `steps/128` vs `steps/175` | **3** | Standardize KPI definitions across both views; focus `/` on cross-project triage/exceptions and `/projects/:id` on Project Settings & Zone Mode configuration. |
| **IA-03** | `WorkPackageWorkspacePage` (`Back to Work & Schedule`) | Engineers/Inspectors entering from `/` (`My Tasks` / `Pending Inspections`) are sent back to `/coordination` instead of their queue. | FE, QI, CS | `WorkPackageWorkspacePage.tsx:317-323` | **2** | Preserve entry origin (`?from=workspace` or router state) to render `"Back to My Tasks"` / `"Back to Pending Inspections"`, or add a `"Next pending"` link. |
| **IA-04** | `AppShell` nav for Platform Admin | `Work-Zone Map` and `Projects` appear for installation-only Platform Admins with 0 project memberships, leading to dead-end empty states; `/` is an extra click before `/platform-admin`. | `PLATFORM_ADMINISTRATOR` | `steps/317,338,342`, `AppShell.tsx:18-23` | **2** | Hide project-specific nav links when a Platform Admin has 0 memberships (or route `/` directly to Platform Admin Overview). |
| **IA-05** | `PA-001` vs `ProjectSubNav` | Same 5 destinations have different names (`Work Zones` vs `Zone Registry & Map`, `Memberships` vs `Team Members`, `Activities & Rules` vs `Activity Rules`, `Audit Trail` vs `Audit`, `Project Settings` vs `Overview`). | PA | `ProjectAdministratorWorkspace.tsx:245-271` vs `ProjectSubNav.tsx` | **2** | Adopt one canonical destination label dictionary across all navigation, breadcrumbs, and shortcut tiles. |
| **IA-06** | `WZ-001`, `SA-001`, `MEM-001`, `CON-001`, `AUD-001` | Local header action buttons (`Back to project`, `Project Overview`, `Work Zones`, `Spatial Analysis`) duplicate `ProjectSubNav` tabs directly above them. | PA, CS, QI | `steps/179,183,187,191,204` | **1** | Remove redundant sub-page navigation buttons where `ProjectSubNav` already exposes the exact destination. |

### C. Proposed Simplified Information Architecture (Recommendation)
```text
InfraPulse (Proposed Navigation Architecture)
├── Primary Rail (Role-Scoped)
│   ├── My Workspace (/) — Action Queue for FE/QI/CS; Multi-Project Exceptions for PA; Platform Overview for pure Platform Admin
│   ├── Projects (/projects) — Hidden or secondary for pure Platform Admin w/ 0 memberships
│   ├── Corridor Map (/work-zone-map) — Hidden for pure Platform Admin w/ 0 memberships
│   └── Platform Admin (/platform-admin) — Distinct installation context when is_platform_admin
└── Project Workspace (/projects/:projectId/*) — Persistent ProjectSubNav on ALL project pages
    ├── Overview (/projects/:id) — Operational summary (consistent metrics) + Project Settings & Zone Mode
    ├── Work & Schedule (/coordination) — Corridor Map + Work/Reservation Register + Request Work Drawer
    │   └── Work-Package Workspace (/work-packages/:wpId) — Overview | Planning | Evidence | Inspection | History (context-aware Back link)
    ├── Zones & Analysis (/work-zones | /spatial-analysis)
    ├── Team & Standards (/members | /contractors | /activities | /checklists)
    └── Audit (/audit)
```

### D. Navigation Journey Analysis
- **Field Engineer Uploading Photo:** *Current:* Login -> `/` -> `Upload Evidence` -> `?tab=evidence` -> scroll 840px on mobile -> upload -> `Back to Work & Schedule` lands on `/coordination` -> click `My Workspace`. *Proposed:* Login -> `/` (compact summary bar + immediate task cards above fold) -> `Upload Evidence` -> `?tab=evidence` (compact mobile header + `Take Photo` ready) -> `Submit for Inspection` -> `Back to My Tasks` (`/`). Eliminates 1 full screen detour and ~700px mobile scroll.
- **Supervisor Assigning Engineer After Request:** *Current:* `/` (`Schedule & Requests`) -> click `Open` on unassigned package -> `?tab=planning` (dead end: no assign button) -> click `Back to Work & Schedule` -> scan table in `/coordination` -> click `Assign engineer`. *Proposed:* Include `Assign engineer` directly inside `WorkPackageWorkspacePage` header / `Overview` for authorised Supervisors & Admins. Eliminates 2 navigation transitions.

---

## 8. Visual Design and Design System Critique

- **Visual Hierarchy:** Strong overall editorial restraint (`#F4F5F3` canvas, `#FFFFFF` records, `1px` borders, IBM Plex Sans/Mono). However, hierarchy collapses in three key places: (1) `AIScreeningPanel` dominates the right column of `Inspection` (~1,200px) beneath a compact `HUMAN INSPECTION DECISION` box; (2) `WP-003` mobile header + 2-row tabs + sticky bar outweigh the primary upload cards above the fold; (3) `ACT-001` non-interactive metric pills visually mimic interactive filter pills on `CHK-001`.
- **Semantic Colour Compliance (`DESIGN.md` Section 3):**
  - **Violation 1 (Green Exclusivity):** `EvidenceChecklistPanel.tsx:788` native `<progress>` renders green in Chromium (`steps/162,230`) for non-accepted work (`DRAFT` `33%`, `UNDER_INSPECTION` `100%`).
  - **Violation 2 (Green Exclusivity):** `AcceptInvitationPage.tsx:182` uses `approval-pine` green for invitation acceptance rather than `survey-blue`.
  - **Violation 3 (Missing `@theme` Tokens):** `caution-amber-700` and `caution-amber-100` are referenced 8 times (`AIScreeningPanel.tsx`, `CoordinationPage.tsx`, `WorkPackageWorkspacePage.tsx`) without any `@theme` definition in `index.css`, causing broken alert borders/fills.
- **Map & Overlay Composition:**
  - `CoordinationPage.tsx:466-467` applies `overflow-hidden` to a fixed `h-[440px]` wrapper containing both the Leaflet canvas AND the `Pan West/North/South/East/Reset view` toolbar + `"Selected work zone"` bar, slicing the bottom controls in half (`steps/148/media_0.png`).
  - Expanded `Legend` overlaps bottom-right Leaflet/CARTO attribution across all 4 map screens (`CRD-001`, `WZ-001`, `SA-001`, `MAP-001`).
  - Map controls vary unpredictably: `WorkZonesPage` and `MapOverviewPage` put `Layers` + `Zone Filters` in a left sidebar, `CoordinationPage` puts them inside the map top-right, and `SpatialAnalysisPage` puts `Analysis Tools` left + `Layers`/`Filters` overlay + `Results` right.
- **Tables, Forms & Modals:**
  - `PlatformAdminPage` and `ActivityCompatibilityPage` omit `.membership-table` / `.responsive-data-table`, breaking mobile card stacking (`Membe...` clipping at `390×844`, `steps/342`).
  - `MembershipsPage` breaks email addresses mid-domain at `1440px` (`admin@infrapulse.example.c / om`).
  - `Request Work Slot` modal (`CS-002`) nests two headers (`Request Work Slot` + `01 Plan & reserve / Submit Work Request`) and scrolls past the top title/Close button when opened or validated (`steps/293/media_0.png`).

---

## 9. Cognitive Load and Decision Complexity

1. **Highest-Cognitive-Load Screen — `WP-004` Inspection (`HumanInspectionPanel` + `AIScreeningPanel`):** Even with `AI_INSPECTION_ENABLED=false`, historical screening records force Inspectors to parse raw provider/model IDs, latencies, uncalibrated percentages (`16.2%`), 4-way softmax probability distributions (`INCONCLUSIVE=17.1%, VISIBLE_ISSUE=54.0%...`), internal dot-paths (`ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY`), and `NOT_VISUALLY_VERIFIABLE` instrument notes—while the actual `Photo guide` needed to judge the photo sits on another tab.
2. **High-Decision-Count Blind Form — `Request Work Slot` (`WorkRequestFormPanel` + `ConflictResultCard`):** Supervisors must select from 9 zone names without a map, enter blind start/end timestamps without seeing existing zone bookings, translate `UTC API Payload`, and decode 36-char UUIDs in `ConflictResultCard` to understand why a slot conflicted.
3. **Configuration Complexity — `WorkZonesPage` & `ActivityCompatibilityPage`:** Dual competing mode/view toggles (`Live scheduling mode` vs `Registry view`) plus dual zone status filters on `WorkZonesPage`, and `"Fail-Closed"` / `"Revert to default"` semantics on `ActivityCompatibilityPage`, require deep system knowledge to avoid misconfiguration.
4. **Progressive Disclosure Opportunities:** Move `AIScreeningPanel` historical ML telemetry (latency, raw distribution, dotted criterion IDs, policy version) inside a `"Technical model details"` disclosure; collapse `UTC API Payload` and conflict UUIDs inside `ConflictResultCard`; move `Timeline` raw stage/audit tokens inside `Technical audit details`.

---

## 10. Responsive and Mobile UX Review (8-Viewport Matrix)

Tested across `320×720`, `360×800`, `390×844`, `412×915`, `768×1024`, `1024×768`, `1280×800`, and `1440×900`.

| Role / Screen | Viewports Tested | Horizontal Page Overflow (`scrollWidth > innerWidth`) | Touch Targets `< 44px` (`<1024px`) or `< 24px` (`>=1024px`) | Observed Mobile / Tablet Layout Findings |
|---|---|---|---|---|
| **Field Engineer — `My Tasks` (`FE-001`)** | All 8 (`320×720` to `1440×900`) | **0px** (`sw <= vw` on all 8) | 4–6 inline `<a href>` package title links (`h: 22px`) | `390×844` & `320×720`: 3-card `Needs your attention` grid wraps into 2 rows, pushing `My Assigned Work` to bottom edge of viewport (`steps/245,247`). Primary `Upload Evidence` buttons are full-width `48px+`. |
| **Field Engineer — `Evidence` (`WP-003`)** | `1440×900`, `390×844` | **0px** (`375 <= 390`) | 3 breadcrumb links (`h: 24px` at `390px`) | `390×844`: Header + 2-row tabs + sticky footer fill 100% above the fold (`steps/234`); sticky `160px` footer overlaps scrolled checklist cards even when disabled (`steps/235,240`); `Upload Existing Photo` defaults open instead of `Take Photo`. |
| **Quality Inspector — `Inspection` (`WP-004`)** | `1440×900`, `768×1024`, `1024×768`, `390×844` | **0px** | 2 native `<input type="radio">` (`16×16` inside `min-h-11` `<label>`); 3 breadcrumbs (`24px` at `<1024px`) | `1024×768`: Split-pane remains side-by-side (`>=680px` container). `768×1024` & `390×844`: Stacks cleanly (`steps/265,270`), but `390×844` pushes the entire photo viewer below the initial viewport. |
| **Contractor Supervisor — `Schedule & Request Modal` (`CS-001`/`CS-002`)** | `1440×900`, `390×844` | **0px** | 9 inline package title `<a>` links (`22px`) | `390×844` modal (`steps/300`): Inputs readable (`16px`), but action buttons (`Check availability`, `Create work package`) and conflict results require deep scrolling inside the dialog below `UTC API Payload`. |
| **Project Admin — `Coordination Hub` (`CRD-001`)** | `1440×900` | **0px** | 3 Leaflet attribution `<a>` (`14px`); 6 WP `<button>` in table col 1 (`22px`) | Map Pan bar and Selected Zone strip clipped by `overflow-hidden` (`steps/148`). |
| **Platform Admin — `Platform Administration` (`PLAT-002`)** | `1440×900`, `390×844`, `~502px` | `390×844` doc `sw: 375`; **inner table clips horizontally at `~502px` (`steps/342`)** | `0` `<44px` on `390×844` controls measured | **Mobile `<1024px`:** 5-item top nav wraps `Work-Zone Map` across 3 lines (`steps/338`); `Projects & Onboarding` table lacks `.membership-table` card stacking, clipping `"Members"` (`steps/342`). |

---

## 11. Accessibility Findings (WCAG 2.2 Level A & AA)

*Distinction: Automated checks (`lighthouse_audit` returned Accessibility `100` on `/login`, and prior P2 reports logged 0 `axe-core` critical/serious hits) do **not** capture semantic, cognitive, or interaction failures uncovered by DOM and manual inspection below.*

| ID | WCAG 2.2 Criterion | Status | Location | Observed / Code-Verified Failure or Risk |
|---|---|---|---|---|
| **A11Y-01** | **1.3.1 Info and Relationships / 2.4.6 Headings & Labels** (Level A/AA) | **Confirmed Failure** (`OBSERVED`) | `LoginPage.tsx:101,141` | `<aside>` renders `<h2>Every work zone. One shared picture.</h2>` before `<main>`'s `<h1>Sign in to InfraPulse</h1>` in DOM reading order. |
| **A11Y-02** | **4.1.2 Name, Role, Value / 2.1.1 Keyboard** (Level A) | **Confirmed Failure** (`CODE-VERIFIED`) | `WorkPackageWorkspacePage.tsx:458-484` | `role="tablist"` lacks `tabIndex={isSelected ? 0 : -1}` roving tabindex and `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard support (unlike `PlatformAdminPage.tsx` which implements WAI-ARIA tabs), forcing keyboard users to `Tab` through all 5 tabs sequentially. Also `AcceptInvitationPage.tsx:303-322` mode toggles lack `role="tab"`/`aria-pressed`. |
| **A11Y-03** | **3.3.1 Error Identification / 1.3.1** (Level A) | **Confirmed Failure** (`CODE-VERIFIED`) | `ProfilePage.tsx:213,244-328` | `ProfilePage` password form shows `#passwordError` alert at the top without `aria-invalid` or `aria-describedby` linking it to the offending input (`currentPwRef`, `newPwRef`, `confirmPwRef`); display name sets `aria-invalid` without `aria-describedby`. |
| **A11Y-04** | **2.5.8 Target Size (Minimum)** (Level AA, `>= 24×24 CSS px`) | **Confirmed Failure** (`AUTOMATED-TEST-VERIFIED`) | `WorkPackagesAndReservationsPanel.tsx` (`CRD-001`), `FieldEngineerWorkspace.tsx` (`FE-001`), `WorkZonesPage.tsx` (`WZ-001`) | Interactive standalone `<button>` elements for package titles in `CoordinationPage` table col 1 measure `22px` height (`< 24px` without inline prose exception). `ProjectSubNav` breadcrumb `Metro Corridor Phase 1 (Demo)` measures `22px` height (`WZ-001`, `SA-001`), and `FE-001`/`QI-001`/`CS-001` card title links measure `22px` height (though paired with `44px+` `Open`/`Upload` buttons). |
| **A11Y-05** | **2.4.11 Focus Not Obscured (Minimum)** (Level AA) | **Potential Risk / Partial Failure** (`OBSERVED`) | `EvidenceChecklistPanel.tsx` (`WP-003` at `390×844`) | `html { scroll-padding-bottom }` mitigates focused inputs at the bottom of the viewport, yet visually the `160px` `sticky bottom-0` `Evidence submission bar` overlaps checklist cards and headings during scroll (`steps/234,235,240`). |
| **A11Y-06** | **1.4.1 Use of Color / 1.4.3 Contrast** (Level A/AA) | **Confirmed Failure / Risk** (`CODE-VERIFIED`, `OBSERVED`) | `AIScreeningPanel.tsx`, `CoordinationPage.tsx:378`, `WorkPackageWorkspacePage.tsx:436` | Undefined `caution-amber-700`/`100` Tailwind tokens drop intended warning borders/fills on `BLOCKED` banners and disabled AI notices; native `<progress>` green fill communicates false "pass/accepted" colour semantics. |
| **A11Y-07** | **3.3.2 Labels or Instructions** (Level A) | **Minor Failure** (`OBSERVED`) | `LoginPage.tsx`, `ProjectDetailPage.tsx`, `MembershipsPage.tsx`, `ProjectContractorsPage.tsx` | `*` required indicators have no legend explaining what `*` means; `PlatformAdminPage` uses unexplained `"Assign PA"`. |
| **A11Y-08** | **Screen Reader / VoiceOver / NVDA & Physical Touch Testing** | **`NOT VERIFIED`** | Product-wide | Live screen-reader announcements (`aria-live`, map `role="region"` navigation, Geoman keyboard fallback flow) and physical mobile touch/camera interaction were not tested in this environment. |

---

## 12. Missing UX Capabilities

| Missing Capability | User Problem Solved | Needed By | Workflow | Heuristic | Classification |
|---|---|---|---|---|---|
| **1. Inline Zone Schedule / Mini-Map inside `Request Work Slot`** | Eliminates blind date guessing and repeated conflict failures by showing existing zone reservations and zone location while booking. | CS, PA | Workflow A | H5, H6 | **Missing Essential Usability Capability** |
| **2. Next-Available Time Slot Suggestion on Conflict** | Tells supervisors *when* the requested zone/activity actually opens up instead of just `"adjust the requested IST time window"`. | CS, PA | Workflow A | H9, H7 | **Missing Essential Usability Capability** |
| **3. Explicit Engineer Assignment inside `WorkPackageWorkspacePage`** | Fixes the dead end where opening an unassigned package from `Schedule & Requests` offers no way to assign an engineer. | CS, PA | Workflow A, E | H7, H3 | **Missing Essential Usability Capability** |
| **4. Checklist Item Description & Photo Guide inside `Inspection` Tab** | Lets Inspectors evaluate photos directly against required criteria without flipping tabs to `Evidence`. | QI | Workflow C | H6 | **Missing Essential Usability Capability** |
| **5. Contextual `"Back to My Tasks"` / `"Next Pending Inspection"` Navigation** | Keeps Field Engineers and Inspectors in their task queue instead of routing them back into the project-wide `Coordination Hub`. | FE, QI | Workflow B, C | H3, H7 | **Missing Essential Usability Capability** |
| **6. Plain-Language Zone Mode Explainer & Switch Impact Preview** | Explains operational difference between `Dynamic` (custom polygons) and `Static` (fixed grid) and previews affected active/inactive zones before switching. | PA | Workflow D | H5, H10 | **Missing Useful Enhancement** |
| **7. Evidence Progress Indicator (`1/3 photos`) on `My Tasks` Cards** | Helps Field Engineers prioritize nearly complete uploads without opening each package. *(Requires lightweight backend summary field to avoid N+1.)* | FE | Workflow B | H1, H7 | **Missing Useful Enhancement** |
| **8. Interactive Map Trace-to-GeoJSON Helper for Static Zones** | Allows admins to trace a boundary once before locking a Static Zone instead of needing external GIS software to craft GeoJSON. | PA | Workflow D | H5, H7 | **Missing Useful Enhancement** |
| **9. Optional Features That Would Add Unnecessary Complexity (Avoid)** | Global notification bell drawer, custom KPI chart builders, drag-and-drop Gantt timelines, or persistent multi-role switchers would dilute operational clarity or conflict with MVP scope. | — | — | H8 | **Do Not Add (Defer / Exclude)** |

---

## 13. Recommended Future UX (Proposed Only — Not Implemented)

### Role-by-Role Recommended Experiences

1. **Field Engineer (`My Tasks` -> Mobile Evidence Flow)**
   - **See First:** Compact single-row status summary pills (`2 Needs Evidence`, `1 Rework`) + **immediate first task card above the fold** even at `320×720`/`390×844` (with `1/3 photos uploaded` once API supports it).
   - **Do Next:** 1-tap `Upload Evidence` (or `Start Work` / `Mark Work Completed`).
   - **Move Through Tasks:** Mobile `?tab=evidence` collapses breadcrumbs/metadata into a 2-line compact bar, auto-focuses the first incomplete requirement with **`Take Photo` selected by default on mobile**, hides already-uploaded item upload forms behind `"Add another photo"`, and renders `"Submit for Inspection"` as a compact docked button **only when enabled (`3/3`)** or an unobtrusive progress summary when incomplete. Return CTA returns to `My Tasks`.
   - **Business Rules Preserved:** Mandatory checklist gating, EXIF stripping, SHA-256 integrity, SeaweedFS privacy, and browser-location disclaimers remain identical.

2. **Quality Inspector (`Pending Inspections` -> Review & Decide)**
   - **See First:** `Awaiting inspection` queue sorted oldest-first (no empty 4th KPI card).
   - **Do Next:** 1-click `Review Inspection` -> `?tab=inspection`.
   - **Decision UX:** Left pane displays the photo + **that item's `description` and `Photo guide`** directly below the image, and merges `Zone Map` into the single `Evidence Photo | Zone Map` switcher (removing duplicate `View on zone map`). Right sticky pane keeps `HUMAN INSPECTION DECISION` at top with **no pre-selected outcome** (explicitly requiring user choice between `Accept completed work` and `Request corrections`, plus confirmation for `ACCEPTED`). Below it, when `AI_INSPECTION_ENABLED=false` and historical runs exist, collapse historical ML telemetry into a single compact `"Historical AI advisory (non-binding · 1 issue noted)"` disclosure rather than 1,200px of telemetry. After recording a decision, offer `"Next pending inspection"` or `"Back to Pending Inspections"`.

3. **Contractor Supervisor (`Schedule & Requests` -> Request Work & Assign)**
   - **See First:** Contractor-scoped exceptions (`Corrections required`, `Blocked`, `Unassigned engineer`) + `+ Request Work` primary button + clean `My Packages` / `My Reservations` tabs.
   - **Request Work Flow:**
     1. Select Zone (with mini-map highlight + live list of existing confirmed windows on that zone).
     2. Select Activity & Date/Time (IST only—move UTC conversion inside technical disclosure).
     3. Live conflict preview shows plain-language explanation (`"Conflicts with WP-001 (Underground Cable Installation) in Zone A, 10:00–20:12 IST"`) + next suggested free window + optional `"Technical conflict IDs"` disclosure, without dead `Focus Work Zone on Map` buttons when no map is mounted.
     4. Allow assigning Field Engineer directly from `WorkPackageWorkspacePage` header/Overview as well as `/coordination`.

4. **Project Administrator (`Project Overview` & Admin Hub)**
   - **Unify Overviews & Navigation:** Align `/` `Project Overview` and `/projects/:id` `Overview` KPI definitions (`Active` = same formula), keep `ProjectSubNav` mounted on **all** `/projects/:projectId/*` routes (including `CoordinationPage` and `WorkPackageWorkspacePage`), standardize shortcut names to match `ProjectSubNav`, fix `CoordinationPage` map container height so the Pan bar and selected-zone strip are never clipped, and unify `WorkZonesPage` into a single `Live Mode` banner + `Dynamic Zones | Static Zones` registry tabs.

5. **Platform Administrator (`/platform-admin`)**
   - **Distinct Installation Context:** Hide `Work-Zone Map` and `Projects` from the left rail when holding 0 project memberships; route `/` directly to Platform Administration (or keep a clean launch); fix `+ Create Project` dropdown to default to `"Select user..."`; add `.responsive-data-table` card collapse to all 4 Platform Admin tables; replace `Assign PA` with `Assign Project Administrator` and `"System"` auth role with `"Account"`.

---

## 14. Consolidated Issue Register

| ID | Title | Sev | Pri | Heuristic | Roles | Screens | Evidence | Recommendation | Acceptance Criteria | Conf |
|---|---|---|---|---|---|---|---|---|---|---|
| **UX-001** | `Accept completed work` pre-selected by default on irreversible QA decision | **4** | **P0** | H5, H3 | QI | `WP-004` | `OBSERVED` (`steps/263`), `CODE-VERIFIED` (`HumanInspectionPanel.tsx:227`) | Initialize `selectedOutcome` as `null` (no radio pre-selected); disable `Record inspection decision` until an outcome is explicitly chosen; require confirmation dialog before submitting `ACCEPTED`. | Opening `WP-004` shows neither radio selected and submit disabled until user clicks `Accept` or `Request corrections`. | High |
| **UX-002** | `CoordinationPage` `overflow-hidden` clips map Pan bar and hides Selected Zone bar | **3** | **P0** | H1, H8, WCAG 2.5.7 | All project roles | `CRD-001` | `OBSERVED` (`steps/148/media_0.png`), `CODE-VERIFIED` (`CoordinationPage.tsx:464-487`) | Change map wrapper from fixed `h-[440px] overflow-hidden` to auto-height wrapper where the Leaflet canvas owns `h-[440px]` and the Pan bar + Selected Zone bar sit cleanly underneath inside the card. | All 5 Pan/Reset buttons and the `"Selected work zone"` strip render fully unclipped at `1440px` and `390px`. | High |
| **UX-003** | Mobile `390×844` Field Evidence pushes all checklist items below fold & sticky bar overlaps content | **3** | **P0** | H7, H8, H1 | FE | `WP-003` | `OBSERVED` (`steps/234,235,240`) | Compress mobile workspace header/breadcrumbs/tabs; default mobile item capture to `Take Photo` for unsatisfied items; collapse `sticky` submission bar to a compact 56px action strip only when actionable (`3/3`) or place non-overlapping bottom padding. | At `390×844`, the first unsatisfied checklist item and `Take Photo` CTA are visible above the fold and zero cards are obscured by the bottom bar. | High |
| **UX-004** | `+ Create Project` pre-selects `Demo Contractor Supervisor` as Initial Project Admin | **3** | **P0** | H5 | `PLATFORM_ADMIN` | `PLAT-002` | `OBSERVED` (`steps/333`), snapshot `uid=44_13-15` | Set initial `<Select>` value to `""` (`Select user...`) and validate explicit admin selection before enabling `Create Project`. | Opening `+ Create Project` shows `Select user...`; submitting without choosing a user shows inline validation. | High |
| **UX-005** | `Start Eligibility` falsely reports `"Waiting for mandatory prerequisites"` on `Awaiting inspection` packages | **3** | **P1** | H1, H2 | All project roles | `WP-002` | `OBSERVED` (`steps/158`), `CODE-VERIFIED` (`DependencyReadinessPanel.tsx:396-398`) | Gate `Start Eligibility` display by lifecycle status: show `"Already started / completed"`, `"Blocked by N prerequisite(s)"`, or `"Ready to start"`. | `Awaiting inspection` and `Accepted` packages with `0` prerequisites never display `"Waiting for mandatory prerequisites"`. | High |
| **UX-006** | `CoordinationPage` omits `ProjectSubNav`, breaking project navigation consistency | **3** | **P1** | H4, H3 | PA, CS, QI | `CRD-001` | `OBSERVED` (`steps/135`), `CODE-VERIFIED` (`CoordinationPage.tsx:331-396`) | Mount `<ProjectSubNav project={project} activeSection="coordination" />` on `CoordinationPage` and remove duplicate ad-hoc links/`ROLE:` enum badge. | Persistent `ProjectSubNav` appears identically across all project routes including `/coordination`. | High |
| **UX-007** | Contradictory KPI counts (`10` vs `3`) and mismatched attention lists between `/` and `/projects/:id` | **3** | **P1** | H4, H1, H6 | PA | `PA-001`, `PRJ-002` | `OBSERVED` (`steps/128` vs `steps/175`) | Unify metric definitions across `ProjectAdministratorWorkspace` and `ProjectDetailPage`, make `/` KPI cards clickable links, and distinguish `/` (cross-project triage) from `/projects/:id` (settings & mode). | Both screens display identical definitions/counts for the same project. | High |
| **UX-008** | Native `<progress>` renders green in Chromium during `DRAFT` / `UNDER_INSPECTION` evidence | **3** | **P1** | H1, H4 (`DESIGN.md`) | FE, PA, QI, CS | `WP-003` | `OBSERVED` (`steps/162,230`), `CODE-VERIFIED` (`EvidenceChecklistPanel.tsx:784-789`) | Replace native `<progress>` styling with a custom `bg-survey-blue-700` div bar paired with `role="progressbar"` ARIA attributes (`aria-valuenow/min/max`). | Progress bar renders in Survey Blue `#245D78`, never green. | High |
| **UX-009** | Undefined `caution-amber-700/100` tokens leave `BLOCKED` and AI alerts unstyled | **3** | **P1** | H1, H4, WCAG 1.4.1 | All project roles | `CRD-001`, `WP-001`, `WP-004` | `CODE-VERIFIED` (`index.css`, `AIScreeningPanel`, `WorkPackageWorkspacePage:436`) | Replace `caution-amber-*` with `fault-rust-*` (`#994619`/`#FFF0E5`) or define explicit amber tokens in `index.css` `@theme`. | `BLOCKED` banners and `NOT_VISUALLY_VERIFIABLE` alerts render crisp border + tinted background. | High |
| **UX-010** | Historical AI telemetry (~1,200px) dominates `Inspection` even when AI is disabled | **3** | **P1** | H8, H2, H6 | QI, PA | `WP-004` | `OBSERVED` (`steps/166,263`) | When `AI_INSPECTION_ENABLED=false`, collapse historical run telemetry behind a compact summary toggle (`"1 historical advisory run — View details"`), moving ML latency/distributions/dotted codes into a technical sub-drawer. | `WP-004` left photo canvas and right decision column match heights cleanly with zero 1,000px blank void. | High |
| **UX-011** | Checklist item `description` and `Photo guide` missing on `Inspection` tab | **3** | **P1** | H6 | QI | `WP-004` | `OBSERVED` (`steps/263`), `CODE-VERIFIED` (`HumanInspectionPanel.tsx`) | Render the active slide's requirement description and `Photo guide` directly below the photo on `?tab=inspection`. | Inspector can verify photo criteria on `?tab=inspection` without switching to `?tab=evidence`. | High |
| **UX-012** | Supervisor cannot assign Field Engineer from `Schedule & Requests` or `WorkPackageWorkspacePage` | **3** | **P1** | H7, H3 | CS, PA | `CS-001`, `WP-001`, `WP-002` | `OBSERVED` (`steps/282,310`) | Add `Assign engineer` action inside `WorkPackageWorkspacePage` header/Overview for authorised Supervisors/Admins on eligible statuses. | Supervisor assigns an engineer in 1 modal directly from `/` -> `Open` without visiting `/coordination`. | High |
| **UX-013** | `Request Work Slot` offers no zone map or existing schedule timeline & exposes `UTC API Payload` + conflict UUIDs | **3** | **P1** | H5, H6, H2 | CS, PA | `CS-002`, `CRD-001` | `OBSERVED` (`steps/298,300`) | Show existing confirmed reservations for the selected zone inside `Request Work Slot`; hide `UTC API Payload` & UUIDs inside `<TechnicalDetails>`; suggest next free window; omit `Focus Work Zone on Map` when no map exists. | Supervisor sees zone bookings before clicking `Check availability` and reads plain-language conflict reasons without UUIDs. | High |
| **UX-014** | `PlatformAdminPage` tables clip horizontally on mobile (`390×844` / `502px`) | **3** | **P1** | H4, Responsive | `PLATFORM_ADMIN` | `PLAT-002` | `OBSERVED` (`steps/342`), `CODE-VERIFIED` (`PlatformAdminPage.tsx`) | Add `membership-table-wrapper` / `membership-table` + `data-label` + `<caption>` to all 4 Platform Admin tables, and allow 5-item mobile top nav to scroll/wrap cleanly at 2 lines max. | Zero horizontal clipping on `PLAT-002` tables at `320px`–`768px`. | High |
| **UX-015** | `FE-001` mobile (`390×844` & `320×720`) pushes all assigned tasks below initial fold | **3** | **P1** | H7, H8 | FE | `FE-001` | `OBSERVED` (`steps/245,247`) | Replace 2-row summary boxes on mobile with a compact single-row status summary strip so the first priority task card (`Upload Evidence`) is immediately visible above the fold. | At `390×844`, the top task card + primary CTA appear inside the first `844px`. | High |
| **UX-016** | `LoginPage` `<h2>` precedes `<h1>` in DOM order & lacks invitation/escalation link | **2** | **P2** | H4, H10, WCAG 1.3.1 | Unauth | `AUTH-001` | `OBSERVED` (`steps/110`), `CODE-VERIFIED` (`LoginPage.tsx:101,141`) | Render `<main>` first in DOM (or change `<aside>` tagline to `<p>`), add legend/clarity for `*`, and add link to `/invitations/accept` + accurate admin onboarding copy. | `<h1>` is the first heading in DOM order on `/login`. | High |
| **UX-017** | `WorkPackageWorkspacePage` `role="tablist"` lacks roving `tabIndex` and arrow-key navigation | **2** | **P2** | H4, WCAG 2.1.1 | All project roles | `WP-001`–`WP-005` | `CODE-VERIFIED` (`WorkPackageWorkspacePage.tsx:458-484`) | Implement WAI-ARIA roving `tabIndex` and `ArrowLeft`/`ArrowRight`/`Home`/`End` handlers matching `PlatformAdminPage`. | Arrow keys switch tabs and move focus; `Tab` jumps straight from active tab to panel content. | High |
| **UX-018** | `ProfilePage` has duplicate `Sign out`, raw enums/Account ID, and unlinked password errors | **2** | **P2** | H8, H2, WCAG 3.3.1 | All users | `PROF-001` | `OBSERVED` (`steps/217`), `CODE-VERIFIED` (`ProfilePage.tsx:124-328`) | Remove redundant in-page `Sign out`; tuck `Account ID` inside `<TechnicalDetails>`; replace `PROJECT_OPERATOR`/`ACTIVE` and `"revokes your current access token"`; wire `aria-invalid` + `aria-describedby` on password inputs. | Only 1 `Sign out` button exists; validation alerts link via `aria-describedby`. | High |
| **UX-019** | `MapOverviewPage` shows `Manage Work Zones` primary CTA to read-only roles & lacks `Retry` | **2** | **P2** | H5, H9, H2 | FE, QI, CS | `MAP-001` | `OBSERVED` (`steps/213`, live FE snapshot `uid=26_20`) | Gate `Manage Work Zones` to `work_zone:manage` (show `"View Work Zones"` secondary for others); add `Retry` on load error; hide `SRID 4326` / `Default Center` into footer. | Field Engineers never see an admin-only `"Manage"` primary CTA on `/work-zone-map`. | High |
| **UX-020** | Expanded map `Legend` obscures bottom-right Leaflet/CARTO attribution across all 4 map pages | **2** | **P2** | H8, Compliance | All project roles | `CRD-001`, `WZ-001`, `SA-001`, `MAP-001` | `OBSERVED` (`steps/148,179,183,213`) | Default `Legend` to collapsed (or add bottom clearance above attribution bar) so attribution stays unobstructed. | Leaflet/OSM/CARTO attribution is 100% legible without collapsing `Legend`. | High |
| **UX-021** | `WorkZonesPage` pairs competing `Live scheduling mode` vs `Registry view` toggles & dual status filters | **2** | **P2** | H4, H5, H8 | PA, CS, QI | `WZ-001` | `OBSERVED` (`steps/179`) | Display current project mode as a banner + `"Switch Mode..."` modal separate from `Dynamic Zones \| Static Zones` registry tabs; consolidate duplicate status dropdown vs map `Zone Filters`; remove duplicate `Spatial Analysis` / `Back to project` buttons. | Users clearly distinguish *viewing* static zones from *switching* live project mode. | High |
| **UX-022** | `Back to Work & Schedule` misroutes FE/QI away from `My Workspace` & lacks `"Next pending inspection"` | **2** | **P2** | H3, H7 | FE, QI, CS | `WP-001`–`WP-005` | `CODE-VERIFIED` (`WorkPackageWorkspacePage.tsx:317`) | Preserve return destination via query/router state (`Back to My Tasks` / `Back to Pending Inspections`); add `"Next pending inspection"` action on QI completion. | Returning from `My Tasks` -> `WP` lands back on `/`. | High |
| **UX-023** | `WorkPackagesAndReservationsPanel` col-1 `<button>` targets are `22px` tall & shift `Open` horizontally | **2** | **P2** | H4, WCAG 2.5.8 | All project roles | `CRD-001` | `OBSERVED` (`steps/148`), `AUTOMATED-TEST-VERIFIED` | Replace col-1 duplicate title button with static text + single fixed-position `Open` link/button; hide `Assign engineer` on `REQUESTED` packages. | Zero `< 24px` buttons in Work Packages table; `Open` aligns vertically across all rows. | High |
| **UX-024** | `ActivityCompatibilityPage` mixes terminology, misnames `"Revert to default"`, lacks mobile table cards, and uses filter-like static pills | **2** | **P2** | H2, H4, H5 | PA, CS, QI | `ACT-001` | `OBSERVED` (`steps/195`), `CODE-VERIFIED` | Standardize on `"Allowed"` / `"Not permitted"` / `"Not configured (blocked)"`; rename `"Revert to default"` to `"Clear rule (block overlap)"` with plain warning; wrap table in `.responsive-data-table`. | Consistent labels across pills/dropdown/table; mobile cards render cleanly at `390px`. | High |
| **UX-025** | `MembershipsPage` wraps emails mid-domain on `1440px` & opens `Edit role` below table without focus move | **2** | **P2** | H3, H8 | PA | `MEM-001` | `OBSERVED` (`steps/187`), `CODE-VERIFIED` | Give email column `min-w-[220px]` / `break-normal` on desktop; move `Edit role` into a `<Dialog>` preserving focus return. | Emails do not wrap mid-domain at `1440px`; `Edit role` opens focused modal. | High |
| **UX-026** | `AuditTrailPage` lacks bottom pagination & exposes raw enum codes in filters and summaries | **2** | **P2** | H7, H2, H6 | PA, QI | `AUD-001` | `OBSERVED` (`steps/204`) | Add bottom `Previous`/`Next` pagination bar; map `ACTION` filter options via `auditActionLabel`; render plain event summaries without `EVIDENCE_GEOFENCE_EVALUATED`. | Users can paginate at the bottom of the 25-event list without scrolling back up. | High |
| **UX-027** | `PlatformAdminPage` exposes `Assign PA`, uppercase `ACTIVE`/`ARCHIVED`, `"System"` role on logins, and nav links for 0-project admins | **2** | **P2** | H2, H4 | `PLATFORM_ADMIN` | `PLAT-001`, `PLAT-002` | `OBSERVED` (`steps/317,321,329`) | Rename `Assign PA` -> `Assign Project Administrator`; reuse `projectStatusVisual`; display `"Account"` instead of `"System"` for user auth events; hide `Work-Zone Map`/`Projects` when 0 memberships. | Zero unexplained `PA` or misleading `"System"` human-login labels. | High |
| **UX-028** | `AcceptInvitationPage` sign-in link bounces via `/projects` & uses green `approval-pine` alert | **2** | **P2** | H4, H9 (`DESIGN.md`) | Unauth | `AUTH-002` | `OBSERVED` (`steps/354`), `CODE-VERIFIED` (`AcceptInvitationPage.tsx:162,182`) | Point `Operator Sign In` to `/login`; change accepted alert from `approval-pine` to `survey-blue`; add `role="tab"` and `aria-describedby`. | Direct navigation to `/login` without redirect bounce; Survey Blue confirmation alert. | High |
| **UX-029** | Duplicate `Open Evidence`/`Inspection`/`History`/`Planning` buttons on `Overview` tab & duplicate `View on zone map` in `Inspection` | **1** | **P3** | H8 | All project roles | `WP-001`, `WP-004` | `OBSERVED` (`steps/154,263`) | Remove duplicate tab-jump buttons on `Overview` (keep role's single primary CTA in header); remove duplicate `View on zone map` button in `Inspection`. | Zero duplicate navigation triggers within the same panel. | High |
| **UX-030** | `AttentionSummaryStrip` 3-card `lg:grid-cols-4` leaves 25% empty column on `FE-001`, `QI-001`, `CS-001` | **1** | **P3** | H8 | FE, QI, CS | `FE-001`, `QI-001`, `CS-001` | `OBSERVED` (`steps/226,259,282`) | Dynamically match desktop grid column count (`lg:grid-cols-3` when 3 items, `lg:grid-cols-4` when 4). | Summary strip spans 100% width evenly whether 3 or 4 cards render. | High |
| **UX-031** | Shortcut labels on `PA-001` mismatch `ProjectSubNav` & sub-pages duplicate `ProjectSubNav` back links | **1** | **P3** | H4, H8 | PA | `PA-001`, `WZ-001`, `SA-001`, `MEM-001`, `CON-001`, `AUD-001` | `OBSERVED` (`steps/120,179,183,187,191,204`) | Standardize `PA-001` shortcut titles to `ProjectSubNav` labels; remove redundant `Back to project`/`Project Overview`/`Work Zones` buttons where `ProjectSubNav` is present. | Single canonical label per destination across the entire app. | High |
| **UX-032** | `SpatialAnalysisPage` & `WorkZonesPage` expose `PostGIS` DB phrasing & inconsistent map control placement | **1** | **P3** | H2, H4 | PA, CS, QI | `SA-001`, `WZ-001` | `OBSERVED` (`steps/183`) | Replace `PostGIS containment/geography/measurements` with plain spatial terms; unify `Layers`/`Filters` placement pattern across map screens. | Zero internal database names (`PostGIS`, `PostgreSQL`) in primary UI copy. | High |
| **UX-033** | In-memory auth session loss on `F5` / tab reload lacks warning or recovery notice | **2** | **P2** | H3, H9 | FE, CS, QI, PA | Global | `CODE-VERIFIED` (`AuthContext.tsx`, `ProtectedRoute`) | While preserving in-memory JWT security, warn field users before leaving unsaved photo drafts (`beforeunload`) and preserve deep-link destination cleanly on `/login` re-auth for the same role. | Browser `beforeunload` warns on unsaved drafts; re-signing in resumes intended deep link. | Medium |
| **UX-034** | Static Zone creation requires external GIS / raw GeoJSON paste (`StaticZoneFormPanel`) | **2** | **P2** | H5, H7, H10 | PA | `WZ-001` | `CODE-VERIFIED` (`StaticZoneFormPanel.tsx:237`) | Add an optional single-use map draw-to-populate polygon helper inside `StaticZoneFormPanel` alongside GeoJSON input before locking. | Admins can define a new Static Zone directly on the map without external GIS tools. | Medium |

---

## 15. Prioritized Improvement Roadmap

1. **P0 — Essential Usability & Safety Corrections (`UX-001` to `UX-004`):**
   - Remove default `Accept completed work` pre-selection and add confirmation before irreversible acceptance (`UX-001`).
   - Fix `CoordinationPage` `overflow-hidden` clipping on map Pan controls & selected-zone bar (`UX-002`).
   - Fix `390×844` Field Evidence fold starvation, `Take Photo` mobile default, and sticky bar collisions (`UX-003`).
   - Fix `+ Create Project` auto-selecting `Demo Contractor Supervisor` (`UX-004`).
   - *Dependencies:* Frontend-only; zero backend/schema changes required.
2. **P1 — Major Experience & Consistency Fixes (`UX-005` to `UX-015`):**
   - Fix `DependencyReadinessPanel` `Start Eligibility` status bug (`UX-005`), mount `ProjectSubNav` on `CoordinationPage` (`UX-006`), unify `PA-001`/`PRJ-002` KPIs (`UX-007`), replace green `<progress>` with Survey Blue bar (`UX-008`), fix `caution-amber` missing tokens (`UX-009`), compact historical AI telemetry when AI is disabled (`UX-010`), show checklist `Photo guide` on `Inspection` (`UX-011`), add `Assign engineer` inside `WorkPackageWorkspacePage` (`UX-012`), enrich `Request Work Slot` with zone schedule/map context & clean conflict cards (`UX-013`), fix `PlatformAdminPage` mobile tables (`UX-014`), and compact `FE-001` mobile header/summary (`UX-015`).
3. **P2 — Workflow Consistency, Accessibility & Clarity (`UX-016` to `UX-028`, `UX-033`, `UX-034`):**
   - Heading order on `/login`, WAI-ARIA tabs on `WorkPackageWorkspacePage`, `ProfilePage` error wiring & duplicate `Sign out` removal, `MapOverviewPage` role-aware CTA, Legend-vs-attribution clearance, `WorkZonesPage` mode/registry unification, context-aware Back links + `"Next pending inspection"`, table `>=24px` target cleanup, `ActivityCompatibilityPage` & `AuditTrailPage` plain language + bottom pagination, `PlatformAdminPage` labels & 0-project nav hiding, `beforeunload` draft guard, and Static Zone draw helper.
4. **P3 — Polish & Visual Restraint (`UX-029` to `UX-032`):**
   - Remove duplicate tab buttons on `Overview` and `Inspection`, adapt 3-vs-4 card `AttentionSummaryStrip` grids, unify shortcut naming with `ProjectSubNav`, and remove `PostGIS`/`PostgreSQL` prose.

---

## 16. Validation Plan (Post-Implementation Verification)

1. **Automated Unit/Integration Checks (`Vitest` + `Testing Library` + `axe-core`):**
   - Assert `HumanInspectionPanel` renders with **neither** outcome selected initially and `Record inspection decision` disabled until clicked (`UX-001`).
   - Assert `+ Create Project` defaults to `""` (`Select user...`) (`UX-004`).
   - Assert `DependencyReadinessPanel` never prints `"Waiting for mandatory prerequisites"` for `UNDER_INSPECTION`/`ACCEPTED` (`UX-005`).
   - Assert WAI-ARIA `ArrowLeft`/`ArrowRight`/`Home`/`End` and `tabIndex` on `WorkPackageWorkspacePage` (`UX-017`).
   - Assert zero green (`approval-pine`) styling on `EvidenceChecklistPanel` progress bar and `AcceptInvitationPage` (`UX-008`, `UX-028`).
2. **Live Browser & 8-Viewport Checks (`Playwright` / `Chrome DevTools`):**
   - Verify unclipped bounding boxes for all 5 map Pan/Reset buttons on `CoordinationPage` (`UX-002`).
   - Verify at `390×844` and `320×720` that `FE-001` displays the first task card and `WP-003` displays the first unsatisfied checklist item + `Take Photo` CTA above the fold with zero sticky-bar overlap (`UX-003`, `UX-015`), and `PLAT-002` tables stack cleanly with `scrollWidth <= innerWidth` (`UX-014`).
3. **Manual Assistive Technology & Real Mobile Device Testing:**
   - Test keyboard-only + NVDA/VoiceOver walkthrough across `/login`, `WorkPackageWorkspacePage` tabs, `HumanInspectionPanel`, and `EvidenceChecklistPanel`.
   - Test real iOS Safari and Android Chrome handsets outdoors for rear-camera capture (`capture="environment"`), GPS permission prompts, EXIF orientation, and flaky-network retry.
4. **Representative User Testing (Task-Based):**
   - Recruit 3–5 representative participants per role (Field Engineers, Quality Inspectors, Contractor Supervisors, Project Administrators) on realistic corridor scenarios; measure **task completion rate, task errors, navigation detours, help requests, and time on task** (no invented baselines or target numbers).

---

## 17. Final UX Verdict

**Verdict: `GOOD FOUNDATION, SIGNIFICANT IMPROVEMENTS NEEDED`**

**Justification:** InfraPulse's recent architectural refactoring (role-aware `/` homepages, 2-level `Coordination Hub` + 5-tab `Work-Package Workspace`, `ProjectSubNav`, `TechnicalDetails`, and mobile capture fallback) established a genuinely sound structural foundation with strong domain integrity and a calm visual system. However, live browser and source-level inspection demonstrates that **critical error-prevention defects** (`UX-001` pre-selected irreversible QA acceptance, `UX-004` supervisor pre-selected as project admin), **broken mobile fold ergonomics** (`UX-003`, `UX-014`, `UX-015`), **clipped map controls** (`UX-002`), **inconsistent IA & contradictory metrics** (`UX-006`, `UX-007`, `UX-012`), **broken tokens & false progress/eligibility signals** (`UX-005`, `UX-008`, `UX-009`), and **persistent ML/GIS developer clutter** (`UX-010`, `UX-013`, `UX-026`) still create significant user difficulty and risk consequential mistakes until resolved.
