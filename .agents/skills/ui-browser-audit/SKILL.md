---
name: ui-browser-audit
description: Performs real-browser visual and interaction QA of InfraPulse maps, conflict workflows, evidence/AI/human inspection surfaces and responsive layouts against DESIGN.md. Don't use for backend-only changes or static code linting.
---

# InfraPulse UI Browser Audit Skill

## Purpose and phase context

Use when a UI workflow is implemented or changed, and during final visual acceptance.

- **Phase 1 — Week 1:** app shell, role-aware rail, map canvas and Geoman work-zone drawing.
- **Phase 2 — Week 2:** reservation conflict card, map overlap emphasis and dependency-blocked presentation.
- **Phase 3 — Week 3:** evidence canvas, AI advisory/failure panel and human inspection sign-off ledger.
- **Phase 4 — Week 4:** responsive visual regression and final browser walkthrough.

Read `@DESIGN.md`, `@docs/PRD.md`, `@docs/ARCHITECTURE.md` and `.agents/rules/frontend-ui.md` before testing.

## 1. Start the application safely

1. Inspect `docker-compose.yml`, `frontend/package.json`, backend run configuration and README first.
2. Use the repository's actual start scripts and environment contract. Do not invent ports, credentials, API health routes or database seed accounts.
3. Start Postgres/PostGIS and SeaweedFS through documented Docker Compose commands when the browser journey needs them.
4. Start backend and frontend using existing scripts or Compose services. Keep long-running processes attached to Antigravity-managed tasks where available.
5. Confirm frontend and backend are reachable using configured URLs. Confirm the browser points to the local InfraPulse instance, not a different running project.
6. Use only documented test/seed accounts and non-sensitive demo evidence. Never read `.env` or display secrets.

## 2. Open Antigravity browser

Use Antigravity `/browser` to open the configured local frontend. Use its real-browser interaction, screenshot, console and network inspection capabilities.

At each viewport, verify:
- no uncaught console errors;
- no failed same-origin API requests or unexpected network errors;
- no repeated React key warnings, map initialization errors or Geoman listener errors;
- no broken images or storage permission failures;
- no horizontal page overflow;
- all critical actions are reachable and keyboard focus is visible.

Separate expected negative responses (for example a deliberate 409 conflict or 403 permission denial) from unexpected failures. Confirm expected response is rendered as designed.

## 3. Desktop audit — 1440px

Set browser viewport width to **1440px** and use the height appropriate to the browser window.

Inspect:
- warm survey-paper application chrome, drafting-white panels and crisp 1px architectural hairlines;
- slim role-aware left navigation rail;
- top UTC time-window/filter utility bar;
- full-viewport Leaflet canvas as the dominant work surface;
- docked right inspector drawer that does not obscure essential map context;
- readable map legend, attribution, scale and controls;
- IBM Plex Sans UI typography and IBM Plex Mono/tabular numerals for coordinates, SRID, UTC, IDs, confidence and hashes;
- semantic token correctness: Survey Blue primary, Hazard Crimson conflict, Approval Pine only human `ACCEPTED`, Slate Indigo only AI advisory, Fault Rust inference failure.

Capture a desktop screenshot of the primary map workspace and one workflow-specific surface.

## 4. Leaflet + Geoman interaction audit

Using a documented test/admin account:
1. Open a project and map.
2. Start a new draft work zone.
3. Create and edit a polygon with Geoman.
4. Save it through the normal API workflow.
5. Refresh/reopen and verify persisted geometry reloads.
6. Confirm draft uses graphite dashed styling; active uses solid Survey Blue.
7. Trigger the prepared reservation conflict fixture or the supported test workflow.
8. Confirm conflict geometry has Hazard Crimson stroke plus dotted/dashed/hatch distinction—not color alone.
9. Confirm `Focus Overlap on Map` moves/fits the map to the exact overlap and updates the single inspector.
10. Confirm dependency-blocked geometry uses graphite dash-dot and hatch/lock cue.
11. Navigate away and return; verify there are no duplicated layers, handlers or map instances.

