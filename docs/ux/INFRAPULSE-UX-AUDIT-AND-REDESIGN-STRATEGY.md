# InfraPulse — Complete UI/UX Audit, Usability Critique & User-Centred Redesign Strategy

**Date:** 2026-12-14  
**Scope:** Complete product-level UX, information-architecture (IA), task-flow, accessibility (WCAG 2.2 AA), and responsive desktop/mobile audit of InfraPulse (`frontend/`, `DESIGN.md`, `backend/app/core/permissions.py`).  
**Mode:** Read-only audit and redesign specification only (zero application code, CSS, schema, API, or feature-flag modifications).

---

## Audit Basis, Evidence Sources & Explicit Limitations

1. **Prompt Screenshot Note:** Seven screenshots were referenced in the review prompt, but none were attached to the message payload. Rather than guessing their contents, this audit directly inspected:
   - Every frontend route, page, component, service, and stylesheet under `frontend/src/` (including `index.css` L1–1574 and `DESIGN.md`).
   - Backend RBAC and endpoint authorization contracts (`backend/app/core/permissions.py`, `backend/app/services/dependency_service.py`, API routers).
   - **Live running Docker application (`http://localhost:5173`)** across desktop (`1440×900`) and mobile (`390×844`) viewports for **Project Administrator**, **Quality Inspector**, **Contractor Supervisor**, and **Field Engineer**, capturing actual rendered DOM heights, element widths, `.ui-badge` counts, bordered-container counts, network status codes, click depths, and visual screenshots (verified up through `final_step_70.png`).
2. **Explicit Limitation (`PLATFORM_ADMINISTRATOR`):** Live sign-in as `platformadmin@infrapulse.example.com` using the local demo credential returned `HTTP 401` (`"Invalid email or password."`). No password guessing was performed; therefore `/platform-admin` is audited strictly from source inspection of `frontend/src/features/platform-admin/PlatformAdminPage.tsx` and explicitly flagged where live layout measurement was unavailable.

---

## Part A — Executive Assessment

### 1. Overall UX Verdict
InfraPulse has a **strong, trustworthy domain engine** (strict RBAC, atomic 3D PostGIS reservation locking, immutable static boundaries, SHA-256 private evidence integrity, and advisory AI separation), **paired with an exhausting, developer-centric presentation layer** that forces operational users to read the database schema in order to complete basic daily work.

The interface reads like an engineering proof-of-concept dashboard where **every backend capability, intermediate safeguard, diagnostic counter, raw UUID, cryptographic hash, and system invariant was placed permanently on screen at equal visual weight**. Instead of guiding each user toward the one decision or action in front of them, InfraPulse acts as a "bookshelf of bordered cards" that requires heavy cognitive translation and extreme vertical scrolling.

### 2. Why the Current Experience Feels Complicated (Root Causes Measured Live)

| Root Problem | Direct Evidence (Measured Live & Verified in Code) |
|---|---|
| **1. Monolithic "Everything-at-Once" Coordination Screen** | `/projects/:projectId/coordination` simultaneously mounts `WorkZoneMap`, `WorkPackagesAndReservationsPanel`, `ConflictResultCard`, `WorkRequestFormPanel`, `DependencyReadinessPanel`, `EvidenceChecklistPanel`, `HumanInspectionPanel`, `AIScreeningPanel`, `EvidenceLocationMap`, `HumanDecision` ledger, and `Inspection Timeline`. On desktop (`1440×900`), scrolling `Surface Reinstatement — East Junction` (`UNDER_INSPECTION`) takes **`6,671.8px` (`7.41×` viewports)** for Admin and **`6,932.8px` (`7.70×` viewports)** for Quality Inspector, displaying **`62–64` badges** and **`85–86` bordered boxes** at once. |
| **2. Self-Defeating Grid Geometry at 1440px** | Above `1400px`, `.coordination-layout` splits into a left column (`828.8px`, inner `.atlas-panel` content width **`755.2px`**) and a `380px` `.workbench` right sidebar (`CoordinationPage.tsx:533-622`, `index.css:1378-1385`). Because `755.2px` falls **`44.8px` below `.inspection-layout`'s `@container (width > 800px)` breakpoint (`index.css:1373`)**, the inspection split-pane collapses into a single `4,500px` vertical stack while the `380px` `.workbench` ends around `~2,600px` — leaving **`~4,000px` of empty grey vertical void** down the right third of a `1440×900` monitor (`final_step_70.png`). |
| **3. Massive Cross-Panel Duplication** | Selecting one `UNDER_INSPECTION` package displays its `title`, `WP UUID`, `activity_code`, status badge (`UNDER_INSPECTION`), contractor name, and uploaded evidence list across **4–5 places simultaneously**: (1) Table row, (2) `PACKAGE WORKBENCH` sticky-style header, (3) `02 Readiness & dependencies`, (4) `03 Evidence & submission` (including full photo rows + `<EvidenceLocationSummary compact />` + SHA-256), and (5) `04 Quality inspection` (photo canvas + 5-field metadata + full `<EvidenceLocationSummary>` + `<EvidenceLocationMap>` + decision ledger). |
| **4. Role-Blind Entry & Task-Hostile Order** | Every role (`FIELD_ENGINEER`, `QUALITY_INSPECTOR`, `CONTRACTOR_SUPERVISOR`, `PROJECT_ADMINISTRATOR`) lands on `/` (`MapOverviewPage` defaulting to the first project) rather than their actionable queue. On mobile (`390×844`), a Field Engineer needs **4 clicks** plus **`~3,182px` of scrolling** past a map, a `2,227.6px` stacked package list, a `"Work requests can only be submitted by CONTRACTOR_SUPERVISOR"` notice, and a `02 Readiness` box (which triggers an unavoidable `403 Forbidden` `impact-graph` API request!) just to upload a photo. |
| **5. Developer Jargon & Diagnostic Clutter in Primary Workflows** | Users routinely encounter raw `UPPER_SNAKE_CASE` enums (`REWORK_REQUIRED`, `UNDER_INSPECTION`, `WORK_PACKAGE_SUBMITTED_FOR_INSPECTION`, `NOT_VISUALLY_VERIFIABLE`, `ACTIVITY_RULE_UNCONFIGURED`), full UUIDs, 64-character SHA-256 hashes, `dimensions × bytes`, millisecond GPS timestamps (`timestamp_delta_ms`), `chromium` permission prose, and literal markdown backticks (`` `AI_INSPECTION_ENABLED=false` `` in `AIScreeningPanel.tsx:430`). |
| **6. Unlayered Tailwind v4 CSS Cascade Bug (`index.css:180-271`)** | `.ui-field`, `.ui-button`, `.ui-badge`, `.ui-notice`, `.ui-dialog`, and `.ui-table` are authored outside `@layer` in `index.css`, so they silently override Tailwind `@layer utilities` (`pl-9`/`pl-8`, `min-h-11`, `max-w-lg`/`max-w-xl`, `text-[12px]`, `p-*`). Live browser evidence confirmed the search magnifying-glass icon overlaps placeholder `"Filter by name or role.."` on `/projects` (`179.2px × 40px`) and across contractor/member/zone pages. |

### 3. Top Strategic Priorities to Transform Usability
1. **Unbundle `CoordinationPage`** into task-focused sub-surfaces (`Schedule & Requests` table/drawer vs. full-width `Work Package Workspace` / `Inspection Split-Pane` with `Summary`, `Evidence & Inspection`, `Prerequisites`, and `History` tabs), reclaiming the wasted `380px` sidebar width and restoring a true side-by-side inspection layout.
2. **Adopt Role-Aware Entry & Filtering** so Field Engineers open straight to **"My Assigned Field Tasks"**, Inspectors open to **"Ready for Inspection Queue"**, Supervisors open to **"Request & Track Work"**, and Admins open to **"Programme Health, Conflicts & Zones"**.
3. **Establish Strict 4-Tier Progressive Disclosure** ("Operational First, Verifiable Diagnostics One Click Away") + plain-language label mapping in the presentation layer while preserving every backend invariant, SHA-256 check, audit trail, and AI/Human boundary.
4. **Fix the Global CSS Layer Cascade & Mobile Field Ergonomics** so search inputs don't collide, dialogs scroll safely, headings respect semantic hierarchy, and mobile engineers upload photos in 2 taps rather than 3,182px of scrolling.

---

## Part B — User and Role Analysis

Permissions below are verified directly against `backend/app/core/permissions.py` (`L9-L137`).

