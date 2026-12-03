---
document_type: product_design_system
product: InfraPulse
version: "1.0"
status: implementation_baseline
team: Tech Igniters
---

# InfraPulse — Product Design & Interaction System

> A field-ready geospatial operations instrument for civil infrastructure teams. The interface should feel like a precise survey workstation: calm, legible, accountable and operationally useful under pressure.

## 1. Design position

InfraPulse is not a generic AI SaaS dashboard. It is a civil-engineering coordination instrument whose primary working surface is a geographical map. Every screen should help an operator answer four questions quickly:

1. **Where is the work?** — exact zone geometry, boundary, location and spatial relationship.
2. **When is it planned?** — explicit UTC window and reservation state.
3. **What is blocking it?** — conflicting zone, incompatible activity, or unaccepted predecessor.
4. **What evidence supports the decision?** — original photographs, advisory AI findings and a separately signed human inspection decision.

The interface must prioritise operational clarity over decoration. Make uncertainty, failure and authority visible. Never make an AI suggestion look like a human approval.

## 2. Visual theme & atmosphere

### 2.1 Field-ready Swiss topographic / industrial instrument aesthetic

Use a **high-clarity Swiss topographic / industrial instrument** visual language:
- Warm survey-paper light chrome frames a full-bleed interactive map canvas.
- Crisp 1px architectural hairlines define panels, dividers, map controls and table rows.
- Use restrained, purposeful surface layering; do not use fuzzy drop shadows as the main separation mechanism.
- Prefer exact alignment, compact metadata, measured whitespace and clear hierarchy.
- Keep the atmosphere calm under outdoor or control-room pressure: no visual noise, blinking decoration, novelty gradients or ornamental illustrations.
- Use topographic conventions—contours, coordinates, boundary lines, scale, north/orientation cues and measured distance—only when they add operational meaning.
- The map is a working instrument, not a wallpaper image. Keep its information visible and unobscured.

### 2.2 Surface hierarchy

| Surface | Treatment | Intended use |
|---|---|---|
| Application chrome | Warm survey-paper background | Page frame, navigation rail, top utility bar |
| Primary work surface | Full-bleed map canvas | Zone selection, conflict inspection, spatial context |
| Panels and drawers | Drafting white | Forms, inspectors, evidence metadata, decision ledgers |
| Secondary inset | Pale survey grey | Metadata groups, table headers, disabled context |
| Structural separators | Graphite-tinted 1px hairlines | Panel edges, rows, section divisions |

Use flat surfaces and hairlines first. A shadow may indicate elevation for a temporary popover only; it must remain subtle and never substitute for a border.

## 3. Exact semantic color system

Color is semantic, not decorative. Use the tokens below; do not invent alternate shades ad hoc. Neutral tints may be derived from the listed neutral base tokens for surface fills, but preserve the semantic hue and contrast relationship.

### 3.1 Core tokens

| Token | Hex | Role | Rules |
|---|---|---|---|
| `paper-100` | `#F2F0E8` | Warm survey-paper canvas | Default application chrome and page background |
| `drafting-0` | `#FFFFFF` | Drafting white | Main cards, drawers, forms and evidence surfaces |
| `survey-50` | `#E9E7DF` | Pale survey inset | Quiet inset surfaces and table header background |
| `graphite-900` | `#29323A` | Graphite slate ink | Primary text, headings, icons and strong linework; never use pure black |
| `graphite-700` | `#4E5962` | Secondary slate ink | Secondary text, labels and map annotation |
| `graphite-500` | `#78838B` | Muted slate | Disabled labels, quiet boundaries and neutral state details |
| `line-300` | `#C9CBC7` | Architectural hairline | 1px separators and panel edges |
| `line-200` | `#D9DAD5` | Soft hairline | Low-emphasis row and inset dividers |
| `survey-blue-700` | `#315A73` | Single grounded primary accent | Primary action, selected navigation, active-zone geometry and focus ring |
| `survey-blue-100` | `#E5EDF1` | Primary accent tint | Subtle selected and active-zone fills |
| `hazard-crimson-700` | `#A8323A` | Hazard Crimson | Conflicts, invalid reservation results and spatial collision overlays only |
| `hazard-crimson-100` | `#F5E6E6` | Hazard tint | Conflict panels and warning backgrounds |
| `approval-pine-700` | `#276247` | Approval Pine | **Reserved exclusively for human-signed QA approval** |
| `approval-pine-100` | `#E7F0EA` | Approval tint | Human-inspector ACCEPTED state and signed approval ledger only |
| `advisory-indigo-700` | `#505B83` | Slate Indigo | **Reserved exclusively for non-binding AI advisory findings** |
| `advisory-indigo-100` | `#ECEEF5` | Advisory tint | AI finding panel and AI annotation background only |
| `fault-rust-700` | `#A34F2B` | Fault Rust | **Reserved for failed ONNX inference and processing faults** |
| `fault-rust-100` | `#F5EAE4` | Fault tint | Failed inference banner and fault details only |