Do not create unsafe or misleading fake business data. Use seeded fixtures documented in the repository.

## 5. Conflict and dependency workflow audit

Verify the conflict card displays:
- requested and conflicting zone IDs;
- work-package IDs where authorised;
- existing and requested UTC windows with explicit timezone;
- requested and existing activity pair;
- distinct spatial, temporal and compatibility reasons;
- `Focus Overlap on Map` action;
- safe suggestion to change time, revise geometry or ask an administrator to configure an unconfigured pair.

Verify the dependency view distinguishes `RESERVED` from `READY_TO_START` and shows mandatory predecessor blockers. Never display a generic “approved zone” state; work-zone lifecycle remains DRAFT, ACTIVE, SUSPENDED, ARCHIVED.

## 6. Evidence, AI and human QA split-pane audit

Use a valid seeded or uploaded demo image in the private SeaweedFS workflow.

Inspect the Evidence & QA surface:
- original SeaweedFS-backed photo is visible after backend authorisation;
- evidence category, work-package ID, uploader, UTC upload time, dimensions and checksum fragment are legible;
- AI bounding-box overlay is separate/toggleable and does not mutate the original image;
- AI panel has dashed or clearly demarcated Slate Indigo styling and the exact label `AI ADVISORY — NON-BINDING`;
- model name/version, status, class and confidence are visible;
- AI does not show Approval Pine or a green checkmark;
- human inspection ledger is physically separate with a solid graphite border and heading `HUMAN INSPECTION DECISION`;
- only Quality Inspector sees enabled ACCEPTED / REWORK_REQUIRED controls.

Run or load a controlled failed-inference test fixture:
- UI prominently displays Fault Rust and `SCREENING FAILED — NO VALID AI RESULT`;
- error reason is safe and actionable;
- authorised retry is visible where supported;
- no “no pothole detected”, clean, pass or accepted status appears for FAILED;
- failed inference does not create or alter `human_decisions`.

Do not fabricate successful AI output or label an inference failure as clean to complete the visual walkthrough.

## 7. Tablet audit — 768px

Set browser viewport width to **768px**.

Verify:
- inspector drawer converts into a bottom sheet with clear close/expand controls;
- map context remains available when the sheet is collapsed;
- all interactive targets are at least 44 × 44 CSS px;
- forms stack naturally;
- map controls do not overlap critical content;
- conflict details and QA panels remain readable;
- no horizontal page overflow;
- no important content is hidden behind fixed action bars or the browser viewport.

Capture a tablet screenshot of the map and one evidence/inspection view.

## 8. Anti-slop and visual compliance

Compare the actual browser UI with `@DESIGN.md`. Explicitly reject:
- neon purple/cyan gradients;
- heavy glassmorphism over map tiles;
- generic decorative KPI hero banners with emojis;
- pure `#000000` text;
- Approval Pine on anything except human-signed `ACCEPTED`;
- green checkmarks or pass language on AI findings or failed runs;
- lorem ipsum, invented testimonials or fabricated metrics;
- statuses communicated by color alone;
- oversized rounded cards or fuzzy shadows replacing hairline structure.

Check visible map attribution and meaningful empty/loading/403/failed states.

## 9. Browser audit report

Return:
- phase/week and commit/working-tree reference;
- tested role and test fixture identifiers (never passwords/tokens);
- 1440px and 768px results;
- screenshots/artifact locations;
- console error count and network failure count, with details for each;
- map/Geoman create-edit-save-reload result;
- conflict/overlap focus result;
- dependency-blocked result;
- Evidence + AI Advisory + Human Sign-Off result;
- FAILED inference alert result;
- design/accessibility failures and exact locations;
- final status: PASS, PASS WITH ISSUES, or FAIL.

A screenshot alone is not proof of interaction. Record actual create/save/reload, API and browser observations.
