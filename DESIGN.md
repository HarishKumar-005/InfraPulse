# InfraPulse — Infrastructure Atlas

Version 2 · Authoritative presentation specification · Phase 4 — Week 4

## 1. Product and direction
InfraPulse is an operational atlas: locate work, coordinate reservations, understand blockers, collect evidence, and record accountable human inspection. Geography and work records are complementary working surfaces. No invented metrics, projects, dates, service-health indicators or permissions may populate the interface.

Three directions were considered: a sparse survey instrument (precise but abbreviated navigation is difficult); a construction dispatch board (scannable but makes geography secondary); and an infrastructure atlas (persistent labelled navigation, geography and readable records). The atlas is selected: ink-blue navigation, limestone canvas, white records, deliberate typography and numbered workflow sections. Space and alignment establish hierarchy. No gradients, glass, glow, decorative charts or novelty animation.

Research consulted on 2026-12-05:
- [ArcGIS Field Maps](https://doc.esri.com/en/arcgis-field-maps/latest/use-maps/quick-reference.html): map and contextual panel, forms and attachments beside selected assets. Adopt adjacency without adding tracking/offline features.
- [Procore observations](https://support.procore.com/products/online/user-guide/project-level/observations): linked photos and inspection follow-through. Adopt explicit record context without adding workflows.
- [Autodesk issues demonstration](https://www.youtube.com/watch?v=u4DqViR-AAU): reference for record browsing and detail; do not copy its interface or add issue management.

## 2. Semantic colour tokens
CSS custom properties in frontend/src/index.css define rendering values. Existing Tailwind aliases remain supported and map to the new palette.

| Alias | Value | Meaning |
|---|---|---|
| paper-100 | #F4F5F3 | Canvas |
| drafting-0 | #FFFFFF | Work records and forms |
| survey-50 | #EAEDEB | Metadata and table headers |
| graphite-900 | #202E37 | Primary text |
| graphite-700 | #52616A | Secondary text |
| graphite-500 | #5D6C74 | Readable muted text and draft boundaries |
| line-300 | #BEC8CA | Controls and outlines |
| line-200 | #DFE5E5 | Dividers |
| navigation | #172F3D | Navigation and sign-in introduction |
| navigation-muted | #BBCBD3 | Secondary text on navigation |
| survey-blue-700 / 100 | #245D78 / #E7F0F5 | Actions, selection, active geometry |
| hazard-crimson-700 / 100 | #A12E40 / #FBECEF | Conflict, error, rework, destructive actions |
| approval-pine-700 / 100 | #226344 / #E9F4EC | Persisted human ACCEPTED only |
| advisory-indigo-700 / 100 | #56538A / #EFEEF8 | AI advice only |
| fault-rust-700 / 100 | #994619 / #FFF0E5 | Processing failure, suspension, readiness warning |

Use dark semantic text on its tint or white on the dark colour. Pair every status with text, geometry with patterns. Green is exclusively human acceptance, never saving, reservations or uploads. FAILED, disabled and PENDING AI never imply a clean result. Muted text must remain readable without opacity reductions.

## 3. Typography
Retain IBM Plex Sans and IBM Plex Mono with Segoe UI/system and Consolas fallbacks. No new font dependency. Sans headings: 600 weight, -0.025em tracking. Body 14/22px; page title 30/38px desktop and 26/34px mobile; section title 18/26px; record title 16/24px. Labels and metadata minimum 12/18px. Buttons 13/20px, 600. IDs, coordinates, checksums and times use Mono/tabular numerals and wrap safely. Short overlines may be uppercase; paragraphs must not be.

## 4. Layout and spacing
Scale: 4,8,12,16,20,24,32,40,48,64px. Desktop navigation 216px, reducing to 184px below 1200px. Below 1024px use labelled horizontal navigation. Header at least 64px. Content always min-width:0. Page padding 32px desktop,24px tablet,16px mobile. Administrative pages max-width 1440px centred; maps and coordination use available width. Sections have 24px gaps, records 16px. Lists occupy the larger column, forms the smaller; stack below 1200px. Actions belong beside relevant headings or in form footers. No arbitrary KPI row.

## 5. Surfaces and dimensions
Use 1px borders. Radius tokens: controls 6px, records 10px, dialogs 12px, badges 4px. Shadow only dialogs/temporary controls: 0 16px 48px rgb(23 47 61 / 18%). White records, quiet inset metadata, at most two nested bordered containers. No blur. Numbered section markers orient workflows; they do not encode domain state.

## 6. Navigation
Persistent destinations: Work-Zone Map, Projects, Operator Profile. Line icons plus visible labels; no unexplained three-letter codes. Preserve URLs and accessible destination names. Header shows actual signed-in operator and timezone, not sample projects/schedules. Project pages own actual API-backed context. Project detail retains permission-gated links for zones, coordination, contractors, members and audit. No unsupported global actions.

## 7. Controls and forms
Shared native-element primitives live in components/ui. Button variants: primary, secondary, danger, quiet. Preserve type/ref/disabled/pending/events; default shared buttons to type=button. Minimum height 40px desktop,44px below 1024px. Inputs/selects/textareas: 1px border,6px radius,white,12px horizontal padding. Labels above, errors/help below. Invalid fields use danger outlines and aria-describedby. Placeholders never replace labels. Checkbox/radio labels give 44px touch targets. Mutation controls stay disabled during requests. Never alter payloads for visual changes.

## 8. Tables and filters
Clear captions, quiet sticky headers,14px body,row separators and hover emphasis. Selection has pale blue and an inset rule. Preserve captions, scope and every data-label. Existing 720px container queries transform rows into labelled records regardless of viewport. Keep all data/actions and bounded keyboard-focusable scrolling. Filters sit beside lists. Empty states explain absence and available actions without fake data.

## 9. Dialogs and notices
Native dialogs retain showModal/close guards and cancel handlers. Shared Dialog adds styling without owning lifecycle. Max-height calc(100dvh - 32px), width bounded to calc(100vw - 32px), internal scrolling. Ink backdrop 48%, no blur. Preserve autofocus and return focus. Confirmations identify record and consequence. role=alert for failures; role=status for completion/loading. Use blue, not approval green, for ordinary success. Keep errors near actions with safe recovery text.

## 10. Workflow states
Keep exact backend vocabulary and existing text prefixes. REQUESTED/DRAFT/CANCELLED neutral; RESERVED/READY_TO_START/IN_PROGRESS/EVIDENCE_PENDING/UNDER_INSPECTION blue; BLOCKED/REWORK_REQUIRED danger; ACCEPTED human green. CONFIRMED reservation means held space/time, not quality approval. Archived records are read-only. Badges are small rectangles with meaningful text, never dots alone.

## 11. Maps
Preserve Leaflet/Geoman and leafletGlobal import order. Empty map: Chennai 13.0827,80.2707,zoom 12; persisted geometry determines fitting. Explicit 420px minimum map height and min-h-0/min-w-0 flex constraints. Read CSS colours through a helper with fixed test fallbacks. Preserve GeoJSON alternatives, drawing/editing, fit actions and cleanup.

Basemap: CARTO Positron raster (`light_all`), configured by environment, with linked OSM and CARTO attribution. A dedicated browser basemap key is public in the built application: restrict it in CARTO to the exact deployment domains, use a separate local-development key, and never use a privileged platform key. Free tier only; no automatic paid upgrade, bulk fetching or background prefetch. Missing credentials or tile errors leave a neutral canvas, status notice outside the map, operational geometry and controls intact. Failed requests stop until explicit Retry basemap. Never silently switch to another provider. See docs/reports/map-ux/CONFIGURATION.md.

Separate native imagery zoom from operational map zoom: request raster tiles only through z18; allow map zoom through z22 using Leaflet overzoom. Enlarged raster imagery adds no new detail; vector zone coordinates remain unchanged. Do not request z19/z20 tiles merely because the map can zoom further.

Lifecycle is always its own layer: DRAFT slate #52616A,3px,dash 8 5,10% same-colour fill; ACTIVE blue #245D78,3px solid,14% fill; SUSPENDED rust #994619,3px,dash 6 3 1 3,12% fill; ARCHIVED grey #5D6C74,2px,dash 2 4,4% fill. Selected lifecycle strokes become 5px with white casing beneath. Hover adds 1px without recentering. Selected geometry renders last. Green is never used for map lifecycle.

Operational overlays do not replace lifecycle: Conflicting Work Zone uses a wider crimson dotted outline and sparse diagonal hatch; Blocked package uses graphite dash-dot and opposite diagonal hatch. Conflict hatch takes precedence when both flags apply, but both text indicators remain. These refer to the whole existing zone, not an exact intersection or a new lifecycle state. Casing and overlays are noninteractive and pmIgnore; only the original geometry participates in selection/editing. Tooltips use text nodes, never unescaped feature HTML.

Drawing uses explicit blue 3px paths and dashed 2px hints. Vertices have white centres,3px blue borders,18px visible diameter within 28px hit areas (32px on touch); midpoint insertion handles are square,14px and fully opaque. Invalid drawing uses crimson. Editing is temporary, not a lifecycle.

Legend sits outside the canvas, with separate Zone states and Operational overlays groups, exact SVG dash samples and minimum 12px text. Selection information and basemap errors also sit outside geometry. Zoom controls are 44px, metric scale visible, attribution wraps. Preserve initial fit padding32/maxZoom17 and explicit zone-focus padding44/maxZoom17. Zoom, marker and tile-fade animations are disabled; fit actions are immediate, avoiding pending zoom transitions on route teardown. ResizeObserver invalidates size without resetting the user viewport; selection alone does not fit. Clean up observers, controls, patterns, groups and listeners on unmount.

## 12. Coordination
Main column: geographic context and package index. Workbench: request, readiness and evidence, with actual selected package context. Stack at narrower desktop sizes instead of crushing the map/table. Section jump links reduce scrolling without unmounting state. Conflict diagnostics retain three numbered spatial/time/activity dimensions and exact operational headings. Preview remains advisory/unpersisted. Never imply a blocked reservation exists.

## 13. Evidence, AI and human inspection
Evidence records prioritise requirement,filename,status and upload metadata. View original images with object-fit:contain on dark neutral canvas; no cropping. Preserve authorised retrieval/error states and checklist completeness. Human review is a separate solid-bordered ledger with inspector authority, reasons and original permission checks.

AI is a dashed indigo region labelled AI ADVISORY — NON-BINDING. The implemented product reports screening unavailable; preserve this honest state and do not implement the deferred backend model. Future FAILED must show SCREENING FAILED — NO VALID AI RESULT in rust. PENDING means waiting; completed zero detections still does not mean human acceptance.

## 14. Audit and time
Keep AUDIT HISTORY — APPEND ONLY. Vertical rule, chronological cards, actor/role,action,entity,request ID and safe details. Filters above, pagination below. No edit/delete actions; inspection timeline remains read-only. Display through existing Asia/Kolkata helpers; preserve UTC serialization/date boundaries and historical timestamps.

## 15. Responsive, accessibility and motion
Verify 1440px,768px,390px. Below 1024px: horizontal navigation,stacked forms,44px controls,16px text inputs to avoid mobile zoom. Map controls stack below canvas with existing collapse behaviour. No fixed overlays covering geometry/content. Long identifiers wrap; flex/grid children min-width:0. Fix width rather than hiding overflow. Focus:3px primary,3px offset; pale outline on dark navigation. Skip link visible on focus. Respect reduced motion; only 120ms colour transitions. Preserve headings,labels,alerts,status,keyboard controls,accessible names and native focus trapping.

## 16. Verification
Each meaningful slice runs typecheck,lint,full Vitest and build. No weakened tests. Final diff checks handlers,permissions,query keys and payloads. Verify actual navigation,map fitting/drawing,selection,dialogs,evidence,filters and role boundaries with authenticated sessions. Record screenshots and blockers honestly; mocked tests are not live role checks. Backend,models,API services,auth,timezone and geographic defaults remain unchanged.