### 3.2 Strict functional rules

- `survey-blue-700` is the one grounded primary accent. Use it for primary interactive emphasis, selected controls, focus and ACTIVE work-zone cartography.
- `hazard-crimson-700` is for detected reservation conflicts and invalid/conflicting conditions. It must not be used as ordinary brand decoration.
- `approval-pine-700` is **never** a generic success green. Use it only when a Quality Inspector has recorded a human `ACCEPTED` decision. Do not use it for healthy services, saved forms, completed uploads, valid reservations or AI results.
- `advisory-indigo-700` is reserved for model-generated AI findings. Always pair it with an explicit `AI ADVISORY — NON-BINDING` label. Never show a green checkmark or acceptance language beside it.
- `fault-rust-700` is reserved for failed ONNX inference, missing model/runtime, timeout or an invalid model result. Use an explicit `SCREENING FAILED` label.
- A reservation with status `RESERVED` is not a QA approval. Display it with survey blue, not Approval Pine.
- A work zone in state `ACTIVE` is an administratively active zone, not a human QA approval. Display it with survey blue, not Approval Pine.
- Never communicate state using color alone. Pair every status color with text, iconography or a stroke pattern.
- Text must remain readable against its background. Never use pure `#000000`; the darkest text token is `#29323A`.

## 4. Typography system

Use **IBM Plex Sans** (or a metrically similar engineered humanist sans) for interface text and **IBM Plex Mono** for technical values. Do not load a third display font.

### 4.1 Font roles

- **IBM Plex Sans:** navigation, headings, forms, buttons, tables, explanatory copy and status labels.
- **IBM Plex Mono:** coordinates, SRID tags, UTC timestamps, zone IDs, work-package IDs, confidence scores, bounding boxes, object/checksum fragments and audit hashes.
- Apply `font-variant-numeric: tabular-nums` to all numeric data in monospace and to aligned quantities in tables.
- Keep technical values copyable; do not convert identifiers into decorative graphics.

### 4.2 Type scale

| Token | Size / line height | Weight | Usage |
|---|---:|---|---|
| `display` | 32 / 40 px | 600 | Rare project title / overview heading |
| `h1` | 26 / 34 px | 600 | Main page title |
| `h2` | 20 / 28 px | 600 | Drawer and major section title |
| `h3` | 16 / 24 px | 600 | Card and subsection title |
| `body-lg` | 16 / 24 px | 400 | Important explanatory copy |
| `body` | 14 / 20 px | 400 | Default interface text |
| `body-medium` | 14 / 20 px | 500 | Table values and emphasis |
| `label` | 12 / 16 px | 600 | Form labels and metadata keys |
| `caption` | 11 / 16 px | 400 | Secondary metadata and helper text |
| `mono-body` | 13 / 20 px | 500 | IDs, timestamps and coordinates |
| `mono-small` | 11 / 16 px | 500 | SRID, checksums and technical tags |
| `button` | 14 / 20 px | 600 | Buttons and primary actions |

