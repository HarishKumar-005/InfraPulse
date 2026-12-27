# Journey: 01 - Application Launch (USB Test)

- **Device**: Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Package**: `com.infrapulse.field.usb` (`InfraPulse USB Test`, v1.0, code 1)
- **Session**: `session-f8sdohqo` (HTTPS `https://localhost:38443/api/v1/usb-setup` → `200 {"ready":true}` after restoring dropped `adb reverse tcp:38443 tcp:38443`)
- **Result**: **FAIL** (6/7 actions passed; 1 real UI legibility defect observed on Step 7)

## Results

### Action: Launch the app "InfraPulse USB Test" (package com.infrapulse.field.usb). ✅
- **Commands**:
  - `adb -s RZCW61MB2DL reverse --no-rebind tcp:38443 tcp:38443`
  - `adb -s RZCW61MB2DL shell am start -W -n com.infrapulse.field.usb/com.infrapulse.field.MainActivity`
- **Comment**: Cold launch completed cleanly (`Status: ok`, `LaunchState: COLD`, `TotalTime: 1627 ms`). Process alive with no crashes, exceptions, or ANRs in `logcat`.

### Action: Verify that "INFRAPULSE · USB TEST" is visible on the screen. ✅
- **Screenshot**: [01-usb-app-launch.png](../../screenshots/01-usb-app-launch.png)
- **Comment**: Confirmed in both `android layout` JSON (`android.widget.TextView`, bounds `[59,154][1020,216]`) and screenshot.

### Action: Verify that "Open a test workspace" or "Test field capture" is visible on the screen. ✅
- **Screenshot**: [01-usb-app-launch.png](../../screenshots/01-usb-app-launch.png)
- **Comment**: `"Open a test workspace"` confirmed visually and in `android layout` JSON (indicates the isolated USB backend is already provisioned and reachable).

### Action: Verify that "Play verification is off." is visible on the screen. ✅
- **Screenshot**: [01-usb-app-launch.png](../../screenshots/01-usb-app-launch.png)
- **Comment**: Body copy confirms: `"Keep USB connected. Photos and location go to this computer for this temporary session. Use test scenes only. Play verification is off."`

### Action: Verify that the "Temporary passphrase · 10 to 64 characters" password field is visible on the screen. ✅
- **Screenshot**: [01-usb-app-launch.png](../../screenshots/01-usb-app-launch.png)
- **Comment**: Label and `android.widget.EditText` with `PASSWORD`, `CLICKABLE`, `FOCUSABLE`, `EDITABLE`, `TEXT_SELECTABLE` interactions confirmed in layout tree (`[59,1127][1020,1254]`).

### Action: Verify that the "Sign in" button or "Place test zone and start" button is visible on the screen and disabled while the passphrase is empty. ✅
- **Screenshot**: [01-usb-app-launch.png](../../screenshots/01-usb-app-launch.png)
- **Comment**: `"Sign in"` button confirmed visually and in layout tree with `"disabled": true` (`[59,1296][1020,1423]`).

### Action: Verify that the status bar time, network, and battery icons are clearly legible against the background. ❌
- **Screenshot**: [01-usb-app-launch.png](../../screenshots/01-usb-app-launch.png)
- **Comment**: Real visual defect reproduced on Samsung Android 15 (`SM-A146B`). The WebView draws edge-to-edge behind the status bar (`bounds: [0,0][1080,2408]`) on a light `#f1f5f8` surface, while system status bar icons (`2:49`, silent, `5G`, battery `76%`) render white on near-white with poor contrast. Root cause in source: `frontend/android/app/src/main/java/com/infrapulse/field/MainActivity.java` line 19 calls `EdgeToEdge.enable(this);` without configuring light status bar appearance (`SystemBarStyle.light(...)`). No speculative edit made while the USB test session APK is active.
