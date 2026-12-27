# Journey: 03 - Static Zone Capture

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS** (native CameraX capture uploaded cleanly; conservative indoor accuracy flag & PostGIS inside-zone check both verified)

## Results

### Action: Open "02 · Static zone" → "Upload Evidence" → "Capture on site" → "Start capture session" → "TAKE PHOTO" → "Submit evidence". ✅
- **Comment:** `3/3` location fix reached on poll 8. Uploaded Photo 1 (`Before-restoration work-area photo`), reaching `1/3 complete (33%)`, `Submission #1 · DRAFT`.
- **Verified Capture Summary:**
  - `AI screening unavailable`
  - `Android native · native review required`
  - `low accuracy · ±25.6 m` (accuracy just exceeded the `25 m` confidence threshold indoors, so it refused a confident native location verdict)
  - `Fix age 1.9 s · Mock signal not reported`
  - `Device integrity not evaluated · Orientation recorded`
  - `Review required · low accuracy, not evaluated`
  - `The inspector decides acceptance or rework.`
- **Verified PostGIS Geofence Badge:** `Inside assigned zone` (visible in [09-camera-perm-denied-msg.png](../../screenshots/09-camera-perm-denied-msg.png)).