| Role | Verified Backend Permissions | Core Operational Goal | Information Needed **Immediately** | Information That Should Be **Secondary / Hidden** |
|---|---|---|---|---|
| **`PROJECT_ADMINISTRATOR`** | Full project config (`project:manage`, `membership:*`, `contractor:read`, `work_zone:*`, `work_package:*`, `reservation:*`, `evidence:read`, `inspection:read`, `ai_screening:run`, `audit:read`); **cannot** submit official human QA decisions (`inspection:decide`). | Keep the multi-contractor corridor moving cleanly without spatial conflicts, unconfigured rules, or stalled handoffs. | Project status & active zone mode (`Dynamic` vs `Static`); blocked/conflicted/overdue packages; unconfigured activity compatibility warnings; contractor roster & zone readiness alerts; quick links to admin setup. | Raw individual photo dimensions (`WxH`), EXIF/SHA-256 digests, millisecond GPS deltas, full JSON audit payloads, and inactive `"Work requests can only be submitted by CONTRACTOR_SUPERVISOR"` notices on coordination screens. |
| **`CONTRACTOR_SUPERVISOR`** | Contractor-scoped (`contractor:read`, `work_zone:read`, `work_package:*`, `reservation:*`, `evidence:read/submit`); **cannot** manage zones, rules, checklists, members, dependencies, or QA decisions. | Find eligible zones & free time windows, book non-conflicting slots for their crew, assign Field Engineers, and resolve rework fast. | Active zones available for booking (respecting current project `zone_mode`); immediate availability/conflict diagnosis when booking; their crew's package statuses, assigned engineer, schedule windows, and any rework defects returned by QA. | Cross-contractor project admin cards, disabled dependency-editing hints, raw UUIDs (`zone_id`, `contractor_id`, `work_package_id`), SHA-256 hashes, GPS accuracy telemetry, and audit internals. |
| **`FIELD_ENGINEER`** | Tightly scoped to own assigned contractor work (`project:read`, `work_zone:read`, `work_package:read`, `reservation:read`, `evidence:read/submit`); **cannot** book work, assign engineers, view cross-contractor impact graphs (`403`), run AI, or approve QA. | Open assigned work on a phone/tablet in the field, confirm boundaries, mark `Start Work` → `Mark Work Completed`, capture required photos clearly, and fix defects if returned. | Assigned package list (`Ready to start`, `In progress`, `Needs photos`, `Corrections required`); work boundary pin/map on demand; clear checklist requirements & photo guidance; 1-tap camera capture & `Submit for inspection`; inspector's plain-language rework reasons. | Cross-contractor tables, supervisor work-request forms ("restricted to CONTRACTOR_SUPERVISOR"), admin DAG dependency graphs (`403`), SHA-256 strings, `WIDTHxHEIGHTpx`, raw UTC ISO timestamps, `"self-reported metadata"` developer prose on every draft item, and AI screening settings. |
| **`QUALITY_INSPECTOR`** | Project-wide read + exclusive `inspection:decide` + `ai_screening:run` + `audit:read`; **cannot** create/modify zones, book work, assign engineers, or alter rules. | Quickly clear `Awaiting inspection` queue by viewing high-res original photos side-by-side against required criteria + geofence checks, optionally consulting AI advisory when enabled, and recording `Accept` or `Request corrections`. | Pending inspections count & package selector; high-resolution evidence photos (clean zoom & cycle switcher); checklist completeness & criteria list; clear geofence trust warning (e.g. "Outside zone" / "Submission-time GPS"); authoritative `Accept` / `Request corrections` decision form. | Duplicate `03 Evidence` drawer list repeating every photo on the right; disabled `"Work Request Submission"` notice card; `02 Readiness & dependencies` editor details; raw uploader UUIDs; raw AI disabled configuration alert (`AI_INSPECTION_ENABLED=false`) dominating above Human Decision; raw audit logs inline when not requested. |
| **`PLATFORM_ADMINISTRATOR`** | Installation-wide (`platform:project:*`, `platform:admin:manage`, `platform:audit:read`), strictly separate from project-level operational roles unless explicitly assigned. | Create projects cleanly, assign or invite initial Project Administrators, govern installation-level admins, and audit system events safely. | Project directory (name, status, active admins, pending invites); onboarding invitation status & fallback copy link; admin roster (`Active` / `Revoked`); global audit stream. | Direct project-level operational widgets; raw UUID actor fallbacks; unconfirmed one-click Archive/Revoke traps. |

---

## Part C — Screen-by-Screen Findings

