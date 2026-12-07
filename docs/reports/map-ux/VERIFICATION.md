# Geospatial map UX implementation and verification

Phase 4 — Week 4 · 2026-12-06 · main working tree (not committed)

## Outcome

Implemented CARTO Positron raster, stronger lifecycle geometry, independent warning layers, selected-zone casing, larger drawing handles, responsive legends, 44px zoom controls and a basemap failure state that leaves Leaflet and Geoman mounted. All three map surfaces passed desktop/tablet/mobile layout checks. Final frontend gates passed. Verification limitations are explicitly listed below; this is not full-stack release certification.

No paid subscription, new package, backend/API/model/auth change or persisted geometry change was made. The pre-existing untracked docs/INFRAPULSE_HANDS_ON_DEMONSTRATION_GUIDE.md was left untouched. Private environment files were neither inspected nor edited. The owner configured the basemap key.

## Provider verification

Reviewed https://carto.com/basemaps/#styles and, through the browser, https://dashboard.basemaps.carto.com/v1/plans. The JSON specifies the current raster template `/rastertiles/{style}/{z}/{x}/{y}.png`, including `light_all` (Positron). The legacy subdomain URL returned API-key-required watermark images despite a key parameter. Switching to the canonical `https://basemaps.cartocdn.com/rastertiles/light_all/` URL resolved this: actual Chennai streets/buildings rendered without watermarks. Eight of eight observed tiles loaded in the final desktop inspection.

Configuration uses VITE_MAP_PROVIDER and VITE_CARTO_BASEMAP_API_KEY, passed through Compose. No key is hardcoded. The browser key is necessarily public at runtime; owner-managed domain/referrer restrictions must be applied at CARTO. The app sends an origin-compatible referrer policy and keeps linked OSM/CARTO attribution visible. The platform endpoint supplied earlier is not used for raster basemaps.

Free-tier limits reviewed: 1M commercial / 5M non-commercial tile requests per UTC calendar month across account keys. No purchase or automatic upgrade was performed. Detailed owner setup and restrictions: [CONFIGURATION.md](CONFIGURATION.md).

## Rendering and interaction

- DRAFT: slate, 3px, `8 5`, 10% fill. ACTIVE: blue, 3px solid, 14% fill. SUSPENDED: rust, 3px, `6 3 1 3`, 12% fill. ARCHIVED: grey, 2px, `2 4`, 4% fill.
- Selected lifecycle: 5px outline and white casing; selected bundle rendered last. Hover increases width without recentering. Text describes name, lifecycle and each applicable warning.
- Conflicting Work Zone: crimson dotted exterior and diagonal hatch. Blocked package: graphite dash-dot exterior and opposite hatch. Lifecycle remains an independent layer. If both warnings apply, conflict hatch wins while both text indicators remain.
- Decorative layers use pmIgnore and are noninteractive. The original API geometry remains the selectable layer. No inferred intersection polygon is fabricated.
- Geoman drawing has explicit blue paths and hints; visible handles have white centres and blue borders, 28px desktop hit areas (18px visual centres), 32px coarse-pointer hit areas; midpoint markers are distinct squares.
- Legend and notices sit outside the geometry canvas. Zoom controls measure 44×44 CSS pixels. Metric scale and attribution are visible.
- Initial fit, explicit focus, Chennai defaults and coordinate semantics are preserved. Resize invalidation does not intentionally reset the user's viewport. Overview maps remount when the selected project changes.
- Zoom/marker/fade animations and animated fitting are disabled. A zoom transition teardown exception observed during testing did not recur in repeated zoom-and-navigation checks after this change.
- Missing key means no tile requests. A tile error unmounts only the basemap, displays a status notice and allows explicit retry. Operational map/layers remain mounted; there is no automatic provider switch or retry loop.

## Browser checks

Used the existing in-app browser because the repository's named Antigravity browser integration is unavailable here. Used actual authorised demo data, not invented display fixtures. Restored temporary viewport overrides after inspection.

