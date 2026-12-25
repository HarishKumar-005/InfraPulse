# InfraPulse | Screen requirements

**Phase 4 · Week 4** · [Strategy and token contract](INFRAPULSE-PRODUCT-REDESIGN-STRATEGY.md) · [Source audit](COMPREHENSIVE-UI-UX-PRODUCT-REDESIGN-AUDIT.md)

This is a proposed presentation specification. Each S number describes a route or state within a route, never an implicit new endpoint. The page names trace to [App.tsx](../../frontend/src/app/App.tsx). Screens share the normative requirements below and the strategy's §§7–8 and 13–16. Current behavior to preserve is specified under Contract. Client changes require implementation and tests. Future features are excluded from the release.

### Reading the cards

- **Frame** gives purpose, persona, hierarchy and dominant content in reading order. **Action** gives primary action first, secondary operations and what happens next. **Narrow** applies after the common tablet transformation. **States** are initial loading / empty / failure in that order, followed where useful by success or recovery. **Access** names the screen-specific keyboard or announcement test and motion code. **Contract** names current API dependencies and invariants.
- PL Platform Administrator, PA Project Administrator, CS Contractor Supervisor, FE Field Engineer, QI Quality Inspector. Members means authorized project roles under resource-specific filtering. PL requires independent membership. Writes require current server eligibility and active scope. All project pages first check IDs, membership, archive and object scope. Ineligible operations are absent, legitimate state locks explain why.
- [API shorthand](../api/API-REFERENCE.md) uses `/api/v1` as base. P = `/projects/{project_id}`, W = `P/work-packages/{work_package_id}`, E = `P/evidence/{evidence_id}`, A = `/platform-admin`. Subpaths on these letters denote existing service families, not new URL syntax. Project routes below inherit project detail and authentication. Package tabs inherit W, P and the draft guard. Use actual returned enums, IDs, timezone conversion and validation. Never replace backend rejection with client success.
- **Shared state contract** — render a named static skeleton on first fetch. Keep shell visible. A failed refresh labels retained same-scope data and disables unsafe actions until reconciled. Never retain records from a different user or scope. Retry the failed read. Preserve inputs on validation failure. Validate unknown writes through a read before any repeat. On denial drop protected content, identify access lost without naming hidden objects and offer an authorized return. Expired sessions follow existing refresh and sign-in behavior. Route chunk errors use RouteErrorBoundary. Exact human-readable errors precede technical codes.
- **Shared layout** — desktop bar 56px, compact breadcrumb, single title, one primary action per active region. At 768 portrait use Menu, one column and secondary disclosure. At 390/360 stack labels and full-width actions. Reflow at 320. All tables transform at 540px container width, preserving row actions, labels and header associations. See §16 for focus and target minimums.
- **Motion codes** — N instant route, F 120ms feedback tint, T 140ms incoming panel opacity, D 120ms modal fade, S 180ms drawer entry, G stationary GIS/imagery, U real measured progress only. Timing, easing and exit per §15. All become instant with reduced motion. Every page has an h1, skip link, named controls, visible focus and one status or alert per outcome.

### Route coverage

| Current React route | Screen contract |
|---|---|
| `/login` | S01 |
| `/invitations/accept` | S02 |
| `/profile` | S03 |
| `*` | S04 |
| `/` | S05–09 |
| `/platform-admin` | S10–13 |
| `/projects` | S14 |
| `/projects/:projectId` | S15 |
| `/projects/:projectId/contractors` | S16 |
| `/projects/:projectId/members` | S17 |
| `/projects/:projectId/activities` | S18 |
| `/projects/:projectId/checklists` | S19 |
| `/work-zone-map` | S20 |
| `/projects/:projectId/work-zones` | S21–22 |
| `/projects/:projectId/spatial-analysis` | S23 |
| `/projects/:projectId/coordination` | S24–27 |
| `/projects/:projectId/work-packages/:workPackageId` | S28–36 |
| `/projects/:projectId/audit` | S37 |

## Access and orientation

### S01 · LoginPage

- **Frame** — Public operator authentication. Simple wordmark, 420px form headed “Sign in to InfraPulse”, session notice, email, password, help. Wide view pairs the form with a narrow plain-language lifecycle explanation. No decorative metrics.
- **Action** — Sign in. Show/hide password without losing cursor, accept invitation, expand role explanation or contact administrator. No invented self-service reset.
- **Narrow** — Form first, fold help under it. Below 768 remove the side column. Allow natural scroll while keyboard is up.
- **States** — Checking session / blank form / one generic sign-in failure or field-specific format error. Resolve authorized destination after success.
- **Access** — N/F. Label required in words. Password visibility exposes state. Allow paste, password manager and Enter.
- **Contract** — POST `/auth/login` and existing `/auth/refresh`. Preserve return navigation, cookie and memory handling. No role selector.

### S02 · AcceptInvitationPage

- **Frame** — Invited PA. A 480px sequence with invitation verification, trusted project/email preview, account choice and outcome. Manual form has visible “Invitation token” label and instructions to use the supplied invitation.
- **Action** — Verify Invitation, then register and accept or sign in and accept. Wrong account shows switch-account path before submission. Success links to authorized project or sign-in.
- **Narrow** — Token field and button stack below 640. Wrap email safely. No raw fragment example as the only instruction.
- **States** — Verifying / paste form when missing / expired, invalid, revoked, mismatch or already used with appropriate reissue guidance. Never show unverified project data.
- **Access** — N/T. Associate field errors. Move focus to verified heading after explicit verify. Accessible account tabs.
- **Contract** — POST `/invitations/preview`, `/invitations/register-and-accept`, `/invitations/accept` and auth. Consume and clear fragment, preserve single-use and locked email. Never log tokens.