| Screen / Component | UX Problem | User Impact | Severity | Recommendation |
|---|---|---|---|---|
| **Global Shell & CSS (`AppShell.tsx`, `index.css`)** | (1) Unlayered CSS primitives (`.ui-field`, `.ui-button`, `.ui-badge`, `.ui-notice`, `.ui-dialog`) in `index.css:180-271` override Tailwind utility classes. (2) Skip link hardcodes `"Skip to map workspace"` on every route (`AppShell.tsx:42`). (3) Timezone displays twice (`Chennai · IST` in sidebar footer `L74` and `Asia/Kolkata · IST` in header `L85`); `Operator Profile` duplicates avatar link (`L10, L88`). (4) Catch-all route (`App.tsx:60`) silently renders `MapOverviewPage` for mistyped URLs. (5) `.ui-dialog` lacks `overflow-y: auto`. | Search magnifying-glass icons overlap input text across 4 pages; modals ignore `max-w-lg`/`xl` and can clip vertically; invalid URLs fail silently; screen-reader users get inaccurate skip targets; mobile `<600px` 4-item admin top nav squeezes (`L1096`). | **P0** | Wrap `index.css` component classes in `@layer components`; add `overflow-y: auto` to `.ui-dialog`; keep timezone once; make Skip link dynamic per page; replace `*` fallback with an explicit 404 Not Found screen. |
| **`LoginPage` (`/login`)** | (1) `<aside>` `<h2>` (`L101`) precedes `<main>` `<h1>` (`L141`) in DOM order. (2) Unconditional `from` redirect lands everyone on `/` (`MapOverviewPage`). (3) No onboarding token link; unexplained `*` markers. | Heading order confuses screen readers; Field Engineers and Inspectors land on a confusing multi-project map rather than their tasks. | **P2** | Swap DOM/ARIA heading levels (`<h1>` on main form, `div`/`p` or post-`<h1>` heading for intro tagline); route fresh sign-ins to a role-appropriate default home. |
| **`AcceptInvitationPage` (`/invitations/accept`)** | (1) `"Operator Sign In"` link (`L161-167`) targets `/projects` (redirect bounce). (2) Invalid/expired token (`L232-240`) gives no UI to enter another token. (3) Tab buttons (`L303-322`) lack `aria-pressed`/`role="tab"`; form inputs lack `aria-invalid`/`aria-describedby`; `"Email"` repeats 3× (`L253, L333, L427`). | Invited administrators with an expired link hit a dead end; keyboard/AT users receive unassociated validation errors. | **P1** | Point Sign-In link cleanly to `/login`; provide `"Enter different token"` action on preview error; lock email read-only on Sign-In mode; add field-level `aria-invalid` + `aria-describedby`. |
| **`ProfilePage` (`/profile`)** | (1) Exposes raw `Account ID` UUID (`L164`) and pseudo-enum `PROJECT_OPERATOR` (`L157`). (2) Duplicate `Sign out` button (`L124`, already in `AppShell`). (3) Password inputs (`L261-328`) lack `aria-invalid` / error `aria-describedby`; technical copy `"revokes your current access token"`. | Unneeded technical clutter and duplicate exit controls; weaker form error accessibility for password validation. | **P3** | Move Account ID behind a subtle "Copy technical ID" disclosure; replace `PROJECT_OPERATOR` with `"Project member"` and `"for security, you'll be asked to sign in again"`; connect validation alerts via `aria-describedby`. |
| **`PlatformAdminPage` (`/platform-admin`, *Source Audit Only*)** | (1) Zero confirmation dialogs on `Archive Project` (`L646`), `Revoke` invite (`L787`), and `Revoke` platform admin (`L916`). (2) Broken ARIA `tablist` (`L422-450` lacks `aria-controls`, `tabpanel`, arrow keys). (3) All 4 tables lack `<caption>`, `scope`, and mobile card collapse (`.membership-table`); alerts (`L547,616,874,1006,1090`) lack `role="alert"` and padding; Create Dialog (`L1069`) lacks `autoFocus`; no link to project workspace. | Accidental one-click destructive archiving/revocation; broken mobile tables and keyboard tab navigation; admins cannot open a project directly after inspecting it. | **P1** | Add confirmation modals matching the rest of the app; complete `tablist`/`tabpanel` ARIA + arrow keys; wrap tables in `.membership-table` + `<caption>`/`scope`; fix `<Alert>` padding and add direct `"Open project"` links. |
| **`MapOverviewPage` (`/`)** | (1) Serves as forced home page for all 5 roles even when they don't need multi-project map browsing. (2) Heavy header wraps project selector, `ZONE MODE`, GPS coordinate telemetry (`Default Center 13.0827, 80.2707 · SRID 4326`), and role-agnostic primary CTA **`Manage Work Zones`** (`L105-111`) shown even to read-only Engineers/Inspectors. (3) Selected zone repeats in quick bar + `<WorkZoneMap>` footer strip; error alert (`L140`) has no `Retry` button; no link to `ProjectDetailPage`. | Read-only field users get a bright primary CTA (`Manage Work Zones`) that takes them to an administrative map they cannot edit; technical `SRID 4326` telemetry wastes header height above the fold. | **P1** | Make `/` a concise **Workspace Overview / My Queue** (or demote raw coordinates); gate/rename `Manage Work Zones` to `"View Work Zones"` for non-admins; add direct link to project overview and `Retry` on load failure. |
| **`ProjectsListPage` (`/projects`)** | (1) **Live verified bug:** Search magnifying-glass icon overlaps `"Filter by name or role.."` (`179.2px × 40px` input due to `.ui-field` overriding `pl-9`). (2) Every row repeats project link (`L197`) + `Open project` button (`L232`). (3) Hardcoded `limit: 50` without pagination; `Clear search` button (`L160`) <44px on mobile; `<Card tabIndex={0}>` lacks focus ring. | Search text is visually clipped/colliding on both desktop and mobile; silent cap at 50 projects. | **P1** | Fix `.ui-field` layer order so `pl-9` applies; keep single clear row action + show project `zone_mode` & summary count instead of raw `PROJECT_ADMINISTRATOR` badge clutter; add pagination & `:focus-visible`. |
| **`ProjectDetailPage` (`/projects/:projectId`)** | (1) **9-card navigation wall (`L436-477`)** lays out 4+4+1 asymmetric cards (`All projects` orphans on row 3 and duplicates Breadcrumb). (2) Repeats `ZONE MODE` 3× (`L423`, `L535`, `ProjectZoneModeControl.tsx:140`) and `my_role_code` 2× (`L420, L508`). (3) Shows raw `PROJECT ID: <UUID>` and raw `Bound Contractor ID` UUID instead of contractor name (`L526`). (4) Archive `<Dialog>` uses `<h1>` instead of `<h2>`. | Looks like an internal admin portal menu rather than a project summary; users cannot tell which sections are daily workspaces vs. one-time setup; raw contractor UUID is meaningless to humans. | **P0** | Replace the 9-card wall with persistent **Project Sub-Navigation tabs** (`Overview`, `Coordination`, `Zones & Spatial`, `Team & Rules`, `Audit`) + live operational health summary cards (Pending approvals, Open blockers, Rework items); resolve contractor name instead of UUID; fix Dialog `<h2>`. |
| **`WorkZonesPage` (`/projects/.../work-zones`)** | (1) Header packs **two competing mode toggles** side by side: `ProjectZoneModeControl` (`Dynamic Zones` \| `Static Zones`) AND `Inspect zone source` (`Active (DYNAMIC)` \| `Static Zones (Pre-configure)`), plus status filter, fit, draw/register, spatial analysis, and back link. (2) Segmented toggle buttons are ~30px tall (`py-1.5`). (3) Static Zone registration (`StaticZoneFormPanel.tsx:237`) only accepts raw pasted GeoJSON without a map-pick/draw helper. (4) Inspector `<dl>` displays `Zone ID` UUID, `Canonical Geometry SHA-256`, and `PostGIS MultiPolygon · EPSG:4326`; directory search overlaps icon; Dialogs use `<h1>`; duplicate status filtering vs `WorkZoneMap` filters. | First-time admins frequently confuse *previewing* static zones vs *switching* the project's live zone mode; raw GeoJSON-only input makes testing/registering static sectors painful without external GIS tools. | **P1** | Clearly separate **"Live Project Mode"** (status indicator + `"Switch Mode..."` modal/popover) from **"Zone Layer Tab"** (`Dynamic Zones` \| `Static Zones`); collapse `Zone ID` / `SHA-256` / `EPSG:4326` under `"Technical boundary metadata"`; add optional one-time map trace-to-GeoJSON helper before lock; fix `min-h-11` toggles and Dialog `<h2>`. |
| **`SpatialAnalysisPage` (`/projects/.../spatial-analysis`)** | (1) At `1280px`, `216px` nav + `304px` tools + `336px` results leaves only **`424px`** for `<WorkZoneMap>` (with floating layer/legend overlays inside!). (2) Below `1280px`, running analysis updates Results off-screen below the map without scrolling or focusing. (3) Heavy jargon (`PostGIS ST_Distance`, `MultiPolygon · EPSG:4326`), duplicated `Clear analysis` & `Clear results`, `<p>` instead of `<h2>` on `Analysis Tools`, unlinked validation alerts (`L977,1141`). | Cramped map canvas on mid-size laptops; confusing off-screen update on tablets/small screens; overwhelming GIS terminology for non-GIS planners. | **P2** | Collapse Tools + Results into a single tabbed left/right workbench (`Query` \| `Results`, switching automatically to `Results` on completion) so the map keeps >=`750px`; replace database phrasing (`ST_Distance`, `EPSG:4326`) with operational geometry terms. |
| **`ProjectContractorsPage` & `MembershipsPage`** | (1) Inline `Edit role` form on `MembershipsPage` (`L571`) opens below the table without moving focus or scrolling; header shows `PROJECT ID: <UUID>` and `"Back to workspace"` navigates to `/` instead of `/projects/:id` (`L393`). (2) Both pages suffer search-icon overlap (`.ui-field` overrides `pl-8`), `<44px` checkboxes (`min-h-9`), Dialog `<h1>` headings, no link between Contractors and Memberships, and raw enum strings (`RBAC Administration`, `"PostgreSQL"`). | Admins get stranded back on `/` from Memberships or think clicking `Edit role` did nothing; creating contractor-scoped members fails without a link to add contractors first. | **P2** | Fix `"Back to project"` route; open `Edit role` inside a clean `<Dialog>` (preserving focus); cross-link Contractors ↔ Memberships; move `PROJECT ID` out of header; fix `.ui-field` cascade & Dialog `<h2>`. |
| **`ActivityCompatibilityPage` & `ChecklistsPage`** | (1) Both omit `.atlas-page`, `<Breadcrumbs>`, `.membership-table-wrapper` mobile card stacking, `<caption>`, and `<th scope>`. (2) `ChecklistsPage` renders **3 overlapping tables simultaneously** (`Effective Checklist`, `Inherited Global Baseline`, `Project-Specific Requirements & Overrides`) — duplicating every requirement row 2–3×! (3) Saturated with jargon (`Fail-Closed Reservation Semantics`, `canonical UUID ordering`, `SUPPRESSED BY PROJECT`, `CHECKLIST_NOT_CONFIGURED`). (4) Silent mutation lockout when activity is inactive (`ChecklistsPage.tsx:398`). | Very heavy horizontal scrolling on phones; admins struggle to tell *which* of the 3 checklist tables to edit; silent missing buttons confuse admins when an activity is deactivated. | **P1** | Standardize `.atlas-page` + `<Breadcrumbs>` + `.membership-table`; consolidate `ChecklistsPage` into **1 Unified Checklist Table** with an `"Inherited Standard"` / `"Project Override"` filter pill; translate fail-closed copy into plain scheduling terms. |
| **`CoordinationPage` (`/projects/.../coordination`)** | **Worst offender (`6,671.8px` Admin, `6,932.8px` Inspector, `5,406px` Mobile FE).** (1) Combines Map + Register Table + `01 Plan` + `02 Readiness` (with background `403` impact-graph call for FE) + `03 Evidence` (duplicating photo list) + `04 Inspection Split-Pane` (crushed to `755.2px` so Evidence + AI + Human Decision stack instead of split-paning!) + `Inspection Timeline` on one continuous scroll. (2) Work table squeezes `UNDERGROUND_CABLE_INSTALLATION` across 3 lines, breaks `Inspec/t` and `UNDER_INSPECTIO/N` mid-word, and shows UUIDs in every row (`WP ...`). (3) Irrelevant role cards (`Work Request Submission` for Inspectors/Engineers) stay permanently visible. | Users drown in `62–64` badges and `85–86` cards; Inspectors waste `4,000px` of blank right sidebar beside a collapsed inspection stack; Field Engineers on mobile scroll `3,182px` past irrelevant forms/tables just to reach upload buttons. | **P0** | **Break into focused workspaces / tabs** (see Part F): (1) Map + Work Queue list + Book Work drawer/modal; (2) Full-width Work-Package Workspace with clean sub-tabs (`Overview & Tasks`, `Dependencies`, `Evidence`, `Quality Inspection`, `History`) and role-filtered card visibility. Fix table column budgets and button `whitespace-nowrap`. |
| **`AuditTrailPage` (`/projects/.../audit`)** | (1) Up to **6 raw UUIDs per event card** (`actor_user_id`, `entity_id`, `request_id`, `work_package_id`, `submission_id`, `human_decision_id`) plus UUID `Submission ID` filter (`L362`). (2) Raw action enums (`WORK_PACKAGE_STARTED`) & raw JSON `<pre>` (`L585`). (3) Pagination bar appears only at top, missing at bottom of 25-card ledger; no deep links to packages. | Compliance reviewers scan pages of hex UUIDs instead of human names/titles; jumping from an audit event to inspect the referenced work package requires copying UUIDs manually. | **P1** | Display human-readable titles/names prominently with interactive links to the work package; group raw UUIDs, `request_id`, and JSON inside a single collapsed `"Technical audit trace"` drawer/expander; add bottom pagination. |

