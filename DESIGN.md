# InfraPulse --- Infrastructure Atlas Design System

**Version:** 3.0\
**Status:** Proposed UI/UX implementation specification\
**Supersedes:** Version 2 --- Phase 4, Week 4\
**Product direction:** Infrastructure Atlas

------------------------------------------------------------------------

## 1. Purpose and design principles

InfraPulse is an operational atlas for locating work, coordinating
reservations, understanding blockers, collecting evidence, and recording
accountable human inspection.

Geography and work records are complementary working surfaces. The
interface must help users understand the current operational context
without inventing metrics, projects, dates, service-health indicators,
AI outcomes, or permissions.

The design must be:

-   **Simple:** remove visual clutter and unnecessary decoration.
-   **Clean:** use consistent alignment, spacing, grouping, and
    hierarchy.
-   **Elegant:** use restrained colour, precise typography, and
    deliberate whitespace.
-   **Interactive:** provide clear feedback for actions, selections,
    filters, and navigation.
-   **Trustworthy:** distinguish actual persisted records, workflow
    states, AI advice, and human decisions.
-   **Accessible:** support keyboard use, readable contrast, touch
    targets, and reduced motion.
-   **Responsive:** work at desktop, tablet, and mobile widths without
    hiding important content.

Use the visual quality of modern enterprise products such as Linear and
Stripe as general inspiration, without copying their interfaces.

### Avoid

-   Gradients, glassmorphism, blur, glow, and neon effects.
-   Decorative charts or arbitrary KPI rows.
-   Excessive shadows, oversized cards, and novelty animation.
-   Unnecessary nested containers.
-   Fake sample data, invented statuses, or non-functional controls.
-   Visual treatments that imply approval, persistence, or system health
    when those states are not supported by the data.

Whitespace, alignment, typography, and meaningful grouping establish
hierarchy.

------------------------------------------------------------------------

## 2. Product information architecture

Preserve the existing application routes, destination names, and
permission rules.

Persistent primary destinations:

1.  **Work-Zone Map**
2.  **Projects**
3.  **Operator Profile**

Project detail pages retain permission-gated links for existing areas
such as zones, coordination, contractors, members, and audit.

Navigation requirements:

-   Desktop: persistent ink-blue sidebar.
-   Sidebar width: 216px; reduce to 184px below 1200px.
-   Below 1024px: use labelled horizontal navigation.
-   Use line icons with visible labels; never rely on unexplained
    abbreviations.
-   Clearly indicate the active destination.
-   Header minimum height: 64px.
-   Show the actual signed-in operator and timezone.
-   Do not display sample projects, schedules, or unsupported global
    actions.
-   Preserve accessible destination names and all existing URLs.

------------------------------------------------------------------------

## 3. Semantic colour system

Define CSS custom properties in `frontend/src/index.css`. Keep existing
Tailwind aliases supported and map them to these values.

  -----------------------------------------------------------------------
  Token / alias           Value                   Meaning
  ----------------------- ----------------------- -----------------------
  `paper-100`             `#F4F5F3`               Main canvas

  `drafting-0`            `#FFFFFF`               Records and forms

  `survey-50`             `#EAEDEB`               Metadata and table
                                                  headers

  `graphite-900`          `#202E37`               Primary text

  `graphite-700`          `#52616A`               Secondary text

  `graphite-500`          `#5D6C74`               Readable muted text and
                                                  draft boundaries

  `line-300`              `#BEC8CA`               Control outlines

  `line-200`              `#DFE5E5`               Dividers

  `navigation`            `#172F3D`               Navigation and sign-in
                                                  introduction

  `navigation-muted`      `#BBCBD3`               Secondary navigation
                                                  text

  `survey-blue-700`       `#245D78`               Actions and active
                                                  geometry

  `survey-blue-100`       `#E7F0F5`               Selection tint

  `hazard-crimson-700`    `#A12E40`               Conflict, error,
                                                  rework, destructive
                                                  actions

  `hazard-crimson-100`    `#FBECEF`               Error tint

  `approval-pine-700`     `#226344`               Persisted human
                                                  ACCEPTED only

  `approval-pine-100`     `#E9F4EC`               Human acceptance tint

  `advisory-indigo-700`   `#56538A`               AI advice only

  `advisory-indigo-100`   `#EFEEF8`               AI advisory tint

  `fault-rust-700`        `#994619`               Processing failure,
                                                  suspension, readiness
                                                  warning

  `fault-rust-100`        `#FFF0E5`               Warning tint
  -----------------------------------------------------------------------