### S03 · ProfilePage

- **Frame** — All five roles. Account identity and read-only authorized project/role pairs first, display name and security in distinct forms. Show app timezone as a display convention.
- **Action** — Save name. Change password in its own section, warn about forced sign-out before confirmation. Technical details collapsed.
- **Narrow** — Identity, name, memberships and password stack. Each submit remains next to its own fields.
- **States** — Loading identity / no project memberships / isolated validation or stale session. Password change returns to sign-in with a clear notice.
- **Access** — N/D. Separate form names, password autocomplete and error links. Restore focus on cancellation.
- **Contract** — AuthContext, PATCH `/auth/me`, POST `/auth/change-password`, scoped projects. Preserve 12–128 password constraint and session invalidation. Never expose grants editing.

### S04 · NotFoundPage and protected failures

- **Frame** — Signed-in user recovering from a missing link. Plain heading, safe explanation and one destination.
- **Action** — My Workspace, or Platform Admin for platform-only accounts. Offer Projects if authorized. Invalid ID, denied access and unknown route require distinct language.
- **Narrow** — Short message with full-width link. No deep path echoed.
- **States** — Session resolution / missing page / recoverable route load error offers retry. Avoid redirect loops.
- **Access** — N. Move focus to new heading. Existing back path works without a pointer.
- **Contract** — ProtectedRoute, wildcard and boundary. No new lookup for an invalid ID. Do not expose resource existence on denial.

### S05 · MyWorkspacePage and shell context

- **Frame** — Resolve installation vs project scope. One selector with project, role, active mode and context. Scope appears before freshness. Empty state explains who can grant access.
- **Action** — Enter authorized default. Switch project, refresh current view, use permitted platform link. Mixed project roles remain project-specific.
- **Narrow** — Menu, selector and account. Role on next line if needed. Show combined queue scope explicitly.
- **States** — Resolving memberships / no projects with contact guidance or PL redirect / retry list. Invalid project parameter resets through existing resolver with notice.
- **Access** — N/S. Announce settled scope once. Focus returns to selector if navigation is vetoed.
- **Contract** — GET `/projects` and platform identity. Preserve ALL_SAME_ROLE eligibility in §10, active defaults and independent installation role. Guard all exits before changing scope.

## Role homes

### S06 · ProjectAdministratorWorkspace

- **Frame** — PA identifies the first unsafe setup gap. Setup summary, Needs Attention, acceptance fraction, blocked and unassigned counts, direct links. After setup place exceptions first. Reference plate 1A.
- **Action** — Continue first incomplete step or review highest priority available exception. Expand five checks, filter the register, inspect settings.
- **Narrow** — Show first unresolved item, “Show all checks” and a definition list. No second progress panel.
- **States** — Per-group skeleton / ready configuration with no work explains CS handoff / partial rule or requirement failure shows Unknown. No false setup-complete message.
- **Access** — N/F. Expose fraction and denominator, do not depend on bar colour. Each exception link names its destination.
- **Contract** — P, packages, memberships, contractors, zones, activities, rules and effective requirements. Check active CS and FE by contractor plus QI independently. Avoid a one-member heuristic. Share S15 totals. No new configuration lock.

### S07 · ContractorSupervisorWorkspace

- **Frame** — CS scans own contractor's exceptions, then Packages and Reservations. Include scope, open slot needs, assignment and scheduled work. “Showing 5 of N” when truncated.
- **Action** — Reserve Slot on a saved request or Request Work for a new one. View all exceptions, filter, assign where allowed, open package or inspect zone.
- **Narrow** — First request with one full-width verb, upcoming interval and More. Keep contractor name visible in modal.
- **States** — Fetch scoped lists / no assignments explains request prerequisites / retry failed group without clearing valid form. If no eligible zones, contact PA.
- **Access** — N/T/D. Count and filter state announced once. Return to invoking row after reservation.
- **Contract** — P, packages, reservations, lazy activities, zones and assignable engineers. Reuse S25–27. Never expose a competitor's private queue or assume all bookings are visible.

### S08 · FieldEngineerWorkspace · My Tasks

- **Frame** — FE needs the first actionable assignment. Project and task, zone, activity, interval, state, reason and action. Keep existing priority order and available filters. Include View zone and Open.
- **Action** — Ready → Start Work. In progress → Mark Work Completed with confirmation. Evidence needed → open checklist. Corrections → read reason. Blocked → View Blocker. Awaiting review and terminal tasks are read-only.
- **Narrow** — First task before secondary counts, 52px primary, short labels and 16px time. Zone preview returns to same task.
- **States** — Assigned skeleton / no assigned work or reset filters / partial project failure names only entitled scope. On stale task refetch state before retry.
- **Access** — N/D/G. Action named with package via accessible description. Announce resulting state once without duplicate toast.
- **Contract** — Scoped packages, decisions, zone detail, POST `W/start` and `W/submit-for-evidence`. Never enable based on elapsed time. No undo claim or offline write.