---

## Part D — Information Reduction Matrix

### 1. Four-Category Information Classification

| Information Group | Current Location(s) | Required Audience | Category | Recommended Placement | Reason |
|---|---|---|---|---|---|
| **Work-package title, Plain-language status, Activity, Zone (+ `Static`/`Dynamic` tag), Contractor, Assigned Engineer, Schedule window (IST), Primary Next Action** | `WorkPackagesAndReservationsPanel` (mixed with UUIDs), repeated across `02 Readiness`, `03 Evidence`, `04 Inspection`, `PACKAGE WORKBENCH` header | All project roles | **Cat 1 — Essential at a glance** | **Single canonical Work Package Summary Header & clean Queue Table row** (no repetition across tabs/sub-cards). | Operators need instant orientation on *who, what, where, when, state, and next button* without reading UUIDs or duplicating the header 4 times. |
| **Clear actionable blockers & rework reasons** (e.g., `"Blocked until Trenching is accepted"`, `"Defects found: Missing warning tape photo"`) | Buried inside `DependencyReadinessPanel` or `REWORK_REQUIRED` alert at line 772 of `EvidenceChecklistPanel` + `HumanInspectionPanel` | Assigned Field Engineer, Supervisor, Admin, Inspector | **Cat 1 — Essential at a glance** | Top callout banner inside selected Work Package / Task card whenever `status` is `BLOCKED` or `REWORK_REQUIRED`. | Prevents errors and tells the operator *why* work cannot start or *what* must be fixed right at the top. |
| **Conflict diagnostics (3 dimensions: Spatial intersection, Time overlap, Activity rule)** | `ConflictResultCard` in `.workbench` | Contractor Supervisor, Project Admin | **Cat 1 (during booking) / Cat 2 (otherwise)** | Inside the **Request / Reservation Drawer** immediately after Check Availability or Submission. | Critical during scheduling; distracting clutter for Inspectors and Field Engineers. |
| **Mandatory evidence checklist items & photo guidance; Human inspection decision controls (`Accept` / `Request corrections`) & remarks; Reservation list** | Stacked vertically inside `.workbench` & `HumanInspectionPanel` | Field Engineer (checklist/upload), Quality Inspector (review/decision), Supervisor (reservations) | **Cat 2 — Important but secondary (task-specific)** | Dedicated role-relevant **Evidence / Quality Inspection / Reservations tabs** rather than stacked concurrently with planning and DAG graphs. | Shows upload tools to Engineers when executing and inspection split-pane to Inspectors when reviewing, eliminating 4,000px+ scroll overhead. |
| **Upstream predecessors, Downstream successors & Transitive Impact Graph** | Permanently rendered in `.workbench` (`02 Readiness`), firing `403` for Field Engineers | Project Administrator, Contractor Supervisor (planning) | **Cat 2 — Important but secondary** | Dedicated **`Prerequisites & Impact`** tab (with `impact-graph` queried only when tab active & user authorized). | Eliminates background `403` noise for Field Engineers and reclaims ~700px vertical workbench space. |
| **AI Visual Screening when enabled** (criteria outcomes & plain explanations; non-binding badge) | `AIScreeningPanel` (permanently huge dashed indigo card even when disabled) | Quality Inspector, Project Administrator | **Cat 2 (when enabled & results exist) / Cat 3 (when disabled)** | **Enabled:** Compact collapsible side card *below* or *beside* photo criteria; **Disabled (`ai_inspection_enabled === false`):** Single quiet 1-line status pill/note (*"AI screening unavailable — inspect original photos directly"*) with optional expandable details for historical runs. | When `AI_INSPECTION_ENABLED=false`, showing a huge purple card + disabled button + `Non-Visual & Deterministic Criteria` box pushes the actual `Human Inspection Decision` buttons far down the screen (`final_step_70.png`). |
| **Original photo `WxH` px, file size, MIME type, GPS lat/lng, accuracy `±m`, location-capture timestamp delta (ms), submission cycle lineage, PostGIS boundary distance (m), Geofence Re-evaluate button, `geometry_sha256`** | Inline on *every* draft (`EvidenceCaptureComposer`), *every* checklist item (`EvidenceChecklistPanel`), *and every* slide (`HumanInspectionPanel` + `EvidenceLocationMap`) | Quality Inspector (on anomaly / detail audit), Project Admin | **Cat 3 — Advanced details / Progressive disclosure** | Surface **simple trust badge** inline (*"GPS Verified inside zone"* / *"Outside zone — 540 m"* / *"Submitted without GPS"*). Move exact lat/lng, millisecond deltas, `WxH`, file size, and boundary distance inside an expandable **`Technical Photo & Location Details`** accordion or inside the photo Lightbox modal. | Preserves full forensic transparency for edge cases without forcing Field Engineers on 390px screens to scroll past millisecond deltas and coordinates for every single upload. |
| **Raw 36-char UUIDs (`project_id`, `work_package_id`, `contractor_id`, `uploaded_by`, `inspector_id`, `submission_id`, `request_id`), Full 64-char SHA-256 checksums, Raw JSON details, Backend enum tokens, Server config names (`AI_INSPECTION_ENABLED=false`), DB terms (`PostGIS ST_Distance`, `SRID 4326`, `PostgreSQL`)** | Everywhere: Page headers, table sub-rows, inspector headers, metadata grids, alerts, filter dropdowns | Developers, Compliance Auditors, Support engineers | **Cat 4 — Developer / Diagnostic** | **Never in primary headings, tables, or buttons.** Expose UUIDs, SHA-256 hashes, `request_id`, and sanitized JSON strictly inside **`Audit Trail → Technical Trace`** or a subtle **`Copy Reference ID / Checksum`** popover/drawer. Replace backend config/SQL strings with human operational copy. | Removes cognitive noise, fixes button/cell line-wrapping bugs, and eliminates system-internal leakage without removing any audit or integrity data. |

### 2. Required Plain-Language Terminology Translation (Presentation Layer Only)

Backend enums, API payloads, and audit records must keep their exact canonical values (`REWORK_REQUIRED`, `VISIBLY_SATISFIED`, etc.). The frontend UI should translate display labels consistently via `statusHelpers.ts`:

