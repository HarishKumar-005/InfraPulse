# Journey: 07 - Camera Permission Recovery

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS with message discrepancy** (no crash, clean recovery after re-grant; denied copy showed `"Capture cancelled."` instead of `"Allow camera and precise location in Settings."`)

## Results

### Action: Revoke `CAMERA` permission via `adb shell pm revoke` and relaunch app. ✅
- **Comment:** Cold relaunch (`1243 ms`) preserved signed-in session via cookie refresh (`auth/refresh`).

### Action: Tap "Start capture session" and tap "Don’t allow" on system camera permission prompt. ⚠️
- **Screenshot:** [09-camera-perm-denied-msg.png](../../screenshots/09-camera-perm-denied-msg.png)
- **Comment:** System prompt `"Allow InfraPulse USB Test to take pictures and record video?"` appeared with `While using the app`, `Only this time`, `Don’t allow`. After tapping `Don’t allow`, the app remained open with no crash, but displayed **`"Capture cancelled."`** rather than the specific `"Allow camera and precise location in Settings."` guidance from `FieldCapturePlugin.permissionsReady`.

### Action: Re-grant `CAMERA` via `adb shell pm grant` and tap "Start capture session". ✅
- **Comment:** Recovered immediately and opened `com.infrapulse.field.usb/com.infrapulse.field.FieldCameraActivity`. Confirmed `android.permission.CAMERA: granted=true`, `ACCESS_FINE_LOCATION: granted=true`, `ACCESS_COARSE_LOCATION: granted=true` at end of run.