Do not reduce important body text below 14px. Captions may be 11px only for secondary metadata, never for an instruction or critical state.

## 5. Spatial & map-first layout architecture

### 5.1 Desktop composition

The default desktop product view is a **full-viewport Leaflet + Geoman canvas** framed by compact controls.

- **Left rail:** slim, role-aware navigation, approximately 64–72px wide. Show only destinations relevant to the authenticated role. Tooltips and accessible names are mandatory for icon-only controls.
- **Top utility bar:** approximately 56px high. Contains project selector, time-window range, activity filters, contractor filter, map search and a compact live status summary. Keep the active UTC window visible.
- **Map canvas:** fills remaining viewport and is the dominant work surface. Do not place a large dashboard banner over it.
- **Right inspector drawer:** docked slide-over, approximately 400–440px wide on large desktop. Shows selected zone/work package, conflicts, dependency readiness, evidence or inspector detail. It should not permanently obscure the map; allow collapse.
- **Map control stack:** zoom, locate-selection (not live GPS tracking), layer visibility, fit selected geometry and scale bar. Keep controls in a consistent corner with sufficient map margin.
- **Context panels:** open from a selected feature or workflow action. Avoid multiple overlapping drawers.

### 5.2 Tablet and mobile behaviour

- At widths below 1024px, convert the right inspector drawer into a bottom sheet with clear drag/close affordance and a stable action footer.
- At widths below 1024px, all interactive touch targets must be at least 44 × 44 CSS pixels.
- Keep the map usable while the bottom sheet is collapsed; when expanded, preserve a visible map context or provide a minimap/selected-zone thumbnail.
- Stack form fields into one column; move non-critical metadata into collapsible sections.
- No horizontal page overflow at any supported viewport. Tables may scroll within their own bounded container, but the page itself must not overflow horizontally.
- Do not shrink critical map labels or action controls to make a desktop layout fit.

### 5.3 Spacing and geometry

Use a **4px base spacing scale**: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64px. Use 16px as the default card/drawer inner padding and 24px for major section spacing.

Corner radii are disciplined:
- 2px: chips, compact data cells and technical tags.
- 4px: inputs, buttons, small cards and map controls.
- 6px: standard cards and drawers.
- 8px: only large contextual surfaces or bottom sheet top corners.
- Avoid pill-shaped cards and oversized rounded containers. A badge may be compactly rounded, but never use a pill to obscure state semantics.

## 6. Leaflet + Geoman cartographic language

Map geometry must be readable over a neutral, low-contrast base map. Provide visible attribution. Draw boundaries with crisp strokes and restrained fill opacity. Always combine **stroke style and color**; never rely on color alone.

| Domain state | Stroke + color | Fill / pattern | Label and behaviour |
|---|---|---|---|
| `DRAFT` work zone | Graphite `#78838B`, long-dashed (`8 5`), 2px | Very light neutral fill; no hatch | `DRAFT`; editable only by authorised administrator while draft |
| `ACTIVE` work zone | Survey Blue `#315A73`, solid, 2.5px | `#E5EDF1` at low opacity | `ACTIVE`; selected zone gets a stronger outer focus line |
| Conflict overlap | Hazard Crimson `#A8323A`, dotted/short-dashed (`2 4`), 3px | Diagonal crimson hatch at low opacity | `CONFLICT`; show overlap boundary and focus action |
| Dependency-blocked package/zone overlay | Graphite `#4E5962`, dash-dot (`6 3 1 3`), 2.5px | Diagonal graphite hatch at low opacity | `BLOCKED`; pair with lock/dependency icon and predecessor reason |