| Backend Canonical Enum / Copy | Current Exposed UI String | Recommended Human-Friendly UI Label |
|---|---|---|
| `WorkPackageStatus.REQUESTED` | `[PENDING] REQUESTED` | **Requested** |
| `WorkPackageStatus.RESERVED` | `[HELD] RESERVED` | **Slot reserved** |
| `WorkPackageStatus.BLOCKED` | `[HALT] BLOCKED` | **Blocked by prerequisites** |
| `WorkPackageStatus.READY_TO_START` | `[READY] READY_TO_START` | **Ready to start** |
| `WorkPackageStatus.IN_PROGRESS` | `[ACTIVE] IN_PROGRESS` | **In progress** |
| `WorkPackageStatus.EVIDENCE_PENDING` | `[ACTIVE] EVIDENCE_PENDING` | **Awaiting evidence upload** (for FE: **Upload photos**) |
| `WorkPackageStatus.UNDER_INSPECTION` | `[ACTIVE] UNDER_INSPECTION` | **Awaiting inspection** |
| `WorkPackageStatus.REWORK_REQUIRED` | `[REWORK] REWORK_REQUIRED` | **Corrections required** |
| `WorkPackageStatus.ACCEPTED` | `[SIGNED] ACCEPTED` | **Accepted** |
| `GeofenceStatus.WITHIN_ZONE` | `WITHIN_ZONE` | **Inside work zone** *(already sketched in `mapStyles.ts` `shortLabel`, unused in `EvidenceLocationMap.tsx:718`)* |
| `GeofenceStatus.OUTSIDE_ZONE` | `OUTSIDE_ZONE` | **Outside work zone** |
| `GeofenceStatus.BOUNDARY_UNCERTAIN` | `BOUNDARY_UNCERTAIN` | **Near zone boundary** |
| `GeofenceStatus.LOW_ACCURACY` | `LOW_ACCURACY` | **Weak GPS signal** |
| `GeofenceStatus.NOT_CHECKED` | `NOT_CHECKED` | **Not checked yet** |
| `VisualAssessmentOutcome.VISIBLY_SATISFIED` | `VISIBLY_SATISFIED` | **Visibly meets check** |
| `VisualAssessmentOutcome.VISIBLE_ISSUE` | `VISIBLE_ISSUE` | **Possible visual issue** |
| `VisualAssessmentOutcome.INCONCLUSIVE` | `INCONCLUSIVE` | **Unclear from photo** |
| `VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE` | `INSUFFICIENT_EVIDENCE` | **Not visible / missing view** |
| `VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE` | `NOT_VISUALLY_VERIFIABLE` | **Requires non-photo check** |
| Action / System Terms | `WORK_PACKAGE_SUBMITTED_FOR_INSPECTION`, `ACTIVITY_RULE_UNCONFIGURED`, `` `AI_INSPECTION_ENABLED=false` ``, `SRID 4326` | **"Submitted for quality inspection"**, **"Activity pairing rule not set yet"**, **"AI photo screening is turned off"**, *(move `EPSG:4326 / SRID 4326` to technical map footer)* |

---

## Part E — Proposed Navigation and Information Architecture

### Evaluation of Current vs. Candidate Architecture

1. **Primary Navigation (Global Shell):**
   Keep the clean 3–4 item ink-blue shell (`DESIGN.md` complies well aesthetically here), with **two critical improvements**:
   - **Home (`/`) becomes Role-Aware Workspace (`My Workspace`):** Shows the user's immediate operational summary & direct jump-in actions (e.g., *Field Engineer → Assigned Field Tasks*; *Quality Inspector → Pending Inspections*; *Supervisor → Available Zones & Crew Packages*; *Admin → Project Exceptions, Unconfigured Rules & Zone Modes*) alongside quick map entry (`/map` or embedded mini-map), instead of dumping an on-site Field Engineer onto a generic random-project corridor map. *(All existing URLs can be preserved for backward compatibility while making `/` smart or linking cleanly.)*
   - **Clean Chrome:** Remove duplicated `Chennai · IST` (keep once in header), keep profile access only on the top-right operator pill, make `"Skip to main content"` route-accurate, and route invalid paths to a clean 404 screen.

2. **Project Navigation (Persistent Project Sub-Header Tabs):**
   Eliminate the 9-card wall on `ProjectDetailPage`. Once inside any `/projects/:projectId/*` route, render a **sticky/persistent horizontal Project Sub-Nav** gated cleanly by permissions:
   ```text
   Projects / Metro Corridor Phase 1 (Demo)      [Active] [Static Zones]
   ┌────────────────────────────────────────────────────────────────────┐
   │ Overview │ Work & Schedule │ Zones & Analysis │ Team & Standards │ Audit │
   └────────────────────────────────────────────────────────────────────┘
   ```
   - **`Overview` (`/projects/:id`):** Programme KPI summary derived strictly from real records (Total/Blocked/Awaiting Inspection/Rework packages), Zone Mode control summary, Project details editor (`Edit`/`Archive`), and direct action links to exceptions.
   - **`Work & Schedule` (`/projects/:id/coordination`):** Houses **Coordination Overview** + **Work Packages & Reservations** + **Request Work Drawer**, and routes selected package inspection/execution cleanly into a focused **Work-Package Workspace** (instead of crushing 6 panels below the table).
   - **`Zones & Analysis` (`/projects/:id/work-zones`, `/spatial-analysis`):** Merges entry to Dynamic/Static Zones + Spatial Analysis under one unified spatial sub-bar without dual conflicting mode headers.
   - **`Team & Standards` (`/contractors`, `/members`, `/activities`, `/checklists`):** Clean sub-tabs inside one admin hub so Contractors ↔ Memberships and Activity Rules ↔ Evidence Checklists are 1 click apart.
   - **`Audit` (`/projects/:id/audit`):** Dedicated read-only compliance ledger (Admin & Inspector only).

3. **Critique of the 4-Workspace Coordination Model (Prompt Section 7):**
   Splitting the Coordination experience conceptually into **Overview**, **Work Packages**, **Work Package Details**, and **Evidence & Quality Inspection** is **directionally right**, with one essential refinement from observing actual InfraPulse workflows:
   - **Do NOT force Admins or Supervisors to hunt across 4 disconnected pages** just to compare the map polygon against a package row.
   - Instead, adopt a **2-Level Hub + Focus Workspace** inside `Work & Schedule`:
     1. **Level 1 — Coordination Hub (`/projects/:id/coordination`)**:
        - **Desktop 2-Pane Balanced Split (`55% / 45%` or collapsible top Map + full-width Work Register):** Shows **only** Project Zone Mode, Interactive Zone Map, Work Packages / Reservations Register (switching tabs cleanly), and a primary **"+ Request Work Slot"** button (for Supervisors) which opens a focused **Slide-Over Request Drawer** containing `WorkRequestFormPanel` + immediate `ConflictResultCard` diagnostics. Zero inline evidence checklists, zero AI screening, zero timeline cards on this level.
     2. **Level 2 — Focused Work-Package Workspace (`/projects/:id/coordination?package=<id>` or `/projects/:id/work-packages/:wpId`)**:
        - Replaces the cramped `755.2px` bottom stack with a **full-width (`100%` of `main`) single-package header + task-oriented tabs**:
          - **`Overview & Actions`** (essential summary + immediate next CTA: `Start Work` / `Assign Engineer` / `Cancel Reservation`)
          - **`Prerequisites & Impact`** (`DependencyReadinessPanel`, lazy-loaded only when opened/authorized)
          - **`Evidence Submission`** (`EvidenceChecklistPanel` — streamlined mobile-first capture & upload; auto-default tab when `FIELD_ENGINEER` opens `EVIDENCE_PENDING` / `REWORK_REQUIRED` package!)
          - **`Quality Inspection`** (`HumanInspectionPanel` — true side-by-side split pane with **`58%` left Evidence Photo & Map Switcher** and **`42%` right Sticky Decision & Criteria**, restoring `>=1000px` total width so `.inspection-layout` actually sits side-by-side on `1440px`!; auto-default tab when `QUALITY_INSPECTOR` opens `UNDER_INSPECTION` package!)
          - **`History & Audit`** (Supersession cycles + Chronological Inspection Timeline — kept completely out of the active inspection decision flow until clicked!).

---

## Part F — Proposed Screen Redesigns

### 1. Role-Aware Operational Home / Dashboard (`/`)

1. **Current experience:** Every role lands on `MapOverviewPage`, rendering an arbitrary first project's polygons, `SRID 4326 · 13.0827, 80.2707` telemetry, and a primary `Manage Work Zones` CTA regardless of permissions.
2. **Specific problems:** Zero task visibility; Engineers/Inspectors must make 4 clicks across 3 screens to find their pending work; read-only users see an admin-sounding primary button.
3. **Recommended structure:** Role-tailored action queue at the top + compact corridor map quick-preview card (or link `/map` for dedicated full-screen multi-project map browsing).
4. **Component hierarchy:** `WorkspaceHomePage` → `RoleSummaryHeader` → `ActionQueueList` (`Requires Your Action Today` derived strictly from authorized `/work-packages` across user projects) → `ProjectCardsGrid` (with status & zone-mode pill).
5. **Main actions:** Field Engineer: *"Open Photo Upload"* / *"Start Work"* (`1 click`); Inspector: *"Inspect Package"* (`1 click`); Supervisor: *"Request Work Slot"*; Admin: *"Review Blocked / Zone Modes"*.
6. **Hidden/consolidated:** Default lat/lng center telemetry, `SRID 4326`, raw project UUIDs, and disabled management buttons.
7. **Text wireframe (Desktop):**
```text
+------------------------------------------------------------------------------+
| InfraPulse  |  Your Workspace — Ananya (Quality Inspector)      [Chennai IST]|
+-------------+----------------------------------------------------------------+
|             | Ready for Inspection (2)                        [Open Map View]|
| [Workspace] | +------------------------------------------------------------+ |
|  Projects   | | Surface Reinstatement — East Junction  ·  Metro Phase 1    | |
|  Map View   | | Zone B (Dynamic) · Submitted 2h ago · 3/3 photos ready     | |
|             | |                                          [Review & Decide] | |
|             | +------------------------------------------------------------+ |
|             |                                                                |
|             | Your Projects (2)                                              |
|             | +----------------------------+ +-----------------------------+ |
|             | | Metro Corridor Phase 1     | | North Quay Package NQ-04    | |
|             | | Active · Dynamic Zones     | | Active · Static Zones       | |
|             | | 1 awaiting · 1 blocked     | | All clear                   | |
|             | | [Open Project]             | | [Open Project]              | |
|             | +----------------------------+ +-----------------------------+ |
+------------------------------------------------------------------------------+
```