### S09 · QualityInspectorWorkspace

- **Frame** — QI sees pending first, ascending package update time. Row includes project, activity, zone, package, state and “Updated … IST”. Rework and accepted filters follow. Do not promise measured waiting time.
- **Action** — Review Inspection enters S32. Open Evidence for previous outcomes, view zone, return to retained queue. No bulk decision.
- **Narrow** — Single record cards with project before title, timestamp and main verb. Keep filter controls reachable on return.
- **States** — Group skeleton / queue clear only if all requested reads succeeded / incomplete project data and Retry. Remove settled item after refresh.
- **Access** — N/F. Say order in visible text. Restore next available row or queue heading, no forced opening.
- **Contract** — Package list and zone preview. True submitted-at ordering, photo totals and AI/geofence badges across a queue are future list-contract work. No per-row screening calls.

## Platform

### S10 · PlatformAdminPage · Projects & onboarding

- **Frame** — PL installation overview. Projects, Platform administrators, Audit tabs. Setup status filters and search over a directory. Selected project shows PA assignments, invitation state and archive action. Keep current setup attention categories.
- **Action** — Create Project. Select existing project for direct assignment, invite, revoke or guarded archive. A project detail here is installation scope only.
- **Narrow** — Directory and detail are sequential panes with Back preserving q, setup, status and selection. Keep delivery warning before filters when present.
- **States** — Table skeleton / create first project or reset filters / 403, detail failure and archive blockers with retry.
- **Access** — T/S/D. Named project link and current selection, roving tabs. Archive confirmation includes affected name.
- **Contract** — GET `A/projects` and detail, POST project admins, invitations, revoke and archive. Preserve tab, setup, q and projectId query parameters without replace loops. No provider switches or global operational configuration API.

### S11 · Create project and PA onboarding

- **Frame** — PL provisions one project. Dialog separates project fields, initial PA method and review. Clearly explain direct existing user, email invitation and self assignment. No open user provisioning.
- **Action** — Create once. On return show saved project and assignment or invitation result separately. Show server-provided one-time fallback link only in the authorized context with Copy now and explicit dismissal.
- **Narrow** — One column with radio choices, identity then review. Keep copy recovery in view without clipped URLs.
- **States** — Loading eligible users / no match offers permitted alternate method / failed delivery preserves project and permitted recovery. Duplicate or expired invite prompts current detail refresh.
- **Access** — D/F. Radio group legend, confirmation focus, copy status without reading sensitive link aloud.
- **Contract** — GET `A/users`, POST `A/projects` and existing onboarding actions. No storing invitations in history, analytics or persistent client cache. No duplicate creation on mail failure.

### S12 · Platform administrators

- **Frame** — PL manages installation authority. Distinct tab with active grants, eligible user search, consequences and revoke confirmation. Keep project role changes elsewhere.
- **Action** — Grant installation access to a selected existing user. Revoke only after confirming target and scope.
- **Narrow** — User and email wrap above a separate action row. No swipe revoke.
- **States** — Grant list loading / no additional eligible users / duplicate, last-admin or access error with refresh. Re-resolve privileges after a changed grant.
- **Access** — T/D. Use full identity in confirmation, safe initial focus. Announce updated list.
- **Contract** — `A/platform-admins` GET/POST, DELETE by user and eligible users endpoint. Last-admin protection remains server-owned.

### S13 · Platform audit

- **Frame** — PL reads installation actions. Time, actor, event and target first, safe identifiers under disclosure. Clearly label System audit.
- **Action** — Inspect event. Apply available filters and pagination, return to project setup via authorized link. Never edit.
- **Narrow** — One event per block with stacked metadata, timestamps kept together.
- **States** — Log skeleton / no matching events / retry preserves filters. Distinguish no access.
- **Access** — T/F. Ordered records and labeled disclosure. Previous/next controls include position.
- **Contract** — GET `A/audit-events`. Installation scope only. Invitation acceptance is informational blue, never human QA.

## Project operations

### S14 · ProjectsListPage

- **Frame** — Members find authorized projects. Search and status above name, role, lifecycle, available contractor total, updated IST and action. Include zone mode only if supplied. No per-row fetch.
- **Action** — Open project. Search name/role, filter Active or Archived, reset, paginate. Use a single-line 44px high link button with arrow and descriptive name context.
- **Narrow** — Full-width action at card foot. Move whole action below content before name becomes unreadable. Never break “Open project” mid-word.
- **States** — Table skeleton / no memberships vs no matches / retry current page. Refresh if last item leaves page.
- **Access** — N/F. Associated table headings and aria-current pagination. No click-only row.
- **Contract** — GET `/projects`. Respect actual paging and search scope, retain role labels and membership isolation. No PA creation control.

### S15 · ProjectDetailPage · Overview, reporting and settings

