# Map configuration — Phase 4 / Week 4

## CARTO Positron (default)

Owner setup, free tier only:

1. Obtain a dedicated **Basemaps** browser key through https://carto.com/basemaps/apikey/. Do not use a privileged CARTO platform key. The owner accepts the provider terms; no subscription is needed or authorised.
2. In the CARTO key dashboard, restrict allowed domains/referrers to the exact deployed application origins. Avoid wildcard domains. Use a separate development key restricted to the actual localhost origin (normally http://localhost:5173). Add 127.0.0.1 only if it is actually used. Test that an unlisted origin is denied. These restrictions must be enforced by CARTO, not a JavaScript hostname allowlist.
3. Set `VITE_MAP_PROVIDER=carto` and `VITE_CARTO_BASEMAP_API_KEY` in the private environment. For local npm/Vite this is frontend/.env.local or the launching process environment. For Compose it is the root private environment, passed through the frontend service. Do not commit either private file or paste a key into reports.
4. Restart Vite after changing environment variables. For Compose, recreate/rebuild the frontend after configuration changes. For a static production build, supply these variables at build time and rebuild.
5. Confirm Positron loads, the OSM and CARTO links remain visible, and blocked-origin/key failure leaves geometry and controls usable. A VITE-prefixed browser key is public in JavaScript and requests; environment configuration avoids source hardcoding, not browser visibility.

The app uses `https://basemaps.cartocdn.com/rastertiles/light_all/{z}/{x}/{y}{r}.png?key=...`, the Positron raster style from https://dashboard.basemaps.carto.com/v1/plans (reviewed 2026-12-06). This current machine-readable contract takes precedence over older subdomain URL examples. Keys are URL-encoded and are never attached to custom-provider URLs. Referrer policy sends the application origin cross-origin so provider restrictions can function. No application logs or UI expose the key.

Terms reviewed 2026-12-06: commercial use free up to 1M tile requests/calendar month; non-commercial up to 5M, aggregated across keys. Monitor usage in the provider dashboard. Do not purchase a plan or enable paid upgrades. If allowance is exhausted, retain the neutral canvas until the owner resolves access. No offline downloads, background prefetch or automatic provider fallback is implemented.

Sources: https://carto.com/legal/basemap-terms/ and https://github.com/CartoDB/basemap-styles . Provider restrictions and allowance enforcement are external configuration, not features that can be guaranteed by frontend code.

## Existing custom-provider deployments

Explicitly set `VITE_MAP_PROVIDER=custom`, `VITE_MAP_TILE_URL` and `VITE_MAP_ATTRIBUTION`. Both custom fields are required. Review that provider's terms separately. Old OSM variables do not silently override the new default CARTO mode. No CARTO credential is passed to the custom endpoint.

## Failure behaviour

Native raster requests are capped at zoom 18, matching CARTO's Leaflet integration example. Map zoom remains available through 22 by scaling the z18 tiles. This does not add imagery detail, but keeps street context behind precise operational geometry. In live Chennai checks, native z18 loaded and z19 failed; do not raise maxNativeZoom based on the service's generic advertised display-zoom range.

A missing key makes no tile requests. Any tile error removes the tile layer, stops further basemap requests and displays a notice outside the map. Retry basemap mounts a fresh tile layer only on user request. The Leaflet map, lifecycle/warning layers, selection, fit, pan/zoom, scale and Geoman stay mounted. The neutral background is not imagery and is explicitly described as missing street context. API errors remain handled by the existing page workflows.

Geographic defaults remain Chennai (13.0827, 80.2707), zoom12, with existing environment overrides. Initial fitting and explicit focus use API geometry; no persisted coordinates or timestamps change.