---

### 2. Work-Zone Map (`WorkZonesPage` — `/projects/:id/work-zones`)

1. **Current experience:** Header shows `<ProjectZoneModeControl>` (`ACTIVE MODE: DYNAMIC` + `Dynamic Zones | Static Zones`) **plus** an `Inspect zone source` toggle (`Active (DYNAMIC) | Static Zones (Pre-configure)`), status filter, draw/register buttons, and map controls; Static Zone creation only accepts pasted raw GeoJSON.
2. **Specific problems:** Two mode switches in one header cause immediate mental confusion between *viewing* static sectors and *switching* the live project mode; inspector sidebar leaks `Zone ID` UUID and `Canonical Geometry SHA-256`; Dialogs use `<h1>`; `<36px` toggle height; search icon overlaps placeholder.
3. **Recommended structure:** Clear single **Project Mode Status Bar** (`Live Scheduling Mode: Dynamic` + `"Switch to Static..."` button) separate from **Zone Registry Tabs** (`Dynamic Zones (9)` | `Static Zones (2)`), collapsible map layer filters, and cleaner zone inspector.
4. **Component hierarchy:** `WorkZonesPage` → `ProjectSubNav` → `ModeStatusBanner` → `RegistryTabBar` → `SplitMapAndDirectory` (`WorkZoneMap` + concise `ZoneInspector`).
5. **Main actions:** `Draw new draft zone` (in Dynamic tab), `Register static zone` (in Static tab, with optional *Draw once on map to populate polygon* helper + GeoJSON option), `Activate` / `Deactivate`, `Switch Live Mode` (confirmation modal).
6. **Hidden/consolidated:** `Zone ID` UUID, `geometry_sha256`, and `EPSG:4326` collapsed inside `<details> Technical boundary record`; duplicate map vs. header filters consolidated.
7. **Text wireframe:**
```text
+------------------------------------------------------------------------------+
| Projects > Metro Corridor > Zones & Analysis                                 |
| Live Scheduling Mode: [Dynamic Zones Active]      [Switch Mode to Static...] |
+------------------------------------------------------------------------------+
| Tabs: [ Dynamic Zones (9) ]  [ Static Zones (2) ]    Filter: [All] [Draw +]  |
+---------------------------------------------------+--------------------------+
|                                                   | Search zones...          |
|                 Interactive Map                   | > DEMO-SEC-W  [Active]   |
|       (Vector Polygons + Pattern Legend)          |   DEMO-SEC-E  [Active]   |
|                                                   |--------------------------|
|                                                   | Selected Static Sector   |
|                                                   | Demo Sector West [Active]|
|                                                   | Code: DEMO-SEC-W · 600001|
|                                                   | Source: Demo Placeholder |
|                                                   | Boundary: Locked         |
|                                                   | [Deactivate Sector]      |
|                                                   | > Technical ID & SHA-256 |
+---------------------------------------------------+--------------------------+
```

---

### 3. Coordination Workspace — Overview & Register (`/projects/:id/coordination`)

1. **Current experience:** Stacks Map + Work Packages Table + `HumanInspectionPanel` + `AIScreeningPanel` + `EvidenceLocationMap` + `Timeline` + right `.workbench` (`01 Plan` + `02 Readiness` + `03 Evidence`) simultaneously (`6,671.8px–6,932.8px` tall, `64` badges, `85` boxes).
2. **Specific problems:** Table cramping breaks words (`Inspec/t`, `ROAD_RESTORATIO/N`), irrelevant supervisor/admin/inspection panels clutter every role, and opening a package spawns massive duplication.
3. **Recommended structure:** **Full-width Coordination Hub**: collapsible/compact Corridor Map on top (synced with table hover/selection), full-width scannable Register with tabs (`Work Packages (9)` | `Reservations (7)`), and a slide-over **"New Work Request"** drawer when Supervisors click `+ Request Work`.
4. **Component hierarchy:** `CoordinationHub` → `CollapsibleCorridorMapCard` → `CoordinationLedgerTabs` (`WorkPackagesTable` | `ReservationsTable`) → `RequestWorkSlideOverDrawer` (`WorkRequestFormPanel` + `ConflictResultCard`).
5. **Main actions:** Supervisor: `+ Request Work` (opens drawer with availability preview + instant conflict breakdown); All: filter by status / search, click any row or `"Open"` to enter the focused Work-Package Workspace.
6. **Hidden/consolidated:** Remove inline `WP UUID` lines under every title, remove permanent `"Work requests can only be submitted by..."` card, move single-package Readiness/Evidence/Inspection/Timeline into Level 2 (`Work-Package Workspace`).
7. **Text wireframe:**
```text
+------------------------------------------------------------------------------+
| Work & Schedule · Metro Corridor Phase 1    [Dynamic Mode] [+ Request Work]  |
+------------------------------------------------------------------------------+
| [v] Zone Map Overview (2 Active Zones · Click zone to filter table)          |
| +--------------------------------------------------------------------------+ |
| |        [Zone A — North Corridor]        [Zone B — East Junction]         | |
| +--------------------------------------------------------------------------+ |
+------------------------------------------------------------------------------+
| Tabs: [ Work Packages (9) ]  [ Reservations (7) ]  Status: [All] Search: [ ] |
| Package                         Activity        Zone       Crew / Engineer   |
| ---------------------------------------------------------------------------- |
| Surface Reinstatement — East    Road Resurface  Zone B     Alpha · Unassigned|
|   Status: [Awaiting inspection] · 08 Dec 10:00–14:00 IST         [Inspect ->]|
| Trench Excavation — North       Road Cutting    Zone A     Alpha · Demo FE   |
|   Status: [Upload photos (0/3)] · 06 Dec 09:00–13:00 IST         [Open ->]   |
| Fiber Conduit Installation      Cable Install   Zone A     Beta  · Unassigned|
|   Status: [Blocked by prereq]   · Waiting on Trench Excavation   [Open ->]   |
+------------------------------------------------------------------------------+
```

---

### 4. Work-Package Details Workspace (`/projects/:id/work-packages/:wpId`)

1. **Current experience:** Does not exist as a focused workspace — details are fractured across `02 Readiness` (`DependencyReadinessPanel`), `03 Evidence` (`EvidenceChecklistPanel`), `04 Inspection` (`HumanInspectionPanel`), and table rows.
2. **Specific problems:** Same title and status appear 5 times; role-unauthorized users trigger background `403` queries (`impact-graph`); no logical step flow.
3. **Recommended structure:** Clean persistent **Single-Package Summary Header** (Title, Plain Status Badge, Activity, Zone, Schedule Window, Contractor, Engineer, Primary Role CTA) + 4 clean horizontal tabs (`Overview`, `Evidence` / `Inspection`, `Prerequisites`, `History`).
4. **Component hierarchy:** `WorkPackageWorkspacePage` → `PackageSummaryBanner` → `PackageTabBar` → Active Tab (`PackageOverviewTab` | `FieldEvidenceTab` | `QualityInspectionTab` | `DependenciesTab` | `CycleAndAuditHistoryTab`).
5. **Main actions:** Context-driven primary button top-right (`Start Work`, `Mark Work Completed`, `Submit for Inspection`, `Record Decision`, or `Assign Engineer`).
6. **Hidden/consolidated:** Consolidated single header (eliminating 4 redundant sub-headers); History & Audit isolated in Tab 4; Prerequisites isolated in Tab 3 (with clear blocker pill in banner when blocked).
7. **Text wireframe:**
```text
+------------------------------------------------------------------------------+
| <- Back to Work & Schedule                                                   |
| Trench Excavation — North Corridor           [Awaiting evidence upload (1/3)] |
| Road Cutting · Zone A — North Corridor · Alpha Civil Works · Eng: Demo FE   |
| Window: 06 Dec 09:00 – 13:00 IST              [Submit for Inspection (1/3)]  |
+------------------------------------------------------------------------------+
| Tabs: [ Overview ]  [* Evidence & Photos (1/3) ]  [ Prerequisites (1) ] [History]|
+------------------------------------------------------------------------------+
| [Active Tab Content — full width, zero competing side panels]                |
+------------------------------------------------------------------------------+
```