- **Frame** — Members see project facts, active mode, status, scoped operational summary, exceptions and reporting. PA settings group edit, validate mode change and archive. Keep setup details in one shared component.
- **Action** — Review filtered work. PA may edit project, validate and confirm mode switch, review cross-mode impacts, archive with blocking details. Return to originating catalog after guarded settings entry.
- **Narrow** — Stacked definition list, one progress bar and disclosure for settings. Keep archived notice above all work.
- **States** — Summary skeleton / “No active work packages” when denominator zero / partial source failure withholds dependent ratio. Reconcile server blockers before archive retry.
- **Access** — N/D. Text “X of Y active packages accepted”, cancelled count excluded and shown separately. No progressbar for undefined fraction.
- **Contract** — GET/PATCH P, POST archive, GET `P/zone-mode/validate` then PATCH `P/zone-mode`, work, reservations, activities and rules. Active denominator excludes cancelled. Limited roles see scoped numbers labeled accordingly. No invented cost, completion certificate, PDF export or contractor ranking.

### S16 · ProjectContractorsPage

- **Frame** — Members browse associated organizations and inactive status. PA sees roster first, optional active staffing coverage using authorized memberships. A single Add contractor drawer separates attach from create-and-associate.
- **Action** — PA selects an available organization or enters name and contact. Confirm deactivate or reactivate with affected project. Other members inspect only.
- **Narrow** — Cards retain identity and contact. Open form separately, return to inserted or changed row.
- **States** — Directory loading / first association or no available entries / duplicate or dependency refusal keeps selection and shows next step.
- **Access** — S/D. Explicit inactive checkbox and status in words. Never disclose membership details to roles without access.
- **Contract** — `P/contractors` list, available, attach, create-and-associate, PATCH/DELETE. Preserve association semantics. Profile endpoint availability does not create a new editing entitlement here.

### S17 · MembershipsPage

- **Frame** — PA team roster. One breadcrumb, active role coverage, role and inactive filters, search, member, contractor and status. Distinguish platform and project grants.
- **Action** — Assign existing user, edit role and contractor, deactivate or reactivate after confirmation. Require contractor on CS/FE only. Show impact on eligibility before submission where known.
- **Narrow** — Role coverage wraps, roster cards and separate edit sheet. Preserve row and filter on return.
- **States** — Parallel permitted reads / no assignable user directs to operator / 403, last-admin or invalid contractor keeps form safe.
- **Access** — S/D. Announce conditional contractor requirement, remove hidden inputs from focus, link errors.
- **Contract** — `P/memberships` CRUD and assignable-users/assignable-contractors. Membership read required. Invalidate affected scopes and identity. Do not infer current membership from a token.

### S18 · ActivityCompatibilityPage

- **Frame** — Members read symmetric pairs. List first, all/unconfigured/incompatible/compatible and rationale. Optional client matrix mirrors the list, one edit target per unordered pair including supported self-pairs.
- **Action** — PA edits rule, reads current reservation impact and confirms. Revert explicitly to unconfigured with fail-closed warning. No bulk rule dragging.
- **Narrow** — Default to labeled pair list. Matrix cannot be required for a write. Impact precedes confirmation.
- **States** — Loading activities and pairs / no activities distinct from missing rule / impact failure offers retry and never implies zero impact. Reconcile stale pair.
- **Access** — N/D. Each target names both activities and rule. Mark mirrored cells as references. Use same editor with list.
- **Contract** — `P/activities`, `P/activity-compatibility` and pair impact GET, PUT and DELETE. PA-only mutation and audit invalidation per strategy §18. No implied retroactive cancellation.

### S19 · ChecklistsPage

- **Frame** — Members inspect effective requirements per activity. Show inherited, project and inactive filters, source, code in details, required indicator, configured instruction and frozen-history notice.
- **Action** — PA adds a project item, overrides baseline, edits or confirms deactivation. Offer editable code suggestion only during creation, show collisions. Never silently rewrite stored identifiers.
- **Narrow** — Activity selector full width, each requirement as a labeled block. Keep baseline and override together.
- **States** — Loading current activity / no effective requirements with setup CTA for PA / validation or conflict preserves text. Ignore late responses from previous activity.
- **Access** — T/D. Read required/optional and source out loud. Link code hint and invalid state. Use explicit confirmation for deactivation.
- **Contract** — GET/POST `P/activities/{activity_type_id}/evidence-requirements` and PATCH/DELETE project requirement. Retain code rule `^[A-Z][A-Z0-9_]{1,63}$`, baseline immutability and frozen submissions. Invalidate correct project audit family.

## Spatial operations

All map screens inherit strategy §13 including tile error, imagery attribution, non-map paths, selection, patterns, import order and resize rules. Canvas must never be the sole path to a record.

### S20 · MapOverviewPage and zone preview

- **Frame** — Authorized members orient themselves in one selected project. Selector, active mode, Fit all zones, search over loaded zone names, read-only map and linked list. FE/QI View zone opens a compact single-zone dialog instead.
- **Action** — Select zone, fit chosen feature, open permitted Registry, Spatial Analysis or Work & Schedule route. Explicit clear. No drawing.
- **Narrow** — Map / List panes with selected name below toolbar. Preview dialog scrolls content while leaving Close available.
- **States** — Map placeholder / no memberships or no zones with role-aware guidance / layer reload distinct from tile retry. Remove prior selection before project switch.
- **Access** — G/D. Keyboard list and Fit all zones. Preview returns to originating task. Keep scale and attribution unobstructed.
- **Contract** — Project list, workZoneApi.list and zone detail. Current overview requests 50 projects at offset zero. Reuse existing listAll or paging for broader switcher coverage. Never claim every project is on the same map.

### S21 · WorkZonesPage · Dynamic catalog

