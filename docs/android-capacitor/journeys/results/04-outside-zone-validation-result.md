# Journey: 04 - Outside Zone Validation

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS** (verified both weak-fix conservative fallback and true `outside zone` outcome on ~2.8 km offset boundary, then submitted for inspector rework test)

## Results

### Action: Capture Photo 1 on "03 · Outside zone" (indoor accuracy `±29.9 m`). ✅
- **Comment:** Returned `Android native · native review required`, `low accuracy · ±29.9 m`, `Fix age 1.6 s · Mock signal not reported`, `Device integrity not evaluated · Orientation recorded`, `Review required · low accuracy, not evaluated`.

### Action: Capture Photo 2 on "03 · Outside zone" (indoor accuracy `±20.5 m`). ✅
- **Comment:** Returned `Android native · native review required`, **`outside zone · ±20.5 m`**, `Fix age 2.5 s · Mock signal not reported`, `Device integrity not evaluated · Orientation recorded`, `Review required · outside zone, not evaluated`. `"Location verified against assigned zone"` was **not** shown.

### Action: Capture Photo 3 and tap "Submit for Inspection". ✅
- **Comment:** `3/3` ready at poll 7, uploaded, package transitioned to **`Awaiting inspection`**, **`Submission #1 locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review.`**, **`Submission #1 · SUBMITTED`**.
