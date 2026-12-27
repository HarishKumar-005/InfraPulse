# Journey: 08 - Repeated Camera Capture and Lifecycle Regression

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS**

## Results

### Action: Cycle 1 — Open camera → Cancel. ✅
- **Comment:** `FieldCameraActivity` launched cleanly; tapping `CANCEL` returned focus to `MainActivity`.

### Action: Cycle 2 — Open camera → press `KEYCODE_HOME` → reopen app. ✅
- **Comment:** `FieldCameraActivity` launched cleanly with no `Camera busy.` error. Pressing `HOME` transitioned to `LauncherActivity`; reopening `MainActivity` safely aborted the active capture and displayed **`"Capture interrupted. Start again."`**. Process PID remained `6832` (no crash).

### Action: Cycle 3 — Open camera → Cancel. ✅
- **Comment:** `FieldCameraActivity` opened cleanly a third time with no stuck `current` job or `CAMERA_BUSY` error; tapping `CANCEL` returned cleanly to `MainActivity` (PID `6832`).