- **Frame** — Members inspect registry, PA manages permitted drafts. Active project mode is a readout, View catalog a browsing control. Map beside searchable zone/status list and selected inspector.
- **Action** — PA creates draft, chooses drawing or GeoJSON, names and reviews geometry, saves then explicitly activates where eligible. Edit DRAFT only. Suspend with optional reason, resume or archive per server transition. Preserve preconfiguration rules.
- **Narrow** — Registry / Map / Details. Keep edit target and Cancel visible even while changing panes. Return to draft after JSON validation error.
- **States** — Zone loading / first zone or clear search / invalid rings, duplicate, transition conflict or unsaved navigation with Stay and Discard. Retain rejected draft.
- **Access** — G/D. Field-level error association, named status-change confirmation and non-drag geometry path. Keep selected state when validation fails.
- **Contract** — `P/work-zones` GET/POST, zone detail, PATCH draft and PATCH status. Preserve coordinate order, normalize through existing service, backend spatial validation and current project-mode checks.

### S22 · StaticZoneFormPanel and project mode

- **Frame** — Members see locked boundaries and activation. PA registers static reference with existing identifiers, name, geometry and required metadata. Caption “Boundary cannot be edited after registration”. Mark browsing inactive catalog as preview.
- **Action** — Draw before registration or paste GeoJSON, validate fields and confirm registration. Toggle activation independently. Change live mode only via S15 validation, with original assignment warnings.
- **Narrow** — Keep drawing and text input alternatives adjacent. Show immutability warning directly before submit.
- **States** — Catalog skeleton / no static zones / field-specific geometry, registration or activation failure. Preserve previous live mode on refusal.
- **Access** — G/D. Lock plus text. Associate every input with visible label, hint and error, aria-invalid and aria-describedby. No disabled geometry editor pretending to be editable.
- **Contract** — GET/POST `P/static-zones`, PATCH activation and separate zone-mode validation. Immutable boundaries and static identifiers stay distinct from dynamic work_zone_id. No reassignment of existing work on preview.

### S23 · SpatialAnalysisPage

- **Frame** — Members analyze current-mode geometry. Tools / map / results at wide width, using 260px tools, flexible map ≥420 and 320px results when space permits. At smaller widths choose panes.
- **Action** — Select source. Intersection shows shared area, relation and contact. Proximity takes positive radius and units. Distance chooses target and reports shortest distance. Buffer takes positive distance and returns temporary geometry. Run, fit result or clear.
- **Narrow** — Tools → Map → Results switcher, preserving values and chosen units. Result link focuses relevant geometry without panning all other views.
- **States** — Running with submitted parameters / no eligible comparison or no match / validation, aborted project switch or server failure. Discard late response. Show stale indicator or clear on parameter change.
- **Access** — T/G. Textual relation and values with units, semantic result table, 44px pane controls. Do not use colour to imply a conflict.
- **Contract** — Project zones, POST zone spatial-analysis and proximity-analysis. Preserve unit conversion, backend bounds and mode. Buffers are not persisted zones. Spatial contact alone never declares a reservation conflict.

## Scheduling and coordination

### S24 · CoordinationPage and WorkPackagesAndReservationsPanel

- **Frame** — Members coordinate permitted work. “Work-Zone Coordination Canvas”, Packages / Reservations, shared zone context, search, status and due filters, linked map and register. Package rows prioritize title, activity, schedule, reservation and readiness. Preserve contractor, engineer and all remaining fields in row detail.
- **Action** — Open package. CS can Request Work and recover eligible requests. PA/CS see permitted assignment and cancellation. Assigned FE retains execution actions. Focus zone, Filter to map zone, clear zone and expand remain distinct.
- **Narrow** — Default to register, toggle Map. Place critical state and time on card face. Actions open a labeled list, with one contextual primary visible.
- **States** — Independent list/map skeletons / no work vs reset filters / permitted partial content with retry for failed list. Never infer free time from failed reservations.
- **Access** — T/G. Preserve table headers, data-label, visible selection and keyboard map equivalent. Restore tab, filters and row after deep link.
- **Contract** — P, zones, packages, reservations, scoped confirmed list, activities and eligible engineers. Maintain query-parameter filters and back navigation, no replace loops or broadening project scope.

### S25 · WorkRequestFormPanel and ConflictResultCard

- **Frame** — CS only. Same dialog from S07 and S24. Left column contains project and contractor context, title/description, eligible zone and mode, activity, permitted assignment and IST start/end. Right contains visible confirmed intervals, preview and submission outcome.
- **Action** — Check availability or submit under existing validation. Proposed occupancy strip lists available confirmed records as intervals and accessible text. Show “Other bookings may apply”. Changes to predicate inputs invalidate preview. Preserve form and focus when adjusting time.
- **Narrow** — One column. Time strip becomes text list immediately above time fields. After check move to result heading with Adjust time link back to start input. Keep Close and draft protections.
- **States** — Eligible choices loading / no zone or activity explains PA handoff / missing rule, blocked check or changed availability. Never infer persistence from a blocked result. Display saved ID if returned.
- **Access** — D/F. Preserve “RESERVATION CONFLICT”, “1. Spatial Intersection”, “2. Time-Window Overlap (IST)” and “3. Activity Compatibility”. Announce one outcome, no flashing map. Explicitly state “Preview only” or “Saved”.
- **Contract** — POST `P/reservations/check` and `P/work-packages`. Preserve static zone_id with mode and dynamic work_zone_id payload. Adjacent end/start has no time overlap. Touching boundaries count. Missing compatibility fails closed. Commit rechecks under lock. A returned REQUESTED ID enters S26.

