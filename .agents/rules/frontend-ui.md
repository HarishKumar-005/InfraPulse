---
trigger: glob
globs: "frontend/**/*.ts, frontend/**/*.tsx, frontend/**/*.css"
description: "Load for React/TypeScript UI, styling, maps, Leaflet-Geoman interactions, role-aware workflows, evidence review and responsive visual implementation."
---

# Frontend UI & Map Interaction Rules

## Mandatory design source

Before any UI, CSS, component, layout, map styling or interaction edit, read `@DESIGN.md` in full. Also follow `@docs/PRD.md` for role/state behaviour and `@docs/ARCHITECTURE.md` for API/data contracts. Do not substitute a generic SaaS dashboard pattern for the InfraPulse design system.

## Phase mapping

- **Phase 1 — Week 1:** application shell, role-aware navigation, project workspace, map and work-zone drawing.
- **Phase 2 — Week 2:** reservation request, conflict card/map overlay, dependency readiness and impact view.
- **Phase 3 — Week 3:** execution workspace, evidence checklist/upload, AI advisory/failure panel, human inspection ledger.
- **Phase 4 — Week 4:** complete integration, responsive polish, accessibility and `/browser` verification.

Always state both phase and week in implementation plans.

## Role-aware UI and backend authority

Use exact roles: `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`.
- Navigation, routes and actions must reflect the PRD role matrix.
- Treat frontend role gating as usability only; backend remains authoritative.
- Handle HTTP 403 gracefully with a clear access explanation and safe route back. Do not retry endlessly or expose protected resource details.
- Do not render inspector acceptance controls for administrators, Contractor Supervisors or Field Engineers.
- Display only resources the authenticated project membership/contractor/assignment is allowed to access.
- Use exact work-zone states `DRAFT`, `ACTIVE`, `SUSPENDED`, `ARCHIVED` and work-package states from the PRD. Do not invent a generic `APPROVED` work-zone state.

## Map and Leaflet + Geoman lifecycle

- Use Leaflet + React Leaflet + Leaflet-Geoman Free.
- Map is the primary desktop work surface; preserve the spatial context when opening the right inspector drawer.
- Match `@DESIGN.md` cartography: Draft dashed graphite, Active solid Survey Blue, Conflict crimson dotted/hatched, Dependency-Blocked graphite dash-dot/hatched. Stroke pattern and color both communicate state.
- Draw editable draft geometry distinctly from persisted geometry. Editing is not a domain state.
- Validate on frontend for usability, but rely on backend PostGIS validation as authority.
- Clean up Leaflet event handlers, Geoman listeners, temporary layers, observers and subscriptions on component unmount. Avoid duplicate layer/listener creation after React rerenders.
- Use stable layer IDs/refs; do not create a new map instance on every state update.
- On selection, focus one feature and update the single inspector drawer. `Focus Overlap on Map` must pan/fit bounds and visually emphasise the exact overlap.
- Include map attribution and keyboard-accessible map controls. Provide a form/list alternative for users who cannot draw with a pointer.

## AI advisory and human QA visual separation

- AI output must be labelled `AI ADVISORY — NON-BINDING`, use Slate Indigo and remain visually distinct from the human decision ledger.
- AI confidence, class, bbox and model version are technical evidence, not approval.
- `FAILED`/`inference_failed` must show Fault Rust and explicit `SCREENING FAILED — NO VALID AI RESULT`; never display a green tick, clean status or “no pothole detected”.
- Human inspection decision belongs to the separate solid-bordered `HUMAN INSPECTION DECISION` ledger.
- Approval Pine is allowed only for a persisted human `ACCEPTED` decision. A reservation in `RESERVED` or zone in `ACTIVE` is not QA approval.
- Only Quality Inspector sees enabled `ACCEPTED`/`REWORK_REQUIRED` actions. Confirm decision and show comments/rework reasons.

## Layout, accessibility and responsive behaviour

- Desktop: slim left role-aware rail, top time-window/filter bar, map canvas, right inspector drawer.
- Below 1024px: inspector becomes a bottom sheet; touch targets at least 44 × 44 CSS px.
- Use the 4px spacing scale and restrained radii from `@DESIGN.md`.
- No page-level horizontal overflow at desktop, tablet or mobile.
- Always show UTC for schedule/audit values. Use IBM Plex Mono/tabular numerals for coordinates, SRID, IDs, confidence and timestamps.
- Provide visible focus, keyboard operation, accessible names, text labels for state and reduced-motion support.
- Do not use colour alone to communicate statuses.
- Use realistic InfraPulse fixtures from `@DESIGN.md`; never lorem ipsum or fabricated metrics.

## Verification

Run:
```bash
npm run typecheck
npm test -- --run
```
from `frontend/`.

Use Antigravity `/browser` to verify the actual running application at:
- Desktop: **1440px** viewport width.
- Tablet: **768px** viewport width.

Inspect navigation for each role, map canvas and drawer/bottom sheet, conflict card, evidence/AI/human sign-off separation, 44px touch targets at tablet width and zero page-level horizontal overflow. Report what was actually observed; source inspection alone is not browser verification.
