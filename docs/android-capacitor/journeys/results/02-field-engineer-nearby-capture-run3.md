# Journey: 02 - Field Engineer Nearby Capture — Run 3 (Final Verification)

**Date:** 2026-12-27 (~16:55–17:03 IST)  
**USB Session:** `session-d2mqa5ci` (`17/22` SHA-256 parity with `frontend/`)  
**Device:** Physical Samsung Galaxy A14 5G (`SM-A146B`, serial `RZCW61MB2DL`), Android 15 (API 35)  
**Package:** `com.infrapulse.field.usb`  
**Play Integrity:** Disabled (`google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`)  
**Overall Result:** **PASS (COMPLETE 3/3 PHOTOS + `UNDER_INSPECTION` ✅)**

## Results

- **Photo 1 (`Before-restoration work-area photo`):** Acquired 3/3 fresh fused GPS fixes (`±25 m`), captured via native CameraX, previewed `"Reported accuracy ±25.0 m · precise"`, also exercised Journey 09 offline drop + reconnect + `Check receipt` + retry, uploaded at **`2026-12-27 16:57:30 IST`**. Stored summary: `"Android native · native review required"`, `"Location verified against assigned zone · ±25.0 m"`, `"Fix age 5.1 s · Mock signal not reported"`, `"Device integrity not evaluated · Orientation recorded"`, `"Inside assigned zone"`. Screenshot: [20-run3-j02-j09-photo1-stored.png](../../screenshots/20-run3-j02-j09-photo1-stored.png).
- **Photo 2 (`Completed road-surface photo`):** Acquired 3/3 fresh fused GPS fixes (`±24 m`), uploaded cleanly. Stored summary: `"Location verified against assigned zone · ±23.2 m"`, `"Fix age 2.9 s · Mock signal not reported"`, `"Inside assigned zone"`.
- **Photo 3 (`Wide-angle final work-area photo`):** Triggered anti-stale GPS guard live (`"Refreshing stale location. Tap again when ready."`, `TAKE PHOTO` re-disabled), re-acquired 3/3 fresh fixes (`±30 m`), uploaded at **`2026-12-27 17:02:30 IST`**. Stored summary: `"low accuracy · ±29.7 m"`, `"Fix age 2.5 s · Mock signal not reported"`, `"Device integrity not evaluated · Orientation recorded"`, `"Review required · low accuracy, not evaluated"`, `"Inside assigned zone"`. Screenshot: [21-run3-j02-submitted.png](../../screenshots/21-run3-j02-submitted.png).
- **Package Submission:** Tapped `"Submit for Inspection"`; `"Add another photo"` disappeared and `01 · Nearby` moved out of `"Needs your action"` (leaving `02 · Static zone` at top on relaunch).
- **UI & Copy:** Punctuation fix verified (`"until expiry. Aim for ±15 m."`), primary button variants distinct, stored evidence cards render full-width with zero 1-char squishing.