| Surface | 1440px | 1163px | 768px | 390px |
|---|---|---|---|---|
| Map overview | PASS | PASS | PASS | PASS |
| Work-zone management | PASS | PASS | PASS | PASS |
| Coordination | PASS | PASS | PASS | PASS |

All twelve checks showed zero horizontal document overflow, five selectable zone geometries (ten casing/lifecycle SVG paths), map height at least 420px and 44px zoom controls. A mobile project-selector overflow was found and corrected. Measurements: [responsive-checks.json](screenshots/responsive-checks.json).

Actual interactions:

| Check | Result / evidence |
|---|---|
| CARTO Positron + attribution | PASS — streets/buildings visible, provider links present, no watermark on canonical URL. |
| Selection from work-zone directory | PASS — selecting Zone B updated selection information and outline. |
| Selection from geometry | PASS — clicking the Clash polygon updated overview selection. |
| Zoom, fit and route navigation | PASS — controls operated; no new console errors in final rapid zoom/navigation checks. |
| Responsive control collapse/reopen | PASS — coordination controls collapsed and reopened at mobile width. |
| Lifecycle filtering | PASS — DRAFT returned an honest empty list, disabled Fit, and retained map navigation; restoring All returned existing zones. |
| Supervisor conflict preview | PASS — ROAD_RESTORATION in Zone A, 2026-12-06 13:30–21:30 IST, returned ACTIVITY_INCOMPATIBILITY against existing ROAD_CUTTING. Preview explicitly reported no persistence. |
| Conflict focus | PASS — Focus Work Zone on Map operated; selected text retained ACTIVE and Conflicting Work Zone. SVG inspection confirmed separate blue lifecycle and noninteractive crimson hatch. |
| Blocked-package presentation | PASS — administrator session showed the actual blocked Fiber Conduit package and ACTIVE zone with separate Blocked package indicator. |
| Administrator draw/capture/cancel | PASS — placed three vertices, completed a polygon, observed captured Polygon/SRID4326 validation text, cancelled and confirmed Discard changes. Returned to five saved zones, ten paths, zero drawing handles. |
| Re-enter/cancel drawing | PASS — no residual handles or new console errors. |
| Existing ACTIVE geometry restriction | PASS — immutable geometry notice remained; no edit action offered. |

The conflict schedule required native segmented keyboard entry: the browser tool's direct datetime fill did not populate the fields. This was an automation limitation, resolved without changing product date handling.

Console history contained one pre-fix `_leaflet_pos` exception from a pending zoom transition during route teardown. Final repeated navigation and draw/cancel checks added **zero** warnings/errors. Historical console entries were not cleared. Browser-wide network request accounting was not available; successful API-rendered results and tile loads were inspected, not a claimed zero-failure network trace.

Roles exercised here: Contractor Supervisor and Project Administrator. Field Engineer and Quality Inspector were not re-tested during this map-specific change.

## Automated verification after final source edit

Commands run from frontend/ in sequence:

| Command | Result |
|---|---|
| `npm run typecheck` | PASS — no TypeScript diagnostics. |
| `npm run lint` | PASS — no ESLint diagnostics. |
| `npm test -- --run` | PASS — **74 tests, 18 files**, 48.69s. |
| `npm run build` | PASS — 156 modules, Vite build 454ms. |
| `git diff --check` | PASS — no whitespace errors; Git emitted normal LF/CRLF conversion notices. |

Build outputs: CSS 82.02 kB (21.67 kB gzip); JS 989.57 kB (259.88 kB gzip). Vite still warns about a chunk larger than 500 kB; code splitting was not added to this map-focused change.

Earlier unrestricted-worker runs hit existing 5-second workflow-test timeouts. All tests passed with two workers. vitest.config.ts now caps concurrency at two, so the exact standard command passes. No test timeout was increased; isolation, assertions and test inclusion remain intact. No existing tests were deleted or skipped.

