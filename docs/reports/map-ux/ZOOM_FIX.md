# High-zoom basemap failure — Phase 4 / Week 4

2026-12-06 · main working tree · follow-up to VERIFICATION.md

## Root cause

Live reproduction: zoom 15 loaded normally; all fifteen observed native zoom-18 tiles loaded. One further zoom step requested native zoom 19 and produced a tile error. The existing fail-closed handler then removed the entire basemap and offered Retry, explaining the blank background in the user's screenshot. Geometry stayed mounted.

The CARTO configuration incorrectly set maxNativeZoom to 20. CARTO's current Leaflet example uses maxNativeZoom:18, separately from the map display zoom. Its general marketing text mentions higher zooms; that is not sufficient reason to request higher native tiles in this integration. Source: https://carto.com/basemaps/ . No HTTP status or universal coverage limit is inferred from this browser observation.

## Fix

Set CARTO maxNativeZoom to 18. Retain map maxZoom22, explicit fit limits, selection, Geoman and persisted geometry. Leaflet scales the available z18 raster imagery for closer views rather than requesting z19/z20. This increases display size, not source imagery detail. No key, provider endpoint, domain restriction, subscription or backend setting changed. Genuine tile errors still retain the existing error/retry behaviour.

Files changed in this follow-up:

- frontend/src/config/mapConfig.ts
- frontend/src/config/mapConfig.test.ts
- frontend/src/components/maps/WorkZoneMap.integration.test.tsx
- DESIGN.md
- docs/reports/map-ux/CONFIGURATION.md
- This report and screenshots/before-zoom-failure.jpg, after-zoom-19.jpg, after-zoom-22.jpg.

## Verification

- Retried the already-failed view at display zoom19: all six observed tiles loaded from native zoom18; no error notice; all ten casing/lifecycle paths remained.
- Display zoom20,21,22: native requests stayed at18, tiles loaded, geometry remained and no error notice appeared. Zoom-in correctly disabled at22.
- Map overview and coordination also reached maximum zoom with loaded z18 tiles and no error notice. Returned the user's tab to work-zone management at fitted bounds.
- Added a real Leaflet integration regression: click through maximum display zoom22; assert no generated tile request exceeds native18, remaining tile URLs use18, geometry remains and no unavailable notice is shown.
- `npm run typecheck`: PASS after correcting a test-spy TypeScript cast.
- `npm run lint`: PASS.
- `npm test -- --run`: PASS, **75 tests in 18 files**, 46.18s.
- `npm run build`: PASS, 156 modules, 452ms. Existing >500kB chunk warning remains.
- `git diff --check`: PASS (normal LF/CRLF notices only).

The correction was hot-reloaded into the running frontend; rebuilding from the working tree reproduces it. No database writes or geometry saves were performed.

![Fixed at the previously failing zoom19](screenshots/after-zoom-19.jpg)