### Colour rules

-   Use dark semantic text on tinted surfaces or white text on the
    corresponding dark colour.
-   Maintain readable contrast; do not reduce opacity to create muted
    text.
-   Pair every status with visible text.
-   Use patterns as well as colour for map geometry distinctions.
-   Green is exclusively for persisted human acceptance. Never use it
    for saving, reservations, uploads, or generic success.
-   Use blue, not approval green, for ordinary successful actions.
-   AI advice is indigo and must never look like human approval.
-   FAILED, disabled, and PENDING AI states must never imply a clean
    result.

------------------------------------------------------------------------

## 4. Typography

Retain the existing IBM Plex Sans and IBM Plex Mono fonts, with Segoe
UI/system and Consolas fallbacks. Do not add a new font dependency.

  Element               Typography
  --------------------- -------------------------
  Desktop page title    30px / 38px
  Mobile page title     26px / 34px
  Section title         18px / 26px
  Record title          16px / 24px
  Body                  14px / 22px
  Labels and metadata   Minimum 12px / 18px
  Buttons               13px / 20px, weight 600

Additional rules:

-   Sans headings use weight 600 and `-0.025em` letter spacing.
-   Use IBM Plex Mono for IDs, coordinates, checksums, and timestamps.
-   Use tabular numerals where appropriate.
-   Long identifiers must wrap safely.
-   Uppercase is reserved for short overlines and explicit system
    labels; paragraphs must use normal sentence case.

------------------------------------------------------------------------

## 5. Layout, spacing, and surfaces

### Spacing scale

Use a consistent spacing scale:

`4, 8, 12, 16, 20, 24, 32, 40, 48, 64px`

### Page layout

-   Desktop page padding: 32px.
-   Tablet page padding: 24px.
-   Mobile page padding: 16px.
-   Administrative pages: maximum width 1440px, centred.
-   Maps and coordination workspaces: use available width.
-   Sections: 24px vertical gaps.
-   Records: 16px gaps.
-   Lists occupy the larger column and forms the smaller column.
-   Stack columns below 1200px.
-   Put actions beside the relevant heading or in the form footer.
-   Every flex/grid child must allow shrinking with `min-width: 0`.

### Surfaces

-   Use 1px borders.
-   Control radius: 6px.
-   Record radius: 10px.
-   Dialog radius: 12px.
-   Badge radius: 4px.
-   Use shadows only for dialogs and temporary controls:
    `0 16px 48px rgb(23 47 61 / 18%)`.
-   Use white records and quiet inset metadata.
-   Allow at most two nested bordered containers.
-   No blur or glass effects.
-   Numbered section markers orient workflows; they do not encode domain
    state.

------------------------------------------------------------------------

## 6. Shared controls and forms

Shared native-element primitives live in `components/ui`.

### Buttons

Variants:

-   Primary
-   Secondary
-   Danger
-   Quiet

Requirements:

-   Preserve `type`, `ref`, `disabled`, pending state, and event
    handlers.
-   Default shared buttons to `type="button"`.
-   Minimum height: 40px desktop and 44px below 1024px.
-   Provide visible hover, active, disabled, pending, and keyboard-focus
    states.
-   Do not create decorative buttons that have no action.

### Inputs

-   Native input, select, and textarea elements.
-   1px border, 6px radius, white background, 12px horizontal padding.
-   Labels above controls.
-   Help and error text below controls.
-   Placeholders never replace labels.
-   Invalid fields use danger outlines and `aria-describedby`.
-   Mutation controls remain disabled while requests are pending.
-   Checkbox and radio labels have 44px touch targets.
-   Preserve existing payloads and validation behaviour.

### Dialogs

-   Keep native dialog `showModal()` and `close()` guards and cancel
    handlers.
-   Shared Dialog adds styling but does not own lifecycle.
-   Maximum height: `calc(100dvh - 32px)`.
-   Width: bounded by `calc(100vw - 32px)`.
-   Use internal scrolling.
-   Backdrop: ink at 48%, without blur.
-   Preserve autofocus and return focus.
-   Confirmations must identify the affected record and consequence.
-   Use `role="alert"` for failures and `role="status"` for
    completion/loading.