Additional map rules:
- A reservation is represented by zone geometry plus a time-window label; do not invent a new work-zone lifecycle state for `RESERVED`.
- A work zone's actual lifecycle remains `DRAFT`, `ACTIVE`, `SUSPENDED`, `ARCHIVED` as defined in the PRD.
- A human QA approval marker may use Approval Pine only when tied to a recorded `human_decisions.decision = ACCEPTED` row.
- AI-detected pothole bounding boxes use Slate Indigo dashed outlines and an `AI` tag; they must not resemble approved work-zone boundaries.
- Failed inference has no “no finding” overlay. Display Fault Rust in the inspector panel and leave the photo without a misleading clean-state mark.
- Use map legend entries with both line sample and textual state label.
- Geoman edit handles must be visually distinct from saved geometry. Editing is a temporary state, not a new domain status.
- On map click, update one selected-feature inspector; avoid opening multiple panels.

## 7. Signature component specifications

### 7.1 Evidence & QA Split-Pane

A dedicated inspection surface must visually separate three independent layers:

**A. Original evidence canvas**
- Display the original image from authorised SeaweedFS retrieval.
- Show evidence category, work-package ID, uploader, uploaded UTC timestamp and checksum fragment in IBM Plex Mono.
- Allow zoom/pan without altering the stored original.
- Show image dimensions and file type in secondary metadata.
- Do not draw AI boxes permanently into the source image; render them as a toggleable overlay.

**B. AI Advisory panel**
- Use Slate Indigo border/tint and a visible `AI ADVISORY — NON-BINDING` label.
- Show model name/version, inference status, confidence score and detection boxes.
- Confidence uses IBM Plex Mono with tabular numerals.
- Clearly state that screening detects potholes only and does not certify construction quality.
- Never use Approval Pine or a green checkmark for AI findings.
- If inference is `FAILED`, replace advisory results with a prominent Fault Rust banner: `SCREENING FAILED — NO VALID AI RESULT`. Include a safe failure reason and retry action where authorised. Never display “No pothole detected” for a failed run.

**C. Human Inspection Sign-Off ledger**
- Physically separate from the AI panel using a solid 1px graphite border and its own heading: `HUMAN INSPECTION DECISION`.
- Show inspector identity, role, decision, UTC decision timestamp and comments/rework reasons.
- Only a persisted inspector `ACCEPTED` decision may use Approval Pine.
- `REWORK_REQUIRED` uses Hazard Crimson as an operational action state, not approval green.
- Provide explicit `Record decision` controls only to an authorised Quality Inspector.
- Administrators, Contractor Supervisors and Field Engineers cannot see a substitute “approve” action.

On wide screens, use a split layout with original photo at left and advisory/ledger panels to the right or in stacked sections. On narrow screens, stack in this order: original evidence, AI advisory/failure, human decision ledger. The solid human ledger boundary must remain visually distinct.

### 7.2 Conflict Resolution Card

The conflict card must answer: what overlaps, when, why and what the operator can do.

Required contents:
- Clear heading: `RESERVATION CONFLICT`.
- Hazard Crimson indicator and textual conflict state.
- Existing overlapping work-zone ID and work-package ID, displayed in monospace.
- Requested and existing UTC windows, displayed in monospace with timezone marker.
- Requested activity and existing activity pair, with explicit `INCOMPATIBLE` label.
- Conflict dimensions as separate rows: spatial intersection, UTC time overlap, activity compatibility.
- One primary operational action: **`Focus Overlap on Map`**.
- Secondary action may open the conflicting work package if the caller is authorised.
- Suggested resolution should be factual: adjust time window, revise geometry or request an administrator to configure the activity pair. Never silently change the reservation.

When multiple reasons exist, show all applicable reasons, not only the first one. Do not expose details of a project/resource that the user is not authorised to view.

### 7.3 Immutable Audit Timeline ledger

Render audit history as a vertical ledger, not a social activity feed.

Each row contains:
- UTC timestamp in IBM Plex Mono.
- Actor name/ID and effective role.
- Action/event code.
- Entity type and entity ID.
- Concise event details.
- Request/correlation ID when available.

Use a fixed vertical rule and compact event markers. Do not offer edit/delete affordances. Clearly label the section `AUDIT HISTORY — APPEND ONLY`. The interface must not imply cryptographic tamper-proofing; this is the application's append-only audit record.

