# Journey: 01 - Application Launch (USB Test) — Run 3 (Final Verification)

**Date:** 2026-12-27 (~16:45 IST)  
**USB Session:** `session-d2mqa5ci` (rebuilt with hardened `captureErrorClassification.ts`; `17/22` SHA-256 parity with `frontend/`)  
**Device:** Physical Samsung Galaxy A14 5G (`SM-A146B`, serial `RZCW61MB2DL`), Android 15 (API 35)  
**Package:** `com.infrapulse.field.usb` (PID `10759`)  
**Play Integrity:** Disabled (`google: false`, `device: NOT_EVALUATED`, `assurance: NATIVE_REVIEW_REQUIRED`)  
**Overall Result:** **PASS (7/7 ✅)**

## Results

### Action: Launch the app "InfraPulse USB Test" (package com.infrapulse.field.usb). ✅
- **Comment:** Launched cleanly by `tools/usb-field-test/run.py` on `session-d2mqa5ci` (PID `10759`), connected over `UsbFfs tcp:38443 tcp:38443` with zero crashes.

### Action: Verify that "INFRAPULSE · USB TEST" is visible on the screen. ✅
- **Screenshot:** [18-run3-usb-login.png](../../screenshots/18-run3-usb-login.png)
- **Comment:** Verified in both `android layout` and visual screenshot.

### Action: Verify that "Open a test workspace" or "Test field capture" is visible on the screen. ✅
- **Comment:** `"Test field capture"` visible (`[59,242][1020,357]`).

### Action: Verify that "Play verification is off." is visible on the screen. ✅
- **Comment:** Exact text visible (`[59,399][1020,588]`).

### Action: Verify that the "Temporary passphrase · 10 to 64 characters" password field is visible on the screen. ✅
- **Comment:** Label and masked `PASSWORD` `EditText` visible (`[59,959][1020,1085]`).

### Action: Verify that the "Sign in" button or "Place test zone and start" button is visible on the screen and disabled while the passphrase is empty. ✅
- **Comment:** `"Place test zone and start"` button visible with `"disabled": true`.

### Action: Verify that the status bar time, network, and battery icons are clearly legible against the background. ✅
- **Screenshot:** [18-run3-usb-login.png](../../screenshots/18-run3-usb-login.png)
- **Comment:** Navy `#172F3D` top inset behind white status-bar icons (`4:45`, `5G`, battery `100%`) and `WebView` bounds strictly `[0,65][1080,2366]`, zero overlap.