-   Place errors near the relevant action with safe recovery guidance.

------------------------------------------------------------------------

## 7. Tables, lists, and filters

-   Use clear captions and quiet sticky headers.
-   Table body text: 14px.
-   Use row separators and restrained hover emphasis.
-   Selected rows use pale blue and an inset rule.
-   Preserve captions, scope, and every `data-label`.
-   Existing 720px container queries must transform rows into labelled
    records regardless of viewport.
-   Keep all data and actions available.
-   Scrolling regions must be bounded and keyboard-focusable.
-   Place filters beside the lists they control.
-   Empty states explain why content is absent and what actions are
    available.
-   Never populate empty states with fabricated records.

------------------------------------------------------------------------

## 8. Workflow states and status badges

Keep exact backend vocabulary and existing text prefixes.

  State                Visual treatment
  -------------------- ------------------
  `REQUESTED`          Neutral
  `DRAFT`              Neutral
  `CANCELLED`          Neutral
  `RESERVED`           Blue
  `READY_TO_START`     Blue
  `IN_PROGRESS`        Blue
  `EVIDENCE_PENDING`   Blue
  `UNDER_INSPECTION`   Blue
  `BLOCKED`            Danger
  `REWORK_REQUIRED`    Danger
  `ACCEPTED`           Human green only

Additional rules:

-   `CONFIRMED` reservation means a space/time is held; it does not mean
    quality approval.
-   Archived records are read-only.
-   Badges are small rectangles with meaningful text.
-   Never use dots alone to communicate status.
-   Do not rename, merge, or reinterpret backend states.

------------------------------------------------------------------------

## 9. Work-Zone Map

The map is a core operational surface and must remain a real interactive
map.

### Map foundation

-   Preserve Leaflet and Geoman.
-   Preserve `leafletGlobal` import order.
-   Empty map initial centre: Chennai `13.0827, 80.2707`, zoom 12.
-   Persisted geometry determines map fitting.
-   Minimum map height: 420px.
-   Preserve `min-h-0` and `min-w-0` flex constraints.
-   Read CSS colours through a helper with fixed test fallbacks.
-   Preserve GeoJSON alternatives, drawing/editing, fit actions, and
    cleanup.

### Basemap

-   CARTO Positron raster (`light_all`).
-   Configure through environment variables.
-   Include linked OpenStreetMap and CARTO attribution.
-   Browser basemap key is public in the built application: restrict it
    to exact deployment domains.
-   Use a separate local-development key.
-   Never use a privileged platform key.
-   Free tier only; no automatic paid upgrade, bulk fetching, or
    background prefetch.
-   If credentials are missing or tiles fail, leave a neutral canvas
    with a status notice outside the map. Keep operational geometry and
    controls intact.
-   Failed requests stop until the user explicitly retries the basemap.
-   Never silently switch providers.
-   Follow `docs/reports/map-ux/CONFIGURATION.md`.

### Zoom behaviour

-   Request raster tiles only through zoom 18.
-   Allow map zoom through 22 using Leaflet overzoom.
-   Enlarged raster imagery adds no new detail.
-   Do not request z19/z20 tiles simply because the map can zoom
    further.
-   Preserve initial fit padding 32 / maxZoom 17.
-   Preserve explicit zone-focus padding 44 / maxZoom 17.
-   Disable zoom, marker, and tile-fade animations.
-   Fit actions are immediate to avoid pending zoom transitions on route
    teardown.

### Zone lifecycle styling

Lifecycle is always its own visual layer.

  Lifecycle   Style
  ----------- --------------------------------------------------------
  DRAFT       Slate `#52616A`, 3px, dash `8 5`, 10% same-colour fill
  ACTIVE      Blue `#245D78`, 3px solid, 14% fill
  SUSPENDED   Rust `#994619`, 3px, dash `6 3 1 3`, 12% fill
  ARCHIVED    Grey `#5D6C74`, 2px, dash `2 4`, 4% fill

Selected lifecycle strokes become 5px with white casing beneath. Hover
adds 1px without recentering. Selected geometry renders last. Green is
never used for map lifecycle.

### Operational overlays

Operational overlays do not replace lifecycle:

-   Conflicting Work Zone: wider crimson dotted outline and sparse
    diagonal hatch.