### S26 · ReserveExistingSlotDialog

- **Frame** — CS with eligible existing REQUESTED work. Lock displayed package identity, activity, contractor and original zone/mode. Present rejected or prior window where available and new IST fields.
- **Action** — Reserve Slot against the same package. Use Check availability for an advisory preview, inspect competing visible bookings, focus zone, adjust and retry only after known rejection. On confirmed save show slot and separate readiness. Return to same register.
- **Narrow** — Compact identity above editable window. Keep conflict summary and change-time link in one flow.
- **States** — Loading current request / already reserved or no longer eligible shows actual state / changed slot, stale project mode or ambiguous write reloads same package. Never fall back to create.
- **Access** — D/F. Dialog title includes package. Focus a named result after each explicit attempt, return to row on close.
- **Contract** — POST `W/reservation`, current W and scoped reservations. Preserve assigned_zone_mode over project default, lock checks and existing ID.

### S27 · AssignEngineerDialog and cancellation

- **Frame** — Active PA or same-contractor CS where permitted. Separate dialogs. Assignment shows existing engineer and eligible choices. Cancellation shows selected confirmed reservation, linked package, zone and interval.
- **Action** — Assign, reassign or unassign as currently allowed. For cancellation choose explicit confirmation and retain current reason fields. Never use the same verb for cancelling a dialog and cancelling a reservation.
- **Narrow** — Recipient or affected package above controls, secondary “Keep reservation”, danger button at bottom.
- **States** — Fetch engineers or current slot / none eligible directs to PA / state changed, access lost or invalid assignment triggers refresh. Announce unchanged assignment accurately.
- **Access** — D. Focus safe control and name affected record. Reserve explicit danger styling for final cancellation.
- **Contract** — Assignable engineers, PATCH `W/assign`, POST `P/reservations/{id}/cancel`. Assignment locked in progress, evidence pending and under inspection, terminal for accepted/cancelled. No cancellation once started or during rework, review or terminal states. Never infer reassignment permission from cancellation rights.

## Individual package

Keep the route with `?tab=overview|planning|evidence|inspection|history`. A valid explicit tab wins. QI defaults to inspection for under inspection, accepted or rework. FE defaults to evidence for in progress, evidence pending or rework. CS defaults to planning. PA blocked defaults to planning. Other cases use overview. Existing navigation state and draft veto apply before tab changes.

### S28 · WorkPackageWorkspacePage · Overview

- **Frame** — Authorized package readers. Back to origin, project and package title, state and one primary action. Compact lifecycle with three independent facts below it — reservation, accepted mandatory prerequisites and current execution or submission state. Show assigned mode, trade, zone, contractor, engineer, planned interval and latest decision where loaded.
- **Action** — Resolve the current eligible verb. FE start/complete, CS recover slot, PA inspect blocker, QI inspect pending work. Otherwise link to relevant read-only detail. Keep permitted assignment in More. Accepted leads to history.
- **Narrow** — Compact title and role, wrapping five tabs and current blocker before history. Primary appears once. No horizontal stepper scroll required.
- **States** — Project and package loading / no reservation or no predecessors with explicit separate facts / invalid ID, denial, readiness failure or inconsistent state suppresses speculative actions.
- **Access** — N/T. Accessible ordered stage list with current state, headings for parallel facts. Back restores original scope. Cancelled and rework branches are words, not misleading completed steps.
- **Contract** — GET P, W, readiness, decisions and confirmed reservations, existing mutations per S08/S26/S27. Never promote reserved to ready locally.

### S29 · DependencyReadinessPanel · Planning

- **Frame** — All scoped readers see readiness and named blockers where authorized. PA edits. Eligible non-FE roles get upstream → current → downstream diagram paired with list. Mark mandatory vs optional and acceptance.
- **Action** — PA adds prerequisite, confirms removal or follows authorized blocked predecessor. CS may recover requested slot. FE sees reason only within assigned scope.
- **Narrow** — Vertical relationship list with direction written out. Preserve count, status and edge actions.
- **States** — Loading independent readiness / “No mandatory prerequisites” distinct from unknown / cycle rejection, stale edge or inconsistent state. Keep server explanation, refresh impact.
- **Access** — T/D. Links include destination and relationship. Expose the same data without SVG. No drag-to-link requirement.
- **Contract** — `W/dependencies`, `W/readiness`, `W/impact-graph` where allowed, scoped package list and add/remove edge services. Do not request impact graph for FE. Mandatory predecessor ACCEPTED remains binding even with confirmed reservation.

### S30 · EvidenceChecklistPanel · Evidence

