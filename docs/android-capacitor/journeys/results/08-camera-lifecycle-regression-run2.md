# Journey: 08 - Repeated Camera Capture and Lifecycle Regression — Run 2 (Post-Fix)

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-pxelysb2` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS**

## Results (Run 2)
- Cycle 1: `Start capture session` → `FieldCameraActivity` opened (`Window{cef8eda}`) → `CANCEL` returned cleanly.
- Cycle 2: `Start capture session` → `FieldCameraActivity` opened (`Window{ef9262d}`) → `KEYCODE_HOME` → reopen `MainActivity` → displayed **`"Capture interrupted. Start again."`**.
- Cycle 3: `Start capture session` → `FieldCameraActivity` opened cleanly (`Window{7b47428}`) → `CANCEL` returned cleanly.
- Process PID `32484` healthy; zero `FATAL EXCEPTION`, `ANR in`, or `CAMERA_BUSY` in `logcat`.
- Historical Run 1 result preserved at [08-camera-lifecycle-regression-result.md](08-camera-lifecycle-regression-result.md).