---

### 5. Mobile-First Field Engineer Execution & Evidence Submission (`390×844`)

1. **Current experience:** `5,406px` scroll (`6.41×` viewports); `WorkPackages` collapses into `2,227.6px` of cards above a `3,254px` workbench containing `01` disabled notice + `02` Readiness (`403`) + `03` Evidence checklist with expanded draft telemetry grids (`UTC ISO`, `ms` deltas, `indigo privacy note`) on every staged photo.
2. **Specific problems:** Unusable one-handed on a job site; 4–5 steps and >3,000px scrolling to upload one required photo; raw millisecond/ISO metadata crowds out the `Upload` button.
3. **Recommended structure:** Mobile-first **"Field Task Card"** landing directly on the engineer's package: sticky bottom action bar (`Start Work` / `Submit for Inspection`), expandable checklist cards (only showing photo guidance + large `Take Photo` / `Choose Photo` buttons; thumbnails + simple *"GPS ready (±8 m)"* pill on drafts, hiding timestamps/deltas/privacy note under `"Location details"`).
4. **Component hierarchy:** `MobileFieldTaskView` → `TaskActionHeader` → `BlockerOrReworkAlert` (if `REWORK_REQUIRED`) → `RequirementAccordionList` → `CompactCameraCaptureSheet` → `StickyBottomSubmitBar`.
5. **Main actions:** Big (`>=48px`) **`Take Photo`**, **`Upload from Gallery`**, **`Submit for Inspection`**.
6. **Hidden/consolidated:** Suppress `Work Request Submission` notice, `DependencyReadiness` DAG impact graph, `SHA-256`, `WxH`, `UTC` millisecond deltas, and non-editable admin tables from the active upload flow.
7. **Text wireframe (Mobile `390px`):**
```text
+----------------------------------+
| <- My Tasks          [Chennai IST]|
+----------------------------------+
| Trench Excavation — North        |
| [Awaiting evidence upload]       |
| Zone A · Road Cutting            |
|----------------------------------|
| Checklist Progress: 1 of 3 ready |
| [=======-----------------] 33%   |
|----------------------------------|
| 1. Active Trench Excavation Zone |
|    Mandatory · 1 photo uploaded  |
|    [View 1 photo v]  [+ Add More]|
|----------------------------------|
| 2. Barriers & Warning Signage    |
|    Mandatory · Needs photo       |
|    Guidance: Capture perimeter   |
|    barricades & caution signs.   |
|    +------------+ +------------+ |
|    | Take Photo | | From Files | |
|    +------------+ +------------+ |
|    (Draft) IMG_01.jpg · GPS OK   |
|    [v Location details] [Upload] |
|----------------------------------|
| [ Submit for Inspection (1/3) ]  |  <- Sticky accessible bottom bar
+----------------------------------+
```

---

### 6. Quality Inspector Review & Decision Split-Pane (`1440×900`)