-   Blocked package: graphite dash-dot and opposite diagonal hatch.
-   Conflict hatch takes precedence if both flags apply, but both text
    indicators remain.
-   These overlays refer to the whole existing zone, not an exact
    intersection or a new lifecycle state.
-   Casing and overlays are noninteractive and `pmIgnore`.
-   Only original geometry participates in selection/editing.
-   Tooltips use text nodes, never unescaped feature HTML.

### Drawing and editing

-   Drawing uses explicit blue 3px paths and dashed 2px hints.
-   Vertices: white centres, 3px blue borders, 18px visible diameter
    within 28px hit areas; 32px on touch.
-   Midpoint insertion handles: square, 14px, fully opaque.
-   Invalid drawing uses crimson.
-   Editing is temporary and is not a lifecycle state.

### Map controls and legend

-   Legend sits outside the canvas.
-   Separate groups: **Zone states** and **Operational overlays**.
-   Use exact SVG dash samples and minimum 12px text.
-   Selection information and basemap errors sit outside map geometry.
-   Zoom controls are 44px.
-   Metric scale remains visible.
-   Attribution wraps safely.
-   ResizeObserver invalidates size without resetting the user's
    viewport.
-   Selection alone does not fit the map.
-   Clean up observers, controls, patterns, groups, and listeners on
    unmount.

------------------------------------------------------------------------

## 10. Projects and project detail

Make project browsing and detail pages easy to scan.

-   Use clean project listings and clearly structured project
    information.
-   Keep project identity and metadata readable.
-   Use the existing backend status vocabulary.
-   Align actions consistently.
-   Keep project detail navigation permission-gated.
-   Preserve all API-backed data and existing workflows.
-   Do not invent sample projects, dates, progress, or metrics.

------------------------------------------------------------------------

## 11. Coordination workspace

Follow the established operational layout:

-   **Main column:** geographic context and package index.
-   **Workbench:** request, readiness, and evidence, using the actual
    selected package context.
-   Stack sections at narrower desktop sizes instead of squeezing the
    map or table.
-   Section jump links reduce scrolling without unmounting state.
-   Conflict diagnostics retain the three numbered spatial/time/activity
    dimensions and exact operational headings.
-   Preview remains advisory and unpersisted.
-   Never imply that a blocked reservation exists.

------------------------------------------------------------------------

## 12. Evidence, AI advisory, and human inspection

### Evidence

Prioritise:

1.  Requirement.
2.  Filename.
3.  Status.
4.  Upload metadata.

Preserve authorised retrieval and error states. Show checklist
completeness. View original images using `object-fit: contain` on a dark
neutral canvas; never crop evidence.

### AI advisory

-   Use a dashed indigo region.
-   Label exactly: **AI ADVISORY --- NON-BINDING**.
-   The implemented product currently reports screening unavailable.
    Preserve this honest state.
-   Do not implement the deferred backend model.
-   A future `FAILED` state must show: **SCREENING FAILED --- NO VALID
    AI RESULT** in rust.
-   `PENDING` means waiting.
-   Completed zero detections still do not mean human acceptance.
-   AI advice must remain visually separate from human inspection and
    acceptance.

### Human inspection

-   Use a separate solid-bordered ledger.
-   Show inspector authority, reasons, and original permission checks.
-   Preserve the distinction between human decisions and AI
    recommendations.

------------------------------------------------------------------------

## 13. Audit history and time

Keep the heading:

**AUDIT HISTORY --- APPEND ONLY**

Use a chronological vertical timeline with:

-   Actor and role.
-   Action.
-   Entity.
-   Request ID.
-   Safe details.
-   Timestamp.

Place filters above and pagination below. Audit records are read-only;
do not add edit/delete actions. The inspection timeline also remains
read-only.

Display times using existing Asia/Kolkata helpers. Preserve UTC
serialization, date boundaries, and historical timestamps.

------------------------------------------------------------------------

## 14. Responsive behaviour and accessibility

Verify at:

-   Desktop: 1440px.
-   Tablet: 768px.
-   Mobile: 390px.

Below 1024px:

-   Use horizontal navigation.
-   Stack forms.
-   Use 44px controls.
-   Use 16px text inputs to avoid mobile browser zoom.

Additional requirements:

-   Map controls stack below the canvas with existing collapse
    behaviour.
