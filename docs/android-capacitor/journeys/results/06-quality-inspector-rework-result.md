# Journey: 06 - Quality Inspector Rework

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS**

## Results

### Action: Open "03 · Outside zone" via "Next pending inspection: 03 · Outside zone". ✅
- **Comment:** Verified outside-zone wording on the inspector view and `HUMAN INSPECTION DECISION` panel.

### Action: Select "Request corrections", enter rework reason, tap "Record inspection decision", confirm dialog. ✅
- **Screenshot:** [08-inspector-rework-saved.png](../../screenshots/08-inspector-rework-saved.png)
- **Comment:** Entered `"USB QA rework check: recapture inside zone."`. Confirmation dialog displayed `Request corrections (Corrections required)` and listed the recorded rework reason. After tapping `Confirm Decision`, screen displayed **`Decision saved: Corrections required at 2026-12-27 15:28:43 IST.`**, persisted `Corrections required` badge under `Inspector: USB Inspector`, and locked further decisions while rework is pending.
