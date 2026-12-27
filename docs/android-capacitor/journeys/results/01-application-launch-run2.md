# Journey: 01 - Application Launch (USB Test) — Run 2 (Post-Fix)

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Package:** `com.infrapulse.field.usb` (`InfraPulse USB Test`, rebuilt with P0/P1/P2 fixes)
- **Session:** `session-pxelysb2` (`adb reverse tcp:38443 tcp:38443` active, Play Integrity disabled)
- **Result:** **PASS (7/7 ✅)**

## Results

### Action: Launch the app "InfraPulse USB Test" (package com.infrapulse.field.usb). ✅
- **Screenshot:** [11-run2-usb-login-fixed.png](../../screenshots/11-run2-usb-login-fixed.png)
- **Comment:** Launched cleanly into `com.infrapulse.field.usb/com.infrapulse.field.MainActivity`.

### Action: Verify that "INFRAPULSE · USB TEST" is visible on the screen. ✅
- **Comment:** Confirmed visually and in `android layout`.

### Action: Verify that "Open a test workspace" or "Test field capture" is visible on the screen. ✅
- **Comment:** `"Test field capture"` displayed (fresh unprovisioned disposable USB backend).

### Action: Verify that "Play verification is off." is visible on the screen. ✅
- **Comment:** Confirmed visually.

### Action: Verify that the "Temporary passphrase · 10 to 64 characters" password field is visible on the screen. ✅
- **Comment:** Confirmed visually.

### Action: Verify that the "Sign in" button or "Place test zone and start" button is visible on the screen and disabled while the passphrase is empty. ✅
- **Comment:** `"Place test zone and start"` visible and disabled while passphrase is empty.

### Action: Verify that the status bar time, network, and battery icons are clearly legible against the background. ✅
- **Screenshot:** [11-run2-usb-login-fixed.png](../../screenshots/11-run2-usb-login-fixed.png)
- **Comment:** **FIXED.** Solid `#172F3D` navy inset background with `SystemBarStyle.dark(Color.TRANSPARENT)` renders crisp white status bar icons (`4:04`, `LTE+`, battery `96%`) with zero overlap and zero contrast loss. Previously failed in Run 1 ([01-application-launch-result.md](01-application-launch-result.md)).