-   No fixed overlays may cover geometry or content.
-   Long identifiers wrap safely.
-   Flex/grid children use `min-width: 0`.
-   Fix widths and layout rather than hiding overflow.
-   Focus indicator: 3px primary with 3px offset.
-   Use a pale focus outline on dark navigation.
-   Provide a skip link visible on focus.
-   Preserve headings, labels, alerts, status announcements, keyboard
    controls, accessible names, and native focus trapping.
-   Respect `prefers-reduced-motion`.
-   Use only 120ms colour transitions.
-   Do not animate map zoom, markers, or tile fades.

------------------------------------------------------------------------

## 15. Interaction and motion principles

Interactions should be noticeable, predictable, and restrained.

Use:

-   Clear hover and focus states.
-   Immediate button feedback.
-   Functional filters and selections.
-   Accessible dropdowns and dialogs.
-   Helpful tooltips.
-   Loading, empty, and error states.
-   Clear success and failure notifications.
-   Existing application navigation and action handlers.

Motion rules:

-   Only 120ms colour transitions.
-   No decorative page-transition animations.
-   No animated counters or fabricated live indicators.
-   No map zoom, marker, or tile-fade animation.
-   Respect reduced-motion preferences.

Every visible interactive control must perform its real intended action.
Never add a control solely for appearance.

------------------------------------------------------------------------

## 16. Technical preservation requirements

This is a UI/UX refinement, not a backend redevelopment.

Do not modify:

-   Backend logic.
-   Database models or migrations.
-   API endpoints or payload structures.
-   Authentication or authorization.
-   Role and permission boundaries.
-   Existing routes.
-   Existing state management and query keys.
-   Map geometry, GeoJSON behaviour, or geographic defaults.
-   Workflow vocabulary and business rules.
-   Evidence retrieval and access controls.
-   Human inspection logic.
-   Audit history semantics.
-   Timezone conversion and UTC serialization.
-   Basemap provider, tile limits, or configuration rules.

Reuse existing components, utilities, and dependencies wherever
possible. Do not add unnecessary dependencies.

Never replace real backend data with dummy data. Never weaken tests to
make the redesign pass.

------------------------------------------------------------------------

## 17. Implementation sequence

Implement the redesign in small, reviewable slices:

1.  Inspect the complete frontend and existing design implementation.
2.  Identify all routes, pages, shared components, and current
    inconsistencies.
3.  Establish semantic tokens and shared typography, spacing, and
    surface rules.
4.  Refine shared navigation, headers, buttons, inputs, tables, badges,
    and dialogs.
5.  Redesign the Work-Zone Map.
6.  Redesign Projects and project detail pages.
7.  Refine the Coordination workspace.
8.  Refine Evidence, AI Advisory, and Human Inspection.
9.  Refine Audit History and Operator Profile.
10. Verify tablet and mobile layouts.
11. Run typecheck, lint, full Vitest, and production build.
12. Review the final diff for changes to handlers, permissions, query
    keys, and payloads.

Do not stop after redesigning the dashboard or one page.

------------------------------------------------------------------------

## 18. Verification and completion criteria

For every meaningful implementation slice, run:

-   Typecheck.
-   Lint.
-   Full Vitest suite.
-   Production build.

Verify actual behaviour for:

-   Navigation and route access.
-   Map fitting, drawing, editing, and selection.
-   Map layer ordering and legend.
-   Dialog open/close and focus return.
-   Evidence retrieval and error states.
-   Filters, tables, and pagination.
-   Coordination and reservation states.
-   Human inspection and role boundaries.
-   Audit read-only behaviour.
-   Responsive layouts at all three target widths.

Record screenshots and blockers honestly. Mocked tests are not live role
checks.

### Final acceptance criteria

The redesign is complete only when:

-   Every existing page follows one coherent design system.
-   The interface is simple, clean, elegant, and easy to use.
-   The map remains fully operational.
-   Interactive controls work and provide clear feedback.
-   Responsive layouts preserve all important information.
-   Accessibility and reduced-motion requirements are respected.
-   Existing APIs, business logic, permissions, and data remain intact.
-   All required checks pass, with any remaining blockers documented.

**Final instruction:** Implement the changes directly in the existing
codebase. Do not return only suggestions, mockups, or screenshots. At
completion, provide a concise summary of modified pages/components,
verification results, and any unresolved issues.
