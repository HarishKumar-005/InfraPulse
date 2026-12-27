# Journey: 02 - Field Engineer Nearby Capture

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS** (all 3 mandatory photos captured via native CameraX, uploaded, locked, and submitted as `UNDER_INSPECTION`)

## Results

### Action: Open "01 · Nearby" → "Upload Evidence" → "Capture on site" → "Start capture session". ✅
- **Comment:** Launched `com.infrapulse.field.usb/com.infrapulse.field.FieldCameraActivity`. Screenshot of camera preview is black as expected due to `WindowManager.LayoutParams.FLAG_SECURE`. Status bar showed `Location requests active`.

### Action: Wait for 3 fresh fused location samples and tap "TAKE PHOTO". ✅
- **Comment:** Reached `"Precise permission · ±22 m · 3/3"`, enabling `"TAKE PHOTO"`. Also confirmed anti-stale guard when delayed: `"Refreshing stale location. Tap again when ready."` re-disabled shutter until fresh fixes arrived.

### Action: Submit Photo 1, Photo 2, and Photo 3, then tap "Submit for Inspection". ✅
- **Screenshot:** [06-01-nearby-submitted.png](../../screenshots/06-01-nearby-submitted.png)
- **Comment:**
  - Photo 1 (`Before-restoration work-area photo`): `Android native · native review required`, `Location verified against assigned zone · ±21.5 m`, `Fix age 2.5 s · Mock signal not reported`, `Device integrity not evaluated · Orientation recorded`, `Review required · not evaluated`.
  - Photo 2 (`Completed road-surface photo`): uploaded (`Inside assigned zone`).
  - Photo 3 (`Wide-angle final work-area photo`): uploaded.
  - Package transitioned to **`Awaiting inspection`**, **`3/3 complete (100%)`**, **`LOCKED SUBMISSION SNAPSHOT`**, **`Submission #1 · SUBMITTED`**.

## Observed UX Defects During Journey 02
- Stored evidence card on mobile squishes metadata text to ~1 character wide beside `shrink-0` `View photo` / `AI screening` buttons: [02-mobile-evidence-card-squished.png](../../screenshots/02-mobile-evidence-card-squished.png), [02b-mobile-evidence-card-squished-buttons.png](../../screenshots/02b-mobile-evidence-card-squished-buttons.png).
- `OnSiteCapture` primary buttons (`Capture on site`, `Start capture session`, `Submit evidence`) render unstyled as bare text: [05-capture-button-missing-style.png](../../screenshots/05-capture-button-missing-style.png).
- Typography typo: `"Android camera · Pending photos encrypted until expiry Aim for ±15 m."` (missing period after `expiry`).