## 8. Interaction and content rules

- Prefer direct, operational labels: `Create work package`, `Check reservation`, `Focus overlap on map`, `Upload required evidence`, `Retry screening`, `Record inspection decision`.
- Show UTC explicitly in scheduling and audit views. A local-time helper may be shown secondarily, never as the only timestamp.
- Confirm consequential actions such as reservation cancellation, zone archival and inspection decisions. Explain the consequence before confirmation.
- Loading, empty, permission-denied, offline and failed states must be designed—not left as browser defaults.
- A 403 response must show an access explanation and safe navigation path; never keep presenting a disabled action as if it might succeed.
- Use realistic civil-engineering fixtures throughout development and screenshots. Approved example fixtures:
  - Project: `North Quay Utility Renewal — Package NQ-04`
  - Work zone: `NQ-04 / Chainage 0+120–0+185`
  - Activities: `ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`
  - Work packages: `WP-NQ04-CUT-001`, `WP-NQ04-CABLE-002`, `WP-NQ04-RESTORE-003`
  - Example reservation: `2026-12-07T03:30:00Z` to `2026-12-07T07:30:00Z`
  - Example evidence categories: `BEFORE_RESTORATION`, `COMPLETED_SURFACE`, `FINAL_WIDE_VIEW`
  - Example zone ID: `ZONE-NQ04-012`
- Fixture identifiers are demonstration labels; production database primary keys remain UUIDs.
- Never use lorem ipsum, fake user testimonials, fabricated metrics or invented performance claims.

## 9. Strict anti-AI-slop bans

Do not create:
- Neon purple/cyan gradients or generic “AI glow” treatments.
- Heavy glassmorphism or translucent frosted panels over map tiles.
- Generic decorative KPI hero banners with emojis.
- Pure `#000000` text or pure-black page backgrounds.
- Green checkmarks, Approval Pine, “approved” labels or success language on AI findings or failed inference.
- Lorem ipsum, placeholder testimonials, fictional customer logos or fabricated success metrics.
- Oversized rounded cards, floating blobs, random abstract illustrations or excessive drop shadows.
- Dashboard layouts that bury the map below rows of generic KPI cards.
- Unlabelled color-only statuses or inaccessible icon-only actions.

## 10. Accessibility and field-use standards

- Minimum 44 × 44 CSS px touch targets below 1024px viewport width.
- Keyboard-operable map controls and all non-map workflows; provide an accessible alternative to polygon editing for users who cannot use pointer gestures.
- Visible focus indicator using Survey Blue with adequate contrast.
- Do not use color alone: every state includes text and/or a distinct line pattern/icon.
- Respect reduced-motion preference; no pulsing alert animation as the only warning cue.
- Maintain readable contrast for small labels and metadata. Critical decision text must be at least 14px.
- Ensure image overlays do not obscure the original evidence; provide overlay toggle and legend.
- Provide useful accessible names for map buttons, layers, drawers and action icons.
- No horizontal overflow at desktop, tablet or mobile breakpoints.
- Error messages identify the problem and the corrective action without exposing internals or secrets.

## 11. Design acceptance checklist

Before merging UI work:
- Map remains the primary work surface on desktop.
- Application chrome uses warm paper and drafting white, with 1px hairlines.
- Correct semantic tokens are used; Approval Pine appears only for human `ACCEPTED`.
- Slate Indigo is limited to non-binding AI findings; Fault Rust marks inference failure.
- Coordinates, SRID, UTC, IDs, confidence and audit hashes use monospace/tabular numerals.
- Draft, active, conflict and blocked geometries differ by both stroke pattern and color.
- Evidence, AI advisory and human sign-off remain visually separated.
- Conflict card includes IDs, UTC windows, activity pair and `Focus Overlap on Map`.
- Audit ledger has no mutation controls.
- Touch targets and 1440px/768px layouts are verified; no page-level horizontal overflow.
