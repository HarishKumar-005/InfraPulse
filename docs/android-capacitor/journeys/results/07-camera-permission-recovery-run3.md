# Journey: 07 - Camera Permission Recovery — Run 3 (Final Verification)

**Date:** 2026-12-27 (~17:10–17:11 IST)  
**USB Session:** `session-d2mqa5ci`  
**Device:** Physical Samsung Galaxy A14 5G (`SM-A146B`, serial `RZCW61MB2DL`), Android 15 (API 35)  
**Package:** `com.infrapulse.field.usb`  
**Overall Result:** **PASS (Permanent block message + recovery verified ✅)**

## Results

- Revoked `android.permission.CAMERA` via `pm revoke` (cold process stop/restart).
- Relaunched app: **`MyAssignedWork=True`** confirmed cookie `auth/refresh` survived cold restart without re-login.
- Tapped `"Capture on site"` → `"Start capture session"` on `02 · Static zone` Requirement 2.
- Because `CAMERA` carried `USER_FIXED` from prior denial, Android correctly skipped looping the system prompt and the updated `FieldCapturePlugin.permissionsReady` displayed:
  > **`"Camera permission is blocked. Open Android Settings > Apps > InfraPulse > Permissions to allow Camera."`**
- Screenshot: [23-run3-j07-perm-denied.png](../../screenshots/23-run3-j07-perm-denied.png).
- Re-granted `CAMERA` via `pm grant`; tapping `"Start capture session"` immediately recovered `FieldCameraActivity` (`CANCEL` button confirmed visible) and returned cleanly to the Evidence tab.
- Final permission check: `CAMERA`, `ACCESS_FINE_LOCATION`, and `ACCESS_COARSE_LOCATION` all `granted=true`.
- **Note on journey XML literal string:** XML references legacy wording `"Allow camera and precise location in Settings."`; the updated implementation gives more specific permission-aware copy distinguishing camera vs location and first-time vs permanently blocked denial.
