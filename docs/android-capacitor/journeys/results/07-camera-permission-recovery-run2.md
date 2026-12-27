# Journey: 07 - Camera Permission Recovery — Run 2 (Post-Fix)

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-pxelysb2` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS (Specific Settings guidance & clean recovery verified live)**

## Results (Run 2)
- Revoked `CAMERA` via `adb shell pm revoke`; cold relaunch (`1267 ms`) preserved signed-in session via cookie refresh (`auth/refresh`).
- Tapped `Start capture session` → system permission prompt appeared → tapped `Don’t allow`.
- **FIXED:** App stayed open with zero crash and displayed **`"Camera permission is blocked. Open Android Settings > Apps > InfraPulse > Permissions to allow Camera."`** instead of `"Capture cancelled."` — [17-run2-camera-perm-fixed.png](../../screenshots/17-run2-camera-perm-fixed.png).
- Re-granted `CAMERA` via `adb shell pm grant` and tapped `Start capture session` → immediately opened `com.infrapulse.field.usb/com.infrapulse.field.FieldCameraActivity`.
- Confirmed `CAMERA`, `ACCESS_FINE_LOCATION`, and `ACCESS_COARSE_LOCATION` are all `granted=true`.
- Historical Run 1 result preserved at [07-camera-permission-recovery-result.md](07-camera-permission-recovery-result.md).