- **Frame** — All authorized readers. Assigned FE on active eligible package sees current cycle, exact correction reason if relevant, required fraction, first missing requirement, additional items and prior submissions. Frozen view explicitly labeled.
- **Action** — Open requirement, add another photo if permitted, review original or Submit for Inspection after current checklist and drafts resolve. In progress shows Mark Work Completed before any upload. Rework routes to S35.
- **Narrow** — One expanded item, always show mandatory label and count. Sticky submission bar reserves safe area and disappears during full-screen capture. No competing submission controls.
- **States** — Loading snapshot / CHECKLIST_NOT_CONFIGURED directs to PA, never interpreted as all satisfied / failed read, incomplete or upload error leaves actionable items. Show freeze receipt on success.
- **Access** — T/F. Ordered requirements with expanded states and count, focus first incomplete after validation. Submit explains lock consequence.
- **Contract** — GET `W/evidence/checklist`, history and decisions, POST `W/submit-for-inspection`. Required status comes from server. Preserve guard and snapshot, optional post-submission AI independent of submission success.

### S31 · EvidenceCaptureComposer, preview and upload

- **Frame** — Assigned FE only in EVIDENCE_PENDING. Selected requirement, guidance, camera/picker, draft preview, reported source and accuracy, transfer status. One draft row per selection.
- **Action** — Capture or choose original. Review, retake, remove unsent draft or upload. Retry known failed item individually. Explain that closing may discard unsent items. Preserve camera permission fallback and optional location where allowed.
- **Narrow** — Rear camera first for current mobile/coarse behavior. Native camera app and picker available. 52px shutter/primary, 48px controls, full frame in contain viewer. No gallery behind active camera.
- **States** — Permission request or GPS acquisition / no frame offers fallback / denied, timeout, unsupported format, poor accuracy, network failure or uncertain outcome per strategy §14. No local device durability claim.
- **Access** — U/G/D. Labeled shutter and file input, genuine progress value only if computable. Status announcements at start, failure, confirmation. Stop camera on leave.
- **Contract** — Multipart POST `W/evidence` and refreshed checklist. Preserve JPEG/PNG, fresh location logic, verification, draft guard, stream teardown and original integrity. Byte progress is a client change. No offline queue.

### S32 · HumanInspectionPanel · Review viewer and location

- **Frame** — Authorized readers, primarily QI. Current or historical submission, requirement, selected photo position and Photo/Map. Viewer on left, single authoritative geofence summary and review steps on right. No repeated location action.
- **Action** — Open original, previous/next, zoom/reset, inspect reported coordinates, switch cycle or compare via S35. PA/QI may re-evaluate where permitted. Continue to advisory or human review independently.
- **Narrow** — Viewer first. Previous and next buttons visible without gestures. One location disclosure below selected image, separate from AI. No sticky cover over an original.
- **States** — Original retrieval / no submitted images or no fix / hash or content error, unavailable zone, stale or failed location check. Clear mismatched image immediately. Preserve the operator’s authority under current rules.
- **Access** — G/T/D. Full view returns focus. Index announcement includes requirement and cycle. Location list exposes accuracy and all statuses from §14 without reliance on pins.
- **Contract** — Checklist, `W/evidence/history`, `E/content`, `E/geofence`, POST re-evaluate, authorized zone detail and decisions. Preserve data-geofence-status, private authenticated streaming and separate historical metadata.

### S33 · AIScreeningPanel · Advisory

- **Frame** — Scoped viewers. Dashed “AI ADVISORY — NON-BINDING” heading, selected photo and run time, classification state, criterion observations, uncertainty, tentative explanations and separate manual checks. Technical details last.
- **Action** — Review. Eligible active PA/QI may Run, Retry or Re-screen photo according to current predicates. History selector clearly identifies earlier runs. No automatic rerun on tab mount.
- **Narrow** — Stack findings under plain-language criterion. Keep unresolved limitations outside technical disclosure. Group model attempts below explanation.
- **States** — History request or pending / no run, off, unsupported or skipped / failed classifier, partial explanation, quota, disagreement or unavailable chain. Apply complete matrix in §14. No positive inference from missing data.
- **Access** — F/T. One terminal status per run, no timer chatter. Distinct region name, no check seal. Source and uncertainty read before explanation.
- **Contract** — GET `E/ai-screening` and package history where already used, POST eligible evidence run, 2500ms pending poll. Preserve nonterminal gate, auto-run, deduplication and advisory flag. No client model preference, self-reported score as accuracy or new human outcome.

### S34 · Human decision and recorded disposition

- **Frame** — Current active eligible QI sees a separate solid “HUMAN INSPECTION DECISION” panel, submission and cycle, unselected radio group, comments and correction reasons. Others see waiting or recorded outcome only.
- **Action** — Choose Accept or Request Corrections, Record decision, verify package/cycle/outcome and confirm. Include actual rework explanation with minimum combined length of five under current validation. Clear stale form on cycle switch with warning for unsaved text.
- **Narrow** — Stack radios with full labels. Confirmation puts identity before the final verb. Never default to acceptance. Show receipt and explicit Next pending inspection where available.
- **States** — Loading outcome / awaiting a current frozen submission / validation, concurrent 409 or permission loss. Refetch decisions, never replay automatically. After save show actor, time, result and returned downstream effects.
- **Access** — D/F. Fieldset and legend, focus first error, safe confirmation focus. Announce saved human result in a separate region.
- **Contract** — GET `W/inspection-decisions`, POST `W/inspection-decision`. Current UNDER_INSPECTION, active project, QI only. Preserve exact comments and reason payload rules. Historical cycles immutable. No machine veto or grant.

### S35 · Rework, resubmission and comparison