New and extended coverage includes environment-key encoding, no unauthenticated request with missing key, no CARTO-key forwarding to custom providers, required attribution, independent lifecycle/warning descriptions, selected style preservation, decorative-layer interaction exclusion, StrictMode cleanup, real Leaflet SVG/hatch rendering, tile failure/retry without removing operational layers, fitting, Geoman geometry capture and DRAFT-only editing with unchanged coordinates.

## Files changed

Modified:

- `.env.example`
- `DESIGN.md`
- `docker-compose.yml` (frontend environment only)
- `frontend/src/components/maps/WorkZoneMap.tsx`
- `frontend/src/components/maps/WorkZoneMap.test.tsx`
- `frontend/src/config/mapConfig.ts`
- `frontend/src/config/mapConfig.test.ts`
- `frontend/src/features/coordination/ConflictResultCard.tsx`
- `frontend/src/features/work-zones/MapOverviewPage.tsx`
- `frontend/src/index.css`
- `frontend/vitest.config.ts`

Created:

- `frontend/src/components/maps/BasemapLayer.tsx`
- `frontend/src/components/maps/MapFurniture.tsx`
- `frontend/src/components/maps/mapStyles.ts`
- `frontend/src/components/maps/mapStyles.test.ts`
- `frontend/src/components/maps/WorkZoneMap.integration.test.tsx`
- `docs/reports/map-ux/CONFIGURATION.md`
- `docs/reports/map-ux/VERIFICATION.md`
- Screenshot and measurement artifacts listed below.

leafletGlobal.ts, API services, backend, migrations, query keys and RBAC logic were not modified. No dependencies were added. The frontend container was rebuilt for environment/endpoint changes; later map/CSS refinements were hot-reloaded into that container to preserve the in-memory login. Rebuilding from this working tree reproduces those refinements.

## Screenshots

Baseline is the existing coordination workspace at 1440px; other surfaces have after captures only. Before/after use the same project and actual five zones. The baseline and final general coordination captures use the supervisor role.

Before:

![Before — OSM background and faint geometry](screenshots/before-coordination-1440.jpg)

After:

![After — Positron and operational boundaries](screenshots/after-coordination-1440.jpg)

Additional artifacts in screenshots/:

- `after-coordination-{1440,1163,768,390}.jpg`
- `after-work-zones-{1440,1163,768,390}.jpg`
- `after-overview-{1440,1163,768,390}.jpg`
- `after-conflict-preview-1440.jpg` — successful preview; captured before the final zoom-control sizing refinement.
- `after-blocked-package-1440.jpg`
- `after-drawing-handles-1440.jpg`
- `after-unsaved-polygon-1440.jpg`
- `after-overview-mobile-full.jpg` — intermediate selection capture, superseded for final layout by after-overview-390.jpg.
- `responsive-checks.json`

## Remaining verification limits

1. CARTO-domain allowlisting was configured by the owner; an unlisted-origin rejection was not independently exercised. Successful localhost tile delivery does not prove the negative restriction case.
2. Tile failure/retry and missing-key handling passed automated tests, including real Leaflet integration. A live external network outage was not induced in the authenticated browser.
3. Saved DRAFT edit/save/reload was not exercised against the dev database: all five existing zones are ACTIVE. No fake persistent zone was created. Real Geoman editing/capture and coordinate preservation passed integration tests; live draw/cancel passed.
4. DRAFT, SUSPENDED, ARCHIVED and simultaneous conflict+blocked combinations are covered in tests, but corresponding persistent demo records were not manufactured for screenshots.
5. Backend quality gates, database-wide cleanliness queries and migration checks were NOT RUN for this frontend-only scope. No database mutation was made through the tested zone/package actions; existing seed/database state was not independently audited.
6. This work does not certify offline field operation, basemap positional accuracy or a provider SLA. The existing build chunk-size warning remains.

Status: **PASS for implemented frontend gates and exercised browser checks; limitations above remain explicit.**