1. **Current experience:** Crushed inside `755.2px`, collapsing Evidence Canvas + `EvidenceLocationMap` (`2,142.2px` tall) vertically above `AIScreeningPanel` (showing disabled banner + non-visual criteria list) above `HUMAN INSPECTION DECISION` + `Inspection Timeline` (`2,601px` tall) = `4,743px` inspection block with `4,000px` blank void to the right.
2. **Specific problems:** Inspector must scroll past AI disabled warnings, non-visual criteria cards, `5` technical image fields, `2` location/geofence grids, AND an entire audit timeline just to inspect a photo and click `Accept` / `Request corrections`.
3. **Recommended structure:** True full-width **Desktop Split-Pane (`58%` Evidence Viewer | `42%` Inspection Decision Panel)** inside a fixed/viewport-conscious layout (`100dvh`-friendly):
   - **Left (`58%`):** Cycle switcher pills (subtle, defaulting to Latest) → High-res Photo Viewer + Photo Switcher thumbnails/pills (`1. COMPLETED_SURFACE`, etc.) + Compact Switchable Map Strip (`Toggle: Photo` \| `Location on Zone Map` — instead of rendering a separate `340px` Leaflet map permanently underneath!) + expandable `"File & GPS details"` (`WxH`, `SHA-256`, lat/lng, Re-evaluate geofence).
   - **Right (`42%`, sticky):**
     1. **Evidence Coverage & Criterion Summary** (`3/3 mandatory · Geofence: All inside zone`).
     2. **Human Decision Controls FIRST (`Accept Work` / `Request Corrections` + Defect Notes + Remarks + Confirm Button)** — always immediately actionable without scrolling!
     3. **Compact Advisory AI Row:**
        - *When `ai_inspection_enabled === false` and no runs exist:* Single compact subtle strip (`"AI Photo Screening: Disabled on server"`).
        - *When historical runs exist or AI enabled:* Compact collapsible drawer/card directly below Decision Controls (non-visual criteria moved into an `"Inspection Scope Info"` popover/expander so they don't push Decision buttons off-screen!).
     4. *Chronological Audit Timeline moved out* to the package's **`History`** tab!
4. **Text wireframe (Desktop `1440px`):**
```text
+------------------------------------------------------------------------------+
| <- Work & Schedule | Surface Reinstatement — East [Awaiting inspection]      |
| History Tabs: [ * Active Inspection (Submission #1) ]  [ Full Timeline (7) ] |
+---------------------------------------+--------------------------------------+
| LEFT PANE (58% — ~700px)              | RIGHT PANE (42% — ~500px, sticky)    |
|                                       |                                      |
| View: [ * Photo Viewer ] [ Zone Map ] | Checklist: 3/3 mandatory uploaded    |
|                                       | Geofence:  3/3 inside Zone B         |
| +-----------------------------------+ |--------------------------------------|
| | Completed Surface Wide View (2/3) | | YOUR INSPECTION DECISION             |
| |                                   | | (o) Accept Completed Work          |
| |     [ High-Resolution Photo ]     | | ( ) Request Corrections (Rework)     |
| |                                   | |                                      |
| |             [Expand Full-Size]    | | Inspection Remarks (Optional):       |
| +-----------------------------------+ | +----------------------------------+ |
| [< Prev]  [1. Before] [2. Final] [3>] | |                                  | |
|                                       | +----------------------------------+ |
| ------------------------------------- | [     Record Inspection Decision   ] |
| Trust: Inside Zone B · In-App Camera  |--------------------------------------|
| [v Technical Metadata (SHA-256, GPS)] | AI Visual Screening (Advisory)       |
|                                       | [Disabled on server — 1 past run v]  |
+---------------------------------------+--------------------------------------+
```

---

## Part G — Task-Based UX Improvements (Role Walkthroughs)

*Note: All click counts, scroll heights, and timings below are reported honestly — "Current" counts come from direct source inspection and live browser observation; "Proposed" values are design targets based on the proposed UI topology (not fabricated usability-lab test measurements).*

### 1. Field Engineer (Mobile `390×844` — Upload Photos & Submit)
- **Current (Measured Live):** Login → Lands on `/` multi-project map (**Click 1:** `Projects` → **Click 2:** Project → **Click 3:** `Coordination workspace` → **Click 4:** `Inspect` on assigned row) → scroll **`~3,182px`** past map, `2,227.6px` package cards, `"Work Request Submission"` notice, and `02 Readiness` (`403` error) → expand/pick photo → read 5-field UTC/ms draft box → `Upload` → `Submit for Inspection`. Total scroll height: **`5,406px` (`6.41×` viewports)**; high abandonment/mis-scroll risk.
- **Proposed:** Login → Lands directly on **`My Field Tasks`** showing `Trench Excavation — North (Awaiting evidence)` → **Click 1:** Open task (defaults straight to `Evidence` tab) → **Click 2:** `Take Photo` / select file → auto-attaches GPS quietly in background (`GPS OK` chip) → `Upload` → sticky bottom `Submit for Inspection`. **Estimated clicks: 2 navigation steps vs 4; estimated scroll: ~1.5 viewports vs 6.4×.**

### 2. Quality Inspector (Desktop `1440×900` — Inspect & Decide)
- **Current (Measured Live):** Login → `/` map → **Click 1–3:** navigate to Coordination → click `UNDER_INSPECTION` row → scroll through **`6,932.8px` (`7.70×` viewports)** across `62` badges and `86` boxes, encountering a stacked single-column Evidence Canvas (`2,142px`) + AI Disabled banner + Non-Visual Criteria box *above* the actual Human Decision radio buttons (`final_step_70.png`), while `4,000px` of right sidebar stands empty.
- **Proposed:** Login → Lands on **`Ready for Inspection (N)`** → **Click 1:** `Review & Decide` opens full-width **Inspection Split-Pane** (`Photo` on left, sticky `Accept / Request Corrections` at top-right). Cycle & photo thumbnails toggle cleanly beside the live decision form inside ~1 viewport height (`~900px`).

### 3. Contractor Supervisor (Desktop `1440×900` — Check Availability & Book Work)
- **Current (Measured Live):** Login → `/` map → **Click 1–3:** Coordination → see squeezed table (`UNDERGROUND_CABLE_INSTALLATION` broken across 3 lines, 6-line timestamps) on left (`755.2px`) while `Submit Work Request` sits squeezed inside `380px` `.workbench` alongside unrelated `02 Readiness` and `03 Evidence` panels (`3,564.4px` total).
- **Proposed:** Login → Lands on **`Schedule & Requests`** or clicks project → full-width Zone Map + spacious full-width Register → **Click 1:** `+ Request Work` opens a `520px` slide-over drawer strictly dedicated to Zone/Activity/Time selection, `Check Availability`, and inline `ConflictResultCard` diagnostics (with map highlighting the zone simultaneously).

### 4. Project Administrator (Desktop `1440×900` — Monitor Blockers, Conflicts & Setup)
- **Current (Measured Live):** Must jump between a 9-card wall on `ProjectDetailPage`, dual competing mode toggles on `WorkZonesPage`, 3 overlapping tables on `ChecklistsPage`, disconnected `MembershipsPage` (whose back button returns to `/`), and a `6,671.8px` `CoordinationPage` containing non-applicable upload/inspection panels.
- **Proposed:** Persistent **Project Sub-Nav** groups setup (`Zones & Analysis`, `Team & Standards`), while `Project Overview` immediately surfaces *Blocked Packages*, *Awaiting Inspection*, *Pending Rework*, and *Active Zone Mode* with 1-click drill-downs directly into the relevant tab.

---

## Part H — Prioritised Roadmap

| Priority | Initiative | Affected Files / Components | User Impact |
|---|---|---|---|
| **P0** | **1. Fix Tailwind v4 Unlayered CSS Cascade & Dialog Scrolling** | `frontend/src/index.css` (`L180-271`) | Immediately stops search icons overlapping input text across 4 pages, fixes oversized/clipped dialogs (`overflow-y: auto`), and restores `min-h-11` mobile touch targets and spacing tokens. |
| **P0** | **2. Unbundle `CoordinationPage` Layout & Restore Inspection Split-Pane** | `CoordinationPage.tsx`, `HumanInspectionPanel.tsx`, `EvidenceChecklistPanel.tsx`, `DependencyReadinessPanel.tsx`, `index.css` (`L1365-1385`) | Eliminates `6,671–6,932px` scrolling, `64` badges, `85` cards, `4,000px` empty right space, and `755px` container crushing so Inspection displays side-by-side (`1440px`) and Coordination table stops breaking buttons mid-word. |
| **P0** | **3. Mobile-First Field Engineer Workflow (`My Field Tasks` + Streamlined Capture)** | `AppShell.tsx`, `MapOverviewPage.tsx` (or new role-aware Home), `EvidenceCaptureComposer.tsx`, `EvidenceChecklistPanel.tsx` | Cuts mobile Field Engineer path from 4 clicks + `~3,182px` scroll to direct task entry and ~1.5 viewports; fixes `403` background `impact-graph` requests. |
| **P1** | **4. Domain-to-Plain-Language Labels + Collapse Cat 3/Cat 4 Diagnostics** | `statusHelpers.ts`, `AIScreeningPanel.tsx`, `EvidenceLocationSummary.tsx`, `EvidenceLocationMap.tsx`, `AuditTrailPage.tsx` | Removes literal UUIDs, 64-char SHA-256 digests, millisecond deltas, literal backticks (`` `AI_INSPECTION_ENABLED=false` ``), and `UPPER_SNAKE_CASE` enums from operational flows while keeping full technical detail accessible via disclosure. |
| **P1** | **5. Compact `AIScreeningPanel` When Disabled & Prioritize Human Decision Controls** | `AIScreeningPanel.tsx`, `HumanInspectionPanel.tsx` | Ensures human `Accept` / `Request Corrections` sits immediately visible at top-right; collapses disabled AI + non-visual scope cards into clean progressive disclosure. |
| **P1** | **6. Replace 9-Card `ProjectDetailPage` Wall with Persistent Project Sub-Nav & Consolidate `WorkZonesPage` Mode Toggles** | `ProjectDetailPage.tsx`, `WorkZonesPage.tsx`, `ProjectZoneModeControl.tsx`, `StaticZoneFormPanel.tsx` | Eliminates confusion between previewing inactive Static Zones vs. switching project mode; gives operators predictable persistent tabs across all project pages; adds optional trace-to-GeoJSON helper for static setup. |
| **P1** | **7. Consolidate `ChecklistsPage` 3-Table Duplication & Harden `PlatformAdminPage` Safety/ARIA** | `ChecklistsPage.tsx`, `PlatformAdminPage.tsx`, `AcceptInvitationPage.tsx` | Merges 3 duplicate checklist tables into 1 unified view; adds mandatory confirm dialogs on Archive/Revoke + proper ARIA tabs + link from invalid token recovery. |
| **P2** | **8. Standardize `.atlas-page`, `<Breadcrumbs>`, Mobile Tables, Dialog `<h2>`s, & Consistent Back Links** | `ActivityCompatibilityPage.tsx`, `ChecklistsPage.tsx`, `MembershipsPage.tsx`, `ProjectContractorsPage.tsx`, `WorkZonesPage.tsx`, `WorkPackagesAndReservationsPanel.tsx`, `AppShell.tsx` | Fixes heading-level violations (`<h1>` in `<Dialog>`s), fixes `"Back to workspace"` `/` bug on Memberships, moves `Edit role` into a proper modal, adds responsive `.membership-table` stacking everywhere, and makes Skip link route-aware. |
| **P2** | **9. Reclaim `SpatialAnalysisPage` Map Width (`Query \| Results` Toggle)** | `SpatialAnalysisPage.tsx`, `SpatialAnalysisResultsPanel.tsx`, `WorkZoneMap.tsx` | Expands `<WorkZoneMap>` from `424px` to `>750px` on 1280px screens; handles auto-focus/scroll on mobile results; switches map controls from `window.innerWidth` to container width. |
| **P3** | **10. Pagination, Clean Undefined Theme Tokens (`graphite-800/600`), & Error Retry Polish** | `index.css`, `ProjectsListPage.tsx`, `MapOverviewPage.tsx`, `AuditTrailPage.tsx`, `ProfilePage.tsx`, `LoginPage.tsx` | Fixes missing `text-graphite-800/600` tokens, adds bottom pagination on Audit Trail and lists >50/100 rows, adds `Retry` on `MapOverviewPage` errors, and removes duplicate `Sign out` / `timezone` text. |

---

## Part I — Final Product Recommendations

When the approved redesign is implemented, **a first-time user opening InfraPulse should never have to guess where they are, read an internal enum, or scroll 7 viewports to finish one task**. Specifically, every screen should pass five non-negotiable tests:

1. **Where am I?** — Clear project context (`Breadcrumbs` + unified `ProjectSubNav` + active `Dynamic / Static` mode pill) without raw UUID banners.
2. **What do I need to do?** — Role-first landing (`Field Tasks`, `Pending Inspections`, `Schedule & Requests`, `Project Oversight`) surfacing actionable work immediately.
3. **What is happening?** — Scannable, plain-language status labels (`Awaiting inspection`, `Blocked by prerequisites`, `Corrections required`) backed by visual non-color cues.
4. **What needs attention?** — Prominent top-of-panel alerts for missing checklists, rework defects, outside-zone GPS flags, or unconfigured activity rules—separated cleanly from routine audit history.
5. **What action should I take next?** — Exactly **one obvious primary button per context** (`Request Work Slot`, `Start Work`, `Upload Photo`, `Submit for Inspection`, `Record Inspection Decision`), while SHA-256 checksums, UUIDs, GPS millisecond telemetry, and raw audit payloads live respectfully one click away under **Technical Details & Audit**.

**Status:** Audit complete. Awaiting explicit review and approval before implementing any UI, navigation, or stylesheet changes.