- **Frame** — FE sees prior inspector reason, cycle and source photo context above Reopen. QI sees the same reason beside chosen previous and current frozen photos. Explicit cycle labels survive comparison.
- **Action** — Assigned FE confirms Reopen for rework then follows S30/31 for fresh submission. QI compares manually matched items, returns to current review, decides via S34. Comparison is read-only client work.
- **Narrow** — One image with Previous / Current switch, persistent caption and reason. Never overlay two different viewpoints as a computed difference.
- **States** — Loading history / no previous cycle hides compare, unmatched item permits manual choice / one image failed keeps the other labeled. Reopen conflict reloads current state.
- **Access** — D/G. Name cycle and item on each selector. Do not transfer focus to a different decision when switching photographs.
- **Contract** — POST `W/reopen-for-rework`, decisions, history, originals, checklist and submit. Preserve supersedes links, frozen evidence and rework authority. No prior file copied as new proof.

### S36 · InspectionTimelinePanel · History

- **Frame** — Scoped readers follow a package across cycles. Ordered records with cycle, actor/role, transition, timestamp and reason. Distinguish submitted evidence, advisory results when present and recorded human decisions.
- **Action** — Inspect safe details or open project audit only when authorized. No edits or fabricated events from missing metadata.
- **Narrow** — One chronological line, wrap long comments, collapse technical identifiers.
- **States** — History skeleton / no inspection events / isolated timeline retry while current package remains usable.
- **Access** — T/F. Ordered list, text event labels, machine-readable times and clear disclosure controls.
- **Contract** — GET `W/inspection-timeline`. Preserve supplied order and scope. No FE/CS access to project audit through this route.

### S37 · AuditTrailPage

- **Frame** — PA and QI. “AUDIT HISTORY — APPEND ONLY”, project, applied filter summary, events with actor role, entity, action, request reference and IST. Separate technical payload from narrative.
- **Action** — Filter package, action, permitted actor, submission and date interval. Offer cycle picker after package selection from authorized history. Retain advanced exact ID input for valid cross-package searches. Reset and paginate above and below.
- **Narrow** — Active filter count opens drawer, summary remains. Event title then actor, time, reason and details. IDs wrap safely.
- **States** — Ledger skeleton / no events vs no matches / invalid date or ID, 403 or refresh error. Show stale state after failed reload. Never imply an event was deleted.
- **Access** — S/F. Filter labels include IST, announce result changes once and focus heading on page changes. Exact HUMAN_INSPECTION_ACCEPTED alone gets the approval treatment in audit.
- **Contract** — GET `P/audit-events`, scoped work packages, memberships for PA only, authorized submission history for contextual selection. Preserve exact IDs in requests, UTC semantics, immutable records and corrected cache prefix. No edit, delete or invented export.

## Layout references and handoff tests

![Project and coordination wireframes](shift-project.svg)

![Field and inspection wireframes](shift-evidence.svg)

![Platform onboarding and reservation recovery wireframes](shift-setup.svg)

Desktop and phone plates illustrate selected states. Here is the reading order for other recurring families. Brackets are controls. A vertical divider indicates adjacent panes that become successive regions in narrow mode.

~~~text
Access       InfraPulse       | Sign in / Verify invitation
             Role help        | Label → value → error → [Continue] → recovery

Platform     Projects & onboarding    Administrators    Audit
             [Search] [Setup] [Status]                 [Create project]
             Project rows     | Selected project → PA → invitation → delivery
             [Pagination]     | [Resolve] → archive and blockers

Standards    Project / Team & Standards                  [Add if authorized]
             [Activity] [Scope] [Search]                 Result count
             Name / source / requirement / status        [Edit]
             Drawer → current value → impact → validation → [Save]

Analysis     Project / Zones    [Tool] [Fit all zones] [Clear]
             Parameters       | Stationary map           | Result and units
             [Run]            | External legend          | [Focus zone]

Package      [Back] Project / zone / package             [Next action]
             State · booking · readiness · blocker
             Overview   Planning   Evidence   Inspection   History
             Prior work       → selected package         → affected successors

Audit        AUDIT HISTORY — APPEND ONLY                 [Filters]
             Applied scope · date range IST              [Reset]
             Time → actor → verb → entity → reason → [Technical details]
             [Previous]      page position               [Next]
~~~

For each card validate the default, narrow, failure and denied path before closing its slice. Cross-screen acceptance requires the following complete traces with no simulated authority.

| Trace | Expected observation |
|---|---|
| S10 → S11 → S02 → S06 → S15–19 → S21/22 | A single created project reaches an authorized PA. Viewing the other catalog never changes live configuration. |
| S07 → S24 → S25 → S26 → S27 → S29 | A conflicting request with an existing ID recovers without duplication. Confirmed booking and unmet prerequisite are simultaneously visible. |
| S08 → S28 → S30 → S31 → S30 | The assigned engineer can complete physical work and resolve permission or transfer failure. Only a confirmed submission freezes the cycle. |
| S09 → S32 → S33 → S34 → S35 → S30 → S32 → S34 | An unavailable explanation leaves visual findings intact. A human correction leads to new evidence, a read-only earlier cycle and an independent decision. |
| S34 → S36 → S37 → S06 → S29 | Persisted outcome, audit, project fraction and recomputed successors agree. No manual unlock. |
| S05 → S20 → S23 → S24 → S28 → Back | Roles, map selection and filters remain coherent. Switching project mid-read never reveals the previous project's records. |
