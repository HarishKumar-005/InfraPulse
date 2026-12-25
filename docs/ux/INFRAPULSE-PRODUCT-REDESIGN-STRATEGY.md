# InfraPulse | Product redesign strategy

**Phase 4 · Week 4 · Design proposal for the next release**  
[Screen requirements](INFRAPULSE-REDESIGN-SCREEN-SPECIFICATION.md) · [Primary audit](COMPREHENSIVE-UI-UX-PRODUCT-REDESIGN-AUDIT.md) · [Reference plates](#5-selected-direction)

## 1. Executive vision

At the start of a shift, two packages can both have confirmed slots on the same road. One crew can start. The other needs a predecessor to pass inspection. If a supervisor needs to open both records to explain that difference, the design has failed.

Make **the next legitimate action, its location and the reason it is available** readable together. Let people move from a project to a zone, from a zone to a package and from a package to the original evidence behind a decision. Preserve their place on return. A person arriving via a deep link needs the same context as someone who followed the whole route.

Three release tests define the experience.

- A supervisor recovers an existing request after a conflict without creating a second package. They can explain why preview, booking and permission to start differ.
- An engineer on a phone knows which photograph is missing, whether its bytes reached the server and what would be lost on leaving. They can find the inspector's exact correction request after a handoff.
- An inspector can identify what the picture shows, where the device reported its position, what remains unmeasured, what the model suggested and who actually signed off. Failed inference can never read as clearance.

**Reading key** — **Current** means documented or source-observed at the reviewed working tree. Unless identified as current, layout and interaction rules are **proposed UI** using existing contracts. **Client change** needs additional browser or frontend engineering, without a new domain operation. **Future** needs product approval, a new capability or an API change. All timing, dimensions, scores and targets are specifications or estimates, never measured user outcomes. Existing [DESIGN.md](../../DESIGN.md) governs shipping UI until a migration is separately approved.

### Evidence and limits

Read the complete audit including F-01–23 and appendices. Cross-checked the working tree on `v4.0` at `ed6e89b` including pending AI edits. The audit's branch label differs. [App.tsx](../../frontend/src/app/App.tsx) has **17 concrete paths plus the protected wildcard** and two pathless wrappers. Use that inventory over the audit's headline count. The audit's counts of 203 sub-12px declarations and 98 raw colours are baseline findings, not a new scan. The recommendations below reconcile its conflicting guidance on green at 100% and project switching.

| Basis | What to rely on |
|---|---|
| [README](../../README.md), [PRD](../PRD.md), [early architecture](../ARCHITECTURE.md), [architecture document](../architecture/INFRAPULSE-ARCHITECTURE-DOCUMENT.md), [local setup](../development/LOCAL-SETUP.md) | Keep the modular monolith, optional screening and private object storage. Older four-role and local vision summaries do not describe the whole current product. |
| [Project permission matrix](../authorization/RBAC_PERMISSION_MATRIX.md), [permission registry](../../backend/app/core/permissions.py), [API reference](../api/API-REFERENCE.md), [domain types](../../frontend/src/types/workPackage.ts) | Separate platform authority from four project roles. A broad permission such as `evidence:submit` alone cannot authorize a specific upload. Apply operation, assignment and state checks. Server responses govern. |
| [Workflow manual](../guides/INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.md), archived [coordination](../guides/assets/10-coordination-hub.png) and [tasks](../guides/assets/12-my-tasks.png) | The register capture shows wrapping identifiers and three stacked actions driving row height. The field capture spends a full row on counts before showing one ready and one blocked package. Prioritize row context and actionable work. Historical illustrations only. |
| [Field report](P2-MOBILE-FIRST-FIELD-EXPERIENCE-IMPLEMENTATION-REPORT.md), [inspection simplification](AI-INSPECTION-UX-SIMPLIFICATION-IMPLEMENTATION-REPORT.md), [AI-03](../ai/AI-03-MULTIMODEL-QUOTA-AWARE-VISION-EXPLANATION-IMPLEMENTATION-REPORT.md) | Retain draft guards, camera fallback, automatic screening when enabled and tentative explanations. The audit and AI report differ on model order. Read returned routing metadata rather than hardcoding model names, priority or availability. |
| [Workspace context](../../frontend/src/features/dashboard/workspaceContext.ts), [QI queue](../../frontend/src/features/dashboard/QualityInspectorWorkspace.tsx), [package host](../../frontend/src/features/coordination/WorkPackageWorkspacePage.tsx) | Multi-project aggregation has eligibility limits. Queue age uses `updated_at`, which is not necessarily submission time. Preserve explicit tab URLs and the role/status defaults. |

This is desk research and a design review. No authenticated walkthrough, private evidence inspection, usability study, accessibility certification, production telemetry or new application test run is claimed.

## 2. Research translated into decisions

External references provide patterns. InfraPulse contracts determine permissions and semantics. Specific visual values and priorities below are design judgments.

| Evidence | Applicable observation and InfraPulse decision |
|---|---|
| [Autodesk Project Home](https://help.autodesk.com/cloudhelp/ENU/BIM360D-Insight/files/GUID-B8E34523-1D53-4B40-92BE-9870DB9DC2CE.html) and [Autodesk Build issue references](https://help.autodesk.com/cloudhelp/ENU/Build-Issues/files/Issues_References_Attachments.html) | Permission-dependent project information and links from issues to related material support role-specific entry points. Keep a package link beside its zone and evidence. Avoid a universal project-health score. |
| [Procore inspection observations](https://v2.support.procore.com/en-ca/product-manuals/inspections-project/tutorials/create-an-observation-from-an-inspection/) | Deficiencies can be followed up in inspection context. Carry the human reason into the engineer's next cycle. InfraPulse already has rework, so a separate observation object would duplicate responsibility. |
| [Primavera P6 predecessors](https://docs.oracle.com/en/industries/construction-engineering/primavera-p6-professional/26/pro-user/addpredecessorrelationships-18743a.html) | Relationships have direction and a selected activity. Label the two sides “Must finish before this” and “Depends on this”, add the stricter acceptance rule, and constrain links to authorized project records. |
| [Trimble Access layer manager](https://help.fieldsystems.trimble.com/trimble-access/latest/en/layer-manager.htm) | Visibility and selectability are distinct. Lock reference geometry, mark hidden results, and make the drawing target explicit. Changing a display layer cannot alter scheduling rules. |
| [ArcGIS Field Maps forms](https://doc.arcgis.com/en/field-maps/latest/prepare-maps/) and [accuracy settings](https://doc.arcgis.com/en/field-maps/12.1/prepare-maps/configure-the-map.htm) | Put data entry next to the item being collected. Show the reported accuracy and source next to a photo without claiming survey-grade capture or ArcGIS offline functionality. |
| [Mapbox viewport filtering](https://docs.mapbox.com/mapbox-gl-js/example/filter-features-within-map-view/), [LearnOSM iD editor](https://learnosm.org/en/beginner/id-editor/) | A spatial view can drive a list and an explicit edit mode can anchor a drawing task. Here, preserve the register on pan. Only an explicit zone filter narrows operational work, since an offscreen blocker still matters. |
| [Leaflet API](https://leafletjs.com/reference.html) and [Geoman draw lifecycle](https://geoman.io/docs/leaflet/modes/draw-mode) | Invalidate size when containers change. Distinguish a created drawing layer from persistence. Disable editing on unrelated overlays. Keep existing libraries. |
| [Carbon tables](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/guidelines), [empty states](https://www.carbondesignsystem.com/building-blocks/core/patterns/empty-states), [notifications](https://www.carbondesignsystem.com/building-blocks/core/patterns/notifications) | One toolbar owns list search, filters and creation. Initial setup needs a first action, a filtered miss needs reset, and a failure needs recovery. Keep consequential notices beside the affected item. |
| [GitHub command palette](https://docs.github.com/en/get-started/accessibility/github-command-palette) and [Nielsen's heuristics](https://www.nngroup.com/articles/ten-usability-heuristics/) | Give frequent users a scoped jump list as well as visible links. Keep high-consequence operations out of shortcuts. Show system status, recognize instead of recall, and preserve user control through cancel and recovery. |
| [WCAG 2.2](https://www.w3.org/TR/WCAG22/), [APG tabs](https://www.w3.org/WAI/ARIA/apg/patterns/tabs/), [modal dialogs](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) | Set observable contrast, focus, keyboard, reflow and drag alternatives. Use links for routes and deliberate activation for expensive tabs. Return focus to the invoking control. |
| [Android / Material touch guidance](https://support.google.com/accessibility/android/answer/7101858) and [Apple motion guidance](https://developer.apple.com/design/human-interface-guidelines/motion), [reduced motion criteria](https://developer.apple.com/help/app-store-connect/manage-app-accessibility/reduced-motion-evaluation-criteria) | Use generous field targets and avoid simulated depth or large travel. The pixel sizes here are web product targets, not direct conversions from native units. |
| [CSS transitions](https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_transitions/Using_CSS_transitions), [reduced motion media query](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/%40media/prefers-reduced-motion), [Motion for React accessibility](https://motion.dev/docs/react-accessibility) | Explicit opacity and transform transitions suffice. If Motion is ever adopted, also suppress opacity and programmatic scrolling when required by our zero-motion policy. |
| [XHR upload](https://developer.mozilla.org/en-US/docs/Web/API/XMLHttpRequest/upload), [browser connectivity limits](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/onLine) | Transfer progress and a successful server write are separate signals. Network hints cannot establish reachability or veto a retry. |
| [TanStack Query invalidation](https://tanstack.com/query/latest/docs/framework/react/guides/query-invalidation) | Match the actual project audit prefix after settings edits. A stale audit immediately after a save undermines the operator's ability to confirm the action. |

## 3. Three product directions

Consider the same incident in each direction. A road restoration slot conflicts with utility work, is later reserved, then requires a new surface photo.

| Design decision | A · Drawing register | B · Corridor atlas | C · Shift handover |
|---|---|---|---|
| Principle and character | Document controller's desk. Methodical, compact, exact. Every record has a stable row. | Site engineer's survey. Spatial, open, exploratory. Start with where work occurs. | Foreman and inspector's handoff. Direct, calm, accountable. Start with who can act and why. |
| Colour and type | Limestone, charcoal, oxide red. Plex Sans 14 with mono IDs and ruled columns. | White, marine blue, ochre. Open 18px labels, restrained map type, broad margins. | Warm paper, ink rail, survey blue, amber exceptions. Plex Sans 16, tabular numerals, mono only for trace data. |
| Layout and navigation | Permanent module tree, filter bar, master table, right editor. | Full map, floating project locator, external layer rail, resizable register below. | Project switcher, role queue, record workspace with one action and a return path. |
| Home | Sortable exception ledger with grouped totals. | Project extent with selected corridor and activity facets. | First actionable row above counts on field devices. Setup exceptions first for administrators. |
| Map and conflict | Map is a row detail. Compare existing and requested times down two columns. | Focus common geometry and booking overlays. Time strip follows selected zone. | Open conflict inline with the request, adjust time, recover the saved record. Map and list can trade priority. |
| Package | Split form and event ledger with fixed column alignment. | Selected feature opens a package drawer over an adjacent map pane. | Dedicated five-tab detail, stage and cause above the work. |
| Engineer | Compact assigned register converts to record cards. | Tap a site, then choose assigned work. Poor when tiles fail. | Open the missing requirement directly, with a single thumb action and explicit transfer receipt. |
| Inspector | Review grid by cycle, criteria and disposition. Efficient comparisons, smaller images. | Photo and reported point share a split view. Location risks dominating quality. | Full original first, context beside it, comparison on demand, decision in a separate ledger. |
| Motion | Immediate swaps, row border emphasis. | Panel reveals around a stationary map. | Brief changes at the point of action, stationary geometry and photographs. |
| Strength and risk | Best for power users and audit. Dense for first-time or outdoor use. | Best for diagnosing spatial relationships. Weak for provisioning, network loss and non-spatial work. | Best for handoffs and recovery. Risk of hiding context and duplicating queue logic. |
| Cost and fit | Medium. Reuse tables, extensive mobile adaptation. Strong back office. | High. Persistent GIS state and focus management across routes. Useful planning mode. | Medium–high. Shared state presenters and role variants. Strong fit across all trades. |

## 4. Comparative evaluation

Judgment scale 1–5. One requires repeated context rebuilding, three is workable with accommodations, five supports the criterion directly. Scores are ordinal planning estimates. Total = sum of weight × score ÷ 5.

| Criterion | Weight | A | B | C | Deciding test |
|---|---:|---:|---:|---:|---|
| Task completion | 20 | 4 | 3 | 5 | Recover the original package and explain the next action |
| Learnability | 15 | 3 | 3 | 5 | First shift without training |
| Architecture | 15 | 4 | 3 | 4 | Deep link, switch and return |
| Craft and identity | 15 | 4 | 5 | 4 | Distinctive across map and non-map pages |
| Field use | 10 | 3 | 3 | 5 | One hand, unreliable connection |
| Accessibility | 10 | 4 | 3 | 4 | Equivalent keyboard path |
| Responsive design | 5 | 3 | 3 | 5 | Short laptop and narrow phone |
| Maintainability | 5 | 4 | 2 | 4 | Shared units with limited coupling |
| Trust | 5 | 5 | 4 | 5 | Trace a decision back to evidence |
| **Weighted /100** | **100** | **75** | **66** | **91** | |

C wins on field continuity and recovery. Its weakest point is cross-record comparison. Borrow A's fixed register and B's paired spatial view in the project layer. Keep both out of the engineer's capture path. Even giving ten points of weight from field use to identity leaves C ahead. Validate the ranking with real users before a broad rollout.

## 5. Selected direction

**Shift handover** uses a recognizable three-part header on each working record. Place the site and object at left, current condition and cause directly beneath, and one authorized next action at right. On phones the action moves to a reserved bottom area. A fine vertical rule continues down the record margin through history. It marks the selected row in a register, aligns related details on a photo and joins dated events in history. It never implies a physical route or percentage done.

[Project and coordination plate](shift-project.svg) · [Field and inspection plate](shift-evidence.svg) · [Onboarding and recovery plate](shift-setup.svg). These are schematic product references with illustrative states and synthetic geometry. No production data or real photographs. The appendix defines behavior where a plate shows only one state.

## 6. Identity and visual grammar

Keep the stacked layer mark and InfraPulse wordmark, remove tiny subtitles at constrained widths. Ink belongs to orientation, white to the record, paper to the surrounding space. Strong blue verbs, thin rules and aligned numerals do most of the work. Use sentence case and active verbs. Reserve uppercase for short authority labels, test-bound headings and actual codes in details. Write “Waiting for road cutting to be accepted” when the predecessor name is authorized, otherwise “Waiting for a required predecessor”. Never expose hidden names through hints.

Use existing SVG icons at 20px on a 24 unit grid, 1.75 stroke, 16px beside dense text, 24px for touch actions. Pair state glyphs with words. A check seal is exclusive to human acceptance. Use a clock for pending, pin for location, eye for visible observation, broken link for dependency, triangle for conflict. No decorative illustrations beyond a simple line drawing of the missing object in an initial empty state. Never substitute a stock image for evidence. Graphs require exact labeled values and an equivalent table. Favor a single acceptance bar, time intervals and dependency links over gauges. No financial or physical-completion inference from package counts.

## 7. Token contract

Extend the current Tailwind v4 theme. Names below expand literally, e.g. `survey-blue-700` becomes `--color-survey-blue-700`. Preserve existing aliases until consumers migrate. Keep one mirrored map fallback dictionary for SVG and test contexts, checked against the theme. Components consume roles rather than arbitrary hex values. Contrast values are calculated for flat sRGB pairs, rounded to two decimals. Test composites separately.

| Colour stems | Values in order | Role and contrast |
|---|---|---|
| paper-100 / drafting-0 / survey-50 | #F4F5F3 / #FFFFFF / #EAEDEB | Page, panel, table head |
| navigation / navigation-muted | #172F3D / #BBCBD3 | Rail, muted rail text 8.34:1 |
| graphite-900 / 800 / 700 / 600 / 500 | #202E37 / #33424B / #52616A / #5B6A73 / #5D6C74 | Primary and secondary on paper 12.74 and 5.86. Use 700 or darker for small copy |
| line-200 / 300 / control-edge | #DFE5E5 / #BEC8CA / #657985 | Decoration, grouping, essential input boundary on white 4.54 |
| survey-blue-700 / 100 / 800 / 900 | #245D78 / #E7F0F5 / #1C4B63 / #143A4E | Action, selected, hover, pressed. Pair 6.24, white on primary 7.21 |
| hazard-crimson-700 / 100 | #A12E40 / #FBECEF | Conflict, destructive, invalid 6.16 |
| fault-rust-700 / 100 | #994619 / #FFF0E5 | Rework or blocked work 5.81 |
| warning-700 / 100 | #754900 / #FFF4D6 | Uncertain, unconfigured, stale 7.07 |
| advisory-indigo-700 / 100 | #56538A / #EFEEF8 | AI provenance 6.09 |
| approval-pine-700 / 100 | #226344 / #E9F4EC | Persisted human acceptance only 6.34 |
| focus / focus-inverse | #0066B3 / #FFFFFF | Focus on white 5.91, white on rail |
| map-casing / map-selection / map-vertex | #FFFFFF / #123C56 / #093950 | Geometry separation, selection halo, handle |
| map-draft / active / suspended / archived | #485F70 / #145781 / #88470F / #555F68 | Lifecycle outlines only |
| map-conflict / blocked / unknown | #A12E40 / #994619 / #52616A | Concurrent overlays |
| map-comparison / nearby / overlap / buffer | #075F68 / #90500C / #932F55 / #005D83 | Temporary analysis with separate textures, never approval |

| Token family | Specification |
|---|---|
| `--font-sans` / `--font-mono` | IBM Plex Sans, Segoe UI, system-ui, sans-serif / IBM Plex Mono, Consolas, monospace. Reserve mono for IDs, hashes, coordinates. Use tabular figures for times and aligned counts. |
| `--text-{xs,sm,base,lead,section,title,display}` | Size/line px at 16px root, expressed as rem in delivery. 12/18 metadata, 14/20 table, 16/24 body and inputs, 18/26 task, 20/28 section, 26/32 title, 32/40 page. Phone title 22/28 (`--text-title-compact`). Minimum 0.75rem including map pins, attribution and captions. Never shrink to fit. |
| `--weight-{body,label,heading,strong}` | 400, 500, 600, 700. Headings −0.015em, codes 0, uppercase captions +0.04em. Max reading width 68ch. |
| `--space-{0,1,2,3,4,5,6,8,10,12,16}` | 0,4,8,12,16,20,24,32,40,48,64px. Related labels 4, controls 8, rows 12 vertical, panel padding 16/24, sections 24/32. |
| `--breakpoint-{sm,md,lg,xl,wide}` | 40/48/64/80/90rem (640/768/1024/1280/1440). Container breakpoints `--container-{cards,review,pair}` at 540/680/1040px. Use available inner width after padding. |
| `--layout-{rail,rail-small,bar,bar-phone,content,form,drawer}` | 216/184/56/52/1480/640/420px. Fluid map and review beyond content max. ≥1280 use 12 columns, 20 gap, 24 gutters. Tablet 8 columns 16/16. Phone 4 columns 12/16, gutters 12 below 360. |
| `--size-{control,touch,field,row}` | 40/44/48/52px minimum. Field primary 52px. Rows grow for wrap. See §16. |
| `--radius-{badge,control,panel,dialog}` | 4/6/10/14px. Use full circle for count dots with adjacent text only. Borders 1px, selected rule 3px, advisory edge 2px dashed, human record edge 2px solid. |
| `--shadow-{flat,menu,modal}` | none / 0 4px 14px rgb(23 47 61 / 12%) / 0 12px 36px rgb(23 47 61 / 20%). Scrim rgb(23 47 61 / 36%) for modal only. No elevated rows. |
| `--z-{base,map,sticky,menu,drawer,notice}` | 0/1/10/20/30/40. Isolate Leaflet stacking. Native modal top layer owns its feedback. Never cover its controls with global notices. |
| `--focus-width, --focus-offset` | 3px / 3px outline, inverse on dark, add white separation on imagery. Selected uses a persistent rule and label, separate from focus. |
| `--duration-{none,fast,change,panel}`, `--ease-{out,exit,linear}` | 0/120/140/180ms and cubic-bezier(.2,0,0,1), cubic-bezier(.4,0,1,1), linear. §15 is normative. |

**Interaction aliases.** Primary uses white on blue 700 → 800 → 900. Secondary uses blue text on white → blue 100 → survey 50 with control-edge. Destructive confirmation uses white on crimson, hover adds inset 2px ink, press adds underline. Disabled uses graphite 700 on survey 50, no hover or blanket opacity, adjacent reason. Use native disabled while pending plus visible status. Hide unauthorized writes. Show a readable reason for a temporarily locked authorized operation. Use aria-disabled only with event blocking when focus is needed for explanation.

## 8. Component and pattern library

Extend [existing primitives](../../frontend/src/components/ui/Primitives.tsx) and [layout](../../frontend/src/components/layout). Names are design contracts, not a mandate for a new file per item.

| Unit and variants | Anatomy, interaction and limits |
|---|---|
| AppShell / Sidebar / TopBar | One skip target, one main, primary navigation landmark, current link, switcher and profile menu. Compact drawer repeats destinations with text. No duplicate hidden focus targets. |
| Breadcrumbs / PageHeader | Parent link, object, role/status, one verb. Collapse middle crumbs first, expose full path on demand. Package Back restores list scope and invoking row. |
| ProjectSelector / Jump | Native select for short lists. For long lists use labeled search in a modal above ordinary destination links. Match authorized names and role. Optional client jump searches loaded destinations only. No command to mutate. |
| OperationalSummary / MetricCard | Horizontal definition list, number, unit, denominator, time and optional filter link. Counts come from the identical scoped collection as their target. Missing ≠ zero. Use a bordered card only for independent recovery. |
| Register / Table / RowActions | Caption, scoped headers, stable row key, first cell an accessible link, one adjacent action, More for infrequent actions. Keep Open project single-line with min-content width. Reserve space for longest action or stack a full-width button. Use a labeled sort button with aria-sort only where supported. |
| SearchField / FilterBar | Visible label, native clear or 44px clear target, result count, active filters and Reset. Search waits 250ms for URL replace, Enter flushes. Preserve typed text, reset page on filter changes. Show scope “Loaded page” if incomplete. |
| FilterPillGroup / SectionTabs | Independent pressed buttons for toggles, radio group for one filter, APG tabs for panels, anchors for destinations. Active tab has 3px underline and weight change. No nested buttons. |
| StatusBadge / StatusLine | Input domain + exact value + provenance. Icon and label stay paired. Unknown shows “Status unavailable” with code in details. Never use substring matching on ACCEPTED. |
| Button / IconButton | Primary, secondary, quiet text, danger final. Link for navigation. Pending retains width and verb with status, lock repeat clicks. Icon-only requires accessible action and object plus visible tooltip. |
| Field / Input / Select / Textarea | Visible label, required text, hint, example, value, inline error. On blur after editing or on submit, connect errors to fields, focus first invalid, preserve entries. Keep server constraints and option IDs. |
| TimeWindow | Start and end date/time, visible IST and date rollover, both endpoints repeated in review. Explain end-exclusive and validate end after start. Show current busy windows as supplementary text. |
| Dialog / ConfirmDialog / Drawer | Native guarded showModal and close. 480px confirm, 640px edit, up to 960px comparison/request, max-height 90dvh with scroll body. Name the object and consequence. Cancel first for destructive focus. A nonmodal inspector is an aside with a return link. On phones a modal sheet fits the keyboard and safe area. |
| TechnicalDetails / Tooltip | Disclosure for IDs, model attempts and diagnostics. Tooltip appears on focus and hover, dismiss with Escape, remains hoverable. Required instructions are always visible. |
| InlineNotice / Toast / Attention | Inline for blockers, partial data, one-time links and decisions. One polite toast for incidental success, 6s and pause on hover/focus, never sole evidence of a save. Critical failures use one alert. Attention is a derived queue link, not an inbox. |
| Timeline / ActionRecord | Ordered list, vertical ink line, actor and role, verb, object, IST, reason and safe expandable identifiers. Separate inspection history from project and system audit. |
| MapFrame / LayerPanel / ZoneInspector | Toolbar, bounded canvas, attribution, external legend, selected record. Read, edit, analysis and provenance variants share control dimensions. See §13. |
| RequirementList / EvidenceGallery / OriginalViewer | Required count, grouped cycle and item, explicit previous/next and index, protected original, metadata and full view. Never preload every original. |
| CaptureComposer / UploadRow | Camera, picker, preview, location source, unsent state, transfer, verification and retry per draft. Retain navigation guard through settlement. |
| LocationSummary / AdvisoryFinding / VerificationList | One device provenance panel, one machine region, one list of checks that cannot be established from imagery. No shared success stamp. |
| DecisionLedger | Current eligible QI form or immutable result or waiting message. No preselected outcome, correction explanation, confirm with cycle identity. |
| EmptyState / Skeleton / Progress / ErrorBoundary | First-use action, no-match reset, zero-queue completion or inaccessible scope. Reserve eventual geometry with static shapes, aria-busy and named status. Determinate only with real values. Boundary offers safe retry or reload with draft warning. |

### State lexicon

| Domain | Visible text and treatment |
|---|---|
| Work package | DRAFT Draft · REQUESTED Slot needed · RESERVED Reserved · BLOCKED Blocked (show actual cause) · READY_TO_START Ready to start · IN_PROGRESS In progress · EVIDENCE_PENDING Evidence needed · UNDER_INSPECTION Awaiting inspection · REWORK_REQUIRED Corrections requested · ACCEPTED Accepted · CANCELLED Cancelled. Neutral draft/cancelled, warning request, blue activity, rust rework/block, pine only for persisted human acceptance. Preserve required operational labels in controls. |
| Booking and preview | CONFIRMED Slot reserved (calendar, blue), CANCELLED Reservation cancelled (neutral). CLEAR No conflict found in preview, BLOCKED Conflict or missing rule per reason. Never re-label preview as Ready. |
| Projects, invitations and submissions | Active and invitation accepted use blue. Archived, revoked, expired and superseded use neutral plus reason. Submission DRAFT / SUBMITTED / SUPERSEDED use Draft / Submitted · frozen / Previous submission. A frozen photo is not a decision. |
| Decisions and audits | Solid ledger. Pine seal only for confirmed human ACCEPTED, its corresponding persisted package state and exact HUMAN_INSPECTION_ACCEPTED event. All aggregates blue at every percentage. Pending selection and confirm remain ink. Rework uses rust with reason. |

## 9. Information architecture

`/` resolves before rendering. Keep every path in the appendix. No speculative destinations. Route owners supply one context model to the shell.

~~~text
Account     Profile · Sign out                         Public    Sign in / Accept invitation
Platform    Projects & onboarding | Platform administrators | System audit
Project     My Workspace · Projects · Work-Zone Map
            Selected project > Overview and settings
                             > Work & Schedule > Packages | Reservations
                             > Zones > Registry & Map / Spatial Analysis
                             > Team & Standards > Contractors / Team / Rules / Checklists
                             > Audit
Package     Return to originating queue or register
            Overview | Planning | Evidence | Inspection | History
~~~

Desktop rail carries global destinations and current project links grouped under the selector. Expand a single subgroup inline. The bar holds parent path, project, role, account. Show the selector once, in the bar when the rail collapses. In a package replace the project link group with a return link and the five local tabs below the title. Keep the project available. No third tab tier. Tablet and phone use one Menu button and visible project and role. Use a single bottom action area on task screens instead of simultaneous global bottom tabs.

**Context protocol.** Resolve authorized projects on session initialization. Preserve explicit valid links over defaults. A switch opens the equivalent authorized section, otherwise the target overview or home. From a package always go to the target register, never reuse its ID. Guard drafts before any URL change. Remove old layers, blobs, selections, scoped filter IDs and pending data before revealing another project. Discard late responses. Browser Back restores the prior authorized URL, filter, scroll anchor and focused record when still present. If missing, focus list heading and explain. Preserve browser history for explicit destinations, replace transient search edits. No token, private URL, filename or sensitive notes in links. Local switcher search never changes authority.

## 10. Role-specific navigation

PL = Platform Administrator, PA = Project Administrator, CS = Contractor Supervisor, FE = Field Engineer, QI = Quality Inspector. Each user retains their own profile and sign-out. Platform and project memberships can coexist, never union their powers.

| Role and landing | Primary / secondary | Scope and search | Widgets, queue and first action | Exclude |
|---|---|---|---|---|
| PL · `/platform-admin` when platform only | Projects & onboarding, administrators, audit / profile, project workspace if separately entitled | Installation. Authorized directory by project, setup, user | Setup exceptions, outstanding invites and delivery follow-up. Create project or resolve selected onboarding | Project operations, evidence, settings and decisions without matching membership |
| PA · `/` project operations | Overview, Work & Schedule, Zones, Team & Standards, Audit / Projects, Map | One project and mode. Jump to authorized zones and packages in loaded scope | Staffing gaps, blocked work, unassigned work, accepted/eligible count. Resolve first setup gap or blocker | Platform grants, contractor submission, execution, human decision |
| CS · `/` contractor work | Work & Schedule, Zones / Project overview, contractors, read-only standards, Map | One contractor in one project. Search own register, scope visible on every request | Requests needing slots, conflicts, assignments and reservations. Recover existing first, otherwise Request Work | Other contractors' private work, members, project audit, rule writes, inspection decision |
| FE · `/` My Tasks | Tasks, assigned packages / Zone view, schedule, project references, read-only standards | Assigned work. Search task, activity, zone. Eligible all-project queue labels project per row | Rework, evidence, underway and ready counts as filters. Open assignment or current field action | Other assignments, graph, team, audit, reservation writes, AI trigger and decision |
| QI · `/` inspection queue | Inspections, package, Audit / Work & Schedule, Zones, read-only references | Project-wide review. Search authorized packages and zones, label project on combined queue | Awaiting inspection first, then rework and accepted filters. Review Inspection | Team administration, schedule mutations, evidence submission, dependency changes |

All four project roles retain Projects, Map, readable project overview, contractors, authorized standards and spatial analysis. Preserve hidden or unavailable actions on direct URL entry. Only show combined active queues when the existing resolver finds multiple active projects with one shared FE or QI role. Mixed roles use a named project. Never add an arbitrary role picker.

## 11. Five experiences and handoffs

1. **PL** starts from a selected project and its onboarding state. Choose direct assignment, invite or self where offered. Keep “Project created” independent from “Invitation delivered”. A failed email never prompts a second project. No fabricated account creation or operational settings console.
2. **PA** sees setup until coverage is established. Five checks cover active contractors, staffing by contractor plus independent inspector, usable zones in active mode, rule coverage and effective checklists. Missing or failed queries show Unknown. Include exceptions even after the first package. These are prompts, never new backend gates. Home prioritizes the next exception. Overview owns project facts, reporting and settings.
3. **CS** begins with existing requests. For a new one select a valid zone, activity, title, engineer where supported and IST interval. Read known bookings, preview, then commit. A conflict preserves editing context. A saved REQUESTED record changes the action to Reserve Slot on that record. Blocked dependencies are resolved separately by PA and predecessor acceptance.
4. **FE** reads project, zone, trade, time, status, blocker and next action together. Confirm physical completion separately from submitting evidence. Keep one checklist item expanded. On return from corrections show the original human explanation before the reopen action. Preserve old cycles.
5. **QI** selects the oldest updated pending package first, opens the current frozen submission, reviews originals, coordinates, advisory checks and other tests, records an independent decision and returns to the same queue. Acceptance may unlock successors only after server recomputation. Never auto-advance while a decision result needs reading.

## 12. Screen blueprint and layout index

The [screen appendix](INFRAPULSE-REDESIGN-SCREEN-SPECIFICATION.md) is normative for each route, state, dialog and narrow layout. Follow the IDs across the migration and test plan.

| Screen group | Dominant region | Supporting region | Small-screen priority |
|---|---|---|---|
| S01–05 access and context | Centered task or membership resolver | Help and scope | Label, entry, recovery |
| S06–09 role homes | Actionable ordered queue | Derived counts and freshness | First row before secondary metrics |
| S10–13 platform | Directory followed by selected onboarding | Delivery, authority and audit | Directory then explicit detail with Back |
| S14–19 project | Register or project record | Setup, editor or impact | Single record, action then details |
| S20–23 maps | Spatial canvas with external tools | Bound list and selection | Switch panes without losing draft |
| S24–27 coordination | Packages, reservations or request | Time and conflict explanation | Fix issue in place |
| S28–29 package | Stage, cause and next action | Dependencies and readiness | Blocker before diagram |
| S30–35 field and inspection | Requirement, original or decision | Provenance and prior cycle | One step and one submit surface |
| S36–37 history | Chronological record | Filters and technical details | Readable event, expandable context |

## 13. GIS and register specification

### Canvas contract

Keep [WorkZoneMap](../../frontend/src/components/maps/WorkZoneMap.tsx), [map config](../../frontend/src/config/mapConfig.ts), [map styles](../../frontend/src/components/maps/mapStyles.ts) and the separate evidence location map. Use the same frame on overview, zones, analysis, coordination, task preview and evidence. The toolbar sits above the canvas. The legend, failure notice, filters and selected summary occupy normal flow outside it. Keep attribution and scale readable. Only small zoom and established drawing controls belong on the canvas.

- At 1440×900, reserve 216 rail and 48 outer padding. Of the remaining 1176, allocate 760 map, 16 gap and 400 zone inspector on Registry. For coordination prefer 480 map, 16 gap and 680 register with two-line cells. Below 1040 inner width use top/bottom or map/list choice. At 1280×800, 184 rail plus 48 gutters leaves 1048. Target 56 bar + 64 heading + 48 tools + 520 map + 48 legend + 64 breathing room. Keep the body scrollable if text wraps. Never solve height by reducing type.
- Expanded view uses explicit height clamp(360px, 65dvh, 840px). Compact coordination uses 280px plus an expand button. Mobile map pane clamp(280px, 52dvh, 540px), preview 260px. Min-width and min-height zero throughout the flex chain plus explicit positive Leaflet child height. Render one map per active surface. On pane reveal invalidate size, without resetting user bounds.
- Order controls by task. Search zones, Filters with count, Layers, Fit all zones, Expand. Group secondary controls behind labeled More on phones. Drawing replaces that row with target, finish guidance and Cancel. Fit selected appears beside the selected zone. Selection never mutates a record.
- Show basemap, lifecycle references, operational exceptions and analysis in an external disclosure with visible/hidden and read-only labels. Only offer layers with data on that surface. Reuse existing filters. Keep selected state in the list if hidden, offer Reveal, and indicate hidden warnings outside the map. Edits target one unlocked draft. “View catalog” affects browsing. PA-only “Change project zone mode” opens validation in settings, with a guarded shortcut from the map.
- Preserve Positron raster attribution, configured provider and fallback colours. Native z18, overzoom to z22 without requesting unsupported tiles. Retain initial project bounds and fit padding, point/small extent guards and Chennai fallback (13.0827, 80.2707). A user pan, background refresh or panel resize never triggers a refit. On scoped project change remove prior layers and fit new authorized data once. Keep current remount until isolation and event cleanup are proven. Retry tiles without losing edits or work filters. No silent provider swap.

### Geometry grammar

Proposed values in CSS pixels. Draw white casing 4px wider than the base stroke. Treat stored geometry as the sole spatial source. Legend samples use identical widths, dashes, patterns and names in 44×24px swatches.

| Layer | Encoding | Additional cue |
|---|---|---|
| Dynamic draft | draft 3, dash 8 5, fill 10% | Draft and editable only when allowed |
| Dynamic active | active 3.5 solid, fill 16% | Active |
| Suspended | suspended 3.5, dash 12 4 2 4, fill 13% | Pause and suspension reason when available |
| Archived | archived 3, dash 2 5, fill 6% | Archive and read-only |
| Static | active 3 double casing or archived 3 dotted for inactive | Lock, static code and activation. No draft lifecycle |
| Conflicting Work Zone | conflict 4, dash 10 4 outside casing, 45° hatch every 10 | Triangle and booking context. Polygon is the affected zone, **never** a computed intersection |
| Blocked package | blocked 3, dash 4 4, opposite hatch every 12 | Broken link with authorized count. Preserve conflict and lifecycle underneath |
| Not analysed | unknown stipple every 9 | Explicitly unknown, no inference of clearance |
| Comparison / nearby | comparison 3 solid / nearby 3 dashed 6 3 | Labeled A/B, reported distance and units in results |
| Returned overlap / buffer | overlap crosshatch 8 / buffer 3 long dash 16 6 and 8% tint | Only actual response geometry, labeled temporary. Boundary contact can have zero area |
| Hover / selected | hover increases casing 2, selected selection 10 beneath white casing | Bring selected base forward without erasing advisory hatches. Persistent row rule and name. No zoom on hover |
| Draft handles | White 14 square, vertex 3 border, midpoints 12 diamond | Increase visual size on touch. Provide separate 44px vertex controls and precise coordinate entry when handles crowd |

Render passive layers with pmIgnore and no pointer interception. Retain safe DOM labels, Leaflet global import before Geoman, React cleanup, ResizeObserver, no animated fit or tile fade. In dense areas list all matching authorized records under the selected zone rather than offsetting their operational boundaries. **Client change** — zone-level count tags only for scoped records, anchored inside a valid polygon using a tested interior-point method or omitted in favor of the list. No false point at a bounding-box center. Work packages have a zone, not a tracked worker location. Persisted package coordinates, address search, saved layers and authoritative live area readouts are outside scope.

### Interaction tests

| Trigger | Required outcome |
|---|---|
| Hover or keyboard focus in list | Temporary matching outline, no focus theft or change to filters. Blur restores selection. |
| Select polygon or zone row | One stable project + mode + zone selection. Show name, status, visible bookings and accessible packages where available. Maintain existing zone-filter action and explicit clear. Never conflate Focus zone with Filter to map zone. |
| Select overlapping zones | Client change — candidate chooser using tested hit detection for multipart shapes and holes. Until then list selection remains authoritative. Keyboard route via named rows and Fit selected. |
| Change tab, filters or viewport | Preserve explicit URL-backed register filters and map bounds within project. A filter that removes a selection clears or explains it. Panning alone never hides work. No feedback loop between fit and selection. |
| Draw or edit | PA enters named mode, sees vertex count and finish instructions, can cancel. Offer undo last vertex only through verified plugin support. GeoJSON Polygon/MultiPolygon path always present with longitude then latitude and field errors. Client change — labeled vertex editor to avoid drag-only corrections. Preserve holes and precision. Server validates non-empty SRID 4326 MultiPolygon. |
| Mode, route or project change during draft | Stay or discard before navigation. Cancel restores focus, unsaved shape and current bounds. No write on drawing completion. |
| Analysis | Intersection, proximity, shortest distance and buffer use correct project mode and units. Clear temporary results when inputs change. Cancel old request, reject late results. “No results” differs from failed or unanalysed. |
| Missing tiles or failed layer | Neutral background, “Street context unavailable” and Retry outside. Keep selection, drawing, layer list, attribution and fit usable. Geometry failure instead offers data reload and withholds unsafe edits. |

## 14. Evidence and inspection specification

### Engineer's handoff

Preserve the [checklist](../../frontend/src/features/coordination/EvidenceChecklistPanel.tsx) and [capture composer](../../frontend/src/features/coordination/EvidenceCaptureComposer.tsx). Start with the first missing required item. Show the actual configured label, guidance, count and requirement status. Before/during/after are evidence categories where configured. The current upload gate is **assigned FE, active project, EVIDENCE_PENDING**. A “before” label cannot create an earlier upload right. Capturing and retaining evidence in-product during previous execution states would be a future workflow change.

1. Explain why camera and location are requested before requesting browser access. Preserve rear camera and native picker fallback. Show clear denied, unavailable, timeout, low-accuracy and no-fix language. Retain chosen method for this task while practical. Never silently convert upload-time location into capture-time proof.
2. Review the complete uncropped frame, file size, requirement, optional fields and location status. Retake or discard an unsent draft. Never present deletion of a frozen original. Follow current JPEG/PNG checks and actual 10 MB limit. Validate server rejection even if client preflight passed.
3. Distinguish **On this device, unsent → Uploading → Awaiting server confirmation → Stored**. Byte progress is a client transport change. Until measurable, show indeterminate text. At 100% transferred still await server receipt. On timeout say “Upload outcome unknown. Check this item before retrying.” Refresh the checklist, reconcile available identifiers, require review when ambiguous. No automatic replay or promise of deduplication.
4. Show required satisfied/required total from authoritative checklist. Incomplete, no configuration (`CHECKLIST_NOT_CONFIGURED`), unsent, failed and ready are distinct. A full bar never submits. Keep current unsaved draft protections and guards on tab, route, project, sign-out and window exit. Drafts are memory only and may be lost on crash or reload. Stop streams, unregister listeners and revoke object URLs on disposal.
5. Confirm the selected package and freeze consequence before submission. On success show cycle and “Awaiting inspection”. On corrections show actual reasons and comments first. Reopen explicitly, identify the superseded cycle and use the new returned requirements. Old photos remain read-only, never silently reused.

### Inspector's reading order

Above the split view show package, project, zone, activity, cycle and historical/current label. At ≥1040px inner width use 58% viewer and remaining review pane with 20px gap. At 680–1039 use a single full-width viewer and two small summary columns below. Below 680 stack all sections. The photo stays visible on desktop only while it fits. One vertical page scroll, no nested long review scroll traps. Never auto-select an outcome or hide blockers beneath technical details.

| Question | Canonical surface | Safety and recovery |
|---|---|---|
| What was submitted? | Requirement navigator, cycle, Photo / Map, index, original viewer and protected receipt | Load selected original on demand with object-fit contain. Show integrity state only as verified by service. For missing or failed verification remove stale photo, show named failure and retry. Never put private URLs in links or logs. |
| What can I see? | Neutral photo caption, original zoom and related criterion label | Do not prefill human observations from machine text. Missing coverage is stated. Zoom via buttons and reset, keyboard pan. |
| Where was the device? | One Location & geofence section shared with evidence | Source CAPTURE_TIME_DEVICE_FIX, SUBMISSION_TIME_DEVICE_FIX or NONE, reported time and accuracy, check time, boundary and staleness. Browser reports are self-reported. Re-evaluate once per surface for authorized active PA/QI. No second action beneath photo. |
| Does the point relate to this zone? | Same section with pin and text | WITHIN_ZONE blue, OUTSIDE_ZONE rust, BOUNDARY_UNCERTAIN / LOW_ACCURACY amber, INVALID_LOCATION / ZONE_UNAVAILABLE / NOT_CHECKED neutral with reason, CHECK_FAILED crimson. Stale adds explicit label. No fabricated pin. Maintain overlap fan-out, true anchor, accuracy circle and accessible list. |
| What did automation find? | Dashed indigo **AI ADVISORY — NON-BINDING** | See state table. No approval icon, overall pass, green, or accuracy claim. |
| What still needs verification? | Additional verification required, method and applicable criteria | INSTRUMENT_OR_DOCUMENT and DETERMINISTIC checks outside visual verification read “Not checked from this photo”. No invented measurement inputs or certification. A new structured record would need an API. |
| Who decides? | Separate solid **HUMAN INSPECTION DECISION** ledger | Only an authorized QI on the current eligible submission in an active project under inspection. Explicit Accept or Request corrections, reason/comments, Record decision and confirmation. Read-only actor, role, time, reasons and cycle after save. |

### AI-03 state model

Use [AIScreeningPanel](../../frontend/src/features/coordination/AIScreeningPanel.tsx) and [HumanInspectionPanel](../../frontend/src/features/coordination/HumanInspectionPanel.tsx) with separate state axes. Never infer availability from legacy vision health or start new runs merely by viewing a photo.

| Axis | Visible language and behavior |
|---|---|
| Eligibility | Disabled “Screening is off”. Unsupported catalog or no visual checks “No automated photo checks for this item”. Eligible without finding “No result yet”. History fetch error “Could not load screening history”. Preserve automatic post-submit behavior and eligible explicit Run. |
| Classification | PENDING “Screening in progress” with current 2.5s polling, no duplicate trigger. FAILED “Screening failed · no conclusion” with permitted retry. COMPLETED “Screening finished” opens findings, never overall approval. Select latest by evidence ID, historical result has run time. |
| Visual criteria | VISIBLY_SATISFIED “Appears satisfied in this view”, VISIBLE_ISSUE “Possible visible issue”, INCONCLUSIVE “Unclear”, INSUFFICIENT_EVIDENCE “Insufficient coverage”, NOT_VISUALLY_VERIFIABLE “Requires another check”. Pair with source criterion, limitations, affected photo and uncertainty. |
| Explanation | Independent tentative text. DISABLED, SKIPPED_NO_APPLICABLE_CRITERIA, COMPLETED, PARTIAL, UNAVAILABLE and ALL_MODELS_UNAVAILABLE remain distinct. Preserve classification during explanation failures. Flag CONTRADICTS_CLASSIFICATION beside both results, never merge them. |
| Routing | Plain language for temporary capacity or unavailable service only when returned. Disclose attempts, model, timestamps, fallback, reported retry guidance and rationale in Technical details. Preserve opaque references, evidence grounding, independent failover, budgets and circuit breakers. Never expose secrets or make provider calls from browser. |
| Controls | Promote existing Re-screen photo to quiet header action for allowed latest completed state, retry failed where allowed. Preserve active PA/QI, nonterminal package, server enablement and all existing eligibility/idempotency guards. Historical browsing never silently targets the latest photo. No AI state grants, denies or replaces a human decision. |

**Rework compare** is a client change. Offer previous submission and current by explicit cycle and requirement. Load at most the selected pair on request. Label each with its own time, source and prior reason. Never assume two photos share viewpoint, item order or a matching checklist. If unmatched show a manual picker. On mobile toggle Previous / Current with persistent label. Return to the current submission before deciding. Do not derive a pixel difference or engineering conclusion.

## 15. Motion and interaction

Every transition is interruptible. **All animation is optional.** The feedback named in each row is essential and appears in text or structure even when duration is zero. Use CSS, no dependency addition. E = out, X = exit, L = linear in §7. Apply state, focus and permission changes synchronously.

| Trigger and purpose | Default duration, easing and direction | Reduced motion / essential feedback |
|---|---|---|
| Navigation or page arrival, orient user | 0ms, no travel. Active rail mark 120ms E tint | Instant current link, heading focus |
| Local tab or panel change, identify content | 140ms E incoming opacity only | Instant panel, selected tab |
| Drawer open or close, show relation to record | 180ms E from right 12px or bottom 12px, 120ms X reverse | Instant focus and named panel |
| Dialog, mark interruption | 120ms E fade in, 0 exit, no scale | Instant modal and return focus |
| Map pan, fit, layer or selection | 0ms geometry, tiles, zoom, markers and viewport | Same. Outline, label and linked row |
| Row hover, selection or status change | 120ms E border/background, no motion of content | Instant rule and words |
| Initial load or waiting | Static reserved skeleton after 200ms if still waiting. No shimmer | Immediate named busy state, static placeholder |
| Upload or measured progress | 120ms L left-origin scaleX to actual fraction. No fake advance | Step directly to value. Announce milestones and server receipt |
| Timeline disclosure | 120ms E opacity in, immediate collapse | Expanded state and full text |
| Success, warning and error | Toast 140ms E fade in, 120ms X fade out. Error and decision immediate. No shake | Immediate status/alert, same reading time |
| Chart or interval load | 0ms geometry, no counting | Exact values and text table |
| Dashboard refresh | 120ms E tint on updated time, no list slide or counter roll | Keep reading position, updated time and stale label |

Honor `prefers-reduced-motion: reduce` on initial render and changes. Disable smooth scroll, keyframes, programmatic transitions and auto travel. Avoid transition-all. Never wait on animation-end to release controls, unmount or fetch. Use the same focus behavior with zero motion.

## 16. Accessibility and responsive strategy

Target WCAG 2.2 AA. The 12px minimum and generous hit areas are additional product rules. AA 2.5.8 generally specifies 24×24 CSS px or qualifying exceptions. Target 40 desktop, **44×44 minimum below 1024 or coarse pointer**, including close, tabs, legend and map controls. Field actions 48–52. Dense spatial marks use equivalent full-size list and edit controls. Provide non-drag alternatives for polygon edits, map panning and photo zoom. Do not claim AA until manual testing covers third-party controls.

- Require 4.5:1 normal text, 3:1 large text and essential non-text boundaries. Test light/dark tile patches, forced colours, grayscale, 200% text and 400% zoom at 1280. At 320 CSS px reflow the page. Only genuinely spatial content may have two-dimensional interaction. Include textual results.
- Keep native tables, scoped headers and data-label on every cell under the 540px **container** card transformation. Retain the accessible header relationship and avoid duplicate generated speech. Never hide columns to make a table fit. Long project names wrap, IDs break at separators, action labels move as units.
- Use skip link, landmarks, one h1, hierarchical headings, current link, descriptive link text and logical DOM order. Tablist has one tab stop, arrows/Home/End move, Enter/Space activate lazy panels. Dialog traps focus, Escape follows cancel/dirty path, close restores trigger or next logical heading. Never allow a bare Escape to discard drafts.
- Visible associated labels, hint IDs, aria-invalid and summary links. Allow paste, autofill and password managers. Preserve input after recoverable failure except sensitive values as required. Use one polite status per operation, alerts for actionable failures. No per-poll announcement. Describe originals by requirement and position without inventing image content.
- Reserve bottom safe-area inset and matching scroll padding. On a short viewport or open soft keyboard move sticky action into normal flow if focus could be hidden. At 768 portrait collapse rail, keep project context and pane switch. At 390 and 360 prioritize the task. At 320 wrap even the selector and disable sticky title if needed.
- Test with keyboard only, NVDA with Firefox or Chrome, VoiceOver on Safari/iOS and TalkBack on Android. Verify zoom, landscape, touch under glare, switch access, denied permissions, slow connection and reduced motion. Axe complements manual testing.

## 17. Functional preservation matrix

Use the following as release-blocking regression scenarios. Run positive and denied cases against isolated fixtures, never real project records. IDs refer to the appendix.

| Capability and screens | Must survive | Adversarial check |
|---|---|---|
| Sign-in, deep links, profile S01–05 | Memory access token, rotating HttpOnly refresh, shared refresh flight, Origin checks, protected fallback, logout | Expired session during form, revoked membership and concurrent refresh. Never persist credentials in storage |
| Installation S10–13 | Direct, invite, self, fallback delivery, assignment, revocation, last-admin guard, platform audit | Reused token, wrong account, last grant and PL-only project deep link |
| Project separation S05–19 | Five authorities, contractor link, active memberships, role-bound read/write, archive blockers | Change project mid-request, deactivate link, cross-contractor direct package, unauthorized team view |
| Standards S18–19 | Symmetric rules, impact, fail closed, effective checklist overrides, immutable snapshots | Reverse activity order, remove rule, change requirement after freeze, immediately inspect audit |
| Zones S20–23 | Static immutability, Dynamic draft edits and lifecycle, active mode, preconfiguration, original allocation, GeoJSON and Geoman | Mode switch with existing work, malformed polygon, holes and multipart, failed tiles, stale analysis |
| Work request S24–26 | ST_Intersects including touch AND half-open UTC overlap AND incompatible rule. Missing required rule blocks. Server revalidates under project transaction lock | Adjacent time windows, identical activities, different compatible pair, stale preview followed by concurrent commit, duplicate submit |
| Recovery S26–27 | Existing REQUESTED package reuses its ID, confirmed reservations and cancellation constraints, assignment scope and locks | Lost response, already booked, inactive contractor, reassignment after start |
| Dependencies S28–29 | Directed edges, mandatory acceptance, impact, cycle rejection and readiness recomputation | A confirmed but blocked slot cannot start. No FE graph fetch. Rework never unlocks dependent work |
| Field execution S08, S28–31 | Only assigned FE, separate start, physical completion and submission | Wrong engineer, stale READY_TO_START, missing checklist, unsent draft, duplicate tap |
| Evidence S30–32 | Private originals, SHA-256 verification, mandatory requirements, source/location distinction, frozen cycle | Unsupported media, corrupt content, revoked read, GPS denied, stale geofence, upload timeout |
| Screening S33 | Optional automatic and authorized manual classification, explanation, independent quota/fallback and attempt history | Disabled and failed distinct, partial explanation preserves result, contradictory explanation, delayed poll after photo switch |
| Human outcome S34–36 | Exclusive QI decision, correction explanation, previous cycles immutable, explicit reopen and resubmit, terminal acceptance | Historical form hidden, concurrent decision 409, old submission retained, only server-confirmed successors marked ready |
| Progress, notifications, history S06–09, S13, S15, S36–37 | Scoped totals, toast/inline status, UTC records displayed in IST, append-only audit | Partial fetch cannot show all clear. Invitation accepted stays blue. No edit/delete on audit. Actor filtering respects access |

## 18. Technical feasibility and dependencies

**Preserve the seams.** Keep React Router paths and lazy boundaries, AuthContext, DraftNavigationGuardProvider, TanStack Query, existing service DTOs, validation, timezone helpers, Leaflet and Geoman. No replacement framework, icon set or animation library required. Keep route containers responsible for requests, ownership and mutation order. Pass one coherent record to presentational units. Avoid duplicating business state in display components.

| Boundary | Proposed extraction and risk control |
|---|---|
| AppShell, ProjectSubNav, WorkspaceShell | Derive one visible navigation tree from current context and route. Keep URL the owner of tabs and shareable filters. Guard before replacing history. |
| PlatformAdminPage, ProjectDetailPage, ProjectAdministratorWorkspace | Extract directory, selected setup, grants, audit and creation dialog. Share OperationalSummary selectors including active denominator, setup and freshness. No second copy of setup rules. |
| MembershipsPage, ProjectContractorsPage, ActivityCompatibilityPage, ChecklistsPage | Separate lists, editors, validation and confirmations. Parallelize independently authorized queries after permission resolution. Validate matrix and list drive identical mutations. |
| WorkZonesPage, SpatialAnalysisPage, WorkZoneMap, EvidenceLocationMap | Separate catalog host, dynamic draft, static registration, analysis parameters/results, base viewer and optional editor. Keep geometry listeners owned by one mounted map. Preserve import order and fallback tests. |
| CoordinationPage, WorkPackagesAndReservationsPanel, ContractorSupervisorWorkspace | Share request dialog, result, recovery, assignment, row actions and register filters. One owner of preview validity, save result and retry target. |
| WorkPackageWorkspacePage, DependencyReadinessPanel | Split host and panels by tab. Persist unsaved drafts above lazy boundaries. Preserve explicit navigation, role default and task status after refresh. |
| EvidenceChecklistPanel, EvidenceCaptureComposer | Keep stream, draft and upload state stable while display panels change. New XHR adapter must retain cookie credentials, bearer handling, refresh deduplication, error envelope and abort semantics. No blind retry of uncertain writes. |
| HumanInspectionPanel, AIScreeningPanel | Split cycle selection, original viewer, location, classification, explanation, decision and timeline. Key state by project/package/submission/evidence/run. Disallow a stale previous result under a new label. |

**Cache protocol.** Centralize current query key construction before any migration. Keep paged and full project lists distinct, reuse identical shapes and scope them to the session. Clear sensitive caches on session changes. Correct the observed `['audit-events', projectId]` mismatch to invalidate the actual `['project-audit-events', projectId, …]` family after compatibility/checklist writes. Cover all list variants in one test before replacing aliases. Refetch project and both work/reservation collections after booking or cancellation. Refresh package, readiness, graph, queues and summary after decisions. Update checklist, history and evidence-specific results after uploads or rechecks. Purge unauthorized data immediately on denial. Never use previous project data as a loading placeholder.

**Scale and latency.** Use installed test stack and manual role walkthroughs. Snapshot request counts and route chunks before changes. Aim at the audit's <250 kB raw entry goal after measuring dependencies. Lazy-load role modules, heavy package panels and editor-only Geoman if safe. Do not count split files as faster unless first useful task improves. Avoid loading a decision per rework row on entry by fetching on demand, or preserve inline detail until a batch equivalent exists. Fetch checklist configuration on setup expansion with Unknown while pending. Avoid uncontrolled parallel fan-out. No full-gallery blob fetch. Measure open-original memory and object URL disposal. Filtering a single page never claims whole-project results.

**Capability boundary**

- **UI with current data** — consolidated prompts, external legend, scoped switcher, typed status mapping, role queues, confirmation dialogs, reason-first rework and human-only approval.
- **Client change to prototype** — in-memory comparison, URL restoration, localized jump, authorized booking strip, matrix toggle, coordinate editor, overlap chooser, upload progress, connectivity hint and lazy map lifecycle. These require regression tests, no new server authority.
- **Future API or product work** — durable offline drafts and idempotent resumable upload, true submission-age and evidence summary in queue lists, batched setup and rework summaries, scalable server search/pagination with accurate totals, private derivatives with authorization, authenticated inbox and notification preferences, per-project timezone, new account management, feature configuration, server-generated reports and verifiable capture attestations. Do not ship disabled teasers. No autonomous decision, payment or override path.

## 19. Production readiness

| Scenario | Design acceptance | Operational requirement before production |
|---|---|---|
| New installation | Visible next owner at every empty state, honest invitation delivery and operator contact instructions | Test bootstrap and recovery by authorized operator, mail failure and revoke procedure |
| Several projects and contractors | Scope in header, row and confirmation. Failures limited to the affected workspace | Tenant-isolation, session expiry, unauthorized cache and concurrent update tests |
| Large corridor or long project | Stable filters, explicit totals, current and historical cycle separation, no silent caps | Profile realistic counts, many cycles and large photos. Approve pagination or thumbnail contracts where needed |
| Field conditions | Sunlight and glove trials, connection uncertainty, draft-loss warning, recovery steps | HTTPS, camera/location permission matrix, network limits, storage capacity and restore exercises |
| Trust and support | Explain blocked states, limits of location and screening, safe request identifier on error | Review provider data transfer, evidence access, retention, redaction, quota, audit and incident handling with owners |
| Continuity | Last successful scope/time on stale content, explicit manual refresh, no fabricated availability | Validate backup of both stores, deployment rollback, service observability and provider-independent operation |

No claim of compliance, high availability or offline operation follows from visual readiness. Proposed research protocol — test first-time setup with PL and PA, conflict recovery with CS, interrupted capture with FE and mixed-result inspection with QI. Record unaided task success, mistaken status interpretations, duplicate attempts, lost context and recovery time. Compare the current UI and proposal in counterbalanced order. Any participant mistaking AI for acceptance or making a wrong-project write blocks release pending investigation.

## 20. Migration strategy

1. Reconcile working-tree AI changes with the owner. Freeze current text, selectors, permissions, route and query fixtures. Capture authorized examples with sensitive details redacted. Keep legacy UI available through independently revertible slices.
2. Introduce semantic mappings and paired primitives alongside existing components. Prove equivalent payloads and accessible names before replacing consumers. Retain `showModal` availability guard, `data-label`, `data-geofence-status`, alert/status semantics, map heights and import order.
3. Migrate a read-only view, a mutation with failure recovery and a field screen before widening. Compare requests, rendered permissions, history state and focus paths. Never mount two live mutation forms or duplicate map listeners for comparison.
4. Roll out the roadmap below. Keep old URLs valid. Roll back the affected presentation slice if scope leaks, stale decisions, duplicate writes, lost drafts, map collapse or inaccessible actions occur. Do not reverse application records or migrations for a visual rollback.
5. After each future implementation slice run `npm run typecheck`, `npm run lint`, `npm test -- --run` and `npm run build` from frontend. Add positive, negative, failure and transition coverage. Run backend and integration gates if any contract work is separately approved. Compare screenshots and live controls at 1440×900, 1280×800, 768×1024, 390×844 and 360×800 plus 320 reflow. Existing assertions remain intact. No application changes or gate results are implied by this blueprint.

## 21. Prioritized roadmap

Sequence by harm and shared dependency. Effort S = localized, M = shared interaction, L = cross-surface lifecycle. These are relative estimates.

| Order | Audit coverage | Owner, effort and outcome | Exit gate |
|---|---|---|---|
| 0 · Trust | F-01, F-02, F-05, F-06, F-10 | Frontend + QA, M. Authority-specific tones, one location card, reachable rerun, cache fix | AI failure, positive AI, geofence, invitation and human decision distinguishable in grayscale. Edit → audit reflects new event |
| 1 · Foundations | F-03, F-11, F-13, F-16, F-21 | Design system + accessibility, M. Type floor, status vocabulary, tokens and onboarding | No component hex drift or subfloor type, inclusive labels and narrow invite form |
| 2 · Context | F-08, F-12, F-19, F-22, F-23 | Frontend + product, L. Single context, compact shell, home summary, confirmations and attention totals | Five landing paths, multi-role switching and draft veto. Verify legacy ScreeningAdvisory usage before retirement |
| 3 · Spatial and planning | F-04, F-07, F-18, F-20 | GIS + frontend, L. Legend, catalog distinction, map register, rule list/matrix, occupancy and recovery | Create/cancel, cross-mode allocation, geometry failures, filters and concurrent booking tested |
| 4 · Field and inspection | F-14, F-15 | Field + QA, L. Transfer states and comparison after state ownership is stable | Throttled and ambiguous upload, supersession, disagreement, QI-only outcomes |
| Continuous · Delivery | F-09, F-17 | Architecture + QA, L across waves. Extract by responsibility and measure request fan-out | No regression in initial route, memory or request volume. Defer batching to explicit API work |

## 22. Questions and assumptions

| Open question | Safe decision for this blueprint |
|---|---|
| Must inspection order mean actual submission FIFO? | Keep current pending-first updated-time order. Require submission timestamp and stable ordering contract before claiming true FIFO. |
| Which competing bookings can each contractor see? | Use only the server-returned scope. Label “Visible confirmed bookings”. Empty space never certifies availability. |
| What happens when the device closes after a timed-out upload? | No promise of persistence. Reconcile with the server before retry. Durable storage requires privacy and retry design. |
| Are early photos required while work is still underway? | Preserve upload timing and provenance. Ask operations to resolve capture policy separately. |
| Can a platform operator change provider settings from the UI? | No new controls. Existing configuration remains deployment-managed. |
| Which project scale and device mix should determine the next API investment? | Test representative deployments first. Use measured bottlenecks to choose pagination, thumbnails or summaries. |
| Does the project require other timezones or offline mapping? | Preserve existing IST display and UTC contracts. Additional regional settings and offline tiles require explicit scope and provider review. |

## 23. Critical review and accepted trade-offs

Design review passes, not observed user research. Each pass changed a concrete decision.

| Pass | Failure in the candidate | Resolution |
|---|---|---|
| 1 · Usability | A fresh Request Work button on a failed save encouraged duplicates | Branch on saved package ID, reconcile ambiguous outcomes, recover in place |
| 2 · Craft | A second strip of metric cards consumed the field viewport | Reuse an aligned record header and count filters, put the first actionable row ahead of secondary totals |
| 3 · Domain | One linear stepper implied every reservation unlocks work | Separate booking, predecessor and execution facts. Draw rework as cycles, cancellation as a terminal branch |
| 4 · Preservation | A universal project selector carried old package IDs and could discard drafts | Veto before switching, route to equivalent authorized section only, clear scoped state |
| 5 · Accessibility | Bottom navigation competed with submit, focus and keyboard | One mobile menu, one action region, in-flow fallback and non-map equivalents |
| 6 · Motion | Animated fitting disrupted spatial comparison | Instant map and photo changes, transition only local chrome |
| 7 · Feasibility | Queue thumbnails, precise wait time and an inbox required unsupported data | Defer APIs, use labeled last update, protected on-demand originals and current notices |
| 8 · Adversarial review | Six distinct purchase and use objections below | Changed decision rules and retained explicit residual costs |

| Reviewer objection | Refined design and accepted cost |
|---|---|
| Customer — “Can I trust a green number?” | Even 100% progress stays blue. Trace accepted count to human decisions. Less celebratory, more defensible. |
| PA — “I switched catalogs and changed live work.” | Separate settings validation from browsing. One extra step for a rare high-impact action. |
| FE — “My upload said 100% and disappeared.” | Distinct server receipt and unsent warning. Device closure can still lose drafts. |
| QI — “I need to compare hundreds of submissions.” | Preserve queue and load two selected originals only. No inferred automatic pairing or bulk decision. |
| Principal engineer — “Persistent maps may expose the last project.” | Prefer remount until layer cleanup and stale-response isolation pass. Accept brief redraw. |
| Accessibility specialist — “A coloured shape cannot be my only way to choose work.” | Named synchronized list and precise inputs, equivalent controls, keyboard and assistive-tech gates. Added implementation cost remains. |

The design resolves the identified conflicts by preserving the more restrictive operational behavior. Validate residual performance, usability and accessibility risks in prototypes before implementation approval.
